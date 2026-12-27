"""Browser configuration in disposable roots; never touches actual profiles."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

UP=Path(__file__).resolve().parents[1]/'atualizador'
def load():
    spec=importlib.util.spec_from_file_location('browser_test',UP/'callas-browser.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

class BrowserTests(unittest.TestCase):
    def test_both_variants_receive_same_policies_and_initial_preferences(self):
        browser=load()
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for name in ('brave-bin','brave-origin-bin'):(root/'opt'/name).mkdir(parents=True)
            browser.configure_system(root)
            policies=json.loads((root/'etc/brave/policies/managed/callas-bonjourr.json').read_text())
            self.assertEqual(set(policies['ExtensionSettings']),{'dlnejlppicbjfcfcedcflplfjajinajd','kdbmhfkmnlmbkgbabkdealhhbfhlmmon'})
            a=json.loads((root/'opt/brave-bin/initial_preferences').read_text())
            b=json.loads((root/'opt/brave-origin-bin/initial_preferences').read_text())
            self.assertEqual(a,b);self.assertTrue(a['browser']['custom_chrome_frame'])

    def test_profiles_keep_accounts_extensions_flags_and_default_choice_on_update(self):
        browser=load()
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp)
            for profile,flags in browser.VARIANTS.values():
                pref=home/'.config/BraveSoftware'/profile/'Default/Preferences';pref.parent.mkdir(parents=True)
                pref.write_text('{"account":"keep","extensions":{"custom":1}}')
                (home/'.config'/flags).write_text('--custom-flag\n--lang=en-US\n')
            mime=home/'.config/mimeapps.list';mime.write_text('[Default Applications]\nx-scheme-handler/https=personal.desktop\n')
            with patch.object(browser,'running',return_value=False):self.assertFalse(browser.configure_user(home))
            for profile,flags in browser.VARIANTS.values():
                data=json.loads((home/'.config/BraveSoftware'/profile/'Default/Preferences').read_text())
                self.assertEqual(data['account'],'keep');self.assertEqual(data['extensions'],{'custom':1})
                self.assertIn('kActionTabSearch',data['toolbar']['pinned_actions'])
                self.assertIn('--custom-flag',(home/'.config'/flags).read_text())
                self.assertIn('--lang=pt-BR',(home/'.config'/flags).read_text())
            self.assertIn('personal.desktop',mime.read_text())

    def test_active_or_malformed_profile_is_preserved(self):
        browser=load()
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp);pref=home/'.config/BraveSoftware/Brave-Origin/Default/Preferences';pref.parent.mkdir(parents=True)
            pref.write_text('{invalid')
            with patch.object(browser,'running',return_value=True):self.assertTrue(browser.configure_user(home))
            self.assertEqual(pref.read_text(),'{invalid')
            with patch.object(browser,'running',return_value=False):
                with self.assertRaises(ValueError):browser.configure_user(home)
            self.assertEqual(pref.read_text(),'{invalid')

    def origin(self,home,text='{"account":"keep","browser":{"custom_chrome_frame":false}}'):
        pref=home/'.config/BraveSoftware/Brave-Origin/Default/Preferences';pref.parent.mkdir(parents=True)
        pref.write_text(text);return pref

    def test_own_buttons_arrive_once_and_the_later_choice_of_the_person_stays(self):
        browser=load()
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp);pref=self.origin(home);frame=lambda:json.loads(pref.read_text())['browser']['custom_chrome_frame']
            with patch.object(browser,'running',return_value=False):
                browser.configure_user(home);self.assertTrue(frame())
                self.assertEqual(json.loads(pref.read_text())['account'],'keep')
                pref.write_text('{"browser":{"custom_chrome_frame":false}}')
                browser.configure_user(home);self.assertFalse(frame())

    def test_open_browser_receives_the_buttons_when_it_closes(self):
        browser=load()
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp);pref=self.origin(home);before=pref.read_bytes();open_=[True]
            running=lambda package,*_:package=='brave-origin-bin' and open_[0]
            def closes(_):
                self.assertEqual(pref.read_bytes(),before)
                # The browser saves its own preferences while closing.
                pref.write_text('{"account":"new","browser":{"custom_chrome_frame":false}}');open_[0]=False
            with patch.object(browser,'running',side_effect=running),patch.object(browser.signal,'signal'),\
                 patch.object(browser.time,'sleep',side_effect=closes) as sleep:
                self.assertFalse(browser.finish(home));sleep.assert_not_called()  # Nothing was left for later.
                self.assertTrue(browser.configure_user(home))
                self.assertFalse(browser.finish(home));sleep.assert_called_once()
            data=json.loads(pref.read_text())
            self.assertEqual((data['account'],data['browser']['custom_chrome_frame']),('new',True))
            self.assertFalse(browser.state_file(browser.WAITING,home).exists())

    def test_waiting_gives_up_at_the_end_of_the_session_and_tries_again_later(self):
        browser=load()
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp);pref=self.origin(home);before=pref.read_bytes()
            with patch.object(browser,'running',return_value=True),patch.object(browser.signal,'signal') as signal:
                browser.configure_user(home)
                with patch.object(browser.time,'sleep',side_effect=lambda _:signal.call_args.args[1]()):
                    self.assertTrue(browser.finish(home,farewell=-1))
            self.assertEqual(pref.read_bytes(),before)
            self.assertTrue(browser.state_file(browser.WAITING,home).exists())

    def test_three_buttons_are_the_default_of_the_computer(self):
        browser=load()
        with tempfile.TemporaryDirectory() as temp,patch.object(browser.subprocess,'run') as run:
            root=Path(temp);schemas=root/'usr/share/glib-2.0/schemas';override=schemas/'90_callas-window-buttons.gschema.override'
            browser.configure_system(root);run.assert_not_called();self.assertFalse(schemas.exists())
            schemas.mkdir(parents=True);(schemas/'org.gnome.desktop.wm.preferences.gschema.xml').touch()
            run.side_effect=OSError;browser.configure_system(root);self.assertFalse(override.exists())
            run.side_effect=None;run.reset_mock()
            for _ in range(2):browser.configure_system(root)
            run.assert_called_once();self.assertIn("':minimize,maximize,close'",override.read_text())

    def test_update_finishes_with_the_browser_open(self):
        source=(UP/'callas-config-update.sh').read_text()
        block=source.split('# CALLAS_PHASE_BEGIN browser\n',1)[1].split('# CALLAS_PHASE_END browser',1)[0]
        script='set -euo pipefail\nCALLAS_RELEASE_DIR=x\nphase_needed(){ :; }\nasset(){ :; }\npython(){ :; }\naviso(){ echo "$1"; }\n'\
               'erro(){ echo erro; exit 1; }\nphase_done(){ echo "done $1"; }\ncomo_usuario(){ return $STATUS; }\n'+block
        for status,done in (('0',True),('2',True),('1',False)):
            result=subprocess.run(['bash','-c',script],env=dict(os.environ,STATUS=status),capture_output=True,text=True)
            self.assertEqual('done browser' in result.stdout,done,result.stdout+result.stderr)

    def test_clean_install_default_preserves_other_mime_associations(self):
        browser=load()
        with tempfile.TemporaryDirectory() as temp:
            config=Path(temp)
            (config/'mimeapps.list').write_text('[Default Applications]\nimage/png=viewer.desktop\nx-scheme-handler/https=other.desktop\n')
            (config/'kdeglobals').write_text('[General]\nColorScheme=BreezeDark\n')
            browser.default_browser(config)
            self.assertIn('image/png = viewer.desktop',(config/'mimeapps.list').read_text())
            self.assertIn('x-scheme-handler/https = brave-origin.desktop',(config/'mimeapps.list').read_text())
            self.assertIn('ColorScheme = BreezeDark',(config/'kdeglobals').read_text())

    def test_running_origin_uses_executable_path_even_if_argv_name_is_brave(self):
        browser=load()
        with tempfile.TemporaryDirectory() as temp:
            proc=Path(temp);p=proc/'100';p.mkdir()
            (p/'cmdline').write_bytes(b'brave\0--type=renderer\0')
            (p/'exe').symlink_to('/opt/brave-origin-bin/brave')
            self.assertTrue(browser.running('brave-origin-bin',proc))
            self.assertFalse(browser.running('brave-bin',proc))

    def test_default_catalog_offers_both_without_automatic_browser_install(self):
        data=json.loads((UP/'callas-apps.json').read_text())
        offered={entry['name'] for entry in data['defaults']}
        self.assertTrue({'brave-bin','brave-origin-bin'} <= offered)
        self.assertFalse(any(entry['name'] in ('brave-bin','brave-origin-bin') for entry in data['applications']))

    def test_update_backup_includes_both_browsers_and_additional_profiles(self):
        spec=importlib.util.spec_from_file_location('browser_storage',UP/'callas-storage.py')
        storage=importlib.util.module_from_spec(spec);spec.loader.exec_module(storage)
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp)
            expected=[]
            for profile in ('Brave-Browser','Brave-Origin'):
                for name in ('Default','Profile 1'):
                    path=home/'.config/BraveSoftware'/profile/name/'Preferences'
                    path.parent.mkdir(parents=True);path.write_text('{}');expected.append(path)
            backups=SimpleNamespace(create=lambda category,sources:list(sources))
            with patch.object(storage.pwd,'getpwnam',return_value=SimpleNamespace(pw_dir=str(home))):
                sources=storage.snapshot(backups,'--config','fixture')
            self.assertTrue(set(expected)<=set(sources))
            self.assertIn(home/'.config/brave-origin-flags.conf',sources)

    def test_update_never_changes_default_browser_or_installs_origin(self):
        source=(UP/'callas-config-update.sh').read_text()
        block=source.split('# CALLAS_PHASE_BEGIN browser\n',1)[1].split('# CALLAS_PHASE_END browser',1)[0]
        self.assertNotIn('--default-origin',block)
        self.assertNotIn('--install',block)
        self.assertNotIn('instalar_aur',block)
        self.assertNotIn('xdg-settings',block)
        self.assertIn('/usr/local/libexec/callas-browser --user',block)
        self.assertNotIn('default_browser(',source)
        data=json.loads((UP/'callas-apps.json').read_text())
        self.assertFalse(any(e['name'] in ('brave-bin','brave-origin-bin') for e in data['applications']))
        self.assertIn('brave-origin-bin',{e['name'] for e in data['defaults']})

if __name__=='__main__':unittest.main()
