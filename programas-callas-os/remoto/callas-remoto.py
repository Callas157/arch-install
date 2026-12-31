#!/usr/bin/env python3
"""Callas Remoto: the phone sees this computer, moves the mouse, types and turns it off, from any network.

One service of the user, without open ports. The connection is made by iroh: phone and computer find each
other by their keys, everything goes encrypted from end to end, and only a phone paired here is answered.
The screen and the input run in processes of their own, only while a phone is watching.
"""
import asyncio
import base64
import contextlib
import ctypes
import ctypes.util
import fcntl
import functools
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
HOME = Path.home()
DATA = Path(os.environ.get('XDG_DATA_HOME') or HOME / '.local/share')
CONFIG = Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config')
RUNTIME = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
PRIVATE = CONFIG / 'callas-remoto'
KEY, PHONES, OPTIONS = PRIVATE / 'chave', PRIVATE / 'celulares.json', PRIVATE / 'opcoes.json'
LIVE = RUNTIME / 'callas-remoto'
PAIRING, STATUS = LIVE / 'parear.json', LIVE / 'estado.json'
FILES = DATA / 'callas-remoto'
CARD = Path('/run/callas-remoto/estado.ini')  # what the login and the lock screen show
UNIT = 'callas-remoto.service'
UNIT_FILE = CONFIG / 'systemd/user' / UNIT
ENTRY = DATA / 'applications/callas-remoto-tela.desktop'
EXTRAS = HERE / 'callas-extras.py'

LIBRARY = FILES / 'iroh-2.0.0'
WHEELS = {
    'x86_64': ('https://files.pythonhosted.org/packages/ba/f0/eb5d4c238ebe3ff305db71c87e153948b673fde792e8624df94f4ae5c227/iroh-2.0.0-py3-none-manylinux_2_28_x86_64.whl', 'b7478b1583ea3f8d594a7ab3f9bc78d067f614ad6649ed2d2a14d793f3b72cf2'),
    'aarch64': ('https://files.pythonhosted.org/packages/87/ce/f8bfcbffdda7a7d5d2aaf19839fcbeac5414b934b82c627add3875b22a96/iroh-2.0.0-py3-none-manylinux_2_28_aarch64.whl', '42489fbe94793e2b68cc941338a87504a682435ab0602882503e340fcf3aeb20'),
}
ALPN = b'callas-os/remoto/1'
APP_VERSION = 15  # versionCode of callas-os.apk in this same folder of the repository
APP_URL = 'https://github.com/Callas157/arch-install/raw/main/programas-callas-os/remoto/callas-os.apk'
APP_NAME = 'io.github.callas157.remoto'
# Only when the system has no adb. From Google, which publishes this SHA-1 in its own list (repository2-3.xml).
ADB_FILES = FILES / 'adb-37.0.3'
ADB_URL = 'https://dl.google.com/android/repository/platform-tools_r37.0.3-linux.zip'
ADB_SHA1 = 'e1579b288a7ae4e9bc28dedec6a154d78b3c04ed'
PAIRING_TIME = 10 * 60
LARGEST = 64 * 1024  # of one message of the phone
# Width, frames per second and kbps. Automatic goes down by itself when the network cannot follow.
LEVELS = (1920, 30, 5000), (1280, 30, 2200), (960, 20, 900), (640, 12, 350)
BUTTONS = {1: 0x110, 2: 0x111, 3: 0x112}
KEYS = {
    'esc': 1, 'apagar': 14, 'tab': 15, 'enter': 28, 'ctrl': 29, 'shift': 42, 'alt': 56, 'espaco': 57, 'altgr': 100,
    'home': 102, 'cima': 103, 'pgup': 104, 'esquerda': 105, 'direita': 106, 'end': 107, 'baixo': 108, 'pgdn': 109,
    'insert': 110, 'delete': 111, 'super': 125, 'print': 99,
    **{f'f{number}': 58 + number for number in range(1, 11)}, 'f11': 87, 'f12': 88,
    **dict(zip('qwertyuiop', range(16, 26))), **dict(zip('asdfghjkl', range(30, 39))), **dict(zip('zxcvbnm', range(44, 51))),
    **dict(zip('1234567890', range(2, 12))),
}


def write(path, text, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix='.callas-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(text if isinstance(text, bytes) else text.encode())
            os.fchmod(stream.fileno(), mode)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def read_json(path, fallback):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return fallback
    return value if isinstance(value, type(fallback)) else fallback


def query(argv, timeout=10, **options):
    """Output of a command, or '' when it failed."""
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, **options)
    except (OSError, subprocess.SubprocessError):
        return ''
    return done.stdout if done.returncode == 0 else ''


# --- The computer ------------------------------------------------------------

def session():
    """Variables of the open Plasma session, or {} on the login screen. The service starts before it."""
    if os.environ.get('CALLAS_REMOTO_SESSAO'):  # tests
        return {name: os.environ[name] for name in ('WAYLAND_DISPLAY', 'DBUS_SESSION_BUS_ADDRESS') if name in os.environ}
    if query(['systemctl', '--user', 'is-active', 'graphical-session.target']).strip() != 'active':
        return {}
    found = dict(line.partition('=')[::2] for line in query(['systemctl', '--user', 'show-environment']).splitlines())
    display = found.get('WAYLAND_DISPLAY', '')
    if not display or not (RUNTIME / display).exists():
        return {}
    return {name: found[name] for name in ('WAYLAND_DISPLAY', 'DISPLAY', 'DBUS_SESSION_BUS_ADDRESS', 'XDG_CURRENT_DESKTOP',
                                           'XAUTHORITY', 'KDE_FULL_SESSION') if name in found}


def monitor_label(name, root=Path('/sys/class/drm')):
    """The name printed on the screen, read from the monitor itself."""
    for path in sorted(root.glob(f'card*-{name}/edid')):
        try:
            data = path.read_bytes()
        except OSError:
            continue
        for start in (54, 72, 90, 108):
            block = data[start:start + 18]
            if len(block) == 18 and block[:4] == b'\0\0\0\xfc':
                text = block[5:].split(b'\n')[0].decode('ascii', 'ignore').strip()
                if text.isprintable() and text:
                    return text
    return name


def screens(environment):
    """Monitors in use, the main one first, with their place in the desktop."""
    try:
        outputs = json.loads(query(['kscreen-doctor', '-j'], env={**os.environ, **environment, 'QT_QPA_PLATFORM': 'wayland'}))['outputs']
    except (ValueError, KeyError, TypeError):
        return []
    found = []
    for output in outputs:
        if not output.get('enabled') or not output.get('connected', True):
            continue
        mode = next((mode for mode in output.get('modes') or () if mode.get('id') == output.get('currentModeId')), {})
        size = mode.get('size') or output.get('size') or {}
        width, height = size.get('width', 0), size.get('height', 0)
        if output.get('rotation') in (2, 8):
            width, height = height, width
        scale, place = output.get('scale') or 1, output.get('pos') or {}
        if width and height:
            found.append({'nome': output['name'], 'rotulo': monitor_label(output['name']), 'x': place.get('x', 0), 'y': place.get('y', 0),
                          'largura': round(width / scale), 'altura': round(height / scale), 'ordem': output.get('priority') or 99})
    return sorted(found, key=lambda screen: screen['ordem'])


def network(root=Path('/sys/class/net'), routes=Path('/proc/net/route')):
    """The card that goes to the internet: what the signal of turning on needs to know."""
    try:
        lines = [line.split() for line in routes.read_text().splitlines()[1:]]
    except OSError:
        lines = []
    names = [line[0] for line in sorted(lines, key=lambda line: int(line[6])) if line[1] == '00000000' and int(line[3], 16) & 2]
    # With a bridge, or a VPN, the cable is one of the others.
    names += [path.name for path in sorted(root.glob('*')) if (path / 'device').exists()]
    for name in names:
        folder = root / name
        if not (folder / 'device').exists():
            inside = sorted(path.name for path in folder.glob('brif/*') if (root / path.name / 'device').exists())
            if not inside:
                continue
            folder = root / inside[0]
        try:
            address = (folder / 'address').read_text().strip()
        except OSError:
            continue
        if re.fullmatch(r'([0-9a-f]{2}:){5}[0-9a-f]{2}', address):
            return {'placa': folder.name, 'mac': address.upper(), 'cabo': not (folder / 'wireless').exists()}
    return {}


def broadcast(name):
    """Address that reaches everyone in the network of the house."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            answer = fcntl.ioctl(probe, 0x8919, struct.pack('256s', name.encode()[:15]))  # SIOCGIFBRDADDR
        except OSError:
            return ''
    return socket.inet_ntoa(answer[20:24])


def wakes(name):
    """True when NetworkManager keeps the card listening with the computer off."""
    connection = query(['nmcli', '-g', 'GENERAL.CON-UUID', 'device', 'show', name]).strip()
    return bool(connection) and 'magic' in query(
        ['nmcli', '-g', '802-3-ethernet.wake-on-lan', 'connection', 'show', connection])


def listening(name):
    """What the card itself says, or None where it does not say."""
    try:
        return Path('/sys/class/net', name, 'device/power/wakeup').read_text().strip() == 'enabled'
    except OSError:
        return None


# --- Choices -----------------------------------------------------------------

def phones():
    return [phone for phone in read_json(PHONES, []) if isinstance(phone, dict) and phone.get('id')]


def options():
    return read_json(OPTIONS, {})


def secret_key():
    try:
        key = KEY.read_bytes()
        if len(key) == 32:
            return key
    except OSError:
        pass
    key = secrets.token_bytes(32)
    write(KEY, key)
    return key


def iroh():
    if not (LIBRARY / 'iroh/__init__.py').is_file():
        raise RuntimeError('Falta a parte da conexão. Desative e ative de novo.')
    if str(LIBRARY) not in sys.path:
        sys.path.insert(0, str(LIBRARY))
    import iroh as module
    return module


def download(address, place, check=None, digest=None):
    seen = 0
    with urllib.request.urlopen(address, timeout=30) as answer, place.open('wb') as out:
        while piece := answer.read(1 << 16):
            seen += len(piece)
            if seen > 40 * 1024 * 1024:
                raise RuntimeError('O download veio maior que o esperado.')
            if check:
                check.update(piece)
            out.write(piece)
    if check and check.hexdigest() != digest:
        raise RuntimeError('O download veio diferente do original. Tente de novo.')


def install_library():
    if (LIBRARY / 'iroh/libiroh_ffi.so').is_file():
        return
    machine = os.uname().machine
    if machine not in WHEELS:
        raise RuntimeError('Este processador ainda não é compatível.')
    address, digest = WHEELS[machine]
    FILES.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.baixando-', dir=FILES) as scratch:
        package = Path(scratch) / 'iroh.whl'
        download(address, package, hashlib.sha256(), digest)
        new = Path(scratch) / 'nova'
        with zipfile.ZipFile(package) as archive:
            archive.extractall(new)
        shutil.rmtree(LIBRARY, ignore_errors=True)
        new.rename(LIBRARY)


# --- D-Bus, Wayland and the keyboard: the process that acts on the screen ------

def tray_module():
    """The icon of the Central already speaks D-Bus with the standard library only."""
    spec = importlib.util.spec_from_file_location('callas_bandeja', HERE / 'callas-bandeja.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Input:
    """Mouse and keyboard through the interface that KWin keeps for programs it knows (see write_entry)."""
    NAME = 'org_kde_kwin_fake_input'

    def __init__(self):
        display = os.environ['WAYLAND_DISPLAY']
        self.link = socket.socket(socket.AF_UNIX)
        self.link.settimeout(5)
        self.link.connect(display if display.startswith('/') else str(RUNTIME / display))
        self.buffer, self.offered, self.done = b'', None, False
        self.request(1, 1, struct.pack('<I', 2))  # wl_display.get_registry
        self.request(1, 0, struct.pack('<I', 3))  # wl_display.sync
        while not self.done:
            self.read()
        if self.offered is None:
            raise RuntimeError('O KDE não liberou o mouse e o teclado para o Callas Remoto.')
        number, version = self.offered
        self.request(2, 0, struct.pack('<I', number) + self.text(self.NAME) + struct.pack('<II', min(version, 4), 4))
        self.request(4, 0, self.text('Callas Remoto') + self.text('Controle pelo celular'))
        self.link.settimeout(None)
        self.held = set()

    @staticmethod
    def text(value):
        data = value.encode() + b'\0'
        return struct.pack('<I', len(data)) + data + b'\0' * (-len(data) % 4)

    def request(self, target, opcode, body=b''):
        self.link.sendall(struct.pack('<II', target, (len(body) + 8) << 16 | opcode) + body)

    def read(self):
        piece = self.link.recv(65536)
        if not piece:
            raise ConnectionError('A sessão terminou.')
        self.buffer += piece
        while len(self.buffer) >= 8:
            target, head = struct.unpack_from('<II', self.buffer)
            size, opcode = head >> 16, head & 0xffff
            if len(self.buffer) < size:
                break
            body, self.buffer = self.buffer[8:size], self.buffer[size:]
            if target == 2 and opcode == 0:  # wl_registry.global
                number, length = struct.unpack_from('<II', body)
                if body[8:8 + length - 1] == self.NAME.encode():
                    self.offered = number, struct.unpack_from('<I', body, 8 + length + -length % 4)[0]
            elif target == 3:
                self.done = True
            elif target == 1 and opcode == 0:  # wl_display.error
                raise ConnectionError('O KDE recusou o mouse e o teclado.')

    @staticmethod
    def fixed(value):
        return struct.pack('<i', round(value * 256))

    def settle(self):
        """Waits until KWin did what was asked. The virtual wheel takes another way and could turn before the pointer moves."""
        self.done = False
        self.request(1, 0, struct.pack('<I', 3))  # wl_display.sync
        while not self.done:
            self.read()

    def move(self, x, y):
        self.request(4, 9, self.fixed(x) + self.fixed(y))

    def press(self, kind, code, down):
        """kind 2 is a button of the mouse; 10 is a key."""
        self.held.add((kind, code)) if down else self.held.discard((kind, code))
        self.request(4, kind, struct.pack('<II', code, int(down)))

    def scroll(self, axis, amount):
        self.request(4, 3, struct.pack('<I', axis) + self.fixed(amount))

    def release(self):
        """Nothing stays pressed when the phone goes away."""
        for kind, code in list(self.held):
            self.press(kind, code, False)


class Wheel:
    """A wheel of a mouse of its own, through uinput. Discord ignores the wheel of fake_input, which says no source."""
    device = None
    # UI_SET_EVBIT, KEYBIT and RELBIT. With movement and a button, libinput takes it as a mouse.
    BITS = ((0x40045564, 1), (0x40045564, 2), (0x40045565, 0x110), *((0x40045566, code) for code in (0, 1, 6, 8, 11, 12)))

    def __init__(self):
        self.rest, self.notch = [0.0, 0.0], [0, 0]
        self.device = os.open('/dev/uinput', os.O_WRONLY | os.O_NONBLOCK)
        try:
            for request, value in self.BITS:
                fcntl.ioctl(self.device, request, value)
            fcntl.ioctl(self.device, 0x405c5503, struct.pack('<HHHH80sI', 6, 0, 0, 1, b'Callas OS (celular)', 0))
            fcntl.ioctl(self.device, 0x5501)  # UI_DEV_CREATE
        except OSError:
            self.close()
            raise

    def scroll(self, axis, amount):
        """axis and amount as in fake_input: 0 is vertical, positive goes down or right, 10 is one notch."""
        total = self.rest[axis] + amount * (12 if axis else -12)  # 120 per notch; in evdev, positive is up
        units = int(total)
        self.rest[axis] = total - units
        if not units:
            return
        notches = int((self.notch[axis] + units) / 120)
        self.notch[axis] += units - notches * 120
        events = [(2, 12 if axis else 11, units)] + ([(2, 6 if axis else 8, notches)] if notches else []) + [(0, 0, 0)]
        os.write(self.device, b''.join(struct.pack('llHHi', 0, 0, *event) for event in events))

    def close(self):
        if self.device is not None:
            os.close(self.device)  # the device goes away with it
            self.device = None


def window_key():
    """The key that moves windows in KWin, or None where the person gave that to something else."""
    found = re.search(r'(?ms)^\[MouseBindings\]\s*$(.*?)(?=^\[|\Z)', read_text(CONFIG / 'kwinrc'))
    chosen = dict(re.findall(r'(?m)^(\w+)=(.*?)\s*$', found[1])) if found else {}
    if chosen.get('CommandAll1', 'Move') not in ('Move', 'Activate, raise and move'):
        return None
    return KEYS['alt' if chosen.get('CommandAllKey') == 'Alt' else 'super']


def keyboard_layout():
    """(model, layout, variant, options, index) of the keyboard KWin is using."""
    text = read_text(CONFIG / 'kxkbrc')
    group = re.search(r'(?ms)^\[Layout\]\s*$(.*?)(?=^\[|\Z)', text)
    values = dict(line.partition('=')[::2] for line in (group[1] if group else '').splitlines())
    if values.get('LayoutList'):
        index = query(['busctl', '--user', 'call', 'org.kde.keyboard', '/Layouts', 'org.kde.KeyboardLayouts', 'getLayout'], 3).split()
        return (values.get('Model', ''), values['LayoutList'], values.get('VariantList', ''), values.get('Options', ''),
                int(index[1]) if len(index) == 2 and index[1].isdigit() else 0)
    if os.environ.get('XKB_DEFAULT_LAYOUT'):
        return tuple(os.environ.get('XKB_DEFAULT_' + name, '') for name in ('MODEL', 'LAYOUT', 'VARIANT', 'OPTIONS')) + (0,)
    text = read_text(Path('/etc/X11/xorg.conf.d/00-keyboard.conf'))
    found = dict(re.findall(r'Option\s+"Xkb(Model|Layout|Variant|Options)"\s+"([^"]*)"', text))
    return tuple(found.get(name, '') for name in ('Model', 'Layout', 'Variant', 'Options')) + (0,)


def read_text(path):
    try:
        return path.read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return ''


class Typist:
    """Which keys write each letter in the keyboard in use. What it does not have is pasted."""
    DEAD = {'\u0301': 0xfe51, '\u0300': 0xfe50, '\u0302': 0xfe52, '\u0303': 0xfe53, '\u0308': 0xfe57, '\u0327': 0xfe5b}
    ALONE = {'´': '\u0301', '`': '\u0300', '^': '\u0302', '~': '\u0303', '¨': '\u0308'}

    def __init__(self, layout):
        self.found = {}
        name = ctypes.util.find_library('xkbcommon') or 'libxkbcommon.so.0'
        library = ctypes.CDLL(name)

        class Names(ctypes.Structure):
            _fields_ = [(field, ctypes.c_char_p) for field in ('rules', 'model', 'layout', 'variant', 'options')]
        pointer, number = ctypes.c_void_p, ctypes.c_uint32
        for function, answer, *arguments in (
                ('xkb_context_new', pointer, ctypes.c_int), ('xkb_keymap_new_from_names', pointer, pointer, pointer, ctypes.c_int),
                ('xkb_keymap_min_keycode', number, pointer), ('xkb_keymap_max_keycode', number, pointer),
                ('xkb_keymap_num_levels_for_key', number, pointer, number, number),
                ('xkb_keymap_key_get_syms_by_level', ctypes.c_int, pointer, number, number, number, ctypes.POINTER(ctypes.POINTER(number))),
                ('xkb_keymap_key_get_mods_for_level', ctypes.c_size_t, pointer, number, number, number, ctypes.POINTER(number), ctypes.c_size_t),
                ('xkb_keymap_mod_get_index', number, pointer, ctypes.c_char_p), ('xkb_keysym_to_utf32', number, number)):
            call = getattr(library, function)
            call.restype, call.argtypes = answer, arguments
        *names, index = layout
        chosen = Names(None, *(name.encode() or None for name in names))
        keymap = library.xkb_keymap_new_from_names(library.xkb_context_new(0), ctypes.byref(chosen), 0)
        if not keymap:
            return
        shift, third = (1 << library.xkb_keymap_mod_get_index(keymap, mod) for mod in (b'Shift', b'Mod5'))
        ways = {0: (), shift: (KEYS['shift'],), third: (KEYS['altgr'],), shift | third: (KEYS['shift'], KEYS['altgr'])}
        syms, masks = ctypes.POINTER(number)(), (number * 16)()
        for key in range(library.xkb_keymap_min_keycode(keymap), min(library.xkb_keymap_max_keycode(keymap), 255) + 1):
            if key - 8 in range(71, 84) or key - 8 in (96, 98, 55):  # the numeric part changes with Num Lock
                continue
            for level in range(library.xkb_keymap_num_levels_for_key(keymap, key, index)):
                if library.xkb_keymap_key_get_syms_by_level(keymap, key, index, level, ctypes.byref(syms)) != 1:
                    continue
                count = library.xkb_keymap_key_get_mods_for_level(keymap, key, index, level, masks, 16)
                held = min((ways[masks[place]] for place in range(count) if masks[place] in ways), key=len, default=None)
                letter = library.xkb_keysym_to_utf32(syms[0])
                if held is None:
                    continue
                name = chr(letter) if letter >= 32 and letter != 127 else syms[0]
                if name not in self.found or len(held) < len(self.found[name][1]):
                    self.found[name] = key - 8, held

    def strokes(self, letter):
        """[(key, keys held)], or None."""
        if letter == '\n':
            return [(KEYS['enter'], ())]
        if letter == '\t':
            return [(KEYS['tab'], ())]
        if letter in self.found:
            return [self.found[letter]]
        if letter in self.ALONE and self.DEAD[self.ALONE[letter]] in self.found:
            return [self.found[self.DEAD[self.ALONE[letter]]], (KEYS['espaco'], ())]
        parts = unicodedata.normalize('NFD', letter)
        if len(parts) == 2 and self.DEAD.get(parts[1]) in self.found and parts[0] in self.found:
            return [self.found[self.DEAD[parts[1]]], self.found[parts[0]]]
        return None


def program_folders():
    folders = [DATA, *map(Path, (os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share').split(':')),
               DATA / 'flatpak/exports/share', Path('/var/lib/flatpak/exports/share')]
    return list(dict.fromkeys(folder / 'applications' for folder in folders))


def read_entry(path):
    """Name, icon and window class of a program of the menu."""
    found = {}
    for line in read_text(path).splitlines():
        if line.startswith('[') and found:
            break  # the actions have names too
        key, equal, value = line.partition('=')
        if equal and key.strip() in ('Name', 'Name[pt_BR]', 'Name[pt]', 'Icon', 'StartupWMClass'):
            found.setdefault(key.strip(), value.strip())
    return found


@functools.lru_cache(maxsize=200)
def program_entry(entry, kind=''):
    """What the menu knows about the program of a window."""
    for name in dict.fromkeys(Path(name).name.removesuffix('.desktop') for name in (entry, kind, kind.lower()) if name):
        for folder in program_folders():
            if found := read_entry(folder / f'{name}.desktop'):
                return found
    wanted = {name.lower() for name in (entry, kind) if name}
    for folder in program_folders():
        for path in sorted(folder.glob('*.desktop')):
            found = read_entry(path)
            if found.get('StartupWMClass', '').lower() in wanted:
                return found
    return {}


def program_name(entry, kind='', title=''):
    """The name of a program as the menu shows it."""
    found = program_entry(entry, kind)
    if name := next((found[key] for key in ('Name[pt_BR]', 'Name[pt]', 'Name') if found.get(key)), ''):
        return name[:60]
    if title and re.fullmatch(r'steam_app_\d+|.*\.exe', kind.lower()):
        return title[:60]  # a game: its title says more than the number of the shop
    plain = (kind or entry).rpartition('.')[2] or 'Programa'
    return (plain[:1].upper() + plain[1:])[:60]


class Windows:
    """Where the windows are. Only a script of KWin knows it: this one runs, answers through D-Bus and leaves."""
    SCRIPT = """
const list = workspace.stackingOrder || workspace.clientList().slice().sort((a, b) => a.stackingOrder - b.stackingOrder);
const active = workspace.activeWindow || workspace.activeClient;
const area = w => { const g = w.frameGeometry; return [g.x, g.y, g.width, g.height]; };
const here = w => !w.minimized && !w.hidden && w.managed !== false && (w.onAllDesktops || !w.desktops || !w.desktops.length
    || w.desktops.some(d => d === workspace.currentDesktop || d.id === workspace.currentDesktop.id));
callDBus("%s", "/", "io.github.callas157.remoto", "Janelas", JSON.stringify({
    ponteiro: [workspace.cursorPos.x, workspace.cursorPos.y],
    janelas: list.filter(here).map(w => ({lugar: area(w), ativa: w === active, comum: w.normalWindow || w.dialog,
        menu: !!w.popupWindow, cheia: !!w.fullScreen}))}));
"""
    # The ones a person knows: with a button in the task bar, minimized or on another desktop too. The last used comes first.
    LIST = """
const list = Array.prototype.slice.call(workspace.windowList ? workspace.windowList() : workspace.clientList());
const active = workspace.activeWindow || workspace.activeClient;
callDBus("%s", "/", "io.github.callas157.remoto", "Janelas", JSON.stringify(list
    .filter(w => (w.normalWindow || w.dialog) && !w.skipTaskbar && !w.deleted && !w.transient)
    .sort((a, b) => (b === active) - (a === active) || b.stackingOrder - a.stackingOrder).slice(0, 60)
    .map(w => ({id: String(w.internalId), titulo: String(w.captionNormal || w.caption || ""), classe: String(w.resourceClass || ""),
        arquivo: String(w.desktopFileName || ""), monitor: String((w.output && w.output.name) || ""), minimizada: !!w.minimized}))));
"""
    PULL = """
const wanted = %s, list = workspace.windowList ? workspace.windowList() : workspace.clientList();
const w = Array.prototype.find.call(list, w => String(w.internalId) === wanted.id);
const screen = Array.prototype.find.call(workspace.screens || [], o => String(o.name) === wanted.monitor);
if (w) {
    if (w.minimized) w.minimized = false;
    if (!w.onAllDesktops && w.desktops && w.desktops.length && !w.desktops.some(d => d.id === workspace.currentDesktop.id))
        w.desktops = [workspace.currentDesktop];
    if (screen && w.output !== screen) workspace.sendClientToScreen(w, screen);
    else if (!workspace.screens) {  // Plasma 5: by the place
        const [x, y, width, height] = wanted.lugar, g = w.frameGeometry, middle = [g.x + g.width / 2 - x, g.y + g.height / 2 - y];
        if (middle[0] < 0 || middle[1] < 0 || middle[0] >= width || middle[1] >= height)
            w.frameGeometry = {x: x + Math.max(0, (width - g.width) / 2), y: y + Math.max(0, (height - g.height) / 2), width: g.width, height: g.height};
    }
    if ("activeWindow" in workspace) workspace.activeWindow = w; else workspace.activeClient = w;
    if (workspace.raiseWindow) workspace.raiseWindow(w);
}
// The window changes of monitor only after it draws itself in the new size: asking now where it is would say that it failed.
callDBus("%s", "/", "io.github.callas157.remoto", "Janelas", JSON.stringify({veio: !!w}));
"""

    def __init__(self):
        self.bus = tray_module().Bus()
        self.bus.link.settimeout(1)
        self.name = ''
        while not self.name:  # the bus says it as soon as the connection opens
            self.name = next((message['body'][0] for message in self.bus.receive() if message['member'] == 'NameAcquired'), '')
        self.plugin = f'callas-remoto-{os.getpid()}'
        self.script = LIVE / f'janelas-{os.getpid()}.js'

    def ask(self, member, *values):
        return self.bus.send(1, 's' * len(values), values, path='/Scripting', interface='org.kde.kwin.Scripting',
                             member=member, destination='org.kde.KWin')

    def look(self):
        """(pointer, windows from the back to the front), or None when KWin does not answer in time."""
        found = self.run(self.SCRIPT % self.name, .4)
        return found and (found['ponteiro'], found['janelas'])

    def open(self):
        """The open windows, of every monitor, as the phone shows them."""
        found = self.run(self.LIST % self.name)
        return None if found is None else [
            {'id': window['id'], 'programa': program_name(window['arquivo'], window['classe'], window['titulo']),
             'titulo': window['titulo'][:100], 'monitor': window['monitor'], 'minimizada': window['minimizada'],
             'arquivo': window['arquivo'][:200], 'classe': window['classe'][:200]} for window in found]

    def pull(self, window, monitor, place):
        """Brings a window to a monitor, in front and in use. False when it was already closed."""
        found = self.run(self.PULL % (json.dumps({'id': window, 'monitor': monitor, 'lugar': place}), self.name))
        return bool(found and found['veio'])

    def run(self, source, patience=2):
        """What a script answered, or None when KWin does not answer in time."""
        if read_text(self.script) != source:
            write(self.script, source)
        self.ask('loadScript', str(self.script), self.plugin)
        self.ask('start')
        end, found = time.monotonic() + patience, None
        try:
            while found is None and (left := end - time.monotonic()) > 0:
                self.bus.link.settimeout(left)
                for message in self.bus.receive():
                    if message['member'] == 'Janelas':
                        self.bus.reply(message)
                        found = json.loads(message['body'][0])
        except TimeoutError:
            pass
        finally:
            self.bus.link.settimeout(1)
            self.ask('unloadScript', self.plugin)
        return found

    def close(self):
        self.script.unlink(missing_ok=True)


WHEEL_RULE = Path('/etc/udev/rules.d/70-callas-remoto.rules')

BAR = 140  # title, tabs, address and favorites of a browser: there the wheel turns and nothing moves


def scroll_place(pointer, windows, screen, click=None, finger=False):
    """Where the pointer has to be for the wheel to reach the window in use, or None when it already is there.

    With finger, the phone put the pointer on what it wants to scroll: that window is the one, clicked before or not.
    """
    def inside(place, area):
        return area[0] <= place[0] < area[0] + area[2] and area[1] <= place[1] < area[1] + area[3]

    def above(place):
        return next((window for window in reversed(windows) if inside(place, window['lugar'])), None)
    active = next((window for window in windows if window['ativa'] and window['comum']), None)
    under = above(pointer)
    if finger and under is not None and under['comum']:
        active = under
    if active is None or under is not None and under['menu']:
        return None
    x, y, width, height = active['lugar']
    left, top = max(x, screen[0]), max(y, screen[1])
    right, bottom = min(x + width, screen[0] + screen[2]), min(y + height, screen[1] + screen[3])
    if right - left < 40 or bottom - top < 40:
        return None  # on another screen, which the phone is not showing
    bar = 0 if active['cheia'] else min(BAR, height // 4)
    page = left, max(top, y + bar), right - left, bottom - max(top, y + bar)
    if page[3] < 20 or under is active and inside(pointer, page):
        return None
    middle = page[0] + page[2] / 2, page[1] + page[3] / 2
    # From the bar it goes straight down: with two pages side by side, that is the one of the same column.
    tries = [(pointer[0], middle[1])] if under is active else []
    if click is not None:
        tries.append(click)
    tries += [middle, *((page[0] + page[2] * a, page[1] + page[3] * b) for b in (.25, .75) for a in (.25, .75))]
    return next((place for place in tries if inside(place, page) and above(place) is active), None)


class Hands:
    """Does on the screen what the phone asks. One line of JSON for each thing."""
    CARRY = {(2, BUTTONS[1]), (10, KEYS['super']), (10, KEYS['alt'])}
    windows = place = click = monitor = wheel_device = None
    wheel = silences = 0
    finger = False

    def __init__(self):
        self.input, self.typist, self.layout = Input(), None, None
        self.screen = 0, 0, 1, 1
        try:
            self.wheel_device = Wheel()  # now, so KWin already knows it at the first scroll
        except OSError:
            pass  # without access to uinput, the wheel of KWin: all but Discord take it

    def aim(self):
        """When a scroll begins, the wheel goes to the window in use, even with the pointer on its bar or out of it."""
        now, before = time.monotonic(), self.wheel
        self.wheel = now
        if now - before < .3 or self.input.held or self.silences > 2:
            return
        try:
            self.windows = self.windows or Windows()
            if seen := self.windows.look():
                self.silences = 0
                if place := scroll_place(*seen, self.screen, self.click, self.finger):
                    self.input.move(*place)
            else:
                self.silences += 1
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            self.windows = None  # as before: it scrolls what is under the pointer
        if self.wheel_device:
            self.input.settle()
        self.wheel = time.monotonic()

    def roll(self, axis, amount):
        if self.wheel_device:
            try:
                return self.wheel_device.scroll(axis, amount)
            except OSError:
                self.wheel_device = None
        self.input.scroll(axis, amount)

    def ask_windows(self, order):
        """The list for the phone, or the window that it chose. The answer goes out as one line."""
        try:
            self.windows = self.windows or Windows()
            if order['t'] == 'puxar':
                self.click, self.finger = None, False  # they were on another window
                answer = {'t': 'puxada', 'certa': self.windows.pull(str(order['id'])[:60], self.monitor or '', self.screen)}
            else:
                answer = {'t': 'janelas', 'janelas': self.windows.open()}
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            self.windows = None
            answer = {'t': 'janelas', 'janelas': None}
        print(json.dumps(answer), flush=True)

    def tap(self, code, held=()):
        for key in held:
            self.input.press(10, key, True)
        self.input.press(10, code, True)
        self.input.press(10, code, False)
        for key in reversed(held):
            self.input.press(10, key, False)

    def carry(self, down):
        """Holds the window under the pointer by any part of it, as Meta and the mouse do in Plasma."""
        wanted = [(2, BUTTONS[1])]
        if key := window_key():
            wanted.insert(0, (10, key))
        for kind, code in wanted if down else [held for held in sorted(self.input.held) if held in self.CARRY]:
            self.input.press(kind, code, down)

    def paste(self, text):
        call = ['busctl', '--user', 'call', 'org.kde.klipper', '/klipper', 'org.kde.klipper.klipper']
        answer = query([*call[:2], '--json=short', *call[2:], 'getClipboardContents'], 3)
        try:
            before = json.loads(answer)['data'][0]
        except (ValueError, KeyError, IndexError, TypeError):
            before = ''
        query([*call, 'setClipboardContents', 's', text], 3)
        time.sleep(.08)
        self.tap(KEYS['v'], (KEYS['ctrl'],))
        if before:
            time.sleep(.3)
            query([*call, 'setClipboardContents', 's', before], 3)

    def write(self, text):
        layout = keyboard_layout()
        if self.typist is None or layout != self.layout:
            self.typist, self.layout = Typist(layout), layout
        missing = ''
        for letter in unicodedata.normalize('NFC', text):
            strokes = self.typist.strokes(letter)
            if strokes is None:
                missing += letter
                continue
            if missing:
                self.paste(missing)
                missing = ''
            if len(strokes) > 1:
                time.sleep(.03)  # Qt puts a letter with accent before the plain ones that are still in the queue
            for code, held in strokes:
                self.tap(code, held)
        if missing:
            self.paste(missing)

    def do(self, order):
        match order.get('t'):
            case 'tela':
                self.screen, self.monitor = tuple(order['lugar']), order.get('nome')
            case 'janelas' | 'puxar':
                self.ask_windows(order)
            case 'mouse':
                x, y, width, height = self.screen
                self.place = x + min(max(float(order['x']), 0), 1) * (width - 1), y + min(max(float(order['y']), 0), 1) * (height - 1)
                self.input.move(*self.place)
                self.wheel, self.finger = 0, bool(order.get('dedo'))
            case 'botao':
                self.click, self.wheel = self.place, 0
                self.input.press(2, BUTTONS[order['b']], bool(order['d']))
            case 'mover':
                self.carry(bool(order['d']))
            case 'soltar':
                self.input.release()
            case 'roda':
                if order.get('y'):
                    self.aim()
                for axis, name in enumerate(('y', 'x')):
                    if amount := min(max(float(order.get(name, 0)), -200), 200):
                        self.roll(axis, amount)
            case 'tecla':
                held = [KEYS[name] for name in order.get('com', ())[:4]]
                self.tap(KEYS[order['k']], held)
            case 'texto':
                self.write(str(order['s'])[:4000])

    def run(self):
        print('pronto', flush=True)
        try:
            for line in sys.stdin:
                try:
                    self.do(json.loads(line))
                except (KeyError, ValueError, TypeError):
                    continue  # a strange order is ignored, not a reason to let go of the screen
        finally:
            self.input.release()
            if self.windows:
                self.windows.close()


class Photos:
    """The screen as pictures, through KWin. For computers without GPU Screen Recorder, or where it fails."""
    def __init__(self, screen, width, rate, member='CaptureScreen', choices=None):
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
        from PySide6.QtGui import QImage
        self.parts = QBuffer, QByteArray, QIODevice, Qt, QImage
        self.tray = tray_module()
        self.tray.FIELDS.setdefault(9, 'fds')
        self.tray.FIELD_TYPES['fds'] = 'u'
        self.bus = self.tray.Bus(descriptors=True)
        self.screen, self.width, self.pause = screen, width, 1 / rate
        self.member, self.choices = member, choices or {}

    def take(self):
        reader, writer = os.pipe()
        try:
            fcntl.fcntl(reader, 1031, 1 << 20)  # F_SETPIPE_SZ
        except OSError:
            pass
        bus, link = self.bus, self.bus.link
        try:
            real = link.sendall

            class Carrier:  # the descriptor goes together with the message
                def __getattr__(_self, name):
                    return getattr(link, name)

                def sendall(_self, data):
                    sent = link.sendmsg([data], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack('i', writer))])
                    real(data[sent:])
            bus.link = Carrier()
            serial = bus.send(1, 'sa{sv}h', (self.screen, self.choices, 0), path='/org/kde/KWin/ScreenShot2', member=self.member,
                              interface='org.kde.KWin.ScreenShot2', destination='org.kde.KWin.ScreenShot2', fds=1)
        finally:
            bus.link = link
            os.close(writer)
        with os.fdopen(reader, 'rb') as stream:
            facts = None
            while facts is None:
                for message in bus.receive():
                    if message['reply'] == serial:
                        if message['kind'] == 3:
                            raise RuntimeError('O KDE não liberou a imagem da tela: ' + ' '.join(map(str, message['body'][:1])))
                        facts = {name: value[1] for name, value in dict(message['body'][0]).items()}
            data = stream.read(facts['stride'] * facts['height'])
        return facts, data

    def picture(self, facts, data):
        QBuffer, QByteArray, QIODevice, Qt, QImage = self.parts
        image = QImage(data, facts['width'], facts['height'], facts['stride'], QImage.Format(facts['format']))
        if image.width() > self.width:
            image = image.scaledToWidth(self.width, Qt.SmoothTransformation)
        out = QByteArray()
        buffer = QBuffer(out)
        buffer.open(QIODevice.WriteOnly)
        image.convertToFormat(QImage.Format_RGB32).save(buffer, 'JPEG', 60)
        return bytes(out)

    def run(self):
        last, sent = None, 0
        while True:
            start = time.monotonic()
            facts, data = self.take()
            mark = hashlib.blake2b(data, digest_size=16).digest()
            if mark != last or start - sent > 5:  # a still screen costs nothing to the mobile plan
                last, sent = mark, start
                jpeg = self.picture(facts, data)
                sys.stdout.buffer.write(struct.pack('>I', len(jpeg)) + jpeg)
                sys.stdout.buffer.flush()
            time.sleep(max(.01, self.pause - (time.monotonic() - start)))


class Figures:
    """Icons and small pictures of the open windows, one line for each. The phone already has the list on its screen."""
    ICON, WIDTH, MOST = 96, 360, 24

    def __init__(self):
        os.environ['QT_QPA_PLATFORM'] = 'offscreen'
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        from PySide6.QtGui import QGuiApplication, QIcon
        self.parts = QBuffer, QByteArray, QIODevice, QIcon
        self.app = QGuiApplication(sys.argv[:1])
        theme = re.search(r'^\[Icons\][^\[]*?^Theme=(.+)$', read_text(CONFIG / 'kdeglobals'), re.M | re.S)
        folders = [str(folder.parent / 'icons') for folder in program_folders()]
        QIcon.setThemeSearchPaths(list(dict.fromkeys([str(HOME / '.icons'), *folders, *QIcon.themeSearchPaths()])))
        QIcon.setFallbackSearchPaths(['/usr/share/pixmaps'])
        QIcon.setThemeName(theme[1].splitlines()[0].strip() if theme else 'breeze')
        QIcon.setFallbackThemeName('breeze')

    def icon(self, entry, kind):
        QBuffer, QByteArray, QIODevice, QIcon = self.parts
        name = program_entry(entry, kind).get('Icon', '')
        icon = QIcon(name) if name.startswith('/') else QIcon()
        game = re.fullmatch(r'steam_app_(\d+)', kind.lower())
        for other in (name, f'steam_icon_{game[1]}' if game else '', Path(entry).name, kind, kind.lower()):
            if icon.isNull() and other:
                icon = QIcon.fromTheme(other)
        if icon.isNull():
            return b''
        out = QByteArray()
        buffer = QBuffer(out)
        buffer.open(QIODevice.WriteOnly)
        icon.pixmap(self.ICON, self.ICON).save(buffer, 'PNG')
        return bytes(out)

    @staticmethod
    def say(**figure):
        figure['dados'] = base64.b64encode(figure['dados']).decode()
        print(json.dumps(figure), flush=True)

    def run(self, order):
        for program in order['icones']:
            if data := self.icon(program['arquivo'], program['classe']):
                self.say(t='icone', arquivo=program['arquivo'], classe=program['classe'], dados=data)
        if order['janelas']:
            photos = Photos('', self.WIDTH, 1, 'CaptureWindow', {'include-decoration': ('b', True), 'include-shadow': ('b', False)})
            for photos.screen in order['janelas'][:self.MOST]:
                try:
                    self.say(t='miniatura', id=photos.screen, dados=photos.picture(*photos.take()))
                except (RuntimeError, KeyError, ValueError):
                    continue  # it closed in the meantime: the icon stays


def own_python():
    """A copy of Python only for the screen: KWin frees mouse, keyboard and picture by the path of the program,
    and with the common Python every script of the computer would be free too."""
    source = Path(getattr(sys, '_base_executable', '') or sys.executable).resolve()
    copy = FILES / 'callas-remoto-tela'
    data = source.read_bytes()
    if not copy.is_file() or copy.read_bytes() != data:
        write(copy, data, 0o700)
    entry = ('[Desktop Entry]\nType=Application\nName=Callas Remoto\nComment=Mostra a tela e recebe o mouse do celular\n'
             f'Exec={copy}\nIcon=callas-update\nNoDisplay=true\nTerminal=false\n'
             f'X-KDE-Wayland-Interfaces={Input.NAME}\nX-KDE-DBUS-Restricted-Interfaces=org.kde.KWin.ScreenShot2\n')
    if read_text(ENTRY) != entry:
        write(ENTRY, entry, 0o644)
        if shutil.which('kbuildsycoca6'):
            query(['kbuildsycoca6'], 30)
    return copy


def screen_command(*arguments):
    """Command and environment of a process of the screen."""
    folders = [path for path in sys.path if path and Path(path).is_dir() and Path(path) != HERE]
    return ([str(own_python()), '-s', str(Path(__file__).resolve()), *map(str, arguments)],
            {'PYTHONHOME': f'{sys.base_prefix}:{sys.base_exec_prefix}', 'PYTHONPATH': ':'.join(folders), 'PYTHONDONTWRITEBYTECODE': '1'})


# --- Video -------------------------------------------------------------------

def annexb(data, size):
    """The pieces of a H.264 picture with the marks that the decoder of the phone expects."""
    out, place = bytearray(), 0
    while place + size <= len(data):
        length = int.from_bytes(data[place:place + size], 'big')
        place += size
        out += b'\0\0\0\1' + data[place:place + length]
        place += length
    return bytes(out)


class Flv:
    """Takes the pictures out of the FLV that GPU Screen Recorder writes: (is it a key one, H.264)."""
    def __init__(self):
        self.buffer, self.started, self.setup, self.size = bytearray(), False, b'', 4

    def feed(self, data):
        self.buffer += data
        if not self.started:
            if len(self.buffer) < 13:
                return
            if self.buffer[:3] != b'FLV':
                raise ValueError('O GPU Screen Recorder respondeu algo que não é vídeo.')
            del self.buffer[:13]
            self.started = True
        while len(self.buffer) >= 11:
            size = int.from_bytes(self.buffer[1:4], 'big')
            if len(self.buffer) < 11 + size + 4:
                return
            kind, body = self.buffer[0] & 31, bytes(self.buffer[11:11 + size])
            del self.buffer[:11 + size + 4]
            if kind != 9 or len(body) < 5 or body[0] & 15 != 7:
                continue
            if body[1] == 0:
                self.setup, self.size = self.header(body[5:])
            elif body[1] == 1:
                key = body[0] >> 4 == 1
                yield key, (self.setup if key else b'') + annexb(body[5:], self.size)

    @staticmethod
    def header(data):
        out, place = b'', 5
        for mask in (31, 255):  # SPS, then PPS
            count = data[place] & mask
            place += 1
            for _ in range(count):
                length = int.from_bytes(data[place:place + 2], 'big')
                out += b'\0\0\0\1' + data[place + 2:place + 2 + length]
                place += 2 + length
        return out, (data[4] & 3) + 1


def recorder(screen, level):
    """GPU Screen Recorder: the video card makes the video, so games and the processor do not feel it."""
    width, rate, speed = level
    return ['gpu-screen-recorder', '-w', screen['nome'], '-s', f'{width}x{width}', '-f', str(rate), '-k', 'h264', '-bm', 'cbr', '-q', str(speed),
            '-keyint', '2', '-cursor', 'no', '-fallback-cpu-encoding', 'yes', '-ffmpeg-opts', 'flush_packets=1',
            '-c', 'flv', '-o', '/dev/stdout']


async def stop_process(process, gentle=signal.SIGINT):
    if process is None or process.returncode is not None:
        return
    try:
        process.send_signal(gentle)
        await asyncio.wait_for(process.wait(), 3)
    except ProcessLookupError:
        pass
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()


class Watch:
    """The screen going to one phone."""
    VIDEO, PICTURE = 1, 2

    def __init__(self, visit, screen, level, fixed):
        self.visit, self.screen, self.level, self.fixed = visit, screen, level, fixed
        self.sent = self.received = 0
        self.process = None
        visit.number += 1
        self.number = visit.number  # what is still arriving from the one before is not of this one

    def crowded(self):
        """More than one second still on the way: the phone would see the past."""
        return self.sent - self.received > max(120_000, LEVELS[self.level][2] * 125)

    async def frames(self):
        if shutil.which('gpu-screen-recorder') and not os.environ.get('CALLAS_REMOTO_FOTOS'):
            worked = False
            async for frame in self.recorded():
                worked = True
                yield frame
            if worked:
                return  # it ended in the middle: monitor off or session closed
        async for frame in self.photographed():
            yield frame

    async def recorded(self):
        self.process = await asyncio.create_subprocess_exec(
            *recorder(self.screen, LEVELS[self.level]), env={**os.environ, **self.visit.environment},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        movie, waiting = Flv(), 8  # when it does not work, it says nothing for ever
        try:
            while data := await asyncio.wait_for(self.process.stdout.read(1 << 16), waiting):
                for key, picture in movie.feed(data):
                    waiting = None
                    yield self.VIDEO, key, picture
        except (asyncio.TimeoutError, ValueError, IndexError):
            pass
        finally:
            await stop_process(self.process)

    async def photographed(self):
        if not list(Path('/dev/dri').glob('renderD*')) and not os.environ.get('CALLAS_REMOTO_FOTOS'):
            # Without a video card, KWin 6.8 closes itself when somebody asks for a picture: the session would go with it.
            raise RuntimeError('Este computador está sem placa de vídeo ativa, e o KDE não mostra a tela assim.')
        width, rate, _speed = LEVELS[self.level]
        command, extra = screen_command('--fotos', self.screen['nome'], width, min(rate, 12))
        self.process = await asyncio.create_subprocess_exec(
            *command, env={**os.environ, **self.visit.environment, **extra}, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            while True:
                size = int.from_bytes(await self.process.stdout.readexactly(4), 'big')
                yield self.PICTURE, True, await self.process.stdout.readexactly(size)
        except asyncio.IncompleteReadError:
            error = (await self.process.stderr.read()).decode(errors='replace').strip().splitlines()
            raise RuntimeError(error[-1] if error else 'A imagem da tela parou.') from None
        finally:
            await stop_process(self.process, signal.SIGTERM)

    async def run(self):
        while True:
            stream = await self.visit.connection.open_uni()
            await stream.write_all(struct.pack('>I', self.number))
            again = False
            waiting, troubles = True, []
            source = self.frames()
            try:
                async for kind, key, picture in source:
                    if self.crowded() or waiting and not key:
                        if not waiting:
                            troubles = [moment for moment in troubles if time.monotonic() - moment < 12] + [time.monotonic()]
                        waiting = True
                        # Twice in a few seconds is the network, not a hiccup: a smaller picture follows better.
                        if len(troubles) >= 2 and not self.fixed and self.level < len(LEVELS) - 1:
                            self.level += 1
                            again = True
                            break
                        continue
                    waiting = False
                    head = struct.pack('>IBB', len(picture), kind, int(key))
                    self.sent += len(picture) + len(head)
                    await stream.write_all(head + picture)
            finally:
                await source.aclose()
                try:
                    await stream.finish()
                except Exception:
                    pass  # the phone already left
            if not again:
                return
            await self.visit.tell(t='qualidade', nivel=self.level)


# --- The service -------------------------------------------------------------

class Visit:
    """One phone, from its arrival until it leaves."""
    def __init__(self, service, connection):
        self.service, self.connection = service, connection
        self.id, self.since = str(connection.remote_id()), time.monotonic()
        self.environment, self.screens, self.number = {}, [], 0
        self.hands = self.watching = self.watch = self.figures = None
        self.arrived = False
        self.wants, self.icons = False, set()  # pictures of the windows, and the icons that already went
        self.writing = asyncio.Lock()

    async def tell(self, **message):
        data = json.dumps(message, ensure_ascii=False).encode()
        async with self.writing:
            await self.out.write_all(struct.pack('>I', len(data)) + data)

    async def hear(self):
        size = int.from_bytes(await self.into.read_exact(4), 'big')
        if size > LARGEST:
            raise ValueError('Mensagem grande demais.')
        message = json.loads(await self.into.read_exact(size))
        if not isinstance(message, dict):
            raise ValueError('Mensagem inválida.')
        return message

    async def enter(self):
        """Only a phone paired here goes on. A new one proves that it saw the code on this screen."""
        channel = await self.connection.accept_bi()
        self.out, self.into = channel.send(), channel.recv()
        hello = await self.hear()
        name = ' '.join(str(hello.get('nome') or 'Celular').split())[:40]
        known = phones()
        if self.id not in [phone['id'] for phone in known]:
            pairing = read_json(PAIRING, {})
            fresh = pairing.get('segredo') and pairing.get('ate', 0) > time.time()
            if not fresh or not hmac.compare_digest(str(hello.get('segredo') or '').encode(), pairing['segredo'].encode()):
                await self.tell(t='recusado', texto='Este celular não está pareado. Leia o código na Central, em Monitores e janelas, Celular.')
                return False
            PAIRING.unlink(missing_ok=True)  # one code, one phone
            write(PHONES, json.dumps([*known, {'id': self.id, 'nome': name, 'desde': int(time.time())}], ensure_ascii=False) + '\n')
        self.name = name
        return True

    async def introduce(self):
        self.environment, card = await asyncio.gather(asyncio.to_thread(session), asyncio.to_thread(network))
        arriving, self.arrived = not self.arrived, True
        self.screens = self.service.screens if self.environment else []
        if arriving and self.screens:
            await self.present(card)  # asking KDE takes a while: the phone opens with the monitors of the last time
            shown = self.screens
        else:
            shown = None
        self.screens = await self.monitors()
        if self.screens != shown:
            await self.present(card)
        self.service.changed()

    async def monitors(self):
        """Now and then KDE answers nothing: the monitors of the last time are worth more than none."""
        if self.environment:
            self.service.screens = await asyncio.to_thread(screens, self.environment) or self.service.screens
        return self.service.screens if self.environment else []

    async def present(self, card):
        # Where this computer is now: with it the phone does not have to ask the internet the next time.
        place = self.service.endpoint.addr()
        await self.tell(t='ola', nome=socket.gethostname(), sessao=bool(self.environment), telas=[
            {'nome': screen['nome'], 'rotulo': screen['rotulo'], 'largura': screen['largura'], 'altura': screen['altura']} for screen in self.screens],
            mac=card.get('mac', ''), rede=broadcast(card['placa']) if card else '', alexa=options().get('alexa', ''),
            app=APP_VERSION, baixar=APP_URL, rele=place.relay_url() or '', enderecos=place.direct_addresses())

    async def start_hands(self):
        command, extra = screen_command('--maos')
        self.hands = await asyncio.create_subprocess_exec(
            *command, env={**os.environ, **self.environment, **extra}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            limit=1 << 20)
        try:
            ready = await asyncio.wait_for(self.hands.stdout.readline(), 15)
        except asyncio.TimeoutError:
            ready = b''
        if not ready:
            await stop_process(self.hands, signal.SIGKILL)
            error = (await self.hands.stderr.read()).decode(errors='replace').strip().splitlines()
            self.hands = None
            raise RuntimeError(error[-1].partition(': ')[2] or error[-1] if error else 'O mouse e o teclado não responderam.')

        self.answers = asyncio.create_task(self.relay(self.hands.stdout))

    async def relay(self, answers):
        """What the process of the screen answers goes to the phone."""
        with contextlib.suppress(Exception):  # the connection ended; the main loop sees it too
            while line := await answers.readline():
                answer = json.loads(line)
                await self.tell(**answer)
                if answer.get('janelas') and self.wants:
                    await self.stop_figures()
                    self.figures = asyncio.create_task(self.illustrate(answer['janelas']))

    async def illustrate(self, windows):
        """After the list, what makes it easy to recognize: the icons and then a small picture of each window."""
        programs = {(window['arquivo'], window['classe']): None for window in windows}
        # Without a video card, KWin 6.8 closes itself when somebody asks for a picture.
        card = list(Path('/dev/dri').glob('renderD*')) or os.environ.get('CALLAS_REMOTO_FOTOS')
        order = {'icones': [{'arquivo': entry, 'classe': kind} for entry, kind in programs if (entry, kind) not in self.icons],
                 'janelas': [window['id'] for window in windows if not window['minimizada']] if card else []}
        command, extra = screen_command('--figuras')
        process = await asyncio.create_subprocess_exec(
            *command, env={**os.environ, **self.environment, **extra}, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, limit=1 << 20)
        try:
            process.stdin.write(json.dumps(order).encode())
            process.stdin.close()
            while line := await asyncio.wait_for(process.stdout.readline(), 15):
                figure = json.loads(line)
                await self.tell(**figure)
                if figure['t'] == 'icone':
                    self.icons.add((figure['arquivo'], figure['classe']))
        except (OSError, ValueError, asyncio.TimeoutError):
            pass  # the list works without them
        finally:
            await stop_process(process, signal.SIGTERM)

    async def stop_figures(self):
        figures, self.figures = self.figures, None
        if figures is not None:
            figures.cancel()
            await asyncio.gather(figures, return_exceptions=True)

    async def act(self, order):
        if self.hands is None or self.hands.returncode is not None:
            return
        self.hands.stdin.write(json.dumps(order).encode() + b'\n')
        try:
            await self.hands.stdin.drain()
        except ConnectionError:
            self.hands = None

    async def show(self, order):
        await self.hide()
        self.environment = await asyncio.to_thread(session)
        if not self.environment:
            await self.tell(t='sem-sessao')
            return
        self.screens = await self.monitors()
        screen = next((screen for screen in self.screens if screen['nome'] == order.get('tela')), None) or next(iter(self.screens), None)
        if screen is None:
            await self.tell(t='erro', texto='Nenhum monitor ligado no computador.')
            return
        level = order.get('nivel')
        fixed = level in range(len(LEVELS))
        if not fixed:
            paths = [path for path in self.connection.paths() if path.is_selected]
            level = 1 if paths and paths[0].is_relay else 0
        self.watch = Watch(self, screen, level, fixed)
        await self.tell(t='tela', nome=screen['nome'], largura=screen['largura'], altura=screen['altura'], nivel=level)
        self.watching = asyncio.create_task(self.stream(self.watch))
        self.service.changed()
        try:  # the picture does not wait for the mouse and the keyboard
            if self.hands is None or self.hands.returncode is not None:
                await self.start_hands()
            await self.act({'t': 'tela', 'nome': screen['nome'], 'lugar': [screen[name] for name in ('x', 'y', 'largura', 'altura')]})
        except RuntimeError as error:
            await self.tell(t='erro', texto=str(error))

    async def stream(self, watch):
        try:
            await watch.run()
            await self.tell(t='parou')
        except asyncio.CancelledError:
            raise
        except RuntimeError as error:
            await self.tell(t='erro', texto=str(error))
        except Exception:
            pass  # the connection ended; the main loop sees it too

    async def hide(self):
        watching, self.watching, self.watch = self.watching, None, None
        if watching is not None:
            watching.cancel()
            await asyncio.gather(watching, return_exceptions=True)
            self.service.changed()

    async def talk(self):
        await self.introduce()
        while True:
            # The phone says something every 5 seconds: silence is a lost network, and a pressed button is let go.
            order = await asyncio.wait_for(self.hear(), 16)
            match order.get('t'):
                case 'mouse' | 'botao' | 'mover' | 'soltar' | 'roda' | 'tecla' | 'texto':
                    await self.act(order)
                case 'janelas' | 'puxar':
                    if self.hands is None or self.hands.returncode is not None:
                        await self.tell(t='janelas', janelas=None)
                    if order['t'] == 'janelas':
                        self.wants = bool(order.get('figuras'))
                    else:
                        await self.stop_figures()
                    await self.act(order)
                case 'recebi':
                    if self.watch is not None and order['v'] == self.watch.number:
                        self.watch.received = int(order['n'])
                case 'ver':
                    await self.show(order)
                case 'parar':
                    await self.act({'t': 'soltar'})
                    await self.hide()
                case 'atualizar':
                    await self.introduce()
                case 'ping':
                    await self.tell(t='pong')
                case 'energia':
                    await self.power(order.get('a'))
                case 'entrar':
                    await self.login(order.get('senha'))

    async def login(self, password):
        """The password goes to the login screen, which checks it. It is never kept, shown or written anywhere."""
        if self.environment or await asyncio.to_thread(session):
            await self.introduce()
        elif not isinstance(password, str):  # the program of 4.1.6 did not ask for it
            await self.tell(t='erro', texto='Atualize o aplicativo para digitar a senha do Linux.')
        else:
            error = await asyncio.to_thread(administrator, 'senha', password)
            await self.tell(t='senha', certa=not error, texto=error)

    async def power(self, action):
        if action not in ('desligar', 'reiniciar', 'suspender'):
            return
        await self.tell(t='energia', a=action)
        await self.hide()
        error = await asyncio.to_thread(power, action, self.environment)
        if error:
            await self.tell(t='erro', texto=error)

    async def leave(self):
        await self.stop_figures()
        await self.hide()
        if self.hands is not None:
            if self.hands.returncode is None:
                self.hands.stdin.close()  # it lets go of what is pressed and ends
                try:
                    await asyncio.wait_for(self.hands.wait(), 3)
                except asyncio.TimeoutError:
                    self.hands.kill()


def administrator(action, typed='', card=()):
    """Part of Callas OS that may do it without a password. '' when it worked."""
    try:
        done = subprocess.run(['sudo', '-n', '--', '/usr/bin/python3', '-I', str(EXTRAS.resolve()), '--root-remoto', action, *card],
                              input=typed, capture_output=True, text=True, timeout=18)
    except (OSError, subprocess.SubprocessError):
        return 'O computador não respondeu a tempo.'
    if done.returncode == 0:
        return ''
    if (HERE / 'portable.json').is_file() or done.stderr.startswith('sudo:'):
        return 'Neste sistema isso só pode ser feito no próprio computador. No Callas OS funciona pelo celular.'
    return (done.stderr.strip().splitlines() or ['Não foi possível.'])[-1]


def allow_wheel():
    """Once per computer: the rule that lets the person's session make the virtual wheel. Only Callas OS does it without a password."""
    if not (HERE / 'portable.json').is_file() and not os.access('/dev/uinput', os.W_OK) and not WHEEL_RULE.is_file():
        administrator('roda')


def power(action, environment):
    if action == 'suspender':
        failed = subprocess.run(['systemctl', 'suspend'], stdin=subprocess.DEVNULL, capture_output=True).returncode
        return administrator(action) if failed else ''
    if environment:
        # Plasma closes the programs first, as in the menu. If one of them holds it, the system goes ahead.
        method = 'logoutAndShutdown' if action == 'desligar' else 'logoutAndReboot'
        query(['busctl', '--user', 'call', 'org.kde.Shutdown', '/Shutdown', 'org.kde.Shutdown', method], env={**os.environ, **environment})
        time.sleep(45)
    failed = subprocess.run(['systemctl', 'poweroff' if action == 'desligar' else 'reboot'], stdin=subprocess.DEVNULL, capture_output=True).returncode
    return administrator(action) if failed else ''


def keep_waking():
    """A new cable, another connection or a program that saves energy takes the signal away: the Central puts it back."""
    card = network()
    if (HERE / 'portable.json').is_file() or not card.get('cabo') or not options().get('acordar', True):
        return ''
    if wakes(card['placa']) and listening(card['placa']) is not False:
        return ''
    return administrator('acordar', card=(card['placa'],))


class Service:
    def __init__(self):
        self.visits, self.online, self.endpoint, self.news = set(), False, None, ''
        self.screens = []  # the monitors of the last time

    def changed(self):
        write(STATUS, json.dumps({'pid': os.getpid(), 'rede': self.online, 'conectados': [
            {'id': visit.id, 'nome': visit.name, 'vendo': visit.watch is not None} for visit in self.visits]}, ensure_ascii=False))
        self.card()

    def card(self):
        """The card of the login and of the lock screen: only the phone that arrived last, and nothing private."""
        if not CARD.parent.is_dir():
            return  # Callas OS makes the folder; elsewhere there is no card
        phone = max(self.visits, key=lambda visit: visit.since, default=None)
        state = 'aguardando' if phone is None else 'conectado' if phone.environment else 'senha'
        name = re.sub(r'["\\\\]', '', phone.name) if phone else ''
        try:
            write(CARD, f'[remoto]\nbatida={int(time.time())}\nestado={state}\nnome="{name}"\ninternet={int(self.online)}\n'
                        f'ligado={int(time.time() - time.clock_gettime(time.CLOCK_BOOTTIME))}\nnovidades={self.news}\n', 0o644)
        except OSError:
            pass  # of another person of this computer

    async def waking(self):
        """After each start, and from time to time. A card that refuses is not asked again until the next start."""
        await asyncio.sleep(20)
        while True:
            await asyncio.to_thread(allow_wheel)
            error = await asyncio.to_thread(keep_waking)
            if error:
                print('Ligar pela rede:', error, flush=True)
                return
            await asyncio.sleep(600)

    async def updates(self):
        """How many programs of the system have a new version: every six hours, and after each change in them."""
        last, when = None, 0
        while shutil.which('checkupdates'):
            try:
                packages = Path('/var/lib/pacman/local').stat().st_mtime_ns
            except OSError:
                return
            if self.online and (packages != last or time.monotonic() - when > 6 * 3600):
                process = await asyncio.create_subprocess_exec(
                    'checkupdates', '--nocolor', env={**os.environ, 'CHECKUPDATES_DB': str(LIVE / 'pacotes')},
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                try:
                    out, _ = await asyncio.wait_for(process.communicate(), 180)
                except asyncio.TimeoutError:
                    out = b''
                finally:
                    await stop_process(process, signal.SIGTERM)
                self.news = str(len(out.splitlines())) if process.returncode in (0, 2) else ''
                last, when = packages, time.monotonic()
                self.card()
            await asyncio.sleep(30)

    async def receive(self, incoming):
        visit = None
        try:
            connecting = await asyncio.wait_for(incoming.accept(), 20)
            connection = await asyncio.wait_for(connecting.connect(), 20)
            visit = Visit(self, connection)
            if not await asyncio.wait_for(visit.enter(), 20):
                await asyncio.sleep(2)  # time for the answer to arrive
                return
            self.visits.add(visit)
            self.changed()
            await visit.talk()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            print(f'Conexão encerrada: {type(error).__name__}', flush=True)
        finally:
            if visit is not None:
                self.visits.discard(visit)
                await visit.leave()
                try:
                    visit.connection.close(0, b'')
                except Exception:
                    pass
                self.changed()

    async def look(self, mark):
        """Whether the network is up, phones taken out by the person, and a new version of this file."""
        while True:
            await asyncio.sleep(5)
            online = any(relay.is_connected for relay in self.endpoint.home_relay_status())
            if online != self.online:
                self.online = online
                self.changed()
            if self.visits:
                # Somebody entered or left at the computer itself: the phone and the card follow.
                opened = bool(await asyncio.to_thread(session))
                for visit in list(self.visits):
                    if bool(visit.environment) != opened:
                        with contextlib.suppress(Exception):
                            await asyncio.wait_for(visit.introduce(), 10)
            self.card()  # it also says that this service is alive
            allowed = {phone['id'] for phone in phones()}
            for visit in list(self.visits):
                if visit.id not in allowed:
                    visit.connection.close(1, b'')
            if not self.visits and file_mark() != mark:
                return  # systemd opens the new one

    async def run(self):
        module = iroh()
        module.iroh_ffi.uniffi_set_default_event_loop(asyncio.get_running_loop())
        settings = {'secret_key': secret_key(), 'alpns': [ALPN]}
        if os.environ.get('CALLAS_REMOTO_LOCAL'):  # tests without the internet
            settings['preset'] = module.preset_minimal()
            settings['relay_mode'] = module.RelayMode.disabled()
            settings['bind_addr'] = os.environ['CALLAS_REMOTO_LOCAL']
        else:
            settings['preset'] = module.preset_n0()
        self.endpoint = await module.Endpoint.bind(module.EndpointOptions(**settings))
        self.changed()
        tasks = set()
        looking = asyncio.create_task(self.look(file_mark()))
        accepting = asyncio.create_task(self.accept(tasks))
        counting = asyncio.create_task(self.updates())
        waking = asyncio.create_task(self.waking())
        ending = asyncio.Event()
        for number in (signal.SIGTERM, signal.SIGINT):
            asyncio.get_running_loop().add_signal_handler(number, ending.set)
        waiting = asyncio.create_task(ending.wait())
        await asyncio.wait({looking, accepting, waiting}, return_when=asyncio.FIRST_COMPLETED)
        for task in (looking, accepting, waiting, counting, waking, *tasks):
            task.cancel()
        await asyncio.gather(looking, accepting, waiting, counting, *tasks, return_exceptions=True)
        STATUS.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            CARD.unlink(missing_ok=True)
        try:
            await asyncio.wait_for(self.endpoint.close(), 5)
        except asyncio.TimeoutError:
            pass

    async def accept(self, tasks):
        while (incoming := await self.endpoint.accept_next()) is not None:
            if len(tasks) >= 16:
                await incoming.refuse()
                continue
            task = asyncio.create_task(self.receive(incoming))
            tasks.add(task)
            task.add_done_callback(tasks.discard)


def file_mark():
    try:
        return Path(__file__).stat().st_mtime_ns
    except OSError:
        return 0


# --- The code on the screen ----------------------------------------------------

def qr(text):
    """QR code of a short text, as rows of 0 and 1: letters as bytes, correction level L, versions 1 to 9."""
    data = text.encode()
    #  version: (letters that fit, correction bytes of each block, blocks)
    room = {1: (17, 7, 1), 2: (32, 10, 1), 3: (53, 15, 1), 4: (78, 20, 1), 5: (106, 26, 1), 6: (134, 18, 2), 7: (154, 20, 2), 8: (192, 24, 2), 9: (230, 30, 2)}
    version = next((number for number, (letters, _, _) in room.items() if len(data) <= letters), None)
    if version is None:
        raise ValueError('Texto grande demais para o código.')
    letters, extra, blocks = room[version]
    total = letters + 2
    bits = f'0100{len(data):08b}' + ''.join(f'{byte:08b}' for byte in data) + '0000'
    words = [int(bits[place:place + 8], 2) for place in range(0, len(bits), 8)]
    words += [(236, 17)[place % 2] for place in range(total - len(words))]

    def times(a, b):
        out = 0
        while b:
            out ^= a if b & 1 else 0
            a, b = a << 1 ^ (0x11d if a & 128 else 0), b >> 1
        return out
    generator, root = [1], 1
    for _ in range(extra):
        generator = [a ^ times(b, root) for a, b in zip([*generator, 0], [0, *generator])]
        root = times(root, 2)

    def correction(block):
        rest = [*block, *[0] * extra]
        for place in range(len(block)):
            if factor := rest[place]:
                for step, value in enumerate(generator):
                    rest[place + step] ^= times(value, factor)
        return rest[-extra:]
    size = total // blocks
    parts = [words[place:place + size] for place in range(0, total, size)]
    ends = [correction(part) for part in parts]
    stream = [part[place] for place in range(size) for part in parts] + [end[place] for place in range(extra) for end in ends]

    side = 17 + 4 * version
    grid = [[None] * side for _ in range(side)]

    def square(row, column, reach, dark):
        for y in range(-reach, reach + 1):
            for x in range(-reach, reach + 1):
                if 0 <= row + y < side and 0 <= column + x < side:
                    grid[row + y][column + x] = int(max(abs(y), abs(x)) in dark)
    for place in range(side):
        grid[6][place] = grid[place][6] = 1 - place % 2
    for row, column in ((3, 3), (3, side - 4), (side - 4, 3)):
        square(row, column, 4, (0, 1, 3))
    marks = [] if version == 1 else [6, side - 7] if version < 7 else [6, (side - 1) // 2, side - 7]
    for row in marks:
        for column in marks:
            if (row, column) not in ((6, 6), (6, side - 7), (side - 7, 6)):
                square(row, column, 2, (0, 2))
    if version >= 7:
        rest = version
        for _ in range(12):
            rest = rest << 1 ^ (rest >> 11) * 0x1f25
        code = version << 12 | rest
        for place in range(18):
            row, column = place // 3, side - 11 + place % 3
            grid[row][column] = grid[column][row] = code >> place & 1
    mask = 0  # (row + column) even
    rest = 1 << 3 | mask
    for _ in range(10):
        rest = rest << 1 ^ (rest >> 9) * 0x537
    code = ((1 << 3 | mask) << 10 | rest) ^ 0x5412
    for place in range(15):
        value = code >> place & 1
        near = place if place < 6 else place + 1 if place < 8 else None
        if near is not None:
            grid[near][8] = value
        else:
            grid[8][7 if place == 8 else 14 - place] = value
        if place < 8:
            grid[8][side - 1 - place] = value
        else:
            grid[side - 15 + place][8] = value
    grid[side - 8][8] = 1
    bits = iter(''.join(f'{word:08b}' for word in stream))
    column, up = side - 1, True
    while column > 0:
        if column == 6:
            column -= 1
        for row in range(side - 1, -1, -1) if up else range(side):
            for x in (column, column - 1):
                if grid[row][x] is None:
                    grid[row][x] = int(next(bits, '0')) ^ ((row + x) % 2 == 0)
        column, up = column - 2, not up
    return [''.join(map(str, row)) for row in grid]


# --- The application by the USB cable -------------------------------------------

def adb_program():
    """The one of the system; without it, the one of Google in the folder of the person, without a password."""
    if found := shutil.which('adb'):
        return found
    program = ADB_FILES / 'platform-tools/adb'
    if program.is_file():
        return str(program)
    if os.uname().machine != 'x86_64':
        raise RuntimeError('Instale o adb pelo seu sistema (pacote android-tools ou adb) e tente de novo.')
    FILES.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.baixando-', dir=FILES) as scratch:
        package, new = Path(scratch) / 'adb.zip', Path(scratch) / 'nova'
        try:
            download(ADB_URL, package, hashlib.sha1(), ADB_SHA1)
        except OSError as error:
            raise RuntimeError('Não consegui baixar a ferramenta do cabo USB. Confira a internet e tente de novo.') from error
        with zipfile.ZipFile(package) as archive:
            archive.extractall(new)
        (new / 'platform-tools/adb').chmod(0o755)  # a zip opened by Python loses the permissions
        shutil.rmtree(ADB_FILES, ignore_errors=True)
        new.rename(ADB_FILES)
    return str(program)


def adb_running():
    with socket.socket() as link:
        link.settimeout(1)
        return link.connect_ex(('127.0.0.1', int(os.environ.get('ANDROID_ADB_SERVER_PORT') or 5037))) == 0


def adb(program, *arguments, wait=20):
    try:
        done = subprocess.run([program, *arguments], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace', timeout=wait)
    except subprocess.TimeoutExpired:
        return 1, 'timeout'
    return done.returncode, done.stdout + done.stderr


def cable_phones(text):
    """(serial, state, model) of what 'adb devices -l' found by cable, without emulators and Wi-Fi."""
    found = []
    for line in text.splitlines():
        if match := re.match(r'(\S+)\s+(device|unauthorized|authorizing|connecting|offline|no permissions)\b(.*)', line):
            if ' usb:' in line:
                model = re.search(r' model:(\S+)', line)
                found.append((match[1], match[2], model[1].replace('_', ' ') if model else ''))
    return found


def samsung_on_the_cable(root=Path('/sys/bus/usb/devices')):
    for path in root.glob('*/idVendor'):
        with contextlib.suppress(OSError):
            if path.read_text().strip() == '04e8':
                return True
    return False


def cable_phone(program, patience=60):
    """Waits while the person answers the question that the phone makes."""
    end, quiet = time.monotonic() + patience, time.monotonic() + min(patience, 8)
    while True:
        code, text = adb(program, 'devices', '-l')
        if code:
            raise RuntimeError('A ferramenta do cabo USB não abriu. Tente de novo.')
        found = cable_phones(text)
        if len(found) > 1:
            raise RuntimeError('Há mais de um celular no cabo. Deixe só um e tente de novo.')
        state = found[0][1] if found else ''
        if state == 'device':
            return found[0][0], found[0][2]
        if time.monotonic() >= (end if state else quiet):
            break
        time.sleep(1)
    if state == 'no permissions':
        raise RuntimeError('O computador não teve acesso ao celular. Tire o cabo, espete de novo e tente outra vez.')
    if state in ('unauthorized', 'authorizing'):
        raise RuntimeError('Falta a sua permissão. Desbloqueie o celular, toque em Permitir na pergunta sobre a depuração USB e tente de novo.')
    if state:
        raise RuntimeError('O celular não respondeu. Tire o cabo, espete de novo e tente outra vez.')
    if samsung_on_the_cable():
        raise RuntimeError('O celular está no cabo, mas a Depuração USB está desligada. Siga os passos 1 e 2 e tente de novo.')
    raise RuntimeError('Nenhum celular no cabo. Confira se a Depuração USB está ligada e se o cabo também passa dados: alguns só carregam.')


REFUSALS = {
    'UPDATE_INCOMPATIBLE': 'O celular tem um Callas OS com outra assinatura. Apague o aplicativo dele e tente de novo.',
    'VERSION_DOWNGRADE': 'O celular já tem uma versão mais nova do Callas OS.',
    'INSUFFICIENT_STORAGE': 'Falta espaço no celular.',
    'OLDER_SDK': 'Este Android é antigo demais. O aplicativo precisa do Android 8 ou mais novo.',
    'USER_RESTRICTED': 'O celular recusou a instalação. Desligue o Bloqueador automático dele, em Segurança e privacidade, e tente de novo.',
    'VERIFICATION': 'A proteção do celular recusou o aplicativo. Desligue o Bloqueador automático, em Segurança e privacidade, e tente de novo.',
    'ABORTED': 'A instalação foi recusada no celular. Tente de novo e aceite a pergunta que aparecer nele.',
}


def install_by_cable():
    program, before = adb_program(), adb_running()
    try:
        serial, model = cable_phone(program)
        with tempfile.TemporaryDirectory(prefix='callas-os-') as scratch:
            package = Path(scratch) / 'callas-os.apk'
            try:
                download(APP_URL, package)
            except OSError as error:
                raise RuntimeError('Não consegui baixar o aplicativo. Confira a internet e tente de novo.') from error
            code, text = adb(program, '-s', serial, 'install', '-r', str(package), wait=180)
        if code or 'Success' not in text:
            reason = re.search(r'INSTALL_[A-Z_]+', text)
            raise RuntimeError(next((words for name, words in REFUSALS.items() if reason and name in reason[0]),
                                    'O celular não aceitou a instalação' + (f' ({reason[0]}).' if reason else '. Confira o cabo e tente de novo.')))
        adb(program, '-s', serial, 'shell', 'am', 'start', '-n', APP_NAME + '/.Principal')  # opens it, ready to read the code
        return model
    finally:
        if not before:
            adb(program, 'kill-server')


# --- What the Central asks ---------------------------------------------------

def running():
    state = read_json(STATUS, {})
    try:
        os.kill(int(state.get('pid', 0)) or -10 ** 9, 0)
    except (OSError, ValueError, OverflowError):
        return {}
    return state


def state():
    card, live = network(), running()
    pairing = read_json(PAIRING, {})
    return {'ativo': UNIT_FILE.is_file(), 'funcionando': bool(live), 'rede': live.get('rede', False),
            'celulares': [{**phone, 'conectado': phone['id'] in [visit['id'] for visit in live.get('conectados', [])]} for phone in phones()],
            'pareando': pairing.get('ate', 0) > time.time(), 'computador': socket.gethostname(),
            **({**card, 'liga': wakes(card['placa']), 'escuta': listening(card['placa'])} if card else
               {'placa': '', 'mac': '', 'cabo': False, 'liga': False, 'escuta': None}),
            'alexa': options().get('alexa', ''), 'baixar': APP_URL}


def service_command():
    # The file itself: a link in the profile goes away when the system receives the next version.
    return [sys.executable, str(Path(__file__).resolve())]


def enable():
    print('==> Preparando a conexão', flush=True)
    install_library()
    own_python()
    secret_key()
    quoted = ' '.join('"' + part.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%') + '"' for part in service_command())
    write(UNIT_FILE, '[Unit]\nDescription=Callas Remoto: controle pelo celular\nAfter=network-online.target\n\n'
          f'[Service]\nExecStart={quoted} --servir\nEnvironment=PYTHONUNBUFFERED=1\nRestart=always\nRestartSec=5\n\n'
          '[Install]\nWantedBy=default.target\n', 0o644)
    for command in (['daemon-reload'], ['enable', UNIT], ['restart', UNIT]):
        done = subprocess.run(['systemctl', '--user', *command], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if done.returncode:
            raise RuntimeError(done.stderr.strip() or 'O serviço não iniciou.')
    # It answers already on the login screen, before anyone comes in.
    account = pwd.getpwuid(os.getuid()).pw_name
    if not (Path('/var/lib/systemd/linger') / account).is_file():
        if subprocess.run(['loginctl', 'enable-linger', account], stdin=subprocess.DEVNULL, capture_output=True).returncode == 0:
            write(OPTIONS, json.dumps({**options(), 'antes_do_login': True}) + '\n')
    for _ in range(50):
        if running():
            break
        time.sleep(.1)
    print('Ativado. Agora leia o código com o aplicativo no celular.')


def disable():
    subprocess.run(['systemctl', '--user', 'disable', '--now', UNIT], stdin=subprocess.DEVNULL, capture_output=True)
    UNIT_FILE.unlink(missing_ok=True)
    subprocess.run(['systemctl', '--user', 'daemon-reload'], stdin=subprocess.DEVNULL, capture_output=True)
    ENTRY.unlink(missing_ok=True)
    PAIRING.unlink(missing_ok=True)
    if WHEEL_RULE.is_file():
        administrator('sem-roda')
    if options().get('antes_do_login'):
        subprocess.run(['loginctl', 'disable-linger', pwd.getpwuid(os.getuid()).pw_name], stdin=subprocess.DEVNULL, capture_output=True)
        write(OPTIONS, json.dumps({name: value for name, value in options().items() if name != 'antes_do_login'}) + '\n')
    print('Desativado. Nenhum celular alcança este computador.')


def public_key():
    module = iroh()
    return str(module.SecretKey.from_bytes(secret_key()).public())


def pair():
    """What the code on the screen says. It works once, for ten minutes."""
    secret = secrets.token_urlsafe(16)
    write(PAIRING, json.dumps({'segredo': secret, 'ate': time.time() + PAIRING_TIME}))
    return f'callasos://parear?id={public_key()}&s={secret}'


def monkey_address(text):
    """The site shows the request in many shapes, a command of the terminal first. Whatever was copied, the address comes out."""
    found = re.search(r'https://api-v\d+\.voicemonkey\.io/trigger\b', text)
    if not found:
        return text
    text = text.replace('\\"', '"')
    token = re.search(r'(?:\btoken["\']?\s*[:=]\s*["\']?|Bearer\s+)([\w.~-]+)', text)
    device = re.search(r'\bdevice["\']?\s*[:=]\s*\[?\s*["\']?([\w.~-]+)', text)
    return f'{found[0]}?token={token[1]}&device={device[1]}' if token and device else text


def set_alexa(address):
    address = monkey_address(address.strip())
    if address and not re.fullmatch(r'https://[A-Za-z0-9.-]+(:\d+)?/\S{1,1900}', address):
        raise ValueError('Cole o endereço completo, começando com https://')
    # Another page of the same site answers "ok" without waking anything, and the phone would believe it.
    if 'voicemonkey.io' in address and not (re.match(r'https://api-v\d+\.voicemonkey\.io/trigger\?', address)
                                            and 'token=' in address and 'device=' in address):
        raise ValueError('Esse não é o endereço do gatilho. No Playground da Voice Monkey, escolha Routine Trigger e copie o GET URL.')
    write(OPTIONS, json.dumps({**options(), 'alexa': address}) + '\n')


def set_waking(card, on):
    """The choice stays: turned off by the person, the service does not turn it on again."""
    before = options()
    write(OPTIONS, json.dumps({**before, 'acordar': on}) + '\n')
    done = subprocess.run([sys.executable, str(EXTRAS), '--ligar-pela-rede', card, 'sim' if on else 'nao'], stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if done.returncode:
        write(OPTIONS, json.dumps(before) + '\n')
        raise RuntimeError((done.stderr.strip().splitlines() or ['Não foi possível.'])[-1])


def main(arguments):
    if os.geteuid() == 0 and not os.environ.get('CALLAS_REMOTO_SESSAO'):
        raise ValueError('Execute como o usuário da sessão gráfica.')
    match arguments:
        case ['--servir']:
            asyncio.run(Service().run())
        case ['--maos']:
            Hands().run()
        case ['--fotos', screen, width, rate]:
            Photos(screen, int(width), int(rate)).run()
        case ['--figuras']:
            Figures().run(json.load(sys.stdin))
        case ['--estado']:
            print(json.dumps(state(), ensure_ascii=False))
        case ['--aplicativo']:
            print(json.dumps({'endereco': APP_URL, 'desenho': qr(APP_URL)}))
        case ['--instalar-pelo-cabo']:
            print(json.dumps({'celular': install_by_cable()}, ensure_ascii=False))
        case ['--ativar']:
            enable()
        case ['--desativar']:
            disable()
        case ['--remover']:
            disable()
            shutil.rmtree(FILES, ignore_errors=True)
            shutil.rmtree(PRIVATE, ignore_errors=True)
        case ['--parear']:
            code = pair()
            print(json.dumps({'codigo': code, 'segundos': PAIRING_TIME, 'desenho': qr(code)}))
        case ['--esquecer', phone]:
            write(PHONES, json.dumps([known for known in phones() if known['id'] != phone], ensure_ascii=False) + '\n')
        case ['--acordar', card, ('sim' | 'nao') as wanted]:
            set_waking(card, wanted == 'sim')
        case ['--alexa', address]:
            set_alexa(address)
        case _:
            raise ValueError('Operação inválida.')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as error:
        print(str(error) or type(error).__name__, file=sys.stderr)
        sys.exit(1)
