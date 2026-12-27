#!/usr/bin/env python3
"""Epic Games beside Steam in the tray, and open with the system.

Plasma orders the tray by category and title, and nobody can drag an icon. The Epic launcher publishes its
icon without a title, so it goes to the start of the row, next to other icons without one. This helper publishes
the same icon again with a title that comes right after Steam: every click, menu and change goes from one side to
the other untouched. The original one is turned off in the settings of the tray, never in the launcher.

Standard library only, as the tray icon of the Central: it stays in memory during the whole session.
"""
import hashlib
from importlib.machinery import SourceFileLoader
import importlib.util
import json
import os
from pathlib import Path
import re
import select
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
HOME = Path.home()


def folder(variable, default):
    value = os.environ.get(variable, '')
    return Path(value) if value.startswith('/') else HOME / default


DATA = folder('XDG_DATA_HOME', '.local/share')
CONFIG = folder('XDG_CONFIG_HOME', '.config')
STATE = folder('XDG_STATE_HOME', '.local/state') / 'callas-central'
UNIT = 'callas-epic.service'
UNIT_FILE = CONFIG / 'systemd/user' / UNIT
AUTOSTART = CONFIG / 'autostart/callas-epic.desktop'
OFFERED = STATE / 'epic-inicio'  # The entry was created once; without it, the person turned it off.
FLATPAK = 'com.epicgames.launcher'
FLATPAK_MENUS = (Path('/var/lib/flatpak/exports/share/applications'), DATA / 'flatpak/exports/share/applications')
SETTINGS = 'com.epicgames.eglv2/settings/app-settings.json'
SETTINGS_FOLDERS = (DATA, HOME / '.var/app' / FLATPAK / 'data')

ITEM = 'org.kde.StatusNotifierItem'
WATCHER, WATCHER_PATH = 'org.kde.StatusNotifierWatcher', '/StatusNotifierWatcher'
PROPERTIES = 'org.freedesktop.DBus.Properties'
PLASMA = 'org.kde.plasmashell'
ORIGINAL = 'main-tray'  # Id of the launcher; other programs made with the same tools may use it too.
IDENTITY, TITLE = 'callas-epic-games', 'Steam · Epic Games'
RETRY = 3

sys.dont_write_bytecode = True
_loader = SourceFileLoader('callas_bandeja', str(HERE / 'callas-bandeja.py'))
wire = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(wire)


# --- the launcher ----------------------------------------------------------

def launcher():
    """Command of the installed launcher (package, AppImage or Flatpak), or None."""
    program = shutil.which('EpicGamesLauncher')
    if program:
        return [program]
    for entry in sorted((DATA / 'applications').glob('*.desktop')):
        try:
            text = entry.read_text(encoding='utf-8')
            if 'epic' not in entry.name.casefold() and 'EpicGamesLauncher' not in text:
                continue
            line = re.search(r'(?m)^Exec=(.+)$', text)
            words = [word for word in shlex.split(line[1]) if not re.fullmatch('%[a-zA-Z]', word)] if line else []
        except (OSError, ValueError):
            continue
        if any(word.casefold().endswith('.appimage') and Path(word).is_file() for word in words):
            return words
    if shutil.which('flatpak') and any(os.path.lexists(menu / (FLATPAK + '.desktop')) for menu in FLATPAK_MENUS):
        return ['flatpak', 'run', FLATPAK]
    return None


def starts_by_itself():
    """The person turned on the option of the launcher, which then has its own entry."""
    return any(wire.read_json(place / SETTINGS).get('startOnBoot') is True for place in SETTINGS_FOLDERS)


def open_launcher():
    command = launcher()
    if command and not starts_by_itself():
        # The option of its own entry: it stays in the tray, without a window.
        os.execvp(command[0], [*command, '--autostart'])


# --- the tray of Plasma ----------------------------------------------------

def tray_script(hide):
    """Answers how many trays follow the change; one that shows every icon does not."""
    return '''(function () {
    const id = %s, hide = %s;
    let done = 0;
    function change(tray) {
        tray.currentConfigGroup = ["General"];
        if (hide && String(tray.readConfig("showAllItems", false)) === "true") return;
        let changed = false;
        for (const [key, wanted] of [["disabledStatusNotifiers", hide], ["hiddenItems", hide], ["shownItems", false]]) {
            if (!hide && key === "shownItems") continue;
            const old = String(tray.readConfig(key, "")).split(",").filter(function (name) { return name; });
            if (old.includes(id) === wanted) continue;
            tray.writeConfig(key, wanted ? old.concat([id]) : old.filter(function (name) { return name !== id; }));
            changed = true;
        }
        if (changed) tray.reloadConfig();
        done++;
    }
    panels().forEach(function (panel) {
        panel.widgets("org.kde.plasma.systemtray").forEach(function (widget) {
            // Until some versions of Plasma 6, the settings are in a container of their own.
            const inner = Number(widget.readConfig("SystrayContainmentId", 0));
            change(inner ? desktopById(inner) || widget : widget);
        });
    });
    print("CALLAS:" + done);
})();''' % (json.dumps(ORIGINAL), json.dumps(hide))


# --- the icon --------------------------------------------------------------

class Bus(wire.Bus):
    def __init__(self):
        super().__init__()
        self.waiting = []
        # Every answer of the bus is addressed to the name it gave to this connection.
        self.name = ''
        self.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'GetId')

    def pass_on(self, kind, message, **fields):
        """Send the same content to somebody else."""
        self.serial += 1
        fields = {name: value for name, value in fields.items() if value}
        if message['signature']:
            fields['signature'] = message['signature']
        codes = {name: code for code, name in wire.FIELDS.items()}
        if message['order'] != '<':
            raise ValueError('Ordem de bytes diferente da deste computador')
        out = bytearray(struct.pack('<cBBBII', b'l', kind, message['flags'], 1, len(message['raw']), self.serial))
        wire.write_value(out, 'a(yv)', [(codes[name], (wire.FIELD_TYPES.get(name, 's'), value))
                                        for name, value in fields.items()])
        wire.pad(out, 8)
        self.link.sendall(out + message['raw'])
        return self.serial

    def call(self, destination, path, interface, member, signature='', values=(), timeout=10):
        """Values of the answer, or None. What arrives meanwhile waits for its turn."""
        serial = self.send(1, signature, values, flags=2, path=path, interface=interface, member=member,
                           destination=destination)
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            if not select.select([self.link], [], [], left)[0]:
                break
            answer = None
            for message in self.receive():
                if message['reply'] == serial and message['kind'] in (2, 3):
                    answer = message
                else:
                    self.waiting.append(message)
            if answer:
                self.name = answer['destination']
                return answer['body'] if answer['kind'] == 2 else None
        return None

    def get(self, destination, path, interface, name):
        answer = self.call(destination, path, PROPERTIES, 'Get', 'ss', (interface, name))
        return answer[0][1] if answer else None

    def messages(self):
        found, self.waiting = self.waiting, []
        return found


class Mirror:
    """The icon of a program, published again. It has a connection of its own: closing it takes the icon out."""
    def __init__(self, service, path, changes):
        self.service, self.path, self.changes = service, path, changes
        self.asked = {}
        self.bus = Bus()
        self.bus.ask('AddMatch', 's', (f"type='signal',sender='{service}'",))
        self.register()

    def register(self):
        self.bus.send(1, 's', (self.path,), flags=1, path=WATCHER_PATH, interface=WATCHER,
                      member='RegisterStatusNotifierItem', destination=WATCHER)

    def close(self):
        self.bus.link.close()

    def handle(self, message):
        kind = message['kind']
        if message['sender'] == 'org.freedesktop.DBus':
            # The program ended in the middle of a question.
            question = self.asked.pop(message['reply'], None)
            if kind == 3 and question:
                self.bus.refuse(question)
        elif kind == 1:
            serial = self.bus.pass_on(1, message, path=message['path'], interface=message['interface'],
                                      member=message['member'], destination=self.service)
            if not message['flags'] & 1:
                self.asked[serial] = message
        elif kind == 4:
            self.bus.pass_on(4, message, path=message['path'], interface=message['interface'], member=message['member'])
        elif question := self.asked.pop(message['reply'], None):
            values = self.changed(question, message)
            if values is not None:
                self.bus.reply(question, message['signature'], values)
            else:
                self.bus.pass_on(kind, message, reply=question['serial'], destination=question['sender'],
                                 error=message['error'])

    def changed(self, question, answer):
        """Values of the answer with the new title, when it has one."""
        asked = question['body']
        if answer['kind'] != 2 or question['interface'] != PROPERTIES or not asked or asked[0] != ITEM:
            return None
        if question['member'] == 'GetAll' and answer['signature'] == 'a{sv}':
            return ({**answer['body'][0], **{name: ('s', value) for name, value in self.changes.items()}},)
        if question['member'] == 'Get' and len(asked) > 1 and asked[1] in self.changes:
            return (('s', self.changes[asked[1]]),)
        return None


class Neighbour:
    def __init__(self):
        self.bus = Bus()
        self.mirrors = {}
        self.again = None

    def program(self, service):
        """Text that identifies who owns the icon; in a Flatpak only the group has the name."""
        answer = self.bus.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                               'GetConnectionUnixProcessID', 's', (service,))
        text = ''
        for name in ('cmdline', 'cgroup') if answer else ():
            try:
                text += Path('/proc', str(answer[0]), name).read_bytes().decode(errors='replace').replace('\0', ' ')
            except OSError:
                pass
        return text

    def tray(self, hide):
        answer = self.bus.call(PLASMA, '/PlasmaShell', 'org.kde.PlasmaShell', 'evaluateScript', 's', (tray_script(hide),))
        found = re.search(r'CALLAS:([1-9]\d*)', str(answer[0])) if answer else None
        return bool(found)

    def consider(self, item):
        service, slash, path = item.partition('/')
        if item in self.mirrors or not slash or not service:
            return
        if service in [mirror.bus.name for mirror in self.mirrors.values()]:
            return  # Asking this very process would wait forever.
        path = slash + path
        if self.bus.get(service, path, ITEM, 'Id') != ORIGINAL:
            return
        # Only with the original out of sight: two equal icons would be worse than one out of place.
        if not self.tray(True):
            self.again = time.monotonic() + RETRY
            return
        owner = self.program(service)
        if re.search(r'epic[ _-]?games', owner, re.I):
            changes = {'Id': IDENTITY, 'Title': TITLE}
        else:
            name = Path(owner.split(' ')[0]).name
            changes = {'Id': f'{ORIGINAL}-{name}'}
        self.mirrors[item] = Mirror(service, path, changes)

    def scan(self):
        self.again = None
        items = self.bus.get(WATCHER, WATCHER_PATH, WATCHER, 'RegisteredStatusNotifierItems')
        if items is None:
            return  # No tray yet: the name of the watcher tells when there is one.
        for item in [item for item in self.mirrors if item not in items]:
            self.mirrors.pop(item).close()
        for item in items:
            self.consider(item)

    def handle(self, message):
        body, member = message['body'], message['member']
        if message['kind'] != 4 or not body:
            return
        if member == 'NameOwnerChanged' and message['sender'] == 'org.freedesktop.DBus' and body[2]:
            if body[0] == WATCHER:
                for mirror in self.mirrors.values():
                    mirror.register()
            self.scan()
        elif message['interface'] == WATCHER and member == 'StatusNotifierItemRegistered':
            self.consider(body[0])
        elif message['interface'] == WATCHER and member == 'StatusNotifierItemUnregistered' and body[0] in self.mirrors:
            self.mirrors.pop(body[0]).close()

    def run(self):
        for name in (WATCHER, PLASMA):
            self.bus.ask('AddMatch', 's', ("type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged',"
                                           f"arg0='{name}'",))
        self.bus.ask('AddMatch', 's', (f"type='signal',sender='{WATCHER}',interface='{WATCHER}'",))
        self.scan()
        while True:
            for message in self.bus.messages():
                self.handle(message)
            if self.bus.waiting:
                continue
            links = {self.bus.link: None, **{mirror.bus.link: item for item, mirror in self.mirrors.items()}}
            left = None if self.again is None else max(0, self.again - time.monotonic())
            for link in select.select(list(links), [], [], left)[0]:
                item = links[link]
                if item is None:
                    self.bus.waiting += self.bus.receive()
                elif item in self.mirrors:
                    mirror = self.mirrors[item]
                    for message in mirror.bus.receive():
                        mirror.handle(message)
            if self.again is not None and time.monotonic() >= self.again:
                self.scan()


def serve():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        Neighbour().run()
    except FileNotFoundError:
        return  # There is no session.


# --- installation ----------------------------------------------------------

def python():
    return '/usr/bin/python3' if os.access('/usr/bin/python3', os.X_OK) else sys.executable


def systemctl(*arguments):
    try:
        return subprocess.run(['systemctl', '--user', *arguments], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=30, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def unit():
    """The number changes with the program, so an update restarts it."""
    mark = hashlib.sha256(Path(__file__).read_bytes() + (HERE / 'callas-bandeja.py').read_bytes()).hexdigest()[:16]
    program = str(Path(__file__).resolve()).replace('%', '%%')
    return ('[Unit]\nDescription=Epic Games ao lado da Steam na bandeja (Callas OS)\nPartOf=graphical-session.target\n'
            'After=graphical-session.target\n\n'
            f'[Service]\n# {mark}\nExecStart="{python()}" -I -S "{program}" --servir\nRestart=on-failure\nRestartSec=3\n\n'
            '[Install]\nWantedBy=graphical-session.target\n')


def entry():
    return ('[Desktop Entry]\nType=Application\nName=Epic Games Launcher\nComment=Abre na bandeja ao entrar no sistema\n'
            f'Exec={python()} -I -S {wire.quoted(Path(__file__).resolve())} --abrir\nIcon=EpicGamesLauncher\n'
            'Terminal=false\nStartupNotify=false\nOnlyShowIn=KDE;\nX-KDE-autostart-phase=2\n')


def read(path):
    try:
        return path.read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return None


def prepare():
    """Follow what is installed. Runs when the Central opens and after it installs or removes a program."""
    if launcher() is None:
        return remove()
    current = read(AUTOSTART)
    if current is None and not OFFERED.exists() or current is not None and current != entry() and not re.search(
            r'(?mi)^(Hidden\s*=\s*true|X-GNOME-Autostart-enabled\s*=\s*false)\s*$', current):
        wire.atomic(AUTOSTART, entry())
    if not OFFERED.exists():
        wire.atomic(OFFERED, '')
    if read(UNIT_FILE) != unit():
        wire.atomic(UNIT_FILE, unit())
        systemctl('daemon-reload')
        systemctl('enable', UNIT)
        systemctl('restart', UNIT)


def remove():
    """The Epic launcher, or the Central, was uninstalled: the tray goes back to what it was."""
    if UNIT_FILE.exists():
        systemctl('disable', '--now', UNIT)
        UNIT_FILE.unlink(missing_ok=True)
        systemctl('daemon-reload')
        try:
            Neighbour().tray(False)
        except OSError:
            pass  # Without a session there is nobody to ask.
    AUTOSTART.unlink(missing_ok=True)
    OFFERED.unlink(missing_ok=True)


ACTIONS = {'--iniciar': prepare, '--abrir': open_launcher, '--servir': serve, '--remover': remove}


def main(arguments):
    if os.geteuid() == 0:
        raise ValueError('Uso interno na sessão do usuário.')
    if len(arguments) != 1 or arguments[0] not in ACTIONS:
        raise ValueError('Uso: ' + ', '.join(ACTIONS))
    ACTIONS[arguments[0]]()


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (OSError, ValueError) as error:
        print(f'Epic Games: {error}', file=sys.stderr)
        sys.exit(1)
