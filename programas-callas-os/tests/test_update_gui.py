import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import subprocess
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), ROOT / 'atualizador' / (name + '.py'))
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
# Never read or change the choices saved by the person running the tests.
STATE = tempfile.TemporaryDirectory()
os.environ['XDG_STATE_HOME'] = STATE.name
gui = load('callas-update-gui')
installer = load('callas-update-gui-install')
gui.logs_folder = lambda: Path(STATE.name) / 'logs'  # Not the Documents of this person.
from PySide6.QtWidgets import QApplication
APP = QApplication.instance() or QApplication([])

class UpdaterGuiTests(unittest.TestCase):
    def test_storage_reading_uses_the_writable_place_on_atomic_systems(self):
        for atomic, place in ((True, '/var'), (False, '/')):
            with self.subTest(atomic=atomic), patch.object(gui.Path, 'exists', return_value=atomic):
                self.assertEqual(gui.storage_place(), place)

    def test_computer_readings_come_from_what_linux_reports(self):
        for model, name in (('AMD Ryzen 7 5700X 8-Core Processor', 'Ryzen 7 5700X'),
                            ('Intel(R) Core(TM) i7-9700K CPU @ 3.60GHz', 'Core i7-9700K'),
                            ('12th Gen Intel(R) Core(TM) i5-12400F', 'Core i5-12400F'),
                            ('AMD Ryzen 5 5600G with Radeon Graphics', 'Ryzen 5 5600G')):
            self.assertEqual(gui.processor_name(f'model name\t: {model}\n'), name)
        self.assertEqual(gui.processor_name(''), 'Processador')
        self.assertEqual(gui.processor_ticks('cpu  10 0 10 70 10 0 0 0 0 0\ncpu0 1'), (20, 100))
        listing = ('07:00.0 "VGA compatible controller" "NVIDIA Corporation" "GA106 [GeForce RTX 3060 Lite Hash Rate]" -ra1\n'
                   '08:00.0 "VGA compatible controller" "AMD" "Navi 23 [Radeon RX 6600/6600 XT/6600M]" -rc7\n')
        self.assertEqual(gui.graphics_name(listing, '0000:07:00.0', 'NVIDIA'), 'GeForce RTX 3060')
        self.assertEqual(gui.graphics_name(listing, '0000:08:00.0', 'AMD'), 'Radeon RX 6600/6600 XT/6600M')
        self.assertEqual(gui.graphics_name('', '0000:08:00.0', 'AMD'), 'AMD')
        for release, label in (('7.3.9-ogc1.1.fc45.x86_64', '7.3.9'), ('7.4.2-arch1-1', '7.4.2'),
                               ('7.1.30-1-lts', '7.1.30 LTS'), ('7.4.2-2-cachyos', '7.4.2 CachyOS')):
            self.assertEqual(gui.kernel_label(release), label)

    def test_a_computer_without_sensors_or_known_card_still_opens(self):
        with patch.object(gui, 'graphics_card', return_value=(None, None)), \
                patch.object(gui, 'processor_temperature', return_value=None), \
                patch.object(gui.shutil, 'which', return_value=None):
            window = gui.Window()
        self.assertEqual(window.meters['graphics'].value.text(), 'Básico')
        self.assertNotIn('NVIDIA', window.fact_widgets)
        window.deleteLater()

    def test_graphics_vendor_detection_uses_pci_class_and_handles_hybrid(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for index, (vendor, pci_class) in enumerate((
                ('0x1002', '0x030000'), ('0x8086', '0x038000'), ('0x10de', '0x040300'),
            )):
                card = root / str(index)
                card.mkdir()
                (card / 'vendor').write_text(vendor)
                (card / 'class').write_text(pci_class)
            self.assertEqual(gui.graphics_vendors(root), ('AMD', 'Intel'))

    def test_graphics_buttons_open_each_detected_vendor_page(self):
        for vendor, page in (('AMD', gui.AmdDialog), ('Intel', gui.IntelDialog), ('NVIDIA', gui.NvidiaDialog)):
            with patch.object(gui, 'graphics_vendors', return_value=(vendor,)), patch.object(
                gui.Window, 'open_page',
            ) as open_page:
                window = gui.Window()
                button = next(button for button in window.buttons if button.text() == f'Driver {vendor}')
                button.click()
                self.assertIs(open_page.call_args.args[0], page)
                window.close()

    def test_single_shared_vulkan_manifest_is_enough_for_multilib(self):
        manifest = '/usr/share/vulkan/icd.d/radeon_icd.json'
        inventory = ('vulkan-radeon ' + manifest + '\n'
                     'lib32-vulkan-radeon /usr/lib32/libvulkan_radeon.so\n')
        with patch.object(gui.subprocess, 'check_output', return_value=inventory), patch.object(
            Path, 'is_file', return_value=True,
        ):
            dialog = gui.AmdDialog()
            self.assertEqual(dialog.manifests, [manifest])
            self.assertEqual(dialog.apply.text(), 'Copiar opção para Steam')
            dialog.choose()
            self.assertEqual(QApplication.clipboard().text(), 'VK_DRIVER_FILES=' + manifest + ' %command%')

    def test_graphics_package_actions_have_explicit_arguments(self):
        self.assertEqual(gui.action_command('graphics:radv'),
                         ['/usr/local/libexec/callas-native', '--graphics', 'radv'])
        with self.assertRaises(ValueError):
            gui.action_command('graphics:linux')

    def test_kernel_selector_confirms_explicit_rollback(self):
        with patch.object(gui.QTimer, 'singleShot'):
            dialog = gui.KernelDialog()
        dialog.current = '7.3.5.arch1-1'
        dialog.controller = Mock()
        dialog.versions.setEditText('7.2.15.arch1-1')
        self.assertTrue(dialog.apply.isEnabled())
        dialog.choose()
        confirmation = dialog.controller.confirm_action.call_args.args
        self.assertIn('Callas OS Linux', confirmation[1])
        confirmation[2]()
        dialog.controller.start.assert_called_once_with('kernel:7.2.15.arch1-1', True)
        self.assertEqual(gui.action_command('kernel:7.2.15.arch1-1'),
                         [gui.KERNEL_POLICY, '--kernel-select', '7.2.15.arch1-1'])

    def test_kernel_refresh_keeps_selection_and_gates_eac_default(self):
        with patch.object(gui.QTimer, 'singleShot'):
            dialog = gui.KernelDialog()
        dialog.render_catalog({'running': '7.3-arch', 'installed': '7.3-1', 'lts': '6.18-1',
                               'versions': ['7.3-1', '7.2-1'], 'eac': '7.3-1', 'eac_diagnostic': True,
                               'eac_packages': True, 'secure_boot': 'ativo', 'tpm2': 'ativo'}, False)
        dialog.versions.setEditText('7.2-1')
        dialog.render_catalog({'versions': ['7.3-1', '7.2-1'], 'error': 'Sem rede'}, True)
        self.assertEqual(dialog.versions.currentText(), '7.2-1')
        self.assertIn('6.18-1', dialog.lts.text())
        self.assertTrue(dialog.eac_once.isEnabled())
        self.assertFalse(dialog.eac_default.isEnabled())
        dialog.state['running'] = '7.3-cachyos-eac'
        dialog.update_button()
        self.assertTrue(dialog.eac_default.isEnabled())
        self.assertEqual(gui.action_command('boot-profile:eac-default'),
                         ['/usr/local/libexec/callas-secure-boot', '--boot-profile', 'eac-default'])

    def test_cachyos_selection_offers_eac_without_forcing_it(self):
        with patch.object(gui.QTimer, 'singleShot'):
            dialog = gui.KernelDialog()
        dialog.controller = Mock()
        dialog.render_catalog({'installed': '7.3-1', 'running': '7.3-arch',
                               'secure_boot': 'desativado', 'tpm2': 'ativo'}, False)
        for choice, expected in ((gui.QMessageBox.Yes, 'cachyos-install:with-eac'),
                                 (gui.QMessageBox.No, 'cachyos-install:standard'),
                                 (gui.QMessageBox.Cancel, None)):
            with self.subTest(choice=choice), patch.object(gui.QMessageBox, 'exec', return_value=choice):
                dialog.controller.reset_mock()
                dialog.cachyos_select.click()
                if expected:
                    dialog.controller.start.assert_called_once_with(expected, True)
                else:
                    dialog.controller.start.assert_not_called()
        self.assertTrue(dialog.eac_install.isEnabled())
        dialog.eac_install.click()
        confirmation = dialog.controller.confirm_action.call_args.args
        self.assertIn('linux-cachyos-eac', confirmation[1])
        confirmation[2]()
        dialog.controller.start.assert_called_once_with('cachyos-install:eac', True)

    def test_fortnite_setup_explains_the_firmware_steps_and_confirms(self):
        with patch.object(gui.QTimer, 'singleShot'):
            dialog = gui.KernelDialog()
        dialog.controller = Mock()
        self.assertFalse(dialog.eac_setup.isEnabled())
        dialog.render_catalog({'secure_boot': 'desativado', 'eac_setup': 'Falta ativar o Secure Boot na BIOS.'}, False)
        self.assertEqual(dialog.eac_status.text(), 'Falta ativar o Secure Boot na BIOS.')
        dialog.eac_setup.click()
        confirmation = dialog.controller.confirm_action.call_args.args
        self.assertIn('limpe as chaves', confirmation[1])
        dialog.controller.start.assert_not_called()
        confirmation[2]()
        dialog.controller.start.assert_called_once_with('eac-setup', True)
        dialog.render_catalog({'secure_boot': 'desativado',
                               'firmware_steps': ['Mude OS Type para Windows UEFI Mode.', 'Salve e saia.']}, False)
        dialog.setup_eac()
        self.assertIn('1. Mude OS Type para Windows UEFI Mode.\n2. Salve e saia.',
                      dialog.controller.confirm_action.call_args.args[1])
        self.assertEqual(gui.action_command('eac-setup'),
                         ['/usr/local/libexec/callas-secure-boot', '--setup-eac'])
        dialog.render_catalog({'eac_default': True}, False)
        self.assertTrue(dialog.eac_setup.isHidden())

    def test_secure_boot_prepare_requires_uefi_status_and_confirmation(self):
        with patch.object(gui.QTimer, 'singleShot'):
            dialog = gui.KernelDialog()
        dialog.controller = Mock()
        self.assertFalse(dialog.secure_boot_prepare.isEnabled())
        dialog.render_catalog({'secure_boot': 'desativado'}, False)
        dialog.secure_boot_prepare.click()
        confirmation = dialog.controller.confirm_action.call_args.args
        self.assertIn('certificado', confirmation[1])
        dialog.controller.start.assert_not_called()
        confirmation[2]()
        dialog.controller.start.assert_called_once_with('secure-boot-prepare', True)
        self.assertEqual(gui.action_command('secure-boot-prepare'),
                         ['/usr/local/libexec/callas-secure-boot', '--prepare'])

    def test_cachyos_actions_route_only_to_named_profiles(self):
        for profile in ('standard', 'with-eac', 'eac'):
            self.assertEqual(gui.action_command('cachyos-install:' + profile),
                             ['/usr/local/libexec/callas-secure-boot', '--install-cachyos', profile])
        for profile in ('cachyos-once', 'cachyos-default'):
            self.assertEqual(gui.action_command('boot-profile:' + profile),
                             ['/usr/local/libexec/callas-secure-boot', '--boot-profile', profile])
        with self.assertRaises(ValueError):
            gui.action_command('cachyos-install:other')

    def test_installed_cachyos_offers_boot_before_promoting_default(self):
        with patch.object(gui.QTimer, 'singleShot'):
            dialog = gui.KernelDialog()
        dialog.controller = Mock()
        state = {'installed': '7.3-1', 'eac': '7.3-1', 'eac_packages': True,
                 'eac_diagnostic': True, 'cachyos': '7.3-1', 'cachyos_ready': True,
                 'secure_boot': 'ativo', 'tpm2': 'ativo', 'running': '7.3-arch'}
        dialog.render_catalog(state, False)
        self.assertTrue(dialog.cachyos_select.isEnabled())
        self.assertFalse(dialog.cachyos_default.isEnabled())
        dialog.cachyos_select.click()
        confirmation = dialog.controller.confirm_action.call_args.args
        confirmation[2]()
        dialog.controller.start.assert_called_once_with('boot-profile:cachyos-once', True)
        dialog.render_catalog({**state, 'running': '7.3.0-1-cachyos'}, False)
        self.assertTrue(dialog.cachyos_default.isEnabled())
        dialog.render_catalog({**state, 'cachyos_default': True}, False)
        self.assertFalse(dialog.arch_default.isHidden())

    def monitors(self, text, portable=False):
        with patch.object(gui.MonitorDialog, 'detect'), patch.object(gui, 'PORTABLE', portable), \
                patch.object(gui, 'EXTRAS_HELPER', ROOT / 'central/callas-extras.py'), patch.object(gui, 'remember', lambda choice, _key, default=False: choice.setChecked(default)):
            dialog = gui.MonitorDialog()
        self.addCleanup(dialog.deleteLater)
        dialog.detected(0, text, '')
        return dialog

    def test_monitors_are_drawn_as_on_the_desk_and_confirmed_below(self):
        dialog = self.monitors(json.dumps([
            {'name': 'DP-1', 'priority': 1, 'pos': {'x': 1920, 'y': 0}, 'size': {'width': 1920, 'height': 1080}},
            {'name': 'HDMI-1', 'priority': 2, 'pos': {'x': 0, 'y': 0}, 'size': {'width': 1920, 'height': 1080}},
            {'name': 'DP-2', 'priority': 3, 'pos': {'x': 3840, 'y': 0}, 'size': {'width': 1920, 'height': 1080}, 'rotation': 2}]))
        for size in ((680, 520), (894, 786), (1890, 1000)):
            dialog.resize(*size); dialog.show(); APP.processEvents()
            left, main, tall = dialog.map.tiles
            self.assertEqual([left.name, main.name, tall.name], ['HDMI-1', 'DP-1', 'DP-2'])
            self.assertLess(left.geometry().right(), main.x()); self.assertLess(main.geometry().right(), tall.x())
            self.assertGreater(tall.height(), tall.width())
            for tile in dialog.map.tiles: self.assertTrue(dialog.map.rect().contains(tile.geometry()))
            self.assertLess(dialog.map.mapTo(dialog, dialog.map.rect().bottomLeft()).y(),
                            dialog.accept_button.mapTo(dialog, dialog.accept_button.rect().topLeft()).y())
            # Normal size, never a wide bar.
            self.assertLess(dialog.accept_button.width(), 260)
        dialog.close()

    def test_mirrored_monitors_do_not_cover_each_other(self):
        dialog = self.monitors('[{"name":"DP-1","priority":1},{"name":"HDMI-1","priority":2}]')
        dialog.resize(894, 786); dialog.show(); APP.processEvents()
        self.assertFalse(dialog.map.tiles[0].geometry().intersects(dialog.map.tiles[1].geometry()))
        dialog.close()

    def test_real_progress_and_unknown_totals(self):
        self.assertEqual(gui.progress_state('downloading package 45%'), ('Baixando atualizações', 45))
        self.assertEqual(gui.progress_state('installing package'), ('Instalando atualizações', None))
        self.assertEqual(gui.progress_state('==> Kernels padrão/LTS, DKMS e boot'), ('Kernels padrão/LTS, DKMS e boot', None))
        self.assertIsNone(gui.progress_state('pacote com versão 2026')[1])

    def test_reboot_only_on_change_or_marker(self):
        self.assertFalse(gui.reboot_needed({'linux': '1'}, {'linux': '1'}))
        self.assertTrue(gui.reboot_needed({'linux': '1'}, {'linux': '2'}))
        self.assertFalse(gui.reboot_needed(None, {'linux': '2'}))
        self.assertTrue(gui.reboot_needed(None, None, True))

    def test_all_actions_are_explicit_without_shell_interpolation(self):
        with self.assertRaises(ValueError): gui.action_command('discord')
        self.assertEqual(gui.action_command('callas'), ['/usr/local/libexec/callas-release'])
        with self.assertRaises(ValueError): gui.action_command('sistema; reboot')

    def test_deployment_replaces_same_id_and_documents_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp) / 'prefix with spaces'; home = Path(tmp) / 'home'
            old_umask = os.umask(0o077)
            self.addCleanup(os.umask, old_umask)
            entry, target = installer.deploy(ROOT / 'atualizador/callas-update-gui.py', prefix)
            installer.configure_user(home, entry, target)
            installer.configure_user(home, entry, target)
            self.assertEqual(len(list((home / '.local/share/applications').glob('*.desktop'))), 1)
            self.assertIn(b'Terminal=false', entry)
            self.assertEqual(target.parent.stat().st_mode & 0o777, 0o755)
            self.assertEqual((home / 'Documentos/Callas OS/Atualizador do sistema.desktop').read_bytes(), entry)
            self.assertIn(str(target), (home / 'Documentos/Callas OS/atualizador-do-sistema.sh').read_text())
            self.assertEqual((target.parent / 'callas-update-askpass').stat().st_mode & 0o777, 0o755)

    def test_every_copy_of_the_central_icon_is_the_same(self):
        spec = importlib.util.spec_from_file_location('glass_art', ROOT / 'temas/glass-art.py')
        art = importlib.util.module_from_spec(spec); spec.loader.exec_module(art)
        self.assertEqual(load('callas-update-gui-install').ICON.encode(), art.central())

    def test_redeploy_keeps_the_current_central_icon(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            target = home / '.local/lib/callas-update/callas-update-gui.py'
            entry = installer.desktop(target)
            installer.configure_user(home, entry, target)
            shortcut = home / '.local/share/applications' / installer.ID
            tinted = b'Icon=/usr/local/share/icons/Callas-sunset/scalable/apps/callas-update.svg'
            shortcut.write_bytes(entry.replace(b'Icon=callas-update', tinted))
            changed = entry.replace(b'Atualiza\xc3\xa7\xc3\xb5es', b'Manutencao')
            installer.configure_user(home, changed, target)
            self.assertEqual(shortcut.read_bytes(), changed.replace(b'Icon=callas-update', tinted))

    def test_monitor_click_only_selects_and_the_page_confirms(self):
        dialog = self.monitors('[{"name":"DP-1","priority":1,"size":{"width":1920,"height":1080}},'
                               '{"name":"HDMI-A-1","priority":2},{"name":"DP-3","priority":3}]')
        self.assertEqual(len(dialog.map.tiles), 3)
        self.assertIn('Principal', dialog.map.tiles[0].text())
        # The main one can be applied again: it no longer needs a trip to the other screen.
        self.assertEqual((dialog.accept_button.text(), dialog.accept_button.isHidden()), ('Aplicar de novo', False))
        with patch.object(gui.QMessageBox, 'exec', side_effect=AssertionError('no second window')), \
                patch.object(gui.QMessageBox, 'question', side_effect=AssertionError('no second window')), \
                patch.object(dialog, 'execute') as execute:
            dialog.accept_button.click()
            self.assertEqual(execute.call_args.args[0][:2], ['--set-primary', 'DP-1'])
            execute.reset_mock()
            dialog.map.tiles[2].click()
            execute.assert_not_called()
            self.assertEqual(dialog.accept_button.text(), 'Definir como principal')
            dialog.accept_button.click()
            args = execute.call_args.args[0]
        self.assertEqual(args[:2], ['--set-primary', 'DP-3'])
        self.assertIn('--gui-auth', args); self.assertIn('HDMI-A-1', args[3])
        self.assertEqual(args[5:], ['--com-painel', '--com-overlays', '--com-login'])
        dialog.close()

    def two_screens(self, first='1', second='1'):
        size = {'width': 1920, 'height': 1080}
        modes = [dict(id=str(i), size=size, refreshRate=rate) for i, rate in enumerate((60, 59.94, 120, 179.998), 1)]
        modes.append(dict(id='9', size={'width': 1280, 'height': 720}, refreshRate=240))
        return json.dumps([dict(name=name, priority=i, size=size, pos={'x': 1920 * (i - 1), 'y': 0}, currentModeId=mode, modes=modes)
                           for i, (name, mode) in enumerate((('DP-3', first), ('HDMI-1', second)), 1)])

    def rate_dialog(self):
        with patch.object(gui, 'EXTRAS_HELPER', ROOT / 'central/callas-extras.py'):
            dialog = self.monitors('[]')
            dialog.detected(0, self.two_screens(), '')
        return dialog

    def pick(self, tile, text):
        tile.hertz.setCurrentIndex(tile.hertz.findText(text)); tile.hertz.activated.emit(tile.hertz.currentIndex())

    def test_rates_of_both_screens_need_one_click(self):
        dialog = self.rate_dialog()
        one, two = dialog.map.tiles
        self.assertEqual([one.hertz.itemText(i) for i in range(one.hertz.count())], ['180 Hz', '120 Hz', '60 Hz'])
        self.assertIn('aceita até 180 Hz', dialog.message.text())
        with patch.object(gui, 'EXTRAS_HELPER', ROOT / 'central/callas-extras.py'), patch.object(dialog, 'execute') as execute:
            self.pick(one, '180 Hz'); self.pick(two, '120 Hz')
            execute.assert_not_called()
            self.assertEqual(dialog.accept_button.text(), 'Aplicar Hz')
            dialog.accept_button.click()
            args, done, helper = execute.call_args.args
            self.assertEqual((args[0], json.loads(args[1]), helper), ('--hz', {'DP-3': 179.998, 'HDMI-1': 120}, gui.EXTRAS_HELPER))
            done(0, '', '')
            self.assertEqual(execute.call_args.args[0], ['--list-json'])
            execute.call_args.args[1](0, self.two_screens('4', '3'), '')
            self.assertIn('DP-3 em 180 Hz, HDMI-1 em 120 Hz', dialog.message.text())
            self.assertFalse(dialog.undo.isHidden())
            dialog.undo.click()
            self.assertEqual(json.loads(execute.call_args.args[0][1]), {'DP-3': 60, 'HDMI-1': 60})
            # The main screen is not touched by a change of rate.
            self.assertFalse(any(call.args[0][0] == '--set-primary' for call in execute.call_args_list))

    def test_rate_and_main_screen_go_in_the_same_click(self):
        dialog = self.rate_dialog()
        with patch.object(dialog, 'execute') as execute:
            dialog.map.tiles[1].click(); self.pick(dialog.map.tiles[0], '180 Hz')
            self.assertEqual(dialog.accept_button.text(), 'Aplicar tudo')
            dialog.accept_button.click()
            execute.call_args.args[1](0, '', '')
            self.assertEqual(execute.call_args.args[0][:2], ['--set-primary', 'HDMI-1'])

    def test_refused_rate_is_told_and_stops_there(self):
        dialog = self.rate_dialog()
        with patch.object(dialog, 'execute') as execute:
            dialog.map.tiles[1].click(); self.pick(dialog.map.tiles[0], '180 Hz'); dialog.accept_button.click()
            execute.call_args.args[1](1, '', 'Os Hz não mudaram')
            self.assertEqual(execute.call_args.args[0], ['--list-json'])
            execute.call_args.args[1](0, self.two_screens(), '')
        self.assertEqual(dialog.message.text(), 'Os Hz não mudaram')
        self.assertTrue(dialog.undo.isHidden())

    def test_rate_fits_inside_the_screen_in_every_window_size(self):
        dialog = self.rate_dialog()
        for size in ((680, 520), (894, 786), (1890, 1000)):
            dialog.resize(*size); dialog.show(); APP.processEvents()
            for tile in dialog.map.tiles: self.assertTrue(tile.rect().contains(tile.hertz.geometry()))
        dialog.close()

    def test_monitor_parts_can_be_left_out(self):
        two = '[{"name":"DP-1","priority":1},{"name":"DP-3","priority":2}]'
        for portable, rest in ((False, ['--so-principal']), (True, [])):
            dialog = self.monitors(two, portable)
            self.assertEqual('janelas' in dialog.options, portable)
            for choice in dialog.options.values(): choice.setChecked(False)
            with patch.object(dialog, 'execute') as execute, patch.object(gui, 'PORTABLE', portable):
                dialog.apply('DP-3')
            self.assertEqual(execute.call_args.args[0][5:], rest)
        only = self.monitors('[{"name":"DP-1","priority":1}]')
        self.assertTrue(only.accept_button.isHidden())

    def test_monitor_result_stays_visible_and_can_be_undone(self):
        first = '[{"name":"DP-1","priority":1,"pos":{"x":1920}},{"name":"HDMI-1","priority":2,"pos":{"x":0}}]'
        dialog = self.monitors(first)
        after = first.replace('"priority":1', '"priority":3').replace('"priority":2', '"priority":1')
        answers = {'--set-primary': (0, '', ''), '--list-json': (0, after, '')}
        with patch.object(dialog, 'execute', side_effect=lambda args, callback: callback(*answers[args[0]])) as execute:
            dialog.map.tiles[0].click(); dialog.accept_button.click()
            self.assertIn('Pronto', dialog.message.text())
            self.assertIn('HDMI-1', dialog.chosen_title.text())
            self.assertFalse(dialog.undo.isHidden())
            answers['--list-json'] = 0, first, ''
            dialog.undo.click()
            self.assertEqual([call.args[0][1] for call in execute.call_args_list if call.args[0][0] == '--set-primary'],
                             ['HDMI-1', 'DP-1'])
            answers['--set-primary'] = 1, '', 'Erro: faltou o login'
            dialog.map.tiles[0].click(); dialog.accept_button.click()
            self.assertEqual(dialog.message.text(), 'faltou o login')
        dialog.close()

    def test_monitor_name_comes_from_the_screen(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'card1-DP-3'; folder.mkdir()
            block = b'\0\0\0\xfc\0' + b'LG ULTRA\n'.ljust(13)
            (folder / 'edid').write_bytes(bytes(54) + block + bytes(56))
            self.assertEqual(gui.monitor_model('DP-3', Path(tmp)), 'LG ULTRA')
            self.assertEqual(gui.monitor_model('DP-1', Path(tmp)), '')

    def test_password_window_answers_sudo_without_loading_the_central(self):
        import textwrap
        source = ROOT / 'atualizador/callas-update-gui.py'
        code = textwrap.dedent("""
            import runpy, sys
            from PySide6 import QtWidgets as W
            choice = sys.argv[2]
            sys.argv = [sys.argv[1], '--askpass']
            def answer(dialog):
                field = dialog.findChild(W.QLineEdit)
                field.setText('senha de teste')
                # The password must never be readable on screen, whatever is clicked.
                for button in dialog.findChildren(W.QAbstractButton):
                    assert not button.isCheckable(), button.text()
                assert field.echoMode() == W.QLineEdit.Password
                assert 'senha' not in field.displayText()
                return W.QDialog.Accepted if choice == 'ok' else W.QDialog.Rejected
            W.QDialog.exec = answer
            try: runpy.run_path(sys.argv[0], run_name='__main__')
            finally: assert 'PySide6.QtNetwork' not in sys.modules
            """)
        for choice, status, printed in (('ok', 0, 'senha de teste\n'), ('no', 1, '')):
            result = subprocess.run([gui.sys.executable, '-c', code, str(source), choice], capture_output=True, text=True,
                                    env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'})
            self.assertEqual((result.returncode, result.stdout), (status, printed), result.stderr)

    def test_monitor_empty_and_error_are_visible(self):
        with patch.object(gui.MonitorDialog, 'detect'):
            dialog = gui.MonitorDialog()
        dialog.detected(0, '[]', '')
        self.assertIn('Nenhum monitor', dialog.message.text())
        dialog.detected(1, '', 'Sessão indisponível')
        self.assertEqual(dialog.message.text(), 'Sessão indisponível')
        dialog.close()

    def test_symlink_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'target'; target.write_text('preserve')
            link = Path(tmp) / 'link'; link.symlink_to(target)
            with self.assertRaises(ValueError): installer.atomic(link, b'replace')
            self.assertEqual(target.read_text(), 'preserve')

    def test_real_pty_stream_and_interactive_reply_without_privileges(self):
        window = gui.Window()
        popen = subprocess.Popen
        def safe_process(argv, **kwargs):
            return popen(['/usr/bin/python3', '-u', '-c',
                'import sys; print("installing demo 35%", flush=True); print("Resposta:", flush=True); answer=input(); print("recebido:"+answer, flush=True)'], **kwargs)
        with patch.object(gui, 'action_command', return_value=['/usr/bin/true']), \
             patch.object(gui, 'package_state', return_value={}), \
             patch.object(gui.subprocess, 'Popen', side_effect=safe_process):
            window.start('nativos')
        self.assertFalse(window.bar.isHidden())
        # No button of its own in the first tab, so its page opens.
        self.assertIs(window.pages.currentWidget(), window.activity_page)
        deadline = time.monotonic() + 5
        sent = False
        while window.process is not None and time.monotonic() < deadline:
            APP.processEvents()
            if 'Resposta:' in window.details.toPlainText() and not sent:
                window.response.setText('sim'); window.send_response(); sent = True
            time.sleep(0.01)
        self.assertIsNone(window.process)
        self.assertTrue(window.bar.isHidden())
        self.assertIn('recebido:sim', window.details.toPlainText())
        self.assertEqual(window.stage.text(), 'Concluído com sucesso')
        window.close(); window.deleteLater()

    def test_system_update_offers_reboot_only_after_success_without_package_changes(self):
        class Process:
            def __init__(self, code): self.returncode = code
            def poll(self): return self.returncode
        for action in ('sistema',):
            for code in (0, 1, 2):
                with self.subTest(action=action, code=code):
                    window = gui.Window()
                    self.assertTrue(window.restart_panel.isHidden())
                    master, slave = gui.pty.openpty(); os.close(slave)
                    window.master = master; os.set_blocking(master, False)
                    window.notifier = gui.QSocketNotifier(master, gui.QSocketNotifier.Read, window)
                    window.process = Process(code); window.action = action; window.before = {}
                    with patch.object(gui, 'package_state', return_value={}), \
                         patch.object(gui.Path, 'exists', return_value=False), \
                         patch.object(gui.subprocess, 'run') as reboot:
                        window.poll()
                        self.assertEqual(window.restart_panel.isHidden(), code != 0)
                        self.assertEqual(window.reboot_pending, code == 0)
                        reboot.assert_not_called()
                        if code == 0:
                            from PySide6.QtWidgets import QPushButton
                            buttons = window.restart_panel.findChildren(QPushButton)
                            self.assertEqual([button.text() for button in buttons], ['Reiniciar agora', 'Mais tarde'])
                            self.assertIn('Kernel e drivers não mudaram', window.status.text())
                            buttons[1].click()
                            self.assertTrue(window.restart_panel.isHidden())
                            reboot.assert_not_called()
                            # One click restarts: no second question.
                            reboot.return_value.returncode = 0
                            buttons[0].click()
                            reboot.assert_called_once_with(['/usr/bin/systemctl', 'reboot'], capture_output=True, text=True)
                            self.assertIsNone(window.pending_confirmation)
                    window.close(); window.deleteLater()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_callas_update_reopens_the_central_instead_of_restarting_the_computer(self):
        for changed, packages, reboot, reopen in ((True, {}, False, True), (False, {}, False, False),
                                                  (True, {'linux': '2'}, True, False)):
            with self.subTest(changed=changed, packages=packages):
                window = gui.Window(); window.show()
                master, slave = gui.pty.openpty(); os.close(slave)
                window.master = master; os.set_blocking(master, False)
                window.notifier = gui.QSocketNotifier(master, gui.QSocketNotifier.Read, window)
                window.process = Mock(returncode=0); window.process.poll.return_value = 0
                window.action = 'callas'; window.live_title = 'Callas OS Update'; window.before = {}
                if changed: window.program = b'previous version'
                with patch.object(gui, 'package_state', return_value=packages), \
                     patch.object(gui, 'OS_RELEASE', Path('/nonexistent')), \
                     patch.object(gui.Path, 'exists', return_value=False), \
                     patch.object(window, 'refresh_programs'):
                    window.poll()
                self.assertEqual(window.reboot_pending, reboot)
                self.assertEqual(window.restart_panel.isHidden(), not reboot)
                self.assertFalse(window.notice.isVisible())
                with patch.dict(os.environ):
                    for _ in range(5): gui.QApplication.processEvents()
                self.assertEqual(window.relaunch, reopen)
                if reopen: self.assertIn('Não é preciso reiniciar', window.status.text())
                window.close(); window.deleteLater()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_restart_reason_names_what_changed(self):
        self.assertIn('linux, mesa', gui.reboot_reason({'linux': '1', 'mesa': '1', 'systemd': '1'},
                                                       {'linux': '2', 'mesa': '2', 'systemd': '1'}))
        self.assertIn('não mudaram', gui.reboot_reason({'linux': '1'}, {'linux': '1'}))
        self.assertNotIn('não mudaram', gui.reboot_reason(None, {'linux': '1'}))

    def test_cachyos_install_offers_restart_only_after_scheduling_boot(self):
        for output, scheduled in (('Componentes instalados. Cadastre o certificado.', False),
                                  ('CALLAS_CACHYOS_BOOTNEXT\n', True),
                                  ('Diagnóstico: CALLAS_CACHYOS_BOOTNEXT\n', False)):
            with self.subTest(scheduled=scheduled, output=output):
                window = gui.Window()
                master, slave = gui.pty.openpty()
                os.close(slave)
                window.master = master
                os.set_blocking(master, False)
                window.notifier = gui.QSocketNotifier(master, gui.QSocketNotifier.Read, window)
                window.process = Mock(returncode=0)
                window.process.poll.return_value = 0
                window.action = 'cachyos-install:with-eac'
                window.details.setPlainText(output)
                with patch.object(gui, 'package_state', return_value={}):
                    window.poll()
                self.assertEqual(window.reboot_pending, scheduled)
                self.assertEqual(window.restart_panel.isHidden(), not scheduled)
                window.close()
                window.deleteLater()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_window_and_process_error_success_deferral(self):
        from PySide6.QtWidgets import QApplication
        self.app = APP
        window = gui.Window()
        class Process:
            def __init__(self, code): self.returncode = code
            def poll(self): return self.returncode
        for code, title in [(0, 'Concluído com sucesso'), (1, 'A operação não foi concluída'),
                            (2, 'Algumas atualizações ficaram pendentes')]:
            master, slave = gui.pty.openpty(); os.close(slave)
            window.master = master; os.set_blocking(master, False)
            window.notifier = gui.QSocketNotifier(master, gui.QSocketNotifier.Read, window)
            window.process = Process(code); window.action = 'nativos'; window.before = {'linux': '1'}
            with patch.object(gui, 'package_state', return_value={'linux': '2'}): window.poll()
            self.assertEqual(window.stage.text(), title)
            self.assertEqual(window.reboot_pending, code == 0)
            window.reboot_pending = False
        window.close()
        window.deleteLater()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_callas_update_keeps_partial_migration_pending_and_hides_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / 'release.json'
            for code, state in ((2, 'incomplete'), (0, 'incompatible-boot')):
                with self.subTest(code=code, state=state):
                    release.write_text(f'{{"version":"3.34.1","target":"3.34.2","status":"{state}"}}')
                    with patch.object(gui, 'OS_RELEASE', release):
                        window = gui.Window()
                        master, slave = gui.pty.openpty()
                        os.close(slave)
                        window.master = master
                        os.set_blocking(master, False)
                        window.notifier = gui.QSocketNotifier(master, gui.QSocketNotifier.Read, window)
                        window.process = Mock(returncode=code)
                        window.process.poll.return_value = code
                        window.action = 'callas'; window.from_top = True
                        with patch.object(gui, 'package_state', return_value={}):
                            window.poll()
                        self.assertIn('pendente', window.stage.text().lower())
                        self.assertIn('pendente', window.cover.version.text())
                        self.assertFalse(window.reboot_pending)
                        self.assertTrue(window.restart_panel.isHidden())
                        self.assertIs(window.pages.currentWidget(), window.activity_page)
                        window.close()
                        window.deleteLater()

if __name__ == '__main__': unittest.main()
