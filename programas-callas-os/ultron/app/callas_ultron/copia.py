"""A cópia de segurança de quem o Ultron é: Memoria e Vozes, todo dia, em outro disco. E o caminho de volta.

As chaves das IAs nunca vão junto. Uma cópia só entra no disco escolhido, achado pelo número dele (UUID) e montado na hora:
sem ele, nada é gravado em outro lugar.
"""

import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import CONFIG, FOLDER, VOICES, _SETTINGS

log = logging.getLogger('ultron.callas')
STATE = CONFIG / 'copia.json'  # {'id': qual Ultron é este, 'disco': UUID, 'nome': como o disco se chama, 'quando': última cópia}
WANTED = _SETTINGS / 'voltar'  # a cópia que a próxima abertura traz de volta
PLACE = 'Copia do Ultron'
BEFORE = 'Antes-de-trazer-de-volta'
KEEP = 10  # versões diferentes; as mais antigas saem
PARTS = {'Memoria': CONFIG, 'Vozes': VOICES}
SKIP = re.compile(r'cloud-keys.*|copias|.*\.(log|db-wal|db-shm|db-journal)|\..*')  # copias: arquivos do sistema de antes de correções
SYSTEM = re.compile(r'(?!/var/(mnt|media)/)/(boot|efi|usr|var|home|opt|root|srv|nix|gnu|snap|sysroot|etc)?(/.*)?')
LOCK = threading.RLock()
READ_ME = '''Aqui está quem o Ultron é: o que ele lembra, o jeito dele e as vozes. Cada pasta é uma cópia de um dia.

Se o sistema for reinstalado: instale o Ultron pela Central e escolha "Trazer o Ultron de volta".
As chaves das IAs não ficam aqui, por segurança. Não apague nem mude o nome destas pastas.
'''


def load():
    try:
        data = json.loads(STATE.read_text(encoding='utf-8'))
        if isinstance(data, dict) and re.fullmatch(r'[0-9a-f]{8}', str(data.get('id'))):
            return data
    except (OSError, ValueError):
        pass
    return {}


def store(**changes):
    with LOCK:
        data = {'id': uuid.uuid4().hex[:8], **load(), **changes}
        fresh = STATE.with_suffix('.novo')
        fresh.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        fresh.replace(STATE)
        return data


# --- discos ---------------------------------------------------------------------


def size_text(size):
    giga = size / 1e9
    return f'{giga / 1000:.1f}'.removesuffix('.0').replace('.', ',') + ' TB' if giga >= 950 else f'{giga:.0f} GB'


def disks():
    """Os discos de dados ligados agora, sem o do sistema nem o da pasta do Ultron."""
    def ask(*command):
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15, check=True).stdout
    try:
        tree = json.loads(ask('lsblk', '-J', '-b', '-o', 'PATH,UUID,LABEL,MODEL,SIZE,MOUNTPOINTS,FSTYPE,RM,RO,TRAN'))['blockdevices']
        home = {os.path.realpath(ask('findmnt', '-no', 'SOURCE', '-T', path).splitlines()[0].partition('[')[0].strip())
                for path in ('/', str(FOLDER))}
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as error:
        log.warning('Discos: %s', error)
        return []

    def every(node):
        yield node
        for child in node.get('children') or []:
            yield from every(child)
    system = {name for name in home if name.startswith('/dev/')}
    if not system:
        return []  # sem saber qual é o disco do sistema, não dá para garantir que a cópia fica fora dele
    found = {}
    for disk in tree:
        nodes = list(every(disk))
        if any(os.path.realpath(node['path']) in system for node in nodes):
            continue
        for node in nodes:
            mounts = [mount for mount in node.get('mountpoints') or [] if mount and mount.startswith('/') and not SYSTEM.fullmatch(mount)]
            if not node.get('uuid') or not mounts or node.get('ro'):
                continue
            label = ' '.join((node.get('label') or '').split())
            size = size_text(int(node['size']))
            title = label if label and size.replace(' ', '') in label.replace(' ', '').upper() else f'{label or "Disco"} de {size}'
            found.setdefault(node['uuid'], {'uuid': node['uuid'], 'mount': Path(mounts[0]), 'name': title, 'size': int(node['size']),
                                            'model': disk.get('model') or '',
                                            'loose': bool(disk.get('rm') or node.get('rm')) or disk.get('tran') == 'usb'})
    return list(found.values())


def find_disk(text):
    """O disco de que a pessoa fala: "o HD de 500", "o de 1 tera" ou o nome dele."""
    options = disks()
    number = re.search(r'(\d+(?:[.,]\d+)?)\s*(t)?', text, re.I)
    if number:
        size = float(number[1].replace(',', '.')) * (1e12 if number[2] else 1e9)
        close = [disk for disk in options if abs(disk['size'] - size) < size * .08]
        if close:
            return close
    words = [word for word in re.findall(r'\w+', text.casefold()) if word not in (
        'hd', 'ssd', 'disco', 'de', 'do', 'da', 'no', 'na', 'o', 'a', 'gb', 'tb', 'meu', 'minha', 'outro', 'giga', 'gigas', 'pen', 'drive', 'pendrive')]
    named = [disk for disk in options if words and all(word in f"{disk['name']} {disk['model']}".casefold() for word in words)]
    loose = re.search(r'pen ?drive', text, re.I)
    return named or [disk for disk in options if not words and not number and (disk['loose'] or not loose)]


def choose(disk):
    store(disco=disk['uuid'], nome=disk['name'], falha=0)


# --- guardar --------------------------------------------------------------------


def digest(path):
    with open(path, 'rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def content(folder):
    """Os arquivos de uma pasta, sem atalhos: a chave é um atalho e fica de fora."""
    for root, folders, names in os.walk(folder):
        folders[:] = [name for name in folders if not SKIP.fullmatch(name) and not (Path(root) / name).is_symlink()]
        for name in names:
            path = Path(root) / name
            if not SKIP.fullmatch(name) and path.is_file() and not path.is_symlink():
                yield path


def copy_file(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.suffix == '.db':  # a memória pode estar em uso: o SQLite entrega uma cópia inteira
        with contextlib.closing(sqlite3.connect(f'file:{source}?mode=ro', uri=True, timeout=20)) as old, \
                contextlib.closing(sqlite3.connect(target)) as new:
            old.backup(new)
    else:
        shutil.copyfile(source, target)
    with open(target, 'rb+') as file:
        os.fsync(file.fileno())


def sync(folder):
    number = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(number)
    except OSError:
        pass  # alguns formatos de pen drive não têm isso
    finally:
        os.close(number)


def read_copy(path):
    try:
        data = json.loads((path / 'copia.json').read_text(encoding='utf-8'))
        files = {str(name): str(value) for name, value in data['arquivos'].items()}
        return {'path': path, 'id': str(data['id']), 'when': float(data['quando']), 'files': files}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def copies(options=None):
    """Todas as cópias inteiras nos discos ligados, da mais nova para a mais antiga."""
    found = []
    for disk in disks() if options is None else options:
        with contextlib.suppress(OSError):
            for path in (disk['mount'] / PLACE).iterdir():
                if not path.name.startswith('.') and not path.is_symlink() and (item := read_copy(path)):
                    found.append({**item, 'disk': disk['name']})
    return sorted(found, key=lambda item: -item['when'])


def save():
    """Uma cópia nova no disco escolhido. RuntimeError com o motivo quando não dá."""
    with LOCK:
        state = store()
        wanted = state.get('disco')
        if not wanted:
            raise RuntimeError('Escolha primeiro em qual disco eu guardo a cópia.')
        disk = next((item for item in disks() if item['uuid'] == wanted), None)
        if not disk:
            raise RuntimeError(f"O disco {state.get('nome', '')} não está ligado ao computador.")
        mount, base = disk['mount'], disk['mount'] / PLACE
        try:
            device = os.stat(mount).st_dev
            if device == os.stat(FOLDER).st_dev or not os.path.ismount(mount):
                raise RuntimeError(f"O disco {disk['name']} não está ligado ao computador.")
            base.mkdir(mode=0o700, exist_ok=True)
            if base.is_symlink() or os.stat(base).st_dev != device:
                raise RuntimeError(f'A pasta {PLACE} leva para outro lugar. Tire esse atalho do disco.')
            return _save(state, disk, base)
        except PermissionError:
            raise RuntimeError(f"Não tenho permissão para gravar no disco {disk['name']}.") from None
        except (OSError, sqlite3.Error) as error:
            log.warning('Cópia de segurança: %s', error)
            raise RuntimeError(f"Não consegui gravar no disco {disk['name']}.") from error


def _save(state, disk, base):
    sources = [(name, folder, path) for name, folder in PARTS.items() for path in content(folder) if path != STATE]
    if shutil.disk_usage(base).free < sum(path.stat().st_size for _, _, path in sources) + 50 * 2**20:
        raise RuntimeError(f"O disco {disk['name']} está sem espaço.")
    now, stage = time.time(), base / ('.fazendo-' + state['id'])
    shutil.rmtree(stage, ignore_errors=True)
    try:
        files = {}
        for name, folder, path in sources:
            place = Path(name) / path.relative_to(folder)
            copy_file(path, stage / place)
            files[place.as_posix()] = digest(stage / place)
        if not files:
            raise RuntimeError('Ainda não há nada para guardar.')
        own = [item for item in copies([disk]) if item['id'] == state['id']]
        if not own or own[0]['files'] != files:
            (stage / 'copia.json').write_text(json.dumps({'id': state['id'], 'quando': now, 'arquivos': files}, ensure_ascii=False, indent=1),
                                              encoding='utf-8')
            for folder in {path.parent for path in stage.rglob('*')}:
                sync(folder)
            stage.rename(base / f"{datetime.fromtimestamp(now):%Y-%m-%d %Hh%Mm%S} {state['id']}")
            (base / 'LEIA-ME.txt').write_text(READ_ME, encoding='utf-8')
            sync(base)
            for old in own[KEEP - 1:]:  # só as deste Ultron: as de um anterior nunca saem
                shutil.rmtree(old['path'], ignore_errors=True)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    store(quando=now, nome=disk['name'], falha=0)
    return f"Guardei uma cópia de mim no disco {disk['name']}."


def when_text(moment):
    then, now = datetime.fromtimestamp(moment), datetime.now()
    days = (now.date() - then.date()).days
    return (f'hoje, {then:%H:%M}' if days == 0 else f'ontem, {then:%H:%M}' if days == 1 else f'{then:%d/%m/%Y}')


def situation():
    state = load()
    if not state.get('disco'):
        return 'Desligada' if 'disco' in state else 'Escolha onde guardar'
    return f"Última cópia: {when_text(state['quando'])}" if state.get('quando') else 'Ainda sem cópia'


def daily(tell):
    """Uma vez por dia. O disco sem escolha feita só é adotado quando não há dúvida de qual é."""
    state = store()
    if 'disco' not in state:
        options = disks()
        others = [item for item in copies(options) if item['id'] != state['id']]
        if others and not state.get('achou'):
            store(achou=True)
            tell(f"Achei uma cópia de um Ultron de {when_text(others[0]['when'])} no disco {others[0]['disk']}. Para eu voltar a ser ele, abra os três "
                 'pontinhos, Cópia de segurança, Trazer o Ultron de volta.')
        fixed = [disk for disk in options if not disk['loose']]
        if len(fixed) != 1:
            if fixed and not state.get('perguntou'):
                store(perguntou=True)
                tell('Posso guardar uma cópia de mim em outro disco, para o caso de o sistema quebrar. Escolha qual nos três pontinhos, '
                     'Cópia de segurança.')
            return
        choose(fixed[0])
        text = save()
        tell(text + ' Vou fazer isso todo dia. Dá para mudar nos três pontinhos, Cópia de segurança.')
        return
    if not state['disco'] or state.get('quando') and when_text(state['quando']).startswith('hoje'):
        return
    try:
        save()
    except RuntimeError as error:
        log.info('Cópia de segurança: %s', error)
        if time.time() - state.get('falha', 0) > 3 * 86400:  # avisa logo, e depois só de vez em quando
            store(falha=time.time())
            tell(f'Não consegui guardar a minha cópia de hoje. {error} Continuo tentando.')


def watch(tell, stop):
    wait = 60
    while not stop.wait(wait):
        wait = 600
        try:
            daily(tell)
        except RuntimeError as error:
            tell(f'Não consegui guardar a minha cópia. {error}')
        except Exception:  # noqa: BLE001 -- a cópia nunca derruba o Ultron
            log.warning('Cópia de segurança falhou', exc_info=True)


# --- trazer de volta --------------------------------------------------------------


def want_back(path):
    """A troca acontece na próxima abertura, antes de alguém usar a memória."""
    WANTED.parent.mkdir(parents=True, exist_ok=True)
    WANTED.write_text(str(path), encoding='utf-8')


def bring_back():
    """Chamado ao abrir. Devolve o que contar à pessoa, ou '' quando ninguém pediu nada."""
    try:
        path = Path(WANTED.read_text(encoding='utf-8').strip())
    except OSError:
        return ''
    stage = FOLDER / '.voltando'
    try:
        copy = read_copy(path)
        if not copy:
            raise RuntimeError('O disco da cópia não está ligado ao computador, ou a cópia saiu de lá.')
        shutil.rmtree(stage, ignore_errors=True)
        inside = {item.relative_to(path).as_posix(): item for name in PARTS for item in content(path / name)}
        if inside.keys() != copy['files'].keys():
            raise RuntimeError('Essa cópia está incompleta. Escolha uma mais antiga.')
        for name, source in inside.items():
            (stage / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, stage / name)
            if digest(stage / name) != copy['files'][name]:
                raise RuntimeError('Essa cópia está estragada. Escolha uma mais antiga.')
        old = load()
        (stage / 'Memoria').mkdir(exist_ok=True)
        (stage / 'Memoria' / STATE.name).write_text(json.dumps({
            'id': copy['id'], **{key: old[key] for key in ('disco', 'nome') if key in old}}, ensure_ascii=False), encoding='utf-8')
        aside = FOLDER / BEFORE / f'{datetime.now():%Y-%m-%d %Hh%Mm%S}'
        for name, folder in PARTS.items():
            if folder.is_dir() and any(content(folder)):
                aside.mkdir(parents=True, exist_ok=True)
                folder.rename(aside / name)
            elif folder.is_dir():
                shutil.rmtree(folder)
            if (stage / name).is_dir():
                (stage / name).rename(folder)
        text = f"Voltei. Sou o Ultron de {when_text(copy['when'])}, com a memória e as vozes daquela cópia."
    except RuntimeError as error:
        text = f'Não consegui voltar. {error} Nada mudou.'
    except OSError as error:
        log.warning('Trazer de volta: %s', error)
        text = 'Não consegui ler a cópia inteira. O que havia aqui continua guardado na pasta do Ultron.'
    finally:
        WANTED.unlink(missing_ok=True)
        shutil.rmtree(stage, ignore_errors=True)
    return text
