"""Real Qt subprocess/card selection; no system packages are installed."""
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
spec = importlib.util.spec_from_file_location('defaults_gui', UP / 'callas-update-gui.py')
gui = importlib.util.module_from_spec(spec); spec.loader.exec_module(gui)
from PySide6.QtCore import QCoreApplication, QEvent
APP = gui.QApplication.instance() or gui.QApplication([])
ROWS = [dict(id='native:spotify', name='spotify', title='Spotify', icon='spotify', description='Música',
             source='aur', version='1.2', size='390 MiB', download='Não informado', installed=False, notice=''),
        dict(id='native:haruna', name='haruna', title='Haruna', icon='haruna', description='Vídeos',
             source='repo', version='1.0', size='10 MiB', download='3 MiB', installed=True, notice='')]


def wait(dialog):
    deadline = time.monotonic() + 5
    while dialog.process is not None and time.monotonic() < deadline:
        APP.processEvents(); time.sleep(.01)
    assert dialog.process is None


class DefaultsGuiTests(unittest.TestCase):
    def tearDown(self):
        for widget in APP.topLevelWidgets(): widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete); gc.collect()

    def test_catalog_selects_only_available_packages(self):
        with tempfile.TemporaryDirectory() as temp:
            helper = Path(temp) / 'helper'; helper.write_text('#!/usr/bin/python3\nprint(' + repr(json.dumps(ROWS)) + ')\n'); helper.chmod(0o755)
            parent = gui.Window(); dialog = gui.NativeAppsDialog(parent); dialog.show(); APP.processEvents()
            with patch.object(gui, 'DEFAULTS_HELPER', str(helper)):
                dialog.reload.click(); wait(dialog)
            self.assertTrue(dialog.catalog_panel.isVisible())
            self.assertEqual({row['id'] for row, _ in dialog.card_widgets}, {'native:spotify', 'native:haruna', 'codex', 'claude'})
            dialog.select_available(True)
            self.assertEqual(dialog.selected_ids(), ['native:spotify'])
            self.assertNotIn('native:haruna', dialog.checks)
            self.assertTrue(dialog.install_selected.isEnabled())
            self.assertTrue(dialog.selection.isVisible())
            with patch.object(dialog, 'install_ids') as install:
                dialog.install_checked(); install.assert_called_once_with(['native:spotify'])
            dialog.select_available(False); self.assertEqual(dialog.selected_ids(), [])
            self.assertFalse(dialog.selection.isVisible())
            with patch.object(gui.QMessageBox, 'question', return_value=gui.QMessageBox.No), patch.object(dialog, 'run_helper') as run:
                dialog.install_ids(['native:spotify']); run.assert_not_called()

    def test_update_all_runs_each_source_and_reports_only_the_failures(self):
        extra = dict(id='extra:epic', name='epic', title='Epic', icon='', description='', source='extra', origin='AppImage',
                     version='', installed=True, managed=True, removable=True, desktop='')
        flatpak = dict(ROWS[1], id='flatpak:org.x.Y', name='org.x.Y', source='flatpak')
        dialog = gui.NativeAppsDialog(); dialog.apps = [*map(dict, ROWS), flatpak, extra]; dialog.render_cards()
        # A native program of Callas OS goes with the system, never alone.
        self.assertEqual([dialog.updatable(dict(source=source)) for source in ('repo', 'aur', 'flatpak')], [False, False, True])
        with patch.object(dialog, 'run_helper') as run:
            dialog.update_all(); run.assert_not_called()
        dialog.updates = dict(flatpak=[dict(id='org.x.Y', scope='system', title='Y')], central=['extra:epic'],
                              native=[dict(id='haruna', title='Haruna')], others=2)
        calls = []
        def run(arguments, privileged, callback, *, helper=None, stream=False):
            calls.append((arguments, privileged, helper))
            callback(*((1, '', 'Não foram atualizados: Epic') if helper == gui.EXTRAS_HELPER else (0, 'ok', '')))
        with patch.object(gui, 'write_log', return_value=True), \
                patch.object(dialog, 'run_helper', side_effect=run), patch.object(dialog, 'refresh') as refresh:
            dialog.update_all()
        self.assertEqual(calls, [(['--manual', 'flatpaks'], True, gui.BACKEND),
                                 (['--install', 'epic'], False, gui.EXTRAS_HELPER)])
        refresh.assert_called_once_with(message='Não foram atualizados: Epic')
        self.assertFalse(dialog.details.isHidden())
        calls.clear()
        with patch.object(gui, 'PORTABLE', True), patch.object(dialog, 'run_helper', side_effect=run), \
                patch.object(dialog, 'refresh'), patch.object(gui, 'write_log', return_value=True):
            dialog.update_all()
        self.assertEqual(calls[0], (['--flatpak-update'], False, gui.PORTABLE_HELPER))

    def test_each_program_is_removed_the_way_it_was_installed(self):
        removal = dict(kind='native', id='haruna', blocked=False, reason='')
        extra = dict(id='extra:discord', name='discord', source='extra', installed=True, managed=True, removable=True)
        way = gui.NativeAppsDialog.uninstaller
        self.assertEqual(way(dict(ROWS[1], removal=removal)), (['--remove', 'native', 'haruna'], True, gui.UNINSTALL_HELPER))
        self.assertEqual(way(dict(source='flatpak', removal=dict(removal, kind='flatpak-user', id='app/a/b/c'))),
                         (['--remove', 'flatpak-user', 'app/a/b/c'], False, gui.UNINSTALL_HELPER))
        self.assertIsNone(way(dict(ROWS[1], removal=dict(removal, blocked=True))))
        self.assertEqual(way(extra), (['--remove', 'discord'], False, gui.EXTRAS_HELPER))
        self.assertIsNone(way(dict(extra, removable=False)))
        self.assertEqual(way(dict(source='local', name='epic-games-launcher-bin')), (['--remove', 'epic'], False, gui.EXTRAS_HELPER))
        self.assertEqual(way(dict(source='plasmoid')), (['--uninstall'], False, gui.WIDGET_HELPER))
        self.assertEqual(way(dict(source='codex'))[0], ['--remove', 'codex', 'callas-chat'])

    def test_uninstall_asks_first_and_shows_why_it_failed(self):
        app = dict(ROWS[1], removal=dict(kind='native', id='haruna', blocked=False, reason=''))
        dialog = gui.NativeAppsDialog(); dialog.apps = [app]; dialog.render_cards()
        with patch.object(gui.QMessageBox, 'question', return_value=gui.QMessageBox.No) as ask, \
                patch.object(dialog, 'run_helper') as run, patch.object(gui, 'write_log', return_value=True), \
                patch.object(dialog, 'refresh') as refresh:
            dialog.uninstall_program(app); run.assert_not_called()
            ask.return_value = gui.QMessageBox.Yes
            dialog.uninstall_program(app)
            self.assertEqual(run.call_args.args[:2], (['--remove', 'native', 'haruna'], True))
            run.call_args.args[2](1, '', 'Aplicativo em uso. Feche-o antes de desinstalar.')
            self.assertIn('Aplicativo em uso', refresh.call_args.kwargs['message'])
            self.assertFalse(dialog.details.isHidden())
            run.call_args.args[2](0, 'ok', '')
            self.assertIn('Haruna desinstalado', refresh.call_args.kwargs['message'])

    def test_each_program_asks_flatpak_or_native_before_downloading(self):
        def program(key, title, flatpak):
            options = [dict(id='native:' + key, source='repo', name=key), dict(id='flatpak:' + flatpak, source='flatpak', name=flatpak)]
            return dict(ROWS[0], id='native:' + key, name=key, title=title, source='repo', options=options)
        window = gui.Window(); dialog = gui.NativeAppsDialog(window); dialog.controller = window
        dialog.apps = [program('okular', 'Okular', 'org.kde.okular'), program('ark', 'Ark', 'org.kde.ark'), dict(ROWS[0])]
        dialog.render_cards()
        def press(label): next(button for button in window.notice.buttons if button.text() == label).click()
        with patch.object(dialog, 'run_helper') as run, patch.object(window, 'wait_for_operation', return_value=False):
            dialog.launch_or_install(dialog.apps[0])
            press('Cancelar'); run.assert_not_called()
            dialog.launch_or_install(dialog.apps[0]); press('Flatpak')
            self.assertEqual(run.call_args.args[0][2:], ['flatpak:org.kde.okular'])
            everything = ['native:okular', 'native:ark', 'native:spotify']
            dialog.install_ids(everything); press('Flatpak')
            self.assertEqual(run.call_args.args[0][2:], ['flatpak:org.kde.okular', 'flatpak:org.kde.ark', 'native:spotify'])
            dialog.install_ids(everything); press('Um a um'); press('Nativo'); press('Flatpak')
            self.assertEqual(run.call_args.args[0][2:], ['native:okular', 'flatpak:org.kde.ark', 'native:spotify'])

    def test_official_discord_and_its_flatpak_share_one_card(self):
        def official(installed=False):
            return dict(id='extra:discord', name='discord', title='Discord', source='extra', installed=installed, notice='Oficial.', missing=[])
        flatpak = dict(id='flatpak:com.discordapp.Discord', name='com.discordapp.Discord', title='Discord', source='flatpak',
                       installed=False, alternative='discord', missing=[])
        card = official()
        self.assertEqual(gui.join_versions([flatpak], [card]), [])
        self.assertEqual([option['id'] for option in card['options']], ['extra:discord', 'flatpak:com.discordapp.Discord'])
        self.assertIn('não detecta', gui.version_text(card, card['options'][1], False))
        card = official(True)
        self.assertEqual(gui.join_versions([flatpak], [card]), []); self.assertNotIn('options', card)
        window = gui.Window(); dialog = gui.NativeAppsDialog(window); dialog.controller = window
        card = official(); gui.join_versions([flatpak], [card])
        with patch.object(dialog, 'run_helper') as run, patch.object(window, 'wait_for_operation', return_value=False):
            dialog.launch_or_install(card); window.notice.buttons[0].click()
            self.assertEqual(run.call_args.args[0], ['--install', 'discord'])
            dialog.launch_or_install(card); window.notice.buttons[1].click()
            self.assertEqual(run.call_args.args[0][2:], ['flatpak:com.discordapp.Discord'])

    def test_restore_uses_only_confirmed_ids_and_refreshes_after_failure(self):
        dialog = gui.NativeAppsDialog(); dialog.apps = [dict(ROWS[0])]; dialog.render_cards()
        with patch.object(gui.QMessageBox, 'question', return_value=gui.QMessageBox.Yes), \
                patch.object(dialog, 'run_helper') as run:
            dialog.install_ids(['native:spotify'])
            args, privileged, callback = run.call_args.args
            self.assertEqual(args[0], '--restore'); self.assertEqual(args[2:], ['native:spotify'])
            self.assertTrue(privileged)
            with patch.object(gui.subprocess, 'run'), patch.object(dialog, 'refresh') as refresh:
                callback(1, 'Instalação parcial', 'erro')
                self.assertIn('não concluída', refresh.call_args.kwargs['message'])
        dialog.set_busy(True)
        with patch.object(gui.QDialog, 'reject') as reject:
            dialog.reject(); reject.assert_not_called()
        # The button at the top only leads to Atualizar programas, which shows the progress.
        self.assertTrue(dialog.update_button.isEnabled()); self.assertFalse(dialog.cards.isEnabled())
        dialog.set_busy(False)

    def test_update_sends_only_the_installed_app_id_and_refreshes(self):
        dialog = gui.NativeAppsDialog()
        with patch.object(dialog, 'run_helper') as run, patch.object(dialog, 'refresh') as refresh:
            dialog.change_program(ROWS[1], 'Atualizar', confirmed=True)
            args, privileged, done = run.call_args.args
            self.assertEqual(args[0], '--update')
            self.assertEqual(args[2:], ['native:haruna'])
            self.assertTrue(privileged)
            done(0, 'Haruna: atualizado para 2.0.', '')
            refresh.assert_called_once_with(message='Haruna: atualizado para 2.0.')

    def test_icons_available_when_app_not_installed(self):
        with patch.object(gui, 'DEFAULT_ICONS', UP.parent.parent / 'assets/central-callas-os/default-app-icons.json'):
            for name in ('spotify', 'discord', 'steam', 'gpu-screen-recorder'):
                self.assertFalse(gui.default_app_icon(name).isNull())

if __name__ == '__main__': unittest.main()
