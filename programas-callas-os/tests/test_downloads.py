"""The download bar: what each program prints, and what Ultron tells by itself."""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


gui = load('callas_downloads_gui', ROOT / 'atualizador/callas-update-gui.py')
logs = load('callas_downloads_logs', ROOT / 'atualizador/callas-logs.py')
baixados = load('callas_downloads_ultron', ROOT / 'ultron/app/callas_ultron/baixados.py')

from PySide6.QtWidgets import QApplication
APP = QApplication.instance() or QApplication([])


class ProgressTests(unittest.TestCase):
    def read(self, text):
        progress = gui.Progress(); reader = gui.OutputReader(progress)
        return progress, ''.join(reader.feed(text[start:start + 7]) for start in range(0, len(text), 7)) + reader.rest()

    def test_pacman(self):
        """Lines of pacman 6 in a terminal."""
        progress, text = self.read('Total Download Size:   164.56 MiB\n'
                                   ' firefox-140-1-x86_64    40.0 MiB  35.0 MiB/s 00:03 [######------]  61%\n'
                                   ' Total (0/4)             82.28 MiB  85.0 MiB/s 00:01 [#####-------]  50%\r')
        self.assertEqual((progress.percent, progress.done, round(progress.speed / 1e6)), (50, 82.28 * 2**20, 89))
        self.assertEqual(progress.words(), '50% · 86 MB de 173 MB · 89 MB/s')
        self.assertEqual(text, 'Total Download Size:   164.56 MiB\n')

    def test_one_line_for_each_package_stays_for_the_history(self):
        _progress, text = self.read('(1/2) upgrading linux [####----]  50%\r(1/2) upgrading linux [########] 100%\r\n'
                                    '(2/2) upgrading mesa [########] 100%\n(2/2) upgrading mesa [########] 100%\n')
        self.assertEqual(text, '(1/2) upgrading linux [########] 100%\n(2/2) upgrading mesa [########] 100%\n')
        self.assertIn('linux, mesa', gui.explain_packages(text)[0]['items'][0]['text'])

    def test_flatpak(self):
        for gap in ('\xa0', '?'):
            progress, text = self.read(f' 1.     org.x.GL   26.08   i   flathub   < 150,5{gap}MB\n 2.     org.x.Y   stable   i   flathub   < 49,5{gap}MB\n'
                                       f'Instalando 1/2… ██████████ 100%  35,3{gap}MB/s\rInstalando 2/2… █████       50%  35,3{gap}MB/s  00:01')
            self.assertEqual((progress.percent, progress.total, progress.speed), (87, 200e6, 35.3e6))
            self.assertIn('de até 200 MB', progress.words())
            self.assertNotIn('██', text)

    def test_helpers_of_the_central(self):
        progress, text = self.read('==> Baixando X…\nCALLAS_DOWNLOAD 250000000 1000000000 100000000\npronto\n')
        self.assertEqual((progress.percent, text), (25, '==> Baixando X…\npronto\n'))
        progress.speeds = [1e8]
        self.assertEqual(progress.words(), '25% · 250 MB de 1,0 GB · 100 MB/s · falta 8 s')
        progress.line('==> Instalando')
        self.assertEqual((progress.percent, progress.downloading), (None, False))

    def test_update_of_the_central_never_goes_back_and_only_success_is_100(self):
        progress = gui.Progress(); progress.follow_steps(gui.CENTRAL_STEPS)
        seen = [progress.percent]
        for line in ('==> Verificando o que mudou nesta versão…', '==> Baixando a Central…',
                     *(f'CALLAS_DOWNLOAD {done} 1000000 500000' for done in range(0, 1000001, 50000)),
                     'CALLAS_DOWNLOAD 10 1000000 500000', 'uma linha qualquer 5%'):
            progress.line(line); seen.append(progress.percent)
        self.assertEqual(seen, sorted(seen))
        self.assertEqual((seen[2], seen[-1]), (10, 96))
        progress.line('Central Callas OS 4.2.37 instalada para Callas OS.')
        self.assertEqual(progress.percent, 97)
        with patch.object(gui, 'network_received', return_value=0):
            for second in range(300):
                with patch.object(gui.time, 'monotonic', return_value=1e6 + second): progress.tick()
        self.assertEqual(progress.percent, 99)
        progress.complete()
        self.assertEqual(progress.percent, 100)

    def test_complete_update_moves_by_its_steps_and_silent_ones_wait_before_the_next(self):
        progress = gui.Progress(); progress.follow_steps(gui.CALLAS_STEPS, 4)
        seen = [progress.percent]
        def tell(line): progress.line(line); seen.append(progress.percent)
        tell('Verificando etapas alteradas e pendências; etapas concluídas serão preservadas.')
        tell('Etapa appearance já aplicada; preservada.'); tell('Etapa storage já aplicada; preservada.')
        tell('==> Aplicando etapa alterada: security')
        self.assertEqual(seen, [4, 12, 16, 22, 28])
        with patch.object(gui, 'network_received', return_value=0):
            for second in range(60):
                with patch.object(gui.time, 'monotonic', return_value=1e6 + second): progress.tick()
                seen.append(progress.percent)
        self.assertEqual(progress.percent, 45)  # Not the 46 of the next step.
        for package in range(1, 5): tell(f'({package}/4) installing x')
        tell('Etapa apps já aplicada; preservada.'); tell('==> Baixando X…'); tell('CALLAS_DOWNLOAD 50 100 10')
        self.assertEqual(progress.percent, 46 + 11 * 50 // 100)
        tell('Etapa security já aplicada; preservada.')  # An earlier step does not bring it back.
        tell('Configurações atualizadas: Callas OS v4.2.37 (Arch Linux)')
        self.assertEqual((seen, progress.percent), (sorted(seen), 97))

    def test_portable_update_uses_the_same_bar(self):
        progress = gui.Progress(); progress.follow_steps(gui.CENTRAL_STEPS)
        for line, percent in (('Verificando a versão publicada no GitHub...', 3),
                              ('Baixando a Central, os temas e os wallpapers do Callas OS...', 10),
                              ('Central Callas OS 4.2.37 instalada para Fedora. Abra-a pelo menu do KDE Plasma.', 97)):
            progress.line(line); self.assertEqual(progress.percent, percent)

    def test_a_question_without_end_of_line_is_seen(self):
        reader = gui.OutputReader(gui.Progress())
        self.assertEqual((reader.feed('a\nContinuar? [s/N] '), reader.pending), ('a\n', 'Continuar? [s/N] '))
        self.assertEqual(reader.rest(), 'Continuar? [s/N] ')

    def test_the_network_of_the_computer_counts_only_during_a_download(self):
        for told, speed in (('Total Download Size: 100 MiB', 5e6), ('Limpando', 0)):
            progress = gui.Progress(); progress.line(told); progress.moment, progress.network = 100.0, 0
            with patch.object(gui.time, 'monotonic', return_value=101.0), patch.object(gui, 'network_received', return_value=5_000_000):
                progress.tick()
            self.assertEqual((progress.speed, progress.percent), (speed, 4 if speed else None))


class ViewTests(unittest.TestCase):
    def test_percent_beside_the_title_numbers_over_the_bar_and_nothing_moves_when_hidden(self):
        view = gui.OperationView(); view.resize(760, 700); view.show(); self.addCleanup(view.close)
        view.stage.setText('Baixando a atualização')
        progress = gui.Progress(); progress.line('CALLAS_DOWNLOAD 250000000 1000000000 100000000'); progress.speeds = [1e8] * 5
        view.show_progress(progress); APP.processEvents()
        place = lambda widget: widget.rect().translated(widget.mapTo(view, view.rect().topLeft()))
        panel, percent, bar = view.download, place(view.download.percent), place(view.bar)
        self.assertEqual((panel.percent.text(), panel.facts['speed'][1].text()), ('25%', '100 MB/s'))
        self.assertTrue(percent.top() < place(view.stage).bottom() and percent.bottom() < bar.top() and percent.right() == bar.right())
        self.assertLess(place(panel).bottom(), bar.top()); self.assertGreater(place(panel.graph).top(), bar.bottom())
        self.assertFalse(view.grab().isNull())
        self.assertTrue(view.bar.motion.isActive() and panel.graph.motion.isActive())
        view.hide(); self.assertFalse(view.bar.motion.isActive() or panel.graph.motion.isActive()); view.show()
        view.show_progress(gui.Progress())  # Nothing known yet: only the bar that comes and goes.
        self.assertEqual((view.bar.maximum(), view.bar.isVisible()), (0, True))
        self.assertFalse(panel.isVisible() or panel.percent.isVisible() or panel.graph.isVisible())
        view.show_progress(progress); view.show_progress(None)
        self.assertFalse(any(widget.isVisible() for widget in (view.bar, panel, panel.percent, panel.graph)))
        self.assertFalse(view.bar.motion.isActive() or panel.graph.motion.isActive())

    def test_steps_are_said_in_portuguese(self):
        self.assertEqual([gui.step_words(line) for line in ('Aplicando etapa alterada: appearance', 'Etapa boot já aplicada; preservada.', 'Etapa nova já aplicada')],
                         ['Aplicando a aparência', 'Já aplicado: a inicialização', 'Etapa nova já aplicada'])
        for pattern, _value in gui.CALLAS_STEPS[2:-2]: self.assertIn(re.search(r' (\w+)\\b', pattern)[1], gui.STEP_NAMES)


class RecordTests(unittest.TestCase):
    def test_new_records_say_that_they_already_have_a_filter(self):
        with tempfile.TemporaryDirectory() as temporary:
            for data in (b'Opera\xc3\xa7\xc3\xa3o: Atualizar a Central\n\nok\n', b'x' * (3 * 2**20)):
                path = Path(temporary) / 'Sistema/a.log'; path.parent.mkdir(exist_ok=True)
                path.write_bytes(logs.completed(data))
                self.assertLessEqual(path.stat().st_size, logs.MAX_FILE)
                self.assertTrue(gui.read_record(path)['sorted'])
                self.assertNotIn('Histórico: ', gui.read_record(path)['text'])


class ChecksTests(unittest.TestCase):
    def test_the_checks_of_an_update_are_told_inside_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            def save(name, text):
                path = folder / name; path.parent.mkdir(exist_ok=True); path.write_text('Histórico: 2\n' + text); return path
            def check(second, end='Kernels padrão e LTS, initramfs e boot verificados.'):
                return f'Verificação de kernel/boot: 2026-12-29T22:17:{second}-03:00\nNVIDIA instalada: 610.1\nlinux: 7.1-arch1\nlinux-lts: 6.18-lts\n{end}\n'
            one, two, bad = check(24), check(50), check(55, 'ERRO: Initramfs ausente.')
            for name in ('Kernel Linux', 'Driver NVIDIA'):
                save(name + '/2026-12-29_22h17m24s.log', one); save(name + '/2026-12-29_22h17m50s.log', two)
            save('Kernel Linux/2026-12-29_22h17m55s.log', bad)  # A problem is never hidden.
            save('Kernel Linux/2026-12-29_22h17m58s.log', check(58))  # From something else that ran at the same time.
            save('Seguranca e Firewall/2026-12-29_22h17m10s.log', 'Firewall ativo\n')
            save('Kernel Linux/2026-12-29_23h30m00s.log', check('00'))  # After the update.
            save('Callas OS Update/2026-12-29_22h18m34s.log', 'Firewall ativo\n' + one + two + bad
                 + 'Configurações atualizadas: Callas OS v4.1.5 (Arch Linux)\n')
            with patch.object(gui, 'logs_folder', return_value=folder):
                window = gui.Window(); window.show(); window.show_activity()
                def shown(): return [window.history_list.item(row).text().split('\n')[0] for row in range(window.history_list.count())]
                self.assertEqual(shown(), ['Kernel Linux', 'Atualizar Callas OS', 'Kernel Linux', 'Kernel Linux'])
                window.history_list.setCurrentRow(1)
                card = window.record.explained[-1]
                self.assertEqual(card['heading'], 'O que foi conferido')
                self.assertEqual([(item['title'], item['text']) for item in card['items']], [
                    ('Kernel e inicialização', 'Conferido 2 vezes, sem problemas.'), ('Driver NVIDIA', 'Conferido 2 vezes, sem problemas.'),
                    ('Segurança e Firewall', 'Conferido, sem problemas.')])
                self.assertIn('Padrão: 7.1-arch1. LTS: 6.18-lts. Horário: 22:17:24, 22:17:50.', card['items'][0]['whole'])
                self.assertIn('Verificação de kernel/boot', window.record.details.toPlainText())
                self.assertEqual(len(list(folder.glob('*/*.log'))), 9)


class UltronTests(unittest.TestCase):
    def test_a_download_is_told_while_it_runs_and_saved_when_it_ends(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(baixados, 'PLACE', Path(temporary) / 'callas-downloads'):
            saved = Path(temporary) / 'saved'
            logger = Path(temporary) / 'logger'; logger.write_text(f'#!/bin/sh\necho "$@" > {saved}\ncat >> {saved}\n'); logger.chmod(0o755)
            with patch.object(baixados, 'LOGGERS', ([str(logger)],)):
                download = baixados.Download('voz', 'Baixar vozes do Ultron', 1000)
                download.step('Baixando a voz…', 1000); download.samples = [(time.monotonic() - 1, 0)]; download.at(400)
                key, data = gui.running_downloads(baixados.PLACE)[0]
                self.assertEqual((key, data['done'], data['total'], data['lines']), ('voz', 400, 1000, ['Baixando a voz…']))
                download.finish()
            self.assertEqual(gui.running_downloads(baixados.PLACE), [])
            text = saved.read_text()
            self.assertTrue(text.startswith('--write Aplicativos\nOperação: Baixar vozes do Ultron\nResultado: concluída\n'))
            path = Path(temporary) / 'Aplicativos/a.log'; path.parent.mkdir(); path.write_text(text.partition('\n')[2])
            record = gui.read_record(path)
            self.assertEqual(gui.record_kind(record['title'], 'Aplicativos'), 'Downloads')
            self.assertEqual(gui.explain(record, Path(temporary))[1][0]['heading'], 'O download')

    def test_a_command_is_measured_by_what_it_leaves_in_the_folder(self):
        with tempfile.TemporaryDirectory() as temporary:
            download = baixados.Download('x', 'X', 4_000_000, publish=False); download.step('', 4_000_000)
            script = f"import time; open({temporary + '/a'!r}, 'wb').write(bytes(4_000_000)); time.sleep(1.3); print('ok')"
            result = download.run([sys.executable, '-c', script], [temporary])
            self.assertEqual((result.returncode, result.stdout), (0, 'ok\n'))
            self.assertGreaterEqual(download.done, 3_900_000)


if __name__ == '__main__': unittest.main()
