"""Instalador do Claude contra um repositório APT falso e assinado (offline)."""
import hashlib
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tarfile
import tempfile
import time
import unittest
from unittest.mock import patch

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
        self.stub('systemd-run', 'exit 1')
        self.addCleanup(self.close_everything)
        self.publish('1.9.0')

    def stub(self, name, body):
        path = self.bin / name
        path.write_text(f'#!/bin/sh\n{body}\n')
        path.chmod(0o755)

    def publish(self, *versions, program='yes', compression='xz', valid_until='Fri, 01 Jan 2100 00:00:00 UTC'):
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
            # A real program that stays open without arguments, like the application.
            shutil.copy2(shutil.which(program), package / 'claude-desktop')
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

    def running(self, folder=None):
        """Processes of the fake application only: its folder is inside the temporary home."""
        folder = str(folder or self.app.parent) + '/'
        found = []
        for exe in Path('/proc').glob('[0-9]*/exe'):
            try:
                if os.readlink(exe).startswith(folder): found.append(int(exe.parent.name))
            except OSError:
                pass
        return found

    def close_everything(self):
        for pid in self.running(self.root):
            try: os.kill(pid, signal.SIGKILL)
            except ProcessLookupError: pass

    def open_app(self, *args, program=None, **options):
        process = subprocess.Popen([str(program or self.app), *args], stdout=subprocess.DEVNULL, **options)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        time.sleep(.2)
        return process

    def run_script(self, *args, key=None, edit=lambda text: text, wrap=('bash', '-s', '--')):
        text = edit(SCRIPT.read_text())
        self.assertIn(OFFICIAL_KEY, text)
        text = text.replace("BASE='https://downloads.claude.ai/claude-desktop'", f"BASE='file://{self.repo}'")
        text = text.replace(OFFICIAL_KEY, key or self.fingerprint)
        text = text.replace('((EUID != 0))', 'true').replace('$(uname -m)', 'x86_64')
        env = {'HOME': str(self.home), 'PATH': f'{self.bin}:{os.environ["PATH"]}', 'LANG': 'C.UTF-8'}
        return subprocess.run([*wrap, *args], input=text, text=True,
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
        process = self.open_app()
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Icon=/', self.desktop.read_text())
        self.assertIsNone(process.poll())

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

    def test_removal_preserves_running_application(self):
        self.assertEqual(self.run_script().returncode, 0)
        process = self.open_app()
        result = self.run_script('--remover')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('está aberto', result.stderr)
        self.assertTrue(self.app.exists())
        self.assertIsNone(process.poll())

    def test_update_closes_and_reopens_the_running_application(self):
        self.assertEqual(self.run_script().returncode, 0)
        main, child = self.open_app(), self.open_app('--', '--type=renderer')
        # Same name in other folders: the terminal version and someone else's copy.
        other = self.root / 'outro/claude-desktop'
        other.parent.mkdir()
        shutil.copy2(self.app, other)
        stranger = self.open_app(program=other)
        self.publish('2.0.0')
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(result.stdout.index('Baixando'), result.stdout.index('Fechando o Claude'))
        self.assertIn('Claude 2.0.0 instalado e aberto novamente', result.stdout.splitlines()[-1])
        self.assertEqual(main.wait(1), -signal.SIGTERM)
        self.assertIsNotNone(child.wait(1))
        self.assertIsNone(stranger.poll())
        self.assertEqual(len(self.running()), 1)
        self.assertEqual(list((self.data / 'callas-claude').glob('.novo.*')), [])

    def test_update_does_not_open_a_closed_application(self):
        self.assertEqual(self.run_script().returncode, 0)
        self.publish('2.0.0')
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('Fechando', result.stdout)
        self.assertEqual(self.running(), [])

    def test_application_that_ignores_the_request_is_forced_to_close(self):
        self.assertEqual(self.run_script().returncode, 0)
        process = self.open_app(preexec_fn=lambda: signal.signal(signal.SIGTERM, signal.SIG_IGN))
        self.publish('2.0.0')
        result = self.run_script(edit=lambda text: text.replace('ESPERA=30', 'ESPERA=1'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(process.wait(1), -signal.SIGKILL)
        self.assertEqual(len(self.running()), 1)

    def test_failure_after_closing_reopens_the_previous_version(self):
        self.assertEqual(self.run_script().returncode, 0)
        self.publish('2.0.0')
        # The new version cannot be moved into place; everything else works.
        self.stub('mv', 'case "$*" in *usr/lib/claude-desktop*) exit 1;; esac\nexec /usr/bin/mv "$@"')
        process = self.open_app()
        result = self.run_script()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Não foi possível gravar', result.stderr.splitlines()[-1])
        self.assertIsNotNone(process.wait(1))
        self.assertEqual(len(self.running()), 1)
        self.assertEqual((self.data / 'callas-claude/versao').read_text(), '1.9.0\n')
        self.assertTrue((self.data / 'callas-claude/icones/256x256/apps/claude-desktop.png').is_file())

    def test_interruption_while_replacing_restores_the_previous_version(self):
        self.assertEqual(self.run_script().returncode, 0)
        self.publish('2.0.0')
        self.stub('mv', 'case "$*" in *usr/lib/claude-desktop*) kill -TERM $PPID; exit 1;; esac\nexec /usr/bin/mv "$@"')
        self.open_app()
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertTrue(self.app.exists())
        self.assertEqual(len(self.running()), 1)

    def test_download_failure_does_not_close_the_application(self):
        self.assertEqual(self.run_script().returncode, 0)
        process = self.open_app()
        self.publish('2.0.0')
        deb = next((self.repo / 'apt/stable/pool').iterdir())
        deb.write_bytes(deb.read_bytes() + b'x')
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertIsNone(process.poll())

    def test_command_started_inside_claude_does_not_close_itself(self):
        self.publish('1.9.0', program='bash')
        self.assertEqual(self.run_script().returncode, 0)
        self.publish('2.0.0')
        result = self.run_script(wrap=(str(self.app), '-c', 'bash -s; exit $?'))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('de dentro do Claude', result.stderr)
        self.assertNotIn('Baixando', result.stdout)
        self.assertEqual((self.data / 'callas-claude/versao').read_text(), '1.9.0\n')

    def test_home_reached_through_a_link_like_on_atomic_systems(self):
        real = self.root / 'var'
        self.home.rename(real)
        self.home.symlink_to(real)
        self.assertEqual(self.run_script().returncode, 0)
        process = self.open_app()
        self.publish('2.0.0')
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNotNone(process.wait(1))
        self.assertEqual(len(self.running(self.app.parent.resolve())), 1)

    def test_reopened_application_gets_its_own_scope(self):
        """Closing the Central must not take the application along."""
        self.assertEqual(self.run_script().returncode, 0)
        self.open_app()
        self.publish('2.0.0')
        self.stub('systemd-run', 'echo "$*" >> "$HOME/scope.log"\nwhile [ "$1" != -- ]; do shift; done; shift\nexec "$@"')
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--scope --quiet --collect --unit=app-com.exemplo.Claude-', (self.home / 'scope.log').read_text())
        self.assertEqual(len(self.running()), 1)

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

    def test_debian_closes_and_reopens_around_apt(self):
        package = self.root / 'pacote-apt'
        package.mkdir()
        shutil.copy2(shutil.which('yes'), package / 'claude-desktop')
        self.stub('dpkg-query', 'case "$*" in *claude-desktop*) echo "installed 1.0.0";; *) printf installed;; esac')
        original = SCRIPT.read_text()
        for code in (0, 1):
            with self.subTest(apt=code):
                process = self.open_app(program=package / 'claude-desktop')
                self.stub('sudo', f'case "$*" in *claude.deb) kill -0 {process.pid} 2>/dev/null && '
                                  f'grep -q "State:.*[RS]" /proc/{process.pid}/status && exit 9; exit {code};; esac')
                with patch.object(self, 'isolate', lambda manager: original.replace(
                        "gerenciador() {", "gerenciador() { echo apt; return", 1).replace(
                        '/usr/lib/claude-desktop', str(package))):
                    result = self.run_as('apt')
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertIsNotNone(process.wait(1))
                self.assertEqual(len(self.running(package)), 1)
                self.close_everything()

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
