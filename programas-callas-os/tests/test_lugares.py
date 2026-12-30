"""Janelas: places of the programs and divided screens, without touching the live KWin."""
import importlib.util
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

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
var told=[];function callDBus(){told.push(JSON.parse(arguments[4]));}
var clock=1e6,queue=[],outline=null,KWin={MaximizeArea:2};
function signal(){return {c:[],connect:function(f){this.c.push(f);},emit:function(){var a=arguments;this.c.forEach(f=>f.apply(null,a));}};}
function QTimer(){this.timeout=signal();this.active=false;this.start=function(){if(!this.active){this.active=true;queue.push(this);}};this.stop=function(){this.active=false;};}
function run(n){for(var i=0;i<n&&queue.length;i++){var t=queue.shift();if(t.active){t.active=false;clock+=t.interval;t.timeout.emit();}}}
Date.now=()=>clock;
var outputs=[{name:'DP-3',geometry:{x:1920,y:0,width:1920,height:1080}},{name:'HDMI-A-1',geometry:{x:0,y:0,width:1920,height:1080}}];
var serial=0;
function win(app,w,h){var o={normalWindow:true,transient:false,splash:false,popupWindow:false,skipTaskbar:false,resourceClass:app,caption:app,
 internalId:'id'+(++serial),output:outputs[0],resizeable:true,move:false,resize:false,maximizeMode:0,fullScreen:false,minSize:{width:0,height:0},maxSize:{width:0,height:0},minimized:false,desktops:[],activities:[],
 frameGeometryChanged:signal(),minimizedChanged:signal(),maximizedChanged:signal(),outputChanged:signal(),
 windowClassChanged:signal(),interactiveMoveResizeStarted:signal(),interactiveMoveResizeStepped:signal(),interactiveMoveResizeFinished:signal(),
 setMaximize:function(v,hz){this.maximizeMode=(hz?2:0)|(v?1:0);},g:{x:2000,y:50,width:w,height:h}};
 Object.defineProperty(o,'frameGeometry',{configurable:true,get:function(){return this.g;},set:function(r){this.g=r;
   var before=this.output;this.output=outputs.find(s=>r.x+r.width/2>=s.geometry.x&&r.x+r.width/2<s.geometry.x+s.geometry.width)||this.output;
   if(before!==this.output)this.outputChanged.emit();this.frameGeometryChanged.emit();}});return o;}
var workspace={stackingOrder:[],screenOrder:outputs,currentDesktop:{},cursorPos:{x:0,y:0},windowAdded:signal(),windowRemoved:signal(),windowActivated:signal(),screensChanged:signal(),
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

    REMEMBER = False
    CLOCK = 'function later(){for(var i=0;i<9;i++){clock+=500;run(20);}}'

    def start(self, apps, auto=(), now=None, before='', loose=(), format=None, **more):
        self.e = QJSEngine()
        self.js(HARNESS + before)
        self.js(self.m.code_for({'apps': apps, 'auto': list(auto), 'loose': list(loose), 'remember': self.REMEMBER, **more}, now, format))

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

    BOTH = ('DP-3', 'HDMI-A-1')
    HALF = {'output': 'HDMI-A-1', 'zone': [.5, 0, .5, 1]}

    def drag(self, name, x, y):
        self.js(f"{name}.move=true;{name}.interactiveMoveResizeStarted.emit();workspace.cursorPos={{x:{x},y:{y}}};"
                f"{name}.interactiveMoveResizeStepped.emit();{name}.move=false;{name}.g={{x:{x}-50,y:{y}-20,width:700,height:500}};"
                f"{name}.interactiveMoveResizeFinished.emit();run(30);")

    def test_windows_share_the_screen_by_themselves(self):
        self.start({'discord': self.HALF}, self.BOTH)
        self.js("var d=open(win('discord',1074,1080));run(30);")
        self.assertEqual(self.rect('d'), [960, 0, 960, 1080])  # Alone it still has the half chosen.
        self.js("var c=win('central',900,700);c.output=outputs[1];c.g={x:50,y:50,width:900,height:700};open(c);run(30);")
        self.assertEqual((self.rect('c'), self.rect('d')), ([0, 0, 960, 1080], [960, 0, 960, 1080]))
        self.js("var k=win('kate',500,500);k.output=outputs[1];open(k);run(30);")
        self.assertEqual((self.rect('c'), self.rect('k'), self.rect('d')),
                         ([0, 0, 960, 540], [0, 540, 960, 540], [960, 0, 960, 1080]))
        self.js("k.minimized=true;k.minimizedChanged.emit();run(30);")
        self.assertEqual(self.rect('c'), [0, 0, 960, 1080])
        self.js("k.minimized=false;k.minimizedChanged.emit();run(30);close(c);run(30);")
        self.assertEqual(self.rect('k'), [0, 0, 960, 1080])

    def test_dragging_trades_places_or_changes_the_screen(self):
        self.start({'discord': self.HALF}, self.BOTH)
        self.js("var d=open(win('discord',1074,1080)),c=open(win('central',900,700));run(40);")
        self.assertEqual(self.rect('c'), [1920, 0, 1920, 1036])
        self.drag('c', 200, 500)
        self.assertEqual((self.rect('c'), self.rect('d')), ([0, 0, 960, 1080], [960, 0, 960, 1080]))
        self.drag('c', 1500, 500)
        self.assertEqual((self.rect('c'), self.rect('d')), ([960, 0, 960, 1080], [0, 0, 960, 1080]))
        self.drag('c', 1600, 600)
        self.assertEqual(self.rect('c'), [960, 0, 960, 1080])
        self.assertTrue(self.js('outline===null').toBool())

    def pull(self, name, x, y, width, height):
        self.js(f"{name}.resize=true;{name}.interactiveMoveResizeStarted.emit();{name}.g={{x:{x},y:{y},width:{width},height:{height}}};"
                f"{name}.interactiveMoveResizeStepped.emit();{name}.resize=false;{name}.interactiveMoveResizeFinished.emit();run(30);")

    def glass(self, name, x, y):
        """Hold the window over a point, look at the preview and drop it there: both must agree."""
        self.js(f"{name}.move=true;{name}.interactiveMoveResizeStarted.emit();workspace.cursorPos={{x:900,y:10}};{name}.interactiveMoveResizeStepped.emit();"
                f"workspace.cursorPos={{x:{x},y:{y}}};{name}.g={{x:{x}-200,y:{y}-10,width:{name}.g.width,height:{name}.g.height}};{name}.interactiveMoveResizeStepped.emit();")
        seen = json.loads(self.js('JSON.stringify(outline)').toString())
        self.js(f"{name}.move=false;{name}.interactiveMoveResizeFinished.emit();run(60);")
        self.assertEqual(self.rect(name), [round(n) for n in seen])
        return seen

    def test_alone_the_glass_follows_the_mouse_and_the_size_stays(self):
        self.start({}, ['HDMI-A-1'])
        self.js("var d=win('discord',900,700);d.output=outputs[1];d.g={x:5,y:5,width:900,height:700};open(d);run(30);")
        self.assertEqual(self.rect('d'), [0, 0, 1920, 1080])
        for x, y, expected in ((960, 600, [480, 0, 960, 1080]), (30, 500, [0, 0, 960, 1080]), (1800, 40, [960, 0, 960, 1080]), (1915, 5, [960, 0, 960, 540]),
                               (960, 1070, [0, 540, 1920, 540]), (1900, 1070, [960, 540, 960, 540]), (30, 80, [0, 0, 960, 540])):
            self.assertEqual(self.glass('d', x, y), expected)
        self.pull('d', 300, 100, 1000, 800)  # Its own size, and then its own place.
        self.assertEqual(self.rect('d'), [300, 100, 1000, 800])
        self.glass('d', 900, 500)
        self.assertEqual(self.rect('d')[2:], [1000, 800])
        self.js("var b=win('brave',900,700);b.output=outputs[1];b.g={x:5,y:5,width:900,height:700};open(b);run(30);")
        self.assertEqual(self.rect('b')[2] + self.rect('d')[2], 1920)  # With company they still fit by themselves.
        self.js("close(b);run(30);")
        self.assertEqual(self.rect('d')[2:], [1000, 800])
        self.js("d.maximizeMode=3;d.move=true;d.interactiveMoveResizeStarted.emit();workspace.cursorPos={x:900,y:0};d.interactiveMoveResizeStepped.emit();"
                "d.move=false;d.interactiveMoveResizeFinished.emit();run(30);d.maximizeMode=0;d.maximizedChanged.emit();run(30);")
        self.assertEqual(self.rect('d'), [0, 0, 1920, 1080])  # Taken to the top edge: the whole screen again.

    def test_two_windows_one_above_the_other_in_half_of_the_screen(self):
        self.start({}, ['HDMI-A-1'])
        self.js("var d=win('discord',900,700),b=win('brave',900,700);[d,b].forEach(w=>{w.output=outputs[1];w.g={x:5,y:5,width:900,height:700};open(w);run(30);});")
        self.assertEqual((self.rect('d'), self.rect('b')), ([0, 0, 960, 1080], [960, 0, 960, 1080]))
        self.glass('b', 480, 900)
        self.assertEqual((self.rect('d'), self.rect('b')), ([0, 0, 960, 540], [0, 540, 960, 540]))
        self.pull('b', 0, 540, 1200, 540)  # The free side of the screen gives the width, to both.
        self.assertEqual((self.rect('d'), self.rect('b')), ([0, 0, 1200, 540], [0, 540, 1200, 540]))
        self.js("var k=win('kate',900,700);k.output=outputs[1];k.g={x:5,y:5,width:900,height:700};open(k);run(30);")
        self.assertEqual((self.rect('d'), self.rect('b'), self.rect('k')), ([0, 0, 960, 540], [0, 540, 960, 540], [960, 0, 960, 1080]))
        self.js("close(k);run(30);")
        self.assertEqual(self.rect('b'), [0, 540, 1200, 540])
        self.glass('b', 1600, 500)  # To the free part: side by side again.
        self.assertEqual((self.rect('d'), self.rect('b')), ([0, 0, 960, 1080], [960, 0, 960, 1080]))

    def cell(self, form, number):
        spot = json.loads(self.js(f"JSON.stringify(bar({{x:0,y:0,width:1920,height:1080}}).cells.filter(c=>c.format==={form})[{number}])").toString())
        return spot['x'] + spot['width'] / 2, spot['y'] + spot['height'] / 2

    def test_formats_of_the_bar_and_the_others_take_what_is_left(self):
        self.start({}, ['HDMI-A-1'])
        self.js(self.m.COMMON.replace('function program', 'function program_') + self.m.FORMATS)
        self.js("var all=['a','b','c','e'].map(n=>{var w=win(n,900,700);w.output=outputs[1];w.g={x:5,y:5,width:900,height:700};return w;}),[a,b,c,e]=all;open(a);run(30);")
        self.glass('a', *self.cell(4, 1))  # Four parts, the one at the bottom left.
        self.assertEqual(self.rect('a'), [0, 540, 960, 540])
        self.js("open(b);run(30);")  # The next one fits by itself: no empty part stays between them.
        self.assertEqual({tuple(self.rect(n)) for n in 'ab'}, {(0, 0, 960, 1080), (960, 0, 960, 1080)})
        self.glass('a', *self.cell(4, 3))
        self.assertEqual((self.rect('b'), self.rect('a')), ([960, 0, 960, 540], [960, 540, 960, 540]))  # Same side, one above the other.
        self.js("open(c);open(e);run(30);")
        self.glass('c', *self.cell(4, 0))
        self.assertEqual(self.rect('c'), [0, 0, 960, 540])
        self.assertEqual({tuple(self.rect(n)) for n in 'abe'}, {(0, 540, 960, 540), (960, 0, 960, 540), (960, 540, 960, 540)})
        self.glass('c', *self.cell(3, 0))  # One large and the others beside it.
        self.assertEqual(self.rect('c'), [0, 0, 960, 1080])
        self.assertEqual({self.rect(n)[3] for n in 'abe'}, {360})
        self.js("close(e);close(b);run(30);")
        self.glass('a', *self.cell(5, 1))
        self.assertEqual((self.rect('a'), self.rect('c')), ([480, 0, 960, 1080], [0, 0, 480, 1080]))
        self.glass('a', *self.cell(0, 1))
        self.assertEqual((self.rect('a'), self.rect('c')), ([960, 0, 960, 1080], [0, 0, 960, 1080]))

    def pair(self, **more):
        self.start({}, ['HDMI-A-1'], **more)
        self.js("var [b,d]=['brave','discord'].map(n=>{var w=win(n,900,700);w.output=outputs[1];w.g={x:5,y:5,width:900,height:700};open(w);run(30);return w;});")
        self.assertEqual((self.rect('b'), self.rect('d')), ([0, 0, 960, 1080], [960, 0, 960, 1080]))

    def test_free_windows_only_go_where_they_are_left(self):
        self.start({}, free=True)
        self.js(self.m.COMMON.replace('function program', 'function program_') + 'var DATA={};' + self.m.FORMATS)
        self.js("""var [b,d]=['brave','discord'].map((n,i)=>{var w=win(n,900,700);w.output=outputs[1];w.g={x:100+i*300,y:200,width:900,height:700};open(w);run(30);return w;});
            var calls=0;['TopLeft','Left'].forEach(n=>workspace['slotWindowQuickTile'+n]=function(){++calls;var w=workspace.activeWindow;w.tile={};w.g={x:0,y:0,width:960,height:n==='Left'?1080:540};});""")
        def drag(name, *points):
            self.js(f"workspace.activeWindow={name};{name}.move=true;{name}.interactiveMoveResizeStarted.emit();{json.dumps(points)}.forEach(p=>{{workspace.cursorPos={{x:p[0],y:p[1]}};"
                    f"{name}.g={{x:p[0]-200,y:p[1]-10,width:{name}.g.width,height:{name}.g.height}};{name}.interactiveMoveResizeStepped.emit();}});")
            seen = self.js('JSON.stringify(outline)').toString()
            self.js(f"{name}.move=false;{name}.interactiveMoveResizeFinished.emit();run(30);")
            return seen
        self.assertEqual(self.rect('b'), [100, 200, 900, 700])
        self.assertEqual(drag('b', (400, 210), (500, 600)), 'null')  # Over the other window: no preview, no trade.
        self.assertEqual((self.rect('b'), self.rect('d')), ([300, 590, 900, 700], [400, 200, 900, 700]))
        self.assertEqual(json.loads(drag('b', (400, 600), self.cell(5, 1))), [480, 0, 960, 1080])
        self.assertEqual((self.rect('b'), self.rect('d')), ([480, 0, 960, 1080], [400, 200, 900, 700]))
        drag('b', (700, 10), (900, 400))  # Taken out, it has its size back.
        self.assertEqual(self.rect('b')[2:], [900, 700])
        drag('b', (900, 400), self.cell(4, 0))  # A quarter is the one of KDE.
        self.assertEqual((self.rect('b'), self.js('calls').toInt()), ([0, 0, 960, 540], 1))
        self.js("close(d);run(30);")
        self.assertEqual(self.rect('b'), [0, 0, 960, 540])

    def test_a_format_for_free_windows(self):
        opened = "var [b,d,k]=['brave','discord','kate'].map((n,i)=>{var w=win(n,900,700);w.output=outputs[1];w.g={x:5+i*300,y:5,width:900,height:700};workspace.stackingOrder.push(w);return w;});k.minimized=true;"
        self.start({}, free=True, format={'HDMI-A-1': 0}, before=opened); self.js('run(60);')
        self.assertEqual((self.rect('b'), self.rect('d'), self.rect('k')), ([0, 0, 960, 1080], [960, 0, 960, 1080], [605, 5, 900, 700]))

    def test_the_preview_is_not_made_again_for_the_same_place(self):
        self.pair()
        self.js("var shows=0,old=workspace.showOutline;workspace.showOutline=function(){++shows;old.apply(null,arguments);};b.move=true;b.interactiveMoveResizeStarted.emit();"
                "for(var i=0;i<20;i++){workspace.cursorPos={x:1400+i,y:900+i};b.interactiveMoveResizeStepped.emit();}")
        self.assertEqual(self.js('shows').toInt(), 1)

    def test_above_below_and_trade_wherever_the_mouse_is(self):
        above, below = ([960, 0, 960, 540], [960, 540, 960, 540]), ([960, 540, 960, 540], [960, 0, 960, 540])
        for x, y, expected in ((1440, 5, above), (1440, 40, above), (1440, 300, above), (1900, 100, above), (1440, 800, below), (1910, 1075, below),
                               (1440, 540, ([960, 0, 960, 1080], [0, 0, 960, 1080]))):
            with self.subTest(x=x, y=y):
                self.pair()
                self.glass('b', x, y)
                self.assertEqual((self.rect('b'), self.rect('d')), expected)
        # KWin maximizes what touches the top edge: above another window, that is a place too.
        self.pair()
        self.js("b.move=true;b.interactiveMoveResizeStarted.emit();[[400,10],[1440,0]].forEach(p=>{workspace.cursorPos={x:p[0],y:p[1]};b.interactiveMoveResizeStepped.emit();});"
                "b.move=false;b.maximizeMode=3;b.g={x:0,y:0,width:1920,height:1080};b.interactiveMoveResizeFinished.emit();run(60);")
        self.assertEqual((self.rect('b'), self.rect('d'), self.js('b.maximizeMode').toInt()), (*above, 0))
        self.pair(trade=False)
        self.glass('b', 1300, 540)
        self.assertEqual(self.rect('d'), [960, 0, 960, 1080])

    def test_old_sizes_do_not_enter_a_new_arrangement(self):
        self.pair()
        self.glass('b', 1440, 40)
        self.pull('b', 960, 0, 960, 750)
        self.assertEqual((self.rect('b')[3], self.rect('d')[3]), (750, 330))
        self.glass('b', 200, 500); self.glass('b', 1440, 1000)
        self.assertEqual((self.rect('d'), self.rect('b')), ([960, 0, 960, 540], [960, 540, 960, 540]))

    def test_from_the_other_screen_over_a_window_with_its_own_size(self):
        self.start({}, ['DP-3', 'HDMI-A-1'])
        self.js("var d=win('discord',900,700);d.output=outputs[1];d.g={x:5,y:5,width:900,height:700};open(d);var b=open(win('brave',900,700));run(30);")
        self.glass('d', 960, 600)
        self.glass('b', 960, 100)
        self.assertEqual((self.rect('b'), self.rect('d')), ([480, 0, 960, 540], [480, 540, 960, 540]))
        self.glass('b', 100, 500)  # The free side.
        self.assertEqual((self.rect('b'), self.rect('d')), ([0, 0, 960, 1080], [960, 0, 960, 1080]))

    GAME = "var s,c,k,j;[s,c,k]=['steam','central','claude'].map(n=>win(n,900,600));s.caption='Steam';s.minSize={width:1010,height:600};"

    def test_a_window_behind_a_game_takes_no_room(self):
        self.start({}, ['DP-3'])
        self.js(self.GAME + "open(s);run(30);j=win('steam_app_1',1920,1080);j.fullScreen=true;j.resizeable=false;open(j);open(c);open(k);run(60);")
        self.assertEqual({tuple(self.rect(n)) for n in 'ck'}, {(1920, 0, 960, 1036), (2880, 0, 960, 1036)})
        self.assertEqual(self.rect('s'), [1920, 0, 1920, 1036])  # It is not touched.
        self.js("workspace.windowActivated.emit(s);run(30);")  # Brought to the front, it counts.
        self.assertGreaterEqual(self.rect('s')[2], 960); self.assertNotEqual(self.rect('s'), [1920, 0, 1920, 1036])
        self.js("workspace.windowActivated.emit(j);workspace.windowActivated.emit(c);run(30);")
        before = self.rect('c')
        self.js("workspace.windowActivated.emit(k);run(30);")
        self.assertEqual(self.rect('c'), before)  # Going from one to another does not change sizes.
        self.js("close(j);run(60);")
        self.assertEqual(sum(self.rect(n)[2] * self.rect(n)[3] for n in 'sck'), 1920 * 1036)

    def test_the_script_loaded_again_during_a_game(self):
        self.start({}, ['DP-3'], before=self.GAME + "j=win('steam_app_1',1920,1080);j.fullScreen=true;workspace.stackingOrder=[s,j,c,k];")
        self.js('run(60);')
        self.assertEqual({self.rect(n)[3] for n in 'ck'}, {1036})

    def test_a_format_chosen_in_the_page(self):
        opened = "var [b,d]=['brave','discord'].map((n,i)=>{var w=win(n,900,700);w.output=outputs[1];w.g={x:5+i*900,y:5,width:900,height:700};workspace.stackingOrder.push(w);return w;});"
        for number, expected in ((1, ([0, 0, 1920, 540], [0, 540, 1920, 540])), (4, ([0, 0, 960, 540], [0, 540, 960, 540])),
                                 (5, ([480, 0, 960, 1080], [0, 0, 480, 1080])), (-1, ([0, 0, 960, 1080], [960, 0, 960, 1080]))):
            self.start({}, ['HDMI-A-1'], format={'HDMI-A-1': number}, looks={'HDMI-A-1': {'brave|discord': {'form': [2], 'box': [0, 0, .5, 1]}}}, before=opened)
            self.js('run(60);')
            self.assertEqual((self.rect('b'), self.rect('d')), expected)

    def test_esc_leaves_everything_as_it_was(self):
        self.start({}, ['HDMI-A-1'])
        self.js("var d=win('d',900,700);d.output=outputs[1];d.g={x:5,y:5,width:900,height:700};open(d);run(30);"
                "d.move=true;d.interactiveMoveResizeStarted.emit();[[900,10],[960,1070]].forEach(p=>{workspace.cursorPos={x:p[0],y:p[1]};d.interactiveMoveResizeStepped.emit();});"
                "d.move=false;d.interactiveMoveResizeFinished.emit();run(30);")
        self.assertEqual(self.rect('d'), [0, 0, 1920, 1080])

    def test_leaving_maximized_and_opening_beside_a_maximized_one(self):
        self.start({}, self.BOTH)
        self.js("var a=win('a',900,700);a.maximizeMode=3;open(a);run(20);")
        self.assertEqual(self.js('a.maximizeMode').toInt(), 3)
        self.js("var b=open(win('b',900,700));run(20);")
        self.assertEqual((self.js('a.maximizeMode').toInt(), self.rect('a'), self.rect('b')),
                         (0, [1920, 0, 960, 1036], [2880, 0, 960, 1036]))
        self.js("b.maximizeMode=3;b.maximizedChanged.emit();b.maximizeMode=0;b.g={x:2000,y:99,width:900,height:700};b.maximizedChanged.emit();run(20);")
        self.assertEqual(self.rect('b'), [2880, 0, 960, 1036])

    def test_pulling_an_edge_changes_the_neighbour(self):
        self.start({}, self.BOTH)
        self.js("""var a=open(win('a',900,700)),b=open(win('b',900,700));run(20);a.resize=true;a.interactiveMoveResizeStarted.emit();
            a.g={x:1920,y:0,width:700,height:1036};a.interactiveMoveResizeStepped.emit();a.resize=false;a.interactiveMoveResizeFinished.emit();run(20);""")
        self.assertEqual((self.rect('a'), self.rect('b')), ([1920, 0, 700, 1036], [2620, 0, 1220, 1036]))

    def test_minimum_size_known_or_not_never_overlaps_the_neighbour(self):
        self.start({}, self.BOTH)
        self.js("""var a=open(win('a',900,700)),sets=0,b=win('b',1100,700);Object.defineProperty(b,'frameGeometry',{get:function(){return this.g;},
            set:function(r){++sets;this.g={x:r.x,y:r.y,width:Math.max(1100,r.width),height:r.height};}});open(b);run(300);""")
        self.assertEqual((self.rect('a'), self.rect('b')), ([1920, 0, 820, 1036], [2740, 0, 1100, 1036]))
        self.assertLess(self.js('sets').toInt(), 25)
        self.assertEqual(self.js('queue.length').toInt(), 0)
        self.js("a.minSize={width:1000,height:0};b.minimizedChanged.emit();run(300);")  # Both do not fit: nobody leaves the screen.
        for name in 'ab':
            x, _y, width, _height = self.rect(name)
            self.assertTrue(1920 <= x and x + width <= 3840)

    def test_games_loose_programs_and_small_windows_are_left_alone(self):
        self.start({}, self.BOTH, loose=['solto'])
        self.js("""var all=['steam_app_730','jogo.exe','gamescope','solto','org.kde.spectacle'].map(n=>open(win(n,900,700)));
            var small=win('senha',400,300);small.maxSize={width:400,height:9999};open(small);
            var pip=win('brave',400,300);pip.caption='Picture in picture';open(pip);all.push(small,pip);var a=open(win('a',900,700));run(3000);""")
        self.assertEqual(self.js("all.filter(w=>w.g.x!==2000||w.g.y!==50).length").toInt(), 0)
        self.assertEqual(self.rect('a'), [1920, 0, 1920, 1036])
        self.assertEqual(self.js('queue.length').toInt(), 0)

    def test_fullscreen_keeps_everything_still(self):
        self.start({}, self.BOTH)
        self.js("var a=open(win('a',900,700)),b=open(win('b',900,700));run(20);b.fullScreen=true;b.g={x:1920,y:0,width:1920,height:1080};b.frameGeometryChanged.emit();run(20);")
        self.assertEqual((self.rect('a'), self.rect('b')), ([1920, 0, 960, 1036], [1920, 0, 1920, 1080]))

    def test_screen_that_goes_to_sleep_gets_its_windows_back(self):
        self.start({'discord': self.HALF}, self.BOTH)
        self.js("""var d=open(win('discord',900,700)),a=win('a',900,700);a.output=outputs[1];a.g={x:5,y:5,width:900,height:700};open(a);run(40);
            var off=outputs.pop();[a,d].forEach(w=>{w.output=outputs[0];w.outputChanged.emit();});workspace.screensChanged.emit();run(60);""")
        self.assertEqual((self.js('d.output.name+a.output.name').toString()), 'DP-3DP-3')
        self.js('outputs.push(off);workspace.screensChanged.emit();run(60);')
        self.assertEqual((self.rect('a'), self.rect('d')), ([0, 0, 960, 1080], [960, 0, 960, 1080]))

    def test_a_portrait_screen_is_divided_from_top_to_bottom(self):
        self.start({}, self.BOTH, before="outputs[0].geometry={x:1920,y:0,width:1080,height:1920};workspace.clientArea=(k,o)=>o.geometry;")
        self.js("var a=open(win('a',900,700)),b=open(win('b',900,700));run(20);")
        self.assertEqual((self.rect('a'), self.rect('b')), ([1920, 0, 1080, 960], [1920, 960, 1080, 960]))

    def test_only_the_chosen_screen_fits(self):
        self.start({}, ['HDMI-A-1'])
        self.js("var a=open(win('a',900,700)),b=open(win('b',900,700));run(20);")
        self.assertEqual((self.rect('a'), self.rect('b')), ([2000, 50, 900, 700], [2000, 50, 900, 700]))
        self.drag('a', 300, 300)
        self.assertEqual(self.rect('a'), [0, 0, 1920, 1080])
        self.drag('a', 2500, 300)
        self.assertEqual(self.rect('a'), [2450, 280, 700, 500])

    def test_open_windows_stay_still_unless_asked(self):
        opened = "var d=win('discord',900,700);workspace.stackingOrder=[d];"
        self.start({'discord': self.PLACE}, before=opened)
        self.js('run(20);')
        self.assertEqual(self.rect('d')[0], 2000)
        self.start({}, now={'discord': self.PLACE}, before=opened)
        self.js('run(20);')
        self.assertEqual(self.rect('d')[0], 846)


class MemoryTests(ScriptTests):
    """The script with the memory on. The tests above also run here: nothing else may change with it."""
    REMEMBER = True

    def told(self):
        return json.loads(self.js('JSON.stringify(told.length?told[told.length-1]:{})').toString())

    def test_each_change_is_told_and_counts_when_the_program_opens_again(self):
        self.start({}, before=self.CLOCK)
        self.js("var k=open(win('kate',900,700));later();")
        self.assertEqual(self.told()['apps']['kate']['rect'], [80, 50, 900, 700])
        self.js("k.g={x:300,y:60,width:800,height:600};k.output=outputs[1];k.interactiveMoveResizeFinished.emit();later();close(k);k=open(win('kate',900,700));later();")
        self.assertEqual((self.told()['apps']['kate']['output'], self.rect('k')), ('HDMI-A-1', [300, 60, 800, 600]))
        self.js("k.setMaximize(true,true);k.maximizedChanged.emit();later();")
        self.assertEqual((self.told()['apps']['kate']['max'], self.told()['apps']['kate']['rect']), (True, [300, 60, 800, 600]))

    def test_moved_and_closed_at_once_still_counts(self):
        self.start({}, before=self.CLOCK)
        self.js("var k=open(win('kate',900,700));later();k.g={x:300,y:60,width:800,height:600};k.output=outputs[1];k.frameGeometryChanged.emit();close(k);")
        self.assertEqual(self.told()['apps']['kate']['rect'], [300, 60, 800, 600])

    def test_the_central_reopens_beside_the_other_window(self):
        # What happened on his PC: saved on one screen, dragged to the other, and it came back to the first.
        old = {'output': 'HDMI-A-1', 'zone': [0, 0, 1, 1], 'fill': True}
        self.start({'central': old}, self.BOTH, before=self.CLOCK)
        self.js("var d=win('discord',900,700);d.output=outputs[1];d.g={x:5,y:5,width:900,height:700};open(d);var a=open(win('claude',900,700)),c=open(win('central',900,700));later();")
        self.assertEqual(self.js('c.output.name').toString(), 'HDMI-A-1')
        self.drag('c', 3700, 500); self.js('later();')
        self.assertEqual((self.rect('a'), self.rect('c')), ([1920, 0, 960, 1036], [2880, 0, 960, 1036]))
        self.js("close(c);later();c=open(win('central',900,700));later();")
        self.assertEqual(self.rect('c'), [2880, 0, 960, 1036])
        self.assertEqual(self.told()['apps']['central']['zone'], [.5, 0, .5, 1])
        saved = self.told()
        self.js('var before=told.length;close(d);later();close(a);later();close(c);later();')
        self.assertEqual(self.js('told.length-before').toInt(), 0)  # A shutdown closes one by one.
        # A new session, opening in another order.
        self.start({key: {k: v for k, v in place.items() if k != 'desktop'} for key, place in saved['apps'].items()}, self.BOTH, before=self.CLOCK)
        self.js("var c=open(win('central',900,700)),a=open(win('claude',900,700));later();")
        self.assertEqual((self.rect('a')[0], self.rect('c')[0]), (1920, 2880))

    def test_an_arrangement_comes_back_in_a_new_session(self):
        self.start({}, ['HDMI-A-1'], before=self.CLOCK)
        opened = "var o={};function up(n){var w=o[n]=win(n,900,700);w.output=outputs[1];w.g={x:5,y:5,width:900,height:700};open(w);later();}"
        self.js(opened + "['discord','brave'].forEach(up);var d=o.discord,b=o.brave;")
        self.glass('b', 480, 900); self.js('later();')
        saved = self.told()
        self.assertEqual(saved['looks'], {'HDMI-A-1': {'brave|discord': {'form': [2], 'box': [0, 0, .5, 1]}}})
        self.assertEqual(self.m.valid_looks(saved['looks']['HDMI-A-1']), saved['looks']['HDMI-A-1'])
        for order in (['brave', 'discord'], ['discord', 'brave']):
            self.start({k: {n: v for n, v in p.items() if n != 'desktop'} for k, p in saved['apps'].items()}, ['HDMI-A-1'], before=self.CLOCK, looks=saved['looks'])
            self.js(opened + f"{json.dumps(order)}.forEach(up);var d=o.discord,b=o.brave;")
            self.assertEqual((self.rect('d'), self.rect('b')), ([0, 0, 960, 540], [0, 540, 960, 540]))
        self.js("close(b);later();")
        self.pull('d', 300, 100, 1000, 800); self.js('later();')
        self.assertEqual(self.told()['looks']['HDMI-A-1']['discord'], {'box': [.1563, .0926, .5208, .7407]})

    def test_sleeping_screen_games_and_loading_windows_teach_nothing(self):
        kate = {'output': 'HDMI-A-1', 'rect': [300, 60, 800, 600], 'max': False, 'full': False}
        self.start({'kate': kate}, before=self.CLOCK)
        self.js("""var k=open(win('kate',900,700)),s=win('app',300,350);s.resizeable=false;open(s);open(win('steam_app_730',1920,1080));
            var f=win('video',900,700);f.fullScreen=true;open(f);later();var off=outputs.pop();clock+=1000;workspace.screensChanged.emit();
            k.output=outputs[0];k.g={x:2000,y:60,width:800,height:600};k.outputChanged.emit();k.frameGeometryChanged.emit();later();""")
        self.assertEqual(self.told(), {})
        self.js('outputs.push(off);clock+=60000;workspace.screensChanged.emit();k.output=outputs[1];k.g={x:9,y:9,width:800,height:600};k.frameGeometryChanged.emit();later();')
        self.assertEqual(self.told(), {})

    def test_what_was_chosen_in_the_list_stays(self):
        self.start({'discord': self.HALF}, self.BOTH, before=self.CLOCK, fixed=['discord'])
        self.js("var d=open(win('discord',900,700));later();")
        self.drag('d', 2500, 300); self.js("later();close(d);d=open(win('discord',900,700));later();")
        self.assertEqual(self.rect('d'), [960, 0, 960, 1080])
        self.assertNotIn('discord', self.told().get('apps', {}))

    def test_second_window_has_its_own_place_only_when_both_open_together(self):
        one, two = ({'output': 'HDMI-A-1', 'rect': [x, 60, 800, 600], 'max': False, 'full': False} for x in (100, 900))
        for wait, expected in (('', 900), ('clock+=60000;', 2000)):
            self.start({'brave': one, 'brave#2': two}, before=self.CLOCK)
            self.js(f"var a=open(win('brave',900,700));run(30);{wait}var b=open(win('brave',900,700));later();")
            self.assertEqual((self.rect('a')[0], self.rect('b')[0]), (100, expected))

    def test_with_another_extension_only_the_screen_is_remembered(self):
        self.start({'kate': {'output': 'DP-3', 'zone': [0, 0, 1, 1], 'fill': True}}, before=self.CLOCK, manager=True)
        self.js("var k=open(win('kate',900,700));later();k.g={x:2500,y:9,width:400,height:300};k.frameGeometryChanged.emit();later();")
        self.assertEqual(self.told(), {})
        self.js("k.output=outputs[1];k.g={x:5,y:9,width:400,height:300};k.frameGeometryChanged.emit();later();")
        self.assertEqual((self.told()['apps']['kate']['output'], self.told()['apps']['kate']['zone']), ('HDMI-A-1', [0, 0, 1, 1]))


class HelperTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.m = load(folder.name)
        self.scripts, self.commands = [], []
        self.windows = [dict(DISCORD), dict(SPOTIFY)]
        self.m.EMPTY['remember'] = False; self.m.EMPTY['mode'] = 'kde'
        for name, value in (('run_script', lambda name, path: self.scripts.append(path.read_text())),
                            ('scripting', lambda method, *args: True),
                            ('reload_services', lambda: self.commands.append(('reload',))),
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
        self.m.choose('discord', '', 'livre')
        self.assertFalse(self.m.PACKAGE.exists())
        self.assertEqual(self.commands[-1], ('systemctl', '--user', 'start', self.m.DISCORD_SERVICE))

    def test_monitors_page_never_replaces_a_choice(self):
        self.m.save_places([])
        self.windows[0]['rect'] = dict(x=0, y=0, width=500, height=500)
        self.m.save_places(['discord', 'spotify'], only_new=True)
        self.assertEqual(self.m.load()['apps']['discord']['rect'][0], 846)

    def test_turning_the_fit_on_keeps_each_program_on_its_screen(self):
        # Left by 3.76: Discord saved on the main screen by mistake, while it is on the other one.
        self.m.write(self.m.PLACES, json.dumps({'schema': 1, 'apps': {'discord': {
            'output': 'DP-3', 'zone': [.5, 0, .5, 1], 'name': 'Discord', 'icon': 'discord'}},
            'divisions': {'DP-3': {'zones': [[0, 0, .5, 1]], 'snap': True}}}))
        self.windows[0]['rect'] = dict(x=960, y=0, width=960, height=1080)
        self.m.set_auto(['DP-3', 'HDMI-A-1'])
        data = self.m.load()
        self.assertEqual((data['auto'], data['divisions']), (['DP-3', 'HDMI-A-1'], {}))
        self.assertEqual((data['apps']['discord']['output'], data['apps']['discord']['zone']), ('HDMI-A-1', [.5, 0, .5, 1]))
        self.assertNotIn('fill', data['apps']['discord'])
        self.assertTrue(data['apps']['spotify']['fill'])
        self.assertIn(('systemctl', '--user', 'stop', self.m.DISCORD_SERVICE), self.commands)
        with self.assertRaises(ValueError): self.m.set_auto(['X'])
        self.m.set_auto([])
        self.assertEqual(self.m.load()['auto'], [])

    def test_place_chosen_in_the_list(self):
        self.m.choose('discord', 'HDMI-A-1', 'direita')
        self.assertEqual(self.m.load()['apps']['discord']['zone'], [.5, 0, .5, 1])
        self.assertIn('"zone": [0.5, 0, 0.5, 1]', self.scripts[-1])
        for kind in ('tela', 'maximizado', 'esquerda'):
            self.m.choose('discord', 'DP-3', kind)
            self.assertEqual(gui.place_kind(self.m.load()['apps']['discord']), kind)
        self.m.choose('discord', '', 'solto')
        self.assertEqual((self.m.load()['apps'], self.m.load()['loose']), ({}, ['discord']))
        self.m.choose('discord', 'DP-3', 'tela')
        self.assertEqual(self.m.load()['loose'], [])
        for bad in (('sumiu', 'DP-3', 'tela'), ('discord', 'X', 'tela'), ('discord', 'DP-3', 'x')):
            with self.assertRaises(ValueError): self.m.choose(*bad)

    def test_another_tiling_extension_is_not_mixed(self):
        self.m.CONFIG.mkdir(parents=True, exist_ok=True)
        (self.m.CONFIG / 'kwinrc').write_text('[Plugins]\nfluid-tileEnabled=true\n')
        with self.assertRaisesRegex(ValueError, 'fluid-tile'): self.m.set_auto(['DP-3'])
        with self.assertRaisesRegex(ValueError, 'fluid-tile'): self.m.use_manager('krohnkite')
        self.assertEqual(self.m.load()['auto'], [])

    def package(self, name, prefix='', **changes):
        """An extension as it comes from its page, and KWin settings that answer to the helper."""
        body = io.BytesIO()
        with zipfile.ZipFile(body, 'w') as bundle:
            bundle.writestr(prefix + 'metadata.json', json.dumps({'KPlugin': {'Id': changes.get('id', name), 'Version': self.m.MANAGERS[name]['version']}}))
            bundle.writestr(prefix + 'contents/ui/main.qml', '')
        self.m.MANAGERS[name]['sha256'] = hashlib.sha256(body.getvalue()).hexdigest()
        self.calls = []

        def scripting(method, *arguments):
            self.calls.append((method, *arguments))
            return method != 'isScriptLoaded' or changes.get('loads', True)
        for target, value in (('scripting', scripting), ('reconfigure', lambda: None), ('plasma', lambda: (6, 8, 4)),
                              ('plugins', lambda: self.on), ('enable', lambda state, name=self.m.NAME: (self.on.add if state else self.on.discard)(name))):
            patcher = patch.object(self.m, target, value); patcher.start(); self.addCleanup(patcher.stop)
        for patcher in (patch.object(self.m.time, 'sleep'), patch.dict(os.environ, XDG_DATA_DIRS='/nao', XDG_SESSION_TYPE='wayland')):
            patcher.start(); self.addCleanup(patcher.stop)
        return patch.object(self.m.urllib.request, 'urlopen', side_effect=lambda *_args, **_more: io.BytesIO(body.getvalue()))

    on = frozenset()

    def test_download_use_and_uninstall_an_extension(self):
        self.on = set()
        for name, prefix in (('krohnkite', ''), ('polonium', 'pkg/')):
            with self.package(name, prefix) as page:
                self.m.set_auto(['HDMI-A-1']); self.m.choose('discord', 'HDMI-A-1', 'direita')
                self.assertFalse(page.called)  # Nothing is downloaded before the person asks.
                self.m.use_manager(name)
            self.assertEqual(self.m.manager(), name)
            does = self.m.working(self.m.load())
            self.assertEqual((does['auto'], does['apps']['discord']['zone'], does['apps']['discord']['fill']), ([], [0, 0, 1, 1], True))
            self.assertIn('"auto": []', self.scripts[-1])
            self.assertEqual((self.m.load()['auto'], self.m.load()['apps']['discord']['zone']), (['HDMI-A-1'], [.5, 0, .5, 1]))
            self.m.use_manager(name)  # Already here: no download.
            self.m.remove_manager(name)
            self.assertEqual((self.m.manager(), self.m.version_of(name)), ('', None))
            self.assertIn('"auto": ["HDMI-A-1"]', self.scripts[-1])

    def test_only_one_organizes(self):
        self.on = set()
        with self.package('krohnkite'): self.m.use_manager('krohnkite')
        with self.package('polonium', 'pkg/'): self.m.use_manager('polonium')
        self.assertEqual(self.on & set(self.m.MANAGERS), {'polonium'})
        self.assertIn(('unloadScript', 'krohnkite'), self.calls)
        self.m.set_auto(['DP-3'])
        self.assertEqual(self.on, {self.m.NAME, self.m.BAR_NAME})
        self.assertIsNotNone(self.m.version_of('polonium'))

    def test_free_windows_the_fit_and_nothing_of_ours(self):
        self.on = set()
        # Who had the fit begins with free windows, and the screens are kept for when it is used again.
        self.m.EMPTY['mode'] = 'livre'
        self.m.write(self.m.PLACES, json.dumps({'schema': 1, 'apps': {}, 'auto': ['HDMI-A-1']}))
        self.m.renew()
        self.assertIn('"free": true', self.scripts[-1]); self.assertIn('"auto": []', self.scripts[-1])
        self.assertTrue(self.m.BAR_PACKAGE.exists())
        count = len(self.scripts); self.m.renew(); self.assertEqual(len(self.scripts), count)
        self.m.set_mode('auto')
        self.assertEqual((self.m.load()['mode'], self.m.load()['auto']), ('auto', ['HDMI-A-1']))
        self.assertIn('"free": false', self.scripts[-1])
        self.m.set_mode('kde')
        self.assertFalse(self.m.BAR_PACKAGE.exists())
        self.assertIn('"free": false', self.scripts[-1]); self.assertIn('"auto": []', self.scripts[-1])
        with self.assertRaises(ValueError): self.m.set_format('HDMI-A-1', '4')
        self.m.set_mode('livre'); self.m.set_format('HDMI-A-1', '4')
        self.assertIn('"format": {"HDMI-A-1": 4}', self.scripts[-1])

    def test_buttons_of_programs_that_draw_their_own_title_bar(self):
        for desktop, now, sent in (('KDE', "'appmenu:close'", ':minimize,maximize,close'), ('GNOME', "'appmenu:close'", None),
                                   ('KDE', "':minimize,maximize,close'", ':minimize,maximize,close'),
                                   ('KDE', "'close,minimize:'", None), ('KDE', '', None)):
            with patch.dict(os.environ, XDG_CURRENT_DESKTOP=desktop), patch.object(self.m, 'quiet_output', return_value=now + '\n'), \
                    patch.object(self.m, 'quiet') as quiet:
                self.m.window_buttons()
                self.assertEqual([call.args[-1] for call in quiet.call_args_list], [sent] if sent else [])

    def test_formats_and_options_of_the_page(self):
        self.on = set()
        self.m.set_auto(['HDMI-A-1'])
        self.m.set_format('HDMI-A-1', '4')
        self.assertIn('"format": {"HDMI-A-1": 4}', self.scripts[-1])
        self.assertNotIn('"format"', (self.m.PACKAGE / 'contents/code/main.js').read_text())  # Not again at every login.
        for output, number in (('DP-3', '4'), ('HDMI-A-1', '9'), ('HDMI-A-1', '-1')):
            with self.assertRaises(ValueError): self.m.set_format(output, number)
        self.m.set_option('bar', False)
        self.assertFalse(self.m.BAR_PACKAGE.exists()); self.assertNotIn(self.m.BAR_NAME, self.on)
        self.m.set_option('trade', False); self.assertIn('"trade": false', self.scripts[-1])
        self.assertEqual(self.m.valid_looks({'a|b': {'form': [2, 2], 'holes': [[1, 1], [2, 1]]}, 'c': {'box': [0, 0, .5, 1]}}), {'c': {'box': [0, 0, .5, 1]}})

    def test_changed_download_or_extension_that_does_not_load_changes_nothing(self):
        self.on = set()
        with self.package('krohnkite'):
            self.m.MANAGERS['krohnkite']['sha256'] = '0' * 64
            with self.assertRaisesRegex(RuntimeError, 'alterado'): self.m.use_manager('krohnkite')
        with self.package('krohnkite', id='outro'), self.assertRaisesRegex(RuntimeError, 'estrutura'): self.m.use_manager('krohnkite')
        self.assertIsNone(self.m.version_of('krohnkite'))
        with self.package('krohnkite', loads=False), self.assertRaisesRegex(RuntimeError, 'não carregou'): self.m.use_manager('krohnkite')
        self.assertEqual(self.m.manager(), '')
        with patch.dict(os.environ, XDG_SESSION_TYPE='x11'), self.assertRaisesRegex(ValueError, 'Wayland'): self.m.use_manager('polonium')
        with patch.object(self.m, 'plasma', lambda: (6, 3)), self.assertRaisesRegex(ValueError, '6.4'): self.m.use_manager('polonium')

    def test_divisions_made_in_kde_come_back_after_polonium(self):
        self.on = set()
        group = '[Tiling][mesa][tela]\n'
        self.m.CONFIG.mkdir(parents=True, exist_ok=True)
        (self.m.CONFIG / 'kwinrc').write_text(group + 'padding=4\ntiles={"tiles":[{"width":0.25}]}\n')
        with self.package('polonium', 'pkg/'): self.m.use_manager('polonium')
        (self.m.CONFIG / 'kwinrc').write_text(group + 'tiles={"tiles":[]}\n')
        self.m.remove_manager('polonium')
        self.assertIn(('kwriteconfig6', '--file', 'kwinrc', '--group', 'Tiling', '--group', 'mesa', '--group', 'tela',
                       '--key', 'tiles', '--', '{"tiles":[{"width":0.25}]}'), self.commands)
        self.assertFalse(self.m.TILES.exists())

    def test_damaged_record_is_kept(self):
        self.m.PLACES.parent.mkdir(parents=True)
        for text in ('{', '{"schema": 1, "apps": {"a": {}}, "divisions": {}}', '{"schema": 1, "apps": {}, "auto": 1}'):
            self.m.PLACES.write_text(text)
            with self.assertRaises(RuntimeError): self.m.save_places([])
            self.assertEqual(self.m.PLACES.read_text(), text)

    def test_new_version_of_the_central_renews_the_script_once(self):
        self.m.renew(); self.assertEqual(self.scripts, [])
        self.m.save_places([]); count = len(self.scripts)
        self.m.renew(); self.assertEqual(len(self.scripts), count)
        (self.m.PACKAGE / 'contents/code/main.js').write_text('antigo')
        self.m.renew(); self.assertEqual(len(self.scripts), count + 1)

    def test_the_memory_goes_to_the_disk_and_to_the_next_login(self):
        self.m.EMPTY['remember'] = True
        # From the version before: only what was chosen in the list is a choice; the rest follows the window.
        half = {'output': 'HDMI-A-1', 'zone': [.5, 0, .5, 1], 'name': 'Discord', 'icon': 'discord'}
        full = {'output': 'HDMI-A-1', 'zone': [0, 0, 1, 1], 'fill': True, 'name': 'Central', 'icon': 'central'}
        self.m.write(self.m.PLACES, json.dumps({'schema': 1, 'apps': {'discord': half, 'central': full}, 'auto': ['DP-3']}))
        self.m.renew()
        self.assertEqual((list(self.m.load()['apps']), list(self.m.left()['apps'])), (['discord'], ['central']))
        self.assertIn('--memoria', self.m.MEMORY_FILE.read_text())
        self.assertIn(('systemctl', '--user', 'stop', self.m.DISCORD_SERVICE), self.commands)
        count = len(self.scripts)
        zone = {'output': 'DP-3', 'zone': [.5, 0, .5, 1], 'fill': True, 'desktop': ''}
        self.m.remember(json.dumps({'apps': {'central': zone, 'discord': zone, 'ruim': {'output': 1}, 'kate#2': zone}, 'cols': {'DP-3': {'2': [.8, 1.2]}, 'X': 5}}))
        self.assertEqual(len(self.scripts), count)  # The session is not disturbed.
        last = self.m.left()
        self.assertEqual((last['apps']['central']['output'], last['apps']['central']['name'], last['cols']), ('DP-3', 'Central', {'DP-3': {'2': [.8, 1.2]}}))
        self.assertEqual(set(last['apps']), {'central', 'kate#2'})
        main = (self.m.PACKAGE / 'contents/code/main.js').read_text()
        self.assertIn('"fixed": ["discord"]', main); self.assertIn('[0.8, 1.2]', main)
        self.m.renew(); self.assertEqual(len(self.scripts), count)
        self.m.choose('discord', '', 'livre'); self.assertEqual(self.m.load()['apps'], {})
        self.m.LAST.write_text('{'); self.assertEqual(self.m.left()['apps'], {})
        self.assertTrue(self.m.LAST.with_suffix('.danificado').exists())

    def test_turning_the_memory_off_keeps_the_places_and_removing_leaves_nothing(self):
        self.m.EMPTY['remember'] = True
        self.m.renew()
        self.m.remember(json.dumps({'apps': {'kate': {'output': 'DP-3', 'rect': [1, 2, 300, 400], 'max': False, 'full': False}}}))
        self.m.set_remember(False)
        self.assertEqual(self.m.load()['apps']['kate']['rect'], [1, 2, 300, 400])
        self.assertFalse(self.m.LAST.exists() or self.m.MEMORY_FILE.exists())
        self.m.remember(json.dumps({'apps': {}})); self.assertFalse(self.m.LAST.exists())
        self.m.set_remember(True); self.assertEqual(list(self.m.left()['apps']), ['kate'])
        self.m.remove_all()
        self.assertFalse(any(path.exists() for path in (self.m.PLACES, self.m.LAST, self.m.MEMORY_FILE, self.m.PACKAGE, self.m.BAR_PACKAGE)))

    def test_the_glass_preview_enters_the_open_session_once(self):
        style = self.m.DATA / 'plasma/desktoptheme/Callas-violet/widgets/translucentbackground.svg'
        self.m.write(self.m.CONFIG / 'plasmarc', '[Theme]\nname=Callas-violet\n')
        sleep = patch.object(self.m.time, 'sleep'); sleep.start(); self.addCleanup(sleep.stop)
        self.m.refresh_preview(); self.assertEqual(self.commands, [])  # The drawing has not arrived yet.
        self.m.write(style, '')
        self.m.refresh_preview(); self.m.refresh_preview()
        self.assertEqual(self.commands, [('plasma-apply-desktoptheme', 'breeze-dark'), ('plasma-apply-desktoptheme', 'Callas-violet')])
        self.m.PREVIEW.unlink(); self.commands.clear()
        self.m.write(self.m.CONFIG / 'plasmarc', '[Theme]\nname=outro\n')
        self.m.refresh_preview(); self.assertEqual(self.commands, [])

    def test_outside_kde_nothing_is_written(self):
        self.m.EMPTY['remember'] = True
        with patch.object(self.m, 'scripting', side_effect=RuntimeError), self.assertRaises(RuntimeError): self.m.renew()
        self.assertFalse(self.m.PLACES.exists() or self.m.PACKAGE.exists())

    def test_discord_memory_of_callas_os_gives_way(self):
        spec = importlib.util.spec_from_file_location('discord_way', ROOT / 'janelas/callas-discord.py')
        memory = importlib.util.module_from_spec(spec); spec.loader.exec_module(memory)
        self.m.save_places(['discord'])
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.m.CONFIG)), patch.object(memory, 'watch_discord') as watch:
            memory.run_watch(); watch.assert_not_called()
            self.m.PLACES.write_text('{"apps": {}, "auto": ["DP-3"]}'); self.assertTrue(memory.chosen_in_central())
            self.m.PLACES.write_text('{"apps": {}, "remember": true}'); self.assertTrue(memory.chosen_in_central())
            self.m.PLACES.unlink(); self.assertFalse(memory.chosen_in_central())


class PageTests(unittest.TestCase):
    def page(self, apps=None, auto=(), loose=(), manager='', fixed=(), remember=False, mode='', **installed):
        managers = [dict(id='krohnkite', name='Krohnkite', version='0.9.11.1', installed=installed.get('krohnkite'), removable=True, outdated='krohnkite' in installed),
                    dict(id='polonium', name='Polonium', version='1.2.2', installed=installed.get('polonium'), removable=True, outdated=False)]
        with patch.object(gui.QTimer, 'singleShot'), patch.object(gui, 'monitor_model', return_value=''):
            page = gui.WindowsPage(); page.state = {'outputs': OUTPUTS, 'windows': [DISCORD, SPOTIFY], 'apps': apps or {}, 'auto': list(auto), 'loose': list(loose), 'fixed': list(fixed), 'remember': remember, 'manager': manager, 'managers': managers,
                                                       'mode': mode or ('auto' if auto else 'livre'), 'shapes': load('/x').SHAPES}
            page.show_state()
        self.addCleanup(page.deleteLater)
        return page

    def test_both_modes_offer_the_tool_without_a_wide_bar(self):
        for portable in (False, True):
            with patch.object(gui, 'PORTABLE', portable), patch.object(gui, 'portable_platform', return_value={'name': 'Bazzite'}), \
                    patch.object(gui.WindowsPage, 'refresh'), patch.object(gui.MonitorDialog, 'detect'):
                window = gui.Window(); window.show(); APP.processEvents()
                plates = window.cover.plates
                self.assertLess(max(plate.width() for plate in plates), window.width() / 2)
                next(tile for tile in plates if tile.text() == 'Monitores e janelas').click()
                self.assertIs(window.home_page.currentWidget(), window.areas[gui.DESK_AREA])
                for title, kind in (('Janelas', gui.WindowsPage), ('Monitores', gui.MonitorDialog)):
                    next(tile for tile in window.buttons if tile.text() == title).click()
                    APP.processEvents()
                    self.assertEqual(window.open_panel, kind.__name__)
                    self.assertTrue(window.panels[window.open_panel].isVisible())
                window.close(); window.deleteLater()

    def test_nothing_is_cut_and_the_formats_stay_in_one_line(self):
        for auto in ((), ('DP-3', 'HDMI-A-1')):
            page = self.page(auto=auto)
            for width in (640, 860, 1099, 1100, 1180):
                page.resize(width, 500); page.show(); APP.processEvents()
                with self.subTest(width=width, auto=auto):
                    self.assertLessEqual(page.scroll.widget().minimumSizeHint().width(), page.scroll.viewport().width())
                    self.assertEqual(page.columns, 2 if width >= 1100 else 1)
            page.close()

    def test_coming_back_reads_the_open_windows_again(self):
        page = self.page()
        with patch.object(page, 'refresh') as refresh:
            page.show(); refresh.assert_not_called()
            page.hide(); page.show(); refresh.assert_called_once_with()
        page.close()

    def choice(self, page, name):
        return next(c for c in page.findChildren(gui.PlaceChoice) if c.accessibleName() == 'Onde abre: ' + name)

    def test_the_list_shows_and_changes_where_a_program_opens(self):
        half = {'output': 'HDMI-A-1', 'zone': [.5, 0, .5, 1], 'name': 'Discord', 'icon': 'discord'}
        closed = {'output': 'DP-3', 'rect': [0, 0, 960, 1036], 'max': False, 'full': False, 'name': 'Kate', 'icon': 'kate'}
        page = self.page({'discord': half, 'kate': closed}, ['HDMI-A-1'], ['spotify'])
        self.assertEqual(self.choice(page, 'Discord').currentText(), 'HDMI-A-1, metade direita')
        self.assertEqual(self.choice(page, 'Kate').currentText(), 'DP-3, posição guardada')
        self.assertEqual(self.choice(page, 'Spotify').currentText(), 'Sempre solto, sem encaixar')
        texts = [label.full for label in page.findChildren(gui.ElidedLabel)]
        self.assertIn('Passando 10 px para a outra tela', texts); self.assertIn('Fechado agora', texts)
        with patch.object(page, 'act') as act:
            choice = self.choice(page, 'Discord')
            choice.activated.emit(choice.currentIndex()); act.assert_not_called()
            choice.activated.emit(choice.findText('DP-3, maximizado')); act.assert_called_once_with('--lugar', 'discord', 'DP-3', 'maximizado')

    def test_the_memory_needs_no_button(self):
        half = {'output': 'HDMI-A-1', 'zone': [.5, 0, .5, 1], 'name': 'Discord', 'icon': 'discord'}
        left = {'output': 'DP-3', 'rect': [0, 0, 960, 1036], 'max': False, 'full': False, 'name': 'Kate', 'icon': 'kate'}
        page = self.page({'discord': half, 'spotify': left, 'kate': left}, ['HDMI-A-1'], fixed=['discord'], remember=True)
        self.assertEqual(self.choice(page, 'Discord').currentText(), 'HDMI-A-1, metade direita')
        self.assertEqual(self.choice(page, 'Spotify').currentText(), 'Onde deixei por último')
        self.assertEqual(len(page.findChildren(gui.PlaceChoice)), 2)  # Closed programs do not fill the list.
        self.assertTrue(page.save_all.isHidden() and page.memory.isChecked())
        with patch.object(page, 'act') as act: page.memory.click()
        act.assert_called_once_with('--lembrar', 'nao')

    def test_who_organizes_the_windows(self):
        def buttons(page): return {b.accessibleName() for b in page.findChildren(gui.QPushButton) if ': ' in b.accessibleName()}
        half = {'output': 'HDMI-A-1', 'zone': [.5, 0, .5, 1], 'name': 'Discord', 'icon': 'discord'}
        page = self.page(auto=['DP-3'])
        self.assertLessEqual({'Baixar: Krohnkite', 'Baixar: Polonium'}, buttons(page))
        self.assertNotIn('Usar: Encaixe automático da Central', buttons(page))
        self.assertLessEqual({'Usar: Janelas livres', 'Usar: Desativado'}, buttons(page))
        with patch.object(page, 'act') as act:
            next(b for b in page.findChildren(gui.QPushButton) if b.accessibleName() == 'Baixar: Polonium').click()
            act.assert_called_once_with('--usar', 'polonium')
        page = self.page({'discord': half}, ['DP-3'], manager='polonium', polonium='1.2.2', krohnkite='0.9.10.0')
        self.assertEqual({b for b in buttons(page) if b.split(': ')[1] in ('Krohnkite', 'Polonium')},
                         {'Atualizar: Krohnkite', 'Usar: Krohnkite', 'Desinstalar: Krohnkite',
                          'Opções: Polonium', 'Desinstalar: Polonium'})
        self.assertEqual(self.choice(page, 'Discord').currentText(), 'HDMI-A-1')
        self.assertEqual(self.choice(page, 'Discord').count(), 3)
        self.assertEqual([c for c in page.findChildren(gui.QCheckBox) if c.isVisibleTo(page)], [page.memory])
        with patch.object(page, 'act') as act: page.switch.click()
        act.assert_called_once_with('--modo', 'kde')

    def test_one_click_turns_everything_off_and_back(self):
        for mode, sent, text in (('kde', 'livre', 'Ativar'), ('livre', 'kde', 'Desativar'), ('auto', 'kde', 'Desativar')):
            page = self.page(auto=['DP-3'] if mode == 'auto' else [], mode=mode)
            self.assertEqual(page.switch.text(), text)
            with patch.object(page, 'act') as act: page.switch.click()
            act.assert_called_once_with('--modo', sent)
            self.assertEqual(page.shapes_panel.isVisibleTo(page), mode != 'kde')
            self.assertEqual(len(page.findChildren(gui.FormatButton)), {'kde': 0, 'livre': 12, 'auto': 6}[mode])
        with patch.object(page, 'act') as act: next(c for c in page.findChildren(gui.QCheckBox) if c.text() == 'HDMI-A-1').click()
        act.assert_called_once_with('--encaixe', 'HDMI-A-1', 'DP-3')


if __name__ == '__main__':
    unittest.main()
