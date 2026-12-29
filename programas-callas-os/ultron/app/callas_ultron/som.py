"""Som do Ultron: microfone, fala e troca da saída, pelos comandos do PipeWire e do PulseAudio."""

import json
import re
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

import numpy as np

from . import CONFIG

NAMES = CONFIG / 'saidas-de-som.json'  # apelidos que a pessoa deu ("home theater")


class Microphone:
    """O microfone padrão do sistema, com a mesma leitura que o OpenUltron espera."""

    def __init__(self, rate=16000):
        self.process = subprocess.Popen(
            ['parec', '--raw', '--format=s16le', '--channels=1', f'--rate={rate}', '--latency-msec=60',
             '--client-name=Ultron', '--stream-name=Ouvindo'],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.process.terminate()
        self.process.wait()

    def read(self, count):
        data = self.process.stdout.read(count * 2)
        if len(data) < count * 2:
            raise OSError('O microfone parou de responder.')
        return np.frombuffer(data, np.int16).reshape(-1, 1), False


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


def playing():
    """[(número, nome)] de cada programa que tem som aberto agora, sem a fala do Ultron."""
    found = []
    for stream in pactl('list', 'sink-inputs', data=True):
        info = stream.get('properties', {})
        names = [info.get(key, '') for key in ('application.name', 'application.process.binary', 'media.name', 'node.name', 'application.id')]
        if info.get('application.name') != 'Ultron':
            found.append((str(stream['index']), [name for name in names if name]))
    return found


def streams_of(program):
    words = plain(re.sub(r'^(o|a|os|as) ', '', program.strip(), flags=re.I))
    return [(number, names) for number, names in playing() if words and any(
        re.search(rf'\b{re.escape(words)}', plain(name)) for name in names)]


def move_program(program, item):
    """Só o som de um programa muda de lugar; o resto continua onde está."""
    streams = streams_of(program)
    if streams:
        item = ready(item)
        for number, _ in streams:
            pactl('move-sink-input', number, item['sink'])
    return bool(streams)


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
