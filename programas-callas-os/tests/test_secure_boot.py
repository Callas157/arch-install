"""Regression tests with simulated firmware and a temporary boot partition."""
import hashlib
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
UPDATER = ROOT / 'atualizador'
SPEC = importlib.util.spec_from_file_location('callas_secure_boot', UPDATER / 'callas-secure-boot.py')
boot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(boot)


class FirmwareTests(unittest.TestCase):
    def test_secure_boot_and_tpm_are_detected_independently(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            efi = root / 'efivars'
            tpm = root / 'tpm'
            efi.mkdir()
            tpm.mkdir()
            with patch.multiple(boot, EFIVARS=efi, TPM_CLASS=tpm):
                secure = efi / ('SecureBoot-' + boot.EFI_GLOBAL)
                setup = efi / ('SetupMode-' + boot.EFI_GLOBAL)
                setup.write_bytes(b'\x07\x00\x00\x00\x00')
                secure.write_bytes(b'\x07\x00\x00\x00\x01')
                self.assertEqual(boot.hardware(), ('ativo', 'indisponível'))
                chip = tpm / 'tpm0'
                chip.mkdir()
                version = chip / 'tpm_version_major'
                version.write_text('1\n')
                self.assertEqual(boot.hardware(), ('ativo', 'indisponível'))
                version.write_text('2\n')
                self.assertEqual(boot.hardware(), ('ativo', 'ativo'))
                secure.write_bytes(b'\x07\x00\x00\x00\x00')
                self.assertEqual(boot.hardware(), ('desativado', 'ativo'))
                setup.write_bytes(b'\x07\x00\x00\x00\x01')
                self.assertEqual(boot.hardware(), ('modo de configuração', 'ativo'))
                secure.write_bytes(b'\x01')
                self.assertEqual(boot.hardware(), ('indeterminado', 'ativo'))

    def test_registration_reuses_partition_entries_and_preserves_existing_order(self):
        partuuid = 'e30fab5f-cfb4-4878-9056-31f8fbc37303'
        previous = 'BootOrder: 0002,0004\nBoot0002* CallasOS\nBoot0004* Windows\n'
        def entry(number, kernel, partition=partuuid):
            return f'Boot{number}* Name HD(1,GPT,{partition},0x800,0x800)/File(\\EFI\\CallasOS-UKI\\{kernel}.efi)\n'

        old_disk = entry('0005', 'linux', '00000000-0000-0000-0000-000000000000')
        frames = [previous + old_disk, previous + old_disk + entry('0006', 'linux'),
                  previous + old_disk + entry('0006', 'linux') + entry('0007', 'linux-lts')]
        registered = previous + old_disk + entry('0006', 'linux') + entry('0007', 'linux-lts')
        frames.append(registered.replace('BootOrder: 0002,0004', 'BootOrder: 0002,0004,0006,0007'))
        writes = []
        def efi(*args):
            if args == ('-v',):
                return frames.pop(0)
            writes.append(args)
            return ''
        with patch.object(boot, 'efibootmgr', side_effect=efi):
            boot.register_entries('/dev/sda', 1, partuuid)
        self.assertEqual([args[0] for args in writes], ['--create-only', '--create-only', '--bootorder'])
        self.assertEqual(writes[-1], ('--bootorder', '0002,0004,0006,0007'))

    def test_preparation_reports_when_firmware_ignores_boot_order(self):
        partuuid = 'e30fab5f-cfb4-4878-9056-31f8fbc37303'
        output = ('BootOrder: 0002\n'
                  f'Boot0006* Arch HD(1,GPT,{partuuid},0x800,0x800)/{boot.loader("linux")}\n'
                  f'Boot0007* LTS HD(1,GPT,{partuuid},0x800,0x800)/{boot.loader("linux-lts")}\n')
        with patch.object(boot, 'efibootmgr', return_value=output) as firmware:
            with self.assertRaisesRegex(ValueError, 'UEFI não confirmou'):
                boot.register_entries('/dev/sda', 1, partuuid)
            firmware.assert_any_call('--bootorder', '0002,0006,0007')

    def test_preparation_exports_only_the_public_certificate_to_efi(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cert, key = base / 'db.pem', base / 'db.key'
            cert.write_text('-----BEGIN CERTIFICATE-----\nY2VydA==\n-----END CERTIFICATE-----\n')
            key.write_text('private')
            output = base / 'EFI/CallasOS-UKI'
            with patch.multiple(boot, BOOT=base, OUTPUT=output, CERT=cert, KEY=key, TOOLS={},
                                PREPARED=base / 'prepared', CACHYOS_STATE=base / 'cachyos',
                                efi_value=lambda _: b'\x00', trusted_key=lambda: False,
                                esp=lambda: ('ID', '/dev/sda', 1, 'partuuid')), \
                    patch.object(Path, 'is_mount', return_value=True), \
                    patch.object(Path, 'read_text', autospec=True,
                                 side_effect=lambda path: '64' if path.name == 'fw_platform_size'
                                 else path.read_bytes().decode()), \
                    patch.object(boot, 'rebuild') as rebuild, patch.object(boot, 'register_entries') as register:
                boot.prepare()
            self.assertEqual({item.name for item in output.iterdir()}, {'callas-db.cer'})
            self.assertEqual((output / 'callas-db.cer').read_bytes(), b'cert')
            self.assertEqual(key.read_text(), 'private')
            rebuild.assert_called_once_with(boot.KERNELS)
            register.assert_called_once_with('/dev/sda', 1, 'partuuid', prefer=False)

    def test_clean_install_registers_signed_entries_with_an_empty_boot_order(self):
        partuuid = 'e30fab5f-cfb4-4878-9056-31f8fbc37303'
        previous = 'BootCurrent: 0006\nBoot0006* CD\n'
        main = f'Boot0007* Arch HD(1,GPT,{partuuid},0x800,0x800)/{boot.loader("linux")}\n'
        lts = f'Boot0008* LTS HD(1,GPT,{partuuid},0x800,0x800)/{boot.loader("linux-lts")}\n'
        frames = iter([previous, previous + main, previous + main + lts,
                       'BootOrder: 0007,0008\n' + previous + main + lts])
        with patch.object(boot, 'efibootmgr', side_effect=lambda *args: next(frames) if args == ('-v',) else '') as firmware:
            boot.register_entries('/dev/sda', 1, partuuid, prefer=True)
            firmware.assert_any_call('--bootorder', '0007,0008')

    def test_signed_recovery_is_kept_current_without_taking_over_foreign_loader(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            output = base / 'EFI/CallasOS-UKI'
            output.mkdir(parents=True)
            state = base / 'fallback-state'
            image = output / 'linux-lts.efi'
            image.write_bytes(b'signed lts 1')
            dest = base / 'EFI/BOOT/BOOTX64.EFI'
            with patch.multiple(boot, BOOT=base, OUTPUT=output, FALLBACK_STATE=state), patch.object(boot, 'run'):
                boot.refresh_fallback()
                self.assertFalse(dest.exists())
                boot.refresh_fallback(installation=True)
                self.assertEqual(dest.read_bytes(), b'signed lts 1')
                image.write_bytes(b'signed lts 2')
                boot.refresh_fallback()
                self.assertEqual(dest.read_bytes(), b'signed lts 2')
                dest.write_bytes(b'foreign loader')
                image.write_bytes(b'signed lts 3')
                with self.assertRaisesRegex(ValueError, 'outra configuração'):
                    boot.refresh_fallback()
                self.assertEqual(dest.read_bytes(), b'foreign loader')

    def test_failed_signing_leaves_both_previous_ukis(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp)
            for kernel in boot.KERNELS:
                (destination / (kernel + '.efi')).write_text('previous')
            def build(kernel, candidate):
                candidate.write_text('new')
                if kernel == 'linux-lts':
                    raise ValueError('signing failed')
            with patch.object(boot, 'signed_image', side_effect=build):
                with self.assertRaisesRegex(ValueError, 'signing failed'):
                    boot.publish_images(destination, boot.KERNELS)
            self.assertEqual([(destination / (k + '.efi')).read_text() for k in boot.KERNELS],
                             ['previous', 'previous'])

    def test_only_standard_initramfs_outputs_trigger_refresh(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(boot, 'rebuild') as rebuild:
            certificate = Path(tmp) / 'db.pem'
            certificate.write_text('certificate')
            state = Path(tmp) / 'state'
            state.write_text(hashlib.sha256(certificate.read_bytes()).hexdigest())
            with patch.multiple(boot, PREPARED=state, CERT=certificate, efi_value=lambda _: b'\x00'):
                boot.refresh('/boot/initramfs-linux-lts-fallback.img')
                boot.refresh('/tmp/initramfs-linux.img')
                rebuild.assert_not_called()
                boot.refresh('/boot/initramfs-linux-lts.img')
                rebuild.assert_called_once_with(('linux-lts',))
                certificate.write_text('replacement')
                with self.assertRaisesRegex(ValueError, 'certificado local mudou'):
                    boot.refresh('/boot/initramfs-linux-lts.img')
                rebuild.assert_called_once()

    def test_post_hook_passes_mkinitcpio_image_and_defers_until_prepared(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            marker = base / 'state'
            helper = base / 'helper'
            output = base / 'args'
            helper.write_text(f'#!/bin/bash\nprintf "%s\\n" "$@" > "{output}"\n')
            helper.chmod(0o755)
            source = (UPDATER / 'callas-secure-boot.initcpio').read_text()
            hook = base / 'hook'
            hook.write_text(source.replace(str(boot.PREPARED), str(marker))
                            .replace('/usr/local/libexec/callas-secure-boot', str(helper)))
            command = ['bash', str(hook), '/boot/vmlinuz-linux', '/boot/initramfs-linux.img']
            subprocess.run(command, check=True, env=dict(os.environ))
            self.assertFalse(output.exists())
            marker.touch()
            subprocess.run(command, check=True, env=dict(os.environ))
            self.assertEqual(output.read_text().splitlines(), ['--refresh', '/boot/initramfs-linux.img'])

    def test_registration_reuses_the_native_efibootmgr_path_format(self):
        partuuid = 'e30fab5f-cfb4-4878-9056-31f8fbc37303'
        output = (f'Boot0006* Test\tHD(1,GPT,{partuuid},0x800,0x800)'
                  '/\\EFI\\CallasOS-UKI\\linux.efi\n')
        self.assertEqual(boot.boot_entry(output, partuuid, 'linux'), '0006')
        self.assertIsNone(boot.boot_entry(output.replace('.efi', '.efi.old'), partuuid, 'linux'))

    def test_firmware_database_requires_a_complete_x509_entry(self):
        import struct
        cert = b'signature-test'
        record = (struct.pack('<16sIII', boot.EFI_X509, 44 + len(cert), 0, 16 + len(cert))
                  + bytes(16) + cert)
        self.assertTrue(boot.db_contains(cert, record))
        self.assertFalse(boot.db_contains(cert, record[:-1]))
        self.assertFalse(boot.db_contains(cert, record.replace(boot.EFI_X509, bytes(16))))

    def test_signer_rejects_inputs_writable_by_ordinary_users(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / 'initramfs'
            image.touch(mode=0o600)
            image.chmod(0o666)
            with patch.object(boot.os, 'geteuid', return_value=os.getuid()):
                with self.assertRaisesRegex(ValueError, 'permissões'):
                    boot.require_protected(image)

    def test_shared_deploy_installs_hook_service_and_boot_enablement(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = (UPDATER / 'callas-security.sh').read_text()
            begin = source.index('# Check the firmware on every boot.')
            end = source.index('# Distribute the optional clock', begin)
            script = source[begin:end].replace('/etc/', str(base) + '/etc/')
            script = script.replace('install -o root -g root', 'install')
            script = script.replace('if ! systemd-detect-virt', 'if ! true')
            # This is the block executed in both installation and migration.
            unit_dir = base / 'etc/systemd/system'
            (unit_dir / 'multi-user.target.wants').mkdir(parents=True)
            subprocess.run(['bash', '-eu', '-c', script],
                           env=dict(os.environ, stage=str(UPDATER)), check=True)
            unit = unit_dir / 'callas-secure-boot.service'
            desired = (UPDATER / unit.name).read_bytes()
            self.assertEqual(unit.read_bytes(), desired)
            enabled = unit_dir / 'multi-user.target.wants/callas-secure-boot.service'
            self.assertEqual(enabled.resolve(), unit)
            hook = base / 'etc/initcpio/post/90-callas-secure-boot'
            self.assertTrue(os.access(hook, os.X_OK))
            self.assertEqual(hook.read_bytes(), (UPDATER / 'callas-secure-boot.initcpio').read_bytes())

    def test_active_install_requires_an_already_enrolled_certificate(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / 'backup'
            with patch.multiple(boot, hardware=lambda: ('ativo', 'ativo'), trusted_key=lambda *_: False), patch.object(Path, 'is_mount', return_value=True), patch.object(boot.os, 'statvfs', return_value=type('Mount', (), {'f_flag': 0})()):
                with self.assertRaisesRegex(ValueError, 'certificado'):
                    boot.installation_check(destination)
            self.assertFalse(destination.exists())

    def test_normal_install_does_not_require_keys_even_with_tpm(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / 'backup'
            with patch.object(boot, 'hardware', return_value=('desativado', 'ativo')), patch.object(Path, 'is_mount', return_value=True):
                self.assertEqual(boot.installation_check(destination), 'normal')
            self.assertFalse(destination.exists())

    def test_installation_plan_selects_dependencies_independently(self):
        source = (ROOT.parent / 'instalar-arch.sh').read_text()
        begin = source.index('CALLAS_BOOT_PLAN=$(python ')
        end = source.index('# Os pares vêm do Core atual.', begin)
        # Only the planner and package resolution run. No devices are touched.
        stub = """
python() { printf '%s\\n' "$MOCK_PLAN"; }
pacman() { :; }
"""
        show = 'printf "%s\\n" "${CALLAS_BOOT_PACKAGES[@]}"'
        plans = {
            'normal sem-tpm2': [],
            'normal tpm2': ['tpm2-tools'],
            'signed sem-tpm2': ['sbsigntools', 'systemd-ukify'],
            'signed tpm2': ['sbsigntools', 'systemd-ukify', 'tpm2-tools'],
        }
        for plan, packages in plans.items():
            with self.subTest(plan=plan):
                result = subprocess.run(['bash', '-eu', '-c', stub + source[begin:end] + show],
                                        env=dict(os.environ, MOCK_PLAN=plan, CALLAS_SECURITY_TMP='/unused',
                                                 CALLAS_SIGNING_STAGE='/unused'),
                                        text=True, capture_output=True, check=True)
                self.assertEqual(result.stdout.strip().splitlines(), packages)

    def test_signed_recovery_can_retry_an_interrupted_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            output = base / 'EFI/CallasOS-UKI'
            output.mkdir(parents=True)
            image = output / 'linux-lts.efi'
            dest = base / 'EFI/BOOT/BOOTX64.EFI'
            state = base / 'fallback-state'
            atomic_write = boot.managed_file

            def interrupted_write(path, **kwargs):
                if path == dest:
                    raise OSError('simulated interruption')
                atomic_write(path, **kwargs)

            with patch.multiple(boot, BOOT=base, OUTPUT=output, FALLBACK_STATE=state), patch.object(boot, 'run'):
                image.write_bytes(b'first image')
                boot.refresh_fallback(installation=True)
                image.write_bytes(b'interrupted update')
                with patch.object(boot, 'managed_file', side_effect=interrupted_write):
                    with self.assertRaises(OSError):
                        boot.refresh_fallback()
                self.assertEqual(dest.read_bytes(), b'first image')
                image.write_bytes(b'next update')
                boot.refresh_fallback()
                self.assertEqual(dest.read_bytes(), b'next update')

    def test_installer_checks_firmware_before_disk_writes_and_signs_before_completion(self):
        source = (ROOT.parent / 'instalar-arch.sh').read_text()
        self.assertLess(source.index('--installation-check'), source.index('wipefs -af "$DISCO"'))
        self.assertLess(source.index('--prepare-installation'), source.index('--complete "$CALLAS_RELEASE_DIR/VERSION"'))

    def test_signed_installer_does_not_install_sbctl_with_partial_key_directory(self):
        source = (ROOT.parent / 'instalar-arch.sh').read_text()
        self.assertIn('CALLAS_BOOT_PACKAGES+=(sbsigntools systemd-ukify)', source)

    def test_unknown_secure_boot_stops_before_signing_or_formatting(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, 'is_mount', return_value=True):
            base = Path(tmp)
            with patch.multiple(boot, EFIVARS=base, TPM_CLASS=base):
                with self.assertRaisesRegex(ValueError, 'Nenhum disco'):
                    boot.installation_check(base / 'keys')
                self.assertFalse((base / 'keys').exists())

    def test_existing_eac_profile_requires_a_successful_boot_before_promotion(self):
        partition = 'e30fab5f-cfb4-4878-9056-31f8fbc37303'
        efi = ('BootOrder: 0002,0003\n'
               f'Boot0002* Arch HD(1,GPT,{partition},0x800,0x800)/{boot.loader("linux")}\n'
               f'Boot0003* LTS HD(1,GPT,{partition},0x800,0x800)/{boot.loader("linux-lts")}\n'
               f'Boot0006* CachyOS EAC\tHD(1,GPT,{partition},0x800,0x800)/{boot.EAC_LOADER}\n')
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / 'loader/entries').mkdir(parents=True)
            (base / 'loader/entries/cachyos-eac.conf').touch()
            diagnostic = base / 'eac-status'
            diagnostic.touch()
            lock = base / 'lock'
            with patch.multiple(boot, BOOT=base, EAC_STATUS=diagnostic,
                                esp=lambda: ('TEST', '/dev/test', 1, partition),
                                hardware=lambda: ('ativo', 'ativo')), patch.object(
                                    boot, 'open', side_effect=lambda *_: lock.open('a'), create=True), patch.object(
                                    boot, 'run') as run, patch.object(
                                    boot, 'efibootmgr', side_effect=[efi, efi, efi, efi, efi, efi,
                                      efi.replace('BootOrder: 0002,0003', 'BootOrder: 0006,0002,0003')]) as firmware, patch.object(
                                    boot, 'trusted_key', return_value=True), patch.object(
                                    boot, 'efi_number', side_effect=[None, '0002', '0006', None, '0006']):
                boot.select_boot_profile('eac-once')
                firmware.assert_called_with('--bootnext', '0006')
                run.assert_called_with(diagnostic)
                with self.assertRaisesRegex(ValueError, 'Inicie uma vez'):
                    boot.select_boot_profile('eac-default')
                self.assertNotIn(unittest.mock.call('--bootorder', '0006,0002,0003'), firmware.call_args_list)
                with patch.object(boot.os, 'uname', return_value=type('Uname', (), {'release': '7.3-cachyos-eac'})()):
                    boot.select_boot_profile('eac-default')
                firmware.assert_any_call('--bootorder', '0006,0002,0003')
