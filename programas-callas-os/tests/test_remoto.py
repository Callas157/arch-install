"""Callas OS on the phone: the service of the computer, what it may do as administrator, and the page of the Central."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import time
import unittest
from unittest.mock import patch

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

    def test_the_picture_is_not_asked_without_a_video_card(self):
        # KWin 6.8 closes, with the whole session, when it draws without one.
        self.assertIn("glob('renderD*')", HELPER.read_text().partition('async def photographed')[2][:200])

    def test_the_program_of_the_repository_is_the_one_the_central_offers(self):
        manifest = (ROOT / 'remoto/android/AndroidManifest.xml').read_text()
        self.assertEqual(int(re.search(r'versionCode="(\d+)"', manifest)[1]), self.x.APP_VERSION)
        self.assertIn('android:label="Callas OS"', manifest)
        self.assertTrue(self.x.APP_URL.endswith('/programas-callas-os/remoto/callas-os.apk'))
        self.assertEqual((ROOT / 'remoto/callas-os.apk').read_bytes()[:2], b'PK')
        # The key that signs it is private.
        self.assertFalse([path for path in ROOT.joinpath('remoto').rglob('*') if path.suffix in ('.jks', '.keystore', '.p12')])


class AdministratorTests(unittest.TestCase):
    def setUp(self):
        self.x = load('remoto_extras', ROOT / 'central/callas-extras.py')

    def test_sudo_accepts_only_what_the_phone_uses(self):
        rules = (ROOT / 'atualizador/callas-security.sh').read_text()
        line = next(line for line in rules.splitlines() if '--root-remoto' in line)
        rule = re.compile(line.strip().removesuffix(', \\').partition(' ')[2])
        start = '-I /usr/local/lib/callas-update/callas-extras.py --root-remoto '
        for good in ('entrar', 'desligar', 'reiniciar', 'suspender', 'acordar enp5s0', 'padrao enp5s0'):
            self.assertTrue(rule.search(start + good), good)
        for bad in ('entrar root', 'acordar', 'acordar a b', 'acordar ../x', 'desligar; id', 'acordar ' + 'a' * 16):
            self.assertFalse(rule.search(start + bad), bad)

    def test_a_strange_card_is_refused_before_anything(self):
        with patch.object(self.x, 'query') as query:
            for card in ('../../etc', 'nao-existe', '', 'a b'):
                with self.subTest(card), self.assertRaises(ValueError):
                    self.x.wake_on_lan(card, True)
        query.assert_not_called()

    def enter(self, sessions, active='active\n', opens=True):
        """Runs the entry inside a folder; returns what the login screen saw at the restart."""
        with tempfile.TemporaryDirectory() as folder:
            once, link = Path(folder) / 'run.conf', Path(folder) / 'sddm.conf.d/zzz.conf'
            seen, state = [], list(sessions)

            def query(argv, **_options):
                if argv[1] == 'is-active':
                    return active
                if argv[1] == 'restart':
                    seen.append(link.read_text())
                    if opens:
                        state.append(('wayland', 'user', 'ana'))
                if argv[1] == 'list-sessions':
                    return json.dumps([{'session': str(place)} for place in range(len(state))])
                if argv[1] == 'show-session':
                    kind, group, name = state[int(argv[2])]
                    return f'Type={kind}\nClass={group}\nName={name}\n'
                return ''
            with patch.object(self.x, 'query', query), patch.object(self.x, 'SDDM_ONCE', once), patch.object(self.x, 'SDDM_LINK', link), \
                    patch.object(self.x.time, 'sleep'), patch.object(Path, 'glob', lambda *_: [Path('plasma.desktop')]):
                try:
                    self.x.enter_session('ana')
                finally:
                    self.assertFalse(link.is_symlink() or once.exists())
            return seen

    def test_entering_leaves_the_login_screen_as_it_was(self):
        greeter = ('wayland', 'greeter', 'sddm')
        self.assertEqual(self.enter([greeter]), ['[Autologin]\nUser=ana\nSession=plasma\nRelogin=false\n'])
        with self.assertRaisesRegex(RuntimeError, 'a tempo'):
            self.enter([greeter], opens=False)
        with self.assertRaisesRegex(RuntimeError, 'Já existe'):
            self.enter([('wayland', 'user', 'bia')])
        with self.assertRaisesRegex(RuntimeError, 'não aceita'):
            self.enter([greeter], active='inactive\n')


gui = load('remoto_gui', ROOT / 'atualizador/callas-update-gui.py')
APP = gui.QApplication.instance() or gui.QApplication([])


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
                case '--ativar': self.state.update(ativo=True, funcionando=True, rede=True); callback('Ativado.')
                case '--ligar-pela-rede': self.state['liga'] = command[3] == 'sim'; callback('')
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
        self.assertIn(('--ligar-pela-rede', 'enp5s0', 'sim'), self.asked)
        self.assertTrue(self.page.wake.isChecked()); self.assertEqual(self.page.mac.text(), '02:AA:BB:CC:DD:EE')
        self.assertEqual(self.page.download.count(), 2)
        self.page.power.click(); self.wait()
        self.assertTrue(self.page.active.isHidden())

    def test_the_code_leaves_the_screen_when_the_phone_arrives(self):
        self.page.power.click(); self.page.pair_button.click(); self.wait()
        self.assertTrue(self.page.pair_button.isHidden()); self.assertTrue(self.page.clock.isActive())
        self.page.show_state({**self.state, 'celulares': [{'id': 'a', 'nome': 'Galaxy A32', 'desde': 1, 'conectado': True}]})
        self.assertIsNone(self.page.code); self.assertFalse(self.page.pair_button.isHidden())
        self.assertFalse(self.page.clock.isActive())
        texts = [label.text() for label in self.page.findChildren(gui.QLabel)]
        self.assertIn('Galaxy A32', texts); self.assertIn('Conectado agora', texts)

    def test_it_is_a_side_of_monitores_e_janelas(self):
        titles = [button.text() for button in self.page.findChildren(gui.QPushButton) if button.objectName() == 'filter']
        self.assertEqual(titles, ['Monitores', 'Janelas', 'Celular'])


if __name__ == '__main__':
    unittest.main()
