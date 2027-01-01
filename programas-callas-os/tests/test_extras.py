"""Itens opcionais de Programas, monitor principal e disco extra."""
import contextlib
import gettext
import hashlib
import importlib.util
import io
import json
import os
import sqlite3
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
import urllib.error
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from test_defaults_gui import ROWS, gui  # noqa: E402

FEDORA = {'family': 'fedora', 'manager': 'rpm-ostree'}
ARCH = {'family': 'arch', 'manager': 'pacman'}


def load(home):
    with patch.dict(os.environ, HOME=str(home), XDG_DATA_HOME='', XDG_CONFIG_HOME='', XDG_STATE_HOME='', XDG_CACHE_HOME=''):
        spec = importlib.util.spec_from_file_location('extras', ROOT / 'central/callas-extras.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class ExtrasCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.x = load(self.home)
        self.put('documents', lambda: self.home / 'Documentos')
        self.put('refresh_menu', lambda: None)

    def put(self, name, value):
        patcher = patch.object(self.x, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)


class OwnProgramUpdateTests(ExtrasCase):
    """An update of a program of the Central restarts that program only, and only if it was open."""

    def update(self, *, installed='1.0', packaged='2.0', open_=True, sinks='', sound='', fails=False, closes=True):
        events = []
        state = {'open': open_}

        def query(argv, **_):
            if argv[0] == 'pgrep':
                return sound if 'client-name' in argv[-1] else '1\n' if state['open'] else ''
            if argv[0] == 'pactl':
                return sinks
            if argv[0] == 'systemd-run':
                events.append('start')
            if argv[-1] == '--sair' and closes:
                events.append('close')
                state['open'] = False
            return ''

        def install(_platform):
            events.append('install')
            if fails:
                raise RuntimeError('sem internet')

        package = self.home / 'pacote'
        package.touch()
        for name, value in (('query', query), ('host', lambda: ARCH), ('ULTRON_PACKAGE', package),
                            ('PERIPHERALS_PACKAGE', self.home / 'nenhum'), ('ultron_version', lambda: installed),
                            ('packaged_ultron', lambda: packaged), ('install_ultron', install)):
            self.put(name, value)
        with patch.dict(os.environ), patch.object(self.x.time, 'sleep'):
            self.x.update_programs()
        return events

    def test_open_program_is_updated_and_opened_again(self):
        self.assertEqual(self.update(), ['close', 'install', 'start'])

    def test_closed_program_stays_closed(self):
        self.assertEqual(self.update(open_=False), ['install'])

    def test_nothing_happens_without_a_new_version_or_without_the_program(self):
        self.assertEqual(self.update(packaged='1.0'), [])
        self.assertEqual(self.update(installed=''), [])

    def test_ultron_using_the_microphone_is_left_alone(self):
        for name in ('ultron_call', 'ultron_fala'):
            self.assertIn(f"'{name}'", (Path(__file__).resolve().parents[1] / 'ultron/app/callas_ultron/microfone.py').read_text(encoding='utf-8'))
            self.assertEqual(self.update(sinks=f'7\t{name}\tPipeWire\n'), [])
        self.assertEqual(self.update(sound='2\n'), [])
        # A session that crashed leaves it behind.
        self.assertEqual(self.update(sinks='7\tultron_call\tPipeWire\n', open_=False), ['install'])

    def test_failed_update_opens_it_again_and_does_not_stop_the_rest(self):
        self.assertEqual(self.update(fails=True), ['close', 'install', 'start'])

    def test_ultron_programming_is_left_alone_until_it_ends(self):
        projects = self.home / 'Ultron/Projetos'
        self.put('ULTRON', projects.parent)
        (projects / '.copias').mkdir(parents=True)
        copy, result = projects / '.copias/site-1.tar.gz', projects / '.ultron.json'
        copy.touch(); result.touch()
        now = self.x.time.time()
        for started, ended, events in ((now, now - 60, []), (now - 60, now, ['close', 'install', 'start']),
                                       (now - 3600, now - 7200, ['close', 'install', 'start'])):
            os.utime(copy, (started, started)); os.utime(result, (ended, ended))
            self.assertEqual(self.update(), events)

    def test_program_that_does_not_close_keeps_its_files(self):
        self.assertEqual(self.update(closes=False), [])


class CatalogTests(ExtrasCase):
    def names(self, platform, *, nvidia=False, cooler=False):
        with patch.object(self.x, 'NVIDIA', self.home if nvidia else self.home / 'x'), \
                patch.object(self.x, 'rise_connected', return_value=cooler), \
                patch.object(self.x.machine, 'machine', return_value='x86_64'):
            return [row['name'] for row in self.x.rows(platform)]

    def test_each_system_sees_only_what_it_can_use(self):
        self.assertEqual(self.names(ARCH), ['smart-video', 'relogio-japones', 'relogio-jogos', 'cursor-rgb', 'perifericos', 'ultron', 'canto', 'opencode', 'ventoy'])
        self.assertEqual(self.names(FEDORA, nvidia=True, cooler=True),
                         ['smart-video', 'relogio-japones', 'relogio-jogos', 'cursor-rgb', 'perifericos', 'ultron', 'canto', 'opencode', 'nvibrant', 'discord', 'epic', 'ventoy', 'risemode'])
        # On Callas OS the cooler is a choice too; the service of older installers hides the item.
        native = dict(ARCH, native=True)
        self.put('RISE_SYSTEM_UNIT', self.home / 'risemode-driver.service')
        self.assertIn('risemode', self.names(native, cooler=True))
        self.assertNotIn('risemode', self.names(native))
        self.x.RISE_SYSTEM_UNIT.touch()
        self.assertNotIn('risemode', self.names(native, cooler=True))

    def test_cooler_build_on_callas_os_uses_the_guarded_helper(self):
        commands = []
        self.put('run', lambda command, **_: commands.append(command))
        with patch.object(self.x.shutil, 'which', return_value=None):
            self.x.rise_build(self.home, dict(ARCH, native=True))
        self.assertEqual(commands[0], ['sudo', '-A', '--', '/usr/local/libexec/callas-native', '--install',
                                       'gcc', 'pkgconf', 'hidapi', 'rust'])
        self.assertEqual(commands[1][:2], ['cargo', 'build'])

    def test_unavailable_item_is_refused(self):
        with patch.object(self.x, 'NVIDIA', self.home / 'x'), self.assertRaises(ValueError):
            self.x.install('nvibrant', ARCH)


class OpenCodeTests(ExtrasCase):
    def test_hex_version_comparison_recognizes_release_numbers(self):
        binary = self.home / '.local/bin/hex'
        binary.parent.mkdir(parents=True)
        binary.touch()
        for output, expected in (('hex 3.9.1', True), ('hex 3.10.0', True),
                                 ('hex 3.9.0', False), ('development build', False)):
            with self.subTest(output=output), patch.object(self.x, 'query', return_value=output):
                self.assertEqual(self.x.hex_version_current(), expected)

    def test_hex_setup_installs_the_full_quality_model_for_portuguese(self):
        binary = self.home / '.local/bin/hex'
        binary.parent.mkdir(parents=True)
        binary.touch()
        model = self.home / 'hex/models/cohere-transcribe-2.0-Q8_0.gguf'
        self.put('HEX_MODEL_FILE', model)
        self.put('hex_version_current', lambda: True)
        commands = []

        def run(argv, **_):
            commands.append(argv)

        self.put('run', run)

        def finish_background_download(_seconds):
            model.parent.mkdir(parents=True)
            with model.open('wb') as stream:
                stream.truncate(self.x.HEX_MODEL_BYTES)

        with patch.object(self.x.time, 'sleep', side_effect=finish_background_download):
            self.x.install_hex_runtime(self.home)
        self.assertEqual(commands, [[str(binary), 'launch-at-login', 'off'],
                                    [str(binary), 'model', 'install', 'cohere_transcribe_2', '--language', 'pt']])
        self.assertEqual(model.stat().st_size, self.x.HEX_MODEL_BYTES)

    def test_opencode_launcher_starts_hidden_hex_and_stops_it_after_last_window(self):
        app = self.x.OPENCODE / 'opencode-desktop'
        app.parent.mkdir(parents=True)
        app.touch()
        events = []

        class Child:
            def wait(self, **kwargs):
                events.append(('wait', kwargs))
                return 0

        def run(argv, **kwargs):
            events.append(('run', argv))
            return Mock(returncode=1, stdout='')

        with patch.object(self.x.subprocess, 'Popen', side_effect=lambda argv, **_: events.append(('popen', argv)) or Child()), \
             patch.object(self.x.subprocess, 'run', side_effect=run), \
             patch.object(self.x, 'opencode_running', side_effect=[True, False]), \
             patch.object(self.x.time, 'sleep'):
            self.assertEqual(self.x.launch_opencode(['opencode://open?session=1']), 0)

        self.assertEqual(events[0], ('run', [str(self.x.HEX_BINARY), 'status', '--json']))
        self.assertEqual(events[1], ('popen', [str(self.x.HEX_BINARY), 'start']))
        self.assertEqual(events[2], ('popen', [str(app), 'opencode://open?session=1']))
        self.assertEqual(events[-1], ('run', [str(self.x.HEX_BINARY), 'quit', '--force']))

    def test_existing_hex_is_hidden_without_starting_a_duplicate(self):
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            return Mock(returncode=0, stdout='{}')

        with patch.object(self.x.subprocess, 'run', side_effect=run), \
             patch.object(self.x.subprocess, 'Popen') as start:
            self.assertIsNone(self.x.ensure_hex_hidden())
        start.assert_not_called()
        self.assertEqual(calls, [[str(self.x.HEX_BINARY), 'status', '--json'],
                                 [str(self.x.HEX_BINARY), 'window', 'hide']])

    def test_callas_update_migrates_existing_opencode_and_disables_hex_autostart(self):
        actions = []
        self.put('opencode_files_current', lambda: True)
        self.put('hex_version_current', lambda: True)
        self.put('opencode_menu', lambda: actions.append('launcher'))
        self.put('run', lambda argv: actions.append(argv))
        self.put('opencode_running', lambda: False)
        self.put('stop_hex', lambda: actions.append('stop'))
        self.x.sync_opencode_lifecycle()
        self.assertEqual(actions, ['launcher', [str(self.x.HEX_BINARY), 'launch-at-login', 'off'], 'stop'])

    def test_callas_update_keeps_hex_hidden_while_opencode_is_open(self):
        actions = []
        self.put('opencode_files_current', lambda: True)
        self.put('hex_version_current', lambda: True)
        self.put('opencode_menu', lambda: actions.append('launcher'))
        self.put('run', lambda argv: actions.append(argv))
        self.put('opencode_running', lambda: True)
        self.put('ensure_hex_hidden', lambda: actions.append('hide'))
        self.put('stop_hex', lambda: actions.append('stop'))
        self.x.sync_opencode_lifecycle()
        self.assertEqual(actions, ['launcher', [str(self.x.HEX_BINARY), 'launch-at-login', 'off'], 'hide'])

    def test_existing_hex_model_is_still_selected_in_portuguese(self):
        binary = self.home / '.local/bin/hex'
        binary.parent.mkdir(parents=True)
        binary.touch()
        model = self.home / 'hex/models/cohere-transcribe-2.0-Q8_0.gguf'
        model.parent.mkdir(parents=True)
        with model.open('wb') as stream:
            stream.truncate(self.x.HEX_MODEL_BYTES)
        self.put('HEX_MODEL_FILE', model)
        self.put('hex_version_current', lambda: True)
        commands = []
        self.put('run', lambda argv, **_: commands.append(argv))
        self.x.install_hex_runtime(self.home)
        self.assertEqual(commands, [[str(binary), 'launch-at-login', 'off'],
                                    [str(binary), 'model', 'install', 'cohere_transcribe_2', '--language', 'pt']])

    def package(self, destination, files):
        contents = io.BytesIO()
        with tarfile.open(fileobj=contents, mode='w:xz') as archive:
            for name, body in files.items():
                item = tarfile.TarInfo('./' + name)
                item.size = len(body)
                item.mode = 0o755 if name in ('usr/bin/opencode', 'usr/share/opencode/opencode-cli') else 0o644
                archive.addfile(item, io.BytesIO(body))
        payload = contents.getvalue()
        header = (f"{'data.tar.xz/':<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(payload):<10}".encode() + b'`\n')
        destination.write_bytes(b'!<arch>\n' + header + payload + (b'\n' if len(payload) & 1 else b''))

    def test_deb_extraction_keeps_matching_cli_and_portuguese_bundle(self):
        files = {
            'usr/bin/opencode': b'window',
            'usr/share/opencode/opencode-cli': b'cli',
            'usr/share/opencode/opencode-cli.version': b'2.6.7\n',
            'usr/share/opencode/i18n/br.txt': b'traducao',
            'usr/share/opencode/i18n/br.spans': b'intervalos',
            'usr/share/icons/hicolor/128x128/apps/ai.opencode.desktop.png': b'png',
            'usr/bin/unrelated': b'ignore',
        }
        package = self.home / 'opencode.deb'
        self.package(package, files)
        stage = self.home / 'stage'
        stage.mkdir()
        icon = self.x.extract_opencode_deb(package, stage)
        self.assertEqual((stage / 'opencode-desktop').read_bytes(), b'window')
        self.assertEqual((stage / 'opencode-cli').read_bytes(), b'cli')
        self.assertEqual((stage / 'i18n/br.spans').read_bytes(), b'intervalos')
        self.assertEqual(icon, stage / 'ai.opencode.desktop.png')
        self.assertFalse((stage / 'unrelated').exists())

    def test_deb_extraction_accepts_official_large_executables(self):
        files = {
            'usr/bin/opencode': b'w' * 5_000_001,
            'usr/share/opencode/opencode-cli': b'c' * 5_000_001,
            'usr/share/opencode/opencode-cli.version': b'2.6.7\n',
            'usr/share/opencode/i18n/br.txt': b'traducao',
            'usr/share/opencode/i18n/br.spans': b'intervalos',
        }
        package = self.home / 'large-binaries.deb'
        self.package(package, files)
        stage = self.home / 'stage'
        stage.mkdir()
        self.x.extract_opencode_deb(package, stage)
        self.assertEqual((stage / 'opencode-desktop').stat().st_size, 5_000_001)
        self.assertEqual((stage / 'opencode-cli').stat().st_size, 5_000_001)

    def test_deb_extraction_rejects_traversal(self):
        package = self.home / 'evil.deb'
        self.package(package, {'../../etc/shadow': b'no'})
        stage = self.home / 'stage'
        stage.mkdir()
        with self.assertRaisesRegex(RuntimeError, 'caminho inválido'):
            self.x.extract_opencode_deb(package, stage)
        self.assertFalse((self.home.parent / 'etc/shadow').exists())

    def test_portuguese_locale_changes_only_the_open_code_language(self):
        database = self.x.DATA / 'rune-opencode.stable/opencode.sqlite'
        database.parent.mkdir(parents=True)
        with contextlib.closing(sqlite3.connect(database)) as connection, connection:
            connection.execute('CREATE TABLE state (name TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, updated_at INTEGER NOT NULL, PRIMARY KEY(name,key)) WITHOUT ROWID')
            connection.execute('INSERT INTO state VALUES(?,?,?,?)', ('opencode.global.dat', 'layout', '{"keep":true}', 1))
        self.x.set_opencode_locale()
        self.assertTrue(self.x.opencode_locale_is_br())
        with contextlib.closing(sqlite3.connect(database)) as connection, connection:
            rows = dict((key, value) for _, key, value, _ in connection.execute('SELECT name,key,value,updated_at FROM state'))
        self.assertEqual(rows, {'layout': '{"keep":true}', 'language': '{"locale":"br"}'})

    def test_existing_matching_menu_entry_is_adopted_but_other_entry_is_preserved(self):
        folder = self.x.OPENCODE
        self.put('OPENCODE', folder)
        self.put('OPENCODE_ENTRY', self.x.APPLICATIONS / 'ai.opencode.desktop.desktop')
        self.put('refresh_menu', lambda: None)
        self.x.OPENCODE_ENTRY.parent.mkdir(parents=True)
        self.x.OPENCODE_ENTRY.write_text(f'[Desktop Entry]\nExec={folder / "opencode-desktop"} %u\n')
        self.x.opencode_menu()
        entry = self.x.OPENCODE_ENTRY.read_text()
        self.assertIn('X-CallasOS-Managed=true', entry)
        launcher = self.x.HERE / 'callas-extras.py'
        self.assertIn(f'Exec="{launcher}" --open-code %u', entry)
        self.x.OPENCODE_ENTRY.write_text('[Desktop Entry]\nExec=/other/application\n')
        with self.assertRaisesRegex(RuntimeError, 'atalho diferente'):
            self.x.opencode_menu()
        self.assertIn('/other/application', self.x.OPENCODE_ENTRY.read_text())

    def test_removal_removes_the_linked_hex_and_keeps_its_voice_model(self):
        self.put('opencode_running', lambda: False)
        self.put('refresh_menu', lambda: None)
        self.x.OPENCODE.mkdir(parents=True)
        self.x.OPENCODE_ENTRY.parent.mkdir(parents=True)
        self.x.OPENCODE_ENTRY.write_text('[Desktop Entry]\nX-CallasOS-Managed=true\n')
        database = self.x.DATA / 'rune-opencode.stable/opencode.sqlite'
        database.parent.mkdir(parents=True)
        database.write_text('user data')
        support = self.x.DATA / 'hex'
        version = support / 'versions/3.9.1'
        version.mkdir(parents=True)
        (version / 'hex').write_text('runtime')
        (support / 'current').symlink_to(Path('versions/3.9.1'))
        binary = self.x.HEX_BINARY
        binary.parent.mkdir(parents=True)
        binary.symlink_to(support / 'current/hex')
        model = support / 'models/cohere-transcribe-2.0-Q8_0.gguf'
        model.parent.mkdir()
        model.write_text('voice model')
        (support / 'settings.json').write_text('{"keep":true}')
        unit = self.x.UNITS / 'hex.service'
        unit.parent.mkdir(parents=True)
        unit.write_text('# X-Hex-Managed=true\n[Service]\nExecStart=/hex service\n')
        entry = self.x.APPLICATIONS / 'anomaly.hex.desktop'
        entry.write_text('[Desktop Entry]\nX-Hex-Managed=true\n')
        autostart = self.x.AUTOSTART / 'anomaly.hex.desktop'
        autostart.parent.mkdir(parents=True)
        autostart.write_text('[Desktop Entry]\nX-Hex-Managed=true\n')
        other = self.x.APPLICATIONS / 'meu.desktop'
        other.write_text('pessoal')
        self.x.remove_opencode()
        self.assertFalse(self.x.OPENCODE.exists() or self.x.OPENCODE_ENTRY.exists())
        self.assertEqual(database.read_text(), 'user data')
        self.assertFalse(binary.exists() or unit.exists() or entry.exists() or autostart.exists())
        self.assertFalse((support / 'versions').exists() or (support / 'current').exists())
        self.assertEqual(model.read_text(), 'voice model')
        self.assertEqual((support / 'settings.json').read_text(), '{"keep":true}')
        self.assertEqual(other.read_text(), 'pessoal')

    def test_removal_keeps_a_hex_that_the_central_did_not_install(self):
        self.put('opencode_running', lambda: False)
        self.put('refresh_menu', lambda: None)
        binary = self.x.HEX_BINARY
        binary.parent.mkdir(parents=True)
        binary.write_text('personal app')
        self.x.remove_opencode()
        self.assertEqual(binary.read_text(), 'personal app')


class UpdateAllTests(ExtrasCase):
    def test_updates_only_what_is_behind_and_continues_after_a_failure(self):
        def row(name, version='1', installed=True, managed=True):
            return dict(name=name, title=name, version=version, installed=installed, managed=managed)
        done = []
        def epic(): raise RuntimeError('sem rede')
        self.put('rows', lambda platform: [row('discord'), row('risemode', ''), row('epic'), row('smart-video', '2.0'),
                                           row('relogio-japones', managed=False), row('nvibrant', installed=False)])
        self.put('published_video', lambda: ('2.1', '', ''))
        self.put('installers', lambda platform: {'epic': epic, 'smart-video': lambda: done.append('smart-video')})
        with self.assertRaisesRegex(RuntimeError, 'atualizados: epic$'):
            self.x.update_all({})
        self.assertEqual(done, ['smart-video'])
        self.put('published_video', lambda: ('2.0', '', ''))
        self.assertTrue(self.x.already_current(row('smart-video', '2.0'), {}))


class AvailableUpdatesTests(ExtrasCase):
    def answers(self, **outputs):
        """Each program answers (code, text); one without an answer here is not installed."""
        def run(command, **_options):
            code, text = outputs[' '.join(command)] if ' '.join(command) in outputs else outputs[Path(command[0]).name]
            return Mock(returncode=code, stdout=text, stderr='')
        for change in (patch.object(self.x.subprocess, 'run', side_effect=run),
                       patch.object(self.x.shutil, 'which', side_effect=lambda name: '/usr/bin/' + name if any(
                           key.split()[0] == name for key in outputs) else None)):
            change.start(); self.addCleanup(change.stop)

    def test_each_package_manager_is_only_asked(self):
        update = dict(firefox=('146.0-1', '146.0.1-1'))
        for manager, outputs, expected, foreign in (
                ('pacman', {'checkupdates': (0, 'firefox 146.0-1 -> 146.0.1-1\nlinux 7.1-1 -> 7.2-1 [ignored]\n'),
                            'paru': (0, 'spotify 1:1.2-1 -> 1:1.3-1\n')}, dict(update, spotify=('1:1.2-1', '1:1.3-1')), {'spotify'}),
                ('pacman', {'checkupdates': (2, ''), 'yay': (1, '')}, {}, set()),
                ('dnf', {'dnf': (100, '\nfirefox.x86_64   146.0.1-1.fc43   updates\nObsoleting Packages\nold.noarch 1 updates\n')},
                 {'firefox': ('', '146.0.1-1.fc43')}, set()),
                ('apt', {'apt': (0, 'Listing...\nfirefox/noble-updates,noble-security 146.0.1-1 amd64 [upgradable from: 146.0-1]\n')}, update, set()),
                ('zypper', {'zypper': (0, '<update kind="package" name="firefox" edition="146.0.1-1" edition-old="146.0-1" arch="x86_64">\n'
                                          '<update kind="patch" name="outro" edition="1"/>\n')}, update, set())):
            with self.subTest(manager=manager):
                self.answers(**outputs)
                self.assertEqual(self.x.native_updates({'manager': manager}), (expected, foreign))
        self.answers(checkupdates=(1, ''))
        with self.assertRaises(RuntimeError): self.x.native_updates(ARCH)
        self.assertEqual(self.x.native_updates(dict(FEDORA, immutable=True)), ({}, set()))

    def test_flatpaks_of_the_system_and_of_the_person(self):
        self.answers(**{
            'flatpak list --app --columns=application,installation,version': (0, 'org.x.Y\tsystem\t1\norg.x.Z\tuser\t\n'),
            'flatpak remote-ls --updates --system --app --columns=application,name,version': (0, 'org.x.Y\tY\t2\norg.not.Here\tN\t1\n'),
            'flatpak remote-ls --updates --user --app --columns=application,name,version': (0, 'org.x.Z\tZ\n'),
            'flatpak remote-ls --updates --system --runtime --columns=ref': (0, 'a/x/1\nb/x/1\n'),
            'flatpak remote-ls --updates --user --runtime --columns=ref': (0, '')})
        self.assertEqual(self.x.flatpak_updates(), (
            [dict(id='org.x.Y', scope='system', title='Y', icon='org.x.Y', version='1', new='2'),
             dict(id='org.x.Z', scope='user', title='Z', icon='org.x.Z', version='', new='')], 2))

    def test_one_source_that_fails_does_not_hide_the_others(self):
        def offline(*_): raise RuntimeError('sem rede')
        self.put('flatpak_updates', offline)
        self.put('central_updates', lambda platform: (['extra:epic'], ['Ventoy']))
        self.put('native_updates', lambda platform: ({'firefox': ('1', '2'), 'glibc': ('1', '2'), 'spotify': ('1', '2')}, {'spotify'}))
        self.put('menu_programs', lambda names, manager: {'firefox': ('Firefox', 'firefox'), 'spotify': ('Spotify', '')})
        found = self.x.available_updates(ARCH)
        self.assertEqual(([row['id'] for row in found['native']], [row['id'] for row in found['aur']], found['others']),
                         (['firefox'], ['spotify'], 1))
        self.assertEqual((found['central'], found['failed']), (['extra:epic'], ['Flatpak', 'Ventoy']))
        # On Callas OS the update of the system takes the AUR too.
        self.assertEqual([row['id'] for row in self.x.available_updates(dict(ARCH, native=True))['native']], ['firefox', 'spotify'])

    def test_items_of_the_central_compare_with_what_is_published(self):
        def row(name, version): return dict(id='extra:' + name, name=name, title=name, version=version, installed=True, managed=True)
        folder = self.x.DATA / 'callas-claude'
        (folder / 'app').mkdir(parents=True); (folder / 'app/claude-desktop').touch(); (folder / 'versao').write_text('1.9.0\n')
        self.put('rows', lambda platform: [row('epic', '1.0'), row('smart-video', '2.1'), row('discord', '1')])
        self.put('published_video', lambda: ('2.1', '', '')); self.put('published_epic', lambda: ('1.1', '', 1))
        self.answers(curl=(0, 'Package: claude-desktop\nVersion: 1.9.0\n\nPackage: claude-desktop\nVersion: 1.10.0\n'))
        self.assertEqual(self.x.central_updates(ARCH), (['extra:epic', 'claude'], []))
        (folder / 'versao').write_text('1.10.0\n')
        self.assertEqual(self.x.central_updates(ARCH), (['extra:epic'], []))


class DiscordTests(ExtrasCase):
    def existing(self, folder):
        folder.mkdir(parents=True)
        for name in ('discord', 'updater_bootstrap'):
            (folder / name).write_text('x')
        self.x.write(self.x.APPLICATIONS / 'discord.desktop', f'[Desktop Entry]\nExec="{folder}/discord" %U\n')

    def test_recognises_the_folder_chosen_by_the_person(self):
        self.assertIsNone(self.x.discord_folder())
        self.existing(self.home / 'Outra pasta/Discord')
        self.assertEqual(self.x.discord_folder(), self.home / 'Outra pasta/Discord')

    def test_never_writes_over_an_unrelated_folder(self):
        (self.home / 'Documentos/Discord').mkdir(parents=True)
        (self.home / 'Documentos/Discord/prints.txt').write_text('meu')
        with patch.object(self.x, 'download') as download, self.assertRaises(RuntimeError):
            self.x.install_discord()
        download.assert_not_called()

    def test_open_discord_is_not_replaced(self):
        self.existing(self.home / 'Documentos/Discord')
        with patch.object(self.x, 'discord_running', return_value=True), \
                patch.object(self.x, 'download') as download, self.assertRaisesRegex(RuntimeError, 'aberto'):
            self.x.install_discord()
        download.assert_not_called()

    def test_custom_launcher_is_kept_as_a_copy(self):
        self.x.write(self.x.APPLICATIONS / 'discord.desktop', '[Desktop Entry]\nExec=/opt/meu/discord\n')
        folder = self.home / 'Documentos/Discord'
        folder.mkdir(parents=True)
        (folder / 'discord').write_text('x')
        self.x.discord_launcher(folder)
        self.assertIn('/opt/meu', (self.x.STATE / 'discord-anterior.desktop').read_text())
        self.assertIn('StartupWMClass=discord', (self.x.APPLICATIONS / 'discord.desktop').read_text())


class CursorTests(ExtrasCase):
    def setUp(self):
        super().setUp()
        self.put('CURSOR_PACKAGE', ROOT / 'cursor/callas-cursor-rgb.tar.gz')
        self.using, self.asked, self.available = 'Oxygen_Blue', [], {'Oxygen_Blue', 'breeze_cursors', self.x.CURSOR}

        def query(command, **_options):
            if command[0] == 'plasma-apply-cursortheme':
                self.asked.append(command[1])
                if command[1] in self.available: self.using = command[1]
                return ''
            return self.using + '\n' if command[0] == 'kreadconfig6' else ''
        self.put('query', query)
        which = patch.object(self.x.shutil, 'which', side_effect=lambda name, **_: '/usr/bin/' + name)
        which.start(); self.addCleanup(which.stop)

    def row(self):
        return next(row for row in self.x.rows(ARCH) if row['name'] == 'cursor-rgb')

    def test_installs_applies_and_gives_back_the_previous_one(self):
        self.assertFalse(self.row()['installed'])
        self.x.install_cursor()
        self.assertEqual(self.using, self.x.CURSOR)
        row = self.row()
        self.assertEqual((row['installed'], row['apply'], row['removable'], row['notice']), (True, False, True, ''))
        self.assertTrue(self.x.already_current(row, ARCH))
        cursors = self.x.CURSOR_FOLDER / 'cursors'
        self.assertTrue((cursors / 'default').is_symlink())  # Copies would take more than 100 MB.
        for path in cursors.iterdir(): self.assertEqual(path.read_bytes()[:4], b'Xcur', path.name)
        self.assertEqual(self.x.CURSOR_LINK.resolve(), self.x.CURSOR_FOLDER.resolve())
        self.x.remove_cursor()
        self.assertEqual(self.using, 'Oxygen_Blue')
        self.assertFalse(self.x.CURSOR_FOLDER.exists() or os.path.lexists(self.x.CURSOR_LINK))

    def test_another_choice_of_the_person_is_kept_by_the_update(self):
        self.x.install_cursor()
        self.using = 'breeze_cursors'
        self.assertTrue(self.row()['apply'])
        data = self.x.CURSOR_FOLDER / 'callas.json'
        data.write_text(json.dumps(dict(json.loads(data.read_text()), versao='0.9')))
        self.assertFalse(self.x.already_current(self.row(), ARCH))
        self.x.install_cursor()
        self.assertEqual(self.using, 'breeze_cursors')
        self.assertTrue(self.x.already_current(self.row(), ARCH))
        self.x.apply_cursor()
        self.assertEqual(self.using, self.x.CURSOR)
        self.x.install_cursor()  # In use: leaves and comes back, to load the new files.
        self.assertEqual(self.asked[-2:], ['breeze_cursors', self.x.CURSOR])

    def test_a_previous_one_that_is_gone_becomes_breeze(self):
        self.x.install_cursor()
        self.available.discard('Oxygen_Blue')
        self.x.remove_cursor()
        self.assertEqual(self.using, 'breeze_cursors')

    def test_nothing_is_removed_while_it_is_in_use(self):
        self.x.install_cursor()
        self.available = {self.x.CURSOR}
        with self.assertRaisesRegex(RuntimeError, 'Escolha outro cursor'): self.x.remove_cursor()
        self.assertTrue(self.x.CURSOR_FOLDER.is_dir())

    def test_a_refusal_of_plasma_is_not_success(self):
        self.available.discard(self.x.CURSOR)
        with self.assertRaisesRegex(RuntimeError, 'não trocou o cursor'): self.x.install_cursor()

    def test_icons_folder_that_leads_to_the_same_place(self):
        (self.x.DATA / 'icons').mkdir(parents=True)
        (self.home / '.icons').symlink_to(self.x.DATA / 'icons')
        self.x.install_cursor()
        self.assertFalse(self.x.CURSOR_FOLDER.is_symlink())
        self.x.remove_cursor()
        self.assertFalse(self.x.CURSOR_FOLDER.exists())

    def test_card_installs_in_one_click_and_applies_again(self):
        with patch.object(gui.NativeAppsDialog, 'refresh'): dialog = gui.NativeAppsDialog()
        self.addCleanup(dialog.deleteLater)
        app = dict(self.row(), managed=True)
        for installed, text, arguments in ((False, 'Instalar', ['--install', 'cursor-rgb']), (True, 'Aplicar', ['--cursor'])):
            item = dict(app, installed=installed, apply=installed, removable=installed)
            card = dialog.program_card(item, set())
            self.addCleanup(card.deleteLater)
            button = next(b for b in card.findChildren(gui.QPushButton) if b.accessibleName() == text + ' Cursor RGB')
            dialog.set_busy(False); dialog.cards.setEnabled(True)
            with patch.object(dialog, 'run_helper') as run, patch.object(dialog, 'ask') as ask:
                button.click()
            self.assertEqual(run.call_args.args[0], arguments); ask.assert_not_called()
        card = dialog.program_card(dict(app, installed=True, apply=False, removable=True), set())
        self.addCleanup(card.deleteLater)
        names = [b.accessibleName() for b in card.findChildren(gui.QPushButton)]
        self.assertEqual(names, ['Atualizar Cursor RGB', 'Em uso Cursor RGB', 'Desinstalar Cursor RGB'])


class CornerClockTests(ExtrasCase):
    """The drawing itself is checked in a real KWin by tests/probes/relogio_native.py."""
    def setUp(self):
        super().setUp()
        self.asked, self.loaded, self.answer = [], None, "(0,)"
        screen = lambda name, x, priority: dict(name=name, connected=True, enabled=True, priority=priority, pos=dict(x=x, y=0))
        self.put('outputs', lambda: [screen('HDMI-A-1', 1920, 2), screen('DP-1', 0, 1)])

        def query(command, **_options):
            self.asked.append(command)
            if command[0] == 'gdbus' and command[8].endswith('loadDeclarativeScript'):
                self.loaded = Path(command[9]).read_text(encoding='utf-8')
                return self.answer
            return '(true,)'
        self.put('query', query)

    def choice(self):
        return json.loads(self.loaded.split('choice: (', 1)[1].split(')\n', 1)[0])

    def row(self):
        return next(row for row in self.x.rows(ARCH) if row['name'] == 'relogio-jogos')

    def test_starts_at_the_bottom_right_of_the_main_screen(self):
        self.assertFalse(self.row()['installed'])
        self.x.install('relogio-jogos', ARCH)
        self.assertEqual(self.choice(), {'corner': 'bottom-right', 'monitor': 'principal', 'size': 1})
        row = self.row()
        self.assertEqual((row['installed'], row['configure'], row['removable']), (True, True, True))
        self.assertTrue(self.x.already_current(row, ARCH))
        self.assertIn(['kwriteconfig6', '--file', 'kwinrc', '--group', 'Plugins', '--key', 'callas-relogio-jogosEnabled',
                       '--type', 'bool', 'true'], self.asked)
        # The next login reads the same drawing as the open session.
        self.assertEqual((self.x.CORNER_PACKAGE / 'contents/ui/main.qml').read_text(encoding='utf-8'), self.loaded)

    def test_choices_are_kept_by_the_update_and_removed_with_it(self):
        self.x.install_corner()
        for name, value in (('canto', 'top-left'), ('monitor', 'HDMI-A-1'), ('tamanho', 'grande')): self.x.set_corner(name, value)
        self.assertEqual(self.choice(), {'corner': 'top-left', 'monitor': 'HDMI-A-1', 'size': 1.35})
        self.x.install_corner()
        self.assertEqual(self.choice()['corner'], 'top-left')
        self.x.set_corner('monitor', 'todos')
        self.assertEqual(self.choice()['monitor'], 'todos')
        self.assertEqual(self.x.corner_state()['monitores'], [{'name': 'DP-1', 'main': True}, {'name': 'HDMI-A-1', 'main': False}])
        self.x.remove('relogio-jogos')
        self.assertFalse(self.x.CORNER_PACKAGE.exists() or self.x.CORNER_CHOICES.exists())
        self.assertFalse(self.row()['installed'])

    def test_a_refusal_keeps_the_previous_choice(self):
        self.x.install_corner()
        for name, value in (('canto', 'meio'), ('monitor', 'DP-1"})'), ('tamanho', '3'), ('cor', 'azul')):
            with self.assertRaises(ValueError): self.x.set_corner(name, value)
        self.answer = '(-1,)'
        with self.assertRaisesRegex(RuntimeError, 'não carregou'): self.x.set_corner('canto', 'top-left')
        self.assertEqual(self.x.corner_choices()['canto'], 'bottom-right')
        self.x.CORNER_CHOICES.write_text('["estragado"]')
        self.assertEqual(self.x.corner_choices(), self.x.CORNER_DEFAULT)

    def test_page_marks_what_is_in_use_and_asks_for_the_change(self):
        with patch.object(gui.NativeAppsDialog, 'refresh'): dialog = gui.NativeAppsDialog()
        self.addCleanup(dialog.deleteLater)
        state = dict(canto='bottom-right', monitor='principal', tamanho='medio',
                     monitores=[{'name': 'DP-1', 'main': True}, {'name': 'HDMI-A-1', 'main': False}])
        with patch.object(dialog, 'run_helper') as run:
            dialog.show_config(dict(self.row(), installed=True))
            self.assertEqual(run.call_args.args[0], ['--relogio-jogos'])
            run.call_args.args[2](0, json.dumps(state), '')
            page = dialog.config_pages['relogio-jogos']
            marked = lambda: {key for key, button in page.buttons.items() if button.isChecked()}
            self.assertEqual(marked(), {('canto', 'bottom-right'), ('monitor', 'principal'), ('tamanho', 'medio')})
            self.assertEqual({value for name, value in page.buttons if name == 'monitor'}, {'principal', 'todos', 'DP-1', 'HDMI-A-1'})
            page.buttons['canto', 'top-left'].click()
            self.assertEqual(run.call_args.args[0], ['--relogio-jogos', 'canto', 'top-left'])
            self.assertIn(('canto', 'bottom-right'), marked())  # Until the clock really moves.
            run.call_args.args[2](1, '', 'O KWin não respondeu.')
            self.assertEqual(page.status.text(), 'O KWin não respondeu.')
            page.buttons['monitor', 'todos'].click()
            run.call_args.args[2](0, json.dumps(dict(state, monitor='todos')), '')
            self.assertIn(('monitor', 'todos'), marked())
            self.assertNotIn(('monitor', 'principal'), marked())


class VibranceTests(ExtrasCase):
    def test_old_script_is_recognised_and_replaced_once(self):
        program = self.home / '.local/bin/nvibrant'
        self.x.write(program, '#!/bin/sh\n', 0o755)
        script = self.home / 'N apagar/DigitalVibrance.sh'
        self.x.write(script, '#!/usr/bin/env bash\nnvibrant 1023 1023\n', 0o755)
        self.x.write(self.x.AUTOSTART / 'DigitalVibrance.sh.desktop', f"[Desktop Entry]\nExec='{script}'\n")
        self.x.write(self.x.AUTOSTART / 'steam.desktop', '[Desktop Entry]\nExec=/usr/bin/steam -silent\n')
        with patch.object(self.x, 'NVIDIA', self.home):
            row = next(row for row in self.x.rows(ARCH) if row['name'] == 'nvibrant')
        self.assertTrue(row['installed'])
        with patch.object(self.x, 'run') as run:
            self.x.set_nvibrant(50)
        self.assertEqual(run.call_args.args[0], [str(self.x.NVIBRANT / 'DigitalVibrance.sh')])
        self.assertIn(' 512 512 512 512 512 512', (self.x.NVIBRANT / 'DigitalVibrance.sh').read_text())
        self.assertEqual(sorted(path.name for path in self.x.AUTOSTART.iterdir()),
                         ['callas-nvibrant.desktop', 'steam.desktop'])
        self.assertTrue((self.x.STATE / 'nvibrant-anterior/DigitalVibrance.sh.desktop').is_file())
        self.assertTrue(script.is_file())
        with self.assertRaises(ValueError):
            self.x.set_nvibrant(101)


    def test_script_shipped_by_callas_os_is_recognised(self):
        script = self.home / '.local/bin/DigitalVibrance.sh'
        self.x.write(script, '#!/usr/bin/bash\nexec nvibrant 1023\n', 0o755)
        self.x.write(self.x.AUTOSTART / 'digital-vibrance.desktop', f'[Desktop Entry]\nExec="/usr/bin/bash" "{script}"\n')
        self.assertEqual([entry.name for entry in self.x.old_nvibrant()], ['digital-vibrance.desktop'])

    def test_arch_uses_the_package_and_others_a_private_copy(self):
        with patch.object(self.x, 'NVIDIA', self.home), patch.object(self.x, 'set_nvibrant'), \
                patch.object(self.x, 'install_nvibrant_copy') as copy, \
                patch.object(self.x, 'install_package', return_value=True) as package:
            self.x.install_nvibrant(ARCH)
            package.assert_called_once_with('nvibrant-bin', ARCH)
            copy.assert_not_called()
            self.x.install_nvibrant(FEDORA)
            copy.assert_called_once()


class PeripheralsTests(ExtrasCase):
    def setUp(self):
        super().setUp()
        self.put('PERIPHERALS_PACKAGE', ROOT / 'perifericos/callas-perifericos.tar.gz')
        self.put('PERIPHERALS_RULE', self.home / '71-callas-perifericos.rules')
        self.put('QUIRKS', self.home / 'libinput/local-overrides.quirks')
        self.commands, self.elevated = [], []
        self.put('query', lambda argv, **options: self.commands.append([str(item) for item in argv]) or '')
        self.put('root', lambda *arguments: self.elevated.append(arguments))
        patcher = patch.object(self.x.subprocess, 'Popen')
        self.started = patcher.start()
        self.addCleanup(patcher.stop)

    def test_install_update_and_remove(self):
        launcher = self.x.PERIPHERALS / 'callas-perifericos'
        with patch.object(self.x, 'has_qt', return_value=True):
            self.x.install_peripherals(FEDORA)
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertEqual(self.started.call_args.args[0], [str(launcher), '--bandeja'])
        self.assertIn([str(launcher), '--iniciar-sozinho'], self.commands)
        self.assertEqual(self.elevated, [('--root-perifericos', 'on')])
        self.assertTrue(self.x.peripherals_version())
        # An update keeps the autostart choice, closes the old copy and asks no password again.
        self.x.root_peripherals('on')
        self.commands.clear(), self.elevated.clear()
        with patch.object(self.x, 'has_qt', return_value=True):
            self.x.install_peripherals(FEDORA)
        self.assertIn([str(launcher), '--sair'], self.commands)
        self.assertNotIn([str(launcher), '--iniciar-sozinho'], self.commands)
        self.assertEqual(self.elevated, [])
        self.x.remove_peripherals()
        self.assertIn([str(launcher), '--desfazer'], self.commands)
        self.assertEqual(self.elevated, [('--root-perifericos', 'off')])
        self.assertFalse(self.x.PERIPHERALS.exists() or self.x.PERIPHERALS_ENTRY.exists())

    def test_qt_comes_from_the_system_or_a_private_environment(self):
        with patch.object(self.x, 'has_qt', side_effect=[False, True]), \
                patch.object(self.x, 'install_package') as package, patch.object(self.x, 'run') as run:
            self.x.peripherals_python(ARCH)
            package.assert_called_once_with('pyside6', ARCH)
            run.assert_not_called()
        with patch.object(self.x, 'has_qt', side_effect=[False, False, True]), patch.object(self.x, 'run') as run:
            self.assertEqual(self.x.peripherals_python(FEDORA), str(self.x.PERIPHERALS / 'venv/bin/python'))
            self.assertEqual(run.call_args.args[0][-1], 'PySide6-Essentials')

    def test_fast_clicks_are_allowed_without_touching_the_entries_of_the_person(self):
        own = '[Meu mouse]\nMatchName=Outro\nModelBouncingKeys=1\n'
        self.x.write(self.x.QUIRKS, own)
        self.assertFalse(self.x.peripherals_allowed())
        self.x.root_peripherals('on')
        self.assertTrue(self.x.peripherals_allowed())
        text, date = self.x.QUIRKS.read_text(), self.x.QUIRKS.stat().st_mtime_ns
        self.assertTrue(text.startswith(own))
        self.assertEqual(text.count('ModelBouncingKeys=1'), 3)
        self.x.root_peripherals('on')  # repeating does not change the date the app compares with the session
        self.assertEqual((self.x.QUIRKS.read_text(), self.x.QUIRKS.stat().st_mtime_ns), (text, date))
        self.x.root_peripherals('off')
        self.assertEqual(self.x.QUIRKS.read_text(), own)
        self.x.QUIRKS.unlink()
        self.x.root_peripherals('on')
        self.assertEqual(self.x.QUIRKS.read_text(), self.x.QUIRKS_BLOCK)
        self.x.root_peripherals('off')
        self.assertFalse(self.x.QUIRKS.exists())

    def test_rules_cover_only_the_known_interfaces(self):
        lines = self.x.PERIPHERALS_RULES.splitlines()
        self.assertEqual(len(lines), 5)
        self.assertTrue(all('ATTRS{modalias}=="usb:v' in line and line.endswith('TAG+="uaccess"') for line in lines))


class DependencyTests(ExtrasCase):
    def test_question_only_for_what_can_be_installed(self):
        with patch.object(self.x, 'dependency_present', return_value=False):
            self.assertEqual([item['id'] for item in self.x.missing(ARCH, 'paru', 'venv')], ['paru'])
            self.assertEqual(self.x.missing(dict(ARCH, native=True), 'paru'), [])
            self.assertEqual(self.x.missing({'family': 'fedora', 'manager': 'rpm-ostree', 'immutable': True}, 'git'), [])
        with patch.object(self.x, 'dependency_present', return_value=True):
            self.assertEqual(self.x.missing(ARCH, 'paru', 'flatpak'), [])

    def test_dependency_that_did_not_arrive_stops_the_installation(self):
        with patch.object(self.x, 'dependency_present', return_value=False), patch.object(self.x, 'install_aur_helper'):
            with self.assertRaisesRegex(RuntimeError, 'paru'):
                self.x.install_dependencies(['paru'], ARCH)
        with self.assertRaises(ValueError):
            self.x.install_dependencies(['linux'], ARCH)

    def test_aur_program_without_a_helper_never_changes_its_origin(self):
        with patch.object(self.x, 'aur_helper', return_value=None), patch.object(self.x, 'query', return_value=''), \
                patch.object(self.x, 'run') as run, self.assertRaises(RuntimeError):
            self.x.install_package('nvibrant-bin', ARCH)
        run.assert_not_called()


class EpicTests(ExtrasCase):
    def test_appimage_added_by_gear_lever_is_recognised(self):
        self.assertIsNone(self.x.epic_launcher())
        image = self.home / 'AppImages/epic_games_launcher.appimage'
        self.x.write(image, 'x', 0o755)
        entry = self.x.APPLICATIONS / 'epic_games_launcher.desktop'
        self.x.write(entry, f'[Desktop Entry]\nExec=env DESKTOPINTEGRATION=1 {image} %u\nStartupWMClass=EpicGamesLauncher\n')
        self.x.write(self.x.APPLICATIONS / 'outro.desktop', f'[Desktop Entry]\nExec={self.home}/linuxtoys.appimage\n')
        self.assertEqual(self.x.epic_launcher(), (entry, image))
        self.assertEqual(self.x.epic_version(image), '')


class VentoyTests(ExtrasCase):
    def setUp(self):
        super().setUp()
        self.elevated = []
        self.put('VENTOY', self.home / 'opt/callas-ventoy')
        self.put('VENTOY_AUR', self.home / 'opt/ventoy')
        self.put('ventoy_running', lambda: False)
        self.put('ventoy_package', lambda: None)
        self.put('root', lambda *arguments: self.elevated.append(arguments))

    def archive(self, version='1.1.19', skip=''):
        """A package with the layout of the official one."""
        path = self.home / 'ventoy.tar.gz'
        with tarfile.open(path, 'w:gz') as bundle:
            for name in ('VentoyGUI.x86_64', 'ventoy/version', 'boot/boot.img', 'tool/x86_64/Ventoy2Disk.gtk3',
                         'WebUI/static/img/VentoyLogo.png'):
                if name != skip:
                    member = tarfile.TarInfo(f'ventoy-{version}/{name}')
                    data = version.encode()
                    member.size, member.mode = len(data), 0o755
                    bundle.addfile(member, io.BytesIO(data))
        return path, hashlib.sha256(path.read_bytes()).hexdigest()

    def release(self, **changes):
        item = dict(name='ventoy-1.1.19-linux.tar.gz', digest='sha256:' + 'a' * 64,
                    browser_download_url=self.x.VENTOY_FILES + 'v1.1.19/ventoy-1.1.19-linux.tar.gz')
        other = dict(item, name='ventoy-1.1.19-windows.zip')
        body = json.dumps({'assets': [other, dict(item, **changes)]}).encode()
        return patch.object(self.x.urllib.request, 'urlopen', return_value=io.BytesIO(body))

    def test_only_the_official_linux_package_with_a_checksum_is_accepted(self):
        with self.release():
            self.assertEqual(self.x.published_ventoy()[::2], ('1.1.19', 'a' * 64))
        for changes in (dict(digest=None), dict(browser_download_url='https://exemplo.com/v.tar.gz'), dict(name='x.tar.gz')):
            with self.release(**changes), self.assertRaises(RuntimeError):
                self.x.published_ventoy()

    def test_install_reaches_the_menu_and_a_second_time_downloads_nothing(self):
        self.put('published_ventoy', lambda: ('1.1.19', 'https://x', 'abc'))
        with patch.object(self.x, 'download', return_value='outro'), self.assertRaises(RuntimeError):
            self.x.install_ventoy(FEDORA)
        self.assertEqual(self.elevated, [])
        self.assertFalse(self.x.VENTOY_ENTRY.exists())
        with patch.object(self.x, 'download', return_value='abc'):
            self.x.install_ventoy(FEDORA)
        self.assertEqual((self.elevated[0][:2], self.elevated[0][3]), (('--root-ventoy', 'instalar'), 'abc'))
        self.assertIn('Exec=' + str(self.x.VENTOY), self.x.VENTOY_ENTRY.read_text())
        self.x.write(self.x.VENTOY / 'ventoy/version', '1.1.19\n')
        with patch.object(self.x, 'download') as download:
            self.x.install_ventoy(FEDORA)
        download.assert_not_called()

    def test_system_step_checks_the_package_again_and_keeps_the_settings(self):
        path, digest = self.archive()
        with self.assertRaises(RuntimeError):
            self.x.root_ventoy('instalar', str(path), '0' * 64)
        self.assertFalse(self.x.VENTOY.exists())
        self.x.root_ventoy('instalar', str(path), digest)
        settings = self.x.VENTOY / 'Ventoy2Disk.ini'
        self.assertIn('Português Brasileiro', settings.read_text())
        self.assertEqual(self.x.ventoy_version(), '1.1.19')
        settings.write_text('minha escolha')
        self.x.root_ventoy('instalar', *map(str, self.archive('1.1.20')))
        self.assertEqual((self.x.ventoy_version(), settings.read_text()), ('1.1.20', 'minha escolha'))
        with self.assertRaises(RuntimeError):
            self.x.root_ventoy('instalar', *map(str, self.archive('1.1.21', skip='boot/boot.img')))
        self.assertEqual(self.x.ventoy_version(), '1.1.20')
        self.x.root_ventoy('remover')
        self.assertFalse(self.x.VENTOY.exists())

    def aur_package(self):
        self.x.write(self.x.VENTOY_AUR / 'tool/x86_64/Ventoy2Disk.gtk3', 'x', 0o755)

    def test_aur_package_opens_the_gtk_window_on_plasma(self):
        """On Plasma, Ventoy picks its Qt 5 window by itself, and Plasma 6 has no Qt 5: nothing opened."""
        self.x.root_ventoy('idioma')
        self.assertFalse(self.x.VENTOY_AUR.exists())
        self.aur_package()
        self.x.root_ventoy('idioma')
        self.assertEqual((self.x.VENTOY_AUR / 'ventoy_gui_type').read_text(), 'gtk3\n')
        self.assertIn('Português Brasileiro', (self.x.VENTOY_AUR / 'Ventoy2Disk.ini').read_text())
        (self.x.VENTOY_AUR / 'ventoy_gui_type').write_text('qt5\n')
        (self.x.VENTOY_AUR / 'Ventoy2Disk.ini').write_text('minha escolha')
        self.x.prepare_ventoy()
        self.assertEqual((self.x.VENTOY_AUR / 'ventoy_gui_type').read_text(), 'qt5\n')
        self.assertEqual((self.x.VENTOY_AUR / 'Ventoy2Disk.ini').read_text(), 'minha escolha')

    def test_install_on_arch_prepares_the_window_and_brings_gtk(self):
        self.aur_package()
        self.x.write(self.x.VENTOY_AUR / 'Ventoy2Disk.ini', 'x')  # an install from before the fix
        commands, packages = [], []
        self.put('run', lambda command, **_: commands.append(command))
        self.put('install_package', lambda name, platform: packages.append(name))
        self.put('dependency_present', lambda key: False)
        self.x.install_ventoy(dict(ARCH, native=True))
        self.assertEqual(commands, [['sudo', '-A', '--', '/usr/local/libexec/callas-native', '--install', 'gtk3']])
        self.assertEqual((packages, self.elevated), (['ventoy-bin'], [('--root-ventoy', 'idioma')]))
        self.x.prepare_ventoy()
        self.put('dependency_present', lambda key: True)
        self.x.install_ventoy(dict(ARCH, native=True))
        self.assertEqual((len(commands), len(self.elevated)), (1, 1))

    def test_arch_uses_the_package_already_chosen(self):
        for current, expected in ((None, 'ventoy-bin'), (('ventoy', '1.1.19'), 'ventoy')):
            with patch.object(self.x, 'ventoy_package', return_value=current), \
                    patch.object(self.x, 'install_package') as package:
                self.x.install_ventoy(ARCH)
            package.assert_called_once_with(expected, ARCH)
        self.assertEqual(set(self.elevated), {('--root-ventoy', 'idioma')})

    def test_query_limit_of_github_uses_the_release_page(self):
        page, code = '', 403

        def answer(request, timeout):
            if request.full_url == self.x.VENTOY_RELEASE:
                raise urllib.error.HTTPError(request.full_url, code, 'rate limit exceeded', {}, None)
            return io.BytesIO(page.encode())
        with patch.object(self.x.urllib.request, 'urlopen', answer):
            page = f'<p>{"b" * 64}  ventoy-1.1.18-livecd.iso<br>\n{"a" * 64}  ventoy-1.1.18-linux.tar.gz</p>'
            self.assertEqual(self.x.published_ventoy(), (
                '1.1.18', self.x.VENTOY_FILES + 'v1.1.18/ventoy-1.1.18-linux.tar.gz', 'a' * 64))
            page = f'{"b" * 64}  ventoy-1.1.18-livecd.iso ventoy-1.1.18-linux.tar.gz'  # Never the sum of another file.
            with self.assertRaisesRegex(RuntimeError, 'limitou'): self.x.published_ventoy()
            code = 500
            with self.assertRaises(urllib.error.HTTPError): self.x.published_ventoy()

    def test_open_ventoy_is_never_replaced_or_removed(self):
        self.put('ventoy_running', lambda: True)
        for action in (lambda: self.x.install_ventoy(FEDORA), self.x.remove_ventoy, lambda: self.x.root_ventoy('remover')):
            with self.assertRaisesRegex(RuntimeError, 'aberto'):
                action()
        self.assertEqual(self.elevated, [])


class VideoTests(ExtrasCase):
    def test_new_video_reaches_the_others_switched_off_and_removals_stay(self):
        a, b, c = ({'filename': name, 'enabled': True} for name in 'abc')
        lists = [dict(id=1, videos=[a, c]), dict(id=2, videos=[b])]
        # "b" was already known: it was removed from monitor 1 on purpose.
        self.assertEqual(self.x.merge_videos(lists, {'a', 'b'}, {1, 2}),
                         [(2, [b, dict(c, enabled=False)], False)])
        self.assertEqual(self.x.merge_videos(lists, {'a', 'b', 'c'}, {1, 2}), [])

    def test_monitor_connected_later_receives_the_whole_list(self):
        a, b = ({'filename': name, 'enabled': True} for name in 'ab')
        lists = [dict(id=1, videos=[a, b]), dict(id=9, videos=[])]
        self.assertEqual(self.x.merge_videos(lists, {'a', 'b'}, {1}),
                         [(9, [dict(a, enabled=False), dict(b, enabled=False)], False)])

    def test_package_comes_from_the_kde_store_and_is_checked(self):
        item = {'data': [{'id': 2139746, 'version': '2.0', 'downloadname1': 'v1.tar.gz', 'downloadlink1': 'https://a/1',
                          'downloadmd5sum1': 'x', 'download_version1': '1.0', 'downloadname2': 'v2.tar.gz',
                          'downloadlink2': 'https://a/2', 'downloadmd5sum2': 'y', 'download_version2': '2.0'}]}
        self.assertEqual(self.x.store_file(item), ('2.0', 'https://a/2', 'y'))
        for broken in ({}, {'data': []}, {'data': [{'id': 1}]}):
            with self.assertRaises(RuntimeError):
                self.x.store_file(broken)

    def test_translation_compiles_and_keeps_the_official_header(self):
        folder = self.home / 'plugin'
        self.assertTrue(self.x.translate_video(folder))
        self.assertFalse(self.x.translate_video(folder))
        with open(next(folder.rglob('*.mo')), 'rb') as stream:
            catalog = gettext.GNUTranslations(stream)
        self.assertEqual(catalog.gettext('Slideshow'), 'Apresentação de slides')


    def plugin(self, text=None):
        folder = self.x.DATA / 'plasma/wallpapers' / self.x.VIDEO
        self.x.write(folder / 'metadata.json', '{}')
        self.x.write(folder / 'contents/ui/TasksModel.qml',
                     ''.join(old for old, _ in self.x.VIDEO_CHANGES) if text is None else text)
        return folder

    def test_side_by_side_windows_enter_the_installed_plugin_once(self):
        folder, restarts = self.plugin(), []
        self.put('restart_plasma', lambda: restarts.append(1))
        self.put('video_lists', lambda: [dict(active=False), dict(active=True)])
        self.x.renew_video(); self.x.renew_video()
        text = (folder / 'contents/ui/TasksModel.qml').read_text()
        self.assertEqual(text.count('function screenCovered()'), 1)
        self.assertIn('_maximizedExists || screenCovered()', text)
        self.assertEqual(restarts, [1])
        self.plugin()  # The KDE Store replaced it: it is changed again, and Plasma only restarts if it is in use.
        self.put('video_lists', lambda: [dict(active=False)])
        self.x.renew_video()
        self.assertIn('screenCovered', (folder / 'contents/ui/TasksModel.qml').read_text())
        self.assertEqual(restarts, [1])

    def test_a_plugin_that_changed_too_much_stays_as_it_came(self):
        folder = self.plugin('Item { function outra() {} }')
        self.put('restart_plasma', lambda: self.fail('Plasma restarted'))
        self.x.renew_video()
        self.assertEqual((folder / 'contents/ui/TasksModel.qml').read_text(), 'Item { function outra() {} }')


class DiskTests(ExtrasCase):
    UUID = '11111111-2222-3333-4444-555555555555'

    def setUp(self):
        super().setUp()
        self.fstab = self.home / 'fstab'
        self.before = '# sistema\nUUID=aaaa / btrfs defaults 0 0\nUUID=bbbb /mnt/Meu ext4 defaults 0 2'
        self.fstab.write_text(self.before)
        self.disk = dict(uuid=self.UUID, path='/dev/sdz1', fstype='ext4', automatic='', mounted='')
        self.put('FSTAB', self.fstab)
        self.put('mount_base', lambda: self.home / 'mnt')
        self.put('disks', lambda: [self.disk])
        self.calls = []

    def query(self, fail=''):
        def query(argv, **_):
            self.calls.append(argv[0])
            if argv[0] == fail:
                raise RuntimeError('falhou')
            return ''
        return patch.object(self.x, 'query', query)

    def user(self):
        return str(os.getuid())

    def test_adds_one_line_and_removes_only_it(self):
        with self.query():
            self.x.root_mount(self.UUID, 'Jogos', self.user())
            text = self.fstab.read_text()
            self.assertTrue(text.startswith(self.before + '\n'))
            self.assertIn('nofail', text)
            self.assertEqual(self.x.fstab_entries(text)[self.UUID], (str(self.home / 'mnt/Jogos'), True))
            with self.assertRaises(ValueError):
                self.x.root_unmount('bbbb')
            self.x.root_unmount(self.UUID)
        self.assertEqual(self.fstab.read_text(), self.before + '\n')

    def test_failed_mount_restores_the_file(self):
        with self.query('mount'), self.assertRaises(RuntimeError):
            self.x.root_mount(self.UUID, 'Jogos', self.user())
        self.assertEqual(self.fstab.read_text(), self.before)
        self.assertFalse((self.home / 'mnt/Jogos').exists())

    def test_refuses_bad_names_unknown_disks_and_busy_folders(self):
        (self.home / 'mnt/Cheia').mkdir(parents=True)
        (self.home / 'mnt/Cheia/arquivo').write_text('x')
        for uuid, name in ((self.UUID, '../etc'), (self.UUID, 'a b'), (self.UUID, ''), ('outro', 'HD'), (self.UUID, 'Cheia')):
            with self.query(), self.assertRaises(ValueError):
                self.x.root_mount(uuid, name, self.user())
        self.assertEqual(self.fstab.read_text(), self.before)

    def test_system_disk_is_never_listed(self):
        tree = {'blockdevices': [
            dict(name='nvme0n1', type='disk', children=[
                dict(path='/dev/nvme0n1p3', type='part', fstype='btrfs', uuid='aaaa', size=9, mountpoints=['/var/home', '/'])]),
            dict(name='sda', type='disk', model=None, children=[
                dict(path='/dev/sda1', type='part', fstype='ext4', uuid='BBBB', size=9, label=None, mountpoints=[None]),
                dict(path='/dev/sda2', type='part', fstype='ntfs', uuid='cccc', size=9, mountpoints=[None])])]}
        found = load(self.home)
        with patch.object(found, 'FSTAB', self.fstab), patch.object(found, 'query', return_value=json.dumps(tree)):
            result = found.disks()
        self.assertEqual([(disk['path'], disk['automatic'], disk['managed']) for disk in result],
                         [('/dev/sda1', '/mnt/Meu', False)])


class MonitorTests(ExtrasCase):
    def test_unknown_option_is_refused_and_x11_login_is_left_alone(self):
        with self.assertRaises(ValueError):
            self.x.apply_monitor('DP-1', ['outra'])
        with patch.object(self.x.shutil, 'which', return_value=None), patch.object(self.x, 'login_account', return_value=None), \
                patch.object(self.x, 'root') as root:
            self.x.apply_monitor('DP-1', ['login'])
        root.assert_not_called()

    def test_window_rules_keep_the_personal_ones(self):
        written = {}

        def query(argv, **_):
            if argv[0] == 'kreadconfig6':
                return 'minha-regra\n' if argv[-1] == 'Order' else ''
            if argv[0] == 'kwriteconfig6':
                written[argv[4], argv[6]] = argv[7]
            return ''
        with patch.object(self.x, 'query', query):
            self.x.kwin_rules()
        self.assertEqual(written['General', 'Order'], 'minha-regra,monprincipal-overlay,monprincipal-gsr')
        self.assertEqual(written['monprincipal-overlay', 'screenrule'], '3')


class IdleTests(ExtrasCase):
    def setUp(self):
        super().setUp()
        self.saved, self.calls = {}, []
        self.put('STATE', self.home / 'state')
        self.put('HERE', self.home)

        def query(argv, **_):
            if argv[0] == 'kreadconfig6': return self.saved.get(tuple(argv[1:]), '') + '\n'
            if argv[0] == 'kwriteconfig6': self.saved[tuple(argv[1:-1])] = argv[-1]
            else: self.calls.append(argv)
            return ''
        self.put('query', query)

    def test_callas_os_starts_without_lock_or_suspend_and_asks_only_once(self):
        self.assertEqual(self.x.idle_state(), dict(bloqueio=True, tela=True, suspender=True))
        self.x.main(['--descanso-padrao'])
        self.assertEqual(self.x.idle_state(), dict(bloqueio=False, tela=False, suspender=False))
        self.assertEqual(self.saved['--file', 'kscreenlockerrc', '--group', 'Daemon', '--key', 'LockOnResume'], 'false')
        self.assertIn('org.kde.screensaver.configure', self.calls[0])
        self.x.main(['--descanso', 'bloqueio', 'sim'])
        self.x.main(['--descanso-padrao'])
        self.assertEqual(self.x.idle_state(), dict(bloqueio=True, tela=False, suspender=False))

    def test_default_respects_what_the_person_already_wrote(self):
        key = '--file', 'kscreenlockerrc', '--group', 'Daemon', '--key', 'Autolock'
        self.saved[key] = 'true'
        self.x.main(['--descanso-padrao'])
        self.assertEqual(self.saved[key], 'true')

    def test_other_systems_keep_their_settings(self):
        (self.home / 'portable.json').write_text('{}')
        self.x.main(['--descanso-padrao'])
        self.assertEqual((self.saved, self.calls), ({}, []))


class RateTests(ExtrasCase):
    def setUp(self):
        super().setUp()
        full, small = {'width': 1920, 'height': 1080}, {'width': 1280, 'height': 720}
        self.modes = [dict(id='1', size=full, refreshRate=60.0), dict(id='2', size=full, refreshRate=179.998),
                      dict(id='3', size=small, refreshRate=240.0)]
        self.now, self.asked, self.stuck = {'DP-3': '1', 'HDMI-A-1': '1'}, [], ()
        self.put('time', Mock())

        def query(argv, **_):
            if argv[1] == '-j':
                return json.dumps({'outputs': [dict(name=name, connected=True, enabled=True, currentModeId=mode, modes=self.modes)
                                               for name, mode in self.now.items()]})
            self.asked.append(argv[1:])
            for word in argv[1:]:
                _, name, _, mode = word.split('.')
                if name not in self.stuck: self.now[name] = mode
            return ''
        self.put('query', query)

    def test_both_screens_change_in_one_order_and_nothing_else(self):
        self.x.main(['--hz', '{"DP-3": 179.998, "HDMI-A-1": 179.998}'])
        self.assertEqual(self.asked, [['output.DP-3.mode.2', 'output.HDMI-A-1.mode.2']])

    def test_rate_of_another_resolution_or_screen_changes_nothing(self):
        for rates in ('{"DP-3": 240}', '{"DP-9": 60}', '{"DP-3": 179.998, "HDMI-A-1": 75}'):
            with self.assertRaises(RuntimeError): self.x.main(['--hz', rates])
        self.assertEqual(self.asked, [])

    def test_refused_rate_takes_all_the_screens_back(self):
        self.stuck = ('HDMI-A-1',)
        with self.assertRaisesRegex(RuntimeError, 'voltou como estava'):
            self.x.main(['--hz', '{"DP-3": 179.998, "HDMI-A-1": 179.998}'])
        self.assertEqual(self.now, {'DP-3': '1', 'HDMI-A-1': '1'})


class ExtrasGuiTests(unittest.TestCase):
    ROW = dict(id='extra:x', name='x', title='X', icon='x', description='', source='extra', installed=True, version='',
               origin='Projeto', configure=False, desktop='', managed=True, removable=True, notice='Aviso.')

    def dialog(self, *extras):
        dialog = gui.NativeAppsDialog()
        self.addCleanup(dialog.deleteLater)
        with patch.object(gui, 'EXTRAS_HELPER', ROOT / 'central/callas-extras.py'), \
                patch.object(dialog, 'run_helper') as run:
            dialog.refresh()
            run.call_args.args[2](0, json.dumps(ROWS), '')
            self.assertEqual(run.call_args.args[0], ['--list'])
            run.call_args.args[2](0, json.dumps(extras), '')
        return dialog

    def row(self, name, **values):
        return dict(self.ROW, id='extra:' + name, name=name, title=name, **values)

    def test_smart_video_comes_right_after_claude(self):
        dialog = self.dialog(self.row('aaa'), self.row('smart-video', configure=True))
        self.assertEqual([app['name'] for app, _ in dialog.card_widgets][:3], ['claude-desktop', 'smart-video', 'aaa'])
        with patch.object(dialog, 'run_helper') as run:
            dialog.launch_or_install(dialog.apps[1])
            self.assertEqual(run.call_args.args[0], ['--videos'])

    def test_install_asks_first_and_uses_the_helper(self):
        dialog = self.dialog(self.row('nvibrant', installed=False, configure=True))
        app = next(app for app in dialog.apps if app['name'] == 'nvibrant')
        with patch.object(gui.QMessageBox, 'question', return_value=gui.QMessageBox.Yes) as ask, \
                patch.object(dialog, 'run_helper') as run:
            dialog.launch_or_install(app)
        self.assertIn('Aviso.', ask.call_args.args[2])
        self.assertEqual(run.call_args.args[0], ['--install', 'nvibrant'])

    def test_failure_of_the_extras_keeps_the_catalog(self):
        dialog = gui.NativeAppsDialog()
        self.addCleanup(dialog.deleteLater)
        with patch.object(gui, 'EXTRAS_HELPER', ROOT / 'central/callas-extras.py'), \
                patch.object(dialog, 'run_helper') as run:
            dialog.refresh()
            run.call_args.args[2](0, json.dumps(ROWS), '')
            run.call_args.args[2](1, '', 'erro')
        self.assertGreater(len(dialog.apps), 1)

    def test_every_item_has_an_icon(self):
        icons = json.loads((ROOT.parent / 'assets/central-callas-os/default-app-icons.json').read_text())['icons']
        for name in ('smart-video', 'relogio-japones', 'relogio-jogos', 'cursor-rgb', 'nvibrant', 'discord', 'risemode', 'EpicGamesLauncher', 'opencode', 'callas-perifericos', 'callas-ultron', 'callas-central-ia', 'ventoy'):
            self.assertIn(name, icons)


if __name__ == '__main__':
    unittest.main()
