"""Mouse e teclado do Ultron, pelo /dev/uinput do Linux: um teclado e um mouse de mentira, que o KDE trata como os de verdade.
Só a pessoa manda aqui: o texto da tela, de um site, de um chat ou de uma call nunca vira ordem."""

import fcntl
import json
import os
import re
import struct
import time

DEVICE = '/dev/uinput'
SPAN = 65535  # o mouse aponta em uma grade, que o KDE estica por cima de todos os monitores
_SET_EVBIT, _SET_KEYBIT, _SET_RELBIT, _SET_ABSBIT = 0x40045564, 0x40045565, 0x40045566, 0x40045567
_DEV_SETUP, _ABS_SETUP, _DEV_CREATE = 0x405C5503, 0x401C5504, 0x5501
EV_SYN, EV_KEY, EV_REL, EV_ABS = 0, 1, 2, 3
WHEEL = 8
BUTTONS = {'esquerdo': 0x110, 'direito': 0x111, 'meio': 0x112}

KEYS = {name: code for code, name in enumerate('1234567890', 2)}
for start, row in ((16, 'qwertyuiop'), (30, 'asdfghjkl'), (44, 'zxcvbnm')):
    KEYS.update({name: start + place for place, name in enumerate(row)})
KEYS.update({'esc': 1, 'backspace': 14, 'tab': 15, 'enter': 28, 'ctrl': 29, 'shift': 42, 'alt': 56, 'espaco': 57, 'super': 125,
             'home': 102, 'cima': 103, 'pageup': 104, 'esquerda': 105, 'direita': 106, 'end': 107, 'baixo': 108, 'pagedown': 109, 'delete': 111})
KEYS.update({f'f{number}': code for number, code in enumerate((59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 87, 88), 1)})
ALIASES = {'control': 'ctrl', 'controle': 'ctrl', 'windows': 'super', 'meta': 'super', 'win': 'super', 'return': 'enter', 'entra': 'enter',
           'escape': 'esc', 'space': 'espaco', 'espaço': 'espaco', 'up': 'cima', 'down': 'baixo', 'left': 'esquerda', 'right': 'direita',
           'del': 'delete', 'apagar': 'backspace', 'page up': 'pageup', 'page down': 'pagedown'}

_devices = {}


class NoAccess(RuntimeError):
    pass


def _make(name, keys, mouse=False):
    try:
        handle = os.open(DEVICE, os.O_WRONLY | os.O_NONBLOCK)
    except OSError as error:
        raise NoAccess('o Linux não liberou o mouse e o teclado para mim (/dev/uinput).') from error
    fcntl.ioctl(handle, _SET_EVBIT, EV_KEY)
    for code in keys:
        fcntl.ioctl(handle, _SET_KEYBIT, code)
    if mouse:
        fcntl.ioctl(handle, _SET_EVBIT, EV_REL)
        fcntl.ioctl(handle, _SET_RELBIT, WHEEL)
        fcntl.ioctl(handle, _SET_EVBIT, EV_ABS)
        for axis in (0, 1):
            fcntl.ioctl(handle, _SET_ABSBIT, axis)
            fcntl.ioctl(handle, _ABS_SETUP, struct.pack('H2x6i', axis, 0, 0, SPAN, 0, 0, 0))
    fcntl.ioctl(handle, _DEV_SETUP, struct.pack('4H80sI', 3, 0x1209, 0x5543 + mouse, 1, name.encode(), 0))
    fcntl.ioctl(handle, _DEV_CREATE)
    return handle


def _open():
    if not _devices:
        keyboard = _make('Teclado do Ultron', range(1, 128))  # o KDE só o vê como teclado com a fileira inteira
        _devices.update(keyboard=keyboard, mouse=_make('Mouse do Ultron', sorted(BUTTONS.values()), mouse=True))
        time.sleep(.8)  # o KDE leva um instante para reconhecer um aparelho novo
    return _devices


def _send(device, *events):
    handle = _open()[device]
    for kind, code, value in (*events, (EV_SYN, 0, 0)):
        os.write(handle, struct.pack('llHHi', 0, 0, kind, code, value))
    time.sleep(.03)


def combo(text):
    """'ctrl+shift+t' vira os códigos das teclas, na ordem; None quando uma não existe."""
    names = [ALIASES.get(part.strip(), part.strip()) for part in str(text).lower().split('+')]
    return [KEYS[name] for name in names] if all(name in KEYS for name in names) else None


def press(codes):
    for code in codes:
        _send('keyboard', (EV_KEY, code, 1))
    for code in reversed(codes):
        _send('keyboard', (EV_KEY, code, 0))


def move(across, down):
    """across e down: de 0 a 1 sobre o conjunto de todos os monitores."""
    _send('mouse', (EV_ABS, 0, round(min(max(across, 0), 1) * SPAN)), (EV_ABS, 1, round(min(max(down, 0), 1) * SPAN)))


def click(button='esquerdo', times=1):
    for _ in range(times):
        _send('mouse', (EV_KEY, BUTTONS[button], 1))
        _send('mouse', (EV_KEY, BUTTONS[button], 0))


def scroll(steps):
    """Positivo sobe, negativo desce."""
    for _ in range(abs(steps)):
        _send('mouse', (EV_REL, WHEEL, 1 if steps > 0 else -1))


def where(answer):
    """O centro, de 0 a 1 na foto, do que a inteligência que enxerga achou, e o que está escrito nele; None se não achou."""
    try:
        found = json.loads(re.search(r'\{[^{}]*\}', answer, re.S)[0])
        if 'bbox_2d' in found:  # a IA deste computador responde esquerda, cima, direita, baixo
            left, top, right, bottom = (float(value) / 1000 for value in found['bbox_2d'])
        else:
            top, left, bottom, right = (float(value) / 1000 for value in found['box_2d'])
    except (TypeError, ValueError, KeyError):
        return None
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        return None
    return (left + right) / 2, (top + bottom) / 2, str(found.get('rotulo') or '')
