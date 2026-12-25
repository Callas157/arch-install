"""Distribution-specific command selection for the standalone KDE Central."""
import contextlib
import importlib.util
import io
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


class CleanTests(unittest.TestCase):
    PLATFORM = {'family': 'fedora', 'manager': 'rpm-ostree', 'immutable': True}

    def clean(self, free, code=0, flatpak=0, left=('org.a.Platform/x86_64/1',)):
        output = io.StringIO()
        commands = []
        lists = [{'org.a.Platform/x86_64/1', 'org.old.Platform/x86_64/1'}, set(left)]

        def references(*command):
            return {'org.gl.nvidia/x86_64/1.4'} if command[0] == 'pin' else lists.pop(0)

        def run(command, **options):
            commands.append(command)
            return Mock(returncode=flatpak, stdout='pinned and won\'t be removed', stderr='')
        with patch.object(portable, 'execute', side_effect=lambda batch: commands.extend(batch) or code), \
                patch.object(portable, 'flatpak_references', side_effect=references), \
                patch.object(portable.subprocess, 'run', side_effect=run), \
                patch.object(portable.shutil, 'which', return_value='/usr/bin/flatpak'), \
                patch.object(portable.shutil, 'disk_usage', side_effect=[Mock(free=value * 1024**2) for value in free]), \
                patch.object(portable.os, 'sync'), contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            result = portable.clean_system(self.PLATFORM)
        return result, output.getvalue(), commands

    def test_says_what_was_cleaned_and_what_stayed(self):
        code, output, commands = self.clean((0, 1024, 1536, 1536))
        self.assertEqual(code, 0)
        self.assertIn('Pacotes baixados e temporários do sistema: cerca de 1,0 GiB', output)
        self.assertIn('Componentes Flatpak sem uso: 1 (org.old.Platform), cerca de 512 MiB', output)
        self.assertIn('1 componentes Flatpak protegidos', output)
        self.assertIn('Limpeza segura concluída. Espaço liberado: cerca de 1,5 GiB.', output)
        # The English list of what stays once looked like a list of removals.
        self.assertNotIn('pinned', output)
        self.assertEqual(commands, [['sudo', '-A', '--', 'rpm-ostree', 'cleanup', '--base', '--repomd'],
                                    ['flatpak', 'uninstall', '--unused', '--noninteractive', '--assumeyes']])

    def test_nothing_to_remove_and_failure_are_different(self):
        both = ('org.a.Platform/x86_64/1', 'org.old.Platform/x86_64/1')
        output = self.clean((10, 10, 10, 10), left=both)[1]
        self.assertIn('já estava limpo', output)
        self.assertIn('Componentes Flatpak sem uso: nenhum', output)
        code, output, commands = self.clean((10, 10, 10, 10), code=1, left=both)
        self.assertEqual((code, len(commands)), (1, 2))
        self.assertIn('Não foi possível limpar o cache de pacotes', output)
        self.assertNotIn('concluída', output)


class CancelTests(unittest.TestCase):
    def test_cancelling_the_system_update_stops_the_service_that_does_the_work(self):
        bazzite = {'id': 'bazzite', 'manager': 'rpm-ostree', 'immutable': True}
        output = io.StringIO()
        with patch.object(portable, 'host_platform', return_value=bazzite), \
                patch.object(portable, 'execute', side_effect=KeyboardInterrupt), \
                patch.object(portable.os, 'geteuid', return_value=0), \
                patch.object(portable.subprocess, 'run') as run, contextlib.redirect_stdout(output):
            self.assertEqual(portable.main(['--update']), 130)
        self.assertEqual([call.args[0] for call in run.call_args_list],
                         [['systemctl', 'stop', 'uupd-manual.service'], ['rpm-ostree', 'cancel']])
        self.assertIn('Operação cancelada', output.getvalue())

    def test_cancelling_never_touches_the_system_elsewhere(self):
        for platform, root in (({'id': 'arch', 'immutable': False}, 0), ({'id': 'bazzite', 'immutable': True}, 1000)):
            with patch.object(portable.os, 'geteuid', return_value=root), patch.object(portable.subprocess, 'run') as run:
                portable.stop_update(platform)
                run.assert_not_called()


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
            'rpm-ostree': ['rpm-ostree', 'cleanup', '--base', '--repomd'],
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
