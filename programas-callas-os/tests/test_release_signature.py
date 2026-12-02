import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / 'atualizador/callas-release.py'
spec = importlib.util.spec_from_file_location('signed_release', PATH)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class ManifestTransportTests(unittest.TestCase):
    def test_manifest_and_signature_download_from_the_same_commit_scoped_tag(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ref = 'a' * 40
            with patch.object(release, 'request', side_effect=[b'manifest', b'signature']) as request:
                release.fetch_manifest(root, ref)
            base = release.RAW + '/callas-assinatura-' + ref + '/'
            self.assertEqual([call.args[0] for call in request.call_args_list],
                             [base + 'callas-manifest.json', base + 'callas-manifest.json.sig'])
            self.assertEqual((root / 'callas-manifest.json').read_bytes(), b'manifest')
            self.assertEqual((root / 'callas-manifest.json.sig').read_bytes(), b'signature')


@unittest.skipUnless(shutil.which('gpg'), 'OpenPGP tools unavailable')
class ReleaseSignatureTests(unittest.TestCase):
    def test_real_signature_and_tampered_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gpg = ['gpg', '--homedir', directory, '--batch']
            subprocess.run([*gpg, '--passphrase', '', '--quick-generate-key',
                            'Callas test <test@example.invalid>', 'ed25519', 'sign', '1d'],
                           check=True, capture_output=True)
            keyring = root / 'keyring.gpg'
            keyring.write_bytes(subprocess.check_output([*gpg, '--export']))
            manifest = root / 'callas-manifest.json'
            ref = 'a' * 40
            sha = hashlib.sha256(b'fixture').hexdigest()
            manifest.write_text(json.dumps({'commit': ref, 'sha256': {'instalar-arch.sh': sha}}))
            subprocess.run([*gpg, '--detach-sign', str(manifest)], check=True, capture_output=True)
            with patch.object(release, 'RELEASE_KEYRING', keyring):
                self.assertEqual(release.verify_manifest(root, ref), {'instalar-arch.sh': sha})
                with self.assertRaises(ValueError):
                    release.verify_manifest(root, 'b' * 40)
                changed = b'# different payload'
                name = 'instalar-arch.sh'
                git_hash = hashlib.sha1(b'blob ' + str(len(changed)).encode() + b'\0' + changed).hexdigest()
                tree = {'tree': [{'type': 'blob', 'mode': '100644', 'path': name, 'sha': git_hash}]}
                with patch.object(release, 'FILES', (name,)), \
                     patch.object(release, 'fetch_manifest'), \
                     patch.object(release, 'request', return_value=changed):
                    with self.assertRaisesRegex(ValueError, 'manifesto assinado'):
                        release.stage_files(root, ref, tree=tree, progress=False)
                    self.assertFalse((root / name).exists())
                manifest.write_bytes(manifest.read_bytes() + b' ')
                with self.assertRaises(subprocess.CalledProcessError):
                    release.verify_manifest(root, ref)
