#!/usr/bin/env python3
"""Windows of the Central: where each program opens and the automatic fit of a screen.

With the automatic fit, the windows of a screen share it: one opens, closes, is
dragged or resized and the others follow. It does what tiling extensions such as
Krohnkite do, in the same script that keeps the places, so there is a single
owner of each window.

The work is done by a KWin script in the profile of the person. KWin loads it
before any program at login, so there is no service to start and nothing to
race with. It also remembers where each window is left: a script of KWin cannot
write files, so it hands the change over D-Bus to this program, which D-Bus opens
only for that, writes to the disk at once and leaves. Only what the person does
counts: never a splash screen, a login, a shutdown or a screen that went to sleep.
"""
from configparser import ConfigParser, Error as ConfigError
import contextlib
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

HOME = Path.home()
DATA = Path(os.environ.get('XDG_DATA_HOME') or HOME / '.local/share')
CONFIG = Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config')
STATE = Path(os.environ.get('XDG_STATE_HOME') or HOME / '.local/state') / 'callas-central'
PLACES = CONFIG / 'callas-central/janelas.json'
LAST = CONFIG / 'callas-central/janelas-ultimas.json'  # where each window was left, written on every change
NAME = 'callas-janelas'
MEMORY = 'io.github.Callas157.Janelas'
MEMORY_FILE = DATA / 'dbus-1/services' / f'{MEMORY}.service'
PACKAGE = DATA / 'kwin/scripts' / NAME
BAR_NAME = 'callas-formatos'
BAR_PACKAGE = DATA / 'kwin/scripts' / BAR_NAME
PREVIEW = STATE / 'previa-de-vidro'  # the open session already draws the glass preview
TILES = STATE / 'divisoes-do-kde.json'  # the custom tiles of KDE, which Polonium replaces with its own
DISCORD_SERVICE = 'callas-discord-memory.service'  # only in Callas OS
OTHER_TILERS = ('fluid-tile', 'bismuth')
# Extensions of other authors that can take the place of the automatic fit. Nothing of them comes with the
# Central: the person downloads each one. Version and SHA-256 go together, after a test in a real KWin.
MANAGERS = {
    'krohnkite': {
        'name': 'Krohnkite', 'version': '0.9.11.1',
        'link': 'https://codeberg.org/anametologin/Krohnkite/releases/download/0.9.11.1/krohnkite-0.9.11.1.kwinscript',
        'sha256': '161930160cd071f79f2825af647092fcddfe1845dea85e66588e2a5946fa64f3'},
    'polonium': {
        'name': 'Polonium', 'version': '1.2.2', 'plasma': (6, 4), 'wayland': True,
        'link': 'https://github.com/zeroxoneafour/polonium/releases/download/v1.2.2/polonium.kwinscript',
        'sha256': '2609ae7a85d90bd16144dd1fef6dbab44d5f48c25169da264c15809e7763d7f7'}}
# 'divisions' is from 3.76: it stays empty so that version can still read the file.
EMPTY = {'schema': 1, 'apps': {}, 'divisions': {}, 'auto': [], 'screens': [], 'mode': 'livre', 'loose': [], 'remember': True, 'bar': True, 'trade': True}
# What the Central does with the windows: free as in Windows, fitted by themselves, or nothing (only KDE).
MODES = ('livre', 'auto', 'kde')
SIDES = {'esquerda': [0, 0, .5, 1], 'direita': [.5, 0, .5, 1]}
SIDES_UP = {'esquerda': [0, 0, 1, .5], 'direita': [0, .5, 1, .5]}  # a screen in portrait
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

# The formats: how many windows each column has and, when they are not equal, the width of the columns.
SHAPES = [{'form': [1, 1], 'name': 'Lado a lado'}, {'form': [2], 'name': 'Uma em cima da outra'},
          {'form': [1, 1, 1], 'name': 'Três colunas'}, {'form': [1, 2], 'name': 'Uma grande e duas pequenas'},
          {'form': [2, 2], 'name': 'Quatro partes'}, {'form': [1, 1, 1], 'cols': [.5, 1, .5], 'name': 'Uma no centro'}]
# Which programs take part in the fit, and the formats offered while a window is dragged.
# The bar that is drawn and the script that places the windows read the same lines.
FORMATS = r'''
const NEVER=/^(steam_app_|gamescope|gsr-|krunner|ksplash|plasmashell|kwin_wayland|xwaylandvideobridge|yakuake)|\.exe$|spectacle|polkit|kruler/;
const FORMATS=__SHAPES__;
function fits(w,loose){
    if(!program(w)||loose.indexOf(key(w))>=0||NEVER.test(key(w))||/picture.in.picture|imagem em imagem/i.test(String(w.caption)))return false;
    if(!w.resizeable&&!w.fullScreen&&!Number(w.maximizeMode))return false;  // Loading and update screens have a fixed size.
    const most=w.maxSize;
    return !(most&&(most.width>0&&most.width<600||most.height>0&&most.height<400));
}
function bar(area){
    const up=area.height>area.width,wide=up?54:96,tall=up?96:54,gap=12,cells=[];
    const width=FORMATS.length*(wide+gap)+gap,x=Math.round(area.x+(area.width-width)/2),y=area.y+30;
    FORMATS.forEach(function(format,f){
        const long=up?tall:wide,short=up?wide:tall,all=(format.cols||format.form).reduce(function(a,b,i){return a+(format.cols?b:1);},0);
        let from=0,number=0;
        format.form.forEach(function(count,c){
            const size=long*(format.cols?format.cols[c]:1)/all;
            for(let i=0;i<count;++i){
                const a=from,b=short*i/count,h=short/count;
                cells.push({format:f,cell:number++,x:x+gap+f*(wide+gap)+(up?b:a),y:y+gap+(up?a:b),width:up?h:size,height:up?size:h});
            }
            from+=size;
        });
    });
    return {x:x,y:y,width:width,height:tall+2*gap,cells:cells};
}
function pointed(area,p){
    return DATA.bar===false?null:bar(area).cells.find(function(c){return p.x>=c.x&&p.y>=c.y&&p.x<c.x+c.width&&p.y<c.y+c.height;})||null;
}
'''.replace('__SHAPES__', json.dumps([{key: shape[key] for key in ('form', 'cols') if key in shape} for shape in SHAPES]))

ENGINE = r'''(function(){
const DATA=__DATA__,NOW=__NOW__,TICK=120,SETTLE=50,WAIT=250;
__FORMATS__
const AUTO=DATA.auto,LOOSE=DATA.loose,FIXED=DATA.fixed||[],REMEMBER=Boolean(DATA.remember),FREE=Boolean(DATA.free);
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
function screenNamed(name){return screens().find(function(o){return String(o.name)===name;});}
function screenOf(place){return screenNamed(place.output);}
function wanted(place,screen,current){
    const area=usable(screen);
    if(place.zone&&!place.fill)return part(area,place.zone);
    if(place.fill){
        const w=current.frameGeometry;
        return fit({x:Math.round(area.x+(area.width-w.width)/2),y:Math.round(area.y+(area.height-w.height)/2),
                    width:w.width,height:w.height},area);
    }
    return fit({x:screen.geometry.x+place.rect[0],y:screen.geometry.y+place.rect[1],
                width:place.rect[2],height:place.rect[3]},area);
}
function near(a,b){return ['x','y','width','height'].every(function(k){return Math.abs(a[k]-b[k])<=1;});}
function stop(r){
    if(r.done)return;
    r.done=true;r.timer.stop();
    // Placed, maximized for example: it still has a part of the screen for when it is restored.
    if(r.placed&&!r.w.deleted&&isAuto(r.place.output)&&tileable(r.w))adopt(r.w,r.place.output);
}
// Two windows of a program have two places. The second one only counts when both open together,
// as in a restored session: later on, a new window or a login window stays where KWin puts it.
const slots=Object.create(null);
function slot(w){
    const id=String(w.internalId);
    if(slots[id])return slots[id];
    const same=Object.keys(slots).map(function(i){return slots[i];}).filter(function(s){return s.key===key(w);});
    let n=1;
    while(same.some(function(s){return s.n===n;}))++n;
    return {key:key(w),n:n,born:Date.now(),late:n>1&&same.some(function(s){return Date.now()-s.born>20000;})};
}
function take(w){return slots[String(w.internalId)]=slot(w);}
function entry(s){return s.n>1?s.key+'#'+s.n:s.key;}
function saved(w){const s=slot(w);return !s.late&&DATA.apps[entry(s)]||null;}
function ready(r){
    const w=r.w,place=saved(w)||r.place;
    // Another window has the place for now: this one waits for it.
    if(!program(w)||!r.asked&&!saved(w))return false;
    // Update and loading screens have a fixed size.
    if(!w.resizeable&&!w.fullScreen&&!Number(w.maximizeMode))return false;
    const size=w.frameGeometry;
    if(place.rect&&size.width<place.rect[2]/2&&size.height<place.rect[3]/2&&r.ticks<12)return false;
    if(!r.asked)r.place=saved(w);
    take(w);
    return true;
}
function put(r,screen){
    const w=r.w,place=r.place,mode=Number(w.maximizeMode);
    const target=wanted(place,screen,w),here=w.output&&String(w.output.name)===place.output;
    if(place.fill&&here)return true;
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
    // Maximized some time after it was placed: that was the person.
    if(REMEMBER&&r.ticks>20&&!r.place.max&&!r.place.full&&mode(r.w)===3){stop(r);touch(r.w,true);return;}
    if(!put(r,screen)&&++r.changes>=12){stop(r);return;}
    // Programs such as Discord apply their own size a little after opening.
    if(r.ticks>=(r.place.max?12:SETTLE))stop(r);else r.timer.start();
}
function begin(w,place,asked){
    const old=records[String(w.internalId)];if(old)stop(old);
    const timer=new QTimer();timer.interval=TICK;timer.singleShot=true;
    const r={w:w,place:place,asked:asked,timer:timer,ticks:0,changes:0,placed:false,missing:false,done:false};
    records[String(w.internalId)]=r;
    timer.timeout.connect(function(){step(r);});
    step(r);
}

// --- Automatic fit: the windows of a screen share it, and change together ----------
const tiles=Object.create(null),lines=Object.create(null),timers=[];
function isAuto(name){return AUTO.indexOf(name)>=0;}
function connected(name){return Boolean(screenNamed(name));}
function mode(w){return Number(w.maximizeMode)||0;}
function after(delay,work){
    const timer=new QTimer();timer.interval=delay;timer.singleShot=true;timers.push(timer);
    timer.timeout.connect(function(){const at=timers.indexOf(timer);if(at>=0)timers.splice(at,1);work();});
    timer.start();
}
function tileable(w){return fits(w,LOOSE);}
function line(name){return lines[name]||(lines[name]={order:[],cols:DATA.cols&&DATA.cols[name]||{},looks:DATA.looks&&DATA.looks[name]||{},first:false,timer:null});}
function here(w){
    const screen=w.output,now=typeof workspace.currentDesktopForScreen==='function'&&screen?
        workspace.currentDesktopForScreen(screen):workspace.currentDesktop;
    const desktops=w.desktops||[],activities=w.activities||[];
    return (!desktops.length||Array.prototype.some.call(desktops,function(d){return d===now||d&&now&&d.id!==undefined&&d.id===now.id;}))&&
        (!activities.length||!workspace.currentActivity||activities.indexOf(workspace.currentActivity)>=0);
}
// Behind a game in full screen, a window takes no room from the ones that are seen. It counts again when the
// person brings it to the front, or when the game ends.
const behind=Object.create(null);
function game(name,not){
    return all().find(function(w){return w.fullScreen&&w!==not&&!w.deleted&&!w.minimized&&w.output&&String(w.output.name)===name&&here(w);});
}
function cover(w,under){
    if(!w.output||!w.fullScreen)return;
    line(String(w.output.name)).order.forEach(function(id){const t=tiles[id];if(t&&t.w!==w&&(!under||under.indexOf(t.w)>=0))behind[id]=true;});
}
function raised(w){
    if(!w)return;
    if(w.fullScreen){cover(w);return;}
    const id=String(w.internalId),t=tiles[id];
    if(!behind[id])return;
    delete behind[id];
    // It stays where it was, unless the others were arranged without it.
    if(t&&shown(t.home).some(function(o){return o!==t&&o.goal&&hits(o.goal,w.frameGeometry);}))compose(t.home);
}
function hits(a,b){return Math.min(a.x+a.width,b.x+b.width)-Math.max(a.x,b.x)>8&&Math.min(a.y+a.height,b.y+b.height)-Math.max(a.y,b.y)>8;}
function shown(name){
    return line(name).order.map(function(id){return tiles[id];}).filter(function(t){
        return t&&!t.w.deleted&&!t.w.minimized&&!(behind[t.id]&&game(name,t.w))&&here(t.w)&&!(t.place&&t.place.max&&mode(t.w)===3);});
}
function side(place,screen){
    // -1 is the left, 1 the right; on a screen in portrait, the top and the bottom.
    if(!place||place.max||place.full)return 0;
    const g=screen.geometry,up=g.height>g.width;
    const at=place.zone?(up?place.zone[1]+place.zone[3]/2:place.zone[0]+place.zone[2]/2):
        up?(place.rect[1]+place.rect[3]/2)/g.height:(place.rect[0]+place.rect[2]/2)/g.width;
    return at>.55?1:at<.45?-1:0;
}
function shape(n,area){
    // Columns with how many windows each has: 1, 1+1, 1+2, 2+2 and then three columns.
    const wide=Math.max(area.width,area.height)/Math.min(area.width,area.height)>2.1;
    return Math.min(n,n>4||wide&&n>2?3:2);
}
function shares(total,weights,least){
    const sum=function(list){return list.reduce(function(a,b){return a+b;},0);};
    const needed=sum(least),fixed=weights.map(function(){return false;});
    let sizes=weights.map(function(w){return w*total/sum(weights);});
    if(needed>=total)sizes=least.map(function(n){return n*total/needed;});
    else for(let again=true;again;){
        again=false;
        sizes.forEach(function(size,i){if(!fixed[i]&&size<least[i]){fixed[i]=true;again=true;}});
        const left=total-sum(least.filter(function(_n,i){return fixed[i];}));
        const rest=sum(weights.filter(function(_w,i){return !fixed[i];}));
        sizes=sizes.map(function(_s,i){return fixed[i]?least[i]:weights[i]*left/rest;});
    }
    let at=0;
    return sizes.map(function(size){const start=Math.round(at);at+=size;return [start,Math.round(at)-start];});
}
// --- An arrangement made by hand belongs to the windows that were together in it.
// form: how many windows each column has. cols: the width of each column.
// box: the part of the screen that they take.
function together(list){return list.map(function(t){return entry(slot(t.w));}).sort().join('|');}
function look(name,list){return line(name).looks[together(list)]||{};}
function setLook(name,list,change){
    const l=line(name),who=together(list),old=l.looks[who]||{},now={};
    ['form','box','cols'].forEach(function(what){const v=what in change?change[what]:old[what];if(v)now[what]=v;});
    if(!now.form)delete now.cols;
    delete l.looks[who];
    if(now.form||now.box)l.looks[who]=now;
    looked[name]=true;
}
const looked=Object.create(null);
function boxOf(name,list,area){const b=look(name,list).box;return b?part(area,b):plain(area);}
function boxFrom(rect,area){
    // A border almost at the edge of the screen goes all the way.
    let x=rect.x-area.x,y=rect.y-area.y,right=x+rect.width,bottom=y+rect.height;
    if(x<16)x=0;if(y<16)y=0;if(right>area.width-16)right=area.width;if(bottom>area.height-16)bottom=area.height;
    const round=function(n){return Math.round(n*10000)/10000;};
    const box=[round(x/area.width),round(y/area.height),round((right-x)/area.width),round((bottom-y)/area.height)];
    return box[0]<=0&&box[1]<=0&&box[2]>=1&&box[3]>=1?null:box;
}
function total(form){return form.reduce(function(a,b){return a+b;},0);}
function formOf(name,list){
    const own=look(name,list);
    if(own.form)return total(own.form)===list.length?own.form:null;
    // One more window beside an arrangement made by hand: it gets its own column and the others stay as they were.
    if(list.length<3)return null;
    const last=look(name,list.slice(0,-1)).form,first=look(name,list.slice(1)).form;
    if(last&&last.length<3&&total(last)===list.length-1)return last.concat([1]);
    if(first&&first.length<3&&total(first)===list.length-1)return [1].concat(first);
    return null;
}
function columnsOf(name,list,area){
    const form=formOf(name,list);
    if(form){
        let from=0;
        return form.map(function(count){from+=count;return list.slice(from-count,from);});
    }
    const l=line(name),k=shape(list.length,area),base=Math.floor(list.length/k),extra=list.length%k,columns=[];
    let at=0;
    for(let c=0;c<k;++c){
        const count=base+((l.first?c<extra:c>=k-extra)?1:0);
        columns.push(list.slice(at,at+count));at+=count;
    }
    return columns;
}
function least(t,across){
    const small=t.w.minSize||{},own=t.least||{};
    return Math.ceil(across?Math.max(small.width||0,own.width||0):Math.max(small.height||0,own.height||0));
}
function layout(name,columns,box,area,cols){
    // Where each window goes, without moving any.
    const up=area.height>area.width,k=columns.length,cells=[];
    const across=shares(up?box.height:box.width,cols||columns.map(function(){return 1;}),
        columns.map(function(c){return Math.max.apply(null,c.map(function(t){return least(t,!up);}));}));
    columns.forEach(function(column,c){
        const down=shares(up?box.width:box.height,column.map(function(t){return t.weight;}),
            column.map(function(t){return least(t,up);}));
        column.forEach(function(t,r){
            const a=across[c],d=down[r];
            const rect=up?{x:box.x+d[0],y:box.y+a[0],width:d[1],height:a[1]}:
                {x:box.x+a[0],y:box.y+d[0],width:a[1],height:d[1]};
            cells.push({t:t,rect:fit({x:rect.x,y:rect.y,width:Math.max(rect.width,least(t,true)),height:Math.max(rect.height,least(t,false))},area),
                cell:{c:c,r:r,columns:columns,across:across.map(function(s){return s[1];}),down:down.map(function(s){return s[1];}),up:up,box:box}});
        });
    });
    return cells;
}
function colsOf(name,list,k){
    const own=look(name,list);
    return own.form?own.cols&&own.cols.length===k?own.cols:null:line(name).cols[k];
}
function plan(name){
    const screen=screenNamed(name),list=shown(name);
    if(!screen||!list.length)return list;
    const area=usable(screen);
    if(list.length===1){
        const t=list[0],p=t.place,own=look(name,list).box;
        // Alone, it takes the whole screen, unless the person gave it a part.
        aim(t,own?boxOf(name,list,area):t.firm&&t.hint===side(p,screen)?wanted(p,screen,t.w):plain(area));
        t.cell=null;return list;
    }
    const columns=columnsOf(name,list,area);
    layout(name,columns,boxOf(name,list,area),area,colsOf(name,list,columns.length)).forEach(function(c){aim(c.t,c.rect);c.t.cell=c.cell;});
    return list;
}
function aim(t,rect){if(!t.goal||!near(t.goal,rect))t.tries=0;t.goal=rect;}
function busy(w){return w.move||w.resize;}
function settle(name){
    let waiting=false;
    plan(name).forEach(function(t){
        const w=t.w;
        if(busy(w)||w.fullScreen||mode(w)||records[t.id]&&!records[t.id].done)return;
        const now=w.frameGeometry;
        if(near(now,t.goal)&&!w.tile){t.tries=0;return;}
        if(t.tries>6||t.total>80){
            // It does not get smaller than this: the neighbours give it the room.
            const wide=now.width>t.goal.width+1,tall=now.height>t.goal.height+1;
            if((wide||tall)&&!t.told){
                t.told=true;t.tries=0;waiting=true;
                t.least={width:wide?Math.ceil(now.width):0,height:tall?Math.ceil(now.height):0};
            }
            return;
        }
        ++t.tries;++t.total;waiting=true;
        if(w.tile)w.tile=null;
        w.frameGeometry=t.goal;
    });
    if(waiting)later(name);
}
function later(name){
    const l=line(name);
    if(!l.timer){
        l.timer=new QTimer();l.timer.interval=150;l.timer.singleShot=true;
        l.timer.timeout.connect(function(){settle(name);});
    }
    if(!l.timer.active)l.timer.start();
}
function compose(name){
    // Something opened, closed or was moved: everybody gets a new part.
    if(!isAuto(name)||!connected(name))return;
    line(name).order.forEach(function(id){const t=tiles[id];if(t){t.tries=t.total=0;t.told=false;t.least=null;}});
    settle(name);
}
function composeAll(){AUTO.forEach(compose);}
function share(name){
    // A maximized window would hide the others: it goes back to its part.
    const list=shown(name);
    if(list.length>1)list.forEach(function(t){if(mode(t.w)&&!t.w.fullScreen)t.w.setMaximize(false,false);});
}
function rank(t){
    const p=t.place,screen=screenNamed(t.home);
    if(!screen||!p||!p.zone||p.max||t.moved||p.output!==t.home)return null;
    const x=p.zone[0]+p.zone[2]/2,y=p.zone[1]+p.zone[3]/2,up=screen.geometry.height>screen.geometry.width;
    return up?[y,x]:[x,y];
}
function beyond(t,mine,own){
    if(t.firm)return t.hint>0;
    const other=rank(t);
    if(!other)return own<0;
    return other[0]-mine[0]>.08||Math.abs(other[0]-mine[0])<=.08&&other[1]-mine[1]>.02;
}
function insert(t,name,at){
    const order=line(name).order;
    const p=t.place,own=p&&!t.moved&&p.output===name?side(p,screenNamed(name)):0;
    tiles[t.id]=t;t.home=name;t.weight=!t.moved&&p&&p.output===name&&p.weight||1;
    // Firm: a half chosen by the person, not only the side where the window was.
    t.hint=own;t.firm=Boolean(own&&!p.fill);
    const mine=rank(t);
    if(at===undefined&&mine&&p.fill){
        // Back to the same column and row, whatever opens first.
        at=order.length;
        while(at>0&&beyond(tiles[order[at-1]],mine,own))--at;
    }
    if(at===undefined){
        at=own<0?0:order.length;
        if(!own)while(at>0&&tiles[order[at-1]].hint>0)--at;
    }
    order.splice(at,0,t.id);
    lead(name);
}
function lead(name){
    // The program with a half keeps it; the others divide the other half.
    const l=line(name),a=tiles[l.order[0]],b=tiles[l.order[l.order.length-1]];
    l.first=Boolean(b&&b.firm&&b.hint>0&&!(a.firm&&a.hint<0));
}
function leave(t){
    const order=line(t.home).order,at=order.indexOf(t.id);
    if(at>=0)order.splice(at,1);
    lead(t.home);
}
function adopt(w,name,at){
    const id=String(w.internalId);
    if(tiles[id])return;
    const place=saved(w);
    take(w);
    const t={id:id,w:w,place:place,home:name,goal:null,tries:0,total:0,told:false,least:null,moved:false,born:Date.now()};
    insert(t,name,at);
    return t;
}
function transfer(t,name,at){
    const old=t.home;
    leave(t);
    if(isAuto(name)){insert(t,name,at);share(name);}else delete tiles[t.id];
    compose(old);compose(name);
}
function arrive(w){
    // The class, the title and the size of a new window can take a moment.
    let ticks=0;
    const id=String(w.internalId);
    if(waiting[id])return;
    waiting[id]=true;
    (function look(){
        if(w.deleted||tiles[id]||!waiting[id]){delete waiting[id];return;}
        if(!tileable(w)){if(++ticks<WAIT)after(TICK,look);else delete waiting[id];return;}
        delete waiting[id];
        const place=saved(w);
        const name=place&&connected(place.output)?place.output:w.output&&String(w.output.name);
        if(!isAuto(name))return;
        const t=adopt(w,name);if(t)welcome(t);share(name);compose(name);touchScreen(name,true);
    })();
}
const waiting=Object.create(null);
function screenAt(p){return screens().find(function(o){const g=o.geometry;
    return p.x>=g.x&&p.y>=g.y&&p.x<g.x+g.width&&p.y<g.y+g.height;});}
function inside(p,r){return p.x>=r.x&&p.y>=r.y&&p.x<r.x+r.width&&p.y<r.y+r.height;}
let grabbed=null;  // where the mouse took the window that is being dragged
function template(name,t,format,cell,area){
    // The window gets the part that was pointed. The others take the largest parts that are left, first in the
    // same column; nothing stays empty between them, and columns that nobody needs stay free.
    const others=shown(name).filter(function(o){return o!==t;}),parts=[],sizes=format.cols||format.form.map(function(){return 1;});
    format.form.forEach(function(count,c){for(let i=0;i<count;++i)parts.push({c:c,r:i,n:parts.length,size:sizes[c]/count});});
    const mine=parts[cell],up=area.height>area.width,sum=function(list){return list.reduce(function(a,b){return a+b;},0);};
    const taken=parts.filter(function(o){return o!==mine;}).sort(function(a,b){
        return b.size-a.size||(b.c===mine.c)-(a.c===mine.c)||Math.abs(a.c-mine.c)-Math.abs(b.c-mine.c)||a.n-b.n;
    }).slice(0,others.length).concat([mine]).sort(function(a,b){return a.n-b.n;});
    let columns=format.form.map(function(){return [];});
    taken.forEach(function(o){columns[o.c].push(o===mine?t:others.shift());});
    const extra=columns.slice().reverse().find(function(c){return c.length&&c.indexOf(t)<0;})||columns[mine.c];
    others.forEach(function(o){extra.push(o);});
    const used=columns.map(function(c,i){return c.length?i:-1;}).filter(function(i){return i>=0;}),first=used[0],last=used[used.length-1];
    const from=sum(sizes.slice(0,first))/sum(sizes),long=sum(sizes.slice(first,last+1))/sum(sizes);
    columns=columns.slice(first,last+1).filter(function(c){return c.length;});
    // Alone, the window has exactly the part.
    const alone=taken.length===1&&columns[0].length===1,short=alone?1/format.form[mine.c]:1,start=alone?mine.r*short:0;
    const box=part(area,up?[start,from,short,long]:[from,start,long,short]);
    return {columns:columns,box:box,cols:format.cols?used.map(function(i){return sizes[i]*used.length/sum(used.map(function(u){return sizes[u];}));}):null,
        even:[].concat.apply([],columns)};
}
function solo(t,name,area,p){
    // Alone in the screen the glass follows the mouse: sides, top, bottom, corners and the middle.
    // With a size of its own, away from the edges, the window goes exactly where it is left.
    const goal=t.goal,x=(p.x-area.x)/area.width,y=(p.y-area.y)/area.height,up=area.height>area.width,own=look(name,[t]);
    if(!grabbed||Math.abs(p.x-grabbed.x)+Math.abs(p.y-grabbed.y)<80)return {name:name,rect:goal};
    const full=near(goal,area),edge=full?.25:.1,side=full?1/3:.1;
    // The very top is where a window is held when it goes straight to the side.
    const col=x<side?0:x>1-side?2:1,corner=Math.min(p.x-area.x,area.x+area.width-p.x)<60,row=p.y-area.y<70&&!corner?1:y<edge?0:y>1-edge?2:1;
    if(!full&&col===1&&row===1){
        const now=t.w.frameGeometry,q=fit({x:now.x,y:now.y,width:goal.width,height:goal.height},area);
        const magnet=function(at,size,start,room){
            const middle=start+(room-size)/2,end=start+room-size;
            return Math.abs(at-middle)<=30?middle:Math.abs(at-start)<=20?start:Math.abs(at-end)<=20?end:at;
        };
        q.x=Math.round(magnet(q.x,q.width,area.x,area.width));q.y=Math.round(magnet(q.y,q.height,area.y,area.height));
        return {name:name,free:true,rect:q};
    }
    const main=up?row:col,cross=up?col:row,far=main===2?1:0;
    const pick=main===1?cross===1?[5,1]:[1,cross/2]:cross===1?[0,far]:[4,far*2+cross/2];
    return result(name,t,template(name,t,FORMATS[pick[0]],pick[1],area),area);
}
function join(t,name,over,where,area){
    // The columns with t above, below or beside another window.
    const list=shown(name),columns=columnsOf(name,list,area),box=boxOf(name,list,area),up=area.height>area.width;
    const stacks=up?where==='left'||where==='right':where==='top'||where==='bottom';
    const end=where==='right'||where==='bottom'?1:0,taken=over.goal,single=list.filter(function(o){return o!==t;}).length===1;
    let next=columns.map(function(c){return c.filter(function(o){return o!==t;});});
    const at=next.findIndex(function(c){return c.indexOf(over)>=0;});
    if(stacks)next[at].splice(next[at].indexOf(over)+end,0,t);
    else next.splice(at+end,0,[t]);
    next=next.filter(function(c){return c.length;});
    if(next.length>3||next.some(function(c){return c.length>4;}))return null;
    if(JSON.stringify(next.map(ids))===JSON.stringify(columns.map(ids)))return null;
    // Only one column left: it stays as wide as it was, and the rest of the screen is free.
    // Beside another window there is always the whole screen to divide.
    const tall=single?area:box;
    const rest=!stacks?plain(area):next.length>1?box:up?{x:tall.x,y:taken.y,width:tall.width,height:taken.height}:
        {x:taken.x,y:tall.y,width:taken.width,height:tall.height};
    const before=columns.map(ids).map(String);
    return {columns:next,box:rest,cols:next.length===columns.length?colsOf(name,list,next.length):null,
        even:[].concat.apply([],next.filter(function(c){return before.indexOf(String(ids(c)))<0;}))};
}
function ids(list){return list.map(function(t){return t.id;});}
function result(name,t,plan,area){
    // What the preview shows is what the window gets.
    const old=plan.even.map(function(o){const weight=o.weight;o.weight=1;return weight;});
    const rect=layout(name,plan.columns,plan.box,area,plan.cols).find(function(c){return c.t===t;}).rect;
    plan.even.forEach(function(o,i){o.weight=old[i];});
    return {name:name,columns:plan.columns,box:plan.box,cols:plan.cols,even:plan.even,rect:rect};
}
function spot(w,p){
    // Where a dragged window would go. The formats at the top come first; then what is under the mouse.
    const screen=screenAt(p),name=screen&&String(screen.name);
    if(!screen||!isAuto(name))return null;
    const own=tiles[String(w.internalId)],same=own&&own.home===name,area=usable(screen);
    if(own&&!own.goal)return null;
    const t=own||{id:String(w.internalId),w:w,weight:1,home:''};
    const others=shown(name).filter(function(o){return o!==own&&o.goal;}),format=pointed(area,p);
    if(format)return result(name,t,template(name,t,FORMATS[format.format],format.cell,area),area);
    if(same&&!others.length)return solo(own,name,area,p);
    if(!others.length)return {name:name,at:undefined,rect:plain(area)};
    if(same&&inside(p,own.goal))return {name:name,rect:own.goal};
    let over=others.find(function(o){return inside(p,o.goal);}),where='';
    if(over){
        // The top third is above it and the bottom third below. In the middle, the sides are beside it and the centre trades.
        const g=over.goal,x=(p.x-g.x)/g.width,y=(p.y-g.y)/g.height,side=same&&DATA.trade!==false?.25:.5;
        where=y<1/3?'top':y>2/3?'bottom':x<side?'left':x>1-side?'right':'';
    }else{
        // The free part of the screen: beside, above or below the nearest window.
        const far=function(o){const g=o.goal;return {x:p.x<g.x?p.x-g.x:Math.max(0,p.x-g.x-g.width),y:p.y<g.y?p.y-g.y:Math.max(0,p.y-g.y-g.height)};};
        const size=function(o){const d=far(o);return Math.abs(d.x)+Math.abs(d.y);};
        over=others.slice().sort(function(a,b){return size(a)-size(b);})[0];
        const d=far(over);
        where=Math.abs(d.x)>=Math.abs(d.y)?d.x<0?'left':'right':d.y<0?'top':'bottom';
    }
    const next=where&&join(t,name,over,where,area);
    if(next)return result(name,t,next,area);
    if(same)return DATA.trade!==false&&inside(p,over.goal)?{name:name,trade:over,rect:over.goal}:{name:name,rect:own.goal};
    // No room for one more there: it goes to the end of the line.
    return {name:name,at:undefined,rect:over.goal};
}
function arrange(name,to,hand){
    const area=usable(screenNamed(name)),l=line(name),list=[].concat.apply([],to.columns),order=ids(list);
    l.order=order.concat(l.order.filter(function(id){return order.indexOf(id)<0;}));
    list.forEach(function(o){if(REMEMBER&&hand)o.moved=true;});
    to.even.forEach(function(o){o.weight=1;});
    // Alone, a window only has its part of the screen.
    setLook(name,list,{form:list.length>1?to.columns.map(function(c){return c.length;}):null,cols:to.cols||null,box:boxFrom(to.box,area)});
    lead(name);
}
function welcome(t){
    // Someone new: a window that was alone keeps its side.
    const name=t.home,list=shown(name),own=look(name,list),screen=screenNamed(name);
    if(!screen||own.form||own.box||list.length!==2||list.indexOf(t)<0)return;
    const other=list[0]===t?list[1]:list[0],box=look(name,[other]).box,up=screen.geometry.height>screen.geometry.width;
    if(!box||t.hint)return;
    const order=line(name).order,right=(up?box[1]+box[3]/2:box[0]+box[2]/2)>.55;
    order.splice(order.indexOf(t.id),1);order.splice(order.indexOf(other.id)+(right?0:1),0,t.id);
}
function drop(w,p){
    const id=String(w.internalId),t=tiles[id],to=spot(w,p),screen=screenAt(p);
    if(!t){
        if(to&&!w.fullScreen&&!mode(w)&&tileable(w)){
            const n=adopt(w,to.name,to.at);n.moved=true;
            if(to.columns){
                to.columns=to.columns.map(function(c){return c.map(function(o){return o.id===id?n:o;});});
                to.even=to.even.map(function(o){return o.id===id?n:o;});
                arrange(to.name,to,true);
            }
            share(to.name);compose(to.name);touchScreen(to.name);
        }
        return;
    }
    if(!to){if(screen&&!isAuto(String(screen.name)))transfer(t,String(screen.name));else compose(t.home);return;}
    if(mode(w)&&to.name===t.home&&shown(t.home).length===1&&!pointed(usable(screen),p)){
        // Alone and taken to the top edge: it has the whole screen again.
        setLook(t.home,[t],{form:null,box:null});
        return;
    }
    if(mode(w))w.setMaximize(false,false);
    if(to.free)setLook(t.home,[t],{form:null,box:boxFrom(to.rect,usable(screen))});
    else if(to.columns){
        if(to.name!==t.home){
            const old=t.home;
            leave(t);insert(t,to.name);t.moved=true;arrange(to.name,to,true);compose(old);
        }else arrange(t.home,to,true);
    }else if(to.trade){
        const o=to.trade,order=line(t.home).order,a=order.indexOf(id),b=order.indexOf(o.id);
        order[a]=o.id;order[b]=id;
        if(REMEMBER)t.moved=o.moved=true;
        ['weight','hint','firm'].forEach(function(what){const mine=t[what];t[what]=o[what];o[what]=mine;});
    }else if(to.name!==t.home){t.moved=true;transfer(t,to.name,to.at);return;}
    share(t.home);compose(t.home);
}
function pulled(t){
    // An edge was dragged: the neighbour of that edge gives or takes the difference. Without a neighbour, the screen does.
    const now=t.w.frameGeometry,goal=t.goal,cell=t.cell,screen=screenNamed(t.home);
    if(!goal||!screen)return;
    const area=usable(screen),list=shown(t.home);
    if(!cell){
        if(!near(now,goal))setLook(t.home,[t],{form:null,box:boxFrom(fit(now,area),area)});
        return;
    }
    const change=function(sizes,at,before,after){
        const move=function(i,j,d){d=Math.max(120-sizes[i],Math.min(d,sizes[j]-120));sizes[i]+=d;sizes[j]-=d;};
        const grow=function(d){d=Math.max(120-sizes[at],d);sizes[at]+=d;return d;};
        let start=0,end=0;
        if(Math.abs(after)>1){if(at+1<sizes.length)move(at,at+1,after);else end=grow(after);}
        if(Math.abs(before)>1){if(at>0)move(at,at-1,-before);else start=-grow(-before);}
        const mean=sizes.reduce(function(a,b){return a+b;},0)/sizes.length;
        return {sizes:sizes.map(function(s){return s/mean;}),start:start,end:end};
    };
    const x=[now.x-goal.x,now.x+now.width-goal.x-goal.width],y=[now.y-goal.y,now.y+now.height-goal.y-goal.height];
    const main=cell.up?y:x,cross=cell.up?x:y,column=cell.columns[cell.c];
    const wide=change(cell.across.slice(),cell.c,main[0],main[1]),tall=change(cell.down.slice(),cell.r,cross[0],cross[1]);
    const custom=look(t.home,list);
    tall.sizes.forEach(function(weight,i){column[i].weight=weight;});
    if(custom.form)setLook(t.home,list,{cols:wide.sizes});
    else line(t.home).cols[cell.columns.length]=wide.sizes;
    if(wide.start||wide.end||tall.start||tall.end){
        const b=cell.box,h=cell.up?tall:wide,v=cell.up?wide:tall;
        setLook(t.home,list,{box:boxFrom(fit({x:b.x+h.start,y:b.y+v.start,width:b.width-h.start+h.end,height:b.height-v.start+v.end},area),area)});
    }
}
// KWin makes the preview again at each call, even for the same place: that flickers.
let drawn='';
function preview(rect){
    const now=rect?[rect.x,rect.y,rect.width,rect.height].join():'';
    if(now===drawn)return;
    drawn=now;
    if(rect)workspace.showOutline(rect.x,rect.y,rect.width,rect.height);else workspace.hideOutline();
}

// --- Free windows: each one stays where it is left. The edges and the corners are of KDE, the bar is ours ----
const snapped=Object.create(null);
function pick(w,p){
    // The part of a format that is under the mouse.
    const screen=screenAt(p),chosen=screen&&fits(w,[])?pointed(usable(screen),p):null;
    return chosen?{screen:screen,rect:piece(FORMATS[chosen.format],chosen.cell,usable(screen))}:null;
}
function piece(format,cell,area){
    const sizes=format.cols||format.form.map(function(){return 1;}),all=sizes.reduce(function(a,b){return a+b;},0),up=area.height>area.width;
    let c=0,from=0;
    while(cell>=format.form[c]){cell-=format.form[c];from+=sizes[c]/all;++c;}
    const long=sizes[c]/all,short=1/format.form[c];
    return part(area,up?[cell*short,from,short,long]:[from,cell*short,long,short]);
}
function snapTo(w,screen,rect){
    // Halves and quarters are the ones of KDE itself: the neighbour follows the shared edge.
    const area=usable(screen),id=String(w.internalId),old=snapped[id]||plain(w.frameGeometry);
    const near2=function(a,b){return Math.abs(a-b)<3;},left=near2(rect.x,area.x),top=near2(rect.y,area.y);
    const wide=near2(rect.width*2,area.width)?left?'Left':near2(rect.x*2,area.x*2+area.width)?'Right':'-':near2(rect.width,area.width)?'':'-';
    const tall=near2(rect.height*2,area.height)?top?'Top':'Bottom':near2(rect.height,area.height)?'':'-';
    const slot=wide==='-'||tall==='-'||!wide&&!tall?null:workspace['slotWindowQuickTile'+tall+wide];
    if(mode(w))w.setMaximize(false,false);
    if(w.output!==screen)workspace.sendClientToScreen(w,screen);
    if(typeof slot==='function'&&!w.tile&&workspace.activeWindow===w)slot.call(workspace);
    after(200,function(){
        if(w.deleted||busy(w))return;
        if(!near(w.frameGeometry,rect)){
            if(w.tile)w.tile=null;
            w.frameGeometry=rect;
        }
        if(!w.tile)snapped[id]={rect:rect,width:old.width,height:old.height};
        // One that does not get this small stays inside the screen.
        after(200,function(){
            if(w.deleted||busy(w))return;
            const now=fit(plain(w.frameGeometry),area);
            if(!near(now,w.frameGeometry))w.frameGeometry=now;
            if(snapped[id])snapped[id].rect=now;
            touch(w,true);
        });
    });
}
function hover(w,p){
    // Taken out of its part, it has the size that it had before, like the ones of KDE.
    const id=String(w.internalId),was=snapped[id];
    if(was&&Math.abs(p.x-grabbed.x)+Math.abs(p.y-grabbed.y)>24){
        delete snapped[id];
        const g=w.frameGeometry;
        if(Math.abs(g.width-was.rect.width)<3&&Math.abs(g.height-was.rect.height)<3)
            w.frameGeometry={x:g.x,y:g.y,width:was.width,height:was.height};
    }
    const to=pick(w,p);
    preview(to&&to.rect);
}
function follow(w){
    const id=String(w.internalId);
    const listen=function(name,work){if(w[name]&&w[name].connect)w[name].connect(work);};
    let kind='',start=null,at=null;
    const again=function(){const t=tiles[id];if(t&&!busy(w))compose(t.home);};
    listen('interactiveMoveResizeStarted',function(){const g=w.frameGeometry;start=plain(g);kind=w.resize?'resize':w.move?'move':'';grabbed=null;delete behind[id];});
    listen('interactiveMoveResizeStepped',function(){
        kind=w.resize?'resize':'move';at=null;
        if(kind==='resize')return;
        const p=workspace.cursorPos;at={x:p.x,y:p.y};
        if(!grabbed)grabbed=at;
        if(FREE){hover(w,at);return;}
        if(!AUTO.length)return;
        const to=(tiles[id]||tileable(w))&&spot(w,at);
        preview(to&&to.rect);
    });
    listen('interactiveMoveResizeFinished',function(){
        if(AUTO.length||FREE)preview(null);
        const p=at,resized=kind==='resize',t=tiles[id];
        kind='';at=null;
        // KWin first applies what its own screen edges do.
        after(60,function(){
            if(w.deleted||busy(w))return;
            // Esc: KWin already put the window back.
            if(!resized&&p&&start&&grabbed&&near(w.frameGeometry,start)&&Math.abs(p.x-grabbed.x)+Math.abs(p.y-grabbed.y)>8){if(t)compose(t.home);return;}
            if(resized){delete snapped[id];if(t&&tiles[id]===t){if(!mode(w)&&!w.fullScreen)pulled(t);compose(t.home);}}
            else if(p&&FREE){const to=pick(w,p);if(to)snapTo(w,to.screen,to.rect);}
            else if(p)drop(w,p);
            else if(t)compose(t.home);
            const now=tiles[id];
            if(t)touchScreen(t.home);
            if(now)touchScreen(now.home);else touch(w,true);
        });
    });
    listen('frameGeometryChanged',function(){
        const t=tiles[id];
        if(t&&t.goal&&!busy(w)&&!w.fullScreen&&!mode(w)&&!near(w.frameGeometry,t.goal))later(t.home);
        if(!t)touch(w);
    });
    ['minimizedChanged','fullScreenChanged','desktopsChanged','activitiesChanged','tileChanged'].forEach(function(name){listen(name,again);});
    listen('fullScreenChanged',function(){if(w.fullScreen)cover(w);else after(60,composeAll);});
    listen('minimizedChanged',function(){const t=tiles[id];if(t&&!w.minimized){share(t.home);compose(t.home);}});
    listen('maximizedChanged',function(){const t=tiles[id];if(t&&!mode(w)&&!busy(w))compose(t.home);if(!t)touch(w);});
    listen('outputChanged',function(){
        // Wait: a screen that went to sleep is still in the list for a moment.
        after(300,function(){
            if(w.deleted||!w.output||busy(w))return;
            const t=tiles[id],name=String(w.output.name);
            if(!t){if(isAuto(name)&&!(records[id]&&!records[id].done))arrive(w);return;}
            if(t.home===name)return;
            if(!connected(t.home)){t.from=t.from||t.home;transfer(t,name);}
            else if(Date.now()-t.born<8000)compose(t.home);  // The program chose its own place while opening.
            else{const old=t.home;t.moved=true;transfer(t,name);touchScreen(old);touchScreen(name);}
        });
    });
}

// --- Memory: where each window was left ---------------------------------------------
const touched=Object.create(null),news={},births=Object.create(null);
let memory=null,blink=0,widths={};
function touch(w,hand){
    if(!REMEMBER||!w||w.deleted||!w.internalId)return;
    const id=String(w.internalId);
    touched[id]={w:w,hand:hand||touched[id]&&touched[id].hand};
    if(!memory){memory=new QTimer();memory.interval=500;memory.singleShot=true;memory.timeout.connect(remember);}
    if(!memory.active)memory.start();
}
function touchScreen(name,look){
    if(!REMEMBER||!isAuto(name))return;
    // After an arrival, only a new arrangement is news: where the others are was already known.
    if(look){if(looked[name])tell();return;}
    widths[name]=line(name).cols;
    shown(name).forEach(function(t){touch(t.w,true);});
}
function remember(){
    let wait=false,changed=false;
    Object.keys(touched).forEach(function(id){
        const w=touched[id].w,r=records[id];
        if(!w.deleted&&!(r&&r.missing)&&(busy(w)||r&&!r.done||Date.now()-(births[id]||0)<2500&&!touched[id].hand)){wait=true;return;}
        if(!w.deleted&&note(w,touched[id].hand))changed=true;
        delete touched[id];
    });
    if(changed||Object.keys(looked).length)tell();
    if(wait)memory.start();
}
function tell(){callDBus(__MEMORY__,'/Janelas',__MEMORY__,'guardar',JSON.stringify({apps:news,cols:widths,looks:arrangements()}));}
function arrangements(){
    Object.keys(looked).forEach(function(name){changedLooks[name]=line(name).looks;delete looked[name];});
    return changedLooks;
}
const changedLooks={};
function note(w,hand){
    const id=String(w.internalId),t=tiles[id],output=t?t.home:w.output&&String(w.output.name),screen=screenNamed(output);
    // A screen that turns off or on moves windows by itself: that is not a choice of the person.
    if(!screen||!hand&&Date.now()-blink<5000)return false;
    if(!program(w)||NEVER.test(key(w))||w.fullScreen||w.minimized||/picture.in.picture|imagem em imagem/i.test(String(w.caption)))return false;
    if(!w.resizeable&&!mode(w))return false;
    const name=entry(take(w)),old=DATA.apps[name];
    if(FIXED.indexOf(name)>=0||t&&t.from&&!hand)return false;
    if(old&&old.output!==output&&!connected(old.output)&&!hand)return false;
    const area=usable(screen);
    let place;
    if(DATA.manager){
        // Another extension decides the side: only the screen counts.
        if(old&&old.output===output)return false;
        place={output:output,zone:[0,0,1,1],fill:true};
    }else if(t){
        if(t.cell&&t.goal){
            const g=t.goal,round=function(n){return Math.round(n*10000)/10000;};
            place={output:output,zone:[round((g.x-area.x)/area.width),round((g.y-area.y)/area.height),
                round(g.width/area.width),round(g.height/area.height)],fill:true};
            if(Math.abs(t.weight-1)>.01)place.weight=round(t.weight);
        }else if(old&&old.output===output&&old.zone)return false;  // Alone in the screen, the side it had still counts.
        else place={output:output,zone:[0,0,1,1],fill:true};
    }else{
        if(isAuto(output)&&tileable(w))return false;  // On its way to the fit.
        const g=screen.geometry,full=mode(w)===3;
        const now=fit(plain(w.frameGeometry),area);
        place={output:output,rect:full&&old&&old.output===output&&old.rect||
            [Math.round(now.x-g.x),Math.round(now.y-g.y),Math.round(now.width),Math.round(now.height)],max:full,full:false};
        if(place.rect[2]<1||place.rect[3]<1)return false;
    }
    if(t){t.place=place;t.moved=false;t.hint=side(place,screen);t.firm=false;}
    if(old&&JSON.stringify(old)===JSON.stringify(place))return false;
    DATA.apps[name]=place;
    news[name]=Object.assign({desktop:String(w.desktopFileName||'')},place);
    return true;
}
function panel(w){
    // The panel can come after the first windows, and the usable part of the screen changes.
    if(!w||!w.dock)return;
    if(w.frameGeometryChanged)w.frameGeometryChanged.connect(function(){after(300,composeAll);});
    after(300,composeAll);after(2000,composeAll);
}
function returned(){
    Object.keys(tiles).forEach(function(id){
        const t=tiles[id],back=t.from||!t.moved&&t.place&&t.place.output;
        if(back&&back!==t.home&&connected(back)){delete t.from;transfer(t,back);}
    });
    composeAll();
}
function keepSizes(name){
    // The script is loaded again when a choice changes: the widths adjusted by hand stay.
    const screen=screenNamed(name),list=shown(name);
    if(!screen||list.length<2||look(name,list).form)return;
    const area=usable(screen),up=area.height>area.width,columns=columnsOf(name,list,area);
    const sizes=columns.map(function(c){const g=c[0].w.frameGeometry;return up?g.height:g.width;});
    const all=sizes.reduce(function(a,b){return a+b;},0),box=boxOf(name,list,area);
    if(Math.abs(all-(up?box.height:box.width))<=4)
        line(name).cols[sizes.length]=sizes.map(function(s){return s*sizes.length/all;});
}
function watch(w,existing){
    if(!w||!w.internalId)return;
    if(w.interactiveMoveResizeStarted)w.interactiveMoveResizeStarted.connect(function(){
        const r=records[String(w.internalId)];if(r)stop(r);  // The person decides from here on.
    });
    if(AUTO.length&&w.dock){panel(w);return;}
    births[String(w.internalId)]=existing?0:Date.now();
    if(AUTO.length&&!existing)cover(w);
    if(AUTO.length||REMEMBER||FREE)follow(w);
    const consider=function(){
        const id=String(w.internalId),place=saved(w)||!slot(w).late&&DATA.apps[key(w)];
        if(records[id]||tiles[id]||waiting[id]||!key(w)||!w.normalWindow)return;
        const loose=LOOSE.indexOf(key(w))>=0;
        if(place&&(loose||place.max||place.full||!isAuto(place.output)))begin(w,place);
        else if(AUTO.length&&!loose)arrive(w);
        if(!place)touch(w);
    };
    if(existing){
        const now=NOW[key(w)],mine=now&&w===largest(key(w));
        if(mine&&(now.max||now.full||!isAuto(now.output)||LOOSE.indexOf(key(w))>=0)){begin(w,now,true);return;}
        const name=mine&&connected(now.output)?now.output:w.output&&String(w.output.name);
        if(isAuto(name)&&tileable(w)){adopt(w,name);return;}
        if(saved(w)&&program(w))
            records[String(w.internalId)]={w:w,place:saved(w),placed:true,done:true,timer:{stop:function(){},start:function(){}}};
        return;
    }
    if(w.windowClassChanged)w.windowClassChanged.connect(consider);
    // Steam takes the time of its login to become the main window.
    if(AUTO.length&&w.captionChanged&&key(w)==='steam')w.captionChanged.connect(consider);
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
    const id=String(w.internalId),r=records[id],t=tiles[id];
    if(touched[id]&&!(r&&!r.done)){const hand=touched[id].hand;delete touched[id];if((hand||births[id]===0||Date.now()-births[id]>2500)&&note(w,hand))tell();}
    delete waiting[id];delete touched[id];delete births[id];
    if(r){r.done=true;r.timer.stop();delete records[id];}
    if(t){leave(t);delete tiles[id];compose(t.home);}
    delete slots[id];delete behind[id];delete snapped[id];
    if(AUTO.length&&w.fullScreen)after(60,composeAll);  // The game ended.
});
if(workspace.screensChanged)workspace.screensChanged.connect(function(){
    blink=Date.now();
    Object.keys(records).forEach(function(id){const r=records[id];
        if(r.missing&&!r.done&&screenOf(r.place)){r.missing=false;r.ticks=0;step(r);}});
    if(AUTO.length)after(700,returned);
});
if(AUTO.length)['currentDesktopChanged','currentActivityChanged','virtualScreenGeometryChanged'].forEach(function(name){
    if(workspace[name]&&workspace[name].connect)workspace[name].connect(function(){after(60,composeAll);});});
all().filter(program).sort(function(a,b){return b.frameGeometry.width*b.frameGeometry.height-a.frameGeometry.width*a.frameGeometry.height;}).forEach(take);
// From left to right, so a window that is already in its part does not change place.
all().slice().sort(function(a,b){return a.frameGeometry.x-b.frameGeometry.x||a.frameGeometry.y-b.frameGeometry.y;})
    .forEach(function(w){watch(w,true);});
if(AUTO.length){
    const pile=Array.prototype.slice.call(workspace.stackingOrder||[]);
    all().filter(function(w){return w.fullScreen;}).forEach(function(w){cover(w,pile.slice(0,Math.max(0,pile.indexOf(w))));});
    if(workspace.windowActivated)workspace.windowActivated.connect(raised);
}
AUTO.forEach(function(name){
    // A format chosen in the page of the Central. The last of them has its large part in the middle.
    const chosen=(DATA.format||{})[name],list=shown(name);
    keepSizes(name);
    if(chosen!==undefined&&list.length){
        const format=FORMATS[chosen],l=line(name);
        if(format)arrange(name,template(name,list[0],format,format.cols?1:0,usable(screenNamed(name))),true);
        else{delete l.looks[together(list)];l.cols={};looked[name]=true;list.forEach(function(t){t.weight=1;});}
    }
    share(name);compose(name);
    if(chosen!==undefined)touchScreen(name);
});
if(FREE)Object.keys(DATA.format||{}).forEach(function(name){
    // A format chosen in the page of the Central: the windows in front take its parts, and the others stay.
    const format=FORMATS[DATA.format[name]],screen=screenNamed(name);
    if(!format||!screen)return;
    const list=Array.prototype.slice.call(workspace.stackingOrder||all()).reverse().filter(function(w){
        return fits(w,[])&&!w.minimized&&!w.fullScreen&&w.output&&String(w.output.name)===name&&here(w);}).slice(0,total(format.form));
    // From left to right as they are now. The last format begins by its large part.
    list.sort(function(a,b){return a.frameGeometry.x-b.frameGeometry.x||a.frameGeometry.y-b.frameGeometry.y;});
    list.forEach(function(w,i){if(w.tile)w.tile=null;snapTo(w,screen,piece(format,format.cols?[1,0,2][i]:i,usable(screen)));});
});
// What is already open is where the person left it.
if(REMEMBER)all().forEach(function(w){touch(w);});
})();
'''

# The extensions keep the windows that they fit below the others, and leave them there when they stop.
RELEASE = r'''(function(){
__COMMON__
all().forEach(function(w){if(program(w)&&w.keepBelow)w.keepBelow=false;});
})();
'''

BAR_METADATA = {
    'KPackageStructure': 'KWin/Script', 'X-Plasma-API': 'declarativescript', 'X-Plasma-MainScript': 'ui/main.qml',
    'KPlugin': {'Id': BAR_NAME, 'Name': 'Formatos das janelas (Central Callas OS)', 'License': 'MIT', 'Version': '1.0',
                'Description': 'Mostra os formatos no topo da tela enquanto uma janela é arrastada.'}}
BAR_LOGIC = r'''.pragma library
let workspace=null,KWin=null;
const DATA=__DATA__;
__COMMON__
__FORMATS__
function start(space){workspace=space;KWin={MaximizeArea:space.MaximizeArea};}
function windows(){return all();}
function offered(w){return Boolean(w)&&!w.fullScreen&&fits(w,DATA.loose);}
function at(p){
    const screen=screens().find(function(o){const g=o.geometry;return p.x>=g.x&&p.y>=g.y&&p.x<g.x+g.width&&p.y<g.y+g.height;});
    if(!screen||!DATA.free&&DATA.auto.indexOf(String(screen.name))<0)return null;
    const area=usable(screen);
    return {bar:bar(area),chosen:pointed(area,p)};
}
'''
BAR = r'''import QtQuick
import QtQuick.Window as Desktop
import org.kde.kwin
import "formatos.js" as Formats

// KWin has a Window of its own, that cannot be created. This one is the root, because as a child
// of something that is in no window it would never be shown.
Desktop.Window {
    id: view
    flags: Qt.BypassWindowManagerHint | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput
    color: "transparent"
    visible: false
    property var origin: null
    property bool broken: false
    property var dragged: null
    // Without 3D acceleration, as in some virtual machines, an error that nobody handles closes KWin.
    onSceneGraphError: (error, message) => { broken = true; visible = false; console.warn("Formatos:", message) }

    // The windows still call these after the bar is turned off: then there is no view.
    function follow(w) {
        // The preview and this bar are windows too, and they come and go during a drag.
        if (!w || !w.normalWindow || !w.interactiveMoveResizeStepped) return
        w.interactiveMoveResizeStarted.connect(function () { if (view) view.origin = null })
        w.interactiveMoveResizeStepped.connect(function () { if (view) view.step(w) })
        w.interactiveMoveResizeFinished.connect(function () { if (view) { view.visible = false; view.origin = null } })
    }

    function step(w) {
        if (broken || !w.move || w.resize || !Formats.offered(w)) { view.visible = false; return }
        const p = Workspace.cursorPos
        if (!origin) origin = { x: p.x, y: p.y }
        // A small move is not yet a drag.
        if (!view.visible && Math.abs(p.x - origin.x) + Math.abs(p.y - origin.y) < 40) return
        const now = Formats.at(p)
        if (!now) { view.visible = false; return }
        view.x = now.bar.x; view.y = now.bar.y; view.width = now.bar.width; view.height = now.bar.height
        const cells = JSON.stringify(now.bar)
        if (panel.shape !== cells) { panel.shape = cells; panel.bar = now.bar }
        panel.chosen = now.chosen ? now.chosen.format + ':' + now.chosen.cell : ''
        dragged = w
        view.visible = true
    }

    Component.onCompleted: { Formats.start(Workspace); Formats.windows().forEach(follow) }
    Connections {
        target: Workspace
        function onWindowAdded(w) { view.follow(w) }
        function onWindowRemoved(w) { if (w === view.dragged) { view.dragged = null; view.visible = false } }
    }

    Bar { id: panel; property string shape: ""; anchors.fill: parent }
}
'''
BAR_VIEW = r'''import QtQuick
import org.kde.kirigami as Kirigami

Rectangle {
    id: glass
    property var bar: ({ x: 0, y: 0, width: 0, height: 0, cells: [] })
    property string chosen: ""
    readonly property color accent: Kirigami.Theme.highlightColor
    readonly property color base: Kirigami.Theme.backgroundColor
    readonly property color line: Kirigami.Theme.textColor
    radius: 16
    color: Qt.rgba(base.r, base.g, base.b, .62)
    border.color: Qt.rgba(accent.r, accent.g, accent.b, .55)
    Repeater {
        model: glass.bar.cells
        Rectangle {
            required property var modelData
            readonly property bool on: glass.chosen === modelData.format + ":" + modelData.cell
            x: modelData.x - glass.bar.x + 2
            y: modelData.y - glass.bar.y + 2
            width: modelData.width - 4
            height: modelData.height - 4
            radius: 5
            color: on ? glass.accent : Qt.rgba(glass.line.r, glass.line.g, glass.line.b, .16)
            border.color: on ? Qt.lighter(glass.accent, 1.3) : Qt.rgba(glass.line.r, glass.line.g, glass.line.b, .4)
            Behavior on color { ColorAnimation { duration: 90 } }
        }
    }
}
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
            stream.flush()
            os.fsync(stream.fileno())  # A power cut a moment later must not lose it.
        os.chmod(name, 0o644)
        os.replace(name, path)
        folder = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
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
            or not all(map(valid_place, data['apps'].values()))
            or not all(isinstance(data.get(name, []), list) and all(isinstance(item, str) for item in data.get(name, []))
                       for name in ('auto', 'screens', 'loose')) or data.get('mode', 'livre') not in MODES or any(type(data.get(name, True)) is not bool for name in ('remember', 'bar', 'trade'))):
        raise RuntimeError(f'O registro de lugares não foi reconhecido: {PLACES}')
    data = {**json.loads(json.dumps(EMPTY)), 'screens': data.get('auto', []), **data, 'divisions': {}}
    # Before 3.92 there was no mode. The screens of the automatic fit stay for when it is used again.
    return data if data['mode'] == 'auto' else {**data, 'auto': []}


def left():
    """Where each window was left. This file writes itself, so a damaged one is set aside and begins again."""
    try:
        data = json.loads(LAST.read_text(encoding='utf-8'))
        if data['schema'] == 1 and isinstance(data['apps'], dict) and isinstance(data['cols'], dict):
            return {'schema': 1, 'apps': {key: place for key, place in data['apps'].items() if valid_place(place)},
                    'cols': {name: cols for name, cols in data['cols'].items() if valid_cols(cols)},
                    'looks': {name: valid_looks(looks) for name, looks in data.get('looks', {}).items()}}
    except FileNotFoundError:
        return {'schema': 1, 'apps': {}, 'cols': {}, 'looks': {}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    with contextlib.suppress(OSError):
        LAST.replace(LAST.with_suffix('.danificado'))
    return {'schema': 1, 'apps': {}, 'cols': {}, 'looks': {}}


def valid_cols(cols):
    return isinstance(cols, dict) and all(
        key in ('1', '2', '3') and isinstance(sizes, list) and len(sizes) == int(key)
        and all(type(size) in (int, float) and .01 < size < 10 for size in sizes) for key, sizes in cols.items())


def valid_looks(looks):
    """The arrangements made by hand in a screen, by the windows of each one. The oldest go first."""
    return dict([(who, {name: look[name] for name in ('form', 'box', 'cols') if name in look}) for who, look in looks.items()
                 if len(who) < 1000 and (look.get('form') or look.get('box')) and 'holes' not in look  # 3.86.0 left empty parts
                 and ('box' not in look or valid_zone(look['box']))
                 and ('form' not in look or isinstance(look['form'], list) and len(look['form']) <= 3
                      and all(type(count) is int and 0 < count < 50 for count in look['form']))
                 and ('cols' not in look or valid_cols({str(len(look['cols'])): look['cols']}))][-100:])


def fixed(place):
    """Chosen in the list by the person: it does not follow the window."""
    return bool(place.get('fixed') or place.get('zone') and not place.get('fill'))


def places(data):
    """Everything that has a place now: what was chosen, and where the other windows were left."""
    if not data['remember']:
        return data['apps']
    return {**{key: place for key, place in data['apps'].items() if not fixed(place)}, **left()['apps'],
            **{key: place for key, place in data['apps'].items() if fixed(place)}}


@contextlib.contextmanager
def alone():
    """The page of the Central and the memory never write at the same time."""
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'janelas.lock').open('w') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def remember(text):
    """What the script tells: the windows that changed. From here to the disk, and to the next login."""
    seen = json.loads(text)
    with alone():
        data = load()
        if not data['remember']:
            return
        last, entries, by_class = left(), {}, {}
        for key, place in seen['apps'].items():
            if not valid_place(place) or len(key) > 200 or fixed(data['apps'].get(key, {})):
                continue
            place = {name: place[name] for name in ('output', 'zone', 'fill', 'weight', 'rect', 'max', 'full', 'desktop') if name in place}
            old, desktop = last['apps'].pop(key, {}), str(place.pop('desktop', ''))
            if not old.get('name'):
                entries = entries or launchers()
                old = describe({'key': key.split('#')[0], 'desktop': desktop}, entries, by_class)
            last['apps'][key] = {**place, 'name': old['name'], 'icon': old['icon']}
        last['cols'].update({name: cols for name, cols in seen.get('cols', {}).items() if valid_cols(cols)})
        last['looks'].update({name: valid_looks(looks) for name, looks in seen.get('looks', {}).items()})
        last['apps'] = dict(list(last['apps'].items())[-300:])
        write(LAST, json.dumps(last, ensure_ascii=False, indent=1) + '\n')
        if (PACKAGE / 'metadata.json').is_file():
            write(PACKAGE / 'contents/code/main.js', code_for(working(data)))


def memory():
    """Opened by D-Bus when a window changes. It leaves after a moment without news."""
    from PySide6.QtCore import QCoreApplication, QObject, QTimer, Slot, ClassInfo
    from PySide6.QtDBus import QDBusConnection
    application = QCoreApplication([])
    rest = QTimer(interval=10000, singleShot=True)
    rest.timeout.connect(application.quit)

    @ClassInfo({'D-Bus Interface': MEMORY})
    class Receiver(QObject):
        @Slot(str)
        def guardar(self, text):
            rest.start()
            try:
                remember(text)
            except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as error:
                print(f'O lugar das janelas não foi guardado: {error}', file=sys.stderr)

    receiver, connection = Receiver(), bus()
    if connection.registerObject('/Janelas', receiver, QDBusConnection.RegisterOption.ExportAllSlots) and connection.registerService(MEMORY):
        rest.start()
        application.exec()
        connection.unregisterService(MEMORY)


def offer_memory(state):
    """Let D-Bus open this program when the script calls. Nothing stays running."""
    text = ('[D-BUS Service]\nName=' + MEMORY + '\nExec=' + shlex.join([sys.executable, str(Path(__file__).resolve()), '--memoria']) + '\n')
    if state:
        if MEMORY_FILE.is_file() and MEMORY_FILE.read_text(encoding='utf-8') == text:
            return
        write(MEMORY_FILE, text)
    elif MEMORY_FILE.exists():
        MEMORY_FILE.unlink()
    else:
        return
    reload_services()


def reload_services():
    from PySide6.QtDBus import QDBusMessage
    bus().call(QDBusMessage.createMethodCall('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'ReloadConfig'))


def bar_files(data):
    """The bar with the formats. It only draws: the script that places the windows reads the same mouse."""
    logic = (BAR_LOGIC.replace('__COMMON__', COMMON).replace('__FORMATS__', FORMATS)
             .replace('__DATA__', json.dumps({'auto': data['auto'], 'loose': [] if data['free'] else data['loose'], 'free': data['free']})))
    return {'metadata.json': json.dumps(BAR_METADATA, ensure_ascii=False, indent=1) + '\n', 'contents/ui/main.qml': BAR,
            'contents/ui/Bar.qml': BAR_VIEW, 'contents/ui/formatos.js': logic}


def bar_current(data):
    """Whether the profile already has the bar as it should be now."""
    try:
        return all((BAR_PACKAGE / name).read_text(encoding='utf-8') == text for name, text in bar_files(data).items())
    except OSError:
        return False


def show_bar(data):
    """The formats at the top of the screen, only with the fit of the Central."""
    if not (data['auto'] or data['free']) or not data['bar']:
        return hide_bar()
    if not bar_current(data):
        for name, text in bar_files(data).items():
            write(BAR_PACKAGE / name, text)
    elif scripting('isScriptLoaded', BAR_NAME):
        return
    enable(True, BAR_NAME)
    if scripting('isScriptLoaded', BAR_NAME):
        scripting('unloadScript', BAR_NAME)
    # Qt keeps the files that it has read: the open session gets a folder of its own for each version.
    folder = STATE / 'barra' / hashlib.sha256(''.join(bar_files(data).values()).encode()).hexdigest()[:12]
    shutil.rmtree(folder.parent, ignore_errors=True)
    shutil.copytree(BAR_PACKAGE / 'contents/ui', folder)
    scripting('loadDeclarativeScript', str(folder / 'main.qml'), BAR_NAME)
    scripting('start')


def hide_bar():
    if BAR_PACKAGE.exists():
        enable(False, BAR_NAME)
        if scripting('isScriptLoaded', BAR_NAME):
            scripting('unloadScript', BAR_NAME)
        shutil.rmtree(BAR_PACKAGE, ignore_errors=True)
        shutil.rmtree(STATE / 'barra', ignore_errors=True)


def slim(apps):
    return {key: {name: value for name, value in place.items() if name not in ('name', 'icon', 'fixed')}
            for key, place in apps.items()}


def code_for(data, now=None, format=None):
    # DATA goes last: a program name is text of others and must not be replaced again.
    return (ENGINE.replace('__COMMON__', COMMON).replace('__FORMATS__', FORMATS).replace('__MEMORY__', json.dumps(MEMORY))
            .replace('__NOW__', json.dumps(slim(now or {})))
            .replace('__DATA__', json.dumps({**{name: slim(data['apps']) if name == 'apps' else data.get(name) for name in (
                'apps', 'auto', 'loose', 'fixed', 'cols', 'looks', 'remember', 'manager', 'bar', 'trade', 'free')},
                **({'format': format} if format else {})})))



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
        if window['key'] not in best or size > best[window['key']][0]:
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


def enable(state, name=NAME):
    command = ['kwriteconfig6', '--file', 'kwinrc', '--group', 'Plugins', '--key', name + 'Enabled']
    if not quiet(*command, *(('--type', 'bool', 'true') if state else ('--delete', ''))):
        raise RuntimeError('Não consegui gravar a configuração do KWin.')


def kwinrc():
    settings = ConfigParser(interpolation=None, strict=False, delimiters=('=',), comment_prefixes=('#',))
    settings.optionxform = str
    try:
        settings.read(CONFIG / 'kwinrc', encoding='utf-8')
    except (OSError, ConfigError, UnicodeDecodeError):
        settings.clear()
    return settings


def plugins():
    """What is turned on among the extensions of KWin."""
    settings = kwinrc()
    items = settings['Plugins'].items() if settings.has_section('Plugins') else ()
    return {key.removesuffix('Enabled') for key, value in items if key.endswith('Enabled') and value.strip().lower() == 'true'}


def shares():
    return DATA, *map(Path, (os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share').split(':'))


def version_of(name):
    """(version, whether it is of this person) of an extension of KWin, or None."""
    for folder in shares():
        try:
            details = json.loads((folder / 'kwin/scripts' / name / 'metadata.json').read_text(encoding='utf-8'))
            return str(details['KPlugin']['Version']), folder == DATA
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def manager():
    """The extension that organizes the windows now, or nothing when that is up to the Central."""
    on = plugins()
    return next((name for name in MANAGERS if name in on and version_of(name)), '')


def working(data):
    """What the script does now. With another extension in charge, it only takes a program to its screen."""
    apps, last = places(data), left() if data['remember'] else {'cols': {}, 'looks': {}}
    does = {**data, 'apps': apps, 'fixed': [key for key in data['apps'] if fixed(data['apps'][key])],
            'cols': last['cols'], 'looks': last['looks'], 'manager': bool(manager() or plugins() & set(OTHER_TILERS))}
    if not does['manager']:
        return {**does, 'free': data['mode'] == 'livre'}
    return {**does, 'free': False, 'auto': [], 'loose': [], 'apps': {
        key: {'output': place['output'], 'zone': [0, 0, 1, 1], 'fill': True} for key, place in apps.items()}}


def apply(data, now=None, format=None):
    """Keep the choices, load them in this session and at every login."""
    data['manager'] = manager()  # The memory of Discord in Callas OS reads this.
    if data['manager']:
        now = None
    with alone():
        if data['remember']:
            # Here stays only what was chosen; the rest goes with the windows.
            last = left()
            moved = {key: place for key, place in data['apps'].items() if not fixed(place)}
            if moved:
                write(LAST, json.dumps({**last, 'apps': {**last['apps'], **moved}}, ensure_ascii=False, indent=1) + '\n')
                data['apps'] = {key: place for key, place in data['apps'].items() if fixed(place)}
        does = working(data)
        active = bool(does['apps'] or does['auto'] or does['free'] or data['remember'])
        write(PLACES, json.dumps(data, ensure_ascii=False, indent=1) + '\n')
        if active:
            write(PACKAGE / 'metadata.json', json.dumps(METADATA, ensure_ascii=False, indent=1) + '\n')
            write(PACKAGE / 'contents/code/main.js', code_for(does))
    offer_memory(data['remember'])
    enable(active)
    # Callas OS has a memory just for Discord. Two owners of one window would fight.
    owned = 'discord' in data['apps'] or data['auto'] or data['manager'] or data['remember']
    quiet('systemctl', '--user', 'stop' if owned else 'start', DISCORD_SERVICE)
    if active or now:
        path = STATE / 'janelas-sessao.js'
        write(path, code_for(does, now, format))
        run_script(NAME, path)
    elif scripting('isScriptLoaded', NAME):
        scripting('unloadScript', NAME)
    if not active:
        shutil.rmtree(PACKAGE, ignore_errors=True)
    show_bar(does)


def state():
    data, seen = load(), survey()
    entries, by_class = launchers(), {}
    for window in seen['windows']:
        window.update(describe(window, entries, by_class), leak=leak(window, seen['outputs']))
    return {**seen, 'windows': sorted(seen['windows'], key=lambda item: item['name'].casefold()),
            'apps': {key: place for key, place in places(data).items() if '#' not in key},
            'fixed': [key for key, place in data['apps'].items() if fixed(place)], 'remember': data['remember'],
            'auto': data['auto'], 'screens': data['screens'], 'mode': data['mode'], 'loose': data['loose'], 'bar': data['bar'], 'trade': data['trade'], 'shapes': SHAPES,
            'manager': manager(), 'managers': [
                {'id': name, 'name': item['name'], 'version': item['version'],
                 'installed': (found := version_of(name)) and found[0], 'removable': bool(found and found[1]),
                 'outdated': bool(found and found[1] and numbers(found[0]) < numbers(item['version']))}
                for name, item in MANAGERS.items()]}


def save_places(keys, *, only_new=False):
    """Save the open programs in keys, or every one of them when keys is empty."""
    current = state()
    data = load()
    chosen = [window for window in current['windows'] if (not keys or window['key'] in keys)
              and not (only_new and window['key'] in places(data))]
    if not chosen:
        if only_new:
            return print('Janelas: os programas abertos já têm lugar.' if current['windows'] else 'Janelas: nenhum programa aberto.')
        raise ValueError('Abra o programa e deixe a janela no lugar certo antes de guardar.')
    now = {}
    for window in chosen:
        learn(data, window, current['outputs'])
        if window['leak']:
            now[window['key']] = data['apps'][window['key']]
    apply(data, now)
    print('Lugar guardado: ' + ', '.join(window['name'] for window in chosen) + '.')


def sides(output):
    return SIDES_UP if output['rect']['height'] > output['rect']['width'] else SIDES


def learn(data, window, outputs):
    """The place where the program is now. In a screen with the automatic fit, that is the screen and the side."""
    place, old = place_of(window, outputs), data['apps'].get(window['key'], {})
    output = next(item for item in outputs if item['name'] == window['output'])
    if output['name'] in data['auto'] and window['key'] not in data['loose']:
        if not (old.get('max') and window['max']):
            rect, area = window['rect'], output['area']
            portrait = sides(output) is SIDES_UP
            middle = ((rect['y'] + rect['height'] / 2 - area['y']) / area['height'] if portrait
                      else (rect['x'] + rect['width'] / 2 - area['x']) / area['width'])
            place = {'output': output['name'], 'zone': sides(output)['direita' if middle > .55 else 'esquerda']}
            # A half chosen by the person stays a half; any other program fills what is free.
            if not (old.get('zone') and not old.get('fill') and not old.get('max')):
                place['fill'] = True
                if .45 <= middle <= .55:
                    place['zone'] = [0, 0, 1, 1]
        else:
            place = {**old, 'output': output['name']}
    elif old.get('zone') and not old.get('fill') and old['output'] == place['output'] and same_as_zone(place, old['zone'], output):
        place = {'output': old['output'], 'zone': old['zone']}
    if old.get('fixed'):
        place['fixed'] = True
    data['apps'][window['key']] = {**place, 'name': window['name'], 'icon': window['icon']}


def same_as_zone(place, zone, output):
    area, screen = output['area'], output['rect']
    expected = (area['x'] - screen['x'] + zone[0] * area['width'], area['y'] - screen['y'] + zone[1] * area['height'],
                zone[2] * area['width'], zone[3] * area['height'])
    return not place['max'] and not place['full'] and all(abs(a - b) <= 2 for a, b in zip(place['rect'], expected))


def numbers(version):
    return tuple(int(part) for part in version.split('.') if part.isdecimal())


def fetch(item):
    """The official package, only when it is exactly the one that was tested."""
    request = urllib.request.Request(item['link'], headers={'User-Agent': 'CallasOS-Central'})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            content = response.read(8 * 1024 * 1024)
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError(f"Não consegui baixar o {item['name']} da página oficial. Nada foi alterado. ({error})") from error
    if hashlib.sha256(content).hexdigest() != item['sha256']:
        raise RuntimeError(f"O download do {item['name']} veio incompleto ou alterado. Nada foi alterado.")
    return content


def unpack(name, content):
    """Put the package in the profile. One of them keeps its files in a folder called pkg."""
    target = DATA / 'kwin/scripts' / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.callas-', dir=target.parent) as folder:
        folder = Path(folder)
        with zipfile.ZipFile(io.BytesIO(content)) as bundle:
            if sum(member.file_size for member in bundle.infolist()) > 32 * 1024 * 1024:
                raise RuntimeError('O pacote é maior do que deveria. Nada foi alterado.')
            bundle.extractall(folder / 'novo')
        source = next((path for path in (folder / 'novo', folder / 'novo/pkg') if (path / 'metadata.json').is_file()), None)
        if source is None or json.loads((source / 'metadata.json').read_text(encoding='utf-8'))['KPlugin']['Id'] != name:
            raise RuntimeError('O pacote mudou de estrutura. Nada foi alterado.')
        if target.exists():
            target.rename(folder / 'antigo')
        source.rename(target)


def plasma():
    try:
        answer = subprocess.run(['plasmashell', '--version'], capture_output=True, text=True, timeout=20, check=False,
                                env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'}).stdout.split()
    except (OSError, subprocess.SubprocessError):
        answer = []
    return numbers(answer[-1]) if answer else ()


def suits(name):
    """Say it before the download when an extension does not work in this session."""
    item = MANAGERS[name]
    if item.get('wayland') and os.environ.get('XDG_SESSION_TYPE') == 'x11':
        raise ValueError(f"O {item['name']} só funciona na sessão Wayland do KDE.")
    least, found = item.get('plasma', ()), plasma()
    if found and found < least:
        raise ValueError(f"O {item['name']} precisa do KDE Plasma {'.'.join(map(str, least))} ou mais novo.")


def reconfigure():
    from PySide6.QtDBus import QDBusMessage
    bus().call(QDBusMessage.createMethodCall('org.kde.KWin', '/KWin', 'org.kde.KWin', 'reconfigure'))


def write_setting(groups, key, value):
    quiet('kwriteconfig6', '--file', 'kwinrc', *(word for group in groups for word in ('--group', group)), '--key', key, '--', value)


def keep_tiles():
    """Polonium writes over the screen divisions made in KDE (Meta+T): keep them for when it leaves."""
    if TILES.exists():
        return
    settings = kwinrc()
    write(TILES, json.dumps({name: dict(settings[name]) for name in settings.sections() if name.startswith('Tiling][')}))


def return_tiles():
    if not TILES.exists():
        return
    time.sleep(1)  # KWin still saves the last change of the extension.
    for name, values in json.loads(TILES.read_text(encoding='utf-8')).items():
        for key, value in values.items():
            write_setting(name.split(']['), key, value)
    TILES.unlink()


def stop_manager(name):
    enable(False, name)
    if scripting('isScriptLoaded', name):
        scripting('unloadScript', name)
        path = STATE / 'janelas-soltar.js'
        write(path, RELEASE.replace('__COMMON__', COMMON))
        run_script('callas-soltar', path)
        scripting('unloadScript', 'callas-soltar')
    if name == 'polonium':
        return_tiles()


def set_manager(name):
    """Only one organizes the windows: the others stop before it starts."""
    for other in MANAGERS:
        if other != name and other in plugins():
            stop_manager(other)
    if name == 'polonium':
        keep_tiles()
        if plasma() >= (6, 7) and not kwinrc().has_option('Script-polonium', 'KWinVersion'):
            write_setting(['Script-polonium'], 'KWinVersion', '1')  # its option for KDE Plasma 6.7 and newer
    if name:
        enable(True, name)
    reconfigure()
    if not name:
        return
    if not scripting('isScriptLoaded', name):
        # KWin keeps its list of extensions for a while and does not see one that has just arrived.
        path = next(folder / 'kwin/scripts' / name / 'contents/ui/main.qml' for folder in shares()
                    if (folder / 'kwin/scripts' / name / 'metadata.json').is_file())
        scripting('loadDeclarativeScript', str(path), name)
        scripting('start')
    time.sleep(.5)  # A broken extension leaves the list right after it is started.
    if not scripting('isScriptLoaded', name):
        stop_manager(name)
        raise RuntimeError(f"O KDE não carregou o {MANAGERS[name]['name']}. O encaixe de antes foi mantido.")


def check_tilers():
    if other := next((name for name in OTHER_TILERS if name in plugins()), ''):
        raise ValueError(f'A extensão {other} do KDE já organiza as janelas. Desligue-a em Configurações do KDE, '
                         'Scripts do KWin, e tente de novo.')


def use_manager(name):
    """Download when needed, and give the windows to this extension."""
    item = MANAGERS.get(name)
    if item is None:
        raise ValueError('Opção inválida.')
    check_tilers()
    suits(name)
    data, found = load(), version_of(name)
    if not found:
        unpack(name, fetch(item))
    try:
        # The script of the Central lets go first, so nobody fights for a window.
        if scripting('isScriptLoaded', NAME):
            scripting('unloadScript', NAME)
        set_manager(name)
    finally:
        apply(data)
    print(f"{item['name']} {'em uso' if found else 'baixado e em uso'}." + (
        ' Ele só encaixa as janelas que você abrir a partir de agora.' if name == 'polonium' else ''))


def update_manager(name):
    item, found = MANAGERS.get(name), version_of(name)
    if item is None or not found or not found[1]:
        raise ValueError('Essa opção não foi baixada pela Central.')
    if numbers(found[0]) >= numbers(item['version']):
        return print(f"{item['name']} já está na versão mais nova testada pela Central.")
    unpack(name, fetch(item))
    print(f"{item['name']} atualizado para {item['version']}. Ele entra em uso quando você reiniciar ou sair da sessão.")


def remove_manager(name):
    item, found = MANAGERS.get(name), version_of(name)
    if item is None or not found:
        raise ValueError('Essa opção não está instalada.')
    if not found[1]:
        raise ValueError(f"O {item['name']} foi instalado pelo sistema. Remova por lá.")
    data, used = load(), manager() == name
    stop_manager(name)
    shutil.rmtree(DATA / 'kwin/scripts' / name)
    if used:
        reconfigure()
        apply(data)
    print(f"{item['name']} desinstalado." + (' O encaixe da Central voltou.' if used and data['auto'] else ''))


def set_auto(names):
    """Screens where the windows fit by themselves. Turning one on keeps each open program where it is."""
    current, data = state(), load()
    known = {item['name'] for item in current['outputs']}
    before = manager()
    new = [name for name in names if before or name not in data['auto']]
    if not set(new) <= known:
        raise ValueError('Esse monitor não está ligado.')
    if names:
        check_tilers()
    if before:
        set_manager('')
    # A screen that is off now keeps its choice.
    data['auto'] = list(dict.fromkeys([*names, *(name for name in data['auto'] if name not in known)]))
    data['mode'] = 'auto' if names else 'livre'
    data['screens'] = data['auto'] if names else data['screens']
    for window in current['windows']:
        if window['output'] in new and window['key'] not in data['loose'] and (
                not data['remember'] or fixed(data['apps'].get(window['key'], {}))):
            learn(data, window, current['outputs'])
    apply(data)
    if not names:
        print('Janelas livres: cada uma fica onde você deixar.')
    else:
        print('Encaixe automático ligado.' if new else 'Encaixe automático atualizado.')


def set_mode(name):
    """Free windows, the automatic fit in the screens where it was, or only what KDE does."""
    data = load()
    if name == 'auto':
        known = [item['name'] for item in state()['outputs']]
        return set_auto([item for item in data['screens'] if item in known] or known)
    if name == 'livre':
        check_tilers()
    if manager():
        set_manager('')
    data['mode'], data['auto'] = name, []
    apply(data)
    print('Janelas livres: cada uma fica onde você deixar.' if name == 'livre' else 'Desativado. As janelas seguem o padrão do KDE.')


def choose(key, output, kind):
    """Where one program opens: a screen and, when wanted, a side of it."""
    current, data = state(), load()
    window = next((item for item in current['windows'] if item['key'] == key), None)
    known = window or places(data).get(key)
    screen = next((item for item in current['outputs'] if item['name'] == output), None)
    if known is None:
        raise ValueError('Esse programa foi fechado. Abra de novo e escolha.')
    if kind not in ('livre', 'solto') and screen is None:
        raise ValueError('Esse monitor não está ligado.')
    now = {}
    if key in data['loose']:
        data['loose'].remove(key)
    if kind in ('livre', 'solto'):
        data['apps'].pop(key, None)
        if kind == 'solto':
            data['loose'].append(key)
    elif kind in ('tela', 'maximizado', *SIDES):
        place = {'output': output, 'zone': sides(screen).get(kind, [0, 0, 1, 1]), 'fixed': True}
        if kind == 'tela':
            place['fill'] = True
        if kind == 'maximizado':
            place['max'] = True
        data['apps'][key] = {**place, 'name': known['name'], 'icon': known['icon']}
        now[key] = data['apps'][key]
        with alone():
            # The choice of now is worth more than an arrangement made before with the mouse.
            last = left()
            if last['looks']:
                last['looks'] = {name: {who: look for who, look in looks.items() if key not in who.split('|')} for name, looks in last['looks'].items()}
                write(LAST, json.dumps(last, ensure_ascii=False, indent=1) + '\n')
    else:
        raise ValueError('Lugar inválido.')
    apply(data, now)
    print(f"{known['name']}: " + {'livre': 'abre onde você deixar por último.' if data['remember'] else 'abre onde o KDE escolher.', 'solto': 'fica solto, sem encaixar.'}.get(kind, 'lugar guardado.'))


def refresh_preview():
    """The preview of a dragged window comes from the theme. KWin only reads a new drawing when the theme changes."""
    if PREVIEW.exists():
        return
    settings = ConfigParser(interpolation=None, strict=False)
    try:
        settings.read(CONFIG / 'plasmarc', encoding='utf-8')
        theme = settings.get('Theme', 'name', fallback='')
    except (OSError, ConfigError, UnicodeDecodeError):
        return
    if theme.startswith('Callas-') and any(
            (folder / 'plasma/desktoptheme' / theme / 'widgets/translucentbackground.svg').is_file() for folder in shares()):
        quiet('plasma-apply-desktoptheme', 'breeze-dark')
        time.sleep(1)  # Two changes in a row would count as none.
        if not quiet('plasma-apply-desktoptheme', theme):
            quiet('kwriteconfig6', '--file', 'plasmarc', '--group', 'Theme', '--key', 'name', theme)
            return
        write(PREVIEW, '')


def window_buttons():
    """Programs that draw their own title bar, such as Claude, ask GNOME which buttons to show, and the answer of a
    system without GNOME is only the close button. In KDE they show the same ones as the other windows."""
    if 'KDE' not in os.environ.get('XDG_CURRENT_DESKTOP', '').upper():
        return
    schema = ('org.gnome.desktop.wm.preferences', 'button-layout')
    now = quiet_output('gsettings', 'get', *schema)
    if now.strip().strip("'") not in ('appmenu:close', ':close', 'close', 'menu:close', ':minimize,maximize,close'):
        return  # Not installed, or already chosen. The last one is the default that callas-browser gives to the system.
    decoration = 'org.kde.kdecoration2'
    chosen = kwinrc()
    names = {'I': 'minimize', 'A': 'maximize', 'X': 'close'}
    sides = [','.join(names[key] for key in chosen.get(decoration, option, fallback=default) if key in names)
             for option, default in (('ButtonsOnLeft', 'MS'), ('ButtonsOnRight', 'HIAX'))]
    quiet('gsettings', 'set', *schema, ':'.join(sides) if 'close' in ''.join(sides) else ':minimize,maximize,close')


def quiet_output(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ''


def renew():
    """After an update of the Central, the script in the profile follows the new version."""
    window_buttons()
    refresh_preview()
    data, main = load(), PACKAGE / 'contents/code/main.js'
    if data['remember'] or data['mode'] == 'livre' or (PACKAGE / 'metadata.json').is_file():
        scripting('isScriptLoaded', NAME)  # Outside KDE nothing is written.
        if not main.is_file() or main.read_text(encoding='utf-8') != code_for(working(data)) or (
                (working(data)['auto'] or working(data)['free']) and data['bar'] and not bar_current(working(data))):
            apply(data)
        elif data['remember']:
            offer_memory(True)


def set_format(output, number):
    """One of the formats, for the windows that are open in a screen now. Without a number, the automatic fit."""
    data, seen = load(), state()
    if manager() or output not in (data['auto'] if data['mode'] == 'auto' else [item['name'] for item in seen['outputs']] if data['mode'] == 'livre' else []):
        raise ValueError('Use as janelas livres ou o encaixe da Central nesse monitor primeiro.')
    if not any(window['output'] == output and (data['mode'] == 'livre' or window['key'] not in data['loose']) for window in seen['windows']):
        raise ValueError('Não há janela aberta nesse monitor.')
    if number != 'livre' and number not in map(str, range(len(SHAPES))):
        raise ValueError('Formato inválido.')
    apply(data, format={output: -1 if number == 'livre' else int(number)})
    print('Encaixe automático nesse monitor.' if number == 'livre' else SHAPES[int(number)]['name'] + '.')


def set_option(name, state):
    data = load()
    data[name] = state
    apply(data)
    print('Pronto.')


def set_remember(state):
    data = load()
    if not state:
        # What was remembered until now stays as it is.
        data['apps'] = {key: place for key, place in places(data).items() if '#' not in key}
    data['remember'] = state
    apply(data)
    if not state:
        LAST.unlink(missing_ok=True)
    print('A Central lembra onde você deixa cada janela.' if state else 'A Central parou de lembrar onde você deixa as janelas.')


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
    with contextlib.suppress(ImportError, RuntimeError):
        hide_bar()
    shutil.rmtree(BAR_PACKAGE, ignore_errors=True)
    for path in (PLACES, LAST, MEMORY_FILE, PREVIEW):
        path.unlink(missing_ok=True)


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
        case ['--encaixe', *names]:
            set_auto(names)
        case ['--modo', ('livre' | 'auto' | 'kde') as name]:
            set_mode(name)
        case ['--usar', name]:
            use_manager(name)
        case ['--atualizar', name]:
            update_manager(name)
        case ['--desinstalar', name]:
            remove_manager(name)
        case ['--lugar', key, output, kind]:
            choose(key, output, kind)
        case ['--lembrar', ('sim' | 'nao') as choice]:
            set_remember(choice == 'sim')
        case ['--formato', output, number]:
            set_format(output, number)
        case ['--opcao', ('barra' | 'troca') as name, ('sim' | 'nao') as choice]:
            set_option({'barra': 'bar', 'troca': 'trade'}[name], choice == 'sim')
        case ['--memoria']:
            memory()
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
