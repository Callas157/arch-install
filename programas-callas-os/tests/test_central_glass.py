import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1] / 'atualizador'
# Never read or change the choices saved by the person running the tests.
STATE = tempfile.TemporaryDirectory()
os.environ['XDG_STATE_HOME'] = STATE.name


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gui = load('central_glass_gui', 'callas-update-gui.py')
APP = QApplication.instance() or QApplication([])


class CentralGlassTests(unittest.TestCase):
    def test_apply_theme_requests_desktop_and_login_without_touching_lock(self):
        window = gui.Window()
        self.addCleanup(window.deleteLater)
        theme = {'id': 'sunset', 'name': 'Sunset Glass', 'desktop': ''}
        with patch.object(gui, 'read_json_file', return_value=[theme]):
            window.navigate('appearance')
        page = window.active_page
        page.run = Mock()
        # Nothing extra changes until it is marked.
        page.wallpapers.setChecked(True)
        window.confirm_action = Mock()
        with patch.object(gui, 'GLASS_SDDM', Mock(is_file=Mock(return_value=True))):
            page.apply_button.click()
        window.confirm_action.assert_not_called()
        args, finished = page.run.call_args.args
        self.assertEqual(args, [gui.APPEARANCE_HELPER, 'apply', 'sunset', '--colors', '--desktop'])
        self.assertEqual(page.run.call_count, 1)
        finished('')
        self.assertEqual(page.run.call_args.args[0], [gui.APPEARANCE_HELPER, 'sddm', 'sunset'])
        self.assertTrue(page.run.call_args.kwargs['root'])
        self.assertEqual(page.run.call_count, 2)

    def test_first_login_activation_has_one_confirmation_and_cancel_changes_nothing(self):
        window = gui.Window()
        self.addCleanup(window.deleteLater)
        theme = {'id': 'black', 'name': 'Black Glass', 'desktop': ''}
        with patch.object(gui, 'read_json_file', return_value=[theme]):
            window.navigate('appearance')
        page = window.active_page
        page.run = Mock()
        self.assertFalse(page.wallpapers.isChecked())
        with patch.object(gui, 'GLASS_SDDM', Mock(is_file=Mock(return_value=False))):
            page.apply_button.click()
            self.assertIs(window.pages.currentWidget(), window.confirm_page)
            window.finish_confirmation(False)
            page.run.assert_not_called()
            page.apply_button.click()
            window.finish_confirmation(True)
        args, finished = page.run.call_args.args
        self.assertEqual(args, [gui.APPEARANCE_HELPER, 'apply', 'black', '--colors'])
        finished('')
        self.assertEqual(page.run.call_args.args[0],
                         [gui.APPEARANCE_HELPER, 'sddm', 'black', '--activate'])

    def test_previews_are_side_by_side_and_frame_is_rounded(self):
        window = gui.Window()
        self.addCleanup(window.deleteLater)
        window.show()
        window.navigate('appearance')
        APP.processEvents()
        page = window.active_page
        self.assertLess(page.desktop_preview.mapTo(page, QPoint()).x(),
                        page.login_preview.mapTo(page, QPoint()).x())
        self.assertTrue(window.testAttribute(Qt.WA_TranslucentBackground))
        self.assertEqual(window.grab().toImage().pixelColor(5, 5).alpha(), 0)

    def test_login_preview_uses_black_even_with_an_old_catalog(self):
        window = gui.Window()
        self.addCleanup(window.deleteLater)
        themes = [{'id': name, 'name': name, 'desktop': f'/desktop/{name}',
                   'login': f'/old-login/{name}'} for name in ('blue', 'black', 'sunset', 'violet', 'emerald', 'crimson')]
        with patch.object(gui, 'read_json_file', return_value=themes):
            window.navigate('appearance')
        page = window.active_page
        with patch.object(page.login_preview, 'set_theme') as login, patch.object(page.desktop_preview, 'set_theme') as desktop:
            for index, theme in enumerate(themes):
                page.show_preview(index)
                self.assertTrue(login.call_args.args[0].endswith('/callas-wallpaper-mountains-moon-dark.png'))
                self.assertEqual(desktop.call_args.args[0], theme['desktop'])

    def test_rotation_switch_saves_without_an_extra_button(self):
        window = gui.Window()
        self.addCleanup(window.deleteLater)
        window.navigate('appearance')
        page = window.active_page
        page.run = Mock()
        page.loaded('{"rotation": false, "rotate_wallpaper": false}')
        page.run.assert_not_called()
        page.rotate.setChecked(True)
        self.assertEqual(page.run.call_args.args[0],
                         [gui.APPEARANCE_HELPER, 'rotation', 'on', 'off'])
        page.rotate_wallpaper.setChecked(True)
        self.assertEqual(page.run.call_args.args[0],
                         [gui.APPEARANCE_HELPER, 'rotation', 'on', 'on'])

    def test_desktop_palette_changes_leave_the_open_central_page_unchanged(self):
        original = APP.palette()
        self.addCleanup(APP.setPalette, original)
        APP.setPalette(gui.central_palette())
        with tempfile.TemporaryDirectory() as temporary:
            with patch.dict(gui.os.environ, {'XDG_CONFIG_HOME': temporary}):
                window = gui.Window()
                self.addCleanup(window.deleteLater)
                window.show()
                with patch.object(gui.NativeAppsDialog, 'refresh'):
                    window.native_apps()
                APP.processEvents()
                page = window.pages.currentWidget()
                config = Path(temporary) / 'kdeglobals'
                for background, accent in (('255,242,221', '167,46,15'),
                                           ('33,18,41', '219,140,255')):
                    config.write_text(f'[General]\nAccentColor={accent}\n'
                                      f'[Colors:Window]\nBackgroundNormal={background}\n')
                    APP.processEvents()
                    self.assertEqual(window.palette().color(QPalette.Highlight).name(), '#57cff4')
                    self.assertEqual(page.palette().color(QPalette.Window).name(), '#050506')
                    self.assertIs(window.pages.currentWidget(), page)

    def test_appearance_choices_start_unchecked_and_fit_with_the_apply_button(self):
        window = gui.Window()
        self.addCleanup(window.deleteLater)
        window.navigate('appearance')
        page = window.active_page
        self.assertIsInstance(page, gui.AppearancePage)
        window.resize(900, 770)
        window.show()
        APP.processEvents()
        self.assertFalse(page.icon_choice.isChecked())
        choices = (page.wallpapers, page.layout_choice, page.icon_choice, page.rotate, page.rotate_wallpaper)
        for choice in choices:
            self.assertTrue(choice.isVisible())
            # Everything is in sight at the size the Central opens with.
            self.assertLess(choice.mapTo(window, QPoint(0, choice.height())).y(), window.height())
        self.assertTrue(page.apply_button.isVisible())
        for choice in (page.lock_choice, page.dolphin_choice):  # Always on in Callas OS.
            self.assertTrue(choice.isVisible() and choice.isChecked())
            self.assertFalse(choice.isEnabled())
        self.assertFalse(page.layout_choice.isChecked())
        self.assertFalse(page.wallpapers.isChecked())
        self.assertFalse(page.rotate.isChecked())
        self.assertFalse(page.rotate_wallpaper.isEnabled())
        page.rotate.setCheckState(Qt.Checked)
        self.assertTrue(page.rotate_wallpaper.isEnabled())


if __name__ == '__main__':
    unittest.main()
