#!/usr/bin/env python3
"""Tray icon of the Central while its window is closed.

It uses only the Python standard library and speaks D-Bus by itself: loading Qt just to
keep an icon would cost about ten times more memory, all day, on a computer with little RAM.
"""
import fcntl
import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import struct
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
GUI = HERE / 'callas-update-gui.py'
HOME = Path.home()
CONFIG = Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config')
STATE = Path(os.environ.get('XDG_STATE_HOME') or HOME / '.local/state') / 'callas-central'
DATA = Path(os.environ.get('XDG_DATA_HOME') or HOME / '.local/share')
RUNTIME = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
SETTINGS = STATE / 'configuracoes.json'
ANNOUNCED = STATE / 'versao-avisada'
UPDATED = STATE / 'atualizada-sozinha'  # The Central updated by itself and the person has not opened it since.
AUTOSTART = CONFIG / 'autostart/io.github.Callas157.Central.Bandeja.desktop'
LOCK = RUNTIME / 'callas-bandeja.lock'
SYSTEM_LOCK = Path('/run/put-update.lock')  # Held by a Callas OS Update, also one started in the terminal.
WINDOW_LOCK = RUNTIME / 'callas-update-gui.lock'  # Held by the open window.
UPDATE_LOCK = RUNTIME / 'callas-atualizacao.lock'  # Held by the update made without a window.
PORTABLE = HERE / 'portable.json'
RELEASE = Path('/etc/callas-os/release.json')
SYSTEM, COPY = Path('/usr/local/lib/callas-update'), DATA / 'callas-os/central'  # See central_copy() in the window.
# The same questions and the same pace of the open window: the exact commit, then its version.
REFS = 'https://github.com/Callas157/arch-install.git/info/refs?service=git-upload-pack'
PUBLISHED = 'https://raw.githubusercontent.com/Callas157/arch-install/{}/programas-callas-os/atualizador/VERSION'
INTERVAL = 60
PAUSE_DAYS = 1, 396  # Shortest and longest pause: up to the end of the same month of the next year.
CENTRAL_PAUSE, SYSTEM_PAUSE = 'pausa_ate', 'sistema_pausado_ate'
RETRY = 60 * 60  # After an automatic update that failed.
BUSY = 4  # Answer of the automatic update when there was nothing for it to do now.
ICON, ICON_NEW, ICON_UPDATED = 'callas-central-bandeja', 'callas-central-bandeja-nova', 'callas-central-bandeja-atualizada'
ITEM, MENU = '/StatusNotifierItem', '/MenuBar'
WATCHER = 'org.kde.StatusNotifierWatcher'
NOTICES, NOTICES_PATH = 'org.freedesktop.Notifications', '/org/freedesktop/Notifications'


# Choices of the person, also read and written by the Configurações page.

def atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'{path.name}.{os.getpid()}.new')
    try:
        temporary.write_text(text, encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def background():
    return read_json(SETTINGS).get('segundo_plano') is True


def starts_with_system():
    """The file is what KDE follows, so removing it in the KDE settings also counts here."""
    try:
        text = AUTOSTART.read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return False
    return background() and not re.search(r'(?mi)^Hidden\s*=\s*true\s*$', text)


def quoted(value):
    """One argument of Exec=, as the Desktop Entry specification asks."""
    value = re.sub(r'(["`$\\])', r'\\\1', str(value)).replace('%', '%%')
    return '"' + value.replace('\\', '\\\\') + '"'


def copy_version():
    """Version of the Central kept in the profile on Callas OS, while it is newer than the one of the system."""
    version, release = read_json(COPY / 'versao.json').get('version'), read_json(RELEASE)
    known = [release[name] for name in ('version', 'target') if release.get(name)]
    ready = known and all(newer(version, other) for other in known)
    return version if ready and (COPY / Path(__file__).name).is_file() else None


def program_folder():
    if HERE not in (SYSTEM, COPY.resolve()) or not (SYSTEM / Path(__file__).name).is_file():
        return HERE
    return COPY.resolve() if copy_version() else SYSTEM


def command():
    return [sys.executable, '-I', '-S', str(program_folder() / Path(__file__).name)]


def set_background(enabled):
    atomic(SETTINGS, json.dumps({**read_json(SETTINGS), 'segundo_plano': bool(enabled)}) + '\n')
    if not enabled:
        AUTOSTART.unlink(missing_ok=True)


def set_start_with_system(enabled):
    if not enabled:
        AUTOSTART.unlink(missing_ok=True)
        return
    set_background(True)
    program = ' '.join(quoted(part) if '/' in part else part for part in command())
    atomic(AUTOSTART, '[Desktop Entry]\nType=Application\nName=Central Callas OS\n'
           'Comment=Ícone da Central ao lado do relógio\n'
           f'Exec={program}\nIcon=callas-update\nTerminal=false\nOnlyShowIn=KDE;\nX-KDE-autostart-phase=2\n')


def automatic():
    return read_json(SETTINGS).get('atualizar_sozinha') is True


def set_automatic(enabled):
    """With the window closed, it is the icon beside the clock that updates: one choice turns on the other."""
    settings = {**read_json(SETTINGS), 'atualizar_sozinha': bool(enabled)}
    if enabled:
        settings['segundo_plano'] = True
    atomic(SETTINGS, json.dumps(settings) + '\n')


def updated():
    """{'de': version, 'para': version} of an automatic update not seen yet, or {}."""
    mark = read_json(UPDATED)
    return mark if all(isinstance(mark.get(name), str) and mark[name] for name in ('de', 'para')) else {}


def mark_updated(before, after):
    # Two updates before the person looks: tell from the first one.
    atomic(UPDATED, json.dumps({'de': updated().get('de', before), 'para': after}) + '\n')


def changed_titles(before, after):
    """What the versions after `before` brought, the newest first, from the history sent with the Central."""
    try:
        text = HERE.joinpath('CHANGELOG.md').read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return []
    found = []
    for part in re.split(r'(?m)^## ', text)[1:]:
        version = re.match(r'\d+\.\d+\.\d+', part)
        if version and newer(version[0], before) and not newer(version[0], after):
            found += re.findall(r'(?m)^- \*\*([^*]+?):?\*\*', part)
    return found


def held(path):
    """Whether some process holds this lock. Only looks: taking it, even for a moment, could stop its owner."""
    try:
        number = os.stat(path).st_ino
        locks = Path('/proc/locks').read_text(encoding='ascii')
    except (OSError, UnicodeError):
        return False
    return bool(re.search(rf'(?m)^\d+: FLOCK .*:{number} ', locks))


def paused_until(what=CENTRAL_PAUSE):
    """When the updates of the Central, or of the system, come back, in seconds since 1970; 0 when not paused."""
    until = read_json(SETTINGS).get(what)
    if type(until) not in (int, float):
        return 0
    # A clock that went back must not turn it into a pause without end. One hour more for daylight saving time.
    return until if 0 < until - time.time() <= PAUSE_DAYS[1] * 86400 + 3600 else 0


def set_pause(days, what=CENTRAL_PAUSE):
    """Pause for this many days, up to this same time of the last one. 0 ends the pause."""
    settings = read_json(SETTINGS)
    settings.pop(what, None)
    if days:
        if not PAUSE_DAYS[0] <= days <= PAUSE_DAYS[1]:
            raise ValueError('A pausa vai de amanhã até um ano.')
        now = time.localtime()
        settings[what] = time.mktime((now.tm_year, now.tm_mon, now.tm_mday + days, *now[3:6], 0, 0, -1))
    atomic(SETTINGS, json.dumps(settings) + '\n')


# One icon per person: the lock says who has it.

def take_lock():
    lock = open(LOCK, 'a+', encoding='ascii')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        return None
    return lock


def signal_running(number):
    """Reach the running icon. A process id is only trusted while its owner holds the lock."""
    lock = take_lock()
    if lock is not None:
        lock.close()
        return False
    try:
        os.kill(int(LOCK.read_text(encoding='ascii')), number)
    except (OSError, ValueError):
        return False
    return True


def stop():
    if not signal_running(signal.SIGTERM):
        return
    for _ in range(40):
        lock = take_lock()
        if lock is not None:
            lock.close()
            return
        time.sleep(.05)


def installed():
    release = read_json(PORTABLE) if PORTABLE.is_file() else read_json(RELEASE)
    version = release.get('version') if PORTABLE.is_file() else copy_version() or release.get('version')
    return version, not PORTABLE.is_file() and release.get('status') in ('pending', 'incomplete')


def newer(published, current):
    values = []
    for text in (published, current):
        if not isinstance(text, str) or not re.fullmatch(r'\d{1,6}\.\d{1,6}\.\d{1,6}', text, re.ASCII):
            return False
        values.append(tuple(map(int, text.split('.'))))
    return values[0] > values[1]


def public_name(version):
    """Same rule of version_name() in the window: since 4.0 the third number stays out of the screen."""
    numbers = version.split('.')
    return '.'.join(numbers[:2]) if len(numbers) == 3 and numbers[0].isdecimal() and int(numbers[0]) >= 4 else version


def claim_notice(version):
    """True for only one of the window and the icon, and only once per version, even after a restart."""
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        with open(ANNOUNCED, 'a+', encoding='utf-8') as record:
            fcntl.flock(record, fcntl.LOCK_EX)
            record.seek(0)
            if record.read().strip() == version:
                return False
            record.truncate(0)
            record.write(version)
    except (OSError, UnicodeError):
        return False  # Without a record, the same notice would come back every minute.
    return True


# The shield of the Central in one colour. Plasma paints it with the colour of the panel,
# so it is white on a dark panel and dark on a light one.

DOTS = {ICON: '',
        ICON_NEW: '<circle class="ColorScheme-Highlight" fill="currentColor" cx="55" cy="54" r="11"/>',
        # Always green, whatever the colours of the person are: blue waits for you, green is already done.
        ICON_UPDATED: '<circle fill="#3ddc84" cx="55" cy="54" r="11"/>'}


def drawing(name=ICON):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="-4 -4 72 72">'
            '<defs><style type="text/css" id="current-color-scheme">.ColorScheme-Text{color:#fcfcfc;}'
            '.ColorScheme-Highlight{color:#57cff4;}</style></defs>'
            '<g class="ColorScheme-Text" fill="currentColor">'
            '<path d="M58 10 32 2 6 10V31C6 46 17 56.500 32 62 43 58 51.700 51.300 55.700 42.500L46.500 '
            '38.500C43.800 44.500 39.200 48.900 32 52 21.500 47.500 15.500 40.500 15.500 31V17L32 12 48.500 '
            '17V24L58 20Z"/>'
            '<path d="M32.500 18.500 42 31.500 32.500 44.500 23 31.500Z"/></g>' + DOTS[name] + '</svg>\n')


def write_icons():
    changed = False
    for name in DOTS:
        path = DATA / 'icons/hicolor/scalable/status' / f'{name}.svg'
        try:
            same = path.read_text(encoding='utf-8') == drawing(name)
        except (OSError, UnicodeError):
            same = False
        if not same:
            atomic(path, drawing(name))
            changed = True
    return changed


def remove():
    """Used when the Central is uninstalled."""
    stop()
    for path in (AUTOSTART, SETTINGS, ANNOUNCED, UPDATED,
                 *(DATA / 'icons/hicolor/scalable/status' / f'{name}.svg' for name in DOTS)):
        path.unlink(missing_ok=True)


def place_name():
    """Name that puts the shield between Callas Periféricos and the network icon.

    Plasma does not let anyone drag these icons: it orders them by category and, inside it, by this name.
    The network icon is called Redes, Réseaux or Reti in some languages and Networks or Netzwerke in others,
    so the shield goes after or before Periféricos. The name on screen is the one of the tooltip."""
    language = next((value for name in ('LC_ALL', 'LC_MESSAGES', 'LANG') if (value := os.environ.get(name))), 'C')
    if language.partition('.')[0] not in ('C', 'POSIX'):
        language = os.environ.get('LANGUAGE', '').partition(':')[0] or language
    before = re.split(r'[_.@-]', language)[0].lower() in ('c', 'posix', 'en', 'de', 'nl', 'da', 'nb', 'nn', 'sv')
    return 'Painel Central Callas OS' if before else 'Programa Central Callas OS'


# D-Bus messages. A variant is the pair (signature, value).

ALIGN = {'y': 1, 'g': 1, 'v': 1, 'n': 2, 'q': 2, 'b': 4, 'i': 4, 'u': 4, 's': 4, 'o': 4, 'a': 4, 'h': 4,
         'x': 8, 't': 8, 'd': 8, '(': 8, '{': 8}
NUMBERS = {'y': 'B', 'n': 'h', 'q': 'H', 'b': 'I', 'i': 'i', 'u': 'I', 'x': 'q', 't': 'Q', 'd': 'd', 'h': 'I'}


def split_signature(signature):
    parts, start, depth = [], 0, 0
    for index, char in enumerate(signature):
        depth += (char in '({') - (char in ')}')
        if depth == 0 and char != 'a':
            parts.append(signature[start:index + 1])
            start = index + 1
    return parts


def pad(out, size):
    out.extend(bytes(-len(out) % size))


def write_value(out, kind, value):
    char = kind[0]
    pad(out, ALIGN[char])
    if char in NUMBERS:
        out += struct.pack('<' + NUMBERS[char], value)
    elif char in 'so':
        data = value.encode()
        out += struct.pack('<I', len(data)) + data + b'\0'
    elif char == 'g':
        out += bytes((len(value),)) + value.encode() + b'\0'
    elif char == 'v':
        write_value(out, 'g', value[0])
        write_value(out, *value)
    elif kind == 'ay' and isinstance(value, bytes):  # The drawing of an icon has thousands of them.
        out += struct.pack('<I', len(value)) + value
    elif char == 'a':
        place = len(out)
        out += bytes(4)
        pad(out, ALIGN[kind[1]])
        start = len(out)
        for item in value.items() if isinstance(value, dict) else value:
            write_value(out, kind[1:], item)
        struct.pack_into('<I', out, place, len(out) - start)
    else:
        for part, item in zip(split_signature(kind[1:-1]), value, strict=True):
            write_value(out, part, item)


def read_value(data, place, kind, order):
    """Return the value and the place after it."""
    char = kind[0]
    place += -place % ALIGN[char]
    if char in NUMBERS:
        size = struct.calcsize(NUMBERS[char])
        value = struct.unpack_from(order + NUMBERS[char], data, place)[0]
        return (bool(value) if char == 'b' else value), place + size
    if char in 'so':
        size = struct.unpack_from(order + 'I', data, place)[0]
        return data[place + 4:place + 4 + size].decode(errors='replace'), place + 5 + size
    if char == 'g':
        size = data[place]
        return data[place + 1:place + 1 + size].decode('ascii'), place + 2 + size
    if char == 'v':
        inner, place = read_value(data, place, 'g', order)
        value, place = read_value(data, place, inner, order)
        return (inner, value), place
    if char == 'a':
        size = struct.unpack_from(order + 'I', data, place)[0]
        place += 4
        if kind == 'ay':
            return data[place:place + size], place + size
        place += -place % ALIGN[kind[1]]
        end, items = place + size, []
        while place < end:
            item, place = read_value(data, place, kind[1:], order)
            items.append(item)
        return (dict(items) if kind[1] == '{' else items), end
    items = []
    for part in split_signature(kind[1:-1]):
        item, place = read_value(data, place, part, order)
        items.append(item)
    return tuple(items), place


FIELDS = {1: 'path', 2: 'interface', 3: 'member', 4: 'error', 5: 'reply', 6: 'destination', 7: 'sender', 8: 'signature'}
FIELD_TYPES = {'path': 'o', 'reply': 'u', 'signature': 'g'}


class Bus:
    """The few things of D-Bus that an icon needs."""
    def __init__(self, descriptors=False):
        self.serial, self.buffer = 0, bytearray()
        self.link = self.connect()
        self.link.settimeout(10)
        self.link.sendall(b'\0AUTH EXTERNAL ' + str(os.getuid()).encode().hex().encode() + b'\r\n')
        answer = b''
        while not answer.endswith(b'\r\n'):
            piece = self.link.recv(1024)
            if not piece:
                raise ConnectionError('D-Bus fechou a conexão')
            answer += piece
        if not answer.startswith(b'OK '):
            raise ConnectionError('D-Bus recusou a conexão')
        if descriptors:  # Callas Remoto receives pictures of the screen by one
            self.link.sendall(b'NEGOTIATE_UNIX_FD\r\n')
            if not self.link.recv(1024).startswith(b'AGREE'):
                raise ConnectionError('A sessão não passa arquivos')
        self.link.sendall(b'BEGIN\r\n')
        self.ask('Hello')

    @staticmethod
    def connect():
        addresses = os.environ.get('DBUS_SESSION_BUS_ADDRESS') or f'unix:path={RUNTIME}/bus'
        failure = ConnectionError('D-Bus não encontrado')
        for address in addresses.split(';'):
            kind, _, options = address.partition(':')
            values = dict(item.partition('=')[::2] for item in options.split(','))
            values = {key: re.sub('%([0-9a-fA-F]{2})', lambda code: chr(int(code[1], 16)), text)
                      for key, text in values.items()}
            target = values.get('path') or ('\0' + values['abstract'] if 'abstract' in values else '')
            if kind != 'unix' or not target:
                continue
            link = socket.socket(socket.AF_UNIX)
            try:
                link.connect(target)
                return link
            except OSError as error:
                link.close()
                failure = error
        raise failure

    def send(self, kind, signature='', values=(), flags=0, **fields):
        self.serial += 1
        body = bytearray()
        for part, value in zip(split_signature(signature), values, strict=True):
            write_value(body, part, value)
        if signature:
            fields['signature'] = signature
        codes = {name: code for code, name in FIELDS.items()}
        out = bytearray(struct.pack('<cBBBII', b'l', kind, flags, 1, len(body), self.serial))
        write_value(out, 'a(yv)', [(codes[name], (FIELD_TYPES.get(name, 's'), value)) for name, value in fields.items()])
        pad(out, 8)
        self.link.sendall(out + body)
        return self.serial

    def ask(self, member, signature='', values=()):
        """Ask the bus itself for something; the answer is not needed."""
        self.send(1, signature, values, flags=1, path='/org/freedesktop/DBus', interface='org.freedesktop.DBus',
                  member=member, destination='org.freedesktop.DBus')

    def signal(self, path, interface, member, signature='', values=()):
        self.send(4, signature, values, path=path, interface=interface, member=member)

    def reply(self, message, signature='', values=()):
        if not message['flags'] & 1:
            self.send(2, signature, values, flags=1, reply=message['serial'], destination=message['sender'])

    def refuse(self, message):
        if not message['flags'] & 1:
            self.send(3, 's', ('Não disponível',), flags=1, reply=message['serial'], destination=message['sender'],
                      error='org.freedesktop.DBus.Error.UnknownMethod')

    def receive(self):
        """Read what arrived and return the complete messages."""
        piece = self.link.recv(65536)
        if not piece:
            raise ConnectionError('A sessão terminou')
        self.buffer += piece
        messages = []
        while len(self.buffer) >= 16:
            order = '<' if self.buffer[0:1] == b'l' else '>'
            size, serial, fields = struct.unpack_from(order + 'III', self.buffer, 4)
            start = 16 + fields + -fields % 8
            if len(self.buffer) < start + size:
                break
            data = bytes(self.buffer[:start + size])
            del self.buffer[:start + size]
            message = dict.fromkeys(FIELDS.values(), '')
            for code, (_, value) in read_value(data, 12, 'a(yv)', order)[0]:
                if code in FIELDS:
                    message[FIELDS[code]] = value
            body, place, values = data[start:], 0, []
            for part in split_signature(message['signature']):
                value, place = read_value(body, place, part, order)
                values.append(value)
            message.update(kind=data[1], flags=data[2], serial=serial, body=values, raw=body, order=order)
            messages.append(message)
        return messages


def tell_window(message, token=''):
    """Reach the open window by its own socket; False when the Central is closed."""
    folder = os.environ.get('TMPDIR') or '/tmp'
    with socket.socket(socket.AF_UNIX) as link:
        link.settimeout(2)
        try:
            link.connect(os.path.join(folder, f'callas-update-gui-{os.getuid()}'))
            link.sendall(f'{message}\n{token}'.encode())
        except OSError:
            return False
    return True


class Tray:
    def __init__(self, bus):
        self.bus = bus
        self.published = self.token = ''
        self.revision = 1
        self.children = []
        self.query = None
        self.commit = self.asked = None  # Commit of the version already known, and the one being read now.
        self.next_check = time.monotonic() + 20
        self.stamp = self.file_stamp()
        self.running = True
        self.notice_request = self.notice = None  # Question to the notification service and the notice it made.
        self.silent_until = 0
        self.updating = None  # The automatic update that this icon started, and its version.
        self.failed = '', 0  # Version that could not be installed alone, and when to try again.
        self.shown = self.offer()  # What the panel was last told to show.

    @staticmethod
    def file_stamp():
        try:
            info = os.stat(__file__)
        except OSError:
            return None
        return info.st_mtime_ns, info.st_size, info.st_ino

    # What the icon shows

    def new_version(self):
        current, unfinished = installed()
        if unfinished and (not automatic() or paused_until() or self.failed[0] == self.published):
            return self.published  # Waits for the person.
        if unfinished:
            return ''  # Resumed alone in a moment.
        if not newer(self.published, current) or paused_until():
            return ''
        # What will be installed alone is told when it is ready, not before.
        return '' if automatic() and self.failed[0] != self.published else self.published

    @staticmethod
    def new_name(version):
        same = public_name(version) == public_name(installed()[0] or '')
        return 'Nova atualização' if same else f'Nova versão {public_name(version)}'

    def item(self):
        new = self.new_version()
        done = updated()
        text = (f'Atualizada para a versão {public_name(done["para"])}' if done else
                f'{self.new_name(new)} disponível' if new else 'Clique para abrir')
        empty = ('a(iiay)', [])
        return {
            'Category': ('s', 'Hardware'), 'Id': ('s', 'callas-central'), 'Title': ('s', place_name()),
            'Status': ('s', 'Active'), 'WindowId': ('i', 0), 'IconThemePath': ('s', ''),
            'IconName': ('s', ICON_UPDATED if done else ICON_NEW if new else ICON), 'IconPixmap': empty,
            'OverlayIconName': ('s', ''), 'OverlayIconPixmap': empty,
            'AttentionIconName': ('s', ''), 'AttentionIconPixmap': empty, 'AttentionMovieName': ('s', ''),
            'ToolTip': ('(sa(iiay)ss)', ('', [], 'Central Callas OS', text)),
            'ItemIsMenu': ('b', False), 'Menu': ('o', MENU),
        }

    def entries(self):
        new = self.new_version()
        return {1: ('Abrir a Central', 'activate'),
                **({6: ('Ver o que mudou', 'changes')} if updated() else {}),
                **({2: ('Ver a nova atualização' if self.new_name(new) == 'Nova atualização' else
                        f'Ver a nova versão {public_name(new)}', 'update')} if new else {}),
                3: ('Configurações', 'settings'), 4: ('', None), 5: ('Sair', 'quit')}

    def offer(self):
        """The lines about versions; the marks of the icon go with them."""
        return self.entries().get(2), updated()

    def properties(self, number):
        if number == 0:
            return {'children-display': ('s', 'submenu')}
        label, action = self.entries().get(number, ('', None))
        # An underline would be read as a keyboard mark.
        return {'label': ('s', label.replace('_', '__'))} if action else {'type': ('s', 'separator')}

    def follow(self):
        """True when the panel was showing something old and was told to read the icon and the menu again.

        The version can be installed, and a pause can begin or end, without anybody telling this process."""
        if self.offer() == self.shown:
            return False
        self.refresh()
        return True

    def refresh(self):
        self.shown = self.offer()
        self.revision += 1
        for member in ('NewIcon', 'NewToolTip'):
            self.bus.signal(ITEM, 'org.kde.StatusNotifierItem', member)
        self.bus.signal(MENU, 'com.canonical.dbusmenu', 'LayoutUpdated', 'ui', (self.revision, 0))

    def register(self):
        self.bus.send(1, 's', (self.name,), flags=1, path='/StatusNotifierWatcher', interface=WATCHER,
                      member='RegisterStatusNotifierItem', destination=WATCHER)

    # What a click does

    def act(self, action):
        token, self.token = self.token, ''
        if action == 'quit':
            tell_window('quit')
            self.running = False
        elif not tell_window(action, token):
            environment = {key: value for key, value in os.environ.items()
                           if key not in ('XDG_ACTIVATION_TOKEN', 'DESKTOP_STARTUP_ID')}
            if token:
                environment['XDG_ACTIVATION_TOKEN'] = token
            option = {'settings': ['--configuracoes'], 'update': ['--atualizar'], 'changes': ['--novidades']}.get(action, [])
            self.children.append(subprocess.Popen(
                [sys.executable, str(GUI), *option], env=environment, start_new_session=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))

    def event(self, number, kind):
        # The offer may have left while the menu was open: the Central opens and says that it is up to date.
        action = {2: 'update', 6: 'changes'}.get(number) or self.entries().get(number, ('', None))[1]
        if kind == 'clicked' and action:
            self.act(action)

    # Notice in the corner of the screen

    def follow_notices(self):
        self.bus.ask('AddMatch', 's', (f"type='signal',sender='{NOTICES}',interface='{NOTICES}'",))

    def announce(self):
        version = self.new_version()
        if (version and newer(version, installed()[0]) and not paused_until() and time.monotonic() >= self.silent_until and claim_notice(version)):
            self.notify(version)

    def notify_updated(self, before, after):
        same, what = public_name(before) == public_name(after), changed_titles(before, after)
        self.send_notice('Central Callas OS atualizada',
                         ('Ela se atualizou sozinha.' if same else f'Ela foi sozinha para a versão {public_name(after)}.')
                         + (''.join(f'\n• {title}' for title in what[:3]) + (f'\ne mais {len(what) - 3}' if len(what) > 3 else '')
                            if what else ' Veja o que mudou.'),
                         'changes', 'Ver o que mudou')
        self.offering = False

    def notify(self, version):
        same = self.new_name(version) == 'Nova atualização'
        self.send_notice('Nova atualização da Central Callas OS' if same else 'Nova versão da Central Callas OS',
                         'Há novidades para a sua Central.' if same else f'A versão {public_name(version)} já está disponível.',
                         'update', 'Ver novidades')
        self.offering = True

    def send_notice(self, title, text, action, label):
        self.notice_request = self.bus.send(
            1, 'susssasa{sv}i',
            ('Central Callas OS', 0, 'callas-update', title, text, ['default', 'Abrir a Central', action, label],
             {'desktop-entry': ('s', 'io.github.Callas157.AtualizadorDoSistema'), 'urgency': ('y', 1)}, -1),
            path=NOTICES_PATH, interface=NOTICES, member='Notify', destination=NOTICES)

    def notice_event(self, message):
        """Follow the notice; True when nothing else is expected from it."""
        body, member = message['body'], message['member']
        if self.notice_request is not None and message['reply'] == self.notice_request:
            self.notice_request = None
            if message['kind'] == 2:
                self.notice = body[0]
                return False
            if self.offering:
                ANNOUNCED.unlink(missing_ok=True)  # Nobody showed it: try again later.
            return True
        if (message['kind'] != 4 or message['interface'] != NOTICES or len(body) < 2
                or self.notice is None or body[0] != self.notice):
            return False
        if member == 'ActivationToken':
            self.token = body[1]
        elif member == 'ActionInvoked':
            self.notice = None
            self.act(body[1] if body[1] in ('update', 'changes') else 'activate')
            return True
        elif member == 'NotificationClosed' and body[1] != 1:  # 1: it left the screen, but stays in the KDE history.
            self.notice = None
            return True
        return False

    def handle(self, message):
        body, member, bus = message['body'], message['member'], self.bus
        self.notice_event(message)
        if message['kind'] == 4:
            # The panel restarted, or appeared after this icon at login.
            if (member == 'NameOwnerChanged' and message['sender'] == 'org.freedesktop.DBus'
                    and body[0] == WATCHER and body[2]):
                self.register()
            return
        if message['kind'] != 1:
            return
        interface, path = message['interface'], message['path']
        if interface == 'org.freedesktop.DBus.Properties' and member in ('Get', 'GetAll') and body:
            values = self.item() if path == ITEM else {
                'Version': ('u', 3), 'TextDirection': ('s', 'ltr'), 'Status': ('s', 'normal'),
                'IconThemePath': ('as', [])} if path == MENU else {}
            if member == 'GetAll':
                bus.reply(message, 'a{sv}', (values,))
            elif len(body) > 1 and body[1] in values:
                bus.reply(message, 'v', (values[body[1]],))
            else:
                bus.refuse(message)
        elif interface == 'org.freedesktop.DBus.Peer' and member == 'Ping':
            bus.reply(message)
        elif path == ITEM and member in ('Activate', 'SecondaryActivate', 'ContextMenu', 'Scroll'):
            bus.reply(message)
            if member == 'Activate':
                self.act('activate')
        elif path == ITEM and member == 'ProvideXdgActivationToken':
            self.token = body[0]
            bus.reply(message)
        elif path == MENU and member == 'GetLayout':
            parent, depth = body[0], body[1]
            children = [('(ia{sv}av)', (number, self.properties(number), []))
                        for number in self.entries()] if parent == 0 and depth else []
            bus.reply(message, 'u(ia{sv}av)', (self.revision, (parent, self.properties(parent), children)))
        elif path == MENU and member == 'GetGroupProperties':
            numbers = [number for number in body[0] or (0, *self.entries()) if number == 0 or number in self.entries()]
            bus.reply(message, 'a(ia{sv})', ([(number, self.properties(number)) for number in numbers],))
        elif path == MENU and member == 'GetProperty' and body[1] in self.properties(body[0]):
            bus.reply(message, 'v', (self.properties(body[0])[body[1]],))
        elif path == MENU and member == 'Event':
            bus.reply(message)
            self.event(body[0], body[1])
        elif path == MENU and member == 'EventGroup':
            bus.reply(message, 'ai', ([],))
            for number, kind, *_ in body[0]:
                self.event(number, kind)
        elif path == MENU and member == 'AboutToShow':
            bus.reply(message, 'b', (self.follow(),))
        elif path == MENU and member == 'AboutToShowGroup':
            bus.reply(message, 'aiai', ([0] if self.follow() else [], []))
        else:
            bus.refuse(message)

    # New version, without a window

    def check(self):
        self.next_check = time.monotonic() + INTERVAL
        self.follow()
        if self.query is None and (not paused_until() or installed()[1]):
            self.asked = None
            self.ask(REFS, 1024 * 1024)

    def ask(self, address, limit):
        try:
            self.query = subprocess.Popen(
                ['curl', '-fsSL', '--proto', '=https', '--max-time', '15', '--max-filesize', str(limit), address],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            self.query = None

    def update_alone(self):
        """Install the new version without a window. The open one does it by itself, and comes back on the screen."""
        current, unfinished = installed()
        # One that stopped halfway (the computer was turned off) is resumed, also with nothing newer published.
        if (self.updating is not None or not automatic() or paused_until() or not self.published
                or not (unfinished or newer(self.published, current))
                # A resume that failed waits for the next session or for the person: it would fail every hour.
                or (self.failed[0] == self.published and (unfinished or time.monotonic() < self.failed[1]))
                or held(WINDOW_LOCK) or held(UPDATE_LOCK) or held(SYSTEM_LOCK)):
            return
        try:
            self.updating = self.published, subprocess.Popen(
                [sys.executable, str(GUI), '--atualizar-sozinha'], start_new_session=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.update_failed(self.published)

    def update_failed(self, version):
        self.failed = version, time.monotonic() + RETRY
        self.follow()
        self.announce()  # From here on, it is offered as if it were not automatic.

    def finish_children(self):
        self.children = [child for child in self.children if child.poll() is None]
        if self.updating is not None and self.updating[1].poll() is not None:
            (version, child), self.updating = self.updating, None
            if child.returncode not in (0, BUSY):
                self.update_failed(version)
            else:
                self.follow()
        if self.query is not None and self.query.poll() is not None:
            query, self.query = self.query, None
            with query.stdout:
                answer = query.stdout.read()
            if query.returncode == 0:
                self.answered(answer.decode(errors='replace'))

    def answered(self, text):
        if self.asked is None:
            commit = re.search(r'(?m)^[0-9a-f]{4}([0-9a-f]{40}) refs/heads/main$', text)
            if commit and commit[1] != self.commit:
                self.asked = commit[1]
                self.ask(PUBLISHED.format(self.asked), 1024)
            else:
                self.announce()
                self.update_alone()
            return
        self.commit, self.published = self.asked, text.strip()
        self.follow()
        self.announce()
        self.update_alone()

    def renew(self):
        """The Central opened, perhaps after an update: follow the new file and look again."""
        if self.file_stamp() != self.stamp or program_folder() != HERE:
            # Ignored signals stay ignored through exec, so a second notice cannot end the new process.
            signal.signal(signal.SIGHUP, signal.SIG_IGN)
            os.execv(sys.executable, command())
        # The window that has just opened already shows the new version in its button.
        self.silent_until = time.monotonic() + 15
        self.refresh()
        self.check()

    def run(self):
        self.name = f'org.kde.StatusNotifierItem-{os.getpid()}-1'
        bus = self.bus
        bus.ask('RequestName', 'su', (self.name, 4))
        bus.ask('AddMatch', 's', ("type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged',"
                                  f"arg0='{WATCHER}'",))
        self.follow_notices()
        if write_icons():
            bus.signal('/KIconLoader', 'org.kde.KIconLoader', 'iconChanged', 'i', (0,))
        self.register()
        wake, waker = socket.socketpair()
        for end in (wake, waker):
            end.setblocking(False)
        signal.set_wakeup_fd(waker.fileno(), warn_on_full_buffer=False)
        notices = []
        for number in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT, signal.SIGCHLD):
            signal.signal(number, lambda received, _frame: notices.append(received))
        while self.running:
            waiting = max(0, self.next_check - time.monotonic())
            ready = select.select([bus.link, wake], [], [], waiting)[0]
            if wake in ready:
                wake.recv(512)
            while notices:
                number = notices.pop(0)
                if number in (signal.SIGTERM, signal.SIGINT):
                    return
                if number == signal.SIGHUP:
                    self.renew()
            self.finish_children()
            if bus.link in ready:
                for message in bus.receive():
                    self.handle(message)
            if time.monotonic() >= self.next_check:
                self.check()


def show_notice(version, before=None):
    """Notice asked by the open window, or by the end of an automatic update, which knows the version from before.
    It waits for the click for some minutes and ends."""
    tray = Tray(Bus())
    tray.follow_notices()
    if before is None:
        tray.notify(version)
    else:
        tray.notify_updated(before, version)
    end = time.monotonic() + 10 * 60
    while (left := end - time.monotonic()) > 0:
        if select.select([tray.bus.link], [], [], left)[0]:
            for message in tray.bus.receive():
                if tray.notice_event(message):
                    return


def main(arguments):
    if len(arguments) == 2 and arguments[0] == '--avisar':
        try:
            show_notice(arguments[1])
        except (ConnectionError, TimeoutError, FileNotFoundError):
            ANNOUNCED.unlink(missing_ok=True)
        return 0
    if len(arguments) == 3 and arguments[0] == '--atualizada':
        try:
            show_notice(arguments[2], arguments[1])
        except (ConnectionError, TimeoutError, FileNotFoundError):
            pass  # The green mark and the history still tell it.
        return 0
    if arguments == ['--remover']:
        remove()
        return 0
    if arguments == ['--parar']:
        stop()
        return 0
    if os.geteuid() == 0 or not background():
        return 0
    if program_folder() != HERE:  # The session may still open the one from before an update.
        os.execv(sys.executable, command())
    # Until the icon is ready, a notice from the window must not end it.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    lock = take_lock()
    if lock is None:
        signal_running(signal.SIGHUP)
        return 0
    lock.truncate(0)
    lock.write(str(os.getpid()))
    lock.flush()
    if not background():
        return 0  # Turned off while this one was starting.
    try:
        Tray(Bus()).run()
    except (ConnectionError, TimeoutError, FileNotFoundError):
        return 0  # The session ended.
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
