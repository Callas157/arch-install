#!/usr/bin/python3
"""Offer clean-install desktop applications without provisioning unchecked apps."""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys
import urllib.parse
import urllib.request

CATALOG = Path(__file__).with_name('callas-apps.json')
OTHERS = ('repo', 'aur', 'flatpak')  # Optional catalog fields: package name of the other version.


def apps_module():
    path = Path(__file__).with_name('callas-apps.py')
    if not path.exists(): path = path.with_suffix('')
    loader = SourceFileLoader('defaults_apps', str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec); loader.exec_module(module); return module


def widget_module():
    path = Path(__file__).with_name('callas-widget.py')
    if not path.exists(): path = path.with_suffix('')
    loader = SourceFileLoader('defaults_widget', str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec); loader.exec_module(module); return module


def identity(entry):
    kind = entry['source'] if entry['source'] in ('flatpak', 'plasmoid') else 'native'
    return kind + ':' + entry['name']


def versions(entry):
    """The version Callas OS brings and, when the catalog has one, the other the person may pick."""
    base = {key: value for key, value in entry.items() if key not in OTHERS}
    return [base, *(dict(base, source=key, name=entry[key]) for key in OTHERS if key in entry)]


def defaults():
    data = json.loads(CATALOG.read_text())
    if data.get('schema') != 1 or not isinstance(data.get('defaults'), list):
        raise ValueError('Catálogo de aplicativos padrão inválido. Atualize a Central.')
    apps = apps_module(); seen = set()
    if any(not isinstance(entry, dict) for entry in data['defaults']):
        raise ValueError('Aplicativo padrão fora do escopo')
    for entry in (version for entry in data['defaults'] for version in versions(entry)):
        if (set(entry) != {'name', 'source', 'title', 'icon', 'description'}
                or any(not isinstance(value, str) or not value or len(value) > 500 for value in entry.values())
                or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9@_.+\-]*', entry['name'])
                or entry['source'] not in ('repo', 'aur', 'flatpak', 'plasmoid')
                or (entry['source'] == 'plasmoid' and entry['name'] != 'com.github.prayag2.modernclock')
                or not re.fullmatch(r'[a-zA-Z0-9_.\-]+', entry['icon'])
                or (entry['source'] != 'flatpak' and apps.native().frozen(entry['name']))
                or identity(entry) in seen):
            raise ValueError('Aplicativo padrão fora do escopo')
        # A retired managed app cannot be offered as a restoration option, unless it only leaves once.
        if any(e['name'] == entry['name'] and apps.family(e) == identity(entry).split(':')[0]
               and e['state'] == 'absent' and not e.get('once') for e in apps.catalog()):
            raise ValueError('Aplicativo retirado da distribuição não pode ser restaurado')
        seen.add(identity(entry))
    return data['defaults']


def query(argv):
    result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                            timeout=18, env=dict(os.environ, LC_ALL='C', CALLAS_KERNEL_UPDATE_CONTEXT='apps'))
    if result.returncode: raise RuntimeError(result.stderr.strip() or 'Metadados indisponíveis')
    return result.stdout


def fields(text):
    result = {}
    for line in text.splitlines():
        key, sep, value = line.strip().partition(':')
        if sep: result[key.strip()] = value.strip()
    return result


def metadata(entry, installed, *, local_only=False):
    kind, name = identity(entry).split(':', 1)
    if kind == 'plasmoid':
        widget = widget_module()
        size = f'{widget.PAYLOAD.stat().st_size / 1024:.1f} KiB' if widget.PAYLOAD.is_file() else 'Não informado'
        return dict(entry, id=identity(entry), installed=widget.package_installed(), version='1.0.0',
                    size=size, download='Incluído no Callas OS', available='1.0.0',
                    notice='Arraste livremente no modo de edição ou escolha um canto em Configurar.')
    row = dict(entry, id=identity(entry), installed=name in installed[kind],
               version=installed[kind].get(name) or 'Não informada', size='Não informado',
               download='Não informado', available='Não informada', notice='')
    if local_only:
        return row
    if row['installed'] and entry['source'] != 'flatpak':
        try:
            local = fields(query(['/usr/bin/pacman', '-Qi', '--', name]))
            row['size'] = local.get('Installed Size', 'Não informado')
        except (OSError, subprocess.SubprocessError, RuntimeError): pass
    try:
        if entry['source'] == 'repo':
            info = fields(query(['/usr/bin/pacman', '-Si', '--', name]))
            row.update(available=info.get('Version', 'Não informada'),
                       download=info.get('Download Size', 'Não informado'),
                       size=row['size'] if row['installed'] else info.get('Installed Size', 'Não informado'))
            if not row['installed']: row['version'] = row['available']

        elif entry['source'] == 'aur':
            request = urllib.request.Request('https://aur.archlinux.org/rpc/v5/info?' +
                urllib.parse.urlencode({'arg[]': name}), headers={'User-Agent': 'CallasOS-Central'})
            with urllib.request.urlopen(request, timeout=15) as response:
                raw = response.read(1024 * 1024 + 1)
                if not response.url.startswith('https://') or len(raw) > 1024 * 1024:
                    raise ValueError('Resposta AUR inválida')
            data = json.loads(raw)
            info = next(item for item in data.get('results', []) if item.get('Name') == name)
            row['available'] = info['Version']
            if not row['installed']: row['version'] = row['available']
            row['notice'] = 'O AUR não informa o tamanho do download antecipadamente.'
        else:
            if row['installed']:
                info = fields(query(['/usr/bin/flatpak', 'info', '--system', name]))
            else:
                info = fields(query(['/usr/bin/flatpak', 'remote-info', '--system', 'flathub', name]))
            row.update(size=info.get('Installed Size', 'Não informado'),
                       download=info.get('Download', info.get('Download Size', 'Não informado')),
                       available=info.get('Version', 'Não informada'))
            if not row['installed']: row['version'] = row['available']
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError, KeyError, StopIteration) as error:
        row['notice'] = 'Alguns metadados estão indisponíveis. ' + str(error)[:200]
    return row


def removals():
    """What callas-uninstall accepts for each installed program, by catalog identity."""
    path = Path(__file__).with_name('callas-uninstall.py')
    if not path.exists(): path = path.with_suffix('')
    try:
        loader = SourceFileLoader('defaults_uninstall', str(path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec); loader.exec_module(module)
        found = {'native:' + app['id']: app for app in module.native_apps()}
        found.update({'flatpak:' + app['id'].split('/')[1]: app for app in module.flatpak_apps('system')})
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return {}  # The list still opens; the complete uninstaller remains available.
    return {key: {name: app[name] for name in ('kind', 'id', 'blocked', 'reason')} for key, app in found.items()}


def offer(entry, installed, *, local_only=False):
    """One row for each program: the installed version, or the recommended one with the choices."""
    options = versions(entry)
    current = next((option for option in options
                    if option['name'] in installed.get(identity(option).split(':')[0], ())), None)
    row = metadata(current or options[0], installed, local_only=local_only)
    if current is None and len(options) > 1:
        row['options'] = [dict(id=identity(option), source=option['source'], name=option['name']) for option in options]
    return row


def list_defaults(*, local_only=False):
    entries = defaults(); installed = apps_module().inventory()
    if local_only:
        known = removals()
        rows = [offer(entry, installed, local_only=True) for entry in entries]
        return [dict(row, removal=known[row['id']]) if row['installed'] and row['id'] in known else row for row in rows]
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(lambda entry: offer(entry, installed), entries))


def restore(user, ids):
    offers = [versions(entry) for entry in defaults()]
    choices = {identity(option): option for options in offers for option in options}
    if not ids or len(ids) != len(set(ids)) or any(key not in choices for key in ids):
        raise ValueError('Seleção inválida. Nenhum aplicativo foi instalado.')
    apps = None
    for key in ids:
        entry = choices[key]; kind, name = key.split(':', 1)
        if kind == 'plasmoid':
            if os.geteuid() == 0:
                account = pwd.getpwnam(user)
                subprocess.run(['/usr/bin/runuser', '-u', user, '--', '/usr/bin/env',
                    'HOME='+account.pw_dir, 'XDG_RUNTIME_DIR=/run/user/'+str(account.pw_uid),
                    'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/'+str(account.pw_uid)+'/bus',
                    '/usr/local/libexec/callas-widget', '--install'], check=True)
            else:
                with widget_module().user_lock(): widget_module().install()
            print(entry['title'] + ': instalado na área de trabalho.', flush=True)
            continue
        if apps is None: apps = apps_module()
        if name not in apps.inventory()[kind]:
            print('==> Instalando ' + entry['title'], flush=True)
            apps.install(entry, user)
        if name not in apps.inventory()[kind]: raise RuntimeError('Instalação não confirmada: ' + entry['title'])
        apps.forget_removal(kind, name)
        for other in next(options for options in offers if entry in options):
            other_kind = identity(other).split(':')[0]
            if other is entry or other['name'] in apps.inventory()[other_kind]: continue
            # Callas OS Update must not bring back the version the person did not pick.
            brought = any(e['name'] == other['name'] and apps.family(e) == other_kind and e['state'] == 'present'
                          for e in apps.catalog())
            (apps.remember_removal if brought else apps.forget_removal)(other_kind, other['name'])
        print(entry['title'] + ': instalado; escolha de desinstalação desfeita.', flush=True)
    print('Aplicativos selecionados restaurados. Os demais foram preservados.', flush=True)


def update_one(user, key):
    entry = next((option for entry in defaults() for option in versions(entry) if identity(option) == key), None)
    kind, _, name = key.partition(':')
    # A Flatpak is isolated from the system: any installed one can be updated alone, in the catalog or not.
    alone = entry is None and kind == 'flatpak' and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', name)
    if not alone and (entry is None or entry['source'] == 'plasmoid'):
        raise ValueError('Aplicativo fora do catálogo de atualizações.')
    apps = apps_module()
    installed = apps.inventory()
    if name not in installed[kind]:
        raise ValueError('Instale o aplicativo antes de atualizá-lo.')
    if kind == 'flatpak':
        apps.command(['/usr/bin/flatpak', 'update', '--system', '--noninteractive',
                      '--assumeyes', '--', 'app/' + name])
        print(f'{entry["title"] if entry else name}: atualização verificada.', flush=True)
        return
    candidate = metadata(entry, installed)['available']
    current = installed[kind][name]
    if candidate == 'Não informada':
        raise RuntimeError('Não foi possível consultar uma versão disponível.')
    if int(query(['/usr/bin/vercmp', candidate, current])) <= 0:
        print(f'{entry["title"]}: nenhuma versão mais recente disponível na fonte consultada.', flush=True)
        return
    if entry['source'] == 'aur':
        # A plain AUR install stops when the package is already present.
        apps.command(['/usr/local/libexec/callas-aur-install', user, '--upgrade', name])
    else:
        apps.install(entry, user)
    result = apps.inventory()[kind].get(name)
    if not result or int(query(['/usr/bin/vercmp', result, current])) <= 0:
        raise RuntimeError('Não foi possível confirmar a atualização do aplicativo.')
    print(f'{entry["title"]}: atualizado para {result}.', flush=True)


def main():
    os.environ.pop('CALLAS_KERNEL_UPDATE_CONTEXT', None)
    if sys.argv[1:] in (['--list'], ['--list-local']):
        if os.geteuid() == 0: raise ValueError('Consulte os aplicativos como usuário normal.')
        print(json.dumps(list_defaults(local_only=sys.argv[1] == '--list-local'), ensure_ascii=False)); return
    if len(sys.argv) > 3 and sys.argv[1] in ('--restore', '--update'):
        action, user, *ids = sys.argv[1:]
        if action == '--update' and len(ids) != 1:
            raise ValueError('Selecione um aplicativo para atualizar.')
        if os.geteuid() != 0:
            if action != '--restore' or user != pwd.getpwuid(os.getuid()).pw_name or any(not key.startswith('plasmoid:') for key in sys.argv[3:]):
                raise ValueError('A instalação de pacotes requer autorização administrativa.')
            restore(user, sys.argv[3:]); return
        # Do not let a caller select an unrelated account as the AUR build user.
        if pwd.getpwnam(user).pw_uid == 0 or os.environ.get('SUDO_USER') != user:
            raise ValueError('Usuário de instalação inválido.')
        with Path('/run/put-update.lock').open('a') as lock:
            try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError: raise RuntimeError('Outra operação da Central está em andamento. Aguarde e tente novamente.')
            with apps_module().application_lock():
                if action == '--update':
                    update_one(user, ids[0])
                else:
                    restore(user, ids)
        return
    raise ValueError('Use --list, --list-local, --restore USUARIO ID... ou --update USUARIO ID')


if __name__ == '__main__':
    try: main()
    except Exception as error:
        print(str(error), file=sys.stderr); sys.exit(1)
