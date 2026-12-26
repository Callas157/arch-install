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
EMPTY = {'schema': 1, 'apps': {}, 'divisions': {}, 'auto': [], 'loose': [], 'remember': True}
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

ENGINE = r'''(function(){
const DATA=__DATA__,NOW=__NOW__,TICK=120,SETTLE=50,WAIT=250;
const AUTO=DATA.auto,LOOSE=DATA.loose,FIXED=DATA.fixed||[],REMEMBER=Boolean(DATA.remember);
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
const NEVER=/^(steam_app_|gamescope|gsr-|krunner|ksplash|plasmashell|kwin_wayland|xwaylandvideobridge|yakuake)|\.exe$|spectacle|polkit|kruler/;
function isAuto(name){return AUTO.indexOf(name)>=0;}
function connected(name){return Boolean(screenNamed(name));}
function mode(w){return Number(w.maximizeMode)||0;}
function after(delay,work){
    const timer=new QTimer();timer.interval=delay;timer.singleShot=true;timers.push(timer);
    timer.timeout.connect(function(){const at=timers.indexOf(timer);if(at>=0)timers.splice(at,1);work();});
    timer.start();
}
function tileable(w){
    if(!program(w)||LOOSE.indexOf(key(w))>=0||NEVER.test(key(w))||/picture.in.picture|imagem em imagem/i.test(String(w.caption)))return false;
    if(!w.resizeable&&!w.fullScreen&&!mode(w))return false;  // Loading and update screens have a fixed size.
    const most=w.maxSize;
    return !(most&&(most.width>0&&most.width<600||most.height>0&&most.height<400));
}
function line(name){return lines[name]||(lines[name]={order:[],cols:DATA.cols&&DATA.cols[name]||{},first:false,timer:null});}
function here(w){
    const screen=w.output,now=typeof workspace.currentDesktopForScreen==='function'&&screen?
        workspace.currentDesktopForScreen(screen):workspace.currentDesktop;
    const desktops=w.desktops||[],activities=w.activities||[];
    return (!desktops.length||Array.prototype.some.call(desktops,function(d){return d===now||d&&now&&d.id!==undefined&&d.id===now.id;}))&&
        (!activities.length||!workspace.currentActivity||activities.indexOf(workspace.currentActivity)>=0);
}
function shown(name){
    return line(name).order.map(function(id){return tiles[id];}).filter(function(t){
        return t&&!t.w.deleted&&!t.w.minimized&&here(t.w)&&!(t.place&&t.place.max&&mode(t.w)===3);});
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
function columnsOf(name,list,area){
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
function plan(name){
    const screen=screenNamed(name),list=shown(name);
    if(!screen||!list.length)return list;
    const area=usable(screen),up=area.height>area.width,l=line(name);
    if(list.length===1){
        const t=list[0],p=t.place;
        // Alone, it takes the whole screen, unless the person gave it a part.
        aim(t,t.firm&&t.hint===side(p,screen)?wanted(p,screen,t.w):plain(area));
        t.cell=null;return list;
    }
    const columns=columnsOf(name,list,area),k=columns.length;
    const across=shares(up?area.height:area.width,l.cols[k]||columns.map(function(){return 1;}),
        columns.map(function(c){return Math.max.apply(null,c.map(function(t){return least(t,!up);}));}));
    columns.forEach(function(column,c){
        const down=shares(up?area.width:area.height,column.map(function(t){return t.weight;}),
            column.map(function(t){return least(t,up);}));
        column.forEach(function(t,r){
            const a=across[c],d=down[r];
            const rect=up?{x:area.x+d[0],y:area.y+a[0],width:d[1],height:a[1]}:
                {x:area.x+a[0],y:area.y+d[0],width:a[1],height:d[1]};
            aim(t,fit({x:rect.x,y:rect.y,width:Math.max(rect.width,least(t,true)),height:Math.max(rect.height,least(t,false))},area));
            t.cell={c:c,r:r,columns:columns,across:across.map(function(s){return s[1];}),down:down.map(function(s){return s[1];}),up:up};
        });
    });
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
        adopt(w,name);share(name);compose(name);
    })();
}
const waiting=Object.create(null);
function screenAt(p){return screens().find(function(o){const g=o.geometry;
    return p.x>=g.x&&p.y>=g.y&&p.x<g.x+g.width&&p.y<g.y+g.height;});}
function inside(p,r){return p.x>=r.x&&p.y>=r.y&&p.x<r.x+r.width&&p.y<r.y+r.height;}
function spot(w,p){
    // Where a dragged window would go: trade with the one under the mouse, or enter beside it.
    const screen=screenAt(p),name=screen&&String(screen.name);
    if(!screen||!isAuto(name))return null;
    const own=tiles[String(w.internalId)],same=own&&own.home===name;
    const others=shown(name).filter(function(t){return t!==own&&t.goal;});
    const over=others.find(function(t){return inside(p,t.goal);});
    if(same)return over?{name:name,trade:over,rect:over.goal}:own.goal?{name:name,rect:own.goal}:null;
    if(!over)return {name:name,at:undefined,rect:plain(usable(screen))};
    const g=over.goal,up=screen.geometry.height>screen.geometry.width;
    const end=up?p.y>g.y+g.height/2:p.x>g.x+g.width/2;
    const half=up?{x:g.x,y:g.y+(end?g.height/2:0),width:g.width,height:g.height/2}:
        {x:g.x+(end?g.width/2:0),y:g.y,width:g.width/2,height:g.height};
    return {name:name,at:line(name).order.indexOf(over.id)+(end?1:0),rect:half};
}
function drop(w,p){
    const id=String(w.internalId),t=tiles[id],to=spot(w,p),screen=screenAt(p);
    if(!t){
        if(to&&!w.fullScreen&&!mode(w)&&tileable(w)){adopt(w,to.name,to.at).moved=true;share(to.name);compose(to.name);touchScreen(to.name);}
        return;
    }
    if(!to){if(screen&&!isAuto(String(screen.name)))transfer(t,String(screen.name));else compose(t.home);return;}
    if(mode(w)&&to.name===t.home)return;  // Dropped on the top edge, to be maximized.
    if(to.trade){
        const o=to.trade,order=line(t.home).order,a=order.indexOf(id),b=order.indexOf(o.id);
        order[a]=o.id;order[b]=id;
        if(REMEMBER)t.moved=o.moved=true;
        ['weight','hint','firm'].forEach(function(what){const mine=t[what];t[what]=o[what];o[what]=mine;});
    }else if(to.name!==t.home){t.moved=true;transfer(t,to.name,to.at);return;}
    compose(t.home);
}
function pulled(t){
    // An edge was dragged: the neighbour of that edge gives or takes the difference.
    const now=t.w.frameGeometry,goal=t.goal,cell=t.cell;
    if(!goal||!cell)return;
    const change=function(sizes,at,before,after){
        const move=function(i,j,d){d=Math.max(120-sizes[i],Math.min(d,sizes[j]-120));sizes[i]+=d;sizes[j]-=d;};
        if(Math.abs(after)>1&&at+1<sizes.length)move(at,at+1,after);
        if(Math.abs(before)>1&&at>0)move(at,at-1,-before);
        const mean=sizes.reduce(function(a,b){return a+b;},0)/sizes.length;
        return sizes.map(function(s){return s/mean;});
    };
    const x=[now.x-goal.x,now.x+now.width-goal.x-goal.width],y=[now.y-goal.y,now.y+now.height-goal.y-goal.height];
    const main=cell.up?y:x,cross=cell.up?x:y,column=cell.columns[cell.c];
    line(t.home).cols[cell.columns.length]=change(cell.across.slice(),cell.c,main[0],main[1]);
    change(cell.down.slice(),cell.r,cross[0],cross[1]).forEach(function(weight,i){column[i].weight=weight;});
}
function follow(w){
    const id=String(w.internalId);
    const listen=function(name,work){if(w[name]&&w[name].connect)w[name].connect(work);};
    let kind='',start=null,at=null;
    const again=function(){const t=tiles[id];if(t&&!busy(w))compose(t.home);};
    listen('interactiveMoveResizeStarted',function(){const g=w.frameGeometry;start=plain(g);kind=w.resize?'resize':w.move?'move':'';});
    listen('interactiveMoveResizeStepped',function(){
        kind=w.resize?'resize':'move';at=null;
        if(kind==='resize')return;
        const p=workspace.cursorPos;at={x:p.x,y:p.y};
        if(!AUTO.length)return;
        const to=(tiles[id]||tileable(w))&&spot(w,at);
        if(to)workspace.showOutline(to.rect.x,to.rect.y,to.rect.width,to.rect.height);else workspace.hideOutline();
    });
    listen('interactiveMoveResizeFinished',function(){
        if(AUTO.length)workspace.hideOutline();
        const p=at,resized=kind==='resize',t=tiles[id];
        kind='';at=null;
        // KWin first applies what its own screen edges do.
        after(60,function(){
            if(w.deleted||busy(w))return;
            if(resized){if(t&&tiles[id]===t){if(!mode(w)&&!w.fullScreen)pulled(t);compose(t.home);}}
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
function touchScreen(name){
    if(!REMEMBER||!isAuto(name))return;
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
    if(changed)tell();
    if(wait)memory.start();
}
function tell(){callDBus(__MEMORY__,'/Janelas',__MEMORY__,'guardar',JSON.stringify({apps:news,cols:widths}));}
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
    if(!screen||list.length<2)return;
    const area=usable(screen),up=area.height>area.width,columns=columnsOf(name,list,area);
    const sizes=columns.map(function(c){const g=c[0].w.frameGeometry;return up?g.height:g.width;});
    const total=sizes.reduce(function(a,b){return a+b;},0);
    if(Math.abs(total-(up?area.height:area.width))<=4)
        line(name).cols[sizes.length]=sizes.map(function(s){return s*sizes.length/total;});
}
function watch(w,existing){
    if(!w||!w.internalId)return;
    if(w.interactiveMoveResizeStarted)w.interactiveMoveResizeStarted.connect(function(){
        const r=records[String(w.internalId)];if(r)stop(r);  // The person decides from here on.
    });
    if(AUTO.length&&w.dock){panel(w);return;}
    births[String(w.internalId)]=existing?0:Date.now();
    if(AUTO.length||REMEMBER)follow(w);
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
    delete slots[id];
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
AUTO.forEach(function(name){keepSizes(name);share(name);compose(name);});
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
                       for name in ('auto', 'loose')) or type(data.get('remember', True)) is not bool):
        raise RuntimeError(f'O registro de lugares não foi reconhecido: {PLACES}')
    return {**json.loads(json.dumps(EMPTY)), **data, 'divisions': {}}


def left():
    """Where each window was left. This file writes itself, so a damaged one is set aside and begins again."""
    try:
        data = json.loads(LAST.read_text(encoding='utf-8'))
        if data['schema'] == 1 and isinstance(data['apps'], dict) and isinstance(data['cols'], dict):
            return {'schema': 1, 'apps': {key: place for key, place in data['apps'].items() if valid_place(place)},
                    'cols': {name: cols for name, cols in data['cols'].items() if valid_cols(cols)}}
    except FileNotFoundError:
        return {'schema': 1, 'apps': {}, 'cols': {}}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    with contextlib.suppress(OSError):
        LAST.replace(LAST.with_suffix('.danificado'))
    return {'schema': 1, 'apps': {}, 'cols': {}}


def valid_cols(cols):
    return isinstance(cols, dict) and all(
        key in ('1', '2', '3') and isinstance(sizes, list) and len(sizes) == int(key)
        and all(type(size) in (int, float) and .01 < size < 10 for size in sizes) for key, sizes in cols.items())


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


def slim(apps):
    return {key: {name: value for name, value in place.items() if name not in ('name', 'icon', 'fixed')}
            for key, place in apps.items()}


def code_for(data, now=None):
    # DATA goes last: a program name is text of others and must not be replaced again.
    return (ENGINE.replace('__COMMON__', COMMON).replace('__MEMORY__', json.dumps(MEMORY))
            .replace('__NOW__', json.dumps(slim(now or {})))
            .replace('__DATA__', json.dumps({name: slim(data['apps']) if name == 'apps' else data.get(name) for name in (
                'apps', 'auto', 'loose', 'fixed', 'cols', 'remember', 'manager')})))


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
    apps = places(data)
    does = {**data, 'apps': apps, 'fixed': [key for key in data['apps'] if fixed(data['apps'][key])],
            'cols': left()['cols'] if data['remember'] else {}, 'manager': bool(manager() or plugins() & set(OTHER_TILERS))}
    if not does['manager']:
        return does
    return {**does, 'auto': [], 'loose': [], 'apps': {
        key: {'output': place['output'], 'zone': [0, 0, 1, 1], 'fill': True} for key, place in apps.items()}}


def apply(data, now=None):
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
        active = bool(does['apps'] or does['auto'] or data['remember'])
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
        write(path, code_for(does, now))
        run_script(NAME, path)
    elif scripting('isScriptLoaded', NAME):
        scripting('unloadScript', NAME)
    if not active:
        shutil.rmtree(PACKAGE, ignore_errors=True)


def state():
    data, seen = load(), survey()
    entries, by_class = launchers(), {}
    for window in seen['windows']:
        window.update(describe(window, entries, by_class), leak=leak(window, seen['outputs']))
    return {**seen, 'windows': sorted(seen['windows'], key=lambda item: item['name'].casefold()),
            'apps': {key: place for key, place in places(data).items() if '#' not in key},
            'fixed': [key for key, place in data['apps'].items() if fixed(place)], 'remember': data['remember'],
            'auto': data['auto'], 'loose': data['loose'],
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
    for window in current['windows']:
        if window['output'] in new and window['key'] not in data['loose'] and (
                not data['remember'] or fixed(data['apps'].get(window['key'], {}))):
            learn(data, window, current['outputs'])
    apply(data)
    if not names:
        print('Encaixe automático desligado. As janelas ficam onde você deixar.')
    else:
        print('Encaixe automático ligado.' if new else 'Encaixe automático atualizado.')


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


def renew():
    """After an update of the Central, the script in the profile follows the new version."""
    refresh_preview()
    data, main = load(), PACKAGE / 'contents/code/main.js'
    if data['remember'] or (PACKAGE / 'metadata.json').is_file():
        scripting('isScriptLoaded', NAME)  # Outside KDE nothing is written.
        if not main.is_file() or main.read_text(encoding='utf-8') != code_for(working(data)):
            apply(data)
        elif data['remember']:
            offer_memory(True)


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
