#!/usr/bin/env python3
"""Window places chosen in the Central: where each program opens and how a screen is divided.

The work is done by a KWin script in the profile of the person. KWin loads it
before any program at login, so there is no service to start and nothing to
race with. Only what the person saves is kept: positions are never learned from
a splash screen, a login or a shutdown.
"""
from configparser import ConfigParser, Error as ConfigError
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HOME = Path.home()
DATA = Path(os.environ.get('XDG_DATA_HOME') or HOME / '.local/share')
CONFIG = Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config')
STATE = Path(os.environ.get('XDG_STATE_HOME') or HOME / '.local/state') / 'callas-central'
PLACES = CONFIG / 'callas-central/janelas.json'
NAME = 'callas-janelas'
PACKAGE = DATA / 'kwin/scripts' / NAME
DISCORD_SERVICE = 'callas-discord-memory.service'  # only in Callas OS
CENTRAL = 'io.github.callas157.atualizadordosistema'
EMPTY = {'schema': 1, 'apps': {}, 'divisions': {}}
METADATA = {
    'KPackageStructure': 'KWin/Script', 'X-Plasma-API': 'javascript', 'X-Plasma-MainScript': 'code/main.js',
    'KPlugin': {'Id': NAME, 'Name': 'Lugares das janelas (Central Callas OS)', 'License': 'MIT', 'Version': '1.0',
                'Description': 'Abre cada programa no lugar escolhido na Central.'}}

COMMON = r'''
function all(){return typeof workspace.windowList==='function'?workspace.windowList():workspace.stackingOrder;}
function key(w){return String(w.resourceClass||'').toLowerCase();}
function screens(){return workspace.screenOrder||workspace.screens||[];}
function usable(o){return workspace.clientArea(KWin.MaximizeArea,o,workspace.currentDesktop);}
function plain(g){return {x:Math.round(g.x),y:Math.round(g.y),width:Math.round(g.width),height:Math.round(g.height)};}
function program(w){
    if(!w||w.deleted||!w.normalWindow||w.transient||w.splash||w.popupWindow||w.skipTaskbar||!key(w))return false;
    // Every small notice of Steam is a normal window too; only the main one is called Steam.
    return key(w)!=='steam'||String(w.caption)==='Steam';
}
'''

ENGINE = r'''(function(){
const DATA=__DATA__,NOW=__NOW__,TICK=120,SETTLE=50,WAIT=250;
__COMMON__
const records=Object.create(null);
function fit(rect,area){
    const width=Math.min(rect.width,area.width),height=Math.min(rect.height,area.height);
    return {x:Math.max(area.x,Math.min(rect.x,area.x+area.width-width)),
            y:Math.max(area.y,Math.min(rect.y,area.y+area.height-height)),width:width,height:height};
}
function part(area,zone){
    // Neighbours share the same edge, without a gap or an overlap of one pixel.
    const left=Math.round(area.x+zone[0]*area.width),top=Math.round(area.y+zone[1]*area.height);
    return {x:left,y:top,width:Math.round(area.x+(zone[0]+zone[2])*area.width)-left,
            height:Math.round(area.y+(zone[1]+zone[3])*area.height)-top};
}
function screenOf(place){return screens().find(function(o){return String(o.name)===place.output;});}
function wanted(place,screen){
    const area=usable(screen);
    if(place.zone)return part(area,place.zone);
    return fit({x:screen.geometry.x+place.rect[0],y:screen.geometry.y+place.rect[1],
                width:place.rect[2],height:place.rect[3]},area);
}
function near(a,b){return ['x','y','width','height'].every(function(k){return Math.abs(a[k]-b[k])<=1;});}
function stop(r){r.done=true;r.timer.stop();}
function holder(w){
    // The first window of a program has the place; a second one goes where KWin puts it.
    return Object.keys(records).some(function(id){const r=records[id];
        return r.w!==w&&r.placed&&key(r.w)===key(w);});
}
function ready(r){
    const w=r.w,place=r.place;
    if(!program(w)||holder(w))return false;
    // Update and loading screens have a fixed size.
    if(!w.resizeable&&!w.fullScreen&&!Number(w.maximizeMode))return false;
    const size=w.frameGeometry;
    if(place.rect&&size.width<place.rect[2]/2&&size.height<place.rect[3]/2&&r.ticks<12)return false;
    return true;
}
function put(r,screen){
    const w=r.w,place=r.place,mode=Number(w.maximizeMode);
    const target=wanted(place,screen),here=w.output&&String(w.output.name)===place.output;
    if(place.full){
        if(here&&w.fullScreen)return true;
        w.fullScreen=false;workspace.sendClientToScreen(w,screen);w.frameGeometry=target;w.fullScreen=true;return false;
    }
    if(w.fullScreen){w.fullScreen=false;return false;}
    if(place.max){
        if(here&&mode===3)return true;
        if(!here){if(mode)w.setMaximize(false,false);workspace.sendClientToScreen(w,screen);w.frameGeometry=target;}
        w.setMaximize(true,true);return false;
    }
    if(mode){w.setMaximize(false,false);w.frameGeometry=target;return false;}
    const now=w.frameGeometry;
    let goal=target;
    const least=w.minSize;
    if(least&&(least.width>target.width||least.height>target.height))
        goal=fit({x:target.x,y:target.y,width:Math.max(target.width,Math.round(least.width)),
                  height:Math.max(target.height,Math.round(least.height))},usable(screen));
    if(r.changes>=3&&(Math.abs(now.width-goal.width)>1||Math.abs(now.height-goal.height)>1)){
        // The program has a minimum size: keep it, but never let it cross to the other screen.
        goal=fit({x:target.x,y:target.y,width:now.width,height:now.height},usable(screen));
        if(now.width>usable(screen).width||now.height>usable(screen).height)return true;
    }
    if(near(now,goal))return true;
    w.frameGeometry=goal;return false;
}
function step(r){
    if(r.done)return;
    ++r.ticks;
    const screen=screenOf(r.place);
    if(!screen){r.missing=true;r.timer.stop();return;}
    if(!r.placed){
        if(!ready(r)){if(r.ticks>WAIT)stop(r);else r.timer.start();return;}
        r.placed=true;r.ticks=0;
    }
    if(!put(r,screen)&&++r.changes>=12){stop(r);return;}
    // Programs such as Discord apply their own size a little after opening.
    if(r.ticks>=SETTLE)stop(r);else r.timer.start();
}
function begin(w,place){
    const old=records[String(w.internalId)];if(old)stop(old);
    const timer=new QTimer();timer.interval=TICK;timer.singleShot=true;
    const r={w:w,place:place,timer:timer,ticks:0,changes:0,placed:false,missing:false,done:false};
    records[String(w.internalId)]=r;
    timer.timeout.connect(function(){step(r);});
    step(r);
}
function zoneAt(point){
    for(const screen of screens()){
        const g=screen.geometry,division=DATA.divisions[String(screen.name)];
        if(!division||!division.snap||point.x<g.x||point.y<g.y||point.x>=g.x+g.width||point.y>=g.y+g.height)continue;
        for(const zone of division.zones){
            const p=part(usable(screen),zone);
            // Only the middle attracts, so a window can still be left loose anywhere else.
            if(Math.abs(point.x-p.x-p.width/2)<p.width/4&&Math.abs(point.y-p.y-p.height/2)<p.height/4)return p;
        }
    }
    return null;
}
const snapping=Object.keys(DATA.divisions).some(function(name){return DATA.divisions[name].snap;});
function watch(w,existing){
    if(!w||!w.internalId)return;
    let zone=null;
    if(w.interactiveMoveResizeStarted)w.interactiveMoveResizeStarted.connect(function(){
        const r=records[String(w.internalId)];if(r)stop(r);  // The person decides from here on.
        zone=null;
    });
    if(snapping&&w.normalWindow){
        w.interactiveMoveResizeStepped.connect(function(){
            zone=w.move&&w.resizeable?zoneAt(workspace.cursorPos):null;
            if(zone)workspace.showOutline(zone.x,zone.y,zone.width,zone.height);else workspace.hideOutline();
        });
        w.interactiveMoveResizeFinished.connect(function(){
            if(!zone)return;
            const target=zone;zone=null;workspace.hideOutline();
            if(!Number(w.maximizeMode)&&!w.fullScreen)w.frameGeometry=target;
        });
    }
    const consider=function(){
        const place=DATA.apps[key(w)];
        if(place&&!records[String(w.internalId)])begin(w,place);
    };
    if(existing){
        if(NOW[key(w)]&&w===largest(key(w)))begin(w,NOW[key(w)]);
        else if(DATA.apps[key(w)]&&program(w))
            records[String(w.internalId)]={w:w,placed:true,done:true,timer:{stop:function(){},start:function(){}}};
        return;
    }
    if(w.windowClassChanged)w.windowClassChanged.connect(consider);
    consider();
}
function largest(name){
    let best=null;
    all().forEach(function(w){if(key(w)===name&&program(w)&&(!best||
        w.frameGeometry.width*w.frameGeometry.height>best.frameGeometry.width*best.frameGeometry.height))best=w;});
    return best;
}
workspace.windowAdded.connect(function(w){watch(w,false);});
workspace.windowRemoved.connect(function(w){
    const id=String(w.internalId),r=records[id];if(r){stop(r);delete records[id];}
});
if(workspace.screensChanged)workspace.screensChanged.connect(function(){
    Object.keys(records).forEach(function(id){const r=records[id];
        if(r.missing&&!r.done&&screenOf(r.place)){r.missing=false;r.ticks=0;step(r);}});
});
all().slice().forEach(function(w){watch(w,true);});
})();
'''

LISTING = r'''(function(){
__COMMON__
const windows=[];
all().forEach(function(w){
    if(!program(w)||!w.output||w.minimized&&!w.frameGeometry.width)return;
    windows.push({key:key(w),desktop:String(w.desktopFileName||''),output:String(w.output.name),
        rect:plain(w.frameGeometry),max:Number(w.maximizeMode)===3,full:Boolean(w.fullScreen)});
});
callDBus(__SERVICE__,'/Lugares',__SERVICE__,'receive',JSON.stringify({windows:windows,
    outputs:screens().map(function(o){return {name:String(o.name),rect:plain(o.geometry),area:plain(usable(o))};})}));
})();
'''


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.callas-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(text)
        os.chmod(name, 0o644)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def whole(value):
    return type(value) is int and abs(value) < 1000000


def valid_zone(zone):
    return (isinstance(zone, list) and len(zone) == 4 and all(type(n) in (int, float) for n in zone)
            and all(0 <= n <= 1 for n in zone) and min(zone[2:]) > 0.05
            and zone[0] + zone[2] <= 1.001 and zone[1] + zone[3] <= 1.001)


def valid_place(place):
    if not isinstance(place, dict) or not isinstance(place.get('output'), str) or not place['output']:
        return False
    if place.get('zone') is not None:
        return valid_zone(place['zone'])
    rect = place.get('rect')
    return isinstance(rect, list) and len(rect) == 4 and all(map(whole, rect)) and min(rect[2:]) > 0


def load():
    """What the person saved. A damaged file is reported, never replaced in silence."""
    try:
        data = json.loads(PLACES.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return json.loads(json.dumps(EMPTY))
    except ValueError as error:
        raise RuntimeError(f'O registro de lugares está danificado: {PLACES}') from error
    if (not isinstance(data, dict) or data.get('schema') != 1 or not isinstance(data.get('apps'), dict)
            or not isinstance(data.get('divisions'), dict) or not all(map(valid_place, data['apps'].values()))
            or not all(isinstance(item, dict) and isinstance(item.get('zones'), list) and all(map(valid_zone, item['zones']))
                       for item in data['divisions'].values())):
        raise RuntimeError(f'O registro de lugares não foi reconhecido: {PLACES}')
    return data


def slim(apps):
    return {key: {name: value for name, value in place.items() if name not in ('name', 'icon')}
            for key, place in apps.items()}


def code_for(data, now=None):
    # DATA goes last: a program name is text of others and must not be replaced again.
    return (ENGINE.replace('__COMMON__', COMMON).replace('__NOW__', json.dumps(slim(now or {})))
            .replace('__DATA__', json.dumps({'apps': slim(data['apps']), 'divisions': data['divisions']})))


def bus():
    from PySide6.QtDBus import QDBusConnection
    connection = QDBusConnection.sessionBus()
    if not connection.isConnected():
        raise RuntimeError('Abra a Central em uma sessão do KDE Plasma.')
    return connection


def scripting(method, *arguments):
    from PySide6.QtDBus import QDBusMessage
    message = QDBusMessage.createMethodCall('org.kde.KWin', '/Scripting', 'org.kde.kwin.Scripting', method)
    message.setArguments(list(arguments))
    answer = bus().call(message)
    if answer.type() == QDBusMessage.MessageType.ErrorMessage:
        raise RuntimeError('O KWin não respondeu. As janelas não foram alteradas.')
    return answer.arguments()[0] if answer.arguments() else None


def run_script(name, path):
    if scripting('isScriptLoaded', name):
        scripting('unloadScript', name)
    if scripting('loadScript', str(path), name) < 0:
        raise RuntimeError('O KWin não carregou os lugares das janelas.')
    scripting('start')


def survey():
    """Open programs and screens, as KWin sees them."""
    from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, QTimer, Slot, ClassInfo
    from PySide6.QtDBus import QDBusConnection
    application = QCoreApplication.instance() or QCoreApplication([])
    service = f'io.github.Callas157.Lugares.p{os.getpid()}'
    received = []
    loop = QEventLoop()

    @ClassInfo({'D-Bus Interface': service})
    class Receiver(QObject):
        @Slot(str)
        def receive(self, text):
            received.append(json.loads(text))
            loop.quit()

    receiver, connection = Receiver(), bus()
    if not connection.registerService(service) or not connection.registerObject(
            '/Lugares', receiver, QDBusConnection.RegisterOption.ExportAllSlots):
        raise RuntimeError('Não consegui falar com o KWin.')
    name = f'callas-lugares-{os.getpid()}'
    with tempfile.TemporaryDirectory(prefix='callas-lugares-') as folder:
        path = Path(folder) / 'lista.js'
        path.write_text(LISTING.replace('__COMMON__', COMMON).replace('__SERVICE__', json.dumps(service)), encoding='utf-8')
        try:
            run_script(name, path)
            QTimer.singleShot(8000, loop.quit)
            if not received:
                loop.exec()
        finally:
            scripting('unloadScript', name)
            connection.unregisterObject('/Lugares')
            connection.unregisterService(service)
    del application
    if not received:
        raise RuntimeError('O KWin não informou as janelas abertas. Tente de novo.')
    best = {}
    for window in received[0]['windows']:
        size = window['rect']['width'] * window['rect']['height']
        if window['key'] != CENTRAL and (window['key'] not in best or size > best[window['key']][0]):
            best[window['key']] = size, window
    return {'outputs': received[0]['outputs'], 'windows': [window for _size, window in best.values()]}


def launchers():
    folders = [DATA, DATA / 'flatpak/exports/share', Path('/var/lib/flatpak/exports/share'),
               *map(Path, (os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share').split(':'))]
    found = {}
    for folder in dict.fromkeys(folders):
        for path in sorted((folder / 'applications').glob('*.desktop')):
            found.setdefault(path.stem.lower(), path)
    return found


def describe(window, entries, by_class):
    """Name and icon of a program, from its menu entry."""
    def read(path):
        entry = ConfigParser(interpolation=None, strict=False)
        entry.optionxform = str
        try:
            entry.read(path, encoding='utf-8')
            return entry['Desktop Entry']
        except (OSError, ConfigError, KeyError, UnicodeDecodeError):
            return {}
    path = entries.get(window['desktop'].lower()) or entries.get(window['key'])
    if path is None:
        if not by_class:
            by_class[''] = None
            for item in entries.values():
                by_class.setdefault(str(read(item).get('StartupWMClass', '')).lower(), item)
        path = by_class.get(window['key'])
    entry = read(path) if path else {}
    name = entry.get('Name[pt_BR]') or entry.get('Name') or window['key'].split('.')[-1].replace('-', ' ').title()
    return {'name': name, 'icon': entry.get('Icon') or window['key']}


def place_of(window, outputs):
    """The place of a window, brought back inside its own screen when it crosses to another."""
    output = next(item for item in outputs if item['name'] == window['output'])
    rect, area, screen = window['rect'], output['area'], output['rect']
    width, height = min(rect['width'], area['width']), min(rect['height'], area['height'])
    left = max(area['x'], min(rect['x'], area['x'] + area['width'] - width))
    top = max(area['y'], min(rect['y'], area['y'] + area['height'] - height))
    return {'output': output['name'], 'rect': [left - screen['x'], top - screen['y'], width, height],
            'max': window['max'], 'full': window['full']}


def leak(window, outputs):
    """Pixels of a loose window that are over another screen."""
    if window['max'] or window['full']:
        return 0
    rect, worst = window['rect'], 0
    for output in outputs:
        if output['name'] == window['output']:
            continue
        other = output['rect']
        across = min(rect['x'] + rect['width'], other['x'] + other['width']) - max(rect['x'], other['x'])
        down = min(rect['y'] + rect['height'], other['y'] + other['height']) - max(rect['y'], other['y'])
        if across > 0 and down > 0:
            worst = max(worst, min(across, down))
    return worst


def quiet(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=20, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def enable(state):
    command = ['kwriteconfig6', '--file', 'kwinrc', '--group', 'Plugins', '--key', NAME + 'Enabled']
    if not quiet(*command, *(('--type', 'bool', 'true') if state else ('--delete', ''))):
        raise RuntimeError('Não consegui gravar a configuração do KWin.')


def apply(data, now=None, *, save=True):
    """Keep the choices, load them in this session and at every login."""
    active = bool(data['apps'] or any(item.get('snap') for item in data['divisions'].values()))
    if save:
        write(PLACES, json.dumps(data, ensure_ascii=False, indent=1) + '\n')
        if active:
            write(PACKAGE / 'metadata.json', json.dumps(METADATA, ensure_ascii=False, indent=1) + '\n')
            write(PACKAGE / 'contents/code/main.js', code_for(data))
        enable(active)
        # Callas OS has a memory just for Discord. Two owners of one window would fight.
        quiet('systemctl', '--user', 'stop' if 'discord' in data['apps'] else 'start', DISCORD_SERVICE)
    if active or now:
        path = STATE / 'janelas-sessao.js'
        write(path, code_for(data, now))
        run_script(NAME, path)
    elif scripting('isScriptLoaded', NAME):
        scripting('unloadScript', NAME)
    if save and not active:
        shutil.rmtree(PACKAGE, ignore_errors=True)


def state():
    data, seen = load(), survey()
    entries, by_class = launchers(), {}
    for window in seen['windows']:
        window.update(describe(window, entries, by_class), leak=leak(window, seen['outputs']))
    return {**seen, 'windows': sorted(seen['windows'], key=lambda item: item['name'].casefold()),
            'apps': data['apps'], 'divisions': data['divisions']}


def save_places(keys, *, only_new=False):
    """Save the open programs in keys, or every one of them when keys is empty."""
    current = state()
    data = load()
    chosen = [window for window in current['windows'] if (not keys or window['key'] in keys)
              and not (only_new and window['key'] in data['apps'])]
    if not chosen:
        if only_new:
            return print('Janelas: os programas abertos já têm lugar.' if current['windows'] else 'Janelas: nenhum programa aberto.')
        raise ValueError('Abra o programa e deixe a janela no lugar certo antes de guardar.')
    now = {}
    for window in chosen:
        place = place_of(window, current['outputs'])
        old = data['apps'].get(window['key'], {})
        output = next(item for item in current['outputs'] if item['name'] == window['output'])
        if old.get('zone') and old['output'] == place['output'] and same_as_zone(place, old['zone'], output):
            place = {'output': old['output'], 'zone': old['zone']}  # Still in its part of the divided screen.
        data['apps'][window['key']] = {**place, 'name': window['name'], 'icon': window['icon']}
        if window['leak']:
            now[window['key']] = data['apps'][window['key']]
    apply(data, now)
    print('Lugar guardado: ' + ', '.join(window['name'] for window in chosen) + '.')


def same_as_zone(place, zone, output):
    area, screen = output['area'], output['rect']
    expected = (area['x'] - screen['x'] + zone[0] * area['width'], area['y'] - screen['y'] + zone[1] * area['height'],
                zone[2] * area['width'], zone[3] * area['height'])
    return not place['max'] and not place['full'] and all(abs(a - b) <= 2 for a, b in zip(place['rect'], expected))


def forget(key):
    data = load()
    if key not in data['apps']:
        raise ValueError('Esse programa não tem lugar guardado.')
    name = data['apps'].pop(key).get('name') or key
    apply(data)
    print(f'{name} volta a abrir onde o KDE escolher.')


def divide(request):
    """Put programs side by side now and, when asked, every time they open."""
    output, zones, keys = request.get('output'), request.get('zones'), request.get('apps')
    if (not isinstance(output, str) or not isinstance(zones, list) or not 1 <= len(zones) <= 9
            or not all(map(valid_zone, zones)) or not isinstance(keys, list) or len(keys) != len(zones)
            or any(key is not None and not isinstance(key, str) for key in keys)):
        raise ValueError('Divisão inválida.')
    used = [key for key in keys if key]
    if len(used) != len(set(used)):
        raise ValueError('Escolha um programa diferente para cada parte da tela.')
    current = state()
    if output not in [item['name'] for item in current['outputs']]:
        raise ValueError('Esse monitor não está ligado.')
    data, now = load(), {}
    known = {**data['apps'], **{window['key']: window for window in current['windows']}}
    for key, zone in zip(keys, zones):
        if not key:
            continue
        if key not in known:
            raise ValueError('Um dos programas foi fechado. Escolha de novo.')
        now[key] = {'output': output, 'zone': zone, 'name': known[key]['name'], 'icon': known[key]['icon']}
    data['divisions'][output] = {'zones': zones, 'snap': bool(request.get('snap'))}
    if request.get('always'):
        data['apps'].update(now)
    apply(data, now)
    names = [item['name'] for item in now.values()]
    print(('Pronto: ' + ' e '.join(filter(None, (', '.join(names[:-1]), names[-1]))) + (
        ' na tela dividida.' if len(names) > 1 else ' no lugar.')) if names else 'Divisão guardada.')


def renew():
    """After an update of the Central, the script in the profile follows the new version."""
    if not PLACES.is_file():
        return
    data, main = load(), PACKAGE / 'contents/code/main.js'
    if (PACKAGE / 'metadata.json').is_file() and (not main.is_file() or main.read_text(encoding='utf-8') != code_for(data)):
        apply(data)


def remove_all():
    """Used when the Central is uninstalled."""
    try:
        if scripting('isScriptLoaded', NAME):
            scripting('unloadScript', NAME)
    except (ImportError, RuntimeError):
        pass
    if PACKAGE.exists():
        enable(False)
        shutil.rmtree(PACKAGE)
    PLACES.unlink(missing_ok=True)


def main(arguments):
    if os.geteuid() == 0:
        raise ValueError('Execute como o usuário da sessão gráfica.')
    match arguments:
        case ['--estado']:
            print(json.dumps(state(), ensure_ascii=False))
        case ['--guardar', *keys]:
            save_places(keys)
        case ['--guardar-novos', *keys] if keys:
            save_places(keys, only_new=True)
        case ['--esquecer', key]:
            forget(key)
        case ['--dividir', request]:
            divide(json.loads(request))
        case ['--renovar']:
            renew()
        case ['--remover']:
            remove_all()
        case _:
            raise ValueError('Operação inválida.')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
