"""Boot entry migration is tested only on temporary copies, never /boot."""
import importlib.util
import re
import ctypes
import subprocess
import tempfile
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT/'programas-callas-os/atualizador/callas-boot-theme.py'

class BootThemeTests(unittest.TestCase):
    def helper(self):
        spec = importlib.util.spec_from_file_location('boot_theme', HELPER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def entries(self):
        installer = (ROOT/'instalar-arch.sh').read_text()
        return installer.split("cat > /etc/grub.d/09_callas <<'GRUB_CALLAS'\n",1)[1].split('\nGRUB_CALLAS',1)[0]+'\n'

    def test_migration_preserves_kernel_arguments_and_is_idempotent(self):
        helper = self.helper()
        original = self.entries()
        result = helper.migrate(original)
        self.assertEqual(result.count(helper.TRANSITION), 3)
        self.assertEqual(helper.migrate(result), result)
        for line in original.splitlines():
            if line.strip().startswith(('linux ', 'initrd ', 'search ')):
                self.assertIn(line, result)
        self.assertNotIn('echo ', result)
        self.assertNotIn('sleep ', result)

    def test_loading_config_only_preserves_the_existing_video_mode(self):
        config = ROOT/'assets/grub/loading.cfg'
        commands = [line.strip() for line in config.read_text().splitlines()
                    if line.strip() and not line.lstrip().startswith('#')]
        self.assertEqual(commands, ['set gfxpayload=keep'])

    def test_legacy_lts_first_is_migrated_to_main_then_lts(self):
        helper = self.helper()
        original = ('#!/bin/sh\ncat <<\'MENU\'\n'
                    "menuentry 'Callas OS (kernel LTS - recuperação)' {\n linux /vmlinuz-linux-lts\n initrd /initramfs-linux-lts.img\n}\n\n"
                    "menuentry 'Callas OS Linux' {\n linux /vmlinuz-linux\n initrd /initramfs-linux.img\n}\n\n"
                    "menuentry 'Callas OS (diagnóstico sem splash)' {\n linux /vmlinuz-linux\n initrd /initramfs-linux.img\n}\nMENU\n")
        result = helper.migrate(original)
        titles = [line.split("'", 2)[1] for line in result.splitlines() if line.startswith('menuentry ')]
        self.assertEqual(titles, list(helper.TITLES))
        self.assertEqual(helper.migrate(result), result)

    def test_valid_legacy_variants_preserve_all_boot_commands(self):
        helper = self.helper()
        base = self.entries()
        variants = {
            'intel-microcode': base.replace('initrd /initramfs-', 'initrd /intel-ucode.img /initramfs-'),
            'amd-microcode': base.replace('initrd /initramfs-', 'initrd /amd-ucode.img /initramfs-'),
            'initrd-continuation': base.replace('initrd /initramfs-', 'initrd /intel-ucode.img ' + chr(92) + '\n      /initramfs-'),
            'tabs': base.replace('    ', '\t'),
            'two-spaces': base.replace('    ', '  '),
            'boot-path': base.replace('/vmlinuz-', '/boot/vmlinuz-').replace('/initramfs-', '/boot/initramfs-'),
            'efi-commands': base.replace('    linux ', '    linuxefi ').replace('    initrd ', '    initrdefi '),
            'quoted-paths': base.replace('linux /vmlinuz-linux ', 'linux "/vmlinuz-linux" ').replace('initrd /initramfs-linux.img', 'initrd "/initramfs-linux.img"'),
            'fallback-images': base.replace('/initramfs-linux.img', '/initramfs-linux-fallback.img').replace('/initramfs-linux-lts.img', '/initramfs-linux-lts-fallback.img'),
            'indented-entry': '\n'.join('  '+line if line else line for line in base.split('\n')),
            'trailing-comments': base.replace('initrd /initramfs-linux.img', 'initrd /initramfs-linux.img # initial image'),
        }
        for name, original in variants.items():
            with self.subTest(name=name):
                result = helper.migrate(original)
                self.assertEqual(result.count('source $prefix/themes/callas/loading.cfg'), 3)
                self.assertEqual(helper.migrate(result), result)
                for line in original.splitlines():
                    if line.lstrip().startswith(('linux', 'initrd', 'search ')):
                        self.assertIn(line, result)

    def test_mismatched_kernel_and_initramfs_still_rejected(self):
        helper = self.helper()
        with self.assertRaises(ValueError):
            helper.migrate(self.entries().replace('initrd /initramfs-linux-lts.img', 'initrd /initramfs-linux.img'))

    def test_check_mode_does_not_change_legacy_entries_or_permissions(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'09_callas'; original = self.entries().replace('initrd /initramfs-', 'initrd /intel-ucode.img /initramfs-')
            path.write_text(original); path.chmod(0o755)
            result = subprocess.run([sys.executable,str(HELPER),'--entries',str(path),'--check'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(result.stdout.strip(),'changed')
            self.assertEqual(path.read_text(),original); self.assertEqual(path.stat().st_mode & 0o777,0o755)

    def test_cli_preserves_crlf_boot_commands(self):
        original=self.entries().replace('\n','\r\n').encode()
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'09_callas';path.write_bytes(original)
            result=subprocess.run([sys.executable,str(HELPER),'--entries',str(path)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            after=path.read_bytes()
            for line in original.splitlines(keepends=True):
                if line.strip().startswith((b'linux ',b'initrd ',b'search ')):self.assertIn(line,after)

    def test_unknown_or_incomplete_layout_is_rejected(self):
        helper = self.helper()
        with self.assertRaises(ValueError):
            helper.migrate(self.entries().replace('Callas OS Linux', 'My own Linux'))
        with self.assertRaises(ValueError):
            helper.migrate(self.entries().replace('    initrd /initramfs-linux-lts.img', ''))

    def test_rendered_entries_verify_referenced_paths_on_the_esp(self):
        with tempfile.TemporaryDirectory() as directory:
            boot = Path(directory)
            entries = self.entries().split("cat <<'MENU'\n", 1)[1].rsplit('\nMENU', 1)[0]
            entries = entries.replace('CALLAS_EFI_UUID', 'ABCD-1234')
            entries = entries.replace('/initramfs-linux.img', '/legacy/initramfs-linux-fallback.img')
            entries = entries.replace('initrd /legacy/', 'initrd /intel-ucode.img /legacy/')
            config = boot / 'grub.cfg'
            config.write_text(entries)
            assets = ('vmlinuz-linux', 'vmlinuz-linux-lts', 'initramfs-linux.img',
                      'initramfs-linux-lts.img', 'intel-ucode.img', 'legacy/initramfs-linux-fallback.img')
            for name in assets:
                path = boot / name
                path.parent.mkdir(exist_ok=True)
                path.write_text('nonempty file')
            command = [sys.executable, str(HELPER), '--verify-config', str(config),
                       '--boot-uuid', 'abcd-1234', '--boot-dir', str(boot)]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            for name in ('intel-ucode.img', 'legacy/initramfs-linux-fallback.img'):
                path = boot / name
                path.unlink()
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(name, result.stderr)
                path.write_text('nonempty file')
            config.write_text(entries.replace('ABCD-1234', 'ABCD-9999', 1))
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('ABCD-9999', result.stderr)

    def test_cli_preserves_mode_and_invalid_input(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'09_callas'
            path.write_text(self.entries())
            path.chmod(0o755)
            command = [sys.executable, str(HELPER), '--entries', str(path)]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), 'changed')
            self.assertEqual(path.stat().st_mode & 0o777, 0o755)
            before = path.read_bytes()
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.stdout.strip(), 'unchanged')
            self.assertEqual(path.read_bytes(), before)
            path.write_text('unknown layout')
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(path.read_text(), 'unknown layout')

    def test_plymouth_script_is_accepted_by_native_parser(self):
        plugin = Path('/usr/lib/plymouth/script.so')
        if not plugin.exists():
            self.skipTest('Plymouth native parser unavailable')
        library = ctypes.CDLL(str(plugin))
        library.script_parse_file.argtypes = [ctypes.c_char_p]
        library.script_parse_file.restype = ctypes.c_void_p
        library.script_parse_op_free.argtypes = [ctypes.c_void_p]
        script = ROOT/'assets/plymouth/callas/callas.script'
        parsed = library.script_parse_file(str(script).encode())
        self.assertTrue(parsed, 'Native Plymouth parser rejected theme')
        library.script_parse_op_free(parsed)

    def test_transition_keeps_the_splash_until_the_login(self):
        helper = self.helper()
        with tempfile.TemporaryDirectory() as temp:
            etc = Path(temp)
            (etc/'plymouth').mkdir()
            conf = etc/'plymouth/plymouthd.conf'
            conf.write_text(helper.PLYMOUTH_OLD)
            command = [sys.executable, str(HELPER), '--transition', str(etc)]
            outputs = [subprocess.run(command, check=True, capture_output=True, text=True).stdout for _ in range(2)]
            self.assertEqual(outputs, ['changed\n', 'unchanged\n'])
            self.assertIn('\nUseSimpledrm=1\n', conf.read_text())
            dropin = (etc/'systemd/system/sddm.service.d/10-callas-inicio.conf').read_text()
            end = (etc/'systemd/system/callas-inicio-fim.service').read_text()
            self.assertIn('Conflicts=plymouth-quit.service', dropin)
            self.assertIn('OnFailure=plymouth-quit.service', dropin)
            self.assertLess(dropin.index('callas-pronto'), dropin.index('plymouth deactivate'))
            self.assertIn('ExecStopPost=-/usr/bin/plymouth quit --retain-splash', end)
            # O systemd troca $ e % sozinhos; dobrados, chegam certos ao shell.
            for text in (dropin, end):
                self.assertNotRegex(text.replace('$$', ''), r'\$')
                self.assertNotRegex(text.replace('%%', ''), '%')
                for line in re.findall(r"/bin/sh -c '(.*)'", text):
                    subprocess.run(['sh', '-n', '-c', line.replace('$$', '$').replace('%%', '%')], check=True)

    def test_shutdown_waits_for_the_desktop_and_stays_visible(self):
        helper = self.helper()
        with tempfile.TemporaryDirectory() as temp:
            helper.install_transition(Path(temp))
            for mode in ('poweroff', 'reboot'):
                path = Path(temp)/f'systemd/system/plymouth-{mode}.service.d/10-callas-fim.conf'
                text = path.read_text()
                self.assertIn('ExecStartPost=-/usr/bin/sleep 4', text)
                self.assertNotRegex(text.replace('$$', ''), r'\$')
                line = re.search(r"/bin/sh -c '(.*)'", text)[1].replace('$$', '$')
                # Sem sessão gráfica aberta, não há espera.
                line = line.replace('kwin_wayland', 'callas-none-xx')
                subprocess.run(['sh', '-c', line], check=True, timeout=5)

    def test_login_takes_only_the_mode_of_the_same_monitor(self):
        helper = self.helper()
        def config(*outputs):
            return [{'name': 'outputs', 'data': [dict(zip(('connectorName', 'edidHash', 'mode', 'scale'), output)) for output in outputs]},
                    {'name': 'setups', 'data': [{'outputs': []}]}]
        slow, fast = ({'width': 1920, 'height': 1080, 'refreshRate': rate} for rate in (60000, 165000))
        desktop = config(('HDMI-A-1', 'aa', slow, 1), ('DP-3', 'outro', slow, 1))
        login = config(('HDMI-A-1', 'aa', fast, 1.5), ('DP-3', 'bb', fast, 1))
        self.assertTrue(helper.align_modes(desktop, login))
        self.assertEqual(login, config(('HDMI-A-1', 'aa', slow, 1.5), ('DP-3', 'bb', fast, 1)))
        self.assertFalse(helper.align_modes(desktop, login))

    def test_monitor_configuration_refuses_links_and_other_owners(self):
        helper = self.helper()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'kwinoutputconfig.json'
            path.write_text('[]')
            owner = path.stat().st_uid
            self.assertEqual(helper.read_config(path, owner), [])
            with self.assertRaises(ValueError): helper.read_config(path, owner + 1)
            (Path(temp)/'link').symlink_to(path)
            with self.assertRaises(OSError): helper.read_config(Path(temp)/'link', owner)

    def test_transition_preserves_personal_plymouth_conf(self):
        helper = self.helper()
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp)/'plymouth').mkdir()
            conf = Path(temp)/'plymouth/plymouthd.conf'
            conf.write_text('[Daemon]\nTheme=personal\n')
            self.assertFalse(helper.install_transition(Path(temp)))
            self.assertEqual(conf.read_text(), '[Daemon]\nTheme=personal\n')

    def test_splash_pieces_match_the_atlas(self):
        script = (ROOT/'assets/plymouth/callas/callas.script').read_text()
        image = (ROOT/'assets/plymouth/callas/splash.png').read_bytes()
        width, height = int.from_bytes(image[16:20], 'big'), int.from_bytes(image[20:24], 'big')
        pieces = re.findall(r'^peca\((\d+), "(\w+)", (\d+), (\d+), (\d+), (\d+),', script, re.M)
        names = set(re.findall(r'^nomes\[\d+\] = "(\w+)";', script, re.M)) | {f'seg{index}' for index in range(11)}
        for size in ('1080', '1440', '2160'):
            self.assertEqual({name for base, name, *_ in pieces if base == size}, names)
        for _, name, x, y, w, h in pieces:
            self.assertLessEqual(int(x) + int(w), width, name)
            self.assertLessEqual(int(y) + int(h), height, name)

    def test_custom_entries_remain_unchanged(self):
        helper = self.helper()
        custom = "\nmenuentry 'Personal' {\n linux /other\n}\n"
        self.assertTrue(helper.migrate(self.entries()+custom).endswith(custom))

if __name__ == '__main__':
    unittest.main()
