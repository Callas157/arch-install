"""Shortcuts of Steam games that came from another disk receive the icon of the game."""
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import struct
import tempfile
import unittest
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


def catalog(games, new=True):
    """The same layout as Steam's appcache/appinfo.vdf, in its two current formats."""
    names = []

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
        for new in (True, False):
            with self.subTest(new=new):
                red = self.offer(ico((32, picture(32, 'blue')), (256, picture(256, 'red'))))
                green = self.offer(ico((64, picture(64, 'lime'))))
                (self.steam / 'appcache/appinfo.vdf').write_bytes(catalog(
                    {5: {'name': 'Outro'}, 440: {'clienticon': red}, 730: {'clienticon': green}}, new))
                first, second = self.shortcut('A.desktop', 440, 'steam'), self.shortcut('B.desktop', 730, 'steam_icon_730')
                menu = self.shortcut('A.desktop', 440, 'steam', self.menu)
                inode = first.stat().st_ino
                self.assertEqual(self.module.fix(), 3)
                for path, game in ((first, 440), (second, 730), (menu, 440)):
                    self.assertEqual(path.read_text(), SHORTCUT.format(game, f'steam_icon_{game}'))
                self.assertEqual((first.stat().st_ino, first.stat().st_mode & 0o777), (inode, 0o755))
                self.assertEqual(self.saved(440), ('256x256', '#ff0000'))
                self.assertEqual(self.saved(730), ('64x64', '#00ff00'))
                self.assertEqual([command[0] for command in self.queries], ['gdbus', 'kbuildsycoca6'])
                self.assertEqual(self.module.fix(), 0)
                self.module.shutil.rmtree(self.module.ICONS)
                self.queries.clear()

    def test_other_shortcuts_stay_untouched(self):
        (self.home / 'meu.png').write_bytes(b'x')
        kept = [self.shortcut('custom.desktop', 440, str(self.home / 'meu.png')), self.shortcut('theme.desktop', 440, 'games'),
                self.shortcut('external.desktop', 12345678901234567890, 'steam')]
        steam = self.desktop / 'steam.desktop'
        steam.write_text('[Desktop Entry]\nExec=steam %U\nIcon=steam\n[Desktop Action x]\nExec=steam steam://rungameid/440\n')
        before = [path.read_bytes() for path in (*kept, steam)]
        self.assertEqual(self.module.fix(), 0)
        self.assertEqual([path.read_bytes() for path in (*kept, steam)], before)

    def test_without_internet_uses_what_steam_already_has(self):
        small = picture(32, 'yellow', 'BMP')
        digest = hashlib.sha1(small).hexdigest()
        (self.steam / 'appcache/appinfo.vdf').write_bytes(catalog({440: {'clienticon': 'a' * 40, 'icon': digest}}))
        cache = self.steam / 'appcache/librarycache/440'
        cache.mkdir(parents=True)
        path = self.shortcut('A.desktop', 440, 'steam')
        self.assertEqual(self.module.fix(), 0)
        self.assertIn('Icon=steam\n', path.read_text())
        (cache / (digest + '.jpg')).write_bytes(small)
        self.assertEqual(self.module.fix(), 1)
        self.assertEqual(self.saved(440), ('32x32', '#ffff00'))

    def test_page_instead_of_image_and_damaged_catalog_change_nothing(self):
        path = self.shortcut('A.desktop', 440, 'steam')
        self.files['b' * 40 + '.ico'] = b'<html>Not Found</html>'
        good = catalog({440: {'clienticon': 'b' * 40}})
        for content in (good, good[:60], b'\x30DV\x07' + bytes(20), good[:16] + b'\xb8\x01\0\0\xff\xff\xff\x7f' + good[24:]):
            (self.steam / 'appcache/appinfo.vdf').write_bytes(content)
            self.assertEqual(self.module.fix(), 0)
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
