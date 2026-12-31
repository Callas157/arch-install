"""Offline preparation: concurrent transport, progress and fail-closed validation."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import urllib.response
from contextlib import redirect_stdout
from email.message import Message
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('preparation', ROOT/'atualizador/callas-release.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class PreparationTests(unittest.TestCase):
    def test_bootstrap_reuses_only_a_staged_helper_matching_the_verified_tree(self):
        name = 'programas-callas-os/atualizador/callas-release.py'
        body = b'# verified fixture\n'
        sha = hashlib.sha1(b'blob 19\0' + body).hexdigest()
        tree = {'tree': [{'path': name, 'type': 'blob', 'mode': '100644', 'sha': sha}]}
        for staged, downloads in ((body, 0), (b'# outdated\n', 1)):
            with (self.subTest(staged=staged), tempfile.TemporaryDirectory() as temp,
                  patch.object(release, 'FILES', (name,)), patch.object(release, 'request', return_value=body) as request):
                helper = Path(temp) / Path(name).name
                helper.write_bytes(staged)
                release.stage_files(temp, 'a' * 40, progress=False, tree=tree)
                self.assertEqual(helper.read_bytes(), body)
                self.assertEqual(request.call_count, downloads)

    def test_every_published_file_fits_the_download_limit(self):
        # 4.3.28 published a package larger than the limit, and no computer could update.
        for name in release.FILES:
            self.assertLessEqual((ROOT.parent / name).stat().st_size, release.MAX_DOWNLOAD, name)

    def test_query_limit_of_github_uses_the_list_of_git(self):
        ref, limit = 'c' * 40, 403

        def request(url):
            if url.startswith(release.API):
                raise urllib.error.HTTPError(url, limit, 'rate limit exceeded', {}, None)
            return f'003d{ref} refs/heads/main\n0000'.encode()
        tree = {'tree': []}
        with patch.object(release, 'request', request), patch.object(release, 'git_tree', return_value=tree) as listed:
            self.assertEqual(release.resolve_ref(), ref)
            self.assertIs(release.published_tree(ref), tree)
            limit = 500  # Any other failure still stops the update.
            for action in (release.resolve_ref, lambda: release.published_tree(ref)):
                with self.assertRaises(urllib.error.HTTPError): action()
        listed.assert_called_once_with(ref)

    def test_release_request_does_not_follow_a_redirect(self):
        start = release.API + '/git/ref/heads/main'
        redirected = 'https://example.org/ref.json'
        seen = []

        class FixtureHttps(urllib.request.HTTPSHandler):
            def https_open(self, req):
                seen.append(req.full_url)
                headers = Message()
                if req.full_url == start:
                    headers['Location'] = redirected
                    response = urllib.response.addinfourl(io.BytesIO(), headers, start, 302)
                    response.msg = 'Found'
                    return response
                response = urllib.response.addinfourl(io.BytesIO(b'{}'), headers, redirected, 200)
                response.msg = 'OK'
                return response

        build = urllib.request.build_opener

        def fixture_opener(*handlers):
            return build(FixtureHttps(), urllib.request.ProxyHandler({}), *handlers)

        with (patch.object(urllib.request, '_opener', fixture_opener()),
              patch.object(urllib.request, 'build_opener', fixture_opener)):
            with self.assertRaisesRegex(ValueError, 'Redirecionamento'):
                release.request(start)
        self.assertEqual(seen, [start])

    def test_installation_can_prepare_silently_without_disabling_blob_verification(self):
        name='programas-callas-os/a.py'
        body=b'# verified fixture\n'
        sha=hashlib.sha1(b'blob 19\0'+body).hexdigest()
        tree={'tree':[{'path':name,'type':'blob','mode':'100644','sha':sha}]}
        for corrupt in (False,True):
            with self.subTest(corrupt=corrupt),tempfile.TemporaryDirectory() as temp:
                output=io.StringIO()
                def request(url):
                    if '/git/trees/' in url:return json.dumps(tree).encode()
                    return b'# tampered\n' if corrupt else body
                with patch.object(release,'FILES',(name,)),patch.object(release,'request',request),redirect_stdout(output):
                    if corrupt:
                        with self.assertRaisesRegex(ValueError,'blob'):
                            release.stage_files(temp,'a'*40,progress=False)
                        self.assertFalse((Path(temp)/'a.py').exists())
                    else:
                        release.stage_files(temp,'a'*40,progress=False)
                        self.assertEqual((Path(temp)/'a.py').read_bytes(),body)
                self.assertEqual(output.getvalue(),'')

    def test_downloads_overlap_and_report_progress_before_waiting(self):
        names = ('programas-callas-os/a.py', 'programas-callas-os/b.py')
        barrier = threading.Barrier(2)
        output = io.StringIO()
        body = b'# verified fixture\n'
        sha = hashlib.sha1(b'blob 19\0' + body).hexdigest()
        tree = {'tree': [{'path': name, 'type': 'blob', 'mode': '100644', 'sha': sha} for name in names]}
        def request(url):
            if '/git/trees/' in url:
                self.assertTrue(output.getvalue(), 'preparation must respond before the network')
                return json.dumps(tree).encode()
            barrier.wait(timeout=2)
            return body
        with tempfile.TemporaryDirectory() as temp, patch.object(release, 'FILES', names), patch.object(release, 'request', request), redirect_stdout(output):
            release.stage_files(temp, 'a'*40)
            self.assertEqual((Path(temp)/'a.py').read_bytes(), body)
            self.assertEqual((Path(temp)/'b.py').read_bytes(), body)
            self.assertIn('2/2', output.getvalue())

    def test_invalid_download_never_reaches_migration(self):
        name = 'programas-callas-os/a.py'
        tree = {'tree': [{'path': name, 'type': 'blob', 'mode': '100644', 'sha': 'b'*40}]}
        def request(url):
            return json.dumps(tree).encode() if '/git/trees/' in url else b'print("tampered")\n'
        with tempfile.TemporaryDirectory() as temp, patch.object(release, 'FILES', (name,)), patch.object(release, 'request', request), patch.object(release.subprocess, 'run') as execute:
            with self.assertRaisesRegex(ValueError, 'blob'):
                release.stage_files(temp, 'a'*40)
            self.assertFalse((Path(temp)/'a.py').exists())
            execute.assert_not_called()


if __name__ == '__main__':
    unittest.main()
