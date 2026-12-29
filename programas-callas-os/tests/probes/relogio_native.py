"""Opt-in real KWin test: python programas-callas-os/tests/probes/relogio_native.py [folder for the pictures].

Runs KWin with two virtual screens on a private D-Bus, with temporary HOME and XDG folders, and opens synthetic
full screen programs under the clock of the Central. Nothing of the live desktop is read or changed.
This is not a real game and says nothing about its frames per second.
"""
import json, os, socket, struct, subprocess, sys, tempfile, time
from pathlib import Path

if os.geteuid() == 0:
    raise SystemExit('Execute como usuário normal.')
HELPER = Path(__file__).resolve().parents[2] / 'central/callas-extras.py'
isolated = '--isolated' in sys.argv
pictures = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 and not sys.argv[1].startswith('--') else None
root = Path(os.environ['CALLAS_PROBE'] if isolated else tempfile.mkdtemp(prefix='callas-relogio-'))
env = dict(os.environ, HOME=str(root), CALLAS_PROBE=str(root), QT_FORCE_STDERR_LOGGING='1', LIBGL_ALWAYS_SOFTWARE='1',
           QT_LOGGING_RULES='kwin_scripting.debug=true;js.debug=true;qml.debug=true', NO_AT_BRIDGE='1', LC_ALL='C.UTF-8', KWIN_COMPOSE='Q',
           XDG_SESSION_TYPE='wayland', XDG_CURRENT_DESKTOP='KDE', QT_QPA_PLATFORM='offscreen',
           KWIN_WAYLAND_NO_PERMISSION_CHECKS='1')
for name in ('runtime_dir', 'config_home', 'data_home', 'cache_home', 'state_home'):
    folder = root / name; folder.mkdir(mode=0o700, exist_ok=True); env['XDG_' + name.upper()] = str(folder)
if not isolated:
    raise SystemExit(subprocess.run(['dbus-run-session', '--', sys.executable, __file__, *sys.argv[1:], '--isolated'], env=env).returncode)
env.pop('DISPLAY', None); env.pop('WAYLAND_DISPLAY', None)
os.environ.update(env)
client = root / 'client.py'
client.write_text('''import sys
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtGui import QPainter, QLinearGradient, QColor
from PySide6.QtCore import Qt
name, kind, screen = sys.argv[1], sys.argv[2], int(sys.argv[3])
app = QApplication([name]); app.setApplicationName(name); app.setDesktopFileName(name)
class Game(QWidget):
    def mousePressEvent(self, event): print('CLIQUE', name, flush=True)
    def paintEvent(self, event):
        paint = QPainter(self); light = QLinearGradient(0, 0, self.width(), self.height())
        for at, color in ((0, '#4fb3ea'), (.6, '#ff8a4c'), (.9, '#ffe27a'), (1, '#7dfcff')): light.setColorAt(at, QColor(color))
        paint.fillRect(self.rect(), light); paint.setPen(QColor('white'))
        for x in range(0, self.width(), 60): paint.drawLine(x, 0, x + 300, self.height())
main = Game(None, Qt.FramelessWindowHint); main.resize(700, 500)
main.create(); main.windowHandle().setScreen(app.screens()[screen])
{'cheia': main.showFullScreen, 'maximizada': main.showMaximized, 'pequena': main.show}[kind]()
app.exec()
''')
LIST = '''console.info('RELOGIO '+JSON.stringify([workspace.stackingOrder.map(function(w){const g=w.frameGeometry;
return {t:String(w.caption),c:String(w.resourceClass),x:g.x,y:g.y,w:g.width,h:g.height,l:w.layer,full:w.fullScreen};}),workspace.screens.map(function(o){return {name:String(o.name),x:o.geometry.x};})]));'''
log = (root / 'log').open('w'); clients, failures = [], []


def helper(*arguments):
    result = subprocess.run([sys.executable, str(HELPER), *arguments], env=env, capture_output=True, text=True)
    if result.returncode: raise RuntimeError(result.stderr)
    return result.stdout.strip()


def call(method, *arguments):
    return subprocess.run(['gdbus', 'call', '--session', '--dest', 'org.kde.KWin', '--object-path', '/Scripting', '--method',
                           'org.kde.kwin.Scripting.' + method, *arguments], env=env, capture_output=True, text=True).stdout


def windows():
    path = root / 'lista.js'; path.write_text(LIST); call('unloadScript', 'lista')
    call('loadScript', str(path), 'lista'); call('start'); time.sleep(.4)
    lines = [line for line in (root / 'log').read_text(errors='replace').splitlines() if 'RELOGIO [' in line]
    return json.loads(lines[-1].split('RELOGIO ', 1)[1])


def clocks():
    return sorted((w['x'], w['y'], w['w'], w['h']) for w in windows()[0] if w['t'] == 'Relógio nos Jogos')


def check(title, seen, wanted):
    print('OK  ' if seen == wanted else 'FALHA', title, seen, '' if seen == wanted else f'esperado {wanted}', flush=True)
    if seen != wanted: failures.append(title)


def launch(name, kind, screen=0):
    process = subprocess.Popen([sys.executable, str(client), name, kind, str(screen)], stdout=log, stderr=log,
                               env=dict(env, QT_QPA_PLATFORM='wayland', WAYLAND_DISPLAY='wayland-lugares'))
    clients.append(process); time.sleep(2); return process


def close(process): process.terminate(); process.wait(); clients.remove(process); time.sleep(1)


# The simulated mouse is the one of the other test, which also gives the name of the socket.
other = Path(__file__).with_name('lugares_native.py').read_text(encoding='utf-8')
exec(other[other.index('class Mouse:'):other.index('def close_all')])


def picture(name):
    if pictures: subprocess.run(['import', '-display', ':77', '-window', 'root', str(pictures / (name + '.png'))], timeout=20)


# Without 3D acceleration only KWin inside another screen can be photographed: that needs Xvfb, xdotool and ImageMagick.
xvfb = subprocess.Popen(['Xvfb', ':77', '-screen', '0', '3840x1080x24'], stdout=log, stderr=log) if pictures else None
if xvfb: time.sleep(1)
kwin = subprocess.Popen(['kwin_wayland', *(['--x11-display', ':77'] if pictures else ['--virtual']), '--output-count', '2', '--width', '1920', '--height', '1080', '--socket',
                         'wayland-lugares', '--no-lockscreen', '--no-global-shortcuts'], env=dict(env, QT_QUICK_BACKEND='software'), stdout=log, stderr=log)
try:
    for _ in range(100):
        if (root / 'runtime_dir/wayland-lugares').exists(): break
        time.sleep(.1)
    else: raise RuntimeError('KWin não iniciou')
    time.sleep(1.5)
    if pictures:  # Both screens open in the same place.
        both = subprocess.run(['xdotool', 'search', '--maxdepth', '1', '--onlyvisible', '--name', ''], env=dict(env, DISPLAY=':77'), capture_output=True, text=True).stdout.split()
        subprocess.run(['xdotool', 'windowmove', both[-1], '1920', '0'], env=dict(env, DISPLAY=':77'))
    right, second = (1828, 1032, 92, 48), (3748, 1032, 92, 48)
    names = [name for _x, name in sorted((g['x'], g['name']) for g in windows()[1])]
    print(helper('--install', 'relogio-jogos'))
    check('some na área de trabalho', clocks(), [])
    small = launch('kate', 'pequena'); check('janela pequena não mostra', clocks(), []); close(small)
    game = launch('steam_app_1', 'cheia'); check('jogo em tela cheia, monitor principal', clocks(), [right]); picture('tela-cheia')
    mouse = Mouse()
    for title, x, y in (('o clique chega ao jogo', 600, 500), ('o clique em cima do relógio também', 1875, 1057)):
        before = (root / 'log').read_text(errors='replace').count('CLIQUE steam_app_1')
        mouse.to(x, y); mouse.button(1); mouse.button(0); time.sleep(.5)
        check(title, (root / 'log').read_text(errors='replace').count('CLIQUE steam_app_1') - before, 1)
    order = windows()[0]; check('fica por cima do jogo', order[-1]['t'], 'Relógio nos Jogos')
    other = launch('brave', 'cheia', 1); check('padrão: só no principal', clocks(), [right])
    helper('--relogio-jogos', 'monitor', 'todos'); time.sleep(1); check('todos os monitores', clocks(), [right, second]); picture('todos')
    helper('--relogio-jogos', 'monitor', names[1]); time.sleep(1); check('só no segundo', clocks(), [second])
    helper('--relogio-jogos', 'monitor', 'principal')
    for corner, place in (('top-left', (0, 0)), ('top-right', (1828, 0)), ('bottom-left', (0, 1032)), ('bottom-right', (1828, 1032))):
        helper('--relogio-jogos', 'canto', corner); time.sleep(1); check(corner, clocks(), [(*place, 92, 48)]); picture(corner)
    helper('--relogio-jogos', 'tamanho', 'grande'); time.sleep(1); check('grande', clocks(), [(1796, 1015, 124, 65)]); picture('grande')
    helper('--relogio-jogos', 'tamanho', 'medio'); time.sleep(1)
    close(game); check('fechar o jogo esconde', clocks(), [])
    close(other); helper('--relogio-jogos', 'monitor', 'todos')  # KWin opens a maximized window where the mouse is.
    mouse.to(600, 500); launch('programa', 'maximizada'); check('programa maximizado mostra, só no monitor dele', len(clocks()), 1)
    # A dock that reserves 62 px at the bottom of the first screen, as the one of Plasma does.
    (root / 'dock.qml').write_text('''import QtQuick
import QtQuick.Window
import org.kde.layershell as Shell
Window { width: 800; height: 62; visible: true; color: "#334"
    Shell.Window.anchors: Shell.Window.AnchorBottom
    Shell.Window.layer: Shell.Window.LayerTop
    Shell.Window.exclusionZone: 62 }''')
    dock = subprocess.Popen(['/usr/lib/qt6/bin/qml', str(root / 'dock.qml')], stdout=log, stderr=log,
                            env=dict(env, QT_QPA_PLATFORM='wayland', WAYLAND_DISPLAY='wayland-lugares'))
    clients.append(dock); time.sleep(2)
    full = next(w for w in windows()[0] if w['c'] == 'programa')
    seen = clocks(); check('com a dock, o maximizado perde a faixa dela', full['h'], 1018)
    check('e o relógio fica encostado acima da dock', [(x % 1920, y, w, h) for x, y, w, h in seen], [(1828, 970, 92, 48)]); picture('dock')
    game = launch('steam_app_2', 'cheia', 1 if full['x'] else 0)
    check('jogo por cima da dock volta para a quina', [(x % 1920, y, w, h) for x, y, w, h in clocks()], [right]); close(game)
    print(helper('--remove', 'relogio-jogos')); time.sleep(.5); check('desinstalar tira da tela', clocks(), [])
    check('nada sobra', list((root / 'data_home/kwin/scripts').glob('*')), [])
    check('KWin continua aberto', kwin.poll(), None)
finally:
    for process in clients: process.terminate()
    kwin.terminate(); kwin.wait(timeout=10)
    if xvfb: xvfb.terminate()
    if failures or '--log' in sys.argv: print((root / 'log').read_text(errors='replace')[-3000:])
raise SystemExit(1 if failures else 0)
