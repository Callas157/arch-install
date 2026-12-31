#!/usr/bin/python3
"""Stage an immutable commit, with OpenPGP verification when a trust key is installed."""
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

API = "https://api.github.com/repos/Callas157/arch-install"
REFS = "https://github.com/Callas157/arch-install.git/info/refs?service=git-upload-pack"
RAW = "https://raw.githubusercontent.com/Callas157/arch-install"
MAX_DOWNLOAD = 16 * 1024 * 1024  # test_update_preparation checks that every published file fits
GIT_ID = re.compile(r"[0-9a-f]{40}")
RELEASE_KEYRING = Path('/etc/callas-os/release-keyring.gpg')
MANIFEST = 'callas-manifest.json'
SHA256 = re.compile(r'[0-9a-f]{64}')
FILES = (
    "programas-callas-os/temas/glass-art.py",
    "programas-callas-os/temas/callas-dolphin.py",
    "programas-callas-os/temas/callas-dolphin-style.cpp",
    "programas-callas-os/temas/callas-dolphin-corners.cpp",
    "assets/logo/callas-plasma-icon.png",
    "assets/logo/callas-kde-menu.png",
    "assets/logo/callas-kde-menu-black.png",
    "assets/logo/bazzite-kde-menu.svg",
    "programas-callas-os/temas/sddm/Main.qml",
    "programas-callas-os/temas/sddm/metadata.desktop",
    "programas-callas-os/temas/sddm/montserrat.ttc",
    "programas-callas-os/atualizador/callas-appearance.py",
    "assets/login/background.png",
    "assets/login/callas-login-black.jpg",
    "assets/wallpapers/desktop/callas-wallpaper-mountains-moon-dark.png",
    "assets/wallpapers/lockscreen/background.jpg",
    "assets/wallpapers/desktop/callas-wallpaper-14-mountains-moon.jpg",
    "assets/wallpapers/desktop/callas-wallpaper-black.jpg",
    "assets/wallpapers/desktop/callas-wallpaper-crimson.jpg",
    "assets/wallpapers/desktop/callas-wallpaper-emerald.jpg",
    "assets/wallpapers/desktop/callas-wallpaper-sunset.jpg",
    "assets/wallpapers/desktop/callas-wallpaper-violet.jpg",
    "programas-callas-os/janelas/callas-discord.py",
    "programas-callas-os/atualizador/callas-widget.py",
    "programas-callas-os/relogio/relogio-moderno.plasmoid",
    "programas-callas-os/relogio/relogio-japones.plasmoid",
    "programas-callas-os/central/callas-extras.py",
    "programas-callas-os/janelas/callas-lugares.py",
    "programas-callas-os/central/callas-bandeja.py",
    "programas-callas-os/central/callas-icones-steam.py",
    "programas-callas-os/central/callas-epic.py",
    "programas-callas-os/remoto/callas-remoto.py",
    "programas-callas-os/central/smart-video-pt_BR.po",
    "programas-callas-os/perifericos/callas-perifericos.tar.gz",
    "programas-callas-os/cursor/callas-cursor-rgb.tar.gz",
    "programas-callas-os/ultron/callas-ultron.tar.gz",
    "programas-callas-os/canto/callas-canto.tar.gz",
    "programas-callas-os/atualizador/callas-browser.py",
    "assets/central-callas-os/default-app-icons.json",
    "programas-callas-os/atualizador/callas-defaults.py",
    "programas-callas-os/atualizador/callas-kde-defaults.py",
    "assets/profile-pictures/callas-profile.png",
    "programas-callas-os/atualizador/callas-boot-theme.py",
    "programas-callas-os/atualizador/callas-secure-boot.py",
    "programas-callas-os/atualizador/callas-cachyos-packages.py",
    "programas-callas-os/atualizador/callas-secure-boot.service",
    "programas-callas-os/atualizador/callas-secure-boot.initcpio",
    "programas-callas-os/atualizador/callas-apps.py",
    "programas-callas-os/atualizador/callas-uninstall.py",
    "programas-callas-os/atualizador/callas-apps.json",
    "programas-callas-os/atualizador/callas-update-gui.py",
    "programas-callas-os/atualizador/callas-update-gui-install.py",
    "programas-callas-os/claude/instalar-claude.sh",
    "programas-callas-os/atualizador/VERSION",
    "programas-callas-os/atualizador/CHANGELOG.md",
    "programas-callas-os/atualizador/callas-version.py",
    "programas-callas-os/atualizador/callas-nekofetch.sh",
    "programas-callas-os/atualizador/callas-storage.py",
    "programas-callas-os/atualizador/callas-automount.py",
    "programas-callas-os/atualizador/callas-steam-libraries.py",
    "programas-callas-os/atualizador/callas-steam-libraries.desktop",
    "programas-callas-os/ferramentas/callas-hd500-reparar.sh",
    "programas-callas-os/atualizador/callas-maintenance.py",
    "programas-callas-os/atualizador/callas-native.py",
    "programas-callas-os/atualizador/callas-aur.py",
    "programas-callas-os/atualizador/callas-aur-install.py",
    "programas-callas-os/atualizador/callas-config-update.sh",
    "programas-callas-os/atualizador/callas-security.sh",
    "programas-callas-os/atualizador/callas-update-state.py",
    "programas-callas-os/atualizador/callas-spotify-permissions.sh",
    "programas-callas-os/atualizador/callas-release.py",
    "programas-callas-os/atualizador/put-update.sh",
    "programas-callas-os/atualizador/callas-logs.py",
    "programas-callas-os/atualizador/callas-game-logs.py",
    "programas-callas-os/atualizador/callas-kernel-check.sh",
    "programas-callas-os/atualizador/callas-kernel-policy.py",
    "programas-callas-os/instalador/callas-nvidia-prepare.py",
    "programas-callas-os/instalador/spotify.gpg",
    "programas-callas-os/monitores/callas-monitores.py",
    "programas-callas-os/janelas/callas-janelas.py",
    "programas-callas-os/sessao/callas-inicio-kde.sh",
    "programas-callas-os/sessao/callas-autostart.py",
    "programas-callas-os/monitores/callas-kde-desligamento-login.sh",
    "assets/plymouth/callas/callas.script",
    "assets/plymouth/callas/callas.plymouth",
)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Redirecionamento inesperado no GitHub")


def request(url):
    if url != REFS and not url.startswith((API + '/', RAW + '/')):
        raise ValueError("Endereço fora do repositório Callas OS")
    req = urllib.request.Request(url, headers={"User-Agent": "CallasOS-Updater",
        "Accept": "application/vnd.github+json", "Cache-Control": "no-cache"})
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as response:
        data = response.read(MAX_DOWNLOAD + 1)
        if len(data) > MAX_DOWNLOAD:
            raise ValueError("Resposta excedeu o limite")
        return data

def limited(error):
    """GitHub answers 60 API queries per hour for everybody behind the same internet."""
    return error.code in (403, 429)


def resolve_ref():
    try:
        ref = json.loads(request(API + "/git/ref/heads/main"))["object"]["sha"]
    except urllib.error.HTTPError as error:
        if not limited(error):
            raise
        found = re.search(rb'(?m)^[0-9a-f]{4}([0-9a-f]{40}) refs/heads/main$', request(REFS))
        ref = found[1].decode() if found else None
    if not isinstance(ref, str) or not GIT_ID.fullmatch(ref):
        raise ValueError("Commit inválido")
    return ref

def git_tree(ref):
    """The same list of the API, read with git; no file content is downloaded."""
    with tempfile.TemporaryDirectory(prefix='callas-tree-') as folder:
        env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'HOME': folder, 'GIT_CONFIG_NOSYSTEM': '1',
               'GIT_TERMINAL_PROMPT': '0'}
        env.update({name: os.environ[name] for name in ('https_proxy', 'HTTPS_PROXY') if name in os.environ})

        def git(*arguments):
            return subprocess.run(['/usr/bin/git', '-C', folder, *arguments], env=env, check=True, timeout=120,
                                  stdin=subprocess.DEVNULL, capture_output=True).stdout
        git('init', '-q')
        git('fetch', '-q', '--depth=1', '--filter=blob:none', REFS.partition('/info/')[0], ref)
        entries = []
        for record in git('ls-tree', '-rz', ref).split(b'\0')[:-1]:
            metadata, name = record.split(b'\t', 1)
            mode, kind, sha = metadata.decode().split()
            entries.append({'path': name.decode(), 'mode': mode, 'type': kind, 'sha': sha})
        return {'tree': entries}


def published_tree(ref):
    try:
        return json.loads(request(API + "/git/trees/" + ref + "?recursive=1"))
    except urllib.error.HTTPError as error:
        if not limited(error):
            raise
    return git_tree(ref)


def verify_blob(data, expected):
    actual = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if actual != expected:
        raise ValueError("Conteúdo diferente do blob publicado")

def stage_complete(destination, expected_owner=0):
    """Check the current release's entire file list, including future helpers.

    Old installed launchers can download this verified module but still stage
    only their old FILES tuple. Never infer completeness from a fixed subset.
    """
    destination = Path(destination)
    complete = True
    for name in ('update-assets.json', *(Path(p).name for p in FILES)):
        target = destination / name
        if target.is_symlink():
            raise ValueError('Arquivo simbólico na preparação: ' + name)
        if not target.exists():
            complete = False
            continue
        info = target.stat()
        if not target.is_file() or info.st_uid != expected_owner or info.st_mode & 0o022:
            raise ValueError('Arquivo inseguro na preparação: ' + name)
    return complete


def cached_file(name, ref, expected, destination, cache):
    for directory in (destination, cache):
        if directory is None:
            continue
        path = directory / Path(name).name
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_DOWNLOAD:
            data = path.read_bytes()
            try:
                verify_blob(data, expected)
                return data
            except ValueError:
                continue  # The already staged file or cache may be stale.
    return request(RAW + '/' + ref + '/' + name)


def cache_file(cache, name, data):
    # One current copy per canonical filename bounds storage by the stage size.
    fd, temporary = tempfile.mkstemp(prefix='.download-', dir=cache)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            os.fchmod(stream.fileno(), 0o600)
        os.replace(temporary, cache / Path(name).name)
    finally:
        Path(temporary).unlink(missing_ok=True)


def verify_manifest(directory, ref):
    keyring = RELEASE_KEYRING
    if keyring.is_symlink() or not keyring.is_file():
        raise ValueError('Chave pública de entregas inválida')
    info = keyring.stat()
    if info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise ValueError('Permissões inseguras da chave pública de entregas')
    manifest = directory / MANIFEST
    with tempfile.TemporaryDirectory(prefix='callas-openpgp-') as home:
        subprocess.run(['/usr/bin/gpg', '--no-options', '--batch', '--homedir', home,
                        '--no-default-keyring', '--keyring', str(keyring),
                        '--no-auto-key-retrieve', '--trust-model', 'always',
                        '--verify', str(manifest) + '.sig', str(manifest)], check=True)
    data = json.loads(manifest.read_bytes())
    if data.get('commit') != ref:
        raise ValueError('Manifesto assinado pertence a outro commit')
    hashes = data.get('sha256')
    if not isinstance(hashes, dict) or not all(
            isinstance(digest, str) and SHA256.fullmatch(digest) for digest in hashes.values()):
        raise ValueError('Manifesto SHA-256 inválido')
    return hashes


def fetch_manifest(directory, ref):
    base = RAW + '/callas-assinatura-' + ref + '/'
    for name in (MANIFEST, MANIFEST + '.sig'):
        (directory / name).write_bytes(request(base + name))


def write_manifest(ref, destination):
    if not GIT_ID.fullmatch(ref):
        raise ValueError('Informe o SHA completo do commit')
    inventory = subprocess.check_output(['/usr/bin/git', 'ls-tree', '-rz', ref])
    hashes = {}
    for record in inventory.split(b'\0')[:-1]:
        metadata, name = record.split(b'\t', 1)
        mode, kind, oid = metadata.split()
        if kind == b'blob' and mode in (b'100644', b'100755'):
            data = subprocess.check_output(['/usr/bin/git', 'cat-file', 'blob', oid.decode()])
            hashes[name.decode()] = hashlib.sha256(data).hexdigest()
    if 'instalar-arch.sh' not in hashes:
        raise ValueError('Instalador ausente no commit')
    with Path(destination).open('x', encoding='utf-8') as stream:
        json.dump({'commit': ref, 'sha256': hashes}, stream, sort_keys=True)
        stream.write('\n')


def stage_files(destination, ref, *, progress=True, cache=None, tree=None):
    if not GIT_ID.fullmatch(ref):
        raise ValueError("Commit inválido")
    if progress:
        print('Preparando Callas OS Update: consultando arquivos da versão verificada...', flush=True)
    destination = Path(destination)
    if tree is None:
        tree = published_tree(ref)
    if tree.get("truncated"):
        raise ValueError("Árvore incompleta")
    blobs = {}
    for item in tree['tree']:
        if item['type'] != 'blob':
            continue
        name = item['path']
        if name in blobs or not GIT_ID.fullmatch(item['sha']):
            raise ValueError('Entrada inválida na árvore: ' + name)
        blobs[name] = item
    # Reject unsafe entries before starting any file download.
    for name in FILES:
        item = blobs.get(name)
        if item is None or item['mode'] not in ('100644', '100755'):
            raise ValueError('Arquivo ausente ou tipo não permitido na árvore: ' + name)
    manifest = {'commit': ref, 'assets': {name.removeprefix('assets/'): item['sha']
                for name, item in blobs.items() if name.startswith('assets/')}}
    signed = None
    if RELEASE_KEYRING.exists() or RELEASE_KEYRING.is_symlink():
        fetch_manifest(destination, ref)
        signed = verify_manifest(destination, ref)
        required = set(FILES) | {'assets/' + name for name in manifest['assets']}
        if required - signed.keys() or {name for name in signed if name.startswith('assets/')} != {
                'assets/' + name for name in manifest['assets']}:
            raise ValueError('Manifesto assinado incompleto')
        manifest['sha256'] = {name: signed['assets/' + name] for name in manifest['assets']}
    (destination / 'update-assets.json').write_text(json.dumps(manifest, sort_keys=True) + '\n')
    if progress:
        print(f'Comparando cache e verificando {len(FILES)} arquivos; baixando somente os diferentes (até 4 por vez)...', flush=True)
    if cache is not None:
        cache = Path(cache)
        cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        if cache.is_symlink() or cache.stat().st_uid != os.geteuid() or cache.stat().st_mode & 0o022:
            raise ValueError('Cache de atualização inseguro')
    with ThreadPoolExecutor(max_workers=4) as downloads:
        pending = {downloads.submit(cached_file, name, ref, blobs[name]['sha'], destination, cache): name
                   for name in FILES}
        try:
            for count, future in enumerate(as_completed(pending), 1):
                name = pending[future]
                data = future.result()
                verify_blob(data, blobs[name]["sha"])
                if signed is not None and hashlib.sha256(data).hexdigest() != signed[name]:
                    raise ValueError('Arquivo diferente do manifesto assinado: ' + name)
                target = destination / Path(name).name
                target.write_bytes(data)
                target.chmod(0o600)
                if name.endswith(".sh"):
                    subprocess.run(["/usr/bin/bash", "-n", str(target)], check=True)
                elif name.endswith(".py"):
                    compile(data, name, "exec")
                if cache is not None:
                    cache_file(cache, name, data)
                if progress:
                    print(f'  [{count}/{len(FILES)}] Verificado: {Path(name).name}', flush=True)
        except Exception:
            for future in pending:
                future.cancel()
            raise

def refresh_optional_codex(user):
    """Rever atualização adiada mesmo se o sistema já está na versão atual."""
    helper = Path('/usr/local/lib/callas-update/callas-update-gui.py')
    if helper.is_symlink() or not helper.is_file():
        return 0
    file_info = helper.stat()
    if file_info.st_uid != 0 or file_info.st_mode & 0o022:
        print('Codex: helper sem integridade local; nenhuma ação executada.', file=sys.stderr)
        return 1
    account = pwd.getpwnam(user)
    print('Callas OS Update: verificando atualização opcional do Codex instalado...', flush=True)
    result = subprocess.run([
        '/usr/bin/runuser', '-u', user, '--', '/usr/bin/env', '-i',
        'PATH=/usr/bin:/bin', 'HOME=' + account.pw_dir, 'USER=' + user,
        'LOGNAME=' + user, 'LANG=C.UTF-8',
        '/usr/bin/python3', str(helper), '--update-installed-codex'])
    if result.returncode:
        print('Codex: atualização opcional incompleta; pode tentar novamente pelo Callas OS Update.', file=sys.stderr)
    return result.returncode


def main():
    if len(sys.argv) == 4 and sys.argv[1] == '--make-manifest':
        write_manifest(sys.argv[2], sys.argv[3])
        return 0
    if sys.argv[1:2] == ['--check-current']:
        if len(sys.argv) != 3 or not GIT_ID.fullmatch(sys.argv[2]):
            raise ValueError('Commit preparado inválido')
        if resolve_ref() != sys.argv[2]:
            raise ValueError('Outra revisão foi publicada durante a preparação')
        return 0
    if os.geteuid() != 0:
        raise SystemExit("Abra a opção 5 do Atualizador do sistema.")
    user = os.environ.get("SUDO_USER", "")
    if not user or pwd.getpwnam(user).pw_uid == 0:
        raise SystemExit("Não consegui identificar o usuário normal.")
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1] != "--force"):
        raise SystemExit("Argumento inválido")
    os.umask(0o077)
    try:
        print('Callas OS Update: verificando atualizações no GitHub...', flush=True)
        ref = resolve_ref()
        if not sys.argv[1:] and not (RELEASE_KEYRING.exists() or RELEASE_KEYRING.is_symlink()):
            try:
                installed=json.loads(Path('/etc/callas-os/release.json').read_text())
            except FileNotFoundError:installed={}
            pending=Path('/var/lib/callas-os')/('update-pending-'+str(pwd.getpwnam(user).pw_uid))
            if installed.get('release')==ref and installed.get('status')=='complete' and not pending.exists() and Path('/usr/local/libexec/callas-update-state').is_file() and subprocess.run(
                    ['/usr/bin/python3', '/usr/local/libexec/callas-update-state', '--intact', user],
                    stdout=subprocess.DEVNULL).returncode == 0:
                print('Callas OS Update: sistema já atualizado; verificando componentes opcionais instalados.')
                return refresh_optional_codex(user)
        with tempfile.TemporaryDirectory(prefix="callas-release-", dir="/var/tmp") as stage:
            stage_files(stage, ref, cache=Path('/var/cache/callas-os/update-files'))
            env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "SUDO_USER": user,
                   "CALLAS_RELEASE_REF": ref, "CALLAS_RELEASE_DIR": stage}
            if os.environ.get("SSH_CONNECTION"):
                env["SSH_CONNECTION"] = os.environ["SSH_CONNECTION"]
            print('Preparação concluída. Iniciando atualização das configurações...', flush=True)
            result = subprocess.run(["/usr/bin/bash", stage + "/callas-config-update.sh", *sys.argv[1:]], env=env)
            return result.returncode
    except Exception as error:
        logger = "/usr/local/libexec/callas-logs"
        if Path(logger).is_file():
            subprocess.run([logger, "--record", "Callas OS Update"],
                           input=("Falha ao preparar atualização: " + str(error) + "\n").encode())
            subprocess.run([logger, "--export", user])
        raise

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print("Callas OS Update interrompido: " + str(error), file=sys.stderr)
        sys.exit(1)
