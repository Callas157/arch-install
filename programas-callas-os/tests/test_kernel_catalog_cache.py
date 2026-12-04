import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'atualizador/callas-kernel-policy.py'
SPEC = importlib.util.spec_from_file_location('kernel_policy', SOURCE)
policy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(policy)


class KernelCatalogCacheTests(unittest.TestCase):
    def test_local_catalog_does_not_wait_for_network(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(policy.Path, 'home', return_value=Path(tmp)):
            with patch.object(policy, 'kernel_catalog', return_value={'7.3-1': {}, '7.2-1': {}}) as remote:
                self.assertEqual(policy.catalog_state(), ([], True, ''))
                remote.assert_not_called()
                self.assertEqual(policy.catalog_state(refresh=True), (['7.3-1', '7.2-1'], False, ''))
                self.assertEqual(policy.catalog_state(), (['7.3-1', '7.2-1'], False, ''))
                remote.assert_called_once()

    def test_offline_refresh_keeps_old_entries_and_cleanup_removes_metadata(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(policy.Path, 'home', return_value=Path(tmp)):
            with patch.object(policy, 'kernel_catalog', return_value={'7.3-1': {}}):
                policy.catalog_state(refresh=True)
            with patch.object(policy, 'kernel_catalog', side_effect=OSError('offline')):
                versions, stale, error = policy.catalog_state(refresh=True)
            self.assertEqual(versions, ['7.3-1'])
            self.assertTrue(stale)
            self.assertTrue(error)
            policy.kernel_cache().unlink()
            self.assertEqual(policy.catalog_state(), ([], True, ''))

    def test_cache_size_and_content_are_bounded(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(policy.Path, 'home', return_value=Path(tmp)):
            cache = policy.kernel_cache()
            cache.parent.mkdir(parents=True)
            cache.write_bytes(b'z' * (policy.KERNEL_CACHE_BYTES + 1))
            self.assertEqual(policy.catalog_state(), ([], True, ''))
            with patch.object(policy, 'kernel_catalog', return_value={f'{n}-1': {} for n in range(10000)}):
                versions, _, _ = policy.catalog_state(refresh=True)
            self.assertLessEqual(len(versions), policy.KERNEL_CACHE_VERSIONS)
            self.assertLessEqual(cache.stat().st_size, policy.KERNEL_CACHE_BYTES)
