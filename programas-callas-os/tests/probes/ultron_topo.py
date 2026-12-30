"""Opt-in real KWin test: python programas-callas-os/tests/probes/ultron_topo.py

The drawing at the top of the screen must load again after an update changes it, in the same session of KWin.
Private D-Bus and temporary folders; nothing of the live desktop is read or changed. Needs a normal user and Ultron's Python.
"""
import os, subprocess, sys, tempfile, time
from pathlib import Path

if os.geteuid() == 0:
    raise SystemExit('Execute como usuário normal.')
APP = Path(__file__).resolve().parents[2] / 'ultron/app'
root = Path(os.environ.get('CALLAS_PROBE') or tempfile.mkdtemp(prefix='callas-topo-'))
if '--isolated' not in sys.argv:
    env = dict(os.environ, HOME=str(root), CALLAS_PROBE=str(root), LIBGL_ALWAYS_SOFTWARE='1', NO_AT_BRIDGE='1', LC_ALL='C.UTF-8', KWIN_COMPOSE='Q', QT_FORCE_STDERR_LOGGING='1',
               QT_LOGGING_RULES='kwin_scripting.debug=true;qml.debug=true', XDG_SESSION_TYPE='wayland', XDG_CURRENT_DESKTOP='KDE', QT_QUICK_BACKEND='software')
    for name in ('runtime_dir', 'config_home', 'data_home', 'cache_home', 'state_home'):
        folder = root / name; folder.mkdir(mode=0o700, exist_ok=True); env['XDG_' + name.upper()] = str(folder)
    env.pop('DISPLAY', None); env.pop('WAYLAND_DISPLAY', None)
    raise SystemExit(subprocess.run(['dbus-run-session', '--', sys.executable, __file__, '--isolated'], env=env).returncode)
sys.path.insert(0, str(APP))
os.environ['ULTRON_PASTA'] = str(root / 'Ultron')
from callas_ultron import topo

log = (root / 'log').open('w')
kwin = subprocess.Popen(['kwin_wayland', '--virtual', '--width', '1920', '--height', '1080', '--socket', 'wayland-topo', '--no-lockscreen'],
                        env=dict(os.environ, QT_QPA_PLATFORM='offscreen'), stdout=log, stderr=log)
time.sleep(3)
real, good = Path(topo.__file__).with_name('topo.qml').read_bytes(), True


def load(file, name):
    before = (root / 'log').stat().st_size
    for method, words in (('loadDeclarativeScript', (str(file), name)), ('start', ())):
        subprocess.run(['gdbus', 'call', '--session', '--dest', 'org.kde.KWin', '--object-path', '/Scripting', '--method', 'org.kde.kwin.Scripting.' + method, *words], capture_output=True)
        time.sleep(.8)
    subprocess.run(['gdbus', 'call', '--session', '--dest', 'org.kde.KWin', '--object-path', '/Scripting', '--method', 'org.kde.kwin.Scripting.unloadScript', name], capture_output=True)
    return [line for line in (root / 'log').read_text(errors='replace')[before:].splitlines() if 'failed to load' in line or 'mismatch' in line]


def drawing(data):  # o que a versão instalada faz, com o desenho daquela versão
    topo.Path = lambda _: type('File', (), {'with_name': lambda self, name: type('Data', (), {'read_bytes': lambda self: data})()})()
    try:
        return topo.Top.drawing()
    finally:
        topo.Path = Path


same = root / 'velho'; same.mkdir()
(same / 'a.qml').write_bytes(real)
print('mesma pasta, 1:', load(same / 'a.qml', 'v1'))
(same / 'b.qml').write_bytes(real + b'// 2')
print('mesma pasta, 2 (o defeito):', load(same / 'b.qml', 'v2'))
for number in range(3):
    found = load(drawing(real + b'// %d' % number), 'callas-ultron-topo')
    good = good and not found
    print('atualização', number, found or 'carregou')
kwin.kill()
print('FIM', 'tudo certo' if good else 'FALHOU')
raise SystemExit(not good)
