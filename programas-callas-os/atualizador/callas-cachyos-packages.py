"""Scoped, signed Pacman transactions for the optional CachyOS boot profiles."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

CACHY_REPO = re.compile(r'cachyos(?:-v[34]|-znver[45])?')
ARCH_REPOS = {'core', 'extra', 'multilib'}
ARCH_TOOLS = {'systemd-ukify': 'core', 'sbsigntools': 'extra', 'tpm2-tools': 'extra',
              'efibootmgr': 'core', 'file': 'core', 'sbctl': 'extra'}
STANDARD_KERNEL = 'linux-cachyos'
EAC_KERNEL = 'linux-cachyos-eac'
EAC_TOOLS = ('systemd-boot-cachyos-signed', 'cachyos-eac-signing-key')
STANDARD_MODULES = {f'{STANDARD_KERNEL}-{module}' for module in ('nvidia-open', 'nvidia-580xx', 'zfs')}
EAC_MODULES = {f'{EAC_KERNEL}-{module}' for module in ('nvidia-open', 'nvidia-580xx', 'zfs', 'r8125')}
PROFILE_PACKAGES = {STANDARD_KERNEL, STANDARD_KERNEL + '-headers', EAC_KERNEL, *EAC_TOOLS,
                    *STANDARD_MODULES, *EAC_MODULES}
NVIDIA_OPEN = {'nvidia-open-dkms': 'extra', 'nvidia-utils': 'extra', 'lib32-nvidia-utils': 'multilib'}
NVIDIA_OPTIONAL = {'nvidia-settings': 'extra', 'libxnvctrl': 'extra',
                   'opencl-nvidia': 'extra', 'lib32-opencl-nvidia': 'multilib'}
NVIDIA_DKMS = 'nvidia-open-dkms'
# nvidia-open-dkms refuses every other NVIDIA-MODULE provider, including the signed EAC modules.
# The packages built for each kernel do not, so they replace it when the EAC kernel is installed.
NVIDIA_PREBUILT = {'nvidia-open': 'extra', 'nvidia-open-lts': 'extra'}
NVIDIA_DRIVERS = NVIDIA_OPEN | NVIDIA_OPTIONAL | NVIDIA_PREBUILT
KERNEL_MODULES = {'linux': 'nvidia-open', 'linux-lts': 'nvidia-open-lts',
                  STANDARD_KERNEL: STANDARD_KERNEL + '-nvidia-open', EAC_KERNEL: EAC_KERNEL + '-nvidia-open'}
PACKAGE = re.compile(r'[a-zA-Z0-9@_+.\-]+')
VERSION = re.compile(r'[a-zA-Z0-9_.+:\-]+')
PCI_DEVICES = Path('/sys/bus/pci/devices')
PACMAN_CONF = Path('/etc/pacman.conf')
# https://wiki.cachyos.org/cachyos_basic/download/ publishes the full fingerprint.
CACHY_KEY = '882DCFE48E2051D48E2562ABF3B607488DB35A47'
CACHY_KEYSERVERS = ('hkps://keyserver.ubuntu.com', 'hkps://keys.openpgp.org')
# Without Upgrade, a plain system upgrade never replaces Arch or AUR packages.
CACHY_BLOCK = """# CALLAS_CACHYOS_BEGIN
[cachyos]
SigLevel = Required DatabaseOptional
Usage = Sync Search Install
Server = https://mirror.cachyos.org/repo/$arch/$repo
Server = https://mirror.zyner.org/cachyos/repo/$arch/$repo
# CALLAS_CACHYOS_END
"""


def output(*command):
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                            timeout=35, env=dict(os.environ, LC_ALL='C'))
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or command[0]
        raise ValueError(detail)
    return result.stdout


def installed_packages():
    return dict(line.split() for line in output('/usr/bin/pacman', '-Q').splitlines())


def has_nvidia():
    for device in PCI_DEVICES.glob('*'):
        try:
            if ((device / 'vendor').read_text().strip() == '0x10de' and
                    (device / 'class').read_text().startswith('0x03')):
                return True
        except FileNotFoundError:
            continue
    return False


def nvidia_branch(installed):
    drivers = [('open', 'nvidia-utils'), ('580xx', 'nvidia-580xx-utils')]
    active = [(branch, utils) for branch, utils in drivers if utils in installed]
    if len(active) != 1:
        raise ValueError('NVIDIA detectada. Selecione uma pilha suportada no painel Driver NVIDIA '
                         'antes de instalar o kernel CachyOS.')
    branch, utils = active[0]
    version = installed[utils].split(':', 1)[-1].rsplit('-', 1)[0]
    dkms = 'nvidia-open-dkms' if branch == 'open' else 'nvidia-580xx-dkms'
    peers = [installed[name] for name in ('lib32-' + utils, dkms) if name in installed]
    if any(peer.split(':', 1)[-1].rsplit('-', 1)[0] != version for peer in peers):
        raise ValueError('Os componentes NVIDIA instalados têm versões diferentes. '
                         'Corrija a pilha no painel Driver NVIDIA.')
    return branch


def requested_packages(profile, installed, *, nvidia):
    if profile not in {'standard', 'with-eac', 'eac', 'eac-setup'}:
        raise ValueError('Perfil CachyOS inválido.')
    branch = nvidia_branch(installed) if nvidia else None
    targets = ['efibootmgr', 'sbsigntools', 'file']
    if profile == 'eac-setup':
        targets.extend(('sbctl', 'systemd-ukify'))
    if profile in {'standard', 'with-eac'}:
        targets.extend(('linux-cachyos', 'linux-cachyos-headers', 'systemd-ukify'))
        dkms = NVIDIA_DKMS if branch == 'open' else 'nvidia-580xx-dkms'
        if branch and (dkms not in installed or (branch == 'open' and profile == 'with-eac')):
            targets.append('linux-cachyos-nvidia-' + branch)
        if 'zfs-utils' in installed and 'zfs-dkms' not in installed:
            targets.append('linux-cachyos-zfs')
    if profile in {'eac', 'with-eac', 'eac-setup'}:
        if 'linux-cachyos-eac-headers' in installed:
            raise ValueError('O kernel EAC precisa dos módulos oficiais assinados. '
                             'Remova os headers EAC pelo seu gerenciador antes de instalar o perfil.')
        targets.extend(('linux-cachyos-eac', 'systemd-boot-cachyos-signed',
                        'cachyos-eac-signing-key', 'tpm2-tools'))
        if branch:
            targets.append('linux-cachyos-eac-nvidia-' + branch)
        if branch == 'open':
            # Match the official EAC module's userspace dependency, keeping the
            # Arch/LTS modules and any installed companion packages together.
            targets.extend(NVIDIA_PREBUILT)
            userspace = (NVIDIA_OPEN.keys() | NVIDIA_OPTIONAL.keys()) - {NVIDIA_DKMS}
            targets.extend(sorted(userspace & installed.keys()))
            if profile != 'with-eac' and STANDARD_KERNEL in installed:
                targets.append(KERNEL_MODULES[STANDARD_KERNEL])
        if 'zfs-utils' in installed:
            targets.append('linux-cachyos-eac-zfs')
        if 'r8125-dkms' in installed:
            targets.append('linux-cachyos-eac-r8125')
    return [name for name in targets if name not in ARCH_TOOLS or name not in installed]


def require_trusted_repo(repo):
    global_level = output('/usr/bin/pacman-conf', 'SigLevel')
    local_level = output('/usr/bin/pacman-conf', '-r', repo, 'SigLevel')
    required, trusted = False, True
    for value in (global_level + '\n' + local_level).split():
        if value in {'Required', 'PackageRequired'}:
            required = True
        elif value in {'Never', 'Optional', 'PackageNever', 'PackageOptional'}:
            required = False
        elif value in {'TrustedOnly', 'PackageTrustedOnly'}:
            trusted = True
        elif value in {'TrustAll', 'PackageTrustAll'}:
            trusted = False
    if not (required and trusted):
        raise ValueError(f'O repositório {repo} precisa exigir assinaturas de pacotes de chaves confiáveis.')


def import_cachyos_key():
    for server in CACHY_KEYSERVERS:
        result = subprocess.run(['/usr/bin/pacman-key', '--keyserver', server, '--recv-keys', CACHY_KEY],
                                stdin=subprocess.DEVNULL, timeout=120)
        if result.returncode == 0:
            break
    else:
        raise ValueError('Não consegui baixar a chave oficial do CachyOS. Confira a internet e tente novamente.')
    subprocess.run(['/usr/bin/pacman-key', '--lsign-key', CACHY_KEY],
                   stdin=subprocess.DEVNULL, check=True, timeout=120)


def enable_repository():
    """Add the official repository on request. pacman.conf changes only after it works."""
    if os.geteuid():
        raise ValueError('A configuração do repositório CachyOS requer acesso administrativo.')
    current = PACMAN_CONF.read_text()
    managed = CACHY_BLOCK.splitlines()[0] in current.splitlines()
    names = re.findall(r'(?m)^[ \t]*\[([^\]]+)\]', current)
    if not managed and any(CACHY_REPO.fullmatch(name) for name in names):
        return
    if not managed:
        import_cachyos_key()
    with tempfile.TemporaryDirectory(prefix='callas-cachyos-repo-', dir='/run') as temporary:
        config = Path(temporary) / 'pacman.conf'
        config.write_text('[options]\nArchitecture = auto\nSigLevel = Required DatabaseOptional\n\n' + CACHY_BLOCK)
        # Refresh only this database; the Arch databases keep matching the system.
        subprocess.run(['/usr/bin/pacman', '--config', str(config), '-Sy', '--noconfirm'],
                       stdin=subprocess.DEVNULL, check=True, timeout=300)
    if managed:
        return
    with tempfile.NamedTemporaryFile('w', dir=PACMAN_CONF.parent, prefix='.pacman.conf-', delete=False) as output_file:
        candidate = Path(output_file.name)
        try:
            output_file.write(current.rstrip('\n') + '\n\n' + CACHY_BLOCK)
            output_file.flush()
            os.fchmod(output_file.fileno(), PACMAN_CONF.stat().st_mode & 0o777)
            os.fsync(output_file.fileno())
            candidate.replace(PACMAN_CONF)
        finally:
            candidate.unlink(missing_ok=True)
    print('Repositório oficial do CachyOS adicionado ao Pacman.', flush=True)


def compatible_repositories():
    repositories = output('/usr/bin/pacman-conf', '--repo-list').splitlines()
    candidates = [name for name in repositories if CACHY_REPO.fullmatch(name)]
    if not candidates:
        raise ValueError('Os pacotes CachyOS precisam estar disponíveis em um repositório já '
                         'configurado no Pacman por um administrador.')
    hwcaps = output('/usr/lib/ld-linux-x86-64.so.2', '--help')
    cpu = Path('/proc/cpuinfo').read_text().partition('\n\n')[0]
    vendor = re.search(r'^vendor_id\s*:\s*AuthenticAMD$', cpu, re.M)
    family = re.search(r'^cpu family\s*:\s*(\d+)$', cpu, re.M)
    supported = {'cachyos'}
    for level in (3, 4):
        if f'x86-64-v{level} (supported' in hwcaps:
            supported.add(f'cachyos-v{level}')
    # Zen 4/5 optimized repositories require both the vendor CPU and v4.
    if vendor and family and 'cachyos-v4' in supported:
        cpu_family = int(family[1])
        if cpu_family >= 25:
            supported.add('cachyos-znver4')
        if cpu_family >= 26:
            supported.add('cachyos-znver5')
    return [name for name in candidates if name in supported]


def package_target(name, repositories):
    official = ARCH_TOOLS | NVIDIA_DRIVERS
    for repo in ([official[name]] if name in official else repositories):
        try:
            info = output('/usr/bin/pacman', '-Si', '--', f'{repo}/{name}')
        except ValueError:
            continue
        fields = {}
        for line in info.splitlines():
            key, separator, value = line.partition(':')
            if separator and key and not key[0].isspace():
                fields[key.strip()] = value.strip()
        version = fields.get('Version', '')
        if fields.get('Repository') == repo and fields.get('Name') == name and VERSION.fullmatch(version):
            require_trusted_repo(repo)
            return f'{repo}/{name}={version}', version
    raise ValueError(f'{name} não está disponível nas bases locais de repositórios compatíveis. '
                     'Confira a origem dos pacotes e a versão disponível no Pacman.')


def profile_targets(profile, installed, repositories):
    names = requested_packages(profile, installed, nvidia=has_nvidia())
    targets = {name: package_target(name, repositories) for name in names}
    if STANDARD_KERNEL in targets:
        if targets[STANDARD_KERNEL][1] != targets[STANDARD_KERNEL + '-headers'][1]:
            raise ValueError('O kernel CachyOS e seus headers precisam estar na mesma versão.')
        # Both repositories supply pahole, but the Arch build can lag the
        # minimum required by CachyOS headers. Explicitly resolve the tool.
        from_repo = targets[STANDARD_KERNEL + '-headers'][0].partition('/')[0]
        targets['pahole'] = package_target('pahole', [from_repo, *repositories, 'extra'])
        present = installed.get('pahole')
        if present and int(output('/usr/bin/vercmp', targets['pahole'][1], present)) < 0:
            targets.pop('pahole')
    return targets


def parse_transaction(plan):
    result = {}
    for line in plan.splitlines():
        fields = line.split()
        if len(fields) != 3 or not all(PACKAGE.fullmatch(v) for v in fields[:2]) or not VERSION.fullmatch(fields[2]):
            raise ValueError('Não consegui interpretar a lista de pacotes que o Pacman pretende instalar.')
        repo, name, version = fields
        if name in result:
            raise ValueError(f'O Pacman retornou mais de uma origem para {name}.')
        result[name] = (repo, version)
    return result


def check_transaction(plan, requested, installed):
    result = parse_transaction(plan)
    for name, (repo, _) in result.items():
        if repo not in ARCH_REPOS and not CACHY_REPO.fullmatch(repo):
            raise ValueError(f'A dependência {name} vem do repositório inesperado {repo}.')
        if name not in requested and (name in installed or repo not in ARCH_REPOS or
                                       name.startswith(('linux', 'nvidia', 'lib32-nvidia', 'systemd', 'mkinitcpio'))):
            raise ValueError(f'A instalação também exige alterar {name}. Use Atualizar geral '
                             'para alinhar o sistema antes de tentar novamente.')
    return result


def driver_targets(targets):
    """The NVIDIA packages of a profile, which only change as one complete stack."""
    drivers = set(targets) & NVIDIA_DRIVERS.keys()
    if not drivers:
        return drivers
    needed = set(NVIDIA_OPEN)
    if drivers & NVIDIA_PREBUILT.keys():
        needed = needed - {NVIDIA_DKMS} | NVIDIA_PREBUILT.keys()
    versions = {targets[name][1].split(':', 1)[-1].rsplit('-', 1)[0] for name in drivers}
    if not needed <= drivers or len(versions) != 1:
        raise ValueError('Os repositórios precisam oferecer a pilha NVIDIA Open completa e na mesma versão.')
    return drivers


def package_driver(target):
    """The exact driver version that a CachyOS NVIDIA module package was built for."""
    versions = set(re.findall(r'(?<!\S)nvidia-utils=([^\s-]+)', output('/usr/bin/pacman', '-Si', '--', target.partition('=')[0])))
    if len(versions) != 1:
        raise ValueError('Não consegui identificar o driver exigido por ' + target)
    return versions.pop().split(':', 1)[-1]


def older(targets, installed):
    return {name for name, (_, version) in targets.items()
            if name in installed and int(output('/usr/bin/vercmp', version, installed[name])) < 0}


def updatable_targets(targets, installed):
    """Split a profile update into what can change now and the packages that must wait.

    Arch and CachyOS publish a new NVIDIA driver at different times. Each side may only
    move with a driver that also serves the kernels of the other one.
    """
    behind = older(targets, installed)
    kernels = {name for name in targets if name in {STANDARD_KERNEL, STANDARD_KERNEL + '-headers', EAC_KERNEL}
               or name in STANDARD_MODULES | EAC_MODULES}
    drivers = targets.keys() & NVIDIA_DRIVERS.keys()
    cachyos = not kernels & behind
    arch = True
    if drivers:
        current = installed['nvidia-utils'].split(':', 1)[-1].rsplit('-', 1)[0]
        try:
            driver_targets(targets)
            offered = None if drivers & behind else targets['nvidia-utils'][1].split(':', 1)[-1].rsplit('-', 1)[0]
        except ValueError:
            offered = None
        required = {package_driver(targets[name][0]) for name in kernels & set(KERNEL_MODULES.values())}
        together = cachyos and offered is not None and required == {offered}
        arch = together or offered == current
        cachyos = together or (cachyos and required == {current})
    waiting = set(behind)
    if not cachyos:
        waiting |= kernels
    if not arch:
        waiting |= drivers | {'linux', 'linux-headers', 'linux-lts', 'linux-lts-headers'}
    return {name: target for name, target in targets.items() if name not in waiting}, waiting


def guard_hooks(directory, allowed, upgrades=(), removals=()):
    hookdir = directory / 'hooks'
    hookdir.mkdir()
    guard = directory / 'guard.py'
    guard.write_text(
        'import sys\n'
        f'allowed = {sorted(allowed)!r}\n'
        'unexpected = sorted(set(sys.stdin.read().split()) - set(allowed))\n'
        'if unexpected:\n'
        '    sys.exit("Pacotes fora da transação aprovada: " + ", ".join(unexpected))\n'
    )
    (hookdir / '00-callas-cachyos-targets.hook').write_text(
        '[Trigger]\nOperation = Install\nOperation = Upgrade\nType = Package\nTarget = *\n'
        '[Action]\nDescription = Verificar pacotes do perfil CachyOS\nWhen = PreTransaction\n'
        f'NeedsTargets\nAbortOnFail\nExec = /usr/bin/python3 {guard}\n'
    )
    upgrade_guard = directory / 'upgrades.py'
    upgrade_guard.write_text(
        'import sys\n'
        f'allowed = {sorted(upgrades)!r}\n'
        'unexpected = sorted(set(sys.stdin.read().split()) - set(allowed))\n'
        'if unexpected:\n'
        '    sys.exit("Atualizações fora do perfil: " + ", ".join(unexpected))\n'
    )
    (hookdir / '00-callas-cachyos-upgrades.hook').write_text(
        '[Trigger]\nOperation = Upgrade\nType = Package\nTarget = *\n'
        '[Action]\nDescription = Preservar versoes de outros pacotes\nWhen = PreTransaction\n'
        f'NeedsTargets\nAbortOnFail\nExec = /usr/bin/python3 {upgrade_guard}\n'
    )
    removal_guard = directory / 'removals.py'
    removal_guard.write_text(
        'import sys\n'
        f'allowed = {sorted(removals)!r}\n'
        'unexpected = sorted(set(sys.stdin.read().split()) - set(allowed))\n'
        'if unexpected:\n'
        '    sys.exit("Remoções fora do perfil: " + ", ".join(unexpected))\n'
    )
    (hookdir / '00-callas-cachyos-no-remove.hook').write_text(
        '[Trigger]\nOperation = Remove\nType = Package\nTarget = *\n'
        '[Action]\nDescription = Preservar os pacotes ja instalados\nWhen = PreTransaction\n'
        f'NeedsTargets\nAbortOnFail\nExec = /usr/bin/python3 {removal_guard}\n'
    )
    return hookdir


def install(profile):
    """Install packages and dependencies from the existing Pacman configuration."""
    if os.geteuid():
        raise ValueError('A instalação de pacotes CachyOS requer acesso administrativo.')
    installed = installed_packages()
    repositories = compatible_repositories()
    if not repositories:
        raise ValueError('Os repositórios CachyOS disponíveis não correspondem à arquitetura desta CPU.')
    targets = profile_targets(profile, installed, repositories)
    # The profile transaction checks the kernel signatures before it installs
    # anything, so the Arch tools that read them must already be in place.
    tools = {name: target for name, target in targets.items() if name in ARCH_TOOLS}
    if tools and len(tools) < len(targets):
        apply_targets(tools, installed)
        installed = installed_packages()
        targets = {name: target for name, target in targets.items() if name not in tools}
    apply_targets(targets, installed)


def apply_targets(targets, installed):
    drivers = driver_targets(targets)
    replaced = {NVIDIA_DKMS} & installed.keys() if drivers & NVIDIA_PREBUILT.keys() else set()
    for name, (_, version) in targets.items():
        if name in installed and int(output('/usr/bin/vercmp', version, installed[name])) < 0:
            raise ValueError(f'O repositório oferece uma versão anterior de {name}. '
                             'Atualize suas bases pelo fluxo normal antes de tentar novamente.')
    options = ['-S', '--needed', '--noconfirm']
    selection = [target for target, _ in targets.values()]
    try:
        plan = output('/usr/bin/pacman', *options, '--print', '--print-format', '%r %n %v', '--', *selection)
    except ValueError as error:
        raise ValueError('As dependências do CachyOS não são compatíveis com a instalação atual. '
                         'Confira os detalhes do Pacman, especialmente systemd e NVIDIA.\n' + str(error)) from error
    resolved = check_transaction(plan, targets.keys(), installed)
    for name, (repo, version) in resolved.items():
        if name in targets and targets[name] != (f'{repo}/{name}={version}', version):
            raise ValueError(f'O Pacman resolveu uma origem ou versão diferente para {name}.')
    if resolved:
        for repo in sorted({repo for repo, _ in resolved.values()}):
            require_trusted_repo(repo)
        with tempfile.TemporaryDirectory(prefix='callas-cachyos-', dir='/run') as temporary:
            hooks = guard_hooks(Path(temporary), resolved.keys(), targets.keys(), replaced)
            # Let Pacman retain dependency install reasons and honor site hooks.
            configured = output('/usr/bin/pacman-conf', 'HookDir').splitlines()
            hook_options = [arg for path in (*configured, str(hooks)) for arg in ('--hookdir', path)]
            env = dict(os.environ, LC_ALL='C')
            if resolved.keys() & (PROFILE_PACKAGES | NVIDIA_DRIVERS.keys()):
                preflight = hooks / '01-callas-profile-preflight.hook'
                preflight.write_text(
                    '[Trigger]\nOperation = Install\nOperation = Upgrade\nType = Package\nTarget = *\n'
                    '[Action]\nDescription = Verificar kernel, assinaturas EAC e NVIDIA\n'
                    'When = PreTransaction\nNeedsTargets\nAbortOnFail\n'
                    'Exec = /usr/local/libexec/callas-kernel-policy --preflight\n')
                env.update(CALLAS_KERNEL_UPDATE_CONTEXT='profile-install', CALLAS_PROFILE_PLAN=json.dumps(resolved),
                           CALLAS_PROFILE_DRIVERS=json.dumps(sorted(drivers)))
            # --noconfirm refuses to replace a conflicting package. 4 accepts only that
            # question, and the removal hook limits it to the DKMS driver.
            accept = ['--ask', '4'] if replaced else []
            command = ['/usr/bin/pacman', *hook_options, *options, *accept, '--', *selection]
            subprocess.run(command, stdin=subprocess.DEVNULL, check=True, env=env)
    current = installed_packages()
    expected = {name: version for name, (_, version) in targets.items()}
    expected.update({name: version for name, (_, version) in resolved.items()})
    if replaced & current.keys() or any(current.get(name) != version for name, version in expected.items()):
        raise ValueError('O Pacman não confirmou as versões previstas para o perfil CachyOS.')
    if drivers & resolved.keys():
        subprocess.run(['/usr/local/libexec/callas-kernel-policy', '--record-profile-driver'], check=True)
