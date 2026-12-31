"""On Callas OS, a version that changes only the Central and a theme need no password."""
import ast
import contextlib
import http.server
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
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

    def test_download_tells_how_much_arrived_and_only_accepts_the_files_of_the_commit(self):
        large = "print('3.89.0')\n" + '#' * 40000 + '\n'
        commit = self.publish('3.89.0', {GUI: large})
        served = {}

        class Files(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                data = served.get(self.path.removeprefix(f'/{commit}/'))
                self.send_response(200 if data is not None else 404)
                self.send_header('Content-Length', str(len(data or b''))); self.end_headers()
                if self.command == 'GET': self.wfile.write(data or b'')
            do_HEAD = do_GET
            def log_message(self, *_): pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Files)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        right = {name: (self.repository / name).read_bytes() for name in gui.CENTRAL_FILES}
        blobs = {name: self.git('rev-parse', f'{commit}:{name}') for name in gui.CENTRAL_FILES}
        # The address of GitHub, answered by the local repository.
        github = 'https://github.com/Callas157/arch-install.git'
        (self.root / 'bin/git').write_text(f'#!/bin/sh\nGIT_ALLOW_PROTOCOL=file exec "{shutil.which("git", path="/usr/bin:/bin")}" '
                                           f'-c url.{self.repository.as_uri()}.insteadOf={github} "$@"\n')
        with patch.object(gui, 'CENTRAL_REPOSITORY', github), patch.object(gui, 'CENTRAL_RAW', f'http://127.0.0.1:{server.server_port}/{{}}/{{}}'), \
                patch.dict(os.environ, CALLAS_PROGRESS='1', no_proxy='127.0.0.1'):
            # Missing or different: git, which is verified, gives the same files.
            for files in ({}, {**right, GUI: b'print("outro")\n'}):
                served.clear(); served.update(files)
                with contextlib.redirect_stdout(io.StringIO()): self.assertEqual(gui.download_central(commit, blobs), {})
            told = io.StringIO()
            with contextlib.redirect_stdout(told): self.assertEqual(gui.update_central(), 0)
            self.assertEqual((gui.central_copy() / 'callas-update-gui.py').read_text(), large)
            shutil.rmtree(gui.central_copy())
            served.clear(); served.update(right)
            told = io.StringIO()
            with contextlib.redirect_stdout(told), patch.object(gui, 'download_central', wraps=gui.download_central) as download:
                self.assertEqual(gui.update_central(), 0)
            download.assert_called_once_with(commit, blobs)
        self.assertEqual((gui.central_copy() / 'callas-update-gui.py').read_text(), large)
        steps = [tuple(map(int, line.split()[1:3])) for line in told.getvalue().splitlines() if line.startswith('CALLAS_DOWNLOAD ')]
        total = sum(map(len, right.values()))
        self.assertEqual((steps, steps[-1]), (sorted(steps), (total, total)))
        self.assertGreater(len(steps), len(right))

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

            def follow(action, **options):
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


def sudo_rules():
    """The sudoers file that callas-security.sh writes, produced by its own lines."""
    security = (ROOT / 'atualizador/callas-security.sh').read_text()
    block = security[security.index('  cat > /etc/sudoers.d/20-callas-security'):]
    end = '/etc/sudoers.d/20-callas-security.novo /etc/sudoers.d/20-callas-security\n'
    block = block[:block.index(end) + len(end)]
    with tempfile.TemporaryDirectory() as folder:
        for _ in range(2):
            subprocess.run(['bash', '-c', 'set -Eeuo pipefail\nvisudo() { command -v visudo >/dev/null || return 0; command visudo "$@"; }\n'
                            + block.replace('/etc/sudoers.d', folder)], check=True, capture_output=True)
        return (Path(folder) / '20-callas-security').read_text()


class RuleTests(unittest.TestCase):
    """Callas asked on 2026-12-26: on Callas OS nothing done in the Central asks for a password."""
    @classmethod
    def setUpClass(cls):
        text = sudo_rules()
        cls.granted = [line for line in text.splitlines() if 'NOPASSWD' in line]
        alias = text.replace('\\\n', '').split('CALLAS_CENTRAL = ')[1].split('\n')[0]
        cls.rules = [rule.strip().split(' ', 1) for rule in alias.split(', ')]

    def free(self, *command):
        arguments = ' '.join(map(str, command[1:]))
        return any(command[0] == path and (re.search(rule, arguments) if rule[0] == '^' else arguments == rule.strip('"'))
                   for path, rule in self.rules)

    def extras(self):
        module = load('without_password_extras', ROOT / 'central/callas-extras.py')
        module.__file__ = '/usr/local/lib/callas-update/callas-extras.py'
        module.Path = type('FixedPath', (type(Path()),), {'resolve': lambda self, *_: self})
        return module

    def test_every_operation_of_the_window_is_free(self):
        actions = ('nativos', 'sistema', 'flatpaks', 'clean', 'report', 'orphans', 'games', 'games:2183900', 'hd500', 'disks', 'callas',
                   'nvidia:595.71.05', 'nvidia-repair:595.71.05-1', 'kernel:7.2.1.arch1-1', 'secure-boot-prepare', 'eac-setup',
                   'boot-profile:arch', 'boot-profile:cachyos-once', 'boot-profile:eac-default', 'cachyos-install:standard',
                   'cachyos-install:with-eac', *('graphics:' + name for name in gui.GRAPHICS_PROFILES))
        for action in actions:
            with self.subTest(action):
                self.assertTrue(self.free(*gui.action_command(action)))
        for command in ((gui.DEFAULTS_HELPER, '--restore', 'ana', 'native:steam', 'flatpak:org.x.Y'),
                        (gui.DEFAULTS_HELPER, '--update', 'ana', 'aur:spotify'),
                        (gui.UNINSTALL_HELPER, '--remove', 'native', 'haruna'),
                        (gui.UNINSTALL_HELPER, '--remove', 'flatpak-system', 'app/org.x.Y/x86_64/stable')):
            with self.subTest(command):
                self.assertTrue(self.free(*command))
        source = ast.parse((ROOT / 'atualizador/callas-appearance.py').read_text())
        themes = next(ast.literal_eval(node.value) for node in source.body
                      if isinstance(node, ast.Assign) and node.targets[0].id == 'THEMES')
        for theme in themes:
            self.assertTrue(self.free(str(gui.APPEARANCE_HELPER), 'sddm', theme))
            self.assertTrue(self.free(str(gui.APPEARANCE_HELPER), 'sddm', theme, '--activate'))

    def test_every_operation_of_the_extras_is_free(self):
        extras, native, commands = self.extras(), {'native': True, 'family': 'arch', 'manager': 'pacman'}, []
        with patch.object(extras, 'run', side_effect=lambda command, **_: commands.append(command)), \
             patch.object(extras, 'query', return_value='x'):
            for name in (extras.NVIBRANT_PACKAGE, *extras.VENTOY_PACKAGES, 'pyside6'):
                extras.install_package(name, native)
            extras.remove_package(extras.NVIBRANT_PACKAGE)
            extras.remove_package(extras.VENTOY_PACKAGES[0])
            for arguments in (('mount', '1A2B-3C4D', 'jogos', '1000'), ('unmount', '1A2B-3C4D'), ('risemode', 'on'),
                              ('risemode', 'off'), ('perifericos', 'on'), ('perifericos', 'off'),
                              ('ventoy', 'idioma'), ('ventoy', 'remover')):
                extras.root('--root-' + arguments[0], *arguments[1:])
            for cargo in (None, '/usr/bin/cargo'):
                with patch.object(extras.shutil, 'which', return_value=cargo):
                    extras.rise_build(Path('/x'), native)
        administrator = [command for command in commands if command[0] == 'sudo']
        self.assertEqual(len(administrator), 16)
        for command in administrator:
            with self.subTest(command):
                self.assertEqual(command[:3], ['sudo', '-A', '--'])
                self.assertTrue(self.free(*command[3:]))

    def test_dependencies_and_monitors_are_free(self):
        claude = (ROOT / 'claude/instalar-claude.sh').read_text()
        packages = set(re.search(r'pacman -T (.+?) \|\|', claude)[1].split()) - {'mesa'}  # always installed, and frozen
        codex = set(re.findall(r"missing\.append\('([^']+)'\)|'(nodejs|npm)'\)", (ROOT / 'codex/installer.py').read_text()))
        packages |= {name for pair in codex for name in pair if name}
        self.assertLessEqual({'pyside6', 'nodejs', 'npm', 'gtk3'}, packages)
        self.assertTrue(self.free('/usr/local/libexec/callas-native', '--install', *sorted(packages)))
        for action in ('aplicar', 'monitor'):
            self.assertTrue(self.free('/usr/bin/bash', '--', '/usr/local/libexec/callas-kde-desligamento-login', '--sistema',
                                      action, 'HDMI-A-1'))

    def test_administrator_stays_closed_to_everything_else(self):
        self.assertEqual(self.granted, ['%wheel ALL=(root) NOPASSWD: CALLAS_CENTRAL'])
        extras = '/usr/local/lib/callas-update/callas-extras.py'
        for command in (('/usr/bin/pacman', '-S', 'x'), ('/usr/bin/bash',), ('/usr/bin/bash', '-c', 'id'),
                        ('/usr/bin/bash', '--', '/home/ana/x', '--sistema', 'monitor', 'DP-1'), ('/usr/bin/python3', '-c', '1'),
                        ('/usr/bin/python3', '-I', '/home/ana/callas-extras.py', '--root-mount', 'x'),
                        ('/usr/bin/python3', '-I', extras, '--root-callas-os', 'ana'),
                        ('/usr/local/libexec/callas-native', '--install', 'gcc', 'outro'),
                        ('/usr/local/libexec/callas-aur-install', 'ana', 'qualquer'),
                        ('/usr/local/libexec/callas-release', '--force')):
            with self.subTest(command):
                self.assertFalse(self.free(*command))

    def test_packages_outside_the_central_are_refused(self):
        extras = self.extras()
        with patch.object(extras, 'run') as run, patch.object(extras, 'query', return_value=''), \
             patch.dict(os.environ, {'SUDO_UID': str(os.getuid())}):
            for action, name in (('instalar', 'openssh'), ('remover', 'pyside6'), ('remover', 'espeak-ng'), ('remover', 'sudo'), ('instalar', '--config')):
                with self.assertRaises(ValueError):
                    extras.root_package(action, name)
            run.assert_not_called()
            extras.root_package('instalar', extras.NVIBRANT_PACKAGE)
            self.assertEqual(run.call_args.args[0][0], '/usr/local/libexec/callas-aur-install')
            self.assertEqual(run.call_args.args[0][2:], [extras.NVIBRANT_PACKAGE])

    def test_no_text_announces_a_password(self):
        self.assertEqual(gui.PASSWORD_NOTE, '')
        extras = self.extras()
        self.assertNotIn('senha', extras.NOTICES['perifericos'] + extras.NOTICES['risemode'])


if __name__ == '__main__':
    unittest.main()
