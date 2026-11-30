import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1] / 'atualizador'


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gui = load('central_glass_gui', 'callas-update-gui.py')
APP = QApplication.instance() or QApplication([])


class CentralGlassTests(unittest.TestCase):
    def test_changing_an_active_login_theme_does_not_open_another_confirmation(self):
        window = gui.Window()
        self.addCleanup(window.deleteLater)
        window.navigate('appearance')
        page = window.active_page
        page.selection.addItem('Sunset Glass', {'id': 'sunset', 'name': 'Sunset Glass', 'desktop': ''})
        page.selection.setCurrentIndex(page.selection.count() - 1)
        page.run = Mock()
        window.confirm_action = Mock()
        with patch.object(gui, 'GLASS_SDDM', Mock(is_file=Mock(return_value=True))):
            page.apply_login()
        window.confirm_action.assert_not_called()
        self.assertEqual(page.run.call_args.args[0], [gui.APPEARANCE_HELPER, 'sddm', 'sunset'])
        self.assertTrue(page.run.call_args.kwargs['root'])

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
                window.native_apps()
                APP.processEvents()
                page = window.pages.currentWidget()
                config = Path(temporary) / 'kdeglobals'
                for background, accent in (('255,242,221', '167,46,15'),
                                           ('33,18,41', '219,140,255')):
                    config.write_text(f'[General]\nAccentColor={accent}\n'
                                      f'[Colors:Window]\nBackgroundNormal={background}\n')
                    APP.processEvents()
                    self.assertEqual(window.palette().color(QPalette.Highlight).name(), '#67c7ff')
                    self.assertEqual(page.palette().color(QPalette.Window).name(), '#10192d')
                    self.assertIs(window.pages.currentWidget(), page)

    def test_appearance_defaults_require_explicit_wallpaper_choice(self):
        window = gui.Window()
        self.addCleanup(window.deleteLater)
        window.navigate('appearance')
        page = window.active_page
        self.assertIsInstance(page, gui.AppearancePage)
        self.assertTrue(page.colors.isChecked())
        self.assertFalse(page.layout_choice.isChecked())
        self.assertFalse(page.wallpapers.isChecked())
        self.assertFalse(page.rotate.isChecked())
        self.assertFalse(page.rotate_wallpaper.isEnabled())
        page.rotate.setCheckState(Qt.Checked)
        self.assertTrue(page.rotate_wallpaper.isEnabled())
