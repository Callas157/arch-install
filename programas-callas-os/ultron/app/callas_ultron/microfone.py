"""O microfone do Ultron: a voz da pessoa passa por ele e pode sair com um efeito ou com outra voz. A voz do próprio Ultron
também entra ali quando ele conversa na call. Os programas de conversa passam a usá-lo sozinhos."""

import json
import logging
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import LOGS, VOICES, audio, efeitos, som
from .som import plain

log = logging.getLogger('ultron.callas')
SINK, SOURCE = 'ultron_call', 'ultron_mic'
VOICE = 'ultron_fala'  # a fala dele na call: um som solto, ligado por cima na entrada que o Discord já usa
CALLS = r'discord|vesktop|webcord|legcord|webrtc voiceengine'


def modules(names=rf'{SINK}|{SOURCE}'):
    """Os módulos de som criados por nós, mesmo por uma sessão que caiu."""
    found = []
    for line in som.pactl('list', 'short', 'modules').splitlines():
        part = line.split('\t')
        if len(part) > 2 and re.search(rf'\b({names})\b', part[2]):
            found.append((part[0], part[1]))
    return found


def in_calls(which):
    """Os sons ('sink-inputs') ou os microfones ('source-outputs') dos programas de conversa."""
    return [item for item in audio.streams(which) if re.search(CALLS, ' '.join([*item['names'], *item['keys']]))]


def join_calls():
    """Há quem ouvir a fala do Ultron? Devolve (quantas capturas dos programas de conversa existem, se estão todas mudas)."""
    calls = in_calls('source-outputs')
    return len(calls), bool(calls) and all(item['mute'] for item in calls)


def leave_calls():
    """Até a 1.35 a fala passava por um aparelho de som próprio, e o Discord se oferecia para usá-lo. Se sobrou um, sai."""
    for number, _ in modules(VOICE):
        app_quietly(lambda number=number: som.pactl('unload-module', number))


def _link(name):
    """Liga o som `name` na captura de cada programa de conversa, somado ao microfone da pessoa. Devolve quantas ouvem."""
    serials = {item['id'] for item in in_calls('source-outputs') if not item['mute']}
    graph = json.loads(_pipewire('pw-dump'))
    nodes = {item['id']: (item.get('info') or {}).get('props') or {} for item in graph if item.get('type') == 'PipeWire:Interface:Node'}
    ports = [(item['id'], (item.get('info') or {}).get('props') or {}) for item in graph if item.get('type') == 'PipeWire:Interface:Port']
    voice = next((number for number, props in nodes.items() if props.get('node.name') == name), None)
    out = [number for number, props in ports if voice is not None and props.get('node.id') == voice and props.get('port.direction') == 'out']
    heard = 0
    for node, props in nodes.items():
        if str(props.get('object.serial')) not in serials or props.get('media.class') != 'Stream/Input/Audio':
            continue
        into = [number for number, port in ports if port.get('node.id') == node and port.get('port.direction') == 'in']
        for source in out[:1]:
            for target in into:
                _pipewire('pw-link', str(source), str(target), already=True)
        heard += bool(out and into)
    return heard


class CallVoice:
    """Uma fala dentro da call, sem criar aparelho de som nenhum: o Discord não tem o que oferecer e nada dele é trocado."""

    def __init__(self):
        self.process, self.file, self.count = None, None, 0

    def start(self, wave, rate):
        """Começa a tocar na call. False quando ninguém ia ouvir."""
        import soundfile
        self.count += 1
        name = f'{VOICE}_{self.count}'
        self.file = tempfile.NamedTemporaryFile(suffix='.wav', prefix='ultron-')
        soundfile.write(self.file.name, wave, rate, subtype='PCM_16')
        # --target=0: não se liga a nada sozinho, então não sai em fone nenhum e só começa a andar quando for ligado.
        self.process = subprocess.Popen(
            ['pw-play', '--target=0', '-P', f'{{ node.name={name} application.name=Ultron adapter.auto-port-config={{ mode=dsp }} }}',
             self.file.name], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        limit = time.monotonic() + 3  # o Discord recria a captura ao trocar de canal
        while time.monotonic() < limit and self.process.poll() is None:
            if app_quietly(lambda: _link(name)):
                return True
            time.sleep(.2)
        log.info('Call: ninguém está ouvindo a minha voz agora')
        self.stop()
        return False

    def wait(self):
        process = self.process
        if process:
            try:
                process.wait(120)
            except subprocess.TimeoutExpired:
                process.kill()

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()


def _pipewire(*command, already=False):
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    if result.returncode and not (already and 'exists' in result.stderr.casefold()):
        raise RuntimeError('o sistema de som não deixou ligar a minha voz na call.')
    return result.stdout


class Studio:
    def __init__(self, app):
        self.app, self.open, self.real = app, False, ''
        self.kind, self.name, self.process = '', '', None  # '' (voz normal), 'efeito' ou 'voz'
        self.lock = threading.RLock()

    # --- o microfone virtual ---

    def start(self):
        with self.lock:
            if self.open:
                return
            for number, _ in modules():
                app_quietly(lambda number=number: som.pactl('unload-module', number))
            default = som.pactl('get-default-source')
            real = [item['name'] for item in audio.microphones()]
            self.real = default if default in real else next((name for name in real if 'fifine' in name.casefold()), real[0] if real else '')
            if not self.real:
                raise RuntimeError('não encontrei nenhum microfone ligado.')
            som.pactl('load-module', 'module-null-sink', 'sink_name=' + SINK, 'channels=1', 'channel_map=mono',
                      'sink_properties=device.description=Voz_do_Ultron')
            som.pactl('load-module', 'module-remap-source', f'master={SINK}.monitor', 'source_name=' + SOURCE,
                      'source_properties=device.description=Microfone_do_Ultron')
            if som.pactl('get-default-source') != self.real:
                som.pactl('set-default-source', self.real)
            self.open = True
            self._through(True)

    def _through(self, on):
        """A voz normal passa direto, sem gastar nada; com efeito, quem escreve no microfone é outro processo."""
        for number, name in modules():
            if name == 'module-loopback':
                som.pactl('unload-module', number)
        if on:
            som.pactl('load-module', 'module-loopback', 'source=' + self.real, 'sink=' + SINK, 'latency_msec=30', 'source_dont_move=true',
                      'sink_dont_move=true')

    def attach(self):
        """Discord e parecidos passam a gravar do microfone do Ultron. Devolve quantos estão nele."""
        ours = next((item['index'] for item in som.pactl('list', 'sources', data=True) if item['name'] == SOURCE), None)
        for turn in range(6):  # com o PC ocupado, o sistema às vezes desfaz a troca: confere e insiste
            found = in_calls('source-outputs')
            away = [item for item in found if item['source'] != ours]
            if not away:
                break
            for item in away:
                app_quietly(lambda item=item: som.pactl('move-source-output', item['id'], SOURCE))
            time.sleep(.3)
        return len(found) - len(away)

    def close(self):
        with self.lock:
            leave_calls()
            self.release()

    def release(self):
        """Devolve o microfone de verdade aos programas e desfaz o microfone virtual."""
        with self.lock:
            self._stop()
            if self.open:
                for item in in_calls('source-outputs'):
                    app_quietly(lambda item=item: som.pactl('move-source-output', item['id'], self.real))
            self.open, self.kind, self.name = False, '', ''
            for number, _ in reversed(modules()):
                app_quietly(lambda number=number: som.pactl('unload-module', number))

    # --- a voz da pessoa ---

    @staticmethod
    def effects():
        return list(efeitos.EFFECTS)

    def _stop(self):
        process, self.process = self.process, None
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(3)
            except subprocess.TimeoutExpired:
                process.kill()

    def normal(self):
        with self.lock:
            self.release()  # sem efeito não há por que o Discord ficar em outro microfone
        self.app.emit('microfone', None)
        return 'Pronto, seu microfone voltou para a sua voz normal.'

    def effect(self, name):
        self.start()
        folder = str(Path(__file__).parent / 'efeitos.py')
        return self._run('efeito', name, [sys.executable, '-u', folder, name, self.real, SINK], None, 15)

    def voice(self, name):
        """A voz de uma amostra guardada. Demora uns segundos para carregar, por isso avisa quando entrar."""
        imitator = self.app.imitator
        if not imitator.can_change():
            return 'Falta baixar a parte que troca a voz ao vivo.'
        self.start()

        def work():
            command = [str(imitator.python()), '-u', str(Path(__file__).with_name('trocador.py')), str(imitator.code()),
                       str(VOICES / name / 'amostra.wav'), self.real, SINK]
            text = self._run('voz', name, command, {**imitator.environment(), 'HF_HUB_OFFLINE': '1'}, 180)
            self.app.emit('lembrete', text)
            self.app.mouth.say(text)
        threading.Thread(target=work, daemon=True).start()
        return f'Carregando a voz {name}. Eu aviso quando ela entrar no seu microfone.'

    def _run(self, kind, name, command, environment, limit):
        with self.lock:
            self._stop()
            self._through(True)
            self.kind, self.name = kind, name
            with open(LOGS / 'microfone.log', 'w') as errors:
                process = self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, text=True,
                                                          env=environment)
        watch = threading.Timer(limit, process.kill)
        watch.start()
        line = process.stdout.readline()
        watch.cancel()
        try:
            answer = json.loads(line)
        except ValueError:
            answer = {'erro': 'Não consegui ligar essa voz no microfone. Continuei com a sua voz normal.'}
        with self.lock:
            if process is not self.process:
                return 'Certo, troquei antes de essa voz entrar.'
            if 'erro' in answer:
                self.normal()
                return answer['erro']
            self._through(False)
            calls = self.attach()
        threading.Thread(target=self._read, args=(process,), daemon=True).start()
        self.app.emit('microfone', None)
        what = f'Você está com a voz de {name}.' if kind == 'efeito' else f'A voz {name} entrou no seu microfone.'
        return what + ('' if calls else ' Quando você entrar na call do Discord, eu coloco nela sozinho.')

    @staticmethod
    def _read(process):
        for line in process.stdout:
            log.info('Troca de voz: %s', line.strip())

    def watch(self):
        """De tempos em tempos: põe no lugar uma call nova e não deixa a pessoa muda se o efeito cair."""
        if not self.open:
            return
        if self.process and self.process.poll() is not None and self.lock.acquire(blocking=False):
            try:
                self.normal()
            finally:
                self.lock.release()
            self.app.emit('lembrete', 'A troca de voz parou, então seu microfone voltou para a sua voz normal.')
        if self.kind:
            self.attach()

    def listen(self, on):
        """A pessoa ouve como a voz está saindo, para testar sem estar em uma call."""
        for number, name in modules():
            if name == 'module-loopback' and self._is_preview(number):
                som.pactl('unload-module', number)
        if on:
            self.start()
            som.pactl('load-module', 'module-loopback', f'source={SOURCE}', 'latency_msec=60')

    @staticmethod
    def _is_preview(number):
        return any(line.split('\t')[0] == number and f'source={SOURCE}' in line for line in som.pactl('list', 'short', 'modules').splitlines())


def app_quietly(work):
    try:
        return work()
    except (RuntimeError, OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        log.warning('Microfone do Ultron: %s', error)
        return None


# --- entender ------------------------------------------------------------------------------

def effect_in(text):
    """O efeito de que a frase fala, pelo nome ou por um apelido."""
    words = set(text.split())
    return next((name for name, (_, more) in efeitos.EFFECTS.items() if words & {plain(name), *more.split()}), '')


_MINE = r'\b(minha voz|meu microfone|no microfone|me (deixa|deixe|coloca|poe|bota|transforma)|eu (falar|falo|fico|ficar|quero falar)|quero (falar|ficar)|na minha)\b'
_PUT = r'\b(deix[ae]|mud[ae]|troc[ae]|troque|coloc\w+|coloque|poe|bot[ae]|aplic\w+|aplique|us[ae]|transform\w+|quero|ativ[ae]|lig[ae])\b'
_BACK = (r'\b(volt\w+|tir[ae]|deslig\w+|pare|par[ae](?= (?:de|com|essa|esta)\b)|remov\w+|cancel\w+|desativ\w+)\b.*\b(minha voz|voz engracada|efeito|disfarce|voz do microfone|microfone normal)\b|'
         r'\bminha voz (normal|de volta|original|de verdade)\b|\b(me )?(tira|desliga) (essa|esta) voz\b')
_PEOPLE = r'(pessoal|galera|rapaziada|turma|amigos|gurizada|povo|eles|call|discord|mocada|grupo|(?<=com a )gente)'
_TALK = (rf'\b(convers\w+|fal[ae]\w*|bat[ae]\w* (um )?papo|troc\w+ (uma )?ideia|interag\w+|brinc\w+|distrai\w*|entret\w+|enrol\w+)\b( \w+){{0,3}} '
         rf'(com )?(o|a|os|as) {_PEOPLE}\b|\b(entra|participa|fica)\w*( \w+){{0,2}} (na|da) (call|conversa)\b(?! (?!com\b|e\b|ai\b|agora\b|comigo\b|la\b|pra\b|para\b|enquanto\b)\w)')  # "entra na call Geral" é ir até ela
_LEAVE = (rf'\b(par[ae]|sai[ar]?|cheg[ae]|encerr\w+|termin\w+)\b.*\b(convers\w*|call|falar com|{_PEOPLE[1:-1]})\b')
_CAME = r'^(ultron )?(ja |to |tou |estou |eu |oi )*(voltei|cheguei|de volta)\b'
_AWAY = r'\b(enquanto|banheiro|ja volto|vou ali|to indo|ja venho|no meu lugar|por mim|vou sair|vou pegar)\b'


_COPY = r'\b(copi|clon|peg|grav|captur)\w*\b.*\bvoz\b'


def who(said):
    """De quem é a voz: "copia essa voz pra mim do Discord, do Seu Neto" é do Seu Neto."""
    after = re.split(r'\bvoz\b', said, maxsplit=1, flags=re.I)[-1]
    after = re.sub(r'\b(?:(?:a[íi]|que|est[áa]|t[áa]|falando|agora|l[áa])\s+)*(?:d[oae]|n[oae])\s+(?:(?:minha|nossa)\s+)?(?:discord|call|chamada|conversa)\b', ' , ', after, flags=re.I)
    after = re.sub(r'\b(?:pra|para|pro)\s+(?:mim|eu|voc[êe]|ti|tu|o meu|a minha)\b.*?(?=,|\bd[oae]\b|$)|\bn[oa]\s+(?:meu|minha)\s+\w+|\bpor favor\b', ' , ', after, flags=re.I)
    found = re.search(r'\bd(?:o|a|e|esse|essa)\s+((?!meu amigo\b|minha amiga\b|amig|pessoa|cara\b|ele\b|ela\b)[^,.;!?]{2,40})', after, re.I)
    if not found:
        found = re.search(r'\b(?:meu amigo|minha amiga)\s+([^,.;!?]{2,40})', after, re.I)
    name = re.split(r'\s+(?:que|e|pra|para|a[íi]|agora|usando|com)\b', found[1].strip(), flags=re.I)[0].strip() if found else ''
    return ' '.join(word if word[:1].isupper() else word.capitalize() for word in name.split())


def understand(said, app):
    """A resposta depois de fazer, ou None quando a frase não é sobre a voz no microfone nem sobre a call."""
    text = plain(said)
    if len(text.split()) > 45:
        return None
    call = app.call
    if call.copying and re.search(r'\b(par[ae]|cancel\w+|esquec\w+|deixa)\b.*\b(copi\w+|grav\w+|voz)\b|^(ultron )?(cancela|para)$', text):
        return call.cancel_copy()
    if re.search(_COPY, text) and re.search(r'\b(call|discord|chamada)\b', text) and not re.search(
            r'\b(arquivo|pasta|video|audio|downloads|minha voz|nao)\b', text):
        return call.copy(who(said), not re.search(r'\b(para|pra) (voce|ti|tu)\b|\b(tu|voce) (fal\w+|us\w+)\b', text))
    if call.mode and (re.search(_CAME, text) or re.search(_LEAVE, text)):
        return call.stop(bool(re.search(_CAME, text)))
    if re.search(r'\b(servidor|canal)\b', text):
        return None  # é para andar pelo Discord, e quem faz isso é a ferramenta dele
    if re.search(r'\b(nao|sem) (conversa|fala)\b', text):
        return None
    if re.search(_TALK, text) and not re.search(r'\b(que eu|para (eles|o pessoal)|pro pessoal|pra (galera|rapaziada|turma))\b.*\bque\b', text):
        return call.start(only_called=bool(re.search(r'\bso (quando|se)\b', text)), away=bool(re.search(_AWAY, text)))
    if re.search(r'\b(sua|tua) voz\b', text):
        return None
    if re.search(_BACK, text) and (app.studio.open or not re.search(r'\bmicrofone\b', text)):
        return app.studio.normal()
    if re.search(r'\b(quero|deixa eu|me deixa) (me )?(ouvir|escutar)\b.*\b(minha voz|como (ficou|esta|ta))\b', text):
        app.studio.listen(True)
        return 'Fale alguma coisa: você está se ouvindo. Para parar, diga: para de me ouvir.'
    if re.search(r'\bpar[ae] de me ouvir\b|\bnao quero mais me ouvir\b', text):
        app.studio.listen(False)
        return 'Pronto.'
    if not re.search(_MINE, text) or not re.search(_PUT, text) or re.search(r'\b(arquivo|pasta|downloads?|audio)\b', text):
        return None
    known = max((name for name in app.voices() if re.search(rf'\b{re.escape(plain(name))}\b', text)), key=len, default='')
    if known:
        return app.studio.voice(known) if app.imitator.can_change() else None
    name = effect_in(text)
    if name and re.search(r'\b(voz|efeito|de|microfone|igual|que nem|como)\b', text):
        return app.studio.effect(name)
    if re.search(r'\bvoz engracada\b|\bvoz (diferente|zoada|aleatoria)\b', text):
        import random
        return app.studio.effect(random.choice([item for item in efeitos.EFFECTS if item != app.studio.name]))
    return None


