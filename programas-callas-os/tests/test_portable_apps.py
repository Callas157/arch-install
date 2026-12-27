"""Application sources of the standalone Central, without touching real packages."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('portable_apps', ROOT / 'central/callas-portable-apps.py')
apps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apps)

ARCH = {'family': 'arch', 'manager': 'pacman', 'immutable': False}
BAZZITE = {'family': 'fedora', 'manager': 'rpm-ostree', 'immutable': True}
FEDORA = {'family': 'fedora', 'manager': 'dnf', 'immutable': False}
ENTRIES = {entry['name']: entry for entry in
           json.loads((ROOT / 'atualizador/callas-apps.json').read_text())['defaults']}
with patch.object(apps, 'CATALOG', ROOT / 'atualizador/callas-apps.json'):
    SOURCES = apps.catalog()[1]


def choose(name, platform, native=(), flatpaks=(), **options):
    return apps.choose(ENTRIES[name], SOURCES[name], platform, native, flatpaks, **options)


class SourceTests(unittest.TestCase):
    def test_every_default_application_has_a_source_entry(self):
        self.assertEqual(set(SOURCES), {name for name, entry in ENTRIES.items() if entry['source'] != 'plasmoid'})
        for source in SOURCES.values():
            if 'flatpak' in source:
                self.assertRegex(source['flatpak'], apps.FLATPAK_ID)

    def test_arch_prefers_native_and_uses_flatpak_for_aur_only_programs(self):
        self.assertEqual(choose('okular', ARCH), ('native', 'okular', False))
        self.assertEqual(choose('spotify', ARCH), ('flatpak', 'com.spotify.Client', False))
        self.assertEqual(choose('spotify', ARCH, repository={'spotify'}), ('native', 'spotify', False))

    def test_aur_is_used_only_with_a_helper_and_keeps_its_updates(self):
        self.assertEqual(choose('spotify', ARCH, aur=True), ('aur', 'spotify', False))
        # Oversteer: AUR on Arch, Flathub on Bazzite and Fedora.
        self.assertEqual(choose('oversteer', ARCH, aur=True), ('aur', 'oversteer', False))
        for system in (BAZZITE, FEDORA):
            self.assertEqual(choose('oversteer', system), ('flatpak', 'io.github.berarma.Oversteer', False))
        self.assertEqual(choose('epic-games-launcher-bin', ARCH, repository={'epic-games-launcher-bin'}, aur=True),
                         ('native', 'epic-games-launcher-bin', False))
        self.assertEqual(choose('spotify', ARCH, native={'spotify': '1'}, foreign=['spotify'], aur=True),
                         ('aur', 'spotify', True))
        self.assertEqual(choose('spotify', ARCH, native={'spotify': '1'}, aur=True), ('native', 'spotify', True))

    def test_atomic_systems_offer_flatpak_and_hide_the_rest(self):
        self.assertEqual(choose('okular', BAZZITE), ('flatpak', 'org.kde.okular', False))
        self.assertIsNone(choose('gnome-disk-utility', BAZZITE))
        self.assertIsNone(choose('okular', BAZZITE, flatpak=False))

    def test_installed_version_always_wins(self):
        self.assertEqual(choose('steam', BAZZITE, native={'steam': '1'}), ('native', 'steam', True))
        self.assertEqual(choose('okular', ARCH, flatpaks={'org.kde.okular': {}}), ('flatpak', 'org.kde.okular', True))

    def test_programs_from_extra_repositories_are_not_offered_as_native(self):
        self.assertIsNone(choose('steam', FEDORA, flatpak=False))
        self.assertEqual(choose('gnome-disk-utility', FEDORA), ('native', 'gnome-disk-utility', False))

    def versions(self, name, platform, **options):
        return apps.versions(ENTRIES[name], SOURCES[name], platform, **options)

    def test_both_versions_are_offered_only_where_they_exist(self):
        mission, flatpak = 'mission-center', ('flatpak', 'io.missioncenter.MissionCenter')
        self.assertEqual(self.versions(mission, ARCH), [('native', mission), flatpak])
        self.assertEqual(self.versions(mission, BAZZITE), [flatpak])
        # Fedora does not have it, unless a repository enabled by the person does.
        self.assertEqual(self.versions(mission, FEDORA), [flatpak])
        self.assertEqual(self.versions(mission, FEDORA, offered={'okular'}), [flatpak])
        self.assertEqual(self.versions(mission, FEDORA, offered={mission}), [flatpak, ('native', mission)])
        self.assertEqual(self.versions('okular', FEDORA), [('flatpak', 'org.kde.okular'), ('native', 'okular')])
        self.assertEqual(self.versions('spotify', ARCH, aur=True), [('aur', 'spotify'), ('flatpak', 'com.spotify.Client')])

    def test_flatpak_programs_keep_their_recommendation_on_arch(self):
        bazaar = 'io.github.kolunmi.Bazaar'
        self.assertEqual(self.versions(bazaar, ARCH, repository={'bazaar'}, aur=True),
                         [('flatpak', bazaar), ('native', 'bazaar')])
        # Not in this repository, and the AUR does not have it either.
        self.assertEqual(self.versions(bazaar, ARCH, aur=True), [('flatpak', bazaar)])
        self.assertEqual(self.versions('com.vysp3r.ProtonPlus', ARCH, aur=True)[1], ('aur', 'protonplus'))

    def test_repositories_answer_which_packages_exist(self):
        policy = ('okular:\n  Installed: (none)\n  Candidate: 4:25\n  Version table:\nsteam:\n  Installed: (none)\n'
                  '  Candidate: (none)\nsteam-installer:\n  Installed: (none)\n  Candidate: 1:1\n')
        xml = '<solvable status="not-installed" name="okular" kind="package"/>'
        names = ['okular', 'steam', 'steam-installer']
        with patch.object(apps, 'query', side_effect=[policy, '']):
            self.assertEqual(apps.offered_packages('apt', names), {'okular'})
        with patch.object(apps, 'query', side_effect=[policy, 'i386\n']):
            self.assertEqual(apps.offered_packages('apt', names), {'okular', 'steam-installer'})
        with patch.object(apps, 'query', return_value='okular\n'):
            self.assertEqual(apps.offered_packages('dnf', names), {'okular'})
        with patch.object(apps, 'query', return_value=xml):
            self.assertEqual(apps.offered_packages('zypper', names), {'okular'})
        with patch.object(apps, 'query', return_value=''):
            self.assertIsNone(apps.offered_packages('dnf', names))

    def test_the_picked_version_is_the_one_installed(self):
        options = [dict(id='native:okular', source='native', name='okular', missing=[]),
                   dict(id='flatpak:org.kde.okular', source='flatpak', name='org.kde.okular', missing=[])]
        row = dict(options[0], title='Okular', installed=False, options=options)
        with patch.object(apps, 'rows', return_value=[row]), patch.object(apps, 'run') as run, \
                patch.object(apps, 'flathub_scope', return_value='system'), \
                patch.object(apps, 'native_transaction') as native:
            apps.install(['flatpak:org.kde.okular'])
            self.assertEqual(run.call_args.args[0][-1], 'org.kde.okular')
            native.assert_not_called()
            apps.install(['native:okular'])
            native.assert_called_once_with('install', 'okular')

    def test_unknown_selection_never_starts_an_installation(self):
        with patch.object(apps, 'rows', return_value=[]), patch.object(apps, 'run') as run:
            with self.assertRaises(ValueError):
                apps.install(['native:linux'])
            with self.assertRaises(ValueError):
                apps.update(['native:linux'])
        run.assert_not_called()

    def test_removal_and_update_follow_the_distribution(self):
        self.assertTrue(apps.removal('native', 'steam', BAZZITE, {})['blocked'])
        self.assertEqual(apps.removal('native', 'okular', FEDORA, {})['id'], 'okular')
        self.assertFalse(apps.removal('native', 'okular', ARCH, {})['blocked'])
        installed = {'org.kde.okular': {'scope': 'user', 'ref': 'org.kde.okular/x86_64/stable'}}
        removal = apps.removal('flatpak', 'org.kde.okular', BAZZITE, installed)
        self.assertEqual((removal['kind'], removal['id'], removal['blocked']),
                         ('flatpak-user', 'app/org.kde.okular/x86_64/stable', False))
        self.assertEqual([apps.updatable('native', platform) for platform in (FEDORA, ARCH, BAZZITE)], [True, False, False])
        self.assertTrue(apps.updatable('flatpak', BAZZITE) and apps.updatable('aur', ARCH))

    def test_one_failed_update_does_not_stop_the_others(self):
        rows = [dict(id='flatpak:' + name, name=name, title=name, source='flatpak', installed=True, updatable=True)
                for name in ('a.b.C', 'd.e.F')]
        with patch.object(apps, 'rows', return_value=rows), \
                patch.object(apps, 'run', side_effect=[RuntimeError('sem rede'), None]) as run:
            with self.assertRaisesRegex(RuntimeError, r'atualizados: a\.b\.C$'):
                apps.update([row['id'] for row in rows])
        self.assertEqual(run.call_count, 2)

    def test_native_packages_are_never_changed_in_an_atomic_image(self):
        class Portable:
            host_platform = staticmethod(lambda: BAZZITE)
        with patch.object(apps, 'module', return_value=Portable), patch.object(apps, 'run') as run:
            with self.assertRaises(ValueError):
                apps.native_transaction('remove', 'steam')
        run.assert_not_called()

    def brave_rows(self, *, native=(), booted=(), waiting=None):
        layer = [{'booted': True, 'requested-packages': list(booted)}]
        if waiting is not None:
            layer.insert(0, {'booted': False, 'staged': True, 'requested-packages': list(waiting)})
        class Portable:
            host_platform = staticmethod(lambda: BAZZITE)
        class Extras:
            missing = staticmethod(lambda platform, *keys: [])
        modules = {'callas-central-portable': Portable, 'callas-extras': Extras}
        entry, source = ENTRIES['brave-origin-bin'], {'brave-origin-bin': SOURCES['brave-origin-bin']}
        with patch.object(apps, 'module', side_effect=modules.get), \
                patch.object(apps, 'catalog', return_value=([entry], source)), \
                patch.object(apps, 'native_inventory', return_value=dict.fromkeys(native, '1.101.68')), \
                patch.object(apps, 'flatpak_inventory', return_value={}), \
                patch.object(apps, 'query', return_value=json.dumps({'deployments': layer})):
            return apps.rows()

    def test_brave_origin_is_offered_everywhere_from_the_official_repository(self):
        for system in (BAZZITE, FEDORA, {'family': 'debian', 'manager': 'apt', 'immutable': False},
                       {'family': 'opensuse', 'manager': 'zypper', 'immutable': False}):
            with patch.object(apps.machine, 'machine', return_value='x86_64'):
                self.assertEqual(choose('brave-origin-bin', system), ('native', 'brave-origin', False))
            with patch.object(apps.machine, 'machine', return_value='riscv64'):
                self.assertIsNone(choose('brave-origin-bin', system))
        self.assertEqual(choose('brave-origin-bin', ARCH, aur=True), ('aur', 'brave-origin-bin', False))

    def test_brave_origin_on_an_atomic_system_waits_for_the_restart(self):
        [row] = self.brave_rows()
        self.assertFalse(row['installed'] or row.get('pending'))
        self.assertIn('reiniciar', row['notice'])
        [row] = self.brave_rows(waiting=['brave-origin'])
        self.assertEqual((row['installed'], row['pending'], row['removal']['blocked']), (False, 'install', False))
        [row] = self.brave_rows(native=['brave-origin'], booted=['brave-origin'])
        self.assertTrue(row['installed'] and not row['updatable'] and not row['removal']['blocked'])
        self.assertNotIn('pending', row)
        [row] = self.brave_rows(native=['brave-origin'], booted=['brave-origin'], waiting=[])
        self.assertEqual(row['pending'], 'remove')

    def test_only_the_added_package_changes_an_atomic_system(self):
        class Portable:
            host_platform = staticmethod(lambda: BAZZITE)
            package_command = staticmethod(lambda platform, action, name: ['rpm-ostree', action, name])
        with patch.object(apps, 'module', return_value=Portable), patch.object(apps, 'run') as run:
            apps.native_transaction('install', 'brave-origin')
            self.assertEqual(run.call_args.args[0][3:], ['rpm-ostree', 'install', 'brave-origin', '--idempotent', '--assumeyes'])
            run.reset_mock()
            with self.assertRaises(ValueError):
                apps.native_transaction('remove', 'steam')
        run.assert_not_called()

    def test_failed_installation_takes_back_only_the_repository_it_added(self):
        for added in (['/etc/yum.repos.d/brave-browser.repo'], []):
            with patch.object(apps, 'add_brave_repository', return_value=added), \
                    patch.object(apps, 'native_transaction', side_effect=RuntimeError('sem rede')), \
                    patch.object(apps.subprocess, 'run') as run:
                with self.assertRaises(RuntimeError):
                    apps.install_from_vendor('brave-origin', BAZZITE)
            self.assertEqual([call.args[0][-1] for call in run.call_args_list], added)

    def test_existing_repository_is_kept_and_a_disabled_one_does_not_count(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(apps.has_repository(folder, apps.BRAVE_RPM))
            file = Path(folder) / 'brave.repo'
            file.write_text(apps.BRAVE_REPO)
            self.assertTrue(apps.has_repository(folder, apps.BRAVE_RPM))
            file.write_text(apps.BRAVE_REPO.replace('enabled=1', 'enabled=0'))
            self.assertFalse(apps.has_repository(folder, apps.BRAVE_RPM))

    def test_primary_monitor_requires_the_confirmed_screens(self):
        screens = [{'name': 'DP-1', 'id': 1, 'priority': 1}, {'name': 'HDMI-A-1', 'id': 2, 'priority': 2}]
        with patch.object(apps, 'monitors', return_value=screens), patch.object(apps, 'query') as query:
            with self.assertRaises(RuntimeError):
                apps.set_primary('HDMI-A-1', ['DP-1'])
        query.assert_not_called()

    def test_primary_monitor_waits_for_kde_to_finish(self):
        screens = [{'name': 'DP-1', 'id': 1, 'priority': 1}, {'name': 'HDMI-A-1', 'id': 2, 'priority': 2}]
        done = [dict(screens[0], priority=2), dict(screens[1], priority=1)]
        with patch.object(apps, 'monitors', side_effect=[screens, screens, screens, done]), \
                patch.object(apps, 'query'), patch.object(apps.time, 'sleep') as sleep:
            apps.set_primary('HDMI-A-1', ['DP-1', 'HDMI-A-1'])
        self.assertEqual(sleep.call_count, 2)
        with patch.object(apps, 'monitors', return_value=screens), patch.object(apps, 'query'), \
                patch.object(apps.time, 'sleep'), self.assertRaises(RuntimeError):
            apps.set_primary('HDMI-A-1', ['DP-1', 'HDMI-A-1'])


if __name__ == '__main__':
    unittest.main()
