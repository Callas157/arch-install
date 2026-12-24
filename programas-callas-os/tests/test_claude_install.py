"""Instalador do Claude contra um repositório APT falso e assinado (offline)."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'claude/instalar-claude.sh'
OFFICIAL_KEY = '31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE'
TOOLS = ('gpg', 'curl', 'xz', 'zstd', 'unshare')


def ar_member(name, data):
    header = f'{name:<16}{0:<12}{0:<6}{0:<6}{"100644":<8}{len(data):<10}`\n'.encode()
    return header + data + (b'\n' if len(data) % 2 else b'')


@unittest.skipUnless(all(map(shutil.which, TOOLS)), 'ferramentas ausentes')
class ClaudeInstallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.keys.cleanup)
        cls.addClassCleanup(lambda: subprocess.run(
            ['gpgconf', '--homedir', cls.keys.name, '--kill', 'all'], check=False))
        cls.gpg('--quick-gen-key', '--passphrase', '', 'teste', 'ed25519', 'sign', 'never')
        listing = cls.gpg('--list-keys', '--with-colons').stdout.decode()
        cls.fingerprint = next(x.split(':')[9] for x in listing.splitlines() if x.startswith('fpr'))

    @classmethod
    def gpg(cls, *args):
        return subprocess.run(['gpg', '--homedir', cls.keys.name, '--batch', '--yes', *args],
                              check=True, capture_output=True)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / 'casa com espaço'
        self.home.mkdir()
        self.repo = self.root / 'repo'
        self.data = self.home / '.local/share'
        self.app = self.data / 'callas-claude/app/claude-desktop'
        self.desktop = self.data / 'applications/com.exemplo.Claude.desktop'
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        # Isola o teste do sistema: nenhum gerenciador de pacotes real é usado.
        self.stub('pacman', 'exit 0')
        self.stub('sudo', 'echo "$@" >> "$HOME/sudo.log"')
        self.stub('unshare', 'exit 0')
        self.stub('xdg-mime', 'echo "$@" >> "$HOME/mime.log"')
        self.publish('1.9.0')

    def stub(self, name, body):
        path = self.bin / name
        path.write_text(f'#!/bin/sh\n{body}\n')
        path.chmod(0o755)

    def publish(self, *versions, compression='xz', valid_until='Fri, 01 Jan 2100 00:00:00 UTC'):
        shutil.rmtree(self.repo, ignore_errors=True)
        stable = self.repo / 'apt/stable'
        binary = stable / 'dists/stable/main/binary-amd64'
        binary.mkdir(parents=True)
        stanzas = []
        for version in versions:
            tree = self.root / f'tree-{version}'
            shutil.rmtree(tree, ignore_errors=True)
            package = tree / 'usr/lib/claude-desktop'
            (package / 'resources').mkdir(parents=True)
            shutil.copy2('/bin/sleep', package / 'claude-desktop')
            (package / 'resources/app.asar').write_bytes(
                b'\0\1{"name":"x","desktopName": "com.exemplo.Claude.desktop"}\xff')
            for size in ('48x48', '256x256', '128x128'):
                icon = tree / f'usr/share/icons/hicolor/{size}/apps/claude-desktop.png'
                icon.parent.mkdir(parents=True)
                icon.write_bytes(b'png')
            tar = self.root / 'data.tar'
            with tarfile.open(tar, 'w') as archive:
                archive.add(tree / 'usr', './usr')
            command = ['xz', '-c'] if compression == 'xz' else ['zstd', '-qc']
            payload = subprocess.run([*command, str(tar)], check=True, capture_output=True).stdout
            deb = (b'!<arch>\n' + ar_member('debian-binary', b'2.0\n') +
                   ar_member('control.tar.xz', b'impar') +
                   ar_member('data.tar.' + ('xz' if compression == 'xz' else 'zst'), payload))
            name = f'pool/claude-desktop_{version}_amd64.deb'
            (stable / 'pool').mkdir(exist_ok=True)
            (stable / name).write_bytes(deb)
            stanzas.append(f'Package: claude-desktop\nVersion: {version}\nFilename: {name}\n'
                           f'SHA256: {hashlib.sha256(deb).hexdigest()}\n')
        packages = '\n'.join(stanzas).encode()
        (binary / 'Packages').write_bytes(packages)
        release = self.root / 'Release'
        release.write_text(
            f'Suite: stable\nValid-Until: {valid_until}\nSHA256:\n'
            f' {hashlib.sha256(packages).hexdigest()} {len(packages)} main/binary-amd64/Packages\n')
        self.gpg('--clearsign', '--output', str(stable / 'dists/stable/InRelease'), str(release))
        shutil.copy(release, stable / 'dists/stable/Release')
        self.gpg('--detach-sign', '--output', str(stable / 'dists/stable/Release.gpg'), str(release))
        (self.repo / 'key.asc').write_bytes(self.gpg('--armor', '--export').stdout)

    def run_script(self, *args, key=None):
        text = SCRIPT.read_text()
        self.assertIn(OFFICIAL_KEY, text)
        text = text.replace("BASE='https://downloads.claude.ai/claude-desktop'", f"BASE='file://{self.repo}'")
        text = text.replace(OFFICIAL_KEY, key or self.fingerprint)
        text = text.replace('((EUID != 0))', 'true').replace('$(uname -m)', 'x86_64')
        env = {'HOME': str(self.home), 'PATH': f'{self.bin}:{os.environ["PATH"]}', 'LANG': 'C.UTF-8'}
        return subprocess.run(['bash', '-s', '--', *args], input=text, text=True,
                              capture_output=True, env=env, timeout=60)

    def assert_refused(self, result, message):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        self.assertFalse(self.app.exists())

    def test_installs_latest_and_registers_login_handler(self):
        self.publish('1.9.0', '1.10.0', '1.2.0', compression='zst')
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Claude 1.10.0 instalado', result.stdout)
        self.assertTrue(os.access(self.app, os.X_OK))
        entry = self.desktop.read_text()
        self.assertIn(f'Exec="{self.data / "callas-claude/abrir"}" %u', entry)
        self.assertIn('StartupWMClass=com.exemplo.Claude\n', entry)
        icon = self.data / 'callas-claude/icones/256x256/apps/claude-desktop.png'
        self.assertIn(f'Icon={icon}\n', entry)
        self.assertTrue(icon.is_file())
        self.assertIn('MimeType=x-scheme-handler/claude;', entry)
        self.assertIn('default com.exemplo.Claude.desktop x-scheme-handler/claude',
                      (self.home / 'mime.log').read_text())
        self.assertTrue((self.data / 'icons/hicolor/48x48/apps/claude-desktop.png').exists())
        self.assertFalse((self.home / 'sudo.log').exists())
        self.assertEqual(list((self.data / 'callas-claude').glob('.novo.*')), [])

    def test_update_replaces_previous_and_same_version_is_not_downloaded(self):
        self.assertEqual(self.run_script().returncode, 0)
        again = self.run_script()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertNotIn('Baixando', again.stdout)
        self.publish('1.9.0', '2.0.0')
        updated = self.run_script()
        self.assertIn('Claude 2.0.0 instalado', updated.stdout, updated.stderr)

    def test_same_version_repairs_shortcut_while_application_is_open(self):
        self.assertEqual(self.run_script().returncode, 0)
        self.desktop.write_text(self.desktop.read_text().replace('Icon=/', 'Icon=quebrado/'))
        process = subprocess.Popen([str(self.app), '60'])
        try:
            result = self.run_script()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Icon=/', self.desktop.read_text())
        finally:
            process.kill()
            process.wait()

    def test_renamed_official_icon_is_still_used(self):
        self.assertEqual(self.run_script().returncode, 0)
        icons = self.data / 'callas-claude/icones'
        for icon in icons.glob('*/apps/claude-desktop.png'):
            icon.rename(icon.with_name('outro nome.png'))
        (icons / '256x256/apps/outro nome.png').write_bytes(b'png maior')
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'Icon={icons}/256x256/apps/outro nome.png\n', self.desktop.read_text())
        self.assertIn('Ícone: ', result.stdout)

    def test_running_application_is_preserved(self):
        self.assertEqual(self.run_script().returncode, 0)
        process = subprocess.Popen([str(self.app), '60'])
        try:
            self.publish('2.0.0')
            for args in ((), ('--remover',)):
                result = self.run_script(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('está aberto', result.stderr)
                self.assertTrue(self.app.exists())
        finally:
            process.kill()
            process.wait()

    def test_removal_keeps_conversations_and_other_shortcuts(self):
        self.assertEqual(self.run_script().returncode, 0)
        config = self.home / '.config/Claude/conversas'
        config.parent.mkdir(parents=True)
        config.write_text('x')
        other = self.data / 'applications/outro.desktop'
        other.write_text('[Desktop Entry]\n')
        result = self.run_script('--remover')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.data / 'callas-claude').exists())
        self.assertFalse(self.desktop.exists())
        self.assertTrue(config.exists() and other.exists())

    def test_missing_arch_packages_do_not_sync_or_upgrade(self):
        self.stub('pacman', 'echo gtk3; exit 127')
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual((self.home / 'sudo.log').read_text(), 'pacman -S --needed --noconfirm gtk3\n')

    def test_rejects_wrong_key(self):
        self.assert_refused(self.run_script(key='0' * 40), 'assinatura oficial')

    def tamper(self, name):
        path = self.repo / 'apt/stable/dists/stable' / name
        path.write_text(path.read_text().replace('Suite: stable', 'Suite: outra'))

    def test_accepts_one_valid_signature_when_the_other_is_broken(self):
        for broken in ('InRelease', 'Release'):
            with self.subTest(broken=broken):
                self.publish('1.9.0')
                self.tamper(broken)
                result = self.run_script()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.run_script('--remover').returncode, 0)

    def test_rejects_tampered_index(self):
        self.tamper('InRelease')
        self.tamper('Release')
        self.assert_refused(self.run_script(), 'assinatura oficial')

    def test_browser_opened_by_claude_does_not_inherit_its_identity(self):
        self.assertEqual(self.run_script().returncode, 0)
        self.stub('xdg-open', 'echo "$CHROME_DESKTOP|$1" > "$HOME/aberto"')
        root = self.data / 'callas-claude'
        self.app.write_text('#!/bin/sh\nCHROME_DESKTOP=x.desktop xdg-open "$1"\n')
        subprocess.run([str(root / 'abrir'), 'https://exemplo'], check=True, timeout=10,
                       env={'HOME': str(self.home), 'PATH': f'{self.bin}:/usr/bin:/bin'})
        self.assertEqual((self.home / 'aberto').read_text(), '|https://exemplo\n')

    def test_rejects_expired_index(self):
        self.publish('1.9.0', valid_until='Sat, 01 Jan 2000 00:00:00 UTC')
        self.assert_refused(self.run_script(), 'vencido')

    def test_rejects_tampered_packages_and_deb(self):
        path = self.repo / 'apt/stable/dists/stable/main/binary-amd64/Packages'
        original = path.read_bytes()
        path.write_bytes(original + b'\n')
        self.assert_refused(self.run_script(), 'índice assinado')
        path.write_bytes(original)
        deb = next((self.repo / 'apt/stable/pool').iterdir())
        deb.write_bytes(deb.read_bytes() + b'x')
        self.assert_refused(self.run_script(), 'SHA-256')


    def isolate(self, manager):
        """Expose only one package manager, whatever this machine has."""
        text = SCRIPT.read_text()
        start = text.index('gerenciador() {')
        end = text.index('\n}\n', start) + 3
        self.assertIn('echo ' + manager, text[start:end])
        return text[:start] + 'gerenciador() { echo ' + manager + '; }\n' + text[end:]

    def run_as(self, manager, *args, **extra):
        text = self.isolate(manager)
        text = text.replace("BASE='https://downloads.claude.ai/claude-desktop'", f"BASE='file://{self.repo}'")
        text = text.replace(OFFICIAL_KEY, self.fingerprint).replace('((EUID != 0))', 'true').replace('$(uname -m)', 'x86_64')
        env = {'HOME': str(self.home), 'PATH': f'{self.bin}:{os.environ["PATH"]}', 'LANG': 'C.UTF-8', **extra}
        return subprocess.run(['bash', '-s', '--', *args], input=text, text=True, capture_output=True, env=env, timeout=60)

    def test_central_asks_for_the_password_in_its_own_window(self):
        self.stub('pacman', '[ "$1" != -T ] || { echo nss; exit 127; }')
        result = self.run_as('pacman', SUDO_ASKPASS='/bin/false')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / 'sudo.log').read_text(), '-A pacman -S --needed --noconfirm nss\n')
        self.assertNotIn('#', result.stderr)

    def test_debian_hands_the_verified_package_to_apt(self):
        self.stub('dpkg-query', 'case "$*" in *claude-desktop*) cat "$HOME/apt" 2>/dev/null;; *) printf installed;; esac')
        self.stub('sudo', 'echo "$*" >> "$HOME/sudo.log"\ncase "$*" in\n'
                  '*claude.deb) for p; do :; done; [ -s "$p" ] && echo "installed 1.9.0" > "$HOME/apt";;\n'
                  '*remove*) rm "$HOME/apt";; esac')
        result = self.run_as('apt')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Claude 1.9.0 instalado', result.stdout)
        self.assertFalse((self.data / 'callas-claude').exists())
        log = self.home / 'sudo.log'
        self.assertIn('apt-get install -y /', log.read_text())
        log.unlink()
        self.assertEqual(self.run_as('apt').returncode, 0)
        self.assertNotIn('install', log.read_text())
        self.assertIn('removido', self.run_as('apt', '--remover').stdout)
        self.assertFalse((self.home / 'apt').exists())
        self.assertNotEqual(self.run_as('apt', '--remover').returncode, 0)

    def test_opensuse_and_atomic_systems(self):
        self.stub('rpm', 'exit 1')
        result = self.run_as('zypper')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('zypper --non-interactive install curl', (self.home / 'sudo.log').read_text())
        (self.home / 'sudo.log').unlink()
        self.assertEqual(self.run_as('imagem').returncode, 0)
        self.assertFalse((self.home / 'sudo.log').exists())


if __name__ == '__main__':
    unittest.main()
