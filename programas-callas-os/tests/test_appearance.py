import importlib.util
import itertools
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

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
        self.data = Path(temporary.name) / 'data'
        self.backend = appearance.Session(self.config, self.state, ROOT / 'assets', run=self.calls.append)

    def test_locker_style_preserves_native_controls_and_handles_package_upgrades(self):
        clock = (
            '        Clock {\n'
            '            id: clock\n'
            '            property Item shadow: clockShadow\n'
            '            visible: y > 0 && config.alwaysShowClock\n'
            '            anchors.horizontalCenter: parent.horizontalCenter\n'
            '            y: (mainBlock.userList.y + mainStack.y)/2 - height/2\n'
            '            Layout.alignment: Qt.AlignBaseline\n'
            '        }\n'
        )
        native = appearance.NATIVE_WALLPAPER_FADER + clock + '        StackView {\n            id: mainStack\n            onExample: authenticator.respond(password)\n        }\n'
        root = self.state / 'system'
        qml = root / appearance.LOCKER_UI.relative_to('/')
        qml.parent.mkdir(parents=True)
        qml.write_text(native)
        self.assertTrue(appearance.refresh_lock_style(root))
        themed = qml.read_text()
        self.assertIn('CallasHorizonte {', themed)
        drawing = root / appearance.LOCK_HORIZON.relative_to('/')
        self.assertEqual(drawing.read_text(), appearance.LOCK_HORIZON_QML)
        self.assertNotIn('WallpaperFader {', themed)
        self.assertNotIn('id: idleAccount', themed)
        self.assertIn('target: mainStack', themed)
        self.assertIn('anchors.right: parent.right', themed)
        self.assertIn('onExample: authenticator.respond(password)', themed)
        self.assertTrue(appearance.refresh_lock_style(root))
        self.assertEqual(qml.read_text(), themed)

        # The card of earlier versions gives way to the new drawing, and what comes after it stays.
        card = ('        // Callas Glass: decoration only; the native MainBlock handles unlocking.\n        Column {\n'
                '            id: clock\n        }\n\n        Rectangle {\n            id: callasUnlockCard\n'
                '            gradient: Gradient {\n            }\n\n        }\n')
        drawing.unlink()
        qml.write_text(themed.replace(appearance.GLASS_LOCK_STYLE, card))
        self.assertTrue(appearance.refresh_lock_style(root))
        self.assertEqual(qml.read_text(), themed)
        self.assertTrue(drawing.is_file())

        qml.write_text('Plasma layout changed\n')
        self.assertFalse(appearance.refresh_lock_style(root))
        self.assertEqual(qml.read_text(), 'Plasma layout changed\n')

    def test_locker_asks_for_the_password_on_the_main_screen_and_survives_upgrades(self):
        root = self.state / 'system'
        qml, library = (root / path.relative_to('/') for path in (appearance.LOCKER_UI, appearance.LOCKER_MONITOR))
        self.assertFalse(appearance.refresh_lock_monitor('DP-3', root))
        qml.parent.mkdir(parents=True)
        native = ''.join(old for old, _ in appearance.LOCK_MONITOR_EDITS)
        qml.write_text(native)
        self.assertTrue(appearance.refresh_lock_monitor('DP-3', root))
        patched = qml.read_text()
        self.assertTrue(all(patched.count(new) == 1 for _, new in appearance.LOCK_MONITOR_EDITS))
        self.assertIn('var output = "DP-3"', library.read_text())
        # A Plasma update brings the file back; the package hook keeps the choice.
        qml.write_text(native)
        self.assertTrue(appearance.refresh_lock_monitor(root=root))
        self.assertEqual(qml.read_text(), patched)
        self.assertIn('var output = "DP-3"', library.read_text())
        self.assertTrue(appearance.refresh_lock_monitor('HDMI-A-1', root))
        self.assertEqual(qml.read_text(), patched)
        self.assertIn('var output = "HDMI-A-1"', library.read_text())
        with self.assertRaises(ValueError): appearance.refresh_lock_monitor('DP-3"; x', root)
        qml.write_text('Plasma layout changed\n')
        self.assertFalse(appearance.refresh_lock_monitor('DP-3', root))
        self.assertEqual(qml.read_text(), 'Plasma layout changed\n')

    def test_rotation_retries_a_failed_boot_and_never_repeats_after_success(self):
        self.backend.set_rotation(True, False)
        def unavailable(_):
            raise OSError('Plasma ainda iniciando')

        self.backend.run = unavailable
        with self.assertRaises(OSError):
            self.backend.rotate('boot-2')
        self.assertNotEqual(self.backend.read().get('success_boot'), 'boot-2')
        self.backend.run = self.calls.append
        self.backend.rotate('boot-2')
        self.assertEqual(self.backend.read()['success_boot'], 'boot-2')
        self.calls.clear()
        self.backend.rotate('boot-2')
        self.assertFalse(self.calls)

    def test_glass_border_uses_stretched_solid_edges_and_separate_mask(self):
        art = runpy.run_path(str(ROOT / 'programas-callas-os/temas/glass-art.py'))
        frame = art['frame']('#13151c', '#f59e0b', '.72').decode()
        self.assertIn('id="hint-stretch-borders"', frame)
        self.assertIn('id="mask-bottomright"', frame)
        self.assertNotIn('stroke=', frame)

    def test_themes_preserve_the_menu_icon_and_custom_central_icon(self):
        profile = self.data / 'applications/io.github.Callas157.AtualizadorDoSistema.desktop'
        profile.parent.mkdir(parents=True)
        profile.write_text('[Desktop Entry]\nIcon=/usr/local/share/icons/Callas-crimson/scalable/apps/callas-update.svg\n')
        self.backend.data = self.data
        self.backend.apply('sunset', colors=True)
        self.assertIn('Icon=callas-update\n', profile.read_text())
        self.assertFalse(any('org.kde.plasma.kickoff' in cmd[-1] for cmd in self.calls))
        self.assertLess(self.calls.index(['/usr/lib/plasma-changeicons', 'Callas-sunset']),
                        self.calls.index(['kbuildsycoca6', '--noincremental']))

        self.calls.clear()
        self.backend.apply('crimson', colors=True)
        self.assertIn('Icon=callas-update\n', profile.read_text())
        self.assertFalse(any('org.kde.plasma.kickoff' in cmd[-1] for cmd in self.calls))
        self.assertIn(['kbuildsycoca6', '--noincremental'], self.calls)

        profile.write_text('[Desktop Entry]\nIcon=/home/user/personal.svg\n')
        self.backend.apply('blue', colors=True)
        self.assertIn('Icon=/home/user/personal.svg', profile.read_text())

    def test_menu_icon_migration_retries_then_leaves_the_preference_alone(self):
        def unavailable(_):
            raise OSError('Plasma ainda iniciando')

        self.backend.run = unavailable
        with self.assertRaises(OSError):
            self.backend.migrate_menu_icon()
        self.assertFalse(self.backend.read().get('menu_icon_migrated'))

        self.backend.run = self.calls.append
        self.backend.migrate_menu_icon()
        self.assertTrue(self.backend.read()['menu_icon_migrated'])
        self.assertIn('callas-kde-menu.png', self.calls[0][-1])
        self.assertNotIn('callas-kde-menu-black', self.calls[0][-1])
        self.backend.migrate_menu_icon()
        self.assertEqual(len(self.calls), 1)

    def test_dolphin_border_exception_keeps_existing_breeze_rules(self):
        path = self.config / 'breezerc'
        existing = '[Windeco Exception 0]\nExceptionPattern=other-app\nEnabled=true\n'
        path.write_text(existing)
        self.backend.data = self.data
        self.backend.apply('sunset', colors=True)
        result = path.read_text()
        self.assertTrue(result.startswith(existing))
        self.assertIn('[Windeco Exception 1]', result)
        self.assertIn('dolphin', result)
        self.assertIn('BorderSize=0', result)
        self.backend.apply('blue', colors=True)
        self.assertEqual(path.read_text(), result)

    def test_switch_updates_icon_theme_before_dolphin_repaints_its_file_list(self):
        self.backend.apply('sunset', colors=True)
        icons = self.calls.index(['/usr/lib/plasma-changeicons', 'Callas-sunset'])
        palette = self.calls.index(['plasma-apply-colorscheme', 'Callas-sunset'])
        self.assertLess(icons, palette)

    def test_reapplying_an_active_scheme_refreshes_colors_and_uses_arch_icon_utility(self):
        (self.config / 'kdeglobals').write_text('[General]\nColorScheme=Callas-sunset\n')
        self.backend.apply('sunset', colors=True)
        self.assertEqual(self.calls[0], ['kwriteconfig6', '--file', 'kdeglobals', '--group', 'General',
                                         '--key', 'ColorScheme', ''])
        self.assertIn(['plasma-apply-colorscheme', 'Callas-sunset'], self.calls)
        self.assertIn(['/usr/lib/plasma-changeicons', 'Callas-sunset'], self.calls)

    def test_independent_apply_options(self):
        for colors, layout, wallpapers in itertools.product((False, True), repeat=3):
            self.calls.clear()
            self.backend.apply('sunset', colors=colors, layout=layout, desktop=wallpapers)
            programs = [args[0] for args in self.calls]
            self.assertEqual('plasma-apply-colorscheme' in programs, colors)
            self.assertEqual(any('panel.height = 60' in args[-1] for args in self.calls), layout)
            self.assertEqual(any('desktop.writeConfig' in args[-1] for args in self.calls), wallpapers)
            self.assertFalse(any('kscreenlockerrc' in args for args in self.calls))

    @unittest.skipUnless(shutil.which('kwriteconfig6') and shutil.which('kreadconfig6'),
                         'KConfig do KDE não instalado')
    def test_lock_migration_replaces_only_legacy_choices_once(self):
        path = self.config / 'kscreenlockerrc'
        image_group = '[Greeter][Wallpaper][org.kde.image][General]'
        default = appearance.SYSTEM_LOCK.as_uri()

        def config(plugin, image):
            return (f'[Daemon]\nTimeout=9\n\n[Greeter]\nWallpaperPlugin={plugin}\n'
                    f'\n{image_group}\nImage={image}\n')

        def run(args):
            if args[0] in ('kreadconfig6', 'kwriteconfig6'):
                return subprocess.check_output(args, text=True)
            self.calls.append(args)

        self.backend.run = run
        legacy = [
            (appearance.ASSETS / 'login/background.png').as_uri(),
            (appearance.ASSETS / 'callas-glass/greeter-sunset.jpg').as_uri(),
            (appearance.ASSETS / 'lockscreen/background.jpg').as_uri(),
            (appearance.ASSETS / 'wallpapers/lockscreen/background.jpg').as_uri(),
        ]
        for plugin, image, expected in [
                *(('org.kde.image', old, default) for old in legacy),
                ('org.kde.image', 'file:///home/user/custom.jpg', 'file:///home/user/custom.jpg'),
                ('org.kde.slideshow', legacy[0], legacy[0]),
                ('org.kde.image', '', default)]:
            with self.subTest(plugin=plugin, image=image):
                self.backend.write({})
                path.write_text(config(plugin, image))
                self.backend.migrate_lock_wallpaper()
                self.assertIn(f'Image={expected}\n', path.read_text())
                self.assertIn('Timeout=9', path.read_text())
                self.assertIn(f'WallpaperPlugin={plugin}', path.read_text())
                path.write_text(config('org.kde.image', legacy[0]))
                self.backend.migrate_lock_wallpaper()
                self.assertEqual(path.read_text(), config('org.kde.image', legacy[0]))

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
        with patch.object(appearance, 'DOLPHIN_LAUNCHER', self.state / 'dolphin-inexistente'):
            self.backend.startup('boot-1')
        self.assertEqual(self.backend.read()['active'], 'blue')
        self.assertEqual([command[0] for command in self.calls],
                         ['/usr/lib/plasma-changeicons', 'plasma-apply-colorscheme', 'plasma-apply-desktoptheme', 'gdbus'])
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

    def test_clean_first_start_configures_the_floating_glass_panel(self):
        self.backend.write({'clean': True})
        self.backend.startup('boot-1')
        self.assertEqual(self.backend.read()['active'], 'blue')
        self.assertFalse(self.backend.read()['clean'])
        self.assertTrue(any('panel.floating = true' in command[-1] for command in self.calls))

    def test_all_mapped_assets_exist_and_blue_retains_original_bytes(self):
        for theme in appearance.THEMES:
            desktop = appearance.wallpaper(ROOT / 'assets', theme, 'desktop')
            lock = appearance.wallpaper(ROOT / 'assets', theme, 'lock')
            self.assertTrue(desktop.is_file())
            self.assertTrue(lock.is_file())
            self.assertEqual(lock, ROOT / 'assets/wallpapers/lockscreen/background.jpg')
            login = appearance.wallpaper(ROOT / 'assets', theme, 'login')
            expected = 'wallpapers/desktop/callas-wallpaper-mountains-moon-dark.png'
            self.assertEqual(login, ROOT / 'assets' / expected)
            self.assertTrue(login.is_file())
            self.assertEqual(desktop.parent, ROOT / 'assets/wallpapers/desktop')
        self.assertEqual(
            appearance.wallpaper(ROOT / 'assets', 'blue', 'desktop').read_bytes(),
            (ROOT / 'assets/wallpapers/desktop/callas-wallpaper-14-mountains-moon.jpg').read_bytes())
        self.assertEqual(
            appearance.wallpaper(ROOT / 'assets', 'blue', 'login').read_bytes(),
            (ROOT / 'assets/wallpapers/desktop/callas-wallpaper-mountains-moon-dark.png').read_bytes())

    def test_login_wallpaper_changes_only_when_explicitly_requested(self):
        panel = self.state / 'theme'
        panel.mkdir(parents=True)
        (panel / 'Main.qml').touch()
        selection = self.state / 'sddm.conf.d/90-callas-glass.conf'
        user_config = panel / 'theme.conf.user'
        with patch.multiple(appearance, GREETER=panel, SDDM_CONFIG=selection, ASSETS=ROOT / 'assets',
                            SDDM_MAIN_CONFIG=self.state / 'sddm.conf', SDDM_SYSTEM_CONFIG=self.state / 'vendor'), \
                patch.object(appearance.os, 'geteuid', return_value=0), \
                patch.object(appearance.subprocess, 'run') as systemctl:
            systemctl.return_value.returncode = 3
            appearance.sddm('black', activate=True)
            self.assertNotIn('wallpaper=', user_config.read_text())
            appearance.sddm('black', set_wallpaper=True)
            self.assertIn('callas-wallpaper-mountains-moon-dark.png', user_config.read_text())
            appearance.sddm('sunset')
            self.assertIn('callas-wallpaper-mountains-moon-dark.png', user_config.read_text())
            user_config.write_text('[General]\nwallpaper=file:///personal.jpg\n')
            appearance.sddm('violet')
            self.assertIn('wallpaper=file:///personal.jpg', user_config.read_text())
            appearance.sddm('violet', set_wallpaper=True, keep_palette=True)
            self.assertIn('callas-wallpaper-mountains-moon-dark.png', user_config.read_text())

    def test_glass_activation_with_legacy_breeze_retains_the_previous_theme(self):
        panel = self.state / 'theme'
        panel.mkdir(parents=True)
        (panel / 'Main.qml').touch()
        etc = self.state / 'etc'
        fragments = etc / 'sddm.conf.d'
        fragments.mkdir(parents=True)
        legacy = fragments / '99-callas-kde-breeze.conf'
        original = b'# Tema gerenciado por Callas KDE\n[Theme]\nCurrent=breeze\n'
        legacy.write_bytes(original)
        selection = fragments / '90-callas-glass.conf'
        with patch.multiple(appearance, GREETER=panel, SDDM_CONFIG=selection,
                            SDDM_MAIN_CONFIG=etc / 'sddm.conf', SDDM_SYSTEM_CONFIG=self.state / 'vendor'), \
                patch.object(appearance.os, 'geteuid', return_value=0), \
                patch.object(appearance.subprocess, 'run') as systemctl:
            systemctl.return_value.returncode = 3
            appearance.sddm('violet', activate=True)
            effective = sorted(fragments.glob('*.conf'))[-1]
            self.assertIn('Current=callas-glass', effective.read_text())
            self.assertEqual(legacy.read_bytes(), original)
            appearance.sddm('violet', deactivate=True)
            self.assertEqual(list(fragments.glob('*.conf')), [legacy])
            self.assertEqual(legacy.read_bytes(), original)
            selection.write_bytes(appearance.SDDM_MANAGED)
            appearance.sddm('violet')
            self.assertIn('Current=callas-glass', sorted(fragments.glob('*.conf'))[-1].read_text())

    def test_custom_sddm_precedence_is_reported_before_mutating_the_greeter(self):
        panel = self.state / 'theme'
        panel.mkdir(parents=True)
        (panel / 'Main.qml').touch()
        user_config = panel / 'theme.conf.user'
        user_config.write_text('[General]\nwallpaper=file:///personal.jpg\n')
        etc = self.state / 'etc'
        fragments = etc / 'sddm.conf.d'
        fragments.mkdir(parents=True)
        selection = fragments / '90-callas-glass.conf'
        main_config = etc / 'sddm.conf'
        original = '[Theme]\nCurrent=personal # preferência ativa\n'
        for override in (main_config, fragments / '99-personal.conf'):
            with self.subTest(override=override.name):
                override.write_text(original)
                with patch.multiple(appearance, GREETER=panel, SDDM_CONFIG=selection,
                                    SDDM_MAIN_CONFIG=main_config, SDDM_SYSTEM_CONFIG=self.state / 'vendor'), \
                        patch.object(appearance.os, 'geteuid', return_value=0), \
                        patch.object(appearance.subprocess, 'run') as systemctl:
                    systemctl.return_value.returncode = 3
                    with self.assertRaisesRegex(ValueError, override.name):
                        appearance.sddm('violet', set_wallpaper=True, activate=True)
                self.assertEqual(override.read_text(), original)
                self.assertIn('wallpaper=file:///personal.jpg', user_config.read_text())
                self.assertFalse(selection.exists())
                override.unlink()

    def test_running_plasma_login_prevents_sddm_activation(self):
        panel = self.state / 'theme'
        panel.mkdir(parents=True)
        (panel / 'Main.qml').touch()
        selection = self.state / '90-callas-glass.conf'
        with patch.multiple(appearance, GREETER=panel, SDDM_CONFIG=selection), \
                patch.object(appearance.os, 'geteuid', return_value=0), \
                patch.object(appearance.subprocess, 'run') as systemctl:
            systemctl.return_value.returncode = 0
            with self.assertRaisesRegex(ValueError, 'Plasma Login'):
                appearance.sddm('violet', activate=True)
        self.assertFalse(selection.exists())
        self.assertFalse((panel / 'theme.conf.user').exists())

    def test_clean_provisioning_selects_login_and_keeps_resources_public(self):
        stage = self.state / 'stage'
        stage.mkdir(parents=True)
        for theme in appearance.THEMES:
            for role in ('desktop', 'login', 'lock'):
                source = appearance.wallpaper(ROOT / 'assets', theme, role)
                shutil.copyfile(source, stage / source.name)
        for name in (appearance.BLUE_GREETER, appearance.LEGACY_BLACK_GREETER):
            legacy_login = ROOT / 'assets' / name
            shutil.copyfile(legacy_login, stage / legacy_login.name)
        for name in ('Main.qml', 'metadata.desktop', 'montserrat.ttc'):
            shutil.copyfile(ROOT / 'programas-callas-os/temas/sddm' / name, stage / name)
        for name in ('glass-art.py', 'callas-dolphin.py', 'callas-dolphin-style.cpp', 'callas-dolphin-corners.cpp'):
            shutil.copyfile(ROOT / 'programas-callas-os/temas' / name, stage / name)
        for name in ('callas-plasma-icon.png', 'callas-kde-menu.png', 'callas-kde-menu-black.png',
                     'bazzite-kde-menu.svg'):
            shutil.copyfile(ROOT / 'assets/logo' / name, stage / name)
        root = self.state / 'system'
        desktop = root / 'usr/share/applications/org.kde.dolphin.desktop'
        desktop.parent.mkdir(parents=True)
        desktop.write_text('[Desktop Entry]\nType=Application\nName=Dolphin\nExec=dolphin %u\n')
        greeter = root / appearance.GREETER.relative_to('/')
        greeter.mkdir(parents=True)
        greeter.chmod(0o755)
        user_config = greeter / 'theme.conf.user'
        legacy = appearance.ASSETS / 'login/background.png'
        breeze_config = greeter.with_name('breeze') / 'theme.conf.user'
        breeze_config.parent.mkdir()
        breeze_config.write_text('[General]\nbackground=/usr/share/callas-os/login/background.png\n')
        user_config.write_text(f'[General]\nwallpaper={legacy.as_uri()}\nprimaryOutput=DP-1\n')
        previous = os.umask(0o077)
        try:
            with patch.object(appearance, 'build_dolphin_style') as build_style:
                appearance.provision(stage, root=root, clean=True)
            source, destination = build_style.call_args.args
            self.assertEqual(source.read_bytes(), (ROOT / 'programas-callas-os/temas' / source.name).read_bytes())
            self.assertEqual(destination, root / appearance.DOLPHIN_STYLE.relative_to('/'))
        finally:
            os.umask(previous)
        greeter = root / appearance.GREETER.relative_to('/')
        self.assertEqual(greeter.stat().st_mode & 0o777, 0o755)
        expected_login = appearance.wallpaper(appearance.ASSETS, 'crimson', 'login')
        self.assertEqual(user_config.read_text(),
                         f'[General]\nwallpaper={expected_login.as_uri()}\nprimaryOutput=DP-1\n')
        lock = root / appearance.wallpaper(appearance.ASSETS, 'blue', 'lock').relative_to('/')
        self.assertEqual(lock.read_bytes(), (ROOT / 'assets/wallpapers/lockscreen/background.jpg').read_bytes())
        self.assertEqual((root / appearance.SYSTEM_LOCK.relative_to('/')).read_bytes(), lock.read_bytes())
        self.assertIn(appearance.DARK_GREETER, (greeter / 'theme.conf').read_text())
        self.assertEqual(breeze_config.read_text(), f'[General]\nbackground={expected_login}\n')
        catalog = root / appearance.ASSETS.relative_to('/')
        self.assertEqual((catalog / 'wallpapers/desktop').stat().st_mode & 0o777, 0o755)
        self.assertEqual((root / appearance.SDDM_CONFIG.relative_to('/')).read_bytes(),
                         appearance.SDDM_MANAGED)
        packages = root / 'usr/local/share/plasma/look-and-feel'
        self.assertEqual(len(list(packages.glob('*/metadata.json'))), 6)
        self.assertIn('ColorScheme=Callas-blue',
                      (packages / 'org.callasos.glass.blue/contents/defaults').read_text())
        style = root / 'usr/local/share/plasma/desktoptheme/Callas-sunset'
        dialog = (style / 'translucent/dialogs/background.svg').read_text()
        self.assertIn('id="mask-topleft"', dialog)
        self.assertIn('fill-opacity="0.80"', dialog)
        panel = (style / 'translucent/widgets/panel-background.svg').read_text()
        self.assertIn('id="hint-top-margin" width="12" height="6"', panel)
        themes = json.loads((catalog / 'catalog.json').read_text())
        for theme in themes:
            with self.subTest(surface=theme['id']):
                style = style.parent / f"Callas-{theme['id']}"
                for variant in ('', 'translucent', 'opaque', 'solid'):
                    panel = (style / variant / 'widgets/panel-background.svg').read_text()
                    menu = (style / variant / 'dialogs/background.svg').read_text()
                    self.assertIn(f'fill="{theme["panel"]}"', panel)
                    self.assertIn(f'fill="{theme["menu"]}"', menu)
                self.assertEqual(len({theme['panel'], theme['menu'], theme['background']}), 3)
                # The preview of a dragged window lets what is behind it show.
                preview = (style / 'widgets/translucentbackground.svg').read_text()
                self.assertIn(f'fill="{theme["accent"]}" fill-opacity="0.22"', preview)
                self.assertIn(f'fill="{theme["highlight"]}" fill-opacity=".9"', preview)
        icons = root / 'usr/local/share/icons/Callas-sunset'
        original_logo = (stage / 'callas-plasma-icon.png').read_bytes()
        hicolor = root / 'usr/share/icons/hicolor'
        self.assertEqual((hicolor / '256x256/apps/callas-plasma-icon.png').read_bytes(), original_logo)
        self.assertEqual((hicolor / 'scalable/apps/callas-kde-menu.png').read_bytes(),
                         (stage / 'callas-kde-menu.png').read_bytes())
        for theme in appearance.THEMES:
            with self.subTest(theme=theme):
                palette = icons.parent / f'Callas-{theme}'
                self.assertEqual((palette / 'scalable/apps/callas-plasma-icon.png').read_bytes(), original_logo)
                launcher = (palette / 'scalable/apps/org.kde.dolphin.svg').read_bytes()
                plain_folder = (palette / 'scalable/places/folder.svg').read_bytes()
                self.assertEqual(launcher, plain_folder)
                for alias, canonical in (('folder-download', 'folder-downloads'),
                                         ('folder-public', 'folder-publicshare')):
                    places = palette / 'scalable/places'
                    self.assertTrue((places / f'{alias}.svg').exists())
                    self.assertEqual((places / f'{alias}.svg').read_bytes(),
                                     (places / f'{canonical}.svg').read_bytes())
        self.assertIn('#f59e0b', (icons / 'scalable/apps/org.kde.dolphin.svg').read_text())
        self.assertIn('#f59e0b', (icons / 'scalable/places/folder-documents.svg').read_text())
        override = root / 'usr/local/share/applications/org.kde.dolphin.desktop'
        self.assertIn('Exec=/usr/local/libexec/callas-dolphin %u', override.read_text())
        service = (root / 'usr/local/share/dbus-1/services/org.freedesktop.FileManager1.service').read_text()
        self.assertIn('Exec="/usr/local/libexec/callas-dolphin" --daemon', service)
        self.assertNotIn('SystemdService', service)
        hook = (root / appearance.DOLPHIN_CORNERS_HOOK.relative_to('/')).read_text()
        self.assertIn('Target = kwin\n', hook)
        self.assertIn('callas-appearance refresh-dolphin-corners', hook)
        self.assertTrue((root / appearance.DOLPHIN_CORNERS_SOURCE.relative_to('/')).is_file())
        self.assertEqual((root / 'usr/local/libexec/callas-dolphin').stat().st_mode & 0o777, 0o755)
