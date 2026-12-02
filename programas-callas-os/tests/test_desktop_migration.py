import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


UPDATE = Path(__file__).resolve().parents[1] / 'atualizador/callas-config-update.sh'
spec = importlib.util.spec_from_file_location('appearance_desktop', UPDATE.with_name('callas-appearance.py'))
appearance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(appearance)
PANEL = 'usr/share/plasma/shells/org.kde.plasma.desktop/contents/updates/callas-panel-translucent-v2.js'
CLEANUP = 'etc/xdg/autostart/callas-limpar-atalhos-desktop.desktop'
OLD_PANEL = b'panels().forEach(function (panel) {\n    panel.opacity = "translucent";\n});\n'
OLD_CLEANUP = (b'[Desktop Entry]\nType=Application\n'
               b'Name=Limpar atalhos autom\xc3\xa1ticos da \xc3\xa1rea de trabalho\n'
               b'Exec=/usr/local/libexec/callas-limpar-atalhos-desktop\n'
               b'OnlyShowIn=KDE;\nNoDisplay=true\nStartupNotify=false\n')


class DesktopMigrationTests(unittest.TestCase):
    def test_appearance_provision_retires_old_managed_overrides_before_boot_checks(self):
        for clean, personal in ((False, False), (False, True), (True, False)):
            with self.subTest(clean=clean, personal=personal), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                fixtures = {root / PANEL: OLD_PANEL, root / CLEANUP: OLD_CLEANUP}
                for path, original in fixtures.items():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(original + (b'# minha configuracao\n' if personal else b''))
                with patch.object(appearance, 'provision_resources'):
                    appearance.provision(root / 'stage', root=root, clean=clean)
                for path, original in fixtures.items():
                    if personal or clean:
                        self.assertEqual(path.read_bytes(), original + (b'# minha configuracao\n' if personal else b''))
                    else:
                        self.assertFalse(path.exists())

    def test_desktop_phase_installs_wallpapers_without_rewriting_kde_preferences(self):
        phase = UPDATE.read_text().split('# CALLAS_PHASE_BEGIN desktop\n')[1].split('# CALLAS_PHASE_END desktop')[0]
        for path in ('/etc/xdg', '/usr/share/wallpapers', '/usr/share/plasma'):
            phase = phase.replace(path, '$TEST_ROOT' + path)
        # The original phase writes a shell helper. Keep those writes in the fixture too,
        # without changing the Exec path recorded in its generated desktop entry.
        phase = phase.replace('> /usr/local/libexec/', '> "$TEST_ROOT"/usr/local/libexec/')
        phase = phase.replace('chmod 0755 /usr/local/libexec/', 'chmod 0755 "$TEST_ROOT"/usr/local/libexec/')
        prelude = '''set -euo pipefail
phase_needed() { return 0; }
phase_done() { printf '%s\\n' "$1" > "$TEST_ROOT/complete"; }
asset() { printf 'wallpaper' > "$2"; }
aviso() { :; }
kwriteconfig6() { :; }
como_usuario() { printf '%s\\n' "$*" >> "$TEST_ROOT/writes"; }
'''
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'usr/local/libexec').mkdir(parents=True)
            result = subprocess.run(['/usr/bin/bash', '-c', prelude + phase],
                                    env=dict(os.environ, TEST_ROOT=tmp), capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((root / 'complete').read_text().strip(), 'desktop')
            self.assertTrue((root / 'usr/share/wallpapers/CallasOS-callas-wallpaper-19-waves/metadata.json').is_file())
            self.assertFalse((root / 'writes').exists(), 'a migração regravou configuração KDE do usuário')
