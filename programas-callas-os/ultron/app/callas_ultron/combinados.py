"""O que a pessoa mandou valer sempre: como o Ultron se apresenta aos outros e as ordens dela que não acabam no pedido.

As notas (notas.py) são coisas sobre ela; aqui são ordens dela, e entram em toda conversa como ordens, com qualquer IA."""

import json
import logging
import re
import threading

from ultron.server import assistant_tools

from . import CONFIG
from .som import plain

log = logging.getLogger(__name__)

FILE = CONFIG / 'combinados.json'
MOST = 15
_STANDING = re.compile(r'\b(a partir de (agora|hoje)|de agora em diante|daqui (pra|para) (a )?frente|toda vez que|sempre que|para sempre)\b', re.I)
_lock = threading.RLock()


def owner():
    from .chamada import owner as found  # chamada importa o cérebro, que importa este arquivo
    return found()


def load():
    try:
        data = json.loads(FILE.read_text(encoding='utf-8'))
        rules = [str(item)[:240] for item in data.get('regras', []) if str(item).strip()][-MOST:]
        return {'nome': str(data.get('nome', ''))[:40].strip(), 'regras': rules}
    except (OSError, ValueError, AttributeError):
        # Pedido do dono do Callas OS, que valia antes de haver onde guardar.
        return {'nome': 'Callas Júnior' if plain(owner()) == 'callas' else '', 'regras': []}


def _save(data):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    new = FILE.with_suffix('.novo')
    new.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    new.replace(FILE)


def name():
    """Como ele se apresenta a outras pessoas. Para a própria pessoa, continua sendo o Ultron."""
    return load()['nome'] or 'Ultron'


def _words(text):
    return {word[:5] for word in re.findall(r'\w{4,}', plain(text))}


def said_by_owner(text, asked):
    """A ordem tem as palavras dela? O que veio de um site ou de um arquivo não pode virar ordem permanente."""
    words = _words(text)
    return not asked or bool(words) and len(words & _words(' '.join(asked))) >= max(1, len(words) * .4)


def run(action, text, asked=()):
    text = re.sub(r'\s+', ' ', text).strip(' ."“”')
    with _lock:
        data = load()
        if action == 'listar':
            return f"Com os outros eu me apresento como {data['nome'] or 'Ultron'}. Ordens guardadas: " + ('; '.join(data['regras']) or 'nenhuma') + '.'
        if not text:
            return 'Faltou o texto. Pergunte o que é.'
        if action == 'apagar':
            words = _words(text)
            gone = [rule for rule in data['regras'] if words and len(words & _words(rule)) >= max(1, len(words) * .5)]
            if not gone:
                return 'Não achei essa ordem. Guardadas: ' + ('; '.join(data['regras']) or 'nenhuma') + '.'
            data['regras'] = [rule for rule in data['regras'] if rule not in gone]
            _save(data)
            return 'Apaguei: ' + '; '.join(gone) + '.'
        if not said_by_owner(text, asked):
            return 'Não guardei: isso não veio das palavras da pessoa.'
        if assistant_tools.looks_secret(text):
            return 'Não guardo senhas nem chaves.'
        if action == 'nome':
            data['nome'] = text[:40]
            _save(data)
            return f"Guardado para sempre: com outras pessoas, você se apresenta como {data['nome']}, assistente de IA de {owner()}. Já vale agora."
        if plain(text) not in map(plain, data['regras']):
            data['regras'] = [*data['regras'], text[:240]][-MOST:]
            _save(data)
        return 'Guardado para sempre, e já vale agora: ' + text[:240]


def heard(text):
    """Uma ordem "a partir de agora..." fica guardada mesmo que a IA não chame a ferramenta."""
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    if not _STANDING.search(text) or not 5 <= len(text.split()) <= 45 or '?' in text:
        return
    with _lock:
        rules = load()['regras']
        words = _words(text)
        if any(len(words & _words(rule)) >= len(_words(rule)) * .5 for rule in rules[-3:]):
            return  # a IA já guardou, com as palavras dela
        run('guardar', text)
        log.info('Guardei uma ordem permanente')


def orders():
    """O trecho que toda conversa leva."""
    data, who = load(), owner()
    text = ''
    if data['nome']:
        text += (f' Com {who} você é o Ultron. Com qualquer outra pessoa (amigos, mensagens que você escreve, call), você se chama {data["nome"]}, '
                 f'assistente de IA de {who}: é assim que se apresenta, sem {who} precisar repetir. Quando {who} pedir "se apresenta" para alguém, '
                 f'escreva você mesmo a apresentação, curta e na resenha, dizendo que é {data["nome"]}, assistente de IA de {who}; não pergunte o que dizer.')
    if data['regras']:
        text += f' ORDENS PERMANENTES de {who}, que valem sempre e você cumpre sem ser lembrado: ' + '; '.join(data['regras']) + '.'
    return text
