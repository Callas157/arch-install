"""Execute the chroot configuration in a disposable filesystem.

Uses real Bash/Python/file operations and source scripts; Arch package/hardware
commands are simulated. This is not an Arch installation or a graphical test.
"""
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
UPDATER=ROOT/'programas-callas-os/atualizador'

def installer_part(delimiter):
    source = (ROOT / 'instalar-arch.sh').read_text()
    return source.split(f"<<'{delimiter}'\n", 1)[1].split(f'\n{delimiter}\n', 1)[0]

class InstallerFlowTests(unittest.TestCase):
    def test_browser_profile_is_staged_before_chroot(self):
        installer = (ROOT/'instalar-arch.sh').read_text()
        self.assertIn('bonjourr/callas-profile.json', installer)
        self.assertLess(installer.index('installer_assets/bonjourr/callas-profile.json'),
                        installer.index("<<'CALLAS_CHROOT'"))
        self.assertNotIn('curl -fsSL --retry 2', installer_part('CALLAS_INSTALL_FINISH'))

    def test_no_interactive_aur_commands_in_initial_configuration(self):
        child = installer_part('CALLAS_INSTALL_APPS')
        self.assertNotIn('/dev/tty',child)
        self.assertNotIn('--review',child)
        self.assertNotIn('makepkg -si',child)
        self.assertIn('callas-aur-install "$usuario"',child)

    def test_preflight_and_boot_precede_provisioning(self):
        source = (ROOT / 'instalar-arch.sh').read_text()
        self.assertLess(source.index('baixar_base "${CALLAS_PRELOAD[@]}"'),
                        source.index('wipefs -af "$DISCO"'))
        core = source.index('"$CALLAS_CONFIG" finalizar')
        apps = source.index('"$CALLAS_CONFIG" aplicativos', core)
        self.assertIn('sync -f /mnt/boot', source[core:apps])
        self.assertIn('--prepare-installation', installer_part('CALLAS_INSTALL_FINISH'))
        self.assertNotIn('callas-apps', installer_part('CALLAS_INSTALL_FINISH'))

    def test_official_entry_executes_the_regular_file_of_the_selected_revision(self):
        source = (ROOT / 'instalar-arch.sh').read_text()
        start = source.index('if [[ ! -f ${BASH_SOURCE[0]:-} ]]; then')
        end = source.index('\nfi\n', start) + len('\nfi\n')
        block = source[start:end]
        shell = '''
set -eu
curl() {
  [[ $* == *"/$CALLAS_ASSET_REF/instalar-arch.sh"* ]] || return 89
  printf '%s\\n' 'test -f "${BASH_SOURCE[0]}"; echo "$CALLAS_ASSET_REF"' > "${@: -1}"
}
export -f curl
bash <(printf '%s\\n' "$1" 'exit 99')
'''
        ref = 'a' * 40
        run = subprocess.run(['bash', '-c', shell, 'callas-test', block],
                             env={**os.environ, 'CALLAS_ASSET_REF': ref},
                             capture_output=True, text=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), ref)

    def test_brave_and_spotify_failures_log_and_allow_later_apps(self):
        app_script = installer_part('CALLAS_INSTALL_APPS')
        with tempfile.TemporaryDirectory() as temp:
            libexec = Path(temp)
            for tool, body in (
                ('callas-aur-install', 'printf "AUR %s\\n" "$2"; exit 1'),
                ('callas-native', 'printf "Arch %s\\n" "$2"; exit 1'),
                ('callas-apps', 'printf "Catalog %s\\n" "$2"; exit 1'),
            ):
                fixture = libexec / tool
                fixture.write_text('#!/bin/sh\n' + body + '\n')
                fixture.chmod(0o755)
            code = '''
usuario=fixture
nvidia=1
flatpak() { return 1; }
useradd() { printf '%s\n' 'usuário de compilação já existe' >&2; return 9; }
aviso() { printf '%s\\n' "$*"; }
'''
            script = app_script.replace('/usr/local/libexec/callas-aur-install', str(libexec / 'callas-aur-install'))
            result = subprocess.run(['bash', '-ec', code + script],
                                    env={**os.environ, 'libexec': str(libexec)},
                                    text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            for app in ('steam', 'discord', 'shotcut', 'brave-origin-bin', 'brave-bin', 'spotify', 'xone-dkms'):
                self.assertIn(app, result.stdout)
            self.assertIn('Pendente via AUR: spotify', result.stdout)
            self.assertIn('Catalog flatpaks', result.stdout)

    def test_app_stage_can_start_bubblewrap_after_switching_root(self):
        if not all(shutil.which(tool) for tool in ('bwrap', 'unshare', 'pivot_root', 'chroot')):
            self.skipTest('Linux namespace tools unavailable')
        namespace = ['unshare', '--map-root-user', '--mount', '--pid', '--fork',
                     '--kill-child', '--propagation', 'private']
        probe = subprocess.run([*namespace, 'true'], capture_output=True)
        if probe.returncode:
            self.skipTest('user namespace unavailable')
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for directory in ('usr', 'dev', 'etc', 'proc', 'run', 'sys', 'tmp'):
                (root / directory).mkdir()
            for link in ('bin', 'lib', 'lib64'):
                (root / link).symlink_to(f'/usr/{link}')
            (root / 'etc/resolv.conf').symlink_to('/run/systemd/resolve/resolv.conf')

            bootstrap = '''
mount --bind "$1" "$1"
mount --bind /usr "$1/usr"
if chroot "$1" /usr/bin/unshare --user -- /usr/bin/true; then
  echo "A regular chroot unexpectedly allowed a user namespace" >&2
  exit 1
fi
if [[ ! -d /sys ]]; then
  # Some CI sandboxes do not expose sysfs. All other mounts are real.
  mount() {
    if [[ $1 == --rbind && $2 == /sys ]]; then
      command mount -t tmpfs tmpfs "$3"
    else
      command mount "$@"
    fi
  }
  export -f mount
fi
exec unshare --mount --pid --fork --kill-child --propagation private \\
  /usr/bin/bash -c "$2" callas-apps "$1" /usr/bin/bash -ec "$3"
'''
            check = '''
test "$SYSTEMD_OFFLINE" = 1
test -f /etc/resolv.conf
exec bwrap --unshare-user --disable-userns --ro-bind / / -- /usr/bin/true
'''
            result = subprocess.run([
                *namespace, 'bash', '-ec', bootstrap, 'callas-test', temp,
                installer_part('CALLAS_INSTALL_APPS_ROOT'), check,
            ], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse((root / 'run/systemd').exists())

    def test_outer_error_handler_keeps_log_and_marks_incomplete_installation(self):
        text=(ROOT/'instalar-arch.sh').read_text()
        handler=text[text.index('finish_installation() {'):text.index('exec 3>&1 4>&2')]
        self.assertIn('installation-failed',handler)
        self.assertIn('callas-logs --export',handler)
        self.assertIn('"$CALLAS_INSTALL_LOG"',handler)
        self.assertIn('trap finish_installation EXIT',text)
    def test_exit_handler_exports_failure_log_and_preserves_exit_status(self):
        text=(ROOT/'instalar-arch.sh').read_text()
        handler=text[text.index('finish_installation() {'):text.index('exec 3>&1 4>&2')]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'target'; logger=root/'usr/local/libexec/callas-logs';logger.parent.mkdir(parents=True)
            logger.write_text('#!/bin/sh\nexit 0\n');logger.chmod(0o755)
            log=Path(temp)/'installer.log';log.write_text('Exact failure diagnostic\n')
            export=Path(temp)/'exported'
            for status, owns in ((17, '0'), (17, '1'), (0, '1')):
                code='''mountpoint() { return 0; }
arch-chroot() { printf 'exported\\n' >> "$EXPORT_MARKER"; }
USUARIO=fixture
true &
CALLAS_INSTALL_LOG_PID=$!
exec 3>&1 4>&2
'''+handler.replace('/mnt',str(root))+f'\ntrap finish_installation EXIT\nexit {status}\n'
                result=subprocess.run(['bash','-eu','-c',code],env=dict(os.environ,CALLAS_INSTALL_LOG=str(log),EXPORT_MARKER=str(export),CALLAS_OWNS_TARGET=owns),capture_output=True,text=True)
                self.assertEqual(result.returncode,status,result.stderr)
                if owns == '0':
                    self.assertFalse(export.exists())
                    self.assertFalse((root/'var').exists())
                    continue
                self.assertEqual((root/'var/lib/callas-os/installation-failed').exists(),status!=0)
                self.assertTrue(export.exists())
                files=list((root/'var/log/callas-os/Instalacao').glob('*.log'))
                self.assertTrue(files);self.assertEqual(files[0].read_text(),log.read_text())
    def test_full_configuration_reaches_theme_brave_session_and_tools(self):
        if not shutil.which('bwrap'): self.skipTest('bwrap unavailable')
        probe=subprocess.run(['bwrap','--unshare-user','--uid','0','--gid','0','--ro-bind','/','/','--','true'],capture_output=True)
        if probe.returncode: self.skipTest('user namespace unavailable')
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            for name in ('etc','etc/sudoers.d','etc/systemd','etc/default','var/tmp','var/log','boot/grub','home/fixture/.config','home/fixture/.local/bin','opt/brave-bin','opt/brave-origin-bin','share/callas-os/grub','share/plymouth/themes','local/bin','local/libexec','local/share/callas-os/security-stage','fakebin','modules/main','modules/lts'):
                (base/name).mkdir(parents=True,exist_ok=True)
            for name,content in {'etc/locale.gen':'#pt_BR.UTF-8 UTF-8\n#en_US.UTF-8 UTF-8\n','etc/pacman.conf':'[options]\n#[multilib]\n#Include = /etc/pacman.d/mirrorlist\n','etc/pam.d/sddm':'pam_kwallet\n','etc/mkinitcpio.conf':'HOOKS=()\nMODULES=()\n','etc/grub.d/10_linux':'placeholder'}.items():
                path=base/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(content)
            grub_assets = ('theme.txt', 'background.png', 'loading.cfg',
                           'midnight-title.pf2', 'midnight-menu.pf2', 'midnight-caption.pf2',
                           'selection_c.png', 'selection_w.png', 'selection_e.png', 'LICENSE-DejaVu.txt')
            for name in grub_assets:
                shutil.copyfile(ROOT/'assets/grub'/name, base/'share/callas-os/grub'/name)
            (base/'etc/passwd').write_text('root:x:0:0:root:/root:/bin/bash\nfixture:x:0:0:test:/home/fixture:/bin/bash\nsddm:x:0:0:test:/var/lib/sddm:/bin/bash\n')
            (base/'etc/group').write_text('root:x:0:\nfixture:x:0:\nsddm:x:0:\n')
            for name in ('vmlinuz-linux','vmlinuz-linux-lts','initramfs-linux.img','initramfs-linux-lts.img'): (base/'boot'/name).write_text('data')
            for folder, package in (('main','linux'),('lts','linux-lts')):
                (base/'modules'/folder/'pkgbase').write_text(package)
                (base/'modules'/folder/'vmlinuz').write_text('kernel')
                (base/'boot'/('vmlinuz-'+package)).write_text('kernel')
            checker=(UPDATER/'callas-kernel-check.sh').read_text().replace('/usr/lib/modules','/callas-test-modules').replace('export PATH=/usr/bin:/bin','export PATH=/callas-test-bin:/usr/bin:/bin')
            (base/'local/libexec/callas-kernel-check').write_text(checker)
            (base/'local/libexec/callas-kernel-check').chmod(0o755)
            (base/'local/libexec/callas-logs').write_text('#!/bin/sh\ncat >> /var/log/kernel-recorded.log\n')
            (base/'local/libexec/callas-logs').chmod(0o755)
            fake='''#!/usr/bin/python3
import os,sys,json,configparser
from pathlib import Path
name=Path(sys.argv[0]).name;a=sys.argv[1:]
with open('/var/log/events','a') as f: f.write(name+' '+repr(a)+'\\n')
if name=='runuser': os.execvp(a[a.index('--')+1],a[a.index('--')+1:])
if name=='findmnt': print('vfat' if 'FSTYPE' in a else 'EFI-UUID')
elif name=='lsinitcpio': print('usr/lib/modules/'+('lts' if a[-1].endswith('linux-lts.img') else 'main')+'/kernel/fixture.ko')
elif name=='dkms':
 if a not in (['autoinstall','-k','main'],['autoinstall','-k','lts']):
  print('Missing ISO headers: DKMS targeted the running ISO kernel',file=sys.stderr);sys.exit(1)
elif name=='gpg' and '--show-keys' in a: print('fpr:::::::::E1096BCBFF6D418796DE78515384CE82BA52C83A:')
elif name=='curl' and '-o' in a:
 p=Path(a[a.index('-o')+1]);p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{}')
elif name=='grub-mkconfig':
 p=Path(a[a.index('-o')+1]);p.write_text(__import__('subprocess').check_output(['/bin/sh','/etc/grub.d/09_callas'],text=True))
elif name=='grub-install':
 for name in ('/boot/grub/x86_64-efi/normal.mod','/boot/EFI/BOOT/BOOTX64.EFI'):
  p=Path(name);p.parent.mkdir(parents=True,exist_ok=True);p.write_text('boot')
elif name=='kreadconfig6': print('emptySession')
elif name=='kwriteconfig6':
 p=Path(os.environ['HOME'])/'.config'/a[a.index('--file')+1];p.parent.mkdir(parents=True,exist_ok=True)
 cfg=configparser.ConfigParser(interpolation=None,strict=False);cfg.optionxform=str
 if p.exists():cfg.read(p)
 groups=[a[i+1] for i,x in enumerate(a) if x=='--group'];section=']['.join(groups)
 if not cfg.has_section(section):cfg.add_section(section)
 cfg.set(section,a[a.index('--key')+1],a[-1])
 with p.open('w') as f:cfg.write(f)
'''
            for command in ('pacman','pacman-key','locale-gen','hwclock','visudo','chown','systemctl','udevadm','runuser','flatpak','findmnt','grub-mkconfig','grub-install','grub-script-check','plymouth-set-default-theme','mkinitcpio','lsinitcpio','modinfo','dkms','mountpoint','useradd','curl','gpg','xdg-user-dirs-update','plasma-apply-lookandfeel','kwriteconfig6','kreadconfig6','steam','discord','solaar','dbus-run-session'):
                path=base/'fakebin'/command;path.write_text(fake);path.chmod(0o755)
            (base/'fakebin/python').symlink_to('/usr/bin/python3')
            (base/'fakebin/awk').symlink_to('/usr/bin/mawk')
            for command in ('callas-aur-install','callas-native','callas-apps','callas-kde-desligamento-login','callas-nekofetch','callas-storage-setup'):
                path=base/'local/libexec'/command;path.write_text('#!/bin/sh\nprintf "%s\\n" "'+command+' $*" >> /var/log/events\n');path.chmod(0o755)
            for name,source in [('callas-monitores','monitores/callas-monitores.py'),('callas-janelas','janelas/callas-janelas.py'),('callas-inicio-kde','sessao/callas-inicio-kde.sh')]:
                text=(ROOT/'programas-callas-os'/source).read_text()
                # Simulated runuser remains UID 0 in a single-UID user namespace.
                if name=='callas-inicio-kde': text=text.replace('if (( EUID == 0 )); then','if false; then')
                path=base/'local/libexec'/name;path.write_text(text);path.chmod(0o755)
            stage=base/'local/share/callas-os/security-stage'
            keys = base / 'var/lib/sbctl/keys/db'
            keys.mkdir(parents=True)
            (keys / 'db.key').write_text('fixture\n')
            signer = (UPDATER / 'callas-secure-boot.py').read_text()
            # Keep the real command dispatcher, root check and lock. Replace
            # only the calls that need actual kernels and writable UEFI.
            marker = "if __name__ == '__main__':"
            signer = signer.replace(marker, '''def prepare(*, installation=False):
    assert installation
    with Path('/var/log/events').open('a') as events:
        events.write('signed boot\\n')

''' + marker)
            (stage / 'callas-secure-boot.py').write_text(signer)
            self.assertFalse((base / 'local/libexec/callas-secure-boot').exists())
            shutil.copy(UPDATER/'callas-kde-defaults.py',stage/'callas-kde-defaults.py')
            shutil.copy(ROOT/'assets/profile-pictures/callas-profile.png',stage/'callas-profile.png')
            shutil.copy(UPDATER/'callas-boot-theme.py',stage/'callas-boot-theme.py')
            boot_theme = base/'local/libexec/callas-boot-theme'
            shutil.copyfile(UPDATER/'callas-boot-theme.py', boot_theme)
            boot_theme.chmod(0o755)
            (base/'local/libexec/callas-kernel-policy').write_text('#!/bin/sh\n[ "$1" = --nvidia-installed-version ]\n')
            (base/'local/libexec/callas-kernel-policy').chmod(0o755)
            (base/'share/callas-os/bonjourr-profile.json').write_text('{}')
            shutil.copy(UPDATER/'callas-version.py',stage/'callas-version.py')
            shutil.copy(UPDATER/'callas-version.py',base/'local/libexec/callas-version');(base/'local/libexec/callas-version').chmod(0o755)
            browser=(UPDATER/'callas-browser.py').read_text().replace("if os.geteuid() == 0: raise ValueError('Configure o perfil como usuário normal.')", "if False: raise ValueError('Configure o perfil como usuário normal.')")
            (base/'local/libexec/callas-browser').write_text(browser); (base/'local/libexec/callas-browser').chmod(0o755)
            desktop=base/'share/applications/brave-origin.desktop'; desktop.parent.mkdir(parents=True,exist_ok=True)
            desktop.write_text('[Desktop Entry]\nType=Application\nName=Brave Origin\n')
            (stage/'VERSION').write_text('3.2.2\n');(stage/'commit').write_text('a'*40+'\n')
            (stage/'callas-security.sh').write_text('mkdir -p /usr/local/share/applications\nprintf "[Desktop Entry]\\nExec=/usr/local/libexec/put-update --menu\\n" > /usr/local/share/applications/io.github.Callas157.AtualizadorDoSistema.desktop\n/usr/local/libexec/callas-kernel-check\n')
            config_dir = base / 'local/share/callas-os'
            for name, delimiter in (
                ('config', 'CALLAS_CHROOT'),
                ('preparar', 'CALLAS_INSTALL_PREPARE'),
                ('aplicativos', 'CALLAS_INSTALL_APPS'),
                ('finalizar', 'CALLAS_INSTALL_FINISH'),
                ('personalizar', 'CALLAS_INSTALL_APP_DEFAULTS'),
            ):
                (config_dir / f'install-{name}.sh').write_text(installer_part(delimiter))
            invocation=['bwrap','--unshare-user','--uid','0','--gid','0','--unshare-pid','--unshare-ipc','--unshare-uts','--die-with-parent','--tmpfs','/','--ro-bind','/usr','/usr','--symlink','usr/bin','/bin','--ro-bind','/lib','/lib','--ro-bind','/lib64','/lib64','--tmpfs','/tmp','--dir','/root','--dir','/run','--proc','/proc','--dev','/dev']
            for source,target in [('etc','/etc'),('var','/var'),('boot','/boot'),('home','/home'),('opt','/opt'),('share','/usr/share'),('local','/usr/local'),('fakebin','/callas-test-bin'),('modules','/callas-test-modules')]:
                invocation+=['--bind',str(base/source),target]
            phases = '''
for phase in preparar finalizar aplicativos personalizar; do
  /usr/bin/bash /usr/local/share/callas-os/install-config.sh "$phase" "$@"
done
'''
            invocation+=['--setenv','PATH','/callas-test-bin:/usr/bin:/bin','--setenv','XDG_CONFIG_HOME','/home/fixture/.config','--setenv','HOME','/root','--','/usr/bin/bash','-ec',phases,'callas-test','fixture','UTC','pt_BR.UTF-8','us','host','rootuuid','0','0']
            # Replay the reported failure with the old unqualified DKMS
            # call. Then execute the same complete child with the real fixed
            # checker; only package/hardware commands remain simulated.
            checker_path=base/'local/libexec/callas-kernel-check'
            checker_path.write_text(checker.replace('dkms autoinstall -k "$release"','dkms autoinstall'))
            broken_kernel=subprocess.run(invocation,capture_output=True,text=True,timeout=30)
            self.assertNotEqual(broken_kernel.returncode,0,broken_kernel.stdout+broken_kernel.stderr)
            self.assertIn('Missing ISO headers',broken_kernel.stdout+broken_kernel.stderr)
            self.assertIn('configuração interna interrompida',broken_kernel.stderr)
            self.assertNotEqual(json.loads((base/'etc/callas-os/release.json').read_text())['status'],'complete')
            (base/'etc/sudoers.d/10-wheel').chmod(0o640)
            checker_path.write_text(checker)
            (base/'var/log/events').unlink()
            result=subprocess.run(invocation,capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr)
            self.assertIn('Kernels padrão e LTS, initramfs e boot verificados.',result.stdout)
            self.assertIn('GRUB_TIMEOUT=5\n', (base/'etc/default/grub').read_text())
            for name in grub_assets:
                self.assertEqual((base/'boot/grub/themes/callas'/name).read_bytes(),
                                 (ROOT/'assets/grub'/name).read_bytes())
            events=(base/'var/log/events').read_text()
            self.assertIn("dkms ['autoinstall', '-k', 'main']",events)
            self.assertIn("dkms ['autoinstall', '-k', 'lts']",events)
            self.assertFalse((base/'var/lib/callas-os/kernel-check-failed').exists())
            self.assertIn('BreezeDark',(base/'home/fixture/.config/kdeglobals').read_text())
            locker = base/'home/fixture/.config/kscreenlockerrc'
            self.assertIn('file:///usr/share/callas-os/lockscreen/background.jpg', locker.read_text())
            preferences=json.loads((base/'opt/brave-bin/initial_preferences').read_text())
            self.assertFalse(preferences['browser']['custom_chrome_frame'])
            self.assertIn('kActionTabSearch',preferences['toolbar']['pinned_actions'])
            self.assertEqual(preferences,json.loads((base/'opt/brave-origin-bin/initial_preferences').read_text()))
            self.assertIn('brave-origin.desktop',(base/'home/fixture/.config/mimeapps.list').read_text())
            self.assertIn('callas-aur-install fixture brave-origin-bin',events)
            self.assertLess(events.index('signed boot\n'), events.index('callas-aur-install fixture brave-origin-bin'))
            self.assertNotIn('callas-aur-install fixture brave-bin',events)
            self.assertTrue((base/'local/share/applications/io.github.Callas157.Monitores.desktop').exists())
            self.assertTrue((base/'local/share/applications/io.github.Callas157.AtualizadorDoSistema.desktop').exists())
            self.assertEqual(json.loads((base/'etc/callas-os/release.json').read_text())['status'],'complete')

spec=importlib.util.spec_from_file_location('initial_aur',UPDATER/'callas-aur-install.py')
aur=importlib.util.module_from_spec(spec);spec.loader.exec_module(aur)

class InitialAurTests(unittest.TestCase):
    def setUp(self):
        uid, gid = os.getuid(), os.getgid()
        if uid == 0:
            self.skipTest('test needs an unprivileged fixture owner')
        builder = types.SimpleNamespace(pw_uid=uid, pw_gid=gid, pw_dir='/var/empty/callas-aur',
                                        pw_shell='/usr/bin/nologin')
        requester = types.SimpleNamespace(pw_uid=uid + 1, pw_gid=gid + 1, pw_dir='/home/fixture')
        self.enterContext(patch.object(aur.pwd, 'getpwnam', side_effect=lambda user:
                                      builder if user == 'callas-aur' else requester))
        self.enterContext(patch.object(aur.grp, 'getgrgid', return_value=types.SimpleNamespace(gr_name='callas-aur')))
        self.enterContext(patch.object(aur.os, 'getgrouplist', return_value=[gid]))

    def test_workspace_provisions_a_private_keyring_with_the_public_spotify_key(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            public_key = path / 'spotify.gpg'
            public_key.touch()
            with patch.object(aur, 'SPOTIFY_KEY', public_key):
                work = aur.Installer('fixture').workspace(path)
            keyring = work / 'home/.gnupg'
            self.assertEqual(keyring.stat().st_mode & 0o777, 0o700)
            self.assertEqual((keyring / 'gpg.conf').read_text(), f'keyring {public_key}\n')

    def test_upgrade_rebuilds_an_installed_package_that_a_plain_install_skips(self):
        installer = aur.Installer('fixture')
        with patch.object(installer, 'missing', return_value=False), \
                patch.object(aur.urllib.request, 'urlopen', side_effect=OSError('AUR consultado')):
            installer.install('app')
            with self.assertRaisesRegex(OSError, 'AUR consultado'):
                installer.install('app', upgrade=True)

    def test_upgrade_option_reaches_every_requested_package(self):
        with patch.object(aur.os, 'geteuid', return_value=0), patch.dict(aur.os.environ), \
                patch.object(aur, 'Installer') as installer:
            for arguments, upgrade in ((['app'], False), (['--upgrade', 'app'], True)):
                with patch.object(aur.sys, 'argv', ['aur', 'fixture', *arguments]):
                    aur.main()
                installer.return_value.install.assert_called_with('app', upgrade=upgrade)

    def test_new_maintainer_stops_the_build_before_the_recipe_is_downloaded(self):
        response = json.dumps({'results': [{'Name': 'app', 'PackageBase': 'app', 'Maintainer': 'intruso'}]}).encode()
        installer = aur.Installer('fixture')
        policy = aur.native_policy()
        with tempfile.TemporaryDirectory() as temp:
            policy.AUR_TRUST = Path(temp) / 'trust.json'
            policy.remember_aur_maintainers({'app': 'autor'})
            with patch.object(aur, 'native_policy', return_value=policy), \
                    patch.object(installer, 'missing', return_value=False), \
                    patch.object(aur, 'run') as run, \
                    patch.object(aur.urllib.request, 'urlopen', return_value=io.BytesIO(response)):
                with self.assertRaisesRegex(ValueError, 'mantenedor'):
                    installer.install('app', upgrade=True)
            run.assert_not_called()

    def test_complete_initial_build_installs_dependencies_as_root_without_prompts(self):
        installed=set(); calls=[]
        recipe='pkgname = app\ndepends = native-lib>=2\n'
        def simulate(args,**kwargs):
            calls.append(args)
            if args[0]=='/usr/bin/runuser':
                sandbox=args.index('/usr/bin/bwrap')
                work=Path(args[args.index('--bind', sandbox)+1])
                command=args[args.index('--', sandbox)+1:]
                self.assertEqual(args[1:3], ['-u', 'callas-aur'])
                self.assertEqual(kwargs['cwd'], '/')
                self.assertEqual('FAKEROOTDONTTRYCHOWN=1' in args[:sandbox],
                                 command[0] == '/usr/bin/makepkg')
                if command[0]=='/usr/bin/git':
                    if 'clone' in command:
                        (work / command[-1]).mkdir()
                    elif command[1] == 'rev-parse':
                        return types.SimpleNamespace(returncode=0, stdout='a'*40+'\n', stderr='')
                    elif command[1] == 'show':
                        self.assertEqual(command[2], 'a'*40+':.SRCINFO')
                        return types.SimpleNamespace(returncode=0, stdout=recipe, stderr='')
                if command[0]=='/usr/bin/makepkg':
                    self.assertNotIn('--syncdeps',command);self.assertNotIn('--install',command)
                    self.assertIn('--noconfirm',command)
                    (work/'out/app-1-1-x86_64.pkg.tar.zst').write_bytes(b'package')
                    (work/'out/app-debug-1-1-x86_64.pkg.tar.zst').write_bytes(b'debug')
                return types.SimpleNamespace(returncode=0,stdout='',stderr='')
            if args[1]=='-T':
                name=args[2].split('>=')[0]
                return types.SimpleNamespace(returncode=0 if name in installed else 127,stdout='',stderr='')
            if args[1]=='-Si': return types.SimpleNamespace(returncode=0,stdout='',stderr='')
            if '-S' in args: installed.add('native-lib')
            if args[1]=='-Qp': return types.SimpleNamespace(returncode=0,stdout=('app-debug' if 'app-debug' in args[-1] else 'app')+' 1-1\n',stderr='')
            if '-U' in args:
                self.assertIn('--noconfirm',args);self.assertFalse(any('app-debug-' in a for a in args))
                self.assertEqual(Path(args[-1]).parent.name, 'packages')
                self.assertEqual(Path(args[-1]).read_bytes(), b'package')
                installed.add('app')
            return types.SimpleNamespace(returncode=0,stdout='',stderr='')

        def build_directory(**options):
            # Keep the real filesystem checks in a directory writable by the test runner.
            options.pop('dir', None)
            return tempfile.TemporaryDirectory(**options)

        response=json.dumps({'results':[{'Name':'app','PackageBase':'app','Maintainer':'autor'}]}).encode()
        policy = aur.native_policy()
        trust = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'trust.json'
        policy.AUR_TRUST = trust
        checked = self.enterContext(patch.object(policy, 'check_install_script'))
        with (
            patch.object(aur, 'native_policy', return_value=policy),
            patch.object(aur, 'tempfile', types.SimpleNamespace(TemporaryDirectory=build_directory)),
            patch.object(aur, 'run', side_effect=simulate),
            patch.object(aur.urllib.request, 'urlopen', return_value=io.BytesIO(response)),
        ):
            aur.Installer('fixture').install('app')
        self.assertEqual(installed,{'native-lib','app'})
        self.assertEqual([Path(call.args[0]).name for call in checked.call_args_list], ['app-1-1-x86_64.pkg.tar.zst'])
        self.assertEqual(json.loads(trust.read_text()), {'app': 'autor'})
        self.assertFalse(any('sudo' in arg or '--review'==arg for call in calls for arg in call))
    def test_metadata_keeps_dependencies_and_checks_pgp(self):
        deps,packages,keys=aur.metadata('pkgname = app\ndepends = libfoo>=2\nmakedepends_x86_64 = git\nvalidpgpkeys = '+'A'*40)
        self.assertEqual(deps,['libfoo>=2','git']);self.assertEqual(packages,['app']);self.assertEqual(keys,['A'*40])
        with self.assertRaises(ValueError): aur.metadata('pkgname = app\ndepends = --overwrite\n')
    def test_build_commands_have_no_sudo_and_no_new_privileges(self):
        installer=aur.Installer('fixture')
        with tempfile.TemporaryDirectory() as temporary, patch.object(aur,'run') as run:
            installer.as_user(['/usr/bin/makepkg','--noconfirm'], work=Path(temporary))
        command=run.call_args.args[0]
        self.assertIn('--no-new-privs',command);self.assertNotIn('sudo',command)
        self.assertIn('--unshare-user', command)
        self.assertIn('--disable-userns', command)
    def test_package_query_failures_are_not_treated_as_missing_dependencies(self):
        installer=aur.Installer('fixture')
        with patch.object(aur,'run',return_value=types.SimpleNamespace(returncode=1,stderr='broken database')):
            with self.assertRaises(RuntimeError): installer.missing('app')

if __name__=='__main__':unittest.main()
