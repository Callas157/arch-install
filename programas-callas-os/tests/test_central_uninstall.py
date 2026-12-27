"""Desinstalador da Central em um perfil isolado."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'central/desinstalar-central.sh'


class CentralUninstallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name) / 'casa com espaço'
        self.data = self.home / '.local/share'
        self.config = self.home / '.config'
        self.state = self.home / '.local/state'
        self.app = self.data / 'callas-central'
        self.bin = Path(temporary.name) / 'bin'
        self.bin.mkdir()
        self.stub('kreadconfig6', 'case "$*" in *ColorScheme*) cat "$HOME/scheme" 2>/dev/null;; esac')
        self.stub('plasma-apply-colorscheme', 'echo "$1" > "$HOME/scheme"')
        for name in ('plasma-apply-desktoptheme', 'kwriteconfig6', 'kbuildsycoca6', 'update-desktop-database'):
            self.stub(name, 'exit 0')
        self.managed = [self.write(path) for path in (
            self.app / 'callas-update-gui.py', self.app / 'venv/bin/python', self.app / 'instalar-claude.sh',
            self.data / 'applications/io.github.Callas157.AtualizadorDoSistema.desktop',
            self.data / 'icons/hicolor/scalable/apps/callas-update.svg',
            self.data / 'icons/hicolor/scalable/apps/callas-kde-menu.png',
            self.data / 'icons/hicolor/scalable/apps/callas-kde-menu-black.png',
            self.data / 'icons/hicolor/scalable/apps/bazzite-kde-menu.svg',
            self.data / 'icons/Callas-black/index.theme', self.data / 'color-schemes/Callas-blue.colors',
            self.data / 'plasma/desktoptheme/Callas-violet/colors',
            self.data / 'plasma/plasmoids/org.callasos.dock-livre/metadata.json',
            self.data / 'plasma/look-and-feel/org.callasos.glass.sunset/metadata.json',
            self.config / 'autostart/callas-appearance.desktop',
            self.config / 'Kvantum/CallasOSGlassDolphin/CallasOSGlassDolphin.svg',
            self.state / 'callas-appearance/settings.json', self.state / 'callas-central/choices.json')]
        self.managed.append(self.write(self.data / 'applications/org.kde.dolphin.desktop',
                                       '# Gerenciado pelo Callas OS Glass\n[Desktop Entry]\n'))
        self.managed.append(self.write(self.data / 'dbus-1/services/org.freedesktop.FileManager1.service',
                                       '# Gerenciado pelo Callas OS Glass\n[D-BUS Service]\n'))
        self.personal = [self.write(path) for path in (
            self.data / 'callas-claude/app/claude-desktop', self.data / 'applications/com.anthropic.Claude.desktop',
            self.data / 'icons/Callas-pessoal/index.theme', self.config / 'Kvantum/kvantum.kvconfig',
            self.home / 'Documentos/nota.txt')]
        self.appearance('open(__import__("os").environ["HOME"] + "/restaurado", "w").write(__import__("sys").argv[1])')

    def write(self, path, text='{}'):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def stub(self, name, body):
        (self.bin / name).write_text('#!/bin/sh\n' + body + '\n')
        (self.bin / name).chmod(0o755)

    def appearance(self, code):
        self.write(self.app / 'callas-appearance.py', code + '\n')

    def run_script(self, *args):
        text = SCRIPT.read_text().replace('((EUID != 0))', 'true').replace('/etc/callas-os/release.json', str(self.bin / 'nativo'))
        # Never call the icon switcher of the machine running the tests.
        text = text.replace('/usr/lib', str(self.bin / 'lib'))
        return subprocess.run(['bash', '-s', '--', *args], input=text, text=True, capture_output=True, timeout=30,
                              env={'HOME': str(self.home), 'PATH': f'{self.bin}:{os.environ["PATH"]}'})

    def assert_untouched(self, result, message):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        self.assertTrue(all(path.exists() for path in self.managed))

    def test_removes_only_what_the_central_created(self):
        (self.state / 'callas-appearance/settings.json').write_text(json.dumps({'original': {'scheme': 'BreezeLight'}}))
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / 'restaurado').read_text(), 'restore')
        self.assertEqual([path for path in self.managed if path.exists()], [])
        self.assertFalse(self.app.exists())
        self.assertTrue(all(path.exists() for path in self.personal))
        self.assertIn('não está instalada', self.run_script().stderr)

    def test_personal_dolphin_shortcut_and_unused_themes(self):
        shortcut = self.write(self.data / 'applications/org.kde.dolphin.desktop', '[Desktop Entry]\n')
        self.assertEqual(self.run_script().returncode, 0)
        self.assertTrue(shortcut.exists())
        self.assertFalse((self.home / 'restaurado').exists())

    def test_theme_chosen_in_system_settings_returns_to_breeze(self):
        (self.home / 'scheme').write_text('Callas-black')
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual((self.home / 'scheme').read_text().strip(), 'BreezeDark')

    def test_failed_restore_keeps_everything_until_requested(self):
        (self.state / 'callas-appearance/settings.json').write_text('{"original": {"scheme": "x"}}')
        self.appearance('raise SystemExit(1)')
        self.assert_untouched(self.run_script(), 'Nada foi removido')
        self.assertEqual(self.run_script('--sem-restaurar').returncode, 0)
        self.assertFalse(self.app.exists())

    def test_open_central_and_native_system_are_preserved(self):
        self.write(self.app / 'callas-update-gui.py', 'import time; time.sleep(30)')
        process = subprocess.Popen([sys.executable, str(self.app / 'callas-update-gui.py')])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        time.sleep(.3)
        self.assert_untouched(self.run_script(), 'está aberta')
        self.write(self.bin / 'nativo')
        self.app.rename(self.home / 'outra')
        self.assertIn('faz parte do sistema', self.run_script().stderr)


if __name__ == '__main__':
    unittest.main()
