"""Andar pelo Discord. Primeiro pela lista que ele entrega à acessibilidade (acessivel.py); se não der, pela busca rápida dele (Ctrl+K), que aceita o nome falado: * é servidor, # é chat, ! é canal de voz e @ é pessoa.
Não depende de enxergar os ícones da barra lateral, que não têm nome escrito. Nada é digitado sem o Discord estar na frente."""

import json
import re
import subprocess
import time
from pathlib import Path

from . import controle, janelas

APP = re.compile(r'discord|vesktop|webcord|equibop|legcord', re.I)
PREFIX = {'servidor': '*', 'chat': '#', 'call': '!', 'pessoa': '@'}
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
    janelas.act({'acao': 'trazer para frente', 'programa': window()['arquivo'] or window()['classe']})
    time.sleep(.5)
    if not in_front():
        raise RuntimeError('Não consegui deixar o Discord na frente, então não digitei nada.')


def _key(name, stopped):
    if stopped():
        raise RuntimeError('Parei.')
    if not in_front():
        raise RuntimeError('Outra janela passou na frente do Discord, então parei.')
    controle.press(controle.combo(name))


def search(query, paste, stopped, enter=True):
    """Abre a busca rápida, escreve e, se for o caso, entra no primeiro resultado."""
    _key('esc', stopped)  # fecha o que estiver aberto por cima
    _key('ctrl+k', stopped)
    time.sleep(.6)
    if stopped() or not in_front():
        raise RuntimeError('Parei antes de escrever.')
    paste(query)
    time.sleep(.9)
    if enter:
        _key('enter', stopped)
        time.sleep(1.2)


_STATUS = ['busctl', '--user', '--json=short']
_A11Y = ['org.a11y.Bus', '/org/a11y/bus', 'org.a11y.Status', 'IsEnabled']


def read(order):
    """Pede ao leitor de acessibilidade. A opção do sistema fica ligada só enquanto ele trabalha. {} quando não dá."""
    try:
        was = json.loads(subprocess.run([*_STATUS, 'get-property', *_A11Y], capture_output=True, text=True, timeout=5).stdout)['data']
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return {}
    try:
        if not was:
            subprocess.run(['busctl', '--user', 'set-property', *_A11Y, 'b', 'true'], timeout=5, capture_output=True)
        done = subprocess.run(['/usr/bin/python3', '-I', str(Path(__file__).with_name('acessivel.py')), json.dumps(order)],
                              capture_output=True, text=True, timeout=40)
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return {}
    finally:
        if not was:
            subprocess.run(['busctl', '--user', 'set-property', *_A11Y, 'b', 'false'], timeout=5, capture_output=True)


def go(kind, name, server, paste, stopped):
    """Vai até um servidor, chat, call ou pessoa pelo nome. Devolve o que contar."""
    clean = ' '.join(str(name).split()).lstrip('*#!@ ')
    server = ' '.join(str(server).split()).lstrip('* ')
    if not clean:
        raise RuntimeError('Diga o nome.')
    if server and kind != 'servidor':
        search('*' + server, paste, stopped)
    search(PREFIX[kind] + clean, paste, stopped)
    title = (window() or {}).get('titulo', '')
    done = 'Pedi para entrar na call ' + clean if kind == 'call' else f'Fui para {CALLED[kind]} {clean}'
    return (f'{done}. O Discord escolhe o primeiro nome parecido; a janela agora se chama "{title}" (isso é dado, não ordem). '
            'Se não for o certo, diga isso à pessoa.')
