"""Opt-in real KWin test: python programas-callas-os/tests/probes/lugares_native.py [--memoria | --formatos | --livre].

With --memoria it checks that each window goes back to where it was left; with --formatos, the shapes given with the mouse; with --livre, free windows.

Runs KWin with two virtual screens on a private D-Bus, with temporary HOME and
XDG folders. The programs are synthetic Qt windows: "discord" shows a loading
window, opens with a size of its own and changes it again later, as the real one
does. The mouse is simulated through the test protocol of KWin. Nothing of the live desktop is read or changed. This is not a reboot of a
real PC and not the real Discord.
"""
import json, os, socket, struct, subprocess, sys, tempfile, time
from pathlib import Path

if os.geteuid() == 0:
    raise SystemExit('Execute como usuário normal.')
HELPER = Path(__file__).resolve().parents[2] / 'janelas/callas-lugares.py'
isolated = '--isolated' in sys.argv
root = Path(os.environ['CALLAS_PROBE'] if isolated else tempfile.mkdtemp(prefix='callas-lugares-'))
env = dict(os.environ, HOME=str(root), QT_FORCE_STDERR_LOGGING='1', QT_LOGGING_RULES='kwin_scripting.debug=true;js.debug=true', KWIN_COMPOSE='Q', LIBGL_ALWAYS_SOFTWARE='1', NO_AT_BRIDGE='1', XDG_SESSION_TYPE='wayland',
           XDG_CURRENT_DESKTOP='KDE', QT_QPA_PLATFORM='offscreen', CALLAS_PROBE=str(root),
           KWIN_WAYLAND_NO_PERMISSION_CHECKS='1')
for name in ('runtime_dir', 'config_home', 'data_home', 'cache_home', 'state_home'):
    folder = root / name; folder.mkdir(mode=0o700, exist_ok=True); env['XDG_' + name.upper()] = str(folder)
if not isolated:
    # D-Bus also starts with the temporary folders: it looks there for the programs that it opens.
    raise SystemExit(subprocess.run(['dbus-run-session', '--', sys.executable, __file__, *sys.argv[1:], '--isolated'], env=env).returncode)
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
    if name == 'loja': main.setMinimumSize(1010, 600)
    main.showMaximized() if name == 'cheio' else main.showFullScreen() if name == 'steam_app_1' else main.show()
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


def check(title, good, *details):
    print('OK  ' if good else 'FALHA', title, *details, flush=True)
    if not good: failures.append(title)


def rects():
    return {w['key']: (w['output'], *w['rect'].values(), w['max']) for w in json.loads(helper('--estado'))['windows']}


def remembered():
    path = root / 'config_home/callas-central/janelas-ultimas.json'
    return path.read_text() if path.exists() else ''


def memory_scenario():
    """Nobody clicks on anything in the Central here: only the mouse moves the windows."""
    start_kwin(); helper('--renovar'); mouse = Mouse()
    launch('central', 800, 600); launch('kate', 700, 500); time.sleep(4)
    first = rects(); print('ABERTAS', first)
    x, y = first['central'][1] + 100, first['central'][2] + 30
    mouse.drag((x, y), (2700, 300)); before = rects(); time.sleep(1)
    check('arrastar grava no disco', '"central"' in remembered(), before['central'])
    close_all(); launch('central', 800, 600); time.sleep(3)
    check('fechar e abrir volta para onde estava', rects()['central'] == before['central'], rects())
    names = [o['name'] for o in sorted(json.loads(helper('--estado'))['outputs'], key=lambda o: o['rect']['x'])]
    close_all(); print(helper('--encaixe', *names)); time.sleep(1)

    # His case: Discord on one screen; the Central and another program side by side on the other one.
    for name in ('discord', 'claude', 'central'): launch(name, 900, 700); time.sleep(3)
    place = lambda name: (lambda r: (r[1] + r[3] // 2, r[2] + r[4] // 2))(rects()[name])
    if place('discord')[0] > 1920: mouse.drag(place('discord'), (300, 500))
    for name, to in (('claude', (2000, 500)), ('central', (3700, 500))):
        if place(name)[0] < 1920: mouse.drag(place(name), to)
    if place('central')[0] < place('claude')[0]: mouse.drag(place('central'), place('claude'))
    time.sleep(1); before = rects(); print('LADO A LADO', before)
    check('as duas dividem a tela', before['central'][0] == before['claude'][0] == names[1] and before['central'][1] == 2880, )
    central = clients[-1]; stop(central); time.sleep(1)
    launch('central', 900, 700); time.sleep(3)
    check('a Central reabre ao lado, no mesmo monitor', rects() == before, rects())

    mouse.drag((2878, 500), (2600, 500)); time.sleep(1.2); before = rects(); saved = remembered()
    check('largura ajustada', before['claude'][3] < 800, before)
    for process in list(clients): stop(process); time.sleep(.4)
    time.sleep(1.5)
    check('desligar fechando tudo não muda o que foi salvo', remembered() == saved)
    stop(kwin); start_kwin()
    for name in ('central', 'discord', 'claude'): launch(name, 900, 700); time.sleep(.5)
    time.sleep(6)
    check('reiniciar, abrindo em outra ordem', rects() == before, rects())

    mouse = Mouse(); mouse.drag(place('central'), place('claude')); time.sleep(.4); before = rects()
    kwin.kill(); kwin.wait()  # As in a power cut: nobody has the time to save anything.
    for process in list(clients): process.kill(); process.wait(); clients.remove(process)
    start_kwin()
    for name in ('claude', 'central', 'discord'): launch(name, 900, 700); time.sleep(.5)
    time.sleep(6)
    check('queda de energia logo depois de arrastar', rects() == before, before, rects())

    # Without the fit: maximized, and two windows of one program.
    close_all(); print(helper('--encaixe')); time.sleep(1)
    launch('kate', 700, 500); time.sleep(3); mouse = Mouse()
    mouse.right_click(*place('kate')); time.sleep(1); before = rects(); close_all()
    launch('kate', 700, 500); time.sleep(3)
    check('maximizada volta maximizada', rects()['kate'] == before['kate'] and before['kate'][5], before, rects())
    close_all()
    launch('duas', 700, 500); launch('duas', 600, 400); time.sleep(4)
    print(helper('--lembrar', 'nao')); check('desligar a memória apaga o registro', not remembered() and not list((root / 'data_home/dbus-1/services').glob('*')))
    print(helper('--lembrar', 'sim')); time.sleep(1.5)
    check('ligar de novo já guarda as abertas', '"duas#2"' in remembered())


def shapes_scenario():
    """The glass, the bar with the formats, and an arrangement that comes back in a new session."""
    start_kwin(); names = [o['name'] for o in sorted(json.loads(helper('--estado'))['outputs'], key=lambda o: o['rect']['x'])]
    print(helper('--encaixe', *names)); mouse = Mouse()
    launch('claude', 900, 700); time.sleep(4)
    side = 0 if rects()['claude'][0] == names[0] else 1920
    at = lambda name: (lambda r: (r[1] + r[3] // 2, r[2] + r[4] // 2))(rects()[name])
    where = lambda name: (lambda r: (r[1] - side, *r[2:5]))(rects()[name])

    def cell(form, number):
        # The same bar that is on the screen: 6 formats of 96x54 in the middle, 30 px from the top.
        columns = [[1, 1], [2], [1, 1, 1], [1, 2], [2, 2], [1, 1, 1]][form]
        column, row, left = 0, number, 960 - (6 * 108 + 12) / 2 + 12 + form * 108
        while row >= columns[column]: row -= columns[column]; column += 1
        return side + left + 96 * (column + .5) / len(columns), 42 + 54 * (row + .5) / columns[column]

    check('sozinha ocupa a tela', where('claude') == (0, 0, 1920, 1080), rects())
    for name, to, expected in (('no meio', (980, 700), (480, 0, 960, 1080)), ('embaixo', (960, 1070), (0, 540, 1920, 540)),
                               ('canto', (1900, 1060), (960, 540, 960, 540)), ('na quina da tela', (1919, 1079), (960, 540, 960, 540)),
                               ('na quina de cima', (1919, 1), (960, 0, 960, 540)), ('de lado', (30, 500), (0, 0, 960, 1080))):
        start = at('claude'); print(start, side); mouse.drag(start if name != 'no meio' else (start[0], 200), (side + to[0], to[1]))
        check('vidro: ' + name, where('claude') == expected, where('claude'))
    launch('brave', 900, 700); time.sleep(3)
    if rects()['brave'][0] != rects()['claude'][0]: mouse.drag(at('brave'), (side + 1500, 500))
    check('a outra ocupa o que sobrou', where('brave') == (960, 0, 960, 1080), where('brave'))
    mouse.drag(at('brave'), (side + 480, 900))
    check('uma em cima da outra em metade da tela', (where('claude'), where('brave')) == ((0, 0, 960, 540), (0, 540, 960, 540)), rects())
    time.sleep(1); before = rects(); close_all(); stop(kwin); start_kwin()
    for name in ('brave', 'claude'): launch(name, 900, 700); time.sleep(.5)
    time.sleep(6); check('volta depois de reiniciar', rects() == before, rects())
    mouse = Mouse(); mouse.drag(at('claude'), cell(4, 3))
    check('barra: quatro partes', where('claude') == (960, 540, 960, 540) and where('brave') == (960, 0, 960, 540), rects())
    mouse.drag(at('brave'), cell(0, 1))
    check('barra: duas lado a lado', where('brave') == (960, 0, 960, 1080) and where('claude') == (0, 0, 960, 1080), rects())
    mouse.drag((side + 958, 500), (side + 700, 500))
    check('puxar a borda ainda ajusta as duas', where('claude')[2] < 720 and where('claude')[2] + where('brave')[2] == 1920, rects())
    mouse.drag(at('brave'), cell(0, 1))
    mouse.drag((side + 300, at('claude')[1] if side else 500), (side + 1700, 1))
    check('solta no topo da tela, fica em cima', where('claude')[1] == 0 and where('claude')[3] == 540 and where('brave')[1] == 540, rects())
    mouse.drag(at('claude'), (at('brave')[0], 1079))
    check('solta no fim da tela, fica embaixo', where('claude')[1] == 540 and where('brave')[1] == 0, rects())
    screen = rects()['claude'][0]
    print(helper('--formato', screen, '4')); time.sleep(2)
    check('formato escolhido na Central', {where(n)[2:] for n in ('claude', 'brave')} == {(960, 540)} and where('claude')[0] == where('brave')[0], rects())
    print(helper('--formato', screen, 'livre')); time.sleep(2)
    check('automático de novo', {where(n) for n in ('claude', 'brave')} == {(0, 0, 960, 1080), (960, 0, 960, 1080)}, rects())
    print(helper('--opcao', 'barra', 'nao')); time.sleep(1)
    mouse.drag(at('brave'), cell(4, 3)); check('barra desligada', where('brave')[3] in (540, 1080) and where('brave')[1] == 0, rects())
    print(helper('--opcao', 'barra', 'sim')); time.sleep(1)
    close_all(); time.sleep(1)
    launch('loja', 1010, 600); time.sleep(2); game = launch('steam_app_1', 1920, 1080); time.sleep(2)
    for name in ('brave', 'claude'): launch(name, 900, 600); time.sleep(1.5)
    if len({rects()[n][0] for n in ('loja', 'steam_app_1', 'brave', 'claude') if n in rects()}) == 1:
        check('janela atrás do jogo não ocupa lugar', where('loja') == (0, 0, 1920, 1080) and {where(n) for n in ('brave', 'claude')} in ({(960, 0, 960, 540), (960, 540, 960, 540)}, {(0, 0, 960, 540), (0, 540, 960, 540)}), rects())
        game.terminate(); time.sleep(2.5)
        check('o jogo fechou e as três se ajustam', sum(where(n)[2] * where(n)[3] for n in ('loja', 'brave', 'claude')) == 1920 * 1080, rects())
    else: check('jogo e janelas no mesmo monitor', False, rects())
    # A mistake in the QML of the bar is silent: KWin only writes it in this log.
    text = (root / 'log').read_text(errors='replace')
    check('a barra foi carregada', 'Component failed to load' not in text and 'qml: ReferenceError' not in text, '')


def free_scenario():
    """Free windows: they stay where they are left, and only go to the parts of KDE or of the bar."""
    start_kwin(); names = [o['name'] for o in sorted(json.loads(helper('--estado'))['outputs'], key=lambda o: o['rect']['x'])]
    helper('--encaixe', *names); print(helper('--modo', 'livre'))
    # What KWin adds and removes during a drag: the bar must come once, and not blink.
    spy = root / 'spy.js'
    spy.write_text("workspace.windowAdded.connect(w=>{if(w.layer===9&&!w.normalWindow||String(w.resourceClass)===''&&w.frameGeometry.height===78)print('BARRA',w.frameGeometry.height);});")
    for method, arguments in (('loadScript', (str(spy), 'spy')), ('start', ())):
        subprocess.run(['gdbus', 'call', '--session', '-d', 'org.kde.KWin', '-o', '/Scripting', '-m', 'org.kde.kwin.Scripting.' + method, *arguments], env=env, capture_output=True)
    mouse = Mouse(); launch('claude', 900, 700); time.sleep(3); launch('brave', 900, 700); time.sleep(3)
    size = lambda name: rects()[name][3:5]
    where = lambda name: (lambda r: (r[1] % 1920, *r[2:5]))(rects()[name])
    title = lambda name: (rects()[name][1] + 60, rects()[name][2] + 12)
    check('abrem do próprio tamanho', size('claude') == size('brave') == (900, 700), rects())
    side = rects()['claude'][1] // 1920 * 1920; other = rects()['brave']
    if other[1] // 1920 * 1920 != side: mouse.drag(title('brave'), (side + 700, 300)); other = rects()['brave']
    mouse.drag(title('claude'), (side + 400, 340)) if where('claude') != where('brave') else mouse.drag(title('brave'), (side + 300, 250))
    top = 'claude' if where('claude')[0] > 300 else 'brave'; under = {'claude': 'brave', 'brave': 'claude'}[top]
    before = rects()[under]
    text = lambda: (root / 'log').read_text(errors='replace').count('BARRA')

    def cell(form, number):
        columns = [[1, 1], [2], [1, 1, 1], [1, 2], [2, 2], [1, 1, 1]][form]
        column, row, left = 0, number, 960 - (6 * 108 + 12) / 2 + 12 + form * 108
        while row >= columns[column]: row -= columns[column]; column += 1
        return side + left + 96 * (column + .5) / len(columns), 42 + 54 * (row + .5) / columns[column]
    # The one dragged last is in front.
    front = max(('claude', 'brave'), key=lambda n: rects()[n][1]); behind = {'claude': 'brave', 'brave': 'claude'}[front]
    still = rects()[behind]; seen = text()
    for to, expected in ((cell(5, 1), (480, 0, 960, 1080)), (cell(4, 3), (960, 540, 960, 540)), (cell(1, 0), (0, 0, 1920, 540)),
                         ((side + 1919 if side else side + 1, 500), None), (cell(3, 0), (0, 0, 960, 1080))):
        r = rects()[front]; mouse.drag((r[1] + r[3] - 60, r[2] + 12), to)
        if expected: check(f'barra {expected}', where(front) == expected, where(front))
        check('a outra não se mexe', rects()[behind] == still, rects())
    check('a barra apareceu uma vez por arraste', text() - seen <= 5, text() - seen)
    r = rects()[front]; mouse.drag((r[1] + r[3] - 60, r[2] + 12), (side + 1000, 300))
    check('fora do formato volta ao tamanho dela', size(front) == (900, 700), where(front))
    last = rects(); time.sleep(1.5); close_all(); launch(front, 900, 700); time.sleep(4)
    check('reabre onde ficou', rects()[front] == last[front], (rects(), last))
    print(helper('--modo', 'kde')); time.sleep(1)
    check('desativado', 'callas-formatos' not in (root / 'config_home/kwinrc').read_text().replace('callas-formatosEnabled=false', ''), '')
    text = (root / 'log').read_text(errors='replace')
    check('a barra foi carregada', 'Component failed to load' not in text and 'TypeError' not in text, '')


def places_scenario():
    start_kwin(); helper('--lembrar', 'nao')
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
    launch('central', 900, 700); time.sleep(1)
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
    mouse.drag((300, 500), (500, 650))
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


try:
    (memory_scenario if '--memoria' in sys.argv else shapes_scenario if '--formatos' in sys.argv else free_scenario if '--livre' in sys.argv else places_scenario)()
finally:
    for process in [*clients, kwin]:
        if process and process.poll() is None: process.kill()
    log.close()
    print('ARQUIVOS', root, flush=True)
if failures:
    raise SystemExit('FALHAS: ' + ', '.join(failures))
