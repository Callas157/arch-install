"""Opt-in real Plasma 6 test: python programas-callas-os/tests/probes/video_native.py PLUGIN [--original].

PLUGIN is the "package" folder of the official Smart Video Wallpaper Reborn. A
copy of it, with the change of the Central (without it, with --original), plays a
generated video in KWin and plasmashell on two virtual screens, with a private
D-Bus and temporary folders. It tells on which screens the video plays while
windows cover them. Nothing of the live desktop is read or changed.
"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

if os.geteuid() == 0:
    raise SystemExit('Execute como usuário normal.')
isolated, original = '--isolated' in sys.argv, '--original' in sys.argv
root = Path(os.environ['CALLAS_PROBE'] if isolated else tempfile.mkdtemp(prefix='callas-video-'))
env = dict(os.environ, HOME=str(root), KWIN_COMPOSE='Q', LIBGL_ALWAYS_SOFTWARE='1', NO_AT_BRIDGE='1', XDG_SESSION_TYPE='wayland',
           XDG_CURRENT_DESKTOP='KDE', KDE_SESSION_VERSION='6', KDE_FULL_SESSION='true', CALLAS_PROBE=str(root),
           KWIN_WAYLAND_NO_PERMISSION_CHECKS='1', QT_FORCE_STDERR_LOGGING='1', LC_ALL='C.UTF-8')
for name in ('runtime_dir', 'config_home', 'data_home', 'cache_home', 'state_home'):
    folder = root / name; folder.mkdir(mode=0o700, exist_ok=True); env['XDG_' + name.upper()] = str(folder)
if not isolated:
    raise SystemExit(subprocess.run(['dbus-run-session', '--', sys.executable, __file__, *sys.argv[1:], '--isolated'], env=env).returncode)
env.pop('DISPLAY', None); env['WAYLAND_DISPLAY'] = 'wayland-video'

os.environ.update(env)
spec = importlib.util.spec_from_file_location('extras', Path(__file__).resolve().parents[2] / 'central/callas-extras.py')
extras = importlib.util.module_from_spec(spec); spec.loader.exec_module(extras)
plugin = root / 'data_home/plasma/wallpapers' / extras.VIDEO
shutil.copytree(sys.argv[1], plugin)
if not original and not extras.cover_video(plugin): raise SystemExit('O plugin mudou: a alteração não coube.')
main = plugin / 'contents/ui/main.qml'
main.write_text(main.read_text().replace('    id: main\n', '''    id: main
    Timer { interval: 200; running: true; repeat: true
        onTriggered: console.warn("ESTADO", main.parent.screenGeometry.x, main.playing) }
''', 1))
subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=10', '-t', '5', str(root / 'a.mp4')], check=True)
client = root / 'client.py'
client.write_text('''import sys
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import Qt
app = QApplication([sys.argv[1]]); app.setDesktopFileName(sys.argv[1])
window = QWidget(None, Qt.FramelessWindowHint); window.setWindowTitle(sys.argv[1]); window.show(); app.exec()
''')
log, processes, failures = root / 'log', [], []


def start(*argv):
    processes.append(subprocess.Popen(argv, env=env, stdout=log.open('a'), stderr=subprocess.STDOUT)); return processes[-1]


def place(**windows):
    """Move the windows through a KWin script; None minimizes."""
    script = root / f'mover-{time.monotonic_ns()}.js'
    script.write_text('''const places = %s;
for (const w of workspace.windowList()) if (w.caption in places) { const p = places[w.caption];
  w.minimized = !p; if (p) w.frameGeometry = {x: p[0], y: p[1], width: p[2], height: p[3]}; }''' % json.dumps(windows))
    call = ['gdbus', 'call', '--session', '--dest', 'org.kde.KWin', '--object-path', '/Scripting', '--method']
    subprocess.run([*call, 'org.kde.kwin.Scripting.loadScript', str(script), script.stem], check=True, capture_output=True)
    subprocess.run([*call, 'org.kde.kwin.Scripting.start'], check=True, capture_output=True)


def expect(title, playing, **windows):
    place(**windows); time.sleep(1.5)
    seen = {}
    for line in log.read_text(errors='replace').splitlines():
        if 'ESTADO' in line: x, state = line.split('ESTADO ')[1].split(); seen[int(x)] = state == 'true'
    good = seen == dict(zip((0, 1920), playing))
    print('OK   ' if good else 'FALHA', title, seen, flush=True)
    if not good: failures.append(title)


try:
    start('kwin_wayland', '--virtual', '--output-count', '2', '--width', '1920', '--height', '1080', '--socket', 'wayland-video',
          '--no-lockscreen', '--no-global-shortcuts')
    while not (root / 'runtime_dir/wayland-video').exists(): time.sleep(.1)
    time.sleep(1)
    # The private D-Bus does not know the screen, so it cannot open what plasmashell needs.
    start(next(str(path) for folder in ('/usr/lib', '/usr/libexec') for path in Path(folder).rglob('kactivitymanagerd') if path.is_file()))
    time.sleep(1); start('plasmashell', '--no-respawn')
    video = json.dumps([dict(filename=f'file://{root}/a.mp4', enabled=True, duration=0, customDuration=0, playbackRate=0,
                             alternativePlaybackRate=0, loop=False)])
    for _ in range(40):
        time.sleep(.5)
        try:
            count = extras.plasma('''(function(){var ds=desktops().filter(function(d){return d.screen>=0;});
for(var i=0;i<ds.length&&ds.length==2;++i){ds[i].wallpaperPlugin=%s;ds[i].currentConfigGroup=["Wallpaper",%s,"General"];
ds[i].writeConfig("VideoUrls",%s);ds[i].reloadConfig();}print("CALLAS_OK:"+ds.length);})()'''
                                  % (json.dumps(extras.VIDEO), json.dumps(extras.VIDEO), json.dumps(video)))
            if count == 2: break
        except RuntimeError: pass
    for name in 'ab': start(sys.executable, str(client), name)
    time.sleep(4)
    panel = extras.plasma('print("CALLAS_OK:"+JSON.stringify(panels().map(function(p){return [p.screen,p.location,p.height,p.floating];})))')
    print('Painéis:', panel)
    bottom = 1080 - 60  # Work area of the first screen, above a panel up to 60 px high.
    expect('sem janelas', (True, True), a=None, b=None)
    expect('uma metade', (True, True), a=[0, 0, 960, bottom], b=None)
    expect('lado a lado, acima do painel', (False, True), a=[0, 0, 960, bottom], b=[960, 0, 960, bottom])
    expect('lado a lado, com espaço de 8 px', (False, True), a=[8, 8, 948, bottom - 16], b=[964, 8, 948, bottom - 16])
    expect('uma sobre a outra', (True, True), a=[0, 0, 960, bottom], b=[0, 0, 960, bottom])
    expect('cantos descobertos', (True, True), a=[0, 0, 960, 900], b=[960, 0, 960, bottom])
    expect('uma em cada monitor', (True, True), a=[0, 0, 960, 1080], b=[1920, 0, 960, 1080])
    expect('lado a lado no outro monitor', (True, False), a=[1920, 0, 960, 1080], b=[2880, 0, 960, 1080])
    expect('uma foi minimizada', (True, True), a=[1920, 0, 960, 1080], b=None)
    expect('voltou', (True, False), a=[1920, 0, 960, 1080], b=[2880, 0, 960, 1080])
    expect('uma só, do tamanho da tela', (True, False), a=[1920, 0, 1920, 1080], b=None)
finally:
    for process in reversed(processes): process.terminate()
    errors = [line for line in log.read_text(errors='replace').splitlines() if 'TasksModel.qml' in line]
    if errors: print(*errors[:5], sep='\n'); failures.append('QML')
    if '--log' in sys.argv: print(log.read_text(errors='replace')[-6000:])
raise SystemExit(bool(failures))
