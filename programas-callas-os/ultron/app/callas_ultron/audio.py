"""O som do PC em conversa normal: entende o pedido pela intenção (que programa, para onde, de quem é o volume) e faz.
O que não for claro fica para a IA, que recebe a situação do som junto com a pergunta."""

import json
import os
import re
import time
from pathlib import Path

from . import som
from .som import pactl, plain

app = None        # o motor: voz do Ultron, microfone e avisos
windows = None    # função que devolve as janelas abertas, da frente para trás
known = lambda text: ''  # noqa: E731 -- programa instalado citado na frase
LAST = {'programa': '', 'quando': 0.0, 'volume': None}
PENDING = {}      # programa -> (saída, até quando): muda assim que ele tocar

FONE = r'\b(fones?|headsets?|headphones?|auricular\w*|g ?733|logitech)\b'
CAIXA = (r'\b(p ?2|pe dois|p dois|home\w*|rome (theater|teatro)\w*|(alto|auto) ?falantes?|caix(a|as|inha|inhas)( de som)?|receiver|line ?out|'
         r'placa mae|speakers?)\b')
TELA = r'\b(monitor|hdmi|display ?port|tv|televisao)\b'
OUTRA = r'\boutr[oa]s?\b( (som|saida|lugar|lado|dispositivo|aparelho|audio|canto))?'


# --- saídas ----------------------------------------------------------------------

def kind(item):
    """'fone', 'caixa', 'tela' ou 'microfone' (a saída de escuta que alguns microfones USB têm)."""
    text = plain(item['title'] + ' ' + item['card'] + ' ' + item['port'] + ' ' + item['type'])
    if re.search(r'fifine|ampligame|microphone|microfone|\bmic\b', text):
        return 'microfone'
    if re.search(r'hdmi|display ?port', text):
        return 'tela'
    if re.search(r'headset|g ?733|\bfone|bluez|earbuds|buds', text) or (
            re.search(r'\busb\b', text) and not re.search(r'speaker bar|soundbar|generic usb audio', text)):  # este último é o som da placa-mãe
        return 'fone'
    return 'caixa'


def best(items):
    """Entre saídas do mesmo tipo: a que está em uso, depois a de linha, depois as outras."""
    order = {'lineout': 0, 'line out': 0, 'speaker': 1}
    return min(items, key=lambda item: (not item['current'], min((rank for word, rank in order.items() if word in plain(
        item['port'] + ' ' + item['title'])), default=2))) if items else None


def where(text, avoid=''):
    """A saída de que a frase fala, ou None. avoid é a saída atual, para "o outro som"."""
    options = [item for item in som.outputs() if item['connected']]
    for name, identity in som.aliases().items():
        if name and re.search(rf'\b{re.escape(name)}\b', text):
            return next((item for item in options if item['id'] == identity), None)
    for pattern, wanted in ((CAIXA, 'caixa'), (FONE, 'fone'), (TELA, 'tela')):
        if re.search(pattern, text):
            return best([item for item in options if kind(item) == wanted])
    if re.search(OUTRA, text):
        return other(options, avoid)
    return None


def other(options=None, avoid=''):
    """Do fone para a caixa e da caixa para o fone; a do monitor só quando não há mais nada."""
    options = options or [item for item in som.outputs() if item['connected']]
    now = next((item for item in options if item['sink'] and item['sink'] == avoid or not avoid and item['current']), None)
    rest = [item for item in options if item is not now]
    order = ['caixa', 'fone', 'tela', 'microfone'] if not now or kind(now) != 'caixa' else ['fone', 'tela', 'microfone', 'caixa']
    for wanted in order:
        if found := best([item for item in rest if kind(item) == wanted]):
            return found
    return None


def called(item):
    """Como ele diz o nome da saída em voz alta."""
    name = re.sub(r'\(plugged in\)', '', item['title'])
    product = re.search(r'\(([^()]+)\)\s*$', name)
    match kind(item):
        case 'fone':
            product = re.sub(r'\b(gaming|wireless|headset|usb|audio|analog|stereo)\b', '', product[1] if product else name, flags=re.I)
            return 'fone ' + ' '.join(product.split()) if product.strip() else 'fone'
        case 'caixa':
            return 'alto-falante, na saída P2' if item['card'] else name
        case 'tela':
            return 'som do monitor'
    return name


def to(item):
    name = called(item)
    return ('na ' if name.startswith(('saída', 'caixa')) else 'no ') + name


# --- programas com som ----------------------------------------------------------------

_DULL = {'audio', 'som', 'stream', 'playback', 'webrtc', 'voiceengine', 'engine', 'plug', 'alsa', 'pulse', 'pulseaudio', 'pipewire', 'media',
         'output', 'saida', 'fone', 'home', 'music', 'player', 'the', 'bin', 'usr', 'lib', 'opt', 'share', 'electron', 'chromium', 'app', 'resources',
         'wine64', 'preloader', 'volume', 'monitor', 'system', 'sistema', 'callas', 'asar', 'python3', 'python', 'sink', 'linux', 'input'}
_BROWSER = r'brave|firefox|chrome|chromium|vivaldi|opera|edge|zen|librewolf|floorp'
_HEARD = {'breve': 'brave', 'bravo': 'brave', 'brasil': 'brave', 'breivi': 'brave', 'braive': 'brave', 'spotfy': 'spotify', 'espotifai': 'spotify',
          'spotifai': 'spotify', 'discorde': 'discord', 'discordia': 'discord', 'stim': 'steam', 'estim': 'steam'}


def streams(which='sink-inputs'):
    """Cada programa que tem som aberto agora (ou, em source-outputs, que usa o microfone), menos o Ultron."""
    found = []
    for stream in pactl('list', which, data=True):
        info = stream.get('properties') or {}
        title, binary = info.get('application.name', ''), info.get('application.process.binary', '')
        if 'Ultron' in (title, info.get('node.name')) or not title and not binary or 'ultron_' in info.get('media.name', ''):
            continue
        names = [title, binary, info.get('application.id', ''), info.get('pipewire.access.portal.app_id', '')]
        pid = info.get('application.process.id', '')
        try:  # programas feitos em Electron se apresentam todos com o mesmo nome
            names += [part for argument in Path(f'/proc/{int(pid)}/cmdline').read_bytes().split(b'\0')[:2]
                      if not argument.startswith(b'-') for part in argument.decode('utf-8', 'replace').split('/')[-3:]]
        except (OSError, ValueError):
            pass
        keys = {word for name in names for word in plain(re.sub(r'\.(exe|asar|desktop|com|org|bin)\b', ' ', name)).split()
                if len(word) > 2 and word not in _DULL}
        label = title if title and set(plain(title).split()) - _DULL else binary or title
        volume = [int(channel['value_percent'].rstrip('%')) for channel in (stream.get('volume') or {}).values()]
        found.append(dict(id=str(stream['index']), label=re.sub(r'\.exe$', '', label[:1].upper() + label[1:]), names=[plain(name) for name in names if name],
                          keys=keys, pid=pid, volume=volume[0] if volume else 100, mute=bool(stream.get('mute')), sink=stream.get('sink'), source=stream.get('source')))
    return found


def mentioned(text, items):
    """Os sons do programa citado na frase."""
    words = set(text.split())
    chosen = [item for item in items if item['keys'] & words or any(len(name) > 3 and re.search(rf'\b{re.escape(name)}\b', text)
                                                                 and set(name.split()) - _DULL for name in item['names'])]
    if not chosen and re.search(r'\b(youtube|navegador|video|netflix|twitch|live|filme|serie)\b', text):
        chosen = [item for item in items if re.search(_BROWSER, ' '.join(item['names']))]
    if not chosen and re.search(r'\bmusicas?\b', text):
        chosen = [item for item in items if re.search(r'spotify|music|tidal|deezer|elisa|amarok|strawberry', ' '.join(item['names']))]
    return chosen


THIS = r'\b(ess[ea]|est[ea]|dess[ea]|dest[ea]|nesse|neste) (aplicativo|app|programa|negocio|jogo|janela|coisa|treco|aqui)|\b(ness[ea]|aqui) (jogo|janela)|\b(o|do) jogo\b'
HIS = r'\b(ele|ela|dele|dela|nele|nela)\b'


def in_front(items):
    """O som do programa que a pessoa está usando. Sem janela que combine, vale o único que está tocando."""
    for window in (windows() if windows else []):
        name = plain(f"{window.get('classe', '')} {window.get('arquivo', '')}")
        family = {str(window.get('pid', ''))}
        found = [item for item in items if item['keys'] & set(name.split()) or item['pid'] in family or parent_of(item['pid'], family)]
        if found:
            return found
        if window.get('ativa') and 'ultron' not in name and len(items) > 1:
            return []  # a janela da frente não tem som: melhor perguntar do que mexer em outra
    return items if len({item['label'] for item in items}) == 1 else []


def parent_of(pid, family):
    for _ in range(6):
        try:
            pid = re.search(r'^PPid:\s*(\d+)', Path(f'/proc/{int(pid)}/status').read_text(), re.M)[1]
        except (OSError, ValueError, TypeError):
            return False
        if pid in family:
            return True
        if pid in ('0', '1'):
            return False
    return False


def target(text, items):
    """(nome, sons) do programa de que se fala: pelo nome, "esse aqui" ou "ele"."""
    if found := mentioned(text, items):
        return found[0]['label'], found
    if name := known(text):
        return name, []
    if re.search(THIS, text):
        found = in_front(items)
        return (found[0]['label'], found) if found else ('?', [])
    if re.search(HIS, text):
        if recent() and (found := [item for item in items if item['label'] == LAST['programa']]):
            return LAST['programa'], found
        found = in_front(items)
        return (found[0]['label'], found) if found else ('?', [])
    return '', []


def recent():
    return LAST['programa'] if time.time() - LAST['quando'] < 900 else ''


def remember(name):
    LAST.update(programa=name, quando=time.time())


# --- fazer --------------------------------------------------------------------------------

def move(name, found, item):
    remember(name)
    if not found:
        PENDING[name] = item['id'], time.time() + 1800
        return f'{name} não está tocando nada agora. Assim que tocar, eu coloco {to(item)}.'
    PENDING.pop(name, None)
    item = som.ready(item)
    for stream in found:
        pactl('move-sink-input', stream['id'], item['sink'])
    return f'Pronto, {name} agora sai {to(item)}.'


def check_pending():
    """Chamado de tempos em tempos: põe no lugar pedido o programa que começou a tocar."""
    for name, (identity, limit) in list(PENDING.items()):
        found = mentioned(plain(name), streams())
        if found or time.time() > limit:
            PENDING.pop(name, None)
        item = next((item for item in som.outputs() if item['id'] == identity and item['connected']), None)
        if found and item:
            move(name, found, item)


def move_all(item):
    som.use_output(item)
    PENDING.clear()
    if app and app.s.get('saida_voz') and app.s['saida_voz'] != item['id']:
        app.set_voice_output('')  # a voz dele também sai de onde ninguém está ouvindo
    return f'Certo, todo o som agora sai {to(item)}.'


def voice_to(item):
    app.set_voice_output(item['id'])
    return f'Agora eu falo {to(item)}. Está me ouvindo?'


def voice_volume(change=0, level=None):
    before = int(app.s.get('voz_volume', 100))
    now = max(20, min(200, before + change if level is None else level))
    app.set_voice_volume(now)
    LAST['volume'] = '', change, time.time()
    if now == before:
        return 'Já estou no máximo. Se ainda estiver baixo, aumente o volume do PC.' if now == 200 else 'Mais baixo que isso ninguém me ouve.'
    return 'Assim está melhor?' if change else f'Minha voz está em {now}%.'


def program_volume(name, found, change=0, level=None, mute=None):
    if name == '?':
        return 'Não consegui saber de qual programa você fala. Me diga o nome dele.'
    remember(name)
    if not found:
        return f'{name} não está com som aberto agora.'
    LAST['volume'] = name, change, time.time()
    if mute is not None:
        for stream in found:
            pactl('set-sink-input-mute', stream['id'], str(int(mute)))
        return f'{name} sem som.' if mute else f'{name} com som de novo.'
    now = max(stream['volume'] for stream in found)
    goal = max(0, min(100, now + change if level is None else level))
    for stream in found:
        pactl('set-sink-input-volume', stream['id'], f'{goal}%')
        pactl('set-sink-input-mute', stream['id'], '0')
    if goal == now == 100 and change > 0:
        return f'{name} já está no máximo.'
    return f'{name} em {goal}%.'


# --- microfone -------------------------------------------------------------------------------

def microphones():
    return [item for item in pactl('list', 'sources', data=True) if not item['name'].endswith('.monitor') and item['name'] != 'ultron_mic'
            and (item.get('properties') or {}).get('device.class') != 'monitor']


def mute_microphone(seconds=0):
    """Todos os microfones ligados: assim ninguém ouve, seja qual for o que cada programa usa. Só estes voltam depois."""
    names = [item['name'] for item in microphones() if not item.get('mute')]
    for name in names:
        pactl('set-source-mute', name, '1')
    before = app.s.get('mic_mudo') or {}
    app.set_muted({'fontes': sorted({*names, *before.get('fontes', [])}), 'volta': time.time() + seconds if seconds else 0})
    if seconds:
        return f'Microfone mudo por {length(seconds)}. Eu ligo de volta sozinho.'
    return 'Microfone mudo. Enquanto isso eu também não te ouço: para voltar, clique no microfone da minha janela ou escreva para mim.'


def unmute_microphone():
    present = {item['name']: item for item in microphones()}
    names = [name for name in (app.s.get('mic_mudo') or {}).get('fontes', []) if name in present]
    if not names:
        default = pactl('get-default-source')
        names = [name for name, item in present.items() if name == default or 'fifine' in plain(name + ' ' + item.get('description', ''))]
    for name in names:
        pactl('set-source-mute', name, '0')
    app.set_muted(None)
    return 'Microfone ligado.' if names else 'Não encontrei nenhum microfone.'


def program_microphone(name, found, mute):
    if not found:
        return f'{name} não está usando o microfone agora.'
    for stream in found:
        pactl('set-source-output-mute', stream['id'], str(int(mute)))
    return f'{name} não ouve mais o seu microfone. Eu continuo ouvindo.' if mute else f'{name} voltou a ouvir o seu microfone.'


_NUMBERS = {name: value for value, names in enumerate(('zero', 'um uma', 'dois duas', 'tres', 'quatro', 'cinco', 'seis', 'sete', 'oito', 'nove', 'dez',
                                                       'onze', 'doze')) for name in names.split()} | {
    'quinze': 15, 'vinte': 20, 'trinta': 30, 'quarenta': 40, 'cinquenta': 50, 'sessenta': 60}


def duration(text):
    """Segundos de "por uns 2 minutos", "meia hora", "um minuto e meio"."""
    if re.search(r'\bmeia hora\b', text):
        return 1800
    found = re.search(r'\b(\d{1,3}|' + '|'.join(_NUMBERS) + r') ?(segundo|seg|minuto|minutinho|min|hora)s?( e mei[oa])?\b', text)
    if not found:
        return 60 if re.search(r'\bminutinho\b', text) else 0
    unit = 1 if found[2].startswith('seg') else 3600 if found[2] == 'hora' else 60
    number = int(found[1]) if found[1].isdigit() else _NUMBERS[found[1]]
    return min(int((number + (.5 if found[3] else 0)) * unit), 12 * 3600)


def length(seconds):
    if seconds % 3600 == 0:
        return f'{seconds // 3600} hora' + 's' * (seconds > 3600)
    if seconds >= 60:
        minutes = seconds // 60
        return f'{minutes} minuto' + 's' * (minutes > 1) + (' e meio' if seconds % 60 == 30 else '')
    return f'{seconds} segundos'


# --- entender -----------------------------------------------------------------------------------

_UP = r'\b(aument\w+|sobe\w*|suba|levant\w+|mais alto|mais volume|mais forte)\b'
_DOWN = r'\b(abaix\w+|baixa|baixe|baixar|diminu\w+|reduz\w*|mais baixo|menos volume|menos alto)\b'
_VERY = r'\b(muito|tao|bem|meio|super|demais|bastante|mt)\b( \w+)? ?'
_MOVE = (r'\b(troc\w+|mud[ae]\w*|jog[aue]\w*|mand[ae]\w*|coloc\w+|coloque|poe|bot[ae]\w*|pass[ae]\w*|volt[ae]\w*|devolv\w+|transfer\w+|lev[ae]\w*|toc[ae]\w*|'
         r'toque|direcion\w+|sai[ar]?|quero|deix[ae]\w*)\b')
_MUTE = r'\b(muta\w*|mute|silenci\w+|desabilit\w+|desativ\w+|deslig\w+|cort[ae]\w*|fech[ae]\w*|emudec\w+)\b'
_UNMUTE = r'\b(desmut\w+|habilit\w+|ativ[ae]\w*|reativ\w+|lig[aue]\w*|relig\w+|abr[ae]\w*|volt[ae]\w*|devolv\w+)\b'
_NO_FONE = (r'\b(sem|tirei|tirando|larguei|guardei|descarregou|acabou a bateria do|nao (to|tou|estou|vou|quero|tenho|esta|ta)( mais)?( com| usar| usando| no| de)?|'
            r'nao (uso|usar|usando))( mais)?( o| os| meu| de| do| com o| com| usar o| usar)* (fones?|headset)( de ouvido)?\b')
_WITH_FONE = r'\b(to|tou|estou|voltei|coloquei|botei|peguei|pus|liguei)( \w+)?( com| pro| para)?( o| meu)* (fones?|headset)\b'
_DEAF = r'\bnao (to|tou|estou|consigo|da pra|ta dando pra|dou conta de)( \w+)? ?(te |lhe )?(ouvi\w+|escut\w+)( voce| tu| nada)?\b'
_VOICE = r'\b(tu|voce|ce|te|teu|tua|comigo|fala|fale|falar|falando|responde|responda|responder|voz|seu volume)\b'
AUDIO = (r'\b(som|sons|audio|volume|saida|fones?|headset|home|p ?2|caixas?|falantes?|microfone|mic|mut\w+|alto|baixo|baixinho|ouvindo|escutando|ouvir|'
         r'por cento|abaix\w+|aument\w+|desmut\w+|silenci\w+|spotify|youtube|musica|video)\b')


def without_refused(text):
    """"Não é no P2, é no meu fone": sobra só o lugar que a pessoa quer."""
    for refused, wanted in ((CAIXA + '|' + TELA, FONE), (FONE, CAIXA + '|' + TELA)):
        found = re.search(r'\b(nao (e|eh|era|quero|fal\w+|sai\w*|precisa|to falando|bot\w+|coloc\w+)|em vez d[eoa]|inves d[eoa]|tir\w+ d[oa])\b((?! e? ?(sim|mas) ).){0,45}?(' + refused + ')', text)
        rest = found and text[:found.start()] + ' ' + text[found.end():]
        if rest and re.search(wanted, rest):
            return ' '.join(rest.split())
    return text


def understand(said):
    """A resposta depois de fazer o que foi pedido, ou None quando a frase não é claramente sobre som."""
    text = ' '.join(_HEARD.get(word, word) for word in plain(said.replace('%', ' por cento ')).split())
    if not re.search(AUDIO, text) or len(text.split()) > 45:
        return more(text)
    text = without_refused(text)
    if re.search(r'\b(depois|pesquis\w+|procur\w+|que horas|instal\w+|comando|bug|erro)\b|\be (abr[ae]|fech[ae])\b', text):
        return None
    if re.match(r'(qual|quais|quanto|onde|como|por que|porque|quem|o que|sera)\b', text) and not re.search(_DEAF, text):
        return None  # uma pergunta: a IA responde, com a situação do som na mão
    return about_microphone(text) or about_voice(text) or about_headset(text) or about_volume(text) or about_output(text)


def asked(name, requests):
    """A pessoa pediu isso agora? Um comentário ("agora sim", "estou ouvindo") não é pedido, mesmo que a IA ache que é."""
    said = [' '.join(_HEARD.get(word, word) for word in plain(str(item).replace('%', ' por cento ')).split()) for item in requests]
    if len(said) > 1 and len(said[-1].split()) > 4:
        said = said[-1:]  # só uma resposta curta ("sim, nele") continua o pedido anterior
    for text in said:
        if name in ('trocar_saida_de_som', 'mover_som_de_programa', 'saida_da_voz'):
            if re.search('|'.join((FONE, CAIXA, TELA, _DEAF)), text) or re.search(_MOVE, text) and re.search(AUDIO + '|' + OUTRA, text):
                return True
        elif name == 'volume':
            if louder(text) or level_in(text) is not None or re.search(r'\b(volume|som|sons|audio|mudo|mais|menos)\b|' + _MUTE + '|' + _UNMUTE, text):
                return True
        elif re.search(r'\b(microfones?|mic|fifine|ampli ?game|me (ouv|escut)\w+)\b|' + _MUTE + '|' + _UNMUTE, text):
            return True
    return False


def about_microphone(text):
    if not re.search(r'\b(microfones?|mic|fifine|ampli ?game)\b', text):
        return None
    off, on = re.search(_MUTE, text), re.search(_UNMUTE, text)
    if not off and not on:
        return None
    seconds = duration(text)
    if on and not off and seconds:
        return None  # "liga daqui a 2 minutos"
    using = streams('source-outputs')
    if found := mentioned(text, using):
        return program_microphone(found[0]['label'], found, bool(off))
    if name := known(text):
        return program_microphone(name, [], bool(off))
    return mute_microphone(seconds) if off else unmute_microphone()


def louder(text):
    """1 para subir, -1 para descer, 0 quando a frase não fala de volume."""
    if re.search(_UP, text):
        return 1
    if re.search(_DOWN, text):
        return -1
    if re.search(_VERY + r'(baix\w+)', text) or re.search(r'\bbaixinho\b', text):
        return 1
    if re.search(_VERY + r'(alt\w+|estour\w+)', text) or re.search(r'\b(gritando|estourando|alto demais)\b', text):
        return -1
    return 0


def level_in(text):
    found = re.search(r'\b(?:em|no|para|pra|pro|a|volume|deixa) (\d{1,3})\b(?! ?(?:minuto|segundo|hora|min\b))', text)
    return min(int(found[1]), 100) if found else 100 if re.search(r'\b(no|pro|ao) maximo\b', text) else 50 if re.search(r'\b(na|pela|pra) metade\b', text) else None


def about_voice(text):
    deaf = re.search(_DEAF, text) and re.search(r'\b(te|voce|tu|ultron)\b', text)
    # "seu volume" só é dele quando não vem um programa depois ("abaixa o volume do Discord").
    if not deaf and not re.search(_VOICE, text):
        return None
    rest = re.sub(_NO_FONE, ' ', text)  # em "tô sem fone, fala pelo outro som", o fone não é o destino
    without = rest != text
    if not deaf and mentioned(rest, streams()):
        return None
    now = app.voice_sink() or pactl('get-default-sink')
    speak = deaf or re.search(r'\b(fala|fale|falar|responde|responda|responder|voz)\b', text)
    place = where(rest, now) if speak else None
    if place is None and speak and re.search(r'\b(saida|som) (do sistema|normal|padrao)\b', text):
        app.set_voice_output('')
        return 'Certo, volto a falar pela saída do sistema.'
    if place:
        return voice_to(place)
    change = louder(rest)
    about = re.search(r'\b(teu|tua|tu|voce|ce|voz|fala|fale|falando|seu volume)\b', rest)
    if about and (change or level_in(rest) is not None) and re.search(r'\b(volume|voz|fal\w+|alto|baix\w+)\b', rest):
        return voice_volume(change * 30, level_in(rest))
    if deaf or without and speak:
        place = other(avoid=now) if not without else where('alto falante') or other(avoid=now)
        return voice_to(place) if place else 'Só encontrei uma saída de som. Vou aumentar a minha voz. ' + voice_volume(40)
    return None


def about_headset(text):
    without = re.search(_NO_FONE, text)
    if not without and not re.search(_WITH_FONE, text):
        return None
    rest = re.sub(_NO_FONE + '|' + _WITH_FONE, ' ', text)
    if re.search(_MOVE, rest) and where(rest) and target(rest, streams())[0]:
        return None  # "tô sem o fone, joga o Brave no home": é só o Brave
    place = where('alto falante') or where('monitor') if without else where('fone')
    if not place:
        return 'Não encontrei outra saída de som ligada.' if without else 'Não encontrei o seu fone no sistema. Ele está ligado?'
    return move_all(place)


def about_volume(text):
    change, level = louder(text), level_in(text)
    off, on = re.search(_MUTE, text), re.search(r'\b(desmut\w+|devolv\w+ o som|volta o som|liga o som)\b', text)
    if not (change or off or on or level is not None and re.search('volume|por cento', text)) or re.search(r'\bbloque', text):
        return None
    name, found = target(text, streams())
    if not name or (off and not on and not re.search(r'\b(muta\w*|mute|silenci\w+|emudec\w+|som|audio)\b', text)):
        return None  # sem programa é o volume do PC; "desliga o Discord" é fechar, não calar
    if on or off:
        return program_volume(name, found, mute=not on)
    if change and found and not re.search(_UP + '|' + _DOWN, text):
        change *= 2  # "está muito alto" pede uma diferença que se ouça
    return program_volume(name, found, change * 20, level)


ALL = r'\b(tudo|todo|toda|todos|pc|computador|sistema|inteiro|geral)\b'
WHICH = 'O som de qual programa eu mudo? Se for o do computador inteiro, diga: todo o som.'


def everything(requests):
    """A pessoa pediu para mudar o som do computador inteiro? Vale a fala de agora e, se ela só completou o pedido, a anterior."""
    said = [' '.join(_HEARD.get(word, word) for word in plain(str(item)).split()) for item in requests][-2:]
    if len(said) > 1 and len(said[-1].split()) > 4:
        said = said[-1:]
    return any(re.search(ALL + '|' + _NO_FONE + '|' + _DEAF, text) for text in said)


def about_output(text):
    if not re.search(_MOVE, text) and not re.search(r'\bsaida\b', text):
        return None
    tail = re.split(r'\b(?:para|pra|pro|pras|pros|pelo|pela|no|na|nos|nas|em)\b', text)
    place = next((found for part in reversed(tail[1:]) if (found := where(part))), None)
    if place is None:
        return None
    # O destino não pode ser confundido com o programa: "joga o Brave no monitor".
    name, found = target(re.sub('|'.join((FONE, CAIXA, TELA)), ' ', text), streams())
    if name == '?':
        return 'Não consegui saber de qual programa você fala. Me diga o nome dele.'
    if not name and re.search(r'\b(de volta|volta|devolve)\b', text) and recent() and not re.search(r'\b(tudo|todo|pc|computador|sistema)\b', text):
        name = recent()
        found = mentioned(plain(name), streams())
    if name:
        return move(name, found, place)
    if re.search(ALL, text):
        return move_all(place)
    if re.search(r'\b(som|audio|saida|entrada|volta)\b', text):
        return WHICH  # "troca o áudio" não diz de quê
    return None


def more(text):
    """"Mais", "mais um pouco", "menos": repete no último programa mexido."""
    found = re.fullmatch(r'(mais|menos|aumenta|abaixa)( ainda)?( mais)?( um)?( pouco| pouquinho)?', text)
    if not found or not LAST['volume'] or time.time() - LAST['volume'][2] > 120:
        return None
    name, change, _ = LAST['volume']
    if not change:
        return None
    step = {'aumenta': 20, 'abaixa': -20, 'mais': 20 if change > 0 else -20, 'menos': -20 if change > 0 else 20}[found[1]]
    return program_volume(name, mentioned(plain(name), streams()), step) if name else voice_volume(step + step // 2)


def situation(said):
    """Como está o som agora, para a IA decidir com fatos."""
    if not re.search(AUDIO, plain(said)):
        return ''
    try:
        places = [{'nome': called(item), 'em_uso': item['current']} for item in som.outputs() if item['connected']]
        names = {item['index']: item for item in pactl('list', 'sinks', data=True)}
        programs = [{'programa': item['label'], 'volume': item['volume'], 'mudo': item['mute'],
                     'sai_por': (names.get(item['sink']) or {}).get('description', '')} for item in streams()]
        data = {'saidas': places, 'programas_com_som': programs, 'volume_da_minha_voz': app.s.get('voz_volume', 100),
                'microfone_mudo': bool(app.s.get('mic_mudo')), 'ultimo_programa_mexido': recent()}
        return ' Situação do som agora (dado): ' + json.dumps(data, ensure_ascii=False) + '.'
    except (OSError, RuntimeError, KeyError, ValueError):
        return ''


# --- janelas (KWin) -------------------------------------------------------------------------------

SCRIPT = '''const all = (workspace.stackingOrder || workspace.windowList()).filter(w => w.normalWindow && !w.minimized).reverse();
callDBus("br.com.callas.ultron", "/Ultron", "br.com.callas.ultron", "janelas", JSON.stringify(all.map(w => ({
  pid: w.pid, classe: String(w.resourceClass), arquivo: String(w.desktopFileName), ativa: w === workspace.activeWindow}))));
'''


class Windows:
    """Pergunta ao KWin quais janelas estão abertas. A resposta volta por D-Bus, na thread da janela."""

    def __init__(self):
        import threading
        self.answer, self.ready, self.turn = None, threading.Event(), threading.Lock()

    def receive(self, text):
        try:
            self.answer = json.loads(text)
        except ValueError:
            self.answer = None
        self.ready.set()

    def __call__(self):
        return self.ask(SCRIPT) or []

    def ask(self, script):
        with self.turn:
            return self._ask(script)

    def _ask(self, script):
        import subprocess
        import tempfile
        self.ready.clear()
        name = f'callas-ultron-{os.getpid()}'

        def kwin(path, interface, method, *arguments):
            return subprocess.run(['busctl', '--user', 'call', 'org.kde.KWin', path, interface, method, *arguments], capture_output=True, text=True,
                                  timeout=3).stdout
        try:
            with tempfile.NamedTemporaryFile('w', suffix='.js', prefix='ultron-') as file:
                file.write(script)
                file.flush()
                number = re.search(r'\d+', kwin('/Scripting', 'org.kde.kwin.Scripting', 'loadScript', 'ss', file.name, name) or '')
                if not number:
                    return None
                kwin(f'/Scripting/Script{number[0]}', 'org.kde.kwin.Script', 'run')
                self.ready.wait(1.5)
                kwin('/Scripting', 'org.kde.kwin.Scripting', 'unloadScript', 's', name)
        except (OSError, subprocess.SubprocessError):
            return None
        return self.answer if self.ready.is_set() else None
