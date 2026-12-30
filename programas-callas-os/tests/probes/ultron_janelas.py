"""Opt-in real KWin test: python programas-callas-os/tests/probes/ultron_janelas.py [folder of the KWin scripts of the Central].

Runs KWin with two virtual screens on a private D-Bus, with temporary HOME and XDG folders, opens synthetic windows and asks
Ultron's own code to move them. Nothing of the live desktop is read or changed. Needs a normal user and Ultron's Python.
"""
import json, os, subprocess, sys, tempfile, threading, time
from pathlib import Path

if os.geteuid() == 0:
    raise SystemExit('Execute como usuário normal.')
APP = Path(__file__).resolve().parents[2] / 'ultron/app'
root = Path(os.environ.get('CALLAS_PROBE') or tempfile.mkdtemp(prefix='callas-janelas-'))
if '--isolated' not in sys.argv:
    env = dict(os.environ, HOME=str(root), CALLAS_PROBE=str(root), LIBGL_ALWAYS_SOFTWARE='1', NO_AT_BRIDGE='1', LC_ALL='C.UTF-8', KWIN_COMPOSE='Q',
               QT_FORCE_STDERR_LOGGING='1', QT_LOGGING_RULES='kwin_scripting.debug=true;js.debug=true',
               XDG_SESSION_TYPE='wayland', XDG_CURRENT_DESKTOP='KDE', QT_QUICK_BACKEND='software', KWIN_WAYLAND_NO_PERMISSION_CHECKS='1')
    for name in ('runtime_dir', 'config_home', 'data_home', 'cache_home', 'state_home'):
        folder = root / name; folder.mkdir(mode=0o700, exist_ok=True); env['XDG_' + name.upper()] = str(folder)
    env.pop('DISPLAY', None); env.pop('WAYLAND_DISPLAY', None)
    raise SystemExit(subprocess.run(['dbus-run-session', '--', sys.executable, __file__, *sys.argv[1:], '--isolated'], env=env).returncode)
sys.path.insert(0, str(APP))
os.environ['ULTRON_PASTA'] = str(root / 'Ultron')
from PySide6.QtCore import QCoreApplication, QObject, Slot, ClassInfo
from PySide6.QtDBus import QDBusConnection
from callas_ultron import audio, janelas

CLIENT = '''import sys
from PySide6.QtWidgets import QApplication, QWidget
app = QApplication([sys.argv[1]]); app.setDesktopFileName(sys.argv[1]); main = QWidget(); main.setWindowTitle(sys.argv[2])
main.resize(700, 500); main.show(); app.exec()'''


@ClassInfo({'D-Bus Interface': 'br.com.callas.ultron'})
class Bus(QObject):
    @Slot(str)
    def janelas(self, text): windows.receive(text)


log = (root / 'log').open('w')
kwin = subprocess.Popen(['kwin_wayland', '--virtual', '--output-count', '2', '--width', '1920', '--height', '1080', '--socket', 'wayland-ultron',
                         '--no-lockscreen', '--no-global-shortcuts'], env=dict(os.environ, QT_QPA_PLATFORM='offscreen'), stdout=log, stderr=log)
clients, failures = [], []
app = QCoreApplication([])
windows = audio.Windows()
janelas.ask = windows.ask
bus = Bus()
print('dbus', QDBusConnection.sessionBus().registerObject('/Ultron', bus, QDBusConnection.RegisterOption.ExportAllSlots),
      QDBusConnection.sessionBus().registerService('br.com.callas.ultron'))


def where(kind):
    time.sleep(.6)
    state = janelas.look()
    item = next((one for one in state['janelas'] if one['classe'] == kind), None)
    if not item: return None
    return [one['nome'] for one in state['monitores']].index(item['monitor']), item['ativa'], item['minimizada'], item['cheia'], int(item['largura'])


def check(title, seen, wanted):
    print('OK   ' if seen == wanted else 'FALHA', title, seen, '' if seen == wanted else f'esperado {wanted}', flush=True)
    if seen != wanted: failures.append(title)


def do(action, program='', monitor=''):
    print('     ', janelas.act({'acao': action, 'programa': program, 'monitor': monitor}), flush=True)


def work():
    try:
        time.sleep(2)
        for name, title in (('discord', 'Discord'), ('brave-origin', 'Notícias')):
            clients.append(subprocess.Popen([sys.executable, '-c', CLIENT, name, title], stdout=log, stderr=log,
                                            env=dict(os.environ, QT_QPA_PLATFORM='wayland', WAYLAND_DISPLAY='wayland-ultron')))
            time.sleep(1.5)
        print(json.dumps(janelas.look(), ensure_ascii=False))
        start = where('brave-origin')[0]
        do('mover para monitor', 'navegador', 'outro'); check('navegador no outro monitor', where('brave-origin')[:2], (1 - start, True))
        do('mover para monitor', 'navegador', 'principal'); check('de volta ao principal', where('brave-origin')[0], 0)
        do('trazer para frente', 'discord'); check('Discord na frente', where('discord')[1], True)
        do('maximizar', 'este'); check('este é o Discord', where('discord')[4] > 1800, True)
        do('mover para monitor', 'este', 'outro'); check('maximizado muda de tela', where('discord')[4] > 1800, True)
        do('restaurar', 'discord'); check('tamanho normal', where('discord')[4], 700)
        do('metade esquerda', 'navegador', 'direita'); check('metade da tela da direita', (where('brave-origin')[0], where('brave-origin')[4]), (1, 960))
        do('tela cheia', 'brave'); check('tela cheia', where('brave-origin')[3], True)
        do('mover para monitor', 'brave', 'esquerda'); check('tela cheia muda de monitor', (where('brave-origin')[0], where('brave-origin')[3]), (0, True))
        do('minimizar', 'brave'); check('minimizado', where('brave-origin')[2], True)
        do('trazer para frente', 'navegador'); check('volta do minimizado', where('brave-origin')[1:3], (True, False))
        before = where('brave-origin')[0], where('discord')[0]
        do('trocar os monitores'); check('tudo trocado', (where('brave-origin')[0], where('discord')[0]), (1 - before[0], 1 - before[1]))
        do('minimizar todas'); check('tudo minimizado', where('discord')[2] and where('brave-origin')[2], True)
        do('fechar', 'navegador'); check('fechado', where('brave-origin'), None)
        do('trazer para frente', 'gimp'); do('listar')
    except Exception as error:
        failures.append(repr(error)); print('FALHA', repr(error))
    app.quit()


threading.Thread(target=work, daemon=True).start()
app.exec()
for process in (*clients, kwin): process.kill()
if failures: print((root / 'log').read_text(errors='replace')[-3000:])
print('FIM', 'FALHAS: ' + ', '.join(failures) if failures else 'tudo certo')
raise SystemExit(bool(failures))
