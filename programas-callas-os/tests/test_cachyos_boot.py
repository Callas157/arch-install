import importlib.util
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

UPDATER = Path(__file__).resolve().parents[1] / 'atualizador'
SPEC = importlib.util.spec_from_file_location('secure_boot', UPDATER / 'callas-secure-boot.py')
boot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(boot)


class CachyOSBootTests(unittest.TestCase):
    def test_eac_replaces_conflicting_kernel_options_and_keeps_root(self):
        original = 'root=UUID=abc rw quiet iommu.passthrough=1 lockdown=none'
        args = boot.eac_cmdline(original).split()
        self.assertEqual(args[:3], ['root=UUID=abc', 'rw', 'quiet'])
        self.assertIn('iommu.passthrough=0', args)
        self.assertNotIn('iommu.passthrough=1', args)
        self.assertIn('lockdown=integrity', args)

    def test_eac_declining_switch_does_not_select_the_next_boot(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / 'lock'
            with patch.object(boot, 'open', side_effect=lambda name, *_: lock.with_name(Path(name).name).open('a'), create=True), patch.multiple(
                boot, esp=lambda: None, package_module=lambda: SimpleNamespace(
                    enable_repository=lambda: None, install=lambda mode: None)
            ), patch.object(boot, 'prepare_eac') as prepare, patch.object(boot, 'select_boot_profile') as select:
                boot.install_cachyos('eac')
                prepare.assert_called_once()
                select.assert_not_called()

    def test_regular_cachyos_does_not_prepare_eac(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / 'lock'
            with patch.object(boot, 'open', side_effect=lambda name, *_: lock.with_name(Path(name).name).open('a'), create=True), patch.multiple(
                boot, esp=lambda: None, package_module=lambda: SimpleNamespace(
                    enable_repository=lambda: None, install=lambda mode: None)
            ), patch.object(boot, 'prepare_eac') as eac, patch.object(boot, 'prepare_cachyos') as regular, patch.object(
                boot, 'select_boot_profile'
            ) as select:
                boot.install_cachyos('standard')
                eac.assert_not_called()
                regular.assert_called_once()
                select.assert_called_once_with('cachyos-once')

    def test_components_remain_installed_if_firmware_trust_is_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / 'lock'
            with patch.object(boot, 'open', side_effect=lambda name, *_: lock.with_name(Path(name).name).open('a'), create=True), patch.multiple(
                boot, esp=lambda: None, hardware=lambda: ('ativo', 'ativo'),
                package_module=lambda: SimpleNamespace(
                    enable_repository=lambda: None, install=lambda mode: None),
            ), patch.object(boot, 'trusted_key', return_value=False), patch.object(
                boot, 'prepare_cachyos'
            ) as regular, patch.object(boot, 'prepare_eac') as eac, patch.object(
                boot, 'select_boot_profile'
            ) as select:
                boot.install_cachyos('with-eac')
                regular.assert_called_once()
                eac.assert_called_once()
                select.assert_not_called()

    def test_eac_does_not_replace_an_implicit_systemd_boot_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            esp = Path(tmp)
            other = esp / 'loader/entries/another-system.conf'
            other.parent.mkdir(parents=True)
            other.write_text('title Another system\n')
            with patch.multiple(boot, BOOT=esp, esp=lambda: ('TEST', '/dev/test', 1, 'partition'),
                                eac_definition=lambda: b'candidate'), patch.object(boot, 'managed_file') as write:
                with self.assertRaisesRegex(ValueError, 'outra configuração'):
                    boot.prepare_eac()
                self.assertEqual(other.read_text(), 'title Another system\n')
                write.assert_not_called()

    def eac_profile(self, config=boot.EAC_LOADER_CONFIG):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        esp = Path(temporary.name)
        output = esp / 'EFI/CallasOS-UKI'
        for folder in (output, esp / 'loader/entries'):
            folder.mkdir(parents=True)
        for path in (output / 'linux.efi', output / 'linux-lts.efi', esp / 'prepared', esp / 'eac'):
            path.write_text('1')
        (esp / 'loader/entries/cachyos-eac.conf').write_text('title CachyOS (EAC)\n')
        (esp / 'loader/loader.conf').write_bytes(config)
        patcher = patch.multiple(boot, BOOT=esp, OUTPUT=output, PREPARED=esp / 'prepared', EAC_STATE=esp / 'eac')
        patcher.start()
        self.addCleanup(patcher.stop)
        return esp

    def test_menu_offers_lts_below_the_eac_kernel_that_stays_the_default(self):
        esp = self.eac_profile()
        for _ in range(2):
            boot.refresh_eac_menu()
            self.assertEqual((esp / 'loader/loader.conf').read_text(),
                             'default cachyos-eac.conf\ntimeout 5\nauto-entries no\n')
            # systemd-boot sorts entries without a sort-key by name, last first.
            entries = sorted((esp / 'loader/entries').iterdir(), reverse=True)
            self.assertEqual([path.read_text().splitlines()[0] for path in entries],
                             ['title CachyOS (EAC)', 'title Arch Linux LTS', 'title Arch Linux'])
            self.assertIn('efi /EFI/CallasOS-UKI/linux-lts.efi\n', entries[1].read_text())

    def test_menu_never_points_to_a_missing_image_or_hides_windows(self):
        esp = self.eac_profile()
        (esp / 'EFI/Microsoft').mkdir()
        boot.refresh_eac_menu()
        self.assertNotIn('auto-entries', (esp / 'loader/loader.conf').read_text())
        for image in boot.OUTPUT.iterdir():
            image.unlink()
        boot.refresh_eac_menu()
        self.assertEqual((esp / 'loader/loader.conf').read_bytes(), boot.EAC_LOADER_CONFIG)
        self.assertEqual([path.name for path in (esp / 'loader/entries').iterdir()], ['cachyos-eac.conf'])

    def test_menu_of_another_owner_is_preserved(self):
        custom = b'default cachyos-eac.conf\ntimeout 9\n'
        esp = self.eac_profile(custom)
        boot.refresh_eac_menu()
        self.assertEqual((esp / 'loader/loader.conf').read_bytes(), custom)
        self.assertEqual(len(list((esp / 'loader/entries').iterdir())), 1)

    def test_iommu_rejects_untranslated_non_gpu_even_if_another_group_is_dma(self):
        with tempfile.TemporaryDirectory() as tmp:
            groups = Path(tmp)
            translated = groups / '1'
            translated.mkdir()
            (translated / 'type').write_text('DMA')
            identity = groups / '2'
            device = identity / 'devices/0000:00:04.0'
            device.mkdir(parents=True)
            (identity / 'type').write_text('identity')
            (device / 'vendor').write_text('0x1002')
            with patch.object(boot, 'IOMMU_GROUPS', groups):
                (device / 'class').write_text('0x030000')
                boot.validate_iommu()
                (device / 'class').write_text('0x020000')
                with self.assertRaisesRegex(ValueError, '0000:00:04.0'):
                    boot.validate_iommu()

    def test_local_signature_on_the_boot_copy_does_not_make_cachyos_outdated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packaged = root / 'vmlinuz'
            copy, initramfs = root / 'vmlinuz-linux-cachyos', root / 'initramfs-linux-cachyos.img'
            state = root / 'cachyos-uki'
            for path in (packaged, copy):
                path.write_bytes(b'kernel')
            initramfs.write_bytes(b'modules')
            with patch.multiple(boot, BOOT=root, CACHYOS_STATE=state, installed_release=lambda _: '7.3-cachyos',
                                package_kernel=lambda _: packaged):
                # The state written before sbctl signs the copy, as in 3.71.0 and earlier.
                state.write_bytes(boot.kernel_stamp(boot.CACHYOS, copy))
                copy.write_bytes(b'kernel+signature')
                self.assertTrue(boot.cachyos_current())
                # The state that those releases wrote when the copy was already signed.
                state.write_bytes(boot.kernel_stamp(boot.CACHYOS, copy))
                self.assertTrue(boot.cachyos_current())
                state.write_bytes(boot.kernel_stamp(boot.CACHYOS))
                self.assertTrue(boot.cachyos_current())
                initramfs.write_bytes(b'newer modules')
                self.assertFalse(boot.cachyos_current())
                initramfs.write_bytes(b'modules')
                packaged.write_bytes(b'newer kernel')
                self.assertFalse(boot.cachyos_current())

    def test_kernel_pair_rejects_initramfs_for_a_previous_release(self):
        with patch.multiple(boot, require_protected=lambda path: None, installed_release=lambda kernel: '2-cachyos'):
            with patch.object(boot, 'run', side_effect=['Linux kernel x86 boot executable, version 2-cachyos',
                                                       'usr/lib/modules/1-cachyos/kernel/storage.ko\n']):
                with self.assertRaisesRegex(ValueError, 'precisam corresponder'):
                    boot.check_kernel_pair(boot.CACHYOS)
            with patch.object(boot, 'run', side_effect=['Linux kernel x86 boot executable, version 2-cachyos',
                                                       'usr/lib/modules/2-cachyos/kernel/storage.ko\n']):
                self.assertEqual(boot.check_kernel_pair(boot.CACHYOS), '2-cachyos')
