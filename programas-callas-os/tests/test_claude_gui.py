"""Claude Code como primeiro item de Programas."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from test_defaults_gui import APP, ROWS, gui  # noqa: E402


class ClaudeGuiTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        for patcher in (patch.dict(os.environ, XDG_DATA_HOME=str(self.data), CLAUDE_CONFIG_DIR=str(self.data / 'claude'),
                                   XDG_CONFIG_HOME=str(self.data / 'config')),
                        patch.object(gui, 'CLAUDE_PACKAGE', self.data / 'pacote'),
                        patch.object(gui, 'DEFAULT_ICONS', ROOT.parent / 'assets/central-callas-os/default-app-icons.json'),
                        patch.object(gui, 'CLAUDE_SCRIPT', ROOT / 'claude/instalar-claude.sh')):
            patcher.start()
            self.addCleanup(patcher.stop)

    def install(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('#!/bin/sh\n')
        path.chmod(0o755)
        return path

    def personal(self):
        self.install(self.data / 'callas-claude/app/claude-desktop')
        launcher = self.install(self.data / 'callas-claude/abrir')
        (self.data / 'callas-claude/versao').write_text('1.2.3\n')
        return launcher

    def dialog(self):
        dialog = gui.NativeAppsDialog()
        self.addCleanup(dialog.deleteLater)
        with patch.object(dialog, 'run_helper') as run:
            dialog.refresh()
        run.call_args.args[2](0, __import__('json').dumps(ROWS), '')
        return dialog

    def test_first_item_installs_with_the_shipped_script(self):
        dialog = self.dialog()
        app = dialog.card_widgets[0][0]
        self.assertEqual((app['id'], app['title'], app['installed']), ('claude', 'Claude Code', False))
        self.assertNotIn('claude', dialog.checks)
        self.assertFalse(gui.default_app_icon('claude', fallback=False).isNull())
        with patch.object(gui.QMessageBox, 'question', return_value=gui.QMessageBox.No) as ask, \
                patch.object(dialog, 'run_helper') as run:
            dialog.launch_or_install(app)
            run.assert_not_called()
            self.assertIn('plano pago', ask.call_args.args[2])
            ask.return_value = gui.QMessageBox.Yes
            dialog.launch_or_install(app)
            self.assertEqual(run.call_args.args[:2], ([str(gui.CLAUDE_SCRIPT)], False))
            self.assertTrue(run.call_args.kwargs['helper'].endswith('bash'))

    def test_installed_opens_and_updates(self):
        launcher = self.personal()
        dialog = self.dialog()
        app = dialog.card_widgets[0][0]
        self.assertEqual(app['version'], '1.2.3')
        with patch.object(gui.subprocess, 'Popen') as process:
            dialog.launch_or_install(app)
            self.assertEqual(process.call_args.args[0], [str(launcher)])
        with patch.object(gui.QMessageBox, 'question', return_value=gui.QMessageBox.Yes) as ask, \
                patch.object(dialog, 'run_helper') as run:
            dialog.update_program(app)
            self.assertIn('fecha, instala a atualização e abre de novo', ask.call_args.args[2])
            self.assertNotIn('Feche o programa', ask.call_args.args[2])
            self.assertEqual(run.call_args.args[0], [str(gui.CLAUDE_SCRIPT)])

    def conversation(self, name, title, status='busy', entrypoint='claude-desktop', pid=None, start=None):
        pid = pid or os.getpid()
        if start is None: start = Path(f'/proc/{pid}/stat').read_text().rpartition(')')[2].split()[19]
        for path, data in ((self.data / f'claude/sessions/{name}.json',
                            dict(pid=pid, procStart=start, status=status, entrypoint=entrypoint, hostSessionId='local_' + name)),
                           (self.data / f'config/Claude/claude-code-sessions/a/b/local_{name}.json', dict(title=title))):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data))

    def test_only_live_tasks_of_the_application_count(self):
        self.assertEqual(gui.claude_tasks(), [])
        self.conversation('1', 'Parada', status='idle')
        self.conversation('2', 'No terminal', entrypoint='cli')
        self.conversation('3', 'Processo reciclado', start='1')
        self.conversation('4', 'Encerrada', pid=2 ** 22 + 1, start='1')
        (self.data / 'claude/sessions/5.json').write_text('{quebrado')
        (self.data / 'claude/sessions/6.json').write_text('[]')
        self.assertEqual(gui.claude_tasks(), [])
        self.conversation('7', 'Arrumar o relógio')
        self.conversation('8', '', status='waiting')
        self.assertEqual(gui.claude_tasks(), ['Arrumar o relógio', 'Conversa sem título'])

    def test_update_asks_before_interrupting_a_task(self):
        self.personal()
        self.conversation('1', 'Arrumar o relógio')
        dialog = self.dialog()
        app = dialog.card_widgets[0][0]
        with patch.object(gui.QMessageBox, 'question', return_value=gui.QMessageBox.No) as ask, \
                patch.object(dialog, 'run_helper') as run:
            dialog.update_program(app)
            self.assertIn('Arrumar o relógio', ask.call_args.args[2])
            self.assertIn('Tem certeza que deseja atualizar?', ask.call_args.args[2])
            dialog.update_all()
            self.assertIn('Arrumar o relógio', ask.call_args.args[2])
            run.assert_not_called()
            ask.return_value = gui.QMessageBox.Yes
            dialog.update_program(app)
            self.assertEqual(run.call_args.args[0], [str(gui.CLAUDE_SCRIPT)])

    def test_third_party_package_is_only_opened(self):
        self.install(gui.CLAUDE_PACKAGE)
        with patch.object(gui.Path, 'is_file', return_value=False):
            app = gui.claude_program()
        self.assertTrue(app['installed'])
        self.assertFalse(app['managed'])

    def test_uninstall_uses_the_same_script(self):
        self.personal()
        dialog = gui.UninstallDialog()
        self.addCleanup(dialog.deleteLater)
        with patch.object(gui, 'removable_file', return_value=Path(self.enterContext(tempfile.TemporaryDirectory())) / 'list.json'), \
             patch.object(dialog.removable, 'run_helper') as read, patch.object(dialog, 'run_helper') as run:
            dialog.refresh()
            read.call_args.args[2](0, '[]', '')
            if read.call_count > 1: read.call_args.args[2](0, '[]', '')  # The optional extras.
            self.assertEqual(dialog.apps[0]['name'], 'Claude Code')
            dialog.uninstall(dialog.apps[0], True)
            self.assertEqual(run.call_args.args[:2], ([str(gui.CLAUDE_SCRIPT), '--remover'], False))


if __name__ == '__main__':
    unittest.main()
