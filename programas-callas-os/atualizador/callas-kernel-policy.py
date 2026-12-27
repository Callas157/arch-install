#!/usr/bin/python3
"""Validate kernel and NVIDIA changes requested through the Central.

General and the manual selector may request kernels. With NVIDIA, candidate official kernel
and headers must already be in pacman's verified download cache and build in a
private mount namespace before the normal package transaction. The temporary
hooks apply only to this process's pacman invocation.
"""
import contextlib
import io
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

PAIRS = {'linux': 'linux-headers', 'linux-lts': 'linux-lts-headers'}
PROFILE_PAIRS = PAIRS | {'linux-cachyos': 'linux-cachyos-headers'}
PROFILE_HELPER = '/usr/local/libexec/callas-secure-boot'
PROFILE_KERNELS = ('linux-cachyos', 'linux-cachyos-eac')
PINNED = {'nvidia-utils', 'nvidia-open-dkms', 'nvidia-open', 'nvidia-open-lts',
          'lib32-nvidia-utils', 'nvidia-settings', 'libxnvctrl', 'opencl-nvidia', 'lib32-opencl-nvidia'}
VERSION_FILE = Path('/etc/callas-nvidia-version')
SOURCE_ROOT = Path('/usr/src')
BUILD_PACKAGES = {'glibc', 'make', 'dkms', 'libelf', 'elfutils', 'openssl', 'zstd', 'pahole', 'python', 'libbpf',
                  'compiler-rt', 'kmod', 'sbsigntools', 'mokutil', 'util-linux'}


REQUIRED_HOOKS = {
    '00-callas-kernel-policy.hook': (
        '[Trigger]\nOperation = Install\nOperation = Upgrade\nType = Package\nTarget = *\n\n'
        '[Action]\nDescription = Validar a transacao solicitada na Central\n'
        'When = PreTransaction\nNeedsTargets\nAbortOnFail\n'
        'Exec = /usr/local/libexec/callas-kernel-policy --preflight\n'),
    '00-callas-kernel-deny-remove.hook': (
        '[Trigger]\nOperation = Remove\nType = Package\nTarget = *\n\n'
        '[Action]\nDescription = Preservar pacotes protegidos na Central\n'
        'When = PreTransaction\nNeedsTargets\nAbortOnFail\n'
        'Exec = /usr/local/libexec/callas-kernel-policy --remove\n'),
    '30-callas-nvidia-compat.hook': (
        '[Trigger]\nOperation = Install\nOperation = Upgrade\nType = Package\n'
        'Target = linux\nTarget = linux-headers\nTarget = linux-lts\nTarget = linux-lts-headers\n'
        'Target = nvidia-open-dkms\n\n'
        '[Action]\nDescription = Preparar compatibilidade NVIDIA antes do DKMS\n'
        'When = PostTransaction\nExec = /usr/local/libexec/callas-kernel-policy --prepare-driver-source\n'),
}
HOOK_DIRECTORY = Path('/etc/pacman.d/hooks')
POLICY_PROGRAM = Path('/usr/local/libexec/callas-kernel-policy')


def check_hooks():
    if (POLICY_PROGRAM.is_symlink() or not POLICY_PROGRAM.is_file()
            or POLICY_PROGRAM.stat().st_uid != 0 or POLICY_PROGRAM.stat().st_mode & 0o022):
        raise RuntimeError('Auxiliar de kernel ausente ou sem permissões seguras: ' + str(POLICY_PROGRAM))
    if not os.access(POLICY_PROGRAM, os.X_OK):
        raise RuntimeError('Auxiliar de kernel não executável.')


def command(args):
    print('+ ' + ' '.join(str(x) for x in args), flush=True)
    result = subprocess.run([str(x) for x in args], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=900,
                            env=dict(os.environ, LC_ALL='C', PATH='/usr/bin:/bin'))
    if result.stderr:
        print(result.stderr, file=sys.stderr, end='')
    if result.returncode:
        if result.stdout: print(result.stdout, end='')
        raise RuntimeError('Não foi possível validar: ' + str(args[0]))
    return result.stdout.strip()


def archive(package, version, caches):
    for cache in caches:
        for candidate in sorted(cache.glob(package + '-*.pkg.tar.*')):
            if candidate.name.endswith('.sig') or candidate.is_symlink() or not candidate.is_file():
                continue
            if command(['/usr/bin/pacman', '-Qp', candidate]).split() == [package, version]:
                return candidate
    raise RuntimeError('Pacote candidato não disponível no cache para teste: ' + package + ' ' + version)


def repository_version(package):
    info = command(['/usr/bin/pacman', '-Si', package])
    versions = re.findall(r'^Version\s*:\s*(\S+)\s*$', info, re.M)
    if len(versions) != 1 or not re.fullmatch(r'[a-zA-Z0-9_.+:\-]+', versions[0]):
        raise RuntimeError('Não consegui identificar a versão candidata de ' + package)
    return versions[0]


def verify_modules(root, release, version):
    for name in ('nvidia', 'nvidia-modeset', 'nvidia-uvm', 'nvidia-drm'):
        files = [p for p in root.rglob(name + '.ko*') if p.is_file() and not p.is_symlink()]
        if not files:
            raise RuntimeError('Compilação candidata incompleta: ' + name)
        for path in files:
            if command(['/usr/bin/modinfo', '-F', 'version', path]) != version:
                raise RuntimeError('A compilação não preservou a versão NVIDIA: ' + name)
            vermagic = command(['/usr/bin/modinfo', '-F', 'vermagic', path]).split()
            if not vermagic or vermagic[0] != release:
                raise RuntimeError('Módulo compilado para outro kernel: ' + name)


def verify_candidate(kernel, version, work, *, packages=None, driver_archive=None, installed_kernel=False):
    source = SOURCE_ROOT / ('nvidia-' + version)
    root = work / kernel
    root.mkdir(mode=0o700)
    if driver_archive is None:
        installed = command(['/usr/bin/pacman', '-Q', 'nvidia-open-dkms']).split()
        if len(installed) != 2 or upstream_driver_version(installed[1]) != version:
            raise RuntimeError('O pacote NVIDIA instalado mudou durante a validação.')
    else:
        command(['/usr/bin/bsdtar', '-xf', driver_archive, '-C', root, f'usr/src/{source.name}'])
        source = root / 'usr/src' / source.name
    if not (source / 'dkms.conf').is_file():
        raise RuntimeError('Fonte DKMS da NVIDIA ausente; kernel preservado.')

    if installed_kernel:
        modules = MODULES
    else:
        if packages is None:
            candidate_version = repository_version(kernel)
            if candidate_version != repository_version(PROFILE_PAIRS[kernel]):
                raise RuntimeError('Kernel e headers candidatos não têm a mesma versão.')
            caches = [Path(p) for p in command(['/usr/bin/pacman-conf', 'CacheDir']).splitlines() if p]
            if not caches:
                raise RuntimeError('Cache do pacman indisponível; kernel preservado.')
            packages = [archive(package, candidate_version, caches) for package in (kernel, PROFILE_PAIRS[kernel])]
        for package_path in packages:
            # Pacman runs this hook after package signature verification.
            command(['/usr/bin/bsdtar', '-xf', package_path, '-C', root, 'usr/lib/modules'])
        modules = root / 'usr/lib/modules'
    candidates = [p.parent for p in modules.glob('*/pkgbase') if p.read_text().strip() == kernel]
    if len(candidates) != 1 or not (candidates[0] / 'build/Makefile').is_file():
        raise RuntimeError('Árvore de kernel/headers candidata incompleta: ' + kernel)
    release = candidates[0].name
    if not re.fullmatch(r'[a-zA-Z0-9_.+\-]+', release):
        raise RuntimeError('Release candidato inválido.')
    dkms_tree = root / 'dkms'
    dkms_tree.mkdir(mode=0o700)
    sources = source.parent
    if version in DRIVER_COMPAT:
        sources = root / 'sources'
        candidate_source = sources / source.name
        shutil.copytree(source, candidate_source, symlinks=True)
        prepare_driver_tree(candidate_source, release, version)
    script = '''set -euo pipefail
export PATH=/usr/bin:/bin
modules=$1 version=$2 release=$3 sources=$4 tree=$5
mount --bind "$modules" /usr/lib/modules
mount -o remount,bind,ro /usr/lib/modules
mount --bind "$sources" /usr/src
mount -o remount,bind,ro /usr/src
dkms add -m nvidia -v "$version" --dkmstree "$tree" --sourcetree /usr/src --installtree "$modules"
dkms build -m nvidia -v "$version" -k "$release" --dkmstree "$tree" --sourcetree /usr/src --installtree "$modules"
'''
    print('Testando NVIDIA ' + version + ' no kernel candidato ' + release + ' antes de instalar.', flush=True)
    output = command(['/usr/bin/unshare', '--mount', '--propagation', 'private', '/usr/bin/bash', '-c',
                      script, 'callas-kernel-build', modules, version, release, sources, dkms_tree])
    if output: print(output)
    verify_modules(dkms_tree, release, version)
    print('Compilação candidata validada: ' + kernel + ' / NVIDIA ' + version, flush=True)


DRIVER = ('nvidia-open-dkms', 'nvidia-utils', 'lib32-nvidia-utils')
# Built by Arch for each kernel. They replace the DKMS package while the EAC kernel is installed.
DRIVER_PREBUILT = ('nvidia-open', 'nvidia-open-lts')
PREBUILT_NOTICE = ('O kernel do Fortnite usa os módulos NVIDIA prontos do Arch e do CachyOS. '
                   'O driver e os kernels são atualizados juntos em Atualizar sistema.')
DRIVER_OPTIONAL = ('nvidia-settings', 'libxnvctrl', 'opencl-nvidia', 'lib32-opencl-nvidia')
DRIVER_CONTEXT = 'nvidia-selection'
DRIVER_VERSION = re.compile(r'[0-9]+(?:\.[0-9]+){1,3}')
DRIVER_PACKAGE = re.compile(r'(?:lib32-)?nvidia(?:-?[0-9]+xx)?(?:-(?:utils|dkms|lts|open(?:-dkms|-lts)?))?')
DRIVER_OPENCL = re.compile(r'(?:lib32-)?opencl-nvidia(?:-?[0-9]+xx)?')
ARCHIVE_URL = 'https://archive.archlinux.org/packages'
MODULES = Path('/usr/lib/modules')
PCI_DEVICES = Path('/sys/bus/pci/devices')
KERNEL_CHECK = '/usr/local/libexec/callas-kernel-check'
DRIVER_LOCK = Path('/run/lock/callas-nvidia-selection.lock')
WORK_DIRECTORY = Path('/var/tmp')
KERNEL_CONTEXT = 'kernel-selection'
ARCH_VERSION = re.compile(r'(?:[0-9]+:)?[0-9][0-9A-Za-z_.+]*-[0-9]+(?:\.[0-9]+)*')
PACKAGE_SUFFIX = re.compile(r'\.pkg\.tar\.(?:zst|xz)$')
PRIMARY_PAIR = ('linux', PAIRS['linux'])
INITIAL_KERNEL = '7.2.15.arch1-1'
# Older saved installers consume --nvidia-install-default and expect 610.
INITIAL_DRIVER = '610.57.04'
# Kept for saved installers that call --nvidia-install-current.
CLEAN_DRIVER = '620.85.02'
DRIVER_COMPAT = ('595.71.05', INITIAL_DRIVER)


class SelectionVerificationError(RuntimeError):
    def __init__(self, message, expected):
        super().__init__(message)
        self.expected = expected


def installed_packages():
    result = subprocess.run(['/usr/bin/pacman', '-Q'], capture_output=True, text=True, timeout=15,
                            env=dict(os.environ, LC_ALL='C', PATH='/usr/bin:/bin'))
    if result.returncode:
        raise RuntimeError('Falha ao consultar os pacotes instalados no pacman.')
    return dict(line.split() for line in result.stdout.splitlines())


def protected_driver_package(package):
    return package in PINNED or bool(DRIVER_PACKAGE.fullmatch(package) or DRIVER_OPENCL.fullmatch(package))


def installed_driver(*, required=True):
    installed = installed_packages()
    components = {name for name in installed if DRIVER_PACKAGE.fullmatch(name)}
    if not required and not components:
        return {}
    essential = set(DRIVER)
    if components & set(DRIVER_PREBUILT):
        essential = essential - {DRIVER[0]} | set(DRIVER_PREBUILT)
    if components - essential:
        others = ', '.join(sorted(components - essential))
        raise RuntimeError(f'Driver NVIDIA fora da pilha Open DKMS suportada pela Central: {others}. '
                           'Confira os módulos compatíveis com os kernels instalados no terminal.')
    packages = {name: installed[name] for name in (*DRIVER, *DRIVER_PREBUILT, *DRIVER_OPTIONAL)
                if name in installed}
    if not essential <= packages.keys():
        missing = ', '.join(sorted(essential - packages.keys()))
        raise RuntimeError('Pilha NVIDIA Open DKMS incompleta. Confira no pacman: ' + missing)
    return packages


def upstream_driver_version(package_version):
    return package_version.rsplit('-', 1)[0].split(':', 1)[-1]


def coherent_driver_version(packages):
    if not packages:
        return ''
    versions = {upstream_driver_version(version) for name, version in packages.items()
                if name not in DRIVER_OPTIONAL}
    if len(versions) != 1:
        raise RuntimeError('Pacotes NVIDIA essenciais de versões diferentes. Confira a pilha instalada no pacman.')
    version = versions.pop()
    if not DRIVER_VERSION.fullmatch(version):
        raise RuntimeError('Versão NVIDIA instalada inválida.')
    return version


def prebuilt_driver(packages):
    return any(name in packages for name in DRIVER_PREBUILT)


def package_index(package):
    url = f'{ARCHIVE_URL}/{package[0]}/{package}/'
    request = urllib.request.Request(url, headers={'User-Agent': 'CallasOS-Packages'})
    with urllib.request.urlopen(request, timeout=12) as response:
        html = response.read(8_000_001).decode('utf-8')
    if len(html) > 8_000_000:
        raise ValueError('Índice de pacotes acima do limite: ' + package)
    links = set(re.findall(r'href="([^"/]+)"', html))
    pattern = re.compile(rf'{re.escape(package)}-({ARCH_VERSION.pattern})-(?:x86_64|any){PACKAGE_SUFFIX.pattern}')
    return {match[1]: url + filename for filename in sorted(links)
            if (match := pattern.fullmatch(urllib.parse.unquote(filename))) and filename + '.sig' in links}


def archive_index(package):
    versions = {}
    for pkgver, url in package_index(package).items():
        version = upstream_driver_version(pkgver)
        if not DRIVER_VERSION.fullmatch(version):
            continue
        epoch = int(pkgver.split(':', 1)[0]) if ':' in pkgver else 0
        release = tuple(map(int, pkgver.rsplit('-', 1)[1].split('.')))
        key = (epoch, release)
        if version not in versions or versions[version][0] < key:
            versions[version] = (key, url)
    return {version: entry[1] for version, entry in versions.items()}


def driver_catalog(packages):
    """Only the three driver components are mandatory. Optional tools are not
    allowed to hide an otherwise usable signed driver version."""
    names = list(dict.fromkeys((*DRIVER, *packages)))
    def safe_index(package):
        try:
            return archive_index(package)
        except (OSError, ValueError):
            if package in DRIVER:
                raise
            return {}
    with ThreadPoolExecutor(max_workers=min(len(names), 8)) as pool:
        indices = dict(zip(names, pool.map(safe_index, names)))
    common = set.intersection(*(set(indices[package]) for package in DRIVER))
    return {
        version: {package: indices[package][version] for package in names
                  if version in indices[package]}
        for version in sorted(common, key=lambda value: tuple(map(int, value.split('.'))), reverse=True)
    }


def package_url(package, version):
    # makepkg keeps epoch in metadata rather than in its output filename.
    filename_version = version.split(':', 1)[-1]
    return f'{ARCHIVE_URL}/{package[0]}/{package}/{package}-{filename_version}-x86_64.pkg.tar.zst'


def default_driver(version=INITIAL_DRIVER):
    return {'version': version,
            'packages': {p: package_url(p, version + '-1')
                         for p in (*DRIVER, 'nvidia-settings', 'libxnvctrl')}}


def legacy_default_driver():
    # Saved installers before 3.25 reject any branch other than 595.
    tools = ('nvidia-settings', 'libxnvctrl')
    catalog = driver_catalog((*DRIVER, *tools))
    version = next((candidate for candidate in catalog if candidate.startswith('595.')), None)
    if version is None:
        raise RuntimeError('A pilha NVIDIA 595 exigida pelo instalador antigo está indisponível no Arquivo do Arch.')
    packages = {name: catalog[version][name] for name in DRIVER}
    if all(name in catalog[version] for name in tools):
        packages.update({name: catalog[version][name] for name in tools})
    return {'version': version, 'packages': packages}


def kernel_catalog():
    with ThreadPoolExecutor(max_workers=2) as pool:
        kernel, headers = pool.map(package_index, PRIMARY_PAIR)
    versions = sorted(kernel.keys() & headers.keys(),
                      key=lambda version: tuple(int(part) if part.isdigit() else part
                                                for part in re.split(r'([0-9]+)', version)),
                      reverse=True)
    return {v: dict(zip(PRIMARY_PAIR, (kernel[v], headers[v]))) for v in versions}


KERNEL_CACHE_BYTES = 128 * 1024
KERNEL_CACHE_VERSIONS = 512
KERNEL_CACHE_AGE = 24 * 60 * 60


def kernel_cache():
    return Path.home() / '.cache/callas-os/kernel-catalog.json'


def catalog_state(refresh=False):
    cache = kernel_cache()
    versions, stale = [], True
    try:
        with cache.open('rb') as stream:
            data = stream.read(KERNEL_CACHE_BYTES + 1)
        if len(data) <= KERNEL_CACHE_BYTES:
            saved = json.loads(data)
            entries = saved['versions']
            if (isinstance(entries, list) and len(entries) <= KERNEL_CACHE_VERSIONS
                    and all(isinstance(v, str) and len(v) <= 120 and ARCH_VERSION.fullmatch(v) for v in entries)):
                versions = entries
                stale = not 0 <= time.time() - saved['timestamp'] < KERNEL_CACHE_AGE or not entries
    except (OSError, ValueError, TypeError, KeyError):
        pass
    if not refresh:
        return versions, stale, ''
    try:
        updated = [v for v in kernel_catalog() if len(v) <= 120][:KERNEL_CACHE_VERSIONS]
        if not updated:
            raise ValueError('Índice vazio')
    except (OSError, ValueError):
        return versions, True, 'Arquivo do Arch indisponível. Você ainda pode informar a versão completa.'
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w', dir=cache.parent, delete=False) as output:
            temporary = Path(output.name)
            try:
                json.dump({'versions': updated, 'timestamp': time.time()}, output)
                output.close()
                temporary.replace(cache)
            finally:
                temporary.unlink(missing_ok=True)
    except OSError:
        return updated, True, 'Lista atualizada. O cache local está indisponível.'
    return updated, False, ''


def kernel_status():
    names = ('linux', 'linux-lts', 'linux-cachyos-eac', 'systemd-boot-cachyos-signed', 'cachyos-eac-signing-key', 'linux-cachyos')
    result = subprocess.run(['/usr/bin/pacman', '-Q', *names], text=True, capture_output=True, timeout=5)
    installed = dict(line.split(maxsplit=1) for line in result.stdout.splitlines() if ' ' in line)
    try:
        status = subprocess.check_output(['/usr/local/libexec/callas-secure-boot', '--profile-status'],
                                         text=True, timeout=3)
        firmware = json.loads(status)
    except (OSError, subprocess.SubprocessError, ValueError):
        firmware = {}
    firmware['cachyos_ready'] = bool(installed.get('linux-cachyos') and firmware.get('cachyos_ready'))
    versions, stale, error = catalog_state()
    return {'installed': installed.get('linux', ''), 'lts': installed.get('linux-lts', ''),
            'eac': installed.get('linux-cachyos-eac', ''),
            'eac_packages': all(name in installed for name in names[2:5]),
            'cachyos': installed.get('linux-cachyos', ''), **firmware,
            'running': os.uname().release, 'versions': versions, 'stale': stale, 'error': error}


def stage_packages(urls, directory):
    directory.mkdir()
    caches = [Path(path) for path in command(['/usr/bin/pacman-conf', 'CacheDir']).splitlines()]
    paths = []
    for url in urls:
        target = directory / urllib.parse.unquote(url.rsplit('/', 1)[-1])
        signature = target.with_name(target.name + '.sig')
        for cache in caches:
            files = (cache / target.name, cache / signature.name)
            if all(path.is_file() and not path.is_symlink() for path in files):
                shutil.copyfile(files[0], target)
                shutil.copyfile(files[1], signature)
                break
        else:
            for suffix in ('.sig', ''):
                command(['/usr/bin/curl', '--fail', '--silent', '--show-error', '--retry', '2',
                         '--location', '--proto', '=https', '--proto-redir', '=https',
                         '--max-time', '600', '--output', str(target) + suffix, url + suffix])
        command(['/usr/bin/pacman-key', '--verify', signature, target])
        paths.append(target)
    return paths


def primary_version():
    packages = dict(line.split() for line in command(['/usr/bin/pacman', '-Q', *PRIMARY_PAIR]).splitlines())
    version = packages.get('linux', '')
    if not ARCH_VERSION.fullmatch(version) or packages.get(PAIRS['linux']) != version:
        raise RuntimeError('Os pacotes linux e linux-headers instalados precisam ter a mesma versão.')
    return version


def kernel_preflight(targets, version, directory, expected=None):
    if set(targets) != set(PRIMARY_PAIR):
        raise RuntimeError('A seleção pode alterar apenas o par linux e linux-headers.')
    if not ARCH_VERSION.fullmatch(version):
        raise RuntimeError('Versão de kernel inválida.')
    if expected is not None and primary_version() != expected:
        raise RuntimeError('O kernel principal mudou durante a preparação. Atualize a lista na Central.')
    paths = sorted(path for path in directory.iterdir() if PACKAGE_SUFFIX.search(path.name))
    metadata = sorted(command(['/usr/bin/pacman', '-Qp', path]).split() for path in paths)
    if metadata != sorted([package, version] for package in PRIMARY_PAIR):
        raise RuntimeError('Os pacotes não correspondem ao par de kernel selecionado.')
    driver = installed_driver(required=False)
    if prebuilt_driver(driver):
        raise RuntimeError(PREBUILT_NOTICE)
    driver_version = coherent_driver_version(driver)
    if driver_version:
        with tempfile.TemporaryDirectory(prefix='callas-kernel-preflight-', dir=WORK_DIRECTORY) as temp:
            verify_candidate('linux', driver_version, Path(temp), packages=paths)


def run_kernel_transaction(paths, version, work, *, expected):
    env = dict(os.environ, CALLAS_KERNEL_UPDATE_CONTEXT=KERNEL_CONTEXT,
               CALLAS_KERNEL_TARGET=version, CALLAS_KERNEL_EXPECTED=expected,
               CALLAS_KERNEL_PACKAGES=str(paths[0].parent),
               LC_ALL='C', PATH='/usr/bin:/bin')
    subprocess.run(['/usr/bin/pacman', '--config', str(work / 'pacman.conf'),
                    '--hookdir', str(HOOK_DIRECTORY), '--hookdir', str(work / 'hooks'),
                    '-U', '--noconfirm', '--', *map(str, paths)], check=True, env=env,
                   stdin=subprocess.DEVNULL)
    try:
        if primary_version() != version:
            raise RuntimeError('O pacman não confirmou o par solicitado.')
        subprocess.run([KERNEL_CHECK], check=True, env=env)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SelectionVerificationError(str(error), version) from error


def prepare_local_transaction(work):
    (work / 'pacman.conf').write_text('[options]\nArchitecture = auto\nSigLevel = Required\nLocalFileSigLevel = Required\n')
    prepare_transaction_hooks(work)


def prepare_transaction_hooks(work):
    hooks = work / 'hooks'
    hooks.mkdir(mode=0o700)
    for name, definition in REQUIRED_HOOKS.items():
        (hooks / name).write_text(definition)
    return hooks


def profile_packages():
    path = Path(__file__).with_name('callas-cachyos-packages.py')
    spec = importlib.util.spec_from_file_location('callas_cachyos_packages', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def update_profiles(arguments, installed, hooks, preserve, env):
    packages = profile_packages()
    # Refresh once. Preview and installation both use this exact sync database.
    subprocess.run(['/usr/bin/pacman', '-Sy', '--noconfirm'], check=True, env=env)
    repositories = packages.compatible_repositories()
    if not repositories:
        raise RuntimeError('Ative um repositório CachyOS compatível com esta CPU para atualizar o perfil.')
    standard, eac = (name in installed for name in PROFILE_KERNELS)
    profile = 'with-eac' if standard and eac else 'standard' if standard else 'eac'
    targets, waiting = packages.updatable_targets(packages.profile_targets(profile, installed, repositories), installed)
    if waiting:
        print('Aguardando versões compatíveis entre o Arch e o CachyOS. Estes pacotes continuam na versão atual, '
              'que segue funcionando: ' + ', '.join(sorted(waiting)) + '. O restante do sistema será atualizado.',
              flush=True)
    driver_targets = packages.driver_targets(targets)
    selection = [target for target, _ in targets.values()]
    pinned = (preserve | waiting) - driver_targets
    options = ['-Su', *arguments]
    if pinned:
        options.append('--ignore=' + ','.join(sorted(pinned)))
    preview = packages.output('/usr/bin/pacman', *options, '--print', '--print-format', '%r %n %v', '--', *selection)
    planned = packages.parse_transaction(preview)
    for name, (repo, version) in planned.items():
        if repo.startswith('cachyos') and name not in (packages.PROFILE_PACKAGES | targets.keys()):
            raise RuntimeError(f'O repositório {repo} também substituiria {name}. '
                               'Confira a prioridade dos repositórios do Arch na configuração do Pacman.')
        if name in targets and targets[name] != (f'{repo}/{name}={version}', version):
            raise RuntimeError(f'O Pacman resolveu uma origem ou versão diferente para {name}.')
    for repo in sorted({repo for repo, _ in planned.values()}):
        packages.require_trusted_repo(repo)
    env = dict(env, CALLAS_PROFILE_PLAN=json.dumps(planned),
               CALLAS_PROFILE_DRIVERS=json.dumps(sorted(driver_targets)))
    subprocess.run(['/usr/bin/pacman', '--hookdir', str(HOOK_DIRECTORY), '--hookdir', str(hooks),
                    *options, '--', *selection], check=True, env=env)
    current = installed_packages()
    if any(current.get(name) != version for name, (_, version) in targets.items()):
        raise RuntimeError('O Pacman não confirmou as versões do perfil. Confira os logs antes de reiniciar.')
    if driver_targets:
        write_driver_version(coherent_driver_version(installed_driver()))


def general_update(arguments):
    if not arguments or arguments[0] != '-Syu':
        raise ValueError('A atualização geral requer uma transação pacman -Syu.')
    check_hooks()
    command(['/usr/bin/mountpoint', '-q', '/boot'])
    with DRIVER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        installed = installed_packages()
        preserve = PINNED | {name for name in installed if protected_driver_package(name)}
        env = dict(os.environ, CALLAS_KERNEL_UPDATE_CONTEXT='general', LC_ALL='C', PATH='/usr/bin:/bin')
        with tempfile.TemporaryDirectory(prefix='callas-general-update-', dir=WORK_DIRECTORY) as temp:
            hooks = prepare_transaction_hooks(Path(temp))
            if any(kernel in installed for kernel in PROFILE_KERNELS):
                update_profiles(arguments[1:], installed, hooks, preserve, env)
            elif prebuilt_driver(installed):
                raise RuntimeError('O kernel do Fortnite foi removido, mas os módulos NVIDIA dele continuam instalados. '
                                   'Volte ao driver padrão com: sudo pacman -S nvidia-open-dkms')
            else:
                subprocess.run(['/usr/bin/pacman', '--hookdir', str(HOOK_DIRECTORY), '--hookdir', str(hooks),
                                '-Syu', '--ignore=' + ','.join(sorted(preserve)), *arguments[1:]],
                               check=True, env=env)


def select_kernel(version):
    if not ARCH_VERSION.fullmatch(version):
        raise ValueError('Versão de kernel inválida.')
    check_hooks()
    command(['/usr/bin/mountpoint', '-q', '/boot'])
    with DRIVER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = primary_version()
        if version == current:
            return
        try:
            catalog = kernel_catalog()
        except (OSError, ValueError):
            catalog = {}
        def pair_urls(candidate):
            return [catalog.get(candidate, {}).get(package, package_url(package, candidate))
                    for package in PRIMARY_PAIR]
        with tempfile.TemporaryDirectory(prefix='callas-kernel-selection-', dir=WORK_DIRECTORY) as temp:
            work = Path(temp)
            prepare_local_transaction(work)
            previous = stage_packages(pair_urls(current), work / 'previous')
            selected = stage_packages(pair_urls(version), work / 'selected')
            try:
                run_kernel_transaction(selected, version, work, expected=current)
            except SelectionVerificationError as error:
                print(str(error), flush=True)
                try:
                    run_kernel_transaction(previous, current, work, expected=error.expected)
                except Exception as rollback:
                    raise RuntimeError('Não consegui restaurar o kernel anterior. Consulte os detalhes e use o LTS no GRUB.') from rollback
                print(f'Kernel anterior {current} restaurado e verificado.', flush=True)
                raise


def nvidia_device_ids():
    device_ids = set()
    for device in PCI_DEVICES.iterdir():
        try:
            if ((device / 'vendor').read_text().strip() == '0x10de'
                    and (device / 'class').read_text().startswith('0x03')):
                device_ids.add((device / 'device').read_text().strip()[2:].lower())
        except FileNotFoundError:
            continue
    return device_ids


def current_nvidia_devices(chips):
    table = re.search(r'<h3>\s*Current NVIDIA GPUs\s*</h3>.*?<table\b[^>]*>(.*?)</table>', chips,
                      re.IGNORECASE | re.DOTALL)
    if table is None:
        raise RuntimeError('Tabela de GPUs atuais ausente na documentação NVIDIA.')
    return set(re.findall(r'<tr\s+id="devid([0-9a-f]{4})', table[1].lower()))


def check_nvidia_hardware(utils_package, version):
    device_ids = nvidia_device_ids()
    if not device_ids:
        raise RuntimeError('Nenhuma GPU NVIDIA foi detectada no barramento PCI.')
    chips = command(['/usr/bin/bsdtar', '-xOf', utils_package,
                     'usr/share/doc/nvidia/html/supportedchips.html'])
    supported = current_nvidia_devices(chips)
    if int(version.split('.')[0]) < 590:
        # NVIDIA 590 removed support for pre-Turing GPUs. Its list separates
        # earlier proprietary-only GPUs from the older branch's Open targets.
        url = 'https://download.nvidia.com/XFree86/Linux-x86_64/590.48.01/README/supportedchips.html'
        with urllib.request.urlopen(url, timeout=15) as response:
            supported &= current_nvidia_devices(response.read(1_000_000).decode('utf-8'))
    unsupported = sorted(device_ids - supported)
    if unsupported:
        devices = ', '.join('10de:' + device for device in unsupported)
        raise RuntimeError(f'NVIDIA {version} Open DKMS sem suporte confirmado para {devices}. '
                           'O módulo aberto exige Turing ou mais recente (ex.: GTX 16). '
                           'GTX 10 e anteriores exigem um driver compatível de outra série.')


def prepare_driver_tree(source, release, version):
    command(['/usr/bin/env', 'CALLAS_NVIDIA_REPAIR_TARGET=' + version,
             '/usr/bin/python3', '/usr/local/libexec/callas-nvidia-prepare',
             '--compat-tree', source, release])


def prepare_installed_driver_source():
    version = coherent_driver_version(installed_driver(required=False))
    if version in DRIVER_COMPAT:
        command(['/usr/bin/env', 'CALLAS_NVIDIA_REPAIR_TARGET=' + version,
                 '/usr/bin/python3', '/usr/local/libexec/callas-nvidia-prepare', '--compat-installed'])


def driver_preflight(targets, version, directory, expected=None):
    if not DRIVER_VERSION.fullmatch(version):
        raise RuntimeError('Versão NVIDIA inválida.')
    installed = installed_driver()
    if expected is not None and installed != expected:
        raise RuntimeError('A pilha NVIDIA mudou durante a preparação. Atualize a lista na Central.')
    if not set(DRIVER) <= set(targets) or not set(targets) <= set(installed):
        raise RuntimeError('A seleção só pode alterar a pilha NVIDIA Open DKMS completa.')
    paths = [path for path in directory.iterdir() if PACKAGE_SUFFIX.search(path.name)]
    metadata = [command(['/usr/bin/pacman', '-Qp', path]).split() for path in paths]
    if (len(metadata) != len(targets) or {row[0] for row in metadata} != set(targets)
            or any(upstream_driver_version(row[1]) != version for row in metadata)):
        raise RuntimeError('Os pacotes não correspondem à seleção NVIDIA.')
    by_package = {row[0]: path for row, path in zip(metadata, paths)}
    check_nvidia_hardware(by_package['nvidia-utils'], version)
    dkms_package = by_package[DRIVER[0]]
    with tempfile.TemporaryDirectory(prefix='callas-nvidia-build-', dir=WORK_DIRECTORY) as temp:
        root = Path(temp)
        source = f'usr/src/nvidia-{version}'
        command(['/usr/bin/bsdtar', '-xf', dkms_package, '-C', root, source])
        if not (root / source / 'dkms.conf').is_file():
            raise RuntimeError('Fonte DKMS ausente no pacote NVIDIA selecionado.')
        for kernel in PAIRS:
            releases = [path.parent for path in MODULES.glob('*/pkgbase')
                        if path.read_text().strip() == kernel]
            if len(releases) != 1 or not (releases[0] / 'build/Makefile').is_file():
                raise RuntimeError('Kernel/headers indisponíveis: ' + kernel)
            release = releases[0].name
            # Prepare the known compatibility patches in the extracted candidate.
            if version in DRIVER_COMPAT:
                prepare_driver_tree(root / source, release, version)
            tree = root / kernel
            tree.mkdir()
            script = """set -euo pipefail
mount --bind /usr/lib/modules /usr/lib/modules
mount -o remount,bind,ro /usr/lib/modules
mount --bind "$1" /usr/src
mount -o remount,bind,ro /usr/src
dkms add -m nvidia -v "$2" --dkmstree "$4"
dkms build -m nvidia -v "$2" -k "$3" --dkmstree "$4"
"""
            print(f'Testando NVIDIA {version} em {release} antes de instalar.', flush=True)
            command(['/usr/bin/unshare', '--mount', '--propagation', 'private', '/usr/bin/bash',
                     '-c', script, 'callas-nvidia-build', root / 'usr/src', version, release, tree])
            verify_modules(tree, release, version)


def run_driver_transaction(paths, version, work, *, expected):
    selected = dict(command(['/usr/bin/pacman', '-Qp', path]).split() for path in paths)
    candidate = {**expected, **selected}
    env = dict(os.environ, CALLAS_KERNEL_UPDATE_CONTEXT=DRIVER_CONTEXT,
               CALLAS_NVIDIA_TARGET=version, CALLAS_NVIDIA_REPAIR_TARGET=version,
               CALLAS_NVIDIA_EXPECTED=json.dumps(expected),
               CALLAS_NVIDIA_PACKAGES=str(paths[0].parent),
               LC_ALL='C', PATH='/usr/bin:/bin')
    subprocess.run(['/usr/bin/pacman', '--config', str(work / 'pacman.conf'),
                    '--hookdir', str(HOOK_DIRECTORY), '--hookdir', str(work / 'hooks'),
                    '-U', '--noconfirm', '--', *map(str, paths)], check=True, env=env,
                   stdin=subprocess.DEVNULL)
    try:
        if installed_driver() != candidate:
            raise RuntimeError('O pacman não confirmou todos os componentes NVIDIA substituídos.')
        subprocess.run([KERNEL_CHECK], check=True, env=env)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SelectionVerificationError(str(error), candidate) from error
    write_driver_version(version)


def write_driver_version(version):
    with tempfile.NamedTemporaryFile(mode='w', dir=VERSION_FILE.parent, delete=False) as marker:
        marker_path = Path(marker.name)
        try:
            marker.write(version + '\n')
            marker.flush()
            os.fchmod(marker.fileno(), 0o644)
            os.fsync(marker.fileno())
            marker_path.replace(VERSION_FILE)
        finally:
            marker_path.unlink(missing_ok=True)


def select_driver(version):
    if not DRIVER_VERSION.fullmatch(version):
        raise ValueError('Versão NVIDIA inválida.')
    check_hooks()
    command(['/usr/bin/mountpoint', '-q', '/boot'])
    with DRIVER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        packages = installed_driver()
        current = coherent_driver_version(packages)
        if current == version:
            # The GUI exposes a dedicated repair path for missing modules.
            if not modules_coherent(version):
                raise RuntimeError('Módulos NVIDIA ausentes. Use "Reparar versão instalada" na Central.')
            return
        if prebuilt_driver(packages):
            raise RuntimeError(PREBUILT_NOTICE)
        try:
            available = driver_catalog(packages).get(version, {})
        except (OSError, ValueError):
            available = {}
        selected_urls = {p: available.get(p, package_url(p, version + '-1')) for p in DRIVER}
        tools = ('nvidia-settings', 'libxnvctrl')
        if all(p in packages and p in available and upstream_driver_version(packages[p]) == current for p in tools):
            selected_urls.update({p: available[p] for p in tools})
        for package in ('opencl-nvidia', 'lib32-opencl-nvidia'):
            if package in packages:
                if upstream_driver_version(packages[package]) != current:
                    raise RuntimeError('O componente OpenCL instalado diverge da versão NVIDIA: ' + package)
                selected_urls[package] = available.get(package, package_url(package, version + '-1'))
        with tempfile.TemporaryDirectory(prefix='callas-nvidia-selection-', dir=WORK_DIRECTORY) as temp:
            work = Path(temp)
            prepare_local_transaction(work)
            old_urls = [package_url(p, packages[p]) for p in selected_urls]
            previous = stage_packages(old_urls, work / 'previous')
            selected = stage_packages(list(selected_urls.values()), work / 'selected')
            try:
                run_driver_transaction(selected, version, work, expected=packages)
            except SelectionVerificationError as error:
                print(str(error), flush=True)
                print('A troca falhou. Restaurando a versão NVIDIA anterior.', flush=True)
                try:
                    run_driver_transaction(previous, current, work, expected=error.expected)
                except Exception as rollback:
                    raise RuntimeError('Não consegui restaurar a NVIDIA anterior. Consulte os detalhes antes de reiniciar.') from rollback
                raise



def installed_release_map():
    """Determine the actual installed kernel releases; never use uname here."""
    found = {}
    for base in MODULES.glob('*/pkgbase'):
        if base.is_symlink() or not base.is_file():
            continue
        name = base.read_text().strip()
        if name not in PAIRS:
            continue
        release = base.parent.name
        if name in found or not re.fullmatch(r'[a-zA-Z0-9_.+-]+', release):
            raise RuntimeError('Identificação ambígua do kernel ' + name)
        if not (base.parent / 'build/Makefile').is_file():
            raise RuntimeError('Headers ausentes para ' + release)
        found[name] = release
    if set(found) != set(PAIRS):
        raise RuntimeError('Os kernels linux e linux-lts e seus headers são necessários.')
    return found


def modules_coherent(version):
    """Read-only, installed-kernel test for all four NVIDIA modules."""
    for release in installed_release_map().values():
        for name in ('nvidia', 'nvidia-modeset', 'nvidia-uvm', 'nvidia-drm'):
            result = subprocess.run(['/usr/bin/modinfo', '-k', release, '-F', 'version', name],
                                    capture_output=True, text=True, timeout=10)
            magic = subprocess.run(['/usr/bin/modinfo', '-k', release, '-F', 'vermagic', name],
                                   capture_output=True, text=True, timeout=10)
            if result.returncode or result.stdout.strip() != version:
                return False
            if magic.returncode or not magic.stdout.split() or magic.stdout.split()[0] != release:
                return False
    return True


def check_installed_driver():
    version = coherent_driver_version(installed_driver(required=False))
    if version and not modules_coherent(version):
        raise RuntimeError(f'Módulos NVIDIA {version} ausentes ou incompatíveis com os kernels instalados. '
                           'Abra Central Callas OS > Driver NVIDIA > Reparar versão instalada.')


def repair_driver(*, adopt_installed=False, expected=None):
    """Rebuild the installed branch only. Adopting a mismatched pin requires a click."""
    check_hooks()
    command(['/usr/bin/mountpoint', '-q', '/boot'])
    with DRIVER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        packages = installed_driver()
        installed = coherent_driver_version(packages)
        if expected is not None and installed != expected:
            raise RuntimeError('A NVIDIA mudou desde a confirmação. Reabra a Central.')
        fixed = VERSION_FILE.read_text().strip() if VERSION_FILE.is_file() else ''
        if fixed != installed and not adopt_installed:
            raise RuntimeError(
                f'NVIDIA instalada {installed}, mas fixada {fixed or "ausente"}. '
                'Abra Central Callas OS > Driver NVIDIA e confirme "Reparar versão instalada". '
                'Não mudarei sua escolha automaticamente.')
        if modules_coherent(installed) and fixed == installed:
            print('NVIDIA ' + installed + ' já íntegra nos kernels linux e linux-lts. Nenhuma recompilação.', flush=True)
            return
        env = dict(os.environ, PATH='/usr/bin:/bin', LC_ALL='C',
                   CALLAS_NVIDIA_REPAIR_TARGET=installed,
                   CALLAS_KERNEL_UPDATE_CONTEXT=DRIVER_CONTEXT,
                   CALLAS_NVIDIA_TARGET=installed)
        logs = Path('/var/lib/callas-os')
        logs.mkdir(parents=True, exist_ok=True)
        logfile = logs / 'nvidia-repair-last.log'
        lines = [f'Reparo NVIDIA: instalado={installed}; fixado={fixed or "ausente"}; adoção={adopt_installed}']
        def step(args, *, timeout=1800):
            print('Executando: ' + ' '.join(map(str, args)), flush=True)
            try:
                result = subprocess.run(args, env=env, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, errors='replace', timeout=timeout)
                output = result.stdout or ''
                lines.append(output)
                if output:
                    print(output, end='' if output.endswith('\n') else '\n', flush=True)
                if result.returncode:
                    raise RuntimeError(f'Falha (código {result.returncode}): {args[0]}')
            except subprocess.TimeoutExpired as error:
                raise RuntimeError('Tempo excedido durante o reparo: ' + str(args[0])) from error
        try:
            print('Reparando módulos sem instalar outro driver ou atualizar kernels.', flush=True)
            if not prebuilt_driver(packages):
                step(['/usr/bin/python3', '/usr/local/libexec/callas-nvidia-prepare'])
            elif not modules_coherent(installed):
                raise RuntimeError('Os módulos NVIDIA prontos não correspondem aos kernels. Use Atualizar sistema.')
            if not modules_coherent(installed):
                raise RuntimeError('A compilação não entregou os quatro módulos nos dois kernels.')
            # Both sets of modules must exist BEFORE rewriting boot images.
            step(['/usr/bin/mkinitcpio', '-P'])
            step([KERNEL_CHECK, '--verify-only'])
            if fixed != installed:
                with tempfile.NamedTemporaryFile(mode='w', dir=VERSION_FILE.parent,
                                                 prefix='.callas-nvidia-', delete=False) as marker:
                    marker_path = Path(marker.name)
                    try:
                        marker.write(installed + '\n')
                        marker.flush()
                        os.fchmod(marker.fileno(), 0o644)
                        os.fsync(marker.fileno())
                        marker_path.replace(VERSION_FILE)
                    finally:
                        marker_path.unlink(missing_ok=True)
                print('Fixação NVIDIA atualizada somente após validar módulos e boot: ' + installed, flush=True)
            print('Reparo concluído. Reinicie apenas depois de terminar a atualização.', flush=True)
        except Exception as error:
            lines.append('FALHA: ' + str(error))
            print('Reparo não concluído: ' + str(error), file=sys.stderr)
            print('Versão fixada não alterada. Não reinicie; consulte o log do reparo.', file=sys.stderr)
            raise
        finally:
            logfile.write_text('\n'.join(lines) + '\n')
            logfile.chmod(0o600)
            logger = Path('/usr/local/libexec/callas-logs')
            try:
                if logger.is_file() and not logger.is_symlink():
                    with logfile.open('rb') as stream:
                        subprocess.run([str(logger), '--record', 'Driver NVIDIA'], stdin=stream,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       check=False, timeout=30)
                    log_user_file = Path('/etc/callas-os/log-user')
                    if log_user_file.is_file():
                        log_user = log_user_file.read_text().strip()
                        if re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', log_user):
                            subprocess.run([str(logger), '--export', log_user], check=False,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           timeout=45)
            except (OSError, subprocess.TimeoutExpired) as error:
                print('Não consegui exportar o log NVIDIA: ' + str(error), file=sys.stderr)



def profile_preflight(plan, driver_targets, version):
    packages = profile_packages()
    installed = installed_packages()
    changed = set(plan)
    caches = [Path(path) for path in command(['/usr/bin/pacman-conf', 'CacheDir']).splitlines() if path]

    def downloaded(name):
        return archive(name, plan[name][1], caches)

    with tempfile.TemporaryDirectory(prefix='callas-profile-preflight-', dir=WORK_DIRECTORY) as temp:
        work = Path(temp)
        if changed & {packages.EAC_KERNEL, *packages.EAC_TOOLS, *packages.EAC_MODULES}:
            verify_eac_packages(changed, downloaded, work, packages)
        driver_archive = None
        if prebuilt_driver({**installed, **plan}):
            utils = 'nvidia-utils'
            version = upstream_driver_version(plan[utils][1] if utils in plan else installed.get(utils, ''))
            if utils in changed:
                check_nvidia_hardware(downloaded(utils), version)
            verify_prebuilt_modules(changed, installed, downloaded, version, work, packages)
            return
        if changed & driver_targets:
            dkms = DRIVER[0]
            if dkms in changed:
                driver_archive = downloaded(dkms)
                version = upstream_driver_version(plan[dkms][1])
            if 'nvidia-utils' in changed:
                check_nvidia_hardware(downloaded('nvidia-utils'), upstream_driver_version(plan['nvidia-utils'][1]))
        if not version:
            return
        for kernel, headers in PROFILE_PAIRS.items():
            if {kernel, headers} <= changed:
                if kernel == PROFILE_KERNELS[0] and kernel not in installed and 'clang' not in installed:
                    continue
                verify_candidate(kernel, version, work, packages=[downloaded(kernel), downloaded(headers)],
                                 driver_archive=driver_archive)
            elif driver_archive is not None and kernel in installed:
                if {kernel, headers} & changed:
                    raise RuntimeError('Kernel e headers precisam ser validados juntos: ' + kernel)
                verify_candidate(kernel, version, work, installed_kernel=True, driver_archive=driver_archive)


def verify_prebuilt_modules(changed, installed, downloaded, version, work, packages):
    """Each kernel must end the transaction with NVIDIA modules built for its exact release."""
    for kernel, module in packages.KERNEL_MODULES.items():
        if not {kernel, module} & changed:
            continue
        if kernel in changed:
            names = command(['/usr/bin/bsdtar', '-tf', downloaded(kernel)]).splitlines()
            releases = [name.split('/')[3] for name in names
                        if re.fullmatch(r'usr/lib/modules/[^/]+/vmlinuz', name)]
        else:
            releases = [path.parent.name for path in MODULES.glob('*/pkgbase')
                        if path.read_text().strip() == kernel]
        if len(releases) != 1:
            raise RuntimeError('Não consegui identificar a versão do kernel ' + kernel)
        release = releases[0]
        if module in changed:
            root = work / ('modules-' + kernel)
            root.mkdir(mode=0o700)
            command(['/usr/bin/bsdtar', '-xf', downloaded(module), '-C', root, 'usr/lib/modules'])
        elif module in installed:
            root = MODULES / release
        else:
            raise RuntimeError('Módulos NVIDIA ausentes para o kernel ' + kernel)
        try:
            verify_modules(root, release, version)
        except RuntimeError as error:
            raise RuntimeError(f'{module} ainda não acompanha {kernel} {release}. '
                               'Use Atualizar sistema e tente novamente. ' + str(error)) from error
        print(f'Módulos NVIDIA {version} conferidos para {release}.', flush=True)


def verify_eac_packages(changed, downloaded, work, packages):
    certificate = Path('/usr/share/cachyos-eac/cachyos-eac-ca.crt')
    boot = Path(PROFILE_HELPER)
    if packages.EAC_TOOLS[1] in changed:
        certificate = extract_package_file(downloaded(packages.EAC_TOOLS[1]), str(certificate).lstrip('/'), work)
    command([boot, '--verify-eac-certificate', certificate])
    paths = {
        packages.EAC_KERNEL: None,
        packages.EAC_TOOLS[0]: 'usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed',
    }
    for name, member in paths.items():
        if name not in changed:
            continue
        package = downloaded(name)
        if member is None:
            paths_in_package = command(['/usr/bin/bsdtar', '-tf', package]).splitlines()
            kernels = [path for path in paths_in_package if re.fullmatch(r'usr/lib/modules/[^/]+/vmlinuz', path)]
            if len(kernels) != 1:
                raise RuntimeError('Kernel EAC ausente ou ambíguo no pacote.')
            member = kernels[0]
        image = extract_package_file(package, member, work)
        command([boot, '--verify-eac-image', certificate, image])


def extract_package_file(package, member, directory):
    target = directory / Path(member).name
    with target.open('wb') as output:
        subprocess.run(['/usr/bin/bsdtar', '-xOf', str(package), member], stdout=output, check=True)
    return target


def guard(targets, context, version):
    targets = set(targets)
    profile_plan = os.environ.get('CALLAS_PROFILE_PLAN') if context == 'general' else None
    driver_targets = set(json.loads(os.environ.get('CALLAS_PROFILE_DRIVERS', '[]'))) if profile_plan else set()
    if profile_plan and targets != set(json.loads(profile_plan)):
        raise RuntimeError('O Pacman alterou os pacotes da transação planejada. Execute Atualizar geral novamente.')
    if any(protected_driver_package(package) for package in targets - driver_targets):
        raise RuntimeError('Esta opção da Central preserva os pacotes NVIDIA instalados.')
    kernels = {p for p in targets if p.startswith('linux') and p not in ('linux-firmware', 'linux-api-headers')
               and not p.startswith('linux-firmware-')}
    if not kernels and not profile_plan:
        return
    if context != 'general':
        raise RuntimeError('Kernel só pode ser atualizado pela opção 4 — Atualizar geral.')
    pairs = PROFILE_PAIRS if profile_plan else PAIRS
    supported = set(pairs) | set(pairs.values())
    if profile_plan:
        packages = profile_packages()
        supported |= {packages.EAC_KERNEL} | packages.STANDARD_MODULES | packages.EAC_MODULES
    if not kernels <= supported:
        raise RuntimeError('Kernel fora dos pares oficiais suportados; transação preservada.')
    for kernel, headers in pairs.items():
        if (kernel in kernels) != (headers in kernels) and not (profile_plan and kernel == 'linux-cachyos'):
            raise RuntimeError('Kernel e headers precisam estar juntos na transação; par incompleto preservado: ' + kernel)
    if profile_plan:
        profile_preflight(json.loads(profile_plan), driver_targets, version)
        return
    if not version:
        return
    if not DRIVER_VERSION.fullmatch(version):
        raise RuntimeError('Versão NVIDIA instalada inválida.')
    if any(p in BUILD_PACKAGES or p.startswith(('gcc', 'binutils', 'llvm', 'clang')) for p in targets):
        raise RuntimeError('O ambiente de compilação também mudaria nesta transação; não é seguro aprovar o kernel com o ambiente antigo. Kernel preservado.')
    with tempfile.TemporaryDirectory(prefix='callas-kernel-preflight-', dir=WORK_DIRECTORY) as temp:
        for kernel in sorted(PAIRS):
            if kernel in kernels or PAIRS[kernel] in kernels:
                verify_candidate(kernel, version, Path(temp))


def main():
    args = sys.argv[1:]
    if args == ['--nvidia-default']:
        print(json.dumps(legacy_default_driver(), sort_keys=True))
        return 0
    if args == ['--nvidia-install-default']:
        print(json.dumps(default_driver(), sort_keys=True))
        return 0
    if args == ['--nvidia-install-current']:
        print(json.dumps(default_driver(CLEAN_DRIVER), sort_keys=True))
        return 0
    if args == ['--kernel-default']:
        print(INITIAL_KERNEL)
        return 0
    if len(args) == 3 and args[0] == '--nvidia-check-package':
        if not DRIVER_VERSION.fullmatch(args[2]):
            raise ValueError('Versão NVIDIA inválida.')
        check_nvidia_hardware(Path(args[1]), args[2])
        return 0
    if len(args) == 2 and args[0] in ('--nvidia-check-hardware', '--nvidia-check-current-hardware'):
        version = CLEAN_DRIVER if args[0] == '--nvidia-check-current-hardware' else INITIAL_DRIVER
        check_nvidia_hardware(Path(args[1]), version)
        return 0
    if args == ['--kernel-list']:
        print(json.dumps(kernel_status()))
        return 0
    if args == ['--kernel-cache-clear'] and os.geteuid() != 0:
        kernel_cache().unlink(missing_ok=True)
        return 0
    if args == ['--kernel-refresh'] and os.geteuid() != 0:
        versions, stale, error = catalog_state(refresh=True)
        print(json.dumps({'versions': versions, 'stale': stale, 'error': error}))
        return 0
    if args == ['--nvidia-list']:
        try:
            current = VERSION_FILE.read_text().strip()
        except (FileNotFoundError, PermissionError):
            current = ''
        hardware = ['10de:' + device for device in sorted(nvidia_device_ids())]
        state = {'fixed': current, 'installed': '', 'packages_coherent': False,
                 'coherent': False, 'modules_ok': False, 'versions': [], 'hardware': hardware}
        try:
            packages = installed_driver(required=False)
            state['installed'] = upstream_driver_version(packages.get('nvidia-utils', ''))
            version = coherent_driver_version(packages)
            state['packages_coherent'] = state['coherent'] = bool(version)
            if version:
                state['modules_ok'] = modules_coherent(version)
        except RuntimeError as exc:
            state['error'] = str(exc)
        else:
            if not packages:
                state['error'] = ('Pilha NVIDIA Open DKMS ausente. A Central troca versões de uma pilha instalada.'
                                  if hardware else 'Nenhuma GPU NVIDIA detectada no barramento PCI.')
            elif prebuilt_driver(packages):
                state['error'] = PREBUILT_NOTICE
            else:
                try:
                    state['versions'] = list(driver_catalog(packages))
                except (OSError, ValueError):
                    state['error'] = 'Lista do Arquivo do Arch indisponível. Você pode digitar a versão do driver.'
        print(json.dumps(state))
        return 0
    if os.geteuid() == 0 and args[:2] == ['--general', '--']:
        general_update(args[2:])
        return 0
    if os.geteuid() == 0 and args == ['--prepare-driver-source']:
        prepare_installed_driver_source()
        return 0
    if os.geteuid() == 0 and args == ['--record-profile-driver']:
        driver = installed_driver()
        if prebuilt_driver(driver):
            # Unlike DKMS, these packages do not make pacman rebuild the initramfs.
            subprocess.run(['/usr/bin/mkinitcpio', '-P'], check=True)
        write_driver_version(coherent_driver_version(driver))
        subprocess.run([KERNEL_CHECK, '--verify-only'], check=True)
        return 0
    if os.geteuid() == 0 and args == ['--nvidia-installed-version']:
        version = coherent_driver_version(installed_driver(required=False))
        if version:
            print(version)
        return 0
    if os.geteuid() == 0 and args == ['--nvidia-check-installed']:
        check_installed_driver()
        return 0
    if os.geteuid() == 0 and args == ['--nvidia-repair']:
        if VERSION_FILE.exists():
            repair_driver()
        else:
            print('Sem NVIDIA fixada: verificação de reparo ignorada.', flush=True)
        return 0
    if os.geteuid() == 0 and len(args) == 2 and args[0] == '--nvidia-repair-installed':
        if not DRIVER_VERSION.fullmatch(args[1]):
            raise RuntimeError('Versão NVIDIA inválida na confirmação.')
        repair_driver(adopt_installed=True, expected=args[1])
        return 0
    if os.geteuid() == 0 and len(args) == 2 and args[0] == '--nvidia-select':
        select_driver(args[1])
        return 0
    if os.geteuid() == 0 and len(args) == 2 and args[0] == '--kernel-select':
        select_kernel(args[1])
        return 0
    if os.geteuid() != 0 or args not in ([], ['--preflight'], ['--remove'], ['--check-hooks']):
        raise RuntimeError('Uso interno do hook PreTransaction, como root.')
    if sys.argv[1:] == ['--check-hooks']:
        check_hooks()
        return 0
    context = os.environ.get('CALLAS_KERNEL_UPDATE_CONTEXT', '')
    if context not in ('general', 'profile-install', DRIVER_CONTEXT, KERNEL_CONTEXT):
        if args == ['--preflight']:
            raise RuntimeError('A verificação deve ser iniciada por uma transação da Central.')
        # Old global hooks may still be present if migration was interrupted.
        # Package scope for apps is enforced by their own temporary hook.
        return 0
    targets = sys.stdin.read().splitlines()
    kernel_targets = set(targets) & (set(PAIRS) | set(PAIRS.values()))
    removing = args == ['--remove']
    log = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        try:
            if context == DRIVER_CONTEXT:
                if removing:
                    raise RuntimeError('A seleção NVIDIA não pode remover pacotes.')
                driver_preflight(targets, os.environ['CALLAS_NVIDIA_TARGET'],
                                 Path(os.environ['CALLAS_NVIDIA_PACKAGES']),
                                 json.loads(os.environ['CALLAS_NVIDIA_EXPECTED']))
            elif context == KERNEL_CONTEXT:
                if removing:
                    raise RuntimeError('A seleção de kernel não pode remover pacotes.')
                kernel_preflight(targets, os.environ['CALLAS_KERNEL_TARGET'],
                                 Path(os.environ['CALLAS_KERNEL_PACKAGES']), os.environ['CALLAS_KERNEL_EXPECTED'])
            elif context == 'profile-install':
                plan = json.loads(os.environ['CALLAS_PROFILE_PLAN'])
                drivers = set(json.loads(os.environ['CALLAS_PROFILE_DRIVERS']))
                if removing or set(targets) != set(plan):
                    raise RuntimeError('O Pacman alterou os alvos da instalação CachyOS.')
                version = coherent_driver_version(installed_driver(required=False))
                profile_preflight(plan, drivers, version)
            else:
                version = None
                planned = os.environ.get('CALLAS_PROFILE_PLAN')
                if context == 'general' and (kernel_targets or planned) and not removing:
                    version = coherent_driver_version(installed_driver(required=False))
                    if version:
                        print('Verificando kernel candidato com a NVIDIA instalada antes de alterar pacotes.', flush=True)
                context = 'remove' if removing else context
                guard(targets, context, version)
        except Exception as exc:
            operation = ('Troca NVIDIA' if os.environ.get('CALLAS_KERNEL_UPDATE_CONTEXT') == DRIVER_CONTEXT
                         else 'Atualização de kernel')
            print(operation + ' bloqueada antes de alterar pacotes: ' + str(exc))
            print('Kernel, headers e driver anteriores serão preservados. Nenhuma atualização parcial será aplicada.')
            code = 1
    text = log.getvalue()
    if not text:
        return code
    print(text, end='', flush=True)
    # Keep a persistent diagnosis even when the application-log exporter fails.
    path = Path('/var/lib/callas-os/kernel-preflight-last.log')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o600)
    logger = Path('/usr/local/libexec/callas-logs')
    if logger.is_file():
        result = subprocess.run([str(logger), '--record', 'Kernel Linux'], input=text, text=True, check=False)
        if result.returncode:
            print('Diagnóstico preservado em ' + str(path), file=sys.stderr)
    return code


if __name__ == '__main__':
    try:
        os.umask(0o077)
        sys.exit(main())
    except Exception as exc:
        print('Não consegui validar a transação de kernel: ' + str(exc), file=sys.stderr)
        sys.exit(1)
