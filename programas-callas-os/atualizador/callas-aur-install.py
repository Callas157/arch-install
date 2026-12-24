#!/usr/bin/python3
"""Build AUR packages in an isolated workspace."""
import grp
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

NAME = re.compile(r'[A-Za-z0-9@_+][A-Za-z0-9@_.+\-]*\Z')
DEPENDENCY = re.compile(r'[A-Za-z0-9@_+][A-Za-z0-9@_.+\-]*(?:[<>=]+[A-Za-z0-9.:_+~\-]+)?\Z')
PINNED = {'nvidia-utils','nvidia-open-dkms','nvidia-open','nvidia-open-lts','lib32-nvidia-utils','nvidia-settings','libxnvctrl','opencl-nvidia','lib32-opencl-nvidia'}
BUILD_USER = 'callas-aur'
SPOTIFY_KEY = Path('/usr/local/share/callas-os/aur-keys/spotify.gpg')
SANDBOX_WORK = Path('/tmp/callas-aur')
METADATA_LIMIT = 1024 * 1024

def run(args, capture=False, check=True, cwd=None):
    print('+ ' + ' '.join(map(str,args)), flush=True)
    return subprocess.run(args, cwd=cwd, stdin=subprocess.DEVNULL, text=True,
                          stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.PIPE if capture else None, check=check)

def metadata(text):
    dependencies, packages, keys = [], [], []
    for line in text.splitlines():
        key, sep, value = line.strip().partition(' = ')
        if not sep: continue
        if key in ('depends','makedepends','checkdepends','depends_x86_64','makedepends_x86_64','checkdepends_x86_64'):
            if not DEPENDENCY.fullmatch(value): raise ValueError('Dependência inválida')
            if value not in dependencies: dependencies.append(value)
        elif key == 'pkgname':
            if not NAME.fullmatch(value): raise ValueError('Nome de pacote inválido')
            packages.append(value)
        elif key == 'validpgpkeys':
            if not re.fullmatch(r'[0-9A-Fa-f]{40}|[0-9A-Fa-f]{64}',value): raise ValueError('Fingerprint inválido')
            keys.append(value)
    if not packages: raise ValueError('.SRCINFO sem pacotes')
    return dependencies, packages, keys

def native_policy():
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec, spec_from_loader
    path = Path(__file__).with_name('callas-native.py')
    if not path.is_file():
        path = Path(__file__).with_name('callas-native')
    spec = spec_from_loader('callas_native_policy', SourceFileLoader('callas_native_policy', str(path)))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Installer:
    def __init__(self,user):
        requester = pwd.getpwnam(user)
        self.account = pwd.getpwnam(BUILD_USER)
        if (not requester.pw_uid or requester.pw_uid == self.account.pw_uid
                or not self.account.pw_uid or not self.account.pw_gid
                or self.account.pw_dir != '/var/empty/callas-aur'
                or self.account.pw_shell != '/usr/bin/nologin'
                or grp.getgrgid(self.account.pw_gid).gr_name != BUILD_USER
                or set(os.getgrouplist(BUILD_USER, self.account.pw_gid)) != {self.account.pw_gid}):
            raise ValueError('Conta dedicada de compilação do AUR inválida')
        self.visiting = set()

    def as_user(self, args, *, work, checkout=False, **kwargs):
        env = ['PATH=/usr/bin:/bin', f'HOME={SANDBOX_WORK}/home', 'USER=' + BUILD_USER,
               'LOGNAME=' + BUILD_USER, 'LANG=C.UTF-8', 'GIT_TERMINAL_PROMPT=0',
               f'XDG_CACHE_HOME={SANDBOX_WORK}/cache', f'PKGDEST={SANDBOX_WORK}/out',
               f'SRCDEST={SANDBOX_WORK}/sources']
        if args[0] == '/usr/bin/makepkg':
            # Fakeroot records package ownership itself. The sandbox cannot chown
            # files to unmapped IDs such as 0, which returns EINVAL instead of EPERM.
            env.append('FAKEROOTDONTTRYCHOWN=1')
        sandbox = ['/usr/bin/bwrap', '--unshare-user', '--unshare-pid', '--unshare-ipc',
                   '--unshare-uts', '--disable-userns', '--new-session', '--die-with-parent',
                   '--ro-bind', '/', '/', '--proc', '/proc', '--dev', '/dev',
                   '--tmpfs', '/home', '--tmpfs', '/root', '--tmpfs', '/tmp', '--tmpfs', '/var/tmp',
                   '--bind', str(work), str(SANDBOX_WORK), '--chdir',
                   str(SANDBOX_WORK / 'source' if checkout else SANDBOX_WORK)]
        return run(['/usr/bin/runuser', '-u', BUILD_USER, '--', '/usr/bin/setpriv', '--no-new-privs',
                    '/usr/bin/env', '-i', *env, *sandbox, '--', *args], cwd='/', **kwargs)

    def workspace(self, directory):
        work = directory / 'work'
        work.mkdir(mode=0o700)
        for name in ('home', 'cache', 'out', 'sources'):
            path = work / name
            path.mkdir(mode=0o700)
            os.chown(path, self.account.pw_uid, self.account.pw_gid)
        # A fresh GnuPG home auto-enables keyboxd. Its database can retain a
        # lock when Bubblewrap tears down the PID namespace between commands.
        keyring = work / 'home/.gnupg'
        keyring.mkdir(mode=0o700)
        os.chown(keyring, self.account.pw_uid, self.account.pw_gid)
        if SPOTIFY_KEY.is_file():
            config = keyring / 'gpg.conf'
            config.write_text(f'keyring {SPOTIFY_KEY}\n', encoding='ascii')
            os.chown(config, self.account.pw_uid, self.account.pw_gid)
        os.chown(work, self.account.pw_uid, self.account.pw_gid)
        directory.chmod(0o711)
        return work

    def stage_packages(self, directory, work, expected):
        destination = directory / 'packages'
        destination.mkdir(mode=0o700)
        archives = {}
        work_fd = os.open(work, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            out_fd = os.open('out', os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=work_fd)
            try:
                for filename in sorted(os.listdir(out_fd)):
                    if not Path(filename).match('*.pkg.tar.*') or filename.endswith('.sig'):
                        continue
                    fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=out_fd)
                    target = destination / filename
                    with os.fdopen(fd, 'rb') as stream:
                        info = os.fstat(stream.fileno())
                        if (not stat.S_ISREG(info.st_mode) or info.st_uid != self.account.pw_uid
                                or not 0 < info.st_size <= 8 * 1024**3):
                            raise ValueError('Artefato de compilação inválido')
                        target_fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                        with os.fdopen(target_fd, 'wb') as output:
                            shutil.copyfileobj(stream, output)
                        if target.stat().st_size != info.st_size:
                            raise ValueError('Artefato alterado durante a preparação')
                    fields = run(['/usr/bin/pacman', '-Qp', str(target)], capture=True).stdout.split()
                    if len(fields) == 2 and fields[0].endswith('-debug') and fields[0][:-6] in expected:
                        continue
                    if len(fields) != 2 or fields[0] not in expected or fields[0] in PINNED or fields[0] in archives:
                        raise ValueError('Pacote produzido inesperado')
                    archives[fields[0]] = str(target)
            finally:
                os.close(out_fd)
        finally:
            os.close(work_fd)
        return archives
    def missing(self,dependency):
        if not DEPENDENCY.fullmatch(dependency): raise ValueError('Dependência inválida')
        result = run(['/usr/bin/pacman','-T',dependency],capture=True,check=False)
        if result.returncode not in (0,127): raise RuntimeError(result.stderr or 'Consulta de dependência falhou')
        return result.returncode != 0
    def install(self,package,dependency=False,upgrade=False):
        if not NAME.fullmatch(package) or package in PINNED: raise ValueError('Pacote inválido ou NVIDIA bloqueada')
        if not upgrade and not self.missing(package): return
        if package in self.visiting or len(self.visiting) >= 16: raise ValueError('Ciclo de dependências no AUR')
        self.visiting.add(package)
        try:
            query = 'https://aur.archlinux.org/rpc/v5/info?' + urllib.parse.urlencode({'arg[]':package})
            request = urllib.request.Request(query,headers={'User-Agent':'CallasOS-Installer'})
            with urllib.request.urlopen(request,timeout=60) as response:
                data = response.read(1024*1024+1)
            if len(data)>1024*1024: raise ValueError('Resposta AUR excedeu o limite')
            info = json.loads(data)
            result = next((item for item in info.get('results',[]) if item.get('Name')==package),None)
            if not result or not NAME.fullmatch(result.get('PackageBase','')): raise ValueError('Pacote não encontrado no AUR: '+package)
            base = result['PackageBase']
            policy = native_policy()
            problem = policy.aur_maintainer_problem(result)
            if problem: raise ValueError(problem)
            with tempfile.TemporaryDirectory(prefix='callas-aur-install-',dir='/var/tmp') as temp:
                directory = Path(temp)
                work = self.workspace(directory)
                self.as_user(['/usr/bin/git', '-c', 'core.hooksPath=/dev/null', 'clone', '--depth=1',
                              'https://aur.archlinux.org/' + base + '.git', 'source'], work=work)
                ref = self.as_user(['/usr/bin/git', 'rev-parse', 'HEAD'], work=work, checkout=True,
                                   capture=True).stdout.strip()
                if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', ref):
                    raise ValueError('Referência do AUR inválida')
                print(f'AUR: {base} no commit {ref}', flush=True)
                text = self.as_user(['/usr/bin/git', 'show', ref + ':.SRCINFO'], work=work,
                                    checkout=True, capture=True).stdout
                if len(text) > METADATA_LIMIT:
                    raise ValueError('.SRCINFO excedeu o limite')
                dependencies, expected, keys = metadata(text)
                for requirement in dependencies:
                    if not self.missing(requirement): continue
                    name=re.split(r'[<>=]',requirement,maxsplit=1)[0]
                    if name in PINNED: raise ValueError('Dependência exigiria mudar a NVIDIA')
                    repo=run(['/usr/bin/pacman','-Si',name],capture=True,check=False)
                    if repo.returncode == 0:
                        native_policy().guarded_transaction(['-S','--needed','--noconfirm','--asdeps',requirement], runner=run)
                    else: self.install(name,dependency=True)
                    if self.missing(requirement): raise ValueError('Versão de dependência não satisfeita: '+requirement)
                for key in keys:
                    available=self.as_user(['/usr/bin/gpg','--batch','--list-keys',key],work=work,capture=True,check=False)
                    if available.returncode:
                        self.as_user(['/usr/bin/gpg','--batch','--keyserver','hkps://keyserver.ubuntu.com','--recv-keys',key],work=work)
                # No -s/-i: makepkg never invokes sudo/pacman. Root handles those steps.
                self.as_user(['/usr/bin/makepkg','--cleanbuild','--force','--noconfirm','--log'],
                             work=work, checkout=True)
                archives = self.stage_packages(directory, work, expected)
                if package not in archives: raise ValueError('Pacote solicitado não foi produzido')
                for archive in archives.values(): policy.check_install_script(archive)
                policy.guarded_transaction(['-U','--needed','--noconfirm',*(['--asdeps'] if dependency else []),*archives.values()], runner=run)
                policy.remember_new_aur([result])
        finally: self.visiting.remove(package)

def main():
    os.environ['CALLAS_KERNEL_UPDATE_CONTEXT'] = 'apps'
    if os.geteuid()!=0 or len(sys.argv)<3: raise ValueError('Uso interno: callas-aur-install USUARIO [--upgrade] PACOTE...')
    installer=Installer(sys.argv[1])
    packages=sys.argv[2:]
    # The Central updates one installed application by rebuilding it.
    upgrade=packages[0]=='--upgrade'
    for package in packages[upgrade:]: installer.install(package,upgrade=upgrade)

if __name__=='__main__':
    try: main()
    except subprocess.CalledProcessError as error:
        if error.stderr:
            print(error.stderr, file=sys.stderr, end='')
        print(f'Instalação AUR interrompida. O comando acima terminou com código {error.returncode}.',
              file=sys.stderr)
        sys.exit(1)
    except Exception as error:
        print('Instalação AUR interrompida: '+str(error),file=sys.stderr); sys.exit(1)
