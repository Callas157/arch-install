from configparser import ConfigParser
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree


SOURCE = Path(__file__).resolve().parents[1] / 'temas/callas-dolphin.py'
DOLPHIN = runpy.run_path(str(SOURCE))


class DolphinGlassTests(unittest.TestCase):
    def test_uses_neutral_paint_for_the_background_and_accent_for_selection(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            template = root / 'stock'
            template.mkdir()
            stock_config = '[%General]\n[GeneralColors]\n[Hacks]\n[Focus]\nframe=true\nframe.element=focus\n[ItemView]\n[Toolbar]\n[Tab]\n[MenuItem]\n'
            stock_svg = ('<svg xmlns="http://www.w3.org/2000/svg">'
                         '<rect id="itemview-toggled" style="fill:#5294e2"/>'
                         '<rect id="dock-normal" style="fill:#383c4a"/>'
                         '</svg>')
            for name in ('KvArcDark', 'KvCurves3d1'):
                (template / f'{name}.kvconfig').write_text(stock_config)
                (template / f'{name}.svg').write_text(stock_svg)
            palette = {'surface': '#4a3922', 'background': '#252329', 'accent': '#f59e0b', 'highlight': '#ffbd63'}
            with patch('subprocess.run'):
                self.assertTrue(DOLPHIN['configure'](root / 'Kvantum', palette, template=template))

            theme = root / 'Kvantum/CallasOSGlassDolphin/CallasOSGlassDolphin'
            config = ConfigParser(interpolation=None)
            config.read(theme.with_suffix('.kvconfig'))
            self.assertEqual(config['GeneralColors']['window.color'], '#252329')
            self.assertEqual(config['%General']['reduce_window_opacity'], '0')
            self.assertTrue(config['%General'].getboolean('shadowless_popup'))
            self.assertEqual(config['ItemView']['text.press.color'], '#15151a')
            self.assertEqual(dict(config['Focus']), {'frame': 'false', 'interior': 'false'})
            self.assertEqual(config['WindowTranslucent']['interior.element'], 'callas-window')
            self.assertEqual(config.get('DialogTranslucent', 'interior.element', fallback=None), 'callas-window')

            elements = {item.get('id'): item for item in ElementTree.parse(theme.with_suffix('.svg')).iter()}
            # Popups are round, and the blur behind them follows the same curve.
            for group, blur, state in (('Menu', 'menu_blur_radius', 'normal'), ('ToolTip', 'tooltip_blur_radius', 'normal'),
                                       ('MenuItem', None, 'toggled'), ('Tab', None, 'toggled')):
                element = config[group]['interior.element']
                self.assertEqual(config[group]['frame.element'], element)
                self.assertIn(f'{element}-{state}', elements)
                for piece in ('top', 'right', 'bottom', 'left', 'topleft', 'topright', 'bottomleft', 'bottomright'):
                    self.assertIn(f'{element}-{state}-{piece}', elements)
                if blur:
                    self.assertEqual(config['%General'][blur], config[group]['frame.top'])
            # No outline around the page of the tabs: it crossed the glass as a broken line.
            for group in ('TabFrame', 'TabBarFrame'):
                self.assertEqual((config[group]['frame'], config[group]['interior']), ('false', 'false'))
            glass = elements['callas-window-normal']
            self.assertEqual(glass.get('fill'), '#252329')
            self.assertGreater(float(glass.get('fill-opacity')), 0)
            self.assertLess(float(glass.get('fill-opacity')), .72)
            with patch('subprocess.run'):
                self.assertTrue(DOLPHIN['configure'](root / 'tinted', {**palette, 'panel': '#493128'}, template=template))
            tinted = {item.get('id'): item for item in ElementTree.parse(
                root / 'tinted/CallasOSGlassDolphin/CallasOSGlassDolphin.svg').iter()}
            self.assertEqual(tinted['callas-window-normal'].get('fill'), '#493128')
            schemes = root / 'data/color-schemes'
            schemes.mkdir(parents=True)
            (schemes / 'Callas-sunset.colors').write_text('[Colors:Window]\nBackgroundNormal=1,1,1\n[Colors:Header]\n'
                                                          'BackgroundNormal=6,6,6\n[WM]\nactiveBackground=6,6,6\n')
            with patch.dict('os.environ', {'XDG_DATA_HOME': str(root / 'data')}):
                self.assertEqual(DOLPHIN['titlebar_scheme']('Callas-sunset', '#493128', '.52'),
                                 '[Colors:Window]\nBackgroundNormal=1,1,1\n[Colors:Header]\n'
                                 'BackgroundNormal=73,49,40,133\n[WM]\nactiveBackground=73,49,40,133\n')
            self.assertEqual(elements['dock-normal'].get('style'), 'fill:#252329')
            toolbar = config.get('Toolbar', 'interior.element')
            self.assertEqual(elements[f'{toolbar}-normal'].get('fill-opacity'), '0')

            selection = config.get('ItemView', 'interior.element')
            self.assertEqual(config.get('ItemView', 'frame.element'), selection)
            for state in ('pressed', 'toggled'):
                self.assertEqual(elements[f'{selection}-{state}'].get('fill'), '#f59e0b')
                for corner in ('topleft', 'topright', 'bottomleft', 'bottomright'):
                    path = elements[f'{selection}-{state}-{corner}']
                    self.assertIn('A5 5', path.get('d'))

            marker = theme.parent / '.palette'
            self.assertTrue(marker.is_file(), 'Kvantum reload needs a completed palette revision')
            sunset = marker.read_text()
            with patch('subprocess.run'):
                self.assertTrue(DOLPHIN['configure'](root / 'Kvantum', palette, template=template))
            self.assertEqual(marker.read_text(), sunset)
            with patch('subprocess.run'):
                self.assertTrue(DOLPHIN['configure'](root / 'Kvantum', {
                    **palette, 'accent': '#3daee9', 'highlight': '#88caff',
                }, template=template))
            self.assertNotEqual(marker.read_text(), sunset)

    def test_each_palette_gives_the_titlebar_a_file_of_its_own(self):
        """KWin ignores a change inside a scheme that it already knows, so the titlebar kept the colour of the last theme."""
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            template = root / 'stock'
            template.mkdir()
            (template / 'KvArcDark.kvconfig').write_text(
                '[%General]\n[GeneralColors]\n[Hacks]\n[Focus]\n[ItemView]\n[Toolbar]\n[Tab]\n[MenuItem]\n')
            (template / 'KvArcDark.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>')
            schemes = root / 'data/color-schemes'
            schemes.mkdir(parents=True)
            theme = root / 'Kvantum/CallasOSGlassDolphin'
            names = []
            for name, tint in (('emerald', '#214238'), ('crimson', '#47272f'), ('black', '#2a2a2a')):
                (schemes / f'Callas-{name}.colors').write_text('[Colors:Header]\nBackgroundNormal=6,6,6\n')
                palette = {'id': name, 'background': '#252329', 'accent': '#f59e0b', 'highlight': '#ffbd63',
                           'panel': tint, 'opacity': '.52'}
                with patch('subprocess.run'), patch.dict('os.environ', {'XDG_DATA_HOME': str(root / 'data')}):
                    self.assertTrue(DOLPHIN['configure'](root / 'Kvantum', palette, template=template))
                revision = (theme / '.palette').read_text()
                self.assertEqual(len(revision), 64, 'the Qt style reads 64 characters')
                current = theme / f'titulo-{revision}.colors'
                self.assertIn(','.join(map(str, bytes.fromhex(tint[1:]))), current.read_text())
                names.append(current.name)
            self.assertEqual(len(set(names)), 3)
            # An open Dolphin may still use the last one; the older ones go away.
            self.assertEqual({path.name for path in theme.glob('titulo*')}, set(names[1:]))
