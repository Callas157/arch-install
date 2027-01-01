#!/usr/bin/env python3
"""Personal extras of the Central: apps and adjustments kept in the user's profile.

Runs as the desktop user with the standard library only. The two --root-* actions
are the exception: they go through sudo, touch one system file each and validate
everything they receive.
"""
import ast
import contextlib
import fcntl
import gettext
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import platform as machine
import pwd
import re
import shutil
import stat
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

HERE = Path(__file__).resolve().parent
HOME = Path.home()
DATA = Path(os.environ.get('XDG_DATA_HOME') or HOME / '.local/share')
CONFIG = Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config')
STATE = Path(os.environ.get('XDG_STATE_HOME') or HOME / '.local/state') / 'callas-central'
UNITS = CONFIG / 'systemd/user'
AUTOSTART = CONFIG / 'autostart'
APPLICATIONS = DATA / 'applications'

VIDEO = 'luisbocanegra.smart.video.wallpaper.reborn'
VIDEO_STORE = 'https://api.kde-look.org/ocs/v1/content/data/2139746?format=json'  # store.kde.org/p/2139746
VIDEO_DOMAIN = 'plasma_wallpaper_' + VIDEO
CLOCK = 'local.callas.relogionoite'
DISCORD_URL = 'https://discord.com/api/download?platform=linux&format=tar.gz'
NVIBRANT = DATA / 'callas-nvibrant'
NVIBRANT_PACKAGE = 'nvibrant-bin'
OPENCODE_VERSION = '2.6.7'
OPENCODE_DEB_URL = ('https://github.com/anomalyco/opencode/releases/download/v2.6.7/'
                    'opencode-desktop-linux-amd64.deb')
OPENCODE_DEB_SHA256 = 'f328f3c9c6653a03705f5e2eb962e98198183f3320816abe133cd9c8b94b0d0e'
OPENCODE = HOME / '.local/lib/opencode-desktop'
OPENCODE_ENTRY = APPLICATIONS / 'ai.opencode.desktop.desktop'
OPENCODE_ICON = DATA / 'icons/hicolor/512x512/apps/ai.opencode.desktop.png'
HEX_VERSION = '3.9.1'
HEX_URL = 'https://github.com/anomalyco/hex/releases/download/v3.9.1/hex-3.9.1-linux-x64'
HEX_SHA256 = 'c954afdfa9cc596fe56c4b8cd4f7c48a72544ff62c453c1ab85669a2d8a5889e'
HEX_INSTALLER_URL = 'https://raw.githubusercontent.com/anomalyco/hex/v3.9.1/.github/release/install-linux.sh'
HEX_INSTALLER_SHA256 = 'c03bce784965807b57e3adcd7def00ed76684ee7d8bca8e7ba7960c969b1808c'
HEX_BINARY = HOME / '.local/bin/hex'
HEX_MODEL = 'cohere_transcribe_2'
HEX_MODEL_FILE = DATA / 'hex/models/cohere-transcribe-2.0-Q8_0.gguf'
HEX_MODEL_BYTES = 2_352_361_856
EPIC_URL = ('https://launcher-public-service-prod06.ol.epicgames.com/launcher/api/installer/download/'
            'EpicGamesLauncher-x86_64.AppImage')
NVIDIA = Path('/proc/driver/nvidia/version')
RISE_REPO = 'https://github.com/evozniak/risemode-driver.git'
RISE_TAG = 'v0.1.7'
RISE_BINARY = HOME / '.local/bin/risemode-driver'
RISE_UNIT = UNITS / 'risemode-driver.service'
RISE_RULE = Path('/etc/udev/rules.d/70-callas-risemode.rules')
RISE_OLD_RULE = Path('/etc/udev/rules.d/99-risemode.rules')
RISE_SYSTEM_UNIT = Path('/etc/systemd/system/risemode-driver.service')  # from installers up to 3.66
RISE_CONTAINER = 'risemode-build'
CLAUDE_LIST = 'https://downloads.claude.ai/claude-desktop/apt/stable/dists/stable'
VENTOY_RELEASE = 'https://api.github.com/repos/ventoy/Ventoy/releases/latest'
VENTOY_PAGE = 'https://github.com/ventoy/Ventoy/releases/latest'
VENTOY_FILES = 'https://github.com/ventoy/Ventoy/releases/download/'
VENTOY = Path('/opt/callas-ventoy')  # it runs as root, so nobody else can write there
VENTOY_AUR = Path('/opt/ventoy')
VENTOY_PACKAGES = ('ventoy-bin', 'ventoy')
VENTOY_ENTRY = APPLICATIONS / 'callas-ventoy.desktop'
VENTOY_LANGUAGE = '[Ventoy]\nLanguage=Portuguese Brazilian (Português Brasileiro)\nPartStyle=0\nShowAllDevice=0\n'
PERIPHERALS = DATA / 'callas-perifericos'
PERIPHERALS_PACKAGE = HERE / 'callas-perifericos.tar.gz'
PERIPHERALS_ENTRY = APPLICATIONS / 'callas-perifericos.desktop'
PERIPHERALS_ICON = DATA / 'icons/hicolor/scalable/apps/callas-perifericos.svg'
PERIPHERALS_RULE = Path('/etc/udev/rules.d/71-callas-perifericos.rules')
WHEEL_RULE = Path('/etc/udev/rules.d/70-callas-remoto.rules')  # also in remoto/callas-remoto.py
# Only the interfaces the app talks to; the keyboard interface of the F75 cable is never opened.
PERIPHERALS_RULES = ''.join(
    f'SUBSYSTEM=="hidraw", SUBSYSTEMS=="usb", ATTRS{{modalias}}=="usb:v{vendor}p{product}d*in{interface}", TAG+="uaccess"\n'
    for vendor, product, interface in (('1A2C', '8FFF', '00'), ('1A2C', 'A073', '00'), ('1D57', 'FA60', '02'),
                                       ('1D57', 'FA61', '02'), ('046D', '0AB5', '03')))
# libinput takes the 10 ms clicks of a mouse macro for a worn button and delivers a single one. This is its own switch for
# that, only for the X6 (receiver and cable). It is read when the session starts.
QUIRKS = Path('/etc/libinput/local-overrides.quirks')
QUIRKS_START, QUIRKS_END = '# Callas Periféricos: início', '# Callas Periféricos: fim'
QUIRKS_BLOCK = '\n'.join((QUIRKS_START, *(
    f'[Callas Attack Shark X6 {name}]\nMatchUdevType=mouse\nMatchBus=usb\nMatchVendor=0x1D57\nMatchProduct=0x{product}\n'
    'ModelBouncingKeys=1\n' for name, product in (('receptor', 'FA60'), ('cabo', 'FA61'))), QUIRKS_END)) + '\n'
CORNER = 'callas-relogio-jogos'  # the clock over the games, a script of KWin
CORNER_PACKAGE = DATA / 'kwin/scripts' / CORNER
CORNER_CHOICES = CONFIG / 'callas-central/relogio-jogos.json'
CORNER_VERSION = '1.0'
CURSOR = 'Callas-Cursor-RGB'
CURSOR_FOLDER = DATA / 'icons' / CURSOR
CURSOR_LINK = HOME / '.icons' / CURSOR  # Plasma 6.8 does not list the ones of ~/.local/share/icons
CURSOR_PACKAGE = HERE / 'callas-cursor-rgb.tar.gz'
CURSOR_BEFORE = STATE / 'cursor-anterior.json'  # the pointer the person had, to give back on removal
ULTRON_POINTER = CONFIG / 'callas-ultron/pasta'
ULTRON_OLD = DATA / 'callas-ultron'  # until 4.0.48


def ultron_folder():
    """Everything of Ultron is in one folder the person can find: Documentos/Ultron."""
    try:
        chosen = Path(ULTRON_POINTER.read_text(encoding='utf-8').strip())
        if chosen.is_absolute() and (chosen / 'Programa').is_dir():
            return chosen
    except OSError:
        pass
    try:
        found = re.search(r'^XDG_DOCUMENTS_DIR="(.+)"', (CONFIG / 'user-dirs.dirs').read_text(encoding='utf-8'), re.M)
        documents = Path(found[1].replace('$HOME', str(HOME))) if found else HOME
    except OSError:
        documents = HOME
    if documents == HOME or not documents.is_absolute():
        documents = HOME / ('Documents' if (HOME / 'Documents').is_dir() else 'Documentos')
    return documents / 'Ultron'


ULTRON = ultron_folder()
ULTRON_PROGRAM = ULTRON / 'Programa'
ULTRON_READ_ME = '''Esta é a pasta do Ultron. Tudo dele está aqui.

Memoria                 O que ele lembra, o jeito dele com você e com a turma, e as suas escolhas. É o que faz ele ser ele.
Vozes                   As amostras das vozes que você ensinou.
Programa                O aplicativo.
Reconhecimento-de-voz   O que ele usa para entender o que você fala.
Troca-de-voz            O download grande das vozes copiadas. Só aparece quando você usa uma pela primeira vez.
IA-local                A IA deste computador, que responde sem internet. Só aparece quando você baixa.
Registros               Anotações de erros, para descobrir problemas.

Memoria e Vozes não dá para baixar de novo. O Ultron copia as duas todo dia para outro disco, na pasta "Copia do Ultron".
Para escolher o disco ou trazer ele de volta: três pontinhos, Cópia de segurança.
O resto volta sozinho ao instalar o Ultron pela Central.
Não mude o nome nem o lugar destas pastas. As chaves das IAs não ficam aqui, por segurança.
'''
ULTRON_PACKAGE = HERE / 'callas-ultron.tar.gz'
ULTRON_LIBRARIES, ULTRON_HEARING = 310_000_000, 564_000_000  # what each part downloads
ULTRON_ENTRY = APPLICATIONS / 'callas-ultron.desktop'
ULTRON_ICON = DATA / 'icons/hicolor/scalable/apps/callas-ultron.svg'
ULTRON_AUTOSTART = CONFIG / 'autostart/callas-ultron.desktop'
CANTO = DATA / 'callas-canto'
CANTO_PACKAGE = HERE / 'callas-canto.tar.gz'
CANTO_ENTRY = APPLICATIONS / 'callas-canto.desktop'
CANTO_ICON = DATA / 'icons/hicolor/scalable/apps/callas-central-ia.svg'
PERIPHERALS_REFUSED = STATE / 'perifericos-removido'  # taken out by the person: Callas OS Update does not bring it back
# Callas OS had Callas Baterias and Solaar where this app is now.
BATTERIES_APPLET = 'br.com.callas.ordem-baterias'
BATTERIES_SYSTEM = tuple(map(Path, (
    '/usr/local/share/callas-os/baterias', '/usr/local/share/plasma/plasmoids/' + BATTERIES_APPLET,
    '/usr/local/libexec/callas-baterias-install', '/etc/systemd/user/callas-baterias.service',
    '/etc/xdg/autostart/callas-baterias.desktop', '/usr/local/share/applications/callas-baterias.desktop',
    '/usr/local/bin/callas-baterias', '/etc/udev/rules.d/71-callas-baterias.rules')))
PANEL = CONFIG / 'plasma-org.kde.plasma.desktop-appletsrc'
PANEL_LATER = CONFIG / 'autostart/callas-baterias-limpeza.desktop'
SOLAAR_FLATPAK = 'io.github.pwr_solaar.solaar'
SOLAAR_SYSTEM = (Path('/usr/local/share/applications/solaar.desktop'),)
SOLAAR_RULE = Path('/etc/udev/rules.d/59-callas-logitech-hidraw.rules')
FSTAB = Path('/etc/fstab')
MOUNT_MARK = 'x-callas.mount'
MOUNT_TYPES = ('ext4', 'btrfs', 'xfs')


# --- basics ----------------------------------------------------------------

def run(argv, **options):
    print('$ ' + ' '.join(map(str, argv)), flush=True)
    result = subprocess.run(argv, stdin=subprocess.DEVNULL, **options)
    if result.returncode:
        raise RuntimeError(f'{Path(argv[0]).name} terminou com o código {result.returncode}.')


def query(argv, *, optional=False, timeout=30):
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        if optional:
            return ''
        raise
    if result.returncode:
        if optional:
            return ''
        raise RuntimeError(result.stderr.strip() or Path(argv[0]).name + ' falhou.')
    return result.stdout


def write(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.callas-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data.encode() if isinstance(data, str) else data)
            os.fchmod(stream.fileno(), mode)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def read_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return fallback


def tell_download(done, total, speed):
    """For the bar of the Central. In a terminal nobody asked for this line."""
    if os.environ.get('CALLAS_PROGRESS'):
        print(f'CALLAS_DOWNLOAD {int(done)} {int(total)} {int(speed)}', flush=True)


def download(url, target, limit=400 * 1024 * 1024, algorithm='sha256'):
    """Save an HTTPS download and return its checksum."""
    request = urllib.request.Request(url, headers={'User-Agent': 'CallasOS-Central'})
    digest, size = hashlib.new(algorithm), 0
    with urllib.request.urlopen(request, timeout=60) as response, open(target, 'wb') as out:
        if not response.url.startswith('https://'):
            raise RuntimeError('O download saiu de uma conexão segura e foi cancelado.')
        whole, moment, before = int(response.headers.get('Content-Length') or 0), time.monotonic(), 0
        while block := response.read(1024 * 1024):
            size += len(block)
            if size > limit:
                raise RuntimeError('O download passou do tamanho esperado.')
            digest.update(block)
            out.write(block)
            elapsed = time.monotonic() - moment
            if elapsed >= 1:
                tell_download(size, whole, (size - before) / elapsed)
                moment, before = time.monotonic(), size
    return digest.hexdigest()


def extract(archive, target):
    """Unpack regular files only, always inside the target folder."""
    with tarfile.open(archive) as bundle:
        for member in bundle:
            path = PurePosixPath(member.name)
            if path.is_absolute() or '..' in path.parts:
                raise RuntimeError('O pacote baixado tem um caminho inválido.')
            if member.isdir():
                (target / path).mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                (target / path).parent.mkdir(parents=True, exist_ok=True)
                with bundle.extractfile(member) as source, open(target / path, 'wb') as out:
                    shutil.copyfileobj(source, out)
                (target / path).chmod(0o755 if member.mode & 0o100 else 0o644)


def replace_folder(new, target):
    """Swap a folder, putting the old one back if the last step fails."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.callas-', dir=target.parent) as scratch:
        previous = Path(scratch) / 'anterior'
        staged = Path(scratch) / 'novo'
        shutil.copytree(new, staged)
        if target.exists():
            target.rename(previous)
        try:
            staged.rename(target)
        except OSError:
            if previous.exists():
                previous.rename(target)
            raise


def refresh_menu():
    for command in (['update-desktop-database', str(APPLICATIONS)], ['kbuildsycoca6', '--noincremental']):
        if shutil.which(command[0]):
            query(command, optional=True)


def restart_plasma():
    print('==> Reiniciando o painel do Plasma', flush=True)
    if subprocess.run(['systemctl', '--user', 'restart', 'plasma-plasmashell.service'],
                      stdin=subprocess.DEVNULL, capture_output=True).returncode:
        print('Saia da sessão e entre de novo para concluir.', flush=True)


def plasma(script):
    """Evaluate a Plasma script that prints one JSON value."""
    output = query(['gdbus', 'call', '--session', '--dest', 'org.kde.plasmashell', '--object-path', '/PlasmaShell',
                    '--method', 'org.kde.PlasmaShell.evaluateScript', json.dumps(script, ensure_ascii=False)])
    try:
        text = str(ast.literal_eval(output.strip())[0])
        return json.loads(text.split('CALLAS_OK:', 1)[1])
    except (ValueError, SyntaxError, IndexError):
        raise RuntimeError('O Plasma não confirmou a alteração: ' + output.strip()[:300]) from None


# --- Discord oficial (.tar.gz) ---------------------------------------------

def desktop_words(path):
    """Words of the first Exec= in a launcher."""
    import shlex
    try:
        for line in path.read_text(encoding='utf-8').splitlines():
            if line.startswith('Exec='):
                return shlex.split(line[5:])
    except (OSError, UnicodeError, ValueError):
        pass
    return []


def desktop_command(path):
    return next(iter(desktop_words(path)), '')


def discord_binary(folder):
    return next((folder / name for name in ('discord', 'Discord') if (folder / name).is_file()), None)


def documents():
    folder = query(['xdg-user-dir', 'DOCUMENTS'], optional=True).strip()
    return Path(folder) if folder.startswith('/') and Path(folder) != HOME else HOME / 'Documentos'


def discord_folder():
    """Folder of the official build, wherever the person already keeps it."""
    command = desktop_command(APPLICATIONS / 'discord.desktop')
    folders = [Path(command).parent] if command.startswith(str(HOME) + '/') else []
    for folder in (*folders, documents() / 'Discord'):
        if discord_binary(folder) and any((folder / name).exists()
                                          for name in ('updater_bootstrap', 'resources', 'launcher.conf')):
            return folder
    return None


def discord_running(folder):
    roots = (str(folder) + '/', str(CONFIG / 'discord') + '/')
    for process in Path('/proc').iterdir():
        if process.name.isdecimal():
            try:
                if os.readlink(process / 'exe').startswith(roots):
                    return True
            except OSError:
                continue
    return False


def discord_launcher(folder):
    icon = folder / 'discord.png'
    entry = APPLICATIONS / 'discord.desktop'
    if entry.is_file() and not desktop_command(entry).startswith(str(folder) + '/'):
        write(STATE / 'discord-anterior.desktop', entry.read_bytes())
    write(entry,
          '[Desktop Entry]\nType=Application\nName=Discord\nGenericName=Internet Messenger\n'
          'Comment=Chat de voz, vídeo e texto\n'
          f'Exec="{discord_binary(folder)}" %U\nIcon={icon if icon.is_file() else "discord"}\nTerminal=false\n'
          'StartupNotify=true\nStartupWMClass=discord\nCategories=Network;InstantMessaging;Chat;\n'
          'Keywords=discord;chat;voz;\nMimeType=x-scheme-handler/discord;\n')
    refresh_menu()


def install_discord():
    current = discord_folder()
    target = current or documents() / 'Discord'
    if not current and target.exists() and any(target.iterdir()):
        raise RuntimeError(f'A pasta {target} já existe com outros arquivos. Mova-a e tente de novo.')
    if current and discord_running(current):
        raise RuntimeError('O Discord está aberto. Feche-o também pelo ícone da bandeja e tente de novo.')
    with tempfile.TemporaryDirectory(prefix='callas-discord-') as scratch:
        scratch = Path(scratch)
        print('==> Baixando o Discord do site oficial', flush=True)
        download(DISCORD_URL, scratch / 'discord.tar.gz')
        extract(scratch / 'discord.tar.gz', scratch / 'novo')
        source = next((folder for folder in (scratch / 'novo', *(scratch / 'novo').iterdir())
                       if folder.is_dir() and discord_binary(folder)), None)
        if source is None:
            raise RuntimeError('O pacote do Discord mudou de estrutura. Nada foi alterado.')
        print('==> Instalando em ' + str(target), flush=True)
        for path in source.rglob('*'):
            if path.is_file():
                write(target / path.relative_to(source), path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
    discord_launcher(target)
    print('Discord oficial instalado. Ele termina de se atualizar na primeira abertura.')


def remove_discord():
    folder = discord_folder()
    if folder is None:
        raise RuntimeError('O Discord oficial não está instalado.')
    if discord_running(folder):
        raise RuntimeError('O Discord está aberto. Feche-o também pelo ícone da bandeja e tente de novo.')
    if folder.name.casefold() != 'discord' or folder.is_symlink():
        raise RuntimeError(f'O Discord está em {folder}. Remova essa pasta pelo gerenciador de arquivos.')
    for entry in (APPLICATIONS / 'discord.desktop', AUTOSTART / 'discord.desktop'):
        if desktop_command(entry).startswith(str(folder) + '/'):
            entry.unlink()
    # The folder sits in Documents: the trash keeps anything saved there by hand.
    query(['gio', 'trash', str(folder)])
    refresh_menu()
    print('Discord movido para a lixeira. Sua conta e suas configurações foram preservadas.')


# --- Epic Games (AppImage oficial) -----------------------------------------

def epic_launcher():
    """(launcher, AppImage) in the profile, whoever added it: the Central, Gear Lever or the person."""
    for entry in sorted(APPLICATIONS.glob('*.desktop')):
        try:
            if 'epic' not in entry.name.casefold() and 'EpicGamesLauncher' not in entry.read_text(encoding='utf-8'):
                continue
        except (OSError, UnicodeError):
            continue
        for word in desktop_words(entry):
            if word.casefold().endswith('.appimage') and Path(word).is_file():
                return entry, Path(word)
    return None


def epic_version(image):
    saved = read_json(STATE / 'epic.json', {})
    # The launcher may replace itself; an old number would be wrong then.
    return saved.get('version', '') if isinstance(saved, dict) and saved.get('size') == image.stat().st_size else ''


def published_epic():
    """(version, link, size) of the launcher the site offers now."""
    request = urllib.request.Request(EPIC_URL, headers={'User-Agent': 'CallasOS-Central'}, method='HEAD')
    with urllib.request.urlopen(request, timeout=30) as response:
        link, size = response.url, int(response.headers.get('Content-Length') or 0)
    if not re.match(r'https://[a-z0-9.-]+\.epicgames\.com/', link) or not size:
        raise RuntimeError('O site da Epic Games mudou o endereço do download. Nada foi alterado.')
    found = re.search(r'/EGLv2/(\d+(?:\.\d+)+)', link)
    return found[1] if found else '', link, size


def install_epic():
    current = epic_launcher()
    target = current[1] if current else HOME / 'AppImages/epic_games_launcher.appimage'
    print('==> Consultando o site da Epic Games', flush=True)
    version, link, size = published_epic()
    if current and version and epic_version(target) == version:
        print(f'O Epic Games Launcher {version} já é o mais recente.')
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.callas-epic-', dir=target.parent) as scratch:
        image = Path(scratch) / 'epic.appimage'
        print(f'==> Baixando o Epic Games Launcher {version} ({size / 1e6:.0f} MB)', flush=True)
        download(link, image)
        with open(image, 'rb') as stream:
            start = stream.read(11)
        if image.stat().st_size != size or start[:4] != b'\x7fELF' or start[8:] != b'AI\x02':
            raise RuntimeError('O download da Epic Games veio incompleto. Nada foi alterado.')
        image.chmod(0o755)
        if not current:
            icon = target.parent / '.icons/epic_games_launcher.png'
            subprocess.run([str(image), '--appimage-extract', 'epic-games-launcher.png'], cwd=scratch,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
            picture = Path(scratch) / 'squashfs-root/epic-games-launcher.png'
            if picture.is_file():
                write(icon, picture.read_bytes())
        # The open copy keeps working from the old file.
        os.replace(image, target)
    if not current:
        # Without FUSE an AppImage still runs, unpacking itself at each start.
        fuse = '' if shutil.which('fusermount3') or shutil.which('fusermount') else 'APPIMAGE_EXTRACT_AND_RUN=1 '
        write(APPLICATIONS / 'epic_games_launcher.desktop',
              '[Desktop Entry]\nType=Application\nName=Epic Games Launcher\nComment=Loja e biblioteca da Epic Games\n'
              f'Icon={icon if icon.is_file() else "applications-games"}\nTryExec={target}\n'
              f'Exec=env DESKTOPINTEGRATION=1 {fuse}"{target}" %u\nTerminal=false\nCategories=Game;\n'
              'MimeType=x-scheme-handler/com.epicgames.launcher;\nStartupWMClass=EpicGamesLauncher\n'
              'X-AppImage-Name=Epic Games Launcher\n')
        refresh_menu()
    write(STATE / 'epic.json', json.dumps(dict(version=version, size=size)))
    print('Epic Games Launcher instalado e adicionado ao menu.' if not current else 'Epic Games Launcher atualizado.')


def remove_epic():
    current = epic_launcher()
    if current is None:
        raise RuntimeError('O Epic Games Launcher não está instalado.')
    entry, image = current
    query(['gio', 'trash', str(image)])
    entry.unlink()
    (image.parent / '.icons' / (image.stem + '.png')).unlink(missing_ok=True)
    (STATE / 'epic.json').unlink(missing_ok=True)
    refresh_menu()
    print('Epic Games Launcher movido para a lixeira. Seus jogos e sua conta foram preservados.')


# --- Dependências ----------------------------------------------------------

# What the interface asks about before installing: name, reason and the package of each manager.
DEPENDENCIES = {
    'paru': ('paru', 'O sistema não tem o paru nem o yay, que baixam programas do AUR.', {'pacman': 'paru'}),
    'flatpak': ('Flatpak', 'O sistema não tem o Flatpak, usado para baixar este tipo de programa.',
                dict.fromkeys(('pacman', 'dnf', 'apt', 'zypper'), 'flatpak')),
    'git': ('git', 'O sistema não tem o git, usado para baixar o driver.',
            dict.fromkeys(('pacman', 'dnf', 'apt', 'zypper'), 'git')),
    'venv': ('python3-venv', 'Falta uma parte do Python, usada para instalar este programa.', {'apt': 'python3-venv'}),
    'pyside6': ('PySide6', 'Falta o componente que desenha a janela deste programa.', {'pacman': 'pyside6'}),
    'video': ('Qt Multimedia', 'Falta o componente do sistema que toca vídeos no Plasma.',
              {'pacman': 'qt6-multimedia', 'dnf': 'qt6-qtmultimedia', 'apt': 'qml6-module-qtmultimedia',
               'zypper': 'qt6-multimedia-imports'}),
    'gtk3': ('GTK 3', 'Falta o componente que desenha a janela deste programa.',
             {'pacman': 'gtk3', 'dnf': 'gtk3', 'apt': 'libgtk-3-0', 'zypper': 'libgtk-3-0'}),
    'som': ('PulseAudio Utils', 'Faltam os comandos de som que o Ultron usa para ouvir e falar.',
            {'pacman': 'libpulse', 'dnf': 'pulseaudio-utils', 'apt': 'pulseaudio-utils', 'zypper': 'pulseaudio-utils'}),
    'voz-reserva': ('eSpeak NG', 'Falta a voz que o Ultron usa quando a internet cai.',
                    dict.fromkeys(('pacman', 'dnf', 'apt', 'zypper'), 'espeak-ng')),
    'pkexec': ('pkexec', 'Falta o componente que pede a senha ao abrir este programa.',
               {'pacman': 'polkit', 'dnf': 'polkit', 'apt': 'pkexec', 'zypper': 'pkexec'}),
}


def password(text):
    """Callas OS runs what the Central does without a password; the other systems ask for it."""
    return text if (HERE / 'portable.json').is_file() else ''


def aur_helper():
    return next((name for name in ('paru', 'yay') if shutil.which(name)), None)


def dependency_present(key):
    if key == 'paru':
        return aur_helper() is not None
    if key == 'venv':
        return bool(query([system_python(), '-c', 'import ensurepip, venv; print(1)'], optional=True))
    if key == 'pyside6':
        return has_qt(system_python())
    if key == 'som':
        return all(map(shutil.which, ('pactl', 'parec', 'paplay')))
    if key == 'voz-reserva':
        return any(map(shutil.which, ('espeak-ng', 'espeak')))
    if key == 'gtk3':
        ldconfig = shutil.which('ldconfig', path='/usr/sbin:/sbin:/usr/bin')
        return ldconfig is not None and 'libgtk-3.so.0' in query([ldconfig, '-p'], optional=True)
    if key == 'video':
        folders = [Path('/usr') / folder for folder in ('lib/qt6/qml', 'lib64/qt6/qml')]
        folders += Path('/usr/lib').glob('*-linux-gnu/qt6/qml')
        # Without a known folder there is nothing to conclude, so nothing to ask.
        return not any(map(Path.is_dir, folders)) or any((folder / 'QtMultimedia/qmldir').is_file() for folder in folders)
    return shutil.which(key) is not None


def missing(platform, *keys):
    """The dependencies absent here that the Central can install, for the question shown before installing."""
    if platform.get('native') or platform.get('immutable'):
        return []
    return [dict(id=key, name=DEPENDENCIES[key][0], text=DEPENDENCIES[key][1]) for key in keys
            if platform.get('manager') in DEPENDENCIES[key][2] and not dependency_present(key)]


def install_dependencies(keys, platform):
    if not keys or any(key not in DEPENDENCIES for key in keys):
        raise ValueError('Dependência desconhecida. Nada foi alterado.')
    for item in missing(platform, *keys):
        print('==> Instalando ' + item['name'], flush=True)
        try:
            if item['id'] == 'paru':
                install_aur_helper()
            else:
                import runpy
                command = runpy.run_path(str(HERE / 'callas-central-portable.py'))['package_command']
                run(['sudo', '-A', '--', *command(platform, 'install', DEPENDENCIES[item['id']][2][platform['manager']])])
        except (OSError, RuntimeError) as error:
            print(error, file=sys.stderr, flush=True)
        if not dependency_present(item['id']):
            raise RuntimeError(f"Não consegui instalar {item['name']}. Atualize o sistema em Estação de trabalho e tente de novo.")
        print(item['name'] + ': instalado.', flush=True)


def install_aur_helper():
    """From the repository where it exists (CachyOS, Manjaro); on plain Arch, built from the AUR."""
    pacman = ['sudo', '-A', '--', 'pacman']
    for name in ('paru', 'yay'):
        if query(['pacman', '-Si', '--', name], optional=True):
            run([*pacman, '-S', '--needed', '--noconfirm', name])
            return
    run([*pacman, '-S', '--needed', '--noconfirm', 'base-devel', 'git'])
    cache = Path(os.environ.get('XDG_CACHE_HOME') or HOME / '.cache')
    cache.mkdir(parents=True, exist_ok=True)
    # The ready package stops working for some days when pacman changes; then the source one is compiled.
    for name in ('paru-bin', 'paru'):
        try:
            with tempfile.TemporaryDirectory(prefix='callas-paru-', dir=cache) as scratch:
                source = Path(scratch) / name
                run(['git', 'clone', '--quiet', '--depth', '1', f'https://aur.archlinux.org/{name}.git', str(source)])
                if name == 'paru':
                    run([*pacman, '-S', '--needed', '--noconfirm', 'rust'])
                run(['makepkg', '--force', '--noconfirm', '--dir', str(source)],
                    env=dict(os.environ, PKGDEST=scratch, BUILDDIR=scratch + '/build'))
                run([*pacman, '-U', '--noconfirm',
                     *(str(path) for path in Path(scratch).glob('*.pkg.tar*') if '-debug-' not in path.name)])
            if query(['paru', '--version'], optional=True):
                return
            run([*pacman, '-R', '--noconfirm', name])
        except RuntimeError as error:
            print(f'{name}: {error}', file=sys.stderr, flush=True)
    raise RuntimeError('O AUR não entregou um paru que funcione neste sistema.')


def install_package(name, platform):
    """Install or update one package on Arch: repository first, then the AUR."""
    if platform.get('native'):
        root('--root-pacote', 'instalar', name)
    elif query(['pacman', '-Si', '--', name], optional=True):
        run(['sudo', '-A', '--', 'pacman', '-S', '--needed', '--noconfirm', name])
    elif helper := aur_helper():
        run([helper, '-S', '--needed', '--noconfirm', '--sudoflags=-A',
             *(['--skipreview'] if helper == 'paru' else ['--answerdiff=None', '--answerclean=None']), name])
    else:
        raise RuntimeError('Falta o paru ou o yay para baixar programas do AUR.')


def remove_package(name):
    if (HERE / 'portable.json').is_file():
        run(['sudo', '-A', '--', 'pacman', '-R', '--noconfirm', name])
    else:
        root('--root-pacote', 'remover', name)


def root_package(action, name):
    """On Callas OS these need no password, so only the packages of the Central are accepted."""
    if name not in (NVIBRANT_PACKAGE, *VENTOY_PACKAGES, 'pyside6', 'espeak-ng') or action == 'remover' and name in ('pyside6', 'espeak-ng'):
        raise ValueError('Este pacote não faz parte da Central.')
    if action == 'remover':
        run(['/usr/bin/pacman', '-R', '--noconfirm', name])
    elif query(['/usr/bin/pacman', '-Si', '--', name], optional=True):
        run(['/usr/local/libexec/callas-native', '--install', name])
    else:
        upgrade = ['--upgrade'] if query(['/usr/bin/pacman', '-Q', name], optional=True) else []
        run(['/usr/local/libexec/callas-aur-install', pwd.getpwuid(int(os.environ['SUDO_UID'])).pw_name, *upgrade, name])


# --- NVIBRANT (NVIDIA Digital Vibrance) ------------------------------------

def nvibrant_level():
    level = read_json(NVIBRANT / 'nivel.json', 100)
    return level if type(level) is int and 0 <= level <= 100 else 100


def nvibrant_program():
    """The package, the copy managed here, or the one pip or pipx already put in the profile."""
    return next((path for path in (Path('/usr/bin/nvibrant'), NVIBRANT / 'venv/bin/nvibrant', HOME / '.local/bin/nvibrant') if path.is_file()), None)


def set_nvibrant(level):
    if not 0 <= level <= 100:
        raise ValueError('Intensidade inválida.')
    program = nvibrant_program()
    if program is None:
        raise RuntimeError('Instale o Digital Vibrance primeiro.')
    # One value per video output; outputs without a monitor ignore theirs.
    values = ' '.join([str(round(level * 1023 / 100))] * 6)
    script = NVIBRANT / 'DigitalVibrance.sh'
    write(script, f'#!/bin/sh\nexec "{program}" {values}\n', 0o755)
    write(NVIBRANT / 'nivel.json', json.dumps(level))
    write(AUTOSTART / 'callas-nvibrant.desktop',
          f'[Desktop Entry]\nType=Application\nName=Digital Vibrance\nExec="{script}"\n'
          'Icon=preferences-desktop-color\nTerminal=false\nOnlyShowIn=KDE;\n')
    run([str(script)])
    retire_old_nvibrant()


def runs_nvibrant(word):
    try:
        with open(word, 'rb') as stream:
            start = stream.read(4096)
    except (OSError, ValueError):
        start = b''
    return Path(word).name == 'nvibrant' or start.startswith(b'#!') and b'nvibrant' in start


def old_nvibrant():
    """Autostart entries made by hand that run nvibrant, directly or in a small script."""
    found = []
    for entry in sorted(AUTOSTART.glob('*.desktop')):
        if entry.name != 'callas-nvibrant.desktop' and any(map(runs_nvibrant, desktop_words(entry))):
            found.append(entry)
    return found


def retire_old_nvibrant():
    """A second autostart would undo the level chosen here; keep a copy of it."""
    for entry in old_nvibrant():
        write(STATE / 'nvibrant-anterior' / entry.name, entry.read_bytes())
        entry.unlink()
        print(f'A inicialização antiga ({entry.name}) foi substituída. Cópia em {STATE / "nvibrant-anterior"}.')


def install_nvibrant(platform):
    if not NVIDIA.exists():
        raise RuntimeError('O Digital Vibrance precisa de uma placa NVIDIA com o driver oficial.')
    print('==> Preparando o NVIBRANT', flush=True)
    if platform.get('family') == 'arch':
        install_package(NVIBRANT_PACKAGE, platform)
    else:
        install_nvibrant_copy()
    set_nvibrant(nvibrant_level())
    print('Digital Vibrance ativado. Ele volta sozinho a cada início; ajuste a intensidade em Configurar.')


def system_python():
    return '/usr/bin/python3' if Path('/usr/bin/python3').is_file() else 'python3'


def install_nvibrant_copy():
    environment = {key: value for key, value in os.environ.items() if key not in ('PYTHONHOME', 'PYTHONPATH')}
    try:
        run([system_python(), '-m', 'venv', str(NVIBRANT / 'venv')], env=environment)
    except RuntimeError:
        raise RuntimeError('Falta o módulo venv do Python (pacote python3-venv no Debian e no Ubuntu).') from None
    run([str(NVIBRANT / 'venv/bin/python'), '-m', 'pip', 'install', '--disable-pip-version-check', '--no-input',
         '--upgrade', 'nvibrant'], env=environment)


def remove_nvibrant():
    if program := nvibrant_program():
        query([str(program), *['0'] * 6], optional=True)
    if shutil.which('pacman') and query(['pacman', '-Q', NVIBRANT_PACKAGE], optional=True):
        remove_package(NVIBRANT_PACKAGE)
    retire_old_nvibrant()
    # Callas OS would add this script to the session again.
    script = HOME / '.local/bin/DigitalVibrance.sh'
    if script.is_file() and runs_nvibrant(str(script)):
        write(STATE / 'DigitalVibrance-anterior.sh', script.read_bytes(), 0o755)
        script.unlink()
    (AUTOSTART / 'callas-nvibrant.desktop').unlink(missing_ok=True)
    shutil.rmtree(NVIBRANT, ignore_errors=True)
    print('Digital Vibrance removido. As cores voltaram ao padrão.')


# --- Smart Video Wallpaper -------------------------------------------------

def video_folder():
    for base in (DATA, Path('/usr/local/share'), Path('/usr/share')):
        folder = base / 'plasma/wallpapers' / VIDEO
        if (folder / 'metadata.json').is_file():
            return folder
    return None


def compile_catalog(messages):
    """Write a gettext .mo from {msgid bytes: msgstr bytes}."""
    import struct
    entries = sorted(messages.items())
    offset = 28 + 16 * len(entries)
    ids = texts = b''
    id_table, text_table = [], []
    for key, _ in entries:
        id_table += [len(key), offset + len(ids)]
        ids += key + b'\0'
    for _, value in entries:
        text_table += [len(value), offset + len(ids) + len(texts)]
        texts += value + b'\0'
    header = struct.pack('<7I', 0x950412de, 0, len(entries), 28, 28 + 8 * len(entries), 0, offset)
    return header + struct.pack(f'<{4 * len(entries)}I', *id_table, *text_table) + ids + texts


def read_catalog(path):
    """Read the raw entries of a gettext .mo, keeping contexts and plurals."""
    import struct
    data = path.read_bytes()
    order = '<' if data[:4] == b'\xde\x12\x04\x95' else '>'
    count, ids, texts = struct.unpack_from(order + '3I', data, 8)
    result = {}
    for index in range(count):
        size, start = struct.unpack_from(order + '2I', data, ids + 8 * index)
        length, begin = struct.unpack_from(order + '2I', data, texts + 8 * index)
        result[data[start:start + size]] = data[begin:begin + length]
    return result


def parse_po(text):
    """Entries of the small .po shipped with the Central."""
    result = {}
    for block in text.split('\n\n'):
        fields, current = {}, None
        for line in block.splitlines():
            if line.startswith('#') or not line.strip():
                continue
            match = re.match(r'(msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)\s+(".*")$', line)
            if match:
                current = match[1]
                fields[current] = ast.literal_eval(match[2])
            elif line.startswith('"') and current:
                fields[current] += ast.literal_eval(line)
        if 'msgid' not in fields:
            continue
        key = fields['msgid']
        if 'msgctxt' in fields:
            key = fields['msgctxt'] + '\x04' + key
        if 'msgid_plural' in fields:
            key += '\0' + fields['msgid_plural']
        values = [value for name, value in sorted(fields.items()) if name.startswith('msgstr')]
        result[key.encode()] = '\0'.join(values).encode()
    return result


def translate_video(folder):
    """Fill the gaps of the official Brazilian translation with ours."""
    target = folder / 'contents/locale/pt_BR/LC_MESSAGES' / (VIDEO_DOMAIN + '.mo')
    messages = read_catalog(target) if target.is_file() else {}
    header = messages.get(b'')
    messages.update(parse_po((HERE / 'smart-video-pt_BR.po').read_text(encoding='utf-8')))
    if header:
        messages[b''] = header
    data = compile_catalog(messages)
    if target.is_file() and target.read_bytes() == data:
        return False
    write(target, data)
    with open(target, 'rb') as stream:
        gettext.GNUTranslations(stream)
    return True


# The plugin only pauses for one maximized or full-screen window. Side by side windows that hide the
# same monitor must count as well: this adds the area they cover together to its own window check.
VIDEO_COVERED = r'''
    // Callas OS: windows that hide this monitor together count as a maximized one.
    readonly property var desktopItem: main.parent
    readonly property var freeArea: desktopItem?.availableScreenRect ?? null
    onFreeAreaChanged: Qt.callLater(root.update)

    function screenCovered() {
        const screen = root.screenGeometry;
        if (!screen || !(screen.width > 0 && screen.height > 0))
            return false;
        // The free area leaves the panels out and is relative to the monitor.
        const free = root.freeArea;
        const area = free && free.width > 0 && free.height > 0 ? free : Qt.rect(0, 0, screen.width, screen.height);
        // X11 gives the windows in real pixels, even with the screen scaled.
        const scale = Qt.platform.pluginName === "xcb" ? Screen.devicePixelRatio || 1 : 1;
        const windows = [], edges = [];
        for (let i = 0; i < tasksModel.count; i++) {
            const task = tasksModel.index(i, 0);
            if (!tasksModel.data(task, isWindow) || tasksModel.data(task, isMinimized))
                continue;
            const box = tasksModel.data(task, abstractTasksModel.Geometry);
            if (!box)
                continue;
            const x = (box.x - screen.x) / scale, y = (box.y - screen.y) / scale;
            const left = Math.max(x, area.x), right = Math.min(x + box.width / scale, area.x + area.width);
            const top = Math.max(y, area.y), bottom = Math.min(y + box.height / scale, area.y + area.height);
            if (right > left && bottom > top) {
                windows.push({ left, right, top, bottom });
                edges.push(left, right);
            }
        }
        // Add up vertical strips, so overlapping windows are counted once.
        edges.sort((a, b) => a - b);
        windows.sort((a, b) => a.top - b.top);
        let covered = 0;
        for (let i = 1; i < edges.length; i++) {
            const width = edges[i] - edges[i - 1];
            if (width <= 0)
                continue;
            let height = 0, reached = -Infinity;
            for (const item of windows) {
                if (item.left >= edges[i] || item.right <= edges[i - 1])
                    continue;
                height += Math.max(0, item.bottom - Math.max(item.top, reached));
                reached = Math.max(reached, item.bottom);
            }
            covered += width * height;
        }
        // The thin gaps that window managers leave between windows do not count.
        return covered >= 0.95 * area.width * area.height;
    }

    function updateWindowsInfo() {'''
VIDEO_CHANGES = (('\n    function updateWindowsInfo() {', VIDEO_COVERED),
                 ('\n        maximizedExists = _maximizedExists;',
                  '\n        maximizedExists = _maximizedExists || screenCovered();'))


def cover_video(folder):
    """Teach the plugin to pause under side by side windows. A plugin that changed too much stays as it came."""
    target = folder / 'contents/ui/TasksModel.qml'
    try:
        text = target.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return False
    if 'screenCovered' in text or any(text.count(old) != 1 for old, _ in VIDEO_CHANGES):
        return False
    for old, new in VIDEO_CHANGES:
        text = text.replace(old, new)
    write(target, text)
    return True


def renew_video():
    """After an update of the Central, or of the plugin by the KDE Store, the installed copy receives our changes."""
    folder = video_folder()
    if folder is None or not folder.is_relative_to(DATA) or not cover_video(folder):
        return
    translate_video(folder)
    if any(item['active'] for item in video_lists()):
        restart_plasma()  # Plasma keeps the old code in memory.


def store_file(item):
    """Link and MD5 (the only checksum the KDE Store gives) of the current package."""
    data = item.get('data')
    data = data[0] if isinstance(data, list) and data else data
    if not isinstance(data, dict) or str(data.get('id')) != '2139746':
        raise RuntimeError('A KDE Store não respondeu como esperado. Tente de novo mais tarde.')
    files = [(data.get(f'download_version{n}') == data.get('version'), data[f'downloadlink{n}'], data[f'downloadmd5sum{n}'])
             for n in range(1, 100) if str(data.get(f'downloadname{n}', '')).endswith('.tar.gz')
             and data.get(f'downloadlink{n}') and data.get(f'downloadmd5sum{n}')]
    if not files:
        raise RuntimeError('A KDE Store não tem um pacote verificável do Smart Video. Nada foi alterado.')
    return str(data.get('version', '')), *max(files, key=lambda file: file[0])[1:]


def published_video():
    """Version, link and checksum of the package the KDE Store offers now."""
    with tempfile.TemporaryDirectory(prefix='callas-video-') as scratch:
        item = Path(scratch) / 'item.json'
        download(VIDEO_STORE, item, 4 * 1024 * 1024)
        return store_file(read_json(item, {}))


def install_video():
    folder = video_folder()
    if folder and not folder.is_relative_to(DATA):
        raise RuntimeError('O Smart Video veio com o sistema e é atualizado junto com ele.')
    print('==> Consultando a KDE Store', flush=True)
    version, link, checksum = published_video()
    with tempfile.TemporaryDirectory(prefix='callas-video-') as scratch:
        scratch = Path(scratch)
        print(f'==> Baixando o Smart Video Wallpaper {version} da KDE Store', flush=True)
        if download(link, scratch / 'video.tar.gz', algorithm='md5') != checksum:
            raise RuntimeError('O pacote baixado não confere com o da KDE Store. Nada foi alterado.')
        extract(scratch / 'video.tar.gz', scratch / 'novo')
        metadata = next((scratch / 'novo').rglob('metadata.json'), None)
        if metadata is None or read_json(metadata, {}).get('KPlugin', {}).get('Id') != VIDEO:
            raise RuntimeError('O pacote do Smart Video mudou de estrutura. Nada foi alterado.')
        print('==> Aplicando a tradução para português', flush=True)
        translate_video(metadata.parent)
        if not cover_video(metadata.parent):
            print('Esta versão do Smart Video mudou: a pausa com janelas lado a lado ficou de fora.', flush=True)
        replace_folder(metadata.parent, DATA / 'plasma/wallpapers' / VIDEO)
    if not (STATE / 'videos-separados').exists():
        try:
            sync_automatic(True)
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            print(f'Ative a lista única de vídeos em Configurar. {error}')
    if folder:
        restart_plasma()
    print('Smart Video Wallpaper instalado em português. '
          'Escolha-o em Configurar área de trabalho → Tipo de papel de parede.')


def remove_video():
    folder = video_folder()
    if folder is None or not folder.is_relative_to(DATA):
        raise RuntimeError('O Smart Video não foi instalado neste perfil.')
    if any(item['active'] for item in video_lists()):
        raise RuntimeError('O Smart Video está em uso. Escolha outro papel de parede em todos os monitores e tente de novo.')
    sync_automatic(False)
    (STATE / 'videos-separados').unlink(missing_ok=True)
    shutil.rmtree(folder)
    print('Smart Video Wallpaper removido. Seus vídeos foram preservados.')


VIDEO_READ = '''(function(){
var ds=desktopsForActivity(currentActivity()),names=%s,out=[];
for(var i=0;i<ds.length;++i){var d=ds[i];if(d.screen<0)continue;
 d.currentConfigGroup=["Wallpaper",%s,"General"];
 var name="";for(var n=0;n<names.length;++n)if(screenForConnector(names[n])===d.screen)name=names[n];
 out.push({id:d.id,screen:d.screen,name:name,active:d.wallpaperPlugin===%s,urls:String(d.readConfig("VideoUrls","[]"))});}
print("CALLAS_OK:"+JSON.stringify(out));})();'''

VIDEO_WRITE = '''(function(){
var changes=%s,done=[];
for(var i=0;i<changes.length;++i){var c=changes[i],d=desktopById(c.id);if(!d)continue;
 if(c.activate)d.wallpaperPlugin=%s;
 d.currentConfigGroup=["Wallpaper",%s,"General"];d.writeConfig("VideoUrls",c.urls);d.reloadConfig();done.push(c.id);}
print("CALLAS_OK:"+JSON.stringify(done));})();'''


def output_names():
    try:
        return [item['name'] for item in outputs()]
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError):
        return []


def video_lists():
    plugin = json.dumps(VIDEO)
    result = plasma(VIDEO_READ % (json.dumps(output_names()), plugin, plugin))
    for item in result:
        try:
            videos = json.loads(item.pop('urls') or '[]')
        except ValueError:
            videos = []
        item['videos'] = [video for video in videos if isinstance(video, dict) and isinstance(video.get('filename'), str)] \
            if isinstance(videos, list) else []
    return sorted(result, key=lambda item: item['screen'])


def write_videos(changes):
    if changes:
        plugin = json.dumps(VIDEO)
        payload = [dict(id=key, urls=json.dumps(videos, ensure_ascii=False, separators=(',', ':')), activate=activate)
                   for key, videos, activate in changes]
        done = plasma(VIDEO_WRITE % (json.dumps(payload), plugin, plugin))
        if len(done) != len(changes):
            raise RuntimeError('Um monitor foi desconectado durante a cópia.')


def copy_videos(source):
    lists = video_lists()
    origin = next((item for item in lists if str(item['id']) == source), None)
    if origin is None:
        raise ValueError('Monitor desconectado. Atualize a lista.')
    if not origin['videos']:
        raise ValueError('Esse monitor ainda não tem vídeos na lista.')
    others = [item for item in lists if item is not origin]
    if not others:
        raise ValueError('Só há um monitor ligado.')
    write(STATE / 'videos-anteriores.json', json.dumps(lists, ensure_ascii=False))
    write_videos([(item['id'], origin['videos'], True) for item in others])
    remember_videos(video_lists())
    print(f'Lista com {len(origin["videos"])} vídeo(s) copiada para {len(others)} monitor(es).')


def merge_videos(lists, seen, monitors=()):
    """Offer each new video to every monitor, switched off, without undoing removals.

    A monitor connected for the first time receives the whole list.
    """
    fresh, every = {}, {}
    for item in lists:
        for video in item['videos']:
            every.setdefault(video['filename'], video)
            if video['filename'] not in seen:
                fresh.setdefault(video['filename'], video)
    changes = []
    for item in lists:
        own = {video['filename'] for video in item['videos']}
        missing = [dict(video, enabled=False) for name, video in (fresh if item['id'] in monitors else every).items()
                   if name not in own]
        if missing:
            changes.append((item['id'], item['videos'] + missing, False))
    return changes


def remember_videos(lists):
    # Monitors unplugged now stay known, so their removals are respected later.
    monitors = {*known_videos()[1], *(item['id'] for item in lists)}
    write(STATE / 'videos.json', json.dumps(dict(
        videos=sorted({video['filename'] for item in lists for video in item['videos']}),
        monitors=sorted(monitors)), ensure_ascii=False))


def known_videos():
    saved = read_json(STATE / 'videos.json', {})
    saved = saved if isinstance(saved, dict) else {}
    return set(saved.get('videos', ())), set(saved.get('monitors', ()))


def sync_videos():
    lists = video_lists()
    changes = merge_videos(lists, *known_videos())
    write_videos(changes)
    remember_videos(video_lists() if changes else lists)
    print('Listas de vídeos conferidas.' if not changes else f'Vídeos novos adicionados em {len(changes)} monitor(es).')


def sync_enabled():
    return (UNITS / 'callas-video-sync.path').is_file()


def sync_automatic(enabled):
    path, service = UNITS / 'callas-video-sync.path', UNITS / 'callas-video-sync.service'
    if not enabled:
        if path.exists():
            query(['systemctl', '--user', 'disable', '--now', path.name], optional=True)
        for unit in (path, service):
            unit.unlink(missing_ok=True)
        query(['systemctl', '--user', 'daemon-reload'], optional=True)
        write(STATE / 'videos-separados', '')
        print('As listas de vídeos voltaram a ser separadas por monitor.')
        return
    sync_videos()
    watched = CONFIG / 'plasma-org.kde.plasma.desktop-appletsrc'
    # Plasma saves in bursts: wait for it to settle and handle the burst once.
    write(service, '[Unit]\nDescription=Vídeos de papel de parede em todos os monitores (Callas OS)\n'
                   'StartLimitIntervalSec=0\n\n[Service]\nType=oneshot\nExecStartPre=/usr/bin/sleep 2\n'
                   f'ExecStart=/usr/bin/python3 "{Path(__file__).resolve()}" --videos-sync\n')
    write(path, '[Unit]\nDescription=Observa a lista de vídeos do papel de parede (Callas OS)\n\n'
                f'[Path]\nPathChanged={str(watched).replace("%", "%%")}\n\n[Install]\nWantedBy=default.target\n')
    try:
        run(['systemctl', '--user', 'daemon-reload'])
        run(['systemctl', '--user', 'enable', '--now', path.name])
    except RuntimeError:
        path.unlink()
        service.unlink()
        raise
    (STATE / 'videos-separados').unlink(missing_ok=True)
    print('Pronto: um vídeo novo em um monitor passa a aparecer na lista dos outros.')


# --- Rise Mode -------------------------------------------------------------

def rise_connected():
    try:
        return any(':AA88:8666.' in device.name.upper() for device in Path('/sys/bus/hid/devices').iterdir())
    except OSError:
        return False


def rise_build(source, platform):
    if platform.get('native'):
        enter = []
        # The helper keeps kernel and NVIDIA out of the transaction; rustup may already provide cargo.
        run(['sudo', '-A', '--', '/usr/local/libexec/callas-native', '--install', 'gcc', 'pkgconf', 'hidapi',
             *([] if shutil.which('cargo') else ['rust'])])
    elif shutil.which('distrobox'):
        release = re.search(r'(?m)^VERSION_ID="?(\d+)', Path('/etc/os-release').read_text())
        version = release[1] if release and platform.get('family') == 'fedora' else 'latest'
        names = [line.split('|')[1].strip() for line in query(['distrobox', 'list'], optional=True).splitlines()
                 if line.count('|') > 1]
        if RISE_CONTAINER not in names:
            print('==> Criando o ambiente de compilação (cerca de 2 GB na primeira vez)', flush=True)
            run(['distrobox', 'create', '--yes', '--name', RISE_CONTAINER,
                 '--image', 'registry.fedoraproject.org/fedora-toolbox:' + version])
        enter = ['distrobox', 'enter', RISE_CONTAINER, '--']
        run([*enter, 'sudo', 'dnf', 'install', '-y', 'rust', 'cargo', 'gcc', 'make', 'pkgconf-pkg-config',
             'systemd-devel', 'hidapi-devel'])
    else:
        enter = []
        packages = {
            'pacman': ['pacman', '-S', '--needed', '--noconfirm', 'rust', 'gcc', 'pkgconf', 'hidapi'],
            'dnf': ['dnf', 'install', '-y', 'rust', 'cargo', 'gcc', 'pkgconf-pkg-config', 'systemd-devel', 'hidapi-devel'],
            'apt': ['apt-get', 'install', '-y', 'cargo', 'gcc', 'pkg-config', 'libudev-dev', 'libhidapi-dev'],
            'zypper': ['zypper', '--non-interactive', 'install', 'cargo', 'gcc', 'pkgconf', 'systemd-devel', 'libhidapi-devel'],
        }.get(platform.get('manager'))
        if not packages:
            raise RuntimeError('Instale o Distrobox para compilar o driver neste sistema.')
        run(['sudo', '-A', '--', *packages])
    print('==> Compilando o driver', flush=True)
    run([*enter, 'cargo', 'build', '--release', '--locked', '--manifest-path', str(source / 'Cargo.toml')])


def install_rise(platform):
    if not shutil.which('git'):
        raise RuntimeError('O git não está disponível neste sistema.')
    cache = Path(os.environ.get('XDG_CACHE_HOME') or HOME / '.cache')
    cache.mkdir(parents=True, exist_ok=True)
    # The build container shares the home folder, not /tmp of every system.
    with tempfile.TemporaryDirectory(prefix='callas-risemode-', dir=cache) as scratch:
        source = Path(scratch) / 'risemode-driver'
        print('==> Baixando o driver de evozniak/risemode-driver', flush=True)
        run(['git', '-c', 'advice.detachedHead=false', 'clone', '--quiet', '--depth', '1', '--branch', RISE_TAG,
             RISE_REPO, str(source)])
        rise_build(source, platform)
        built = source / 'target/release/risemode-driver'
        if 'not found' in query(['ldd', str(built)]):
            raise RuntimeError('Faltam bibliotecas no sistema para o driver do Rise Mode.')
        write(RISE_BINARY, built.read_bytes(), 0o755)
    if not RISE_RULE.is_file() and not RISE_OLD_RULE.is_file():
        print('==> Liberando o acesso ao display' + password(' (pede a senha)'), flush=True)
        root('--root-risemode', 'on')
    write(RISE_UNIT, '[Unit]\nDescription=RiseMode Driver (temperatura da CPU no display do water cooler)\n\n'
                     f'[Service]\nExecStart="{RISE_BINARY}"\nRestart=always\nRestartSec=3\n\n'
                     '[Install]\nWantedBy=default.target\n')
    write(STATE / 'risemode.json', json.dumps(RISE_TAG.removeprefix('v')))
    run(['systemctl', '--user', 'daemon-reload'])
    run(['systemctl', '--user', 'enable', RISE_UNIT.name])
    run(['systemctl', '--user', 'restart', RISE_UNIT.name])
    print('Rise Mode instalado. Se o display não responder, reconecte o USB do cooler.')


def remove_rise():
    query(['systemctl', '--user', 'disable', '--now', RISE_UNIT.name], optional=True)
    if RISE_RULE.is_file():
        root('--root-risemode', 'off')
    for path in (RISE_UNIT, RISE_BINARY, STATE / 'risemode.json'):
        path.unlink(missing_ok=True)
    query(['systemctl', '--user', 'daemon-reload'], optional=True)
    print('Rise Mode removido.')


# --- Ventoy (pacote do AUR ou .tar.gz oficial) ------------------------------

def ventoy_package():
    """(name, version) of the pacman package, whoever installed it."""
    if shutil.which('pacman'):
        for name in VENTOY_PACKAGES:
            words = query(['pacman', '-Q', '--', name], optional=True).split()
            if len(words) >= 2:
                return words[0], words[1].rsplit('-', 1)[0]
    return None


def ventoy_version():
    try:
        return (VENTOY / 'ventoy/version').read_text(encoding='utf-8').strip()
    except (OSError, UnicodeError):
        return ''


def ventoy_running():
    """Whether a Ventoy window or script is open: it may be writing to a USB drive."""
    for process in Path('/proc').iterdir():
        if process.name.isdecimal():
            try:
                words = (process / 'cmdline').read_bytes().split(b'\0')[:2]
            except OSError:
                continue
            if any(word.rsplit(b'/', 1)[-1].startswith((b'Ventoy2Disk', b'VentoyGUI', b'VentoyWorker')) for word in words):
                return True
    return False


def ventoy_closed():
    if ventoy_running():
        raise RuntimeError('O Ventoy está aberto. Espere ele terminar, feche a janela e tente de novo.')


def published_ventoy():
    """(version, link, SHA-256) of the newest official release for Linux."""
    def read(url):
        request = urllib.request.Request(url, headers={'User-Agent': 'CallasOS-Central'})
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read(4 * 1024 * 1024)
    try:
        release = json.loads(read(VENTOY_RELEASE))
    except urllib.error.HTTPError as error:
        if error.code not in (403, 429):
            raise
        # The API answers 60 queries per hour for a whole house. The release page has no such limit,
        # and its notes list the same SHA-256.
        found = re.search(r'\b([0-9a-f]{64})(?:\s|&nbsp;|<[^<>]*>)+ventoy-(\d+(?:\.\d+)+)-linux\.tar\.gz',
                          read(VENTOY_PAGE).decode('utf-8', 'replace'))
        if not found:
            raise RuntimeError('O GitHub limitou as consultas da sua internet. Nada foi alterado. '
                               'Tente de novo em até uma hora.') from error
        return found[2], f'{VENTOY_FILES}v{found[2]}/ventoy-{found[2]}-linux.tar.gz', found[1]
    for item in release.get('assets') or ():
        name = re.fullmatch(r'ventoy-(\d+(?:\.\d+)+)-linux\.tar\.gz', item.get('name') or '')
        digest = re.fullmatch(r'sha256:([0-9a-f]{64})', item.get('digest') or '')
        link = item.get('browser_download_url') or ''
        if name and digest and link.startswith(VENTOY_FILES):
            return name[1], link, digest[1]
    raise RuntimeError('A página oficial do Ventoy mudou. Nada foi alterado.')


def install_ventoy(platform):
    ventoy_closed()
    if platform.get('family') == 'arch':
        package = ventoy_package()
        if platform.get('native') and not dependency_present('gtk3'):
            run(['sudo', '-A', '--', '/usr/local/libexec/callas-native', '--install', 'gtk3'])
        install_package(package[0] if package else VENTOY_PACKAGES[0], platform)
        if not all((VENTOY_AUR / name).exists() for name in ('Ventoy2Disk.ini', 'ventoy_gui_type')):
            root('--root-ventoy', 'idioma')
    else:
        print('==> Consultando a página oficial do Ventoy', flush=True)
        version, link, digest = published_ventoy()
        if version != ventoy_version():
            with tempfile.TemporaryDirectory(prefix='callas-ventoy-') as scratch:
                archive = Path(scratch) / 'ventoy.tar.gz'
                print(f'==> Baixando o Ventoy {version}', flush=True)
                if download(link, archive, 100 * 1024 * 1024) != digest:
                    raise RuntimeError('O download do Ventoy veio incompleto ou alterado. Tente de novo.')
                print('==> Instalando no sistema (pede a senha)', flush=True)
                root('--root-ventoy', 'instalar', str(archive), digest)
        write(VENTOY_ENTRY,
              '[Desktop Entry]\nType=Application\nName=Ventoy\nGenericName=Pendrive de instalação\n'
              'Comment=Cria pendrives que iniciam várias ISOs\n'
              f'Exec={VENTOY}/VentoyGUI.x86_64 --gtk3\nIcon={VENTOY}/WebUI/static/img/VentoyLogo.png\n'
              'Terminal=false\nStartupWMClass=Ventoy2Disk.gtk3\nCategories=System;Utility;\n'
              'Keywords=ventoy;pendrive;usb;iso;boot;\n')
        refresh_menu()
    print('Ventoy instalado. Ele está no menu do sistema e pede a senha ao abrir.')


def remove_ventoy():
    ventoy_closed()
    if package := ventoy_package():
        remove_package(package[0])
    if VENTOY.exists():
        root('--root-ventoy', 'remover')
    VENTOY_ENTRY.unlink(missing_ok=True)
    refresh_menu()
    print('Ventoy removido. Os pendrives já preparados continuam funcionando.')


def prepare_ventoy():
    """Portuguese and the GTK window for the AUR package, keeping what the person already chose.

    On Plasma, Ventoy picks its Qt 5 window by itself. Plasma 6 has no Qt 5, so it asked for the password
    and closed without opening anything."""
    if not VENTOY_AUR.is_dir():
        return
    settings = VENTOY_AUR / 'Ventoy2Disk.ini'
    if not settings.exists():
        write(settings, VENTOY_LANGUAGE)
    window = VENTOY_AUR / 'ventoy_gui_type'
    if not window.exists() and any(VENTOY_AUR.glob('tool/*/Ventoy2Disk.gtk3')):
        write(window, 'gtk3\n')


def root_ventoy(action, archive='', digest=''):
    ventoy_closed()
    os.umask(0o022)
    if action == 'idioma':
        prepare_ventoy()
        return
    if action == 'remover':
        shutil.rmtree(VENTOY)
        return
    with tempfile.TemporaryDirectory(prefix='callas-ventoy-') as scratch:
        # Checked again on a copy that only root can change.
        copy, new = Path(scratch) / 'ventoy.tar.gz', Path(scratch) / 'novo'
        shutil.copyfile(archive, copy)
        if hashlib.sha256(copy.read_bytes()).hexdigest() != digest:
            raise RuntimeError('O pacote do Ventoy não confere. Nada foi alterado.')
        extract(copy, new)
        source = next((folder for folder in new.iterdir() if (folder / 'VentoyGUI.x86_64').is_file()), None)
        if source is None or not all((source / name).is_file() for name in (
                'ventoy/version', 'boot/boot.img', 'tool/x86_64/Ventoy2Disk.gtk3', 'WebUI/static/img/VentoyLogo.png')):
            raise RuntimeError('O pacote do Ventoy mudou de estrutura. Nada foi alterado.')
        settings = VENTOY / 'Ventoy2Disk.ini'
        write(source / settings.name, settings.read_bytes() if settings.is_file() else VENTOY_LANGUAGE)
        replace_folder(source, VENTOY)
    if shutil.which('restorecon'):
        query(['restorecon', '-R', str(VENTOY)], optional=True)


# --- Callas Periféricos ----------------------------------------------------

def has_qt(python):
    return bool(query([str(python), '-c', 'from PySide6 import QtNetwork, QtSvg, QtWidgets; print(1)'], optional=True))


def peripherals_version():
    try:
        text = (PERIPHERALS / 'app/callas_perifericos/__init__.py').read_text(encoding='utf-8')
    except OSError:
        return ''
    found = re.search(r"__version__ = '([^']+)'", text)
    return found[1] if found else ''


def peripherals_python(platform):
    """Python with Qt: the one of the system, or a private environment that no system update replaces."""
    if has_qt(system_python()):
        return system_python()
    if platform.get('family') == 'arch':
        install_package('pyside6', platform)
        if has_qt(system_python()):
            return system_python()
        raise RuntimeError('O PySide6 não funcionou neste sistema. Atualize o sistema e tente de novo.')
    venv = PERIPHERALS / 'venv'
    python = venv / 'bin/python'
    if not has_qt(python):
        print('==> Baixando o PySide6 (cerca de 100 MB)', flush=True)
        environment = {key: value for key, value in os.environ.items() if key not in ('PYTHONHOME', 'PYTHONPATH')}
        try:
            run([system_python(), '-m', 'venv', '--clear', str(venv)], env=environment)
        except RuntimeError:
            raise RuntimeError('Falta o módulo venv do Python (pacote python3-venv no Debian e no Ubuntu).') from None
        run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check', '--no-input', 'PySide6-Essentials'],
            env=environment)
        if not has_qt(python):
            raise RuntimeError('O PySide6 não funcionou neste sistema. Nada foi iniciado.')
    return str(python)


def peripherals_files(python):
    launcher = PERIPHERALS / 'callas-perifericos'
    return {
        launcher: (f'#!/bin/sh\nexport PYTHONPATH="{PERIPHERALS}/app"\nexec "{python}" -m callas_perifericos "$@"\n', 0o755),
        PERIPHERALS_ENTRY: ('[Desktop Entry]\nType=Application\nName=Callas Periféricos\n'
                            'Comment=Baterias, luzes, macros e ajustes do fone, mouse, teclado e controle\n'
                            f'Exec="{launcher}"\nIcon=callas-perifericos\nTerminal=false\nCategories=Settings;HardwareSettings;\n'
                            'Keywords=bateria;fone;mouse;teclado;controle;macro;rgb;\n', 0o644)}


def deploy_peripherals(python):
    launcher = PERIPHERALS / 'callas-perifericos'
    with tempfile.TemporaryDirectory(prefix='callas-perifericos-') as scratch:
        extract(PERIPHERALS_PACKAGE, Path(scratch))
        if launcher.is_file():
            query([str(launcher), '--sair'], optional=True)
        replace_folder(Path(scratch) / 'app', PERIPHERALS / 'app')
    for path, (text, mode) in peripherals_files(python).items():
        write(path, text, mode)
    write(PERIPHERALS_ICON, (PERIPHERALS / 'app/callas_perifericos/icones/callas-perifericos.svg').read_bytes())
    refresh_menu()


def install_peripherals(platform):
    if not PERIPHERALS_PACKAGE.is_file():
        raise RuntimeError('Atualize a Central para instalar o Callas Periféricos.')
    launcher, first = PERIPHERALS / 'callas-perifericos', not peripherals_version()
    deploy_peripherals(peripherals_python(platform))
    PERIPHERALS_REFUSED.unlink(missing_ok=True)
    if not peripherals_allowed():
        print('==> Liberando o acesso aos aparelhos' + password(' (pede a senha)'), flush=True)
        root('--root-perifericos', 'on')
    if first:
        query([str(launcher), '--iniciar-sozinho'])
    subprocess.Popen([str(launcher), '--bandeja'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, cwd=HOME)
    print('Callas Periféricos instalado. O ícone fica ao lado do relógio; clique com o botão direito para ver as baterias.')


def remove_peripherals():
    launcher = PERIPHERALS / 'callas-perifericos'
    if launcher.is_file():
        query([str(launcher), '--sair'], optional=True)
        # Autostart off, and Callas Baterias and Solaar start again if the app had turned them off.
        query([str(launcher), '--desfazer'])
    if PERIPHERALS_RULE.is_file() or QUIRKS_START in quirks_text():
        root('--root-perifericos', 'off')
    for path in (PERIPHERALS_ENTRY, PERIPHERALS_ICON):
        path.unlink(missing_ok=True)
    shutil.rmtree(PERIPHERALS, ignore_errors=True)
    write(PERIPHERALS_REFUSED, '')
    refresh_menu()
    print('Callas Periféricos removido. Suas macros continuam guardadas para uma nova instalação.')


def quirks_text():
    try:
        return QUIRKS.read_text(encoding='utf-8')
    except OSError:
        return ''


def peripherals_allowed():
    return (PERIPHERALS_RULE.is_file() and PERIPHERALS_RULE.read_text(encoding='utf-8') == PERIPHERALS_RULES
            and QUIRKS_BLOCK in quirks_text())


def set_quirks(on):
    """Only our block: the file is the one place libinput has for the person's own entries."""
    before = quirks_text()
    others = re.sub(f'{QUIRKS_START}.*?{QUIRKS_END}\n?', '', before, flags=re.S)
    if on:
        after = QUIRKS_BLOCK if not others.strip() else others.rstrip('\n') + '\n\n' + QUIRKS_BLOCK
    else:
        after = others.rstrip('\n') + '\n' if others.strip() else ''
    if after == before or (on and QUIRKS_BLOCK in before):
        return  # the date of the file tells the app whether the session already read it
    if after:
        write(QUIRKS, after)
        if shutil.which('restorecon'):
            query(['restorecon', str(QUIRKS)], optional=True)
    else:
        QUIRKS.unlink(missing_ok=True)


def root_wheel(on):
    """The virtual wheel of the phone control: the person at the computer may open uinput, as Steam's rule does."""
    if on:
        write(WHEEL_RULE, 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"\n')
        if shutil.which('restorecon'):
            query(['restorecon', str(WHEEL_RULE)], optional=True)
        query(['modprobe', 'uinput'], optional=True)
    else:
        WHEEL_RULE.unlink(missing_ok=True)
    query(['udevadm', 'control', '--reload-rules'])
    query(['udevadm', 'trigger', '--sysname-match=uinput'], optional=True)


def root_peripherals(action):
    set_quirks(action == 'on')
    if action == 'on':
        write(PERIPHERALS_RULE, PERIPHERALS_RULES)
        if shutil.which('restorecon'):
            query(['restorecon', str(PERIPHERALS_RULE)], optional=True)
    else:
        PERIPHERALS_RULE.unlink(missing_ok=True)
    query(['udevadm', 'control', '--reload-rules'])
    query(['udevadm', 'trigger', '--subsystem-match=hidraw'])


# --- Callas Periféricos on Callas OS: clean installation and Callas OS Update ---

def peripherals_current():
    """Whether the installed app is the one of this release, so that a running one is left alone."""
    private = PERIPHERALS / 'venv/bin/python'
    python = str(private) if private.is_file() else system_python()
    expected = {path: text.encode() for path, (text, _) in peripherals_files(python).items()}
    with tarfile.open(PERIPHERALS_PACKAGE, 'r:gz') as package:
        expected |= {PERIPHERALS / member.name: package.extractfile(member).read()
                     for member in package.getmembers() if member.isfile()}
    return PERIPHERALS_ICON.is_file() and all(
        path.is_file() and path.read_bytes() == data for path, data in expected.items())


def clear_panel():
    """Take the applet of Callas Baterias out of the panel. False when it is still there."""
    def ask(action):
        return query(['qdbus6', 'org.kde.plasmashell', '/PlasmaShell', 'org.kde.PlasmaShell.evaluateScript',
                      f'let left = 0; for (const p of panels()) for (const w of p.widgets()) '
                      f'if (w.type === "{BATTERIES_APPLET}") {{ left++; {action} }} print(left);'], timeout=10).strip()
    try:
        ask('w.remove();')
        for _ in range(5):  # Plasma takes it out after answering; a locked panel keeps it
            if ask('') == '0':
                return True
            time.sleep(0.5)
        return False
    except (OSError, RuntimeError, subprocess.SubprocessError):
        # Plasma is closed. Its file is only read here: while open, Plasma writes it with delay.
        return not PANEL.is_file() or BATTERIES_APPLET not in PANEL.read_text(encoding='utf-8', errors='replace')


def finish_panel():
    """First login after the change, when Plasma was closed during it."""
    for _ in range(30):
        if clear_panel():
            shutil.rmtree(DATA / 'plasma/plasmoids' / BATTERIES_APPLET, ignore_errors=True)
            PANEL_LATER.unlink(missing_ok=True)
            return
        time.sleep(2)


def forget_autostart(name):
    """Drop an autostart entry of a program that is gone, and the copy the app keeps to bring it back."""
    (CONFIG / 'autostart' / name).unlink(missing_ok=True)
    copies = STATE.parent / 'callas-perifericos/antigos'
    (copies / name).unlink(missing_ok=True)
    marker = copies / 'desligados'
    if marker.is_file():
        left = [item for item in marker.read_text(encoding='utf-8').split() if item != name]
        if left:
            write(marker, '\n'.join(left))
        else:
            marker.unlink()


def retire_batteries():
    if (UNITS / 'callas-baterias.service').is_file() or BATTERIES_SYSTEM[3].is_file():
        query(['systemctl', '--user', 'disable', '--now', 'callas-baterias.service'], optional=True)
    for path in (UNITS / 'callas-baterias.service', APPLICATIONS / 'callas-baterias.desktop',
                 HOME / '.local/bin/callas-baterias'):
        path.unlink(missing_ok=True)
    forget_autostart('callas-baterias.desktop')
    applet = DATA / 'plasma/plasmoids' / BATTERIES_APPLET
    if clear_panel():
        shutil.rmtree(applet, ignore_errors=True)
        PANEL_LATER.unlink(missing_ok=True)
        return
    # Plasma can only take out an applet it still finds, so one copy stays until the next login.
    if not applet.is_dir() and BATTERIES_SYSTEM[1].is_dir():
        shutil.copytree(BATTERIES_SYSTEM[1], applet)
    write(PANEL_LATER, '[Desktop Entry]\nType=Application\nName=Callas OS\nOnlyShowIn=KDE;\n'
                       f'Exec=/usr/bin/python3 {Path(__file__).resolve()} --limpar-painel\nTerminal=false\n')


def retire_solaar():
    """Close Solaar and drop the autostart Callas OS wrote. The package itself leaves through the catalogue."""
    user = str(os.getuid())
    query(['pkill', '-u', user, '-x', 'solaar'], optional=True)
    for _ in range(25):
        if not query(['pgrep', '-u', user, '-x', 'solaar'], optional=True):
            break
        time.sleep(0.2)
    entry = CONFIG / 'autostart/solaar.desktop'
    text = entry.read_text(encoding='utf-8', errors='replace') if entry.is_file() else ''
    if '--window=hide' in text or 'Substituído pelo Callas Periféricos' in text:
        forget_autostart(entry.name)


def open_in_tray(launcher):
    # What it opened, and the copy of itself it starts to restart, go on after it closes.
    query(['systemd-run', '--user', '--collect', '--quiet', '--property=KillMode=process', str(launcher), '--bandeja'], optional=True)


def provision_peripherals(solaar):
    """Run as the person, without a password or a window: files, autostart and the end of the old programs."""
    launcher, autostart = PERIPHERALS / 'callas-perifericos', CONFIG / 'autostart/callas-perifericos.desktop'
    old = CONFIG / 'autostart/callas-baterias.desktop'
    first = not peripherals_version()
    # Whoever had turned off the icon of Callas Baterias does not get a new one at login.
    unwanted = first and old.is_file() and 'Hidden=true' in old.read_text(encoding='utf-8', errors='replace')
    refused = first and PERIPHERALS_REFUSED.is_file()
    running = not first and bool(query(['pgrep', '-u', str(os.getuid()), '-f', '[-]m callas_perifericos'], optional=True))
    changed = not refused and not peripherals_current()
    if changed:
        if not has_qt(system_python()):
            raise RuntimeError('O PySide6 não funcionou neste sistema; os programas anteriores foram mantidos.')
        deploy_peripherals(system_python())
        if first and not unwanted:
            query([str(launcher), '--iniciar-sozinho'])
    retire_batteries()
    if solaar:
        retire_solaar()
    if refused:
        print('Callas Periféricos: removido por você; não foi reinstalado.')
        return
    session = re.search(r'^(WAYLAND_DISPLAY|DISPLAY)=', query(['systemctl', '--user', 'show-environment'], optional=True), re.M)
    # Whoever had it closed keeps it closed; only the first installation opens it.
    if changed and session and (running or first and autostart.is_file()):
        open_in_tray(launcher)
    print('Callas Periféricos ' + ('instalado.' if first else 'atualizado.' if changed else 'já está em dia.'))


def ultron_busy():
    """What shows from outside that closing it now would interrupt the person."""
    # ultron_call: changing the voice of the person; ultron_fala: talking in a call.
    if re.search('ultron_(call|fala)', query(['pactl', 'list', 'short', 'sinks'], optional=True)):
        return True
    # Speaking, listening to a call to copy a voice, or recording a voice (the usual listening is at 16000).
    if query(['pgrep', '-u', str(os.getuid()), '-f', 'client-name=Ultron .*(Falando|Ouvindo a call)|rate=24000 .*client-name=Ultron'], optional=True):
        return True
    # Programming keeps a copy of the project at the start and writes the result at the end; one job lasts up to 45 minutes.
    projects = ULTRON / 'Projetos'
    try:
        started = max((path.stat().st_mtime for path in (projects / '.copias').iterdir()), default=0)
        ended = (projects / '.ultron.json').stat().st_mtime if (projects / '.ultron.json').is_file() else 0
    except OSError:
        return False
    return started > ended and time.time() - started < 45 * 60


def tell_update(title, before, after, news=()):
    """A record of its own in the history of the Central, with what changed and, there, a button to open the program."""
    logger = Path('/usr/local/libexec/callas-logs')
    if not logger.is_file():
        logger = HERE / 'callas-logs.py'
    if not logger.is_file():
        return
    items = [f"• {item['titulo']}: {item['texto']}" for version in news for item in version['itens']]
    text = (f'Operação: Atualizar {title}\nResultado: concluída\nResumo: {title} foi da versão {before} para a {after}.\n'
            f'Versão anterior: {before}\nVersão nova: {after}\n' + (f"Feita por: {news[0]['por']}\n" if news else '') + '\nO que mudou:\n'
            + '\n'.join(items or ['• Versão nova: o que mudou está na atualização da Central, no filtro Central.']) + '\n')
    try:
        subprocess.run([sys.executable, str(logger), '--write', 'Aplicativos'], input=text.encode(), timeout=20,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass  # The program was updated; only its record is missing.


def canto_news(before):
    """What Central IA brought after this version; [] when the package does not tell."""
    number = lambda text: [int(n) for n in text.split('.')]
    try:
        news = json.loads((CANTO / 'novidades.json').read_text(encoding='utf-8'))
        return [version for version in news if number(version['versao']) > number(before)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def update_programs():
    """Programs of their own that the Central delivers: update the installed ones and restart only them."""
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'  # Callas OS Update runs this outside the session, and --sair starts Qt.

    def running(module):
        return bool(query(['pgrep', '-u', str(os.getuid()), '-f', '[-]m ' + module], optional=True))

    def swap(title, module, launcher, install, version):
        before = version()
        was_running = running(module)
        if was_running:
            query([str(launcher), '--sair'], optional=True)
            for _ in range(60):  # one still closing would take the new one for a second copy, and none would stay open
                if not running(module):
                    break
                time.sleep(.5)
            else:
                print(f'{title} não fechou: ele se atualiza quando for aberto de novo.', flush=True)
                return
        try:
            install()
        finally:  # a failed update does not leave it closed
            if was_running:
                open_in_tray(launcher)
        print(f'{title} atualizado.', flush=True)
        tell_update(title, before, version())

    def peripherals():
        if PERIPHERALS_PACKAGE.is_file() and peripherals_version() and not peripherals_current():
            swap('Callas Periféricos', 'callas_perifericos', PERIPHERALS / 'callas-perifericos',
                 lambda: deploy_peripherals(peripherals_python(host())), peripherals_version)

    def ultron():
        if not (ULTRON_PACKAGE.is_file() and ultron_version()) or ultron_version() == packaged_ultron():
            return
        if running('callas_ultron') and ultron_busy():
            print('Ultron ocupado: ele se atualiza pelo botão dele ou quando for aberto de novo.', flush=True)
            return
        # Without the platform it does not install system packages: this never asks for a password.
        swap('Ultron', 'callas_ultron', ULTRON_PROGRAM / 'ultron', lambda: install_ultron({}), ultron_version)

    def canto():
        # An open window keeps the old file until it closes, so nothing being answered is lost.
        if not (CANTO_PACKAGE.is_file() and canto_version()):
            return
        if canto_current():
            canto_menu()  # it updates its own program, never the name and the icon in the menu
        else:
            before = canto_version()
            install_canto()
            tell_update('Central IA', before, canto_version(), canto_news(before))

    for title, update in (('Callas Periféricos', peripherals), ('Ultron', ultron), ('Central IA', canto),
                          ('OpenCode e Hex', sync_opencode_lifecycle)):
        try:
            update()
        except Exception as error:  # none of them stops Callas OS Update
            print(f'Aviso: não consegui atualizar {title}: {error}', file=sys.stderr, flush=True)


def solaar_leaving():
    """The catalogue takes Solaar out once; a later installation by the person is left alone."""
    import runpy
    apps = runpy.run_path('/usr/local/libexec/callas-apps')
    return any(item['name'] == 'solaar' and item['action'] == 'remove' for item in apps['pending']('apps'))


def callas_os_profiles(user):
    """The person of the installation, plus the others that already use the app or had Callas Baterias for everybody."""
    before = BATTERIES_SYSTEM[0].is_dir()
    for account in pwd.getpwall():
        home = Path(account.pw_dir)
        if account.pw_name == user or (1000 <= account.pw_uid < 60000 and (
                (home / '.local/share/callas-perifericos/app').is_dir()
                or before and (home / '.config' / PANEL.name).is_file())):
            yield account


def root_callas_os(user):
    if pwd.getpwnam(user).pw_uid == 0:
        raise ValueError('Usuário normal necessário.')
    prepare_ventoy()  # repairs the one installed before this fix
    if not has_qt(system_python()):
        run(['/usr/local/libexec/callas-native', '--install', 'pyside6', 'qt6-svg'])
    leaving, profiles = solaar_leaving(), list(callas_os_profiles(user))
    for account in sorted(profiles, key=lambda item: item.pw_name != user):
        runtime = f'/run/user/{account.pw_uid}'
        session = [f'XDG_RUNTIME_DIR={runtime}', f'DBUS_SESSION_BUS_ADDRESS=unix:path={runtime}/bus'
                   ] if Path(runtime, 'bus').exists() else []
        command = ['runuser', '-u', account.pw_name, '--', 'env', '-i', 'PATH=/usr/bin:/bin', f'HOME={account.pw_dir}',
                   f'USER={account.pw_name}', f'LOGNAME={account.pw_name}', 'LANG=C.UTF-8', *session, '/usr/bin/python3',
                   str(Path(__file__).resolve()), '--callas-os', 'sem-solaar' if leaving else 'com-solaar']
        if subprocess.run(command, stdin=subprocess.DEVNULL, cwd='/').returncode:
            if account.pw_name == user:
                raise RuntimeError('Callas Periféricos não foi instalado; Callas Baterias e Solaar foram mantidos no sistema.')
            print(f'Aviso: não consegui preparar o Callas Periféricos para {account.pw_name}.', file=sys.stderr)
    homes = [Path(account.pw_dir) for account in profiles]
    if any((home / '.local/share/callas-perifericos/app').is_dir() for home in homes):
        write(PERIPHERALS_RULE, PERIPHERALS_RULES)
        set_quirks(True)
    old = list(BATTERIES_SYSTEM)
    if leaving or not Path('/usr/bin/solaar').exists():
        old += SOLAAR_SYSTEM
        if not any((folder / 'app' / SOLAAR_FLATPAK).is_dir()
                   for folder in (Path('/var/lib/flatpak'), *(home / '.local/share/flatpak' for home in homes))):
            old.append(SOLAAR_RULE)
    for path in old:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    if subprocess.run(['systemd-detect-virt', '--quiet', '--chroot']).returncode:  # not inside the installer
        query(['udevadm', 'control', '--reload-rules'], optional=True)
        query(['udevadm', 'trigger', '--subsystem-match=hidraw'], optional=True)


# --- catalogue -------------------------------------------------------------

# --- Relógio nos Jogos ------------------------------------------------------

CORNER_DEFAULT = {'canto': 'bottom-right', 'monitor': 'principal', 'tamanho': 'medio'}
CORNER_PLACES = ('top-left', 'top-right', 'bottom-left', 'bottom-right')
CORNER_SIZES = {'pequeno': .82, 'medio': 1, 'grande': 1.35}
CORNER_METADATA = {
    'KPackageStructure': 'KWin/Script', 'X-Plasma-API': 'declarativescript', 'X-Plasma-MainScript': 'ui/main.qml',
    'KPlugin': {'Id': CORNER, 'Name': 'Relógio nos Jogos (Central Callas OS)', 'License': 'MIT', 'Version': CORNER_VERSION,
                'Description': 'Hora e data na quina da tela, por cima de jogos e programas em tela cheia.'}}
# Windows that KWin itself draws stay above full screen programs, which no widget of Plasma can do.
CORNER_QML = r"""import QtQuick
import QtQml
import QtQuick.Window as Desktop
import org.kde.kwin

Item {
    id: root
    readonly property var choice: (__DATA__)
    readonly property bool atRight: choice.corner.indexOf("right") > 0
    readonly property bool atBottom: choice.corner.indexOf("bottom") === 0
    property var places: ({})
    property string hour: ""
    property string day: ""
    readonly property bool wanted: Object.keys(places).length > 0

    function tell() {
        const now = new Date()
        hour = String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0")
        day = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"][now.getDay()] + ", " + now.getDate() + " "
            + ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"][now.getMonth()]
    }

    function chosen() {
        const screens = Workspace.screenOrder, main = screens.slice(0, 1)
        if (choice.monitor === "todos") return screens
        if (choice.monitor === "principal") return main
        const one = screens.filter(o => String(o.name) === choice.monitor)
        return one.length ? one : main  // The chosen monitor may be turned off.
    }

    function covers(w, area, part) {
        const g = w.frameGeometry
        const width = Math.min(g.x + g.width, area.x + area.width) - Math.max(g.x, area.x)
        const height = Math.min(g.y + g.height, area.y + area.height) - Math.max(g.y, area.y)
        return width >= area.width * part && height >= area.height * part
    }

    // Where the clock goes on this screen, or null while the desktop is in sight.
    function spot(screen) {
        const whole = screen.geometry, free = Workspace.clientArea(Workspace.MaximizeArea, screen, Workspace.currentDesktop)
        const windows = Workspace.stackingOrder
        for (let i = windows.length - 1; i >= 0; --i) {
            const w = windows[i]
            if (!w || w.deleted || w.minimized || w.hidden || !w.normalWindow && !w.fullScreen || w.desktopWindow || w.dock
                || !String(w.resourceClass) || w.desktops.length && w.desktops.indexOf(Workspace.currentDesktop) < 0
                || w.activities.length && w.activities.indexOf(Workspace.currentActivity) < 0) continue
            if (covers(w, whole, .99)) return whole
            if (covers(w, free, .97)) return free
        }
        return null
    }

    function look() {
        const next = {}
        for (const screen of chosen()) {
            const area = spot(screen)
            if (area) next[String(screen.name)] = { x: area.x, y: area.y, width: area.width, height: area.height }
        }
        if (JSON.stringify(next) !== JSON.stringify(places)) { tell(); places = next }
    }

    function follow(w) {
        if (!w || !w.normalWindow && !w.fullScreen) return
        for (const change of [w.minimizedChanged, w.fullScreenChanged, w.frameGeometryChanged, w.outputChanged, w.desktopsChanged,
                              w.hiddenChanged, w.activitiesChanged])
            if (change) change.connect(function () { if (root) soon.start() })
    }

    // Many changes arrive together, as while a window is dragged: one look for all of them.
    Timer { id: soon; interval: 150; onTriggered: root.look() }
    // It only draws again when the text changes, once a minute; the short step is for a computer that slept.
    Timer { interval: 2000; repeat: true; running: root.wanted; onTriggered: root.tell() }

    Component.onCompleted: { tell(); Workspace.stackingOrder.forEach(follow); look() }
    Connections {
        target: Workspace
        function onWindowAdded(w) { root.follow(w); soon.start() }
        function onWindowRemoved() { soon.start() }
        function onWindowActivated() { soon.start() }
        function onCurrentDesktopChanged() { soon.start() }
        function onCurrentActivityChanged() { soon.start() }
        function onScreensChanged() { soon.start() }
        function onScreenOrderChanged() { soon.start() }
        function onVirtualScreenGeometryChanged() { soon.start() }
    }

    Instantiator {
        model: Workspace.screens
        delegate: Desktop.Window {
            id: view
            required property var modelData
            readonly property var area: root.places[String(modelData.name)] || null
            readonly property real unit: root.choice.size
            property bool broken: false
            property bool outputOnly: true  // KWin reads this one: the mouse goes through to the game.
            flags: Qt.BypassWindowManagerHint | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                   | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
            color: "transparent"
            title: "Relógio nos Jogos"
            width: Math.round(92 * unit)
            height: Math.round(48 * unit)
            x: area ? Math.round(root.atRight ? area.x + area.width - width : area.x) : 0
            y: area ? Math.round(root.atBottom ? area.y + area.height - height : area.y) : 0
            visible: area !== null && !broken
            // Without 3D acceleration an error that nobody handles closes KWin.
            onSceneGraphError: (error, message) => { broken = true; console.warn("Relógio nos Jogos:", message) }

            Item {
                anchors.fill: parent
                clip: true
                // The glass is bigger than the window: only the corner that faces the screen is seen round.
                Rectangle {
                    x: root.atRight ? 0 : -width / 2
                    y: root.atBottom ? 0 : -height / 2
                    width: view.width * 2
                    height: view.height * 2
                    radius: 24 * view.unit
                    border.color: Qt.rgba(1, 1, 1, .5)
                    border.width: 1
                    color: Qt.rgba(.05, .075, .115, .68)
                }
                Rectangle {
                    x: root.atRight ? 1 : -width / 2 - 1
                    y: root.atBottom ? 1 : -height / 2 - 1
                    width: view.width * 2 - 2
                    height: view.height * 2 - 2
                    radius: 23 * view.unit
                    readonly property real from: root.atBottom ? 0 : .5
                    gradient: Gradient {
                        GradientStop { position: 0; color: root.atBottom ? Qt.rgba(1, 1, 1, .26) : "transparent" }
                        GradientStop { position: root.atBottom ? .23 : .5; color: Qt.rgba(1, 1, 1, root.atBottom ? .06 : .26) }
                        GradientStop { position: root.atBottom ? .25 : .73; color: Qt.rgba(1, 1, 1, root.atBottom ? 0 : .06) }
                        GradientStop { position: root.atBottom ? .5 : .75; color: Qt.rgba(1, 1, 1, root.atBottom ? .1 : 0) }
                        GradientStop { position: 1; color: Qt.rgba(1, 1, 1, .1) }
                    }
                }
                Column {
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: (root.atRight ? 2.5 : -2.5) * view.unit
                    anchors.verticalCenterOffset: -1 * view.unit
                    spacing: -1 * view.unit
                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: root.hour
                        color: "white"
                        style: Text.Outline
                        styleColor: Qt.rgba(0, 0, 0, .35)
                        font { pixelSize: Math.round(23 * view.unit); weight: Font.Bold }
                        lineHeight: Math.round(25 * view.unit)
                        lineHeightMode: Text.FixedHeight
                    }
                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: root.day
                        color: "white"
                        font { pixelSize: Math.round(12 * view.unit); weight: Font.DemiBold }
                        lineHeight: Math.round(15 * view.unit)
                        lineHeightMode: Text.FixedHeight
                    }
                }
            }
        }
    }
}
"""


def kwin(method, *arguments):
    """One request to the scripts of KWin; the answer comes as text."""
    try:
        return query(['gdbus', 'call', '--session', '--dest', 'org.kde.KWin', '--object-path', '/Scripting',
                      '--method', 'org.kde.kwin.Scripting.' + method, *arguments]).strip()
    except (OSError, RuntimeError, subprocess.SubprocessError):
        raise RuntimeError('O KWin não respondeu. Abra a Central em uma sessão do KDE Plasma.') from None


def corner_choices():
    data = read_json(CORNER_CHOICES, {})
    data = {**CORNER_DEFAULT, **data} if isinstance(data, dict) else dict(CORNER_DEFAULT)
    if data['canto'] not in CORNER_PLACES:
        data['canto'] = CORNER_DEFAULT['canto']
    if data['tamanho'] not in CORNER_SIZES:
        data['tamanho'] = CORNER_DEFAULT['tamanho']
    if not isinstance(data['monitor'], str) or not data['monitor']:
        data['monitor'] = CORNER_DEFAULT['monitor']
    return {key: data[key] for key in CORNER_DEFAULT}


def corner_version():
    return str(read_json(CORNER_PACKAGE / 'metadata.json', {}).get('KPlugin', {}).get('Version', ''))


def corner_files():
    choice = corner_choices()
    data = {'corner': choice['canto'], 'monitor': choice['monitor'], 'size': CORNER_SIZES[choice['tamanho']]}
    return {'metadata.json': json.dumps(CORNER_METADATA, ensure_ascii=False, indent=1) + '\n',
            'contents/ui/main.qml': CORNER_QML.replace('__DATA__', json.dumps(data))}


def show_corner():
    """Write the clock with the current choices and show it in the open session."""
    kwin('isScriptLoaded', CORNER)  # Outside KDE nothing is written.
    files = corner_files()
    for name, text in files.items():
        write(CORNER_PACKAGE / name, text)
    query(['kwriteconfig6', '--file', 'kwinrc', '--group', 'Plugins', '--key', CORNER + 'Enabled', '--type', 'bool', 'true'])
    kwin('unloadScript', CORNER)
    # Qt keeps the files that it has read: each version is opened from a folder of its own.
    folder = STATE / 'relogio-jogos' / hashlib.sha256(''.join(files.values()).encode()).hexdigest()[:12]
    shutil.rmtree(folder.parent, ignore_errors=True)
    write(folder / 'main.qml', files['contents/ui/main.qml'])
    if '-1' in kwin('loadDeclarativeScript', str(folder / 'main.qml'), CORNER):
        raise RuntimeError('O KWin não carregou o relógio.')
    kwin('start')


def install_corner():
    first = not corner_version()
    show_corner()
    print('Relógio nos Jogos ligado. Ele aparece quando um jogo ou programa ocupar a tela.' if first else 'Relógio nos Jogos atualizado.')


def remove_corner():
    # Without the session it only stops at the next login, and that is enough.
    with contextlib.suppress(RuntimeError):
        kwin('unloadScript', CORNER)
    query(['kwriteconfig6', '--file', 'kwinrc', '--group', 'Plugins', '--key', CORNER + 'Enabled', '--delete', ''], optional=True)
    shutil.rmtree(CORNER_PACKAGE, ignore_errors=True)
    shutil.rmtree(STATE / 'relogio-jogos', ignore_errors=True)
    CORNER_CHOICES.unlink(missing_ok=True)
    print('Relógio nos Jogos desinstalado.')


def corner_state():
    try:
        screens = sorted(outputs(), key=lambda item: (item.get('pos', {}).get('x', 0), item.get('pos', {}).get('y', 0)))
        screens = [{'name': item['name'], 'main': item.get('priority') == 1} for item in screens]
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError):
        screens = []
    return {**corner_choices(), 'monitores': screens}


def set_corner(name, value):
    if not (re.fullmatch(r'[\w.:-]{1,64}', value) if name == 'monitor'
            else value in {'canto': CORNER_PLACES, 'tamanho': CORNER_SIZES}.get(name, ())):
        raise ValueError('Opção inválida.')
    if not corner_version():
        raise RuntimeError('Instale o Relógio nos Jogos primeiro.')
    before = corner_choices()
    write(CORNER_CHOICES, json.dumps({**before, name: value}, ensure_ascii=False) + '\n')
    try:
        show_corner()
    except (OSError, RuntimeError):
        write(CORNER_CHOICES, json.dumps(before, ensure_ascii=False) + '\n')
        raise


# --- Cursor RGB ------------------------------------------------------------

def cursor_in_use():
    return query(['kreadconfig6', '--file', 'kcminputrc', '--group', 'Mouse', '--key', 'cursorTheme',
                  '--default', 'breeze_cursors'], optional=True).strip()


def cursor_version():
    """Version in the profile; empty when it is not installed."""
    return str(read_json(CURSOR_FOLDER / 'callas.json', {}).get('versao', ''))


def packaged_cursor():
    with tarfile.open(CURSOR_PACKAGE, 'r:gz') as package:
        return str(json.load(package.extractfile('callas.json'))['versao'])


def set_cursor(name):
    if not shutil.which('plasma-apply-cursortheme'):
        raise RuntimeError('O Plasma deste sistema não tem o programa que troca o cursor (plasma-apply-cursortheme).')
    # It answers with success even when it could not change, so what counts is the configuration.
    output = query(['plasma-apply-cursortheme', name], optional=True)
    if cursor_in_use() != name:
        raise RuntimeError('O Plasma não trocou o cursor. ' + output.strip()[-300:])


def apply_cursor():
    if not cursor_version():
        raise RuntimeError('Instale o Cursor RGB primeiro.')
    before = cursor_in_use()
    if before != CURSOR:
        set_cursor(CURSOR)
        write(CURSOR_BEFORE, json.dumps(before) + '\n')
    print('Cursor RGB aplicado. Um programa que já estava aberto pode mostrar o cursor antigo até ser aberto de novo.')


def install_cursor():
    if not CURSOR_PACKAGE.is_file():
        raise RuntimeError('Atualize a Central para usar o Cursor RGB.')
    first, using = not cursor_version(), cursor_in_use() == CURSOR
    with tempfile.TemporaryDirectory(prefix='callas-cursor-') as scratch:
        folder = Path(scratch) / 'tema'
        extract(CURSOR_PACKAGE, folder)
        replace_folder(folder, CURSOR_FOLDER)
        # Links come after: the copy above would turn each one into a whole file.
        for other, name in json.loads((folder / 'callas.json').read_text(encoding='utf-8'))['apelidos'].items():
            (CURSOR_FOLDER / 'cursors' / other).symlink_to(name)
    if not os.path.lexists(CURSOR_LINK):  # ~/.icons may itself lead to the folder above.
        CURSOR_LINK.parent.mkdir(exist_ok=True)
        CURSOR_LINK.symlink_to(CURSOR_FOLDER)
    if using:  # Plasma ignores a request for the pointer already in use: leaving and coming back loads the new files.
        query(['plasma-apply-cursortheme', 'breeze_cursors'], optional=True)
        set_cursor(CURSOR)
    elif first:
        apply_cursor()
        return
    print('Cursor RGB atualizado.')


def remove_cursor():
    if cursor_in_use() == CURSOR:
        before = read_json(CURSOR_BEFORE, '')
        for name in dict.fromkeys((before if isinstance(before, str) else '', 'breeze_cursors')):
            if name and name != CURSOR:
                with contextlib.suppress(RuntimeError):
                    set_cursor(name)
                    break
        else:
            raise RuntimeError('Escolha outro cursor nas Configurações do Sistema antes de desinstalar.')
    if CURSOR_LINK.is_symlink():
        CURSOR_LINK.unlink()
    shutil.rmtree(CURSOR_FOLDER)
    CURSOR_BEFORE.unlink(missing_ok=True)
    print('Cursor RGB desinstalado. O cursor que você usava antes voltou.')


# --- Ultron ------------------------------------------------------------------

def ultron_text(version):
    found = re.search(r"^VERSION = '([^']+)'", version, re.M)
    return found[1] if found else ''


def ultron_version():
    for folder in (ULTRON_PROGRAM, ULTRON_OLD):
        try:
            return ultron_text((folder / 'app/callas_ultron/__init__.py').read_text(encoding='utf-8'))
        except OSError:
            continue
    return ''


def packaged_ultron():
    with tarfile.open(ULTRON_PACKAGE) as package:
        return ultron_text(package.extractfile('app/callas_ultron/__init__.py').read().decode())


def ultron_meter(folder):
    """The part of Ultron that measures its own downloads also measures its installation."""
    spec = importlib.util.spec_from_file_location('callas_ultron_baixados', folder / 'callas_ultron/baixados.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Download('instalar', 'Ultron', 0, lambda state: tell_download(state.done, state.total, state.speed), publish=False)


def measured(meter, size, argv, folders=None, **options):
    """Like run, telling how much of `size` has arrived."""
    print('$ ' + ' '.join(map(str, argv)), flush=True)
    meter.step('', size)
    result = meter.run(argv, folders, **options)
    if result.stdout.strip():
        print(result.stdout.strip(), flush=True)
    if result.returncode:
        raise RuntimeError(f'{Path(argv[0]).name} terminou com o código {result.returncode}.')


def ultron_python(requirements, meter):
    """Its own Python 3.12: a system update never leaves the voice libraries without a matching version."""
    venv, mark = ULTRON_PROGRAM / '.venv', ULTRON_PROGRAM / '.venv/callas-pronto'
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    if mark.is_file() and mark.read_text(encoding='utf-8') == digest and (venv / 'bin/python').exists():
        return
    environment = {key: value for key, value in os.environ.items() if key not in ('PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV')}
    print('==> Baixando o Ultron (cerca de 400 MB)', flush=True)
    with tempfile.TemporaryDirectory(prefix='.baixando-', dir=ULTRON_PROGRAM) as scratch:
        environment |= {'UV_CACHE_DIR': scratch + '/baixados', 'UV_PYTHON_INSTALL_DIR': str(ULTRON_PROGRAM / '.python'),
                        'UV_PYTHON_PREFERENCE': 'only-managed', 'UV_NO_CONFIG': '1', 'UV_NO_PROGRESS': '1'}
        try:
            run([system_python(), '-m', 'venv', scratch + '/uv'], env=environment)
        except RuntimeError:
            raise RuntimeError('Falta o módulo venv do Python (pacote python3-venv no Debian e no Ubuntu).') from None
        only = Path(scratch) / 'uv.txt'
        text = requirements.read_text(encoding='utf-8')
        write(only, re.search(r'^uv==(?:.*\\\n)*.*\n', text, re.M)[0])
        run([scratch + '/uv/bin/python', '-m', 'pip', 'install', '--disable-pip-version-check', '--no-input', '--quiet',
             '--require-hashes', '-r', str(only)], env=environment)
        uv = scratch + '/uv/bin/uv'
        run([uv, 'venv', '--quiet', '--clear', '--python', '3.12', str(venv)], env=environment)
        meter.total += ULTRON_LIBRARIES
        measured(meter, ULTRON_LIBRARIES, [uv, 'pip', 'install', '--quiet', '--python', str(venv / 'bin/python'), '--require-hashes',
                                           '--only-binary', ':all:', '-r', str(requirements)], env=environment)
    write(mark, digest)


def ultron_spare_voice(platform):
    """Without internet Ultron speaks with eSpeak NG. The other systems ask for it before installing."""
    if not platform.get('native') or dependency_present('voz-reserva'):
        return
    try:
        install_package('espeak-ng', platform)
    except (OSError, RuntimeError) as error:
        print(f'A voz para quando faltar internet não foi instalada: {error} O resto do Ultron funciona.', file=sys.stderr, flush=True)


@contextlib.contextmanager
def ultron_turn():
    """One installation at a time: Ultron opened during an update of the Central installs too."""
    ULTRON_PROGRAM.mkdir(parents=True, exist_ok=True)
    with open(ULTRON_PROGRAM / '.instalando', 'w') as turn:
        fcntl.flock(turn, fcntl.LOCK_EX)
        yield


@ultron_turn()
def install_ultron(platform):
    if not ULTRON_PACKAGE.is_file():
        raise RuntimeError('Atualize a Central para instalar o Ultron.')
    first, launcher = not ultron_version(), ULTRON_PROGRAM / 'ultron'
    ULTRON_PROGRAM.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(ULTRON).free < 4 * 1024 ** 3:
        raise RuntimeError('O Ultron precisa de 4 GB livres no disco para instalar.')
    with tempfile.TemporaryDirectory(prefix='callas-ultron-') as scratch:
        extract(ULTRON_PACKAGE, Path(scratch))
        close_ultron()
        models = ULTRON / 'Reconhecimento-de-voz'
        if (ULTRON_OLD / 'modelos').is_dir() and not models.exists():
            shutil.move(ULTRON_OLD / 'modelos', models)
        meter = ultron_meter(Path(scratch) / 'app')
        ready = [models / 'hub' / ('models--Systran--faster-whisper-' + name) for name in ('tiny', 'small')]
        meter.total = 0 if all(folder.is_dir() for folder in ready) else ULTRON_HEARING
        ultron_python(Path(scratch) / 'app/requirements.txt', meter)
        new = Path(scratch) / 'app'
        print('==> Preparando o reconhecimento de voz (cerca de 540 MB na primeira vez)', flush=True)
        hearing = [str(ULTRON_PROGRAM / '.venv/bin/python'), '-m', 'callas_ultron', '--preparar']
        measured(meter, ULTRON_HEARING if meter.total not in (0, ULTRON_LIBRARIES) else 0, hearing, ready,
            env={**os.environ, 'HF_HUB_DISABLE_XET': '1', 'ULTRON_PASTA': str(ULTRON), 'PYTHONPATH': f'{new}:{new}/openultron', 'PYTHONDONTWRITEBYTECODE': '1'})
        replace_folder(new, ULTRON_PROGRAM / 'app')
    write(launcher, f'#!/bin/sh\nexport ULTRON_PASTA="{ULTRON}"\nexport PYTHONPATH="{ULTRON_PROGRAM}/app:{ULTRON_PROGRAM}/app/openultron"\n'
                    f'exec "{ULTRON_PROGRAM}/.venv/bin/python" -m callas_ultron "$@"\n', 0o755)
    write(ULTRON_ENTRY, '[Desktop Entry]\nType=Application\nName=Ultron\nComment=Assistente de voz que ouve, responde e mexe no '
                        f'computador\nExec="{launcher}"\nIcon=callas-ultron\nTerminal=false\nCategories=Utility;\n'
                        'Keywords=assistente;voz;ia;microfone;\nStartupWMClass=callas-ultron\n')
    write(ULTRON_ICON, (ULTRON_PROGRAM / 'app/callas_ultron/callas-ultron.svg').read_bytes())
    write(ULTRON / 'LEIA-ME.txt', ULTRON_READ_ME)
    write(ULTRON_POINTER, str(ULTRON) + '\n')
    write(ULTRON_PROGRAM / 'central', str(HERE) + '\n')  # por onde ele se atualiza ao abrir
    if ULTRON_AUTOSTART.is_file():
        text = ULTRON_AUTOSTART.read_text(encoding='utf-8')
        write(ULTRON_AUTOSTART, re.sub(r'^Exec="[^"]+"', lambda _: f'Exec="{launcher}"', text, flags=re.M))
    shutil.rmtree(ULTRON_OLD, ignore_errors=True)
    ultron_spare_voice(platform)
    refresh_menu()
    print('Ultron instalado. Abra e cole a chave gratuita de uma das IAs para começar.' if first else 'Ultron atualizado. Abra de novo para usar.')


def close_ultron():
    for launcher in (ULTRON_PROGRAM / 'ultron', ULTRON_OLD / 'ultron'):
        if launcher.is_file():
            query([str(launcher), '--sair'], optional=True)


def remove_ultron():
    close_ultron()
    for path in (ULTRON_ENTRY, ULTRON_ICON, ULTRON_AUTOSTART, ULTRON_POINTER):
        path.unlink(missing_ok=True)
    # The memory and the voices cannot be downloaded again: they stay for a new installation.
    for folder in (ULTRON_PROGRAM, ULTRON / 'Reconhecimento-de-voz', ULTRON / 'Troca-de-voz', ULTRON / 'IA-local', ULTRON / 'Registros', ULTRON_OLD):
        shutil.rmtree(folder, ignore_errors=True)
    refresh_menu()
    print('Ultron removido. A memória e as vozes dele continuam em Documentos, na pasta Ultron, para uma nova instalação.')


def clock(*arguments):
    helper = next((path for path in (HERE / 'callas-widget.py', Path('/usr/local/libexec/callas-widget'))
                   if path.is_file()), None)
    if helper is None:
        raise RuntimeError('Atualize a Central para usar o relógio.')
    # PySide6 lives in the private environment of the standalone Central.
    python = HERE / 'venv/bin/python'
    run([str(python) if python.is_file() else '/usr/bin/python3', str(helper), '--clock', 'japones', *arguments])


def canto_version():
    try:
        return (CANTO / 'VERSION').read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def packaged_canto():
    with tarfile.open(CANTO_PACKAGE) as package:
        return package.extractfile('app/VERSION').read().decode().strip()


def canto_current():
    """Central IA (once Canto, the name its files keep) also updates itself: a newer version than the packaged one is never replaced by it."""
    try:
        installed, packaged = ([int(n) for n in v.split('.')] for v in (canto_version(), packaged_canto()))
    except ValueError:
        return False
    return installed >= packaged


def canto_menu():
    entry = ('[Desktop Entry]\nType=Application\nName=Central IA\nComment=Claude, ChatGPT, Gemini, Grok e Copilot na mesma conversa\n'
             f'Exec="{CANTO}/callas-canto"\nIcon={CANTO_ICON.stem}\nTerminal=false\nCategories=Utility;\n'
             'Keywords=ia;canto;chat;claude;chatgpt;codex;gemini;grok;copilot;\nStartupWMClass=callas-canto\n')
    with tarfile.open(CANTO_PACKAGE) as package:
        drawing = package.extractfile('app/callas-canto.svg').read()
    if CANTO_ENTRY.is_file() and CANTO_ENTRY.read_text(encoding='utf-8') == entry and CANTO_ICON.is_file() and CANTO_ICON.read_bytes() == drawing:
        return
    write(CANTO_ICON, drawing)
    write(CANTO_ENTRY, entry)
    CANTO_ICON.with_name('callas-canto.svg').unlink(missing_ok=True)  # the one of Canto
    refresh_menu()


def install_canto():
    first = not canto_version()
    with tempfile.TemporaryDirectory(prefix='callas-canto-') as scratch:
        extract(CANTO_PACKAGE, Path(scratch))
        new = Path(scratch) / 'app'
        try:
            query([str(new / 'callas-canto'), '--version'])
        except (OSError, RuntimeError, subprocess.SubprocessError):
            raise RuntimeError('A Central IA não roda neste sistema: ela precisa de uma distribuição mais nova.') from None
        replace_folder(new, CANTO)
    canto_menu()
    print('Central IA instalada. Abra e coloque as chaves de API nos Ajustes.' if first else 'Central IA atualizada. Se ela estiver aberta, feche e abra de novo.')


def remove_canto():
    if (CANTO / 'callas-canto').is_file():
        query([str(CANTO / 'callas-canto'), '--sair'], optional=True)
    for path in (CANTO_ENTRY, CANTO_ICON, CANTO_ICON.with_name('callas-canto.svg')):
        path.unlink(missing_ok=True)
    shutil.rmtree(CANTO, ignore_errors=True)
    refresh_menu()
    print(f'Central IA removida. As conversas e as chaves de API continuam em {DATA / "canto"}, para uma nova instalação. '
          'Apague essa pasta se não quiser guardar.')


# --- OpenCode desktop + Hex offline dictation ------------------------------

def opencode_running():
    """Do not replace the desktop app or edit its SQLite database while it is open."""
    executable = str(OPENCODE / 'opencode-desktop').encode()
    for proc in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            args = proc.read_bytes().split(b'\0')
        except OSError:
            continue
        if args and args[0] == executable:
            return True
    return False


def ensure_hex_hidden():
    """Start Hex without a window, or hide the window of an existing listener."""
    try:
        status = subprocess.run([str(HEX_BINARY), 'status', '--json'], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=5)
        if status.returncode == 0:
            subprocess.run([str(HEX_BINARY), 'window', 'hide'], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
            return None
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        # `hex start` opens Hex without its window. It is asynchronous here so
        # OpenCode remains responsive while the local speech model initializes.
        return subprocess.Popen([str(HEX_BINARY), 'start'], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return None


def stop_hex():
    try:
        subprocess.run([str(HEX_BINARY), 'quit', '--force'], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def launch_opencode(arguments=()):
    """Keep the hidden Hex listener alive exactly as long as an OpenCode window."""
    binary = OPENCODE / 'opencode-desktop'
    if not binary.is_file():
        raise RuntimeError('O executável do OpenCode não está instalado.')

    starter = None
    try:
        starter = ensure_hex_hidden()
        process = subprocess.Popen([str(binary), *arguments], stdin=subprocess.DEVNULL)
        status = process.wait()
        # A second launch may only forward a URL to an existing single-instance
        # OpenCode and exit; keep Hex until the last actual OpenCode process exits.
        while opencode_running():
            time.sleep(0.25)
        return status
    finally:
        if starter is not None:
            try:
                starter.wait(timeout=90)
            except (OSError, subprocess.SubprocessError):
                try:
                    starter.terminate()
                except OSError:
                    pass
                try:
                    starter.wait(timeout=5)
                except (OSError, subprocess.SubprocessError):
                    try:
                        starter.kill()
                    except OSError:
                        pass
        stop_hex()


def opencode_locale_is_br():
    database = DATA / 'rune-opencode.stable/opencode.sqlite'
    if not database.is_file():
        return False
    try:
        with contextlib.closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=2)) as connection:
            row = connection.execute('SELECT value FROM state WHERE name=? AND key=?',
                                     ('opencode.global.dat', 'language')).fetchone()
        return row == ('{"locale":"br"}',)
    except (OSError, sqlite3.Error):
        return False


def set_opencode_locale():
    """Use OpenCode's actual locale code (br), without touching other preferences."""
    database = DATA / 'rune-opencode.stable/opencode.sqlite'
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database, timeout=10)
    try:
        with connection:
            connection.execute('CREATE TABLE IF NOT EXISTS state '
                               '(name TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, updated_at INTEGER NOT NULL, '
                               'PRIMARY KEY (name, key)) WITHOUT ROWID')
            connection.execute('INSERT INTO state(name,key,value,updated_at) VALUES(?,?,?,?) '
                               'ON CONFLICT(name,key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at',
                               ('opencode.global.dat', 'language', '{"locale":"br"}', int(time.time() * 1000)))
    except sqlite3.Error as error:
        raise RuntimeError(f'Não consegui selecionar Português (Brasil) no OpenCode: {error}') from None
    finally:
        connection.close()


def extract_opencode_deb(package, target):
    """Read only the known regular files from the pinned Debian archive."""
    data_archive = target.parent / 'opencode-data.tar'
    wanted = {'usr/bin/opencode', 'usr/share/opencode/opencode-cli',
              'usr/share/opencode/opencode-cli.version',
              'usr/share/icons/hicolor/128x128/apps/ai.opencode.desktop.png'}
    copied = set()
    limits = {
        'usr/bin/opencode': 400_000_000,
        'usr/share/opencode/opencode-cli': 400_000_000,
        'usr/share/opencode/opencode-cli.version': 128,
        'usr/share/icons/hicolor/128x128/apps/ai.opencode.desktop.png': 5_000_000,
    }
    try:
        with open(package, 'rb') as source:
            if source.read(8) != b'!<arch>\n':
                raise RuntimeError('O pacote oficial do OpenCode não é um arquivo .deb válido.')
            while header := source.read(60):
                if len(header) != 60 or header[58:60] != b'`\n':
                    raise RuntimeError('O pacote .deb do OpenCode está incompleto.')
                name = header[:16].decode('ascii', 'strict').strip().rstrip('/')
                size = int(header[48:58].decode('ascii', 'strict').strip())
                if name.startswith('data.tar.'):
                    with open(data_archive, 'wb') as output:
                        remaining = size
                        while remaining:
                            block = source.read(min(1024 * 1024, remaining))
                            if not block:
                                raise RuntimeError('O conteúdo do pacote .deb terminou antes do esperado.')
                            output.write(block)
                            remaining -= len(block)
                    break
                source.seek(size + (size & 1), 1)
        if not data_archive.is_file():
            raise RuntimeError('O pacote .deb não contém os arquivos do OpenCode.')
        with tarfile.open(data_archive, 'r:*') as archive:
            for member in archive:
                path = PurePosixPath(member.name)
                parts = tuple(part for part in path.parts if part not in ('', '.', '/'))
                relative = PurePosixPath(*parts)
                if relative.is_absolute() or '..' in relative.parts:
                    raise RuntimeError('O pacote do OpenCode contém um caminho inválido.')
                name = relative.as_posix()
                is_translation = name.startswith('usr/share/opencode/i18n/') and name.endswith(('.txt', '.spans'))
                if name not in wanted and not is_translation:
                    continue
                max_size = 1_000_000 if is_translation else limits.get(name, 0)
                if not member.isfile() or member.size > max_size:
                    raise RuntimeError('O pacote do OpenCode contém um arquivo inesperado.')
                if name == 'usr/bin/opencode':
                    destination = target / 'opencode-desktop'
                elif name.startswith('usr/share/opencode/i18n/'):
                    leaf = PurePosixPath(name).name
                    if not re.fullmatch(r'[A-Za-z0-9_-]+\.(?:txt|spans)', leaf):
                        raise RuntimeError('O pacote contém um nome de tradução inválido.')
                    destination = target / 'i18n' / leaf
                elif name == 'usr/share/opencode/opencode-cli':
                    destination = target / 'opencode-cli'
                elif name == 'usr/share/opencode/opencode-cli.version':
                    destination = target / 'opencode-cli.version'
                else:
                    destination = target / 'ai.opencode.desktop.png'
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as content, open(destination, 'wb') as output:
                    shutil.copyfileobj(content, output)
                destination.chmod(0o755 if name in ('usr/bin/opencode', 'usr/share/opencode/opencode-cli') else 0o644)
                copied.add(name)
    except (OSError, UnicodeError, ValueError, tarfile.TarError) as error:
        raise RuntimeError(f'Não consegui abrir o pacote oficial do OpenCode: {error}') from None
    required = {'usr/bin/opencode', 'usr/share/opencode/opencode-cli',
                'usr/share/opencode/opencode-cli.version',
                'usr/share/opencode/i18n/br.txt', 'usr/share/opencode/i18n/br.spans'}
    if not required <= copied:
        raise RuntimeError('O pacote do OpenCode não tem a janela, o programa auxiliar e as traduções brasileiras da mesma versão.')
    return target / 'ai.opencode.desktop.png' if 'usr/share/icons/hicolor/128x128/apps/ai.opencode.desktop.png' in copied else None


def opencode_files_current():
    desktop, cli, version = OPENCODE / 'opencode-desktop', OPENCODE / 'opencode-cli', OPENCODE / 'opencode-cli.version'
    if not (desktop.is_file() and cli.is_file() and (OPENCODE / 'i18n/br.txt').is_file()
            and (OPENCODE / 'i18n/br.spans').is_file() and version.is_file()):
        return False
    try:
        return (OPENCODE_VERSION in query([str(desktop), '--version'])
                and query([str(cli), '--version']).strip() == f'opencode v{OPENCODE_VERSION}'
                and version.read_text(encoding='utf-8').strip() == OPENCODE_VERSION)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False


def hex_version_current():
    binary = HOME / '.local/bin/hex'
    try:
        if not binary.is_file():
            return False
        found = re.search(r'(?<!\d)(\d+)\.(\d+)\.(\d+)(?!\d)', query([str(binary), '--version']))
        return bool(found and tuple(map(int, found.groups())) >= tuple(map(int, HEX_VERSION.split('.'))))
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False


def opencode_current():
    if not (opencode_files_current() and hex_version_current() and opencode_locale_is_br()):
        return False
    try:
        return HEX_MODEL_FILE.is_file() and HEX_MODEL_FILE.stat().st_size == HEX_MODEL_BYTES
    except OSError:
        return False


def opencode_menu(icon=None):
    desktop = OPENCODE / 'opencode-desktop'
    launcher = HERE / 'callas-extras.py'
    entry = ('[Desktop Entry]\nType=Application\nName=OpenCode\nComment=Agente de programação com ditado local\n'
             f'Exec="{launcher}" --open-code %u\nIcon=ai.opencode.desktop\nTerminal=false\nCategories=Development;\n'
             'MimeType=x-scheme-handler/opencode;\nStartupWMClass=ai.opencode.desktop\n'
             'X-CallasOS-Managed=true\n')
    if OPENCODE_ENTRY.is_symlink():
        raise RuntimeError(f'O atalho {OPENCODE_ENTRY} é um link pessoal; não o substituí.')
    if OPENCODE_ENTRY.exists():
        existing = OPENCODE_ENTRY.read_text(encoding='utf-8', errors='replace')
        if 'X-CallasOS-Managed=true' not in existing and f'Exec="{desktop}" %u' not in existing and f'Exec={desktop}' not in existing:
            raise RuntimeError(f'Já existe um atalho diferente em {OPENCODE_ENTRY}; não o substituí.')
    write(OPENCODE_ENTRY, entry)
    if icon and not OPENCODE_ICON.exists() and not OPENCODE_ICON.is_symlink():
        write(OPENCODE_ICON, icon.read_bytes())
    refresh_menu()


def install_hex_runtime(scratch):
    """Install the pinned official Hex desktop runtime, then its verified local model."""
    binary = HOME / '.local/bin/hex'
    if not hex_version_current():
        artifact, installer = Path(scratch) / 'hex', Path(scratch) / 'install-hex.sh'
        print(f'==> Baixando Hex {HEX_VERSION} (ditado local)', flush=True)
        if download(HEX_URL, artifact, 200 * 1024 * 1024) != HEX_SHA256:
            raise RuntimeError('A soma do executável do Hex não confere; o arquivo foi descartado.')
        artifact.chmod(0o755)
        if HEX_VERSION not in query([str(artifact), '--version']):
            raise RuntimeError('O executável baixado não é a versão esperada do Hex.')
        if download(HEX_INSTALLER_URL, installer, 2 * 1024 * 1024) != HEX_INSTALLER_SHA256:
            raise RuntimeError('O instalador do Hex não confere com a versão publicada; nada foi instalado.')
        run(['sh', str(installer)], env={**os.environ, 'HEX_INSTALL_ARTIFACT': str(artifact),
                                         'HEX_INSTALL_VERSION': HEX_VERSION})
    # The OpenCode launcher owns Hex's lifetime; it must not start on login.
    run([str(binary), 'launch-at-login', 'off'])
    missing = not HEX_MODEL_FILE.is_file() or HEX_MODEL_FILE.stat().st_size != HEX_MODEL_BYTES
    print('==> Baixando o modelo multilíngue Cohere Transcribe 2 (~2,35 GB)' if missing
          else '==> Selecionando o ditado em português de maior qualidade', flush=True)
    # With a running Hex, this command starts the download in the background. Wait for its
    # verified artifact rather than reporting a false install failure while Hex keeps working.
    run([str(binary), 'model', 'install', HEX_MODEL, '--language', 'pt'])
    deadline = time.monotonic() + 1800
    next_notice = time.monotonic() + 30
    while True:
        try:
            ready = HEX_MODEL_FILE.is_file() and HEX_MODEL_FILE.stat().st_size == HEX_MODEL_BYTES
        except OSError:
            ready = False
        if ready:
            break
        now = time.monotonic()
        if now >= deadline:
            raise RuntimeError('O download do modelo de voz ainda não terminou. Espere e tente Atualizar OpenCode de novo.')
        if now >= next_notice:
            print('==> O Hex ainda está baixando o modelo de voz; aguarde a conclusão.', flush=True)
            next_notice = now + 30
        time.sleep(2)


def hex_cpu_supported():
    try:
        return any('avx2' in line.split() for line in Path('/proc/cpuinfo').read_text(encoding='utf-8').splitlines()
                   if line.startswith('flags'))
    except OSError:
        return False


def install_opencode():
    """Install the official window, matching Portuguese bundle, Hex and Cohere ASR model."""
    if opencode_running():
        if opencode_current():
            print('OpenCode e o ditado offline já estão atualizados.')
            return
        raise RuntimeError('O OpenCode está aberto. Feche-o e tente instalar ou atualizar de novo.')
    if not hex_cpu_supported():
        raise RuntimeError('O ditado offline do Hex requer processador x86-64-v3 com AVX2. Nada foi instalado.')
    if not opencode_files_current():
        with tempfile.TemporaryDirectory(prefix='callas-opencode-') as temporary:
            scratch = Path(temporary)
            package = scratch / 'opencode.deb'
            print(f'==> Baixando OpenCode {OPENCODE_VERSION} (pacote oficial, ~159 MB)', flush=True)
            if download(OPENCODE_DEB_URL, package, 200 * 1024 * 1024) != OPENCODE_DEB_SHA256:
                raise RuntimeError('A soma do pacote oficial do OpenCode não confere; nada foi instalado.')
            staged = scratch / 'app'
            staged.mkdir()
            icon = extract_opencode_deb(package, staged)
            if OPENCODE_VERSION not in query([str(staged / 'opencode-desktop'), '--version']):
                raise RuntimeError('A janela baixada do OpenCode não é a versão esperada.')
            if query([str(staged / 'opencode-cli'), '--version']).strip() != f'opencode v{OPENCODE_VERSION}':
                raise RuntimeError('A janela e o programa auxiliar do OpenCode não são da mesma versão.')
            install_hex_runtime(scratch)
            replace_folder(staged, OPENCODE)
            set_opencode_locale()
            opencode_menu(icon)
    else:
        with tempfile.TemporaryDirectory(prefix='callas-hex-') as temporary:
            install_hex_runtime(Path(temporary))
        set_opencode_locale()
        opencode_menu()
    sync_opencode_lifecycle()
    print('OpenCode instalado em Português (Brasil), com ditado offline em português pelo Hex.')


def hex_marker(path, marker):
    try:
        return path.is_file() and not path.is_symlink() and marker in path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return False


def disable_linked_hex_service(unit):
    """Stop only the session service whose file is the one about to be removed."""
    try:
        shown = subprocess.run(['systemctl', '--user', 'show', 'hex.service', '--property=FragmentPath', '--value'],
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15)
        if shown.stdout.strip() != str(unit):
            return
        subprocess.run(['systemctl', '--user', 'disable', '--now', 'hex.service'], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)
        subprocess.run(['systemctl', '--user', 'daemon-reload'], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def remove_linked_hex():
    """Remove the Hex installed with OpenCode. Keep the voice model and its settings."""
    support = DATA / 'hex'
    expected = support / 'current' / 'hex'
    removed = False
    try:
        linked = HEX_BINARY.is_symlink() and os.readlink(HEX_BINARY) == str(expected)
    except OSError:
        linked = False
    if linked:
        stop_hex()
        HEX_BINARY.unlink()
        removed = True
    unit = UNITS / 'hex.service'
    if hex_marker(unit, '# X-Hex-Managed=true'):
        disable_linked_hex_service(unit)
        unit.unlink()
        removed = True
    for path in (APPLICATIONS / 'anomaly.hex.desktop', AUTOSTART / 'anomaly.hex.desktop',
                 APPLICATIONS / 'hex.desktop', AUTOSTART / 'hex.desktop'):
        if hex_marker(path, 'X-Hex-Managed=true'):
            path.unlink()
            removed = True
    icons = DATA / 'icons/hicolor'
    if icons.is_dir() and not icons.is_symlink():
        candidates = list(icons.glob('*/apps/anomaly.hex.png'))
        candidates.append(icons / 'scalable/apps/anomaly.hex-symbolic.svg')
        for icon in candidates:
            try:
                if icon.is_file() and not icon.is_symlink() and b'X-Hex-Managed=true' in icon.read_bytes():
                    icon.unlink()
                    removed = True
            except OSError:
                pass
    current = support / 'current'
    if current.is_symlink() and (linked or current.readlink().as_posix().startswith('versions/')):
        current.unlink()
        (support / 'install.json').unlink(missing_ok=True)
        versions = support / 'versions'
        if versions.is_dir() and not versions.is_symlink():
            try:
                shutil.rmtree(versions)
            except OSError as error:
                raise RuntimeError(f'Não consegui remover o Hex: {error}') from None
        removed = True
    return removed


def remove_opencode():
    if opencode_running():
        raise RuntimeError('O OpenCode está aberto. Feche-o e tente remover de novo.')
    removed_hex = remove_linked_hex()
    entry = OPENCODE_ENTRY
    if entry.is_file() and not entry.is_symlink() and 'X-CallasOS-Managed=true' in entry.read_text(encoding='utf-8', errors='replace'):
        entry.unlink()
    if OPENCODE.is_dir() and not OPENCODE.is_symlink():
        shutil.rmtree(OPENCODE)
    refresh_menu()
    if removed_hex:
        print('OpenCode e o Hex foram removidos juntos. As conversas e o modelo de voz ficam guardados.')
    else:
        print('OpenCode removido. As conversas ficam guardadas.')


def sync_opencode_lifecycle():
    """Migrate installed OpenCode entries and turn off Hex's independent autostart."""
    if not (opencode_files_current() and hex_version_current()):
        return
    opencode_menu()
    run([str(HEX_BINARY), 'launch-at-login', 'off'])
    if opencode_running():
        ensure_hex_hidden()
    else:
        stop_hex()


NOTICES = {
    'smart-video': 'O plugin é baixado da KDE Store e traduzido para português. Um vídeo adicionado em um monitor '
                   'passa a aparecer na lista de todos. '
                   'Ao atualizar, o painel do Plasma reinicia por alguns segundos.',
    'relogio-japones': 'O relógio entra na área de trabalho. O tamanho e o canto são ajustados em Configurar.',
    'relogio-jogos': 'A hora e a data ficam na quina da tela, por cima de qualquer jogo ou programa em tela cheia, e somem na área de trabalho. '
                     'O canto e o monitor são escolhidos em Configurar.',
    'cursor-rgb': '',  # Nothing to warn about: one click installs and applies.
    'perifericos': 'O ícone fica ao lado do relógio e inicia com o sistema. Funciona com Logitech G733, Attack Shark X6, '
                   'FreeWolf F75 e controle Xbox no receptor USB.' + password(' A senha é pedida para liberar o acesso aos aparelhos.'),
    'canto': 'Usa as suas chaves de API de Claude, ChatGPT, Gemini e Grok; o uso é cobrado por cada uma. O GitHub Copilot entra com a sua conta. '
             'As conversas e as chaves ficam só neste computador. A IA pergunta antes de mexer no sistema, até você liberar o acesso total. '
             'O ditado baixa 190 MB no primeiro uso.',
    'opencode': 'Baixa o OpenCode oficial em Português (Brasil), o Hex e o modelo Cohere Transcribe 2 (~2,35 GB) para ditado offline em português. '
                'O Hex abre junto com o OpenCode, não inicia com o sistema e fecha quando a última janela do OpenCode é fechada. '
                'Remover o OpenCode também remove esse Hex. O modelo de voz e as conversas ficam guardados. '
                'Use Alt+Espaço para ditar e inserir o texto no campo ativo. O áudio fica neste computador; requer AVX2 e um driver Vulkan.',
    'ultron': 'Ocupa cerca de 2 GB, tudo em Documentos, na pasta Ultron. Ao abrir, ele pede a chave gratuita de uma IA: Groq, Google, NVIDIA ou OpenRouter; '
              'com mais de uma, quando uma chega no limite a próxima continua. '
              'O que você fala vira texto neste computador, ou na Groq se você escolher só a nuvem; o texto, os arquivos e registros que ele ler e a foto da tela, quando você pedir, '
              'vão para a IA que responder. A voz dele usa o serviço da Microsoft.',
    'nvibrant': 'As cores ficam mais vivas na hora e a cada início do sistema. A intensidade é ajustada em Configurar.',
    'discord': 'É a versão oficial do site do Discord, sem Flatpak, para detectar seus jogos. '
               'Ela fica na pasta Discord dos seus documentos.',
    'epic': 'É a AppImage oficial, baixada do site da Epic Games (cerca de 180 MB). Ela fica na pasta AppImages e '
            'entra no menu do sistema.',
    'risemode': 'O driver é compilado neste computador e pode levar vários minutos. No Bazzite, a primeira vez baixa '
                'cerca de 2 GB.' + password(' A senha é pedida para liberar o display.'),
    'ventoy': 'É a versão oficial do Ventoy (cerca de 20 MB). A senha é pedida '
              + password('para instalar e ') + 'toda vez que ele abre. '
              'Atenção: dentro do Ventoy, o botão Instalar apaga tudo o que estiver no pendrive escolhido.',
}


def rows(platform):
    """Extras that make sense on this machine, in the format of the Programs page."""
    native, family = bool(platform.get('native')), platform.get('family')
    x86 = machine.machine() == 'x86_64'
    result = []

    def add(key, title, icon, description, installed, version='', *, origin='', configure=False, desktop='',
            updatable=True, removable=True, needs=(), apply=False):
        result.append(dict(id='extra:' + key, name=key, title=title, icon=icon, description=description, source='extra',
                           installed=installed, version=version, origin=origin, configure=configure, desktop=desktop,
                           managed=updatable, removable=installed and removable, notice=NOTICES[key],
                           missing=missing(platform, *needs), apply=apply))

    folder = video_folder()
    metadata = read_json(folder / 'metadata.json', {}) if folder else {}
    add('smart-video', 'Smart Video Wallpaper', 'smart-video', 'Vídeos como papel de parede, em português e em todos os monitores',
        folder is not None, str(metadata.get('KPlugin', {}).get('Version', '')), origin='KDE Store',
        configure=True, updatable=folder is None or folder.is_relative_to(DATA),
        removable=folder is not None and folder.is_relative_to(DATA), needs=['video'])
    package = DATA / 'plasma/plasmoids' / CLOCK
    add('relogio-japones', 'Relógio Japonês', 'relogio-japones', 'Relógio vertical com letras em estilo japonês e tamanho ajustável',
        (package / 'metadata.json').is_file(), origin='Widget do Plasma', configure=True, updatable=False)
    version = corner_version()
    add('relogio-jogos', 'Relógio nos Jogos', 'relogio-jogos', 'Hora e data em vidro na quina da tela, por cima de qualquer jogo',
        bool(version), version, origin='Callas OS', configure=True)
    version = cursor_version()
    add('cursor-rgb', 'Cursor RGB', 'cursor-rgb', 'Ponteiro do mouse animado, que muda de cor o tempo todo',
        bool(version), version, origin='Callas OS', apply=bool(version) and cursor_in_use() != CURSOR)
    version = peripherals_version()
    add('perifericos', 'Callas Periféricos', 'callas-perifericos',
        'Baterias, luzes, macros e ajustes do fone, mouse, teclado e controle', bool(version), version, origin='Callas OS',
        desktop=str(PERIPHERALS_ENTRY),
        needs=[] if version or has_qt(system_python()) else ['pyside6' if family == 'arch' else 'venv'])
    if x86:
        version = ultron_version()
        add('ultron', 'Ultron', 'callas-ultron', 'Assistente de voz com IA: chame pelo nome, peça e envie arquivos', bool(version), version,
            origin='Callas OS', desktop=str(ULTRON_ENTRY), needs=[] if version else ['venv', 'som', 'voz-reserva'])
        version = canto_version()
        add('canto', 'Central IA', 'callas-central-ia', 'Claude, ChatGPT, Gemini, Grok e Copilot num chat só, com acesso ao computador e ditado', bool(version),
            version, origin='Callas OS', desktop=str(CANTO_ENTRY))
        version = query([str(OPENCODE / 'opencode-desktop'), '--version'], optional=True).strip() if (OPENCODE / 'opencode-desktop').is_file() else ''
        add('opencode', 'OpenCode', 'opencode', 'Agente de programação em português com conversão de áudio para texto local',
            bool(version), version, origin='OpenCode e Hex oficiais', desktop=str(OPENCODE_ENTRY))
    if NVIDIA.exists() and x86 or NVIBRANT.exists():
        packaged = family == 'arch' and not native and query(['pacman', '-Si', '--', NVIBRANT_PACKAGE], optional=True)
        add('nvibrant', 'Digital Vibrance (NVIDIA)', 'nvibrant', 'Cores mais vivas na tela, aplicadas a cada início',
            (NVIBRANT / 'nivel.json').is_file() or nvibrant_program() is not None and bool(old_nvibrant()),
            origin='AUR' if family == 'arch' else 'NVIBRANT', configure=True,
            needs=[] if packaged else ['paru' if family == 'arch' else 'venv'])
    if family != 'arch' and x86:  # Arch has both as normal packages.
        discord = discord_folder()
        add('discord', 'Discord', 'discord', 'Conversas e comunidades, na versão oficial que detecta seus jogos',
            discord is not None, origin='Site oficial', desktop=str(APPLICATIONS / 'discord.desktop'))
        epic = epic_launcher()
        add('epic', 'Epic Games Launcher', 'EpicGamesLauncher', 'Loja oficial da Epic Games para Linux, em Preview',
            epic is not None, epic_version(epic[1]) if epic else '', origin='AppImage oficial',
            desktop=str(epic[0]) if epic else '')
    if x86:
        package, version = ventoy_package() if family == 'arch' else None, ventoy_version()
        packaged = package or family == 'arch' and not native and query(['pacman', '-Si', '--', VENTOY_PACKAGES[0]], optional=True)
        entry = Path('/usr/share/applications/ventoy.desktop') if package else VENTOY_ENTRY
        add('ventoy', 'Ventoy', 'ventoy', 'Pendrive que inicia várias ISOs: basta copiar os arquivos para ele',
            package is not None or bool(version), package[1] if package else version,
            origin='AUR' if family == 'arch' else 'Site oficial', desktop=str(entry) if entry.is_file() else '',
            needs=['gtk3', 'pkexec', *(['paru'] if family == 'arch' and not packaged else [])])
    # Always a choice of the person. Two drivers would fight for the display, so an old system service hides it.
    if not RISE_SYSTEM_UNIT.is_file() and (rise_connected() or RISE_UNIT.is_file()):
        version = read_json(STATE / 'risemode.json', '')
        add('risemode', 'Rise Mode Aura Ice', 'risemode', 'Temperatura do processador no display do water cooler',
            RISE_UNIT.is_file() and RISE_BINARY.is_file(), version if isinstance(version, str) else '',
            origin='evozniak/risemode-driver', needs=['git'])
    return result


def installers(platform):
    return {'smart-video': install_video, 'relogio-japones': lambda: clock('--install'), 'cursor-rgb': install_cursor,
            'relogio-jogos': install_corner,
            'ultron': lambda: install_ultron(platform), 'canto': install_canto, 'opencode': install_opencode,
            'discord': install_discord, 'nvibrant': lambda: install_nvibrant(platform),
            'perifericos': lambda: install_peripherals(platform),
            'epic': install_epic, 'risemode': lambda: install_rise(platform),
            'ventoy': lambda: install_ventoy(platform)}


def already_current(row, platform):
    """Skip a long download, a build or a Plasma restart that would end in the same version."""
    match row['name']:
        case 'discord':
            return True  # The official build updates itself when it opens.
        case 'ventoy' if platform.get('family') != 'arch':
            return bool(row['version']) and published_ventoy()[0] == row['version']
        case 'nvibrant' | 'ventoy':
            return bool(platform.get('native'))  # Callas OS updates it together with the other packages.
        case 'relogio-jogos':
            return row['version'] == CORNER_VERSION
        case 'cursor-rgb':
            return row['version'] == packaged_cursor()
        case 'ultron':
            # Who installed it before the spare voice existed receives the voice here.
            return row['version'] == packaged_ultron() and (not platform.get('native') or dependency_present('voz-reserva'))
        case 'canto':
            return canto_current()
        case 'opencode':
            return opencode_current()
        case 'perifericos':
            return peripherals_current()
        case 'risemode':
            # Without a version, the person built it; replacing it is a choice for its own button.
            return row['version'] in ('', RISE_TAG.removeprefix('v'))
        case 'smart-video':
            return bool(row['version']) and published_video()[0] == row['version']
    return False


def update_lines(argv, codes=(0,), **environment):
    """Lines of a read-only question about new versions; a failure is an answer that did not come."""
    result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180,
                            env={**os.environ, 'LC_ALL': 'C.UTF-8', **environment})
    if result.returncode not in codes:
        raise RuntimeError(result.stderr.strip() or Path(argv[0]).name + ' falhou.')
    return result.stdout.splitlines()


def flatpak_updates():
    """(programs with a newer version, number of shared parts), of the system and of this person."""
    if not shutil.which('flatpak'):
        return [], 0
    current = {}
    for line in update_lines(['flatpak', 'list', '--app', '--columns=application,installation,version']):
        name, scope, version = (line.split('\t') + ['', ''])[:3]
        current[name, 'user' if scope == 'user' else 'system'] = version
    programs, parts = [], 0
    for scope in ('system', 'user'):
        command = ['flatpak', 'remote-ls', '--updates', '--' + scope]
        found = {}
        for line in update_lines([*command, '--app', '--columns=application,name,version']):
            name, title, version = (line.split('\t') + ['', ''])[:3]
            if re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', name) and (name, scope) in current:
                found[name] = dict(id=name, scope=scope, title=title or name, icon=name,
                                   version=current[name, scope], new=version)
        programs += found.values()
        parts += len(set(update_lines([*command, '--runtime', '--columns=ref'])) - {''})
    return programs, parts


def native_updates(platform):
    """{package: (installed, new)} and the ones of the AUR, without touching any list of the system."""
    manager, found, foreign = platform.get('manager'), {}, set()
    if platform.get('immutable'):
        return found, foreign  # The image moves as a whole; there is no single package to show.
    if manager == 'pacman':
        if not shutil.which('checkupdates'):
            raise RuntimeError('checkupdates não está instalado.')
        with tempfile.TemporaryDirectory(prefix='callas-versoes-') as scratch:
            lines = update_lines(['checkupdates', '--nocolor'], (0, 2), CHECKUPDATES_DB=scratch + '/db')
        helper = shutil.which('paru') or shutil.which('yay')
        if helper:
            extra = update_lines([helper, '-Qua', '--color', 'never'], (0, 1))
            foreign = {line.split()[0] for line in extra if line.strip()}
            lines += extra
        for line in lines:
            match = re.match(r'(\S+) (\S+) -> (\S+)$', line.strip())
            if match:
                found[match[1]] = match[2], match[3]
    elif manager == 'dnf':
        for line in update_lines(['dnf', '-q', 'check-update'], (0, 100)):
            if line.startswith('Obsoleting'):
                break
            fields = line.split()
            if len(fields) == 3 and '.' in fields[0]:
                found[fields[0].rpartition('.')[0]] = '', fields[1]
    elif manager == 'apt':
        for line in update_lines(['apt', 'list', '--upgradable']):
            match = re.match(r'([^/\s]+)/\S+ (\S+) \S+ \[upgradable from: (\S+)\]', line)
            if match:
                found[match[1]] = match[3], match[2]
    elif manager == 'zypper':
        for line in update_lines(['zypper', '--non-interactive', '--xmlout', 'list-updates'], (0, 100, 101)):
            fields = dict(re.findall(r'([\w-]+)="([^"]*)"', line)) if '<update ' in line else {}
            if fields.get('name') and fields.get('kind', 'package') == 'package':
                found[fields['name']] = fields.get('edition-old', ''), fields.get('edition', '')
    return found, foreign


def menu_programs(names, manager):
    """{package: (title, icon)} of the packages that are programs of the menu, not parts of the system."""
    if not names:
        return {}
    entries = []
    if manager == 'apt':
        for name in names:
            for listing in Path('/var/lib/dpkg/info').glob(name + '*.list'):
                if listing.name.removesuffix('.list').partition(':')[0] == name:
                    entries += [(name, path) for path in listing.read_text(encoding='utf-8').splitlines()]
    else:
        command = (['pacman', '-Ql', '--', *names] if manager == 'pacman' else
                   ['rpm', '-q', '--qf', '[%{=NAME} %{FILENAMES}\\n]', *names])
        entries = [line.split(' ', 1) for line in query(command, optional=True).splitlines() if ' ' in line]
    found = {}
    for name, path in entries:
        if name in found or not re.fullmatch(r'/usr/share/applications/[^/]+\.desktop', path):
            continue
        try:
            text = Path(path).read_text(encoding='utf-8').partition('[Desktop Entry]')[2].partition('\n[')[0]
        except (OSError, UnicodeError):
            continue
        values = dict(line.split('=', 1) for line in text.splitlines() if '=' in line and not line.startswith('#'))
        values = {key.strip(): value.strip() for key, value in values.items()}
        if values.get('Type') == 'Application' and values.get('NoDisplay', '').casefold() != 'true':
            found[name] = values.get('Name[pt_BR]') or values.get('Name') or name, values.get('Icon', '')
    return found


def central_updates(platform):
    """What only the Central installs and has a newer version published."""
    found, failed = [], []
    for row in rows(platform):
        # The others answer nothing about versions, or are renewed when they open.
        if row['name'] not in ('ventoy', 'perifericos', 'risemode', 'smart-video', 'epic', 'cursor-rgb', 'relogio-jogos', 'ultron', 'canto') or not (
                row['installed'] and row['managed']):
            continue
        try:
            if row['name'] == 'epic':
                # A launcher that replaced itself has no known version, and takes care of its own updates.
                current = not row['version'] or published_epic()[0] in ('', row['version'])
            else:
                current = already_current(row, platform)
            if not current:
                found.append(row['id'])
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError, tarfile.TarError):
            failed.append(row['title'])
    folder = DATA / 'callas-claude'
    if (folder / 'app/claude-desktop').is_file():
        try:
            installed = (folder / 'versao').read_text(encoding='utf-8').strip()
            arch = {'x86_64': 'amd64', 'aarch64': 'arm64'}[os.uname().machine]
            listing = '\n'.join(update_lines(['curl', '-fsSL', '--proto', '=https', '--max-time', '30', '--max-filesize', '8M',
                                              f'{CLAUDE_LIST}/main/binary-{arch}/Packages']))
            versions = [match[1] for block in listing.split('\n\n') if re.search(r'(?m)^Package: claude-desktop$', block)
                        and (match := re.search(r'(?m)^Version: (\d[\w.+~-]*)$', block))]
            key = lambda version: [int(part) for part in re.findall(r'\d+', version)]
            if versions and key(max(versions, key=key)) > key(installed):
                found.append('claude')
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError):
            failed.append('Claude Code')
    return found, failed


def available_updates(platform):
    """What has a newer version, and which sources could not be asked."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as pool:
        flatpaks, native, central = (pool.submit(flatpak_updates), pool.submit(native_updates, platform),
                                     pool.submit(central_updates, platform))
    result = dict(flatpak=[], parts=0, native=[], aur=[], others=0, central=[], failed=[])
    problems = (OSError, ValueError, RuntimeError, subprocess.SubprocessError)
    try:
        result['flatpak'], result['parts'] = flatpaks.result()
    except problems:
        result['failed'].append('Flatpak')
    try:
        found, foreign = native.result()
        programs = menu_programs(sorted(found), platform.get('manager'))
        for name, (title, icon) in programs.items():
            # Only on Callas OS the update of the system also takes the AUR.
            result['aur' if name in foreign and not platform.get('native') else 'native'].append(
                dict(id=name, title=title, icon=icon, version=found[name][0], new=found[name][1]))
        result['others'] = len(found) - len(programs)
    except problems:
        result['failed'].append('sistema')
    try:
        result['central'], failed = central.result()
        result['failed'] += failed
    except problems:
        result['failed'].append('itens da Central')
    for kind in ('flatpak', 'native', 'aur'):
        result[kind].sort(key=lambda row: row['title'].casefold())
    return result


def update_all(platform):
    failed, actions = [], installers(platform)
    for row in rows(platform):
        if not row['installed'] or not row['managed']:
            continue
        try:
            if already_current(row, platform):
                print(row['title'] + ': nada para atualizar.', flush=True)
                continue
            print('==> Atualizando ' + row['title'], flush=True)
            actions[row['name']]()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, tarfile.TarError) as error:
            failed.append(row['title'])
            print(f"{row['title']}: {error}", file=sys.stderr, flush=True)
    if failed:
        raise RuntimeError('Não foram atualizados: ' + ', '.join(failed))


def install(key, platform):
    actions = installers(platform)
    if key not in actions or 'extra:' + key not in {row['id'] for row in rows(platform)}:
        raise ValueError('Este item não está disponível nesta distribuição.')
    actions[key]()


def remove(key):
    actions = {'smart-video': remove_video, 'relogio-japones': lambda: clock('--uninstall'), 'cursor-rgb': remove_cursor,
               'relogio-jogos': remove_corner,
               'ultron': remove_ultron, 'canto': remove_canto, 'opencode': remove_opencode,
               'discord': remove_discord, 'nvibrant': remove_nvibrant, 'perifericos': remove_peripherals,
               'epic': remove_epic, 'risemode': remove_rise,
               'ventoy': remove_ventoy}
    if key not in actions:
        raise ValueError('Item desconhecido.')
    actions[key]()


# --- monitor principal -----------------------------------------------------

def outputs():
    data = json.loads(query(['kscreen-doctor', '-j']))
    return [item for item in data['outputs'] if item.get('connected') and item.get('enabled', True)]


MONITOR_OPTIONS = ('painel', 'overlays', 'janelas', 'login')
OVERLAY_RULES = (('monprincipal-overlay', 'gameoverlayui', 'Overlay da Steam no monitor principal'),
                 ('monprincipal-gsr', 'gpu-screen-recorder', 'GPU Screen Recorder no monitor principal'))
WINDOW_KEYS = ('brave', 'brave-browser', 'brave-origin', 'brave-origin-browser', 'spotify', 'discord', 'steam')


def move_desktop(monitor):
    """Panels and desktop icons follow the primary monitor; no file is moved."""
    folder = query(['xdg-user-dir', 'DESKTOP'], optional=True).strip() or str(HOME / 'Desktop')
    empty = DATA / 'monitor-secundario-vazio'
    empty.mkdir(parents=True, exist_ok=True)
    for _ in range(12):  # Plasma renumbers the screens shortly after the change; the primary is 0.
        if plasma('print("CALLAS_OK:"+screenForConnector(%s));' % json.dumps(monitor)) == 0:
            break
        time.sleep(.25)
    plasma('''(function(){var p=%s,index=screenForConnector(p.name),moved=0;
if(index<0)throw new Error("Monitor desconectado");
panels().forEach(function(panel){panel.screen=index;moved++;});
desktops().forEach(function(d){if(d.type!=="org.kde.plasma.folder"||d.screen<0)return;
 d.currentConfigGroup=["General"];var url=String(d.readConfig("url","desktop:/"));
 if(d.screen===index){if(url===p.empty)d.writeConfig("url","desktop:/");}
 else if(url==="desktop:/"||url===p.desktop)d.writeConfig("url",p.empty);
 d.reloadConfig();});
print("CALLAS_OK:"+moved);})();''' % json.dumps(
        {'name': monitor, 'empty': empty.as_uri(), 'desktop': Path(folder).as_uri()}))
    print('Painéis e ícones da área de trabalho: ' + monitor)


def kwin_rules():
    path = CONFIG / 'kwinrulesrc'
    if path.is_file():
        write(STATE / 'kwinrulesrc-anterior', path.read_bytes(), 0o600)

    def put(group, key, value):
        run_quiet(['kwriteconfig6', '--file', 'kwinrulesrc', '--group', group, '--key', key, str(value)])

    order = []
    for key in ('Order', 'rules'):
        value = query(['kreadconfig6', '--file', 'kwinrulesrc', '--group', 'General', '--key', key], optional=True).strip()
        if value:
            order = [item for item in value.split(',') if item]
            break
    rules = []
    for group, window, title in OVERLAY_RULES:
        rules.append((group, dict(Description=title, wmclass=window, wmclasscomplete='false', wmclassmatch=2,
                                  screen=0, screenrule=3)))
    for group, values in rules:
        for key, value in values.items():
            put(group, key, value)
        if group not in order:
            order.append(group)
    put('General', 'Order', ','.join(order))
    # KWin 6 reads Order; older versions read these two.
    put('General', 'rules', ','.join(order))
    put('General', 'count', len(order))
    run_quiet(['gdbus', 'call', '--session', '--dest', 'org.kde.KWin', '--object-path', '/KWin',
               '--method', 'org.kde.KWin.reconfigure'])


def run_quiet(argv):
    query(argv)


def save_windows():
    """Same places of the Janelas page; one that the person already saved stays as it is."""
    # On Callas OS the Central of the profile reaches this file by a link, with its own version of that one.
    places = Path(sys.argv[0]).absolute().with_name('callas-lugares.py')
    try:
        print(query([sys.executable, str(places if places.is_file() else HERE / places.name), '--guardar-novos', *WINDOW_KEYS]).strip())
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'O lugar das janelas não foi guardado: {error}')


def screen_rates():
    """Rate in use and modes of the same resolution, for each connected screen."""
    screens = {}
    for item in outputs():
        modes = item.get('modes') or ()
        current = next((mode for mode in modes if mode['id'] == item.get('currentModeId')), None)
        if current:
            screens[item['name']] = current, [mode for mode in modes if mode['size'] == current['size']]
    return screens


def set_rates(chosen):
    """Only the Hz change; resolution, scale and place stay. If a screen refuses, all go back."""
    screens, wanted = screen_rates(), {}
    for name, rate in chosen.items():
        if name not in screens:
            raise RuntimeError('Os monitores mudaram. Atualize a lista novamente.')
        wanted[name] = next((mode for mode in screens[name][1] if abs(mode['refreshRate'] - rate) < .01), None)
        if wanted[name] is None:
            raise RuntimeError(f'{name} não oferece {rate:.0f} Hz nesta resolução.')

    def ask(modes):
        query(['kscreen-doctor', *(f"output.{name}.mode.{mode['id']}" for name, mode in modes.items())])
    if not wanted:
        return
    try:
        ask(wanted)
        for _ in range(12):  # The screen takes a moment to come back.
            now = screen_rates()
            if all(name in now and abs(now[name][0]['refreshRate'] - mode['refreshRate']) < .01 for name, mode in wanted.items()):
                return
            time.sleep(.25)
        raise RuntimeError('A tela não aceitou.')
    except RuntimeError as error:
        with contextlib.suppress(Exception):
            ask({name: screens[name][0] for name in wanted})
        raise RuntimeError(f'Os Hz não mudaram e tudo voltou como estava. {error}') from error


def apply_monitor(monitor, options):
    unknown = set(options) - set(MONITOR_OPTIONS)
    if unknown:
        raise ValueError('Opção de monitor desconhecida.')
    if shutil.which('xrandr'):
        # Steam and X11 overlays ask Xwayland, not KWin, for the primary screen.
        query(['xrandr', '--output', monitor, '--primary'], optional=True)
    if 'painel' in options:
        move_desktop(monitor)
    if 'overlays' in options:
        kwin_rules()
    if 'janelas' in options:
        save_windows()
    if 'login' in options:
        if login_account() is None:
            print('Tela de login: este sistema não usa a configuração de monitores do KDE, então ela não foi alterada.')
            return
        time.sleep(1)  # KWin saves the new order shortly after applying it.
        root('--root-login', str(CONFIG / 'kwinoutputconfig.json'))


# --- sem uso ----------------------------------------------------------------

POWER_PROFILES = ('AC', 'Battery', 'LowBattery')
# Choice → (file, groups, key, on, off). The first key tells how the computer is now; without it, KDE does it.
IDLE = {
    'bloqueio': [('kscreenlockerrc', ('Daemon',), key, 'true', 'false') for key in ('Autolock', 'LockOnResume')],
    'tela': [('powerdevilrc', (profile, 'Display'), key, 'true', 'false')
             for profile in POWER_PROFILES for key in ('TurnOffDisplayWhenIdle', 'DimDisplayWhenIdle')],
    'suspender': [('powerdevilrc', (profile, 'SuspendAndShutdown'), 'AutoSuspendAction', '1', '0') for profile in POWER_PROFILES],
}


def idle_key(file, groups, key):
    return ['--file', file, *(word for group in groups for word in ('--group', group)), '--key', key]


def idle_value(file, groups, key):
    return query(['kreadconfig6', *idle_key(file, groups, key)]).strip()


def idle_state():
    return {name: idle_value(*keys[0][:3]) != keys[0][4] for name, keys in IDLE.items()}


def set_idle(name, on, *, missing=False):
    """KDE rereads the files at once. With missing, what the person already wrote stays."""
    for file, groups, key, yes, no in IDLE[name]:
        if not missing or not idle_value(file, groups, key):
            query(['kwriteconfig6', *idle_key(file, groups, key), yes if on else no])


def reload_idle():
    for service, path, method in (('org.kde.screensaver', '/ScreenSaver', 'org.kde.screensaver.configure'),
                                  ('org.kde.Solid.PowerManagement', '/org/kde/Solid/PowerManagement',
                                   'org.kde.Solid.PowerManagement.refreshStatus')):
        query(['gdbus', 'call', '--session', '--dest', service, '--object-path', path, '--method', method], optional=True)


def idle_default():
    """Callas OS stays awake and unlocked until the person asks otherwise. Only once, and only there."""
    mark = STATE / 'descanso-padrao'
    if (HERE / 'portable.json').is_file() or mark.is_file():
        return
    for name in IDLE:
        set_idle(name, False, missing=True)
    reload_idle()
    write(mark, '1\n')


# --- discos ----------------------------------------------------------------

def fstab_entries(text):
    """UUID → (mount point, managed here) for every UUID line."""
    found = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[0].startswith('UUID='):
            found[fields[0][5:].strip('"').lower()] = (fields[1], MOUNT_MARK in fields[3].split(','))
    return found


def disks():
    """Linux partitions on internal disks other than the system one."""
    tree = json.loads(query(['lsblk', '-J', '-b', '-o', 'NAME,PATH,SIZE,FSTYPE,UUID,LABEL,TYPE,MODEL,RM,HOTPLUG,MOUNTPOINTS']))
    entries = fstab_entries(FSTAB.read_text(encoding='utf-8'))
    result = []
    for disk in tree['blockdevices']:
        parts, queue = [], [disk]
        while queue:
            item = queue.pop(0)
            parts.append(item)
            queue += item.get('children', [])
        mounts = {point for part in parts for point in part.get('mountpoints') or () if point}
        if disk.get('type') != 'disk' or mounts & {'/', '/usr', '/boot', '/boot/efi', '/efi', '/sysroot', '/home', '/var', '/etc', '[SWAP]'}:
            continue
        for part in parts:
            if part.get('fstype') not in MOUNT_TYPES or not part.get('uuid') or part.get('type') not in ('disk', 'part'):
                continue
            point, managed = entries.get(part['uuid'].lower(), ('', False))
            result.append(dict(uuid=part['uuid'], path=part['path'], size=part['size'], fstype=part['fstype'],
                               label=part.get('label') or '', model=(disk.get('model') or 'Disco').strip(),
                               mounted=next((item for item in part.get('mountpoints') or () if item), ''),
                               automatic=point, managed=managed))
    return result


def mount_base():
    # /mnt is a link to /var/mnt on image-based systems.
    return Path('/mnt').resolve()


def root(*arguments):
    run(['sudo', '-A', '--', '/usr/bin/python3', '-I', str(Path(__file__).resolve()), *arguments], cwd='/')


def save_fstab(text):
    write(FSTAB.with_name('fstab.callas-anterior'), FSTAB.read_bytes())
    write(FSTAB, text)
    if shutil.which('restorecon'):
        query(['restorecon', str(FSTAB)], optional=True)
    query(['systemctl', 'daemon-reload'], optional=True)


def root_mount(uuid, name, user):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,31}', name):
        raise ValueError('Use um nome com letras, números, hífen ou sublinhado, sem espaços.')
    account = pwd.getpwuid(int(user))
    if account.pw_uid == 0:
        raise ValueError('Usuário inválido.')
    disk = next((item for item in disks() if item['uuid'] == uuid), None)
    if disk is None:
        raise ValueError('Esse disco não está disponível. Atualize a lista.')
    if disk['automatic']:
        raise ValueError('Esse disco já monta sozinho em ' + disk['automatic'])
    before = FSTAB.read_text(encoding='utf-8')
    target = mount_base() / name
    used = {os.path.realpath(line.split()[1]) for line in before.splitlines()
            if len(line.split()) > 1 and not line.lstrip().startswith('#')}
    if str(target) in used or os.path.ismount(target) or target.is_symlink() or (target.is_dir() and any(target.iterdir())):
        raise ValueError(f'O nome {name} já está em uso. Escolha outro.')
    if disk['mounted']:
        try:
            query(['umount', disk['path']])
        except RuntimeError:
            raise RuntimeError('O disco está em uso. Feche os programas que usam esse disco e tente de novo.') from None
    target.mkdir(parents=True, exist_ok=True)
    check = 2 if disk['fstype'] == 'ext4' else 0
    line = f'UUID={uuid} {target} {disk["fstype"]} defaults,nosuid,nodev,nofail,x-systemd.device-timeout=5,{MOUNT_MARK} 0 {check}\n'
    save_fstab(before + ('' if before.endswith('\n') or not before else '\n') + line)
    try:
        query(['mount', str(target)])
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        save_fstab(before)
        target.rmdir()
        raise RuntimeError(f'O disco não montou, e nada foi alterado. {error}') from error
    # A new disk belongs to root; without this Steam cannot create its library.
    if target.stat().st_uid == 0:
        os.chown(target, account.pw_uid, account.pw_gid)
    print(f'Pronto: montado em {target} e vai montar sozinho a cada início.')


def root_unmount(uuid):
    before = FSTAB.read_text(encoding='utf-8')
    point, managed = fstab_entries(before).get(uuid.lower(), ('', False))
    if not managed:
        raise ValueError('Essa montagem não foi criada pela Central.')
    save_fstab(''.join(line for line in before.splitlines(keepends=True)
                       if not (line.split()[:1] and line.split()[0].strip('"').lower() == 'uuid=' + uuid.lower()
                               and MOUNT_MARK in line)))
    print(f'{point} não monta mais sozinho. Seus arquivos continuam no disco.')


def login_account():
    """Account of a login screen drawn by KWin; an X11 one ignores its settings."""
    manager = Path(os.path.realpath('/etc/systemd/system/display-manager.service')).name
    try:
        if manager.startswith('plasmalogin'):
            return pwd.getpwnam('plasmalogin')
        if manager.startswith('sddm'):
            files = [*sorted(Path('/usr/lib/sddm/sddm.conf.d').glob('*.conf')),
                     *sorted(Path('/etc/sddm.conf.d').glob('*.conf')), Path('/etc/sddm.conf')]
            server = ''
            for path in files:
                if path.is_file():
                    for value in re.findall(r'(?m)^\s*DisplayServer\s*=\s*(\S+)', path.read_text(errors='replace')):
                        server = value
            if server.startswith('wayland'):
                return pwd.getpwnam('sddm')
    except (KeyError, OSError):
        pass
    return None


def root_login(source):
    """Copy the monitor layout to the account that draws the login screen."""
    account = login_account()
    if account is None:
        raise RuntimeError('Não reconheci a tela de login deste sistema.')
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        if os.fstat(stream.fileno()).st_uid != int(os.environ.get('SUDO_UID', '-1')):
            raise ValueError('O arquivo de monitores não pertence a você.')
        data = stream.read(4 * 1024 * 1024)
    json.loads(data)
    folder = Path(account.pw_dir) / '.config'
    if folder.is_symlink() or not Path(account.pw_dir).is_dir():
        raise RuntimeError('A pasta da tela de login não é segura para alterar.')
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / 'kwinoutputconfig.json'
    write(target, data)
    for path in (folder, target):
        os.chown(path, account.pw_uid, account.pw_gid, follow_symlinks=False)
    if shutil.which('restorecon'):
        query(['restorecon', '-R', str(folder)], optional=True)
    print('Tela de login: usa os mesmos monitores a partir da próxima entrada.')


def root_risemode(action):
    if action == 'on':
        write(RISE_RULE, 'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="aa88", ATTRS{idProduct}=="8666", '
                         'MODE="0660", TAG+="uaccess"\n')
    else:
        RISE_RULE.unlink(missing_ok=True)
    query(['udevadm', 'control', '--reload-rules'])
    query(['udevadm', 'trigger', '--subsystem-match=hidraw'])


# --- Callas OS on the phone (remoto/callas-remoto.py) --------------------------

def cable_card(card):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,15}', card) or not Path('/sys/class/net', card, 'device').exists():
        raise ValueError('Placa de rede inválida.')
    if Path('/sys/class/net', card, 'wireless').exists():
        raise ValueError('O computador está no Wi-Fi. Para ligar à distância ele precisa estar no cabo de rede.')


def wake_on_lan(card, on):
    """The network card keeps listening with the computer off, now and after each start."""
    cable_card(card)
    connection = query(['nmcli', '-g', 'GENERAL.CON-UUID', 'device', 'show', card], optional=True).strip()
    if not connection:
        raise RuntimeError('Esta conexão não é controlada pelo NetworkManager.')
    query(['nmcli', 'connection', 'modify', connection, '802-3-ethernet.wake-on-lan', 'magic' if on else 'default'])
    # The connection receives it at the next start; the card, now.
    import array, fcntl, socket, struct
    order = array.array('B', struct.pack('III6s2x', 6, 0, 32 if on else 0, b''))  # ETHTOOL_SWOL, WAKE_MAGIC
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            fcntl.ioctl(probe, 0x8946, struct.pack('16sP', card.encode(), order.buffer_info()[0]))
        except OSError:
            if on:
                raise RuntimeError('Esta placa de rede não liga o computador pelo cabo.') from None


def wake_signal(frame):
    """(address it calls, who sent it) when the frame is the signal that turns a computer on, or None."""
    place = frame.find(b'\xff' * 6, 14)
    while place >= 0:
        address = frame[place + 6:place + 12]
        if address != b'\xff' * 6 and len(address) == 6 and frame[place + 6:place + 102] == address * 16:
            sender = '.'.join(map(str, frame[26:30])) if frame[12:14] == b'\x08\x00' else ''
            return ':'.join(f'{byte:02X}' for byte in address), sender
        place = frame.find(b'\xff' * 6, place + 1)
    return None


def hear_wake_signal(card, seconds=60):
    """With the computer on, sees the signal arrive: that way the Alexa is checked without turning anything off."""
    import socket
    cable_card(card)
    mine = Path('/sys/class/net', card, 'address').read_text().strip().upper()
    other, end = {}, time.monotonic() + seconds
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3)) as ears:  # ETH_P_ALL: before any firewall
        ears.bind((card, 0))
        while (left := end - time.monotonic()) > 0:
            ears.settimeout(left)
            try:
                frame, origin = ears.recvfrom(2048)
            except TimeoutError:
                break
            found = wake_signal(frame) if origin[2] != socket.PACKET_OUTGOING else None
            if found and found[0] == mine:
                return {'chegou': True, 'de': found[1]}
            if found:
                other = {'outro': found[0], 'de': found[1]}
    return {'chegou': False, **other}


class WrongPassword(ValueError):
    pass


def login_screen():
    """The door through which the login screen hands SDDM what was typed. /tmp belongs to everybody, so what counts is
    who answers: only the SDDM of the system receives a password."""
    import socket, struct
    service = query(['systemctl', 'show', 'sddm', '-p', 'MainPID', '--value'], optional=True).strip()
    if service in ('', '0'):
        raise RuntimeError('A tela de login deste sistema não recebe a senha pelo celular. Digite no computador.')
    for path in Path('/tmp').glob('sddm-*'):
        if path.name.startswith('sddm-auth-'):
            continue  # SDDM talking to its own helper
        door = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        door.settimeout(14)
        try:
            door.connect(str(path))
            pid, uid, _group = struct.unpack('3i', door.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid == 0 and pid == int(service):
                return door
        except OSError:
            pass  # left by a login screen that ended
        door.close()
    raise RuntimeError('A tela de login ainda não abriu. Tente de novo em alguns segundos.')


def login(user, password):
    """Same as typing in the login screen: SDDM checks the password and opens the session. Without it, nothing opens."""
    import struct
    if not password or len(password) > 512 or not password.isprintable():
        raise WrongPassword('Senha errada.')
    plasma = [path for path in sorted(Path('/usr/share/wayland-sessions').glob('plasma*.desktop'))]
    if not plasma:
        raise RuntimeError('Não encontrei a sessão do Plasma.')
    session = next((path for path in plasma if path.stem == 'plasma'), plasma[0])

    def text(value):
        data = value.encode('utf-16-be')
        return struct.pack('>I', len(data)) + data
    locked = False
    with login_screen() as door, door.makefile('rb') as answers:
        # src/common/Messages.h of SDDM: 1 is Login; in the session, 2 is Wayland.
        door.sendall(struct.pack('>I', 1) + text(user) + text(password) + struct.pack('>I', 2) + text(str(session)))
        try:
            while len(head := answers.read(4)) == 4:
                match int.from_bytes(head, 'big'):
                    case 2:
                        return
                    case 3 if locked:
                        raise RuntimeError('Muitas senhas erradas. O Linux bloqueou novas tentativas por alguns minutos.')
                    case 3:
                        raise WrongPassword('Senha errada.')
                    case 4:
                        size = int.from_bytes(answers.read(4), 'big')
                        said = answers.read(size).decode('utf-16-be', 'replace') if size < 1 << 16 else ''
                        locked = locked or bool(re.search(r'lock|bloque', said, re.I))
                    case _:
                        break
        except TimeoutError:
            pass
    raise RuntimeError('A tela de login não respondeu. Tente de novo.')


def root_login_session():
    user = pwd.getpwuid(int(os.environ['SUDO_UID']))
    if user.pw_uid < 1000:
        raise ValueError('Usuário inválido.')
    login(user.pw_name, sys.stdin.buffer.read(4096).decode())


def root_remote(action, card=''):
    if action == 'ouvir':
        print(json.dumps(hear_wake_signal(card)), flush=True)
    elif action in ('acordar', 'padrao'):
        wake_on_lan(card, action == 'acordar')
    else:
        query(['systemctl', {'desligar': 'poweroff', 'reiniciar': 'reboot', 'suspender': 'suspend'}[action], '--ignore-inhibitors'])


def host():
    """Platform for command-line use; the interface passes the one it already knows."""
    if not (HERE / 'portable.json').is_file():
        return {'family': 'arch', 'manager': 'pacman', 'native': True}
    import runpy
    return runpy.run_path(str(HERE / 'callas-central-portable.py'))['host_platform']()


def main(arguments):
    if arguments and arguments[0].startswith('--root-'):
        if os.geteuid() != 0:
            raise ValueError('Esta etapa requer autorização administrativa.')
        match arguments:
            case ['--root-mount', uuid, name, user]:
                root_mount(uuid, name, user)
            case ['--root-unmount', uuid]:
                root_unmount(uuid)
            case ['--root-login', source]:
                root_login(source)
            case ['--root-risemode', ('on' | 'off') as action]:
                root_risemode(action)
            case ['--root-ventoy', ('idioma' | 'remover') as action]:
                root_ventoy(action)
            case ['--root-ventoy', 'instalar', archive, digest]:
                root_ventoy('instalar', archive, digest)
            case ['--root-pacote', ('instalar' | 'remover') as action, name]:
                root_package(action, name)
            case ['--root-perifericos', ('on' | 'off') as action]:
                root_peripherals(action)
            case ['--root-remoto', ('acordar' | 'padrao' | 'ouvir') as action, card]:
                root_remote(action, card)
            case ['--root-remoto', ('roda' | 'sem-roda') as action]:
                root_wheel(action == 'roda')
            case ['--root-remoto', 'senha']:
                root_login_session()
            case ['--root-remoto', ('desligar' | 'reiniciar' | 'suspender') as action]:
                root_remote(action)
            case ['--root-callas-os', user]:
                root_callas_os(user)
            case _:
                raise ValueError('Operação inválida.')
        return
    if os.geteuid() == 0:
        raise ValueError('Execute como o usuário da sessão gráfica.')
    match arguments:
        case ['--open-code', *uris]:
            raise SystemExit(launch_opencode(uris))
        case ['--list']:
            print(json.dumps(rows(host()), ensure_ascii=False))
        case ['--install', key]:
            install(key, host())
        case ['--atualizacoes']:
            print(json.dumps(available_updates(host()), ensure_ascii=False))
        case ['--update-all']:
            update_all(host())
        case ['--relogio-jogos']:
            print(json.dumps(corner_state(), ensure_ascii=False))
        case ['--relogio-jogos', name, value]:
            set_corner(name, value)
            print(json.dumps(corner_state(), ensure_ascii=False))
        case ['--cursor']:
            apply_cursor()
        case ['--remove', key]:
            remove(key)
        case ['--callas-os', ('com-solaar' | 'sem-solaar') as solaar]:
            provision_peripherals(solaar == 'sem-solaar')
            update_programs()
        case ['--programas']:
            update_programs()
        case ['--limpar-painel']:
            finish_panel()
        case ['--dependencies', *keys]:
            install_dependencies(keys, host())
        case ['--nvibrant', level]:
            set_nvibrant(int(level))
            print(f'Intensidade: {level}%.')
        case ['--videos']:
            print(json.dumps({'monitors': [dict(id=item['id'], name=item['name'] or f'Monitor {item["screen"] + 1}',
                                                total=len(item['videos']), active=item['active']) for item in video_lists()],
                              'automatic': sync_enabled()}, ensure_ascii=False))
        case ['--videos-renovar']:
            renew_video()
        case ['--videos-copy', source]:
            copy_videos(source)
        case ['--videos-sync']:
            sync_videos()
        case ['--videos-auto', ('on' | 'off') as state]:
            sync_automatic(state == 'on')
        case ['--descanso']:
            print(json.dumps(idle_state()))
        case ['--descanso', name, ('sim' | 'nao') as state] if name in IDLE:
            set_idle(name, state == 'sim')
            reload_idle()
            print(json.dumps(idle_state()))
        case ['--descanso-padrao']:
            idle_default()
        case ['--hz', rates]:
            set_rates({str(name): float(rate) for name, rate in json.loads(rates).items()})
        case ['--disks']:
            print(json.dumps(disks(), ensure_ascii=False))
        case ['--mount', uuid, name]:
            root('--root-mount', uuid, name, str(os.getuid()))
        case ['--ligar-pela-rede', card, ('sim' | 'nao') as state]:
            root('--root-remoto', 'acordar' if state == 'sim' else 'padrao', card)
        case ['--ouvir-sinal', card]:
            root('--root-remoto', 'ouvir', card)
        case ['--unmount', uuid]:
            root('--root-unmount', uuid)
        case _:
            raise ValueError('Operação inválida.')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
