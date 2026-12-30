"""Som do Ultron: microfone, fala e troca da saída, pelos comandos do PipeWire e do PulseAudio."""

import json
import queue
import re
import subprocess
import tempfile
import threading
import time
import unicodedata

import numpy as np

from . import CONFIG

NAMES = CONFIG / 'saidas-de-som.json'  # apelidos que a pessoa deu ("home theater")
STEP = .06  # de quanto em quanto tempo a força da voz muda na janelinha do topo


def strength(sound, rate):
    """A força da voz a cada STEP segundos, de 0 a 1."""
    sound = np.asarray(sound, np.float32)
    if sound.ndim > 1:
        sound = sound.mean(axis=1)
    size = max(1, int(rate * STEP))
    pieces = sound[:len(sound) // size * size].reshape(-1, size)
    if not len(pieces):
        return []
    level = np.sqrt((pieces ** 2).mean(axis=1))
    return np.clip(level / max(float(np.percentile(level, 95)), .01), 0, 1).round(2).tolist()


class Microphone:
    """O microfone padrão do sistema, com a mesma leitura que o OpenUltron espera."""

    def __init__(self, rate=16000):
        self.process = subprocess.Popen(
            ['parec', '--raw', '--format=s16le', '--channels=1', f'--rate={rate}', '--latency-msec=60',
             '--client-name=Ultron', '--stream-name=Ouvindo'],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.level = 0.0  # a força do que acabou de ouvir, de 0 a 1

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.process.terminate()
        self.process.wait()

    def read(self, count):
        data = self.process.stdout.read(count * 2)
        if len(data) < count * 2:
            raise OSError('O microfone parou de responder.')
        sound = np.frombuffer(data, np.int16)
        self.level = min(1.0, float(np.sqrt(np.mean(sound.astype(np.float32) ** 2))) / 4000) ** .7
        return sound.reshape(-1, 1), False


class Player:
    """Toca um trecho e pode ser calado no meio."""

    def __init__(self, output=lambda: ''):
        self.process, self.output = None, output

    def play(self, audio, rate):
        import soundfile
        with tempfile.NamedTemporaryFile(suffix='.wav', prefix='ultron-') as file:
            soundfile.write(file.name, audio, rate, subtype='PCM_16')
            self.play_file(file.name)

    def play_file(self, path):
        sink = self.output()
        self.process = subprocess.Popen(['paplay', '--client-name=Ultron', '--stream-name=Falando',
                                         *(['--device=' + sink] if sink else []), str(path)],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.process.wait()

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()


class Stream:
    """Toca uma fala que ainda está chegando, e cala na hora."""

    def __init__(self, output=lambda: '', rate=24000):
        self.output, self.rate = output, rate
        self.pieces, self.process, self.sink = queue.Queue(), None, ''
        self.ends = self.ended = self.used = 0.0
        self.wave, self.peak = (0.0, []), .05  # quando começou a tocar e a força da voz desde então
        self.gen, self.lock = 0, threading.Lock()
        threading.Thread(target=self._work, daemon=True, name='ultron-fala-ao-vivo').start()

    @property
    def speaking(self):
        return time.monotonic() < self.ends or not self.pieces.empty()

    def feed(self, sound):
        self.pieces.put((self.gen, sound))

    def flush(self):
        with self.lock:
            self.gen += 1
            self._drop()
            if self.ends > time.monotonic():
                self.ends = self.ended = time.monotonic()

    def _drop(self):
        process, self.process = self.process, None
        if process:
            process.kill()
            process.wait()
            try:
                process.stdin.close()
            except OSError:
                pass

    def _ready(self):
        sink = self.output()
        with self.lock:
            if self.process and (self.process.poll() is not None or sink != self.sink):
                self._drop()
            if not self.process:
                self.sink = sink
                self.process = subprocess.Popen(
                    ['pacat', '--playback', '--raw', '--format=s16le', '--channels=1', f'--rate={self.rate}', '--latency-msec=100',
                     '--client-name=Ultron', '--stream-name=Falando', *(['--device=' + sink] if sink else [])],
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _work(self):
        while True:
            try:
                gen, sound = self.pieces.get(timeout=5)
            except queue.Empty:
                if self.process and time.monotonic() > self.ends + 5:
                    with self.lock:
                        self._drop()
                continue
            if gen != self.gen:
                continue
            try:
                now = time.monotonic()
                if now >= self.ends:
                    self._ready()
                    now = time.monotonic()
                    self.wave, self.ends = (now + .1, []), now + .1
                size = max(1, int(self.rate * STEP))
                level = [float(np.sqrt(np.mean(sound[at:at + size] ** 2))) for at in range(0, len(sound), size)]
                self.peak = max([self.peak * .98, *level])
                self.wave[1].extend(round(min(1.0, value / self.peak), 2) for value in level)
                self.ends += len(sound) / self.rate
                self.ended = self.ends
                data = (np.clip(sound, -1, 1) * 32767).astype(np.int16).tobytes()
                for at in range(0, len(data), 9600):  # aos poucos: calar no meio não espera a fala inteira
                    process = self.process
                    if gen != self.gen or not process:
                        break
                    process.stdin.write(data[at:at + 9600])
                    process.stdin.flush()
            except (OSError, ValueError):
                with self.lock:
                    self._drop()


# --- saídas ----------------------------------------------------------------

def plain(text):
    text = unicodedata.normalize('NFKD', str(text)).encode('ascii', 'ignore').decode().casefold()
    return ' '.join(re.findall(r'[a-z0-9]+', text))


def pactl(*arguments, data=False):
    result = subprocess.run(['pactl', *(['-f', 'json'] if data else []), *arguments], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=10)
    if result.returncode:
        raise RuntimeError('o sistema de som não respondeu.')
    return json.loads(result.stdout) if data else result.stdout.strip()


def outputs():
    """Todo lugar por onde o som pode sair, também os que pedem a troca do perfil da placa."""
    cards = pactl('list', 'cards', data=True)
    sinks = pactl('list', 'sinks', data=True)
    default = pactl('get-default-sink')
    found, seen = [], set()
    for card in cards:
        title = card.get('properties', {}).get('device.description') or card['name']
        for port, info in (card.get('ports') or {}).items():
            profiles = info.get('profiles') or []
            playing = [name for name in profiles if name.startswith('output') or name.startswith('a2dp')
                       or name.startswith('headset')]
            if 'input' in port and 'output' not in port or not playing:
                continue
            sink = next((s for s in sinks if s.get('properties', {}).get('device.name') == card['name']
                         and any(p['name'] == port for p in s.get('ports') or [])), None)
            off = info.get('availability') == 'not available'
            found.append(dict(id=f"{card['name']}|{port}", card=card['name'], port=port, profiles=playing,
                              priority={name: card['profiles'].get(name, {}).get('priority', 0) for name in playing},
                              title=f"{info.get('description') or port} ({title})", type=info.get('type', ''),
                              sink=sink['name'] if sink else '', connected=not off,
                              current=bool(sink) and sink['name'] == default and sink.get('active_port') == port))
            if sink:
                seen.add(sink['name'])
    for sink in sinks:  # sem placa: caixas de rede, equalizadores
        if sink['name'] not in seen and not sink.get('ports'):
            found.append(dict(id=sink['name'], card='', port='', profiles=[], priority={}, title=sink['description'],
                              type='', sink=sink['name'], connected=True, current=sink['name'] == default))
    return found


KINDS = (  # o que a pessoa diz, e como a saída se chama no sistema
    (r'home ?theat|\bp ?2\b|caixas?( de som)?|alto falante|linha|analogic|receiver|speaker',
     r'lineout|line out|analog|speaker|alto falante|linha|headphones'),
    (r'\bfones?\b|headset|headphone|auricular', r'headset|headphone|fone|wireless|g733'),
    (r'\btv\b|televis|monitor|hdmi|display ?port', r'hdmi|display ?port'),
)


def aliases():
    try:
        data = json.loads(NAMES.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def name_output(name, wanted):
    """Guarda um apelido: da próxima vez, "home theater" é sempre aquela saída."""
    found = find_output(wanted)
    if len(found) != 1:
        return found
    CONFIG.mkdir(parents=True, exist_ok=True)
    NAMES.write_text(json.dumps({**aliases(), plain(name): found[0]['id']}, ensure_ascii=False, indent=1), encoding='utf-8')
    return found


def find_output(wanted):
    """As saídas que podem ser a pedida: uma só quando não há dúvida."""
    options = [item for item in outputs() if item['connected']]
    words = plain(wanted)
    for name, identity in aliases().items():
        if name and (name in words or words and words in name):
            chosen = [item for item in options if item['id'] == identity]
            if chosen:
                return chosen
    if words in ('outra', 'a outra', 'outra saida'):
        others = [item for item in options if not item['current']]
        return others
    exact = [item for item in options if words and words in plain(item['title'])]
    if exact:
        return exact
    for said, system in KINDS:
        if re.search(said, words):
            chosen = [item for item in options if re.search(system, plain(item['title'] + ' ' + item['port'] + ' ' + item['type']))]
            if len(chosen) > 1 and re.search(r'home ?theat|\bp ?2\b|linha|receiver', words):
                line = [item for item in chosen if re.search(r'lineout|line out|linha', plain(item['port'] + ' ' + item['title']))]
                chosen = line or [item for item in chosen if not re.search(r'usb|headset|wireless', plain(item['card'] + item['title']))] or chosen
            if chosen:
                return chosen
    useful = [word for word in words.split() if (len(word) > 2 or word == 'p2') and word not in ('som', 'audio', 'saida', 'para', 'placa', 'mae')]
    return [item for item in options if useful and any(word in plain(item['title']) for word in useful)]


def private(sink):
    """O som desta saída só chega ao ouvido da pessoa? Na caixa de som, o microfone também escuta o Ultron."""
    sink = sink or pactl('get-default-sink')
    item = next((item for item in pactl('list', 'sinks', data=True) if item['name'] == sink), None) or {}
    details = item.get('properties') or {}
    port = next((port for port in item.get('ports') or [] if port['name'] == item.get('active_port')), {})
    words = ' '.join(str(part) for part in (item.get('description'), details.get('device.form_factor'), details.get('device.product.name'), port.get('type'),
                                             port.get('name'), port.get('description')))
    return bool(re.search(r'head(set|phones?)|fones? de|earbud|airpods|buds|hands-free|\bg ?733\b', words, re.I))


def ready(item):
    """Deixa a saída pronta para receber som, ligando a placa e a porta dela se for preciso."""
    if item['card'] and not item['sink']:
        profile = max(item['profiles'], key=lambda name: item['priority'].get(name, 0))
        pactl('set-card-profile', item['card'], profile)
        for _ in range(20):
            again = next((other for other in outputs() if other['id'] == item['id']), item)
            if again['sink']:
                item = again
                break
            time.sleep(.1)
    if not item['sink']:
        raise RuntimeError('Essa saída não apareceu no sistema.')
    if item['port']:
        pactl('set-sink-port', item['sink'], item['port'])
    return item


def use_output(item):
    item = ready(item)
    pactl('set-default-sink', item['sink'])
    for stream in pactl('list', 'sink-inputs', data=True):  # o que já está tocando vai junto
        try:
            pactl('move-sink-input', str(stream['index']), item['sink'])
        except RuntimeError:
            pass
    return item


def volume(level=None, change=None, mute=None):
    sink = '@DEFAULT_SINK@'
    if mute is not None:
        pactl('set-sink-mute', sink, mute if isinstance(mute, str) else str(int(mute)))
        return
    current = [int(value) for value in re.findall(r'(\d+)%', pactl('get-sink-volume', sink))]
    target = max(0, min(100, level if level is not None else (current[0] if current else 50) + change))
    pactl('set-sink-volume', sink, f'{target}%')
    if target:
        pactl('set-sink-mute', sink, '0')
    return target
