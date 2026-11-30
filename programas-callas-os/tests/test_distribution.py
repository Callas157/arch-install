import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile
import sys
from unittest.mock import patch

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

    def release(self, tag, content=b'# Callas OS\n', *, extra=None, runtime_protocol=dist.RUNTIME_PROTOCOL):
        source = self.base / tag
        source.mkdir()
        bundle = source / dist.BUNDLE
        with zipfile.ZipFile(bundle, 'w') as archive:
            archive.writestr('instalar-arch.sh', content)
            if extra:
                archive.writestr(extra, b'outside')
        test = '-test.' in tag
        manifest = {
            'schema': 1, 'runtime_protocol': runtime_protocol,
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

    def test_managed_files_are_activated_restored_and_protected_from_conflicts(self):
        root = self.base / 'system'
        root.mkdir()
        live = root / 'usr/local/libexec/example'
        live.parent.mkdir(parents=True)
        live.write_bytes(b'legacy')
        store = dist.Store(self.base / 'store', self.public, target=root)

        def project(payload, destination):
            path = destination / live.relative_to(root)
            path.parent.mkdir(parents=True)
            path.write_bytes((payload / 'instalar-arch.sh').read_bytes())
            path.chmod(0o755)

        first = self.release('v3.28.0-test.1', b'first')
        second = self.release('v3.28.0-test.2', b'second')
        with patch.object(dist, 'project_runtime', project):
            with self.assertRaisesRegex(ValueError, 'fora do controle'):
                store.apply(first, 'teste')
            self.assertEqual(live.read_bytes(), b'legacy')
            store.apply(first, 'teste', replace_existing=True)
            self.assertEqual(live.read_bytes(), b'first')
            self.assertEqual(live.stat().st_mode & 0o777, 0o755)
            with patch.object(store, 'write_state', side_effect=OSError('disco cheio')):
                with self.assertRaises(OSError):
                    store.apply(second, 'teste')
            self.assertFalse(store.pending())
            self.assertEqual(live.read_bytes(), b'first')
            with patch.object(store, 'write_state', side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    store.apply(second, 'teste')
            self.assertTrue(store.pending())
            self.assertEqual(live.read_bytes(), b'second')
            store.recover()
            self.assertEqual(live.read_bytes(), b'first')
            self.assertEqual(store.state()['installed']['tag'], 'v3.28.0-test.1')
            store.apply(second, 'teste')
            self.assertEqual(live.read_bytes(), b'second')
            live.write_bytes(b'local change')
            with self.assertRaisesRegex(ValueError, 'modificado'):
                store.rollback('v3.28.0-test.1')
            self.assertEqual(live.read_bytes(), b'local change')
            live.write_bytes(b'second')
            store.rollback('v3.28.0-test.1')
            self.assertEqual(live.read_bytes(), b'first')
            self.assertEqual(store.state()['paused'], 'v3.28.0-test.2')

    def test_clean_registration_requires_installer_identity_and_seeds_rollback_cache(self):
        target = self.base / 'system'
        identity = target / 'etc/callas-os/release.json'
        identity.parent.mkdir(parents=True)
        bundle = self.release('v3.28.0-test.1')
        manifest = dist.verify_manifest(bundle, self.public)
        identity.write_text(json.dumps({'status': 'complete', 'version': '3.28.0', 'release': 'a' * 40}))
        with self.assertRaisesRegex(ValueError, 'commit'):
            dist.register_installation(bundle, manifest, self.public, target)
        identity.write_text(json.dumps({'status': 'complete', 'version': '3.28.0', 'release': manifest['commit']}))

        def project(payload, destination):
            destination.mkdir()
            (destination / 'installed').write_bytes((payload / 'instalar-arch.sh').read_bytes())

        with patch.object(dist, 'project_runtime', project):
            dist.register_installation(bundle, manifest, self.public, target)
        key = target / dist.CHANNEL_KEYS['teste'].relative_to('/')
        store = dist.Store(target / dist.STORE_PATH.relative_to('/'), key, target=target)
        self.assertEqual(key.read_bytes(), self.public.read_bytes())
        self.assertEqual(store.state()['installed']['tag'], 'v3.28.0-test.1')
        self.assertEqual((target / 'installed').read_bytes(), b'# Callas OS\n')
        self.assertTrue(store.check_snapshot(manifest['tag'], manifest['commit'], manifest['bundle']['sha256']))

    def test_channel_adoption_rejects_silent_legacy_downgrade(self):
        target = self.base / 'system'
        identity = target / 'etc/callas-os/release.json'
        identity.parent.mkdir(parents=True)
        identity.write_text(json.dumps({'status': 'complete', 'version': '3.29.0'}))
        store = dist.Store(self.base / 'store', self.public, target=target)
        with self.assertRaisesRegex(ValueError, 'anterior'):
            store.apply(self.release('v3.28.0-test.22'), 'teste')
        self.assertIsNone(store.state()['installed'])

    def test_old_pilot_bundle_cannot_replace_the_signed_update_dispatcher(self):
        pilot = self.release('v3.28.0-test.1', runtime_protocol=None)
        self.store.apply(pilot, 'teste')
        target = self.base / 'system'
        target.mkdir()
        store = dist.Store(self.base / 'store', self.public, target=target)
        active = self.release('v3.28.0-test.2')

        def project(payload, destination):
            destination.mkdir()
            (destination / 'installed').write_bytes((payload / 'instalar-arch.sh').read_bytes())

        with patch.object(dist, 'project_runtime', project):
            store.apply(active, 'teste')
            with self.assertRaisesRegex(ValueError, 'compatível'):
                store.rollback('v3.28.0-test.1')
        self.assertEqual(store.state()['installed']['tag'], 'v3.28.0-test.2')

    def test_promoted_bundle_requires_the_official_anchor_even_with_same_payload(self):
        test = self.release('v3.28.0-test.22')
        manifest = dist.verify_manifest(test, self.public)
        official_private = self.base / 'official.pem'
        official_public = self.base / 'official.pub'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'Ed25519', '-out', official_private], check=True)
        subprocess.run(['openssl', 'pkey', '-in', official_private, '-pubout', '-out', official_public], check=True)
        store = dist.Store(self.base / 'store', None)
        with patch.object(dist, 'CHANNEL_KEYS', {'teste': self.public, 'oficial': official_public}):
            store.apply(test, 'teste')
            packaging.promote(test, self.public, 'v3.28.0', manifest['tag'], manifest['commit'], 'approval')
            packaging.sign(test, self.private)
            with self.assertRaisesRegex(ValueError, 'Assinatura'):
                store.apply(test, 'oficial', switch=True)
            packaging.sign(test, official_private)
            store.apply(test, 'oficial', switch=True)
            installed = store.state()['installed']
            self.assertEqual(installed['channel'], 'oficial')
            self.assertEqual(installed['sha256'], manifest['bundle']['sha256'])
            self.assertEqual(store.check_snapshot(installed['tag'], installed['commit'], installed['sha256'])['channel'],
                             'oficial')
