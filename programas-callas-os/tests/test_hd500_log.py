"""The disk helper runs as root; its log lives in a user-writable directory."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'ferramentas/callas-hd500-reparar.sh'


class LogTests(unittest.TestCase):
    def test_log_is_created_and_written_only_as_the_desktop_user(self):
        text = SCRIPT.read_text()
        block = text[text.index('LOG='):text.index('fail(){')]
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); home = base / 'home'; home.mkdir()
            binaries = base / 'bin'; binaries.mkdir()
            shim = binaries / 'runuser'
            shim.write_text('#!/bin/bash\n[[ $1 == -u && $2 == fixture && $3 == -- ]] || exit 9\n'
                            'shift 3\necho "$1" >> "$CALLS"\nAS_USER=1 exec "$@"\n')
            # Any direct call would run as root against a path the user controls.
            for name in ('touch', 'chown', 'tee', 'mktemp'):
                wrapper = binaries / name
                wrapper.write_text(f'#!/bin/bash\n[[ -n ${{AS_USER:-}} ]] || {{ echo "{name}" >> "$ROOTCALLS"; exit 9; }}\n'
                                   f'exec /usr/bin/{name} "$@"\n')
                wrapper.chmod(0o755)
            shim.chmod(0o755)
            root_calls = base / 'root'
            subprocess.run(['bash', '-c', 'set -Eeuo pipefail\nOWNER=fixture; HOME_USER="$H"\n' + block +
                            '\necho resultado\nexec >&- 2>&-\nwait'],
                           env=dict(os.environ, PATH=f'{binaries}:/usr/bin:/bin', H=str(home),
                                    CALLS=str(base / 'calls'), ROOTCALLS=str(root_calls)),
                           check=False, capture_output=True, timeout=20)
            self.assertFalse(root_calls.exists(), root_calls.exists() and root_calls.read_text())
            logs = list(home.glob('callas-hd500-*.log'))
            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0].read_text(), 'resultado\n')


if __name__ == '__main__': unittest.main()
