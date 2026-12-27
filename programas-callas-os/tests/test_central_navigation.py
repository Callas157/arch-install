"""Single-window navigation and icon display without changing host packages."""
import gc
import importlib.util
import os
from pathlib import Path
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

    def test_workstation_has_top_tabs_and_both_panels_at_minimum_width(self):
        window = gui.Window()
        window.resize(window.minimumSize())
        window.show()
        APP.processEvents()
        tabs = window.navigation
        self.assertEqual(list(tabs), ['home', 'appearance', 'apps'])
        self.assertLessEqual(tabs['apps'].geometry().right(), tabs['apps'].parentWidget().width())
        self.assertTrue(window.hardware_panel.isVisible())
        self.assertTrue(window.tools_panel.isVisible())
        self.assertLess(window.hardware_panel.geometry().bottom(), window.tools_panel.geometry().top())
        self.assertEqual(window.home_scroll.horizontalScrollBar().maximum(), 0)
        self.assertTrue(window.update_button.isVisible())

    def test_other_distributions_have_three_tabs_and_keep_the_system_update(self):
        with patch.object(gui, 'PORTABLE', True), patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}):
            window = gui.Window(); window.show()
            self.assertEqual(list(window.navigation), ['home', 'appearance', 'apps'])
            button = next(b for b in window.tools_panel.findChildren(gui.QPushButton) if b.text() == 'Atualizar sistema')
            with patch.object(window, 'start') as start:
                button.click(); start.assert_called_once_with('sistema')
            # Starting an operation from Programas shows its progress on the first tab.
            window.navigation['apps'].click()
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
                self.assertEqual(titles, [tile.text() for tile in window.tools_panel.findChildren(gui.ToolTile)])
                self.assertTrue(all(tool[2] and callable(tool[3]) for _heading, tools in groups for tool in tools))
                self.assertEqual([len(tools) for _heading, tools in groups], [3, 3, 3] if portable else [4, 4, 4])

    def test_every_distribution_shows_the_same_screen(self):
        """A change of interface has to reach both modes. Only the last row belongs to Callas OS."""
        def screen(portable):
            with patch.object(gui, 'PORTABLE', portable), \
                    patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                    patch.object(gui, 'graphics_vendors', return_value=['NVIDIA']):
                window = gui.Window(); window.show(); APP.processEvents()
                bar = [(b.text(), b.isVisible(), b.geometry()) for b in window.navigation_row.parentWidget().findChildren(gui.QPushButton)]
                groups = [(heading, [tool[:2] for tool in tools][:3]) for heading, tools in window.workstation_tools()]
                places = [tile.mapTo(window, tile.rect().topLeft()) for tile in window.tools_panel.findChildren(gui.ToolTile)]
                look = gui.AppearancePage(window)
                choices = [box.text() for box in look.findChildren(gui.QCheckBox) if not box.isHidden()]
                extra = [tool[0] for _heading, tools in window.workstation_tools() for tool in tools[3:]]
                return (window.size(), bar, groups, choices), places, extra
        native, native_places, native_extra = screen(False)
        other, other_places, other_extra = screen(True)
        self.assertEqual(native, other)
        self.assertEqual([place for index, place in enumerate(native_places) if index % 4 < 3], other_places)
        self.assertEqual((native_extra, other_extra), (['Kernel Linux', 'Diagnóstico de jogo', 'Driver NVIDIA'], []))

    def test_what_left_the_first_screen_of_callas_os_is_still_reachable(self):
        window = gui.Window()
        for title, action in (('Espaço, backups e VMs', 'report'), ('Pacotes órfãos', 'orphans'),
                              ('Reparar Callas OS', 'callas'), ('Reaplicar modo manual', 'repair')):
            window.maintenance()
            with patch.object(window, 'start') as start:
                next(t for t in window.active_page.findChildren(gui.ToolTile) if t.text() == title).click()
            start.assert_called_once_with(action)
        with patch.object(gui.QTimer, 'singleShot'), patch.object(window, 'start') as start:
            window.open_page(gui.DisksPage)
            for button in window.active_page.findChildren(gui.QPushButton):
                if button.text() in ('Montar os discos a cada início', 'HD500G: apagar e recriar'): button.click()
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
                page = window.open_page(gui.GamesPage); APP.processEvents()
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
        with patch.object(window, 'open_page') as opened:
            next(t for t in window.tools_panel.findChildren(gui.ToolTile) if t.text() == 'Driver de vídeo').click()
            self.assertEqual([b.text() for b in window.notice.buttons], ['AMD', 'NVIDIA', 'Cancelar'])
            window.notice.buttons[1].click()
        opened.assert_called_once_with(gui.NvidiaDialog)

    def test_columns_of_the_workstation_leave_no_hole(self):
        for vendors in ((), ('NVIDIA',)):
            with patch.object(gui, 'graphics_vendors', return_value=vendors):
                window = gui.Window()
                self.assertEqual([len(tools) for _heading, tools in window.workstation_tools()], [4, 4, 4])
                window.close(); window.deleteLater()

    def test_banner_keeps_its_height_and_hides_facts_that_do_not_fit(self):
        window = gui.Window(); window.show()
        for name in window.fact_order:
            window.set_fact(name, '620.85.02')
        heights, shown = set(), []
        for width in (690, 900, 1500):
            window.resize(width, 770); APP.processEvents()
            heights.add(window.banner.height())
            shown.append(sum(box.isVisible() for box, _label in window.fact_widgets.values()))
        self.assertEqual(len(heights), 1)
        self.assertLess(shown[0], shown[-1])
        self.assertEqual(shown[-1], len(window.fact_order))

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
            self.assertIs(window.pages.currentWidget(), window.activity_page)
            window.navigation['home'].click()
            self.assertIs(window.pages.currentWidget(), window.home_page)
            self.finish(window, 0, 'O que foi limpo:\n• Pacotes\nLimpeza segura concluída. Espaço liberado: cerca de 1,1 GiB.')
            self.assertEqual((tile.state, tile.message), ('done', 'Espaço liberado: cerca de 1,1 GiB'))
            self.assertIs(window.pages.currentWidget(), window.home_page)
            text, category = log.call_args.args
            self.assertEqual(category, 'Manutenção')
            self.assertIn('Operação: Limpeza segura\nResultado: concluída\nResumo: Espaço liberado', text)
            window.notice.hide()
            window.action = 'flatpaks'
            self.finish(window, 1, 'error: sem internet')
            self.assertEqual(window.tiles['flatpaks'].state, 'failed')
            # A failure opens its reason by itself.
            self.assertIs(window.pages.currentWidget(), window.activity_page)
            self.assertIn('sem internet', window.live.reading.text())
            window.close_activity()

    def test_a_running_operation_leaves_the_rest_free_and_can_be_cancelled(self):
        with patch.object(gui, 'PORTABLE', True), patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                patch.object(gui, 'write_log', return_value=True) as log, patch.object(gui, 'package_state', return_value={}):
            window = gui.Window(); window.show()
            script = ('import time\ntry:\n print("==> Baixando", flush=True); time.sleep(30)\n'
                      'except KeyboardInterrupt:\n print("parou", flush=True); raise SystemExit(130)')
            with patch.object(gui, 'action_command', return_value=[gui.sys.executable, '-c', script]):
                window.tiles['flatpaks'].click()
            process = window.process
            self.addCleanup(lambda: process.poll() is None and process.kill())
            self.assertFalse(window.tiles['clean'].isEnabled())
            self.assertTrue(all(tile.isEnabled() for tile in window.findChildren(gui.ToolTile) if tile.opens_page))
            tile = window.tiles['flatpaks']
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
                actions = ('sistema', 'flatpaks', 'clean', 'report', 'callas', 'kernel:x', 'hd500', 'repair', 'central')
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
            self.assertTrue(window.navigation['home'].isChecked())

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

    def test_every_published_version_has_notes_people_can_read(self):
        notes = gui.release_notes()
        self.assertEqual(max(notes, key=gui.version_key), (UP / 'VERSION').read_text().strip())
        for date, changes in notes.values():
            for note in changes:
                self.assertTrue(note['title'] or note['whole'])
                self.assertNotIn('**', note['title'] + note['whole'])
        with patch.object(gui, '__file__', '/nonexistent/x.py'):
            self.assertEqual(gui.release_notes(), {})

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
            window.navigation['apps'].click()
            self.assertIs(window.pages.currentWidget(), page)

    def test_window_buttons_have_the_same_size_and_tabs_are_never_cut(self):
        window = gui.Window(); window.resize(690, 620); window.show(); APP.processEvents()
        controls = window.titlebar.findChildren(gui.WindowControl)
        self.assertEqual([control.kind for control in controls], ['minimize', 'maximize', 'close'])
        self.assertEqual(len({(control.width(), control.height()) for control in controls}), 1)
        for width in (690, 829, 830, 1500):
            window.resize(width, 700); APP.processEvents()
            for button in (*window.navigation.values(), window.history_button):
                self.assertGreaterEqual(button.width(), button.sizeHint().width(), (width, button.text()))

    def test_submenus_share_one_window_and_back_returns_home(self):
        window = gui.Window(); window.show()
        with patch.object(gui.QDialog, 'exec'), patch.object(gui.QTimer, 'singleShot'), patch.object(gui.MonitorDialog, 'detect'):
            for open_page in (window.maintenance, window.uninstall_apps, window.monitors):
                open_page(); APP.processEvents()
                page = window.pages.currentWidget()
                self.assertIsNot(page, window.home_page)
                self.assertFalse(page.isWindow())
                self.assertIs(page.window(), window)
                self.assertEqual([w for w in APP.topLevelWidgets() if w.isVisible()], [window])
                page.reject(); self.assertIs(window.pages.currentWidget(), window.home_page)

    def test_programs_tab_opens_catalog_directly_and_cards_reflow(self):
        window = gui.Window(); window.show()
        window.navigation['apps'].click()
        page = window.active_page
        self.assertIsInstance(page, gui.NativeAppsDialog)
        self.assertTrue(page.catalog_panel.isVisible())
        page.apps = [dict(id=f'native:app{i}', title=f'App {i}', name=f'app{i}', icon='',
                          description='Programa', source='repo', installed=i == 0,
                          version='1', size='1 MiB', download='1 MiB') for i in range(4)]
        page.render_cards()
        window.setMinimumSize(1, 1)
        for width, column in ((900, 2), (690, 2), (480, 0)):
            window.resize(width, 770)
            APP.processEvents()
            self.assertEqual(page.grid.getItemPosition(page.grid.indexOf(page.card_widgets[2][1]))[1],
                             column)
            self.assertLessEqual(max(card.geometry().right() for _, card in page.card_widgets),
                                 page.scroll.viewport().width())
        buttons = [button.text() or button.toolTip() for button in page.card_widgets[0][1].findChildren(gui.QPushButton)]
        self.assertEqual(buttons, ['Abrir', 'Atualizar', 'Desinstalar'])
        with patch.object(gui.QTimer, 'singleShot'):
            page.uninstall_button.click()
            self.assertIsInstance(window.active_page, gui.UninstallDialog)
            window.active_page.back.click()
        self.assertIsInstance(window.active_page, gui.NativeAppsDialog)
        self.assertEqual(window.category, 'apps')

    def test_catalog_survives_leaving_and_reentering_programs(self):
        window = gui.Window()
        window.show()
        window.preload_programs()
        self.assertIs(window.pages.currentWidget(), window.home_page)
        gui.NativeAppsDialog.refresh.assert_called_once()
        window.navigation['apps'].click()
        page = window.active_page
        page.search.setText('Spotify')
        window.navigation['home'].click()
        QTest.mouseClick(window.navigation['home'], gui.Qt.BackButton)
        self.assertIs(window.active_page, page)
        self.assertEqual(page.search.text(), 'Spotify')
        gui.NativeAppsDialog.refresh.assert_called_once()

    def test_search_filters_and_the_tab_brings_the_whole_list_back(self):
        window = gui.Window(); window.show()
        window.navigation['apps'].click()
        page = window.active_page
        row = dict(icon='', description='', source='repo', version='1')
        page.apps = [dict(row, id='1', name='a', title='Relógio Moderno', installed=True),
                     dict(row, id='2', name='b', title='Relógio Japonês', installed=False),
                     dict(row, id='3', name='c', title='Steam', installed=True)]
        page.render_cards()
        def visible(): return [app['id'] for app, card in page.card_widgets if not card.isHidden()]
        QTest.keyClicks(page.search, 'relogio')
        self.assertEqual(visible(), ['1', '2'])
        self.assertEqual([button.text() for button in page.filters.values()], ['Todos 2', 'Instalados 1', 'Disponíveis 1'])
        page.filters['available'].click()
        self.assertEqual(visible(), ['2'])
        window.navigation['apps'].click()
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
        QTest.mouseClick(window.navigation['home'], gui.Qt.LeftButton)
        window.navigation['apps'].click()
        self.assertEqual(page.search.text(), '')

    def test_mouse_side_buttons_follow_tab_history_from_child_widgets(self):
        window = gui.Window()
        window.show()
        window.navigation['apps'].click()
        catalog = window.active_page
        window.navigation['appearance'].click()
        QTest.mouseClick(window.navigation['appearance'], gui.Qt.BackButton)
        self.assertIs(window.active_page, catalog)
        QTest.mouseClick(catalog.search, gui.Qt.BackButton)
        self.assertEqual(window.category, 'home')
        QTest.mouseClick(window.navigation['home'], gui.Qt.ForwardButton)
        self.assertIs(window.active_page, catalog)
        QTest.mouseClick(catalog.search, gui.Qt.ForwardButton)
        self.assertIsInstance(window.active_page, gui.AppearancePage)

    def test_mouse_back_leaves_the_settings_of_a_program_first(self):
        window = gui.Window(); window.show()
        window.navigation['appearance'].click()
        window.navigation['apps'].click()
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
            window.navigation['apps'].click()
            self.assertIs(programs.stack.currentWidget(), programs.content)
        with patch.object(gui.QTimer, 'singleShot'):
            window.uninstall_apps()
            QTest.mouseClick(window.active_page, gui.Qt.BackButton)
        self.assertIs(window.active_page, programs)

    def test_program_that_needs_a_restart_says_so_before_and_after(self):
        window = gui.Window(); window.show()
        window.navigation['apps'].click()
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
        window.navigation['apps'].click()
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
            self.assertIs(window.pages.currentWidget(), window.confirm_page)
            window.confirm_cancel.click(); self.assertEqual(calls, [])
            self.assertIs(window.pages.currentWidget(), window.home_page)
            window.confirm_action('Confirme', 'Instalar?', lambda: calls.append('yes'), 'Instalar')
            window.confirm_yes.click(); window.confirm_yes.click()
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
        page.filter_apps(); page.table.selectRow(0)
        with patch.object(page, 'run_helper') as run:
            page.uninstall(); self.assertIs(window.pages.currentWidget(), window.confirm_page)
            window.confirm_cancel.click(); run.assert_not_called()
            self.assertIs(window.pages.currentWidget(), page)
            page.uninstall(); window.confirm_yes.click()
            self.assertEqual(run.call_args.args[:2], (['--remove', 'native', 'spotify'], True))
            self.assertEqual(run.call_count, 1)

    def test_maintenance_and_native_update_return_to_main_progress(self):
        window = gui.Window()
        with patch.object(window, 'start') as start:
            window.maintenance(); window.active_page.choose('report')
            self.assertIs(window.pages.currentWidget(), window.home_page)
            start.assert_called_once_with('report')
            start.reset_mock(); window.native_apps(); page = window.active_page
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

    def test_uninstall_name_cell_has_icon_and_keeps_package_identity(self):
        with patch.object(gui.QTimer, 'singleShot'):
            page = gui.UninstallDialog()
        page.apps = [dict(kind='native',id='spotify',name='Spotify',icon='spotify',version='1',
                          source='Nativo / AUR',blocked=False,reason='Aplicativo')]
        page.filter_apps(); page.table.selectRow(0)
        self.assertFalse(page.table.item(0,0).icon().isNull())
        self.assertEqual(page.selected()['id'], 'spotify')
        self.assertGreaterEqual(page.table.iconSize().width(), 28)

if __name__ == '__main__': unittest.main()
