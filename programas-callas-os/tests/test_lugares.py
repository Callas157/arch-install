"""Janelas: places of the programs and divided screens, without touching the live KWin."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from test_defaults_gui import gui  # noqa: E402
from PySide6.QtQml import QJSEngine  # noqa: E402

APP = gui.QApplication.instance() or gui.QApplication([])
OUTPUTS = [{'name': 'DP-3', 'rect': dict(x=1920, y=0, width=1920, height=1080), 'area': dict(x=1920, y=0, width=1920, height=1036)},
           {'name': 'HDMI-A-1', 'rect': dict(x=0, y=0, width=1920, height=1080), 'area': dict(x=0, y=0, width=1920, height=1080)}]
# Measured on a real PC: Discord 10 px over the main screen.
DISCORD = {'key': 'discord', 'desktop': 'discord', 'output': 'HDMI-A-1', 'max': False, 'full': False,
           'rect': dict(x=856, y=0, width=1074, height=1080), 'name': 'Discord', 'icon': 'discord', 'leak': 10}
SPOTIFY = {'key': 'spotify', 'desktop': 'spotify', 'output': 'HDMI-A-1', 'max': False, 'full': False,
           'rect': dict(x=0, y=391, width=980, height=689), 'name': 'Spotify', 'icon': 'spotify', 'leak': 0}

HARNESS = r'''
var queue=[],outline=null,KWin={MaximizeArea:2};
function signal(){return {c:[],connect:function(f){this.c.push(f);},emit:function(){var a=arguments;this.c.forEach(f=>f.apply(null,a));}};}
function QTimer(){this.timeout=signal();this.active=false;this.start=function(){if(!this.active){this.active=true;queue.push(this);}};this.stop=function(){this.active=false;};}
function run(n){for(var i=0;i<n&&queue.length;i++){var t=queue.shift();if(t.active){t.active=false;t.timeout.emit();}}}
var outputs=[{name:'DP-3',geometry:{x:1920,y:0,width:1920,height:1080}},{name:'HDMI-A-1',geometry:{x:0,y:0,width:1920,height:1080}}];
var serial=0;
function win(app,w,h){var o={normalWindow:true,transient:false,splash:false,popupWindow:false,skipTaskbar:false,resourceClass:app,caption:app,
 internalId:'id'+(++serial),output:outputs[0],resizeable:true,move:true,maximizeMode:0,fullScreen:false,minSize:{width:0,height:0},
 windowClassChanged:signal(),interactiveMoveResizeStarted:signal(),interactiveMoveResizeStepped:signal(),interactiveMoveResizeFinished:signal(),
 setMaximize:function(v,hz){this.maximizeMode=(hz?2:0)|(v?1:0);},g:{x:2000,y:50,width:w,height:h}};
 Object.defineProperty(o,'frameGeometry',{configurable:true,get:function(){return this.g;},set:function(r){this.g=r;
   this.output=outputs.find(s=>r.x+r.width/2>=s.geometry.x&&r.x+r.width/2<s.geometry.x+s.geometry.width)||this.output;}});return o;}
var workspace={stackingOrder:[],screenOrder:outputs,currentDesktop:{},cursorPos:{x:0,y:0},windowAdded:signal(),windowRemoved:signal(),screensChanged:signal(),
 clientArea:function(k,o){var g=o.geometry;return {x:g.x,y:g.y,width:g.width,height:o.name==='DP-3'?1036:1080};},
 sendClientToScreen:function(w,o){w.output=o;w.g={x:o.geometry.x,y:0,width:w.g.width,height:w.g.height};},
 showOutline:function(x,y,w,h){outline=[x,y,w,h];},hideOutline:function(){outline=null;}};
function open(w){workspace.stackingOrder.push(w);workspace.windowAdded.emit(w);return w;}
function close(w){workspace.stackingOrder=workspace.stackingOrder.filter(o=>o!==w);workspace.windowRemoved.emit(w);}
'''


def load(home):
    with patch.dict(os.environ, HOME=str(home), XDG_DATA_HOME='', XDG_CONFIG_HOME='', XDG_STATE_HOME=''):
        spec = importlib.util.spec_from_file_location('lugares', ROOT / 'janelas/callas-lugares.py')
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


class ScriptTests(unittest.TestCase):
    PLACE = {'output': 'HDMI-A-1', 'rect': [846, 0, 1074, 1080], 'max': False, 'full': False}

    def setUp(self):
        self.m = load('/nao/existe')

    def start(self, apps, divisions=None, now=None, before=''):
        self.e = QJSEngine()
        self.js(HARNESS + before)
        self.js(self.m.code_for({'apps': apps, 'divisions': divisions or {}}, now))

    def js(self, code):
        result = self.e.evaluate(code)
        self.assertFalse(result.isError(), result.toString())
        return result

    def rect(self, name):
        return json.loads(self.js(f'JSON.stringify([{name}.g.x,{name}.g.y,{name}.g.width,{name}.g.height])').toString())

    def test_own_size_applied_after_opening_does_not_leak_to_the_other_screen(self):
        self.start({'discord': self.PLACE})
        self.js("var d=open(win('discord',1074,1080));run(3);d.g={x:890,y:0,width:1074,height:1080};run(5);")
        self.assertEqual(self.rect('d'), [846, 0, 1074, 1080])

    def test_loading_window_is_ignored_and_the_main_one_gets_the_place(self):
        self.start({'discord': self.PLACE})
        self.js("var s=win('discord',300,350);s.resizeable=false;open(s);run(20);var d=open(win('discord',1000,700));close(s);run(10);")
        self.assertEqual(self.rect('s'), [2000, 50, 300, 350])
        self.assertEqual(self.rect('d'), [846, 0, 1074, 1080])

    def test_only_the_first_window_and_only_the_chosen_program_move(self):
        self.start({'discord': self.PLACE})
        self.js("var a=open(win('discord',900,700));run(9);var b=open(win('discord',900,700));var c=open(win('kate',900,700));run(20);")
        self.assertEqual(self.rect('a')[0], 846)
        self.assertEqual(self.rect('b'), [2000, 50, 900, 700])
        self.assertEqual(self.rect('c'), [2000, 50, 900, 700])

    def test_moving_by_hand_wins(self):
        self.start({'discord': self.PLACE})
        self.js("var d=open(win('discord',900,700));run(2);d.interactiveMoveResizeStarted.emit();d.g={x:100,y:9,width:900,height:700};run(99);")
        self.assertEqual(self.rect('d'), [100, 9, 900, 700])

    def test_it_lets_go_after_the_start(self):
        self.start({'discord': self.PLACE})
        self.js("var d=open(win('discord',900,700));run(200);d.g={x:5,y:5,width:900,height:700};run(200);")
        self.assertEqual(self.rect('d')[0], 5)
        self.assertEqual(self.js('queue.length').toInt(), 0)

    def test_a_program_that_insists_on_its_size_does_not_loop(self):
        self.start({'discord': self.PLACE})
        self.js("""var d=win('discord',1400,900),sets=0;Object.defineProperty(d,'frameGeometry',{get:function(){return this.g;},
            set:function(r){++sets;this.g={x:r.x,y:r.y,width:1400,height:900};this.output=outputs[1];}});open(d);run(300);""")
        self.assertEqual(self.rect('d'), [520, 0, 1400, 900])
        self.assertLess(self.js('sets').toInt(), 13)

    def test_maximized_goes_to_its_screen(self):
        self.start({'brave': {**self.PLACE, 'max': True}})
        self.js("var b=open(win('brave',900,700));run(20);")
        self.assertEqual(self.js('b.output.name+b.maximizeMode').toString(), 'HDMI-A-13')

    def test_screen_that_wakes_up_later_receives_the_window(self):
        self.start({'discord': self.PLACE}, before='var late=outputs.pop();')
        self.js("var d=open(win('discord',900,700));run(400);")
        self.assertEqual(self.rect('d'), [2000, 50, 900, 700])
        self.js('outputs.push(late);workspace.screensChanged.emit();run(9);')
        self.assertEqual(self.rect('d')[0], 846)

    def test_parts_of_the_screen_share_their_edge_and_respect_the_panel_and_minimum_size(self):
        def zone(*values): return {'output': 'DP-3', 'zone': list(values)}
        self.start({'a': zone(0, 0, 1/3, 1), 'b': zone(1/3, 0, 1/3, 1), 'c': zone(2/3, 0, 1/3, 1)})
        self.js("var a=open(win('a',500,500)),b=open(win('b',500,500)),c=win('c',500,500);c.minSize={width:940,height:500};open(c);run(60);")
        self.assertEqual(self.rect('a'), [1920, 0, 640, 1036])
        self.assertEqual(self.rect('b'), [2560, 0, 640, 1036])
        self.assertEqual(self.rect('c'), [2900, 0, 940, 1036])

    def test_dragging_fits_only_in_the_middle_of_a_part(self):
        self.start({}, {'DP-3': {'zones': [[0, 0, .5, 1], [.5, 0, .5, 1]], 'snap': True}})
        drag = "k.interactiveMoveResizeStarted.emit();workspace.cursorPos={x:%d,y:500};k.interactiveMoveResizeStepped.emit();"
        self.js("var k=open(win('kate',700,500));" + drag % 2400)
        self.assertEqual(self.js('JSON.stringify(outline)').toString(), '[1920,0,960,1036]')
        self.js('k.interactiveMoveResizeFinished.emit();')
        self.assertEqual(self.rect('k'), [1920, 0, 960, 1036])
        self.assertTrue(self.js('outline===null').toBool())
        for x in (2870, 500):  # Between two parts, and the screen without a division.
            self.js("k.g={x:7,y:7,width:700,height:500};" + drag % x + 'k.interactiveMoveResizeFinished.emit();')
            self.assertEqual(self.rect('k'), [7, 7, 700, 500])

    def test_open_windows_stay_still_unless_asked(self):
        opened = "var d=win('discord',900,700);workspace.stackingOrder=[d];"
        self.start({'discord': self.PLACE}, before=opened)
        self.js('run(20);')
        self.assertEqual(self.rect('d')[0], 2000)
        self.start({}, now={'discord': self.PLACE}, before=opened)
        self.js('run(20);')
        self.assertEqual(self.rect('d')[0], 846)


class HelperTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.m = load(folder.name)
        self.scripts, self.commands = [], []
        self.windows = [dict(DISCORD), dict(SPOTIFY)]
        for name, value in (('run_script', lambda name, path: self.scripts.append(path.read_text())),
                            ('scripting', lambda method, *args: True),
                            ('quiet', lambda *command: self.commands.append(command) or True),
                            ('state', lambda: {'outputs': OUTPUTS, 'windows': self.windows})):
            patcher = patch.object(self.m, name, value); patcher.start(); self.addCleanup(patcher.stop)
        silence = patch('builtins.print'); silence.start(); self.addCleanup(silence.stop)

    def test_saving_brings_the_leaking_window_back_and_turns_on_the_login_script(self):
        self.assertEqual(self.m.leak(DISCORD, OUTPUTS), 10)
        self.m.save_places(['discord'])
        place = self.m.load()['apps']['discord']
        self.assertEqual((place['output'], place['rect']), ('HDMI-A-1', [846, 0, 1074, 1080]))
        main = (self.m.PACKAGE / 'contents/code/main.js').read_text()
        self.assertIn('NOW={}', main)  # At login nothing already open is moved.
        self.assertNotIn('NOW={}', self.scripts[-1])
        self.assertIn('callas-janelasEnabled', self.commands[0])
        self.assertIn(('systemctl', '--user', 'stop', self.m.DISCORD_SERVICE), self.commands)
        self.m.forget('discord')
        self.assertFalse(self.m.PACKAGE.exists())
        self.assertEqual(self.commands[-1], ('systemctl', '--user', 'start', self.m.DISCORD_SERVICE))

    def test_monitors_page_never_replaces_a_choice(self):
        self.m.save_places([])
        self.windows[0]['rect'] = dict(x=0, y=0, width=500, height=500)
        self.m.save_places(['discord', 'spotify'], only_new=True)
        self.assertEqual(self.m.load()['apps']['discord']['rect'][0], 846)

    def test_divide_now_or_always(self):
        request = {'output': 'DP-3', 'zones': [[0, 0, .5, 1], [.5, 0, .5, 1]], 'apps': ['discord', 'spotify'], 'snap': False}
        self.m.divide({**request, 'always': False})
        self.assertEqual(self.m.load()['apps'], {})
        self.assertIn('"zone": [0.5, 0, 0.5, 1]', self.scripts[-1])
        self.m.divide({**request, 'always': True})
        self.assertEqual(self.m.load()['apps']['spotify']['zone'], [.5, 0, .5, 1])
        self.windows[1].update(output='DP-3', rect=dict(x=2880, y=0, width=960, height=1036))
        self.m.save_places(['spotify'])
        self.assertEqual(self.m.load()['apps']['spotify']['zone'], [.5, 0, .5, 1])
        for bad in ({'apps': ['discord', 'discord']}, {'zones': [[0, 0, 2, 1], [0, 0, 1, 1]]}, {'output': 'X'}, {'apps': ['sumiu', None]}):
            with self.assertRaises(ValueError): self.m.divide({**request, **bad})

    def test_damaged_record_is_kept(self):
        self.m.PLACES.parent.mkdir(parents=True)
        for text in ('{', '{"schema": 1, "apps": {"a": {}}, "divisions": {}}'):
            self.m.PLACES.write_text(text)
            with self.assertRaises(RuntimeError): self.m.save_places([])
            self.assertEqual(self.m.PLACES.read_text(), text)

    def test_new_version_of_the_central_renews_the_script_once(self):
        self.m.renew(); self.assertEqual(self.scripts, [])
        self.m.save_places([]); count = len(self.scripts)
        self.m.renew(); self.assertEqual(len(self.scripts), count)
        (self.m.PACKAGE / 'contents/code/main.js').write_text('antigo')
        self.m.renew(); self.assertEqual(len(self.scripts), count + 1)

    def test_discord_memory_of_callas_os_gives_way(self):
        spec = importlib.util.spec_from_file_location('discord_way', ROOT / 'janelas/callas-discord.py')
        memory = importlib.util.module_from_spec(spec); spec.loader.exec_module(memory)
        self.m.save_places(['discord'])
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.m.CONFIG)), patch.object(memory, 'watch_discord') as watch:
            memory.run_watch(); watch.assert_not_called()
            self.m.PLACES.unlink(); self.assertFalse(memory.chosen_in_central())


class PageTests(unittest.TestCase):
    def page(self, apps=None, divisions=None):
        with patch.object(gui.QTimer, 'singleShot'), patch.object(gui, 'monitor_model', return_value=''):
            page = gui.WindowsPage(); page.state = {'outputs': OUTPUTS, 'windows': [DISCORD, SPOTIFY], 'apps': apps or {}, 'divisions': divisions or {}}
            page.show_state()
        self.addCleanup(page.deleteLater)
        return page

    def test_both_modes_offer_the_tool_without_breaking_the_columns(self):
        for portable in (False, True):
            with patch.object(gui, 'PORTABLE', portable), patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                    patch.object(gui.WindowsPage, 'refresh'):
                window = gui.Window(); window.show(); window.windows_tile.click()
                self.assertIsInstance(window.active_page, gui.WindowsPage)
                window.close(); window.deleteLater()

    def test_rows_say_what_is_wrong_and_what_is_saved(self):
        closed = {'output': 'DP-3', 'rect': [0, 0, 960, 1036], 'max': False, 'full': False, 'name': 'Kate', 'icon': 'kate'}
        page = self.page({'kate': closed})
        texts = [label.full for label in page.findChildren(gui.ElidedLabel)]
        self.assertIn('Passando 10 px para a outra tela. Guarde o lugar para corrigir.', texts)
        self.assertIn('Abre em DP-3, metades: esquerda · fechado agora', texts)
        with patch.object(page, 'act') as act:
            next(b for b in page.findChildren(gui.QPushButton) if b.accessibleName() == 'Guardar lugar: Discord').click()
            act.assert_called_once_with('--guardar', 'discord')

    def test_divide_sends_what_is_on_the_screen(self):
        page = self.page()
        page.choose_screen('DP-3'); page.tiles.button(4).setChecked(True)
        self.assertEqual(len(page.choices), 3)
        page.choices[0].setCurrentIndex(1); page.choices[2].setCurrentIndex(1)
        self.assertIsNone(page.choices[0].currentData())  # A program is in one part only.
        with patch.object(page, 'act') as act: page.arrange.click()
        sent = json.loads(act.call_args.args[1])
        self.assertEqual((sent['output'], sent['apps']), ('DP-3', [None, None, 'discord']))
        with tempfile.TemporaryDirectory() as home:
            self.assertTrue(all(map(load(home).valid_zone, sent['zones'])))


if __name__ == '__main__':
    unittest.main()
