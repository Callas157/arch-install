"""Single-window navigation and icon display without changing host packages."""
from contextlib import redirect_stdout
import gc
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
# Never read or change the choices saved by the person running the tests.
STATE = tempfile.TemporaryDirectory()
os.environ['XDG_STATE_HOME'] = STATE.name
UP = Path(__file__).resolve().parents[1] / 'atualizador'
spec = importlib.util.spec_from_file_location('central_navigation', UP / 'callas-update-gui.py')
gui = importlib.util.module_from_spec(spec); spec.loader.exec_module(gui)
gui.logs_folder = lambda: Path(STATE.name) / 'logs'  # Not the Documents of this person.
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtTest import QTest
APP = gui.QApplication.instance() or gui.QApplication([])

class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.dialog_exec = patch.object(gui.QDialog, 'exec')
        self.dialog_exec.start(); self.addCleanup(self.dialog_exec.stop)
        refresh = patch.object(gui.NativeAppsDialog, 'refresh')
        refresh.start(); self.addCleanup(refresh.stop)

    def tearDown(self):
        for widget in APP.topLevelWidgets(): widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete); gc.collect()

    def test_both_looks_fit_from_the_smallest_window_to_the_largest(self):
        for look in gui.LOOKS:
            gui.save_choice('central_look', look)
            window = gui.Window(); window.show()
            self.assertEqual(window.cover.look, look)
            for name in ('Kernel', 'NVIDIA', 'Plasma', 'Sessão'): window.set_fact(name, '620.85.02')
            for size in ((690, 620), (900, 770), (1100, 620), (1250, 640), (1366, 768), (1914, 1011), (2560, 1440)):
                with self.subTest(look=look, size=size):
                    window.resize(*size); APP.processEvents()
                    cover = window.cover
                    self.assertEqual([plate.text() for plate in cover.plates], [
                        'Atualizar', 'Programas', 'Aparência', gui.VIDEO_AREA, 'Monitores e janelas', 'Limpeza e manutenção'])
                    places = [cover.title.geometry() if cover.look == 'colunas' else cover.search.geometry(),
                              cover.instruments.geometry(), *(plate.geometry() for plate in cover.plates)]
                    for index, place in enumerate(places):
                        self.assertTrue(cover.rect().contains(place), place)
                        self.assertFalse(any(place.intersects(other) for other in places[index + 1:]), place)
                    for plate in cover.plates:
                        self.assertGreaterEqual(plate.height(), 46)
                        self.assertFalse(plate.geometry().toRectF().intersects(cover.emblem_area))
                    self.assertGreaterEqual(cover.emblem_area.width(), 56)
                    self.assertTrue(all(box.isVisible() for box, _label in window.fact_widgets.values()))
            window.close(); window.deleteLater()
        gui.save_choice('central_look', 'asas')

    def test_random_look_changes_at_each_opening_before_the_window_appears(self):
        gui.save_choice('central_look', gui.RANDOM_LOOK)
        self.addCleanup(gui.save_choice, 'central_look', 'asas')
        seen = [gui.Window().cover.look for _opening in range(6)]
        self.assertEqual(set(seen), set(gui.LOOKS))
        self.assertTrue(all(one != other for one, other in zip(seen, seen[1:])))
        gui.save_choice('central_look', 'nao-existe')
        self.assertEqual(gui.opening_look(), 'asas')

    def test_look_chosen_in_the_settings_is_shown_and_saved_at_the_click(self):
        window = gui.Window(); window.show(); window.settings()
        self.addCleanup(gui.save_choice, 'central_look', 'asas')
        page = window.active_page
        self.assertEqual([choice.text() for choice in page.looks.values()], ['Asas', 'Colunas', 'Aleatório'])
        QTest.mouseClick(page.looks['colunas'], gui.Qt.LeftButton)
        self.assertEqual((window.cover.look, gui.saved_choices()['central_look']), ('colunas', 'colunas'))
        QTest.mouseClick(page.looks['aleatorio'], gui.Qt.LeftButton)
        # Nothing moves under the hand; the next opening brings the other one.
        self.assertEqual((window.cover.look, gui.opening_look()), ('colunas', 'asas'))

    def test_other_distributions_keep_the_system_update(self):
        with patch.object(gui, 'PORTABLE', True), patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}):
            window = gui.Window(); window.show()
            window.cover.plates[0].click()
            self.assertIs(window.home_page.currentWidget(), window.areas['Atualizar'])
            with patch.object(window, 'start') as start:
                window.tile_of('sistema').click(); start.assert_not_called()
                window.panels['SystemUpdatePanel'].start.click(); start.assert_called_once_with('sistema')
            window.navigate('apps')
            with patch.object(gui, 'action_command', return_value=['/nao/existe']):
                window.start('central')
            self.assertEqual(window.category, 'home')
            self.assertIs(window.pages.currentWidget(), window.home_page)

    def test_every_tool_opens_something_and_keeps_its_explanation(self):
        for portable in (False, True):
            with self.subTest(portable=portable), patch.object(gui, 'PORTABLE', portable), \
                    patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                    patch.object(gui, 'graphics_vendors', return_value=['NVIDIA', 'AMD']):
                window = gui.Window()
                groups = window.workstation_tools()
                titles = [tool[0] for _heading, tools in groups for tool in tools]
                self.assertEqual(len(titles), len(set(titles)))
                self.assertEqual([tool[0] for heading, tools in groups if heading in window.areas for tool in tools],
                                 [tile.text() for tile in window.buttons])
                self.assertTrue(all(tool[2] and callable(tool[3]) for _heading, tools in groups for tool in tools))
                self.assertEqual([len(tools) for _heading, tools in groups], [2, 2, 2, 4] if portable else [2, 2, 2, 6])

    def test_each_plate_opens_its_area_and_back_returns_to_the_first_screen(self):
        for portable in (False, True):
            with patch.object(gui, 'PORTABLE', portable), patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                    patch.object(gui.MonitorDialog, 'detect'), patch.object(gui.AppearancePage, 'run'):
                window = gui.Window(); window.show()
                kinds = {'Programas': gui.NativeAppsDialog, 'Aparência': gui.AppearancePage}
                for plate in window.cover.plates:
                    with self.subTest(plate=plate.text(), portable=portable):
                        plate.click(); APP.processEvents()
                        if plate.text() in kinds: self.assertIsInstance(window.active_page, kinds[plate.text()])
                        else: self.assertIs(window.home_page.currentWidget(), window.areas[plate.text()])
                        page = window.active_page or window.home_page.currentWidget()
                        next(b for b in page.findChildren(gui.QPushButton) if b.text() == 'Voltar' and b.isVisible()).click()
                        self.assertIs(window.pages.currentWidget(), window.home_page)
                        self.assertIs(window.home_page.currentWidget(), window.cover)

    def test_a_tool_returns_to_its_area_and_escape_or_the_mouse_to_the_first_screen(self):
        window = gui.Window(); window.show()
        for leave in (lambda: QTest.keyClick(window, gui.Qt.Key_Escape), lambda: QTest.mouseClick(window.areas['Limpeza e manutenção'], gui.Qt.BackButton)):
            window.open_area('Limpeza e manutenção')
            window.open_page(gui.SettingsPage); window.active_page.reject()
            self.assertIs(window.home_page.currentWidget(), window.areas['Limpeza e manutenção'])
            leave()
            self.assertIs(window.home_page.currentWidget(), window.cover)

    def updates_page(self, window, **found):
        window.preload_programs(); page = window.programs_page
        page.catalog_stale = False
        page.apps = [dict(id='extra:smart-video', name='smart-video', title='Smart Video', icon='', description='', source='extra',
                          origin='KDE Store', version='2', installed=True, managed=True, removable=True, desktop='')]
        page.updates = dict(dict(flatpak=[], parts=0, native=[], aur=[], others=0, central=[], failed=[]), **found)
        with patch.object(page, 'check_updates') as ask:
            window.open_updates()
            ask.assert_called_once_with(force=True)
        APP.processEvents()
        return page, window.panels['ProgramsUpdatePanel']

    def panel_words(self, panel): return ' '.join(label.text() for label in panel.findChildren(gui.QLabel) if not label.isHidden())

    def test_updates_panel_never_offers_a_native_program_alone(self):
        flatpak = dict(id='org.x.Y', scope='system', title='Y', icon='', version='1', new='2')
        native = dict(id='firefox', title='Firefox', icon='', version='1', new='2')
        for portable, one, every in (
                (False, (['--update', 'eu', 'flatpak:org.x.Y'], True), (['--manual', 'flatpaks'], True)),
                (True, (['update', '--system', '--assumeyes', 'app/org.x.Y'], False), (['--flatpak-update'], False))):
            with self.subTest(portable=portable), patch.object(gui, 'PORTABLE', portable), \
                    patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                    patch.object(gui.pwd, 'getpwuid', return_value=Mock(pw_name='eu')):
                window = gui.Window(); window.show()
                page, panel = self.updates_page(window, flatpak=[flatpak], native=[native], others=3, central=['extra:smart-video'])
                self.assertIs(window.home_page.currentWidget(), window.areas['Atualizar'])
                buttons = {b.accessibleName() or b.text(): b for b in panel.findChildren(gui.QPushButton) if not b.isHidden()}
                self.assertEqual(set(buttons), {'Atualizar Y', 'Atualizar Smart Video', 'Atualizar todos', 'Ir para Atualizar sistema',
                                                'Procurar de novo'})
                self.assertIn('Firefox', self.panel_words(panel)); self.assertIn('mais 3 pacotes', self.panel_words(panel))
                with patch.object(page, 'run_helper') as run:
                    buttons['Atualizar Y'].click()
                    self.assertEqual(run.call_args.args[:2], one)
                    run.reset_mock(); buttons['Atualizar todos'].click()
                    self.assertEqual(run.call_args.args[:2], every)
                    run.call_args.args[2](0, '', '')
                    self.assertEqual(run.call_args.args[:2], (['--install', 'smart-video'], False))
                page.set_busy(True); APP.processEvents()
                self.assertTrue(panel.progress.isVisible()); self.assertFalse(panel.every.isEnabled())
                self.assertIn('Atualizando Smart Video', panel.told.text())
                page.set_busy(False); page.report('Programas atualizados.'); APP.processEvents()
                self.assertEqual(panel.told.text(), 'Programas atualizados.'); self.assertFalse(panel.progress.isVisible())
                buttons['Ir para Atualizar sistema'].click()
                self.assertEqual(window.open_panel, 'SystemUpdatePanel')
                with patch.object(window, 'start') as start:
                    window.panels['SystemUpdatePanel'].start.click(); start.assert_called_once_with('sistema')
                self.assertTrue(window.leave_subpage())
                self.assertIs(window.home_page.currentWidget(), window.cover)

    def test_updates_panel_says_when_all_is_new_and_when_it_could_not_ask(self):
        window = gui.Window(); window.show()
        page, panel = self.updates_page(window)
        self.assertIn('Tudo atualizado.', self.panel_words(panel)); self.assertTrue(panel.every.isHidden())
        page, panel = self.updates_page(window, failed=['Flatpak'])
        self.assertNotIn('Tudo atualizado', self.panel_words(panel)); self.assertIn('Não consegui consultar: Flatpak', self.panel_words(panel))
        with patch.object(gui, 'EXTRAS_HELPER', Path(sys.executable)), \
                patch.object(gui, 'helper_command', return_value=[sys.executable, '-c', 'raise SystemExit(1)']):
            panel.again.click(); APP.processEvents()
            self.assertEqual((panel.again.text(), panel.again.isEnabled()), ('Procurando…', False))
            for _ in range(200):
                if page.checking is None: break
                QTest.qWait(25)
            QTest.qWait(20)
        self.assertTrue(panel.again.isEnabled())
        self.assertNotIn('Tudo atualizado', self.panel_words(panel)); self.assertIn('Não consegui consultar', self.panel_words(panel))
        # From Programas, the same button leads to the same place.
        window.navigate('apps')
        with patch.object(page, 'check_updates'): page.update_button.click()
        self.assertIsNone(window.active_page); self.assertEqual(window.open_panel, 'ProgramsUpdatePanel')

    def test_the_system_has_its_own_pause(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(gui, 'TRAY_HELPER', Path(temporary) / 'callas-bandeja.py'):
            root = Path(gui.__file__).resolve().parents[1]
            (Path(temporary) / 'callas-bandeja.py').write_text((root / 'central/callas-bandeja.py').read_text().replace(
                "SETTINGS = STATE / 'configuracoes.json'", f"SETTINGS = Path({temporary!r}) / 'configuracoes.json'"))
            window = gui.Window(); window.show(); window.show_panel(gui.SystemUpdatePanel); APP.processEvents()
            panel = window.panels['SystemUpdatePanel']
            self.assertTrue(panel.start.isEnabled() and panel.state.isHidden())
            panel.choose(77); self.assertFalse(panel.warning.isHidden())
            panel.apply.click()
            self.assertFalse(panel.start.isEnabled() or panel.state.isHidden())
            self.assertIn('Pausado até', next(tile for tile in window.buttons if tile.text() == 'Atualizar sistema').description)
            self.assertEqual((window.paused_until, window.update_button.text()), (0, 'Procurar atualização'))
            # Nothing else in the Central starts it either; what is already asking shows the pause.
            window.show_cover()
            with patch.object(window, 'confirm_action') as ask, patch.object(gui, 'action_command', return_value=[sys.executable]): window.start('sistema')
            ask.assert_not_called(); self.assertEqual(window.open_panel, 'SystemUpdatePanel')
            native = dict(id='firefox', title='Firefox', icon='', version='1', new='2')
            page, programs = self.updates_page(window, native=[native], flatpak=[dict(native, id='org.f', title='Outro', scope='user')])
            words = self.panel_words(programs)
            self.assertIn('O sistema está pausado até', words); self.assertNotIn('Firefox', words); self.assertIn('Outro', words)
            app = lambda source, name: dict(id=name, name=name, source=source, installed=True)
            self.assertEqual([page.newer(app('native', 'firefox')), page.newer(app('flatpak', 'org.f'))], [False, True])
            panel = window.panels['SystemUpdatePanel']; panel.resume.click()
            self.assertTrue(panel.start.isEnabled() and page.newer(app('native', 'firefox')))

    def test_every_distribution_shows_the_same_screen(self):
        """A change of interface has to reach both modes. Only the kernel, the driver and the reports and repairs of the system belong to Callas OS."""
        def screen(portable):
            with patch.object(gui, 'PORTABLE', portable), \
                    patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                    patch.object(gui, 'graphics_vendors', return_value=['NVIDIA']):
                window = gui.Window(); window.show(); APP.processEvents()
                bar = [(b.text(), b.isVisible(), b.geometry()) for b in window.strip.findChildren(gui.QPushButton)]
                plates = [(plate.text(), plate.geometry()) for plate in window.cover.plates]
                groups = {heading: [tool[:2] for tool in tools] for heading, tools in window.workstation_tools()}
                video = [tool[0] for tool in groups.pop(gui.VIDEO_AREA)]
                care = groups['Limpeza e manutenção']
                groups['Limpeza e manutenção'] = [*care[:2], care[-1]]
                look = gui.AppearancePage(window)
                choices = [box.text() for box in look.findChildren(gui.QCheckBox) if not box.isHidden()]
                return (window.size(), bar, plates, groups, choices), video
        native, native_video = screen(False)
        other, other_video = screen(True)
        self.assertEqual(native, other)
        self.assertEqual((native_video, other_video), (['Kernel Linux', 'Driver de vídeo'], ['Kernel Linux', 'Driver de vídeo']))

    def test_what_left_the_first_screen_of_callas_os_is_still_reachable(self):
        window = gui.Window()
        for title, action in (('Espaço, backups e VMs', 'report'), ('Pacotes órfãos', 'orphans'),
                              ('Reparar Callas OS', 'callas')):
            window.open_area('Limpeza e manutenção')
            with patch.object(window, 'start') as start:
                next(t for t in window.areas['Limpeza e manutenção'].findChildren(gui.ToolTile) if t.text() == title).click()
            start.assert_called_once_with(action)
        with patch.object(gui.QTimer, 'singleShot'), patch.object(window, 'start') as start:
            window.show_panel(gui.DisksPanel)
            for button in window.panels['DisksPanel'].findChildren(gui.QPushButton):
                if button.text() in ('Montar os discos a cada início', 'Recriar HD500G'): button.click()
        self.assertEqual([call.args for call in start.call_args_list], [('disks', True), ('hd500',)])

    def test_game_page_asks_before_collecting_and_fixes_icons_in_place(self):
        listed = '[{"id": "2183900", "name": "Space Marine 2"}]'
        def answer(page, command, callback, **_):
            callback(listed if command[1] == '--jogos' else 'Portal 2: ícone corrigido.\n')
        for portable in (False, True):
            with self.subTest(portable=portable), patch.object(gui, 'PORTABLE', portable), \
                    patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                    patch.object(gui.GamesPage, 'run', answer):
                window = gui.Window(); window.show()
                window.show_panel(gui.GamesPage); APP.processEvents()
                page = window.panels['GamesPage']
                self.assertIs(window.home_page.currentWidget(), window.areas[gui.CARE_AREA])
                page.fix.click()
                self.assertTrue(page.result.isVisible() and page.result.text() == 'Portal 2: ícone corrigido.')
                self.assertEqual(page.games is None, portable)
                if not portable:
                    self.assertEqual(page.games.currentText(), 'Space Marine 2')
                    with patch.object(window, 'start') as start: page.collect.click()
                    start.assert_called_once_with('games:2183900')

    def test_two_video_cards_share_one_button(self):
        with patch.object(gui, 'graphics_vendors', return_value=('AMD', 'NVIDIA')):
            window = gui.Window(); window.show()
        with patch.object(gui, 'graphics_vendors', return_value=('AMD', 'NVIDIA')), patch.object(window, 'show_panel') as opened:
            next(t for t in window.buttons if t.text() == 'Driver de vídeo').click()
            self.assertEqual([b.text() for b in window.notice.buttons], ['AMD', 'NVIDIA', 'Cancelar'])
            window.notice.buttons[1].click()
        opened.assert_called_once_with(gui.NvidiaDialog)

    def test_kernel_driver_and_game_open_below_their_buttons_and_follow_their_operations(self):
        with patch.object(gui, 'graphics_vendors', return_value=('NVIDIA',)), patch.object(gui, 'package_state', return_value={}), \
                patch.object(gui.QProcess, 'start'), patch.object(gui, 'write_log', return_value=True):
            window = gui.Window(); window.show()
            tile = lambda name: next(t for t in window.buttons if t.text() == name)
            for name, kind, action, confirmed in (
                    ('Kernel Linux', gui.KernelDialog, 'kernel:7.3-1', True), ('Kernel Linux', gui.KernelDialog, 'eac-setup', True),
                    ('Driver de vídeo', gui.NvidiaDialog, 'nvidia:620.1', True),
                    ('Diagnóstico de jogo', gui.GamesPage, 'games:1', False), ('Armazenamento', gui.DisksPanel, 'disks', True)):
                with self.subTest(name=name, action=action):
                    page = window.areas[tile(name).area]
                    window.open_area(tile(name).area); tile(name).click(); APP.processEvents()
                    panel = window.panels[kind.__name__]
                    self.assertIs(window.home_page.currentWidget(), page)
                    self.assertEqual([p for p in window.panels.values() if p.isVisible()], [panel])
                    self.assertEqual([t.text() for t in page.findChildren(gui.ToolTile) if t.property('open')], [name])
                    self.assertFalse(window.live.isVisible())
                    with patch.object(gui, 'action_command', return_value=['/bin/true']):
                        window.start(action, confirmed)
                    # Progress and result take the place of the panel, never the history.
                    window.timer.stop(); window.process.wait(5); window.notifier.setEnabled(False)
                    self.assertIs(window.home_page.currentWidget(), page)
                    self.assertIs(window.pages.currentWidget(), window.home_page)
                    self.assertTrue(window.live.isVisible() and page.results.isAncestorOf(window.live))
                    self.assertFalse(panel.isVisible())
                    self.assertEqual((window.live_title, tile(name).state),
                                     ('Discos a cada início' if action == 'disks' else name, 'running'))
                    window.poll(); APP.processEvents()
                    self.assertIsNone(window.process)
                    self.assertIn(tile(name).state, ('done', 'failed'))
                    self.assertTrue(window.live.isVisible())
                    window.notice.hide(); tile(name).click(); APP.processEvents()
                    self.assertFalse(window.live.isVisible())
                    window.show_activity(); APP.processEvents()
                    self.assertTrue(window.live.isVisible()); window.close_activity()
            window.show_cover()
            self.assertEqual(window.current_place(), {'area': '', 'panel': ''})

    def test_what_a_theme_needs_is_downloaded_in_the_appearance_page(self):
        read = {'kvantum': False, 'dolphin_glass': True}
        def answer(page, command, callback, **_):
            callback(gui.json.dumps(read) if command[1] == 'status' else '')
        themes = [{'id': 'black', 'name': 'Black Glass', 'desktop': ''}]
        original = gui.read_json_file
        for manager, code, output, restart in (('pacman', 0, 'installing kvantum', False), ('pacman', 1, 'erro: alvo não encontrado', False),
                                               ('rpm-ostree', 0, gui.RESTART_MARK, True)):
            read['kvantum'] = False
            with self.subTest(manager=manager, code=code), patch.object(gui, 'PORTABLE', True), \
                    patch.object(gui, 'portable_platform', return_value={'name': 'Linux', 'immutable': manager == 'rpm-ostree'}), \
                    patch.object(gui, 'read_json_file', side_effect=lambda path, default: themes if path == gui.THEME_CATALOG else original(path, default)), \
                    patch.object(gui.AppearancePage, 'run', answer), patch.object(gui, 'LOCK_WALLPAPER', '', create=True), patch.object(gui, 'package_state', return_value={}), \
                    patch.object(gui, 'action_command', return_value=[sys.executable]), patch.object(gui, 'write_log', return_value=True), \
                    patch.object(gui.subprocess, 'Popen', return_value=Mock(poll=Mock(return_value=None))):
                window = gui.Window(); window.show(); window.navigate('appearance')
                page = window.active_page; page.dolphin_choice.setChecked(True)
                page.apply_button.click()
                self.assertTrue(window.notice.isVisible()); window.finish_confirmation(True)
                self.assertIs(window.active_page, page)
                self.assertIs(window.pages.currentWidget(), page)
                self.assertTrue(page.progress.isVisible() and page.progress.bar.isVisible())
                self.assertEqual(page.progress.cancel.isVisible(), manager == 'rpm-ostree')
                self.assertFalse(page.needs_glass())  # Another theme can be applied meanwhile, without downloading again.
                window.timer.stop(); os.close(window.master); window.notifier.setEnabled(False)
                read['kvantum'] = code == 0
                self.finish(window, code, output)
                self.assertIs(window.pages.currentWidget(), page)
                self.assertFalse(page.progress.bar.isVisible())
                self.assertEqual(page.kvantum, code == 0)
                self.assertEqual(page.progress.restart.isVisible(), restart)
                if code: self.assertIn('alvo não encontrado', page.progress.status.text())
                # Left and opened again, it still tells the result until the person closes it.
                window.navigate('home'); window.navigate('appearance'); page = window.active_page
                self.assertTrue(page.progress.isVisible())
                page.progress.dismiss.click()
                window.navigate('home'); window.navigate('appearance')
                self.assertFalse(window.active_page.progress.isVisible())

    def finish(self, window, code, output=''):
        """End an operation as the timer would, without running anything."""
        master, slave = gui.pty.openpty(); os.close(slave)
        window.master = master; os.set_blocking(master, False)
        window.notifier = gui.QSocketNotifier(master, gui.QSocketNotifier.Read, window)
        window.process = Mock(returncode=code)
        window.process.poll.return_value = code
        window.live_title = gui.OPERATIONS[window.action][0]
        window.details.setPlainText(output)
        with patch.object(gui, 'package_state', return_value={}):
            window.poll()

    def test_progress_and_result_stay_in_the_button_that_was_clicked(self):
        with patch.object(gui, 'PORTABLE', True), patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                patch.object(gui, 'write_log', return_value=True) as log:
            window = gui.Window(); window.show()
            tile = window.tiles['clean']
            window.action = 'clean'
            window.process = Mock(); window.process.poll.return_value = None
            window.stage.setText('Limpando o cache de pacotes')
            window.details.setPlainText('==> Limpando o cache de pacotes')
            window.poll()
            self.assertEqual((tile.state, tile.message), ('running', 'Limpando o cache de pacotes'))
            tile.click()
            self.assertIs(window.pages.currentWidget(), window.home_page)
            window.navigate('home')
            self.assertIs(window.pages.currentWidget(), window.home_page)
            self.finish(window, 0, 'O que foi limpo:\n• Pacotes\nLimpeza segura concluída. Espaço liberado: cerca de 1,1 GiB.')
            self.assertEqual((tile.state, tile.message), ('done', 'Espaço liberado: cerca de 1,1 GiB'))
            self.assertIs(window.pages.currentWidget(), window.home_page)
            text, category = log.call_args.args
            self.assertEqual(category, 'Manutenção')
            self.assertIn('Operação: Limpeza segura\nResultado: concluída\nResumo: Espaço liberado', text)
            window.notice.hide()
            window.action = 'sistema'
            self.finish(window, 1, 'error: sem internet')
            self.assertEqual(window.tile_of('sistema').state, 'failed')
            # A failure opens its reason by itself.
            self.assertIs(window.home_page.currentWidget(), window.areas['Atualizar'])
            self.assertTrue(window.live.isVisible())
            self.assertIn('sem internet', window.live.reading.text())

    def test_a_running_operation_leaves_the_rest_free_and_can_be_cancelled(self):
        with patch.object(gui, 'PORTABLE', True), patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                patch.object(gui, 'write_log', return_value=True) as log, patch.object(gui, 'package_state', return_value={}):
            window = gui.Window(); window.show()
            script = ('import time\ntry:\n print("==> Baixando", flush=True); time.sleep(30)\n'
                      'except KeyboardInterrupt:\n print("parou", flush=True); raise SystemExit(130)')
            with patch.object(gui, 'action_command', return_value=[gui.sys.executable, '-c', script]):
                window.tiles['report'].click()
            window.close_activity()
            process = window.process
            self.addCleanup(lambda: process.poll() is None and process.kill())
            self.assertFalse(window.tiles['clean'].isEnabled())
            self.assertTrue(all(tile.isEnabled() for tile in window.findChildren(gui.ToolTile) if tile.opens_page))
            tile = window.tiles['report']
            self.assertTrue(tile.cancel.isVisible())
            self.assertTrue(window.navigate('appearance'))
            self.assertTrue(window.navigate('apps'))
            window.programs_page.install_ids(['x'])
            self.assertTrue(window.notice.isVisible())
            window.notice.hide()
            self.assertTrue(window.navigate('home'))
            deadline = time.monotonic() + 10
            while 'Baixando' not in window.details.toPlainText() and time.monotonic() < deadline:
                APP.processEvents(); time.sleep(.01)
            tile.cancel.click()
            while window.process is not None and time.monotonic() < deadline:
                APP.processEvents(); time.sleep(.01)
            self.assertIsNone(window.process)
            self.assertEqual((window.live_state, tile.state), ('cancelled', 'cancelled'))
            self.assertIn('parou', window.details.toPlainText())
            self.assertNotIn('^C', window.details.toPlainText())
            self.assertIn('Resultado: cancelada', log.call_args.args[0])
            self.assertIs(window.pages.currentWidget(), window.home_page)
            self.assertFalse(tile.motion.isActive())

    def test_only_what_is_safe_to_interrupt_offers_cancel(self):
        for portable, immutable, expected in ((True, True, {'sistema', 'flatpaks', 'clean', 'report'}),
                                              (True, False, {'flatpaks', 'clean', 'report'}),
                                              (False, False, {'flatpaks', 'report'})):
            with patch.object(gui, 'PORTABLE', portable), \
                    patch.object(gui, 'portable_platform', return_value={'immutable': immutable}):
                actions = ('sistema', 'flatpaks', 'clean', 'report', 'callas', 'kernel:x', 'hd500', 'central')
                self.assertEqual({action for action in actions if gui.can_cancel(action)}, expected)

    def test_failure_in_another_tab_is_told_without_leaving_it(self):
        window = gui.Window(); window.show()
        window.navigate('apps')
        page = window.pages.currentWidget()
        window.action = 'flatpaks'
        self.finish(window, 1, 'error: sem internet')
        self.assertIs(window.pages.currentWidget(), page)
        self.assertEqual(window.notice.buttons[0].text(), 'Ver detalhes')
        window.notice.buttons[0].click()
        self.assertIs(window.pages.currentWidget(), window.activity_page)

    def run_tool(self, window, action, script, **options):
        popen = subprocess.Popen
        with patch.object(gui, 'action_command', return_value=['/usr/bin/true']), patch.object(gui, 'package_state', return_value={}), \
                patch.object(gui.subprocess, 'Popen', side_effect=lambda argv, **kw: popen([sys.executable, '-u', '-c', script], **kw)):
            window.start(action, **options)
            deadline = time.monotonic() + 8
            while window.process is not None and time.monotonic() < deadline: APP.processEvents(); time.sleep(.01)
        self.assertIsNone(window.process)

    def test_maintenance_shows_its_result_in_its_own_page(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(gui, 'logs_folder', return_value=Path(temporary)):
            window = gui.Window(); window.show(); window.open_area('Limpeza e manutenção')
            self.assertTrue(window.areas[gui.CARE_AREA].results.isHidden())
            report = ('Backups: /x\nCallas OS/a.tar.zst: 100.00 MiB\nCallas OS/b.tar.zst: 50.00 MiB\nSeguranca/c.tar.zst: 0.10 MiB\n'
                      'Partição do sistema: 100.0 GiB usados; 200.0 GiB livres.\n1.0G\t/var/cache/pacman/pkg\n'
                      'Inventário de VMs: não apaga\nPasta: /h\n2048.0 MiB usados | associação não confirmada | /h/win.iso\n')
            self.run_tool(window, 'report', f'print({report!r})')
            self.assertIs(window.pages.currentWidget(), window.home_page)
            self.assertIs(window.home_page.currentWidget(), window.areas['Limpeza e manutenção'])
            self.assertTrue(window.live.isVisible() and window.areas[gui.CARE_AREA].results.isAncestorOf(window.live))
            text = window.live.complete_text().split('Texto técnico')[0]
            for piece in ('Disco do sistema: 107,4 GB usados, 214,7 GB livres', 'Pacotes baixados: 1,1 GB',
                          'Callas OS: 2 cópias, 157 MB', 'Segurança do sistema: 1 cópia, menos de 1 MB', 'win.iso: 2,1 GB, sem máquina virtual conhecida'):
                self.assertIn(piece, text)
            # The same view is lent to the history and comes back.
            window.show_activity()
            self.assertTrue(window.live.isVisible() and window.activity_page.isAncestorOf(window.live))
            window.close_activity()
            self.assertTrue(window.live.isVisible() and window.areas[gui.CARE_AREA].results.isAncestorOf(window.live))
            # The cleaning opens no question over the window.
            self.run_tool(window, 'clean', "print('O que foi limpo:\\n• Pacotes: 1 GiB\\n\\nLimpeza segura concluída. Espaço liberado: 1 GiB.')")
            self.assertFalse(window.notice.isVisible())
            self.assertIn('Espaço liberado: 1 GiB', window.status.text())
            self.assertEqual(window.live.explained[0]['heading'], 'O que foi limpo')
            self.run_tool(window, 'clean', "print('No space left'); raise SystemExit(1)")
            self.assertIs(window.home_page.currentWidget(), window.areas['Limpeza e manutenção'])
            self.assertIn('Faltou espaço', window.live.complete_text())
            # What belongs to another area does not appear here.
            window.action = 'sistema'; window.show_cover(); window.open_area('Limpeza e manutenção')
            self.assertTrue(window.areas[gui.CARE_AREA].results.isHidden())

    def test_storage_opens_in_the_panel_of_the_area(self):
        listed = ('[{"label": "Jogos", "model": "SSD", "mounted": "/", "automatic": "/mnt/Jogos", "managed": true, "size": 1e12,'
                  ' "fstype": "ext4", "uuid": "x"}]')
        with tempfile.TemporaryDirectory() as temporary, patch.object(gui, 'logs_folder', return_value=Path(temporary)), \
                patch.object(gui, 'PORTABLE', True), patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                patch.object(gui.HelperPage, 'run', autospec=True, side_effect=lambda page, command, callback, **_: callback(listed)) as run:
            window = gui.Window(); window.show(); window.open_area('Limpeza e manutenção')
            tile = next(t for t in window.buttons if t.text() == 'Armazenamento')
            tile.click(); APP.processEvents()
            self.assertIs(window.home_page.currentWidget(), window.areas['Limpeza e manutenção'])
            self.assertIsNone(window.active_page)
            self.assertTrue(window.panels['DisksPanel'].isVisible() and window.areas[gui.CARE_AREA].results.isAncestorOf(window.panels['DisksPanel']))
            self.assertIn('Jogos', [label.text() for label in window.panels['DisksPanel'].findChildren(gui.QLabel)])
            next(b for b in window.panels['DisksPanel'].findChildren(gui.QPushButton) if b.text() == 'Parar de montar sozinho').click()
            self.assertTrue(window.notice.isVisible())
            window.notice.buttons[0].click()
            self.assertEqual([call.args[1][1:] for call in run.call_args_list[-2:]], [('--unmount', 'x'), ('--disks',)])
            # Another tool takes the same place, and the disks come back with a click.
            self.run_tool(window, 'clean', "print('Limpeza segura concluída. Pronto.')")
            self.assertTrue(window.live.isVisible() and not window.panels['DisksPanel'].isVisible())
            tile.click(); APP.processEvents()
            self.assertTrue(window.panels['DisksPanel'].isVisible() and not window.live.isVisible())
            window.show_activity(); self.assertTrue(window.live.isVisible()); window.close_activity()
            self.assertTrue(window.panels['DisksPanel'].isVisible() and not window.live.isVisible())
            window.show_cover(); window.open_area('Limpeza e manutenção')
            self.assertFalse(window.panels['DisksPanel'].isVisible())
            # While a disk changes, nothing else starts and the window stays.
            window.panels['DisksPanel'].worker, window.panels['DisksPanel'].changing = Mock(), True
            with patch.object(gui.subprocess, 'Popen') as popen: window.start('clean'); popen.assert_not_called()
            self.assertFalse(window.close()); window.panels['DisksPanel'].worker = None

    def test_unused_packages_are_only_removed_when_the_list_is_the_one_seen(self):
        def script(*names):
            listed = '\n\n'.join(f'Nome                     : {name}\nDescrição                : Biblioteca {name}' for name in names)
            return (f"print({'Candidatos a órfãos:' + chr(10) + listed!r}); a = input('Remover somente os pacotes acima? [s/N]: ');"
                    "print('+ /usr/bin/pacman -R --noconfirm x' if a == 's' else 'Nenhum pacote removido.')")
        with tempfile.TemporaryDirectory() as temporary, patch.object(gui, 'logs_folder', return_value=Path(temporary)):
            window = gui.Window(); window.show(); window.open_area('Limpeza e manutenção')
            self.run_tool(window, 'orphans', script('liba', 'libb'))
            self.assertIn('Nenhum pacote removido', window.details.toPlainText())
            self.assertEqual((window.live.choice.isVisible(), window.live.choice.text()), (True, 'Remover estes 2 pacotes'))
            self.assertIn('liba: Biblioteca liba', window.live.complete_text())
            with patch.object(window, 'start') as start: window.live.choice.click()
            start.assert_called_once_with('orphans', remove=('liba', 'libb'))
            self.run_tool(window, 'orphans', script('liba', 'libc'), remove=('liba', 'libb'))
            self.assertIn('Nenhum pacote removido', window.details.toPlainText())
            self.assertIn('A lista mudou', window.status.text())
            self.run_tool(window, 'orphans', script('liba', 'libc'), remove=('liba', 'libc'))
            self.assertIn('pacman -R', window.details.toPlainText())
            self.assertEqual((window.status.text(), window.live.choice.isVisible()), ('2 pacotes removidos.', False))

    def test_folders_without_accents_are_never_shown_that_way(self):
        spec = importlib.util.spec_from_file_location('logs_names', UP / 'callas-logs.py')
        logs = importlib.util.module_from_spec(spec); spec.loader.exec_module(logs)
        spec = importlib.util.spec_from_file_location('storage_names', UP / 'callas-storage.py')
        storage = importlib.util.module_from_spec(spec); spec.loader.exec_module(storage)
        with tempfile.TemporaryDirectory() as temporary:
            for name in (*logs.CATEGORIES, *storage.CATEGORIES):
                path = Path(temporary) / name / 'x.log'; path.parent.mkdir(exist_ok=True); path.write_text('x')
                self.assertNotRegex(gui.read_record(path)['title'], 'cao|ranca')

    def test_history_is_split_by_kind(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            for name, text in (('Manutencao/a.log', 'Inventário de VMs: x\n'),
                               ('Manutencao/b.log', 'Limpeza segura concluída. Espaço liberado: cerca de 2 MiB. Órfãos, VMs, ISOs ficam.\n'),
                               ('Manutencao/c.log', 'Nenhum candidato a remoção automática\n'),
                               ('Aplicativos/d.log', 'Desinstalar: Spotify | flatpak:x\nCódigo: 0\nok\n'),
                               ('Aplicativos/e.log', 'Atualizar: programas\nCódigo: 0\nok\n'), ('Kernel Linux/f.log', 'x\n'),
                               ('Aplicativos/g.log', 'Operação: Baixar vozes do Ultron\nResultado: concluída\nResumo: Pronto.\n\n==> Voz\nMaior velocidade: 90 MB/s\n'),
                               ('Callas OS Update/h.log', 'Operação: Atualizar a Central\nResultado: concluída\n\nx\n'),
                               ('Sistema/i.log', 'Operação: Atualizar sistema\nResultado: concluída\n\nx\n')):
                (folder / name).parent.mkdir(exist_ok=True); (folder / name).write_text('Histórico: 2\n' + text)
                os.utime(folder / name, (1000 - ord(name[-5]), 1000 - ord(name[-5])))
            with patch.object(gui, 'logs_folder', return_value=folder):
                window = gui.Window(); window.show(); window.show_activity()
                def titles(): return [window.history_list.item(row).text().split('\n')[0] for row in range(window.history_list.count())]
                self.assertEqual(len(titles()), 9)
                self.assertTrue(window.history_filters['Antigos'].isHidden())
                for kind, expected in (('Diagnósticos', ['Espaço, backups e VMs']), ('Limpeza', ['Limpeza segura', 'Pacotes órfãos']),
                                       ('Programas', ['Desinstalar Spotify', 'Atualizar programas']), ('Downloads', ['Baixar vozes do Ultron']),
                                       ('Central', ['Atualizar a Central']), ('Sistema', ['Kernel Linux', 'Atualizar sistema'])):
                    window.history_filters[kind].click()
                    self.assertEqual(titles(), expected)
                    self.assertEqual([name for name, button in window.history_filters.items() if button.isChecked()], [kind])
                window.close_activity(); window.show_activity()
                self.assertEqual(window.history_kind, 'Tudo')

    def test_old_records_wait_for_the_separation(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / 'Aplicativos').mkdir(); (folder / 'Kernel Linux').mkdir()
            old, new = folder / 'Aplicativos/a.log', folder / 'Kernel Linux/2026-12-01_10h00m00s.log'
            old.write_text('Atualizar: programas\nCódigo: 0\nok\n'); new.write_text('Histórico: 2\nx\n')
            before = {path: path.read_bytes() for path in (old, new)}
            with patch.object(gui, 'logs_folder', return_value=folder), redirect_stdout(io.StringIO()) as printed:
                window = gui.Window(); window.show(); window.show_activity()
                def titles(kind):
                    window.filter_history(kind)
                    return [window.history_list.item(row).text().split('\n')[0] for row in range(window.history_list.count())]
                self.assertFalse(window.history_filters['Antigos'].isHidden())
                self.assertEqual((titles('Programas'), titles('Antigos'), titles('Sistema')), ([], ['Atualizar programas'], ['Kernel Linux']))
                self.assertIn('01/12', window.history_list.item(0).text())  # From the name, not from when it was copied.
                gui.separate_history(['--separar-historico'])
                self.assertIn('Nada foi mudado', printed.getvalue()); self.assertEqual(titles('Programas'), [])
                gui.separate_history(['--separar-historico', '--aplicar'])
                self.assertEqual((titles('Programas'), titles('Antigos')), (['Atualizar programas'], ['Atualizar programas', 'Kernel Linux']))
                self.assertEqual(window.history_kind, 'Tudo'); self.assertTrue(window.history_filters['Antigos'].isHidden())
                gui.separate_history(['--separar-historico', '--desfazer'])
                self.assertEqual(titles('Antigos'), ['Atualizar programas'])
                self.assertEqual(before, {path: path.read_bytes() for path in (old, new)})

    def test_what_another_program_downloads_appears_in_the_history(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, XDG_RUNTIME_DIR=temporary), \
                patch.object(gui, 'logs_folder', return_value=Path(temporary) / 'logs'):
            place = Path(temporary) / 'callas-downloads'; place.mkdir()
            data = {'title': 'Baixar a voz imitada do Ultron', 'text': 'Baixando a voz…', 'done': 2e9, 'total': 8e9, 'speed': 85e6, 'peak': 9e7,
                    'started': 1, 'updated': time.time(), 'pid': os.getpid(), 'lines': ['Baixando a voz…']}
            (place / 'imitador.json').write_text(json.dumps(data))
            (place / 'morto.json').write_text(json.dumps({**data, 'pid': 2**22 + 5}))
            (place / 'quebrado.json').write_text('{')
            window = gui.Window(); window.resize(1200, 760); window.show(); window.open_history()
            self.assertEqual(window.history_list.count(), 1)
            self.assertEqual(window.history_list.item(0).text(), 'Baixar a voz imitada do Ultron\nEm andamento · 25% · 85 MB/s')
            self.assertTrue(window.guest.download.isVisible())
            self.assertEqual((window.guest.download.percent.text(), window.guest.bar.value()), ('25%', 25))
            self.assertEqual(window.guest.download.facts['done'][1].text(), '2,0 GB de 8,0 GB')
            self.assertEqual(window.history_button.text(), 'Em andamento')
            (place / 'imitador.json').write_text(json.dumps({**data, 'done': 4e9})); window.follow_guests()
            self.assertEqual(window.guest.download.percent.text(), '50%')
            (place / 'imitador.json').unlink(); window.follow_guests()
            self.assertEqual((window.history_list.count(), window.history_button.text()), (0, 'Histórico'))

    def test_history_opens_in_the_kind_of_what_the_central_is_doing(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(gui, 'logs_folder', return_value=Path(temporary)):
            window = gui.Window(); window.show()
            def chosen(): return [name for name, button in window.history_filters.items() if button.isChecked()]
            for action, kind in (('central', 'Central'), ('codex', 'Downloads'), ('dolphin-glass', 'Downloads'),
                                 ('games', 'Diagnósticos'), ('kernel:x', 'Sistema')):
                with self.subTest(action=action), patch.object(window, 'reopen_updated'):
                    window.close_activity(); seen = []
                    show = window.show_activity
                    with patch.object(window, 'show_activity', side_effect=lambda **k: (show(**k), seen.append(chosen()))):
                        self.run_tool(window, action, "print('ok')")
                        # These two are followed in their own area; the person opens the history there.
                        if action in ('games', 'kernel:x'): self.assertEqual(seen, []); window.show_activity()
                    self.assertEqual(seen[0], [kind])
                    self.assertEqual(chosen(), [kind])
                    self.assertTrue(window.live.isVisible())
            # Started with the history already open in another kind.
            window.history_filters['Limpeza'].click()
            self.run_tool(window, 'codex', "print('ok')"); self.assertEqual(chosen(), ['Downloads'])
            # Opened by the person, with nothing running, it shows everything.
            window.close_activity(); window.history_button.click(); self.assertEqual(chosen(), ['Tudo'])

    def test_history_reads_new_and_old_logs_without_program_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            for name, text in (('Manutenção/a.log', 'Encerrado em: x\nCentral Callas OS 3 · Bazzite\nOperação: Diagnóstico\n'
                                'Resultado: concluída\nResumo: Tudo certo\n\nKernel: 7\nTPM: 2\nSecure Boot: <sim>\n'),
                               ('Aplicativos/b.log', 'Encerrado em: x\nCallas OS | 3\nDesinstalar: Spotify | flatpak:x\nCódigo: 1\nfalhou\n'),
                               ('AUR/c.log', 'texto antigo\n')):
                (folder / name).parent.mkdir(exist_ok=True); (folder / name).write_text(text)
                os.utime(folder / name, (1000 - ord(name[-5]), 1000 - ord(name[-5])))
            (folder / 'AUR/link.log').symlink_to('/etc/passwd')
            with patch.object(gui, 'logs_folder', return_value=folder):
                window = gui.Window(); window.show()
                window.show_activity()
            titles = [window.history_list.item(row).text().split('\n')[0] for row in range(window.history_list.count())]
            self.assertEqual(titles, ['Diagnóstico', 'Desinstalar Spotify', 'AUR'])
            self.assertIn('Tudo certo', window.record.headline.text())
            self.assertIn('Secure Boot, a proteção ao ligar: <sim>', window.record.complete_text())
            self.assertTrue(window.record.reading.isHidden())
            window.history_list.setCurrentRow(1)
            self.assertIn('Não concluído', window.record.status.text())
            self.assertIn('falhou', window.record.reading.text())
            self.assertNotIn('Código', window.record.reading.text())
            window.close_activity()
            self.assertIs(window.pages.currentWidget(), window.home_page)
            self.assertFalse(window.history_button.isChecked())

    def test_history_tells_what_changed_between_the_versions(self):
        pip = 'Requirement already satisfied: PySide6 in ./lib (6)\n'
        def update(version, previous=''):
            return (f'Encerrado em: x\nCentral Callas OS {version} · Bazzite\nOperação: Atualizar a Central\nResultado: concluída\n'
                    f'Resumo: Central atualizada.\n{previous}\n{pip}Central Callas OS {version} instalada para Bazzite. Abra-a.\n')
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            records = (('Central/a.log', update('3.87.2')), ('Central/b.log', update('3.85.0')),
                       ('Central/c.log', update('3.85.0', 'Versão anterior: 3.84.0\n')),
                       ('Callas OS Update/d.log', 'Encerrado em: x\nCallas OS | Callas OS v3.86.0 (Arch Linux) | estado: complete\n'
                        'Callas OS v3.85.0 (Arch Linux) | estado: pending | destino: v3.86.0\nConfigurações atualizadas: Callas OS v3.86.0 (Arch Linux)\n'),
                       ('Central/e.log', 'Encerrado em: x\nOperação: Atualizar a Central\nResultado: não concluída (código 2)\nResumo: Código 2.\n\n'
                        'Nada foi alterado. (HTTP Error 403: rate limit exceeded)\n'),
                       ('Aplicativos/f.log', 'Encerrado em: x\nRestaurar: flatpak:io.github.berarma.Oversteer\nCódigo: 0\n==> Instalando Oversteer\n'
                        '$ flatpak install x\nOversteer: instalado.\n'),
                       ('Sistema/g.log', 'Encerrado em: x\nOperação: Atualizar sistema\nResultado: concluída\n\n(1/2) upgrading mesa\n(2/2) atualizando firefox\n'))
            for age, (name, text) in enumerate(records):
                (folder / name).parent.mkdir(exist_ok=True); (folder / name).write_text(text)
                os.utime(folder / name, (100000 - age * 100, 100000 - age * 100))
            with patch.object(gui, 'logs_folder', return_value=folder), patch.object(gui, 'PORTABLE', True), \
                    patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}):
                window = gui.Window(); window.show(); window.show_activity()
                view = window.record
                headings = lambda: [section['heading'] for section in view.explained]
                self.assertEqual(view.headline.text(), 'A Central foi da versão 3.85.0 para a 3.87.2.')
                self.assertEqual(headings(), ['Versão 3.87.2', 'Versão 3.87.1', 'Versão 3.87.0', 'Versão 3.86.0'])
                shown = lambda: ' '.join(label.text() for label in view.sheet.findChildren(gui.QLabel) if label.isVisible())
                self.assertIn('Soltar em cima fica em cima', shown()); self.assertNotIn('PySide6', shown())
                self.assertNotIn('Instalador sem o limite', shown())
                view.more_button.click()
                self.assertIn('Instalador sem o limite', shown())
                view.copy()
                self.assertIn('PySide6', gui.QApplication.clipboard().text())
                self.assertIn('Barra de formatos', gui.QApplication.clipboard().text())
                window.history_list.setCurrentRow(1)
                self.assertIn('já estava na versão 3.85.0', view.headline.text())
                self.assertEqual(view.more_button.text(), 'Mostrar tudo')
                window.history_list.setCurrentRow(2)
                self.assertEqual(view.headline.text(), 'A Central foi da versão 3.84.0 para a 3.85.0.')
                window.history_list.setCurrentRow(3)
                self.assertEqual(view.headline.text(), 'A Central foi da versão 3.85.0 para a 3.86.0.')
                window.history_list.setCurrentRow(4)
                self.assertIn('O GitHub limitou as consultas', shown()); self.assertNotIn('HTTP', shown())
                window.history_list.setCurrentRow(5)
                self.assertEqual(view.stage.text(), 'Instalar Oversteer'); self.assertNotIn('$', shown())
                window.history_list.setCurrentRow(6)
                self.assertIn('Sistema: 2 pacotes atualizados mesa, firefox.', shown())
                view.details_button.click()
                self.assertTrue(view.details.isVisible())

    def test_deliveries_of_one_version_are_read_together(self):
        note = lambda text: [gui.split_note(f'**{text}**: explicação.')]
        notes = {'4.1.0': ('02/01/2027', note('D')), '4.0.2': ('28/12/2026', note('C')), '4.0.1': ('27/12/2026', note('B')),
                 '4.0.0': ('27/12/2026', note('A')), '3.100.0': ('27/12/2026', note('Z'))}
        def explain(before, after):
            text = f'Central Callas OS {after} instalada para Bazzite.\n'
            headline, sections = gui.explain_update({'text': text, 'previous': before, 'saved': 1}, Path('/nonexistent'))
            return headline, [(s['heading'], s['date'], [item['title'] for item in s['items']]) for s in sections]
        with patch.object(gui, 'release_notes', return_value=notes):
            self.assertEqual(explain('3.100.0', '4.0.2'), ('A Central foi da versão 3.100.0 para a 4.0.',
                             [('Versão 4.0', '28/12/2026', ['C', 'B', 'A'])]))
            self.assertEqual(explain('4.0.0', '4.0.2'), ('A Central 4.0 foi atualizada.', [('Versão 4.0', '28/12/2026', ['C', 'B'])]))
            self.assertEqual(explain('4.0.1', '4.1.0'), ('A Central foi da versão 4.0 para a 4.1.',
                             [('Versão 4.1', '02/01/2027', ['D']), ('Versão 4.0', '28/12/2026', ['C'])]))

    def test_every_published_version_has_notes_people_can_read(self):
        notes = gui.release_notes()
        self.assertEqual(max(notes, key=gui.version_key), (UP / 'VERSION').read_text().strip())
        for date, changes in notes.values():
            for note in changes:
                self.assertTrue(note['title'] or note['whole'])
                self.assertNotIn('**', note['title'] + note['whole'])
        with patch.object(gui, '__file__', '/nonexistent/x.py'):
            self.assertEqual(gui.release_notes(), {})

    def test_every_update_says_which_ai_made_it_and_copies_a_repair_request(self):
        notes = gui.release_notes()
        for version, (_date, changes) in notes.items():
            if gui.version_key(version) >= (4, 2, 22):
                self.assertTrue(gui.authors(changes), f'{version}: falta a linha "Feita por: <IA e modelo>" no CHANGELOG.md')
        changelog = '## 9.0.2 — 2027-01-02\n\nFeita por: Grok 4.7\n\n- **Um**: a.\n\n## 9.0.1 — 2027-01-01\n\nFeita por: Claude Opus 5.6\n\n- **Dois**: b.\n'
        def saved(result, text, target='9.0.2', author=''):
            header = gui.operation_record('Atualizar a Central', 0 if result else 1, 'Fim.', before='9.0.0', target=target, author=author)
            return 'Encerrado em: x\n' + header + text
        with tempfile.TemporaryDirectory() as temporary, patch.object(gui, 'release_notes', return_value=gui.read_notes(changelog)):
            folder = Path(temporary); (folder / 'Central').mkdir()
            for age, (name, text) in enumerate((('a', saved(True, 'Central Callas OS 9.0.2 instalada para Bazzite.\n')),
                                                ('b', saved(False, 'erro estranho\n', '9.0.3', 'Gemini 3.8 Pro')))):
                path = folder / 'Central' / f'{name}.log'; path.write_text(text, encoding='utf-8')
                os.utime(path, (100000 - age * 100, 100000 - age * 100))
            with patch.object(gui, 'logs_folder', return_value=folder):
                window = gui.Window(); window.show(); window.show_activity()
                view = window.record
                shown = lambda: ' '.join(label.text() for label in view.sheet.findChildren(gui.QLabel) if label.isVisible())
                self.assertIn('Feita por Grok 4.7 e Claude Opus 5.6', shown())
                copied = view.complete_text().splitlines()
                self.assertEqual(copied[:2], ['[Atualização da Central Callas OS 9.0.2]', 'Feita por: Grok 4.7'])
                self.assertIn('• [9.0.1] Dois: B.', copied)
                window.history_list.setCurrentRow(1)
                self.assertIn('Gemini 3.8 Pro', shown())
                copied = view.complete_text()
                self.assertTrue(copied.startswith('[Atualização da Central Callas OS 9.0.3]\nFeita por: Gemini 3.8 Pro\n'))
                self.assertIn('erro estranho', copied)
        self.assertIsNone(gui.update_origin({'title': 'Instalar Oversteer', 'text': ''}))

    def test_updated_program_is_in_downloads_with_what_changed_and_a_button(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('extras_record', UP.parent / 'central/callas-extras.py')
        extras = importlib.util.module_from_spec(spec); spec.loader.exec_module(extras)
        news = [{'versao': '1.7.0', 'por': 'Grok 4.7', 'itens': [{'titulo': 'Aviso novo', 'texto': 'Aparece no canto.'}]}]
        with patch.object(extras, 'HERE', UP), patch.object(extras.subprocess, 'run') as run:
            extras.tell_update('Central IA', '1.6.0', '1.7.0', news)
        with tempfile.TemporaryDirectory() as temporary:
            folder, data = Path(temporary) / 'registros', Path(temporary) / 'dados'
            (folder / 'Aplicativos').mkdir(parents=True); (data / 'applications').mkdir(parents=True)
            (data / 'applications/callas-canto.desktop').touch()
            (folder / 'Aplicativos/a.log').write_bytes('Encerrado em: x\nHistórico: 2\n'.encode() + run.call_args.kwargs['input'])
            with patch.object(gui, 'logs_folder', return_value=folder), patch.dict(os.environ, {'XDG_DATA_HOME': str(data)}):
                window = gui.Window(); window.show(); window.show_activity(); window.filter_history('Downloads')
                self.assertEqual(window.history_list.count(), 1)
                window.history_list.setCurrentRow(0)
                view = window.record
                shown = ' '.join(label.text() for label in view.sheet.findChildren(gui.QLabel) if label.isVisible())
                for text in ('Aviso novo', 'Aparece no canto.', 'Feita por Grok 4.7'): self.assertIn(text, shown)
                self.assertTrue(view.complete_text().startswith('[Atualização da Central Callas OS · Central IA 1.7.0]\nFeita por: Grok 4.7\n'))
                self.assertEqual(view.open_button.text(), 'Abrir Central IA')
                with patch.object(gui.subprocess, 'Popen') as opened: view.open_button.click()
                self.assertEqual(opened.call_args.args[0][-1], str(data / 'applications/callas-canto.desktop'))

    def test_history_opens_from_any_tab_and_returns_to_it(self):
        with tempfile.TemporaryDirectory() as empty, patch.object(gui, 'logs_folder', return_value=Path(empty)):
            window = gui.Window(); window.show()
            window.navigate('apps')
            page = window.pages.currentWidget()
            window.history_button.click()
            self.assertEqual(window.record.stage.text(), 'Nada por aqui ainda')
            self.assertTrue(window.leave_subpage())
            self.assertIs(window.pages.currentWidget(), page)
            window.history_button.click()
            window.navigate('apps')
            self.assertIs(window.pages.currentWidget(), page)

    def test_window_buttons_have_the_same_size_and_tabs_are_never_cut(self):
        window = gui.Window(); window.resize(690, 620); window.show(); APP.processEvents()
        controls = window.titlebar.findChildren(gui.WindowControl)
        self.assertEqual([control.kind for control in controls], ['minimize', 'maximize', 'close'])
        self.assertEqual(len({(control.width(), control.height()) for control in controls}), 1)
        for width in (690, 829, 830, 1500):
            window.resize(width, 700); APP.processEvents()
            for button in (window.gear, window.history_button, window.update_button):
                self.assertGreaterEqual(button.width(), button.sizeHint().width(), (width, button.text()))

    def test_submenus_share_one_window_and_back_returns_home(self):
        window = gui.Window(); window.show()
        with patch.object(gui.QDialog, 'exec'), patch.object(gui.QTimer, 'singleShot'), patch.object(gui.MonitorDialog, 'detect'):
            for open_page in (lambda: window.open_page(gui.SettingsPage), window.uninstall_apps):
                open_page(); APP.processEvents()
                page = window.pages.currentWidget()
                self.assertIsNot(page, window.home_page)
                self.assertFalse(page.isWindow())
                self.assertIs(page.window(), window)
                self.assertEqual([w for w in APP.topLevelWidgets() if w.isVisible()], [window])
                page.reject(); self.assertIs(window.pages.currentWidget(), window.home_page)

    def test_monitors_and_windows_open_below_and_only_a_change_holds_the_rest(self):
        with patch.object(gui.MonitorDialog, 'detect'), patch.object(gui.WindowsPage, 'refresh'):
            window = gui.Window(); window.show(); window.monitors(); APP.processEvents()
            area = window.areas[gui.DESK_AREA]
            self.assertIs(window.home_page.currentWidget(), area)
            page = window.panels['MonitorDialog']
            self.assertTrue(page.isVisible() and area.results.isVisible())
            with patch.object(gui.QProcess, 'start'):
                page.execute(['--list-json'], lambda *_: None)
                self.assertEqual(window.panel_busy(), ''); page.worker = None
                page.execute(['--set-primary', 'DP-1'], lambda *_: None)
            self.assertTrue(window.panel_busy())
            # Another tool can be seen meanwhile, and what is being applied is not thrown away.
            window.show_panel(gui.WindowsPage); window.monitors()
            self.assertIs(window.panels['MonitorDialog'], page)
            page.worker = None; self.assertEqual(window.panel_busy(), '')
            page.accept_button.show(); page.accept_button.setEnabled(True); page.accept_button.setFocus()
            QTest.keyClick(page.accept_button, gui.Qt.Key_Escape)
            self.assertIs(window.home_page.currentWidget(), window.cover)
            window.open_area(gui.DESK_AREA); self.assertTrue(area.results.isHidden())  # No empty frame.
            for old in ('MonitorDialog', 'WindowsPage'):  # As the Central wrote it up to 4.2.4.
                window.show_cover(); window.return_to(json.dumps({'page': old, 'category': 'home'}))
                self.assertEqual(window.open_panel, old)

    def test_programs_tab_opens_catalog_directly_and_cards_reflow(self):
        window = gui.Window(); window.show()
        window.navigate('apps')
        page = window.active_page
        self.assertIsInstance(page, gui.NativeAppsDialog)
        self.assertTrue(page.catalog_panel.isVisible())
        page.apps = [dict(id=f'native:app{i}', title=f'App {i}', name=f'app{i}', icon='',
                          description='Programa', source='repo', installed=i == 0,
                          version='1', size='1 MiB', download='1 MiB') for i in range(4)]
        page.render_cards()
        window.setMinimumSize(1, 1)
        for width, index, position in ((1914, 2, (0, 2)), (900, 2, (1, 0)), (690, 2, (2, 0)), (480, 2, (2, 0))):
            window.resize(width, 770)
            APP.processEvents()
            self.assertEqual(page.grid.getItemPosition(page.grid.indexOf(page.card_widgets[index][1]))[:2], position)
            self.assertLessEqual(max(card.geometry().right() for _, card in page.card_widgets),
                                 page.scroll.viewport().width())
        buttons = [button.text() or button.toolTip() for button in page.card_widgets[0][1].findChildren(gui.QPushButton)]
        self.assertEqual(buttons, ['Atualizar', 'Abrir', 'Desinstalar'])
        # Atualizar is only on screen for what has a newer version.
        update = page.card_widgets[0][1].update_action
        self.assertTrue(update.isHidden())
        page.found_updates(dict(flatpak=[], parts=0, native=[dict(id=page.apps[0]['name'])], aur=[], others=0, central=[], failed=[]))
        self.assertFalse(update.isHidden())
        page.found_updates(dict(flatpak=[], parts=0, native=[], aur=[], others=0, central=[], failed=[]))
        self.assertTrue(update.isHidden())
        with patch.object(gui.QTimer, 'singleShot'):
            page.uninstall_button.click()
            self.assertIsInstance(window.active_page, gui.UninstallDialog)
            window.active_page.back.click()
        self.assertIsInstance(window.active_page, gui.NativeAppsDialog)
        self.assertEqual(window.category, 'apps')

    def test_installed_programs_come_first_and_newer_versions_are_asked_in_the_background(self):
        window = gui.Window(); window.show()
        window.navigate('apps')
        page = window.active_page
        row = dict(icon='', description='', version='1')
        page.apps = [dict(row, id='repo:a', name='a', title='A', source='repo', installed=False),
                     dict(row, id='flatpak:org.b', name='org.b', title='B', source='flatpak', installed=True),
                     dict(row, id='extra:c', name='c', title='C', source='extra', installed=True, managed=True, removable=True, desktop='x')]
        page.catalog_stale = False; page.render_cards(); page.set_catalog_controls()
        place = lambda index: page.grid.indexOf(page.card_widgets[index][1])
        self.assertLess(max(place(1), place(2)), place(0))
        with tempfile.TemporaryDirectory() as folder:
            helper = Path(folder) / 'extras.py'
            helper.write_text('import json, sys\nassert sys.argv[1:] == ["--atualizacoes"]\nprint(json.dumps(dict('
                              'flatpak=[dict(id="org.b", title="B", scope="user")], parts=0, native=[], aur=[], others=0, central=["extra:c"], failed=[])))')
            with patch.object(gui, 'EXTRAS_HELPER', helper), \
                    patch.object(gui, 'helper_command', side_effect=lambda path, *args: [sys.executable, str(path), *args]) as command:
                page.check_updates()
                self.assertTrue(page.cards.isEnabled())  # The list is not blocked by the question.
                for _ in range(200):
                    if page.checking is None: break
                    QTest.qWait(25)
                self.assertEqual([page.newer(app) for app in page.apps], [False, True, True])
                page.check_updates()
                command.assert_called_once()  # Opening the page again soon does not ask twice.

    def test_catalog_survives_leaving_and_reentering_programs(self):
        window = gui.Window()
        window.show()
        window.preload_programs()
        self.assertIs(window.pages.currentWidget(), window.home_page)
        gui.NativeAppsDialog.refresh.assert_called_once()
        window.navigate('apps')
        page = window.active_page
        page.search.setText('Spotify')
        window.navigate('home')
        QTest.mouseClick(window.cover, gui.Qt.BackButton)
        self.assertIs(window.active_page, page)
        self.assertEqual(page.search.text(), 'Spotify')
        gui.NativeAppsDialog.refresh.assert_called_once()

    def test_search_filters_and_the_tab_brings_the_whole_list_back(self):
        window = gui.Window(); window.show()
        window.navigate('apps')
        page = window.active_page
        row = dict(icon='', description='', source='repo', version='1')
        page.apps = [dict(row, id='1', name='a', title='Relógio Moderno', installed=True),
                     dict(row, id='2', name='b', title='Relógio Japonês', installed=False),
                     dict(row, id='3', name='c', title='Steam', installed=True)]
        page.render_cards()
        def visible(): return [app['id'] for app, card in page.card_widgets if not card.isHidden()]
        QTest.keyClicks(page.search, 'relogio')
        self.assertEqual(visible(), ['1', '2'])
        self.assertEqual([button.text() for button in page.filters.values()], ['Todos 2', 'Instalados 1', 'Não instalados 1'])
        page.filters['available'].click()
        self.assertEqual(visible(), ['2'])
        window.navigate('apps')
        self.assertEqual((visible(), page.search.text()), (['1', '2', '3'], ''))
        self.assertTrue(page.filters['all'].isChecked())
        for leave in (lambda: QTest.mouseClick(page.cards, gui.Qt.BackButton), lambda: QTest.keyClick(page.search, gui.Qt.Key_Escape)):
            page.search.setText('steam'); leave()
            self.assertEqual((visible(), window.category), (['1', '2', '3'], 'apps'))
        page.search.setText('xyz')
        self.assertTrue(page.empty.isVisible())
        with patch.object(page, 'refresh') as refresh:
            QTest.keyClick(page.search, gui.Qt.Key_Return)
            refresh.assert_not_called()
        page.reset_view()
        page.update_button.setFocus()
        QTest.keyClicks(page.update_button, 'st')
        self.assertEqual((page.search.text(), visible()), ('st', ['3']))
        window.navigate('home')
        window.navigate('apps')
        self.assertEqual(page.search.text(), '')

    def test_mouse_side_buttons_follow_tab_history_from_child_widgets(self):
        window = gui.Window()
        window.show()
        window.navigate('apps')
        catalog = window.active_page
        window.navigate('appearance')
        QTest.mouseClick(window.active_page, gui.Qt.BackButton)
        self.assertIs(window.active_page, catalog)
        QTest.mouseClick(catalog.search, gui.Qt.BackButton)
        self.assertEqual(window.category, 'home')
        QTest.mouseClick(window.cover, gui.Qt.ForwardButton)
        self.assertIs(window.active_page, catalog)
        QTest.mouseClick(catalog.search, gui.Qt.ForwardButton)
        self.assertIsInstance(window.active_page, gui.AppearancePage)

    def test_mouse_back_leaves_the_settings_of_a_program_first(self):
        window = gui.Window(); window.show()
        window.navigate('appearance')
        window.navigate('apps')
        programs = window.active_page
        clock = dict(name='relogio', source='plasmoid', installed=True)
        with patch.object(programs, 'run_helper'):
            programs.show_config(clock)
            page = programs.stack.currentWidget()
            self.assertIsNot(page, programs.content)
            QTest.mouseClick(page, gui.Qt.BackButton)
            self.assertIs(programs.stack.currentWidget(), programs.content)
            self.assertIs(window.active_page, programs)
            programs.show_config(clock)
            window.navigate('apps')
            self.assertIs(programs.stack.currentWidget(), programs.content)
        with patch.object(gui.QTimer, 'singleShot'):
            window.uninstall_apps()
            QTest.mouseClick(window.active_page, gui.Qt.BackButton)
        self.assertIs(window.active_page, programs)

    def test_program_that_needs_a_restart_says_so_before_and_after(self):
        window = gui.Window(); window.show()
        window.navigate('apps')
        page = window.active_page
        app = dict(id='native:brave-origin', name='brave-origin', title='Brave Origin', icon='brave-origin', description='',
                   source='native', version='', desktop='', installed=False, restart=True, missing=[],
                   notice='Ele só aparece depois de reiniciar o PC.')
        page.apps = [app]
        labels = lambda: [button.text() for button in window.notice.buttons]
        with patch.object(page, 'run_helper') as run, patch.object(gui, 'write_log', return_value=True), \
                patch.object(page, 'refresh') as refresh, patch.object(gui.subprocess, 'run') as system:
            system.return_value.returncode = 0
            page.install_ids([app['id']])
            self.assertIn('depois de reiniciar o PC', window.notice.text.text())
            self.assertEqual(labels(), ['Sim', 'Não'])
            window.notice.buttons[1].click(); run.assert_not_called()
            page.install_ids([app['id']]); window.notice.buttons[0].click()
            run.call_args.args[2](0, gui.RESTART_MARK + '\n', '')
            self.assertIn('Reinicie o PC', refresh.call_args.kwargs['message'])
            self.assertEqual(labels(), ['Sim', 'Não'])
            window.notice.buttons[1].click(); system.assert_not_called()
            waiting = dict(app, pending='install', removal=dict(kind='native', id='brave-origin', blocked=False, reason=''))
            page.apps = [waiting]; page.render_cards()
            self.assertEqual(page.checks, {})
            page.launch_or_install(waiting); window.notice.buttons[0].click()
            self.assertEqual(system.call_args.args[0], ['/usr/bin/systemctl', 'reboot'])
            page.uninstall_program(waiting); window.notice.buttons[0].click()
            self.assertEqual(run.call_args.args[0], ['--remove', 'native', 'brave-origin'])

    def test_missing_dependency_asks_yes_or_no_and_then_continues(self):
        window = gui.Window(); window.show()
        window.navigate('apps')
        page = window.active_page
        app = dict(id='aur:spotify', name='spotify', title='Spotify', source='aur', installed=False,
                   missing=[dict(id='paru', name='paru', text='O sistema não tem o paru nem o yay.')])
        page.apps = [app]
        with patch.object(page, 'run_helper') as run:
            page.install_ids([app['id']])
            self.assertTrue(window.notice.isVisible())
            self.assertIn('Deseja baixar paru agora?', window.notice.text.text())
            self.assertEqual([button.text() for button in window.notice.buttons], ['Sim', 'Não'])
            window.notice.buttons[1].click()
            run.assert_not_called()
            page.install_ids([app['id']])
            window.notice.buttons[0].click()
            self.assertEqual(run.call_args.args[0], ['--dependencies', 'paru'])
            run.call_args.args[2](0, '', '')
            self.assertEqual(run.call_args.args[0][0], '--restore')
            self.assertEqual(run.call_args.args[0][-1], 'aur:spotify')
            run.reset_mock()
            page.change_program(app, 'Atualizar', confirmed=False)
            window.notice.buttons[0].click()
            with patch.object(page, 'refresh') as refresh:
                run.call_args.args[2](1, '', 'Não consegui instalar paru.')
            refresh.assert_called_once_with(message='Não consegui instalar paru.')
            run.assert_called_once()

    def test_confirmation_is_inline_cancel_is_safe_and_accept_runs_once(self):
        window = gui.Window(); window.show(); calls = []
        with patch.object(gui.QMessageBox, 'exec') as modal:
            window.confirm_action('Confirme', 'Instalar?', lambda: calls.append('yes'), 'Instalar')
            self.assertFalse(window.notice.isHidden())
            window.notice.buttons[-1].click(); self.assertEqual(calls, [])
            self.assertIs(window.pages.currentWidget(), window.home_page)
            window.confirm_action('Confirme', 'Instalar?', lambda: calls.append('yes'), 'Instalar')
            yes = window.notice.buttons[0]; yes.click(); yes.click()
            self.assertEqual(calls, ['yes']); modal.assert_not_called()

    def test_busy_subpage_prevents_navigation_and_main_window_closing(self):
        window = gui.Window(); window.show()
        with patch.object(gui.QTimer, 'singleShot'):
            window.uninstall_apps(); page = window.pages.currentWidget(); page.set_busy(True)
            window.native_apps(); self.assertIs(window.pages.currentWidget(), page)
            self.assertFalse(window.close())
            self.assertTrue(window.isVisible())
            page.set_busy(False); page.reject()
            self.assertIs(window.pages.currentWidget(), window.home_page)

    def test_embedded_uninstall_confirmation_never_removes_on_cancel(self):
        window = gui.Window(); window.show()
        with patch.object(gui.QTimer, 'singleShot'):
            window.uninstall_apps()
        page = window.active_page
        page.apps = [dict(kind='native',id='spotify',name='Spotify',icon='spotify',version='1',
                          source='Nativo / AUR',blocked=False,reason='Aplicativo')]
        page.render_cards()
        with patch.object(page, 'run_helper') as run:
            page.card_widgets[0][1].remove.click(); self.assertFalse(window.notice.isHidden())
            window.notice.buttons[-1].click(); run.assert_not_called()
            self.assertIs(window.pages.currentWidget(), page)
            page.card_widgets[0][1].remove.click(); window.notice.buttons[0].click()
            self.assertEqual(run.call_args.args[:2], (['--remove', 'native', 'spotify'], True))
            self.assertEqual(run.call_count, 1)

    def test_native_update_goes_with_the_system(self):
        window = gui.Window()
        with patch.object(window, 'start') as start:
            window.native_apps(); page = window.active_page
            page.apps = [dict(id='native:steam', name='steam', title='Steam', icon='', description='', source='native',
                              version='1', installed=True, updatable=False)]
            page.render_cards(); page.update_program(page.apps[0])
            self.assertIn('junto com o sistema', window.notice.title.text())
            window.notice.buttons[0].click()
            self.assertEqual(window.category, 'home')
            start.assert_not_called()

    def test_enter_on_the_uninstall_question_cancels(self):
        window = gui.Window(); window.show(); calls = []
        window.show_notice('Desinstalar?', '', (('Desinstalar', lambda: calls.append(1)), ('Cancelar', lambda: None)))
        QTest.keyClick(window.notice, gui.Qt.Key_Return)
        self.assertFalse(window.notice.isVisible()); self.assertEqual(calls, [])

    def test_uninstall_card_has_icon_and_keeps_package_identity(self):
        with patch.object(gui.QTimer, 'singleShot'):
            page = gui.UninstallDialog()
        page.apps = [dict(kind='native',id='spotify',name='Spotify',icon='spotify',version='1',
                          source='Nativo / AUR',blocked=False,reason='Aplicativo')]
        page.render_cards()
        card = page.card_widgets[0][1]
        self.assertGreaterEqual(max(label.pixmap().width() for label in card.findChildren(gui.QLabel)), 28)
        with patch.object(page, 'uninstall') as uninstall:
            card.remove.click()
        self.assertEqual(uninstall.call_args.args[0]['id'], 'spotify')

if __name__ == '__main__': unittest.main()
