"""Settings of the Central and its icon beside the clock, on a private D-Bus."""
import json
import configparser
import fcntl
import importlib.util
import os
from pathlib import Path
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
STATE = tempfile.TemporaryDirectory()
os.environ['XDG_STATE_HOME'] = STATE.name


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gui = load('settings_gui', ROOT / 'atualizador/callas-update-gui.py')
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
APP = gui.QApplication.instance() or gui.QApplication([])


class Folder(unittest.TestCase):
    """The helper with every path inside a temporary folder."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='central bandeja ')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = self.root / 'app'
        self.app.mkdir()
        shutil.copy(ROOT / 'central/callas-bandeja.py', self.app)
        (self.app / 'portable.json').write_text('{"version": "3.80.0"}')
        self.environment = {**os.environ, 'HOME': str(self.root), 'XDG_CONFIG_HOME': str(self.root / 'config'),
                            'XDG_STATE_HOME': str(self.root / 'state'), 'XDG_DATA_HOME': str(self.root / 'data'),
                            'XDG_RUNTIME_DIR': str(self.root), 'TMPDIR': str(self.root)}
        with patch.dict(os.environ, self.environment):
            self.tray = load('tray_under_test', self.app / 'callas-bandeja.py')


class ChoiceTests(Folder):
    def test_everything_starts_off_and_starting_with_the_system_needs_the_icon(self):
        tray = self.tray
        self.assertFalse(tray.background() or tray.starts_with_system())
        tray.set_start_with_system(True)
        self.assertTrue(tray.background() and tray.starts_with_system())
        entry = configparser.ConfigParser(interpolation=None)
        entry.read(tray.AUTOSTART, encoding='utf-8')
        command = shlex.split(entry['Desktop Entry']['Exec'])
        self.assertEqual(command, tray.command())
        tray.set_start_with_system(False)
        self.assertTrue(tray.background())
        self.assertFalse(tray.starts_with_system())
        tray.set_start_with_system(True)
        tray.set_background(False)
        self.assertFalse(tray.AUTOSTART.exists() or tray.background() or tray.starts_with_system())

    def test_what_kde_turned_off_is_shown_as_off(self):
        self.tray.set_start_with_system(True)
        with self.tray.AUTOSTART.open('a') as entry:
            entry.write('Hidden=true\n')
        self.assertFalse(self.tray.starts_with_system())
        self.assertTrue(self.tray.background())

    def test_damaged_settings_are_off(self):
        for text in ('', '[]', '{"segundo_plano": "sim"}', '{'):
            self.tray.atomic(self.tray.SETTINGS, text)
            self.assertFalse(self.tray.background())

    def test_pause_goes_from_tomorrow_to_a_year_and_keeps_the_other_choices(self):
        tray = self.tray
        tray.set_background(True)
        self.assertEqual(tray.paused_until(), 0)
        for days in (1, 30, 396):
            tray.set_pause(days)
            self.assertAlmostEqual(tray.paused_until() - time.time(), days * 86400, delta=3700)
        for days in (397, -1):
            with self.assertRaises(ValueError):
                tray.set_pause(days)
        self.assertTrue(tray.paused_until())
        tray.set_background(True)
        self.assertTrue(tray.paused_until())
        tray.set_pause(9, tray.SYSTEM_PAUSE)
        self.assertAlmostEqual(tray.paused_until(tray.SYSTEM_PAUSE) - time.time(), 9 * 86400, delta=3700)
        self.assertGreater(tray.paused_until(), tray.paused_until(tray.SYSTEM_PAUSE))
        with patch.object(tray.time, 'time', return_value=time.time() - 5 * 86400):
            self.assertEqual(tray.paused_until(), 0)  # The clock went back.
        tray.set_pause(0)
        self.assertEqual(tray.paused_until(), 0)
        self.assertTrue(tray.paused_until(tray.SYSTEM_PAUSE))
        self.assertTrue(tray.background())
        for value in ('"x"', 'true', 'null', '1', 'NaN', 'Infinity'):
            tray.atomic(tray.SETTINGS, '{"pausa_ate": %s}' % value)
            self.assertEqual(tray.paused_until(), 0)

    def test_messages_survive_the_round_trip(self):
        tray = self.tray
        for kind, value in (('s', 'ação'), ('a{sv}', {'a': ('i', -3), 'b': ('as', ['x', ''])}), ('ai', []), ('o', '/a'),
                            ('(sa(iiay)ss)', ('', [(1, 2, b'\x03\x04')], 'x', 'y')), ('a(ia{sv})', [(1, {}), (2, {'k': ('b', True)})]),
                            ('v', ('(ia{sv}av)', (1, {'l': ('s', 'x')}, [('u', 7)])))):
            data = bytearray(b'\0')  # An odd start proves the alignment.
            tray.write_value(data, kind, value)
            self.assertEqual(tray.read_value(bytes(data), 1, kind, '<'), (value, len(data)))


@unittest.skipUnless(shutil.which('dbus-daemon') and os.geteuid(), 'Precisa do dbus-daemon e de um usuário comum')
class IconTests(Folder):
    def setUp(self):
        super().setUp()
        self.address = f'unix:path={self.root}/bus'.replace(' ', '%20')
        # Without the services of the computer, which would start the real Plasma.
        rules = self.root / 'bus.conf'
        rules.write_text(f'<busconfig><type>session</type><listen>{self.address}</listen><policy context="default">'
                         '<allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/>'
                         '</policy></busconfig>')
        daemon = subprocess.Popen(['dbus-daemon', '--nofork', '--nosyslog', f'--config-file={rules}'],
                                  stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (daemon.kill(), daemon.wait()))
        self.environment['DBUS_SESSION_BUS_ADDRESS'] = self.address
        # The published version comes from a false curl; the Central is a script that only says it was opened.
        programs = self.root / 'bin'
        programs.mkdir()
        self.published = self.root / 'published'
        self.publish('3.80.0')
        (programs / 'curl').write_text(
            f'#!/bin/sh\nfor address; do :; done\ncase $address in\n*info/refs*) cat "{self.published}.refs" ;;\n'
            f'*"$(cat "{self.published}.commit")"*) cat "{self.published}" ;;\n*) exit 22 ;;\nesac\n')
        (programs / 'curl').chmod(0o755)
        self.environment['PATH'] = f'{programs}:{os.environ["PATH"]}'
        (self.app / 'callas-update-gui.py').write_text(
            f'import os, sys\nopen({str(self.root / "opened")!r}, "a").write('
            'repr((sys.argv[1:], os.environ.get("XDG_ACTIVATION_TOKEN"))) + "\\n")\n')
        self.until(lambda: (self.root / 'bus').exists())
        with patch.dict(os.environ, self.environment):
            self.client = self.tray.Bus()
        self.addCleanup(self.client.link.close)
        self.queue = []
        self.client.ask('RequestName', 'su', (self.tray.WATCHER, 4))

    def publish(self, version):
        commit = version.strip().replace('.', '').rjust(40, 'a')
        self.published.write_text(version)
        Path(f'{self.published}.commit').write_text(commit)
        Path(f'{self.published}.refs').write_text(f'001e# service=git-upload-pack\n'
            f'0000015b{commit} HEAD\0multi_ack\n003d{commit} refs/heads/main\n0000')

    def until(self, ready, seconds=8):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            result = ready()
            if result:
                return result
            time.sleep(.02)
        self.fail('Tempo esgotado')

    def message(self, wanted):
        def look():
            for index, message in enumerate(self.queue):
                if wanted(message):
                    return self.queue.pop(index)
            self.client.link.settimeout(.2)
            try:
                self.queue += self.client.receive()
            except TimeoutError:
                pass
        return self.until(look)

    def call(self, path, interface, member, signature='', values=()):
        serial = self.client.send(1, signature, values, path=path, interface=interface, member=member, destination=self.name)
        answer = self.message(lambda message: message['reply'] == serial)
        self.assertEqual(answer['kind'], 2, answer)
        return answer['body']

    def start(self):
        with patch.dict(os.environ, self.environment):
            self.tray.set_background(True)
        process = subprocess.Popen(self.tray.command(), env=self.environment)
        self.addCleanup(lambda: (process.kill(), process.wait()))
        self.name = self.message(lambda message: message['member'] == 'RegisterStatusNotifierItem')['body'][0]
        return process

    def item(self):
        return self.call(self.tray.ITEM, 'org.freedesktop.DBus.Properties', 'GetAll', 's', ('org.kde.StatusNotifierItem',))[0]

    def labels(self):
        layout = self.call(self.tray.MENU, 'com.canonical.dbusmenu', 'GetLayout', 'iias', (0, -1, []))[1]
        return {child[1][1]['label'][1]: child[1][0] for child in layout[2] if 'label' in child[1][1]}

    def choose(self, label):
        self.call(self.tray.MENU, 'com.canonical.dbusmenu', 'Event', 'isvu', (self.labels()[label], 'clicked', ('s', ''), 0))

    def opened(self):
        path = self.root / 'opened'
        return path.read_text().splitlines() if path.exists() else []

    def test_nothing_runs_while_it_is_off(self):
        self.assertEqual(subprocess.run(self.tray.command(), env=self.environment, timeout=5).returncode, 0)
        self.assertFalse(self.tray.LOCK.exists())

    def test_click_and_menu_open_the_central(self):
        self.start()
        self.assertEqual(self.item()['IconName'], ('s', self.tray.ICON))
        self.assertTrue((self.root / f'data/icons/hicolor/scalable/status/{self.tray.ICON}.svg').is_file())
        self.call(self.tray.ITEM, 'org.kde.StatusNotifierItem', 'ProvideXdgActivationToken', 's', ('permit',))
        self.call(self.tray.ITEM, 'org.kde.StatusNotifierItem', 'Activate', 'ii', (0, 0))
        self.until(lambda: self.opened() == ["([], 'permit')"])
        self.assertEqual(list(self.labels()), ['Abrir a Central', 'Configurações', 'Sair'])
        self.choose('Configurações')
        self.until(lambda: self.opened()[1:] == ["(['--configuracoes'], None)"])

    def test_stays_between_the_battery_and_the_network(self):
        source = (ROOT / 'perifericos/app/callas_perifericos/item.py').read_text(encoding='utf-8')
        battery = source.split("TITULO = '")[1].split("'")[0]
        self.assertIn("'Category': ('s', 'Hardware')", source)
        for language, network in (('pt_BR.UTF-8', 'Redes'), ('es_ES.UTF-8', 'Redes'), ('en_US.UTF-8', 'Networks'),
                                  ('de_DE.UTF-8', 'Netzwerke'), ('C', 'Networks')):
            with patch.dict(os.environ, {'LC_ALL': '', 'LC_MESSAGES': '', 'LANGUAGE': '', 'LANG': language}):
                shield = self.tray.place_name()
            self.assertEqual(sorted((battery, network, shield))[1], shield, language)
        self.start()
        self.assertEqual(self.item()['Category'], ('s', 'Hardware'))
        self.assertEqual(self.item()['ToolTip'][1][2], 'Central Callas OS')

    def test_open_window_is_reused(self):
        self.start()
        with socket.socket(socket.AF_UNIX) as window:
            window.bind(str(self.root / f'callas-update-gui-{os.getuid()}'))
            window.listen()
            window.settimeout(5)
            for label, message in (('Abrir a Central', b'activate\n'), ('Configurações', b'settings\n'), ('Sair', b'quit\n')):
                self.choose(label)
                with window.accept()[0] as link:
                    self.assertEqual(link.recv(100), message)
        self.assertFalse(self.opened())

    def test_new_version_marks_the_icon_until_it_is_installed(self):
        process = self.start()
        self.publish('3.81.0\n')
        subprocess.run(self.tray.command(), env=self.environment, timeout=5)  # What opening the Central does.
        self.until(lambda: self.item()['IconName'] == ('s', self.tray.ICON_NEW))
        self.assertIn('Ver a nova versão 3.81.0', self.labels())
        (self.app / 'portable.json').write_text('{"version": "3.81.0"}')
        subprocess.run(self.tray.command(), env=self.environment, timeout=5)
        self.until(lambda: self.item()['IconName'] == ('s', self.tray.ICON))
        self.assertIsNone(process.poll())

    def test_update_installed_without_opening_the_central_clears_the_mark(self):
        """Nobody tells the icon: it has to notice, and Plasma only reads it again after the signals."""
        self.client.ask('AddMatch', 's', ("type='signal'",))
        self.publish('3.81.0')
        self.quick_start()
        self.until(lambda: self.item()['IconName'] == ('s', self.tray.ICON_NEW))
        self.message(lambda message: message['member'] == 'LayoutUpdated')
        old = self.labels()['Ver a nova versão 3.81.0']
        self.queue.clear()
        (self.app / 'portable.json').write_text('{"version": "3.81.0"}')
        for member in ('NewIcon', 'NewToolTip', 'LayoutUpdated'):
            self.message(lambda message: message['member'] == member)
        self.assertEqual(list(self.labels()), ['Abrir a Central', 'Configurações', 'Sair'])
        # A menu that was already on the screen still opens the Central, which says it is the newest one.
        self.call(self.tray.MENU, 'com.canonical.dbusmenu', 'Event', 'isvu', (old, 'clicked', ('s', ''), 0))
        self.until(lambda: self.opened() == ["(['--atualizar'], None)"])

    def test_opening_the_menu_already_shows_what_is_installed(self):
        self.client.ask('AddMatch', 's', ("type='signal'",))
        self.publish('3.81.0')
        self.start()
        subprocess.run(self.tray.command(), env=self.environment, timeout=5)
        self.until(lambda: self.item()['IconName'] == ('s', self.tray.ICON_NEW))
        about = (self.tray.MENU, 'com.canonical.dbusmenu', 'AboutToShow', 'i', (0,))
        self.assertEqual(self.call(*about), [0])
        (self.app / 'portable.json').write_text('{"version": "3.81.0"}')
        self.queue.clear()
        self.assertEqual(self.call(*about), [1])
        self.message(lambda message: message['member'] == 'NewIcon')
        self.assertEqual(self.call(*about), [0])

    def notification(self):
        """Answer as the notification service of KDE and return what was asked."""
        message = self.message(lambda message: message['member'] == 'Notify')
        self.client.reply(message, 'u', (7,))
        return message['body']

    def notices(self):
        return [message for message in self.queue if message['member'] == 'Notify']

    def tell(self, member, signature, values):
        self.client.signal(self.tray.NOTICES_PATH, self.tray.NOTICES, member, signature, values)

    def quick_start(self):
        """The first question right away, instead of after 20 seconds."""
        script = self.app / 'callas-bandeja.py'
        script.write_text(script.read_text().replace('time.monotonic() + 20', 'time.monotonic()')
                          .replace('INTERVAL = 60', 'INTERVAL = 1'))
        return self.start()

    def test_new_version_is_announced_once_and_the_click_opens_the_update(self):
        self.client.ask('RequestName', 'su', (self.tray.NOTICES, 4))
        self.publish('3.81.0')
        process = self.quick_start()
        name, _, icon, title, text, actions, hints, _ = self.notification()
        self.assertEqual((name, icon, title), ('Central Callas OS', 'callas-update', 'Nova versão da Central Callas OS'))
        self.assertIn('3.81.0', text)
        self.assertEqual(actions[::2], ['default', 'update'])
        self.tell('ActionInvoked', 'us', (8, 'default'))  # Of another program.
        self.tell('NotificationClosed', 'uu', (7, 1))
        self.tell('ActivationToken', 'us', (7, 'permit'))
        self.tell('ActionInvoked', 'us', (7, 'default'))
        self.until(lambda: self.opened() == ["([], 'permit')"])
        # Neither the next questions nor a restart repeat it; another version does.
        process.kill(); process.wait()
        self.start()
        time.sleep(2.5)
        self.item()
        self.assertFalse(self.notices())
        self.publish('3.82.0')
        self.assertIn('3.82.0', self.notification()[4])

    def test_notice_asked_by_the_window_ends_with_the_click_or_when_dismissed(self):
        self.client.ask('RequestName', 'su', (self.tray.NOTICES, 4))
        for member, signature, values, opened in (('NotificationClosed', 'uu', (7, 2), 0), ('ActionInvoked', 'us', (7, 'update'), 1)):
            process = subprocess.Popen([*self.tray.command(), '--avisar', '3.81.0'], env=self.environment)
            self.addCleanup(lambda process=process: (process.kill(), process.wait()))
            self.notification()
            self.tell(member, signature, values)
            self.assertEqual(process.wait(5), 0)
            self.until(lambda: len(self.opened()) == opened)
        self.assertIn('--atualizar', self.opened()[0])

    def test_notice_reads_two_numbers_and_the_same_version_is_an_update(self):
        self.client.ask('RequestName', 'su', (self.tray.NOTICES, 4))
        self.publish('4.0.0')
        self.quick_start()
        self.assertEqual(tuple(self.notification()[3:5]), ('Nova versão da Central Callas OS', 'A versão 4.0 já está disponível.'))
        self.assertIn('Ver a nova versão 4.0', self.labels())
        (self.app / 'portable.json').write_text('{"version": "4.0.0"}')
        self.publish('4.0.1')
        self.assertEqual(self.notification()[3], 'Nova atualização da Central Callas OS')
        self.assertIn('Ver a nova atualização', self.labels())

    def test_pause_keeps_the_icon_quiet_and_the_end_brings_the_notice(self):
        self.client.ask('RequestName', 'su', (self.tray.NOTICES, 4))
        self.publish('3.81.0')
        self.quick_start()
        self.notification()
        self.until(lambda: self.item()['IconName'] == ('s', self.tray.ICON_NEW))
        with patch.dict(os.environ, self.environment):
            self.tray.set_pause(7)
        self.until(lambda: self.item()['IconName'] == ('s', self.tray.ICON))
        self.assertEqual(list(self.labels()), ['Abrir a Central', 'Configurações', 'Sair'])
        self.publish('3.82.0')
        time.sleep(2.5)
        self.item()
        self.assertFalse(self.notices())
        settings = json.loads(self.tray.SETTINGS.read_text())
        self.tray.atomic(self.tray.SETTINGS, json.dumps({**settings, 'pausa_ate': time.time() + 1}))
        self.assertIn('3.82.0', self.notification()[4])
        self.assertIn('Ver a nova versão 3.82.0', self.labels())

    def test_notice_that_nobody_showed_is_tried_again(self):
        self.tray.claim_notice('3.81.0')
        subprocess.run([*self.tray.command(), '--avisar', '3.81.0'], env=self.environment, check=True, timeout=5)
        self.assertTrue(self.tray.claim_notice('3.81.0'))
        self.assertFalse(self.tray.claim_notice('3.81.0'))

    def automatic(self, script):
        """A false update instead of the window; it says how it was called."""
        with patch.dict(os.environ, self.environment):
            self.tray.set_automatic(True)
        (self.app / 'callas-update-gui.py').write_text(
            f'import json, sys\nfrom pathlib import Path\nopen({str(self.root / "opened")!r}, "a").write(repr(sys.argv[1:]) + "\\n")\n' + script)

    def test_automatic_update_runs_alone_and_leaves_the_green_mark(self):
        self.client.ask('RequestName', 'su', (self.tray.NOTICES, 4))
        self.publish('3.81.0')
        self.automatic(f'''
Path({str(self.app / "portable.json")!r}).write_text('{{"version": "3.81.0"}}')
mark = Path({str(self.tray.UPDATED)!r}); mark.write_text('{{"de": "3.80.0", "para": "3.81.0"}}')
''')
        self.quick_start()
        self.until(lambda: self.item()['IconName'] == ('s', self.tray.ICON_UPDATED))
        self.assertEqual(self.opened(), ["['--atualizar-sozinha']"])
        self.assertFalse(self.notices())  # Nothing is offered before: it is told when it is ready.
        self.assertEqual(self.item()['ToolTip'][1][3], 'Atualizada para a versão 3.81.0')
        self.assertIn('Ver o que mudou', self.labels())
        self.assertIn('#3ddc84', (self.root / f'data/icons/hicolor/scalable/status/{self.tray.ICON_UPDATED}.svg').read_text())
        time.sleep(1.5)
        self.assertEqual(len(self.opened()), 1)
        self.choose('Ver o que mudou')
        self.until(lambda: self.opened()[1:] == ["['--novidades']"])
        self.tray.UPDATED.unlink()  # The person opened the Central.
        self.until(lambda: self.item()['IconName'] == ('s', self.tray.ICON))

    def test_automatic_update_that_fails_is_offered_and_not_repeated_at_once(self):
        self.client.ask('RequestName', 'su', (self.tray.NOTICES, 4))
        self.publish('3.81.0')
        self.automatic('sys.exit(1)')
        self.quick_start()
        self.assertIn('3.81.0', self.notification()[4])
        self.assertEqual(self.item()['IconName'], ('s', self.tray.ICON_NEW))
        time.sleep(2.5)
        self.assertEqual(len(self.opened()), 1)

    def test_automatic_update_leaves_the_open_window_and_the_pause_alone(self):
        self.publish('3.81.0')
        self.automatic('')
        with patch.dict(os.environ, self.environment):
            self.tray.set_pause(7)
        with open(self.tray.WINDOW_LOCK, 'a') as window:
            self.quick_start()
            time.sleep(2)
            self.assertFalse(self.opened())
            fcntl.flock(window, fcntl.LOCK_EX)
            self.assertTrue(self.tray.held(self.tray.WINDOW_LOCK))
            with patch.dict(os.environ, self.environment):
                self.tray.set_pause(0)
            time.sleep(2.5)
            self.assertFalse(self.opened())
        self.assertFalse(self.tray.held(self.tray.WINDOW_LOCK))
        self.until(self.opened)

    def test_notice_of_the_automatic_update_leads_to_what_changed(self):
        self.client.ask('RequestName', 'su', (self.tray.NOTICES, 4))
        for before, after, text in (('4.2.3', '4.2.4', 'se atualizou sozinha'), ('4.2.49', '4.3.0', 'versão 4.3.')):
            process = subprocess.Popen([*self.tray.command(), '--atualizada', before, after], env=self.environment)
            self.addCleanup(lambda process=process: (process.kill(), process.wait()))
            notice = self.notification()
            self.assertEqual(notice[3], 'Central Callas OS atualizada')
            self.assertIn(text, notice[4])
            self.tell('ActionInvoked', 'us', (7, 'changes'))
            self.assertEqual(process.wait(5), 0)
        self.until(lambda: self.opened() == ["(['--novidades'], None)"] * 2)

    def test_notice_tells_what_changed(self):
        (self.app / 'CHANGELOG.md').write_text('# H\n\n## 4.2.5 — x\n\n- **Novo demais**: a.\n\n## 4.2.4 — x\n\nFeita por: X\n\n- **Um**: a.\n- **Dois:** b.\n\n'
                                               '## 4.2.3 — x\n\n- **Velho**: a.\n', encoding='utf-8')
        with patch.object(self.tray, 'HERE', self.app):
            self.assertEqual(self.tray.changed_titles('4.2.3', '4.2.4'), ['Um', 'Dois'])
        with patch.object(self.tray, 'HERE', self.app / 'nada'):
            self.assertEqual(self.tray.changed_titles('4.2.3', '4.2.4'), [])

    def whole_update(self, code, version='3.81.0'):
        """The real window file, without a window, over a false installer."""
        shutil.copy(ROOT / 'atualizador/callas-update-gui.py', self.app)
        shutil.copy(ROOT / 'atualizador/callas-logs.py', self.app)
        (self.app / 'callas-central-portable.py').write_text(
            'import sys\nfrom pathlib import Path\nif sys.argv[1:] == ["--update-central"]:\n'
            f'    if not {code}: Path(__file__).with_name("portable.json").write_text(\'{{"version": "{version}"}}\')\n'
            f'    print("Central Callas OS {version} instalada para Teste." if not {code} else "Falhou"); sys.exit({code})\n'
            'print("{}")\n')
        return subprocess.run([sys.executable, str(self.app / 'callas-update-gui.py'), '--atualizar-sozinha'], env=self.environment,
                              capture_output=True, text=True, timeout=60)

    def test_whole_update_without_a_window(self):
        self.client.ask('RequestName', 'su', (self.tray.NOTICES, 4))
        with patch.dict(os.environ, self.environment):
            self.assertEqual(self.whole_update(0).returncode, self.tray.BUSY)  # Never without the choice of the person.
            self.tray.set_automatic(True)
        self.assertFalse(self.tray.updated())
        done = self.whole_update(1)
        self.assertEqual((done.returncode, self.tray.updated()), (1, {}), done.stderr)
        with open(self.tray.UPDATE_LOCK, 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.whole_update(0).returncode, self.tray.BUSY)
        done = self.whole_update(0)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.tray.updated(), {'de': '3.80.0', 'para': '3.81.0'})
        self.assertIn('3.81.0', self.notification()[4])
        records = [path.read_text() for path in self.root.rglob('*.log')]
        self.assertEqual(sorted('Resultado: concluída' in text for text in records), [False, True])
        self.assertTrue(all('Versão anterior: 3.80.0' in text for text in records))
        self.assertEqual(self.whole_update(0).returncode, self.tray.BUSY)  # Nothing newer.
        with patch.dict(os.environ, self.environment): self.tray.stop()

    def test_a_new_file_takes_over_and_the_panel_can_restart(self):
        process = self.start()
        with (self.app / 'callas-bandeja.py').open('a') as program:
            program.write('\n# nova\n')
        subprocess.run(self.tray.command(), env=self.environment, timeout=5)
        self.message(lambda message: message['member'] == 'RegisterStatusNotifierItem')
        self.client.ask('ReleaseName', 's', (self.tray.WATCHER,))
        self.client.ask('RequestName', 'su', (self.tray.WATCHER, 4))
        self.message(lambda message: message['member'] == 'RegisterStatusNotifierItem')
        self.assertIsNone(process.poll())
        self.assertEqual(self.tray.LOCK.read_text(), str(process.pid))

    def test_quit_uninstall_and_end_of_session(self):
        process = self.start()
        self.choose('Sair')
        self.assertEqual(process.wait(5), 0)
        process = self.start()
        subprocess.run([*self.tray.command(), '--remover'], env=self.environment, check=True, timeout=5)
        self.assertEqual(process.wait(5), 0)
        self.assertFalse(self.tray.SETTINGS.exists() or list((self.root / 'data').rglob('*.svg')))

    def test_little_memory(self):
        process = self.start()
        self.item()
        used = next(line for line in Path(f'/proc/{process.pid}/smaps_rollup').read_text().splitlines()
                    if line.startswith('Private_Dirty'))
        self.assertLess(int(used.split()[1]), 16 * 1024)


class ResumeTests(Folder):
    """An update of Callas OS that was cut, for example by turning the computer off."""
    def setUp(self):
        super().setUp()
        (self.app / 'portable.json').unlink()
        for name, value in (('RELEASE', self.root / 'release.json'), ('SYSTEM_LOCK', self.root / 'system.lock')):
            change = patch.object(self.tray, name, value); change.start(); self.addCleanup(change.stop)
        self.state('incomplete')
        self.tray.set_automatic(True)
        change = patch.object(self.tray.subprocess, 'Popen'); self.popen = change.start(); self.addCleanup(change.stop)
        self.popen.return_value.poll.return_value = None
        self.icon = self.new_icon()

    def state(self, status, version='3.80.0'):
        self.tray.RELEASE.write_text(json.dumps({'version': version, 'target': '3.81.0', 'status': status}))

    def new_icon(self):
        icon = self.tray.Tray(Mock()); icon.published = '3.81.0'
        return icon

    def end(self, code):
        self.popen.return_value.poll.return_value = self.popen.return_value.returncode = code
        self.icon.finish_children()
        self.popen.return_value.poll.return_value = None

    def test_resumes_once_and_a_failure_waits_for_the_person(self):
        self.assertEqual(self.icon.new_version(), '')  # Nothing is offered while it is going to be resumed alone.
        for _ in range(3): self.icon.update_alone()
        self.popen.assert_called_once()
        self.assertEqual(self.popen.call_args.args[0][-1], '--atualizar-sozinha')
        self.end(1)
        self.assertEqual(self.icon.new_version(), '3.81.0')
        self.icon.failed = self.icon.failed[0], 0  # The hour of waiting is over.
        for _ in range(3): self.icon.update_alone()
        self.popen.assert_called_once()
        self.icon.published = '3.82.0'; self.icon.update_alone()  # A newer version may have the correction.
        self.assertEqual(self.popen.call_count, 2)

    def test_resumes_also_with_nothing_newer_published(self):
        self.state('pending', '3.81.0')
        self.icon.update_alone()
        self.popen.assert_called_once()
        self.state('complete', '3.81.0'); self.end(0)
        self.icon.update_alone()
        self.popen.assert_called_once()

    def test_never_beside_another_update_nor_against_a_choice(self):
        for path in (self.tray.SYSTEM_LOCK, self.tray.WINDOW_LOCK, self.tray.UPDATE_LOCK):
            with open(path, 'a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                self.icon.update_alone()
        self.tray.set_pause(7); self.icon.update_alone()
        self.assertEqual(self.icon.new_version(), '3.81.0')
        self.tray.set_pause(0); self.tray.set_automatic(False); self.icon.update_alone()
        self.assertEqual(self.icon.new_version(), '3.81.0')
        self.popen.assert_not_called()


class SettingsPageTests(Folder):
    def window(self):
        for change in (patch.object(gui, 'load_tray', return_value=self.tray), patch.object(gui, 'start_tray'),
                       patch.object(self.tray, 'stop'), patch.object(gui.NativeAppsDialog, 'refresh'),
                       patch.object(gui.AppearancePage, 'run')):
            change.start()
            self.addCleanup(change.stop)
        window = gui.Window()
        self.addCleanup(window.deleteLater)
        window.show()
        APP.processEvents()
        return window

    def test_button_stays_in_the_title_of_every_page(self):
        window = self.window()
        for size in ((690, 620), (900, 770), (1900, 1000)):
            window.resize(*size)
            for tab in ('home', 'appearance', 'apps'):
                window.navigate(tab)
                APP.processEvents()
                self.assertTrue(window.gear.isVisible())
                self.assertIs(window.gear.window().childAt(window.gear.mapTo(window, window.gear.rect().center())), window.gear)
        window.show_activity()
        self.assertTrue(window.gear.isVisible())
        window.show_notice('Pergunta', '', (('Sim', lambda: None), ('Não', lambda: None)))
        self.assertFalse(window.gear.isEnabled())
        window.notice.hide()
        self.assertTrue(window.gear.isEnabled())

    def test_going_back_returns_to_the_tab_it_came_from(self):
        window = self.window()
        for tab in ('home', 'appearance', 'apps'):
            window.navigate(tab)
            QTest.mouseClick(window.gear, Qt.LeftButton)
            self.assertIsInstance(window.active_page, gui.SettingsPage)
            self.assertTrue(window.leave_subpage())
            self.assertEqual((window.category, isinstance(window.active_page, gui.AppearancePage)),
                             ('apps' if tab == 'apps' else 'home', tab == 'appearance'))

    def test_choices_are_saved_at_the_click(self):
        window = self.window()
        window.settings()
        page = window.active_page
        self.assertFalse(page.background.isChecked() or page.startup.isChecked())
        QTest.mouseClick(page.startup, Qt.LeftButton)
        self.assertTrue(page.background.isChecked() and page.startup.isChecked() and self.tray.starts_with_system())
        gui.start_tray.assert_called_once()
        QTest.mouseClick(page.background, Qt.LeftButton)
        self.assertFalse(page.background.isChecked() or page.startup.isChecked() or self.tray.AUTOSTART.exists())
        self.tray.stop.assert_called_once()

    def test_idle_choices_show_and_change_the_computer(self):
        window = self.window()
        with patch.object(gui, 'EXTRAS_HELPER', ROOT / 'central/callas-extras.py'), patch.object(gui.HelperPage, 'run') as run:
            window.settings(); APP.processEvents()
            page = window.active_page
            self.assertEqual(run.call_args.args[0][1:], ('--descanso',))
            run.call_args.args[1]('{"bloqueio": false, "tela": false, "suspender": true}')
            self.assertEqual([switch.isChecked() for switch in page.idle.values()], [False, False, True])
            QTest.mouseClick(page.idle['bloqueio'], Qt.LeftButton)
            self.assertEqual(run.call_args.args[0][1:], ('--descanso', 'bloqueio', 'sim'))

    def test_window_announces_only_what_it_did_not_ask_inside(self):
        with patch.object(gui, 'load_tray', return_value=self.tray), patch.object(gui.QProcess, 'startDetached') as start:
            gui.announce_version('3.81.0', False)
            gui.announce_version('3.81.0', True)
            start.assert_not_called()
            gui.announce_version('3.82.0', True)
            self.assertEqual(start.call_args.args[1][-2:], ['--avisar', '3.82.0'])

    def test_automatic_update_turns_on_the_icon_and_is_only_a_choice(self):
        window = self.window()
        window.settings()
        page = window.active_page
        self.assertFalse(page.automatic.isChecked())
        QTest.mouseClick(page.automatic, Qt.LeftButton)
        self.assertTrue(page.automatic.isChecked() and page.background.isChecked() and self.tray.automatic())
        QTest.mouseClick(page.automatic, Qt.LeftButton)
        self.assertFalse(page.automatic.isChecked() or self.tray.automatic())
        self.assertTrue(page.background.isChecked())
        self.assertTrue(any(found.title == 'Atualizar a Central automaticamente' for found in window.findings()))

    def test_failure_to_save_is_said_and_the_switch_tells_the_truth(self):
        window = self.window()
        window.settings()
        page = window.active_page
        with patch.object(self.tray, 'set_background', side_effect=PermissionError(13, 'Sem permissão')):
            QTest.mouseClick(page.background, Qt.LeftButton)
        self.assertIn('Sem permissão', page.feedback.text())
        self.assertFalse(page.background.isChecked())


class CompiledCopyTests(Folder):
    def test_opening_reuses_the_compiled_copy_and_keeps_the_options(self):
        script = self.app / 'callas-update-gui.py'
        shutil.copy(ROOT / 'atualizador/callas-update-gui.py', script)
        source = script.read_text(encoding='utf-8')
        start = source.index("if __name__ == '__main__':")
        script.write_text(source[:start] + "if __name__ == '__main__': print(sys.argv, sys.path[0], sys.pycache_prefix)\n",
                          encoding='utf-8')
        self.environment['XDG_CACHE_HOME'] = str(self.root / 'cache')
        for _ in range(2):
            answer = subprocess.run([sys.executable, str(script), '--monitors'], env=self.environment, cwd=self.root,
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(answer.stdout.strip(), f"{[str(script), '--monitors']} {self.app} None", answer.stderr)
        self.assertEqual(len(list((self.root / 'cache/callas-central').rglob('*.pyc'))), 1)


if __name__ == '__main__':
    unittest.main()
