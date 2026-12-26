"""Opt-in real KWin test: python programas-callas-os/tests/probes/lugares_native.py.

Runs KWin with two virtual screens on a private D-Bus, with temporary HOME and
XDG folders. The programs are synthetic Qt windows: "discord" shows a loading
window, opens with a size of its own and changes it again later, as the real one
does. The mouse is simulated through the test protocol of KWin. Nothing of the live desktop is read or changed. This is not a reboot of a
real PC and not the real Discord.
"""
import json, os, socket, struct, subprocess, sys, tempfile, time
from pathlib import Path

if sys.argv[1:] != ['--isolated']:
    raise SystemExit(subprocess.run(['dbus-run-session', '--', sys.executable, __file__, '--isolated']).returncode)
if os.geteuid() == 0:
    raise SystemExit('Execute como usuário normal.')
HELPER = Path(__file__).resolve().parents[2] / 'janelas/callas-lugares.py'
root = Path(tempfile.mkdtemp(prefix='callas-lugares-'))
env = dict(os.environ, HOME=str(root), KWIN_COMPOSE='Q', LIBGL_ALWAYS_SOFTWARE='1', NO_AT_BRIDGE='1', XDG_SESSION_TYPE='wayland',
           XDG_CURRENT_DESKTOP='KDE', QT_QPA_PLATFORM='offscreen',
           KWIN_WAYLAND_NO_PERMISSION_CHECKS='1')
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
app = QApplication([name]); app.setApplicationName(name); app.setDesktopFileName(name); app.setQuitOnLastWindowClosed(False)
main = QWidget(None, Qt.FramelessWindowHint); main.resize(width, height); main.setWindowTitle(name)
if name == 'discord':
    main.setMinimumSize(940, 500)
    splash = QWidget(None, Qt.FramelessWindowHint); splash.setFixedSize(300, 350); splash.show()
    def show(): main.show(); splash.close()
    QTimer.singleShot(700, show)
    QTimer.singleShot(1100, lambda: main.resize(width, height))
    QTimer.singleShot(2200, lambda: main.resize(width, height))
else:
    # Press the window anywhere to drag it, near the right edge to resize it.
    def pressed(event):
        handle = main.windowHandle()
        if event.button() == Qt.RightButton: (main.showNormal if main.isMaximized() else main.showMaximized)()
        elif event.position().x() > main.width() - 20: handle.startSystemResize(Qt.RightEdge)
        else: handle.startSystemMove()
    main.mousePressEvent = pressed
    main.showMaximized() if name == 'cheio' else main.show()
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


def launch(name, width, height, x11=False):
    display = next(iter(sorted(Path('/tmp/.X11-unix').glob('X*'))), None) if x11 else None
    if x11: print('X11', display)
    process = subprocess.Popen([sys.executable, str(client), name, str(width), str(height)], stdout=log, stderr=log,
                               env=dict(env, QT_QPA_PLATFORM='xcb', DISPLAY=':' + display.name[1:]) if display else
                               dict(env, QT_QPA_PLATFORM='wayland', WAYLAND_DISPLAY='wayland-lugares'))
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


class Mouse:
    """The little of the Wayland protocol that moves a simulated mouse."""
    def __init__(self):
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.connect(str(root / 'runtime_dir/wayland-lugares'))
        self.send(1, 1, struct.pack('<I', 2)); self.send(1, 0, struct.pack('<I', 3))  # registry, sync
        data = b''
        while True:
            data += self.socket.recv(65536)
            at, done, found = 0, False, None
            while at + 8 <= len(data):
                target, word = struct.unpack_from('<II', data, at)
                if at + (word >> 16) > len(data): break
                if target == 3: done = True
                if target == 2 and word & 0xffff == 0:
                    name, size = struct.unpack_from('<II', data, at + 8)
                    if data[at + 16:at + 15 + size] == b'org_kde_kwin_fake_input': found = name
                at += word >> 16
            if done: break
        text = b'org_kde_kwin_fake_input\0'
        self.send(2, 0, struct.pack('<II', found, len(text)) + text + struct.pack('<II', 4, 4))
        word = struct.pack('<I', 5) + b'test\0\0\0\0'
        self.send(4, 0, word + word)

    def send(self, target, opcode, body):
        self.socket.sendall(struct.pack('<II', target, (len(body) + 8) << 16 | opcode) + body)

    def to(self, x, y): self.send(4, 9, struct.pack('<ii', int(x * 256), int(y * 256))); time.sleep(.03)
    def button(self, state, code=0x110): self.send(4, 2, struct.pack('<II', code, state)); time.sleep(.15)

    def drag(self, start, end):
        self.to(*start); self.button(1)
        for step in range(1, 13): self.to(*(a + (b - a) * step / 12 for a, b in zip(start, end)))
        time.sleep(.1); self.button(0); time.sleep(1.2)

    def right_click(self, x, y): self.to(x, y); self.button(1, 0x111); self.button(0, 0x111); time.sleep(1.2)


def close_all():
    stop(*list(clients)); time.sleep(.5)


failures = []
try:
    start_kwin()
    discord = launch('discord', 1074, 1080); time.sleep(4)
    before = json.loads(helper('--estado'))
    print('ANTES', before['windows'], [o['name'] for o in before['outputs']], flush=True)
    left, right = (o['name'] for o in sorted(before['outputs'], key=lambda o: o['rect']['x']))
    print(helper('--guardar', 'discord')); time.sleep(1)
    expect('guardar traz a janela de volta para a tela', 'discord', left, x=846, width=1074)
    close_all()
    # A new session: only what was written to the profile counts.
    stop(kwin); start_kwin()
    launch('discord', 1074, 1080); time.sleep(5)
    expect('discord depois de reiniciar a sessão', 'discord', left, x=846, width=1074)

    # What he asked for: Discord in the right half of one screen and everything else fitting around it.
    print(helper('--lugar', 'discord', left, 'direita')); time.sleep(1)
    expect('metade direita', 'discord', left, x=960, width=960)
    central = launch('central', 900, 700); time.sleep(1)
    print(helper('--encaixe', left, right)); time.sleep(1.5)
    where = seen('central')['output']
    print('CENTRAL ABRIU EM', where)
    if where != left:
        expect('sozinha ocupa a tela', 'central', right, x=1920, width=1920, height=1080)
        mouse = Mouse(); mouse.drag((2900, 500), (300, 500))
    else: mouse = Mouse()
    expect('arrastada para a outra tela, encaixa', 'central', left, x=0, y=0, width=960, height=1080)
    expect('e o Discord continua na metade dele', 'discord', left, x=960, width=960)
    mouse.right_click(300, 500)
    print('MAXIMIZADA', seen('central')['max'])
    mouse.right_click(300, 500)
    expect('sair do maximizado encaixa', 'central', left, x=0, width=960)
    mouse.drag((300, 500), (500, 1000))
    expect('solta de qualquer jeito, volta para a parte dela', 'central', left, x=0, y=0, width=960)
    mouse.drag((300, 500), (1500, 500))
    expect('solta em cima da outra, troca', 'central', left, x=960, width=960)
    expect('e a outra vai para o lugar dela', 'discord', left, x=0, width=960)
    mouse.drag((1500, 500), (300, 500))
    expect('troca de volta', 'discord', left, x=960, width=960)
    mouse.drag((955, 500), (760, 500))
    central_now, discord_now = seen('central')['rect'], seen('discord')['rect']
    good = central_now['width'] + discord_now['width'] == 1920 and discord_now['x'] == central_now['width'] and 700 < central_now['width'] < 800
    print('OK  ' if good else 'FALHA', 'puxar a borda ajusta a vizinha', central_now, discord_now); failures.append('borda') if not good else None
    kate = launch('kate', 700, 500, x11=True); time.sleep(3)  # As Steam, through Xwayland.
    if seen('kate')['output'] == right: mouse.drag((2900, 500), (300, 900))
    rects = {name: seen(name)['rect'] for name in ('kate', 'central', 'discord')}
    good = rects['discord']['x'] + rects['discord']['width'] == 1920 and rects['discord']['height'] == 1080 and (
        rects['kate']['height'] == rects['central']['height'] == 540 and rects['kate']['x'] == rects['central']['x'] == 0)
    print('OK  ' if good else 'FALHA', 'terceira divide com a Central', rects); failures.append('três') if not good else None
    stop(kate); time.sleep(1)
    expect('fechar devolve o espaço', 'central', left, x=0, height=1080)
    mouse.to(2900, 500); launch('cheio', 800, 600); time.sleep(1.5)
    if seen('cheio')['output'] == right:
        print('OK   maximizado sozinho fica maximizado' if seen('cheio')['max'] else 'FALHA cheio')
        launch('kate', 700, 500); time.sleep(1.5)
        a, b = seen('cheio'), seen('kate')
        good = not a['max'] and a['output'] == b['output'] and a['rect']['width'] == b['rect']['width'] == 960
        print('OK  ' if good else 'FALHA', 'abrir outra mostra as duas', a['rect'], b['rect']); failures.append('duas') if not good else None
    print(helper('--guardar'))
    print(json.dumps(json.loads(helper('--estado'))['apps']))
    close_all(); stop(kwin); start_kwin()
    launch('discord', 1074, 1080); launch('central', 900, 700); time.sleep(5)
    expect('depois de reiniciar: discord', 'discord', left, x=960, width=960)
    expect('depois de reiniciar: central', 'central', left, x=0, width=960)
    print(helper('--lugar', 'central', '', 'solto')); time.sleep(1)
    expect('solto não ocupa parte', 'discord', left, x=960, width=960)
    print(helper('--encaixe')); print(helper('--lugar', 'discord', '', 'livre'))
    data = json.loads((root / 'config_home/callas-central/janelas.json').read_text())
    for key in list(data['apps']): helper('--lugar', key, '', 'livre')
    if (root / 'data_home/kwin/scripts/callas-janelas').exists() or 'callas-janelasEnabled' in (root / 'config_home/kwinrc').read_text():
        failures.append('sem escolhas, nada deveria restar no KWin')
finally:
    for process in [*clients, kwin]:
        if process and process.poll() is None: process.kill()
    log.close()
    print('ARQUIVOS', root, flush=True)
if failures:
    raise SystemExit('FALHAS: ' + ', '.join(failures))
