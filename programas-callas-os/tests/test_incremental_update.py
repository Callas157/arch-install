"""Content checkpoints, interrupted runs, asset caching, logs and window fallback."""
from contextlib import contextmanager
import datetime
import importlib.util
import io
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
UP=ROOT/'atualizador'
def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
state=load(UP/'callas-update-state.py','incremental')
logs=load(UP/'callas-logs.py','friendlylogs')
windows=load(ROOT/'janelas/callas-janelas.py','fallbackwindows')
release=load(UP/'callas-release.py','incrementalrelease')

class IncrementalTests(unittest.TestCase):
 def setUp(self):
  fixture=patch.object(state,'application_status',return_value={})
  fixture.start(); self.addCleanup(fixture.stop)
 def stage(self,root):
  stage=root/'stage';stage.mkdir()
  for name in set(sum((list(v) for v in state.DEPENDENCIES.values()),[]))|{'callas-config-update.sh'}:
   paths=list(ROOT.rglob(name))+list((ROOT.parent/'assets').rglob(name))
   if paths:shutil.copyfile(paths[0],stage/name)
   else:(stage/name).write_text('# fixture theme asset\n')
  (stage/'update-assets.json').write_text(json.dumps({'commit':'a'*40,'assets':{'grub/theme.txt':'b'*40,'wallpapers/test.jpg':'c'*40,'bonjourr/profile.json':'d'*40}}))
  return stage
 def test_content_changes_touch_only_related_phases_and_resume_after_failure(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);stage=self.stage(root);user=pwd.getpwuid(os.getuid()).pw_name
   with patch.object(state,'STATE',root/'receipts'),patch.object(state,'REQUIRED',{k:() for k in state.DEPENDENCIES}):
    completed=[]
    # A simulated window-service failure happens after all other phases succeed.
    for phase in state.DEPENDENCIES:
     self.assertTrue(state.needed(phase,stage,user))
     if phase!='session':state.complete(phase,stage,user);completed.append(phase)
    self.assertEqual([p for p in state.DEPENDENCIES if state.needed(p,stage,user)],['session'])
    state.complete('session',stage,user)
    self.assertFalse(any(state.needed(p,stage,user) for p in state.DEPENDENCIES))
    # A different Git commit with identical files does not invalidate receipts.
    manifest=json.loads((stage/'update-assets.json').read_text());manifest['commit']='e'*40
    (stage/'update-assets.json').write_text(json.dumps(manifest))
    self.assertFalse(any(state.needed(p,stage,user) for p in state.DEPENDENCIES))
    (stage/'callas-janelas.py').write_text((stage/'callas-janelas.py').read_text()+'\n# new window fix\n')
    self.assertEqual({p for p in state.DEPENDENCIES if state.needed(p,stage,user)},{'tools','session'})
    self.assertTrue(state.needed('boot',stage,user,force=True))
 def test_automount_helper_changes_only_invalidate_storage_phase(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);stage=self.stage(root);user=pwd.getpwuid(os.getuid()).pw_name
   with patch.object(state,'STATE',root/'receipts'),patch.object(state,'REQUIRED',{k:() for k in state.DEPENDENCIES}):
    for phase in state.DEPENDENCIES:state.complete(phase,stage,user)
    helper=stage/'callas-automount.py'
    helper.write_text(helper.read_text()+'\n# automount fix\n')
    self.assertEqual([phase for phase in state.DEPENDENCIES if state.needed(phase,stage,user)],['storage'])
 def test_storage_migration_runs_after_backup_before_package_scan(self):
  text=(UP/'callas-config-update.sh').read_text()
  storage=text.split('state_helper=(python',1)[1].split('asset() {',1)[0].split('\n',1)[1]
  first=storage.index('plan_phase appearance')
  last=storage.index('plan_phase storage',first)
  storage=storage[:first]+storage[last:]
  fixture=r'''set -Eeuo pipefail
usuario=fixture
CALLAS_RELEASE_DIR=/fixture
forcar=0
state_helper=(state_tracker)
state_tracker() {
  case "$1:$2" in
    --needed:storage) [[ $STORAGE_NEEDED == 1 ]] ;;
    --needed:security) return 0 ;;
    --needed:*) return 1 ;;
    --complete:storage) printf 'receipt\n' ;;
    *) return 99 ;;
  esac
}
python() {
  case "$1:$2:${3:-}" in
    /fixture/callas-storage.py:--config:fixture) printf 'backup\n' ;;
    /fixture/callas-automount.py:fixture:--live)
      printf 'mount\n'; return "$MOUNT_STATUS" ;;
    /fixture/callas-apps.py:--scan:) printf 'scan\n'; return "$SCAN_STATUS" ;;
    *) return 99 ;;
  esac
}
como_usuario() {
  [[ $# == 3 && $1 == /usr/bin/timeout && $2 == 12s &&
     $3 == /usr/local/libexec/callas-steam-libraries ]] || return 99
  printf 'steam como usuario\n'
  return "$STEAM_STATUS"
}
erro() { exit 99; }
aviso() { printf 'tentativa no próximo login\n'; }
'''
  cases=(
   (1,0,0,0,0,['backup','mount','steam como usuario','receipt','scan']),
   (1,0,0,1,0,['backup','mount','steam como usuario','tentativa no próximo login','receipt','scan']),
   (1,4,0,0,4,['backup','mount']),
   (1,0,5,0,5,['backup','mount','steam como usuario','receipt','scan']),
   (0,0,0,0,0,['scan','backup']),
  )
  markers={'backup','mount','steam como usuario','tentativa no próximo login','receipt','scan'}
  for needed,mount,scan,steam,status,expected in cases:
   with self.subTest(needed=needed,mount=mount,scan=scan,steam=steam):
    result=subprocess.run(['bash','-c',fixture+storage],capture_output=True,text=True,
      env=dict(os.environ,STORAGE_NEEDED=str(needed),MOUNT_STATUS=str(mount),
               SCAN_STATUS=str(scan),STEAM_STATUS=str(steam)))
    self.assertEqual(result.returncode,status,result.stdout+result.stderr)
    self.assertEqual([line for line in result.stdout.splitlines() if line in markers],expected)
 def test_changed_artwork_or_missing_required_file_invalidates_only_its_phase(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);stage=self.stage(root);user=pwd.getpwuid(os.getuid()).pw_name
   required=root/'required';required.touch()
   rules={k:() for k in state.DEPENDENCIES};rules['boot']=(str(required),)
   with patch.object(state,'STATE',root/'receipts'),patch.object(state,'REQUIRED',rules):
    for phase in state.DEPENDENCIES:state.complete(phase,stage,user)
    manifest=json.loads((stage/'update-assets.json').read_text());manifest['assets']['wallpapers/test.jpg']='e'*40
    (stage/'update-assets.json').write_text(json.dumps(manifest))
    self.assertEqual([p for p in state.DEPENDENCIES if state.needed(p,stage,user)],['desktop'])
    required.unlink();self.assertTrue(state.needed('boot',stage,user))
 def test_local_drift_invalidates_receipt_even_when_release_did_not_change(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);stage=self.stage(root);user=pwd.getpwuid(os.getuid()).pw_name
   target=root/'installed';target.write_text('official')
   rules={k:() for k in state.DEPENDENCIES};rules['tools']=(str(target),)
   with patch.object(state,'STATE',root/'receipts'),patch.object(state,'REQUIRED',rules):
    for phase in state.DEPENDENCIES:state.complete(phase,stage,user)
    self.assertTrue(state.intact(user))
    target.write_text('changed locally')
    self.assertTrue(state.needed('tools',stage,user))
    self.assertFalse(state.intact(user))
    state.complete('tools',stage,user)
    target.unlink()
    self.assertFalse(state.intact(user))

 def test_asset_download_is_verified_atomic_and_skipped_when_unchanged(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);stage=self.stage(root);dest=root/'wallpaper.jpg';dest.write_bytes(b'old')
   good=b'new official image';manifest={'commit':'a'*40,'assets':{'wallpapers/test.jpg':state.blob(good)}}
   (stage/'update-assets.json').write_text(json.dumps(manifest))
   response=types.SimpleNamespace(url='https://raw.githubusercontent.com/expected',read=lambda size:good)
   manager=unittest.mock.MagicMock();manager.__enter__.return_value=response
   with patch.object(state.urllib.request,'urlopen',return_value=manager) as request:
    self.assertTrue(state.asset(stage,'wallpapers/test.jpg',dest))
    self.assertIn('/'+'a'*40+'/',request.call_args.args[0].full_url)
    self.assertEqual(dest.read_bytes(),good)
   with patch.object(state.urllib.request,'urlopen',side_effect=AssertionError('download repeated')):
    self.assertFalse(state.asset(stage,'wallpapers/test.jpg',dest))
   manifest['assets']['wallpapers/test.jpg']=state.blob(b'other');(stage/'update-assets.json').write_text(json.dumps(manifest))
   with patch.object(state.urllib.request,'urlopen',return_value=manager),self.assertRaises(ValueError):
    state.asset(stage,'wallpapers/test.jpg',dest)
   self.assertEqual(dest.read_bytes(),good)
 def test_logs_have_local_completion_time_and_never_overwrite_same_second(self):
  class Clock(datetime.datetime):
   @classmethod
   def now(cls,tz=None):return cls(2026,11,12,8,31,38,tzinfo=tz)
  with tempfile.TemporaryDirectory() as temp,patch.object(logs,'prepare',return_value=Path(temp)),patch.object(logs.os,'geteuid',return_value=1000),patch.object(logs.datetime,'datetime',Clock),patch.object(logs,'identified',side_effect=lambda data:data):
   (Path(temp)/'Janelas').mkdir()
   first=logs.write_log('Janelas',b'first\n');second=logs.write_log('Janelas',b'second\n')
   self.assertEqual(first.name,'2026-11-12_08h31m38s.log')
   self.assertEqual(second.name,'2026-11-12_08h31m38s__parte-02.log')
   self.assertIn('Encerrado em: 12/11/2026 às 08:31:38',first.read_text())
   self.assertTrue(first.read_bytes().endswith(b'first\n'))
   self.assertEqual(first.stat().st_mode & 0o777,0o600)
   imported=logs.write_log('Janelas',b'original\n','legacy.log')
   logs.write_log('Janelas',b'different\n','legacy.log')
   self.assertEqual(imported.read_bytes(),b'original\n')
 def test_snapshot_failure_uses_native_rules_but_rule_failures_stay_fatal(self):
  with patch.object(windows,'capture_windows',side_effect=RuntimeError('KWin timeout')),patch.object(windows,'remember_rules') as rules,patch.object(windows.Path,'is_file',return_value=False):
   windows.remember_windows();rules.assert_called_once_with([])
  with patch.object(windows,'capture_windows',return_value=[]),patch.object(windows,'remember_rules',side_effect=PermissionError('cannot save')):
   with self.assertRaises(PermissionError):windows.remember_windows()
 def test_snapshot_js_supports_both_kwin_window_apis_and_missing_output(self):
  if not shutil.which('node'):self.skipTest('node unavailable')
  source=(ROOT/'janelas/callas-janelas.py').read_text()
  js=source.split("js = '''",1)[1].split("'''.replace",1)[0].replace('SERVICE',json.dumps('fixture'))
  sample={'normalWindow':True,'transient':False,'resourceClass':'spotify','frameGeometry':{'x':1,'y':2,'width':3,'height':4},'maximizeMode':0,'output':None}
  for modern in (True,False):
   prefix='const item='+json.dumps(sample)+'; const workspace='+('{stackingOrder:[item]}' if modern else '{windowList:()=>[item]}')+'; const callDBus=(s,p,i,m,data)=>console.log(data);\n'
   result=subprocess.run(['node','-e',prefix+js],capture_output=True,text=True)
   self.assertEqual(result.returncode,0,result.stderr)
   self.assertEqual(json.loads(result.stdout)[0]['output'],'')
 def test_verify_only_does_not_run_dkms_initramfs_or_grub_generation(self):
  mod=load(Path(__file__).with_name('test_kernel_check.py'),'kernel_fixture_only')
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);test=mod.KernelCheckTests();source=test.fixture(root)
   for cmd in ('mkinitcpio','grub-mkconfig'):(root/'bin'/cmd).write_text('#!/bin/bash\nexit 88\n')
   result=test.run_check(root,'set -- --verify-only\n'+source)
   self.assertEqual(result.returncode,0,result.stdout+result.stderr)
   self.assertFalse((root/'dkms-calls').exists())
 def test_security_skips_full_upgrade_when_requirements_are_present(self):
  text=(UP/'callas-security.sh').read_text();prefix=text[text.index('seguranca() {'):text.index('  nvidia_after=')]
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);(root/'etc').mkdir();(root/'etc/pacman.conf').write_text('[options]\nSigLevel = Required DatabaseOptional\n')
   code='''set -Eeuo pipefail
pacman() { [[ $1 != -Syu ]] || exit 88; return 0; }
'''+prefix.replace('/etc/',str(root)+'/etc/')+'}\nseguranca fixture\n'
   result=subprocess.run(['bash','-c',code],capture_output=True,text=True)
   self.assertEqual(result.returncode,0,result.stderr)
   self.assertIn('atualização geral do Arch não executada',result.stdout)

 @contextmanager
 def release_startup(self, *, pending=False, force=False):
  user = 'fixture'
  account = types.SimpleNamespace(pw_uid=1000)
  ref = 'a' * 40
  with tempfile.TemporaryDirectory() as temp:
   root = Path(temp)
   def fixture_path(path):
    return root / path.lstrip('/')

   installed = fixture_path('/etc/callas-os/release.json')
   installed.parent.mkdir(parents=True)
   installed.write_text(json.dumps({'release': ref, 'status': 'complete'}))
   helper = fixture_path('/usr/local/libexec/callas-update-state')
   helper.parent.mkdir(parents=True)
   helper.touch()
   if pending:
    marker = fixture_path('/var/lib/callas-os/update-pending-1000')
    marker.parent.mkdir(parents=True)
    marker.touch()
   fixture_path('/var/tmp').mkdir(parents=True)

   def temporary_directory(*, prefix, dir):
    return tempfile.TemporaryDirectory(prefix=prefix, dir=fixture_path(dir))

   with (
    patch.object(release.os, 'geteuid', return_value=0),
    patch.object(release.os, 'umask'),
    patch.dict(os.environ, {'SUDO_USER': user}, clear=True),
    patch.object(release.pwd, 'getpwnam', return_value=account),
    patch.object(release.sys, 'argv', ['callas-release'] + (['--force'] if force else [])),
    patch.object(release, 'resolve_ref', return_value=ref),
    patch.object(release, 'Path', new=fixture_path),
    patch.object(release, 'tempfile', types.SimpleNamespace(TemporaryDirectory=temporary_directory)),
   ):
    yield user

 def test_completed_commit_skips_downloads_but_pending_work_and_force_do_not(self):
  for pending,force,expected in ((False,False,0),(True,False,1),(False,True,1)):
   with (
    self.subTest(pending=pending, force=force),
    self.release_startup(pending=pending, force=force) as user,
    patch.object(release, 'stage_files') as download,
    patch.object(release.subprocess, 'run', return_value=types.SimpleNamespace(returncode=0)) as run,
   ):
    self.assertEqual(release.main(), 0)
    self.assertEqual(download.call_count, expected)
    if expected:
     stage = download.call_args.args[0]
     self.assertEqual(run.call_args.args[0],
                      ['/usr/bin/bash', stage + '/callas-config-update.sh'] + (['--force'] if force else []))
    else:
     run.assert_called_once_with(['/usr/bin/python3', '/usr/local/libexec/callas-update-state',
                                  '--intact', user], stdout=subprocess.DEVNULL)

 def test_same_commit_with_local_damage_still_runs_repair(self):
  with (
   self.release_startup() as user,
   patch.object(release, 'stage_files') as download,
   patch.object(release.subprocess, 'run', side_effect=[types.SimpleNamespace(returncode=1),
                                                       types.SimpleNamespace(returncode=0)]) as run,
  ):
   self.assertEqual(release.main(), 0)
   download.assert_called_once()
   self.assertEqual([call.args[0] for call in run.call_args_list], [
    ['/usr/bin/python3', '/usr/local/libexec/callas-update-state', '--intact', user],
    ['/usr/bin/bash', download.call_args.args[0] + '/callas-config-update.sh'],
   ])

 def test_optional_codex_stays_separate_from_clean_install_and_retries_when_current(self):
  script=(UP/'callas-config-update.sh').read_text()
  self.assertIn('como_usuario /usr/bin/python3 "$codex_updater" --update-installed-codex',script)
  self.assertIn('return refresh_optional_codex(user)',(UP/'callas-release.py').read_text())
  self.assertNotIn('codex.tar.gz',(UP/'callas-release.py').read_text().split('FILES = (',1)[1].split(')',1)[0])

 def test_optional_codex_retry_uses_unprivileged_owner_with_clean_environment(self):
  user=pwd.getpwuid(os.getuid()).pw_name
  with patch.object(release.Path,'is_symlink',return_value=False), \
       patch.object(release.Path,'is_file',return_value=True), \
       patch.object(release.Path,'stat',return_value=types.SimpleNamespace(st_uid=0,st_mode=0o755)), \
       patch.object(release.subprocess,'run',return_value=types.SimpleNamespace(returncode=0)) as run:
   self.assertEqual(release.refresh_optional_codex(user),0)
   command=run.call_args.args[0]
   self.assertEqual(command[:4],['/usr/bin/runuser','-u',user,'--'])
   self.assertIn('--update-installed-codex',command)
   self.assertIn('HOME='+pwd.getpwnam(user).pw_dir,command)
   self.assertIn('-i',command)

 def test_download_cache_reuses_only_blobs_matching_github(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);cache=root/'cache';name='programas-callas-os/atualizador/VERSION'
   data=b'3.6.1\n';tree={'tree':[{'path':name,'type':'blob','mode':'100644','sha':state.blob(data)}]}
   calls=[]
   def request(url):
    calls.append(url)
    return json.dumps(tree).encode() if '/git/trees/' in url else data
   with patch.object(release,'FILES',(name,)),patch.object(release,'request',side_effect=request):
    for i in range(2):
     stage=root/str(i);stage.mkdir();release.stage_files(stage,'a'*40,progress=False,cache=cache)
     self.assertEqual((stage/'VERSION').read_bytes(),data)
    self.assertEqual(sum('/git/trees/' not in u for u in calls),1)
    (cache/'VERSION').write_bytes(b'corrupt')
    stage=root/'repair';stage.mkdir();release.stage_files(stage,'b'*40,progress=False,cache=cache)
    self.assertEqual((stage/'VERSION').read_bytes(),data)
    self.assertEqual(sum('/git/trees/' not in u for u in calls),2)

 def test_real_boot_phase_rebuilds_only_changed_components_once(self):
  text=(UP/'callas-config-update.sh').read_text()
  phase=text.split('# CALLAS_PHASE_BEGIN boot\n',1)[1].split('# CALLAS_PHASE_END boot\n',1)[0]
  copy=text[text.index('copy_changed() {'):text.index('# CALLAS_PHASE_BEGIN security')]
  for changed,fail,expected_init,expected_grub in (('',False,0,0),('grub/background.png',False,0,1),('plymouth/callas/splash.png',False,1,0),('plymouth/callas/splash.png','init',1,0),('grub/background.png','grub',0,1),('pending-grub',False,0,1),('timeout-3',False,0,0),('timeout-custom',False,0,0),('pending-initramfs',False,1,0)):
   with self.subTest(changed=changed,fail=fail),tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    for path in ('boot/grub/themes/callas','usr/share/plymouth/themes/callas','usr/local/libexec','etc/plymouth','etc/callas-os','stage','logs','bin'):(root/path).mkdir(parents=True,exist_ok=True)
    shutil.copy2(UP/'callas-boot-theme.py',root/'stage/callas-boot-theme.py')
    spec=importlib.util.spec_from_file_location('boot_fixture',UP/'callas-boot-theme.py')
    boot=importlib.util.module_from_spec(spec);spec.loader.exec_module(boot)
    installer=(UP.parents[1]/'instalar-arch.sh').read_text()
    entries=installer.split("cat > /etc/grub.d/09_callas <<'GRUB_CALLAS'\n",1)[1].split('\nGRUB_CALLAS',1)[0]+'\n'
    entries=boot.migrate(entries.replace('CALLAS_EFI_UUID','ABCD-1234'))
    (root/'etc/grub.d').mkdir(parents=True)
    (root/'etc/grub.d/09_callas').write_text(entries)
    for name in ('callas.script','callas.plymouth'):
     (root/'stage'/name).write_text('theme')
     (root/'usr/share/plymouth/themes/callas'/name).write_text('theme')
    (root/'usr/share/plymouth/themes/callas/splash.png').write_text('image')
    personal_theme='[Daemon]\nTheme=personal\nShowDelay=3\nUseFirmwareBackground=true\n'
    (root/'etc/plymouth/plymouthd.conf').write_text(personal_theme)
    (root/'boot/grub/grub.cfg').write_text(entries.split("cat <<'MENU'\n",1)[1].rsplit('\nMENU',1)[0])
    for name in ('vmlinuz-linux','vmlinuz-linux-lts','initramfs-linux.img','initramfs-linux-lts.img'):(root/'boot'/name).write_text('fixture image')
    if changed.startswith('timeout-'):
     (root/'etc/default').mkdir()
     (root/'etc/default/grub').write_text('GRUB_TIMEOUT='+('3' if changed=='timeout-3' else '9')+'\n')
    if changed=='pending-grub':(root/'boot/grub/.callas-theme-pending').touch()
    if changed=='pending-initramfs':(root/'boot/.callas-initramfs-pending').touch()
    fake='''#!/bin/bash
printf '%s\n' "${0##*/}" >> "$TEST_ROOT/calls"
case ${0##*/} in
mkinitcpio) [[ $FAIL_INIT != 1 ]] ;;
grub-mkconfig) cp "$TEST_ROOT/boot/grub/grub.cfg" "$2" ;;
grub-script-check) [[ $FAIL_GRUB != 1 ]] ;;
findmnt) [[ $* != *FSTYPE* ]] && echo ABCD-1234 || echo vfat ;;
*) exit 0 ;;
esac
'''
    for name in ('mkinitcpio','grub-mkconfig','grub-script-check','mountpoint','findmnt'):
     p=root/'bin'/name;p.write_text(fake);p.chmod(0o755)
    for name in ('callas-kernel-check','callas-kernel-policy'):
     helper=root/'usr/local/libexec'/name;helper.write_text(fake);helper.chmod(0o755)
    prefix='''set -euo pipefail
grub_compativel=1
phase_needed() { return 0; }
phase_done() { echo completed > "$TEST_ROOT/completed"; }
erro() { echo "$*" >&2; exit 1; }
asset() {
  [[ $1 != plymouth/* || -e $TEST_ROOT/boot/.callas-initramfs-pending ]] || erro 'Marcador do Plymouth ainda ausente.'
  asset_changed=0
  [[ $1 != "$CHANGE_ASSET" ]] || asset_changed=1
}
'''
    fixture_phase=phase
    for path in ('/boot','/usr/share/','/usr/local/','/etc/'):fixture_phase=fixture_phase.replace(path,str(root)+path)
    code=prefix+copy+fixture_phase
    env=dict(os.environ,TEST_ROOT=str(root),CHANGE_ASSET=changed,FAIL_INIT='1' if fail=='init' else '0',FAIL_GRUB='1' if fail=='grub' else '0',PATH=str(root/'bin')+':'+os.environ['PATH'],CALLAS_RELEASE_DIR=str(root/'stage'),logstage=str(root/'logs'))
    result=subprocess.run(['bash','-c',code],env=env,capture_output=True,text=True)
    self.assertEqual(result.returncode==0,not fail,result.stdout+result.stderr)
    self.assertEqual((root/'etc/plymouth/plymouthd.conf').read_text(),personal_theme)
    if changed.startswith('timeout-'):
     self.assertEqual((root/'etc/default/grub').read_text(),'GRUB_TIMEOUT='+('3' if changed=='timeout-3' else '9')+'\n')
    calls=(root/'calls').read_text().splitlines()
    self.assertEqual(calls.count('mkinitcpio'),expected_init)
    self.assertEqual(calls.count('grub-mkconfig'),expected_grub)
    self.assertEqual((root/'completed').exists(),not fail)
    if fail:
     pending=root/('boot/.callas-initramfs-pending' if fail=='init' else 'boot/grub/.callas-theme-pending')
     self.assertTrue(pending.exists())
     env.update(FAIL_INIT='0',FAIL_GRUB='0',CHANGE_ASSET='')
     resumed=subprocess.run(['bash','-c',code],env=env,capture_output=True,text=True)
     self.assertEqual(resumed.returncode,0,resumed.stdout+resumed.stderr)
     self.assertFalse(pending.exists())
     self.assertTrue((root/'completed').exists())
     calls=(root/'calls').read_text().splitlines()
     self.assertEqual(calls.count('mkinitcpio'),2 if fail=='init' else 0)
     self.assertEqual(calls.count('grub-mkconfig'),2 if fail=='grub' else 0)

 def test_completion_reports_pending_for_brave_or_legacy_boot(self):
  text=(UP/'callas-config-update.sh').read_text()
  completion=text[text.index('pending_file='):text.index('# CALLAS OPTIONAL CODEX UPDATE')]
  completion=completion.replace('/usr/local/libexec/callas-version','version_fixture')
  completion=completion.replace('/usr/local/libexec/callas-kernel-check','kernel_fixture')
  script='''set -euo pipefail
ESTADO_DIR=$FIXTURE_ROOT
CALLAS_RELEASE_DIR=$FIXTURE_ROOT
CALLAS_RELEASE_REF=fixture
usuario=fixture
boot_nvidia_pending=0
id() { echo 1000; }
state_helper=(receipt_fixture)
receipt_fixture() { [[ $2 == "$PENDING_PHASE" ]]; }
kernel_fixture() { echo checked; }
version_fixture() { echo "$1" > "$FIXTURE_ROOT/status"; }
'''+completion+'\necho completed\n'
  for phase,layout in (('browser','1'), ('boot','0')):
   with self.subTest(phase=phase),tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    env=dict(os.environ,FIXTURE_ROOT=temp,PENDING_PHASE=phase,grub_compativel=layout)
    result=subprocess.run(['bash','-c',script],env=env,capture_output=True,text=True)
    self.assertEqual(result.returncode,2,result.stdout+result.stderr)
    self.assertNotIn('completed',result.stdout)
    self.assertEqual((root/'update-pending-1000').read_text(),phase+'\n')
    if phase=='boot':
     self.assertEqual((root/'status').read_text(),'--blocked\n')
     self.assertNotIn('checked',result.stdout)
    else:
     self.assertIn('checked',result.stdout)


 def test_session_update_does_not_interrupt_discord_or_kwin(self):
  source=(UP/'callas-config-update.sh').read_text()
  phase=source.split('# CALLAS_PHASE_BEGIN session\n',1)[1].split('# CALLAS_PHASE_END session\n',1)[0]
  for forbidden in ('start callas-janelas.service','restart callas-discord-memory.service',
      'restart callas-game-logs.service','callas-inicio-kde','kwriteconfig6','kwinrulesrc'):
   self.assertNotIn(forbidden,phase)
  self.assertIn('phase_done session',phase)
  self.assertIn('daemon-reload',phase)
  script='''set -Eeuo pipefail
usuario=fixture
home="$TEST_HOME"
phase_needed() { [[ $1 == session ]]; }
phase_done() { printf 'done %s\\n' "$1"; }
id() { echo 1000; }
como_usuario() { printf 'user-call %s\\n' "$*"; }
runuser() { printf 'runuser-call %s\\n' "$*"; }
aviso() { printf 'warning %s\\n' "$*"; }
'''+phase.replace('[[ -S "$runtime_sessao/bus" ]]','[[ ${TEST_ACTIVE_SESSION:-0} == 1 ]]')
  for active in ('0','1'):
   with self.subTest(active_session=active),tempfile.TemporaryDirectory() as temp:
    result=subprocess.run(['bash','-c',script],capture_output=True,text=True,
      env=dict(os.environ,TEST_HOME=temp,TEST_ACTIVE_SESSION=active))
    self.assertEqual(result.returncode,0,result.stdout+result.stderr)
    self.assertIn('done session',result.stdout)
    self.assertIn('Discord e memória de janelas preservados',result.stdout)
    self.assertNotIn(' start ',result.stdout)
    self.assertNotIn(' restart ',result.stdout)
    if active=='1':self.assertIn('daemon-reload',result.stdout)
    else:self.assertNotIn('daemon-reload',result.stdout)

if __name__=='__main__':unittest.main()
