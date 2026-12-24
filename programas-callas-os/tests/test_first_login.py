"""First-login autostart regressions using temporary profiles and mocked apps."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('autostart', ROOT / 'sessao/callas-autostart.py')
autostart = importlib.util.module_from_spec(spec); spec.loader.exec_module(autostart)

class FirstLoginTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.home = Path(self.temp.name)
        self.config = self.home / '.config'; self.config.mkdir()
        self.state = self.home / '.local/state'
        self.environment = patch.dict(os.environ, {'XDG_CONFIG_HOME':str(self.config),
            'XDG_CONFIG_DIRS':str(self.home / 'global'), 'XDG_STATE_HOME':str(self.state)})
        self.environment.start()
    def tearDown(self): self.environment.stop(); self.temp.cleanup()
    def configure(self, first=False):
        code = (ROOT / 'sessao/callas-inicio-kde.sh').read_text().split("python3 - <<'PY'\n",1)[1].split('\nPY',1)[0]
        def which(name):
            return '/usr/bin/' + name if name in ('steam','discord','solaar') else None
        with patch.dict(os.environ, {'CALLAS_PREPARE_FIRST_LOGIN':'1' if first else '0'}), \
             patch('pathlib.Path.home',return_value=self.home), patch('shutil.which',side_effect=which), \
             patch('subprocess.run',return_value=types.SimpleNamespace(returncode=1)), \
             patch('subprocess.check_output',return_value='emptySession'):
            exec(compile(code,'session-fixture','exec'),{})
    def launch(self, app):
        command = ['/usr/bin/' + app] + (['-silent'] if app == 'steam' else [])
        with patch.object(autostart.os,'geteuid',return_value=1000), \
             patch.object(sys,'argv',['callas-autostart',app,*command]), patch.object(autostart.os,'execvp') as execute:
            autostart.main()
        return execute
    def test_clean_install_blocks_entire_first_boot_then_starts_after_reboot(self):
        self.configure(first=True)
        for app in ('steam','discord'):
            self.assertEqual(self.launch(app).call_count,0)
        for app in ('steam','discord'):
            self.assertEqual(self.launch(app).call_count,0)
        with patch.object(autostart, 'boot_id', return_value='22222222-2222-4222-8222-222222222222'):
            self.launch('steam').assert_called_once_with('/usr/bin/steam',['/usr/bin/steam','-silent'])
            self.launch('discord').assert_called_once_with('/usr/bin/discord',['/usr/bin/discord'])
        self.assertEqual(list((self.state/'callas-os').glob('*.pending')),[])
        self.assertEqual(self.launch('steam').call_count,1)
        self.assertEqual(self.launch('discord').call_count,1)
    def test_second_attempt_or_relogin_without_reboot_is_still_blocked(self):
        self.configure(first=True)
        for _ in range(3):
            self.configure()
            for app in ('steam','discord'):
                self.assertEqual(self.launch(app).call_count,0)

    def test_shared_boot_gate_releases_app_even_if_it_first_runs_after_reboot(self):
        self.configure(first=True)
        self.assertEqual(self.launch('steam').call_count,0)
        with patch.object(autostart, 'boot_id', return_value='44444444-4444-4444-8444-444444444444'):
            self.assertEqual(self.launch('discord').call_count,1)
            self.assertEqual(self.launch('steam').call_count,1)

    def test_steam_library_repair_precedes_steam_without_starting_in_first_boot(self):
        self.configure(first=True)
        actions = []
        with patch.object(autostart.subprocess,'run',side_effect=lambda *a, **kw: actions.append('repair')) as repair, \
             patch.object(autostart.os,'geteuid',return_value=1000), \
             patch.object(autostart.os,'execvp',side_effect=lambda *a: actions.append(a[0])):
            with patch.object(sys,'argv',['callas-autostart','steam','/usr/bin/steam']):
                autostart.main()
                repair.assert_not_called()
                self.assertEqual(actions,[])
                with patch.object(autostart,'boot_id',return_value='33333333-3333-4333-8333-333333333333'):
                    autostart.main()
            repair.assert_called_once_with(['/usr/local/libexec/callas-steam-libraries'],check=True,timeout=8)
            self.assertEqual(actions,['repair','/usr/bin/steam'])
            with patch.object(sys,'argv',['callas-autostart','discord','/usr/bin/discord']):
                autostart.main()
            self.assertEqual(actions,['repair','/usr/bin/steam','/usr/bin/discord'])

    def test_steam_launch_survives_missing_or_stalled_library_helper(self):
        for failure in (FileNotFoundError(), subprocess.TimeoutExpired('repair',8),
                        subprocess.CalledProcessError(1,'repair')):
            with self.subTest(failure=failure), patch.object(autostart.subprocess,'run',side_effect=failure):
                self.launch('steam').assert_called_once_with('/usr/bin/steam',['/usr/bin/steam','-silent'])

    def test_boot_id_read_failure_never_launches_automatically(self):
        self.configure(first=True)
        with patch.object(autostart, 'boot_id', side_effect=OSError('boot ID unavailable')):
            with self.assertRaises(OSError): self.launch('steam')
        self.assertTrue((self.state/'callas-os/first-login-steam.pending').exists())

    def test_parallel_real_launchers_do_not_consume_the_first_boot_gate(self):
        from concurrent.futures import ThreadPoolExecutor
        self.configure(first=True)
        def start(app):
            command = [sys.executable, str(ROOT/'sessao/callas-autostart.py'), app,
                       sys.executable, '-c', 'from pathlib import Path; Path('+repr(str(self.home/app))+').touch()']
            return subprocess.run(command, capture_output=True, text=True)
        with ThreadPoolExecutor(max_workers=6) as workers:
            results = list(workers.map(start, ['steam','discord']*3))
        self.assertTrue(all(result.returncode==0 for result in results), results)
        self.assertFalse((self.home/'steam').exists())
        self.assertFalse((self.home/'discord').exists())
        (self.state/'callas-os/first-login.boot-id').write_text('55555555-5555-4555-8555-555555555555')
        for app in ('steam','discord'):
            self.assertEqual(start(app).returncode,0)
            self.assertTrue((self.home/app).exists())

    def test_migration_never_arms_first_login_and_keeps_existing_settings(self):
        settings = self.config/'discord/settings.json'; settings.parent.mkdir()
        settings.write_text(json.dumps({'accountPreference':'keep','windowBounds':{'x':1920,'y':20}}))
        self.configure()
        self.assertFalse((self.state/'callas-os').exists())
        self.assertEqual(json.loads(settings.read_text())['accountPreference'],'keep')
        self.assertEqual(json.loads(settings.read_text())['windowBounds'],{'x':1920,'y':20})
        self.assertEqual(self.launch('steam').call_count,1)
        self.assertEqual(self.launch('discord').call_count,1)
    def test_repair_does_not_rearm_consumed_markers(self):
        self.configure(first=True); self.launch('steam'); self.launch('discord')
        with patch.object(autostart, 'boot_id', return_value='33333333-3333-4333-8333-333333333333'):
            self.launch('steam'); self.launch('discord')
        self.configure()
        self.assertEqual(self.launch('steam').call_count,1)
        self.assertEqual(self.launch('discord').call_count,1)
    def test_repair_before_first_login_preserves_pending_markers(self):
        self.configure(first=True); self.configure()
        self.assertEqual(self.launch('steam').call_count,0)
        self.assertEqual(self.launch('discord').call_count,0)
    def test_only_steam_and_discord_use_guard_other_autostarts_are_unchanged(self):
        self.configure(first=True)
        auto = self.config/'autostart'
        self.assertIn('callas-autostart steam /usr/bin/steam -silent',(auto/'steam.desktop').read_text())
        self.assertIn('callas-autostart discord /usr/bin/discord',(auto/'callas-discord.desktop').read_text())
        # Callas Periféricos took the place of Solaar, even when Solaar is installed by choice.
        self.assertFalse((auto/'solaar.desktop').exists())
        self.assertFalse(any('brave' in p.read_text().lower() and 'Exec=' in p.read_text() for p in auto.glob('*.desktop')))
    def test_invalid_app_is_rejected_without_consuming_steam_marker(self):
        self.configure(first=True)
        with self.assertRaises(ValueError): autostart.skip_first_start('brave')
        self.assertTrue((self.state/'callas-os/first-login-steam.pending').exists())
    def test_installer_is_the_only_caller_that_arms_clean_login(self):
        installer=(ROOT.parent/'instalar-arch.sh').read_text()
        updater=(ROOT/'atualizador/callas-config-update.sh').read_text()
        self.assertIn('como_usuario "$libexec/callas-inicio-kde" --preparar-primeiro-login',installer)
        self.assertNotIn('--preparar-primeiro-login',updater)
        self.assertNotIn('first-login-',updater)
    def test_brave_visual_repair_keeps_accounts_and_rejects_malformed_profiles(self):
        spec = importlib.util.spec_from_file_location('browser_repair', ROOT/'atualizador/callas-browser.py')
        browser = importlib.util.module_from_spec(spec); spec.loader.exec_module(browser)
        for profile in ('Brave-Browser', 'Brave-Origin'):
            pref=self.home/'.config/BraveSoftware'/profile/'Default/Preferences'; pref.parent.mkdir(parents=True)
            for content in (b'{"account":"keep","extensions":{"settings":{"id":"keep"}}}',b'{invalid-profile'):
                for running in (True,False):
                    pref.write_bytes(content)
                    with patch.object(browser, 'running', return_value=running):
                        if not running and content.startswith(b'{invalid'):
                            with self.assertRaises(ValueError): browser.configure_user(self.home)
                        else: browser.configure_user(self.home)
                    if running or content.startswith(b'{invalid'):
                        self.assertEqual(pref.read_bytes(),content)
                    else:
                        data=json.loads(pref.read_bytes())
                        self.assertEqual(data['account'],'keep'); self.assertEqual(data['extensions'],{'settings':{'id':'keep'}})
                        self.assertFalse(data['browser']['custom_chrome_frame'])
                        self.assertIn('kActionTabSearch',data['toolbar']['pinned_actions'])
            pref.unlink()

if __name__=='__main__': unittest.main()
