import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / 'atualizador/callas-cachyos-packages.py'
SPEC = importlib.util.spec_from_file_location('callas_cachyos_packages', MODULE)
packages = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(packages)


class CachyosPackagesTests(unittest.TestCase):
    def test_standard_only_does_not_request_eac_components(self):
        standard = packages.requested_packages('standard', {}, nvidia=False)
        self.assertIn('linux-cachyos-headers', standard)
        self.assertNotIn('linux-cachyos-eac', standard)
        self.assertNotIn('cachyos-eac-signing-key', standard)

    def test_eac_requests_matching_driver_branch_and_external_modules(self):
        installed = {'nvidia-580xx-utils': '580.196.07-1', 'zfs-utils': '2.4-1', 'r8125-dkms': '9.1-1'}
        eac = packages.requested_packages('eac', installed, nvidia=True)
        self.assertIn('linux-cachyos-eac-nvidia-580xx', eac)
        self.assertIn('linux-cachyos-eac-r8125', eac)
        self.assertIn('linux-cachyos-eac-zfs', eac)
        self.assertNotIn('linux-cachyos', eac)
        self.assertNotIn('linux-cachyos-eac-headers', eac)
        self.assertNotIn('nvidia-580xx-utils', eac)

    def test_gpu_without_driver_branch_has_actionable_error(self):
        with self.assertRaisesRegex(ValueError, 'NVIDIA'):
            packages.requested_packages('eac', {}, nvidia=True)

    def test_rejects_unsigned_and_untrusted_repositories(self):
        for own in ('PackageOptional', 'PackageTrustAll', 'PackageNever'):
            with self.subTest(own=own), patch.object(packages, 'output', side_effect=[
                'PackageRequired\nPackageTrustedOnly\nDatabaseOptional\nDatabaseTrustedOnly\n', own,
            ]):
                with self.assertRaisesRegex(ValueError, 'assinaturas'):
                    packages.require_trusted_repo('cachyos')

    def test_dependency_may_not_upgrade_an_installed_driver_or_systemd(self):
        installed = {'nvidia-utils': '610.57.04-1', 'systemd': '262.2-1'}
        for name in installed:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                packages.check_transaction('extra ' + name + ' 999-1', set(), installed)

    def test_refuses_nonofficial_dependency_repository(self):
        with self.assertRaisesRegex(ValueError, 'desconhecido'):
            packages.check_transaction('desconhecido dependency 1-1', set(), {})

    def test_installation_uses_only_approved_targets_without_refreshing_pacman(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(packages.os, 'geteuid', return_value=0):
            requested = ['linux-cachyos-eac']
            resolved = 'cachyos linux-cachyos-eac 7.3-1\nextra libdemo 1-1\n'
            transaction = []

            def run(argv, **kwargs):
                hookdir = Path(argv[argv.index('--hookdir') + 1])
                self.assertIn('00-callas-cachyos-upgrades.hook', {file.name for file in hookdir.iterdir()})
                self.assertIn('00-callas-cachyos-no-remove.hook', {file.name for file in hookdir.iterdir()})
                self.assertEqual(argv[-2:], ['--', 'cachyos/linux-cachyos-eac=7.3-1'])
                self.assertNotIn('-Syu', argv)
                self.assertNotIn('-Sy', argv)
                transaction.append(argv)

            real_mkdtemp = tempfile.TemporaryDirectory
            with (patch.object(packages, 'installed_packages',
                               side_effect=[{}, {'linux-cachyos-eac': '7.3-1', 'libdemo': '1-1'}]),
                  patch.object(packages, 'requested_packages', return_value=requested),
                  patch.object(packages, 'compatible_repositories', return_value=['cachyos']),
                  patch.object(packages, 'package_target', return_value=('cachyos/linux-cachyos-eac=7.3-1', '7.3-1')),
                  patch.object(packages, 'require_trusted_repo'),
                  patch.object(packages, 'output', side_effect=[resolved, '']),
                  patch.object(packages.tempfile, 'TemporaryDirectory',
                               side_effect=lambda **_: real_mkdtemp(dir=tmp)),
                  patch.object(packages.subprocess, 'run', side_effect=run)):
                packages.install('eac')
            self.assertEqual(len(transaction), 1)

    def test_real_hook_rejects_a_new_target_after_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            hookdir = packages.guard_hooks(Path(tmp), {'linux-cachyos-eac'})
            self.assertTrue((hookdir / '00-callas-cachyos-no-remove.hook').is_file())
            script = Path(tmp) / 'guard.py'
            passed = subprocess.run(['python', str(script)], input='linux-cachyos-eac\n',
                                    capture_output=True, text=True)
            rejected = subprocess.run(['python', str(script)], input='linux\n',
                                      capture_output=True, text=True)
            self.assertEqual(passed.returncode, 0)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn('linux', rejected.stderr)
