#!/usr/bin/python3
"""Give the shortcuts of Steam games their own icons.

Steam saves the icon of a game in the profile only while it installs that game. In a library
that came from another disk or another Linux that never happens, and the shortcut is created
with the icon of Steam itself. The identity of the real icon is in Steam's own local catalog.
"""
import fcntl
import json
import mmap
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request

HOME = Path.home()


def folder(variable, default):
    value = os.environ.get(variable, '')
    return Path(value) if value.startswith('/') else HOME / default


DATA = folder('XDG_DATA_HOME', '.local/share')
CONFIG = folder('XDG_CONFIG_HOME', '.config')
RUNTIME = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
UNITS = CONFIG / 'systemd/user'
UNIT = 'callas-icones-steam'
ICONS = DATA / 'icons/hicolor'
MENU = DATA / 'applications'
STEAM_FOLDERS = (HOME / '.steam/root', HOME / '.steam/steam', DATA / 'Steam', HOME / '.local/share/Steam',
                 HOME / '.var/app/com.valvesoftware.Steam/.local/share/Steam')
SERVERS = ('https://shared.fastly.steamstatic.com/community_assets/images/apps',
           'https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/apps')
GAME = re.compile(rb'(?m)^Exec=.*steam://rungameid/([1-9][0-9]{0,9})(?![0-9])')
NAME = re.compile(rb'(?m)^Name=([^\r\n]*)')
ICON = re.compile(rb'(?m)^Icon=[^\r\n]*')
GENERIC = {'', 'steam', 'steam-native', 'steam-runtime', 'steam_tray_mono', 'com.valvesoftware.Steam'}
SIZES = (16, 22, 24, 32, 48, 64, 128, 256)
MAX_IMAGE = 4 * 1024 * 1024
MAX_ENTRY = 64 * 1024


def desktop_folder():
    """The desktop has a different name in each language."""
    try:
        text = (CONFIG / 'user-dirs.dirs').read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        text = ''
    found = re.search(r'(?m)^\s*XDG_DESKTOP_DIR="([^"\n]+)"', text)
    path = Path(found[1].replace('$HOME', str(HOME), 1)) if found else HOME / 'Desktop'
    return path if path.is_absolute() else HOME / 'Desktop'


def installed_icon(name):
    return next(ICONS.glob(f'*/apps/{name}.*'), None)


def game_shortcuts():
    """Yield (path, content, game, broken) of each shortcut. Icons chosen by the person are not broken."""
    seen = set()
    for place in dict.fromkeys((desktop_folder(), MENU)):
        try:
            entries = sorted(place.glob('*.desktop'))
        except OSError:
            continue
        for path in entries:
            try:
                path = path.resolve(strict=True)
                if (path in seen or HOME.resolve() not in path.parents or not path.is_file()
                        or path.stat().st_size > MAX_ENTRY or not os.access(path, os.W_OK)):
                    continue
                seen.add(path)
                content = path.read_bytes()
            except (OSError, RuntimeError):
                continue
            main = content.split(b'\n[', 1)[0]
            game = GAME.search(main)
            if not game:
                continue
            line = ICON.search(main)
            icon = line[0][5:].decode(errors='replace').strip() if line else ''
            name = f'steam_icon_{int(game[1])}'
            yield path, content, int(game[1]), (
                (Path(icon).stem if icon.startswith('/') else icon) in GENERIC
                or icon == name and installed_icon(name) is None
                or icon.startswith('/') and not Path(icon).exists())


def steam_folders():
    found = []
    for path in STEAM_FOLDERS:
        try:
            path = path.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if path not in found and (path / 'appcache').is_dir():
            found.append(path)
    return found


def read_fields(data, start, end, names):
    """Read one binary KeyValues section; names is the string table of the newer format."""
    root = {}
    stack = [root]
    position = start

    def text():
        nonlocal position
        stop = data.find(b'\0', position, end)
        if stop < 0:
            raise ValueError('Texto incompleto no catálogo da Steam')
        value = data[position:stop].decode(errors='replace')
        position = stop + 1
        return value

    while position < end and stack:
        kind = data[position]
        position += 1
        if kind == 8:
            stack.pop()
            continue
        if names is None:
            key = text()
        else:
            key = names[struct.unpack_from('<I', data, position)[0]]
            position += 4
        if kind == 0:
            child = {}
            stack[-1][key.lower()] = child
            stack.append(child)
        elif kind == 1:
            stack[-1][key.lower()] = text()
        elif kind in (2, 3, 4, 6):
            position += 4
        elif kind in (7, 10):
            position += 8
        else:
            raise ValueError('Campo desconhecido no catálogo da Steam')
    return root


def icon_names(fields):
    common = fields.get('appinfo', fields).get('common', {})
    return tuple(value if isinstance(value := common.get(key), str) and re.fullmatch('[0-9a-f]{40}', value) else None
                 for key in ('clienticon', 'icon'))


def shard(game):
    """Steam spreads the games over 256 files by this number."""
    value = game
    for factor in (0x85EBCA6B, 0xC2B2AE35):
        value ^= value >> (16 if factor == 0x85EBCA6B else 13)
        value = value * factor & 0xFFFFFFFF
    return (value ^ value >> 16) & 0xFF


def shard_icons(folder, games):
    """The same answer from appcache/appinfo/appinfo_XX.vdf, which replaced the single file in November 2026."""
    found = {}
    for number in sorted({shard(game) for game in games}):
        path = next((path for name in (f'{number:02x}', f'{number:02X}')
                     if (path := folder / f'appinfo_{name}.vdf').is_file()), None)
        if path is None:
            continue
        data = path.read_bytes()
        magic, _, _, _, count, index, _, strings = struct.unpack_from('<8I', data)
        if magic != 0x0756442A:
            raise ValueError('Formato novo do catálogo da Steam')
        table = 44 + index
        start = table + strings
        names = [name.decode(errors='replace') for name in data[table:start].split(b'\0')]
        position = 44
        for _ in range(count):
            game, offset, size, summary = struct.unpack_from('<4I', data, position)
            position += 16 + summary
            if game in games:
                found[game] = icon_names(read_fields(data, start + offset + 20, start + offset + size, names))
    return found


def game_icons(steam, games):
    """Return {game: (client icon, small icon)} from Steam's local catalog, without the internet."""
    path = steam / 'appcache/appinfo.vdf'
    found = shard_icons(steam / 'appcache/appinfo', games)
    if found or not path.is_file():
        return found
    with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        magic = struct.unpack_from('<I', data, 0)[0]
        position, end, names = 8, len(data), None
        if magic == 0x07564429:
            end = struct.unpack_from('<Q', data, 8)[0]
            position = 16
            names = [name.decode(errors='replace') for name in data[end + 4:].split(b'\0')]
        elif magic != 0x07564428:
            raise ValueError('Formato novo do catálogo da Steam')
        while position + 8 <= end and len(found) < len(games):
            game, size = struct.unpack_from('<II', data, position)
            if not game:
                break
            position += 8
            if game in games:
                found[game] = icon_names(read_fields(data, position + 60, position + size, names))
            position += size
    return found


def image(steam, game, digest, suffix):
    """The copy that Steam already has, or the one from Steam's own image server.

    The name is not always the SHA-1 of the content: Steam recompresses some images.
    """
    for path in (steam / 'steam/games' / (digest + suffix), steam / 'appcache/librarycache' / str(game) / (digest + suffix)):
        try:
            if 0 < path.stat().st_size <= MAX_IMAGE:
                return path.read_bytes()
        except OSError:
            pass
    for server in SERVERS:
        try:
            request = urllib.request.Request(f'{server}/{game}/{digest}{suffix}', headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(request, timeout=8) as response:
                content = response.read(MAX_IMAGE + 1)
                if 0 < len(content) <= MAX_IMAGE:
                    return content
        except (OSError, ValueError):
            pass
    return None


def save_icon(content, name):
    """Save the largest drawing in the file as PNG, where the KDE looks for icons."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage, QImageReader
    source = QBuffer()
    source.setData(QByteArray(content))
    source.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(source)
    drawings = []
    for index in range(max(1, reader.imageCount())):
        if index and not reader.jumpToImage(index):
            break
        drawing = reader.read()
        if not drawing.isNull():
            drawings.append(drawing)
    if not drawings:
        return False
    # In a tie, the drawing with more colors.
    drawing = max(drawings, key=lambda item: (item.width() * item.height(), item.depth()))
    drawing = drawing.convertToFormat(QImage.Format.Format_ARGB32)
    side = max(drawing.width(), drawing.height())
    size = max((value for value in SIZES if value <= side), default=SIZES[0])
    if (drawing.width(), drawing.height()) != (size, size):
        drawing = drawing.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    target = ICONS / f'{size}x{size}/apps/{name}.png'
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='.callas-') as temporary:
        ready = Path(temporary) / target.name
        if not drawing.save(str(ready), 'PNG'):
            return False
        os.replace(ready, target)
    os.utime(ICONS)
    return True


def set_icon(path, content, name):
    """Write in the same file: its permission and its place on the desktop stay."""
    main, separator, rest = content.partition(b'\n[')
    line = b'Icon=' + name.encode()
    if ICON.search(main):
        main = ICON.sub(line, main, count=1)
    else:
        main = main.rstrip(b'\r\n') + b'\n' + line + (b'' if separator else b'\n')
    if path.read_bytes() == content:
        path.write_bytes(main + separator + rest)


def query(*command):
    if not shutil.which(command[0]):
        return False
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=30, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def small_icon(steam, game):
    """The small icon of Steam's own list, for when the catalog does not answer."""
    for path in sorted((steam / 'appcache/librarycache' / str(game)).glob('*.jpg')):
        if re.fullmatch('[0-9a-f]{40}', path.stem) and path.stat().st_size <= MAX_IMAGE:
            return path.read_bytes()
    return None


def refresh_plasma():
    """Plasma remembers which icons do not exist; this makes it look again."""
    query('gdbus', 'emit', '--session', '--object-path', '/KIconLoader', '--signal', 'org.kde.KIconLoader.iconChanged', '0')


def fix():
    """Return how many shortcuts received the icon of their game, and the games without one."""
    shortcuts = [entry[:3] for entry in game_shortcuts() if entry[3]]
    if not shortcuts:
        return 0, set()
    ready = {game for _, _, game in shortcuts if installed_icon(f'steam_icon_{game}')}
    for steam in steam_folders():
        missing = {game for _, _, game in shortcuts} - ready
        if not missing:
            break
        try:
            icons = game_icons(steam, missing)
        except (OSError, ValueError, IndexError, struct.error) as error:
            print(f'Ícones da Steam: {error}', file=sys.stderr)
            icons = {}
        for game in missing:
            client, small = icons.get(game, (None, None))
            for read in (lambda: client and image(steam, game, client, '.ico'), lambda: small and image(steam, game, small, '.jpg'),
                         lambda: small_icon(steam, game)):
                content = read()
                if content and save_icon(content, f'steam_icon_{game}'):
                    ready.add(game)
                    break
    fixed = [entry for entry in shortcuts if entry[2] in ready]
    if fixed:
        refresh_plasma()  # Before the shortcuts change.
        for path, content, game in fixed:
            set_icon(path, content, f'steam_icon_{game}')
        if any(path.parent == MENU for path, _, _ in fixed):
            query('kbuildsycoca6')
    failed = {game for _, _, game in shortcuts} - ready
    for game in sorted(failed):
        print(f'Ícones da Steam: não encontrei o ícone do jogo {game}.', file=sys.stderr)
    return len(fixed), failed


def report():
    """Fix on request and say, game by game, what happened."""
    before = list(game_shortcuts())
    if not before:
        print(f'Não encontrei atalhos de jogos da Steam em {desktop_folder()} nem no menu.')
        return
    _, failed = fix()
    if not any(entry[3] for entry in before):
        # The files are right: only the screen may be late.
        refresh_plasma()
        for path, *_ in before:
            os.utime(path)
    lines = {}
    for _, content, game, broken in before:
        name = NAME.search(content)
        name = name[1].decode(errors='replace').strip() if name else f'Jogo {game}'
        state = ('não encontrei o ícone. Abra a Steam, entre na sua conta e tente de novo.' if game in failed else
                 'ícone corrigido.' if broken else 'já estava com o ícone próprio.')
        if broken or (name, game) not in lines:
            lines[name, game] = state
    print('\n'.join(f'{name}: {state}' for (name, _), state in sorted(lines.items(), key=lambda item: item[0][0].casefold())))


def installed_games():
    """Steam games on every disk, the last one played first."""
    folders, games = [], {}
    for steam in steam_folders():
        folders.append(steam)
        try:
            text = (steam / 'steamapps/libraryfolders.vdf').read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        folders += [Path(value.replace('\\\\', '\\')) for value in re.findall(r'"path"\s+"([^"]+)"', text)]
    for place in dict.fromkeys(folders):
        try:
            manifests = sorted((place / 'steamapps').glob('appmanifest_*.acf'))
        except OSError:
            continue
        for path in manifests:
            try:
                text = path.read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
            fields = {key.lower(): value for key, value in re.findall(r'"(appid|name|LastPlayed)"\s+"([^"]*)"', text, re.I)}
            name, game = fields.get('name', '').strip(), fields.get('appid', '')
            if (name and re.fullmatch('[1-9][0-9]{0,9}', game)
                    and not re.match(r'Proton\b|Steam Linux Runtime|Steamworks Common', name)):
                played = fields.get('lastplayed', '0')
                games[game] = (-int(played) if played.isdecimal() else 0, name.casefold(), {'id': game, 'name': name})
    return [entry[2] for entry in sorted(games.values(), key=lambda entry: entry[:2])]


def watch():
    """Shortcuts created later are fixed at once; nothing stays open in the meantime."""
    def quoted(value):
        return str(value).replace('%', '%%')
    units = {
        '.service': '[Unit]\nDescription=Ícones dos jogos da Steam (Callas OS)\nStartLimitIntervalSec=0\n\n'
                    '[Service]\nType=oneshot\nExecStartPre=/usr/bin/sleep 2\n'
                    f'ExecStart="{quoted(sys.executable)}" "{quoted(Path(__file__).resolve())}" --corrigir\n',
        '.path': '[Unit]\nDescription=Observa os atalhos dos jogos da Steam (Callas OS)\n\n'
                 f'[Path]\nPathChanged={quoted(desktop_folder())}\nPathChanged={quoted(MENU)}\n\n'
                 '[Install]\nWantedBy=default.target\n'}
    changed = False
    for suffix, text in units.items():
        path = UNITS / (UNIT + suffix)
        if not path.is_file() or path.read_text(encoding='utf-8') != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
            changed = True
    if changed:
        query('systemctl', '--user', 'daemon-reload')
        query('systemctl', '--user', 'enable', UNIT + '.path')
        query('systemctl', '--user', 'restart', UNIT + '.path')


def remove():
    """The icons stay: the shortcuts use them."""
    if (UNITS / (UNIT + '.path')).exists():
        query('systemctl', '--user', 'disable', '--now', UNIT + '.path')
    for suffix in ('.path', '.service'):
        (UNITS / (UNIT + suffix)).unlink(missing_ok=True)
    query('systemctl', '--user', 'daemon-reload')


def main():
    if os.geteuid() == 0:
        raise ValueError('Uso interno na sessão do usuário.')
    if sys.argv[1:] == ['--remover']:
        return remove()
    if sys.argv[1:] == ['--jogos']:
        return print(json.dumps(installed_games()))
    if sys.argv[1:] not in (['--corrigir'], ['--iniciar'], ['--relatorio']):
        raise ValueError('Uso: --corrigir, --iniciar, --relatorio, --jogos ou --remover')
    with open(RUNTIME / (UNIT + '.lock'), 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if sys.argv[1] == '--iniciar':
            watch()
        if sys.argv[1] == '--relatorio':
            return report()
        count, _ = fix()
    if count:
        print(f'{count} atalho(s) de jogos da Steam com o ícone corrigido.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as error:
        print(f'Ícones da Steam: {error}', file=sys.stderr)
        sys.exit(1)
