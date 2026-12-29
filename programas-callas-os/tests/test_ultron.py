"""Ultron em Programas: o pacote é o do código, instala, atualiza e sai sem deixar nada para trás."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'ultron'
PACKAGE = SOURCE / 'callas-ultron.tar.gz'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PackageTests(unittest.TestCase):
    def test_package_has_the_current_sources_and_the_licence_of_openultron(self):
        with tarfile.open(PACKAGE) as package:
            inside = {item.name: package.extractfile(item).read() for item in package.getmembers()}
        ours = {str(path.relative_to(SOURCE)): path.read_bytes() for path in (SOURCE / 'app').rglob('*')
                if path.is_file() and '__pycache__' not in path.parts}
        self.assertEqual(ours, {name: data for name, data in inside.items() if not name.startswith('app/openultron/')})
        self.assertIn(b'Apache License', inside['app/openultron/LICENSE'])
        self.assertIn('app/openultron/NOTICE', inside)
        self.assertIn('app/openultron/ultron/server/ultron_brain.py', inside)

    def test_no_key_and_only_pinned_libraries(self):
        for path in (SOURCE / 'app').rglob('*'):
            if path.is_file():
                self.assertNotRegex(path.read_text(encoding='utf-8'), r'nvapi-[A-Za-z0-9_-]{20}')
        text = (SOURCE / 'app/requirements.txt').read_text(encoding='utf-8')
        for block in re.findall(r'^\S.*(?:\n[ \t].*)*', text, re.M):
            self.assertRegex(block, r'^[\w.-]+==\S+')
            self.assertIn('--hash=sha256:', block)


class InstallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        environment = patch.dict(os.environ, {'HOME': str(self.home), 'XDG_DATA_HOME': str(self.home / 'dados'),
                                              'XDG_CONFIG_HOME': str(self.home / 'config'), 'XDG_CACHE_HOME': str(self.home / 'cache')})
        environment.start()
        self.addCleanup(environment.stop)
        self.x = load('callas_extras_ultron', ROOT / 'central/callas-extras.py')
        self.commands = []
        for name, value in (('ULTRON_PACKAGE', PACKAGE), ('refresh_menu', lambda: None), ('run', self.run_command)):
            patcher = patch.object(self.x, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_command(self, argv, **_):
        self.commands.append(list(map(str, argv)))
        if 'venv' in argv and '--clear' in argv:
            python = Path(argv[-1]) / 'bin/python'
            python.parent.mkdir(parents=True, exist_ok=True)
            python.touch()

    def test_install_update_and_remove_never_ask_for_a_password(self):
        self.x.install_ultron()
        self.assertEqual(self.x.ultron_version(), self.x.packaged_ultron())
        self.assertFalse([command for command in self.commands if 'sudo' in command[0]])
        self.assertIn('callas-ultron/ultron"', self.x.ULTRON_ENTRY.read_text())
        self.assertTrue(os.access(self.x.ULTRON / 'ultron', os.X_OK))
        self.assertTrue(self.x.ULTRON_ICON.is_file())

        # Atualizar com as mesmas bibliotecas não baixa tudo de novo, e guarda a voz imitada.
        (self.x.ULTRON / 'imitador').mkdir()
        self.commands.clear()
        with patch.object(self.x, 'query', return_value=''):
            self.x.install_ultron()
        self.assertEqual([command[-1] for command in self.commands], ['--preparar'])
        self.assertTrue((self.x.ULTRON / 'imitador').is_dir())

        key = self.home / 'config/callas-ultron/cloud-keys.env'
        key.parent.mkdir(parents=True)
        key.write_text('')
        with patch.object(self.x, 'query', return_value=''):
            self.x.remove_ultron()
        self.assertFalse(self.x.ULTRON.exists() or self.x.ULTRON_ENTRY.exists() or self.x.ULTRON_ICON.exists())
        self.assertTrue(key.is_file())

    def test_a_failed_download_leaves_no_half_installed_program(self):
        with patch.object(self.x, 'run', side_effect=RuntimeError('sem internet')), self.assertRaises(RuntimeError):
            self.x.install_ultron()
        self.assertEqual(self.x.ultron_version(), '')
        self.assertFalse(self.x.ULTRON_ENTRY.exists())


SOUND = r'''
import json, os, sys
sys.path.insert(0, sys.argv[1])
import types
sys.modules.setdefault('numpy', types.ModuleType('numpy'))
from callas_ultron import som
cards = [{'name': 'placa', 'properties': {'device.description': 'Audio interno'},
          'profiles': {'output:analog-stereo': {'priority': 6500}}, 'ports': {
    'analog-output-lineout': {'description': 'Line Out', 'type': 'Line', 'availability': 'available', 'profiles': ['output:analog-stereo']},
    'analog-output-headphones': {'description': 'Headphones', 'type': 'Headphones', 'availability': 'not available', 'profiles': ['output:analog-stereo']}}},
  {'name': 'g733', 'properties': {'device.description': 'G733 Gaming Headset'}, 'profiles': {'output:usb': {'priority': 1}}, 'ports': {
    'usb-output': {'description': 'Speakers', 'type': 'Speaker', 'availability': 'availability unknown', 'profiles': ['output:usb']}}},
  {'name': 'nvidia', 'properties': {'device.description': 'HDA NVidia'}, 'profiles': {'output:hdmi-stereo': {'priority': 5}}, 'ports': {
    'hdmi-output-0': {'description': 'HDMI / DisplayPort', 'type': 'HDMI', 'availability': 'available', 'profiles': ['output:hdmi-stereo']}}}]
def sink(name, card, port):
    return {'name': name, 'description': name, 'properties': {'device.name': card}, 'ports': [{'name': port}], 'active_port': port}
sinks = [sink('s-placa', 'placa', 'analog-output-lineout'), sink('s-g733', 'g733', 'usb-output'), sink('s-hdmi', 'nvidia', 'hdmi-output-0')]
def pactl(*a, data=False):
    return {'cards': cards, 'sinks': sinks}[a[1]] if data else 's-g733'
som.pactl = pactl
print(json.dumps({q: [i['id'] for i in som.find_output(q)] for q in (
    'home theater', 'aquele home theater', 'saída P2', 'P2', 'fone', 'headset', 'monitor', 'outra', 'geladeira')}))
'''


class SoundTests(unittest.TestCase):
    def test_what_the_person_calls_each_output(self):
        with tempfile.TemporaryDirectory() as home:
            result = subprocess.run([sys.executable, '-c', SOUND, str(SOURCE / 'app')], capture_output=True, text=True, check=True,
                                    env={**os.environ, 'HOME': home, 'XDG_CONFIG_HOME': home, 'PYTHONDONTWRITEBYTECODE': '1'})
        found = json.loads(result.stdout)
        line, headset, screen = 'placa|analog-output-lineout', 'g733|usb-output', 'nvidia|hdmi-output-0'
        for said in ('home theater', 'aquele home theater', 'saída P2', 'P2'):
            self.assertEqual(found[said], [line], said)
        self.assertEqual((found['fone'], found['headset'], found['monitor']), ([headset], [headset], [screen]))
        self.assertEqual(sorted(found['outra']), sorted([line, screen]))
        self.assertEqual(found['geladeira'], [])


if __name__ == '__main__':
    unittest.main()
