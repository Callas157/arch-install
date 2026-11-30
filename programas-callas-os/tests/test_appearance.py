import importlib.util
import itertools
import os
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'programas-callas-os/atualizador/callas-appearance.py'
spec = importlib.util.spec_from_file_location('appearance', SOURCE)
appearance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(appearance)


class AppearanceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.config = Path(temporary.name) / 'config'
        self.config.mkdir()
        self.state = Path(temporary.name) / 'state'
        self.calls = []
        self.backend = appearance.Session(self.config, self.state, ROOT / 'assets', run=self.calls.append)

    def test_independent_apply_options(self):
        for colors, layout, wallpapers in itertools.product((False, True), repeat=3):
            self.calls.clear()
            self.backend.apply('sunset', colors=colors, layout=layout, desktop=wallpapers, lock=wallpapers)
            programs = [args[0] for args in self.calls]
            self.assertEqual('plasma-apply-colorscheme' in programs, colors)
            self.assertEqual(any('panel.height = 60' in args[-1] for args in self.calls), layout)
            self.assertEqual(any('desktop.writeConfig' in args[-1] for args in self.calls), wallpapers)
            self.assertEqual(any('kscreenlockerrc' in args for args in self.calls), wallpapers)

    def test_rotation_only_once_per_boot_and_keeps_lock_wallpaper(self):
        self.backend.set_rotation(True, True)
        self.backend.rotate('boot-one')
        first = self.backend.read()['active']
        self.assertNotEqual(first, 'blue')
        self.assertTrue(any('desktop.writeConfig' in args[-1] for args in self.calls))
        self.assertFalse(any('kscreenlockerrc' in args for args in self.calls))
        self.assertFalse(any('panel.height = 60' in args[-1] for args in self.calls))
        self.calls.clear()
        self.backend.apply('violet', colors=True)
        self.calls.clear()
        self.backend.rotate('boot-one')
        self.assertEqual(self.calls, [])
        self.assertEqual(self.backend.read()['active'], 'violet')
        self.backend.set_rotation(True, False)
        self.backend.rotate('boot-two')
        self.assertNotEqual(self.backend.read()['active'], 'violet')
        self.assertFalse(any('desktop.writeConfig' in args[-1] for args in self.calls))

    def test_failed_application_restores_config_and_previous_theme(self):
        kdeglobals = self.config / 'kdeglobals'
        kdeglobals.write_text('personal settings')

        def fail(args):
            if args[0] == 'plasma-apply-colorscheme':
                kdeglobals.write_text('new colors')
            if args[0] == 'plasma-apply-desktoptheme':
                raise OSError('Plasma não respondeu')

        self.backend.run = fail
        with self.assertRaises(OSError):
            self.backend.apply('crimson', colors=True)
        self.assertEqual(kdeglobals.read_text(), 'personal settings')
        self.assertIsNone(self.backend.read().get('active'))

    def test_first_start_migrates_recognized_defaults_once_without_wallpapers(self):
        (self.config / 'kdeglobals').write_text(
            '[General]\nColorScheme=BreezeDark\n[KDE]\nLookAndFeelPackage=org.kde.breezedark.desktop\n')
        self.backend.startup('boot-1')
        self.assertEqual(self.backend.read()['active'], 'blue')
        self.assertEqual([command[0] for command in self.calls],
                         ['plasma-apply-colorscheme', 'plasma-apply-desktoptheme',
                          'plasma-changeicons', 'kwriteconfig6', 'gdbus'])
        self.calls.clear()
        self.backend.startup('boot-2')
        self.assertEqual(self.calls, [])

    def test_first_start_preserves_user_scheme_and_offers_migration(self):
        file = self.config / 'kdeglobals'
        personal = '[General]\nColorScheme=Personal\n'
        file.write_text(personal)
        self.backend.startup('boot-1')
        self.assertTrue(self.backend.read()['offer_migration'])
        self.assertEqual(file.read_text(), personal)
        self.assertEqual(self.calls, [])

    def test_all_mapped_assets_exist_and_blue_retains_original_bytes(self):
        for theme in appearance.THEMES:
            desktop = appearance.wallpaper(ROOT / 'assets', theme, 'desktop')
            lock = appearance.wallpaper(ROOT / 'assets', theme, 'lock')
            self.assertTrue(desktop.is_file())
            self.assertTrue(lock.is_file())
            self.assertEqual(lock, appearance.wallpaper(ROOT / 'assets', theme, 'login'))
        self.assertEqual(
            appearance.wallpaper(ROOT / 'assets', 'blue', 'desktop').read_bytes(),
            (ROOT / 'assets/wallpapers/callas-wallpaper-14-mountains-moon.jpg').read_bytes())
        self.assertEqual(
            appearance.wallpaper(ROOT / 'assets', 'blue', 'login').read_bytes(),
            (ROOT / 'assets/login/background.png').read_bytes())

    def test_clean_provisioning_selects_login_and_keeps_resources_public(self):
        stage = self.state / 'stage'
        stage.mkdir(parents=True)
        for theme in appearance.THEMES:
            for role in ('desktop', 'login'):
                source = appearance.wallpaper(ROOT / 'assets', theme, role)
                shutil.copyfile(source, stage / source.name)
        for name in ('Main.qml', 'metadata.desktop'):
            shutil.copyfile(ROOT / 'programas-callas-os/temas/sddm' / name, stage / name)
        for name in ('glass-art.py', 'callas-dolphin.py'):
            shutil.copyfile(ROOT / 'programas-callas-os/temas' / name, stage / name)
        shutil.copyfile(ROOT / 'assets/logo/callas-plasma-icon.png', stage / 'callas-plasma-icon.png')
        for logo in (ROOT / 'assets/callas-glass').glob('logo-*.png'):
            shutil.copyfile(logo, stage / logo.name)
        root = self.state / 'system'
        desktop = root / 'usr/share/applications/org.kde.dolphin.desktop'
        desktop.parent.mkdir(parents=True)
        desktop.write_text('[Desktop Entry]\nType=Application\nName=Dolphin\nExec=dolphin %u\n')
        previous = os.umask(0o077)
        try:
            appearance.provision(stage, root=root, clean=True)
        finally:
            os.umask(previous)
        greeter = root / appearance.GREETER.relative_to('/')
        self.assertEqual(greeter.stat().st_mode & 0o777, 0o755)
        catalog = root / appearance.ASSETS.relative_to('/')
        self.assertEqual((catalog / 'callas-glass').stat().st_mode & 0o777, 0o755)
        self.assertEqual((root / appearance.SDDM_CONFIG.relative_to('/')).read_bytes(),
                         appearance.SDDM_MANAGED)
        packages = root / 'usr/local/share/plasma/look-and-feel'
        self.assertEqual(len(list(packages.glob('*/metadata.json'))), 6)
        self.assertIn('ColorScheme=Callas-blue',
                      (packages / 'org.callasos.glass.blue/contents/defaults').read_text())
        style = root / 'usr/local/share/plasma/desktoptheme/Callas-sunset'
        dialog = (style / 'translucent/dialogs/background.svg').read_text()
        self.assertIn('id="mask-topleft"', dialog)
        self.assertIn('fill-opacity="0.76"', dialog)
        icons = root / 'usr/local/share/icons/Callas-sunset'
        self.assertTrue((icons / 'scalable/apps/callas-plasma-icon.png').is_file())
        self.assertIn('#f59e0b', (icons / 'scalable/places/folder-documents.svg').read_text())
        override = root / 'usr/local/share/applications/org.kde.dolphin.desktop'
        self.assertIn('Exec=/usr/local/libexec/callas-dolphin %u', override.read_text())
        self.assertEqual((root / 'usr/local/libexec/callas-dolphin').stat().st_mode & 0o777, 0o755)
