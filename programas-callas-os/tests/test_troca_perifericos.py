"""Callas OS: Callas Periféricos no lugar do Callas Baterias e do Solaar. Pacotes e sessão simulados."""
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_app_catalog import load
from test_extras import ExtrasCase

ROOT = Path(__file__).resolve().parents[1]
OLD = ('callas-baterias-install.py', 'callas-baterias.tar.gz')


class ProfileTests(ExtrasCase):
    """O que roda como a pessoa, igual nos dois caminhos."""

    def setUp(self):
        super().setUp()
        self.put('PERIPHERALS_PACKAGE', ROOT / 'perifericos/callas-perifericos.tar.gz')
        self.system = self.home / 'sistema'
        self.put('BATTERIES_SYSTEM', tuple(self.system / path.relative_to('/') for path in self.x.BATTERIES_SYSTEM))
        self.put('has_qt', lambda python: True)
        self.commands, self.answers = [], {}
        self.put('query', self.answer)
        self.put('refresh_menu', lambda: None)
        patcher = patch.object(self.x.time, 'sleep')
        patcher.start()
        self.addCleanup(patcher.stop)
        self.launcher = str(self.x.PERIPHERALS / 'callas-perifericos')
        self.applet = self.x.DATA / 'plasma/plasmoids' / self.x.BATTERIES_APPLET

    def answer(self, argv, **options):
        argv = [str(item) for item in argv]
        self.commands.append(argv)
        if argv[1:] == ['--iniciar-sozinho']:
            self.x.write(self.x.AUTOSTART / 'callas-perifericos.desktop', 'novo')
        reply = self.answers.get(argv[0], '')
        if isinstance(reply, Exception):
            raise reply
        return reply

    def old_programs(self, hidden=False):
        for path in (self.x.UNITS / 'callas-baterias.service', self.x.APPLICATIONS / 'callas-baterias.desktop',
                     self.home / '.local/bin/callas-baterias', self.applet / 'metadata.json'):
            self.x.write(path, 'x')
        self.x.write(self.x.AUTOSTART / 'callas-baterias.desktop', '[Desktop Entry]\nHidden=true\n' if hidden else 'x')
        self.x.write(self.x.AUTOSTART / 'solaar.desktop', '[Desktop Entry]\nExec=solaar --window=hide\n')
        self.x.write(self.x.PANEL, 'plugin=' + self.x.BATTERIES_APPLET)

    def leftovers(self):
        return sorted(str(path.relative_to(self.home)) for path in self.home.rglob('*baterias*'))

    def test_update_with_plasma_open_swaps_everything_and_opens_the_new_icon(self):
        self.old_programs()
        self.x.PANEL.unlink()  # o Plasma aberto demora a gravar o arquivo: vale o que ele responde
        self.answers = {'qdbus6': '0', 'systemctl': 'WAYLAND_DISPLAY=wayland-0\n'}
        self.x.provision_peripherals(True)
        self.assertTrue(any('w.remove();' in argv[-1] for argv in self.commands if argv[0] == 'qdbus6'))
        self.assertTrue(self.x.peripherals_version())
        self.assertEqual(self.leftovers(), [])
        self.assertFalse((self.x.AUTOSTART / 'solaar.desktop').exists())
        self.assertTrue((self.x.AUTOSTART / 'callas-perifericos.desktop').is_file())
        self.assertIn(['systemd-run', '--user', '--collect', '--quiet', '--property=KillMode=process', self.launcher, '--bandeja'], self.commands)
        installed = self.commands.index([self.launcher, '--iniciar-sozinho'])
        stopped = next(i for i, argv in enumerate(self.commands) if argv[:3] == ['systemctl', '--user', 'disable'])
        self.assertLess(installed, stopped)  # o novo está pronto antes de o antigo sair

    def test_clean_installation_has_no_session_and_waits_for_the_first_login(self):
        self.answers = {'qdbus6': RuntimeError('sem sessão')}
        self.x.provision_peripherals(False)
        self.assertTrue((self.x.AUTOSTART / 'callas-perifericos.desktop').is_file())
        self.assertFalse(any(argv[0] in ('systemd-run', 'pkill') for argv in self.commands))
        self.assertFalse(self.x.PANEL_LATER.exists())

    def test_closed_or_locked_panel_is_finished_at_the_next_login(self):
        for reply in (RuntimeError('sem Plasma'), '1'):
            with self.subTest(reply=reply):
                self.old_programs()
                self.answers = {'qdbus6': reply}
                self.x.provision_peripherals(False)
                self.assertTrue(self.applet.is_dir())
                self.assertIn('--limpar-painel', self.x.PANEL_LATER.read_text())
        self.answers = {'qdbus6': '0'}
        self.x.main(['--limpar-painel'])
        self.assertFalse(self.applet.exists() or self.x.PANEL_LATER.exists())

    def test_same_version_already_open_is_left_alone(self):
        self.x.provision_peripherals(False)
        self.commands.clear()
        self.answers = {'systemctl': 'DISPLAY=:0\n', 'pgrep': '123\n'}
        self.x.provision_peripherals(False)
        self.assertFalse(any('--sair' in argv or argv[0] == 'systemd-run' for argv in self.commands))
        # Uma versão diferente é trocada e reaberta.
        (self.x.PERIPHERALS / 'app/callas_perifericos/app.py').write_text('antigo')
        self.x.provision_peripherals(False)
        self.assertIn([self.launcher, '--sair'], self.commands)
        self.assertTrue(any(argv[0] == 'systemd-run' for argv in self.commands))
        # Fechado, recebe a versão nova e continua fechado, mesmo abrindo com o sistema.
        self.commands.clear()
        self.answers.pop('pgrep')
        (self.x.PERIPHERALS / 'app/callas_perifericos/app.py').write_text('antigo')
        self.x.provision_peripherals(False)
        self.assertTrue(self.x.peripherals_current() and (self.x.AUTOSTART / 'callas-perifericos.desktop').is_file())
        self.assertFalse(any(argv[0] == 'systemd-run' for argv in self.commands))

    def test_choices_of_the_person_are_kept(self):
        self.old_programs(hidden=True)  # tinha desligado o ícone antigo
        self.answers = {'qdbus6': '0', 'systemctl': 'DISPLAY=:0\n'}
        self.x.write(self.x.AUTOSTART / 'solaar.desktop', '[Desktop Entry]\nExec=/meu/solaar\n')
        self.x.provision_peripherals(True)
        self.assertTrue(self.x.peripherals_version())
        self.assertFalse((self.x.AUTOSTART / 'callas-perifericos.desktop').exists())
        self.assertFalse(any(argv[0] == 'systemd-run' for argv in self.commands))
        self.assertTrue((self.x.AUTOSTART / 'solaar.desktop').is_file())
        # Removido pela Central: o Update não traz de volta, e instalar de novo desfaz essa escolha.
        self.x.PERIPHERALS_RULE = self.home / 'regra'
        self.put('QUIRKS', self.home / 'quirks')
        self.x.remove_peripherals()
        self.x.provision_peripherals(False)
        self.assertFalse(self.x.PERIPHERALS.exists())
        with patch.object(self.x, 'root'), patch.object(self.x.subprocess, 'Popen'):
            self.x.install_peripherals({'family': 'arch', 'native': True})
        self.assertFalse(self.x.PERIPHERALS_REFUSED.exists())

    def test_failure_keeps_the_old_programs(self):
        self.old_programs()
        before = self.leftovers()
        self.put('has_qt', lambda python: False)
        with self.assertRaises(RuntimeError):
            self.x.provision_peripherals(True)
        self.assertEqual(self.leftovers(), before)

    def test_copies_kept_by_the_app_do_not_bring_a_removed_program_back(self):
        copies = self.x.STATE.parent / 'callas-perifericos/antigos'
        for name in ('callas-baterias.desktop', 'solaar.desktop'):
            self.x.write(copies / name, 'x')
        self.x.write(copies / 'desligados', 'callas-baterias.desktop\nsolaar.desktop')
        self.x.provision_peripherals(False)
        self.assertEqual((copies / 'desligados').read_text(), 'solaar.desktop')
        self.x.write(self.x.AUTOSTART / 'solaar.desktop', 'Name=Substituído pelo Callas Periféricos')
        self.x.provision_peripherals(True)
        self.assertEqual(list(copies.iterdir()), [])


class SystemTests(ExtrasCase):
    """A parte administrativa: só apaga o antigo depois de o novo estar instalado."""

    def setUp(self):
        super().setUp()
        root = self.home / 'raiz'
        for name in ('BATTERIES_SYSTEM', 'SOLAAR_SYSTEM'):
            self.put(name, tuple(root / path.relative_to('/') for path in getattr(self.x, name)))
        self.put('SOLAAR_RULE', root / 'solaar.rules')
        self.put('PERIPHERALS_RULE', root / 'perifericos.rules')
        self.put('QUIRKS', root / 'local-overrides.quirks')
        for path in (*self.x.BATTERIES_SYSTEM[2:], *self.x.SOLAAR_SYSTEM, self.x.SOLAAR_RULE,
                     self.x.BATTERIES_SYSTEM[0] / 'a', self.x.BATTERIES_SYSTEM[1] / 'b'):
            self.x.write(path, 'x')
        self.put('has_qt', lambda python: True)
        self.put('query', lambda argv, **options: '')
        self.put('solaar_leaving', lambda: True)
        self.put('VENTOY_AUR', self.home / 'opt/ventoy')
        self.people = [SimpleNamespace(pw_name=name, pw_uid=uid, pw_dir=str(self.home / name))
                       for name, uid in (('fulano', 1000), ('outra', 1001), ('servico', 1002), ('root', 0))]
        self.x.write(self.home / 'outra/.config' / self.x.PANEL.name, 'x')
        self.calls, self.fails = [], ()
        accounts = {item.pw_name: item for item in self.people}
        for target, name, value in ((self.x.pwd, 'getpwall', lambda: self.people),
                                    (self.x.pwd, 'getpwnam', accounts.__getitem__),
                                    (self.x.subprocess, 'run', self.run_command)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_command(self, argv, **options):
        self.calls.append(argv)
        if argv[0] == 'runuser':
            if argv[2] in self.fails:
                return subprocess.CompletedProcess(argv, 1)
            (self.home / argv[2] / '.local/share/callas-perifericos/app').mkdir(parents=True, exist_ok=True)
        return subprocess.CompletedProcess(argv, 0)

    def everything(self):
        return (*self.x.BATTERIES_SYSTEM, *self.x.SOLAAR_SYSTEM, self.x.SOLAAR_RULE)

    def test_all_old_files_leave_after_every_profile_is_ready(self):
        self.x.root_callas_os('fulano')
        self.assertEqual([path for path in self.everything() if path.exists()], [])
        self.assertEqual(self.x.PERIPHERALS_RULE.read_text(), self.x.PERIPHERALS_RULES)
        self.assertEqual(self.x.QUIRKS.read_text(), self.x.QUIRKS_BLOCK)
        self.assertEqual([argv[2] for argv in self.calls if argv[0] == 'runuser'], ['fulano', 'outra'])
        self.assertTrue(all(argv[-2:] == ['--callas-os', 'sem-solaar'] for argv in self.calls if argv[0] == 'runuser'))
        self.calls.clear()
        self.x.root_callas_os('fulano')  # repetir não falha

    def test_update_repairs_a_ventoy_that_was_already_installed(self):
        self.x.write(self.x.VENTOY_AUR / 'tool/x86_64/Ventoy2Disk.gtk3', 'x', 0o755)
        self.x.root_callas_os('fulano')
        self.assertEqual((self.x.VENTOY_AUR / 'ventoy_gui_type').read_text(), 'gtk3\n')

    def test_failure_of_the_person_keeps_the_system_as_it_was(self):
        self.fails = ('fulano',)
        with self.assertRaises(RuntimeError):
            self.x.root_callas_os('fulano')
        self.assertTrue(all(path.exists() for path in self.everything()))
        self.assertFalse(self.x.PERIPHERALS_RULE.exists())

    def test_flatpak_solaar_keeps_its_rule(self):
        (self.home / 'fulano/.local/share/flatpak/app' / self.x.SOLAAR_FLATPAK).mkdir(parents=True)
        self.x.root_callas_os('fulano')
        self.assertTrue(self.x.SOLAAR_RULE.is_file())


class DeliveryTests(unittest.TestCase):
    def test_both_paths_run_the_same_swap_after_the_central_is_in_place(self):
        source = (ROOT / 'atualizador/callas-security.sh').read_text()
        block = source.split('  # Same graphical updater for clean installation and option 5; updates are manual.\n')[1]
        block = block.split('  # CALLAS_GLASS_BEGIN\n')[0]
        for mode in ('--installation', '--config-update'):
            result = subprocess.run(['bash', '-c', 'set -eu\nstage=/verificado\nusuario=fixture\n'
                                     'python(){ printf "%s\\n" "$*"; }\n' + block, 'teste', 'fixture', mode],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.splitlines(), [
                '/verificado/callas-update-gui-install.py --install-system fixture --gui /verificado/callas-update-gui.py',
                '/usr/local/lib/callas-update/callas-extras.py --root-callas-os fixture'])

    def test_clean_installation_brings_neither_of_the_old_programs(self):
        installer = (ROOT.parent / 'instalar-arch.sh').read_text()
        packages = installer.split('CALLAS_BASE_PACKAGES=(\n', 1)[1].split('\n)\n', 1)[0].split()
        self.assertNotIn('solaar', packages)
        self.assertIn('pyside6', packages)
        self.assertNotIn('59-callas-logitech-hidraw', installer)
        self.assertIn((ROOT / 'sessao/callas-inicio-kde.sh').read_text(), installer)
        self.assertNotIn('--window=hide', installer)

    def test_solaar_leaves_once_and_can_be_installed_again(self):
        apps = load()
        entries = [entry for entry in apps.catalog() if entry['phase'] == 'apps']
        solaar = [entry for entry in entries if entry['name'] == 'solaar']
        self.assertEqual(solaar, [{'name': 'solaar', 'source': 'repo', 'state': 'absent', 'phase': 'apps', 'once': True}])
        installed = {'native': {'solaar': '1'}, 'flatpak': {}}
        with patch.object(apps, 'removed_choices', return_value=set()):
            self.assertEqual([item['action'] for item in apps.plan(solaar, installed, [])], ['remove'])
            self.assertEqual(apps.plan(solaar, installed, entries), [])
            self.assertEqual(apps.plan(solaar, {'native': {}, 'flatpak': {}}, []), [])
        for wrong in ({'once': False}, {'state': 'present'}):
            with self.assertRaises(ValueError):
                apps.validate({'schema': 1, 'applications': [dict(solaar[0], **wrong)]})

    def test_files_older_updaters_ask_for_still_exist(self):
        """O atualizador instalado baixa a própria lista antes de conhecer a nova: um caminho a menos o trava."""
        history = json.loads((ROOT / 'tests/fixtures/historical-release-files.json').read_text())
        self.assertIn('3.60.0', [item['version'] for item in history])
        for item in history:
            self.assertEqual([name for name in item['files'] if not (ROOT.parent / name).is_file()], [], item['version'])
        for name in OLD:
            self.assertTrue((ROOT / 'baterias' / name).is_file())


if __name__ == '__main__':
    unittest.main()
