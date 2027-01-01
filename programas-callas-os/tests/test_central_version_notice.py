"""New-version question of the Central, on Callas OS and on other distributions."""
import fcntl
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
# Never read or change the choices saved by the person running the tests.
STATE = tempfile.TemporaryDirectory()
os.environ['XDG_STATE_HOME'] = STATE.name


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gui = load('version_notice_gui', ROOT / 'atualizador/callas-update-gui.py')
portable = load('version_notice_portable', ROOT / 'central/callas-central-portable.py')
APP = QApplication.instance() or QApplication([])
FOLDER = tempfile.TemporaryDirectory()
for source in ('atualizador/callas-update-gui.py', 'central/callas-central-portable.py'):
    shutil.copy(ROOT / source, FOLDER.name)
(Path(FOLDER.name) / 'portable.json').write_text('{"version": "3.50.0"}')
portable_gui = load('version_notice_portable_gui', Path(FOLDER.name) / 'callas-update-gui.py')


def wait_for(ready, timeout):
    for _ in range(timeout // 20):
        if ready():
            return True
        QTest.qWait(20)
    return ready()


def tearDownModule():
    FOLDER.cleanup()


class VersionNoticeTests(unittest.TestCase):
    def window(self, module=gui):
        window = module.Window()
        self.addCleanup(window.deleteLater)
        version = patch.object(module, 'installed_version', return_value='3.50.0')
        version.start()
        self.addCleanup(version.stop)
        window.show()
        APP.processEvents()
        return window

    def test_people_read_two_numbers_and_every_delivery_is_still_offered(self):
        for full, name in (('4.0.0', '4.0'), ('4.1.27', '4.1'), ('10.0.3', '10.0'), ('3.100.0', '3.100.0'), (None, None)):
            self.assertEqual(gui.version_name(full), name)
        window = gui.Window(); window.resize(1200, 800)
        for installed, published, text in (('3.100.0', '4.0.0', 'Nova versão 4.0'), ('4.0.0', '4.0.1', 'Nova atualização'),
                                           ('4.0.9', '4.0.10', 'Nova atualização'), ('4.0.31', '4.1.0', 'Nova versão 4.1'),
                                           ('4.9.2', '5.0.0', 'Nova versão 5.0')):
            with self.subTest(published=published), patch.object(gui, 'installed_version', return_value=installed):
                self.assertTrue(gui.newer_version(published, installed))
                window.show_published(published)
                self.assertEqual(window.update_button.text(), text)
        with patch.object(gui, 'version_label', return_value='Central Callas OS 4.0.3 · Bazzite'):
            window.show_version()
        self.assertEqual(window.cover.version.text(), 'Versão 4.0 no Bazzite')
        self.assertIn('4.0.3', window.cover.version.toolTip())

    def test_fifty_deliveries_move_the_number_and_the_change_does_not(self):
        spec = importlib.util.spec_from_file_location('proxima', Path(gui.__file__).resolve().parents[1] / 'instrucoes/proxima-versao.py')
        rule = importlib.util.module_from_spec(spec); spec.loader.exec_module(rule)
        for current, expected in (('4.0.0', '4.0.1'), ('4.0.48', '4.0.49'), ('4.0.49', '4.1.0'), ('4.9.49', '5.0.0')):
            self.assertEqual(rule.next_version(current), expected)
            self.assertTrue(gui.newer_version(expected, current))

    def test_only_a_complete_newer_version_is_offered(self):
        self.assertTrue(gui.newer_version('3.51.0\r\n', '3.50.0'))
        self.assertTrue(gui.newer_version('3.100.0', '3.99.9'))
        for published in ('3.50.0', '3.49.9', '', None, '<html>', '3.51', '3.51.0-beta', '٣.٥١.٠'):
            self.assertFalse(gui.newer_version(published, '3.50.0'))
        self.assertFalse(gui.newer_version('3.51.0', None))

    def test_versions_are_read_without_replacing_any_function(self):
        # The other tests answer the installed version themselves; here it is the real one.
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary) / 'release.json'
            release.write_text(json.dumps({'version': '3.50.0', 'status': 'complete'}))
            with patch.object(gui, 'OS_RELEASE', release):
                self.assertEqual(gui.installed_version(), '3.50.0')
                window = gui.Window()
                self.addCleanup(window.deleteLater)
                window.show()
                window.show_published('3.51.0')
                self.assertEqual(window.update_button.text(), 'Nova versão 3.51.0')
        self.assertEqual(portable_gui.installed_version(), '3.50.0')

    def test_question_stays_centred_at_any_window_size(self):
        window = self.window()
        window.tell('Central atualizada', 'A versão 3.50.0 é a mais nova. ' * 6)
        for width, height in ((690, 620), (900, 770), (1900, 1000)):
            window.resize(width, height)
            for _ in range(3):
                APP.processEvents()
            card = window.notice.card
            for label in (window.notice.title, window.notice.text):
                self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()))
            centre = card.mapTo(window.frame, QPoint(card.width() // 2, card.height() // 2))
            self.assertLessEqual(abs(centre.x() - window.frame.width() // 2), 2)
            self.assertLessEqual(abs(centre.y() - window.frame.height() // 2), 2)

    def test_button_below_the_news_updates_and_opens_the_history(self):
        for module in (gui, portable_gui):
            window = self.window(module)
            window.show_published('3.51.0')
            with patch.object(module, 'action_command', return_value=[shutil.which('sleep'), '30']) as command, \
                    patch.object(module, 'package_state', return_value=None):
                with patch.object(module.QProcess, 'start'):
                    window.update_button.click()
                command.assert_not_called()  # First, what the version brings.
                self.assertIsNone(window.process)
                self.assertIs(window.pages.currentWidget(), window.activity_page)
                self.assertIs(window.operation_views.currentWidget(), window.preview)
                self.assertTrue(window.preview.install.isVisible())
                window.preview.install.click()
                self.assertEqual(window.update_button.text(), 'Atualizando…')
                self.assertEqual([call.args[0] for call in command.call_args_list], ['central'])
                self.assertIs(window.pages.currentWidget(), window.activity_page)
                self.assertFalse(window.notice.isVisible())
                process = window.process
                self.addCleanup(process.wait)
                self.addCleanup(process.kill)
                # Asked again by the icon beside the clock: follow the one that is running.
                window.navigate('home')
                window.update_now()
                self.assertIs(window.process, process)
                self.assertIs(window.pages.currentWidget(), window.activity_page)
                self.assertFalse(window.notice.isVisible())
            window.timer.stop(); window.process = None

    def test_the_central_comes_back_to_the_page_the_person_was_in(self):
        def programs(**choices):
            def opened(window):
                window.navigate('apps')
                if 'shown' in choices: window.programs_page.show_only(choices['shown'])
                window.programs_page.search.setText(choices.get('search', ''))
            return opened

        def area(title):
            return lambda window: window.open_area(title)

        def storage(window):
            window.show_panel(type(window).__init__.__globals__['DisksPanel'])

        def settings(window):
            window.navigate('apps'); window.settings()

        def uninstall(window):
            window.navigate('apps'); window.uninstall_apps()
        everywhere = [lambda window: None, area('Atualizar'), area(gui.CARE_AREA), storage, programs(),
                      programs(shown='installed', search='steam'), lambda window: window.open_updates(),
                      lambda window: window.show_panel(type(window).__init__.__globals__['SystemUpdatePanel']), settings, uninstall,
                      lambda window: window.navigate('appearance'), lambda window: window.monitors(),
                      lambda window: window.show_panel(type(window).__init__.__globals__['WindowsPage']),
                      lambda window: window.show_panel(type(window).__init__.__globals__['GamesPage'])]
        for module in (gui, portable_gui):
            pages = everywhere + ([lambda window: window.open_area(gui.VIDEO_AREA), lambda window: window.show_panel(gui.KernelDialog),
                                   lambda window: window.show_panel(gui.NvidiaDialog)] if module is gui else
                                  [lambda window: window.show_panel(portable_gui.SystemKernel)] * 3)
            if module is portable_gui: pages = pages[1::3]
            for index, opened in enumerate(pages):
                with self.subTest(portable=module.PORTABLE, page=index), \
                        patch.object(module.QProcess, 'start'), patch.object(module, 'package_state', return_value=None), \
                        patch.object(module, 'action_command', return_value=[shutil.which('true')]), \
                        patch.dict(os.environ):
                    window = self.window(module)
                    opened(window)
                    window.program = b'antes'  # the update changed the Central
                    before = window.current_place()
                    with patch.object(window, 'page_busy', return_value=False), \
                            patch.object(window, 'programs_busy', return_value=False):
                        window.start_update('central')
                        self.assertIs(window.pages.currentWidget(), window.activity_page)
                        window.process.wait(5)
                        window.poll()
                        self.assertTrue(wait_for(lambda: window.relaunch, 2000))
                    after = self.window(module)
                    after.return_to(os.environ[module.REOPENED_AT])
                    self.assertEqual(after.current_place(), before)
                    self.assertIsNot(after.pages.currentWidget(), after.activity_page)

    def test_settings_of_a_program_open_when_the_list_arrives(self):
        window = self.window()
        clock = {'name': 'relogio-japones', 'installed': True}
        with patch.object(gui.QProcess, 'start'):
            window.return_to(json.dumps({'page': 'apps', 'shown': 'all', 'config': 'relogio-japones'}))
            page = window.programs_page
            with patch.object(page, 'show_config') as show:
                QTest.qWait(250)
                show.assert_not_called()
                page.process, page.apps = None, [clock]
                self.assertTrue(wait_for(lambda: show.called, 2000))
            show.assert_called_once_with(clock)

    def test_unknown_page_opens_the_start_screen(self):
        window = self.window()
        for text in ('', '{', '[]', '{"page": "PaginaQueSaiu"}', '{"area": "Área que saiu"}'):
            window.return_to(text)
            self.assertEqual(window.current_place(), {'area': '', 'panel': ''})

    def test_places_of_the_previous_version_still_open(self):
        window = self.window()
        for place, area, panel in (({'area': 'Kernel e Driver NVIDIA', 'panel': ''}, gui.VIDEO_AREA, ''),
                                   ({'area': 'Jogos e vídeo', 'storage': False}, gui.VIDEO_AREA, ''),
                                   ({'area': gui.CARE_AREA, 'storage': True}, gui.CARE_AREA, 'DisksPanel'),
                                   ({'page': 'KernelDialog', 'category': 'home'}, gui.VIDEO_AREA, 'KernelDialog'),
                                   ({'page': 'GamesPage', 'category': 'home'}, gui.CARE_AREA, 'GamesPage')):
            with patch.object(gui.QProcess, 'start'):
                window.show_cover(); window.return_to(json.dumps(place))
            self.assertEqual(window.current_place(), {'area': area, 'panel': panel})

    def test_update_waits_for_a_page_and_never_runs_beside_an_installation(self):
        window = self.window()
        window.show_published('3.51.0')
        with patch.object(window, 'start') as start:
            with patch.object(window, 'page_busy', return_value=True):
                window.install_update(); window.install_update()
                QTest.qWait(400)
                start.assert_not_called()
            self.assertTrue(wait_for(lambda: start.called, 2000))
            QTest.qWait(400)
            start.assert_called_once_with('central', stay=True)
        with patch.object(window, 'programs_busy', return_value=True):
            window.install_update()
        self.assertIsNone(window.process)
        self.assertEqual(window.notice.title.text(), 'Uma coisa de cada vez')

    def test_icon_shows_the_news_as_soon_as_the_version_is_known(self):
        self.assertEqual(gui.WINDOW_OPTIONS['--atualizar'], 'update')
        with tempfile.TemporaryDirectory() as temporary:
            fake = Path(temporary) / 'curl'
            original = gui.QProcess.start
            for script, news, title in (('echo 3.51.0', 1, None), ('echo 3.50.0', 0, 'Central atualizada'),
                                           ('exit 6', 0, 'Não consegui verificar')):
                fake.write_text('#!/bin/sh\n' + script + '\n'); fake.chmod(0o755)
                window = self.window()
                window.start = Mock()
                with patch.object(gui.QProcess, 'start', lambda process, program, arguments: original(
                        process, str(fake) if program == 'curl' else program, arguments)):
                    window.check_version()  # The one made when the window opens.
                    window.update_now()
                    self.assertTrue(wait_for(lambda: window.version_query is None, 5000))
                window.start.assert_not_called()
                self.assertEqual(window.operation_views.currentWidget() is window.preview, bool(news))
                self.assertEqual(window.notice.isVisible(), bool(title))
                if title: self.assertEqual(window.notice.title.text(), title)
                self.assertFalse(window.update_wanted)

    CHANGES = ('# Histórico\n\n## 3.52.0 — 2026-12-30\n\n- **Botão novo**: Abre a lista. Com mais detalhe.\n\n'
               '## 3.51.0 — 2026-12-29\n\n- **Som corrigido**: Não falha mais.\n\n## 3.50.0 — 2026-12-28\n\n- **Já instalado**: Antigo.\n')

    def answering(self, module, temporary, version, notes):
        """A false curl with the commit, the version and the list of changes."""
        fake, commit = Path(temporary) / 'curl', version.replace('.', '').rjust(40, 'a')
        (Path(temporary) / 'notes').write_text(notes, encoding='utf-8')
        fake.write_text(f'''#!/bin/sh
for url; do :; done
case "$url" in
  *info/refs*) printf '003d{commit} refs/heads/main\\n0000';;
  */{commit}/*VERSION) echo {version};;
  */{commit}/*CHANGELOG.md) [ -s "{temporary}/notes" ] || exit 6; cat "{temporary}/notes";;
  *) exit 22;;
esac
''')
        fake.chmod(0o755)
        original = module.QProcess.start
        return patch.object(module.QProcess, 'start', lambda process, program, arguments: original(
            process, str(fake) if program == 'curl' else program, arguments))

    def test_news_tell_everything_since_the_installed_version(self):
        for module in (gui, portable_gui):
            window = self.window(module)
            with tempfile.TemporaryDirectory() as temporary, self.answering(module, temporary, '3.52.0', self.CHANGES):
                window.update_now()  # From the icon, with the Central closed until now.
                self.assertTrue(wait_for(lambda: window.preview.explained, 5000))
            self.assertEqual([section['heading'] for section in window.preview.explained], ['Versão 3.52.0', 'Versão 3.51.0'])
            self.assertEqual(window.preview.explained[0]['items'][0]['title'], 'Botão novo')
            self.assertIn('Você está na versão 3.50.0', window.preview.status.text())
            self.assertIsNone(window.process)
            self.assertEqual(window.history_list.currentItem().data(Qt.UserRole), module.NEWS)

    def test_news_without_internet_still_allow_the_update_and_come_back(self):
        window = self.window()
        with tempfile.TemporaryDirectory() as temporary:
            with self.answering(gui, temporary, '3.52.0', ''):
                window.update_now()
                self.assertTrue(wait_for(lambda: 'Não consegui' in window.preview.reading.text(), 5000))
            self.assertTrue(window.preview.install.isEnabled())
            with self.answering(gui, temporary, '3.52.0', self.CHANGES):
                window.version_timer.timeout.emit()
                self.assertTrue(wait_for(lambda: window.preview.explained, 5000))

    def automatic(self, module):
        change = patch.object(module, 'TRAY_HELPER', ROOT / 'central/callas-bandeja.py'); change.start(); self.addCleanup(change.stop)
        tray = module.load_tray()
        for path in (tray.ANNOUNCED, tray.SETTINGS, tray.UPDATED):
            self.assertTrue(path.is_relative_to(STATE.name)); path.unlink(missing_ok=True)
            self.addCleanup(path.unlink, missing_ok=True)
        tray.set_automatic(True)
        for name in ('start_tray', 'announce_version'):
            change = patch.object(module, name); change.start(); self.addCleanup(change.stop)
        return tray

    def test_automatic_update_keeps_the_person_in_the_page_and_reopens(self):
        for module in (gui, portable_gui):
            tray = self.automatic(module)
            window = self.window(module); window.open_area('Atualizar')
            place = window.current_place()
            with tempfile.TemporaryDirectory() as temporary, self.answering(module, temporary, '3.52.0', self.CHANGES), \
                    patch.object(module, 'action_command', return_value=[shutil.which('sleep'), '0.3']), \
                    patch.object(module, 'package_state', return_value=None), patch.object(module, 'write_log', return_value=True), \
                    patch.object(module.QProcess, 'startDetached') as notice, patch.dict(os.environ):
                window.version_timer.timeout.emit()
                self.assertTrue(wait_for(lambda: window.process is not None, 5000))
                self.assertEqual(window.current_place(), place)
                self.assertIs(window.pages.currentWidget(), window.home_page)
                window.version_before = '3.50.0'
                window.program = b'antes'  # the update changed the Central
                module.installed_version.return_value = '3.52.0'
                self.assertTrue(wait_for(lambda: window.relaunch, 5000))
                self.assertEqual(json.loads(os.environ[module.REOPENED_AT]), place)
            self.assertEqual(notice.call_args.args[1][-3:], ['--atualizada', '3.50.0', '3.52.0'])
            module.announce_version.assert_not_called()
            self.assertEqual(tray.updated(), {'de': '3.50.0', 'para': '3.52.0'})
            after = self.window(module)
            with patch.object(after, 'isActiveWindow', return_value=True), patch.object(tray, 'changed_titles', return_value=['Aviso novo']), \
                    patch.object(module, 'load_tray', return_value=tray), patch.object(after, 'show_changes') as changes:
                page = after.pages.currentWidget(); after.look()
                self.assertEqual((after.notice.isVisible(), after.notice.title.text(), after.notice.text.text()),
                                 (True, 'A Central se atualizou', '• Aviso novo'))
                self.assertIs(after.pages.currentWidget(), page)
                after.notice.buttons[0].click()
                changes.assert_called_once()
            tray.mark_updated('3.50.0', '3.52.0')
            self.assertTrue(after.seen())
            self.assertFalse(tray.updated() or after.seen())

    def test_automatic_update_that_fails_waits_and_is_offered(self):
        self.automatic(gui)
        window = self.window()
        with tempfile.TemporaryDirectory() as temporary, self.answering(gui, temporary, '3.52.0', self.CHANGES), \
                patch.object(gui, 'action_command', return_value=[shutil.which('false')]) as command, \
                patch.object(gui, 'package_state', return_value=None), patch.object(gui, 'write_log', return_value=True):
            for _ in range(2):
                window.version_timer.timeout.emit()
                self.assertTrue(wait_for(lambda: window.version_query is None and window.process is None, 5000))
                self.assertTrue(wait_for(lambda: window.live_state == 'failed', 5000))
            command.assert_called_once()
        self.assertIs(window.pages.currentWidget(), window.home_page)
        self.assertFalse(window.notice.isVisible())
        self.assertEqual((window.update_button.text(), window.update_button.isEnabled()), ('Nova versão 3.52.0', True))
        gui.announce_version.assert_called_once_with('3.52.0', True)

    def test_automatic_update_of_system_parts_never_asks_for_the_password(self):
        tray = self.automatic(gui)
        runtime = tempfile.TemporaryDirectory(); self.addCleanup(runtime.cleanup)
        done = Mock(side_effect=[Mock(returncode=gui.NEEDS_SYSTEM, stdout=b''), Mock(returncode=0, stdout=b'')])
        with patch.object(tray, 'UPDATE_LOCK', Path(runtime.name) / 'a'), patch.object(tray, 'WINDOW_LOCK', Path(runtime.name) / 'b'), \
                patch.object(gui, 'load_tray', return_value=tray), patch.object(tray, 'tell_window') as window, \
                patch.object(gui.os, 'geteuid', return_value=1000), patch.object(gui, 'unfinished_update', return_value=False), \
                patch.object(gui, 'installed_version', side_effect=['3.50.0', '3.52.0']), patch.object(gui, 'write_log') as log, \
                patch.object(gui.subprocess, 'run', done), patch.object(gui.subprocess, 'Popen') as popen:
            self.assertEqual(gui.update_alone(), 0)
        self.assertEqual(done.call_args.args[0], ['/usr/bin/sudo', '-n', '--', str(gui.RELEASE_HELPER)])
        log.assert_not_called()  # Callas OS Update keeps its own record.
        window.assert_called_once_with('updated')
        self.assertEqual(popen.call_args.args[0][-3:], ['--atualizada', '3.50.0', '3.52.0'])
        self.assertEqual(tray.updated(), {'de': '3.50.0', 'para': '3.52.0'})

    def test_automatic_update_resumes_the_one_that_stopped_halfway(self):
        tray = self.automatic(gui)
        runtime = tempfile.TemporaryDirectory(); self.addCleanup(runtime.cleanup)
        def run(code, unfinished, versions):
            tray.UPDATED.unlink(missing_ok=True)
            with patch.multiple(tray, UPDATE_LOCK=Path(runtime.name) / 'a', WINDOW_LOCK=Path(runtime.name) / 'b',
                                SYSTEM_LOCK=Path(runtime.name) / 'c', tell_window=Mock()), \
                    patch.object(gui, 'load_tray', return_value=tray), patch.object(gui.os, 'geteuid', return_value=1000), \
                    patch.object(gui, 'unfinished_update', side_effect=unfinished), \
                    patch.object(gui, 'installed_version', side_effect=versions), patch.object(gui, 'write_log') as log, \
                    patch.object(gui.subprocess, 'run', return_value=Mock(returncode=code, stdout=b'')) as done, \
                    patch.object(gui.subprocess, 'Popen') as popen:
                answer = gui.update_alone()
            log.assert_not_called()
            if done.called:  # Only what the system already allows without the password, and never asking for it.
                done.assert_called_once()
                self.assertEqual(done.call_args.args[0], ['/usr/bin/sudo', '-n', '--', str(gui.RELEASE_HELPER)])
            return answer, done.called, popen.called, tray.updated()
        self.assertEqual(run(0, [True, False], ['3.50.0', '3.52.0']), (0, True, True, {'de': '3.50.0', 'para': '3.52.0'}))
        self.assertEqual(run(1, [True, True], ['3.50.0', '3.50.0']), (1, True, False, {}))
        self.assertEqual(run(0, [True, True], ['3.50.0', '3.50.0']), (1, True, False, {}))  # Ended well and is still halfway.
        self.assertEqual(run(0, [True, False], ['3.50.0', '3.50.0']), (0, True, False, {}))  # Nothing new to tell.
        for name in 'abc':
            with open(Path(runtime.name) / name, 'a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                self.assertEqual(run(0, [True, False], ['3.50.0', '3.52.0']), (tray.BUSY, False, False, {}))

    def test_resume_with_the_window_open_is_tried_once(self):
        self.automatic(gui)
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary) / 'release.json'; release.write_text('{"version": "3.50.0", "status": "incomplete"}')
            for program in ('false', 'true'):  # The second ends well and leaves it halfway.
                window = self.window()
                with patch.object(gui, 'OS_RELEASE', release), patch.object(gui, 'RELEASE_HELPER', release), self.answering(gui, temporary, '3.52.0', self.CHANGES), \
                        patch.object(gui, 'package_state', return_value=None), patch.object(gui, 'write_log', return_value=True), \
                        patch.object(gui.subprocess, 'Popen', side_effect=lambda argv, real=subprocess.Popen, **options:
                                     real([shutil.which(program)], **options)) as popen:
                    for _ in range(3):
                        window.version_timer.timeout.emit()
                        self.assertTrue(wait_for(lambda: window.version_query is None and window.process is None, 5000))
                    self.assertTrue(wait_for(lambda: window.live_title and window.process is None, 5000))
                self.assertEqual([call.args[0] for call in popen.call_args_list], [['/usr/bin/sudo', '-n', '--', str(release)]])
                self.assertEqual(window.alone_failed[0], '3.52.0')

    def test_history_has_the_button_and_the_switch_that_starts_what_is_waiting(self):
        tray = self.automatic(gui); tray.set_automatic(False)
        window = self.window(); window.resize(1200, 800)
        controls = window.update_controls
        window.open_history(); window.filter_history('Central')
        self.assertTrue(controls.isVisible() and controls.install.isVisible() and controls.automatic.isVisible())
        self.assertFalse(controls.automatic.isChecked())
        self.assertLess(controls.mapTo(window, QPoint()).y(), window.operation_views.mapTo(window, QPoint()).y())
        window.filter_history('Sistema'); self.assertFalse(controls.isVisible())
        window.filter_history('Central')
        with patch.object(window, 'check_version') as check:
            QTest.mouseClick(controls.install, Qt.LeftButton)
            check.assert_called_once_with(asked=True)
        window.show_published('3.52.0'); window.update_wanted = False
        with patch.object(window, 'start') as start:
            QTest.mouseClick(controls.automatic, Qt.LeftButton)
            self.assertTrue(tray.automatic() and tray.background() and controls.automatic.isChecked())
            start.assert_called_once_with('central', stay=True, alone=True)
            start.reset_mock()
            QTest.mouseClick(controls.automatic, Qt.LeftButton)
            self.assertFalse(tray.automatic() or controls.automatic.isChecked())
            start.assert_not_called()
            QTest.mouseClick(controls.install, Qt.LeftButton)
            start.assert_called_once_with('central', stay=True)
        with patch.object(tray, 'held', return_value=True), patch.object(gui, 'load_tray', return_value=tray):
            window.show_update_controls()
            self.assertEqual((controls.install.text(), controls.install.isEnabled()), ('Atualizando…', False))

    def test_bar_fills_one_by_one_and_only_success_reaches_100(self):
        for code, last in ((0, 100), (1, None)):
            window = self.window(); shown = []
            window.live.bar.valueChanged.connect(shown.append)
            script = ("echo '==> Verificando o que mudou nesta versão…'; echo '==> Baixando a Central…'; "
                      "for n in 1 2 3 4; do echo CALLAS_DOWNLOAD $((n*250000)) 1000000 500000; sleep .15; done; "
                      f"exit {code}")
            with patch.object(gui, 'action_command', return_value=['/bin/sh', '-c', script]), patch.object(gui, 'write_log', return_value=True), \
                    patch.object(gui, 'package_state', return_value=None), patch.object(window, 'reopen_updated'):
                window.start_update('central')
                self.assertTrue(window.live.isVisible())
                self.assertTrue(wait_for(lambda: window.live.download.facts['done'][1].text() == '1,0 MB de 1,0 MB', 5000))
                self.assertEqual((window.live.bar.minimum(), window.live.bar.maximum()), (0, 100))
                self.assertEqual(window.live.download.facts['speed'][1].text(), '0,5 MB/s')
                self.assertTrue(wait_for(lambda: window.process is None, 8000))
            rising = shown[:shown.index(max(shown)) + 1]
            self.assertEqual(rising, list(range(rising[0], rising[-1] + 1)))
            self.assertEqual(max(shown) == 100, last == 100, shown)
            self.assertFalse(window.live.bar.isVisible())

    def test_automatic_update_waits_for_other_work_and_for_the_pause(self):
        tray = self.automatic(gui)
        window = self.window()
        window.show_published('3.52.0')
        with patch.object(window, 'start') as start:
            with patch.object(window, 'operation_busy', return_value=True): window.update_by_itself()
            window.tell('Pergunta', ''); window.update_by_itself(); window.notice.hide()
            tray.set_pause(7); window.follow_pause(); window.update_by_itself()
            start.assert_not_called()
            tray.set_pause(0); window.follow_pause(); window.show_published('3.52.0')
            window.update_by_itself()
            start.assert_called_once_with('central', stay=True, alone=True)
            # One that stopped halfway is resumed by the complete update, once; after a failure it waits for the person.
            start.reset_mock()
            with patch.object(gui, 'unfinished_update', return_value=True):
                tray.set_pause(7); window.follow_pause(); window.update_by_itself()
                start.assert_not_called()
                tray.set_pause(0); window.update_by_itself()
                window.alone_failed = window.published, 0
                window.update_by_itself()
            start.assert_called_once_with('callas', stay=True, alone=True)

    def test_check_uses_the_published_file_and_offline_stays_silent(self):
        with tempfile.TemporaryDirectory() as temporary:
            published = Path(temporary) / 'VERSION'
            for text, found in (('3.51.0\r\n', '3.51.0'), ('3.50.0\r\n', None), (None, None)):
                published.unlink(missing_ok=True)
                if text:
                    published.write_bytes(text.encode())
                fake = Path(temporary) / 'curl'
                fake.write_text(f'#!/bin/sh\nexec cat "{published}"\n')
                fake.chmod(0o755)
                window = self.window()
                original = gui.QProcess.start
                with patch.object(gui.QProcess, 'start', lambda process, program, arguments: original(
                        process, str(fake) if program == 'curl' else program, arguments)):
                    window.check_version()
                    self.assertTrue(wait_for(lambda: window.version_query is None, 5000))
                self.assertEqual(window.published, found)
                self.assertFalse(window.notice.isVisible())

    def test_button_answers_when_asked_and_keeps_the_new_version(self):
        window = self.window(portable_gui)
        self.assertTrue(window.update_button.isVisible())
        self.assertTrue(self.window(gui).update_button.isVisible())
        with tempfile.TemporaryDirectory() as temporary:
            fake = Path(temporary) / 'curl'
            original = portable_gui.QProcess.start

            def ask(script):
                fake.write_text('#!/bin/sh\n' + script); fake.chmod(0o755)
                with patch.object(portable_gui.QProcess, 'start', lambda process, program, arguments: original(
                        process, str(fake) if program == 'curl' else program, arguments)):
                    window.update_button.click()
                    self.assertTrue(wait_for(lambda: window.version_query is None, 5000))
                return window.notice.title.text()
            self.assertEqual(ask('exit 6\n'), 'Não consegui verificar')
            window.notice.buttons[0].click()
            self.assertEqual(ask('echo 3.50.0\n'), 'Central atualizada')
            window.notice.buttons[0].click()
            # Looking for a version is not asking to install it.
            window.start = Mock()
            ask('echo 3.51.0\n')
        self.assertFalse(window.notice.isVisible())
        window.start.assert_not_called()
        self.assertEqual(window.update_button.text(), 'Nova versão 3.51.0')

    def test_open_or_minimized_central_lights_the_button_without_a_question(self):
        for module in (gui, portable_gui):
            for minimized in (False, True):
                window = self.window(module)
                self.assertTrue(window.version_timer.isActive())
                self.assertEqual(window.version_timer.interval(), module.VERSION_INTERVAL)
                if minimized:
                    window.showMinimized()
                with tempfile.TemporaryDirectory() as temporary:
                    fake = Path(temporary) / 'curl'
                    original = module.QProcess.start

                    def tick(script, click=False):
                        fake.write_text('#!/bin/sh\n' + script); fake.chmod(0o755)
                        with patch.object(module.QProcess, 'start', lambda process, program, arguments: original(
                                process, str(fake) if program == 'curl' else program, arguments)):
                            window.version_timer.timeout.emit()
                            self.assertTrue(window.update_button.isEnabled())
                            if click:
                                window.request_update()
                            self.assertTrue(wait_for(lambda: window.version_query is None, 5000))
                        self.assertTrue(window.update_button.isEnabled())
                        return window.update_button.text(), window.update_button.objectName()
                    idle, lit = ('Procurar atualização', 'quiet'), ('Nova versão 3.51.0', 'primary')
                    self.assertEqual(tick('echo 3.50.0\n'), idle)
                    self.assertEqual(tick('echo 3.51.0\n'), lit)
                    self.assertEqual(tick('exit 6\n'), lit)  # A moment without internet forgets nothing.
                    self.assertEqual(tick('echo 3.52.0\n'), ('Nova versão 3.52.0', 'primary'))
                    self.assertFalse(window.notice.isVisibleTo(window))
                    self.assertEqual(tick('echo 3.50.0\n'), idle)
                    # A click during the quiet check gets its answer.
                    self.assertEqual(tick('sleep 0.2; echo 3.51.0\n', click=True), lit)
                    self.assertFalse(window.notice.isVisibleTo(window))
                window.process = Mock()
                with patch.object(window, 'check_version') as check:
                    window.version_timer.timeout.emit()
                check.assert_not_called()
                window.process = None

    def test_known_version_lights_the_button_at_once(self):
        for module in (gui, portable_gui):
            with patch.object(module, 'TRAY_HELPER', ROOT / 'central/callas-bandeja.py'), \
                    patch.object(module, 'installed_version', return_value='3.50.0'):
                record = module.load_tray().ANNOUNCED
                self.assertTrue(record.is_relative_to(STATE.name))
                record.parent.mkdir(parents=True, exist_ok=True)
                self.addCleanup(record.unlink, missing_ok=True)

                def opened():
                    window = module.Window()
                    self.addCleanup(window.deleteLater)
                    return window
                for text, button in (('3.51.0', 'Nova versão 3.51.0'), ('3.50.0', 'Procurar atualização'),
                                     ('estragado', 'Procurar atualização')):
                    record.write_text(text)
                    self.assertEqual(opened().update_button.text(), button)
                record.unlink()
                window = opened()
                # The icon beside the clock finds a version while the window is open.
                for version in ('3.51.0', '3.52.0'):
                    self.assertTrue(module.load_tray().claim_notice(version))
                    self.assertTrue(wait_for(lambda: window.update_button.text() == f'Nova versão {version}', 2000))
                self.assertEqual(window.update_button.objectName(), 'primary')
                self.assertFalse(window.notice.isVisibleTo(window))
                with patch.object(module.QProcess, 'start'):
                    window.check_version()
                self.assertTrue(window.update_button.isEnabled())
                window.version_query = None

    def test_pause_silences_the_central_until_the_day_chosen(self):
        for module in (gui, portable_gui):
            with patch.object(module, 'TRAY_HELPER', ROOT / 'central/callas-bandeja.py'):
                tray = module.load_tray()
                for path in (tray.ANNOUNCED, tray.SETTINGS):
                    self.assertTrue(path.is_relative_to(STATE.name))
                    self.addCleanup(path.unlink, missing_ok=True)
                tray.ANNOUNCED.unlink(missing_ok=True); tray.SETTINGS.unlink(missing_ok=True)
                window = self.window(module); window.resize(1200, 800)
                window.show_published('3.51.0')
                window.show_panel(module.PausePanel)
                panel = window.panels['PausePanel']
                self.assertTrue(wait_for(lambda: panel.isVisible() and not panel.state.isVisible(), 2000))
                self.assertEqual(list(panel.choices), [7, 10, 15, 20, 25, 30])
                panel.choices[15].click(); panel.apply.click()
                self.assertAlmostEqual(tray.paused_until() - time.time(), 15 * 86400, delta=3700)
                self.assertEqual((window.update_button.text(), window.update_button.objectName(), window.published),
                                 ('Central pausada', 'quiet', None))
                self.assertTrue(panel.state.isVisible())
                with patch.object(module.QProcess, 'start') as start, patch.object(module, 'announce_version') as notice:
                    window.version_timer.timeout.emit()
                    window.check_version()
                    tray.claim_notice('3.52.0'); window.read_known_version()
                    # The button at the top, and an old notice still on the screen, lead to the pause.
                    for ask in (window.update_button.click, window.update_now):
                        window.show_cover(); ask()
                        self.assertEqual(window.open_panel, 'PausePanel')
                    start.assert_not_called(); notice.assert_not_called()
                self.assertEqual(window.update_button.text(), 'Central pausada')
                self.assertTrue(window.update_button.isEnabled())
                self.assertFalse(window.notice.isVisibleTo(window))
                # The day arrives, and everything comes back alone.
                with patch.object(module.QProcess, 'start') as start, patch('time.time', return_value=time.time() + 16 * 86400):
                    window.version_timer.timeout.emit()
                    start.assert_called_once()
                self.assertEqual(window.paused_until, 0)
                window.version_query = None
                window.follow_pause()
                with patch.object(module.QProcess, 'start') as start:
                    window.panels['PausePanel'].resume.click()
                    start.assert_called_once()
                window.version_query = None
                self.assertEqual(window.update_button.text(), 'Nova versão 3.52.0')

    def test_pause_made_while_github_answers_wins(self):
        with patch.object(gui, 'TRAY_HELPER', ROOT / 'central/callas-bandeja.py'), tempfile.TemporaryDirectory() as temporary:
            settings = gui.load_tray().SETTINGS
            self.addCleanup(settings.unlink, missing_ok=True)
            window = self.window()
            fake = Path(temporary) / 'curl'
            fake.write_text('#!/bin/sh\nsleep 0.2; echo 3.60.0\n'); fake.chmod(0o755)
            original = gui.QProcess.start
            with patch.object(gui.QProcess, 'start', lambda process, program, arguments: original(
                    process, str(fake) if program == 'curl' else program, arguments)):
                window.check_version(asked=True)
                self.assertEqual(window.pause_updates(7), '')
                self.assertTrue(wait_for(lambda: window.version_query is None, 5000))
            self.assertEqual(window.update_button.text(), 'Central pausada')
            self.assertTrue(window.update_button.isEnabled())

    def test_calendar_goes_from_tomorrow_to_the_end_of_this_month_next_year(self):
        real = gui.QDate
        for today in ((2026, 12, 28), (2027, 1, 31), (2028, 2, 29), (2027, 2, 1), (2026, 10, 31)):
            with self.subTest(today=today), patch.object(gui, 'QDate', wraps=real) as date:
                date.currentDate.return_value = start = real(*today)
                calendar = gui.MiniCalendar(); calendar.show_days(7)
                chosen = []; calendar.chosen.connect(chosen.append)
                while calendar.before.isEnabled(): calendar.before.click()
                while True:
                    for button in calendar.days:
                        if button.isEnabled(): button.click()
                    if not calendar.after.isEnabled(): break
                    calendar.after.click()
                end = start.addYears(1)
                end = real(end.year(), end.month(), end.daysInMonth())
                self.assertEqual(chosen, list(range(1, start.daysTo(end) + 1)))
                self.assertLessEqual(chosen[-1], gui.load_tray().PAUSE_DAYS[1] if gui.load_tray() else 396)
                calendar.show_days(30)
                self.assertEqual([button.text() for button in calendar.days if button.isChecked()], [str(start.addDays(30).day())])

    def test_version_comes_from_the_newest_commit_and_is_downloaded_once(self):
        window = self.window()
        old, new = 'a' * 40, 'b' * 40
        with tempfile.TemporaryDirectory() as temporary:
            fake, log = Path(temporary) / 'curl', Path(temporary) / 'log'
            original = gui.QProcess.start

            def tick(commit, version):
                log.write_text('')
                fake.write_text(f'''#!/bin/sh
for url; do :; done
echo "$url" >> "{log}"
case "$url" in
  *info/refs*) printf '003d{old} refs/heads/main-antiga\\n003d{commit} refs/heads/main\\n0000';;
  */{commit}/*) echo {version};;
  *) exit 22;;
esac
''')
                fake.chmod(0o755)
                with patch.object(gui.QProcess, 'start', lambda process, program, arguments: original(
                        process, str(fake) if program == 'curl' else program, arguments)):
                    window.version_timer.timeout.emit()
                    self.assertTrue(wait_for(lambda: window.version_query is None, 5000))
                self.assertNotIn('api.github.com', log.read_text())
                return window.update_button.text(), len(log.read_text().split())
            self.assertEqual(tick(old, '3.50.0'), ('Procurar atualização', 2))
            self.assertEqual(tick(old, '3.50.0'), ('Procurar atualização', 1))
            self.assertEqual(tick(new, '3.51.0'), ('Nova versão 3.51.0', 2))
            self.assertEqual(tick(new, '3.51.0'), ('Nova versão 3.51.0', 1))
            self.assertEqual(tick('sem-commit', '3.50.0'), ('Nova versão 3.51.0', 1))

    def test_callas_os_resumes_an_update_that_stopped_halfway(self):
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary) / 'release.json'
            with patch.object(gui, 'OS_RELEASE', release):
                window = self.window()
                window.start = Mock()
                fake = Path(temporary) / 'curl'
                fake.write_text('#!/bin/sh\necho 3.50.0\n'); fake.chmod(0o755)
                original = gui.QProcess.start
                for status, text in (('complete', 'Procurar atualização'), ('incompatible-boot', 'Procurar atualização'),
                                     ('incomplete', 'Continuar atualização')):
                    release.write_text(json.dumps({'version': '3.50.0', 'status': status}))
                    with patch.object(gui.QProcess, 'start', lambda process, program, arguments: original(
                            process, str(fake) if program == 'curl' else program, arguments)):
                        window.check_version()
                        self.assertTrue(wait_for(lambda: window.version_query is None, 5000))
                    self.assertEqual(window.update_button.text(), text, status)
                self.assertFalse(window.notice.isVisible())
                window.update_button.click()
                window.start.assert_called_once_with('callas', stay=True)

    def test_portable_update_needs_no_password_and_reopens_by_itself(self):
        window = self.window(portable_gui)
        command = portable_gui.action_command('central')
        self.assertEqual(command[1:], [str(portable_gui.PORTABLE_HELPER), '--update-central'])
        with patch.object(portable_gui, 'action_command', return_value=[shutil.which('true')]), \
                patch.object(portable_gui, 'package_state', return_value=None), \
                patch.object(window, 'refresh_programs'), \
                patch.object(portable_gui.subprocess, 'Popen', wraps=subprocess.Popen) as popen:
            window.program = b'antes'  # the update changed the Central
            window.start('central')
            self.assertNotIn('/usr/bin/sudo', popen.call_args.args[0])
            self.assertTrue(wait_for(lambda: window.process is None, 5000))
            self.assertTrue(wait_for(lambda: window.relaunch, 2000))
        self.assertFalse(window.notice.isVisible())
        self.assertFalse(window.isVisible())

    def test_an_update_that_leaves_the_central_alone_does_not_reopen_it(self):
        for module in (gui, portable_gui):
            window = self.window(module)
            with patch.object(module, 'action_command', return_value=[shutil.which('true')]), \
                    patch.object(module, 'package_state', return_value=None), \
                    patch.object(module, 'write_log', return_value=True), patch.object(window, 'refresh_programs'):
                window.start('central')
                self.assertTrue(wait_for(lambda: window.process is None, 5000))
                QTest.qWait(200)
            self.assertFalse(window.relaunch)
            self.assertIn('não precisou reiniciar', window.status.text())

    def test_an_update_from_the_icon_renews_the_open_list_of_programs(self):
        # 4.3.29 brought Canto this way, and the open window went on without it.
        window = self.window()
        for changed in (False, True):
            with patch.object(window, 'program_changed', return_value=changed), patch.object(window, 'reopen_updated') as reopen, \
                    patch.object(window, 'refresh_programs') as refresh:
                window.updated_outside()
            self.assertEqual((refresh.called, reopen.called), (not changed, changed))

    def test_only_the_files_of_the_central_count_as_a_new_central(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            for name in ('callas-update-gui.py', 'callas-bandeja.py', 'callas-lugares.py', 'callas-ultron.tar.gz'):
                (folder / name).write_bytes(b'1')
            with patch.object(gui, 'installed_program', return_value=folder / 'callas-update-gui.py'):
                before = gui.program_stamp()
                (folder / 'callas-ultron.tar.gz').write_bytes(b'2')
                self.assertEqual(gui.program_stamp(), before)
                (folder / 'callas-bandeja.py').write_bytes(b'2')
                self.assertNotEqual(gui.program_stamp(), before)

    def test_reopening_waits_for_other_work_and_keeps_the_window_state(self):
        for module in (gui, portable_gui):
            for show, state in (('showNormal', 'normal'), ('showMinimized', 'minimized'), ('showMaximized', 'maximized')):
                window = self.window(module)
                getattr(window, show)()
                with patch.dict(os.environ):
                    with patch.object(window, 'operation_busy', return_value=True):
                        window.reopen_updated()
                        QTest.qWait(700)
                        self.assertFalse(window.relaunch)
                    self.assertTrue(wait_for(lambda: window.relaunch, 2000))
                    self.assertEqual(os.environ[module.REOPENED_AS], state)
                self.assertFalse(window.notice.isVisibleTo(window))

    def test_choices_survive_closing_and_reopening_the_central(self):
        names = ('wallpapers', 'layout_choice', 'lock_choice', 'dolphin_choice')

        def reopened():
            window = self.window(portable_gui)
            window.navigate('appearance')
            window.active_page.run = Mock()
            return window.active_page
        saved = portable_gui.choices_file()
        self.assertTrue(saved.is_relative_to(STATE.name))
        saved.unlink(missing_ok=True)
        self.addCleanup(saved.unlink, missing_ok=True)
        page = reopened()
        page.loaded('{"kvantum": true}')
        self.assertFalse(any(getattr(page, name).isChecked() for name in names))
        self.assertFalse(saved.exists())
        for name in ('layout_choice', 'dolphin_choice'):
            getattr(page, name).click()
        page = reopened()
        page.loaded('{"kvantum": true, "dolphin_glass": false}')
        self.assertEqual([getattr(page, name).isChecked() for name in names], [False, True, False, True])
        page.dolphin_choice.click()
        page = reopened()
        page.loaded('{"kvantum": true, "dolphin_glass": true}')
        self.assertEqual([getattr(page, name).isChecked() for name in names], [False, True, False, False])

    def test_a_click_on_a_menu_icon_changes_it_right_away(self):
        appearance = runpy.run_path(str(ROOT / 'atualizador/callas-appearance.py'))
        for module in (gui, portable_gui):
            saved = module.choices_file()
            saved.unlink(missing_ok=True)
            self.addCleanup(saved.unlink, missing_ok=True)
            self.assertEqual({name: file for name, (_, file) in module.MENU_ICONS.items()}, appearance['MENU_ICON_FILES'])
            page = self.appearance_page(module, 'black', 'blue')
            page.loaded('{"kvantum": true}')
            page.mark_active('blue')
            self.assertEqual([button.toolTip() for button in page.icon_choice.buttons.values()],
                             ['Callas', 'Callas grafite', 'Bazzite'])
            self.assertEqual(page.icon_choice.name, '')
            page.theme_buttons.button(1).setChecked(True)
            page.layout_choice.click()
            page.icon_choice.buttons['bazzite'].click()
            self.assertEqual(page.run.call_args.args[0][1:], ['options', 'blue', '--menu-icon', 'bazzite'])
            self.assertNotIn('menu_icon_in_use', module.saved_choices())
            # Without the change, the mark goes back.
            page.run.call_args.kwargs['failed']()
            self.assertEqual(page.icon_choice.name, '')
            self.assertFalse(page.icon_choice.buttons['bazzite'].isChecked())
            page.icon_choice.buttons['bazzite'].click()
            page.run.call_args.args[1]('')
            page.run.call_args.args[1]('{"kvantum": true}')
            self.assertEqual(page.icon_cell.about.text(), 'Bazzite')
            self.assertIn('trocado para Bazzite', page.feedback.text())
            # The option touched before is still waiting for its button.
            self.assertEqual(page.apply_button.text(), 'Aplicar opções')
            # Clicking the one in use puts it again instead of clearing the mark.
            page.icon_choice.buttons['bazzite'].click()
            self.assertTrue(page.icon_choice.buttons['bazzite'].isChecked())
            self.assertEqual(self.appearance_page(module, 'black').icon_choice.name, 'bazzite')

    def test_only_the_black_theme_brings_its_menu_icon(self):
        for module in (gui, portable_gui):
            saved = module.choices_file()
            saved.unlink(missing_ok=True)
            self.addCleanup(saved.unlink, missing_ok=True)
            page = self.appearance_page(module, 'black', 'blue')
            page.loaded('{"kvantum": true}')
            page.controller.confirm_action = lambda title, text, accept, label: accept()
            page.theme_buttons.button(1).setChecked(True)
            page.apply()
            self.assertNotIn('--menu-icon', page.run.call_args.args[0])
            page.theme_buttons.button(0).setChecked(True)
            page.apply()
            command = page.run.call_args.args[0]
            self.assertEqual(command[1:3], ['apply', 'black'])
            self.assertEqual(command[command.index('--menu-icon') + 1], 'graphite')
            page.run.call_args.args[1]('')
            self.assertEqual(page.icon_choice.name, 'graphite')
            self.assertEqual(module.saved_choices()['menu_icon_in_use'], 'graphite')

    def test_the_menu_icon_in_use_is_read_from_plasma(self):
        saved = portable_gui.choices_file()
        saved.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, XDG_CONFIG_HOME=folder):
            self.assertEqual(portable_gui.menu_icon_in_use(), '')
            layout = Path(folder) / 'plasma-org.kde.plasma.desktop-appletsrc'
            layout.write_text('[Containments][2][Applets][3][Configuration][General]\nicon=/icons/callas-kde-menu-black.png\n')
            self.assertEqual(portable_gui.menu_icon_in_use(), 'graphite')
            layout.write_text('[General]\nicon=distributor-logo\n')
            self.assertEqual(portable_gui.menu_icon_in_use(), '')

    def appearance_page(self, module, *themes):
        catalog = [{'id': name, 'name': 'Callas ' + name.title(), 'desktop': ''} for name in themes]
        real = module.read_json_file
        with patch.object(module, 'read_json_file', lambda path, default: catalog
                          if path == module.THEME_CATALOG else real(path, default)):
            window = self.window(module)
            window.navigate('appearance')
        window.active_page.run = Mock()
        return window.active_page

    def test_options_are_applied_and_undone_without_the_theme(self):
        catalog = [{'id': 'blue', 'name': 'Callas Blue', 'desktop': ''}]
        for module in (gui, portable_gui):
            saved = module.choices_file()
            saved.unlink(missing_ok=True)
            self.addCleanup(saved.unlink, missing_ok=True)
            real = module.read_json_file
            with patch.object(module, 'read_json_file', lambda path, default: catalog
                              if path == module.THEME_CATALOG else real(path, default)):
                window = self.window(module)
                window.navigate('appearance')
            page = window.active_page
            page.run = Mock()
            page.loaded('{"kvantum": true}')
            page.mark_active('blue')
            self.assertEqual(page.apply_button.text(), 'Aplicar Callas Blue')
            self.assertTrue(page.undo_options.isHidden() and page.apply_options.isHidden())
            page.layout_choice.click()
            self.assertEqual(page.apply_button.text(), 'Aplicar opções')
            page.apply_button.click()
            glass = ['--dolphin', 'off'] if module.PORTABLE else []
            self.assertEqual(page.run.call_args.args[0][1:], ['options', 'blue', '--layout', *glass])
            page.run.call_args.args[1]('')
            self.assertEqual(page.run.call_args.args[0][1:], ['status'])
            page.run.call_args.args[1](json.dumps({'kvantum': True, 'options_before': {'menu_icon': [
                {'id': 2, 'menus': [{'id': 3, 'icon': '/icons/callas-kde-menu-black.png'}]}]}}))
            self.assertIn('O tema continua o mesmo', page.feedback.text())
            page.undo_options.click()
            self.assertEqual(page.run.call_args.args[0][1:], ['restore-options'])
            page.run.call_args.args[1]('')
            page.run.call_args.args[1]('{"kvantum": true}')
            self.assertEqual(page.icon_choice.name, 'graphite')
            self.assertEqual(module.saved_choices()['menu_icon_in_use'], 'graphite')
            self.assertTrue(page.undo_options.isHidden())
            self.assertEqual(page.apply_button.text(), 'Aplicar Callas Blue')
            # Without a Callas theme in use, the options still go without changing the theme.
            page.mark_active('')
            self.assertFalse(page.apply_options.isHidden())
            page.apply_options.click()
            self.assertEqual(page.run.call_args.args[0][1:], ['options', 'blue', '--layout', *glass])

    def test_options_offer_kvantum_and_can_turn_the_glass_off(self):
        saved = portable_gui.choices_file()
        saved.unlink(missing_ok=True)
        self.addCleanup(saved.unlink, missing_ok=True)
        catalog = [{'id': 'blue', 'name': 'Callas Blue', 'desktop': ''}]
        real = portable_gui.read_json_file
        with patch.object(portable_gui, 'read_json_file', lambda path, default: catalog
                          if path == portable_gui.THEME_CATALOG else real(path, default)):
            window = self.window(portable_gui)
            window.navigate('appearance')
        page = window.active_page
        page.run = Mock()
        page.loaded('{"kvantum": false}')
        page.dolphin_choice.click()
        page.apply_options.click()
        page.run.assert_not_called()
        window.start = Mock()
        window.finish_confirmation(True)
        self.assertEqual(page.run.call_args.args[0][-2:], ['--dolphin', 'on'])
        page.run.call_args.args[1]('')
        page.run.call_args.args[1]('{"kvantum": false, "dolphin_glass": true}')
        window.start.assert_called_once_with('dolphin-glass', stay=True)
        self.assertTrue(page.apply_options.isHidden())
        page.dolphin_choice.click()
        self.assertFalse(page.apply_options.isHidden())
        page.apply_options.click()
        self.assertEqual(page.run.call_args.args[0][-2:], ['--dolphin', 'off'])

    def test_damaged_or_unwritable_choices_never_stop_the_central(self):
        saved = portable_gui.choices_file()
        saved.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(saved.unlink, missing_ok=True)
        for text in ('{broken', '[]', '{"wallpaper": "yes"}'):
            saved.write_text(text)
            window = self.window(portable_gui)
            window.navigate('appearance')
            self.assertFalse(window.active_page.wallpapers.isChecked())
        with patch.object(portable_gui.tempfile, 'NamedTemporaryFile', side_effect=OSError('cheio')), \
                patch.object(portable_gui.sys, 'stderr'):
            window.active_page.wallpapers.click()
        self.assertTrue(window.active_page.wallpapers.isChecked())

    def test_dolphin_glass_is_installed_only_after_confirmation(self):
        catalog = [{'id': 'blue', 'name': 'Callas Blue', 'desktop': ''}]
        real = portable_gui.read_json_file
        with patch.object(portable_gui, 'read_json_file', lambda path, default: catalog
                          if path == portable_gui.THEME_CATALOG else real(path, default)):
            window = self.window(portable_gui)
            window.navigate('appearance')
        page = window.active_page
        page.run = Mock()
        page.loaded('{"kvantum": false}')
        self.assertTrue(page.dolphin_choice.isVisible())
        self.assertFalse(page.dolphin_choice.isChecked())
        page.dolphin_choice.setChecked(True)
        page.apply()
        page.run.assert_not_called()
        window.finish_confirmation(False)
        page.run.assert_not_called()
        page.apply()
        window.finish_confirmation(True)
        self.assertEqual(page.run.call_args.args[0][-2:], ['--dolphin', 'on'])
        window.start = Mock()
        page.run.call_args.args[1]('')
        page.run.call_args.args[1]('{"kvantum": false}')
        window.start.assert_called_once_with('dolphin-glass', stay=True)
        page.loaded('{"kvantum": true, "dolphin_glass": false}')
        self.assertFalse(page.dolphin_choice.isChecked())
        page.apply()
        self.assertEqual(page.run.call_args.args[0][-2:], ['--dolphin', 'off'])


class PortableUpdateTests(unittest.TestCase):
    commit = 'a' * 40

    def update(self, installer, commit=None):
        urls, runner = [], Mock(return_value=Mock(returncode=0))

        def opener(request, timeout):
            urls.append(request.full_url)
            if request.full_url.endswith('.git/info/refs?service=git-upload-pack'):
                return BytesIO(f'001e# service=git-upload-pack\n0000003f{"b" * 40} refs/heads/main-antiga\n'
                               f'003d{commit or self.commit} refs/heads/main\n0000'.encode())
            return BytesIO(installer)
        with patch.object(portable.os, 'geteuid', return_value=1000):
            try:
                return portable.update_central(runner, opener), urls, runner
            except RuntimeError:
                return None, urls, runner

    def test_installer_comes_from_the_resolved_commit(self):
        code, urls, runner = self.update(b'#!/usr/bin/env bash\ntrue\n')
        self.assertEqual(code, 0)
        self.assertFalse([url for url in urls if 'api.github.com' in url])  # 60 queries per hour for a whole house.
        self.assertIn(f'/{self.commit}/programas-callas-os/central/instalar-central.sh', urls[1])
        self.assertEqual(runner.call_args.kwargs['env']['CALLAS_CENTRAL_COMMIT'], self.commit)

    def test_unexpected_downloads_are_never_executed(self):
        for installer, commit in ((b'<html>', None), (b'#!/usr/bin/env bash\n', '../main')):
            code, _, runner = self.update(installer, commit)
            self.assertIsNone(code)
            runner.assert_not_called()

    def test_glass_packages_exist_for_every_supported_manager(self):
        for manager in ('pacman', 'dnf', 'rpm-ostree', 'apt', 'zypper'):
            command = portable.dolphin_glass_command({'manager': manager})
            self.assertTrue(any('kvantum' in part for part in command), manager)


if __name__ == '__main__':
    unittest.main()
