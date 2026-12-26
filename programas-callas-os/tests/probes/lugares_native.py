"""Opt-in real KWin test: python programas-callas-os/tests/probes/lugares_native.py.

Runs KWin with two virtual screens on a private D-Bus, with temporary HOME and
XDG folders. The programs are synthetic Qt windows: "discord" shows a loading
window, opens with a size of its own and changes it again later, as the real one
does. Nothing of the live desktop is read or changed. This is not a reboot of a
real PC and not the real Discord.
"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path

if sys.argv[1:] != ['--isolated']:
    raise SystemExit(subprocess.run(['dbus-run-session', '--', sys.executable, __file__, '--isolated']).returncode)
if os.geteuid() == 0:
    raise SystemExit('Execute como usuário normal.')
HELPER = Path(__file__).resolve().parents[2] / 'janelas/callas-lugares.py'
root = Path(tempfile.mkdtemp(prefix='callas-lugares-'))
env = dict(os.environ, HOME=str(root), KWIN_COMPOSE='Q', LIBGL_ALWAYS_SOFTWARE='1', NO_AT_BRIDGE='1', XDG_SESSION_TYPE='wayland',
           XDG_CURRENT_DESKTOP='KDE', QT_QPA_PLATFORM='offscreen')
for name in ('runtime_dir', 'config_home', 'data_home', 'cache_home', 'state_home'):
    folder = root / name; folder.mkdir(mode=0o700); env['XDG_' + name.upper()] = str(folder)
env.pop('DISPLAY', None); env.pop('WAYLAND_DISPLAY', None)
(root / 'config_home/kwinrulesrc').write_text(
    '[General]\nOrder=lembrar-discord\n\n[lembrar-discord]\nDescription=Lembrar janela do Discord\nmaximizehoriz=false\n'
    'maximizehorizrule=4\nmaximizevert=false\nmaximizevertrule=4\nposition=890,0\npositionrule=4\nsize=1030,1080\n'
    'sizerule=4\nwmclass=discord\nwmclasscomplete=false\nwmclassmatch=2\n')
client = root / 'client.py'
client.write_text('''import sys
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import Qt, QTimer
name, width, height = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
app = QApplication([]); app.setDesktopFileName(name); app.setQuitOnLastWindowClosed(False)
main = QWidget(None, Qt.FramelessWindowHint); main.resize(width, height); main.setWindowTitle(name)
if name == 'discord':
    main.setMinimumSize(940, 500)
    splash = QWidget(None, Qt.FramelessWindowHint); splash.setFixedSize(300, 350); splash.show()
    def show(): main.show(); splash.close()
    QTimer.singleShot(700, show)
    QTimer.singleShot(1100, lambda: main.resize(width, height))
    QTimer.singleShot(2200, lambda: main.resize(width, height))
else: main.show()
app.exec()
''')
log = (root / 'log').open('w')
kwin, clients = None, []


def start_kwin():
    global kwin
    kwin = subprocess.Popen(['kwin_wayland', '--virtual', '--output-count', '2', '--width', '1920', '--height', '1080',
                             '--socket', 'wayland-lugares', '--xwayland', '--no-lockscreen', '--no-global-shortcuts'], env=env, stdout=log, stderr=log)
    for _ in range(100):
        if (root / 'runtime_dir/wayland-lugares').exists():
            time.sleep(1.5); return
        time.sleep(.1)
    raise RuntimeError('KWin não iniciou')


def launch(name, width, height):
    process = subprocess.Popen([sys.executable, str(client), name, str(width), str(height)], stdout=log, stderr=log,
                               env=dict(env, QT_QPA_PLATFORM='wayland', WAYLAND_DISPLAY='wayland-lugares'))
    clients.append(process); return process


def helper(*arguments):
    result = subprocess.run([sys.executable, str(HELPER), *arguments], env=env, capture_output=True, text=True)
    if result.returncode: raise RuntimeError(result.stderr)
    return result.stdout.strip()


def seen(name):
    return next((w for w in json.loads(helper('--estado'))['windows'] if w['key'] == name), None)


def expect(title, name, output, **rect):
    window = seen(name)
    good = window and window['output'] == output and window['leak'] == 0 and all(window['rect'][k] == v for k, v in rect.items())
    print('OK  ' if good else 'FALHA', title, window and (window['output'], window['rect'], window['max'], window['leak']), flush=True)
    failures.append(title) if not good else None


def stop(*processes):
    for process in processes:
        process.terminate(); process.wait(timeout=10)
        if process in clients: clients.remove(process)


failures = []
try:
    start_kwin()
    discord = launch('discord', 1074, 1080); time.sleep(4)
    before = json.loads(helper('--estado'))
    print('ANTES', before['windows'], [o['name'] for o in before['outputs']], flush=True)
    left, right = (o['name'] for o in sorted(before['outputs'], key=lambda o: o['rect']['x']))
    print(helper('--guardar', 'discord')); time.sleep(1)
    expect('guardar traz a janela de volta para a tela', 'discord', left, x=846, width=1074)
    stop(discord)
    kate = launch('kate', 700, 500); time.sleep(1)
    print(helper('--dividir', json.dumps(dict(output=left, zones=[[0, 0, .5, 1], [.5, 0, .5, 1]], apps=['kate', None], always=True, snap=True))))
    time.sleep(1)
    expect('dividir agora', 'kate', left, x=0, y=0, width=960, height=1080)
    stop(kate)
    # A new session: only what was written to the profile counts.
    stop(kwin); start_kwin()
    kate, discord = launch('kate', 700, 500), launch('discord', 1074, 1080); time.sleep(5)
    expect('discord depois de reiniciar a sessão', 'discord', left, x=846, width=1074)
    expect('kate depois de reiniciar a sessão', 'kate', left, x=0, width=960)
    print(helper('--dividir', json.dumps(dict(output=right, zones=[[0, 0, 2/3, 1], [2/3, 0, 1/3, 1]], apps=['kate', 'discord'], always=True, snap=False))))
    time.sleep(2)
    expect('dois terços', 'kate', right, x=1920, width=1280)
    expect('largura mínima não vaza', 'discord', right, x=2900, width=940)
    stop(kate, discord)
    kate, discord = launch('kate', 700, 500), launch('discord', 1074, 1080); time.sleep(5)
    expect('reabrir na divisão', 'kate', right, x=1920, width=1280)
    expect('reabrir com largura mínima', 'discord', right, x=2900, width=940)
    print(helper('--esquecer', 'kate')); print(helper('--esquecer', 'discord'))
    print(helper('--dividir', json.dumps(dict(output=left, zones=[[0, 0, 1, 1]], apps=[None], always=False, snap=False))))
    if (root / 'data_home/kwin/scripts/callas-janelas').exists() or 'callas-janelasEnabled' in (root / 'config_home/kwinrc').read_text():
        failures.append('sem escolhas, nada deveria restar no KWin')
finally:
    for process in [*clients, kwin]:
        if process and process.poll() is None: process.kill()
    log.close()
    print('ARQUIVOS', root, flush=True)
if failures:
    raise SystemExit('FALHAS: ' + ', '.join(failures))
