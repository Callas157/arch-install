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
            'XDG_CONFIG_DIRS':str(self.home / 'global'), 'XDG_STATE_HOME':str(self.state), 'HOME':str(self.home)})
        self.environment.start()
    def tearDown(self): self.environment.stop(); self.temp.cleanup()
    def configure(self):
        code = (ROOT / 'sessao/callas-inicio-kde.sh').read_text().split("python3 - <<'PY'\n",1)[1].split('\nPY',1)[0]
        def which(name):
            return '/usr/bin/' + name if name in ('steam','discord','solaar') else None
        with patch('pathlib.Path.home',return_value=self.home), patch('shutil.which',side_effect=which), \
             patch('subprocess.run',return_value=types.SimpleNamespace(returncode=1)), \
             patch('subprocess.check_output',return_value='emptySession'):
            exec(compile(code,'session-fixture','exec'),{})
    def open_by_hand(self, app):
        if app == 'steam':
            (self.home/'.steam').mkdir(exist_ok=True)
            (self.home/'.steam/steam').symlink_to(self.home/'.local/share/Steam')
        else: (self.config/'discord/Local State').write_text('{}')
    def launch(self, app):
        command = ['/usr/bin/' + app] + (['-silent'] if app == 'steam' else [])
        with patch.object(autostart.os,'geteuid',return_value=1000), \
             patch.object(sys,'argv',['callas-autostart',app,*command]), patch.object(autostart.os,'execvp') as execute:
            autostart.main()
        return execute
    def test_no_number_of_restarts_releases_an_app_that_was_never_opened(self):
        self.configure()
        for boot in range(300):
            for app in ('steam','discord'): self.assertEqual(self.launch(app).call_count,0,boot)
            if boot % 50 == 0: self.configure()

    def test_each_app_is_released_only_by_its_own_first_opening(self):
        for first, other in (('steam','discord'),('discord','steam')):
            with self.subTest(first=first):
                self.tearDown(); self.setUp(); self.configure(); self.open_by_hand(first)
                self.assertEqual(self.launch(first).call_count,1)
                self.assertEqual(self.launch(other).call_count,0)
                self.open_by_hand(other)
                self.launch('steam').assert_called_once_with('/usr/bin/steam',['/usr/bin/steam','-silent'])
                self.launch('discord').assert_called_once_with('/usr/bin/discord',['/usr/bin/discord'])

    def test_state_left_by_older_versions_never_releases_an_app(self):
        self.configure()
        state = self.state/'callas-os'; state.mkdir(parents=True)
        (state/'first-login.boot-id').write_text('55555555-5555-4555-8555-555555555555')
        for app in ('steam','discord'): self.assertEqual(self.launch(app).call_count,0)
        # An app already in use keeps starting, even with a leftover marker.
        (state/'first-login-steam.pending').touch(); self.open_by_hand('steam')
        self.assertEqual(self.launch('steam').call_count,1)

    def test_folders_of_other_programs_do_not_count_as_opening_steam(self):
        self.configure()
        (self.home/'.local/share/Steam/compatibilitytools.d').mkdir(parents=True); (self.home/'.steam').mkdir()
        self.assertEqual(self.launch('steam').call_count,0)

    def test_steam_library_repair_precedes_steam_only_when_it_starts(self):
        self.configure()
        actions = []
        with patch.object(autostart.subprocess,'run',side_effect=lambda *a, **kw: actions.append('repair')) as repair, \
             patch.object(autostart.os,'geteuid',return_value=1000), \
             patch.object(autostart.os,'execvp',side_effect=lambda *a: actions.append(a[0])), \
             patch.object(sys,'argv',['callas-autostart','steam','/usr/bin/steam']):
            autostart.main()
            self.assertEqual(actions,[])
            self.open_by_hand('steam'); autostart.main()
            repair.assert_called_once_with(['/usr/local/libexec/callas-steam-libraries'],check=True,timeout=8)
        self.assertEqual(actions,['repair','/usr/bin/steam'])

    def test_steam_launch_survives_missing_or_stalled_library_helper(self):
        self.open_by_hand('steam')
        for failure in (FileNotFoundError(), subprocess.TimeoutExpired('repair',8),
                        subprocess.CalledProcessError(1,'repair')):
            with self.subTest(failure=failure), patch.object(autostart.subprocess,'run',side_effect=failure):
                self.launch('steam').assert_called_once_with('/usr/bin/steam',['/usr/bin/steam','-silent'])

    def test_unreadable_profile_never_launches_automatically(self):
        self.configure()
        with patch.object(Path,'iterdir',side_effect=PermissionError()), self.assertRaises(OSError): self.launch('discord')

    def test_real_launcher_process(self):
        self.configure()
        def start(app):
            command = [sys.executable, str(ROOT/'sessao/callas-autostart.py'), app,
                       sys.executable, '-c', 'from pathlib import Path; Path('+repr(str(self.home/(app+'-ran')))+').touch()']
            return subprocess.run(command, capture_output=True, text=True)
        for app in ('steam','discord'):
            result = start(app); self.assertEqual(result.returncode,0,result)
            self.assertFalse((self.home/(app+'-ran')).exists())
            self.open_by_hand(app)
            self.assertEqual(start(app).returncode,0); self.assertTrue((self.home/(app+'-ran')).exists())

    def test_existing_profiles_keep_starting_and_keep_their_settings(self):
        settings = self.config/'discord/settings.json'; settings.parent.mkdir()
        settings.write_text(json.dumps({'accountPreference':'keep','windowBounds':{'x':1920,'y':20}}))
        self.open_by_hand('steam'); self.open_by_hand('discord')
        self.configure()
        self.assertEqual(json.loads(settings.read_text())['accountPreference'],'keep')
        self.assertEqual(json.loads(settings.read_text())['windowBounds'],{'x':1920,'y':20})
        for app in ('steam','discord'): self.assertEqual(self.launch(app).call_count,1)
    def test_only_steam_and_discord_use_guard_other_autostarts_are_unchanged(self):
        self.configure()
        auto = self.config/'autostart'
        self.assertIn('callas-autostart steam /usr/bin/steam -silent',(auto/'steam.desktop').read_text())
        self.assertIn('callas-autostart discord /usr/bin/discord',(auto/'callas-discord.desktop').read_text())
        # Callas Periféricos took the place of Solaar, even when Solaar is installed by choice.
        self.assertFalse((auto/'solaar.desktop').exists())
        self.assertFalse(any('brave' in p.read_text().lower() and 'Exec=' in p.read_text() for p in auto.glob('*.desktop')))
    def test_invalid_app_is_rejected(self):
        with self.assertRaises(ValueError): autostart.opened_before('brave')
    def test_installer_and_updater_never_release_or_arm_anything(self):
        for path in (ROOT.parent/'instalar-arch.sh', ROOT/'atualizador/callas-config-update.sh', ROOT/'sessao/callas-inicio-kde.sh'):
            text=path.read_text()
            self.assertNotIn('preparar-primeiro-login',text); self.assertNotIn('first-login-',text)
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
