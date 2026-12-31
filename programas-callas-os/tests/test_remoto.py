"""Callas OS on the phone: the service of the computer, what it may do as administrator, and the page of the Central."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import struct
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import zipfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'remoto/callas-remoto.py'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ServiceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='celular ')
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        variables = patch.dict(os.environ, HOME=folder.name, XDG_RUNTIME_DIR=folder.name + '/run',
                               XDG_CONFIG_HOME=folder.name + '/config', XDG_DATA_HOME=folder.name + '/data')
        variables.start()
        self.addCleanup(variables.stop)
        self.x = load('remoto_under_test', HELPER)

    def test_the_code_on_the_screen_is_the_one_a_camera_reads(self):
        # Read by ZXing, the library of the phone, when these drawings were made.
        rows = self.x.qr('https://github.com/Callas157/arch-install')
        self.assertEqual(len(rows), 29)
        self.assertEqual({len(row) for row in rows}, {29})
        self.assertEqual(rows[0][:8], '11111110')
        self.assertEqual(hashlib.sha256('\n'.join(rows).encode()).hexdigest(), '39675d0d5b5c025db09d7bfd8c5a394f6b1e258edee8584c50ebc4945b41e6cb')
        self.assertEqual(len(self.x.qr('a' * 230)), 53)
        with self.assertRaises(ValueError):
            self.x.qr('a' * 231)

    def test_only_a_whole_https_address_starts_the_alexa(self):
        for wrong in ('http://x.com/a', 'ftp://x.com/a', 'https://x.com/a b', 'x.com'):
            with self.subTest(wrong), self.assertRaises(ValueError):
                self.x.set_alexa(wrong)
        self.x.set_alexa(' https://x.com/gatilho?token=1 ')
        self.assertEqual(self.x.options()['alexa'], 'https://x.com/gatilho?token=1')
        monkey = 'https://api-v3.voicemonkey.io/trigger?token=1&device=ligar-pc'
        self.x.set_alexa(monkey); self.assertEqual(self.x.options()['alexa'], monkey)
        for wrong in ('https://app.voicemonkey.io/routines', 'https://api-v3.voicemonkey.io/webhooks/1?token=1&device=2',
                      'https://api-v3.voicemonkey.io/trigger?token=1'):
            with self.assertRaises(ValueError): self.x.set_alexa(wrong)
        self.assertEqual(self.x.options()['alexa'], monkey)
        place = 'https://api-v3.voicemonkey.io/trigger'
        for copied in (f'curl "{place}?token=ab_1-c&device=ligar-pc-3f"', f"curl -X GET '{place}?device=ligar-pc-3f&token=ab_1-c'",
                       f'curl -X POST {place} -H "Content-Type: application/json" -d \'{{"token": "ab_1-c", "device": "ligar-pc-3f"}}\'',
                       f'curl -X POST {place} \\  -H "Authorization: Bearer ab_1-c" \\  -d "{{\\"device\\":[\\"ligar-pc-3f\\"]}}"',
                       f'curl -G {place} -d token=ab_1-c -d device=ligar-pc-3f'):
            with self.subTest(copied):
                self.x.set_alexa(copied)
                self.assertEqual(self.x.options()['alexa'], place + '?token=ab_1-c&device=ligar-pc-3f')
        self.x.set_alexa('https://x.com/gatilho?token=1')
        self.assertEqual(self.x.OPTIONS.stat().st_mode & 0o777, 0o600)
        self.x.set_alexa('')
        self.assertEqual(self.x.options()['alexa'], '')

    def test_the_pictures_come_whole_out_of_the_video(self):
        def tag(body):
            return b'\x09' + len(body).to_bytes(3, 'big') + bytes(7) + body + struct.pack('>I', len(body) + 11)
        setup = b'\x17\0\0\0\0' + bytes([1, 100, 0, 31, 0xff, 0xe1, 0, 3]) + b'SPS' + bytes([1, 0, 3]) + b'PPS'
        movie = b'FLV\1\1\0\0\0\x09\0\0\0\0' + tag(setup) + tag(b'\x17\1\0\0\0' + b'\0\0\0\4KEY!') + tag(b'\x27\1\0\0\0' + b'\0\0\0\2ab')
        for piece in (1, 7, len(movie)):
            flv, found = self.x.Flv(), []
            for place in range(0, len(movie), piece):
                found += flv.feed(movie[place:place + piece])
            self.assertEqual(found, [(True, b'\0\0\0\1SPS\0\0\0\1PPS\0\0\0\1KEY!'), (False, b'\0\0\0\1ab')])

    def test_card_of_the_internet_and_its_address(self):
        root = self.home / 'net'
        for name, mac, wireless in (('enp5s0', '02:aa:bb:cc:dd:ee', False), ('wlan0', '02:11:22:33:44:55', True)):
            (root / name / 'device').mkdir(parents=True)
            (root / name / 'address').write_text(mac + '\n')
            if wireless:
                (root / name / 'wireless').mkdir()
        routes = self.home / 'route'
        line = '{}\t00000000\t0100A8C0\t0003\t0\t0\t{}\t00000000\t0\t0\t0\n'
        routes.write_text('Iface\n' + line.format('wlan0', 600) + line.format('enp5s0', 100))
        self.assertEqual(self.x.network(root, routes), {'placa': 'enp5s0', 'mac': '02:AA:BB:CC:DD:EE', 'cabo': True})
        routes.write_text('Iface\n' + line.format('wlan0', 600))
        self.assertFalse(self.x.network(root, routes)['cabo'])

    def test_the_window_is_held_as_plasma_does_and_always_let_go(self):
        hands = self.x.Hands.__new__(self.x.Hands)
        hands.input = self.x.Input.__new__(self.x.Input)
        hands.input.held, sent = set(), []
        hands.input.request = lambda target, opcode, body=b'': sent.append((opcode, *struct.unpack('<II', body)))
        config = self.home / 'config/kwinrc'
        config.parent.mkdir(exist_ok=True)
        self.x.CONFIG = config.parent
        for text, key in (('', 125), ('[MouseBindings]\nCommandAllKey=Alt\n', 56), ('[MouseBindings]\nCommandAll1=Nothing\n', None)):
            config.write_text(text)
            sent.clear()
            hands.do({'t': 'mover', 'd': True})
            config.write_text('')  # changed in the middle: what was pressed is what is let go
            hands.do({'t': 'mover', 'd': False})
            keys = [(10, key, 1)] if key else [], [(10, key, 0)] if key else []
            self.assertEqual(sent, [*keys[0], (2, 0x110, 1), (2, 0x110, 0), *keys[1]])
            self.assertFalse(hands.input.held)
        hands.do({'t': 'mover', 'd': True})
        hands.do({'t': 'soltar'})
        self.assertFalse(hands.input.held)

    def test_the_signal_is_put_back_unless_the_person_turned_it_off(self):
        card = {'placa': 'enp5s0', 'mac': '02:AA:BB:CC:DD:EE', 'cabo': True}
        for wakes, listens, wanted, times in ((True, True, None, 0), (True, None, None, 0), (False, True, None, 1), (True, False, True, 1), (False, False, False, 0)):
            self.x.write(self.x.OPTIONS, json.dumps({} if wanted is None else {'acordar': wanted}))
            with patch.object(self.x, 'network', return_value=card), patch.object(self.x, 'wakes', return_value=wakes), \
                    patch.object(self.x, 'listening', return_value=listens), patch.object(self.x, 'administrator', return_value='') as asked:
                self.x.keep_waking()
            self.assertEqual(asked.call_count, times, (wakes, listens, wanted))
        with patch.object(self.x.subprocess, 'run', return_value=Mock(returncode=1, stderr='Esta placa não liga.')):
            with self.assertRaisesRegex(RuntimeError, 'não liga'):
                self.x.set_waking('enp5s0', True)
        self.assertIs(self.x.options()['acordar'], False)

    def test_the_picture_is_not_asked_without_a_video_card(self):
        # KWin 6.8 closes, with the whole session, when it draws without one.
        self.assertIn("glob('renderD*')", HELPER.read_text().partition('async def photographed')[2][:200])

    def test_the_card_shows_only_the_phone_in_use(self):
        card = self.home / 'cartao/estado.ini'
        with patch.object(self.x, 'CARD', card):
            service = self.x.Service()
            service.card()
            self.assertFalse(card.exists())  # without the folder of Callas OS there is no card
            card.parent.mkdir()
            service.card()
            self.assertIn('estado=aguardando', card.read_text())
            old, new = Mock(since=1, environment={}), Mock(since=2, environment={})
            old.name, new.name = 'Galaxy A32', 'Galaxy "A56"\\'
            service.visits = {old, new}
            service.card()
            text = card.read_text()
            self.assertIn('estado=senha', text); self.assertIn('nome="Galaxy A56"\n', text); self.assertNotIn('A32', text)
            new.environment = {'WAYLAND_DISPLAY': 'wayland-0'}
            service.card()
            self.assertIn('estado=conectado', card.read_text())
            self.assertEqual(card.stat().st_mode & 0o777, 0o644)  # the login screen is another user

    def test_login_and_lock_screen_draw_the_same_card(self):
        def drawing(path):
            return path.read_text().split('// Callas Cartão: what')[1].split('// Callas Cartão: end.')[0]
        self.assertEqual(drawing(ROOT / 'temas/sddm/Main.qml'), drawing(ROOT / 'atualizador/callas-appearance.py'))
        self.assertIn('Qt.darker(root.surface', drawing(ROOT / 'temas/sddm/Main.qml'))  # the colour is of the theme

    def cable(self, devices, install='Success', code=0, running=False):
        """Installs through an adb that answers what the test says; returns the outcome and what was asked of it."""
        asked = []

        def adb(_program, *arguments, wait=20):
            asked.append(arguments)
            if arguments[0] == 'devices':
                return 0, 'List of devices attached\n' + (devices.pop(0) if len(devices) > 1 else devices[0]) + '\n'
            return (code, install) if 'install' in arguments else (0, '')
        with patch.object(self.x, 'adb', adb), patch.object(self.x, 'adb_program', return_value='adb'), \
                patch.object(self.x, 'adb_running', return_value=running), patch.object(self.x, 'download') as download, \
                patch.object(self.x.time, 'sleep'), patch.object(self.x.time, 'monotonic', side_effect=iter(range(0, 9000, 4))), \
                patch.object(self.x, 'samsung_on_the_cable', return_value=False):
            try:
                outcome = self.x.install_by_cable()
            except RuntimeError as error:
                outcome = str(error)
        self.assertEqual(download.called, any('install' in line for line in asked))
        return outcome, asked

    def test_the_cable_installs_after_the_person_allows_on_the_phone(self):
        ready = 'R58N device usb:1-4 product:a32 model:SM_A325M device:a32 transport_id:1'
        outcome, asked = self.cable(['R58N unauthorized usb:1-4 transport_id:1', ready])
        self.assertEqual(outcome, 'SM A325M')
        self.assertIn(('-s', 'R58N', 'shell', 'am', 'start', '-n', 'io.github.callas157.remoto/.Principal'), asked)
        self.assertEqual(asked[-1], ('kill-server',))
        # Whoever already uses adb keeps it open.
        self.assertNotIn(('kill-server',), self.cable([ready], running=True)[1])

    def test_the_cable_says_what_to_do_when_it_does_not_install(self):
        ready = 'R58N device usb:1-4 model:SM_A325M'
        for devices, words in (('', 'Nenhum celular'), ('emulator-5554 device model:x', 'Nenhum celular'),
                               ('192.168.0.9:5555 device product:a model:x', 'Nenhum celular'),
                               ('R58N unauthorized usb:1-4', 'toque em Permitir'), ('R58N offline usb:1-4', 'não respondeu'),
                               ('R58N no permissions (missing udev rules?); see [http://x] usb:1-4', 'espete de novo'),
                               (ready + '\nR9 device usb:1-5', 'mais de um')):
            with self.subTest(devices):
                self.assertIn(words, self.cable([devices])[0])
        for reason, words in (('INSTALL_FAILED_UPDATE_INCOMPATIBLE: x', 'outra assinatura'), ('INSTALL_FAILED_VERSION_DOWNGRADE', 'mais nova'),
                              ('INSTALL_FAILED_USER_RESTRICTED: x', 'Bloqueador'), ('INSTALL_FAILED_VERIFICATION_FAILURE', 'Bloqueador'),
                              ('INSTALL_FAILED_OUTRO', 'INSTALL_FAILED_OUTRO'), ('closed', 'Confira o cabo')):
            with self.subTest(reason):
                self.assertIn(words, self.cable([ready], 'Failure [' + reason + ']', 1)[0])

    def test_adb_comes_whole_and_without_a_password(self):
        source = self.home / 'adb.zip'
        with zipfile.ZipFile(source, 'w') as archive:
            archive.writestr('platform-tools/adb', '#!/bin/sh\necho adb\n'); archive.writestr('platform-tools/lib64/x.so', 'x')
        digest = hashlib.sha1(source.read_bytes()).hexdigest()
        with patch.object(self.x.shutil, 'which', return_value='/usr/bin/adb'):
            self.assertEqual(self.x.adb_program(), '/usr/bin/adb')
        with patch.object(self.x.shutil, 'which', return_value=None), patch.object(self.x.os, 'uname', return_value=Mock(machine='x86_64')), \
                patch.object(self.x, 'ADB_URL', source.as_uri()):
            with self.assertRaisesRegex(RuntimeError, 'diferente do original'):
                self.x.adb_program()
            self.assertFalse(self.x.ADB_FILES.exists())
            with patch.object(self.x, 'ADB_SHA1', digest):
                program = self.x.adb_program()
            self.assertEqual(self.x.adb(program), (0, 'adb\n'))
            self.assertEqual(self.x.adb_program(), program)  # the second time it does not download
        self.assertEqual([path.name for path in self.x.FILES.iterdir()], [self.x.ADB_FILES.name])

    def test_the_program_of_the_repository_is_the_one_the_central_offers(self):
        manifest = (ROOT / 'remoto/android/AndroidManifest.xml').read_text()
        self.assertEqual(int(re.search(r'versionCode="(\d+)"', manifest)[1]), self.x.APP_VERSION)
        self.assertIn('android:label="Callas OS"', manifest)
        self.assertTrue(self.x.APP_URL.endswith('/programas-callas-os/remoto/callas-os.apk'))
        package = (ROOT / 'remoto/callas-os.apk').read_bytes()
        self.assertEqual(package[:2], b'PK')
        # What the installed one reads to offer the new one; the wrong sum would refuse every update.
        card = json.loads((ROOT / 'remoto/versao.json').read_text())
        self.assertEqual((card['versao'], card['nome']), (self.x.APP_VERSION, re.search(r'versionName="([^"]+)"', manifest)[1]))
        self.assertEqual((card['sha256'], card['tamanho']), (hashlib.sha256(package).hexdigest(), len(package)))
        small = (ROOT / 'remoto/callas-os-64.apk').read_bytes()
        self.assertEqual(card['arm64'], {'sha256': hashlib.sha256(small).hexdigest(), 'tamanho': len(small)})
        for name, folders in (('callas-os.apk', {'arm64-v8a', 'armeabi-v7a'}), ('callas-os-64.apk', {'arm64-v8a'})):
            with zipfile.ZipFile(ROOT / 'remoto' / name) as archive:
                self.assertEqual({path.split('/')[1] for path in archive.namelist() if path.startswith('lib/')}, folders)
        self.assertTrue(card['novidades'])
        # The key that signs it is private.
        self.assertFalse([path for path in ROOT.joinpath('remoto').rglob('*') if path.suffix in ('.jks', '.keystore', '.p12')])


class WheelTests(unittest.TestCase):
    def test_the_virtual_wheel_counts_as_the_finger_moves(self):
        x = load('remoto_uinput', HELPER)
        wheel, sent = x.Wheel.__new__(x.Wheel), []
        wheel.rest, wheel.notch, wheel.device = [0.0, 0.0], [0, 0], 7
        with patch.object(x.os, 'write', lambda _device, data: sent.extend(e[2:] for e in struct.iter_unpack('llHHi', data))):
            wheel.scroll(0, 4)
            wheel.scroll(0, 6)  # down, and it completes one notch
            wheel.scroll(1, -.01)
            wheel.scroll(1, 5)
        self.assertEqual(sent, [(2, 11, -48), (0, 0, 0), (2, 11, -72), (2, 8, -1), (0, 0, 0), (2, 12, 59), (0, 0, 0)])

    def test_without_the_virtual_wheel_the_one_of_kwin_turns(self):
        x = load('remoto_sem_uinput', HELPER)
        hands = x.Hands.__new__(x.Hands)
        hands.input = Mock()
        hands.roll(0, 5)
        hands.wheel_device = Mock(scroll=Mock(side_effect=OSError))
        hands.roll(1, 3)
        self.assertEqual([call.args for call in hands.input.scroll.call_args_list], [(0, 5), (1, 3)])
        self.assertIsNone(hands.wheel_device)

    def test_the_pointer_arrives_before_the_wheel_turns(self):
        x, steps = load('remoto_ordem', HELPER), Mock()
        hands = x.Hands.__new__(x.Hands)
        hands.input, hands.wheel_device, hands.windows = steps.input, steps.wheel, Mock(look=Mock(return_value=None))
        hands.screen = 0, 0, 1920, 1080
        hands.input.held = set()
        hands.do({'t': 'mouse', 'x': .5, 'y': .5}); hands.do({'t': 'roda', 'y': 3}); hands.do({'t': 'roda', 'y': 3})
        self.assertEqual([call[0] for call in steps.mock_calls], ['input.move', 'input.settle', 'wheel.scroll', 'wheel.scroll'])


class ScrollTests(unittest.TestCase):
    """The wheel goes to the window in use, wherever the pointer was left."""
    SCREEN = 0, 0, 1920, 1080

    def setUp(self):
        self.x = load('remoto_roda', HELPER)

    def window(self, *area, active=False, **more):
        return {'lugar': list(area), 'ativa': active, 'comum': True, 'menu': False, 'cheia': False, **more}

    def place(self, pointer, *windows, click=None, screen=SCREEN, finger=False):
        return self.x.scroll_place(pointer, windows, screen, click, finger)

    def test_the_bar_of_a_browser_goes_straight_down_to_the_page(self):
        browser = self.window(0, 0, 1920, 1040, active=True)
        self.assertEqual(self.place((300, 60), browser), (300, 590))
        self.assertIsNone(self.place((300, 500), browser))
        self.assertIsNone(self.place((300, 60), {**browser, 'cheia': True}))

    def test_out_of_the_window_the_last_click_chooses(self):
        back, front = self.window(0, 0, 1920, 1080), self.window(1000, 100, 800, 800, active=True)
        self.assertEqual(self.place((50, 50), back, front, click=(1100, 700)), (1100, 700))
        for click in (None, (50, 50), (1100, 120)):  # none, in another window, or on the bar
            self.assertEqual(self.place((50, 50), back, front, click=click), (1400, 570))
        cover = self.window(1300, 400, 200, 300)
        x, y = self.place((50, 50), back, front, cover)
        self.assertFalse(1300 <= x < 1500 and 400 <= y < 700)

    def test_the_finger_chooses_the_window_without_a_click_before(self):
        browser, discord = self.window(0, 0, 960, 1040, active=True), self.window(960, 0, 960, 1040)
        panel = self.window(0, 1040, 1920, 40, comum=False)
        self.assertIsNone(self.place((1000, 500), browser, discord, finger=True))  # over its list of channels
        self.assertEqual(self.place((1000, 60), browser, discord, finger=True), (1000, 590))  # from its top, straight down
        self.assertEqual(self.place((1000, 1060), browser, discord, panel, finger=True), (480, 590))
        self.assertEqual(self.place((1000, 500), browser, discord), (480, 590))  # with the mouse, the one in use

    def test_the_finger_counts_until_the_mouse_moves_or_a_window_comes(self):
        hands = self.x.Hands.__new__(self.x.Hands)
        hands.input, hands.screen = Mock(held=set()), self.SCREEN
        browser, discord = self.window(0, 0, 960, 1040, active=True), self.window(960, 0, 960, 1040)
        hands.windows = Mock(look=lambda: ((1000, 500), [browser, discord]), pull=lambda *_: True)
        finger = {'t': 'mouse', 'x': .52, 'y': .46, 'dedo': True}
        for after, moves in ((None, 1), ({'t': 'mouse', 'x': .52, 'y': .46}, 3), ({'t': 'puxar', 'id': '{a}'}, 2)):
            hands.input.move.reset_mock(); hands.do(finger)
            if after:
                with patch('builtins.print'): hands.do(after)
            hands.wheel = 0; hands.do({'t': 'roda', 'y': 3})
            self.assertEqual(hands.input.move.call_count, moves)

    def test_a_menu_and_the_other_screen_are_left_alone(self):
        front = self.window(100, 100, 800, 800, active=True)
        self.assertIsNone(self.place((50, 50), front, self.window(0, 0, 200, 300, menu=True)))
        self.assertIsNone(self.place((2000, 50), front, screen=(1920, 0, 1920, 1080)))
        self.assertIsNone(self.place((50, 50), self.window(0, 0, 1920, 1080)))

    def test_it_asks_once_for_each_scroll_and_never_while_dragging(self):
        hands = self.x.Hands.__new__(self.x.Hands)
        hands.input, hands.screen, asked = Mock(held=set()), self.SCREEN, []
        hands.windows = Mock(look=lambda: asked.append(1) or ((5, 5), [self.window(0, 0, 1920, 1080, active=True)]))
        for _ in range(5): hands.do({'t': 'roda', 'x': 0, 'y': 3})
        self.assertEqual((len(asked), hands.input.move.call_count, hands.input.scroll.call_count), (1, 1, 5))
        hands.do({'t': 'mouse', 'x': .5, 'y': 0}); hands.do({'t': 'roda', 'y': 3}); self.assertEqual(len(asked), 2)
        hands.input.held = {(2, 272)}; hands.wheel = 0
        hands.do({'t': 'roda', 'y': 3}); self.assertEqual(len(asked), 2)

    def test_without_an_answer_it_scrolls_as_before(self):
        hands = self.x.Hands.__new__(self.x.Hands)
        hands.input, hands.screen, hands.windows = Mock(held=set()), self.SCREEN, Mock(look=Mock(return_value=None))
        for _ in range(5): hands.wheel = 0; hands.do({'t': 'roda', 'y': 3})
        self.assertEqual((hands.windows.look.call_count, hands.input.scroll.call_count), (3, 5)); hands.input.move.assert_not_called()


class WindowTests(unittest.TestCase):
    """The phone sees the open windows and brings one of them to the monitor that it is showing."""
    def setUp(self):
        self.x = load('remoto_janelas', HELPER)

    def hands(self, windows):
        hands = self.x.Hands.__new__(self.x.Hands)
        hands.input, hands.windows = Mock(held=set()), windows
        return hands

    def answer(self, hands, order):
        with patch('builtins.print') as out:
            hands.do(order)
        return json.loads(out.call_args.args[0])

    def test_the_window_comes_to_the_monitor_on_the_phone(self):
        windows = Mock(pull=Mock(return_value=True), open=Mock(return_value=[{'id': '{a}'}]))
        hands = self.hands(windows)
        hands.do({'t': 'tela', 'nome': 'DP-2', 'lugar': [0, 0, 10, 10]})
        hands.click = 5, 5
        self.assertEqual(self.answer(hands, {'t': 'janelas'}), {'t': 'janelas', 'janelas': [{'id': '{a}'}]})
        self.assertEqual(self.answer(hands, {'t': 'puxar', 'id': '{a}'}), {'t': 'puxada', 'certa': True})
        windows.pull.assert_called_once_with('{a}', 'DP-2', (0, 0, 10, 10))
        self.assertIsNone(hands.click)  # the wheel goes to the new one

    def test_a_window_still_on_its_way_did_not_fail(self):
        # A maximized one tells its new monitor only later: in KWin 6 the phone said that it had been closed.
        self.assertIn('{veio: !!w}', self.x.Windows.PULL)

    def test_without_kwin_the_phone_still_gets_an_answer(self):
        hands = self.hands(Mock(open=Mock(side_effect=OSError)))
        self.assertEqual(self.answer(hands, {'t': 'janelas'}), {'t': 'janelas', 'janelas': None})
        self.assertIsNone(hands.windows)  # the next time it opens the bus again

    def test_what_the_phone_sends_is_only_text_in_the_script(self):
        windows = self.x.Windows.__new__(self.x.Windows)
        windows.name, windows.run = ':1.5', Mock(return_value={'veio': False})
        self.assertFalse(windows.pull('"}; quit(); "', 'DP-1', (0, 0, 9, 9)))
        self.assertIn(json.dumps({'id': '"}; quit(); "', 'monitor': 'DP-1', 'lugar': (0, 0, 9, 9)}), windows.run.call_args.args[0])

    def test_the_program_has_the_name_of_the_menu(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'applications').mkdir()
            (Path(folder) / 'applications/org.kde.x.desktop').write_text(
                '[Desktop Entry]\nName=Files\nName[pt_BR]=Arquivos\n[Desktop Action a]\nName[pt]=Outro\n')
            with patch.object(self.x, 'DATA', Path(folder)):
                self.assertEqual(self.x.program_name('org.kde.x', 'x'), 'Arquivos')
                self.assertEqual(self.x.program_name('../../org.kde.x'), 'Arquivos')
                self.assertEqual(self.x.program_name('', 'nada_disto'), 'Nada_disto')
                self.assertEqual(self.x.program_name('', 'steam_app_730', 'Um Jogo'), 'Um Jogo')
                (Path(folder) / 'applications/outro.desktop').write_text('[Desktop Entry]\nName=Editor\nIcon=ed\nStartupWMClass=EdClasse\n')
                self.x.program_entry.cache_clear()
                self.assertEqual(self.x.program_entry('', 'edclasse')['Icon'], 'ed')
                self.assertEqual(self.x.program_name('', ''), 'Programa')


class ArrivalTests(unittest.IsolatedAsyncioTestCase):
    """The first answer to a phone that has just opened: what it waits for before showing the button."""
    def setUp(self):
        self.x = load('remoto_chegada', HELPER)
        self.said, self.answers = [], []
        place = SimpleNamespace(relay_url=lambda: 'https://rele.exemplo./', direct_addresses=lambda: ['192.0.2.7:5000'])
        self.service = SimpleNamespace(screens=[], changed=lambda: None, endpoint=SimpleNamespace(addr=lambda: place))
        self.x.session = lambda: {'WAYLAND_DISPLAY': 'wayland-0'}
        self.x.network = dict
        self.x.screens = lambda environment: self.answers.pop(0)

    def visit(self):
        visit = self.x.Visit(self.service, SimpleNamespace(remote_id=lambda: 'a'))

        async def tell(**message):
            self.said.append(([screen['nome'] for screen in message['telas']], len(self.answers)))
            self.last = message
        visit.tell = tell
        return visit

    async def test_the_second_time_does_not_wait_for_kde(self):
        one, two = ({'nome': name, 'rotulo': name, 'largura': 1, 'altura': 1} for name in ('DP-1', 'DP-2'))
        self.answers = [[one]]
        await self.visit().introduce()
        self.assertEqual(self.said, [(['DP-1'], 0)])
        self.assertEqual((self.last['rele'], self.last['enderecos']), ('https://rele.exemplo./', ['192.0.2.7:5000']))
        self.said, self.answers = [], [[one]]
        await self.visit().introduce()
        self.assertEqual(self.said, [(['DP-1'], 1)])  # said before the question to KDE, and only once
        self.said, self.answers = [], [[one, two]]
        await self.visit().introduce()
        self.assertEqual(self.said, [(['DP-1'], 1), (['DP-1', 'DP-2'], 0)])

    async def test_no_answer_from_kde_keeps_the_monitors(self):
        self.service.screens, self.answers = [{'nome': 'DP-1', 'rotulo': '', 'largura': 1, 'altura': 1}], [[]]
        visit = self.visit()
        await visit.introduce()
        self.assertEqual([screen['nome'] for screen in visit.screens], ['DP-1'])

    async def test_login_screen_shows_no_monitors(self):
        self.service.screens = [{'nome': 'DP-1', 'rotulo': '', 'largura': 1, 'altura': 1}]
        self.x.session = dict
        await self.visit().introduce()
        self.assertEqual((self.said, self.last['sessao']), ([([], 0)], False))


class FigureTests(unittest.IsolatedAsyncioTestCase):
    """The list goes first; the icons and the small pictures come after it, and only for who asked."""
    WINDOWS = [{'id': '{a}', 'arquivo': 'x', 'classe': 'x', 'minimizada': False}, {'id': '{b}', 'arquivo': 'x', 'classe': 'x', 'minimizada': True}]

    async def visit(self, wants):
        self.x, told, orders = load('remoto_figuras', HELPER), [], []
        visit = self.x.Visit(Mock(), Mock())
        visit.wants = wants

        async def tell(**message): told.append(message['t'])
        visit.tell = tell

        async def process(*_command, **_options):
            out = self.x.asyncio.StreamReader()
            out.feed_data(b'{"t": "icone", "arquivo": "x", "classe": "x", "dados": ""}\n{"t": "miniatura", "id": "{a}", "dados": ""}\n'); out.feed_eof()
            return Mock(stdin=Mock(write=lambda data: orders.append(json.loads(data))), stdout=out, returncode=0)
        with patch.object(self.x, 'screen_command', return_value=(['x'], {})), patch.dict(os.environ, CALLAS_REMOTO_FOTOS='1'), \
                patch.object(self.x.asyncio, 'create_subprocess_exec', process):
            for _ in range(2):
                answers = self.x.asyncio.StreamReader()
                answers.feed_data(json.dumps({'t': 'janelas', 'janelas': self.WINDOWS}).encode() + b'\n'); answers.feed_eof()
                await visit.relay(answers)
                if visit.figures: await visit.figures
        return told, orders

    async def test_the_figures_come_after_the_list(self):
        told, orders = await self.visit(True)
        self.assertEqual(told[:3], ['janelas', 'icone', 'miniatura'])
        self.assertEqual(orders[0], {'icones': [{'arquivo': 'x', 'classe': 'x'}], 'janelas': ['{a}']})
        self.assertEqual(orders[1]['icones'], [])  # the phone already has it

    async def test_an_older_program_receives_only_the_list(self):
        self.assertEqual(await self.visit(False), (['janelas', 'janelas'], []))


class AdministratorTests(unittest.TestCase):
    def setUp(self):
        self.x = load('remoto_extras', ROOT / 'central/callas-extras.py')

    def test_sudo_accepts_only_what_the_phone_uses(self):
        rules = (ROOT / 'atualizador/callas-security.sh').read_text()
        line = next(line for line in rules.splitlines() if '--root-remoto' in line)
        rule = re.compile(line.strip().removesuffix(', \\').partition(' ')[2])
        start = '-I /usr/local/lib/callas-update/callas-extras.py --root-remoto '
        for good in ('senha', 'desligar', 'reiniciar', 'suspender', 'roda', 'sem-roda', 'acordar enp5s0', 'padrao enp5s0', 'ouvir enp5s0'):
            self.assertTrue(rule.search(start + good), good)
        for bad in ('entrar', 'senha x', 'roda x', 'acordar', 'ouvir', 'ouvir a b', 'acordar a b', 'acordar ../x', 'desligar; id', 'acordar ' + 'a' * 16):
            self.assertFalse(rule.search(start + bad), bad)

    def test_the_rule_of_the_wheel_comes_and_goes(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(self.x, 'WHEEL_RULE', Path(folder) / 'x.rules') as rule, \
                patch.object(self.x, 'query') as query, patch.object(self.x.os, 'geteuid', return_value=0):
            self.x.main(['--root-remoto', 'roda'])
            self.assertIn('TAG+="uaccess"', rule.read_text())
            self.assertIn((['modprobe', 'uinput'],), [call.args for call in query.call_args_list])
            self.x.main(['--root-remoto', 'sem-roda'])
            self.assertFalse(rule.exists())

    def test_a_strange_card_is_refused_before_anything(self):
        with patch.object(self.x, 'query') as query:
            for card in ('../../etc', 'nao-existe', '', 'a b'):
                with self.subTest(card), self.assertRaises(ValueError):
                    self.x.wake_on_lan(card, True)
                with self.assertRaises(ValueError):
                    self.x.hear_wake_signal(card)
        query.assert_not_called()

    def test_the_signal_of_turning_on_is_known_by_its_shape(self):
        address = bytes.fromhex('02aabbccddee')
        signal = b'\xff' * 6 + address * 16
        head = b'\xff' * 6 + bytes(6)
        udp = head + b'\x08\x00' + bytes(12) + bytes([192, 168, 1, 20]) + bytes(4) + bytes(8)
        self.assertEqual(self.x.wake_signal(udp + signal), ('02:AA:BB:CC:DD:EE', '192.168.1.20'))
        self.assertEqual(self.x.wake_signal(head + b'\x08\x42' + signal), ('02:AA:BB:CC:DD:EE', ''))
        for other in (udp, udp + signal[:-1], head + b'\x08\x06' + bytes(46), b'', udp + b'\xff' * 102):
            self.assertIsNone(self.x.wake_signal(other))

    def test_nothing_opens_the_session_without_the_password(self):
        with patch.object(self.x.os, 'geteuid', return_value=0), self.assertRaisesRegex(ValueError, 'inválida'):
            self.x.main(['--root-remoto', 'entrar'])
        for path in (ROOT / 'central/callas-extras.py', HELPER):
            self.assertNotIn('[Autologin]', path.read_text())


    def sddm(self, *answers, real=True):
        """A login screen that keeps what it receives and answers like SDDM; returns the outcome and what arrived."""
        with tempfile.TemporaryDirectory() as folder:
            path, got = Path(folder) / 'sddm-:0-abcdef', []
            server = socket.socket(socket.AF_UNIX); self.addCleanup(server.close)
            server.bind(str(path)); server.listen(1)

            def serve():
                door = server.accept()[0]
                with door:
                    got.append(door.recv(4096))
                    if got[0]: door.sendall(b''.join(answers))
            worker = threading.Thread(target=serve, daemon=True); worker.start()
            pid = str(os.getpid()) if real else '1'
            peer = struct.pack('3i', os.getpid(), 0, 0)
            with patch.object(self.x, 'query', return_value=pid + '\n'), patch.object(Path, 'glob', lambda place, pattern: [
                    path] if pattern == 'sddm-*' else [Path('/usr/share/wayland-sessions/plasma.desktop')]), \
                    patch('socket.socket.getsockopt', lambda *_: peer, create=True):
                try:
                    self.x.login('ana', 'Senha-çá1')
                    outcome = ''
                except Exception as error:
                    outcome = str(error)
            worker.join(3)
            return outcome, got[0]

    @staticmethod
    def said(text):
        data = text.encode('utf-16-be')
        return struct.pack('>II', 4, len(data)) + data

    def test_sddm_checks_the_password(self):
        right, wrong = struct.pack('>I', 2), struct.pack('>I', 3)
        outcome, sent = self.sddm(right)
        self.assertEqual(outcome, '')
        self.assertEqual(sent[:4], struct.pack('>I', 1))
        for piece in ('ana', 'Senha-çá1', '/usr/share/wayland-sessions/plasma.desktop'):
            self.assertIn(piece.encode('utf-16-be'), sent)
        self.assertEqual(self.sddm(wrong)[0], 'Senha errada.')
        self.assertIn('bloqueou', self.sddm(self.said('The account is locked due to 3 failed logins.'), wrong)[0])
        self.assertIn('não respondeu', self.sddm()[0])

    def test_only_the_real_login_screen_receives_the_password(self):
        outcome, sent = self.sddm(struct.pack('>I', 2), real=False)
        self.assertIn('ainda não abriu', outcome); self.assertEqual(sent, b'')
        with patch.object(self.x, 'login_screen') as screen:
            for bad in ('', 'x' * 513, 'a\nb'):
                with self.assertRaises(self.x.WrongPassword):
                    self.x.login('ana', bad)
        screen.assert_not_called()


gui = load('remoto_gui', ROOT / 'atualizador/callas-update-gui.py')
APP = gui.QApplication.instance() or gui.QApplication([])


class StillPageTests(unittest.TestCase):
    """With the real processes: saving answers beside the button, and the page does not move under the finger."""
    def test_saving_does_not_move_the_page(self):
        with tempfile.TemporaryDirectory() as folder:
            helper = Path(folder) / 'ajuda.py'
            state = {**PageTests.STATE, 'ativo': True, 'funcionando': True, 'rede': True}
            helper.write_text(f"import json, sys, time\ntime.sleep(.1)\nif sys.argv[1] == '--aplicativo': print(json.dumps({{'endereco': 'x', 'desenho': [[1]]}}))\n"
                              f"if sys.argv[1] == '--estado': print({json.dumps(json.dumps(state))})\nif sys.argv[-1] == 'ruim': sys.exit('Endereço errado.')\n")

            def until(ready):
                end = time.monotonic() + 8
                while not ready() and time.monotonic() < end: APP.processEvents(); time.sleep(.005); places.append(bar.value())
                self.assertTrue(ready())
            places = []
            with patch.object(gui, 'REMOTE_HELPER', helper), patch.object(gui, 'PORTABLE', False):
                page = gui.RemotePage(); self.addCleanup(page.deleteLater); page.resize(1000, 500); page.show(); page.activateWindow()
                bar = page.scroll.verticalScrollBar()
                until(lambda: page.download.count() and page.worker is None)
                for _ in range(5): APP.processEvents()
                bar.setValue(bar.maximum()); start = bar.value(); self.assertGreater(start, 0)
                for typed, said in (('https://x.com/a', 'Salvo.'), ('ruim', 'Endereço errado.')):
                    places.clear(); page.alexa.setText(typed); page.save.setFocus(); page.save.click()
                    self.assertEqual(page.save_status.text(), 'Salvando…')
                    until(lambda: page.worker is None); until(lambda: said in page.save_status.text())
                    self.assertEqual({*places}, {start}); self.assertEqual(page.top.text(), '')
                    self.assertLess(abs(page.save_status.mapToGlobal(gui.QPointF()).y() - page.save.mapToGlobal(gui.QPointF()).y()), 80)


class PageTests(unittest.TestCase):
    STATE = {'ativo': False, 'funcionando': False, 'rede': False, 'celulares': [], 'pareando': False, 'computador': 'pc',
             'placa': 'enp5s0', 'mac': '02:AA:BB:CC:DD:EE', 'cabo': True, 'liga': False, 'alexa': '', 'baixar': 'https://x'}

    def setUp(self):
        self.state, self.asked = dict(self.STATE), []
        drawing = json.dumps({'codigo': 'callasos://parear?id=1', 'endereco': 'https://x', 'desenho': ['101'] * 3, 'segundos': 600})

        def run(page, command, callback, **_options):
            self.asked.append(command[1:])
            match command[1]:
                case '--estado': callback(json.dumps(self.state))
                case '--aplicativo' | '--parear': callback(drawing)
                case '--instalar-pelo-cabo': callback('{"celular": "Galaxy A32"}')
                case '--ativar': self.state.update(ativo=True, funcionando=True, rede=True); callback('Ativado.')
                case '--acordar': self.state['liga'] = command[3] == 'sim'; callback('')
                case '--ouvir-sinal': page.worker = object(); self.answer = callback
                case '--desativar': self.state['ativo'] = False; callback('Desativado.')
                case _: callback('')
        for name, value in (('REMOTE_HELPER', HELPER), ('PORTABLE', False)):
            changed = patch.object(gui, name, value); changed.start(); self.addCleanup(changed.stop)
        changed = patch.object(gui.RemotePage, 'run', run); changed.start(); self.addCleanup(changed.stop)
        self.page = gui.RemotePage(); self.addCleanup(self.page.deleteLater)
        self.wait()

    def wait(self):
        end = time.monotonic() + .1
        while time.monotonic() < end: APP.processEvents()

    def test_nothing_is_open_until_the_person_turns_it_on(self):
        self.assertFalse(self.page.power.isChecked()); self.assertTrue(self.page.active.isHidden())
        self.assertEqual(self.asked, [('--estado',)])
        self.page.power.click(); self.wait()
        self.assertFalse(self.page.active.isHidden())
        # On Callas OS the network card is prepared together, without asking for anything.
        self.assertIn(('--acordar', 'enp5s0', 'sim'), self.asked)
        self.assertTrue(self.page.wake.isChecked()); self.assertEqual(self.page.mac.text(), '02:AA:BB:CC:DD:EE')
        self.assertEqual(self.page.download.count(), 3)
        self.page.power.click(); self.wait()
        self.assertTrue(self.page.active.isHidden())

    def test_the_alexa_is_tried_with_the_computer_on(self):
        self.page.power.click(); self.wait()
        self.assertIn('Tudo pronto', self.page.wake_status.text())
        for heard, said in (({'chegou': True, 'de': '192.168.1.20'}, 'O sinal chegou do aparelho 192.168.1.20'),
                            ({'chegou': False, 'outro': '02:00:00:00:00:01', 'de': ''}, 'para outro computador (02:00:00:00:00:01)'),
                            ({'chegou': False}, 'Nenhum sinal')):
            self.page.test.click()
            self.assertEqual(self.asked[-1], ('--ouvir-sinal', 'enp5s0')); self.assertIn('Alexa, ligar PC', self.page.test_status.text())
            self.page.worker = None
            self.answer('$ sudo\n' + json.dumps(heard) + '\n')
            self.assertIn(said, self.page.test_status.text())

    def test_each_site_opens_from_its_own_button(self):
        self.page.power.click(); self.wait()
        with patch.object(gui.QDesktopServices, 'openUrl', return_value=True) as opened:
            for button in (self.page.relay, self.page.skill, self.page.trigger, self.page.playground): button.click()
        self.assertEqual([call.args[0].host() for call in opened.call_args_list],
                         ['getremoterelay.com', 'www.amazon.com.br', 'app.voicemonkey.io', 'app.voicemonkey.io'])
        self.assertEqual(gui.QApplication.clipboard().text(), '02:AA:BB:CC:DD:EE')
        with patch.object(gui.QDesktopServices, 'openUrl', return_value=False): self.page.relay.click()
        self.assertTrue([label for label in self.page.findChildren(gui.Feedback) if 'O endereço é https://getremoterelay.com' in label.text()])

    def test_the_code_leaves_the_screen_when_the_phone_arrives(self):
        self.page.power.click(); self.page.pair_button.click(); self.wait()
        self.assertTrue(self.page.pair_button.isHidden()); self.assertTrue(self.page.clock.isActive())
        self.page.show_state({**self.state, 'celulares': [{'id': 'a', 'nome': 'Galaxy A32', 'desde': 1, 'conectado': True}]})
        self.assertIsNone(self.page.code); self.assertFalse(self.page.pair_button.isHidden())
        self.assertFalse(self.page.clock.isActive())
        texts = [label.text() for label in self.page.findChildren(gui.QLabel)]
        self.assertIn('Galaxy A32', texts); self.assertIn('Conectado agora', texts)

    def test_the_cable_answers_beside_its_button(self):
        self.page.power.click(); self.wait()
        self.page.cable_button.click()
        self.assertIn(('--instalar-pelo-cabo',), self.asked)
        self.assertIn('Galaxy A32', self.page.cable_status.text()); self.assertFalse(self.page.cable_status.isHidden())
        self.assertEqual(self.page.top.text(), '')

    def test_the_wheel_over_the_heading_moves_the_open_page(self):
        from PySide6.QtCore import QPoint, QPointF
        from PySide6.QtGui import QWheelEvent
        with patch.object(gui.NativeAppsDialog, 'refresh'):
            window = gui.Window(); self.addCleanup(window.deleteLater)
            window.resize(1000, 700); window.show(); window.open_area(gui.DESK_AREA); window.show_panel(gui.RemotePage); self.wait()
            page = window.panels['RemotePage']; page.power.click(); self.wait()
            bar = page.scroll.verticalScrollBar(); self.assertGreater(bar.maximum(), 0)
            for _ in range(200):  # more than the page has: the end is only the end
                APP.sendEvent(window, QWheelEvent(QPointF(20, 20), QPointF(20, 20), QPoint(), QPoint(0, -120),
                                                  gui.Qt.NoButton, gui.Qt.NoModifier, gui.Qt.NoScrollPhase, False))
            self.assertEqual(bar.value(), bar.maximum())

    def test_it_is_a_side_of_monitores_e_janelas(self):
        with patch.object(gui.NativeAppsDialog, 'refresh'):
            window = gui.Window(); self.addCleanup(window.deleteLater)
            window.show(); window.open_area(gui.DESK_AREA)
            self.assertEqual([tile.text() for tile in window.buttons if tile.area == gui.DESK_AREA], ['Monitores', 'Janelas', 'Celular'])
            window.show_panel(gui.RemotePage); self.wait()
            self.assertTrue(window.panels['RemotePage'].isVisible())
            self.assertEqual(window.current_place(), {'area': gui.DESK_AREA, 'panel': 'RemotePage'})
            window.close()


if __name__ == '__main__':
    unittest.main()
