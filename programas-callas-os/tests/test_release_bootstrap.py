"""Exercise the legacy bootstrap and shared mutation lock without network or root."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import unittest


UPDATER = Path(__file__).resolve().parents[1] / 'atualizador'
UPDATER_SCRIPT = (UPDATER / 'callas-config-update.sh').read_text()
RELEASE_FILE = 'programas-callas-os/atualizador/callas-release.py'
REF = 'a' * 40


class LegacyBootstrapTests(unittest.TestCase):
    def run_bootstrap(self, tampered):
        start = UPDATER_SCRIPT.index('if [[ -z ${CALLAS_RELEASE_DIR:-} ]]; then')
        end = UPDATER_SCRIPT.index('\nBASE_RAW=', start)
        block = UPDATER_SCRIPT[start:end]
        transport = '''set -Eeuo pipefail
erro() { echo "$*" >&2; exit 1; }
mktemp() { command mktemp -d "$FIXTURE_DIR/bootstrap.XXXXXXXX"; }
curl() { cp "$FIXTURE_DIR/release.py" "${@: -1}"; }
python() {
  shift
  /usr/bin/python3 -c '
import io, os, pathlib, sys, urllib.request
root = pathlib.Path(os.environ["FIXTURE_DIR"])
def response(request, **kwargs):
    url = request.full_url
    if url.endswith("/git/ref/heads/main"):
        resource = "ref.json"
    elif "/git/trees/" in url:
        resource = "tree.json"
    elif url.endswith("/callas-release.py"):
        resource = "release.py"
    else:
        raise AssertionError("Unexpected fixture URL " + url)
    stream = io.BytesIO((root / resource).read_bytes())
    stream.url = url
    return stream
urllib.request.urlopen = response
urllib.request.OpenerDirector.open = lambda self, *args, **kwargs: response(*args, **kwargs)
exec(compile(sys.stdin.buffer.read(), "<bootstrap fixture>", "exec"))
' "$@"
}
'''
        helper = b'''from pathlib import Path
def stage_files(destination, ref, **kwargs):
    Path(destination, 'callas-config-update.sh').write_text('echo staged-update')
'''
        digest = hashlib.sha1(b'blob ' + str(len(helper)).encode() + b'\0' + helper).hexdigest()
        tree = {'truncated': False, 'tree': [
            {'type': 'blob', 'mode': '100644', 'path': RELEASE_FILE, 'sha': digest},
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / 'ref.json').write_text(json.dumps({'object': {'sha': REF}}))
            (directory / 'tree.json').write_text(json.dumps(tree))
            if tampered:
                helper += b'\n# different fixture bytes\n'
            (directory / 'release.py').write_bytes(helper)
            return subprocess.run(['bash', '-c', transport + block],
                                  env=dict(os.environ, FIXTURE_DIR=tmp),
                                  capture_output=True, text=True, timeout=10)

    def test_legacy_bootstrap_executes_the_verified_helper(self):
        result = self.run_bootstrap(tampered=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('staged-update', result.stdout)

    def test_legacy_bootstrap_rejects_content_without_executing_it(self):
        result = self.run_bootstrap(tampered=True)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('blob', result.stderr)
        self.assertNotIn('staged-update', result.stdout)


class UpdateLockTests(unittest.TestCase):
    def test_waiting_stage_checks_current_ref_after_acquiring_lock(self):
        start = UPDATER_SCRIPT.index('exec 8>/run/put-update.lock')
        end = UPDATER_SCRIPT.index('\nmigration_active=1', start)
        block = UPDATER_SCRIPT[start:end]
        block = block.replace('/run/put-update.lock', '"$FIXTURE_LOCK"')
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            lock = stage / 'update.lock'
            ref = stage / 'ref'
            ref.write_text(REF)
            helper = (UPDATER / 'callas-release.py').read_text()
            start_main = helper.index('if __name__ == "__main__":')
            transport = '''def request(url):
    if url != API + '/git/ref/heads/main':
        raise AssertionError('Unexpected fixture URL ' + url)
    return json.dumps({'object': {'sha': Path(__file__).with_name('ref').read_text()}}).encode()

'''
            (stage / 'callas-release.py').write_text(helper[:start_main] + transport + helper[start_main:])
            (stage / 'callas-version.py').write_text("print('migration-begun')\n")
            env = dict(os.environ, FIXTURE_LOCK=str(lock), CALLAS_RELEASE_DIR=str(stage), CALLAS_RELEASE_REF=REF)
            with lock.open('w') as locked:
                fcntl.flock(locked, fcntl.LOCK_EX)
                with subprocess.Popen(['bash', '-ec', 'erro() { echo "$*" >&2; exit 1; }\n' + block],
                                      env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as updater:
                    try:
                        ready, _, _ = select.select([updater.stdout], [], [], 5)
                        self.assertTrue(ready, 'updater did not reach the shared lock')
                        self.assertIn('aguardando', updater.stdout.readline())
                        ref.write_text('b' * 40)
                    finally:
                        fcntl.flock(locked, fcntl.LOCK_UN)
                    stdout, stderr = updater.communicate(timeout=10)
            self.assertNotEqual(updater.returncode, 0, stdout + stderr)
            self.assertIn('revisão', stderr)
            self.assertNotIn('migration-begun', stdout)


if __name__ == '__main__':
    unittest.main()
