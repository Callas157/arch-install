import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'distribuicao'))
import distribution as dist
import package_release as packaging


class DistributionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.private = self.base / 'private.pem'
        self.public = self.base / 'public.pem'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'Ed25519', '-out', self.private], check=True)
        subprocess.run(['openssl', 'pkey', '-in', self.private, '-pubout', '-out', self.public], check=True)
        self.store = dist.Store(self.base / 'store', self.public)

    def release(self, tag, content=b'# Callas OS\n', *, extra=None):
        source = self.base / tag
        source.mkdir()
        bundle = source / dist.BUNDLE
        with zipfile.ZipFile(bundle, 'w') as archive:
            archive.writestr('instalar-arch.sh', content)
            if extra:
                archive.writestr(extra, b'outside')
        test = '-test.' in tag
        manifest = {
            'schema': 1,
            'channel': 'teste' if test else 'oficial',
            'tag': tag,
            'commit': hashlib.sha1(tag.encode()).hexdigest(),
            'notes': 'Notas da versão',
            'bundle': {'size': bundle.stat().st_size, 'sha256': hashlib.sha256(bundle.read_bytes()).hexdigest()},
            'files': {'instalar-arch.sh': {'size': len(content), 'sha256': hashlib.sha256(content).hexdigest()}},
        }
        (source / dist.MANIFEST).write_text(json.dumps(manifest))
        subprocess.run([
            'openssl', 'pkeyutl', '-sign', '-inkey', self.private, '-rawin',
            '-in', source / dist.MANIFEST, '-out', source / dist.SIGNATURE,
        ], check=True)
        return source

    def test_switch_downgrade_and_channel_scoped_offline_rollback(self):
        first = self.release('v3.28.0-test.9', b'first')
        second = self.release('v3.28.0-test.10', b'second')
        stable = self.release('v3.27.1', b'stable')
        self.store.apply(first, 'teste', switch=True)
        self.store.apply(second, 'teste')
        self.store.rollback('v3.28.0-test.9')
        self.assertEqual(self.store.state()['paused'], 'v3.28.0-test.10')
        self.assertEqual((self.store.current() / 'instalar-arch.sh').read_bytes(), b'first')
        with self.assertRaises(ValueError):
            self.store.apply(second, 'teste')
        self.store.apply(stable, 'oficial', switch=True)
        self.assertEqual(self.store.state()['installed']['tag'], 'v3.27.1')
        with self.assertRaises(ValueError):
            self.store.rollback('v3.28.0-test.9')
        self.assertEqual((self.store.current() / 'instalar-arch.sh').read_bytes(), b'stable')

    def test_invalid_signature_or_path_leaves_installed_state_unchanged(self):
        first = self.release('v3.27.0')
        self.store.apply(first, 'oficial')
        signed_traversal = self.release('v3.28.0', extra='../outside')
        unsigned = self.release('v3.28.1')
        (unsigned / dist.SIGNATURE).write_bytes(b'\0' * 64)
        for bad in [signed_traversal, unsigned]:
            with self.subTest(bad=bad.name), self.assertRaises(ValueError):
                self.store.apply(bad, 'oficial')
        self.assertEqual(self.store.state()['installed']['tag'], 'v3.27.0')
        self.assertFalse((self.base / 'outside').exists())

    def test_cached_payload_corruption_refuses_rollback(self):
        self.store.apply(self.release('v3.27.0'), 'oficial')
        path = self.store.current()
        self.store.apply(self.release('v3.28.0'), 'oficial')
        (path / 'instalar-arch.sh').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.store.rollback('v3.27.0')
        self.assertEqual(self.store.state()['installed']['tag'], 'v3.28.0')

    def test_release_changed_after_confirmation_is_rejected_before_bundle_download(self):
        from shutil import copyfile
        from unittest.mock import patch
        tag = 'v3.28.0-test.8'
        directory = self.release(tag)
        staging = self.base / 'download'
        staging.mkdir()

        def download(_tag, target, names):
            for name in names:
                copyfile(directory / name, target / name)

        with patch.object(dist, 'releases', return_value=[{'tag_name': tag}]), patch.object(dist, 'download', download):
            with self.assertRaisesRegex(ValueError, 'mudou após a confirmação'):
                dist.prepare_release('teste', tag, staging, self.public, commit='a' * 40)
        self.assertFalse((staging / dist.BUNDLE).exists())

    def test_promotion_keeps_bundle_bytes_and_checks_exact_commit(self):
        directory = self.release('v3.28.0-test.11', b'approved build')
        before = (directory / dist.BUNDLE).read_bytes()
        manifest = dist.verify_manifest(directory, self.public)
        with self.assertRaises(ValueError):
            packaging.promote(directory, self.public, 'v3.28.0', manifest['tag'], 'a' * 40, 'approval')
        packaging.promote(directory, self.public, 'v3.28.0', manifest['tag'], manifest['commit'], 'approval')
        packaging.sign(directory, self.private)
        approved = dist.verify_manifest(directory, self.public)
        self.assertEqual(approved['tag'], 'v3.28.0')
        self.assertEqual(approved['commit'], manifest['commit'])
        self.assertEqual((directory / dist.BUNDLE).read_bytes(), before)

    def test_bootstrap_check_only_extracts_verified_payload_without_running_installer(self):
        directory = self.release('v3.28.0-test.11', b'exit 93')
        manifest = dist.verify_manifest(directory, self.public)
        self.assertEqual(dist.bootstrap(directory, manifest, check_only=True), 0)
        self.assertEqual((directory / 'tree/instalar-arch.sh').read_bytes(), b'exit 93')

    def test_provider_uses_numeric_build_order_and_excludes_drafts(self):
        def release(tag, *, draft=False, pre=True):
            return {'tag_name': tag, 'draft': draft, 'prerelease': pre,
                    'assets': [{'name': name} for name in (dist.MANIFEST, dist.BUNDLE, dist.SIGNATURE)]}

        found = dist.select_releases([
            release('v3.28.0-test.9'), release('v3.28.0-test.10'),
            release('v3.28.0-test.11', draft=True), release('v3.29.0', pre=False),
        ], 'teste')
        self.assertEqual([entry['tag_name'] for entry in found], ['v3.28.0-test.10', 'v3.28.0-test.9'])

    def test_interrupted_pointer_commit_recovers_previous_snapshot(self):
        from unittest.mock import patch
        self.store.apply(self.release('v3.27.0'), 'oficial')
        update = self.release('v3.28.0', b'new')
        with patch.object(self.store, 'write_state', side_effect=OSError('disco cheio')):
            with self.assertRaises(OSError):
                self.store.apply(update, 'oficial')
        self.assertTrue(self.store.pending())
        self.assertEqual(self.store.state()['installed']['tag'], 'v3.27.0')
        self.store.recover()
        self.assertFalse(self.store.pending())
        self.assertEqual((self.store.current() / 'instalar-arch.sh').read_bytes(), b'# Callas OS\n')
