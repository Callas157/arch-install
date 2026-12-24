"""Execute the installer's real download planning with a simulated pacman."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SOURCE = (Path(__file__).resolve().parents[2] / 'instalar-arch.sh').read_text(encoding='utf-8')
GIB = 1024 ** 3

PACMAN = r"""#!/usr/bin/python3
import os, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ['EVENTS'], 'a') as events:
    events.write('pacman ' + ' '.join(args) + '\n')
if '-Spdd' in args:
    for name in args[args.index('--') + 1:]:
        print(name, os.environ.get('LIB32', '630.10-1') if name.startswith('lib32') else '630.10-1')
elif '-Sp' in args:
    print(os.environ['DOWNLOAD'], 'extra/base')
elif '-Si' in args:
    print('Name            : base\nInstalled Size  : ' + os.environ['INSTALLED'] + ' GiB')
elif '-Sw' in args or '-Swdd' in args:
    cache = Path(args[args.index('--cachedir') + 1])
    count = Path(os.environ['EVENTS'] + '.count')
    done = int(count.read_text()) if count.exists() else 0
    count.write_text(str(done + 1))
    if done < int(os.environ.get('FAILURES', '0')):
        sys.exit(1)
    if 'nvidia-utils' in args:
        (cache / 'nvidia-utils-630.10-1-x86_64.pkg.tar.zst').touch()
"""


def between(start, end):
    return SOURCE[SOURCE.index(start):SOURCE.index(end)]


class InstallerDownloadTests(unittest.TestCase):
    def plan(self, *, memory, disk=100, nvidia=0, **extra):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tools = root / 'bin'
            tools.mkdir()
            events = root / 'events'
            events.touch()
            scripts = {
                'pacman': PACMAN,
                'df': f'#!/bin/sh\necho Avail\necho {int(memory / 2 * GIB)}\n',
                'blockdev': f'#!/bin/sh\necho {int(disk * GIB)}\n',
                'sleep': '#!/bin/sh\n',
                'python': '#!/bin/sh\necho "python $*" >> "$EVENTS"\n',
            }
            for name, content in scripts.items():
                (tools / name).write_text(content)
                (tools / name).chmod(0o755)
            (root / 'VERSION').write_text('9.9.9\n')
            (root / 'pacman.conf').write_text('[options]\nCacheDir = /old\n')
            (root / 'meminfo').write_text(f'MemAvailable: {int(memory * GIB / 1024)} kB\n')
            block = (between('# A pilha vem dos mesmos repositórios', '# Dependências gráficas do Steam.')
                     + 'CALLAS_BASE_PACKAGES=(base "${CALLAS_NVIDIA_PACKAGES[@]}")\n'
                     + between('CALLAS_PACSTRAP_CONFIG=', '# Revalida TODOS os dispositivos')
                     + 'printf "DISK_CACHE=%s\\n" "$CALLAS_DISK_CACHE"\n'
                     + 'cat "$CALLAS_PACSTRAP_CONFIG"\nrm -rf -- "$CALLAS_PACKAGE_CACHE"\n')
            block = block.replace('/etc/pacman.conf', str(root / 'pacman.conf')).replace(
                '/proc/meminfo', str(root / 'meminfo'))
            env = {**os.environ, 'PATH': f'{tools}:/usr/bin:/bin', 'EVENTS': str(events),
                   'DOWNLOAD': str(3 * GIB), 'INSTALLED': '10.00', **extra}
            result = subprocess.run(
                ['bash', '-c', f'set -Eeuo pipefail\nNVIDIA={nvidia}\nDISCO=/dev/vda\n'
                 f'CALLAS_SECURITY_TMP={root}\nCALLAS_PREFLIGHT_DB={root}/db\n' + block],
                capture_output=True, text=True, env=env, timeout=30)
            return result, events.read_text()

    def test_enough_memory_downloads_the_base_before_formatting(self):
        result, events = self.plan(memory=16)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('DISK_CACHE=0', result.stdout)
        self.assertIn('-Sw --noconfirm --disable-download-timeout -- base', events)
        self.assertIn('CacheDir = /tmp/callas-pacman-cache.', result.stdout)
        self.assertNotIn('CacheDir = /old', result.stdout)

    def test_small_vm_continues_with_the_disk_cache(self):
        for memory in (2, 4, 5):
            with self.subTest(memory=memory):
                result, events = self.plan(memory=memory, disk=25)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('DISK_CACHE=1', result.stdout)
                self.assertNotIn('-Sw ', events)

    def test_small_disk_is_refused_before_formatting(self):
        result, events = self.plan(memory=16, disk=15)
        self.assertEqual(result.returncode, 1)
        self.assertIn('Nenhum disco foi formatado', result.stderr)
        self.assertNotIn('-Sw', events)

    def test_interrupted_download_is_retried_and_then_fails_closed(self):
        result, events = self.plan(memory=16, FAILURES='2')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(events.count('-Sw '), 3)
        result, _ = self.plan(memory=16, FAILURES='3')
        self.assertEqual(result.returncode, 1)
        self.assertIn('Nenhum disco foi formatado', result.stderr)

    def test_current_repository_driver_is_checked_against_the_gpu(self):
        for memory in (4, 16):
            with self.subTest(memory=memory):
                result, events = self.plan(memory=memory, nvidia=1)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertRegex(events, r'--nvidia-check-package \S+/nvidia-utils-630\.10-1-x86_64\.pkg\.tar\.zst 630\.10\n')

    def test_mixed_driver_versions_stop_before_formatting(self):
        result, events = self.plan(memory=16, nvidia=1, LIB32='620.85.02-1')
        self.assertEqual(result.returncode, 1)
        self.assertIn('Nenhum disco foi alterado', result.stderr)
        self.assertNotIn('-Sw', events)


if __name__ == '__main__':
    unittest.main()
