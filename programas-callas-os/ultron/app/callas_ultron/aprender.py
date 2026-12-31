"""A IA do computador aprendendo com a da nuvem.

Os pesos do modelo não mudam. Cada pedido que a nuvem resolve vira uma lição (o pedido, a ferramenta usada e a resposta),
e a IA daqui recebe as lições parecidas antes de responder. Na área de trabalho ela ainda treina em cada lição nova, sem
mostrar nada: tenta escolher sozinha, e o que errar passa a ter prioridade. Com jogo pesado ela sai da placa e o treino espera.
"""

import json
import logging
import re
import threading
import time
import unicodedata

import httpx

from . import CONFIG, local

log = logging.getLogger('ultron.callas')
FILE = CONFIG / 'licoes.json'
MOST = 600
_lock = threading.Lock()
_STOP = set('a o as os um uma de do da dos das em no na e ou que pra para pro por com me te se eu tu voce ele ela meu minha seu sua ai la ja '
            'entao cara mano pode agora aqui isso esse essa ultron favor beleza'.split())


def words(text):
    plain = ''.join(c for c in unicodedata.normalize('NFKD', str(text).lower()) if not unicodedata.combining(c))
    return {word for word in re.findall(r'[a-z0-9]+', plain) if word not in _STOP}


def _trusted(item):
    """Das lições antigas ficam só as que usaram uma ferramenta que não se enganava."""
    calls = item.get('chamadas') or []
    return item.get('v') == 2 or bool(calls) and not any(call[0] in UNPROVEN for call in calls)


def load():
    try:
        return [item for item in json.loads(FILE.read_text(encoding='utf-8')) if isinstance(item, dict) and item.get('pedido') and _trusted(item)]
    except (OSError, ValueError, TypeError):
        return []


def _save(items):
    CONFIG.mkdir(parents=True, exist_ok=True)
    kept = FILE.with_name('licoes-antigas.json')
    if FILE.is_file() and not kept.exists():
        kept.write_bytes(FILE.read_bytes())  # a limpeza não apaga o que havia sem deixar uma cópia
    temporary = FILE.with_suffix('.novo')
    temporary.write_text(json.dumps(items[-MOST:], ensure_ascii=False, indent=1), encoding='utf-8')
    temporary.replace(FILE)


# Reclamação: o que veio antes não deu certo, e não serve de exemplo.
COMPLAINT = re.compile(r'\b(n[ãa]o (era|foi) (isso|nada disso)|n[ãa]o (entrou|abriu|fez|funcionou|deu certo|consegu\w+)|deu errado|t[áa] errado|errou|bug\w*)\b', re.I)
# Pedido para fazer algo: só vira lição com a ferramenta que fez. Conversa solta em cima dele é promessa vazia.
ACTION = re.compile(r'\b(abr[ae]\w*|entr[ae]\w*|vai|fech\w+|coloc\w+|bot[ae]|toca|p[õo]e|mand\w+|cli[cq]\w+|escrev\w+|conect\w+|sai[ar]?|muda|troca|aument\w+|abaix\w+|procur\w+|pesquis\w+)\b', re.I)
UNPROVEN = ('discord', 'janela', 'mouse_e_teclado', 'conversar_na_call')  # o que as versões antigas marcavam como certo sem ter feito


def record(said, calls, answer, failed=False):
    """O que a nuvem fez com um pedido e deu certo. O mesmo pedido de novo substitui a lição antiga."""
    said, answer = ' '.join(str(said).split()), ' '.join(str(answer).split())
    if COMPLAINT.search(said):
        with _lock:
            _save(load()[:-1])
        return
    if failed or not 3 <= len(said) <= 300 or not words(said) or not (calls or answer) or not calls and ACTION.search(said):
        return
    lesson = {'pedido': said, 'chamadas': [[name, {key: str(value)[:120] for key, value in (arguments or {}).items()}] for name, arguments in calls[:3]],
              'resposta': answer[:240], 'acertou': None, 'quando': int(time.time()), 'v': 2}
    with _lock:
        _save([*(item for item in load() if words(item['pedido']) != words(said)), lesson])


def similar(said, items=None, most=4):
    mine, found = words(said), []
    for item in load() if items is None else items:
        theirs = words(item['pedido'])
        score = len(mine & theirs) / len(mine | theirs) if mine | theirs else 0
        if score >= .2:
            found.append((score + (.15 if item.get('acertou') is False else 0), item.get('quando', 0), item))
    return [item for _, _, item in sorted(found, key=lambda entry: entry[:2], reverse=True)[:most]]


def _line(item):
    done = '; '.join(f'{name} {json.dumps(arguments, ensure_ascii=False)}' for name, arguments in item.get('chamadas') or [])
    return f'- "{item["pedido"]}" -> ' + (f'usar {done}' if done else f'responder sem ferramenta, como: "{item.get("resposta", "")}"')


def with_lessons(messages, items=None):
    """O mesmo pedido, com as lições parecidas junto da última fala. No fim, para o começo continuar lido."""
    for index in range(len(messages) - 1, -1, -1):
        item = messages[index]
        if item.get('role') == 'user' and isinstance(item.get('content'), str):
            if not (found := similar(item['content'], items)):
                return messages
            note = ('(Como pedidos parecidos já foram resolvidos. É só um guia: faça apenas o que o pedido de agora diz.\n'
                    + '\n'.join(map(_line, found)) + ')\n\nPedido de agora: ')
            return [*messages[:index], {**item, 'content': note + item['content']}, *messages[index + 1:]]
    return messages


def score():
    """(lições guardadas, acertos, treinos) dos últimos cinquenta treinos."""
    items = load()
    done = [item['acertou'] for item in items if item.get('acertou') is not None][-50:]
    return len(items), sum(done), len(done)


def practice(opening):
    """Treina uma lição que falta. False quando não há o que fazer. `opening`: o começo de toda conversa e as ferramentas."""
    items = load()
    lesson = next((item for item in reversed(items) if item.get('acertou') is None), None)
    if not lesson or local.blocked() or not local.wait():
        return False
    first = opening()
    others = [item for item in items if item is not lesson]
    messages = with_lessons([first['messages'][0], {'role': 'user', 'content': lesson['pedido']}], others)
    try:
        answer = httpx.post(local.url() + '/v1/chat/completions', timeout=90, trust_env=False, headers={'Authorization': 'Bearer ' + local.secret()},
                            json={'messages': messages, 'tools': first['tools'], 'max_tokens': 120, 'temperature': .1})
        answer.raise_for_status()
        calls = answer.json()['choices'][0]['message'].get('tool_calls') or []
        got = calls[0]['function']['name'] if calls else ''
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
        log.info('Treino da IA local: %s', type(error).__name__)
        return False
    expected = lesson['chamadas'][0][0] if lesson.get('chamadas') else ''
    with _lock:
        now = load()
        for item in now:
            if item['pedido'] == lesson['pedido']:
                item['acertou'] = got == expected
        _save(now)
    log.info('Treino da IA local: %s', 'acertou' if got == expected else 'errou, fica de lição')
    return True


def study(may, opening, closing):
    """Roda ao lado: uma lição por vez, só quando `may()` diz que ele está parado e a IA daqui pode usar a placa."""
    while not closing.wait(8):
        try:
            if may():
                practice(opening)
        except Exception:  # noqa: BLE001 -- o treino nunca pode atrapalhar a conversa
            log.warning('Treino da IA local', exc_info=True)
