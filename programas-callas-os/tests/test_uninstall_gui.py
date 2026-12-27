"""Exercise real Qt inventory process and selection without removing host apps."""
import gc
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
UP = Path(__file__).resolve().parents[1] / 'atualizador'
spec = importlib.util.spec_from_file_location('uninstall_gui_test', UP / 'callas-update-gui.py')
gui = importlib.util.module_from_spec(spec); spec.loader.exec_module(gui)
APP = gui.QApplication.instance() or gui.QApplication([])

APPS = [dict(kind='flatpak-user', id='app/com.example.App/x86_64/stable', name='Example', version='1.0',
             source='Flatpak — usuário', blocked=False, reason='Preserva dados'),
        dict(kind='native', id='plasma-desktop', name='Plasma', version='1.0', source='Nativo / AUR',
             blocked=True, reason='Componente essencial')]


def wait(dialog):
    deadline = time.monotonic() + 5
    working = lambda: dialog.process is not None or dialog.removable.reading
    while working() and time.monotonic() < deadline:
        APP.processEvents(); time.sleep(.01)
    assert not working(), 'GUI process did not finish'


def shown(dialog): return [app['name'] for app, card in dialog.card_widgets if not card.isHidden()]


def texts(card): return [label.text() for label in card.findChildren(gui.QLabel) if label.text()]


class UninstallGuiTests(unittest.TestCase):
    def setUp(self):
        # The options remembered on this computer must not decide the result.
        state = tempfile.TemporaryDirectory(); self.addCleanup(state.cleanup)
        choices = patch.dict(os.environ, XDG_STATE_HOME=state.name, XDG_CACHE_HOME=state.name); choices.start(); self.addCleanup(choices.stop)

    def tearDown(self):
        from PySide6.QtCore import QCoreApplication, QEvent
        for widget in APP.topLevelWidgets(): widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        gc.collect()

    def fixture(self, folder):
        helper = Path(folder) / 'helper'
        state = Path(folder) / 'state'
        state.write_text(json.dumps(APPS))
        helper.write_text('#!/usr/bin/python3\nimport json, pathlib, sys, os\n'
            f'p = pathlib.Path({str(state)!r})\n'
            'if sys.argv[1:] == ["--list"]: print(p.read_text())\n'
            'else:\n'
            ' assert sys.argv[1:] == ["--remove", "flatpak-user", "app/com.example.App/x86_64/stable"]\n'
            ' assert "CALLAS_KERNEL_UPDATE_CONTEXT" not in os.environ\n'
            ' assert os.environ.get("SUDO_ASKPASS")\n'
            ' p.write_text("[]")\n print("Remoção simulada; dados preservados")\n')
        helper.chmod(0o755)
        return helper

    def test_window_size_filter_block_and_cancel(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(gui.QTimer, 'singleShot'):
            helper = self.fixture(folder)
            with patch.object(gui, 'UNINSTALL_HELPER', str(helper)):
                parent = gui.Window(); dialog = gui.UninstallDialog(parent)
                self.assertEqual(dialog.size(), parent.size())
                dialog.refresh(); wait(dialog)
                dialog.show(); APP.processEvents()
                self.assertEqual(shown(dialog), ['Example'])
                card = dialog.card_widgets[0][1]
                for text in ('Example', '1.0', 'Flatpak do usuário', 'Aplicativo'): self.assertIn(text, texts(card))
                self.assertEqual([button.text() for button in dialog.filters.values()], ['Todos 2', 'Aplicativos 1', 'Protegidos 1'])
                with patch.object(gui.QMessageBox, 'exec', return_value=gui.QMessageBox.No), \
                     patch.object(dialog, 'run_helper') as run:
                    card.remove.click(); run.assert_not_called()
                dialog.filters['all'].click()
                self.assertEqual(shown(dialog), ['Example', 'Plasma'])
                dialog.filters['protected'].click()
                self.assertEqual(shown(dialog), ['Plasma'])
                system = dialog.card_widgets[1][1]
                self.assertIn('Protegido', texts(system))
                self.assertEqual(system.findChildren(gui.QPushButton), [])
                self.assertIn('Componente essencial', system.toolTip())
                with patch.object(dialog, 'run_helper') as run:
                    dialog.uninstall(APPS[1], True); run.assert_not_called()
                dialog.filters['all'].click()
                dialog.search.setText('example')
                self.assertEqual(shown(dialog), ['Example'])
                dialog.search.setText('nada disso')
                self.assertEqual((shown(dialog), dialog.empty.isHidden()), ([], False))
                dialog.close(); parent.close()

    def test_user_removal_refreshes_and_uses_no_sudo(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(gui.QTimer, 'singleShot'):
            helper = self.fixture(folder)
            with patch.object(gui, 'UNINSTALL_HELPER', str(helper)), \
                    patch.dict(os.environ, {'CALLAS_KERNEL_UPDATE_CONTEXT': 'general'}):
                dialog = gui.UninstallDialog()
                dialog.refresh(); wait(dialog)
                with patch.object(gui.QMessageBox, 'exec', return_value=gui.QMessageBox.Yes), \
                     patch.object(gui.subprocess, 'run'):
                    dialog.card_widgets[0][1].remove.click(); wait(dialog)
                self.assertEqual(shown(dialog), [])
                self.assertIn('Example desinstalado', dialog.status.text())
                self.assertIn('Remoção simulada', dialog.details.toPlainText())
                dialog.close()

    def test_busy_prevents_closing_and_missing_helper_is_clear(self):
        with patch.object(gui.QTimer, 'singleShot'):
            dialog = gui.UninstallDialog()
            dialog.set_busy(True)
            with patch.object(gui.QDialog, 'reject') as reject:
                dialog.reject(); reject.assert_not_called()
            self.assertFalse(dialog.back.isEnabled())
            self.assertFalse(dialog.cards.isEnabled())
            dialog.set_busy(False)
            with patch.object(gui, 'UNINSTALL_HELPER', '/nonexistent/callas-uninstall'):
                dialog.refresh()
            self.assertIn('Callas OS Update', dialog.status.text())
            self.assertFalse(dialog.busy)
            dialog.close()

    def test_list_is_kept_and_opens_at_once_while_it_is_read_again(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(gui.QTimer, 'singleShot'):
            helper = self.fixture(folder)
            with patch.object(gui, 'UNINSTALL_HELPER', str(helper)), patch.object(gui, 'EXTRAS_HELPER', Path(folder) / 'none'):
                first = gui.UninstallDialog(); self.assertEqual(shown(first), [])
                first.refresh(); self.assertIn('Identificando', first.status.text())
                wait(first); self.assertEqual(first.status.text(), '')
                # Another opening, even after the Central was closed: nothing to wait for.
                again = gui.UninstallDialog(); self.assertEqual(shown(again), ['Example'])
                cards = again.card_widgets
                again.refresh()
                self.assertTrue(again.activity.isHidden()); self.assertFalse(again.busy)
                wait(again); self.assertIs(again.card_widgets, cards)
                # A change made during a reading is never lost.
                again.refresh(); (Path(folder) / 'state').write_text(json.dumps(APPS[1:])); again.refresh()
                wait(again); self.assertEqual(shown(again), [])
                # A failure keeps the list, and only who asked for it is told.
                helper.write_text('#!/bin/sh\necho falhou >&2; exit 1\n')
                again.refresh(); wait(again)
                self.assertEqual((len(again.apps), again.status.text()), (1, ''))
                again.reload.click(); wait(again)
                self.assertEqual((len(again.apps), again.status.text().strip()), (1, 'falhou'))

    def test_columns_match_the_names_on_top_and_a_wide_window_uses_both_sides(self):
        with patch.object(gui.QTimer, 'singleShot'):
            dialog = gui.UninstallDialog()
        dialog.apps = [dict(APPS[0], id=str(number), name=f'App {number:02}') for number in range(5)] + APPS[1:]
        dialog.render_cards(); dialog.show_only('all')
        side = lambda: [sum(card.parent() is panel for _, card in dialog.card_widgets) for panel in dialog.panels]
        for width, sides in ((900, [6, 0]), (1800, [3, 3])):
            dialog.resize(width, 800); dialog.show(); APP.processEvents(); APP.processEvents()
            self.assertEqual(side(), sides)
            self.assertEqual(dialog.panels[1].isHidden(), not sides[1])
            for _, card in dialog.card_widgets:
                left = lambda frame, count: [label.mapTo(frame, label.rect().topLeft()).x() for label in
                                             frame.findChildren(gui.QLabel) if not label.pixmap() or label.pixmap().isNull()][:count]
                head = card.parent().rows.itemAt(0).widget()
                self.assertEqual(sorted(left(card, 4)), sorted(left(head, 4)))
        dialog.search.setText('app 03'); APP.processEvents()
        self.assertEqual((shown(dialog), dialog.panels[1].isHidden()), (['App 03'], True))

    def test_damaged_list_is_read_again(self):
        gui.removable_file().parent.mkdir(parents=True, exist_ok=True)
        gui.removable_file().write_text('[{"name": 1}]')
        self.assertIsNone(gui.RemovablePrograms().apps)

    def test_changes_in_programs_refresh_the_kept_list(self):
        window = gui.Window(); window.preload_programs(); page = window.programs_page
        page.stop_catalog_query()
        def query(args, privileged, callback, **kwargs): callback(0, '[]', '')
        with patch.object(page, 'run_helper', side_effect=query), patch.object(page, 'check_updates'), \
             patch.object(window.removable, 'refresh') as refresh:
            window.removable.apps = None; page.refresh(); self.assertEqual(refresh.call_count, 1)
            window.removable.apps = []; page.refresh(); self.assertEqual(refresh.call_count, 1)
            page.refresh(message='Steam instalado.'); self.assertEqual(refresh.call_count, 2)
        window.close()


if __name__ == '__main__': unittest.main()
