"""Shortcuts of Steam games that came from another disk receive the icon of the game."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
import zlib
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
SOURCE = Path(__file__).resolve().parents[1] / 'central/callas-icones-steam.py'
SHORTCUT = '[Desktop Entry]\nName=Jogo\nExec=steam steam://rungameid/{}\nIcon={}\nTerminal=false\nType=Application\n'


def picture(size, color, kind='PNG'):
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QColor, QImage
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(QColor(color))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, kind)
    return bytes(buffer.data())


def ico(*drawings):
    offset, table, body = 6 + 16 * len(drawings), b'', b''
    for size, data in drawings:
        table += struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(data), offset + len(body))
        body += data
    return struct.pack('<HHH', 0, 1, len(drawings)) + table + body


def shards(folder, games, module):
    """The format of November 2026: https://github.com/xPaw/SteamAppInfo#shard-files-version-42"""
    folder.mkdir(exist_ok=True)
    for number in {module.shard(game) for game in games}:
        names, index, data = [], b'', b''
        mine = [game for game in games if module.shard(game) == number]
        for game in mine:
            entry = bytes(20) + catalog({game: games[game]}, names=names)
            summary = bytes(4 + 4 + 8 + 1 + 20 + 4 + 4 + 1) + struct.pack('<II', 1, 99) + bytes(13) + b'BR\0'
            index += struct.pack('<IIII', game, len(data), len(entry), len(summary)) + summary
            data += entry
        table = b''.join(name.encode() + b'\0' for name in names)
        header = struct.pack('<9I', 0x0756442A, 1, number, 256, len(mine), len(index), len(names), len(table), len(data))
        checked = struct.pack('<I', zlib.crc32(index + table))
        (folder / f'appinfo_{number:02x}.vdf').write_bytes(
            header + checked + struct.pack('<I', zlib.crc32(header + checked)) + index + table + data)


def catalog(games, new=True, names=None):
    """The same layout as Steam's appcache/appinfo.vdf, in its two formats; with names, only the data of one game."""
    alone = names is not None
    names = names if alone else []

    def key(name):
        if not new:
            return name.encode() + b'\0'
        if name not in names:
            names.append(name)
        return struct.pack('<I', names.index(name))

    def section(fields):
        result = b''
        for name, value in fields.items():
            if isinstance(value, dict):
                result += b'\0' + key(name) + section(value)
            elif isinstance(value, int):
                result += b'\x02' + key(name) + struct.pack('<i', value)
            else:
                result += b'\x01' + key(name) + value.encode() + b'\0'
        return result + b'\x08'
    if alone:
        [(game, common)] = games.items()
        return section({'appinfo': {'appid': game, 'common': common, 'extended': {'icon': 'x'}}})
    body = b''
    for game, common in games.items():
        data = bytes(60) + section({'appinfo': {'appid': game, 'common': common, 'extended': {'icon': 'x'}}})
        body += struct.pack('<II', game, len(data)) + data
    body += bytes(4)
    if not new:
        return struct.pack('<II', 0x07564428, 1) + body
    table = struct.pack('<I', len(names)) + b''.join(name.encode() + b'\0' for name in names)
    return struct.pack('<IIQ', 0x07564429, 1, 16 + len(body)) + body + table


class SteamIconsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.desktop = self.home / 'Área de trabalho'
        self.steam = self.home / '.local/share/Steam'
        self.menu = self.home / '.local/share/applications'
        for path in (self.desktop, self.steam / 'appcache', self.menu, self.home / '.config', self.home / 'run'):
            path.mkdir(parents=True)
        (self.home / '.config/user-dirs.dirs').write_text('XDG_DESKTOP_DIR="$HOME/Área de trabalho"\n')
        clean = {name: value for name, value in os.environ.items() if not name.startswith('XDG_')}
        with patch.dict(os.environ, {**clean, 'HOME': str(self.home), 'XDG_RUNTIME_DIR': str(self.home / 'run')}, clear=True):
            spec = importlib.util.spec_from_file_location('steam_icons', SOURCE)
            self.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.module)
        self.files, self.queries = {}, []

        def download(request, timeout):
            name = request.full_url.rsplit('/', 1)[1]
            if name not in self.files:
                raise OSError('sem internet')
            return io.BytesIO(self.files[name])
        for target, value in ((self.module.urllib.request, {'urlopen': download}),
                              (self.module, {'query': lambda *command: self.queries.append(command)})):
            patcher = patch.multiple(target, **value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def shortcut(self, name, game, icon, folder=None):
        path = (folder or self.desktop) / name
        path.write_text(SHORTCUT.format(game, icon))
        path.chmod(0o755)
        return path

    def offer(self, content, suffix='.ico'):
        digest = hashlib.sha1(content).hexdigest()
        self.files[digest + suffix] = content
        return digest

    def saved(self, game):
        from PySide6.QtGui import QImage
        path = self.module.installed_icon(f'steam_icon_{game}')
        return path and (path.parent.parent.name, QImage(str(path)).pixelColor(5, 5).name())

    def test_every_format_gives_each_game_its_own_icon(self):
        for new in ('shards', True, False):
            with self.subTest(new=new):
                red = self.offer(ico((32, picture(32, 'blue')), (256, picture(256, 'red'))))
                green = self.offer(ico((64, picture(64, 'lime'))))
                games = {5: {'name': 'Outro'}, 440: {'clienticon': red}, 730: {'clienticon': green}}
                if new == 'shards':
                    shards(self.steam / 'appcache/appinfo', games, self.module)
                else:
                    self.module.shutil.rmtree(self.steam / 'appcache/appinfo', ignore_errors=True)
                    (self.steam / 'appcache/appinfo.vdf').write_bytes(catalog(games, new))
                first, second = self.shortcut('A.desktop', 440, 'steam'), self.shortcut('B.desktop', 730, 'steam_icon_730')
                menu = self.shortcut('A.desktop', 440, 'steam', self.menu)
                inode = first.stat().st_ino
                self.assertEqual(self.module.fix()[0], 3)
                for path, game in ((first, 440), (second, 730), (menu, 440)):
                    self.assertEqual(path.read_text(), SHORTCUT.format(game, f'steam_icon_{game}'))
                self.assertEqual((first.stat().st_ino, first.stat().st_mode & 0o777), (inode, 0o755))
                self.assertEqual(self.saved(440), ('256x256', '#ff0000'))
                self.assertEqual(self.saved(730), ('64x64', '#00ff00'))
                self.assertEqual([command[0] for command in self.queries], ['gdbus', 'kbuildsycoca6'])
                self.assertEqual(self.module.fix()[0], 0)
                self.module.shutil.rmtree(self.module.ICONS)
                self.queries.clear()

    def report(self):
        with contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()):
            self.module.report()
        return output.getvalue().splitlines()

    def test_the_request_says_what_happened_to_each_game(self):
        self.assertIn('Não encontrei atalhos', self.report()[0])
        icon = self.offer(ico((48, picture(48, 'red'))))
        shards(self.steam / 'appcache/appinfo', {440: {'clienticon': icon}}, self.module)
        for name, game in (('Zeta', 440), ('Alfa', 730)):
            path = self.shortcut(name + '.desktop', game, '/usr/share/pixmaps/steam.png')
            path.write_text(path.read_text().replace('Name=Jogo', 'Name=' + name))
        lines = self.report()
        self.assertTrue(lines[0].startswith('Alfa: não encontrei') and lines[1] == 'Zeta: ícone corrigido.', lines)
        (self.desktop / 'Alfa.desktop').unlink()
        self.queries.clear()
        self.assertEqual(self.report(), ['Zeta: já estava com o ícone próprio.'])
        self.assertEqual([command[0] for command in self.queries], ['gdbus'])

    def test_linked_shortcut_is_fixed_once_and_only_inside_the_home(self):
        shards(self.steam / 'appcache/appinfo', {440: {'clienticon': self.offer(ico((48, picture(48, 'red'))))}}, self.module)
        real = self.shortcut('A.desktop', 440, 'steam', self.home)
        (self.desktop / 'A.desktop').symlink_to(real)
        with tempfile.TemporaryDirectory() as outside:
            other = self.shortcut('B.desktop', 440, 'steam', Path(outside))
            (self.desktop / 'B.desktop').symlink_to(other)
            self.assertEqual(self.module.fix()[0], 1)
            self.assertIn('Icon=steam\n', other.read_text())
        self.assertIn('steam_icon_440', real.read_text())
        self.assertTrue((self.desktop / 'A.desktop').is_symlink())

    def test_games_of_every_disk_with_the_last_played_first(self):
        disk = self.home / 'HD 2'
        for place in (self.steam, disk):
            (place / 'steamapps').mkdir(parents=True)
        (self.steam / 'steamapps/libraryfolders.vdf').write_text(f'"libraryfolders" {{ "1" {{ "path"\t\t"{disk}" }} }}')
        for place, game, name, played in ((self.steam, 1, 'Velho', 10), (disk, 2, 'Novo', 99), (disk, 3, 'Proton 10.0', 100),
                                          (self.steam, 4, 'Nunca', 0)):
            (place / f'steamapps/appmanifest_{game}.acf').write_text(
                f'"AppState"\n{{\n"appid"\t\t"{game}"\n"name"\t\t"{name}"\n"LastPlayed"\t\t"{played}"\n}}')
        self.assertEqual([game['name'] for game in json.loads(json.dumps(self.module.installed_games()))], ['Novo', 'Velho', 'Nunca'])

    def test_other_shortcuts_stay_untouched(self):
        (self.home / 'meu.png').write_bytes(b'x')
        kept = [self.shortcut('custom.desktop', 440, str(self.home / 'meu.png')), self.shortcut('theme.desktop', 440, 'games'),
                self.shortcut('external.desktop', 12345678901234567890, 'steam')]
        steam = self.desktop / 'steam.desktop'
        steam.write_text('[Desktop Entry]\nExec=steam %U\nIcon=steam\n[Desktop Action x]\nExec=steam steam://rungameid/440\n')
        before = [path.read_bytes() for path in (*kept, steam)]
        self.assertEqual(self.module.fix()[0], 0)
        self.assertEqual([path.read_bytes() for path in (*kept, steam)], before)

    def test_without_internet_uses_what_steam_already_has(self):
        small = picture(32, 'yellow', 'BMP')
        digest = hashlib.sha1(small).hexdigest()
        (self.steam / 'appcache/appinfo.vdf').write_bytes(catalog({440: {'clienticon': 'a' * 40, 'icon': digest}}))
        cache = self.steam / 'appcache/librarycache/440'
        cache.mkdir(parents=True)
        path = self.shortcut('A.desktop', 440, 'steam')
        self.assertEqual(self.module.fix()[0], 0)
        self.assertIn('Icon=steam\n', path.read_text())
        (cache / (digest + '.jpg')).write_bytes(small)
        self.assertEqual(self.module.fix()[0], 1)
        self.assertEqual(self.saved(440), ('32x32', '#ffff00'))

    def test_page_instead_of_image_and_damaged_catalog_change_nothing(self):
        path = self.shortcut('A.desktop', 440, 'steam')
        self.files['b' * 40 + '.ico'] = b'<html>Not Found</html>'
        good = catalog({440: {'clienticon': 'b' * 40}})
        for content in (good, good[:60], b'\x30DV\x07' + bytes(20), good[:16] + b'\xb8\x01\0\0\xff\xff\xff\x7f' + good[24:]):
            (self.steam / 'appcache/appinfo.vdf').write_bytes(content)
            self.assertEqual(self.module.fix()[0], 0)
            self.assertIn('Icon=steam\n', path.read_text())

    def test_new_shortcuts_are_watched_until_removed(self):
        self.module.watch()
        units = self.home / '.config/systemd/user'
        self.assertIn(f'PathChanged={self.desktop}\n', (units / 'callas-icones-steam.path').read_text())
        self.assertIn('--corrigir', (units / 'callas-icones-steam.service').read_text())
        self.assertEqual(len(self.queries), 3)
        self.module.watch()
        self.assertEqual(len(self.queries), 3)
        self.module.remove()
        self.assertEqual(list(units.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
