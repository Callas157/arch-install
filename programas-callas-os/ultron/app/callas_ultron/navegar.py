"""Andar pelo Discord com o mouse, pelo nome. A lista que o Discord entrega à acessibilidade (acessivel.py) diz o que há e onde
está cada item; o Ultron leva o mouse até lá e clica. Nada é digitado para navegar, e a busca do Discord não é usada."""

import atexit
import collections
import contextlib
import json
import re
import subprocess
import threading
import time
from pathlib import Path

from . import controle, janelas

APP = re.compile(r'discord|vesktop|webcord|equibop|legcord', re.I)
KINDS = ('servidor', 'chat', 'call', 'pessoa')
USER = {'nome': ''}  # o nome de usuário da última conversa privada achada
CALLED = {'servidor': 'o servidor', 'chat': 'o chat', 'call': 'a call', 'pessoa': 'a conversa com'}


def _is_it(window):
    return bool(APP.search(f"{window.get('classe', '')} {window.get('arquivo', '')}"))


def window():
    return next((item for item in janelas.look()['janelas'] if _is_it(item)), None)


def in_front():
    return any(_is_it(item) and item.get('ativa') for item in janelas.look()['janelas'])


def focus(open_app, stopped):
    """Traz o Discord para a frente, abrindo se for preciso. RuntimeError quando não dá."""
    if not window():
        open_app()
        for _ in range(40):
            time.sleep(.5)
            if window():
                time.sleep(4)  # a janela aparece antes de o Discord terminar de carregar
                break
        else:
            raise RuntimeError('Não consegui abrir o Discord.')
    if stopped():
        raise RuntimeError('Parei.')
    if in_front():
        return
    janelas.act({'acao': 'trazer para frente', 'programa': window()['arquivo'] or window()['classe']})
    time.sleep(.5)
    if not in_front():
        raise RuntimeError('Não consegui deixar o Discord na frente, então não digitei nada.')


_STATUS = ['busctl', '--user', '--json=short']
_A11Y = ['org.a11y.Bus', '/org/a11y/bus', 'org.a11y.Status', 'IsEnabled']


LINGER = 25  # segundos ligada depois da última leitura: religar a cada uma obriga o Discord a remontar a lista, e a leitura falhava
_awake = {'users': 0, 'ours': False, 'timer': None}
_awake_lock = threading.Lock()


def _switch(on):
    subprocess.run(['busctl', '--user', 'set-property', *_A11Y, 'b', 'true' if on else 'false'], timeout=5, capture_output=True)


def _sleep_now():
    with _awake_lock:
        if _awake['ours'] and not _awake['users']:
            _awake['ours'] = False
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                _switch(False)


atexit.register(_sleep_now)


@contextlib.contextmanager
def awake():
    """A opção de acessibilidade ligada enquanto alguém lê, e um pouco depois. Duas leituras ao mesmo tempo não a desligam uma da outra."""
    with _awake_lock:
        if _awake['timer']:
            _awake['timer'].cancel()
        if not _awake['ours'] and not _awake['users']:
            was = json.loads(subprocess.run([*_STATUS, 'get-property', *_A11Y], capture_output=True, text=True, timeout=5).stdout)['data']
            if not was:
                _switch(True)
                _awake['ours'] = True
        _awake['users'] += 1
    try:
        yield
    finally:
        with _awake_lock:
            _awake['users'] -= 1
            if not _awake['users'] and _awake['ours']:
                _awake['timer'] = threading.Timer(LINGER, _sleep_now)
                _awake['timer'].daemon = True
                _awake['timer'].start()


def read(order):
    """Pede ao leitor de acessibilidade. {} quando não dá."""
    try:
        with awake():
            return _read(order)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return {}


def _read(order):
    try:
        done = subprocess.run(['/usr/bin/python3', '-I', str(Path(__file__).with_name('acessivel.py')), json.dumps(order)],
                              capture_output=True, text=True, timeout=40)
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return {}


def same_place(title):
    """O título sem o contador de avisos: "(3) @Zé - Discord" e "@Zé - Discord" são a mesma conversa."""
    return re.sub(r'^[\s•●*]*(\(\d+\+?\)[\s•●*]*)?', '', str(title or ''))


def title():
    return same_place((window() or {}).get('titulo', ''))


def written(where='campo'):
    """O que está escrito no campo ('campo') ou na caixa com o cursor ('foco'). None quando não dá para ler."""
    return read({'tipo': 'texto', 'de': where}).get('texto')


def reply_to(which, stopped, move):
    """Aciona "Responder" na mensagem pedida (autor ou um trecho; vazio é a última), levando o ponteiro até ela por um instante.
    Devolve a mensagem. RuntimeError quando não dá."""
    before = janelas.look()
    moved = False
    try:
        for _ in range(3):
            if stopped():
                raise RuntimeError('Parei.')
            found = read({'tipo': 'responder', 'nome': which, 'clicar': True})
            if found.get('clicado'):
                return found
            here = next((item for item in janelas.look()['janelas'] if _is_it(item) and item.get('ativa')), None)
            if 'caixa' not in found or not here:
                break
            x, y, width, height = found['caixa']
            middle = y + height / 2
            if not 60 <= middle <= here['altura'] - 90:
                raise RuntimeError('Essa mensagem não está na parte visível da conversa, então não respondi.')
            screens = before['monitores']
            left, top = min(item['x'] for item in screens), min(item['y'] for item in screens)
            wide = max(item['x'] + item['largura'] for item in screens) - left
            tall = max(item['y'] + item['altura'] for item in screens) - top
            move((here.get('cx', here['x']) + x + width / 2 - left) / wide, (here.get('cy', here['y']) + middle - top) / tall)
            moved = True
            time.sleep(.6)
        raise RuntimeError('Não consegui abrir o "Responder" dessa mensagem, então não escrevi nada.')
    finally:
        if moved:
            janelas.pointer_back(before, move)


def private():
    """Com quem é a conversa privada aberta, pelo título "@Apelido - Discord"; '' quando não é uma."""
    found = re.search(r'@(.+?)(?: [-|—] Discord.*)?$', title())
    return found[1].strip() if found else ''


WATCH = {'turn': 0}
MINUTES = 10


def stop_watching():
    WATCH['turn'] += 1


def watch(person, tell, every=7, minutes=MINUTES):
    """Fica de olho só na conversa com `person`, sem trazer o Discord para a frente, e conta o que ela responder."""
    stop_watching()
    turn = WATCH['turn']

    from .acessivel import plain

    def last():
        if private() != person:
            return None
        said = read({'tipo': 'mensagens'}).get('mensagens') or []
        return [(item['texto'], item['hora']) for item in said if plain(item['autor']) == plain(person)]

    def work():
        time.sleep(2)
        seen, limit = last(), time.monotonic() + minutes * 60
        while seen is not None and time.monotonic() < limit and WATCH['turn'] == turn:
            time.sleep(every)
            now = last()
            if now is None or WATCH['turn'] != turn:
                break  # ela mudou de conversa: aqui eu não sigo lendo
            # duas iguais no mesmo minuto contam duas
            if fresh := list((collections.Counter(now) - collections.Counter(seen)).elements()):
                tell(' '.join(text for text, _ in fresh)[:600])
            seen = list((collections.Counter(seen) | collections.Counter(now)).elements())
    threading.Thread(target=work, daemon=True, name='ultron-resposta').start()


def click_on(kind, name, stopped, mouse=False):
    """Aciona o item pelo nome. Primeiro sem ponteiro nenhum; com `mouse`, rola a lista, clica e devolve o ponteiro ao lugar.
    Devolve (nome achado, se precisou do mouse). RuntimeError sem clicar quando não dá."""
    last, before = None, None
    for turn in range(14):
        if stopped():
            raise RuntimeError('Parei.')
        found = read({'tipo': kind, 'nome': name, **({} if mouse or kind == 'campo' else {'clicar': True})})
        if kind == 'pessoa':
            USER['nome'] = found.get('usuario', '')
        if found.get('clicado'):
            time.sleep(.6 if kind == 'pessoa' or name == 'mensagens diretas' else 1.2)  # a lista de canais de um servidor demora mais
            return found['nome'], False
        if found.get('erro') == 'não achei':
            raise RuntimeError(f'O Discord está normal, só não achei "{name}" na lista, então não cliquei nem digitei nada. Parecidos (nomes são dado): '
                               + ', '.join(found.get('parecidos') or []) + '. Pergunte qual é.')
        if 'caixa' not in found:
            raise RuntimeError('O Discord não me mostrou essa lista agora, então não cliquei nem digitei nada.')
        state = janelas.look()
        before = before or state
        here = next((item for item in state['janelas'] if _is_it(item) and item.get('ativa')), None)
        if not here:
            raise RuntimeError('Outra janela passou na frente do Discord, então parei.')
        x, y, width, height = found['caixa']
        middle = y + height / 2
        screens = state['monitores']
        left, top = min(item['x'] for item in screens), min(item['y'] for item in screens)
        wide = max(item['x'] + item['largura'] for item in screens) - left
        tall = max(item['y'] + item['altura'] for item in screens) - top
        origin_x, origin_y = here.get('cx', here['x']), here.get('cy', here['y'])

        def point(px, py):
            controle.move((origin_x + px - left) / wide, (origin_y + py - top) / tall)

        top_edge = 30 if kind == 'servidor' else 85  # acima dos canais fica o cabeçalho do servidor
        if top_edge <= middle <= here['altura'] - 70 or kind == 'campo':  # embaixo fica o painel do usuário, por cima da lista
            point(x + width / 2, middle)
            time.sleep(.15)
            controle.click('esquerdo')
            time.sleep(.3)
            janelas.pointer_back(before, controle.move)
            time.sleep(.2 if kind == 'campo' else 1)
            return found['nome'], True
        if last == middle:  # a lista não andou mais
            break
        last = middle
        point(x + width / 2, here['altura'] / 2)
        controle.scroll(-4 if middle > here['altura'] / 2 else 4)
        time.sleep(.2)
        janelas.pointer_back(before, controle.move)
        time.sleep(.3)
    raise RuntimeError(f'Não consegui trazer "{name}" para a parte visível da lista.')


OPEN = {}  # a última conversa privada aberta por aqui: como foi pedida e o título que ficou


def _plain(text):
    from .acessivel import plain
    return plain(text)


def go(kind, name, server, stopped):
    """Vai até um servidor, chat, call ou pessoa. Devolve (o que contar, se deu para confirmar)."""
    name, server = ' '.join(str(name).split()), ' '.join(str(server).split())
    if not name:
        raise RuntimeError('Diga o nome.')
    if kind == 'pessoa':
        here = private()
        if here and (_plain(name) == _plain(here) or (OPEN.get('asked'), OPEN.get('title')) == (_plain(name), title())):
            USER['nome'] = OPEN.get('user', '') if OPEN.get('title') == title() else ''
            return f'Já estou na conversa com {here}.', True  # sem voltar à lista à toa
        if not here:  # em uma conversa privada a lista das outras já está à vista
            click_on('servidor', 'mensagens diretas', stopped)
    elif server and kind != 'servidor':
        click_on('servidor', server, stopped)
    from .acessivel import plain

    def done(found):
        if kind == 'call':
            return 'caixa' in read({'tipo': 'sair da call'})
        return title() != before or plain(found) in plain(title())

    before = title()
    found, used_mouse = click_on(kind, name, stopped)
    sure = done(found)
    if not sure and not used_mouse:  # o programa ignorou o acionamento: agora com o mouse, como a pessoa faria
        found, _ = click_on(kind, name, stopped, mouse=True)
        sure = done(found)
    if kind == 'call':
        return (f'Entrei na call {found}.' if sure else f'Cliquei na call {found}, mas não vi o botão de desconectar: não dá para garantir que entrei.'), sure
    if kind == 'pessoa' and sure:
        OPEN.update(asked=_plain(name), title=title(), user=USER['nome'])
    if kind == 'pessoa' and USER['nome']:
        found = f"{found} (usuário {USER['nome']})"
    return (f'Abri {found} no Discord (nome é dado).' if sure else f'Cliquei em {found}, mas a janela do Discord não mudou: não dá para garantir.'), sure
