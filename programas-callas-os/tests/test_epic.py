"""Epic Games beside Steam in the tray, and open with the system."""
import importlib.util
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'central/callas-epic.py'

# A session with the watcher of KDE and Plasma answering only what the helper asks.
WATCHER = '''
import runpy, sys
m = runpy.run_path(sys.argv[1])
bus = m['Bus']()
items, scripts = [], []
for name in ('org.kde.StatusNotifierWatcher', 'org.kde.plasmashell', 'test.answers'):
    bus.ask('RequestName', 'su', (name, 4))
bus.ask('AddMatch', 's', ("type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged'",))
W, P = 'org.kde.StatusNotifierWatcher', '/StatusNotifierWatcher'
bus.link.settimeout(None)
print('ready', flush=True)
while True:
    for message in bus.messages() or bus.receive():
        body, member = message['body'], message['member']
        if member == 'RegisterStatusNotifierItem':
            item = message['sender'] + body[0] if body[0][0] == '/' else body[0] + '/StatusNotifierItem'
            items.append((item, message['sender'])); bus.reply(message)
            bus.signal(P, W, 'StatusNotifierItemRegistered', 's', (item,))
        elif member == 'Get':
            bus.reply(message, 'v', (('as', [item for item, _ in items]),))
        elif member == 'evaluateScript':
            scripts.append(body[0]); bus.reply(message, 's', ('CALLAS:' + sys.argv[2],))
        elif member == 'Scripts':
            bus.reply(message, 'as', (scripts,))
        elif member == 'NameOwnerChanged' and not body[2]:
            for pair in [pair for pair in items if pair[1] == body[0]]:
                items.remove(pair); bus.signal(P, W, 'StatusNotifierItemUnregistered', 's', (pair[0],))
        elif message['kind'] == 1:
            bus.refuse(message)  # gdbus asks what each program offers before every call.
'''

ICON = '''
import runpy, sys
m = runpy.run_path(sys.argv[1]); wire = m['wire']
class Icon(wire.Tray):
    def item(self):
        return {**super().item(), 'Category': ('s', 'ApplicationStatus'), 'Id': ('s', sys.argv[2]), 'Title': ('s', ''),
                'IconPixmap': ('a(iiay)', [(1, 1, bytes((255, 1, 2, 3)))])}
    def act(self, action): print(action, self.token, flush=True)
    def check(self): self.next_check = wire.time.monotonic() + 999
    def announce(self): pass
wire.write_icons = lambda: False
Icon(wire.Bus()).run()
'''


def load():
    spec = importlib.util.spec_from_file_location('epic_under_test', HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Profile(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.tools = self.home / 'bin'
        self.tools.mkdir()
        changes = patch.dict(os.environ, {'HOME': str(self.home), 'PATH': str(self.tools), 'XDG_DATA_HOME': '',
                                          'XDG_CONFIG_HOME': '', 'XDG_STATE_HOME': ''})
        changes.start(); self.addCleanup(changes.stop)
        self.x = load()
        self.x.FLATPAK_MENUS = (self.home / 'flatpak',)
        self.calls = []
        self.x.systemctl = lambda *arguments: self.calls.append(arguments) or True

    def program(self, name):
        path = self.tools / name
        path.write_text('#!/bin/sh\n'); path.chmod(0o755)
        return str(path)

    def test_finds_package_appimage_and_flatpak(self):
        self.assertIsNone(self.x.launcher())
        self.program('flatpak')
        self.assertIsNone(self.x.launcher())
        (self.home / 'flatpak').mkdir()
        (self.home / 'flatpak/com.epicgames.launcher.desktop').symlink_to('/nowhere')
        self.assertEqual(self.x.launcher(), ['flatpak', 'run', 'com.epicgames.launcher'])
        image = self.home / 'App Images/epic_games_launcher.appimage'
        image.parent.mkdir(); image.touch()
        entry = self.x.DATA / 'applications/epic_games_launcher.desktop'
        entry.parent.mkdir(parents=True)
        entry.write_text(f'[Desktop Entry]\nExec=env DESKTOPINTEGRATION=1 "{image}" %u\n')
        self.assertEqual(self.x.launcher(), ['env', 'DESKTOPINTEGRATION=1', str(image)])
        package = self.program('EpicGamesLauncher')
        self.assertEqual(self.x.launcher(), [package])

    def test_opens_in_the_tray_unless_the_launcher_does_it(self):
        package = self.program('EpicGamesLauncher')
        with patch.object(self.x.os, 'execvp') as opened:
            self.x.open_launcher()
            opened.assert_called_once_with(package, [package, '--autostart'])
            opened.reset_mock()
            settings = self.x.DATA / self.x.SETTINGS
            settings.parent.mkdir(parents=True)
            settings.write_text('{"startOnBoot": false}'); self.x.open_launcher(); opened.assert_called_once()
            opened.reset_mock()
            settings.write_text('{"startOnBoot": true}'); self.x.open_launcher(); opened.assert_not_called()

    def test_follows_what_is_installed(self):
        self.x.prepare()
        self.assertFalse(self.x.AUTOSTART.exists() or self.x.UNIT_FILE.exists())
        package = self.program('EpicGamesLauncher')
        self.x.prepare()
        self.assertIn('--abrir', self.x.AUTOSTART.read_text())
        self.assertIn('--servir', self.x.UNIT_FILE.read_text())
        self.assertIn(('enable', self.x.UNIT), self.calls)
        self.calls.clear(); self.x.prepare()
        self.assertEqual(self.calls, [])  # Opening the Central again changes nothing.
        Path(package).unlink()
        with patch.object(self.x, 'Neighbour') as tray:
            self.x.prepare()
        tray.return_value.tray.assert_called_once_with(False)
        self.assertFalse(any(path.exists() for path in (self.x.AUTOSTART, self.x.UNIT_FILE, self.x.OFFERED)))
        self.program('EpicGamesLauncher'); self.x.prepare()
        self.assertTrue(self.x.AUTOSTART.exists())  # Installed again: opens with the system again.

    def test_respects_who_turned_it_off(self):
        self.program('EpicGamesLauncher'); self.x.prepare()
        hidden = self.x.AUTOSTART.read_text() + 'Hidden=true\n'
        self.x.AUTOSTART.write_text(hidden); self.x.prepare()
        self.assertEqual(self.x.AUTOSTART.read_text(), hidden)
        self.x.AUTOSTART.unlink(); self.x.prepare()
        self.assertFalse(self.x.AUTOSTART.exists())

    def test_title_goes_right_after_steam(self):
        titles = ['Discord', 'Steam', 'Telegram', self.x.TITLE, '']
        self.assertEqual(sorted(titles)[2:4], ['Steam', self.x.TITLE])

    @unittest.skipUnless(shutil.which('node', path=os.defpath + ':/usr/local/bin:/opt/node22/bin'), 'node ausente')
    def test_changes_only_its_own_id_in_the_tray(self):
        node = shutil.which('node', path=os.defpath + ':/usr/local/bin:/opt/node22/bin')
        def run(settings, hide, inner=False):
            code = '''const s=%s, print=x=>console.log(x), tray={readConfig:(k,d)=>s[k]??d, writeConfig:(k,v)=>{s[k]=String(v)}, reloadConfig(){}};
            const w=%s ? {readConfig:()=>"9"} : tray, desktopById=n=>n===9?tray:null, panels=()=>[{widgets:()=>[w]}];
            %s; console.log(JSON.stringify(s));''' % (json.dumps(settings), json.dumps(inner), self.x.tray_script(hide))
            done, after = subprocess.run([node, '-e', code], capture_output=True, text=True, check=True).stdout.splitlines()
            return done, json.loads(after)
        before = dict(hiddenItems='a,b', shownItems='c', disabledStatusNotifiers='')
        for inner in (False, True):
            done, after = run(before, True, inner)
            self.assertEqual(done, 'CALLAS:1')
            self.assertEqual(after, dict(hiddenItems='a,b,main-tray', shownItems='c', disabledStatusNotifiers='main-tray'))
            self.assertEqual(run(after, True, inner)[1], after)
            self.assertEqual(run(after, False, inner)[1], before)
        self.assertEqual(run({'showAllItems': 'true'}, True), ('CALLAS:0', {'showAllItems': 'true'}))


@unittest.skipUnless(shutil.which('dbus-run-session') and shutil.which('gdbus'), 'D-Bus de teste ausente')
class Session(unittest.TestCase):
    """The real messages, in a session of its own."""
    def start(self, trays='1', icon='EpicGamesLauncher.py'):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        place = Path(folder.name)
        (place / 'watcher.py').write_text(WATCHER); (place / icon).write_text(ICON)
        clean = {key: value for key, value in os.environ.items() if key not in ('DBUS_SESSION_BUS_ADDRESS', 'DISPLAY')}
        bus = subprocess.Popen(['dbus-run-session', '--', 'sh', '-c', 'echo "$DBUS_SESSION_BUS_ADDRESS"; exec cat'],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=clean)
        self.addCleanup(bus.communicate)
        self.env = {**clean, 'DBUS_SESSION_BUS_ADDRESS': bus.stdout.readline().strip(), 'HOME': str(place)}
        self.watcher = self.run_program(place / 'watcher.py', HELPER, trays)
        self.assertEqual(self.watcher.stdout.readline(), 'ready\n')
        self.icon_file = place / icon

    def run_program(self, *command):
        process = subprocess.Popen([sys.executable, *map(str, command)], env=self.env, stdout=subprocess.PIPE, text=True)
        def end():
            process.kill(); process.communicate()
        self.addCleanup(end)
        return process

    def ask(self, service, path, method, *values):
        result = subprocess.run(['gdbus', 'call', '--session', '--dest', service, '--object-path', path, '--method', method,
                                 *values], env=self.env, capture_output=True, text=True, timeout=10)
        return result.stdout if result.returncode == 0 else 'ERRO'

    def items(self, number):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            text = self.ask('org.kde.StatusNotifierWatcher', '/StatusNotifierWatcher', 'org.freedesktop.DBus.Properties.Get',
                            'org.kde.StatusNotifierWatcher', 'RegisteredStatusNotifierItems')
            found = [part for part in text.split("'")[1::2]]
            if len(found) == number: return found
            time.sleep(.05)
        self.fail(f'{number} ícones esperados: {text}')

    def test_same_icon_after_steam(self):
        self.start()
        helper = self.run_program(HELPER, '--servir') if os.geteuid() else self.run_as_root()
        icon = self.run_program(self.icon_file, HELPER, 'main-tray')
        copy = next(item for item in self.items(2) if item.startswith(':')).partition('/')[0]
        def get(name): return self.ask(copy, '/StatusNotifierItem', 'org.freedesktop.DBus.Properties.Get', 'org.kde.StatusNotifierItem', name)
        self.assertIn('Steam · Epic Games', get('Title')); self.assertIn('callas-epic-games', get('Id'))
        self.assertIn('ApplicationStatus', get('Category'))
        everything = self.ask(copy, '/StatusNotifierItem', 'org.freedesktop.DBus.Properties.GetAll', 'org.kde.StatusNotifierItem')
        self.assertIn('Steam · Epic Games', everything); self.assertIn('[byte 0xff, 0x01, 0x02, 0x03]', everything)
        self.ask(copy, '/StatusNotifierItem', 'org.kde.StatusNotifierItem.ProvideXdgActivationToken', 'vale')
        self.ask(copy, '/StatusNotifierItem', 'org.kde.StatusNotifierItem.Activate', '1', '2')
        self.assertTrue(select.select([icon.stdout], [], [], 5)[0]); self.assertEqual(icon.stdout.readline(), 'activate vale\n')
        self.assertIn('Configurações', self.ask(copy, '/MenuBar', 'com.canonical.dbusmenu.GetLayout', '0', '--', '-1', '[]'))
        self.assertEqual(self.ask(copy, '/StatusNotifierItem', 'org.kde.StatusNotifierItem.Nada'), 'ERRO')
        icon.kill(); self.items(0)
        self.run_program(self.icon_file, HELPER, 'main-tray'); self.items(2)
        helper.terminate(); self.items(1)

    def test_other_programs_keep_their_names(self):
        self.start(icon='outro.py')
        self.run_program(HELPER, '--servir') if os.geteuid() else self.run_as_root()
        self.run_program(self.icon_file, HELPER, 'steam'); self.items(1); time.sleep(.5); self.items(1)
        self.run_program(self.icon_file, HELPER, 'main-tray')
        copy = next(item for item in self.items(3) if item.startswith(':')).partition('/')[0]
        text = self.ask(copy, '/StatusNotifierItem', 'org.freedesktop.DBus.Properties.GetAll', 'org.kde.StatusNotifierItem')
        self.assertNotIn('Epic', text); self.assertIn("'Title': <''>", text); self.assertIn("'main-tray-", text)

    def test_leaves_the_icon_alone_when_the_tray_does_not_follow(self):
        self.start(trays='0')
        self.run_program(HELPER, '--servir') if os.geteuid() else self.run_as_root()
        self.run_program(self.icon_file, HELPER, 'main-tray'); self.items(1); time.sleep(.7); self.items(1)

    def run_as_root(self):
        """The helper refuses root; a test machine may have nobody else."""
        return self.run_program('-c', f'import runpy; runpy.run_path({str(HELPER)!r})["serve"]()')


if __name__ == '__main__':
    unittest.main()
