"""Run the installer's own git client against a real git server process (offline)."""
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

SOURCE = (Path(__file__).resolve().parents[2] / 'instalar-arch.sh').read_text(encoding='utf-8')
RESOLVER = SOURCE.split("<<'CALLAS_REF'\n", 1)[1].split('\nCALLAS_REF\n', 1)[0]
CLIENT = SOURCE[SOURCE.index('def apply_delta('):SOURCE.index('tree = commit_tree()\n')]


def git(folder, *arguments, **options):
    return subprocess.run(['git', '-C', str(folder), '-c', 'user.name=t', '-c', 'user.email=t@t', *arguments],
                          check=True, capture_output=True, **options).stdout


class InstallerCommitTreeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.repo = Path(cls.temp.name) / 'repo'
        cls.repo.mkdir()
        git(cls.repo, 'init', '-q')
        git(cls.repo, 'config', 'uploadpack.allowFilter', 'true')
        git(cls.repo, 'config', 'uploadpack.allowAnySHA1InWant', 'true')
        # Two nearly equal folders make the server send one as a delta of the other.
        for folder in ('um/dentro', 'dois'):
            (cls.repo / folder).mkdir(parents=True)
            for number in range(300):
                (cls.repo / folder / f'arquivo-{number:03}').write_text(f'{number}\n')
        (cls.repo / 'dois/só aqui.txt').write_text('acento\n')
        (cls.repo / 'executar.sh').write_text('#!/bin/sh\n')
        (cls.repo / 'executar.sh').chmod(0o755)
        (cls.repo / 'atalho').symlink_to('executar.sh')
        git(cls.repo, 'add', '-A')
        git(cls.repo, 'commit', '-qm', 'um')
        cls.old = git(cls.repo, 'rev-parse', 'HEAD').decode().strip()
        (cls.repo / 'executar.sh').write_text('#!/bin/sh\necho dois\n')
        git(cls.repo, 'commit', '-qam', 'dois')
        git(cls.repo, 'gc', '-q')
        cls.ref = git(cls.repo, 'rev-parse', 'HEAD').decode().strip()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def client(self, ref, change=lambda data: data):
        def download(url, body=None):
            self.assertEqual(url, 'https://github.com/x.git/git-upload-pack')
            self.sent = subprocess.run(['git', 'upload-pack', '--stateless-rpc', str(self.repo)], input=body,
                                       check=True, capture_output=True).stdout
            return change(self.sent)
        import hashlib
        import zlib
        scope = {'hashlib': hashlib, 'zlib': zlib, 'ref': ref, 'download': download,
                 'repository': 'https://github.com/x.git'}
        exec(CLIENT, scope)
        return scope

    def expected(self, ref):
        rows = []
        for record in git(self.repo, 'ls-tree', '-rz', ref).split(b'\0')[:-1]:
            metadata, name = record.split(b'\t', 1)
            mode, kind, sha = metadata.decode().split()
            rows.append({'path': name.decode(), 'mode': mode, 'type': kind, 'sha': sha})
        return rows

    def test_list_is_identical_to_git(self):
        for ref in (self.ref, self.old):
            with self.subTest(ref=ref):
                by_path = lambda rows: sorted(rows, key=lambda row: row['path'])
                self.assertEqual(by_path(self.client(ref)['commit_tree']()['tree']), by_path(self.expected(ref)))
                self.assertNotIn(b'acento', self.sent)

    def test_server_really_sent_a_delta(self):
        scope, calls = self.client(self.ref), []
        original = scope['apply_delta']
        scope['apply_delta'] = lambda base, delta: calls.append(1) or original(base, delta)
        scope['commit_tree']()
        self.assertTrue(calls)

    def test_another_commit_is_refused(self):
        scope = self.client(self.ref)
        objects = scope['commit_objects']()
        scope['commit_objects'] = lambda: objects
        scope['ref'] = self.old
        with self.assertRaisesRegex(RuntimeError, 'não corresponde ao commit'):
            scope['commit_tree']()

    def test_changed_object_is_refused(self):
        scope = self.client(self.ref)
        objects = scope['commit_objects']()
        import hashlib
        for name, (kind, content) in objects.items():
            with self.subTest(kind=kind, name=name):
                changed = dict(objects)
                del changed[name]
                content += b'x'
                sha = hashlib.sha1(kind + b' ' + str(len(content)).encode() + b'\0' + content).hexdigest()
                changed[sha] = kind, content
                scope['commit_objects'] = lambda: changed
                with self.assertRaisesRegex(RuntimeError, 'não corresponde ao commit'):
                    scope['commit_tree']()

    def test_any_damaged_or_cut_download_never_changes_the_list(self):
        good = self.client(self.ref)['commit_tree']()
        size = len(self.sent)
        for position in range(0, size, max(1, size // 200)):
            def flip(data):
                return data[:position] + bytes([data[position] ^ 0x55]) + data[position + 1:]
            for change in (flip, lambda data: data[:position]):
                try:
                    result = self.client(self.ref, change)['commit_tree']()
                except Exception:
                    continue
                self.assertEqual(result, good)

    def test_missing_commit_is_refused(self):
        with self.assertRaises(Exception):
            self.client('a' * 40, lambda data: b'0031ERR upload-pack: not our ref ' + b'a' * 16)['commit_tree']()

    def resolve(self, answer):
        with mock.patch('urllib.request.urlopen', return_value=io.BytesIO(answer)) as opened, \
                mock.patch('sys.stdout', new_callable=io.StringIO) as output:
            exec(RESOLVER, {})
        self.assertEqual(opened.call_args[0][0].host, 'github.com')
        return output.getvalue().strip()

    def test_newest_commit_comes_from_the_git_address(self):
        answer = subprocess.run(['git', 'upload-pack', '--stateless-rpc', '--advertise-refs', str(self.repo)],
                                check=True, capture_output=True).stdout
        branch = git(self.repo, 'symbolic-ref', 'HEAD').strip()
        answer = answer.replace(b' ' + branch + b'\n', b' refs/heads/main\n')
        self.assertEqual(self.resolve(answer), self.ref)
        with self.assertRaises(SystemExit):
            self.resolve(b'0000')
        with self.assertRaises(SystemExit):
            self.resolve(b'003d' + b'a' * 40 + b' refs/heads/main-antiga\n')

    def test_installer_never_asks_the_limited_api(self):
        self.assertNotIn('api.github.com', SOURCE)


if __name__ == '__main__':
    unittest.main()
