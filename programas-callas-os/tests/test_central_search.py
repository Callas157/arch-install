"""Search in the whole Central: finds tools, programs, themes and options and only leads to them."""
import gc
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
STATE = tempfile.TemporaryDirectory()
os.environ['XDG_STATE_HOME'] = STATE.name
UP = Path(__file__).resolve().parents[1] / 'atualizador'
spec = importlib.util.spec_from_file_location('central_search', UP / 'callas-update-gui.py')
gui = importlib.util.module_from_spec(spec); spec.loader.exec_module(gui)
gui.logs_folder = lambda: Path(STATE.name) / 'logs'
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
APP = gui.QApplication.instance() or gui.QApplication([])
CATALOG = Path(STATE.name) / 'catalog.json'
CATALOG.write_text(json.dumps([{'id': key, 'name': name, 'desktop': '/nao/existe.png'} for key, name in
                               (('blue', 'Callas Blue'), ('violet', 'Violet Glass'), ('black', 'Black Glass'))]))


def program(name, title, description, installed):
    return dict(id=name, name=name, title=title, icon=name, description=description, source='flatpak',
                installed=installed, version='1.0')


class SearchTests(unittest.TestCase):
    def setUp(self):
        for change in (patch.object(gui.NativeAppsDialog, 'refresh'), patch.object(gui.AppearancePage, 'run'),
                       patch.object(gui.MonitorDialog, 'detect'), patch.object(gui.WindowsPage, 'refresh'),
                       patch.object(gui, 'THEME_CATALOG', CATALOG)):
            change.start(); self.addCleanup(change.stop)

    def tearDown(self):
        for widget in APP.topLevelWidgets(): widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete); gc.collect()

    def window(self, portable=True):
        for change in (patch.object(gui, 'PORTABLE', portable),
                       patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}),
                       patch.object(gui, 'LOCK_WALLPAPER', CATALOG, create=True)):
            change.start(); self.addCleanup(change.stop)
        window = gui.Window(); window.preload_programs()
        page = window.programs_page
        page.apps = [program('discord', 'Discord', 'Conversas e chamadas', True),
                     program('steam', 'Steam', 'Biblioteca e loja de jogos', False)]
        page.render_cards()
        window.show(); window.activateWindow(); APP.processEvents()
        return window

    def ask(self, window, text):
        window.search.clear(); window.search.setFocus()
        QTest.keyClicks(window.search, text)
        return [finding.title for finding in window.search.found]

    def enter(self, window):
        QTest.keyClick(window.search, Qt.Key_Return); QTest.qWait(120)

    def test_finds_things_of_every_tab_without_accents_or_exact_names(self):
        for portable in (True, False):
            with self.subTest(portable=portable):
                window = self.window(portable)
                for text, title in (('diagnostico', 'Diagnóstico'), ('DISCORD', 'Discord'), ('instalar steam', 'Steam'),
                                    ('violet', 'Violet Glass'), ('papel de parede', 'Wallpaper'),
                                    ('wifi', 'Configurações do KDE'), ('historico', 'Histórico'),
                                    ('como limpar o cache', 'Limpeza segura'), ('armazenameto', 'Armazenamento')):
                    self.assertIn(title, self.ask(window, text)[:1 if text != 'papel de parede' else 2], text)
                self.assertEqual('Reparar Callas OS' in self.ask(window, 'reparar'), not portable)

    def test_every_word_has_its_result_and_nothing_found_says_so(self):
        window = self.window()
        self.assertEqual(self.ask(window, 'xyzw'), [])
        self.assertIn('xyzw', window.search.list.itemAt(0).widget().text())
        self.enter(window)
        self.assertIs(window.pages.currentWidget(), window.home_page)
        self.ask(window, '   ')
        self.assertFalse(window.search.results.isVisible())

    def test_every_result_leads_somewhere_and_never_starts_an_operation(self):
        for portable in (True, False):
            window = self.window(portable)
            with patch.object(window, 'start') as start, patch.object(window, 'launch_command'), \
                    patch.object(gui.AppearancePage, 'apply') as apply:
                for finding in window.findings():
                    with self.subTest(title=finding.title, portable=portable):
                        finding.open(); APP.processEvents()
                        window.close_activity(); window.navigate('home')
                start.assert_not_called(); apply.assert_not_called()

    def test_program_theme_and_tool_are_shown_in_their_place(self):
        window = self.window()
        self.ask(window, 'discord'); self.enter(window)
        self.assertIs(window.active_page, window.programs_page)
        card = next(card for app, card in window.programs_page.card_widgets if app['id'] == 'discord')
        self.assertTrue(card.findChildren(gui.Spotlight))
        self.assertEqual(window.search.text(), '')
        window.navigate('home')
        self.ask(window, 'violet'); self.enter(window)
        page = window.active_page
        self.assertEqual(page.theme_buttons.checkedId(), 1)
        # The theme in use is read later and must not take the place of the one that was searched.
        with patch.object(page, 'load_options'), patch.object(gui, 'kde_config', return_value=CATALOG):
            page.loaded('{"active": "blue"}')
            self.assertEqual(page.theme_buttons.checkedId(), 1)
            page.loaded('{"active": "blue"}')
        self.assertIsNone(page.wanted_theme)
        window.navigate('home')
        self.ask(window, 'limpeza'); self.enter(window)
        self.assertTrue(window.tiles['clean'].findChildren(gui.Spotlight))
        self.assertIsNone(window.process)

    def test_keyboard_opens_moves_and_closes(self):
        window = self.window()
        window.navigate('appearance')
        QTest.keyClick(window.active_page, Qt.Key_F, Qt.ControlModifier)
        self.assertIs(window.pages.currentWidget(), window.home_page)
        self.assertTrue(window.search.hasFocus())
        self.assertGreater(len(self.ask(window, 'atualizar')), 1)
        QTest.keyClick(window.search, Qt.Key_Down)
        self.assertEqual(window.search.current, 1)
        QTest.keyClick(window.search, Qt.Key_Escape)
        self.assertFalse(window.search.results.isVisible())
        window.search.clearFocus()
        QTest.keyClicks(window, 's'); QTest.keyClicks(window.search, 't')
        self.assertEqual(window.search.text(), 'st')
        self.assertTrue(window.search.results.isVisible())

    def test_fits_in_the_banner_and_the_results_stay_inside_the_window(self):
        window = self.window()
        for width in (690, 900, 1500):
            window.resize(width, 770); APP.processEvents()
            self.ask(window, 'tela'); APP.processEvents()
            self.assertLessEqual(window.search.width(), 330)
            self.assertGreaterEqual(window.search.x(), window.home_title.geometry().right())
            self.assertTrue(window.frame.rect().contains(window.search.results.geometry()))
            self.assertEqual(window.home_scroll.horizontalScrollBar().maximum(), 0)

    def test_programs_that_arrive_later_join_the_open_results(self):
        window = self.window()
        window.programs_page.apps = []
        shown = self.ask(window, 'steam')
        self.assertNotIn('Steam', shown)
        window.programs_page.apps = [program('steam', 'Steam', 'Jogos', False)]
        window.search.search()
        self.assertEqual([finding.title for finding in window.search.found if finding.title not in shown], ['Steam'])


if __name__ == '__main__':
    unittest.main()
