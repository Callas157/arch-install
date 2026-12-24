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

APP = Path(__file__).resolve().parent
CATALOG = APP / 'callas-apps.json'
SOURCES = APP / 'callas-portable-apps.json'
CLOCK = 'com.github.prayag2.modernclock'
FLATHUB = 'https://dl.flathub.org/repo/flathub.flatpakrepo'
FLATPAK_ID = re.compile(r'[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+')
FLATPAK_REF = re.compile(r'[A-Za-z0-9._-]+/[A-Za-z0-9_]+/[A-Za-z0-9._-]+')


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


def choose(entry, sources, platform, native, flatpaks, *, flatpak=True, repository=(), aur=False, foreign=()):
    """Return (kind, name, installed), or None when this system has no version of the app."""
    package = sources.get('native', {}).get(platform['family'])
    identifier = sources.get('flatpak')
    if package in native:
        return 'aur' if aur and package in foreign else 'native', package, True
    if identifier in flatpaks:
        return 'flatpak', identifier, True
    installable = bool(package) and not platform.get('immutable')
    if platform['manager'] == 'pacman':
        if installable and (entry['source'] == 'repo' or package in repository):
            return 'native', package, False
        if installable and aur:
            return 'aur', package, False
        installable = False
    if identifier and flatpak:
        return 'flatpak', identifier, False
    if installable and entry['name'] not in ('brave-bin', 'discord', 'steam'):
        # These three need extra repositories outside Arch.
        return 'native', package, False
    return None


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
    return defaults['defaults'], sources['applications']


def updatable(kind, platform):
    """Whether this program can be updated alone; pacman and system images move everything together."""
    return kind in ('flatpak', 'aur') or platform['manager'] in ('dnf', 'apt', 'zypper')


def removal(kind, name, platform, flatpaks):
    """What --remove receives for this installed program, or why it stays."""
    if kind == 'flatpak':
        return {'kind': 'flatpak-' + flatpaks[name]['scope'], 'id': 'app/' + flatpaks[name]['ref'],
                'blocked': False, 'reason': 'Remove só o aplicativo. Dados pessoais e runtimes são preservados.'}
    blocked = bool(platform.get('immutable'))
    return {'kind': 'native', 'id': name, 'blocked': blocked,
            'reason': 'Faz parte da imagem do sistema e não pode ser removido aqui.' if blocked else
                      'Remove somente este pacote; dependências de outros programas bloqueiam a operação.'}


def rows():
    entries, sources = catalog()
    platform = module('callas-central-portable').host_platform()
    native, flatpaks = native_inventory(platform['manager']), flatpak_inventory()
    repository, foreign, extras = (), (), module('callas-extras')
    if platform['manager'] == 'pacman':
        foreign = query(['pacman', '-Qmq'], optional=True).split()
        repository = repository_packages([entry['name'] for entry in entries
                                          if entry['source'] == 'aur' and entry['name'] not in native])
    result = []
    for entry in entries:
        row = {key: entry[key] for key in ('title', 'icon', 'description')}
        if entry['source'] == 'plasmoid':
            if entry['name'] != CLOCK:
                continue
            row.update(source='plasmoid', name=CLOCK, installed=module('callas-widget').package_installed(),
                       version='1.0.0', desktop='')
        else:
            options = dict(repository=repository, foreign=foreign,
                           aur=platform['manager'] == 'pacman' and machine.machine() == 'x86_64')
            arguments = entry, sources.get(entry['name'], {}), platform, native, flatpaks
            selected = choose(*arguments, flatpak=bool(shutil.which('flatpak')), **options)
            if selected is None and extras.missing(platform, 'flatpak'):
                selected = choose(*arguments, **options)
            if selected is None:
                continue
            kind, name, installed = selected
            if entry['name'] in ('discord', 'epic-games-launcher-bin') and official_builds(platform):
                # callas-extras.py offers the official builds: Discord detects games there;
                # a package installed before still shows up here to open and update.
                if not installed:
                    continue
                row['title'] += ' (Flatpak)' if kind == 'flatpak' else ' (pacote)'
            personal = '' if installed else desktop_file((sources[entry['name']].get('local'),),
                                                         (personal_applications(),))
            if personal:
                # Installed by the user outside the package managers, e.g. an AppImage.
                row.update(source='local', name=name, installed=True, version='', desktop=personal, id='local:' + name)
                result.append(row)
                continue
            version = (native[name] if kind != 'flatpak' else flatpaks[name]['version']) if installed else ''
            row.update(source=kind, name=name, installed=installed, version=version, desktop='')
            if kind != 'flatpak' and installed:
                identifier = sources[entry['name']].get('flatpak', '')
                row['desktop'] = desktop_file((name, entry['name'], entry['icon'], identifier, 'org.kde.' + entry['icon']))
        if installed:
            row.update(updatable=updatable(kind, platform), removal=removal(kind, name, platform, flatpaks))
        needs = {'aur': ['paru'], 'flatpak': ['flatpak']}.get(row['source'], [])
        row['missing'] = extras.missing(platform, *needs)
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


def native_transaction(action, name):
    portable = module('callas-central-portable')
    platform = portable.host_platform()
    if platform.get('immutable'):
        raise ValueError('Neste sistema os pacotes nativos fazem parte da imagem e mudam com ela.')
    run(['sudo', '-A', '--', *portable.package_command(platform, action, name)])


def aur_package(name):
    module('callas-extras').install_package(name, module('callas-central-portable').host_platform())


def install(ids):
    choices = {row['id']: row for row in rows()}
    if not ids or len(ids) != len(set(ids)) or any(key not in choices for key in ids):
        raise ValueError('Seleção inválida. Nenhum aplicativo foi instalado.')
    failed = []
    for key in ids:
        row = choices[key]
        if row['installed']:
            continue
        print('==> Instalando ' + row['title'], flush=True)
        try:
            if row['source'] == 'plasmoid':
                run([sys.executable, str(APP / 'callas-widget.py'), '--install'])
            elif row['source'] == 'flatpak':
                run(['flatpak', 'install', '--' + flathub_scope(), '--noninteractive', '--assumeyes',
                     'flathub', row['name']])
            elif row['source'] == 'aur':
                aur_package(row['name'])
            else:
                native_transaction('install', row['name'])
            print(row['title'] + ': instalado.', flush=True)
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
                run(['flatpak', 'update', '--noninteractive', '--assumeyes', 'app/' + row['name']])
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
                  for row in rows() if row['source'] in ('native', 'aur') and row['installed'])
    return sorted(result, key=lambda app: app['name'].casefold())


def remove(kind, identifier):
    app = next((app for app in removable() if (app['kind'], app['id']) == (kind, identifier)), None)
    if app is None or app['blocked']:
        raise ValueError('Este aplicativo não pode ser removido pela Central.')
    if kind == 'native':
        native_transaction('remove', identifier)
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
    if next(item for item in monitors() if item['name'] == name).get('priority') != 1:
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
