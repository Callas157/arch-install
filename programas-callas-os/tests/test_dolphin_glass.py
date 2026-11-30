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
            stock_config = '[%General]\n[GeneralColors]\n[Hacks]\n[ItemView]\n'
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
            self.assertEqual(config['ItemView']['text.press.color'], '#15151a')
            self.assertEqual(config['WindowTranslucent']['interior.element'], 'callas-window')
            self.assertEqual(config.get('DialogTranslucent', 'interior.element', fallback=None), 'callas-window')

            elements = {item.get('id'): item for item in ElementTree.parse(theme.with_suffix('.svg')).iter()}
            glass = elements['callas-window-normal']
            self.assertEqual(glass.get('fill'), '#252329')
            self.assertGreater(float(glass.get('fill-opacity')), 0)
            self.assertLess(float(glass.get('fill-opacity')), 1)
            self.assertEqual(elements['dock-normal'].get('style'), 'fill:#252329')
            self.assertEqual(elements['itemview-toggled'].get('style'), 'fill:#f59e0b')
