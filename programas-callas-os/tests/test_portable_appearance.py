"""Glass Collection in the standalone Central: user files only, and a way back."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PROGRAMS = ROOT / 'programas-callas-os'
SNAPSHOT = {'panels': [{'id': 2, 'location': 'top', 'height': 40, 'opacity': 'adaptive', 'floating': False, 'spacer': False,
                        'menus': [{'id': 3, 'icon': 'distro'}]}],
            'desktops': [{'id': 1, 'plugin': 'example.video', 'image': ''}]}
KEYS = {'ColorScheme': 'Vapor', 'Theme': 'breeze-dark', 'name': 'Vapor', 'WallpaperPlugin': 'org.kde.image',
        'Image': 'file:///old.png'}


class PortableAppearanceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.data = self.home / 'data'
        app = self.data / 'callas-central'
        app.mkdir(parents=True)
        (app / 'portable.json').write_text('{}')
        shutil.copy(PROGRAMS / 'atualizador/callas-appearance.py', app)
        environment = patch.dict(os.environ, XDG_DATA_HOME=str(self.data))
        environment.start()
        self.addCleanup(environment.stop)
        spec = importlib.util.spec_from_file_location('portable_appearance', app / 'callas-appearance.py')
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.module.CHANGE_ICONS = '/usr/libexec/plasma-changeicons'
        self.calls = []
        self.config = self.home / 'config'
        self.config.mkdir()
        self.session = self.module.Session(self.config, self.home / 'state', assets=self.module.ASSETS,
                                           data=self.data, run=self.run_command)

    def run_command(self, argv):
        self.calls.append(argv)
        if argv[0] == 'kreadconfig6':
            return KEYS.get(argv[argv.index('--key') + 1], '') + '\n'
        if 'CALLAS_SNAPSHOT' in argv[-1]:
            return repr(('CALLAS_SNAPSHOT:' + json.dumps(SNAPSHOT) + 'CALLAS_APPLIED',)) + '\n'
        return ''

    def provision(self):
        stage = self.home / 'stage'
        stage.mkdir()
        files = [PROGRAMS / 'temas/glass-art.py', ROOT / 'assets/logo/callas-plasma-icon.png',
                 ROOT / 'assets/wallpapers/lockscreen/background.jpg',
                 ROOT / 'assets' / self.module.DARK_GREETER]
        files += [ROOT / 'assets/logo' / name for name in self.module.MENU_ICON_FILES.values()]
        files += [ROOT / 'assets' / self.module.source_wallpaper(theme, 'desktop') for theme in self.module.THEMES]
        for file in files:
            shutil.copy(file, stage)
        self.module.provision_portable(stage)

    def test_collection_is_installed_only_in_the_user_profile(self):
        self.provision()
        catalog = json.loads((self.module.ASSETS / 'catalog.json').read_text())
        self.assertEqual({item['id'] for item in catalog}, set(self.module.THEMES))
        for item in catalog:
            self.assertTrue(Path(item['desktop']).is_file())
            self.assertTrue(item['desktop'].startswith(str(self.data)))
            self.assertTrue((self.data / f"color-schemes/Callas-{item['id']}.colors").is_file())
            self.assertTrue((self.data / f"icons/Callas-{item['id']}/index.theme").is_file())

    def test_restore_returns_to_the_look_before_the_first_theme(self):
        self.provision()
        self.session.apply_portable('blue', colors=True, layout=True, desktop=True, lock=True)
        self.session.apply_portable('crimson', colors=True)
        original = self.session.read()['original']
        self.assertEqual((original['scheme'], original['style'], original['plasma']), ('Vapor', 'Vapor', SNAPSHOT))
        self.calls.clear()
        self.session.restore_portable()
        self.assertIn(['plasma-apply-colorscheme', 'Vapor'], self.calls)
        self.assertIn(['plasma-apply-desktoptheme', 'Vapor'], self.calls)
        self.assertTrue(any('example.video' in call[-1] for call in self.calls))
        self.assertTrue(any(call[0] == 'kwriteconfig6' and call[-1] == 'file:///old.png' for call in self.calls))
        self.assertNotIn('original', self.session.read())
        self.assertNotIn('ExceptionPattern', (self.config / 'breezerc').read_text())

    def plasma_like(self, before):
        """Answer as Plasma does after each script, so a second reading sees the first change."""
        current = json.loads(json.dumps(before))

        def run(argv):
            self.calls.append(argv)
            script = argv[-1]
            if argv[0] == 'kreadconfig6':
                return KEYS.get(argv[argv.index('--key') + 1], '') + '\n'
            if 'CALLAS_SNAPSHOT' in script:
                return repr(('CALLAS_SNAPSHOT:' + json.dumps(current),)) + '\n'
            for name in self.module.MENU_ICON_FILES:
                path = str(self.module.menu_icon_path(name))
                if script.startswith(self.module.MENU_SCRIPT % json.dumps(path)):
                    current['panels'][0]['menus'][0]['icon'] = path
            if self.module.LAYOUT_SCRIPT in script:
                current['panels'][0].update(location='bottom', height=60, opacity='translucent', floating=True)
            return ''
        self.session.run = run
        return current

    def saved_script(self):
        script = next(call[-1] for call in self.calls if 'const saved' in call[-1])
        return json.loads(script.partition('const saved = ')[2].partition(';\nconst central')[0])

    def test_options_change_only_what_was_asked_and_can_be_undone(self):
        self.provision()
        self.plasma_like(SNAPSHOT)
        self.session.apply_options('black', menu_icon='graphite')
        self.assertFalse(any(call[0].startswith('plasma-apply') or call[0] in ('kwriteconfig6', self.module.CHANGE_ICONS)
                             for call in self.calls))
        self.assertFalse(any('panel.height = 60' in call[-1] or 'wallpaperPlugin = ' in call[-1] for call in self.calls))
        self.assertNotIn('active', self.session.read())
        self.assertEqual(set(self.session.read()['options_before']), {'menu_icon'})
        self.session.apply_options('black', menu_icon='bazzite')
        # Repeating the same choice keeps the way back.
        self.session.apply_options('black', menu_icon='bazzite')
        self.calls.clear()
        self.session.restore_options()
        self.assertEqual(self.saved_script(), {'desktops': [], 'panels': [
            {'id': 2, 'menus': [{'id': 3, 'icon': str(self.module.menu_icon_path('graphite'))}]}]})
        self.assertFalse(any(call[0].startswith('plasma-apply') for call in self.calls))
        self.assertNotIn('options_before', self.session.read())
        with self.assertRaises(ValueError):
            self.session.restore_options()

    def test_every_option_is_undone_together(self):
        self.provision()
        self.plasma_like(SNAPSHOT)
        glass = []
        self.session.portable_dolphin = lambda **options: glass.append(options['glass'])
        self.session.apply_options('blue', layout=True, desktop=True, menu_icon='callas', lock=True, dolphin=True)
        self.assertEqual(set(self.session.read()['options_before']),
                         {'layout', 'desktop', 'menu_icon', 'lock', 'dolphin'})
        self.assertTrue(self.session.read()['dolphin_glass'])
        self.calls.clear()
        self.session.restore_options()
        self.assertEqual(self.saved_script(), SNAPSHOT)
        self.assertTrue(any(call[0] == 'kwriteconfig6' and call[-1] == 'file:///old.png' for call in self.calls))
        self.assertEqual(glass, [True, False])
        self.assertFalse(self.session.read()['dolphin_glass'])

    def test_a_theme_replaces_only_the_options_it_changes(self):
        self.provision()
        self.plasma_like(SNAPSHOT)
        self.session.apply_options('blue', layout=True, menu_icon='graphite')
        self.session.apply_portable('crimson', colors=True, layout=True)
        self.assertEqual(set(self.session.read()['options_before']), {'menu_icon'})
        self.session.apply_portable('crimson', colors=True, menu_icon='callas')
        self.assertNotIn('options_before', self.session.read())

    def test_menu_icon_changes_only_when_chosen(self):
        self.provision()
        icon = str(self.module.MENU_ICON)
        self.session.apply_portable('black', colors=True, layout=True)
        self.assertFalse(any(icon in call[-1] for call in self.calls))
        self.assertFalse(any('kickoff' in call[-1] and 'writeConfig' in call[-1] for call in self.calls))
        for name in self.module.MENU_ICON_FILES:
            self.calls.clear()
            self.session.apply_portable('black', colors=True, menu_icon=name)
            path = self.module.menu_icon_path(name)
            self.assertTrue(path.is_file())
            self.assertTrue(any(f'"{path}"' in call[-1] for call in self.calls))
        self.calls.clear()
        self.session.restore_portable()
        restore = next(call[-1] for call in self.calls if 'centralIcons' in call[-1])
        for name in self.module.MENU_ICON_FILES:
            self.assertIn(str(self.module.menu_icon_path(name)), restore)

    def test_black_theme_is_neutral_and_dark(self):
        self.provision()
        text = (self.data / 'color-schemes/Callas-black.colors').read_text()
        for line in text.partition('[Colors:Selection]')[0].splitlines():
            if line.startswith('BackgroundNormal='):
                red, green, blue = map(int, line.partition('=')[2].split(','))
                self.assertTrue(red == green == blue <= 26, line)
        panel = (self.data / 'plasma/desktoptheme/Callas-black/widgets/panel-background.svg').read_text()
        self.assertIn('fill="#2a2a2a" fill-opacity="0.45"', panel)
        panel = (self.data / 'plasma/desktoptheme/Callas-violet/widgets/panel-background.svg').read_text()
        self.assertIn('fill-opacity="0.60"', panel)

    def test_a_new_version_redraws_the_theme_in_use_only_once(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'config'
            config.mkdir()
            (config / 'plasmarc').write_text('[Theme]\nname=Callas-black\n')
            session = self.module.Session(config, Path(folder) / 'state')
            with patch.object(session, 'run') as run, patch.object(self.module.time, 'sleep'):
                session.refresh()
                self.assertFalse(run.called, 'an update that has not finished must wait')
                self.provision()
                session.refresh()
                session.refresh()
            themes = [call.args[0][1] for call in run.call_args_list if call.args[0][0] == 'plasma-apply-desktoptheme']
            self.assertEqual(themes, ['breeze-dark', 'Callas-black'])

    def test_black_folders_are_graphite_and_every_theme_covers_dolphin_titlebar(self):
        self.provision()
        for theme in self.module.THEMES:
            icons = self.data / f'icons/Callas-{theme}/scalable'
            self.assertEqual((icons / 'apps/system-file-manager.svg').read_bytes(),
                             (icons / 'apps/org.kde.dolphin.svg').read_bytes())
            for name in ('apps/org.kde.dolphin.svg', 'places/folder.svg', 'places/folder-music.svg'):
                self.assertEqual('#525252' in (icons / name).read_text(), theme == 'black')

    def test_cached_icons_are_dropped_between_two_callas_themes(self):
        self.provision()
        for current, expected in (('breeze-dark', ['Callas-black']), ('Callas-black', ['breeze-dark', 'Callas-black']),
                                  ('Callas-blue', ['breeze-dark', 'Callas-black'])):
            (self.config / 'kdeglobals').write_text(f'[Icons]\nTheme={current}\n')
            self.calls.clear()
            self.session.apply_portable('black', colors=True)
            self.assertEqual([call[1] for call in self.calls if call[0] == self.module.CHANGE_ICONS], expected)
            signals = [call[call.index('--signal') + 1].rpartition('.')[2] for call in self.calls if '--signal' in call]
            self.assertEqual(signals[-7:], ['notifyChange'] + ['iconChanged'] * 6)

    def test_nothing_changes_when_the_current_look_cannot_be_recorded(self):
        self.provision()
        self.session.run = lambda argv: self.calls.append(argv) or ''
        with self.assertRaises(ValueError):
            self.session.apply_portable('blue', colors=True, layout=True)
        self.assertFalse(any(call[0].startswith('plasma-apply') for call in self.calls))

    def test_startup_never_themes_another_distribution_by_itself(self):
        self.session.startup_when_ready('boot-1')
        self.assertFalse(any(call[0].startswith('plasma-apply') for call in self.calls))

    def test_personal_dolphin_shortcut_is_preserved(self):
        entry = self.data / 'applications/org.kde.dolphin.desktop'
        entry.parent.mkdir(parents=True)
        entry.write_text('[Desktop Entry]\nExec=dolphin --personal\n')
        self.session.portable_dolphin(glass=True)
        self.session.portable_dolphin(glass=False)
        self.assertIn('--personal', entry.read_text())

    def test_corners_are_loaded_whenever_kwin_does_not_have_them(self):
        effect = self.data / 'callas-moldura-2.so'
        effect.parent.mkdir(parents=True, exist_ok=True)
        effect.write_bytes(b'')
        config = self.session.config
        config.mkdir(parents=True, exist_ok=True)
        for loaded, setting, expected in (('false', '', ['isEffectLoaded', 'unloadEffect', 'unloadEffect', 'loadEffect']),
                                          ('true', '', ['isEffectLoaded']),
                                          ('false', '[Plugins]\ncallas-moldura-2Enabled=false\n', []),
                                          ('false', '[Plugins]\ncallas-molduraEnabled=false\n', []),
                                          ('false', '[Plugins]\ncallas-cantosEnabled=false\n', [])):
            (config / 'kwinrc').write_text(setting)
            with self.subTest(loaded=loaded, setting=setting), patch.object(self.module, 'PORTABLE', False), \
                    patch.object(self.module, 'DOLPHIN_CORNERS', effect), \
                    patch.object(self.session, 'run', side_effect=lambda argv: f'({loaded},)' if 'isEffect' in argv[-2]
                                 else '(true,)') as run:
                self.session.load_corners()
                self.assertEqual([call.args[0][-2].rpartition('.')[2] for call in run.call_args_list], expected)

    def test_floating_dock_gets_its_room_once(self):
        shaped = {'id': 2, 'location': 'bottom', 'height': 60, 'opacity': 'translucent', 'floating': True,
                  'hiding': 'none', 'spacer': False, 'menus': []}
        for ready, spacer, changes in ((False, False, 0), (True, False, 1), (True, True, 0)):
            with self.subTest(ready=ready, spacer=spacer), \
                    patch.object(self.module, 'dock_spacer_ready', return_value=ready), \
                    patch.object(self.module, 'plasma_reply',
                                 return_value={'panels': [{**shaped, 'spacer': spacer}], 'desktops': []}), \
                    patch.object(self.session, 'record_original'), patch.object(self.session, '_apply') as applied:
                self.session.apply_options('blue', layout=True)
                self.assertEqual(applied.call_count, changes)
        self.assertIs(self.session.read()['options_before']['layout'][0]['spacer'], False)

    def test_personal_folder_service_is_preserved(self):
        service = self.data / 'dbus-1/services/org.freedesktop.FileManager1.service'
        self.module.dolphin_service(service)
        self.assertIn('--daemon', service.read_text())
        self.module.dolphin_service(service, glass=False)
        self.assertFalse(service.exists())
        service.write_text('[D-BUS Service]\nExec=/usr/bin/nautilus\n')
        self.module.dolphin_service(service)
        self.module.dolphin_service(service, glass=False)
        self.assertIn('nautilus', service.read_text())

    def test_dolphin_glass_choice_is_remembered_until_restored(self):
        self.provision()
        glass = []
        self.session.portable_dolphin = lambda **options: glass.append(options['glass'])
        self.session.apply_portable('blue', colors=True, dolphin=False)
        self.session.apply_portable('crimson', colors=True)
        self.session.apply_portable('crimson', colors=True, dolphin=True)
        self.assertEqual(glass, [False, False, True])
        self.assertTrue(self.session.read()['dolphin_glass'])
        self.session.restore_portable()
        self.assertEqual(glass[-1], False)
        self.assertNotIn('dolphin_glass', self.session.read())


if __name__ == '__main__':
    unittest.main()
