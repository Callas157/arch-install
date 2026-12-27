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

    OPEN_DKMS = {'nvidia-open-dkms': '620.85.02-1', 'nvidia-utils': '620.85.02-1',
                 'lib32-nvidia-utils': '620.85.02-1', 'nvidia-settings': '620.85.02-1'}

    def test_eac_replaces_dkms_with_the_modules_built_for_each_kernel(self):
        for profile in ('eac', 'eac-setup', 'with-eac'):
            with self.subTest(profile=profile):
                targets = packages.requested_packages(profile, self.OPEN_DKMS, nvidia=True)
                self.assertNotIn('nvidia-open-dkms', targets)
                self.assertLessEqual({'nvidia-open', 'nvidia-open-lts', 'linux-cachyos-eac-nvidia-open',
                                      'nvidia-utils', 'lib32-nvidia-utils', 'nvidia-settings'}, set(targets))
                self.assertEqual('linux-cachyos-nvidia-open' in targets, profile == 'with-eac')
        installed = self.OPEN_DKMS | {'linux-cachyos': '7.3.9-1'}
        self.assertIn('linux-cachyos-nvidia-open', packages.requested_packages('eac', installed, nvidia=True))

    def test_standard_kernel_keeps_dkms(self):
        targets = packages.requested_packages('standard', self.OPEN_DKMS, nvidia=True)
        self.assertFalse(set(targets) & packages.NVIDIA_DRIVERS.keys())
        self.assertNotIn('linux-cachyos-nvidia-open', targets)

    def test_driver_stack_must_be_complete_and_on_one_version(self):
        names = ('nvidia-open', 'nvidia-utils', 'lib32-nvidia-utils')
        stack = {name: ('', '620.85.02-1') for name in names}
        with self.assertRaisesRegex(ValueError, 'completa'):
            packages.driver_targets(stack)
        stack['nvidia-open-lts'] = ('', '1:620.85.02-7')
        self.assertEqual(packages.driver_targets(stack), stack.keys())
        stack['nvidia-open-lts'] = ('', '1:621.10-1')
        with self.assertRaisesRegex(ValueError, 'mesma versão'):
            packages.driver_targets(stack)

    def split(self, *, arch='620.85.02', cachyos='620.85.02', eac='7.4-1'):
        """Names that move and names that wait, with driver 620.85.02 and EAC 7.3 installed."""
        drivers = ('nvidia-open', 'nvidia-open-lts', 'nvidia-utils', 'lib32-nvidia-utils')
        offers = dict.fromkeys(drivers, arch + '-1') | {
            'linux-cachyos-eac': eac, 'linux-cachyos-eac-nvidia-open': eac, 'systemd-boot-cachyos-signed': '264-1'}
        installed = dict.fromkeys(drivers, '620.85.02-1') | {
            'linux-cachyos-eac': '7.3-1', 'linux-cachyos-eac-nvidia-open': '7.3-1', 'systemd-boot-cachyos-signed': '263-1'}
        queries = []

        def output(*args):
            if args[0].endswith('vercmp'):
                new, old = ([int(part) for part in version.replace('-', '.').split('.')] for version in args[1:])
                return str((new > old) - (new < old))
            queries.append(args[-1])
            return f'Depends On      : linux-cachyos-eac={eac}  nvidia-utils={cachyos}  libglvnd\n'

        with patch.object(packages, 'output', side_effect=output):
            targets, waiting = packages.updatable_targets(
                {name: (f'repo/{name}={version}', version) for name, version in offers.items()}, installed)
        # Pacman does not find a package queried together with its version.
        self.assertEqual(queries, ['repo/linux-cachyos-eac-nvidia-open'])
        self.assertIn('systemd-boot-cachyos-signed', targets)
        return 'linux-cachyos-eac' in targets, 'nvidia-utils' in targets and 'linux' not in waiting

    def test_update_moves_each_side_only_with_a_driver_that_serves_both(self):
        self.assertEqual(self.split(), (True, True))
        self.assertEqual(self.split(arch='621.10', cachyos='621.10'), (True, True))
        self.assertEqual(self.split(arch='621.10'), (True, False))
        self.assertEqual(self.split(cachyos='621.10'), (False, True))
        self.assertEqual(self.split(arch='621.10', cachyos='622.10'), (False, False))

    def test_outdated_mirror_makes_only_its_packages_wait(self):
        self.assertEqual(self.split(eac='7.2-1'), (False, True))
        self.assertEqual(self.split(arch='619.10'), (True, False))

    def test_only_the_replaced_driver_may_be_removed(self):
        targets = {name: (f'extra/{name}={version}', version) for name, version in {
            'nvidia-open': '620.85.02-8', 'nvidia-open-lts': '1:620.85.02-7', 'nvidia-utils': '620.85.02-1',
            'lib32-nvidia-utils': '620.85.02-1'}.items()}
        plan = 'extra nvidia-open 620.85.02-8\nextra nvidia-open-lts 1:620.85.02-7\n'
        after = {name: version for name, (_, version) in targets.items()}
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            if argv[0] == '/usr/bin/pacman':
                self.assertEqual(argv[argv.index('--ask') + 1], '4')
                guard = Path(argv[argv.index('--hookdir') + 1]).parent / 'removals.py'
                for name, code in (('nvidia-open-dkms', 0), ('linux-lts', 1)):
                    self.assertEqual(subprocess.call(['python', str(guard)], stdin=self.lines(name),
                                                     stderr=subprocess.DEVNULL), code)

        real = tempfile.TemporaryDirectory
        for current, error in ((after, None), (after | {'nvidia-open-dkms': '620.85.02-1'}, 'não confirmou')):
            with (tempfile.TemporaryDirectory() as tmp,
                  patch.object(packages, 'output', side_effect=lambda *args: plan if '--print' in args else
                               '0' if args[0].endswith('vercmp') else ''),
                  patch.object(packages, 'require_trusted_repo'),
                  patch.object(packages, 'installed_packages', return_value=current),
                  patch.object(packages.tempfile, 'TemporaryDirectory', side_effect=lambda **_: real(dir=tmp)),
                  patch.object(packages.subprocess, 'run', side_effect=run)):
                if error:
                    with self.assertRaisesRegex(ValueError, error):
                        packages.apply_targets(targets, self.OPEN_DKMS)
                else:
                    packages.apply_targets(targets, self.OPEN_DKMS)
                    self.assertEqual(calls[-1][-1], '--record-profile-driver')

    def lines(self, text):
        stream = tempfile.TemporaryFile('w+')
        self.addCleanup(stream.close)
        stream.write(text + '\n')
        stream.seek(0)
        return stream

    def test_fortnite_setup_adds_only_the_signing_tools_to_eac(self):
        eac = set(packages.requested_packages('eac', {}, nvidia=False))
        setup = set(packages.requested_packages('eac-setup', {}, nvidia=False))
        self.assertEqual(setup - eac, {'sbctl', 'systemd-ukify'})
        self.assertNotIn('linux-cachyos', setup)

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

    def test_signature_tools_are_installed_before_the_kernel_that_they_verify(self):
        installed, transactions = {'linux': '7.3-1'}, []

        def apply(targets, present):
            self.assertEqual(present, installed)
            transactions.append(set(targets))
            installed.update({name: version for name, (_, version) in targets.items()})

        with (patch.object(packages.os, 'geteuid', return_value=0),
              patch.object(packages, 'installed_packages', side_effect=lambda: dict(installed)),
              patch.object(packages, 'compatible_repositories', return_value=['cachyos']),
              patch.object(packages, 'has_nvidia', return_value=False),
              patch.object(packages, 'package_target', side_effect=lambda name, _: (f'repo/{name}=1-1', '1-1')),
              patch.object(packages, 'apply_targets', side_effect=apply)):
            packages.install('eac-setup')
            packages.install('eac-setup')
        tools, profile, repeated = transactions
        self.assertLessEqual({'sbsigntools', 'file', 'sbctl', 'systemd-ukify', 'tpm2-tools'}, tools)
        self.assertEqual(profile, {packages.EAC_KERNEL, *packages.EAC_TOOLS})
        self.assertEqual(repeated, profile)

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

    def enable(self, conf, failing=()):
        """Run enable_repository with real files and only the commands replaced."""
        commands = []

        def run(argv, **kwargs):
            commands.append(argv)
            if '--config' in argv:
                config = Path(argv[argv.index('--config') + 1]).read_text()
                self.assertIn('[cachyos]', config)
                self.assertNotIn('[core]', config)
            failed = any(word in argv for word in failing)
            if failed and kwargs.get('check'):
                raise subprocess.CalledProcessError(1, argv)
            return subprocess.CompletedProcess(argv, int(failed))

        real = tempfile.TemporaryDirectory
        with (patch.object(packages.os, 'geteuid', return_value=0),
              patch.object(packages, 'PACMAN_CONF', conf),
              patch.object(packages.tempfile, 'TemporaryDirectory', side_effect=lambda **_: real(dir=conf.parent)),
              patch.object(packages.subprocess, 'run', side_effect=run)):
            packages.enable_repository()
        return commands

    def test_repository_is_added_last_once_and_never_upgrades_arch_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / 'pacman.conf'
            original = '[options]\nHoldPkg = pacman\n\n[core]\nInclude = /etc/pacman.d/mirrorlist\n'
            conf.write_text(original)
            conf.chmod(0o644)
            commands = self.enable(conf)
            text = conf.read_text()
            self.assertTrue(text.startswith(original.rstrip('\n')))
            self.assertLess(text.index('[core]'), text.index('[cachyos]'))
            self.assertIn('Usage = Sync Search Install\n', text)
            self.assertIn('SigLevel = Required', text)
            self.assertEqual(conf.stat().st_mode & 0o777, 0o644)
            self.assertIn(['/usr/bin/pacman-key', '--lsign-key', packages.CACHY_KEY], commands)
            again = self.enable(conf)
            self.assertEqual(conf.read_text(), text)
            self.assertFalse(any('pacman-key' in command[0] for command in again))

    def test_failed_repository_setup_leaves_pacman_untouched(self):
        for failing in ('--recv-keys', '--lsign-key', '-Sy'):
            with self.subTest(failing=failing), tempfile.TemporaryDirectory() as tmp:
                conf = Path(tmp) / 'pacman.conf'
                conf.write_text('[options]\n\n[core]\n')
                with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                    self.enable(conf, failing=(failing,))
                self.assertEqual(conf.read_text(), '[options]\n\n[core]\n')

    def test_existing_administrator_repository_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / 'pacman.conf'
            conf.write_text('[options]\n\n[cachyos-v3]\nInclude = /etc/pacman.d/cachyos-v3-mirrorlist\n')
            before = conf.read_text()
            self.assertEqual(self.enable(conf), [])
            self.assertEqual(conf.read_text(), before)
