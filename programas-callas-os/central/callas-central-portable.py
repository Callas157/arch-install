#!/usr/bin/env python3
"""Safe package-manager adapter for the standalone KDE Central."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

REPOSITORY = 'Callas157/arch-install'

PACKAGE_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9@.+_:-]{0,127}\Z')
ATOMIC_IDS = frozenset(('bazzite', 'silverblue', 'kinoite', 'sericea', 'onyx',
                        'coreos', 'fedora-coreos', 'aurora', 'bluefin', 'ublue'))


def parse_os_release(text):
    """Read os-release key/value pairs without evaluating shell syntax."""
    values = {}
    for raw in text.splitlines():
        key, separator, value = raw.partition('=')
        if not separator or not re.fullmatch(r'[A-Z0-9_]+', key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        values[key] = value
    return values


def platform_from_release(release):
    distro_id = release.get('ID', '').strip().lower()
    variant_id = release.get('VARIANT_ID', '').strip().lower()
    likes = {part.lower() for part in re.split(r'\s+', release.get('ID_LIKE', '').strip()) if part}
    if (distro_id in ATOMIC_IDS or distro_id.startswith(('bazzite-', 'ublue-'))
            or variant_id in ATOMIC_IDS or 'ublue' in likes):
        manager, family, immutable = 'rpm-ostree', 'fedora', True
    elif distro_id in ('arch', 'cachyos', 'endeavouros', 'manjaro') or 'arch' in likes:
        manager, family, immutable = 'pacman', 'arch', False
    elif distro_id in ('fedora', 'nobara') or 'fedora' in likes or 'rhel' in likes:
        manager, family, immutable = 'dnf', 'fedora', False
    elif distro_id in ('debian', 'ubuntu', 'linuxmint', 'pop') or {'debian', 'ubuntu'} & likes:
        manager, family, immutable = 'apt', 'debian', False
    elif distro_id in ('opensuse', 'opensuse-leap', 'opensuse-tumbleweed', 'suse') or 'opensuse' in likes or 'suse' in likes:
        manager, family, immutable = 'zypper', 'opensuse', False
    else:
        raise ValueError('A distribuição Linux não é compatível com um gerenciador suportado.')
    return {'id': distro_id, 'name': release.get('NAME', distro_id),
            'family': family, 'manager': manager, 'immutable': immutable}


def host_platform(path=Path('/etc/os-release')):
    try:
        release = parse_os_release(path.read_text(encoding='utf-8'))
    except OSError as exc:
        raise ValueError('Não foi possível identificar esta distribuição Linux.') from exc
    return platform_from_release(release)


def is_plasma(environment=None):
    environment = os.environ if environment is None else environment
    desktops = {part.casefold() for part in re.split(r'[:;]', environment.get('XDG_CURRENT_DESKTOP', '')) if part}
    return bool({'kde', 'plasma'} & desktops) or environment.get('KDE_FULL_SESSION', '').casefold() == 'true'


def require_plasma(environment=None):
    if not is_plasma(environment):
        raise ValueError('A Central independente requer uma sessão KDE Plasma ativa.')


def validate_package_name(name):
    if not isinstance(name, str) or not PACKAGE_NAME.fullmatch(name) or name.startswith('-'):
        raise ValueError('Nome de pacote inválido.')
    return name


def package_command(platform, action, name):
    name = validate_package_name(name)
    manager = platform.get('manager')
    if action == 'install':
        commands = {
            'pacman': ['pacman', '-S', '--needed', '--noconfirm', name],
            'dnf': ['dnf', 'install', '-y', name],
            'rpm-ostree': ['rpm-ostree', 'install', name],
            'apt': ['apt-get', 'install', '-y', name],
            'zypper': ['zypper', '--non-interactive', 'install', name],
        }
    elif action == 'remove':
        commands = {
            'pacman': ['pacman', '-R', '--noconfirm', name],
            'dnf': ['dnf', 'remove', '--noautoremove', '-y', name],
            'rpm-ostree': ['rpm-ostree', 'uninstall', name],
            'apt': ['apt-get', 'remove', '-y', '--no-auto-remove', name],
            'zypper': ['zypper', '--non-interactive', 'remove', '-y', name],
        }
    else:
        raise ValueError('Operação de pacote inválida.')
    try:
        return commands[manager]
    except KeyError as exc:
        raise ValueError('Gerenciador de pacotes não suportado.') from exc


def dolphin_glass_command(platform):
    """Install the Qt 6 style and the theme used as its base."""
    packages = {'pacman': ('kvantum',), 'dnf': ('kvantum',), 'rpm-ostree': ('kvantum', '--idempotent'),
                'apt': ('qt6-style-kvantum', 'qt-style-kvantum-themes'),
                'zypper': ('kvantum-qt6', 'kvantum-themes')}.get(platform.get('manager'))
    if not packages:
        raise ValueError('O vidro do Dolphin ainda não tem pacote conhecido nesta distribuição.')
    return [*package_command(platform, 'install', packages[0]), *packages[1:]]


def update_central(runner=subprocess.run, opener=urllib.request.urlopen):
    """Run the installer from the exact commit published now, in this user's profile."""
    def read(url):
        request = urllib.request.Request(url, headers={'User-Agent': 'CallasOS-Central'})
        with opener(request, timeout=30) as response:
            return response.read(1024 * 1024)
    if os.geteuid() == 0:
        raise ValueError('A Central é atualizada pela sua conta, sem senha de administrador.')
    print('Verificando a versão publicada no GitHub...', flush=True)
    try:
        # The list git itself reads. The API of GitHub allows only 60 queries per hour for the whole house.
        refs = read(f'https://github.com/{REPOSITORY}.git/info/refs?service=git-upload-pack')
        found = re.search(rb'(?m)^[0-9a-f]{4}([0-9a-f]{40}) refs/heads/main$', refs)
        if not found:
            raise ValueError('revisão inválida')
        commit = found[1].decode()
        installer = read(f'https://raw.githubusercontent.com/{REPOSITORY}/{commit}/'
                         'programas-callas-os/central/instalar-central.sh')
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise RuntimeError(f'Não consegui baixar a atualização. Nada foi alterado. ({error})') from error
    if not installer.startswith(b'#!/usr/bin/env bash\n'):
        raise RuntimeError('O instalador publicado não foi reconhecido. Nada foi alterado.')
    with tempfile.TemporaryDirectory(prefix='callas-central-') as folder:
        script = Path(folder) / 'instalar-central.sh'
        script.write_bytes(installer)
        return runner(['bash', str(script)], env={**os.environ, 'CALLAS_CENTRAL_COMMIT': commit},
                      check=False).returncode


def graphics_drivers(runner=subprocess.run):
    """Name each GPU and the kernel driver in use."""
    if not shutil.which('lspci'):
        return []
    try:
        output = runner(['lspci', '-k'], capture_output=True, text=True, timeout=10, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    result, name = [], None
    for line in output.splitlines():
        if line[:1].strip():
            name = line.partition(': ')[2] if re.search(r'VGA|3D|Display controller', line) else None
        elif name and 'Kernel driver in use:' in line:
            result.append((name, line.partition(':')[2].strip()))
            name = None
    return result


def update_commands(platform):
    # Bazzite documents ujust update as its supported host update entry point.
    if platform.get('id', '').startswith('bazzite'):
        return [['ujust', 'update']]
    commands = {
        'pacman': [['pacman', '-Syu', '--noconfirm']],
        'dnf': [['dnf', 'upgrade', '--refresh', '-y']],
        'rpm-ostree': [['rpm-ostree', 'upgrade']],
        'apt': [['apt-get', 'update'], ['apt-get', 'upgrade', '-y']],
        'zypper': [['zypper', '--non-interactive', 'refresh'], ['zypper', '--non-interactive', 'update', '-y']],
    }
    try:
        return commands[platform['manager']]
    except KeyError as exc:
        raise ValueError('Gerenciador de pacotes não suportado.') from exc


def flatpak_update_command():
    # In a terminal, which the Central gives, Flatpak shows how much was downloaded and how fast.
    return ['flatpak', 'update', *([] if sys.stdout.isatty() else ['--noninteractive']), '--assumeyes']


def cleanup_command(platform):
    commands = {
        'pacman': ['pacman', '-Sc', '--noconfirm'],
        'dnf': ['dnf', 'clean', 'packages'],
        'rpm-ostree': ['rpm-ostree', 'cleanup', '--base', '--repomd'],
        'apt': ['apt-get', 'clean'],
        'zypper': ['zypper', 'clean', '--all'],
    }
    try:
        return commands[platform['manager']]
    except KeyError as exc:
        raise ValueError('Gerenciador de pacotes não suportado.') from exc


def space(mebibytes):
    if mebibytes < 1:
        return 'nada para remover'
    return 'cerca de ' + (f'{mebibytes / 1024:.1f} GiB'.replace('.', ',') if mebibytes >= 1024 else f'{mebibytes:.0f} MiB')


def flatpak_references(*command):
    """Names listed by a read-only Flatpak command."""
    result = subprocess.run(['flatpak', *command], capture_output=True, text=True, check=False,
                            env={**os.environ, 'LC_ALL': 'C.UTF-8'})
    return {line.strip().removeprefix('runtime/') for line in result.stdout.splitlines() if line.count('/') >= 2}


def clean_system(platform):
    """Remove only what is downloaded again when needed: package cache and runtimes without any app."""
    place = '/var' if platform.get('immutable') else '/'

    def free():
        os.sync()
        return shutil.disk_usage(place).free / 1024**2
    start = free()
    print('==> Limpando o cache de pacotes', flush=True)
    pending = []
    if execute([['sudo', '-A', '--', *cleanup_command(platform)]]):
        pending.append('o cache de pacotes')
    middle = free()
    cleaned = ['Pacotes baixados e temporários do sistema: ' + space(middle - start)]
    kept = ['Seus arquivos, aplicativos e configurações']
    if shutil.which('flatpak'):
        print('==> Removendo componentes Flatpak que nenhum aplicativo usa', flush=True)
        listing = ('list', '--runtime', '--columns=ref')
        before = flatpak_references(*listing)
        # The program itself lists in English what it keeps, which reads like a removal.
        result = subprocess.run(['flatpak', 'uninstall', '--unused', '--noninteractive', '--assumeyes'],
                                capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL)
        if result.returncode:
            print(result.stdout + result.stderr, flush=True)
            pending.append('os componentes Flatpak')
        removed = sorted(name.split('/')[0] for name in before - flatpak_references(*listing))
        cleaned.append('Componentes Flatpak sem uso: ' + (
            f'{len(removed)} ({", ".join(removed)}), {space(free() - middle)}' if removed else 'nenhum'))
        pinned = flatpak_references('pin') | flatpak_references('pin', '--user')
        if pinned:
            kept.append(f'{len(pinned)} componentes Flatpak protegidos, como driver de vídeo e recursos de jogos')
    freed = free() - start
    print('\nO que foi limpo:', *('• ' + line for line in cleaned), '\nO que foi mantido:',
          *('• ' + line for line in kept), sep='\n', flush=True)
    if pending:
        print('Não foi possível limpar ' + ' e '.join(pending) + '.', file=sys.stderr, flush=True)
        return 1
    result = f'Espaço liberado: {space(freed)}.' if freed >= 1 else 'Não havia o que remover: o sistema já estava limpo.'
    print(f'\nLimpeza segura concluída. {result}', flush=True)
    return 0


def system_report(platform, runner=subprocess.run):
    kernel = os.uname().release if hasattr(os, 'uname') else 'indisponível'
    lines = [f"Distribuição: {platform.get('name', platform.get('id', 'Linux'))}",
             f"Gerenciador: {platform['manager']}", f'Kernel ativo: {kernel}',
             'KDE Plasma: ativo' if is_plasma() else 'KDE Plasma: sessão não detectada']
    try:
        # Em sistemas atômicos, / é uma imagem somente leitura sempre cheia.
        mount = '/var' if platform.get('immutable') else '/'
        disk = shutil.disk_usage(mount)
        lines.append(f"Espaço livre em {mount}: {disk.free // 1024**3} GiB")
    except OSError:
        pass
    lines.extend(f'Vídeo: {name} — driver {driver}' for name, driver in graphics_drivers())
    tpm_version = Path('/sys/class/tpm/tpm0/tpm_version_major')
    try:
        lines.append('TPM: versão ' + tpm_version.read_text(encoding='ascii').strip())
    except OSError:
        lines.append('TPM: não detectado pelo kernel')
    if shutil.which('mokutil'):
        try:
            result = runner(['mokutil', '--sb-state'], capture_output=True, text=True,
                            timeout=10, check=False)
            detail = (result.stdout or result.stderr).strip().splitlines()
            lines.append('Secure Boot: ' + (detail[0] if detail else 'estado indisponível'))
        except (OSError, subprocess.SubprocessError):
            lines.append('Secure Boot: não foi possível consultar o firmware')
    else:
        lines.append('Secure Boot: instale mokutil para consultar o estado')
    return '\n'.join(lines)


def run_child(command, **options):
    """Like subprocess.run, but a cancelled program has time to stop by itself."""
    options.pop('check', None)
    with subprocess.Popen(command, **options) as process:
        try:
            process.wait()
        except KeyboardInterrupt:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    process.terminate()
                except PermissionError:
                    pass
            raise
    return process


def stop_update(platform):
    """On atomic systems the work goes on in a service after its caller stops; stop it there."""
    if os.geteuid() or not (platform or {}).get('immutable'):
        return
    commands = [['rpm-ostree', 'cancel']]
    if platform.get('id', '').startswith('bazzite'):
        commands.insert(0, ['systemctl', 'stop', 'uupd-manual.service'])
    for command in commands:
        try:
            subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, timeout=60, check=False)
        except (OSError, subprocess.SubprocessError):
            pass


def execute(commands, runner=run_child):
    for command in commands:
        if shutil.which(command[0]) is None:
            raise RuntimeError(f'Comando necessário não instalado: {command[0]}')
        result = runner(command, check=False, text=True, stdin=subprocess.DEVNULL)
        if result.returncode:
            return result.returncode
    return 0


def reboot_staged(platform):
    if platform.get('immutable'):
        try:
            result = subprocess.run(['rpm-ostree', 'status', '--json'], capture_output=True,
                                    text=True, timeout=15, check=False)
            deployments = json.loads(result.stdout).get('deployments', []) if result.returncode == 0 else []
            if any(not item.get('booted', False) and item.get('staged', False) for item in deployments):
                return True
        except (OSError, subprocess.SubprocessError, ValueError, TypeError):
            pass
    if Path('/run/reboot-required').exists() or Path('/var/run/reboot-required').exists():
        return True
    if shutil.which('needs-restarting'):
        try:
            result = subprocess.run(['needs-restarting', '-r'], capture_output=True,
                                    text=True, timeout=15, check=False)
            return result.returncode == 1
        except (OSError, subprocess.SubprocessError):
            return False
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description='Central Callas OS independente')
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--check-plasma', action='store_true')
    action.add_argument('--platform', action='store_true')
    action.add_argument('--update', action='store_true')
    action.add_argument('--flatpak-update', action='store_true')
    action.add_argument('--install')
    action.add_argument('--remove')
    action.add_argument('--clean', action='store_true')
    action.add_argument('--install-dolphin-glass', action='store_true')
    action.add_argument('--update-central', action='store_true')
    action.add_argument('--report', action='store_true')
    args = parser.parse_args(argv)
    platform = None
    try:
        require_plasma() if args.check_plasma else None
        platform = host_platform() if not args.check_plasma and not args.flatpak_update else None
        if args.check_plasma:
            print('Sessão KDE Plasma detectada.')
            return 0
        if args.update_central:
            return update_central()
        if args.flatpak_update:
            if shutil.which('flatpak') is None:
                raise RuntimeError('Flatpak não está instalado nesta distribuição.')
            return execute([flatpak_update_command()])
        if args.platform:
            print(json.dumps(platform, ensure_ascii=False))
            return 0
        if args.report:
            print(system_report(host_platform()))
            return 0
        if args.clean:
            return clean_system(platform)
        if args.update:
            code = execute(update_commands(platform))
            if code == 0 and reboot_staged(platform):
                print('CALLAS_REBOOT_REQUIRED=1', flush=True)
            return code
        if args.install_dolphin_glass:
            code = execute([dolphin_glass_command(platform)])
            if code == 0 and platform.get('immutable'):
                print('CALLAS_REBOOT_REQUIRED=1', flush=True)
            return code
        if args.install:
            return execute([package_command(platform, 'install', args.install)])
        if args.remove:
            return execute([package_command(platform, 'remove', args.remove)])
    except KeyboardInterrupt:
        if args.update or args.install_dolphin_glass:
            stop_update(platform)
        print('Operação cancelada.', flush=True)
        return 130
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
