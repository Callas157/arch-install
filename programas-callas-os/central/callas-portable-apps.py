#!/usr/bin/env python3
"""Callas OS application list for other distributions, as Flatpak or native package.

Everything runs as the desktop user. Flatpak asks for authorization by itself;
only a native package transaction goes through sudo, one named package at a time.
"""
from configparser import ConfigParser, Error as ConfigError
import importlib.util
import json
import os
from pathlib import Path
import platform as machine
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

APP = Path(__file__).resolve().parent
CATALOG = APP / 'callas-apps.json'
SOURCES = APP / 'callas-portable-apps.json'
RESTART = 'CALLAS_REBOOT_REQUIRED=1'
CLOCK = 'com.github.prayag2.modernclock'
FLATHUB = 'https://dl.flathub.org/repo/flathub.flatpakrepo'
FLATPAK_ID = re.compile(r'[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+')
FLATPAK_REF = re.compile(r'[A-Za-z0-9._-]+/[A-Za-z0-9_]+/[A-Za-z0-9._-]+')

# Official repositories, as published in https://brave.com/origin/linux/.
BRAVE_RPM = 'https://brave-browser-rpm-release.s3.brave.com'
BRAVE_APT = 'https://brave-browser-apt-release.s3.brave.com'
BRAVE_KEYRING = '/usr/share/keyrings/brave-browser-archive-keyring.gpg'
BRAVE_REPO = f'''[brave-browser]
name=Brave Browser
enabled=1
autorefresh=1
gpgcheck=1
gpgkey={BRAVE_RPM}/brave-core.asc
baseurl={BRAVE_RPM}/$basearch
'''
BRAVE_SOURCES = f'''Types: deb
URIs: {BRAVE_APT}
Suites: stable
Components: main
Architectures: amd64
Signed-By: {BRAVE_KEYRING}
'''


def module(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), APP / (name + '.py'))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def query(argv, *, optional=False):
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                timeout=30, env=dict(os.environ, LC_ALL='C.UTF-8'))
    except (OSError, subprocess.SubprocessError):
        if optional:
            return ''
        raise
    if result.returncode:
        if optional:
            return ''
        raise RuntimeError(result.stderr.strip() or 'Falha ao consultar ' + argv[0])
    return result.stdout


def run(argv):
    print('$ ' + ' '.join(argv), flush=True)
    result = subprocess.run(argv, stdin=subprocess.DEVNULL)
    if result.returncode:
        raise RuntimeError(f'{Path(argv[0]).name} terminou com o código {result.returncode}.')


def quiet_flatpak():
    """In a terminal, which the Central gives, Flatpak shows how much was downloaded and how fast."""
    return [] if sys.stdout.isatty() else ['--noninteractive']


def native_inventory(manager):
    if manager == 'pacman':
        lines = query(['pacman', '-Q']).splitlines()
    elif manager == 'apt':
        lines = [line[2:] for line in query(
            ['dpkg-query', '-W', '-f', '${db:Status-Abbrev}|${Package} ${Version}\n']).replace('ii |', 'ii').splitlines()
            if line.startswith('ii')]
    else:
        lines = query(['rpm', '-qa', '--qf', '%{NAME} %{VERSION}\n']).splitlines()
    return dict(line.split(maxsplit=1) for line in lines if len(line.split(maxsplit=1)) == 2)


def flatpak_inventory():
    """Map application ID to its version, scope and full reference."""
    found = {}
    if not shutil.which('flatpak'):
        return found
    output = query(['flatpak', 'list', '--app', '--columns=application,installation,ref,name,version'], optional=True)
    for line in output.splitlines():
        fields = (line.split('\t') + [''] * 5)[:5]
        identifier, scope, ref, name, version = (field.strip() for field in fields)
        if FLATPAK_ID.fullmatch(identifier) and FLATPAK_REF.fullmatch(ref):
            found.setdefault(identifier, {'scope': 'user' if scope == 'user' else 'system', 'ref': ref,
                                          'name': name or identifier, 'version': version})
    return found


def repository_packages(names):
    """AUR names count as native only when a repository enabled on this machine ships them."""
    return {name for name in names if query(['pacman', '-Si', '--', name], optional=True)}


def offered_packages(manager, names):
    """Names the enabled repositories really have; None when this system could not tell."""
    if manager == 'dnf':
        found = set(query(['dnf', '-C', '-q', 'repoquery', '--qf', '%{name}\n', *names], optional=True).split())
    elif manager == 'apt':
        output = query(['apt-cache', 'policy', *names], optional=True)
        found = set(re.findall(r'(?m)^(\S+):\n  Installed: .*\n  Candidate: (?!\(none\))', output))
        if 'i386' not in query(['dpkg', '--print-foreign-architectures'], optional=True).split():
            found.discard('steam-installer')  # Listed, but impossible to install.
    elif manager == 'zypper':
        output = query(['zypper', '--no-refresh', '--non-interactive', '--xmlout', 'search', '-x', '-t', 'package', *names],
                       optional=True)
        found = set(re.findall(r'<solvable [^>]*\bname="([^"]+)"', output))
    else:
        return None
    return found & set(names) or None


def package_name(sources, platform):
    """'listed' packages come from extra repositories: offered only where one of them is enabled."""
    return next((sources[key][platform['family']] for key in ('native', 'listed')
                 if platform['family'] in sources.get(key, {})), None)


def versions(entry, sources, platform, *, flatpak=True, repository=(), aur=False, offered=None):
    """Every (kind, name) this system can install, the recommended one first."""
    package, identifier = package_name(sources, platform), sources.get('flatpak')
    if sources.get('repository') and platform['manager'] != 'pacman':
        return [('native', package)] if package and official_builds(platform) else []
    found = []
    if package and platform['manager'] == 'pacman':
        if entry['source'] == 'repo' or package in repository:
            found.append(('native', package))
        elif aur and 'aur' in (entry['source'], *entry):
            found.append(('aur', package))
    if identifier and flatpak:
        # Arch recommends its own package, except for the programs Callas OS brings as Flatpak.
        found.insert(0 if entry['source'] == 'flatpak' else len(found), ('flatpak', identifier))
    if package and platform['manager'] != 'pacman' and not platform.get('immutable') and (
            package in offered if offered is not None else platform['family'] in sources.get('native', {})):
        found.append(('native', package))
    return found


def choose(entry, sources, platform, native, flatpaks, *, foreign=(), **options):
    """Return (kind, name, installed), or None when this system has no version of the app."""
    package = package_name(sources, platform)
    if package in native:
        return 'aur' if options.get('aur') and package in foreign else 'native', package, True
    if sources.get('flatpak') in flatpaks:
        return 'flatpak', sources['flatpak'], True
    return next(((*version, False) for version in versions(entry, sources, platform, **options)), None)


def official_builds(platform):
    return platform['family'] != 'arch' and machine.machine() == 'x86_64'


def personal_applications():
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'applications'


def desktop_file(stems, folders=None):
    for stem in filter(None, stems):
        for folder in folders or (personal_applications(), Path('/usr/local/share/applications'),
                                  Path('/usr/share/applications')):
            path = folder / (stem + '.desktop')
            parser = ConfigParser(interpolation=None, strict=False)
            try:
                if parser.read(path, encoding='utf-8') and parser['Desktop Entry'].get('Hidden') != 'true':
                    return str(path)
            except (OSError, ConfigError, KeyError, UnicodeError):
                continue
    return ''


def catalog():
    defaults = json.loads(CATALOG.read_text(encoding='utf-8'))
    sources = json.loads(SOURCES.read_text(encoding='utf-8'))
    if defaults.get('schema') != 1 or sources.get('schema') != 1:
        raise ValueError('Catálogo de aplicativos inválido. Atualize a Central.')
    for entry in defaults['defaults']:
        identifier = entry['name'] if entry['source'] == 'flatpak' else entry.get('flatpak')
        if identifier:
            sources['applications'][entry['name']]['flatpak'] = identifier
    return defaults['defaults'], sources['applications']


def updatable(kind, platform):
    """Whether this program can be updated alone; pacman and system images move everything together."""
    return kind in ('flatpak', 'aur') or platform['manager'] in ('dnf', 'apt', 'zypper')


def layered(name, platform):
    """Whether this package is added over a system image, instead of being part of it."""
    return bool(platform.get('immutable')) and any(
        source.get('repository') and source['native'].get(platform['family']) == name
        for source in json.loads(SOURCES.read_text(encoding='utf-8'))['applications'].values())


def next_layer():
    """Packages added to the image of the next start; None when nothing waits for a restart."""
    try:
        deployments = json.loads(query(['rpm-ostree', 'status', '--json'], optional=True) or '{}').get('deployments')
    except ValueError:
        return None
    if not deployments or deployments[0].get('booted'):
        return None
    return set(deployments[0].get('requested-packages') or ())


def removal(kind, name, platform, flatpaks):
    """What --remove receives for this installed program, or why it stays."""
    if kind == 'flatpak':
        return {'kind': 'flatpak-' + flatpaks[name]['scope'], 'id': 'app/' + flatpaks[name]['ref'],
                'blocked': False, 'reason': 'Remove só o aplicativo. Dados pessoais e runtimes são preservados.'}
    if layered(name, platform):
        return {'kind': 'native', 'id': name, 'blocked': False,
                'reason': 'Remove o pacote acrescentado ao sistema. Ele sai quando o PC reiniciar.'}
    blocked = bool(platform.get('immutable'))
    return {'kind': 'native', 'id': name, 'blocked': blocked,
            'reason': 'Faz parte da imagem do sistema e não pode ser removido aqui.' if blocked else
                      'Remove somente este pacote; dependências de outros programas bloqueiam a operação.'}


NEEDS = {'aur': ('paru',), 'flatpak': ('flatpak',)}


def rows():
    entries, sources = catalog()
    platform = module('callas-central-portable').host_platform()
    native, flatpaks = native_inventory(platform['manager']), flatpak_inventory()
    repository, foreign, offered, extras = (), (), None, module('callas-extras')
    if platform['manager'] == 'pacman':
        foreign = query(['pacman', '-Qmq'], optional=True).split()
        names = [package_name(sources[entry['name']], platform) for entry in entries
                 if entry['source'] in ('aur', 'flatpak')]
        repository = repository_packages([name for name in names if name and name not in native])
    elif not platform.get('immutable'):
        names = [package_name(source, platform) for source in sources.values() if not source.get('repository')]
        offered = offered_packages(platform['manager'], [name for name in names if name and name not in native])
    waiting = next_layer() if platform.get('immutable') else None
    result = []
    for entry in entries:
        row = {key: entry[key] for key in ('title', 'icon', 'description')}
        if entry['source'] == 'plasmoid':
            if entry['name'] != CLOCK:
                continue
            row.update(source='plasmoid', name=CLOCK, installed=module('callas-widget').package_installed(),
                       version='1.0.0', desktop='')
        else:
            options = dict(repository=repository, offered=offered,
                           aur=platform['manager'] == 'pacman' and machine.machine() == 'x86_64')
            source = sources.get(entry['name'], {})
            ready = bool(shutil.which('flatpak'))
            found = versions(entry, source, platform, flatpak=ready, **options)
            if not ready and extras.missing(platform, 'flatpak'):
                found += [version for version in versions(entry, source, platform, **options) if version not in found]
            selected = choose(entry, source, platform, native, flatpaks, foreign=foreign, flatpak=ready, **options)
            if selected is None and found:
                selected = (*found[0], False)
            if selected is None:
                continue
            kind, name, installed = selected
            if entry['name'] in ('discord', 'epic-games-launcher-bin') and official_builds(platform):
                # callas-extras.py offers the official builds: Discord detects games there;
                # a package installed before still shows up here to open and update.
                if installed:
                    row['title'] += ' (Flatpak)' if kind == 'flatpak' else ' (pacote)'
                elif ('flatpak', source.get('flatpak')) in found:
                    # The interface joins it to the official build, as the other version of the same program.
                    kind, name = 'flatpak', source['flatpak']
                    row['alternative'] = 'discord' if entry['name'] == 'discord' else 'epic'
                else:
                    continue
            elif not installed and len(found) > 1:
                row['options'] = [dict(id=option + ':' + package, source=option, name=package,
                                       missing=extras.missing(platform, *NEEDS.get(option, ())))
                                  for option, package in found]
            personal = '' if installed or row.get('alternative') else desktop_file((sources[entry['name']].get('local'),),
                                                         (personal_applications(),))
            if personal:
                row.pop('options', None)
                # Installed by the user outside the package managers, e.g. an AppImage.
                row.update(source='local', name=name, installed=True, version='', desktop=personal, id='local:' + name)
                result.append(row)
                continue
            version = (native[name] if kind != 'flatpak' else flatpaks[name]['version']) if installed else ''
            row.update(source=kind, name=name, installed=installed, version=version, desktop='')
            if kind != 'flatpak' and installed:
                identifier = sources[entry['name']].get('flatpak', '')
                row['desktop'] = desktop_file((name, entry['name'], entry['icon'], identifier, 'org.kde.' + entry['icon']))
            if sources[entry['name']].get('repository') and platform['manager'] != 'pacman':
                row['description'] = sources[entry['name']]['description']
                row['notice'] = 'A Central adiciona o repositório oficial da Brave ao sistema.'
                if platform.get('immutable'):
                    row['restart'] = True
                    row['notice'] = ('Ele entra como pacote do sistema e só aparece depois de reiniciar o PC. '
                                     + row['notice'])
                    if waiting is not None and (name in waiting) != installed:
                        row['pending'] = 'remove' if installed else 'install'
        if installed or row.get('pending'):
            row.update(updatable=updatable(kind, platform), removal=removal(kind, name, platform, flatpaks))
        row['missing'] = extras.missing(platform, *NEEDS.get(row['source'], ()))
        row['id'] = row['source'] + ':' + row['name']
        result.append(row)
    return result


def flathub_scope():
    """Prefer the shared installation when Flathub is configured there."""
    for scope in ('system', 'user'):
        if 'flathub' in query(['flatpak', 'remotes', '--' + scope, '--columns=name'], optional=True).split():
            return scope
    run(['flatpak', 'remote-add', '--user', '--if-not-exists', 'flathub', FLATHUB])
    return 'user'


def root_write(content, target):
    with tempfile.NamedTemporaryFile(prefix='callas-') as file:
        file.write(content)
        file.flush()
        run(['sudo', '-A', '--', 'install', '-D', '-o', 'root', '-g', 'root', '-m', '0644', file.name, target])


def has_repository(folder, address):
    """Whether an enabled repository file of this system already points to the address."""
    for path in Path(folder).glob('*'):
        try:
            lines = [line.strip() for line in path.read_text(encoding='utf-8').splitlines()]
        except (OSError, UnicodeError):
            continue
        if any(address in line and not line.startswith('#') for line in lines) and not any(
                line.replace(' ', '').casefold() in ('enabled=0', 'enabled:no') for line in lines):
            return True
    return False


def add_brave_repository(manager):
    """Return the files created now, so a failed installation can take them back."""
    if manager == 'apt':
        if has_repository('/etc/apt/sources.list.d', BRAVE_APT):
            return []
        with urllib.request.urlopen(BRAVE_APT + '/brave-browser-archive-keyring.gpg', timeout=30) as response:
            key = response.read(1024 * 1024)
        if not key:
            raise RuntimeError('A chave da Brave não foi baixada. Nada foi alterado.')
        target = '/etc/apt/sources.list.d/brave-browser-release.sources'
        root_write(key, BRAVE_KEYRING)
        root_write(BRAVE_SOURCES.encode(), target)
        return [target]
    folder = '/etc/zypp/repos.d' if manager == 'zypper' else '/etc/yum.repos.d'
    if has_repository(folder, BRAVE_RPM):
        return []
    target = folder + '/brave-browser.repo'
    root_write(BRAVE_REPO.encode(), target)
    return [target]


def install_from_vendor(name, platform):
    """Install from the official repository of the program, added on the first time."""
    manager = platform['manager']
    added = add_brave_repository(manager)
    try:
        if manager == 'apt':
            run(['sudo', '-A', '--', 'apt-get', 'update'])
        elif manager == 'zypper' and added:
            run(['sudo', '-A', '--', 'zypper', '--non-interactive', '--gpg-auto-import-keys', 'refresh', 'brave-browser'])
        native_transaction('install', name)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        if added:
            # A repository without use could stop the next system update.
            subprocess.run(['sudo', '-A', '--', 'rm', '-f', '--', *added], stdin=subprocess.DEVNULL, check=False)
        raise


def native_transaction(action, name):
    portable = module('callas-central-portable')
    platform = portable.host_platform()
    if platform.get('immutable') and not layered(name, platform):
        raise ValueError('Neste sistema os pacotes nativos fazem parte da imagem e mudam com ela.')
    command = portable.package_command(platform, action, name)
    run(['sudo', '-A', '--', *command, *(['--idempotent', '--assumeyes'] if platform.get('immutable') else [])])


def aur_package(name):
    module('callas-extras').install_package(name, module('callas-central-portable').host_platform())


def install(ids):
    choices = {row['id']: row for row in rows()}
    for row in list(choices.values()):
        # The person may have picked the version that is not the recommended one.
        choices.update({option['id']: {**row, **option} for option in row.get('options', ())})
    if not ids or len(ids) != len(set(ids)) or any(key not in choices for key in ids):
        raise ValueError('Seleção inválida. Nenhum aplicativo foi instalado.')
    failed = []
    for key in ids:
        row = choices[key]
        if row['installed'] or row.get('pending'):
            continue
        print('==> Instalando ' + row['title'], flush=True)
        try:
            if row['source'] == 'plasmoid':
                run([sys.executable, str(APP / 'callas-widget.py'), '--install'])
            elif row['source'] == 'flatpak':
                run(['flatpak', 'install', '--' + flathub_scope(), *quiet_flatpak(), '--assumeyes',
                     'flathub', row['name']])
            elif row['source'] == 'aur':
                aur_package(row['name'])
            elif row.get('notice'):
                install_from_vendor(row['name'], module('callas-central-portable').host_platform())
            else:
                native_transaction('install', row['name'])
            print(row['title'] + ': ' + ('pronto. Aparece depois de reiniciar o PC.' if row.get('restart') else
                                         'instalado.'), flush=True)
            if row.get('restart'):
                print(RESTART, flush=True)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            failed.append(row['title'])
            print(f"{row['title']}: {error}", file=sys.stderr, flush=True)
    if failed:
        raise RuntimeError('Não foram instalados: ' + ', '.join(failed))


def update(keys):
    choices = {row['id']: row for row in rows() if row['installed'] and row.get('updatable')}
    if not keys or any(key not in choices for key in keys):
        raise ValueError('Este aplicativo é atualizado junto com o sistema.')
    chosen, failed = [choices[key] for key in dict.fromkeys(keys)], []
    if any(row['source'] == 'native' for row in chosen) and shutil.which('apt-get'):
        # Without a fresh list, APT answers that the old version is the newest one.
        run(['sudo', '-A', '--', 'apt-get', 'update'])
    for row in chosen:
        print('==> Atualizando ' + row['title'], flush=True)
        try:
            if row['source'] == 'aur':
                aur_package(row['name'])
            elif row['source'] == 'flatpak':
                run(['flatpak', 'update', *quiet_flatpak(), '--assumeyes', 'app/' + row['name']])
            else:
                # In dnf, apt and zypper, installing a present package brings its newest version.
                native_transaction('install', row['name'])
            print(row['title'] + ': atualização verificada.', flush=True)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            failed.append(row['title'])
            print(f"{row['title']}: {error}", file=sys.stderr, flush=True)
    if failed:
        raise RuntimeError('Não foram atualizados: ' + ', '.join(failed))


def removable():
    platform = module('callas-central-portable').host_platform()
    result = [{'kind': 'flatpak-' + app['scope'], 'id': 'app/' + app['ref'], 'name': app['name'],
               'version': app['version'], 'icon': identifier,
               'source': 'Flatpak — ' + ('usuário' if app['scope'] == 'user' else 'sistema'), 'blocked': False,
               'reason': 'Remove só o aplicativo. Dados pessoais e runtimes são preservados.'}
              for identifier, app in flatpak_inventory().items()]
    result.extend({**row['removal'], 'name': row['title'], 'version': row['version'],
                   'icon': row['icon'], 'source': 'Nativo'}
                  for row in rows() if row['source'] in ('native', 'aur')
                  and (row['installed'] or row.get('pending')) and row.get('pending') != 'remove')
    return sorted(result, key=lambda app: app['name'].casefold())


def remove(kind, identifier):
    app = next((app for app in removable() if (app['kind'], app['id']) == (kind, identifier)), None)
    if app is None or app['blocked']:
        raise ValueError('Este aplicativo não pode ser removido pela Central.')
    if kind == 'native':
        native_transaction('remove', identifier)
        platform = module('callas-central-portable').host_platform()
        if platform.get('immutable') and identifier in native_inventory(platform['manager']):
            print(app['name'] + ': sai do sistema quando o PC reiniciar. Dados pessoais preservados.')
            print(RESTART)
            return
    else:
        run(['flatpak', 'uninstall', '--' + kind.removeprefix('flatpak-'), '--noninteractive', '--assumeyes', identifier])
    print(app['name'] + ': removido. Dados pessoais preservados.')


def monitors():
    data = json.loads(query(['kscreen-doctor', '-j']))
    active = [item for item in data['outputs'] if item.get('connected') and item.get('enabled', True)]
    if not active:
        raise RuntimeError('Nenhum monitor ativo encontrado.')
    return active


def set_primary(name, expected):
    current = monitors()
    if sorted(item['name'] for item in current) != sorted(expected):
        raise RuntimeError('Os monitores mudaram. Atualize a lista novamente.')
    if any(item.get('replicationSource', 0) for item in current):
        raise RuntimeError('Desative o espelhamento nas configurações de telas antes de escolher o principal.')
    chosen = next((item for item in current if item['name'] == name), None)
    if chosen is None:
        raise RuntimeError('Monitor desconectado; nenhuma alteração aplicada.')
    others = sorted((item for item in current if item is not chosen), key=lambda item: item.get('priority', 100))
    query(['kscreen-doctor', *(f"output.{item['id']}.priority.{index}"
                               for index, item in enumerate([chosen, *others], 1))])
    for _ in range(8):  # KDE answers before the new order is ready.
        if next((item for item in monitors() if item['name'] == name), {}).get('priority') == 1:
            break
        time.sleep(.25)
    else:
        raise RuntimeError('O KDE não confirmou o monitor principal.')
    print('Principal: ' + name)


def main(arguments):
    if os.geteuid() == 0:
        raise ValueError('Execute como o usuário da sessão gráfica.')
    match arguments:
        case ['--list'] | ['--list-local']:
            print(json.dumps(rows(), ensure_ascii=False))
        case ['--restore', _, *ids]:
            install(ids)
        case ['--update', _, *keys]:
            update(keys)
        case ['--list-removable']:
            print(json.dumps(removable(), ensure_ascii=False))
        case ['--remove', kind, identifier]:
            remove(kind, identifier)
        case ['--list-json']:
            print(json.dumps(monitors()))
        case ['--set-primary', name, '--expected', expected, *options]:
            set_primary(name, json.loads(expected))
            chosen = [option.removeprefix('--com-') for option in options if option.startswith('--com-')]
            if chosen:
                module('callas-extras').apply_monitor(name, chosen)
        case _:
            raise ValueError('Operação inválida.')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
