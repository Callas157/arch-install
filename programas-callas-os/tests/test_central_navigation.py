"""Single-window navigation and icon display without changing host packages."""
import gc
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
UP = Path(__file__).resolve().parents[1] / 'atualizador'
spec = importlib.util.spec_from_file_location('central_navigation', UP / 'callas-update-gui.py')
gui = importlib.util.module_from_spec(spec); spec.loader.exec_module(gui)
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
        self.assertEqual(list(tabs), ['home', 'appearance', 'apps', 'updates'])
        self.assertLess(tabs['home'].geometry().x(), tabs['updates'].geometry().x())
        self.assertLessEqual(tabs['updates'].geometry().right(), tabs['updates'].parentWidget().width())
        self.assertTrue(window.hardware_panel.isVisible())
        self.assertTrue(window.maintenance_panel.isVisible())
        self.assertLess(window.hardware_panel.geometry().right(), window.maintenance_panel.geometry().left())
        tabs['updates'].click()
        self.assertFalse(window.hardware_panel.isVisible())
        self.assertFalse(window.maintenance_panel.isVisible())
        self.assertTrue(window.updates_panel.isVisible())
        self.assertEqual({button.text() for button in window.updates_panel.findChildren(gui.QPushButton)},
                         {'Atualizar sistema', 'Atualizar Callas OS'})
        tabs['home'].click()
        self.assertTrue(window.hardware_panel.isVisible())
        self.assertTrue(window.maintenance_panel.isVisible())

    def test_other_distributions_have_three_tabs_and_keep_the_system_update(self):
        with patch.object(gui, 'PORTABLE', True), patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}):
            window = gui.Window(); window.show()
            self.assertEqual(list(window.navigation), ['home', 'appearance', 'apps'])
            self.assertFalse(window.updates_panel.isVisible())
            button = next(b for b in window.maintenance_panel.findChildren(gui.QPushButton) if b.text() == 'Atualizar sistema')
            with patch.object(window, 'start') as start:
                button.click(); start.assert_called_once_with('sistema')
            # Starting an operation from Programas shows its progress on the first tab.
            window.navigation['apps'].click()
            with patch.object(gui, 'action_command', return_value=['/nao/existe']):
                window.start('central')
            self.assertEqual(window.category, 'home')
            self.assertIs(window.pages.currentWidget(), window.home_page)

    def test_update_options_stay_compact_when_window_grows(self):
        window = gui.Window()
        window.show()
        window.navigate('updates')
        for width, height in ((690, 620), (1590, 830)):
            window.resize(width, height)
            APP.processEvents()
            panel = window.updates_panel
            self.assertLess(panel.height(), 210)
            self.assertEqual(len(panel.findChildren(gui.QPushButton)), 2)
        with patch.object(window, 'start') as start:
            for button, action in zip(panel.findChildren(gui.QPushButton), ('sistema', 'callas')):
                button.click()
                start.assert_called_with(action)

    def test_idle_activity_stays_compact_and_copy_follows_details(self):
        window = gui.Window()
        window.show()
        window.navigate('updates')
        APP.processEvents()
        self.assertLess(window.stage.parentWidget().height(), 90)
        self.assertTrue(window.details_button.isHidden())
        window.set_details_visible(True)
        self.assertTrue(window.details_button.isVisible())
        self.assertTrue(window.copy_button.isVisible())
        window.set_details_visible(False)
        self.assertTrue(window.copy_button.isHidden())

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
        window.navigation['updates'].click()
        QTest.mouseClick(window.navigation['updates'], gui.Qt.BackButton)
        self.assertIs(window.active_page, catalog)
        QTest.mouseClick(catalog.search, gui.Qt.BackButton)
        self.assertEqual(window.category, 'home')
        QTest.mouseClick(window.navigation['home'], gui.Qt.ForwardButton)
        self.assertIs(window.active_page, catalog)
        QTest.mouseClick(catalog.search, gui.Qt.ForwardButton)
        self.assertEqual(window.category, 'updates')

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
            window.maintenance(); window.active_page.choose('clean')
            self.assertIs(window.pages.currentWidget(), window.home_page)
            start.assert_called_once_with('clean')
            start.reset_mock(); window.native_apps(); page = window.active_page
            page.apps = [dict(id='native:steam', name='steam', title='Steam', icon='', description='', source='native',
                              version='1', installed=True, updatable=False)]
            page.render_cards(); page.update_program(page.apps[0])
            self.assertIn('junto com o sistema', window.notice.title.text())
            window.notice.buttons[0].click()
            self.assertEqual(window.category, 'updates')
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
