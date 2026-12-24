"""Distribution-specific command selection for the standalone KDE Central."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1] / 'central' / 'callas-central-portable.py'
spec = importlib.util.spec_from_file_location('callas_central_portable', SOURCE)
portable = importlib.util.module_from_spec(spec)
spec.loader.exec_module(portable)


class PlatformDetectionTests(unittest.TestCase):
    def test_os_release_is_parsed_as_data_not_shell(self):
        values = portable.parse_os_release('ID="fedora"\nNAME="Fedora KDE"\nBAD=$(touch /tmp/no)\n')
        self.assertEqual(values, {'ID': 'fedora', 'NAME': 'Fedora KDE', 'BAD': '$(touch /tmp/no)'})

    def test_arch_and_cachyos_use_pacman(self):
        for distro_id in ('arch', 'cachyos'):
            with self.subTest(distro_id=distro_id):
                result = portable.platform_from_release({'ID': distro_id})
                self.assertEqual(result['manager'], 'pacman')
                self.assertEqual(result['family'], 'arch')

    def test_fedora_derivatives_use_dnf_unless_atomic(self):
        self.assertEqual(portable.platform_from_release({'ID': 'fedora'})['manager'], 'dnf')
        self.assertEqual(portable.platform_from_release({'ID': 'nobara', 'ID_LIKE': 'fedora'})['manager'], 'dnf')
        bazzite = portable.platform_from_release({'ID': 'bazzite', 'ID_LIKE': 'fedora'})
        self.assertEqual(bazzite['manager'], 'rpm-ostree')
        self.assertTrue(bazzite['immutable'])
        silverblue = portable.platform_from_release({'ID': 'fedora', 'VARIANT_ID': 'silverblue'})
        self.assertEqual(silverblue['manager'], 'rpm-ostree')
        self.assertTrue(silverblue['immutable'])

    def test_other_package_families_are_selected_from_id_like(self):
        self.assertEqual(portable.platform_from_release({'ID': 'neon', 'ID_LIKE': 'ubuntu debian'})['manager'], 'apt')
        self.assertEqual(portable.platform_from_release({'ID': 'tumbleweed', 'ID_LIKE': 'opensuse'})['manager'], 'zypper')

    def test_unsupported_distribution_fails_with_clear_error(self):
        with self.assertRaisesRegex(ValueError, 'distribuição'):
            portable.platform_from_release({'ID': 'unknownlinux'})

    def test_only_plasma_sessions_are_accepted(self):
        self.assertTrue(portable.is_plasma({'XDG_CURRENT_DESKTOP': 'KDE'}))
        self.assertTrue(portable.is_plasma({'XDG_CURRENT_DESKTOP': 'GNOME:KDE'}))
        self.assertTrue(portable.is_plasma({'KDE_FULL_SESSION': 'true'}))
        self.assertFalse(portable.is_plasma({'XDG_CURRENT_DESKTOP': 'GNOME'}))


class PackageCommandTests(unittest.TestCase):
    @staticmethod
    def update_commands_for_test(platform):
        return portable.update_commands(platform)

    def test_package_install_and_removal_match_each_manager(self):
        expected = {
            'pacman': (['pacman', '-S', '--needed', '--noconfirm', 'firefox'],
                       ['pacman', '-R', '--noconfirm', 'firefox']),
            'dnf': (['dnf', 'install', '-y', 'firefox'], ['dnf', 'remove', '--noautoremove', '-y', 'firefox']),
            'rpm-ostree': (['rpm-ostree', 'install', 'firefox'], ['rpm-ostree', 'uninstall', 'firefox']),
            'apt': (['apt-get', 'install', '-y', 'firefox'], ['apt-get', 'remove', '-y', '--no-auto-remove', 'firefox']),
            'zypper': (['zypper', '--non-interactive', 'install', 'firefox'],
                       ['zypper', '--non-interactive', 'remove', '-y', 'firefox']),
        }
        for manager, (install, remove) in expected.items():
            platform = {'manager': manager}
            with self.subTest(manager=manager):
                self.assertEqual(portable.package_command(platform, 'install', 'firefox'), install)
                self.assertEqual(portable.package_command(platform, 'remove', 'firefox'), remove)

    def test_system_update_uses_native_updater(self):
        self.assertEqual(self.update_commands_for_test({'id': 'bazzite', 'manager': 'rpm-ostree'}), [['ujust', 'update']])
        expected = {
            'pacman': [['pacman', '-Syu', '--noconfirm']],
            'dnf': [['dnf', 'upgrade', '--refresh', '-y']],
            'rpm-ostree': [['rpm-ostree', 'upgrade']],
            'apt': [['apt-get', 'update'], ['apt-get', 'upgrade', '-y']],
            'zypper': [['zypper', '--non-interactive', 'refresh'], ['zypper', '--non-interactive', 'update', '-y']],
        }
        for manager, commands in expected.items():
            with self.subTest(manager=manager):
                self.assertEqual(portable.update_commands({'manager': manager}), commands)

    def test_cache_cleanup_uses_safe_native_cache_commands(self):
        expected = {
            'pacman': ['pacman', '-Sc', '--noconfirm'],
            'dnf': ['dnf', 'clean', 'packages'],
            'rpm-ostree': ['rpm-ostree', 'cleanup', '--repomd'],
            'apt': ['apt-get', 'clean'],
            'zypper': ['zypper', 'clean', '--all'],
        }
        for manager, command in expected.items():
            with self.subTest(manager=manager):
                self.assertEqual(portable.cleanup_command({'manager': manager}), command)

    def test_flatpak_update_is_distinct_from_host_update(self):
        self.assertEqual(portable.flatpak_update_command(), ['flatpak', 'update', '--noninteractive', '--assumeyes'])

    def test_package_names_cannot_inject_arguments_or_shell_syntax(self):
        for name in ('--help', 'firefox;reboot', 'foo bar', 'firefox/1'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                portable.package_command({'manager': 'dnf'}, 'install', name)


class SystemReportTests(unittest.TestCase):
    def test_free_space_uses_writable_storage_on_atomic_systems(self):
        free = {'/': 0, '/var': 457 * 1024**3}
        for immutable, expected in ((True, 'Espaço livre em /var: 457 GiB'), (False, 'Espaço livre em /: 0 GiB')):
            platform = {'name': 'Teste', 'manager': 'teste', 'immutable': immutable}
            with self.subTest(immutable=immutable), patch.object(
                portable.shutil, 'disk_usage', side_effect=lambda path: Mock(free=free[path]),
            ), patch.object(portable.shutil, 'which', return_value=None):
                self.assertIn(expected, portable.system_report(platform).splitlines())


class DistributionTests(unittest.TestCase):
    def test_readme_command_points_to_the_standalone_installer(self):
        repository = Path(__file__).resolve().parents[2]
        installer = repository / 'programas-callas-os' / 'central' / 'instalar-central.sh'
        readme = (repository / 'README.md').read_text(encoding='utf-8')
        self.assertTrue(installer.is_file())
        self.assertIn('https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/central/instalar-central.sh', readme)
        self.assertIn(' | bash', readme)
        self.assertTrue(installer.with_name('desinstalar-central.sh').is_file())
        self.assertIn('/programas-callas-os/central/desinstalar-central.sh | bash', readme)
        # Os dois comandos da ISO ficam no README: o curto e o longo. Nenhum sai sem pedido expresso.
        self.assertIn('bash <(curl -sL bit.ly/archcallas157)', readme)
        self.assertIn('bash <(curl -fsSL https://raw.githubusercontent.com/Callas157/arch-install/main/instalar-arch.sh)', readme)
        self.assertNotIn('instalar-claude.sh', readme)

    def test_standalone_installer_is_user_scoped_for_atomic_desktops(self):
        repository = Path(__file__).resolve().parents[2]
        installer = (repository / 'programas-callas-os' / 'central' / 'instalar-central.sh').read_text(encoding='utf-8')
        self.assertIn('XDG_DATA_HOME', installer)
        self.assertIn('applications="$data_home/applications"', installer)
        self.assertIn('icons="$data_home/icons/hicolor/scalable/apps"', installer)
        self.assertNotIn('/usr/share/applications', installer)
        self.assertNotIn('/usr/share/icons', installer)
        self.assertNotIn('sudo install', installer)

    def test_installer_delivers_every_file_it_lists(self):
        repository = Path(__file__).resolve().parents[2]
        installer = (repository / 'programas-callas-os/central/instalar-central.sh').read_text(encoding='utf-8')
        for name, prefix in (('programs', 'programas-callas-os/'), ('resources', ''), ('theme_files', '')):
            files = installer.split(name + '=(\n', 1)[1].split('\n)', 1)[0].split()
            self.assertTrue(files)
            for file in files:
                self.assertTrue((repository / (prefix + file)).is_file(), file)


if __name__ == '__main__':
    unittest.main()
