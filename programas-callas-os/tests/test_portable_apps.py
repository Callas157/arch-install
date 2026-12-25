"""Application sources of the standalone Central, without touching real packages."""
import importlib.util
import json
from pathlib import Path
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
SOURCES = json.loads((ROOT / 'central/callas-portable-apps.json').read_text())['applications']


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
        self.assertIsNone(choose('brave-origin-bin', BAZZITE))
        self.assertIsNone(choose('okular', BAZZITE, flatpak=False))

    def test_installed_version_always_wins(self):
        self.assertEqual(choose('steam', BAZZITE, native={'steam': '1'}), ('native', 'steam', True))
        self.assertEqual(choose('okular', ARCH, flatpaks={'org.kde.okular': {}}), ('flatpak', 'org.kde.okular', True))

    def test_programs_from_extra_repositories_are_not_offered_as_native(self):
        self.assertIsNone(choose('steam', FEDORA, flatpak=False))
        self.assertEqual(choose('gnome-disk-utility', FEDORA), ('native', 'gnome-disk-utility', False))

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

    def test_primary_monitor_requires_the_confirmed_screens(self):
        screens = [{'name': 'DP-1', 'id': 1, 'priority': 1}, {'name': 'HDMI-A-1', 'id': 2, 'priority': 2}]
        with patch.object(apps, 'monitors', return_value=screens), patch.object(apps, 'query') as query:
            with self.assertRaises(RuntimeError):
                apps.set_primary('HDMI-A-1', ['DP-1'])
        query.assert_not_called()


if __name__ == '__main__':
    unittest.main()
