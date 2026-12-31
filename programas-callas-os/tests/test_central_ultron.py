"""O Ultron vê e aciona a Central pelo que está na janela."""
import gc
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
STATE = tempfile.TemporaryDirectory()
os.environ['XDG_STATE_HOME'] = STATE.name
UP = Path(__file__).resolve().parents[1] / 'atualizador'
spec = importlib.util.spec_from_file_location('central_ultron', UP / 'callas-update-gui.py')
gui = importlib.util.module_from_spec(spec); spec.loader.exec_module(gui)
gui.logs_folder = lambda: Path(STATE.name) / 'logs'
from PySide6.QtCore import QCoreApplication, QEvent
APP = gui.QApplication.instance() or gui.QApplication([])


class UltronTests(unittest.TestCase):
    def setUp(self):
        for change in (patch.object(gui.NativeAppsDialog, 'refresh'), patch.object(gui.AppearancePage, 'run'),
                       patch.object(gui.MonitorDialog, 'detect'), patch.object(gui.WindowsPage, 'refresh'),
                       patch.object(gui.SettingsPage, 'run'), patch.object(gui, 'installed_program', lambda: UP / 'callas-update-gui.py')):
            change.start(); self.addCleanup(change.stop)
        self.window = gui.Window()
        self.window.show()
        self.addCleanup(self.clean)

    def clean(self):
        for widget in APP.topLevelWidgets(): widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete); gc.collect()

    def ask(self, **data):
        answer = gui.central_request(self.window, data)
        for _ in range(5): APP.processEvents()
        return answer

    def test_news_open_look_and_act(self):
        news = self.ask(acao='novidades', quantas=1)['versoes']
        self.assertTrue(news[0]['mudancas'] and ': ' in news[0]['mudancas'][0])
        self.assertIn('Aparência', [item['nome'] for item in self.ask(acao='ver')['controles']])
        self.assertEqual('Monitores', self.ask(acao='abrir', nome='monitores')['abriu'])
        self.assertEqual('Monitores e janelas', self.ask(acao='ver')['pagina'])
        self.assertEqual('Voltar', self.ask(acao='acionar', nome='voltar')['acionou'])
        self.assertEqual('não achei', self.ask(acao='acionar', nome='isso não existe')['erro'])
        self.assertEqual(['Aparência'], [item['nome'] for item in self.ask(acao='ver', nome='aparência')['controles']])

    def test_every_area_opens_itself_by_name(self):
        for name, page in (('Aparência', 'Aparência'), ('Programas', 'Programas'), ('a área de Programas', 'Programas'),
                           *((title, title) for title in self.window.areas)):
            self.assertEqual(page, self.ask(acao='abrir', nome=name)['area'], name)
            self.assertEqual(page, self.ask(acao='ver')['pagina'], name)

    def test_with_a_question_open_only_its_answers_are_reachable(self):
        done = []
        self.window.confirm_action('Apagar?', 'Não dá para desfazer.', lambda: done.append(1), 'Desinstalar')
        screen = self.ask(acao='ver')
        self.assertEqual((True, {'Desinstalar', 'Cancelar'}), (screen['pergunta'], {item['nome'] for item in screen['controles']}))
        self.ask(acao='acionar', nome='Cancelar')
        self.assertEqual([], done)


if __name__ == '__main__':
    unittest.main()
