#!/usr/bin/python3
"""Verified release snapshots and an atomic activation pointer for Callas OS."""
import argparse
from contextlib import ExitStack, closing, contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
import urllib.error
from urllib.parse import quote, urlsplit
import urllib.request
import zipfile


REPO = 'Callas157/arch-install'
API = f'https://api.github.com/repos/{REPO}'
BUNDLE = 'callas-os.zip'
MANIFEST = 'callas-manifest.json'
SIGNATURE = 'callas-manifest.sig'
ASSETS = {MANIFEST: 1024 * 1024, SIGNATURE: 64, BUNDLE: 128 * 1024 * 1024}
CHANNELS = ('oficial', 'teste')
RUNTIME_PROTOCOL = 1
STORE_PATH = Path('/var/lib/callas-os/distribution')
KEY_PATH = Path('/etc/callas-os/distribution.pub')
CHANNEL_KEYS = {'oficial': KEY_PATH, 'teste': KEY_PATH.with_name('distribution-teste.pub')}
TAG = re.compile(r'v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-test\.([1-9][0-9]*))?')
SHA256 = re.compile(r'[0-9a-f]{64}')
SHA1 = re.compile(r'[0-9a-f]{40}')
ALLOWED_HOSTS = {'api.github.com', 'github.com', 'release-assets.githubusercontent.com',
                 'objects.githubusercontent.com'}
UPDATER = 'programas-callas-os/atualizador'
RUNTIME = {
    f'{UPDATER}/callas-update-gui.py': 'usr/local/lib/callas-update/callas-update-gui.py',
    f'{UPDATER}/callas-appearance.py': 'usr/local/libexec/callas-appearance',
    f'{UPDATER}/callas-release.py': 'usr/local/libexec/callas-release',
    f'{UPDATER}/callas-version.py': 'usr/local/libexec/callas-version',
}


def version(tag, channel):
    match = TAG.fullmatch(tag) if isinstance(tag, str) and len(tag) <= 70 else None
    if match is None or channel not in CHANNELS or bool(match[4]) != (channel == 'teste'):
        raise ValueError('Versão incompatível com o canal.')
    return tuple(int(part or 0) for part in match.groups())


def select_releases(releases, channel):
    eligible = []
    for release in releases:
        if release.get('draft') is not False or release.get('prerelease') is not (channel == 'teste'):
            continue
        try:
            version(release.get('tag_name'), channel)
        except ValueError:
            continue
        if set(ASSETS) <= {asset.get('name') for asset in release.get('assets', [])}:
            eligible.append(release)
    return sorted(eligible, key=lambda entry: version(entry['tag_name'], channel), reverse=True)


def check_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in ALLOWED_HOSTS or parsed.username or parsed.port not in (None, 443):
        raise ValueError('Origem de download não permitida.')


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, output, limit):
    check_url(url)
    request = urllib.request.Request(url, headers={'User-Agent': 'Callas-OS-Distribution'})
    with urllib.request.build_opener(Redirects()).open(request, timeout=20) as response:
        copy_limit(response, output, limit)


def copy_limit(source, output, limit):
    while chunk := source.read(min(1024 * 1024, limit + 1)):
        limit -= len(chunk)
        if limit < 0:
            raise ValueError('Arquivo excede o tamanho permitido.')
        output.write(chunk)


def releases(channel):
    from io import BytesIO
    found = []
    for page in range(1, 21):
        output = BytesIO()
        fetch(f'{API}/releases?per_page=100&page={page}', output, 16 * 1024 * 1024)
        entries = json.loads(output.getvalue())
        if not isinstance(entries, list):
            raise ValueError('Resposta inesperada da API do GitHub.')
        found.extend(entries)
        if len(entries) < 100:
            return select_releases(found, channel)
    raise ValueError('O histórico excedeu o limite de páginas consultáveis.')


def download(tag, directory, names=ASSETS):
    for name in names:
        url = f'https://github.com/{REPO}/releases/download/{quote(tag, safe="")}/{name}'
        with (directory / name).open('wb') as output:
            fetch(url, output, ASSETS[name])


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def verify_file(path, description):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != description['size'] or digest(path) != description['sha256']:
        raise ValueError(f'Integridade inválida: {path.name}')


def file_description(item, limit):
    if (not isinstance(item, dict) or set(item) != {'size', 'sha256'}
            or type(item['size']) is not int or not 0 <= item['size'] <= limit
            or not isinstance(item['sha256'], str) or not SHA256.fullmatch(item['sha256'])):
        raise ValueError('Tamanho ou hash inválido no manifesto.')


def safe_path(name):
    path = PurePosixPath(name)
    if (name != path.as_posix() or path.is_absolute() or '..' in path.parts
            or name == '.' or '\\' in name or any(ord(char) < 32 for char in name)
            or len(name) > 320 or len(path.parts) > 16):
        raise ValueError('Caminho inválido no bundle.')
    return path


def verify_manifest(source, public_key):
    if not public_key.is_file():
        raise ValueError('Chave pública do Callas OS indisponível.')
    manifest = source / MANIFEST
    signature = source / SIGNATURE
    if (not 0 < manifest.stat().st_size <= ASSETS[MANIFEST]
            or signature.stat().st_size != ASSETS[SIGNATURE]):
        raise ValueError('Tamanho inválido dos metadados de release.')
    check = subprocess.run([
        '/usr/bin/openssl', 'pkeyutl', '-verify', '-pubin', '-inkey', public_key,
        '-rawin', '-in', manifest, '-sigfile', signature,
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if check.returncode:
        raise ValueError('Assinatura de release inválida.')
    data = json.loads(manifest.read_bytes())
    if (not isinstance(data, dict) or data.get('schema') != 1
            or not isinstance(data.get('commit'), str) or not SHA1.fullmatch(data['commit'])
            or not isinstance(data.get('notes'), str) or len(data['notes']) > 32_000
            or not isinstance(data.get('files'), dict) or not 1 <= len(data['files']) <= 4096
            or 'instalar-arch.sh' not in data['files']):
        raise ValueError('Manifesto inválido ou incompatível.')
    version(data.get('tag'), data.get('channel'))
    file_description(data.get('bundle'), ASSETS[BUNDLE])
    for name, description in data['files'].items():
        safe_path(name)
        file_description(description, ASSETS[BUNDLE])
    if sum(item['size'] for item in data['files'].values()) > 4 * ASSETS[BUNDLE]:
        raise ValueError('Bundle expandido excede o limite.')
    return data


def require_runtime(manifest):
    protocol = manifest.get('runtime_protocol')
    if type(protocol) is not int or protocol != RUNTIME_PROTOCOL:
        raise ValueError('A versão assinada não é compatível com a ativação de componentes deste cliente.')


def extract(source, target, manifest):
    bundle = source / BUNDLE
    verify_file(bundle, manifest['bundle'])
    files = manifest['files']
    with zipfile.ZipFile(bundle) as archive:
        entries = archive.infolist()
        if len(entries) != len(files) or {entry.filename for entry in entries} != set(files):
            raise ValueError('A lista de arquivos do bundle diverge do manifesto.')
        for entry in entries:
            name = entry.filename
            kind = stat.S_IFMT(entry.external_attr >> 16)
            if kind not in (0, stat.S_IFREG) or entry.is_dir() or entry.file_size != files[name]['size']:
                raise ValueError('Tipo ou tamanho inesperado no bundle.')
            path = target / safe_path(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as item, path.open('xb') as output:
                copy_limit(item, output, files[name]['size'])
                output.flush()
                os.fsync(output.fileno())
            verify_file(path, files[name])
            path.chmod(0o755 if (entry.external_attr >> 16) & 0o111 else 0o644)


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_json(path, data, mode=0o600):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.callas-')
    try:
        with os.fdopen(fd, 'w') as output:
            json.dump(data, output, ensure_ascii=False, sort_keys=True)
            output.write('\n')
            output.flush()
            os.fchmod(output.fileno(), mode)
            os.fsync(output.fileno())
        os.replace(temporary, path)
        fsync_dir(path.parent)
    finally:
        Path(temporary).unlink(missing_ok=True)


def write_file(source, path, mode):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.callas-')
    try:
        with os.fdopen(fd, 'wb') as output, source.open('rb') as original:
            shutil.copyfileobj(original, output)
            output.flush()
            os.fchmod(output.fileno(), mode)
            os.fsync(output.fileno())
        os.replace(temporary, path)
        fsync_dir(path.parent)
    finally:
        Path(temporary).unlink(missing_ok=True)


def project_runtime(payload, destination):
    """Prepare the files this protocol can activate reversibly."""
    for name, relative in RUNTIME.items():
        source = payload / name
        compile(source.read_bytes(), name, 'exec')
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        write_file(source, path, 0o755)
    # Generate the exact same resources as the installer, under staging only.
    with tempfile.TemporaryDirectory(prefix='callas-glass-', dir=destination.parent) as scratch:
        stage = Path(scratch)
        for pattern in ('assets/callas-glass/*.jpg',
                        'assets/wallpapers/callas-wallpaper-14-mountains-moon.jpg',
                        'assets/login/background.png',
                        'programas-callas-os/temas/sddm/*'):
            for path in payload.glob(pattern):
                if path.is_file():
                    shutil.copyfile(path, stage / path.name)
        subprocess.run([
            '/usr/bin/python3', '-IBc',
            'import runpy, sys; from pathlib import Path; '
            'runpy.run_path(sys.argv[1])["provision"](Path(sys.argv[2]), root=Path(sys.argv[3]))',
            payload / f'{UPDATER}/callas-appearance.py', stage, destination,
        ], check=True)


def metadata(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o7022:
        raise ValueError(f'Arquivo de sistema sem proteção local: {path}')
    return {'sha256': digest(path), 'mode': stat.S_IMODE(info.st_mode)}


class Store:
    def __init__(self, root, public_key, *, target=None, install_key=False):
        self.root = root
        self.key = public_key
        self.target = target
        self.install_key = install_key
        self.index = root / 'state.json'
        self.journal = root / 'pending.json'
        self.snapshots = root / 'snapshots'
        self.backup = root / 'recovery'

    def state(self):
        try:
            return json.loads(self.index.read_text())
        except FileNotFoundError:
            return {'installed': None, 'history': {}, 'paused': None}

    def write_state(self, state):
        write_json(self.index, state, mode=0o644)

    def pending(self):
        return self.journal.exists()

    @contextmanager
    def lock(self):
        self.root.mkdir(mode=0o755, parents=True, exist_ok=True)
        self.snapshots.mkdir(mode=0o755, exist_ok=True)
        for directory in (self.root, self.snapshots):
            if directory.is_symlink() or directory.stat().st_uid != os.geteuid() or directory.stat().st_mode & 0o022:
                raise ValueError('Diretório de distribuição sem proteção local.')
        with ExitStack() as stack:
            locks = [stack.enter_context((self.root / 'lock').open('a'))]
            if self.target == Path('/'):
                locks.append(stack.enter_context(Path('/run/put-update.lock').open('a')))
            try:
                for lock in locks:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ValueError('Outra operação Callas OS está em andamento.') from error
            yield

    def current(self):
        installed = self.state()['installed']
        if installed:
            return self.snapshot_path(installed['tag'], installed['commit'], installed['sha256']) / 'payload'
        return None

    def finish_pending(self):
        self.journal.unlink()
        fsync_dir(self.root)
        if self.backup.exists():
            shutil.rmtree(self.backup)

    def recover(self):
        with self.lock():
            if not self.pending():
                return
            self.recover_pending()

    def recover_pending(self):
        journal = json.loads(self.journal.read_bytes())
        state = self.state()
        installed = state['installed']
        if installed is not None:
            self.check_snapshot(installed['tag'], installed['commit'], installed['sha256'])
        files = journal.get('files', {})
        if files and self.target is None:
            raise ValueError('A recuperação requer acesso ao sistema instalado.')
        committed = (installed, state.get('managed', {})) == (journal['to'], journal.get('managed', {}))
        for relative, change in files.items():
            live = self.live_path(relative)
            active = metadata(live)
            if committed:
                if active != change['after']:
                    raise ValueError(f'Arquivo modificado após a transação: {relative}')
                continue
            before = change['before']
            if active == before:
                continue
            if active != change['after']:
                raise ValueError(f'Arquivo modificado durante a transação: {relative}')
            original = self.backup / relative
            if before is not None and metadata(original) != before:
                raise ValueError(f'Cópia de recuperação inválida: {relative}')
            self.replace_live(live, original, before)
        self.finish_pending()

    def live_path(self, relative):
        path = safe_path(relative)
        parent = self.target
        for part in path.parts[:-1]:
            parent /= part
            try:
                info = parent.lstat()
            except FileNotFoundError:
                break
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
                raise ValueError(f'Diretório de sistema sem proteção local: {parent}')
        return self.target / path

    @staticmethod
    def replace_live(live, source, desired):
        if desired is None:
            live.unlink()
            fsync_dir(live.parent)
        else:
            live.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            write_file(source, live, desired['mode'])
            if metadata(live) != desired:
                raise ValueError(f'Verificação de arquivo ativo falhou: {live}')

    def key_for(self, channel):
        return self.key or CHANNEL_KEYS[channel]

    def snapshot_path(self, tag, commit, sha):
        version(tag, 'teste' if '-test.' in tag else 'oficial')
        if not SHA1.fullmatch(commit) or not SHA256.fullmatch(sha):
            raise ValueError('Snapshot local inválido.')
        return self.snapshots / f'{tag}-{commit}-{sha}'

    def check_snapshot(self, tag, commit, sha):
        directory = self.snapshot_path(tag, commit, sha)
        channel = 'teste' if '-test.' in tag else 'oficial'
        manifest = verify_manifest(directory, self.key_for(channel))
        if (manifest['tag'] != tag or manifest['channel'] != channel or manifest['commit'] != commit
                or manifest['bundle']['sha256'] != sha):
            raise ValueError('Snapshot local diferente do manifesto.')
        payload = directory / 'payload'
        observed = {str(path.relative_to(payload)) for path in payload.rglob('*')
                    if path.is_symlink() or not path.is_dir()}
        if observed != set(manifest['files']):
            raise ValueError('Snapshot local incompleto ou com arquivos inesperados.')
        for name, description in manifest['files'].items():
            verify_file(payload / name, description)
        return manifest

    def apply(self, source, channel, *, switch=False, expected_tag=None, replace_existing=False):
        with self.lock(), tempfile.TemporaryDirectory(prefix='.stage-', dir=self.snapshots) as scratch:
            if self.pending():
                raise ValueError('Existe uma operação pendente. Execute recover.')
            stage = Path(scratch) / 'candidate'
            stage.mkdir()
            for name in (MANIFEST, SIGNATURE):
                self.copy_asset(source, stage, name, ASSETS[name])
            manifest = verify_manifest(stage, self.key_for(channel))
            if self.target is not None:
                require_runtime(manifest)
            tag = manifest['tag']
            if manifest['channel'] != channel or (expected_tag is not None and tag != expected_tag):
                raise ValueError('A versão assinada diverge da versão solicitada.')
            state = self.state()
            installed = state['installed']
            if self.target is not None and not state.get('managed'):
                self.check_legacy_version(tag, channel)
            if tag == state['paused']:
                raise ValueError('Esta versão está pausada após restauração. Execute resume para reativá-la.')
            if installed and installed['channel'] != channel and not switch:
                raise ValueError('Confirme a troca de canal antes de prosseguir.')
            if installed and installed['channel'] == channel and version(tag, channel) < version(installed['tag'], channel):
                raise ValueError('Use rollback para instalar uma versão anterior do mesmo canal.')
            sha = manifest['bundle']['sha256']
            snapshot = self.snapshot_path(tag, manifest['commit'], sha)
            known = state['history'].get(tag)
            if known and (known['sha256'] != sha or known['commit'] != manifest['commit']):
                raise ValueError('Uma versão conhecida foi alterada na origem.')
            if snapshot.exists():
                cached = self.check_snapshot(tag, manifest['commit'], sha)
                if cached['commit'] != manifest['commit'] or cached['files'] != manifest['files']:
                    raise ValueError('O bundle local diverge do manifesto assinado.')
            else:
                required = manifest['bundle']['size'] + sum(item['size'] for item in manifest['files'].values())
                if shutil.disk_usage(self.snapshots).free < required + 1024 * 1024:
                    raise ValueError('Espaço insuficiente para preparar o bundle.')
                self.copy_asset(source, stage, BUNDLE, manifest['bundle']['size'])
                extract(stage, stage / 'payload', manifest)
                (stage / BUNDLE).unlink()
                for directory, _, _ in os.walk(stage, topdown=False):
                    fsync_dir(directory)
                stage.rename(snapshot)
                fsync_dir(self.snapshots)
            record = {'tag': tag, 'channel': channel, 'commit': manifest['commit'],
                      'sha256': sha, 'notes': manifest['notes']}
            if record != installed or (self.target is not None and not state.get('managed')):
                self.commit(state, record, paused=state['paused'] if installed and installed['channel'] == channel else None,
                            replace_existing=replace_existing and not state.get('managed'))
            elif self.target is not None:
                for relative, expected in state['managed'].items():
                    if metadata(self.live_path(relative)) != expected:
                        raise ValueError(f'Arquivo gerenciado modificado localmente: {relative}')
            return self.state()

    def check_legacy_version(self, tag, channel):
        try:
            release = json.loads((self.target / 'etc/callas-os/release.json').read_bytes())
        except FileNotFoundError:
            return
        if release.get('status') != 'complete':
            raise ValueError('Conclua ou recupere a atualização legada antes de aderir a um canal.')
        previous = version(f"v{release['version']}", 'oficial')
        if version(tag, channel)[:3] < previous[:3]:
            raise ValueError('A versão selecionada é anterior à instalação legada.')

    @staticmethod
    def copy_asset(source, stage, name, limit):
        with (source / name).open('rb') as original, (stage / name).open('xb') as output:
            copy_limit(original, output, limit)
            output.flush()
            os.fsync(output.fileno())

    def commit(self, state, record, *, paused, replace_existing=False):
        history = {**state['history'], record['tag']: record}
        next_state = {'installed': record, 'history': history, 'paused': paused,
                      'last_success': datetime.now(timezone.utc).isoformat()}
        journal = {'from': state['installed'], 'to': record}
        if self.target is None:
            write_json(self.journal, journal)
            self.write_state(next_state)
            self.finish_pending()
            return

        with tempfile.TemporaryDirectory(prefix='.runtime-', dir=self.root) as scratch:
            pending = Path(scratch)
            runtime = pending / 'files'
            payload = self.snapshot_path(record['tag'], record['commit'], record['sha256']) / 'payload'
            project_runtime(payload, runtime)
            managed = {str(path.relative_to(runtime)): metadata(path) for path in runtime.rglob('*')
                       if path.is_symlink() or not path.is_dir()}
            projection = managed.copy()
            key_destination = None
            if self.install_key:
                key_destination = str(CHANNEL_KEYS[record['channel']].relative_to('/'))
                relative = key_destination
                live = self.live_path(relative)
                existing = metadata(live)
                if existing is not None and existing['sha256'] != digest(self.key):
                    raise ValueError('A instalação já tem uma chave de distribuição diferente.')
                staged_key = runtime / relative
                staged_key.parent.mkdir(parents=True, exist_ok=True)
                write_file(self.key, staged_key, 0o644)
                projection[relative] = metadata(staged_key)
            changes = self.prepare_changes(pending / 'recovery', state.get('managed', {}), projection,
                                           replace_existing=replace_existing, key_destination=key_destination)
            next_state['managed'] = managed
            journal.update(files=changes, managed=managed)
            write_json(self.journal, journal)
            try:
                for relative, change in changes.items():
                    live = self.live_path(relative)
                    if metadata(live) != change['before']:
                        raise ValueError(f'Arquivo modificado durante a atualização: {relative}')
                    self.replace_live(live, runtime / relative, change['after'])
                self.write_state(next_state)
            except Exception:
                self.recover_pending()
                raise
            self.finish_pending()

    def prepare_changes(self, backup, previous, managed, *, replace_existing, key_destination):
        changes = {}
        backup.mkdir(mode=0o700)
        for relative in sorted(previous.keys() | managed.keys()):
            live = self.live_path(relative)
            before, after = metadata(live), managed.get(relative)
            if before == after:
                continue
            if relative in previous and before != previous[relative]:
                raise ValueError(f'Arquivo gerenciado modificado localmente: {relative}')
            if (before is not None and relative not in previous and not replace_existing
                    and relative != key_destination):
                raise ValueError(f'Arquivo existente fora do controle deste canal: {relative}')
            if before is not None:
                original = backup / relative
                original.parent.mkdir(parents=True, exist_ok=True)
                write_file(live, original, before['mode'])
                if metadata(original) != before:
                    raise ValueError(f'Arquivo modificado durante o backup: {relative}')
            changes[relative] = {'before': before, 'after': after}
        for directory, _, _ in os.walk(backup, topdown=False):
            fsync_dir(directory)
        if self.backup.exists():
            shutil.rmtree(self.backup)
        backup.rename(self.backup)
        fsync_dir(self.root)
        return changes

    def rollback(self, tag):
        with self.lock():
            if self.pending():
                raise ValueError('Existe uma operação pendente. Execute recover.')
            state = self.state()
            installed = state['installed']
            target = state['history'].get(tag)
            if (not installed or not target or target['channel'] != installed['channel']
                    or version(tag, installed['channel']) >= version(installed['tag'], installed['channel'])):
                raise ValueError('Escolha uma versão anterior em cache do canal instalado.')
            manifest = self.check_snapshot(target['tag'], target['commit'], target['sha256'])
            if self.target is not None:
                require_runtime(manifest)
            self.commit(state, target, paused=installed['tag'])

    def resume(self):
        with self.lock():
            if self.pending():
                raise ValueError('Existe uma operação pendente. Execute recover.')
            state = self.state()
            state['paused'] = None
            self.write_state(state)


def prepare_release(channel, tag, directory, public_key, *, commit=None, sha256=None):
    if not public_key.is_file():
        raise ValueError('Chave pública do Callas OS indisponível.')
    version(tag, channel)
    if tag not in {entry['tag_name'] for entry in releases(channel)}:
        raise ValueError('A versão não está publicada no canal selecionado.')
    manifest = fetch_manifest(channel, tag, directory, public_key)
    if ((commit is not None and manifest['commit'] != commit)
            or (sha256 is not None and manifest['bundle']['sha256'] != sha256)):
        raise ValueError('A release mudou após a confirmação. Verifique a versão novamente.')
    download(tag, directory, (BUNDLE,))
    return manifest


def fetch_manifest(channel, tag, directory, public_key):
    download(tag, directory, (MANIFEST, SIGNATURE))
    manifest = verify_manifest(directory, public_key)
    require_runtime(manifest)
    if manifest['tag'] != tag or manifest['channel'] != channel:
        raise ValueError('O manifesto assinado pertence a outra versão.')
    return manifest


def verified_releases(channel, public_key, *, newer_than=None, paused=None):
    if not public_key.is_file():
        raise ValueError('Chave pública do Callas OS indisponível.')
    with tempfile.TemporaryDirectory(prefix='callas-manifests-') as scratch:
        for release in releases(channel):
            tag = release['tag_name']
            if tag == paused or (newer_than is not None and version(tag, channel) <= newer_than):
                continue
            try:
                yield fetch_manifest(channel, tag, Path(scratch), public_key)
            except ValueError:
                continue
            except urllib.error.HTTPError as error:
                if error.code not in (404, 410):
                    raise


def register_installation(source, manifest, public_key, target):
    installed = json.loads((target / 'etc/callas-os/release.json').read_bytes())
    if installed.get('status') != 'complete' or installed.get('release') != manifest['commit']:
        raise ValueError('O instalador não confirmou o commit da versão selecionada.')
    store = Store(target / STORE_PATH.relative_to('/'), public_key, target=target, install_key=True)
    store.apply(source, manifest['channel'], expected_tag=manifest['tag'])


def bootstrap(source, manifest, *, check_only, public_key=None):
    require_runtime(manifest)
    tree = source / 'tree'
    extract(source, tree, manifest)
    print(f"Canal {manifest['channel']} · {manifest['tag']} · {manifest['commit']}", flush=True)
    print(manifest['notes'], flush=True)
    if check_only:
        return 0
    if os.geteuid() != 0 or not os.isatty(0):
        raise ValueError('Execute o instalador como root, em um terminal da ISO do Arch Linux.')
    if not Path('/etc/arch-release').is_file() or not Path('/sys/firmware/efi/efivars').is_dir():
        raise ValueError('A instalação exige a ISO do Arch iniciada em UEFI.')
    if manifest['channel'] == 'teste':
        print('O canal Teste pode conter bugs.', flush=True)
    if input('Digite INSTALAR para abrir o instalador e escolher o disco: ').strip() != 'INSTALAR':
        raise ValueError('Instalação cancelada.')
    env = {**os.environ, 'CALLAS_BUNDLE_TREE': str(tree), 'CALLAS_ASSET_REF': manifest['commit']}
    result = subprocess.run(['/usr/bin/bash', tree / 'instalar-arch.sh'], env=env)
    if result.returncode:
        return result.returncode
    target = Path('/mnt')
    if not target.is_mount():
        raise ValueError('O sistema instalado precisa estar montado em /mnt para registrar o canal.')
    register_installation(source, manifest, public_key, target)
    print(f"Canal registrado: {manifest['channel']} · {manifest['tag']}", flush=True)
    return 0


def update_current(store):
    state = store.state()
    if store.pending():
        raise ValueError('Existe uma operação pendente. Execute recover.')
    installed = state['installed']
    if not installed or not state.get('managed'):
        raise ValueError('Selecione um canal na Central antes de atualizar.')
    channel = installed['channel']
    key = store.key_for(channel)
    candidates = verified_releases(channel, key, newer_than=version(installed['tag'], channel),
                                   paused=state['paused'])
    with closing(candidates):
        candidate = next(candidates, None)
    if candidate is None:
        print(f"Sem atualização no canal {channel} para {installed['tag']}.")
        return
    tag = candidate['tag']
    with tempfile.TemporaryDirectory(prefix='callas-verified-') as scratch:
        directory = Path(scratch)
        prepare_release(channel, tag, directory, key, commit=candidate['commit'],
                        sha256=candidate['bundle']['sha256'])
        store.apply(directory, channel, expected_tag=tag)
    print(f'Atualização concluída: {tag} · {channel}.')


def main():
    parser = argparse.ArgumentParser(description='Distribuição versionada do Callas OS.')
    parser.add_argument('--store', type=Path, default=STORE_PATH)
    parser.add_argument('--key', type=Path, help='Chave pública confiável para homologar o canal escolhido')
    commands = parser.add_subparsers(dest='command', required=True)
    for command in ('status', 'current', 'recover', 'resume', 'update-current'):
        commands.add_parser(command)
    for command in ('list', 'update', 'switch'):
        child = commands.add_parser(command)
        child.add_argument('channel', choices=CHANNELS)
        if command != 'list':
            child.add_argument('tag', help='Tag exata confirmada')
            child.add_argument('--commit', help='Commit exibido ao confirmar')
            child.add_argument('--sha256', help='Hash do bundle exibido ao confirmar')
            child.add_argument('--replace-existing', action='store_true',
                               help='Autorizar substituição de arquivos do Callas OS na primeira adesão')
    install = commands.add_parser('bootstrap', help='Abrir o instalador do bundle assinado.')
    install.add_argument('tag', help='Tag publicada e confirmada')
    install.add_argument('--canal', default='oficial', choices=CHANNELS)
    install.add_argument('--check-only', action='store_true')
    local = commands.add_parser('apply-local')
    local.add_argument('channel', choices=CHANNELS)
    local.add_argument('directory', type=Path)
    local.add_argument('--switch', action='store_true')
    local.add_argument('--replace-existing', action='store_true')
    rollback = commands.add_parser('rollback')
    rollback.add_argument('tag')
    args = parser.parse_args()
    store = Store(args.store, args.key, target=Path('/'))
    try:
        if args.command == 'list':
            result = [{name: manifest[name] for name in ('tag', 'channel', 'commit', 'notes', 'bundle')}
                      for manifest in verified_releases(args.channel, store.key_for(args.channel))]
            print(json.dumps(result, ensure_ascii=False))
        elif args.command == 'status':
            print(json.dumps({**store.state(), 'pending': store.pending()}, ensure_ascii=False))
        elif args.command == 'current':
            path = store.current()
            if path is None:
                raise ValueError('Nenhuma versão verificada ativa.')
            print(path)
        elif args.command in ('update', 'switch', 'bootstrap'):
            channel = args.canal if args.command == 'bootstrap' else args.channel
            with tempfile.TemporaryDirectory(prefix='callas-verified-') as scratch:
                directory = Path(scratch)
                key = store.key_for(channel)
                if args.command == 'bootstrap':
                    trusted = directory / 'trusted.pub'
                    with key.open('rb') as original, trusted.open('xb') as pinned:
                        copy_limit(original, pinned, 16 * 1024)
                    key = trusted
                manifest = prepare_release(
                    channel, args.tag, directory, key,
                    commit=getattr(args, 'commit', None), sha256=getattr(args, 'sha256', None),
                )
                if args.command == 'bootstrap':
                    return bootstrap(directory, manifest, check_only=args.check_only, public_key=key)
                store.apply(directory, channel, switch=args.command == 'switch', expected_tag=args.tag,
                            replace_existing=args.replace_existing)
        elif args.command == 'apply-local':
            store.apply(args.directory, args.channel, switch=args.switch, replace_existing=args.replace_existing)
        elif args.command == 'rollback':
            store.rollback(args.tag)
        elif args.command == 'recover':
            store.recover()
        elif args.command == 'resume':
            store.resume()
        elif args.command == 'update-current':
            update_current(store)
    except (OSError, ValueError, KeyError, EOFError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        parser.exit(1, f'Erro: {error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
