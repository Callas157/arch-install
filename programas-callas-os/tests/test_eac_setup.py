"""One-button Fortnite setup against a simulated firmware that keeps real variables."""
import importlib.util
from pathlib import Path
import ssl
import struct
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

UPDATER = Path(__file__).resolve().parents[1] / 'atualizador'
SPEC = importlib.util.spec_from_file_location('secure_boot_setup', UPDATER / 'callas-secure-boot.py')
boot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(boot)

FIRMWARE_REBOOT = ['/usr/bin/busctl', 'call', 'org.freedesktop.login1', '/org/freedesktop/login1',
                   'org.freedesktop.login1.Manager', 'SetRebootToFirmwareSetup', 'b', 'true']


class Machine:
    """Firmware, disk state and reboots. Only the external commands are replaced."""

    def __init__(self, root, *, keeps_keys=True, honors_next=True):
        self.root, self.keeps_keys, self.honors_next = root, keeps_keys, honors_next
        self.vars = root / 'efivars'
        self.vars.mkdir()
        self.secure_setting = False
        self.kernel = '7.3-arch'
        self.next = self.default = None
        self.events, self.reboots = [], 0
        self.certificates = {}
        for name in ('local', 'eac'):
            path = root / (name + '.pem')
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-subj', '/CN=' + name,
                            '-keyout', str(root / 'key'), '-out', str(path)], check=True, capture_output=True)
            self.certificates[name] = path
        self.platform_key(True)
        self.tpm = root / 'tpm/tpm0'
        self.tpm.mkdir(parents=True)
        (self.tpm / 'tpm_version_major').write_text('2\n')
        self.accepts_append = True
        self.vendor = root / 'board_vendor'
        self.vendor.write_text('Generic\n')
        self.iommu = root / 'acpi/IVRS'
        self.iommu.parent.mkdir()
        self.iommu.touch()

    def write(self, name, data, guid=boot.EFI_GLOBAL):
        (self.vars / f'{name}-{guid}').write_bytes(b'\x07\0\0\0' + data)

    def platform_key(self, present):
        self.has_platform_key = present
        self.write('SetupMode', b'\0' if present else b'\1')
        self.write('SecureBoot', b'\0')

    def enroll(self, names):
        database = b''
        for name in names:
            cert = ssl.PEM_cert_to_DER_cert(self.certificates[name].read_text())
            database += struct.pack('<16sIII', boot.EFI_X509, 44 + len(cert), 0, 16 + len(cert)) + bytes(16) + cert
        self.write('db', database, boot.EFI_DB)
        if not self.has_platform_key:
            self.platform_key(True)

    def run(self, *args, **_):
        args = [str(arg) for arg in args]
        self.events.append(args)
        if args[1:2] == ['enroll-keys']:
            if '--append' in args and not self.accepts_append:
                raise subprocess.CalledProcessError(1, args)
            self.enroll(['local', 'eac'])
        if args[1:2] == ['reboot']:
            self.reboots += 1
        return ''

    def select(self, profile):
        if profile == 'eac-once':
            assert boot.hardware() == ('ativo', 'ativo') and boot.eac_keys_trusted()
            self.next = '7.3-cachyos-eac'
        else:
            assert self.kernel.endswith('-cachyos-eac')
            self.default = self.kernel

    def restart(self):
        """Power cycle, then run the boot service if it is still enabled."""
        if not self.keeps_keys:
            (self.vars / f'db-{boot.EFI_DB}').unlink(missing_ok=True)
        active = self.has_platform_key and self.secure_setting
        self.write('SecureBoot', b'\1' if active else b'\0')
        self.kernel = (self.honors_next and self.next) or self.default or '7.3-arch'
        self.next = None
        if boot.EAC_SETUP_UNIT.is_file():
            boot.continue_eac_setup()

    def settle(self):
        """Follow the automatic reboots. More than two would be a loop."""
        self.restart()
        done = 0
        while self.reboots > done:
            done = self.reboots
            assert done <= 2, 'reboot loop'
            self.restart()


class EacSetupTests(unittest.TestCase):
    def machine(self, **options):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        machine = Machine(root, **options)
        state = root / 'state'
        fingerprint = boot.hashlib.sha256(
            ssl.PEM_cert_to_DER_cert(machine.certificates['eac'].read_text())).hexdigest()
        self.prepared = []
        for patcher in (
            patch.multiple(
                boot, EFIVARS=machine.vars, TPM_CLASS=root / 'tpm', ACPI_TABLES=root / 'acpi',
                IOMMU_GROUPS=root / 'groups', BOARD_VENDOR=machine.vendor, CERT=machine.certificates['local'],
                EAC_CERT=machine.certificates['eac'], EAC_FINGERPRINT=fingerprint,
                EAC_SETUP=state / 'eac-setup', EAC_SETUP_MESSAGE=state / 'eac-setup-message',
                EAC_SETUP_UNIT=root / 'callas-eac-setup.service', run=machine.run,
                select_boot_profile=machine.select, esp=lambda: ('disk', 'part'),
                register_profile=lambda *args: machine.events.append(['register', *args]), install_cachyos=lambda profile: machine.events.append([profile]),
                prepare=lambda **options: self.prepared.append(options)),
            patch.object(boot, 'open', side_effect=lambda *_: (root / 'lock').open('a'), create=True),
            patch.object(boot.os, 'uname', side_effect=lambda: SimpleNamespace(release=machine.kernel)),
            patch.object(boot, 'print', create=True),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        return machine

    def assert_finished(self, machine):
        self.assertTrue(machine.default.endswith('-cachyos-eac'))
        self.assertFalse(boot.EAC_SETUP_UNIT.exists())
        self.assertFalse(boot.EAC_SETUP.exists())
        self.assertFalse(boot.EAC_SETUP_MESSAGE.exists())

    def test_one_click_and_one_firmware_visit_reach_the_eac_kernel(self):
        machine = self.machine()
        boot.setup_eac()
        self.assertEqual(self.prepared, [{'prefer': True}])
        self.assertIn(FIRMWARE_REBOOT, machine.events)
        self.assertEqual(machine.reboots, 0)
        machine.platform_key(False)
        machine.secure_setting = True
        machine.settle()
        self.assertEqual(machine.reboots, 2)
        self.assert_finished(machine)
        self.assertIn(['register', ('disk', 'part'), boot.EAC_LOADER, 'CachyOS EAC'], machine.events)
        enroll = next(event for event in machine.events if event[1:2] == ['enroll-keys'])
        self.assertIn('--microsoft', enroll)
        self.assertNotIn('--firmware-builtin', enroll)

    def test_keys_not_cleared_wait_without_rebooting_and_can_be_resumed(self):
        machine = self.machine()
        boot.setup_eac()
        machine.settle()
        self.assertEqual(machine.reboots, 0)
        self.assertIn('não foram limpas', boot.EAC_SETUP_MESSAGE.read_text())
        self.assertFalse(any(event[1:2] == ['enroll-keys'] for event in machine.events))
        machine.platform_key(False)
        machine.secure_setting = True
        machine.settle()
        self.assert_finished(machine)

    def test_secure_boot_left_disabled_waits_and_continues_after_activation(self):
        machine = self.machine()
        boot.setup_eac()
        machine.platform_key(False)
        machine.settle()
        self.assertEqual(machine.reboots, 1)
        self.assertIn('Falta ativar', boot.EAC_SETUP_MESSAGE.read_text())
        machine.secure_setting = True
        machine.settle()
        self.assert_finished(machine)

    def test_missing_tpm_never_touches_the_keys(self):
        machine = self.machine()
        boot.setup_eac()
        machine.platform_key(False)
        (machine.tpm / 'tpm_version_major').unlink()
        machine.settle()
        self.assertEqual(machine.reboots, 0)
        self.assertFalse(any(event[1:2] == ['enroll-keys'] for event in machine.events))

    def test_firmware_that_ignores_the_next_boot_stops_instead_of_looping(self):
        machine = self.machine(honors_next=False)
        boot.setup_eac()
        machine.platform_key(False)
        machine.secure_setting = True
        with self.assertRaisesRegex(ValueError, 'não iniciou'):
            machine.settle()
        self.assertEqual(machine.reboots, 2)
        self.assertFalse(boot.EAC_SETUP_UNIT.exists())
        self.assertIn('interrompida', boot.EAC_SETUP_MESSAGE.read_text())

    def test_firmware_that_discards_keys_stops_instead_of_looping(self):
        machine = self.machine(keeps_keys=False)
        boot.setup_eac()
        machine.platform_key(False)
        with self.assertRaisesRegex(ValueError, 'descartou'):
            machine.settle()
        self.assertEqual(machine.reboots, 1)
        self.assertFalse(boot.EAC_SETUP_UNIT.exists())

    def test_existing_local_keys_only_append_the_vendor_certificate(self):
        machine = self.machine()
        machine.enroll(['local'])
        machine.secure_setting = True
        machine.restart()
        boot.setup_eac()
        enroll = next(event for event in machine.events if event[1:2] == ['enroll-keys'])
        self.assertIn('--append', enroll)
        self.assertNotIn(FIRMWARE_REBOOT, machine.events)

    def test_certificate_added_by_hand_falls_back_to_clearing_the_keys(self):
        machine = self.machine()
        machine.enroll(['local'])
        machine.secure_setting = True
        machine.restart()
        machine.accepts_append = False
        boot.setup_eac()
        self.assertEqual(boot.EAC_SETUP.read_text().strip(), 'firmware')
        self.assertIn('limpe as chaves', boot.EAC_SETUP_MESSAGE.read_text())
        machine.settle()
        self.assertEqual(machine.reboots, 0)
        machine.platform_key(False)
        machine.settle()
        self.assert_finished(machine)

    def test_disabled_iommu_waits_with_the_keys_enrolled_and_then_continues(self):
        machine = self.machine()
        machine.iommu.unlink()
        boot.setup_eac()
        machine.platform_key(False)
        machine.secure_setting = True
        machine.settle()
        self.assertEqual(machine.reboots, 1)
        self.assertIsNone(machine.default)
        self.assertIn('IOMMU desativada', boot.EAC_SETUP_MESSAGE.read_text())
        machine.iommu.touch()
        machine.settle()
        self.assert_finished(machine)

    def test_iommu_is_required_before_scheduling_with_keys_already_enrolled(self):
        machine = self.machine()
        machine.enroll(['local', 'eac'])
        machine.secure_setting = True
        machine.restart()
        machine.iommu.unlink()
        boot.setup_eac()
        self.assertIsNone(machine.next)
        self.assertIn(FIRMWARE_REBOOT, machine.events)

    def test_asus_boards_get_the_names_shown_by_their_firmware(self):
        machine = self.machine()
        generic = boot.firmware_message()
        self.assertNotIn('OS Type', generic)
        machine.vendor.write_text('ASUSTeK COMPUTER INC.\n')
        self.assertIn('OS Type para Windows UEFI Mode', boot.firmware_message())
        self.assertIn('Clear Secure Boot Keys', boot.firmware_message())
        self.assertIn('Se aparecer a opção Secure Boot Mode', boot.firmware_message())

    def test_vendor_entry_joins_the_end_of_the_boot_order(self):
        """UEFI in the VM deleted an entry that existed outside BootOrder."""
        partition = '84efe4f1-9e53-4195-a6da-e9ce2b28c26d'
        entries, order, writes = [], ['0004', '0005'], []

        def firmware(*args):
            if args[0] == '--create-only':
                entries.append(f'Boot0003* CachyOS EAC\tHD(1,GPT,{partition},0x800,0x400000)/{boot.EAC_LOADER}')
            elif args[0] == '--bootorder':
                writes.append(args[1])
                order[:] = args[1].split(',')
            return '\n'.join(['BootOrder: ' + ','.join(order), *entries]) + '\n'

        with patch.object(boot, 'efibootmgr', side_effect=firmware):
            for _ in range(2):
                boot.register_profile(('uuid', '/dev/sda', '1', partition), boot.EAC_LOADER, 'CachyOS EAC')
        self.assertEqual(writes, ['0004,0005,0003'])

    def test_second_signature_on_the_vendor_kernel_is_removed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = Path('/usr/lib/modules/7.3-cachyos-eac/vmlinuz')
            image = root / ('vmlinuz-' + boot.EAC_KERNEL)
            image.write_bytes(b'vendor+local')
            original = Path.read_bytes
            with patch.multiple(boot, BOOT=root, installed_release=lambda _: '7.3-cachyos-eac'), \
                    patch.object(Path, 'read_bytes', lambda path: b'vendor' if path == source else original(path)), \
                    patch.object(boot, 'verify_vendor_signature') as verify, \
                    patch.object(boot, 'managed_file') as copy:
                boot.restore_eac_kernel()
                verify.assert_called_once_with(source)
                copy.assert_called_once_with(image, source=source)
                image.write_bytes(b'vendor')
                boot.restore_eac_kernel()
                copy.assert_called_once()


if __name__ == '__main__':
    unittest.main()
