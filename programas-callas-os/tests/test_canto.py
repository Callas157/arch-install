"""Central IA (antes Canto) na Central: instala o pacote de verdade numa pasta temporária, atualiza e remove."""
import re
import subprocess
import tarfile
import unittest
from unittest.mock import patch

from test_extras import ARCH, ROOT, ExtrasCase

PACKAGE = ROOT / 'canto/callas-canto.tar.gz'


class CantoTests(ExtrasCase):
    def setUp(self):
        super().setUp()
        self.put('CANTO_PACKAGE', PACKAGE)
        self.put('query', self.query)
        self.called = []

    def query(self, argv, **_options):
        self.called.append(argv[1:])
        return subprocess.run(argv, capture_output=True, text=True, check=True, env={'HOME': str(self.home)}).stdout

    def row(self):
        with patch.object(self.x, 'dependency_present', lambda _name: True):
            return next(row for row in self.x.rows(ARCH) if row['name'] == 'canto')

    def test_install_update_and_remove(self):
        self.x.install_canto()
        program = self.home / '.local/share/callas-canto/callas-canto'
        version = self.x.packaged_canto()
        self.assertEqual(self.query([str(program), '--version']).strip(), version)
        entry = (self.home / '.local/share/applications/callas-canto.desktop').read_text(encoding='utf-8')
        self.assertIn(f'Exec="{program}"', entry)
        self.assertIn('Name=Central IA\n', entry)
        self.assertIn(f'Icon={self.x.CANTO_ICON.stem}\n', entry)
        self.assertTrue(self.x.already_current({'name': 'canto', 'version': self.x.canto_version()}, ARCH))

        (program.parent / 'VERSION').write_text('0.9.0\n', encoding='utf-8')
        self.assertFalse(self.x.already_current({'name': 'canto', 'version': self.x.canto_version()}, ARCH))
        self.x.install_canto()
        self.assertEqual(self.x.canto_version(), version)

        kept = self.home / '.local/share/canto/conversas/a.json'
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text('{}', encoding='utf-8')
        self.x.remove('canto')
        self.assertIn(['--sair'], self.called)
        self.assertEqual(self.x.canto_version(), '')
        self.assertFalse(program.parent.exists() or self.x.CANTO_ENTRY.exists() or self.x.CANTO_ICON.exists())
        self.assertTrue(kept.is_file())

    def test_callas_os_update_renews_only_who_has_an_older_one(self):
        self.put('ULTRON_PACKAGE', self.home / 'nenhum')
        self.put('PERIPHERALS_PACKAGE', self.home / 'nenhum')
        self.x.update_programs()
        self.assertEqual(self.x.canto_version(), '')
        self.x.install_canto()
        (self.x.CANTO / 'VERSION').write_text('0.9.0\n', encoding='utf-8')
        self.x.update_programs()
        self.assertEqual(self.x.canto_version(), self.x.packaged_canto())
        # Updated by its own button from the time of the old name: the menu still gets the new name and icon.
        old = self.x.CANTO_ICON.with_name('callas-canto.svg')
        old.write_text('velho', encoding='utf-8')
        self.x.CANTO_ENTRY.write_text('[Desktop Entry]\nName=Canto\nIcon=callas-canto\n', encoding='utf-8')
        self.x.CANTO_ICON.unlink()
        self.x.update_programs()
        self.assertIn('Name=Central IA\n', self.x.CANTO_ENTRY.read_text(encoding='utf-8'))
        self.assertTrue(self.x.CANTO_ICON.is_file() and not old.exists())
        # Canto updated itself to something newer: the packaged one does not undo it.
        (self.x.CANTO / 'VERSION').write_text('99.10.0\n', encoding='utf-8')
        self.x.update_programs()
        self.assertEqual(self.x.canto_version(), '99.10.0')
        self.assertTrue(self.x.already_current({'name': 'canto', 'version': '99.10.0'}, ARCH))

    def test_update_leaves_a_record_with_what_changed(self):
        self.put('ULTRON_PACKAGE', self.home / 'nenhum'); self.put('PERIPHERALS_PACKAGE', self.home / 'nenhum')
        told = []
        self.put('tell_update', lambda *about: told.append(about))
        self.x.install_canto()
        self.x.update_programs()
        self.assertEqual(told, [])
        (self.x.CANTO / 'VERSION').write_text('1.5.0\n', encoding='utf-8')
        self.x.update_programs()
        title, before, after, news = told[0]
        self.assertEqual((title, before, after), ('Central IA', '1.5.0', self.x.packaged_canto()))
        self.assertEqual((news[0]['versao'], news[-1]['versao']), (self.x.packaged_canto(), '1.6.0'))

    def test_a_system_that_cannot_run_it_keeps_what_it_had(self):
        def broken(_argv, **_options):
            raise subprocess.CalledProcessError(1, 'callas-canto')
        self.put('query', broken)
        with self.assertRaisesRegex(RuntimeError, 'não roda'):
            self.x.install_canto()
        self.assertFalse(self.x.CANTO.exists())

    def test_package_matches_the_source(self):
        version = re.search(r'^version = "(.+)"', (ROOT / 'canto/Cargo.toml').read_text(encoding='utf-8'), re.M)[1]
        self.assertEqual(self.x.packaged_canto(), version)
        with tarfile.open(PACKAGE) as package:
            program = package.extractfile('app/callas-canto').read()
        self.assertTrue(program.startswith(b'\x7fELF'))
        self.assertNotIn(b'/home/', program)

    def test_the_whole_road_to_the_central_knows_the_package(self):
        for name in ('atualizador/callas-release.py', 'atualizador/callas-security.sh', 'atualizador/callas-update-gui-install.py',
                     'atualizador/callas-update-state.py', 'central/instalar-central.sh'):
            self.assertIn('callas-canto.tar.gz', (ROOT / name).read_text(encoding='utf-8'), name)


if __name__ == '__main__':
    unittest.main()
