"""PreTransaction policy: no installed kernel replacement without prior build."""
import importlib.util
import contextlib
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import types
import unittest
from unittest.mock import patch

FILE = Path(__file__).resolve().parents[1] / 'atualizador/callas-kernel-policy.py'


class KernelPolicyTests(unittest.TestCase):
    def load(self):
        self.assertTrue(FILE.exists(), 'Kernel PreTransaction policy is missing')
        spec = importlib.util.spec_from_file_location('kernel_policy', FILE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.WORK_DIRECTORY = Path(tempfile.gettempdir())
        return module

    def test_kernel_catalog_requires_signed_matching_headers(self):
        policy = self.load()
        with patch.object(policy, 'package_index', side_effect=[
                {'7.3.5.arch1-1': 'new', '7.2.15.arch1-1': 'old'},
                {'7.2.15.arch1-1': 'headers'}]):
            self.assertEqual(policy.kernel_catalog(), {
                '7.2.15.arch1-1': {'linux': 'old', 'linux-headers': 'headers'}})

    def test_kernel_selection_rejects_unrelated_targets_before_build(self):
        policy = self.load()
        with patch.object(policy, 'verify_candidate') as build:
            with self.assertRaisesRegex(RuntimeError, 'linux e linux-headers'):
                policy.kernel_preflight(['linux', 'linux-headers', 'linux-lts'],
                                        '7.2.15.arch1-1', Path('/unused'))
            build.assert_not_called()

    def test_kernel_selection_uses_installed_driver_even_with_stale_record(self):
        policy = self.load()
        version = '7.2.15.arch1-1'
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            for package in policy.PRIMARY_PAIR:
                (work / f'{package}.pkg.tar.zst').touch()
            marker = work / 'version'
            marker.write_text('595.71.05\n')
            driver = {'nvidia-open-dkms': '2:610.57.04-1', 'nvidia-utils': '610.57.04-2',
                      'lib32-nvidia-utils': '1:610.57.04-3'}
            with patch.object(policy, 'command', side_effect=lambda args: f'{args[-1].name.split(".pkg")[0]} {version}'), \
                    patch.object(policy, 'VERSION_FILE', marker), \
                    patch.object(policy, 'installed_driver', return_value=driver), \
                    patch.object(policy, 'verify_candidate') as build:
                policy.kernel_preflight(policy.PRIMARY_PAIR, version, work)
                self.assertEqual(build.call_args.args[:2], ('linux', '610.57.04'))
                self.assertEqual(marker.read_text(), '595.71.05\n')

    PREBUILT = {'nvidia-open': '620.85.02-8', 'nvidia-open-lts': '1:620.85.02-7',
                'nvidia-utils': '620.85.02-1', 'lib32-nvidia-utils': '620.85.02-1'}

    def test_modules_built_for_each_kernel_are_a_complete_driver(self):
        policy = self.load()
        with patch.object(policy, 'installed_packages', return_value=dict(self.PREBUILT)):
            self.assertEqual(policy.coherent_driver_version(policy.installed_driver()), '620.85.02')
        for change in ({'nvidia-open-dkms': '620.85.02-1'}, {'nvidia-open-lts': None}):
            stack = {name: version for name, version in (self.PREBUILT | change).items() if version}
            with self.subTest(change=change), patch.object(policy, 'installed_packages', return_value=stack):
                with self.assertRaises(RuntimeError):
                    policy.installed_driver()

    def test_manual_choices_are_refused_while_the_modules_follow_the_kernels(self):
        policy = self.load()
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            for package in policy.PRIMARY_PAIR:
                (work / f'{package}.pkg.tar.zst').touch()
            version = '7.2.15.arch1-1'
            with patch.object(policy, 'command', side_effect=lambda args: f'{args[-1].name.split(".pkg")[0]} {version}'), \
                    patch.object(policy, 'installed_driver', return_value=dict(self.PREBUILT)):
                with self.assertRaisesRegex(RuntimeError, 'Atualizar sistema'):
                    policy.kernel_preflight(policy.PRIMARY_PAIR, version, work)

    def test_module_package_built_for_another_kernel_stops_the_transaction(self):
        policy = self.load()
        packages = policy.profile_packages()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = root / 'modules/7.4.0-arch1-1'
            base.mkdir(parents=True)
            (base / 'pkgbase').write_text('linux\n')

            def run(args):
                if '-xf' in args:
                    target = Path(args[args.index('-C') + 1]) / 'usr/lib/modules/7.3.11-arch1-2/extramodules'
                    target.mkdir(parents=True)
                    for name in ('nvidia', 'nvidia-modeset', 'nvidia-uvm', 'nvidia-drm'):
                        (target / (name + '.ko.zst')).touch()
                    return ''
                return '620.85.02' if 'version' in args else args[-1].parts[-3] + ' SMP'

            with patch.object(policy, 'command', side_effect=run), patch.object(policy, 'MODULES', root / 'modules'):
                verify = lambda: policy.verify_prebuilt_modules({'nvidia-open'}, {'linux': '7'}, lambda name: name,
                                                                '620.85.02', work, packages)
                work = root / 'mismatch'
                work.mkdir()
                with self.assertRaisesRegex(RuntimeError, 'não acompanha linux 7.4.0-arch1-1'):
                    verify()
                base.rename(root / 'modules/7.3.11-arch1-2')
                work = root / 'match'
                work.mkdir()
                verify()

    def test_read_only_nvidia_check_ignores_leftover_record_without_a_driver(self):
        policy = self.load()
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp) / 'version'
            marker.write_text('610.57.04\n')
            with patch.object(policy, 'VERSION_FILE', marker), \
                    patch.object(policy, 'installed_driver', return_value={}), \
                    patch.object(policy, 'modules_coherent') as modules, \
                    patch.object(policy.os, 'geteuid', return_value=0), \
                    patch.object(policy.sys, 'argv', ['policy', '--nvidia-check-installed']):
                self.assertEqual(policy.main(), 0)
            modules.assert_not_called()
            self.assertEqual(marker.read_text(), '610.57.04\n')

    def test_read_only_nvidia_check_fails_if_modules_are_missing(self):
        policy = self.load()
        packages = dict.fromkeys(policy.DRIVER, '610.57.04-1')
        with patch.object(policy, 'installed_driver', return_value=packages), \
                patch.object(policy, 'modules_coherent', return_value=False), \
                patch.object(policy.os, 'geteuid', return_value=0), \
                patch.object(policy.sys, 'argv', ['policy', '--nvidia-check-installed']):
            with self.assertRaisesRegex(RuntimeError, 'Reparar versão instalada'):
                policy.main()

    def test_read_only_nvidia_version_rejects_inconsistent_packages(self):
        policy = self.load()
        packages = {'nvidia-open-dkms': '610.57.04-1', 'nvidia-utils': '610.57.04-1',
                    'lib32-nvidia-utils': '595.71.05-1'}
        with patch.object(policy, 'installed_driver', return_value=packages), \
                patch.object(policy.os, 'geteuid', return_value=0), \
                patch.object(policy.sys, 'argv', ['policy', '--nvidia-installed-version']):
            with self.assertRaisesRegex(RuntimeError, 'versões diferentes'):
                policy.main()

    def test_leftover_legacy_hooks_are_inert_in_direct_pacman(self):
        policy = self.load()
        for args in ([], ['--remove']):
            with self.subTest(args=args), patch.dict(policy.os.environ, {}, clear=True), \
                 patch.object(policy.os, 'geteuid', return_value=0), \
                 patch.object(policy.sys, 'argv', ['policy', *args]), \
                 patch.object(policy.sys, 'stdin', io.StringIO('linux\nnvidia-utils\n')), \
                 patch.object(policy, 'guard') as guard:
                self.assertEqual(policy.main(), 0)
                guard.assert_not_called()

    def test_general_uses_scoped_hooks_and_preserves_manually_selected_driver(self):
        policy = self.load()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            hooks_seen = []
            def pacman(args, *, env, check):
                self.assertEqual(env['CALLAS_KERNEL_UPDATE_CONTEXT'], 'general')
                self.assertTrue(check)
                self.assertIn('-Syu', args)
                self.assertIn('nvidia580xx-dkms', next(s for s in args if s.startswith('--ignore=')))
                hooks = Path([args[i + 1] for i, a in enumerate(args) if a == '--hookdir'][-1])
                hooks_seen.append(hooks)
                definitions = {path.name: path.read_text() for path in hooks.glob('*.hook')}
                self.assertIn('When = PreTransaction', definitions['00-callas-kernel-policy.hook'])
                self.assertIn('Operation = Remove', definitions['00-callas-kernel-deny-remove.hook'])
            with patch.object(policy.os, 'geteuid', return_value=0), \
                    patch.object(policy.sys, 'argv', ['policy', '--general', '--', '-Syu', '--noconfirm']), \
                    patch.object(policy, 'DRIVER_LOCK', root / 'lock'), \
                    patch.object(policy, 'WORK_DIRECTORY', root), \
                    patch.object(policy, 'check_hooks'), patch.object(policy, 'command'), \
                    patch.object(policy, 'installed_packages', create=True,
                                 return_value={'nvidia580xx-dkms': '580.1-1'}), \
                    patch.object(policy.subprocess, 'run', side_effect=pacman):
                self.assertEqual(policy.main(), 0)
            self.assertEqual(len(hooks_seen), 1)
            self.assertFalse(hooks_seen[0].exists())

    def test_kernel_selection_restores_pair_after_boot_check_failure(self):
        policy = self.load()
        old, new = '7.3.5.arch1-1', '7.2.15.arch1-1'
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(policy, 'DRIVER_LOCK', Path(directory) / 'lock'), \
                patch.object(policy, 'check_hooks'), \
                patch.object(policy, 'command', return_value=f'linux {new}\nlinux-headers {new}'), \
                patch.object(policy, 'primary_version', return_value=old), \
                patch.object(policy, 'kernel_catalog', return_value={}), \
                patch.object(policy, 'stage_packages', side_effect=lambda urls, folder: list(urls)), \
                patch.object(policy, 'run_kernel_transaction',
                             side_effect=[policy.SelectionVerificationError('boot falhou', new), None]) as run:
            with self.assertRaisesRegex(RuntimeError, 'boot falhou'):
                policy.select_kernel(new)
        self.assertEqual([call.args[1] for call in run.call_args_list], [new, old])
        self.assertEqual([call.kwargs['expected'] for call in run.call_args_list], [old, new])
        self.assertEqual(run.call_args.args[0], [policy.package_url(p, old) for p in policy.PRIMARY_PAIR])

    def test_pci_check_finds_nvidia_gpu_without_bound_driver(self):
        policy = self.load()
        with tempfile.TemporaryDirectory() as directory:
            pci = Path(directory)
            for slot, vendor, device, device_class in (
                ('gpu', '0x10de', '0x2786', '0x030000'),
                ('audio', '0x10de', '0x22bc', '0x040300'),
                ('amd', '0x1002', '0x744c', '0x030000'),
            ):
                path = pci / slot
                path.mkdir()
                for name, value in [('vendor', vendor), ('device', device), ('class', device_class)]:
                    (path / name).write_text(value + '\n')
            with patch.object(policy, 'PCI_DEVICES', pci):
                self.assertEqual(policy.nvidia_device_ids(), {'2786'})

    def test_current_nvidia_support_excludes_legacy_pci_ids(self):
        policy = self.load()
        chips = ('<h3>Current NVIDIA GPUs</h3><table><tr id="devid2786"></tr></table>'
                 '<h3>Legacy GPUs</h3><table><tr id="devid1380"></tr></table>')
        self.assertEqual(policy.current_nvidia_devices(chips), {'2786'})

    def test_open_driver_explains_gtx_10_incompatibility(self):
        policy = self.load()
        chips = ('<h3>Current NVIDIA GPUs</h3><table><tr id="devid1f82"></tr></table>'
                 '<h3>Legacy GPUs</h3><table><tr id="devid1b80"></tr></table>')
        with patch.object(policy, 'nvidia_device_ids', return_value={'1f82'}), \
                patch.object(policy, 'command', return_value=chips):
            policy.check_nvidia_hardware(Path('/archive/nvidia-utils.pkg.tar.zst'), '610.57.04')
        with patch.object(policy, 'nvidia_device_ids', return_value={'1b80'}), \
                patch.object(policy, 'command', return_value=chips):
            with self.assertRaisesRegex(RuntimeError, '10de:1b80.*Turing.*GTX 10'):
                policy.check_nvidia_hardware(Path('/archive/nvidia-utils.pkg.tar.zst'), '610.57.04')

    def test_nvidia_list_survives_unreadable_legacy_marker_and_archive_timeout(self):
        policy = self.load()
        packages = dict.fromkeys(policy.DRIVER, '595.71.05-1')
        with patch.object(policy.sys, 'argv', ['policy', '--nvidia-list']), \
                patch.object(policy, 'VERSION_FILE') as marker, \
                patch.object(policy, 'installed_driver', return_value=packages), \
                patch.object(policy, 'modules_coherent', return_value=False), \
                patch.object(policy, 'driver_catalog', side_effect=TimeoutError), \
                contextlib.redirect_stdout(io.StringIO()) as stdout:
            marker.read_text.side_effect = PermissionError
            self.assertEqual(policy.main(), 0)
        state = json.loads(stdout.getvalue())
        self.assertTrue(state['packages_coherent'])
        self.assertFalse(state['modules_ok'])
        self.assertEqual(state['versions'], [])
        self.assertIn('Arquivo do Arch', state['error'])

    def test_archive_index_uses_latest_signed_epoch_and_package_release(self):
        policy = self.load()
        with patch.object(policy, 'package_index', return_value={
                '610.57.04-5': 'older epoch', '1:610.57.04-2': 'older revision',
                '1:610.57.04-2.1': 'newest'}):
            self.assertEqual(policy.archive_index('nvidia-utils'), {'610.57.04': 'newest'})

    def test_signed_kernel_index_accepts_historical_xz_packages(self):
        policy = self.load()
        links = ['linux-5.2.8.arch1-1-x86_64.pkg.tar.xz', 'linux-5.2.8.arch1-1-x86_64.pkg.tar.xz.sig',
                 'linux-5.2.9.arch1-1-x86_64.pkg.tar.xz']
        html = ''.join(f'<a href="{name}">{name}</a>' for name in links)
        response = io.BytesIO(html.encode())
        with patch.object(policy.urllib.request, 'urlopen', return_value=response):
            self.assertEqual(policy.package_index('linux'), {
                '5.2.8.arch1-1': 'https://archive.archlinux.org/packages/l/linux/' + links[0]})

    def test_nvidia_catalog_only_offers_complete_signed_stacks(self):
        policy = self.load()
        def index(package):
            return {'610.57.04': package + '-610',
                    **({'620.70.06': package + '-620'} if package != 'lib32-nvidia-utils' else {})}
        with patch.object(policy, 'archive_index', side_effect=index):
            self.assertEqual(policy.driver_catalog(policy.DRIVER),
                             {'610.57.04': {name: name + '-610' for name in policy.DRIVER}})

    def test_nvidia_preflight_refuses_any_unrelated_target_before_build(self):
        policy = self.load()
        with patch.object(policy, 'installed_driver', return_value=dict.fromkeys(policy.DRIVER)), \
                patch.object(policy, 'command') as command:
            with self.assertRaisesRegex(RuntimeError, 'só pode alterar'):
                policy.driver_preflight([*policy.DRIVER, 'linux'], '620.70.06', Path('/unused'))
            command.assert_not_called()

    def test_nvidia_failed_postcheck_rolls_back_original_packages(self):
        policy = self.load()
        old, new = '610.57.04', '620.70.06'
        originals = {package: old + '-1' for package in policy.DRIVER}
        changed = {package: new + '-1' for package in policy.DRIVER}
        catalog = {version: {name: f'https://example.com/{name}-{version}-2-x86_64.pkg.tar.zst'
                             for name in policy.DRIVER} for version in (old, new)}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            marker = root / 'version'; marker.write_text('595.71.05\n')
            with patch.object(policy, 'VERSION_FILE', marker), \
                    patch.object(policy, 'DRIVER_LOCK', root / 'lock'), \
                    patch.object(policy, 'check_hooks'), patch.object(policy, 'command'), \
                    patch.object(policy, 'installed_driver', return_value=originals), \
                    patch.object(policy, 'driver_catalog', return_value=catalog), \
                    patch.object(policy, 'stage_packages', side_effect=lambda urls, folder: list(urls)), \
                    patch.object(policy, 'run_driver_transaction',
                                 side_effect=[policy.SelectionVerificationError('boot falhou', changed), None]) as transaction:
                with self.assertRaisesRegex(RuntimeError, 'boot falhou'):
                    policy.select_driver(new)
                self.assertEqual([call.args[1] for call in transaction.call_args_list], [new, old])
                self.assertEqual(transaction.call_args.kwargs['expected'], changed)
                self.assertTrue(all('-610.57.04-1-x86_64' in url for url in transaction.call_args.args[0]))

    def test_non_general_modes_cannot_replace_either_kernel_or_headers(self):
        policy = self.load()
        for target in ('linux', 'linux-lts', 'linux-headers', 'linux-lts-headers', 'linux-zen'):
            for context in ('', 'apps', 'config', 'discord'):
                with self.subTest(target=target, context=context), patch.object(policy, 'verify_candidate') as build:
                    with self.assertRaises(RuntimeError):
                        policy.guard([target], context, '610.57.04')
                    build.assert_not_called()

    def test_general_never_changes_pinned_driver(self):
        policy = self.load()
        for target in ('nvidia-utils', 'nvidia-open-dkms', 'lib32-nvidia-utils', 'nvidia-settings'):
            with self.subTest(target=target), self.assertRaises(RuntimeError):
                policy.guard([target], 'general', '610.57.04')

    def test_failed_candidate_build_aborts_general_transaction(self):
        policy = self.load()
        with patch.object(policy, 'verify_candidate', side_effect=RuntimeError('compile failed')):
            with self.assertRaisesRegex(RuntimeError, 'compile failed'):
                policy.guard(['linux', 'linux-headers'], 'general', '610.57.04')

    def test_both_candidate_pairs_must_build_before_allowing_transaction(self):
        policy = self.load()
        with patch.object(policy, 'verify_candidate') as build:
            policy.guard(['linux', 'linux-headers', 'linux-lts', 'linux-lts-headers'], 'general', '610.57.04')
            self.assertEqual([call.args[:2] for call in build.call_args_list],
                             [('linux', '610.57.04'), ('linux-lts', '610.57.04')])

    def test_profile_update_validates_exact_plan_and_keeps_boot_order_out_of_pacman(self):
        policy = self.load()
        with tempfile.TemporaryDirectory() as temp:
            hooks = Path(temp)
            installed = {'linux-cachyos-eac': '7.3-1'}
            targets = {'linux-cachyos-eac': ('cachyos/linux-cachyos-eac=7.3-2', '7.3-2')}
            packages = policy.profile_packages()
            with patch.object(policy, 'profile_packages', return_value=packages), \
                 patch.object(policy, 'installed_packages', return_value={'linux-cachyos-eac': '7.3-2'}), \
                 patch.object(policy.subprocess, 'run') as run:
                with patch.multiple(packages, compatible_repositories=lambda: ['cachyos'],
                                    profile_targets=lambda *_: targets,
                                    output=lambda *args: '1' if args[0].endswith('vercmp')
                                    else 'cachyos linux-cachyos-eac 7.3-2',
                                    require_trusted_repo=lambda _: None):
                    policy.update_profiles(['--needed'], installed, hooks, {'nvidia-utils'}, {})
                commands = [call.args[0] for call in run.call_args_list]
                self.assertEqual(len(commands), 2)
                self.assertIn('-Su', commands[1])
                self.assertIn('--ignore=nvidia-utils', commands[1])
                self.assertNotIn('efibootmgr', ' '.join(commands[1]))
                env = run.call_args.kwargs['env']
                with patch.dict(policy.os.environ, env), patch.object(policy, 'profile_preflight') as preflight:
                    policy.guard(['linux-cachyos-eac'], 'general', '')
                    preflight.assert_called_once()
                    with self.assertRaisesRegex(RuntimeError, 'alterou os pacotes'):
                        policy.guard(['linux-cachyos-eac', 'nvidia-utils'], 'general', '')
                    with patch.dict(policy.os.environ, CALLAS_PROFILE_DRIVERS='["nvidia-utils"]'):
                        with self.assertRaisesRegex(RuntimeError, 'preserva os pacotes NVIDIA'):
                            policy.guard(['nvidia-utils'], 'remove', '')

    def test_apps_do_not_trigger_kernel_compilation(self):
        policy = self.load()
        with patch.object(policy, 'verify_candidate') as build:
            policy.guard(['gnome-boxes', 'usb_modeswitch', 'discord'], '', '610.57.04')
            build.assert_not_called()

    def test_toolchain_change_in_same_transaction_cannot_invalidate_preflight(self):
        policy = self.load()
        for package in ('gcc', 'gcc-libs', 'binutils', 'glibc', 'dkms', 'make', 'libelf', 'clang', 'llvm-libs'):
            with self.subTest(package=package), patch.object(policy, 'verify_candidate') as build:
                with self.assertRaises(RuntimeError):
                    policy.guard(['linux', 'linux-headers', package], 'general', '610.57.04')
                build.assert_not_called()

    def test_all_four_correct_modules_pass_validation(self):
        policy = self.load()
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for name in ('nvidia', 'nvidia-modeset', 'nvidia-uvm', 'nvidia-drm'):
                (root/(name+'.ko')).write_text('fixture binary')
            with patch.object(policy, 'command', side_effect=lambda args: '610.57.04' if args[2]=='version' else 'candidate-release SMP'):
                policy.verify_modules(root, 'candidate-release', '610.57.04')

    def test_header_only_or_kernel_only_transaction_is_not_approved(self):
        policy = self.load()
        for target in ('linux', 'linux-headers', 'linux-lts', 'linux-lts-headers'):
            with self.subTest(target=target), patch.object(policy, 'verify_candidate') as build:
                with self.assertRaises(RuntimeError):
                    policy.guard([target], 'general', '610.57.04')
                build.assert_not_called()

    def test_metadata_queries_force_c_locale_on_portuguese_system(self):
        policy = self.load()
        with patch.dict(os.environ, {'LC_ALL':'pt_BR.UTF-8'}), patch.object(policy.subprocess, 'run',
                return_value=types.SimpleNamespace(returncode=0,stdout='Version : 7.2.15.arch1-1\n',stderr='')) as run:
            self.assertEqual(policy.repository_version('linux'), '7.2.15.arch1-1')
            self.assertEqual(run.call_args.kwargs['env']['LC_ALL'], 'C')

    def test_candidate_pipeline_uses_extracted_headers_and_private_dkms_tree(self):
        policy=self.load()
        for failed in (False, True):
            with self.subTest(namespace_failure=failed), tempfile.TemporaryDirectory() as temp:
                root=Path(temp);cache=root/'cache';cache.mkdir();work=root/'work';work.mkdir()
                sources=root/'sources';(sources/'nvidia-610.57.04').mkdir(parents=True)
                (sources/'nvidia-610.57.04/dkms.conf').write_text('fixture source')
                installed=root/'working-kernel';installed.write_bytes(b'working kernel untouched')
                for package, files in {
                    'linux':{'usr/lib/modules/candidate/pkgbase':'linux\n','usr/lib/modules/candidate/vmlinuz':'new kernel'},
                    'linux-headers':{'usr/lib/modules/candidate/build/Makefile':'fixture headers'},
                }.items():
                    with tarfile.open(cache/(package+'-new.pkg.tar.zst'),'w') as tar:
                        for path, content in files.items():
                            data=content.encode();info=tarfile.TarInfo(path);info.size=len(data)
                            tar.addfile(info,io.BytesIO(data))
                def external(argv):
                    args=[str(x) for x in argv]
                    if args[:2]==['/usr/bin/pacman','-Si']:return 'Version : new\n'
                    if args[:2]==['/usr/bin/pacman','-Q']:return 'nvidia-open-dkms 610.57.04-1'
                    if args[0]=='/usr/bin/pacman-conf':return str(cache)
                    if args[:2]==['/usr/bin/pacman','-Qp']:
                        return ('linux-headers' if Path(args[2]).name.startswith('linux-headers-') else 'linux')+' new'
                    if args[0]=='/usr/bin/bsdtar':
                        with tarfile.open(args[2]) as tar:tar.extractall(args[4],filter='data')
                        return ''
                    if args[0]=='/usr/bin/env':
                        self.assertEqual(args[1], 'CALLAS_NVIDIA_REPAIR_TARGET=610.57.04')
                        self.assertEqual(args[4], '--compat-tree')
                        copy = Path(args[5]) / 'dkms.conf'
                        self.assertTrue(copy.is_relative_to(work))
                        copy.write_text('patched source')
                        return ''
                    if args[0]=='/usr/bin/unshare':
                        if failed:raise RuntimeError('mount namespace unavailable')
                        self.assertIn('private',args)
                        recipe=args[args.index('-c')+1]
                        self.assertIn('dkms build',recipe)
                        self.assertNotIn('dkms install',recipe)
                        tree=Path(args[-1]);self.assertTrue(tree.is_relative_to(work))
                        self.assertTrue((Path(args[-5])/'candidate/build/Makefile').is_file())
                        self.assertEqual((Path(args[-2])/'nvidia-610.57.04/dkms.conf').read_text(), 'patched source')
                        for name in ('nvidia','nvidia-modeset','nvidia-uvm','nvidia-drm'):
                            (tree/(name+'.ko')).write_text('610.57.04 candidate')
                        return 'candidate build complete'
                    if args[0]=='/usr/bin/modinfo':
                        return Path(args[-1]).read_text().split()[0 if args[2]=='version' else 1]
                    raise AssertionError('unexpected external command '+str(args))
                with patch.object(policy,'SOURCE_ROOT',sources), patch.object(policy,'command',side_effect=external):
                    if failed:
                        with self.assertRaisesRegex(RuntimeError,'namespace unavailable'):
                            policy.verify_candidate('linux','610.57.04',work)
                    else:
                        policy.verify_candidate('linux','610.57.04',work)
                self.assertEqual(installed.read_bytes(),b'working kernel untouched')
                self.assertEqual((sources/'nvidia-610.57.04/dkms.conf').read_text(), 'fixture source')

    def test_partial_build_or_wrong_driver_or_vermagic_is_rejected(self):
        policy = self.load()
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for name in ('nvidia', 'nvidia-modeset', 'nvidia-uvm', 'nvidia-drm'):
                (root/(name+'.ko')).write_text('fixture binary')
            for wrong in ('version', 'vermagic', 'missing'):
                with self.subTest(wrong=wrong):
                    def command(argv):
                        if argv[2]=='version': return '620.0' if wrong=='version' else '610.57.04'
                        return 'other-release SMP' if wrong=='vermagic' else 'candidate-release SMP'
                    if wrong=='missing': (root/'nvidia-drm.ko').unlink()
                    with patch.object(policy, 'command', side_effect=command), self.assertRaises(RuntimeError):
                        policy.verify_modules(root, 'candidate-release', '610.57.04')

    def test_archive_version_must_match_candidate_not_old_cache(self):
        policy = self.load()
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'linux-old.pkg.tar.zst').write_text('old cached archive')
            with patch.object(policy, 'command', return_value='linux old'):
                with self.assertRaises(RuntimeError):
                    policy.archive('linux', 'new', [root])


if __name__ == '__main__': unittest.main()
