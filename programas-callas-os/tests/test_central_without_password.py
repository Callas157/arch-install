"""On Callas OS, a version that changes only the Central and a theme need no password."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
STATE = tempfile.TemporaryDirectory()
os.environ['XDG_STATE_HOME'] = STATE.name


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gui = load('without_password_gui', ROOT / 'atualizador/callas-update-gui.py')
APP = gui.QApplication.instance() or gui.QApplication([])
PREFIX = 'programas-callas-os/'
GUI, EXTRAS = gui.CENTRAL_FILES[0], PREFIX + 'central/callas-extras.py'


class CopyTests(unittest.TestCase):
    """A published repository, an installed system and a profile, all inside a temporary folder."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='central sem senha ')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.repository = self.root / 'repo'
        self.repository.mkdir()
        self.git('init', '-q', '-b', 'main')
        for name in ('allowFilter', 'allowAnySHA1InWant'):
            self.git('config', 'uploadpack.' + name, 'true')
        first = {name: "print('3.88.0')\n" for name in gui.CENTRAL_FILES}
        self.system = self.root / 'sistema'
        self.system.mkdir()
        for name in (*gui.CENTRAL_FILES, EXTRAS):
            (self.system / Path(name).name).write_text("print('3.88.0')\n")
        self.release = self.root / 'release.json'
        self.installed(self.publish('3.88.0', {**first, EXTRAS: "print('3.88.0')\n"}), '3.88.0')
        for target, name, value in (
                (gui, 'OS_RELEASE', self.release), (gui, 'SYSTEM_PROGRAM', self.system / 'callas-update-gui.py'),
                (gui, 'RELEASE_HELPER', ROOT / 'atualizador/callas-release.py'),
                (gui, 'RELEASE_KEYRING', self.root / 'chave.gpg'),
                (gui, 'CENTRAL_REPOSITORY', self.repository.as_uri()), (gui.os, 'geteuid', lambda: 1000)):
            replaced = patch.object(target, name, value)
            replaced.start()
            self.addCleanup(replaced.stop)
        # Git only reads missing files from a folder when the environment allows it.
        fake = self.root / 'bin/git'
        fake.parent.mkdir()
        fake.write_text(f'#!/bin/sh\nGIT_ALLOW_PROTOCOL=file exec "{shutil.which("git")}" "$@"\n')
        fake.chmod(0o755)
        profile = patch.dict(os.environ, XDG_DATA_HOME=str(self.root / 'perfil'),
                             PATH=f"{fake.parent}:{os.environ['PATH']}")
        profile.start()
        self.addCleanup(profile.stop)

    def git(self, *arguments):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-C', self.repository, *arguments],
                              check=True, capture_output=True, text=True).stdout.strip()

    def publish(self, version, files):
        for name, text in {**files, gui.CENTRAL_VERSION: version + '\r\n'}.items():
            path = self.repository / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git('add', '-A')
        self.git('commit', '-qm', version)
        return self.git('rev-parse', 'HEAD')

    def installed(self, commit, version, status='complete'):
        self.release.write_text(json.dumps({'version': version, 'target': version, 'release': commit, 'status': status}))

    def test_version_that_changes_only_the_central_enters_the_profile(self):
        self.publish('3.89.0', {GUI: "print('3.89.0')\n", PREFIX + 'tests/x.py': '', 'assets/readme/a.png': 'x'})
        self.assertEqual(gui.update_central(), 0)
        copy = gui.central_copy()
        self.assertEqual((copy / 'callas-update-gui.py').read_text(), "print('3.89.0')\n")
        self.assertEqual((copy / 'callas-extras.py').resolve(), (self.system / 'callas-extras.py').resolve())
        self.assertEqual((self.system / 'callas-update-gui.py').read_text(), "print('3.88.0')\n")
        self.assertEqual(gui.installed_version(), '3.89.0')
        self.assertIn('3.89.0', gui.version_label())
        self.assertEqual(gui.version_after('Central Callas OS 3.89.0 instalada para Callas OS.\n'), '3.89.0')
        # Both files agree on which one opens, in both directions.
        for own in (self.system, copy):
            with patch.object(gui, '__file__', str(own / 'callas-update-gui.py')):
                self.assertEqual(gui.installed_program(), (copy / 'callas-update-gui.py').resolve())
                with patch.object(gui.os, 'geteuid', return_value=0):
                    self.assertEqual(gui.installed_program(), (own / 'callas-update-gui.py').resolve())
        # Another one over it, then a complete update takes the place of the copy.
        commit = self.publish('3.90.0', {GUI: "print('3.90.0')\n"})
        self.assertEqual(gui.update_central(), 0)
        self.assertEqual(gui.installed_version(), '3.90.0')
        self.assertEqual([path.name for path in copy.parent.iterdir()], ['central'])
        self.installed(commit, '3.90.0')
        with patch.object(gui, '__file__', str(copy / 'callas-update-gui.py')):
            self.assertEqual(gui.installed_program(), self.system / 'callas-update-gui.py')

    def test_anything_of_the_system_goes_to_the_complete_update(self):
        for name in (EXTRAS, PREFIX + 'atualizador/callas-security.sh', 'assets/grub/theme.txt'):
            with self.subTest(name):
                base = self.git('rev-parse', 'HEAD')
                self.installed(base, '3.88.0')
                self.publish('3.89.0', {name: 'print(1)\n', GUI: "print('3.89.0')\n"})
                # Still pending when a later version changes only the Central.
                self.publish('3.89.1', {GUI: "print('3.89.1')\n"})
                self.assertEqual(gui.update_central(), gui.NEEDS_SYSTEM)
                self.assertFalse(gui.central_copy().exists())
                self.publish('3.88.0', {name: 'print(2)\n'})

    def test_unfinished_or_signed_system_goes_to_the_complete_update(self):
        base = self.git('rev-parse', 'HEAD')
        self.publish('3.89.0', {GUI: "print('3.89.0')\n"})
        self.installed(base, '3.88.0', 'incomplete')
        self.assertEqual(gui.update_central(), gui.NEEDS_SYSTEM)
        self.installed(base, '3.88.0')
        gui.RELEASE_KEYRING.write_text('chave')
        self.assertEqual(gui.update_central(), gui.NEEDS_SYSTEM)

    def test_broken_file_keeps_the_current_central(self):
        self.publish('3.89.0', {GUI: 'def (\n'})
        with self.assertRaises(SyntaxError):
            gui.update_central()
        self.assertEqual(gui.installed_version(), '3.88.0')

    def test_icon_follows_the_same_choice(self):
        tray = load('without_password_tray', ROOT / 'central/callas-bandeja.py')
        copy = gui.central_copy()
        with patch.multiple(tray, SYSTEM=self.system, COPY=copy, RELEASE=self.release, HERE=self.system), \
                patch.object(tray, '__file__', str(self.system / 'callas-bandeja.py')):
            self.assertEqual((tray.program_folder(), tray.installed()), (self.system, ('3.88.0', False)))
            commit = self.publish('3.89.0', {GUI: "print('3.89.0')\n"})
            gui.update_central()
            self.assertEqual((tray.program_folder(), tray.installed()), (copy.resolve(), ('3.89.0', False)))
            self.installed(commit, '3.89.0')
            self.assertEqual(tray.program_folder(), self.system)


class WindowTests(unittest.TestCase):
    def test_password_only_comes_with_the_part_of_the_system(self):
        self.assertEqual(gui.action_command('central')[-1], '--update-central')
        window = gui.Window()
        self.addCleanup(window.deleteLater)
        for code, expected in ((gui.NEEDS_SYSTEM, ['central', 'callas']), (1, ['central'])):
            started, start = [], window.start

            def follow(action):
                started.append(action)
                if action == 'central':
                    start(action)
            with patch.object(window, 'start', follow), patch.object(window, 'refresh_programs'), \
                    patch.object(gui, 'action_command', return_value=[shutil.which('sh'), '-c', f'exit {code}']), \
                    patch.object(gui, 'package_state', return_value=None), \
                    patch.object(gui.subprocess, 'Popen', wraps=subprocess.Popen) as popen:
                window.start('central')
                self.assertNotIn('/usr/bin/sudo', popen.call_args.args[0])
                window.process.wait(5)
                window.poll()
            self.assertEqual(started, expected)
            self.assertIsNone(window.process)


class ThemeTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('visudo'), 'visudo ausente')
    def test_only_the_fixed_themes_of_the_login_are_free(self):
        security = (ROOT / 'atualizador/callas-security.sh').read_text()
        block = security[security.index('  cat > /etc/sudoers.d/20-callas-security'):]
        block = block[:block.index('  visudo -cf /etc/sudoers.d/20-callas-security')]
        with tempfile.TemporaryDirectory() as folder:
            rules = Path(folder) / 'regras'
            for _ in range(2):
                subprocess.run(['bash', '-c', 'set -Eeuo pipefail\n' + block.replace('/etc/sudoers.d/20-callas-security', str(rules))],
                               check=True)
            subprocess.run([shutil.which('visudo'), '-cf', rules], check=True, capture_output=True)
            free = [command for line in rules.read_text().splitlines() if 'NOPASSWD: ' in line
                    for command in line.split('NOPASSWD: ')[1].split(', ')]
        source = ast.parse((ROOT / 'atualizador/callas-appearance.py').read_text())
        themes = next(ast.literal_eval(node.value) for node in source.body
                      if isinstance(node, ast.Assign) and node.targets[0].id == 'THEMES')
        self.assertCountEqual(free, [f'/usr/local/libexec/callas-appearance sddm {theme}{option}'
                                     for theme in themes for option in ('', ' --activate')])


if __name__ == '__main__':
    unittest.main()
