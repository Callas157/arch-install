#!/usr/bin/python3
"""KDE updater frontend. All privileged operations stay in existing helpers."""
import base64
import codecs
import difflib
from configparser import ConfigParser, Error as ConfigError
import errno
import fcntl
import hashlib
import html
import importlib.util
import io
import tempfile
import urllib
import http.client
import urllib.request
import json
import math
import os
from pathlib import Path
import pty
import pwd
import random
import re
import shutil
import subprocess
import struct
import sys
import termios
import time
import unicodedata


def ask_password():
    """Small window used by sudo. It loads nothing of the Central, so it opens at once."""
    import signal
    from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout
    # Cancelling the operation closes this window too.
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv[:1])
    app.setStyle('Fusion')
    app.setDesktopFileName('io.github.Callas157.AtualizadorDoSistema.desktop')
    app.setStyleSheet(
        'QDialog { background: #0b0c0e; } QLabel { color: #c1c9d2; font-size: 14px; }'
        'QLabel#title { color: #f1f6ff; font-size: 19px; font-weight: 680; }'
        'QLineEdit { background: #050506; color: #f1f6ff; border: 1px solid #343c44; border-radius: 8px; padding: 9px; font-size: 15px; }'
        'QLineEdit:focus { border-color: #57cff4; }'
        'QPushButton { background: #131a22; color: #f1f6ff; border: 1px solid #343c44; border-radius: 8px; padding: 9px 16px; font-size: 14px; }'
        'QPushButton:hover, QPushButton:focus { border-color: #57cff4; }'
        'QPushButton#primary { background: #57cff4; color: #031419; border-color: #57cff4; font-weight: 650; }')
    window = QDialog()
    window.setWindowTitle('Central Callas OS')
    window.setFixedWidth(400)
    layout = QVBoxLayout(window)
    layout.setContentsMargins(22, 20, 22, 20)
    layout.setSpacing(12)
    layout.addWidget(QLabel('Autorizar operação', objectName='title'))
    text = QLabel('Digite a senha que você usa para entrar no computador.')
    text.setWordWrap(True)
    layout.addWidget(text)
    password = QLineEdit()
    password.setEchoMode(QLineEdit.Password)
    password.setAccessibleName('Senha de administrador')
    layout.addWidget(password)
    row = QHBoxLayout()
    row.addStretch()
    cancel, accept = QPushButton('Cancelar'), QPushButton('Autorizar', objectName='primary')
    accept.setDefault(True)
    cancel.clicked.connect(window.reject)
    accept.clicked.connect(window.accept)
    row.addWidget(cancel)
    row.addWidget(accept)
    layout.addLayout(row)
    password.setFocus()
    if window.exec() != QDialog.Accepted:
        return 1
    sys.stdout.write(password.text() + '\n')
    return 0


if __name__ == '__main__' and sys.argv[1:] == ['--askpass']:
    sys.exit(ask_password())

# Python never keeps the compiled form of the file it is told to run, and compiling this one leaves
# about 16 MB in use until the window closes. Loaded as a module, the compiled copy is reused.
LOAD_COMPILED = '; '.join((
    'import sys', 'sys.argv.pop(0)', "sys.path[0] = sys.argv[0].rpartition('/')[0]",
    'from importlib import util', "spec = util.spec_from_file_location('__main__', sys.argv[0])",
    # The copy goes to the person's cache; the libraries keep using the ones they came with.
    'sys.pycache_prefix = sys.argv.pop(1)', "code = spec.loader.get_code('__main__')", 'sys.pycache_prefix = None',
    'exec(code, vars(util.module_from_spec(spec)))'))


def compiled_folder():
    cache = os.environ.get('XDG_CACHE_HOME', '')
    return (Path(cache) if os.path.isabs(cache) else Path.home() / '.cache') / 'callas-central'


def read_json_file(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def newer_version(published, installed):
    """Compare complete x.y.z versions; anything else never offers an update."""
    values = []
    for text in (published, installed):
        text = text.strip() if isinstance(text, str) else ''
        if not re.fullmatch(r'\d{1,6}\.\d{1,6}\.\d{1,6}', text, re.ASCII):
            return False
        values.append(tuple(map(int, text.split('.'))))
    return values[0] > values[1]


def version_name(version):
    """What people read: since 4.0 the third number only counts the deliveries and stays out of the screen."""
    match = re.fullmatch(r'(\d+\.\d+)\.\d+', version or '', re.ASCII)
    return match[1] if match and int(version.split('.')[0]) >= 4 else version


# On Callas OS the Central belongs to the system. A version that changes only the Central is kept in the
# person's profile instead, so it needs no administrator; the next complete update takes its place.
OS_RELEASE = Path('/etc/callas-os/release.json')
SYSTEM_PROGRAM = Path('/usr/local/lib/callas-update/callas-update-gui.py')


def central_copy():
    data = os.environ.get('XDG_DATA_HOME', '')
    return (Path(data) if os.path.isabs(data) else Path.home() / '.local/share') / 'callas-os/central'


def central_copy_version():
    """Version in the profile, only while it is newer than everything the system has or was receiving."""
    folder = central_copy()
    version = read_json_file(folder / 'versao.json', {}).get('version')
    release = read_json_file(OS_RELEASE, {})
    known = [release[name] for name in ('version', 'target') if release.get(name)]
    ready = known and all(newer_version(version, other) for other in known)
    return version if ready and (folder / SYSTEM_PROGRAM.name).is_file() else None


def installed_program():
    """The Central that has to open: this file, unless the system and the profile have different ones."""
    own, copy = Path(__file__).resolve(), (central_copy() / SYSTEM_PROGRAM.name).resolve()
    # Nothing of the profile ever runs as administrator.
    if os.geteuid() == 0 or own not in (SYSTEM_PROGRAM, copy) or not SYSTEM_PROGRAM.is_file():
        return own
    return copy if central_copy_version() else SYSTEM_PROGRAM


if __name__ == '__main__' and __spec__ is None:
    os.execv(sys.executable, [sys.executable, '-c', LOAD_COMPILED, str(installed_program()),
                              str(compiled_folder()), *sys.argv[1:]])

from shiboken6 import isValid
from PySide6.QtCore import Qt, QObject, Signal, QTimer, QSocketNotifier, QSize, QPointF, QRect, QRectF, QEvent, QDate, QDateTime, QLocale, QFileSystemWatcher, QProcess, QProcessEnvironment, QVariantAnimation, QEasingCurve, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QLinearGradient, QKeySequence, QPalette, QColor, QFont, QFontMetrics, QPixmap, QPainter, QPainterPath, QPen, QBrush, QImage, QRadialGradient, QRegion, QTextCursor
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QAbstractButton, QAbstractScrollArea, QApplication, QWidget, QVBoxLayout, QHBoxLayout, QSlider,
    QGridLayout, QPushButton, QComboBox, QLabel, QProgressBar, QPlainTextEdit, QFrame,
    QLineEdit, QMessageBox, QStyle, QStyleOptionButton, QStylePainter, QDialog, QCheckBox,
    QBoxLayout, QListWidget, QListWidgetItem, QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QScrollArea, QStackedWidget, QToolButton, QButtonGroup, QSizePolicy)

BACKEND = '/usr/local/libexec/put-update'
KERNEL_POLICY = '/usr/local/libexec/callas-kernel-policy'
UNINSTALL_HELPER = PERSONAL_UNINSTALL_HELPER = '/usr/local/libexec/callas-uninstall'
DEFAULTS_HELPER = '/usr/local/libexec/callas-defaults'
WIDGET_HELPER = '/usr/local/libexec/callas-widget'
HD500_HELPER = '/usr/local/libexec/callas-hd500-reparar'
APPEARANCE_HELPER = Path('/usr/local/libexec/callas-appearance')
THEME_CATALOG = Path('/usr/local/share/callas-os/glass/catalog.json')
LOGIN_WALLPAPER = THEME_CATALOG.parent / 'wallpapers/desktop/callas-wallpaper-mountains-moon-dark.png'
GLASS_SDDM = Path('/etc/sddm.conf.d/90-callas-glass.conf')
GLASS_SDDM_AFTER_LEGACY = GLASS_SDDM.with_name('99-callas-os-glass.conf')
# The address of the branch repeats an old answer for 5 minutes; the list git reads does not, and it has no
# limit of 60 queries per hour like the API. The version then comes from the exact commit.
PUBLISHED_REFS = 'https://github.com/Callas157/arch-install.git/info/refs?service=git-upload-pack'
PUBLISHED_VERSION = 'https://raw.githubusercontent.com/Callas157/arch-install/{}/programas-callas-os/atualizador/VERSION'
PUBLISHED_NOTES = 'https://raw.githubusercontent.com/Callas157/arch-install/{}/programas-callas-os/atualizador/CHANGELOG.md'
VERSION_INTERVAL = 60 * 1000
PAUSE_CHOICES = 7, 10, 15, 20, 25, 30
REOPENED_AS = 'CALLAS_CENTRAL_REABERTA'  # How the window was when it reopened after an update.
REOPENED_AT = 'CALLAS_CENTRAL_PAGINA'  # The page the person was in before that update.
PORTABLE = Path(__file__).resolve().with_name('portable.json').is_file()
# Callas OS never asks: callas-security.sh frees the operations of the Central, and a new one needs its rule there.
PASSWORD_NOTE = ' A senha de administrador pode ser pedida.' if PORTABLE else ''
WAITING_TEXT = 'Aguardando autorização…' if PORTABLE else 'Preparando…'
PORTABLE_HELPER = Path(__file__).resolve().with_name('callas-central-portable.py')
_PORTABLE_PLATFORM = None
RESTART_MARK = 'CALLAS_REBOOT_REQUIRED=1'
DEFAULT_ICONS = Path('/usr/local/share/callas-os/default-app-icons.json')
MONITORS_HELPER = '/usr/local/libexec/callas-monitores'
if PORTABLE:
    _APP = Path(__file__).resolve().parent
    APPEARANCE_HELPER = _APP / 'callas-appearance.py'
    THEME_CATALOG = _APP / 'glass/catalog.json'
    LOCK_WALLPAPER = THEME_CATALOG.parent / 'wallpapers/lockscreen/background.jpg'
    DEFAULT_ICONS = _APP / 'default-app-icons.json'
    WIDGET_HELPER = str(_APP / 'callas-widget.py')
    PERSONAL_UNINSTALL_HELPER = str(_APP / 'callas-uninstall.py')
    DEFAULTS_HELPER = UNINSTALL_HELPER = MONITORS_HELPER = str(_APP / 'callas-portable-apps.py')
ID = 'io.github.Callas157.AtualizadorDoSistema'
CRITICAL = ('linux', 'linux-lts', 'linux-zen', 'linux-hardened', 'systemd', 'glibc',
            'nvidia-utils', 'nvidia-open-dkms', 'mesa', 'linux-firmware')
ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)')

# The optional app is a separate download, never part of the OS install stage.
CODEX_REF = 'dd8a541000c3016d2abaff860826371ced19cf7b'
CODEX_SHA256 = '73469e3350e5aec7876ab920b414f203749b9103d29ff63a2c9aa26c0c561f68'
CODEX_URL = ('https://raw.githubusercontent.com/Callas157/arch-install/' + CODEX_REF
             + '/programas-callas-os/codex/codex.tar.gz')
CODEX_OVERLAY_REF = '52b1d65bbbc71dc79cf003a330f1b2701775d481'
CODEX_TARGET_VERSION = '1.4.0'
# Fontes verificadas pelo git blob SHA-1, além do commit HTTPS imutável.
CODEX_OVERLAY = {
    'callas_chat/__init__.py': '96e3ce8d9fefc0cff5d4c6d50910be6302b6ab81',
    'callas_chat/ui.py': '3cec324faeb6ce98f85b9c5420607a614d5b195e',
    'callas_chat/backend.py': '2fa165e8ef10cd9b1afe953df32bf5f80c55cc2c',
    'callas_chat/history.py': '9c5729bb4cc9afc78314dbe00dddbf6853184f45',
    'callas_chat/theme.qss': '4cab54742dd534f75f3c4cf86b1175770d89cf34',
    'LEIA-ME.txt': '9f89eb0bf42a649add27727cf2967739f0fecdfe',
    'installer.py': 'e1bf7e4f12c65e57c72e1c8f4ecee13e8f7adf2b',
}
CODEX_ICON = '<svg\n  width="32"\n  height="32"\n  viewBox="0 0 20 20"\n  fill="none"\n  xmlns="http://www.w3.org/2000/svg"\n>\n  <path\n    d="M13.333 11.418C13.7002 11.418 13.9978 11.7159 13.998 12.083C13.998 12.4503 13.7003 12.748 13.333 12.748H10.833C10.4657 12.748 10.168 12.4503 10.168 12.083C10.1682 11.7159 10.4659 11.418 10.833 11.418H13.333Z"\n    fill="#88caff"\n  />\n  <path\n    d="M6.74121 7.34668C7.0561 7.15796 7.46442 7.26036 7.65332 7.5752L8.90332 9.6582C9.02949 9.86874 9.02961 10.1323 8.90332 10.3428L7.65332 12.4258C7.46441 12.7403 7.05597 12.8427 6.74121 12.6543C6.42637 12.4654 6.32396 12.0561 6.5127 11.7412L7.55664 10L6.5127 8.25879C6.324 7.94395 6.4265 7.53562 6.74121 7.34668Z"\n    fill="#88caff"\n  />\n  <path\n    fill-rule="evenodd"\n    clip-rule="evenodd"\n    d="M9.00195 1.75C10.1157 1.75021 11.1362 2.15467 11.9238 2.82227C12.1849 2.77516 12.455 2.74903 12.7295 2.74902C15.2262 2.74978 17.2507 4.77449 17.251 7.27148C17.2509 7.54581 17.2238 7.81473 17.1768 8.0752C17.8448 8.86317 18.2499 9.88479 18.25 10.999C18.2496 12.9609 16.9996 14.6284 15.2549 15.2549C14.6285 16.9998 12.9608 18.2497 10.999 18.25C9.88486 18.25 8.86411 17.8448 8.07617 17.1768C7.8155 17.2239 7.54592 17.2509 7.27148 17.251C4.77445 17.2507 2.7504 15.2257 2.75 12.7285C2.75003 12.4539 2.77608 12.1848 2.82324 11.9238C2.20237 11.1913 1.80895 10.2574 1.75684 9.23438L1.75 9.00098C1.75022 7.03932 2.99952 5.36992 4.74414 4.74316C5.37104 2.99851 7.04034 1.75002 9.00195 1.75ZM9.00195 3.07812C7.52474 3.07814 6.27967 4.08156 5.91504 5.44531C5.85362 5.67419 5.67418 5.85363 5.44531 5.91504C4.08208 6.27984 3.07836 7.52408 3.07812 9.00098C3.07826 9.88321 3.43594 10.682 4.01465 11.2607C4.1816 11.4283 4.24663 11.6728 4.18555 11.9014C4.11505 12.1653 4.07719 12.4429 4.07715 12.7285C4.07755 14.4925 5.50753 15.9225 7.27148 15.9229C7.55712 15.9228 7.83548 15.886 8.09961 15.8154L8.18652 15.7979C8.38833 15.7722 8.59297 15.8403 8.73926 15.9863C9.31801 16.5649 10.1168 16.9218 10.999 16.9219C12.4759 16.9216 13.7203 15.9183 14.085 14.5547L14.1133 14.4707C14.1918 14.2821 14.3542 14.1386 14.5547 14.085C15.9181 13.7203 16.9225 12.4758 16.9229 10.999C16.9228 10.1168 16.5648 9.31802 15.9863 8.73926C15.819 8.57175 15.7544 8.3274 15.8154 8.09863C15.886 7.83454 15.9238 7.5568 15.9238 7.27148C15.9235 5.50751 14.4924 4.07762 12.7285 4.07715C12.4424 4.0772 12.164 4.11412 11.9004 4.18457C11.672 4.24541 11.4282 4.18048 11.2607 4.01367C10.7183 3.47141 9.98306 3.12271 9.16699 3.08105L9.00195 3.07812Z"\n    fill="#88caff"\n  />\n</svg>\n'

# Official Anthropic app, installed and updated by a script shipped beside this file.
CLAUDE_SCRIPT = Path(__file__).resolve().with_name('instalar-claude.sh')
CLAUDE_PACKAGE = Path('/usr/lib/claude-desktop/claude-desktop')


# Optional extras: Smart Video, clock, Digital Vibrance, official Discord and Rise Mode.
EXTRAS_HELPER = Path(__file__).resolve().with_name('callas-extras.py')
WINDOWS_HELPER = Path(__file__).resolve().with_name('callas-lugares.py')
TRAY_HELPER = Path(__file__).resolve().with_name('callas-bandeja.py')
GAME_ICONS_HELPER = Path(__file__).resolve().with_name('callas-icones-steam.py')
EPIC_HELPER = Path(__file__).resolve().with_name('callas-epic.py')
REMOTE_HELPER = Path(__file__).resolve().with_name('callas-remoto.py')
BROWSER_HELPER = Path('/usr/local/libexec/callas-browser')


def load_tray():
    """Choices about the icon beside the clock; None when the file did not come with this version."""
    if not TRAY_HELPER.is_file():
        return None
    spec = importlib.util.spec_from_file_location('callas_bandeja', TRAY_HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def start_tray(tray):
    """Show the icon; one that is already there follows the installed version instead."""
    command = tray.command()
    QProcess.startDetached(command[0], command[1:])


def announce_version(version, show):
    """Notice of KDE in the corner of the screen, once per version. Finding it on opening the window also counts."""
    tray = load_tray()
    if tray is not None and tray.claim_notice(version) and show:
        command = tray.command()
        QProcess.startDetached(command[0], [*command[1:], '--avisar', version])


def claude_program():
    """Return the Claude row; packages made by third parties can only be opened."""
    folder = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'callas-claude'
    personal = os.access(folder / 'app/claude-desktop', os.X_OK) and os.access(folder / 'abrir', os.X_OK)
    package = not personal and os.access(CLAUDE_PACKAGE, os.X_OK)
    version = ''
    if personal:
        try: version = (folder / 'versao').read_text(encoding='utf-8').strip()
        except (OSError, UnicodeError): pass
    return dict(id='claude', name='claude-desktop', title='Claude Code', icon='claude', source='claude',
                description='Chat e Claude Code no aplicativo oficial da Anthropic', installed=personal or package,
                version=version, managed=not package or Path('/usr/bin/apt-get').is_file(),
                desktop=str(folder / 'abrir' if personal else CLAUDE_PACKAGE) if personal or package else '')


def claude_tasks():
    """Titles of the conversations the Claude application is working on right now.

    Claude Code keeps one small file per open conversation with its state. Only the
    state and the title are used, never the messages.
    """
    def read(path):
        try: data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError): return {}
        return data if isinstance(data, dict) else {}

    settings = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude')
    folder = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'Claude/claude-code-sessions'
    tasks = []
    for path in sorted(settings.glob('sessions/*.json')):
        data = read(path)
        # Claude in a terminal is another program: the update does not close it.
        if data.get('entrypoint') != 'claude-desktop' or data.get('status') in (None, '', 'idle'): continue
        try:
            # A file left behind by a crash may carry the number of an unrelated process.
            started = Path(f"/proc/{int(data['pid'])}/stat").read_text().rpartition(')')[2].split()[19]
        except (OSError, ValueError, KeyError, TypeError, IndexError): continue
        if str(data.get('procStart') or started) != started: continue
        host = str(data.get('hostSessionId') or '')
        found = next(folder.glob(f'*/*/{host}.json'), None) if re.fullmatch(r'[\w-]+', host) else None
        title = read(found).get('title') if found else ''
        tasks.append(' '.join(str(title or 'Conversa sem título').split())[:80])
    return tasks


def claude_busy_text(tasks):
    shown = [f'• {title}' for title in tasks[:5]]
    if len(tasks) > 5: shown.append(f'• e mais {len(tasks) - 5}')
    return ('O Claude está com uma tarefa em andamento em:\n' if len(tasks) == 1 else
            'O Claude está com tarefas em andamento em:\n') + '\n'.join(shown)


def helper_command(helper, *arguments):
    """Portable helpers need the isolated Python that ships PySide6."""
    command = [str(helper), *map(str, arguments)]
    return [sys.executable, *command] if command[0].endswith('.py') else command


def follow_epic():
    """Epic Games opens with the system and stays beside Steam in the tray while it is installed."""
    if EPIC_HELPER.is_file():
        command = helper_command(EPIC_HELPER, '--iniciar')
        QProcess.startDetached(command[0], command[1:])


def with_extras(dialog, callback):
    """Read the optional extras after a catalog query; a failure only hides them."""
    if not EXTRAS_HELPER.is_file():
        callback([]); return
    def loaded(code, output, error):
        try:
            rows = json.loads(output) if code == 0 else []
        except ValueError:
            rows = []
        callback(rows if isinstance(rows, list) else [])
    dialog.run_helper(['--list'], False, loaded, helper=EXTRAS_HELPER,
                      **({'background': True} if isinstance(dialog, NativeAppsDialog) else {}))


def codex_launcher():
    return Path.home() / '.local/bin/callas-chat'


def codex_installed_version():
    """Não substituir instalação personalizada sem versão identificável."""
    data = Path(os.environ.get('XDG_DATA_HOME', str(Path.home()/'.local/share')))
    marker = data/'callas-chat/app/callas_chat/__init__.py'
    try:
        match = re.search(r"__version__\s*=\s*['\"](\d+\.\d+\.\d+)['\"]",
                          marker.read_text(encoding='utf-8'))
        return tuple(int(part) for part in match.group(1).split('.')) if match else None
    except (OSError, ValueError):
        return None


def apply_codex_overlay(staging):
    """Atualizar fontes no pacote antigo assinado usando um snapshot GitHub imutável."""
    root = Path(staging)
    for relative, expected in CODEX_OVERLAY.items():
        url = ('https://raw.githubusercontent.com/Callas157/arch-install/' +
               CODEX_OVERLAY_REF + '/programas-callas-os/codex/' + relative)
        import urllib.request  # Loaded only here: it costs memory in every open window.
        response = urllib.request.urlopen(
            urllib.request.Request(url, headers={'User-Agent': 'CallasOS-Codex'}), timeout=60)
        with response:
            if not response.url.startswith('https://'):
                raise ValueError('Fonte Codex sem HTTPS.')
            content = response.read(256 * 1024 + 1)
        if len(content) > 256 * 1024:
            raise ValueError('Fonte Codex maior que o limite.')
        git_blob = b'blob ' + str(len(content)).encode('ascii') + b'\0' + content
        if hashlib.sha1(git_blob).hexdigest() != expected:
            raise ValueError('Verificação de integridade do Codex 1.4.0 falhou: ' + relative)
        target = root/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            raise ValueError('Destino simbólico recusado: ' + relative)
        target.write_bytes(content)


def install_codex(*, app_only=False):
    if os.geteuid() == 0: raise ValueError('Instale Codex no seu usuário normal, sem sudo.')
    print('==> Baixando Codex do GitHub…', flush=True)
    import tarfile
    import urllib.request
    request = urllib.request.Request(CODEX_URL, headers={'User-Agent': 'CallasOS-Codex'})
    with urllib.request.urlopen(request, timeout=60) as response:
        if not response.url.startswith('https://'): raise ValueError('Download sem HTTPS recusado.')
        data = response.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024: raise ValueError('Pacote excedeu o tamanho permitido.')
    if hashlib.sha256(data).hexdigest() != CODEX_SHA256:
        raise ValueError('O pacote Codex não corresponde à versão publicada. Tente novamente após atualizar a Central.')
    print('==> Integridade confirmada. Preparando instalação no seu perfil…', flush=True)
    with tempfile.TemporaryDirectory(prefix='callas-codex-') as folder:
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as archive:
            members = archive.getmembers()
            if (sum(m.size for m in members) > 16 * 1024 * 1024 or len(members) > 100
                    or any(not m.isfile() or Path(m.name).is_absolute() or '..' in Path(m.name).parts for m in members)):
                raise ValueError('Conteúdo inválido no pacote Codex.')
            archive.extractall(folder, members=members, filter='data')
        apply_codex_overlay(folder)
        if app_only and codex_running_for_user():
            print('Codex aberto durante o download: aplicação adiada sem tocar no cliente atual.', flush=True)
            return False
        env = os.environ.copy()
        env.pop('CALLAS_KERNEL_UPDATE_CONTEXT', None)
        command = ['/usr/bin/python3', '-u', str(Path(folder)/'installer.py')]
        if app_only:
            # Dependências e Whisper já existem: trocar somente os arquivos do cliente.
            command.append('--somente-aplicativo')
        subprocess.run(command, check=True, env=env)
    print('==> Codex instalado! Abra pelo menu KDE ou pelo botão Codex da Central.', flush=True)
    return True


def codex_running_for_user():
    """Não substituir o pacote de uma sessão Codex/IA Studio ainda em execução."""
    uid = os.getuid()
    for process in Path('/proc').iterdir():
        if not process.name.isdecimal() or int(process.name) == os.getpid():
            continue
        try:
            if process.stat().st_uid != uid:
                continue
            arguments = (process/'cmdline').read_bytes().split(bytes([0]))
            if b'-m' in arguments:
                index = arguments.index(b'-m')
                if index + 1 < len(arguments) and arguments[index + 1] == b'callas_chat':
                    return True
        except (OSError, ValueError):
            continue
    return False


def auto_update_installed_codex():
    """Somente atualizações opcionais, sem instalar o Codex em perfis novos."""
    if os.geteuid() == 0:
        raise ValueError('A atualização do Codex precisa executar como usuário normal.')
    launcher = codex_launcher()
    if not launcher.is_file() or not os.access(launcher, os.X_OK):
        print('Codex não instalado; download opcional ignorado.', flush=True)
        return 0
    current = codex_installed_version()
    if current is None:
        print('Codex personalizado ou sem versão identificável; preservado.', flush=True)
        return 0
    target = tuple(int(value) for value in CODEX_TARGET_VERSION.split('.'))
    if current >= target:
        print('Codex já atualizado; nenhum arquivo alterado.', flush=True)
        return 0
    if codex_running_for_user():
        print('Codex aberto: atualização adiada para o próximo Callas OS Update, sem interromper a conversa.', flush=True)
        return 0
    print('Codex instalado e desatualizado: aplicando atualização segura para ' + CODEX_TARGET_VERSION, flush=True)
    if not install_codex(app_only=True):
        return 0  # A conversa foi aberta enquanto a atualização era baixada.
    final = codex_installed_version()
    if final != target:
        raise ValueError('Versão final do Codex não corresponde à atualização esperada.')
    print('Codex atualizado automaticamente; conversas e autenticação preservadas.', flush=True)
    return 0


# What the system never runs as administrator. Any other file of a version is installed by Callas OS Update.
CENTRAL_FILES = ('programas-callas-os/atualizador/callas-update-gui.py',
                 'programas-callas-os/janelas/callas-lugares.py', 'programas-callas-os/central/callas-bandeja.py',
                 'programas-callas-os/atualizador/CHANGELOG.md')
CENTRAL_VERSION = 'programas-callas-os/atualizador/VERSION'
CENTRAL_REPOSITORY = 'https://github.com/Callas157/arch-install.git'
CENTRAL_RAW = 'https://raw.githubusercontent.com/Callas157/arch-install/{}/{}'
RELEASE_HELPER = Path('/usr/local/libexec/callas-release')
RELEASE_KEYRING = Path('/etc/callas-os/release-keyring.gpg')
NEEDS_SYSTEM = 3


def system_files():
    """Files that a version delivers to the system, from the list of the installed updater."""
    from importlib.machinery import SourceFileLoader
    sys.dont_write_bytecode = True
    loader = SourceFileLoader('callas_release', str(RELEASE_HELPER))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return set(module.FILES)


def download_central(commit, expected):
    """{path: data} of the files, telling how much arrived and how fast; {} when this way does not work.

    Each file has to be exactly the one of the commit that git already verified: expected is {path: blob id}."""
    def ask(name, method):
        return urllib.request.urlopen(urllib.request.Request(
            CENTRAL_RAW.format(commit, name), method=method,
            headers={'User-Agent': 'CallasOS-Updater', 'Accept-Encoding': 'identity'}), timeout=30)
    try:
        total = 0
        for name in expected:
            with ask(name, 'HEAD') as answer:
                total += int(answer.headers['Content-Length'])
        files, done, start = {}, 0, time.monotonic()
        for name, blob in expected.items():
            data = bytearray()
            with ask(name, 'GET') as answer:
                while part := answer.read(16384):
                    data += part; done += len(part)
                    if len(data) > 8 * 1024**2: return {}
                    if os.environ.get('CALLAS_PROGRESS') == '1':
                        speed = int(done / max(.2, time.monotonic() - start))
                        print(f'CALLAS_DOWNLOAD {done} {total} {speed}', flush=True)
            if hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest() != blob: return {}
            files[name] = bytes(data)
        return files
    except (OSError, ValueError, TypeError, http.client.HTTPException):
        return {}


def update_central():
    """Install a version that changes only the Central, without administrator; NEEDS_SYSTEM for any other."""
    if PORTABLE or os.geteuid() == 0:
        raise ValueError('Uso interno da Central no Callas OS.')
    release = read_json_file(OS_RELEASE, {})
    base = release.get('release')
    # A signed delivery, an update that stopped halfway and an unknown origin are for the complete update.
    if (release.get('status') != 'complete' or not re.fullmatch('[0-9a-f]{40}', str(base)) or os.path.lexists(RELEASE_KEYRING)
            or not RELEASE_HELPER.is_file() or not shutil.which('git')):
        return NEEDS_SYSTEM
    print('==> Verificando o que mudou nesta versão…', flush=True)
    with tempfile.TemporaryDirectory(prefix='callas-central-') as folder:
        environment = {name: value for name, value in os.environ.items() if not name.startswith('GIT_')}
        environment.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null', GIT_TERMINAL_PROMPT='0')

        def git(*arguments):
            return subprocess.run(['git', '-C', folder, *arguments], env=environment, check=True, timeout=120,
                                  stdin=subprocess.DEVNULL, capture_output=True).stdout
        git('init', '-q')
        git('remote', 'add', 'origin', CENTRAL_REPOSITORY)
        git('fetch', '-q', '--depth=1', '--filter=blob:none', 'origin', 'refs/heads/main')
        commit = git('rev-parse', 'FETCH_HEAD').decode().strip()
        git('fetch', '-q', '--depth=1', '--filter=blob:none', 'origin', base)
        changed = git('diff-tree', '-r', '-z', '--name-only', '--no-renames', base, commit).decode().split('\0')
        delivered = system_files() - {*CENTRAL_FILES, CENTRAL_VERSION}
        if any(name in delivered or (name.startswith('assets/') and not name.startswith('assets/readme/')
                                       and not name.endswith('.md')) for name in changed):
            print('Esta versão também muda partes do sistema.', flush=True)
            return NEEDS_SYSTEM
        version = git('show', f'{commit}:{CENTRAL_VERSION}').decode().strip()
        if not newer_version(version, installed_version()):
            print('A Central já está na versão mais nova.', flush=True)
            return 0
        print('==> Baixando a Central…', flush=True)
        found = {}
        if CENTRAL_REPOSITORY.startswith('https://github.com/'):
            listed = git('ls-tree', '-z', commit, '--', *CENTRAL_FILES).decode().split('\0')
            found = download_central(commit, {name: entry.split()[2] for entry, _, name in
                                              (line.partition('\t') for line in listed if line)})
        files = {Path(name).name: found[name] if name in found else git('show', f'{commit}:{name}') for name in CENTRAL_FILES}
    for name, data in files.items():
        if name.endswith('.py'):
            compile(data, name, 'exec')
    target = central_copy()
    new, old = target.with_name('central.nova'), target.with_name('central.anterior')
    for leftover in (new, old):
        shutil.rmtree(leftover, ignore_errors=True)
    new.mkdir(parents=True)
    for name, data in files.items():
        (new / name).write_bytes(data)
        (new / name).chmod(0o755 if name.endswith('.py') else 0o644)
    # The rest did not change. What asks for the password stays in the file that only the system can write.
    for path in SYSTEM_PROGRAM.parent.iterdir():
        if path.is_file() and path.name not in files:
            (new / path.name).symlink_to(path)
    (new / 'versao.json').write_text(json.dumps({'version': version, 'commit': commit}) + '\n', encoding='utf-8')
    if target.exists():
        target.rename(old)
    new.rename(target)
    shutil.rmtree(old, ignore_errors=True)
    # The history reads the version from this line, as in the other distributions.
    print(f'Central Callas OS {version} instalada para Callas OS.', flush=True)
    return 0


def update_alone():
    """The automatic update with the window closed, asked by the icon beside the clock. It never asks for a password."""
    tray = load_tray()
    if tray is None or os.geteuid() == 0:
        return NEEDS_SYSTEM
    lock = open(tray.UPDATE_LOCK, 'a')
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError: return tray.BUSY
    if (tray.held(tray.WINDOW_LOCK) or not tray.automatic() or tray.paused_until()
            or tray.held(tray.SYSTEM_LOCK)):
        return tray.BUSY
    # One that stopped halfway, by a shutdown for example, is resumed by the complete update.
    resuming = unfinished_update()
    before, action = installed_version(), 'callas' if resuming else 'central'
    environment = {**os.environ, 'PYTHONUNBUFFERED': '1', 'TERM': 'dumb'}

    def run(command):
        return subprocess.run(command, env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, check=False)
    system = lambda: run(['/usr/bin/sudo', '-n', '--', *action_command('callas')])
    result = system() if resuming else run(action_command(action))
    if action == 'central' and result.returncode == NEEDS_SYSTEM and not PORTABLE:
        action, result = 'callas', system()
    code, after = result.returncode, installed_version()
    if code == 0 and unfinished_update():
        code = 1
    elif code == 0 and not resuming and not newer_version(after, before):
        code = tray.BUSY  # The published one was already here.
    if action == 'central' and code != tray.BUSY:  # Callas OS Update leaves its own record.
        summary = 'Central atualizada sozinha, em segundo plano.' if code == 0 else 'A atualização automática não terminou.'
        write_log(operation_record(OPERATIONS[action][0], code, summary, before=before)
                  + result.stdout.decode(errors='replace'), 'Central' if PORTABLE else 'Callas OS Update')
    if code == 0 and not newer_version(after, before):
        tray.tell_window('updated')  # Resumed, and already in the version of before: there is nothing new to tell.
    elif code == 0:
        tray.mark_updated(before, after)
        # A window opened meanwhile is still the old one, and so is the icon.
        tray.tell_window('updated')
        for arguments in ((), ('--atualizada', before, after)):
            subprocess.Popen([*tray.command(), *arguments], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    return code


def package_state():
    if PORTABLE:
        if portable_platform().get('manager') != 'pacman':
            return None
    result = subprocess.run(['/usr/bin/pacman', '-Q', *CRITICAL], capture_output=True,
                            text=True, timeout=15)
    if result.returncode not in (0, 1):
        raise RuntimeError('Não consegui consultar os componentes do sistema.')
    return {line.split()[0]: line.split()[1] for line in result.stdout.splitlines() if len(line.split()) == 2}

def reboot_needed(before, after, marker=False):
    return marker or (before is not None and after is not None and before != after)

def reboot_reason(before, after):
    """Why the restart is offered on Callas OS, in words a person understands."""
    if before is None or after is None:
        return 'Reinicie quando puder, para que tudo o que mudou passe a valer.'
    changed = [name for name in CRITICAL if before.get(name) != after.get(name)]
    if changed:
        return 'O reinício é necessário para usar as versões novas de: ' + ', '.join(changed) + '.'
    return ('Kernel e drivers não mudaram. O reinício só faz valer o que é lido ao ligar o computador, '
            'e pode ficar para depois.')

def program_stamp():
    """Identify the installed Central, to know whether an update replaced the one that is open.

    Only what the open window has loaded counts: an update of another program never restarts the Central."""
    program = installed_program()
    try:
        digest = hashlib.sha256(program.read_bytes())
    except OSError:
        return None
    for name in ('callas-lugares.py', 'callas-bandeja.py'):
        try: digest.update(program.with_name(name).read_bytes())
        except OSError: pass
    return digest.digest()

def progress_state(text):
    """Only use real percentages; activities without totals remain animated."""
    lower = text.casefold()
    stage = None
    if any(s in lower for s in ('baixando', 'downloading', 'retrieving packages', 'download')):
        stage = 'Baixando atualizações'
    if any(s in lower for s in ('instalando', 'installing', 'upgrading', 'atualizando', 'reinstalling')):
        stage = 'Instalando atualizações'
    if any(s in lower for s in ('verificando', 'checking', 'validando', 'integrity')):
        stage = 'Verificando arquivos e sistema'
    if '==>' in text:
        stage = text.split('==>', 1)[1].strip()
    percentages = re.findall(r'(?<!\d)(100|[1-9]?\d)%', text)
    return stage, int(percentages[-1]) if percentages else None

def amount(number, unit):
    """Bytes in '1,5 GiB', '133 KiB' or '35.3 MB', in the language of the program that printed it."""
    if ',' in number and '.' in number:
        number = number.replace(min(',.', key=number.rfind), '')
    base = 1024 if 'i' in unit else 1000
    return float(number.replace(',', '.')) * base ** ('BKMGT'.find(unit[:1].upper()) if unit[:1] in 'BkKMGT' else 0)


def size_label(value):
    if value >= 999.5e6: return f'{value / 1e9:.1f} GB'.replace('.', ',')
    if 0 < value < 999.5e3: return f'{value / 1e3:.0f} KB'
    return f'{value / 1e6:.1f} MB'.replace('.', ',') if 0 < value < 9.95e6 else f'{value / 1e6:.0f} MB'


def speed_label(value):
    if 0 < value < 99.5e3: return f'{value / 1e3:.0f} KB/s'
    return f'{value / 1e6:.0f} MB/s' if value >= 9.95e6 else f'{value / 1e6:.1f} MB/s'.replace('.', ',')


def time_label(seconds):
    return (f'{seconds / 3600:.1f} h'.replace('.', ',') if seconds >= 5400 else f'{seconds / 60:.0f} min' if seconds >= 90 else
            f'{max(1, round(seconds))} s')


def network_received(root=Path('/sys/class/net')):
    """Bytes the whole computer has received. Real cards only: a VPN or a virtual machine would count twice."""
    total = 0
    for card in root.glob('*/device'):
        try: total += int((card.parent / 'statistics/rx_bytes').read_text())
        except (OSError, ValueError): continue
    return total


NUMBER, UNIT = r'(\d[\d.,]*)', r'((?:[kKMGT]i?)?B|bytes)'
DOWNLOAD_TOLD = re.compile(r'CALLAS_DOWNLOAD (\d+) (\d+) (\d+)$')  # From the helpers of the Central: done, total and speed.
PACMAN_BAR = re.compile(rf'\s*(.+?)\s+{NUMBER}\s+{UNIT}\s+{NUMBER}\s+{UNIT}/s\s+\S+\s+\[[^]]*\]\s+(\d+)%')
ANY_BAR = re.compile(r'\[[-#=>oC .]{5,}\]\s*(\d+)%\s*$')
FLATPAK_ROW = re.compile(rf'\s*(\d+)\.\s.*\s{NUMBER}[\s?]{UNIT}(?:\s*\(.*\))?\s*$')
FLATPAK_BAR = re.compile(r'\S+(?: (\d+)/(\d+))?(?:…|\?|\.\.\.)\s.*?(\d+)%')
SPEED = re.compile(rf'{NUMBER}[\s?]?{UNIT}/s')
DOWNLOAD_SIZE = re.compile(rf'(?:Total Download Size|Tamanho total (?:de|do) download|Total download size|Need to download|Need to get|'
                           rf'É preciso (?:baixar|obter))\s*:?\s*{NUMBER}\s*{UNIT}?', re.IGNORECASE)
PACKAGE_STEP = re.compile(r'\(\s*(\d+)/(\d+)\)\s')


# What the two updates of the Central print, in the order they print it, and how far each line is from the start.
CENTRAL_STEPS = ((r'Verificando (?:o que mudou|a versão publicada)', 3), (r'Baixando a Central', 10),
                 (r'Central Callas OS \S+ instalada para', 97))
CALLAS_STEPS = ((r'Completando arquivos', 8), (r'Verificando etapas alteradas', 12),
                *((rf'(?:Etapa|etapa alterada:) {phase}\b', value) for phase, value in (
                    ('appearance', 16), ('storage', 22), ('security', 28), ('apps', 46), ('desktop', 58), ('tools', 62),
                    ('boot', 68), ('flatpaks', 76), ('browser', 82), ('session', 88))),
                (r'Verificação de kernel/boot:', 92), (r'Configurações atualizadas:', 97))


# The steps of the update, as a person says them.
STEP_NAMES = {'appearance': 'a aparência', 'storage': 'o armazenamento', 'security': 'a segurança', 'apps': 'os programas',
              'desktop': 'a área de trabalho', 'tools': 'as ferramentas', 'boot': 'a inicialização', 'flatpaks': 'os programas Flatpak',
              'browser': 'o navegador', 'session': 'a sessão'}


def step_words(line):
    found = re.match(r'(Aplicando etapa alterada:|Etapa) (\w+)', line)
    if not found or found[2] not in STEP_NAMES: return line
    return f"{'Já aplicado:' if found[1] == 'Etapa' else 'Aplicando'} {STEP_NAMES[found[2]]}"


class Progress:
    """How far an operation is, from what the program prints and, when it says nothing, from the network."""
    POINTS = 60  # One reading per second in the small graph.

    def __init__(self):
        self.stage = ''
        self.speed = self.peak = 0
        self.speeds = []
        self.told = -10.0  # When the program itself last said the speed.
        self.network = self.moment = None
        self.package_line = ''
        self.steps = ()  # Set for an update of the Central: then the percent is of the whole update.
        self.floor, self.ceiling, self.kept, self.received = 0, 100, 0, 0
        self.next_stage()

    def follow_steps(self, steps, start=0):
        self.steps, self.floor, self.kept, self.percent = steps, start, start, start
        self.ceiling = self.step_after(start)
        self.downloading = True

    def step_after(self, value):
        return min((step for _pattern, step in self.steps if step > value), default=100)

    def whole(self):
        """Put the percent of the step inside the percent of the update, which never goes back."""
        target = self.floor
        if self.percent is not None and self.percent != self.kept:
            target += max(0, self.ceiling - 1 - self.floor) * self.percent // 100
        self.kept = self.percent = max(self.kept, target)

    def complete(self):
        self.kept = self.percent = 100
        self.speed = 0
        if self.total: self.done = self.total

    def next_stage(self):
        self.percent, self.done, self.total, self.about = None, 0, 0, False
        self.downloading, self.parts, self.counting = False, {}, False

    def say(self, speed):
        self.told, self.speed = time.monotonic(), speed
        self.peak = max(self.peak, speed)

    def line(self, text):
        """True for what only moves a bar, which the saved text does not need."""
        moving = self.read_line(text)
        if self.steps:
            for pattern, value in self.steps:
                if value > self.floor and re.search(pattern, text):
                    self.floor, self.ceiling, self.percent = value, self.step_after(value), None
            self.whole()
        return moving

    def read_line(self, text):
        found = DOWNLOAD_TOLD.match(text)
        if found:
            self.done, self.total, speed = map(int, found.groups())
            self.percent = min(100, self.done * 100 // self.total) if self.total else None
            self.downloading, self.about = True, False
            self.say(speed)
            return True
        found = PACMAN_BAR.match(text)
        if found:
            name, number, unit, speed, speed_unit, percent = found.groups()
            whole = name.startswith('Total (')
            self.counting = self.counting or whole
            if whole or not self.counting:
                # Without the size of everything, each file is told by itself.
                self.done, self.percent, self.downloading, self.about = amount(number, unit), int(percent), True, False
                if self.total: self.percent = min(100, int(self.done * 100 / self.total))
                self.say(amount(speed, speed_unit))
            return True
        found = ANY_BAR.search(text)
        if found:
            step = PACKAGE_STEP.match(text)
            if step: self.package(step)
            self.stage = progress_state(text)[0] or self.stage
            # One line for each package stays: the history says from it what changed.
            again, self.package_line = text == self.package_line, text
            return not step or found[1] != '100' or again
        found = FLATPAK_BAR.match(text)
        if found:
            part, parts, percent = (int(value) if value else 1 for value in found.groups())
            sizes = [self.parts.get(number, 0) for number in range(1, parts + 1)]
            self.downloading = True
            if sum(sizes):
                self.total, self.about = sum(sizes), True  # Flatpak says up to how much it will download.
                self.done = sum(sizes[:part - 1]) + sizes[part - 1] * percent / 100
                self.percent = int(self.done * 100 / self.total)
            else:
                self.percent = int(((part - 1) * 100 + percent) / parts)
            speed = SPEED.search(text)
            if speed: self.say(amount(*speed.groups()))
            return True
        found = FLATPAK_ROW.match(text)
        if found:
            if found[1] == '1': self.parts = {}
            self.parts[int(found[1])] = amount(found[2], found[3])
            return False
        found = DOWNLOAD_SIZE.search(text)
        if found:
            self.next_stage()
            self.total, self.downloading = amount(found[1], found[2] or 'B'), True
            self.about = True  # Until the program says how much arrived, the network of the computer does.
            return False
        step = PACKAGE_STEP.match(text)
        if step:
            self.package(step)
        stage, percent = progress_state(text)
        if '==>' in text:
            self.next_stage()
            self.downloading = bool(re.search('baixando|download', text, re.IGNORECASE))
        elif percent is not None and not self.total:
            self.percent = percent
        if stage: self.stage = stage
        speed = SPEED.search(text)
        if speed and percent is not None: self.say(amount(*speed.groups()))
        return False

    def package(self, step):
        """'(3/12) installing': the download is over, and this is how many packages are ready."""
        self.next_stage()
        self.percent = min(100, int(int(step[1]) * 100 / max(1, int(step[2]))))

    def tick(self):
        """Once a second, while the operation runs."""
        now = time.monotonic()
        if self.moment is not None and now - self.moment < .9: return
        received = network_received()
        if self.moment is not None:
            arrived = max(0, received - self.network)
            if now - self.told > 3:
                self.speed = arrived / (now - self.moment) if self.downloading or self.steps else 0
                if self.speed < 1e5: self.speed = 0  # What any idle computer receives.
                if self.speed and self.steps: self.received += arrived
                self.peak = max(self.peak, self.speed)
                if self.about and self.total and not self.parts:
                    self.done = min(self.total * .99, self.done + arrived)
                    self.percent = int(self.done * 100 / self.total)
            self.speeds = [*self.speeds, self.speed][-self.POINTS:]
            if self.steps:
                self.whole()
                # A step that says nothing still moves, without reaching the next one.
                if self.percent < self.ceiling - 1: self.kept = self.percent = self.percent + 1
        self.moment, self.network = now, received

    @property
    def whole_network(self):
        """The speed is of everything the computer is downloading, not only of this."""
        return self.speed > 0 and time.monotonic() - self.told > 3

    def remaining(self):
        recent = [speed for speed in self.speeds[-8:] if speed]
        if not self.total or not recent or self.done >= self.total: return None
        return (self.total - self.done) * len(recent) / sum(recent)

    def words(self):
        """The same in one line: '45% · 3,2 GB de 8,1 GB · 85 MB/s · falta 1 min'."""
        left = self.remaining()
        return ' · '.join(filter(None, (
            f'{self.percent}%' if self.percent is not None else '',
            f"{size_label(self.done)} de {'até ' if self.parts else ''}{size_label(self.total)}" if self.total else '',
            speed_label(self.speed) if self.speed else '',
            f'falta {time_label(left)}' if left and self.speed else '')))


class OutputReader:
    """Splits what a program prints: the bars move the progress, the rest is kept as text."""
    def __init__(self, progress):
        self.progress, self.pending, self.last = progress, '', ''

    def feed(self, text):
        self.pending += ANSI.sub('', text)
        kept = []
        while True:
            end = re.search(r'\r\n|\n|\r(?!$)', self.pending)
            if not end: break
            line, self.pending = self.pending[:end.start()], self.pending[end.end():]
            moving = self.progress.line(line)
            if moving or end[0] == '\r': continue  # The next text is written over this one.
            if line.strip(): self.last = line.strip()
            kept.append(line + '\n')
        return ''.join(kept)

    def rest(self):
        """What was left without the end of the line, when the program closes."""
        text, self.pending = self.pending, ''
        return '' if not text.strip() or self.progress.line(text) else text


def running_downloads(place=None):
    """What other programs of Callas, like Ultron, are downloading by themselves: [(key, data)]."""
    place = place or Path(os.environ.get('XDG_RUNTIME_DIR', '/run/user/' + str(os.getuid()))) / 'callas-downloads'
    found = []
    for path in sorted(place.glob('*.json')):
        data = read_json_file(path, None)
        try:
            data = {'title': str(data['title']), 'text': str(data['text']), 'lines': [str(line) for line in data['lines']],
                    **{name: float(data[name]) for name in ('done', 'total', 'speed', 'peak', 'updated', 'pid')}}
            # Closed in the middle, the program leaves the file behind.
            os.kill(int(data['pid']), 0)
        except (TypeError, KeyError, ValueError, OSError):
            continue
        if time.time() - data['updated'] < 120: found.append((path.stem, data))
    return found


GRAPHICS_PROFILES = {
    'radv': ('RADV · Vulkan AMD', 'vulkan-radeon'),
    'anv': ('ANV · Vulkan Intel', 'vulkan-intel'),
    'lavapipe': ('Lavapipe · Vulkan por software (CPU)', 'vulkan-swrast'),
}


def graphics_vendors(pci=Path('/sys/bus/pci/devices')):
    vendors = {'0x1002': 'AMD', '0x8086': 'Intel', '0x10de': 'NVIDIA'}
    detected = set()
    for device in pci.glob('*'):
        try:
            if (device / 'class').read_text().strip().startswith('0x03'):
                vendor = vendors.get((device / 'vendor').read_text().strip())
                if vendor:
                    detected.add(vendor)
        except OSError:
            continue
    return tuple(sorted(detected))


def graphics_manifests(package):
    try:
        output = subprocess.check_output(
            ['/usr/bin/pacman', '-Ql', package, 'lib32-' + package],
            text=True, stderr=subprocess.DEVNULL, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return []
    folder = Path('/usr/share/vulkan/icd.d')
    manifests = []
    for line in output.splitlines():
        _, _, path = line.partition(' ')
        candidate = Path(path)
        if candidate.parent == folder and candidate.suffix == '.json' and candidate.is_file():
            manifests.append(path)
    return sorted(set(manifests))


def action_command(action):
    user = pwd.getpwuid(os.getuid()).pw_name
    if PORTABLE:
        if action in ('sistema', 'nativos'):
            return [sys.executable, str(PORTABLE_HELPER), '--update']
        if action == 'flatpaks':
            return [sys.executable, str(PORTABLE_HELPER), '--flatpak-update']
        if action == 'clean':
            return [sys.executable, str(PORTABLE_HELPER), '--clean']
        if action == 'report':
            return [sys.executable, str(PORTABLE_HELPER), '--report']
        if action == 'central':
            return [sys.executable, str(PORTABLE_HELPER), '--update-central']
        if action == 'dolphin-glass':
            return [sys.executable, str(PORTABLE_HELPER), '--install-dolphin-glass']
        raise ValueError('Esta função depende do Callas OS. Use as Configurações do KDE ou o KDE Discover.')
    if action in ('nativos', 'sistema', 'flatpaks'):
        return [BACKEND, '--manual', action]
    if action in ('clean', 'report', 'orphans'):
        return ['/usr/local/libexec/callas-maintenance', '--' + action, user]
    if action == 'games' or action.startswith('games:'):
        # The question is asked by the window: the helper would wait forever for an answer.
        return ['/usr/local/libexec/callas-game-logs', '--collect', user, '--jogo', action.partition(':')[2] or '0']
    if action == 'hd500': return [HD500_HELPER, '--recriar']
    if action == 'codex': return ['/usr/bin/python3', '-u', str(Path(__file__).resolve()), '--install-codex']
    if action.startswith('nvidia:'):
        return [KERNEL_POLICY, '--nvidia-select', action.split(':', 1)[1]]
    if action.startswith('nvidia-repair:'):
        return [KERNEL_POLICY, '--nvidia-repair-installed', action.split(':', 1)[1]]
    if action.startswith('kernel:'):
        return [KERNEL_POLICY, '--kernel-select', action.split(':', 1)[1]]
    if action == 'secure-boot-prepare':
        return ['/usr/local/libexec/callas-secure-boot', '--prepare']
    if action == 'eac-setup':
        return ['/usr/local/libexec/callas-secure-boot', '--setup-eac']
    if action in ('boot-profile:arch', 'boot-profile:cachyos-once', 'boot-profile:cachyos-default',
                  'boot-profile:eac-once', 'boot-profile:eac-default'):
        return ['/usr/local/libexec/callas-secure-boot', '--boot-profile', action.split(':', 1)[1]]
    if action in ('cachyos-install:standard', 'cachyos-install:with-eac', 'cachyos-install:eac'):
        return ['/usr/local/libexec/callas-secure-boot', '--install-cachyos', action.split(':', 1)[1]]
    if action == 'disks': return ['/usr/local/libexec/callas-automount', user, '--manual']
    if action.startswith('graphics:') and action.split(':', 1)[1] in GRAPHICS_PROFILES:
        return ['/usr/local/libexec/callas-native', '--graphics', action.split(':', 1)[1]]
    if action == 'central': return ['/usr/bin/python3', '-u', str(Path(__file__).resolve()), '--update-central']
    if action == 'callas': return [str(RELEASE_HELPER)]
    raise ValueError('Função desconhecida')

def can_cancel(action):
    """Only what can stop halfway without leaving the system broken."""
    if not PORTABLE:
        return action in ('flatpaks', 'report', 'games')
    # An atomic system keeps the current image; pacman, dnf and apt may be replacing files in use.
    return action in ('flatpaks', 'report', 'clean') or (
        action in ('sistema', 'dolphin-glass') and bool((portable_platform() or {}).get('immutable')))


def option_icon(name, color='#88caff'):
    if name == 'codex':
        pixmap = QPixmap(); pixmap.loadFromData(CODEX_ICON.encode(), 'SVG')
        return QIcon(pixmap)
    paths = {
        'edit-delete': '<path d="M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/>',
        'edit-clear': '<path d="m9 4 11 11-7 7L2 11zM6 15l7-7M13 22h9"/>',
        'applications-all': '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
        'video-display': '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 22h8m-4-5v5"/>',
        'discord': '<path d="M7 5 3 7 1 17l5 3 2-3h8l2 3 5-3-2-10-4-2-1 2H8z"/><circle cx="8" cy="12" r="1"/><circle cx="16" cy="12" r="1"/>',
        'system-software-update': '<path d="M20 8a8 8 0 0 0-14-2L3 9m0-5v5h5M4 16a8 8 0 0 0 14 2l3-3m0 5v-5h-5"/>',
        'system-upgrade': '<path d="M12 21V3m-7 7 7-7 7 7M4 17v4h16v-4"/>',
        'application-exit': '<path d="M10 3H3v18h7M9 12h13m-5-5 5 5-5 5"/>',
        'view-list-details': '<path d="M8 5h13M8 12h13M8 19h13M3 5h1M3 12h1M3 19h1"/>',
        'folder-open': '<path d="M2 19V5h7l2 3h11l-3 11zM2 19l4-8h16"/>',
        'system-reboot': '<path d="M12 2v9M6 5a9 9 0 1 0 12 0"/>',
        'appointment-soon': '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 3"/>',
        'go-home': '<path d="m3 11 9-8 9 8M5 10v11h14V10M10 21v-6h4v6"/>',
        'preferences-desktop-theme': '<path d="M12 3a9 9 0 1 0 0 18h1a2 2 0 0 0 1-4 2 2 0 0 1 1-3h3a3 3 0 0 0 3-3 9 9 0 0 0-9-8zM7 11h.1m3-4h.1m5 0h.1m3 3h.1"/>',
        'windows': '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M12 4v16M12 11h10"/>',
        'computer': '<rect x="3" y="3" width="18" height="13" rx="2"/><path d="M8 21h8m-4-5v5"/>',
        'media-playback-pause': '<circle cx="12" cy="12" r="9"/><path d="M9.500 8.500v7m5-7v7"/>',
        'cpu': '<rect x="6" y="6" width="12" height="12" rx="2.500"/><rect x="10" y="10" width="4" height="4" rx="1"/><path d="M9.500 6V3m5 3V3m-5 18v-3m5 3v-3M6 9.500H3m3 5H3m18-5h-3m3 5h-3"/>',
        'graphics-card': '<path d="M2.500 4.500v15M2.500 7H20a1.500 1.500 0 0 1 1.500 1.500v7A1.500 1.500 0 0 1 20 17H2.500M7 17v2.500h7V17"/><circle cx="8.500" cy="12" r="2.500"/><circle cx="16" cy="12" r="2.500"/>',
        'tools-wizard': '<path d="m3 19 13-13 3 3L6 22zM13 9l3 3M18 2v3m-1-2h3M21 13v3m-2-2h4"/>',
        'drive-harddisk': '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M3 14h18m-13 3h.1m4 0h.1"/>',
        'input-gaming': '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2"/><path d="M3 10h7m4 0h7m-9 4v7"/>',
        'copy': '<rect x="7" y="7" width="14" height="14" rx="2"/><path d="M3 17V3h14"/>',
        'edit-find': '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',
        'window-close': '<path d="m6 6 12 12M18 6 6 18"/>',
        'configure': '<circle cx="12" cy="12" r="3"/><path d="M19.400 15a1.700 1.700 0 0 0 .34 1.870l.06.06a2 2 0 1 1-2.830 2.830l-.06-.06a1.700 1.700 0 0 0-2.880 1.200V21a2 2 0 0 1-4 0v-.1a1.700 1.700 0 0 0-2.900-1.200l-.06.06a2 2 0 1 1-2.830-2.830l.06-.06A1.700 1.700 0 0 0 3.100 14H3a2 2 0 0 1 0-4h.1a1.700 1.700 0 0 0 1.200-2.900l-.06-.06a2 2 0 1 1 2.830-2.830l.06.06A1.700 1.700 0 0 0 10 3.100V3a2 2 0 0 1 4 0v.1a1.700 1.700 0 0 0 2.900 1.200l.06-.06a2 2 0 1 1 2.830 2.830l-.06.06a1.700 1.700 0 0 0 1.170 2.870H21a2 2 0 0 1 0 4h-.1a1.700 1.700 0 0 0-1.500 1z"/>',
        'phone': '<rect x="6" y="2" width="12" height="20" rx="2.500"/><path d="M10.500 18.500h3"/>',
        'go-next': '<path d="M3 12h18m-7-7 7 7-7 7"/>',
    }
    if name not in paths: return QIcon.fromTheme(name)
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 24 24"><g fill="none" stroke="' + color + '" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + paths[name] + '</g></svg>'
    pixmap = QPixmap(); pixmap.loadFromData(svg.encode(), 'SVG')
    return QIcon(pixmap)

def back_button(slot, text='Voltar'):
    button = QPushButton(text)
    button.clicked.connect(slot)
    return button


def page_heading(layout, title, icon, description='', *, back=None, action=None):
    banner = QFrame(objectName='workstationBanner')
    row = QHBoxLayout(banner)
    row.setContentsMargins(16, 12, 16, 12)
    row.setSpacing(12)
    glyph = QLabel(objectName='headingIcon')
    glyph.setPixmap(option_icon(icon).pixmap(26, 26))
    glyph.setAlignment(Qt.AlignCenter)
    glyph.setFixedSize(44, 44)
    row.addWidget(glyph)
    text = QVBoxLayout()
    text.setSpacing(3)
    heading = QLabel(title, objectName='title')
    heading.setWordWrap(True)
    text.addWidget(heading)
    if description:
        subtitle = QLabel(description, objectName='subtitle')
        subtitle.setWordWrap(True)
        text.addWidget(subtitle)
    row.addLayout(text, 1)
    if back is not None:
        row.insertWidget(0, back)
    if action is not None:
        row.addWidget(action)
    layout.addWidget(banner)
    return heading


def see_through(scroll):
    """The light of the page goes on behind the list."""
    scroll.viewport().setAutoFillBackground(False); scroll.widget().setAutoFillBackground(False)


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.layout() is not None: clear_layout(item.layout())
        elif item.widget() is not None: item.widget().hide(); item.widget().deleteLater()


def panel_layout(parent):
    panel = QFrame(objectName='card')
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(9)
    parent.addWidget(panel)
    return layout


def monitor_model(name, root=Path('/sys/class/drm')):
    """The name printed on the screen, such as 'LG ULTRAGEAR', read from the monitor itself."""
    for path in sorted(root.glob(f'card*-{name}/edid')):
        try:
            data = path.read_bytes()
        except OSError:
            continue
        for start in (54, 72, 90, 108):
            block = data[start:start + 18]
            if len(block) == 18 and block[:4] == b'\0\0\0\xfc':
                text = block[5:].split(b'\n')[0].decode('ascii', 'ignore').strip()
                if text.isprintable():
                    return text
    return ''


def refresh_rates(monitor):
    """Rate in use and the ones the screen announces for the resolution in use, the fastest first."""
    modes = monitor.get('modes') or ()
    current = next((mode for mode in modes if mode.get('id') == monitor.get('currentModeId')), {})
    rate, rates = current.get('refreshRate'), {}
    for value in sorted((mode['refreshRate'] for mode in modes
                         if mode.get('refreshRate') and mode.get('size') == current.get('size')), reverse=True):
        # 59.94 and 60 read the same: one line for both.
        if value == rate or round(value) not in rates: rates[round(value)] = value
    return rate, sorted(rates.values(), reverse=True)


class RateChoice(QComboBox):
    """Rates of one screen. The wheel scrolls the page; it never changes them."""
    def wheelEvent(self, event):
        event.ignore()

    def showPopup(self):
        rows = min(self.count(), self.maxVisibleItems())
        self.view().setMinimumHeight(rows * max(self.view().sizeHintForRow(0), 1) + 6)
        super().showPopup()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor('#aeb8c2'), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 15, self.height() / 2
        painter.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])


class MonitorTile(QPushButton):
    """One screen, drawn with the shape it has on the desk."""
    def __init__(self, monitor, model):
        self.primary = monitor.get('priority') == 1
        self.name = monitor['name']
        size = monitor.get('size') or {}
        self.pixels = size.get('width') or 1920, size.get('height') or 1080
        if monitor.get('rotation') in (2, 8) and self.pixels[0] > self.pixels[1]:
            self.pixels = self.pixels[::-1]
        scale = monitor.get('scale') or 1
        place = monitor.get('pos') or {}
        self.desk = QRectF(place.get('x', 0), place.get('y', 0), self.pixels[0] / scale, self.pixels[1] / scale)
        self.rate, self.rates = refresh_rates(monitor)
        self.title = model or self.name
        shape = f"{size.get('width', '?')} × {size.get('height', '?')}"
        rate = f' · {self.rate:.0f} Hz' if self.rate else ''
        output = f' · {self.name}' if model else ''
        self.info = shape + rate + output
        super().__init__(f"{self.title} — {self.info}{' — Principal' if self.primary else ''}", objectName='monitorTile')
        self.setToolTip(self.info)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.PointingHandCursor)
        # The rate is chosen inside the screen itself, as soon as there is more than one.
        self.hertz = None
        if len(self.rates) > 1 and EXTRAS_HELPER.is_file():
            self.info = shape + output
            self.hertz = RateChoice(self, objectName='hertz')
            for value in self.rates: self.hertz.addItem(f'{value:.0f} Hz', value)
            self.hertz.setCurrentIndex(self.rates.index(self.rate))
            self.hertz.setAccessibleName('Hz de ' + self.title)
            self.hertz.setToolTip('Quantas vezes por segundo a tela se atualiza')
            self.hertz.setMaxVisibleItems(12)

    def new_rate(self):
        """The rate that was picked and not applied yet."""
        picked = self.hertz.currentData() if self.hertz is not None else None
        return picked if picked != self.rate else None

    def low(self):
        """With little height, the rate goes to the corner opposite to the badge."""
        return self.height() < 140

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.hertz is not None:
            self.hertz.setFixedSize(*((76, 24) if self.low() or self.width() < 120 else (92, 30)))
            left = self.width() - self.hertz.width() - 8 if self.low() else (self.width() - self.hertz.width()) // 2
            self.hertz.move(left, 10 if self.low() else self.height() // 2 + 14)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        lit = self.underMouse() or self.hasFocus()
        area = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        glass = QLinearGradient(area.topLeft(), area.bottomRight())
        glass.setColorAt(0, QColor('#143a55' if self.isChecked() else '#10212f' if lit else '#0e161d'))
        glass.setColorAt(1, QColor('#0a1824' if self.isChecked() else '#0a0b0c'))
        painter.setBrush(glass)
        painter.setPen(QPen(QColor('#57cff4' if self.isChecked() else '#287b9e' if lit else '#3b4650'), 2.4 if self.isChecked() else 1.4))
        painter.drawRoundedRect(area, 10, 10)
        font = QFont(self.font())

        def line(top, pixels, weight, text, color):
            font.setPixelSize(pixels); font.setWeight(weight); painter.setFont(font); painter.setPen(QColor(color))
            place = QRectF(area.x() + 10, top, area.width() - 20, pixels + 8)
            painter.drawText(place, Qt.AlignCenter, QFontMetrics(font).elidedText(text, Qt.ElideRight, int(place.width())))
        middle = area.center().y() + (0 if self.hertz is None else 12 if self.low() else -12)
        line(middle - 27, 17, QFont.DemiBold, self.title, '#f1f6ff')
        line(middle + 1, 12, QFont.Normal, self.info, '#aeb8c2')
        if self.primary:
            font.setPixelSize(12); font.setWeight(QFont.DemiBold); painter.setFont(font)
            badge = QRectF(area.x() + 10, area.y() + 10, QFontMetrics(font).horizontalAdvance('Principal') + 18, 22)
            painter.setPen(Qt.NoPen); painter.setBrush(QColor('#57cff4')); painter.drawRoundedRect(badge, 11, 11)
            painter.setPen(QColor('#031419')); painter.drawText(badge, Qt.AlignCenter, 'Principal')
            # The panel lives in the main screen.
            painter.setPen(Qt.NoPen); painter.setBrush(QColor(87, 207, 244, 150))
            painter.drawRoundedRect(QRectF(area.center().x() - area.width() * .2, area.bottom() - 13, area.width() * .4, 5), 2.5, 2.5)


class MonitorMap(QWidget):
    """The screens in the places they have on the desk."""
    def __init__(self):
        super().__init__()
        self.tiles = []
        self.setFixedHeight(176)

    def show_tiles(self, tiles):
        for tile in self.tiles:
            tile.hide(); tile.deleteLater()
        self.tiles = tiles
        for tile in tiles:
            tile.setParent(self); tile.show()
        self.arrange()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def arrange(self):
        if not self.tiles: return
        places = [QRectF(tile.desk) for tile in self.tiles]
        if any(one.intersects(other) for i, one in enumerate(places) for other in places[:i]):
            left = 0  # Mirrored, or without a position: side by side.
            for place in places:
                place.moveTo(left, 0); left += place.width()
        whole = places[0]
        for place in places[1:]: whole = whole.united(place)
        scale = min(self.width() / whole.width(), self.height() / whole.height(), 340 / max(place.width() for place in places))
        across = (self.width() - whole.width() * scale) / 2
        down = (self.height() - whole.height() * scale) / 2
        for tile, place in zip(self.tiles, places):
            tile.setGeometry(QRectF(across + (place.x() - whole.x()) * scale + 3, down + (place.y() - whole.y()) * scale + 3,
                                    place.width() * scale - 6, place.height() * scale - 6).toRect())


def default_app_icon(name, fallback=True):
    try:
        data = json.loads(DEFAULT_ICONS.read_text())
        raw = base64.b64decode(data['icons'][name], validate=True)
        pixmap = QPixmap()
        if pixmap.loadFromData(raw, 'PNG'): return QIcon(pixmap)
    except (OSError, ValueError, KeyError): pass
    return QIcon.fromTheme(name, option_icon('applications-all') if fallback else QIcon())


def application_icon(app):
    if app.get('kind') == 'codex': return option_icon('codex')
    name = app.get('icon', '')
    if name and Path(name).is_absolute():
        icon = QIcon(name)
        if not icon.isNull(): return icon
    candidates = [name]
    if app.get('kind', '').startswith('flatpak'):
        fields = app.get('id', '').split('/')
        if len(fields) > 1: candidates.append(fields[1])
    else: candidates.append(app.get('id', '').removesuffix('-bin'))
    data = Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local/share')))
    roots = [data / 'icons/hicolor', data / 'flatpak/exports/share/icons/hicolor',
             Path('/var/lib/flatpak/exports/share/icons/hicolor'), Path('/usr/share/icons/hicolor')]
    for candidate in candidates:
        if not re.fullmatch(r'[a-zA-Z0-9_.+\-]+', candidate): continue
        icon = default_app_icon(candidate, fallback=False)
        if not icon.isNull(): return icon
        for root in roots:
            for size in ('64x64', '128x128', '256x256', 'scalable', '48x48', '32x32'):
                for suffix in ('.png', '.svg', '.xpm'):
                    path = root / size / 'apps' / (candidate + suffix)
                    if path.is_file():
                        icon = QIcon(str(path))
                        if not icon.isNull(): return icon
    return option_icon('applications-all')


class ClockConfigPage(QWidget):
    CORNERS = {'top-left': ('↖', 'Superior esquerdo'), 'top-right': ('↗', 'Superior direito'),
               'bottom-left': ('↙', 'Inferior esquerdo'), 'bottom-right': ('↘', 'Inferior direito')}

    def __init__(self, owner, title='Relógio Moderno', clock=(), sizes=()):
        super().__init__(owner)
        self.owner = owner; self.corner_buttons = {}
        self.clock = tuple(clock)
        layout = QVBoxLayout(self); layout.setContentsMargins(26, 24, 26, 24)
        self.back = back_button(owner.close_config)
        page_heading(layout, title, 'appointment-soon',
                     'Posição e tamanho na área de trabalho' if sizes else 'Posição na área de trabalho', back=self.back)
        intro = QLabel('Clique em um dos quatro cantos do monitor desejado para mover o relógio.\n'
                       'Você também pode arrastar e redimensionar livremente pelo modo de edição da área de trabalho.')
        intro.setWordWrap(True); layout.addWidget(intro)
        self.size_buttons = {}
        if sizes:
            row = QHBoxLayout(); row.addWidget(QLabel('Tamanho'))
            for key, text in sizes:
                button = QPushButton(text)
                button.clicked.connect(lambda checked=False, value=key, name=text: self.resize_clock(value, name))
                row.addWidget(button); self.size_buttons[key] = button
            row.addStretch(); layout.addLayout(row)
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        self.monitors = QWidget(); self.grid = QGridLayout(self.monitors); self.grid.setAlignment(Qt.AlignTop)
        self.grid.setSpacing(16); scroll.setWidget(self.monitors); layout.addWidget(scroll, 1)
        self.status = QLabel('Detectando monitores…'); self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText); layout.addWidget(self.status)
        controls = QHBoxLayout()
        refresh = QPushButton('Atualizar monitores'); refresh.clicked.connect(self.refresh); controls.addWidget(refresh)
        self.edit = QPushButton('Mover livremente'); self.edit.clicked.connect(self.edit_desktop); controls.addWidget(self.edit)
        controls.addStretch()
        layout.addLayout(controls)

    def clear_monitors(self):
        self.corner_buttons = {}
        while self.grid.count(): self.grid.takeAt(0).widget().deleteLater()

    def refresh(self):
        self.clear_monitors(); self.status.setText('Detectando monitores…')
        def loaded(code, output, error):
            try:
                if code: raise RuntimeError(error or 'Não foi possível detectar as telas.')
                screens = json.loads(output)
                if not isinstance(screens, list) or not screens: raise ValueError('Nenhum monitor ativo encontrado.')
                names = set()
                for screen in screens:
                    if (not isinstance(screen, dict) or not isinstance(screen.get('name'), str)
                            or not screen['name'] or screen['name'] in names): raise ValueError('Lista de monitores inválida.')
                    names.add(screen['name'])
                for index, screen in enumerate(screens): self.add_monitor(index, screen)
                self.status.setText('Escolha um canto. A posição só muda quando você clicar.')
            except (ValueError, TypeError, RuntimeError) as exc:
                self.clear_monitors(); self.status.setText(str(exc))
        self.owner.run_helper([*self.clock, '--screens'], False, loaded, helper=WIDGET_HELPER)

    def add_monitor(self, index, screen):
        card = QFrame(objectName='card'); box = QVBoxLayout(card)
        name = screen['name']; title = QLabel(f'Monitor {index+1} · {name}')
        title.setTextFormat(Qt.PlainText); box.addWidget(title)
        preview = QFrame(); preview.setObjectName('monitorPreview'); preview.setMinimumHeight(205)
        preview.setStyleSheet('QFrame#monitorPreview { border: 2px solid palette(mid); border-radius: 8px; background: palette(base); }')
        corners = QGridLayout(preview); corners.setContentsMargins(12,12,12,12)
        for corner, (symbol, text) in self.CORNERS.items():
            button = QPushButton(symbol); button.setFixedSize(48,48)
            button.setStyleSheet('font-size: 25px;')
            button.setToolTip(text); button.setAccessibleName(f'Monitor {index+1} {name}: {text}')
            button.clicked.connect(lambda checked=False, connector=name, position=corner: self.move(connector,position))
            corners.addWidget(button, 0 if corner.startswith('top') else 2, 0 if corner.endswith('left') else 2)
            self.corner_buttons[(name,corner)] = button
        label = QLabel(f"{screen.get('width','?')} × {screen.get('height','?')}\nClique em um canto")
        label.setAlignment(Qt.AlignCenter); label.setWordWrap(True); corners.addWidget(label,1,0,1,3)
        corners.setRowStretch(1,1); corners.setColumnStretch(1,1)
        box.addWidget(preview); self.grid.addWidget(card,index//2,index%2)

    def move(self, connector, corner):
        self.status.setText('Movendo o relógio…')
        def moved(code, output, error):
            self.status.setText((f'Relógio movido para {connector}: {self.CORNERS[corner][1].lower()}.' if code == 0
                                 else error or output or 'Não foi possível mover o relógio.'))
        self.owner.run_helper([*self.clock, '--move',connector,corner], False, moved, helper=WIDGET_HELPER)

    def resize_clock(self, size, name):
        self.status.setText('Ajustando o tamanho…')
        def resized(code, output, error):
            self.status.setText(f'Tamanho do relógio: {name.lower()}.' if code == 0
                                else error or output or 'Não foi possível ajustar o tamanho.')
        self.owner.run_helper([*self.clock, '--size', size], False, resized, helper=WIDGET_HELPER)

    def edit_desktop(self):
        def opened(code, output, error):
            self.status.setText('Modo de edição aberto. Arraste o relógio na área de trabalho.' if code == 0
                                else error or output or 'Não foi possível abrir o modo de edição.')
        self.owner.run_helper([*self.clock, '--edit'], False, opened, helper=WIDGET_HELPER)


class ExtraConfigPage(QWidget):
    """Shared frame of the settings opened by Configurar in Programas."""
    def __init__(self, owner, title, icon, description):
        super().__init__(owner)
        self.owner = owner
        layout = QVBoxLayout(self); layout.setContentsMargins(26, 24, 26, 24); layout.setSpacing(12)
        page_heading(layout, title, icon, description, back=back_button(owner.close_config))
        self.panel = panel_layout(layout)
        self.status = QLabel(); self.status.setWordWrap(True); self.status.setTextFormat(Qt.PlainText)
        layout.addWidget(self.status)
        layout.addStretch()
        self.actions = QHBoxLayout(); self.actions.addStretch()
        layout.addLayout(self.actions)

    def run(self, args, done, waiting='Aplicando…'):
        self.status.setText(waiting)
        def finished(code, output, error):
            if code: self.status.setText(error.strip() or 'Não foi possível concluir.')
            else: done(output)
        self.owner.run_helper(args, False, finished, helper=EXTRAS_HELPER)

    def refresh(self): pass


class VideoConfigPage(ExtraConfigPage):
    def __init__(self, owner):
        super().__init__(owner, 'Smart Video Wallpaper', 'video-display', 'Vídeos iguais em todos os monitores')
        self.automatic = QCheckBox('Automático: um vídeo novo em um monitor aparece na lista dos outros')
        self.automatic.clicked.connect(self.change_automatic)
        self.panel.addWidget(self.automatic)
        note = QLabel('O vídeo novo entra desmarcado nos outros monitores: você escolhe onde ele toca. '
                      'Remover um vídeo de um monitor não remove dos outros.', objectName='subtitle')
        note.setWordWrap(True); self.panel.addWidget(note)
        pause = QLabel('O vídeo pausa sozinho no monitor que estiver todo coberto, por uma janela ou por várias lado a lado.',
                       objectName='subtitle')
        pause.setWordWrap(True); self.panel.addWidget(pause)
        self.panel.addWidget(QLabel('Copiar agora a lista inteira de um monitor', objectName='stage'))
        self.monitors = QVBoxLayout(); self.panel.addLayout(self.monitors)
        choose = QPushButton('Escolher vídeos')
        choose.clicked.connect(lambda: subprocess.Popen(['systemsettings', 'kcm_wallpaper'], start_new_session=True))
        self.actions.insertWidget(0, choose)

    def refresh(self, message=''):
        while self.monitors.count(): self.monitors.takeAt(0).widget().deleteLater()
        def loaded(output):
            try: data = json.loads(output); monitors = data['monitors']
            except (ValueError, KeyError, TypeError):
                self.status.setText('Não consegui ler os vídeos dos monitores.'); return
            self.automatic.setChecked(data.get('automatic') is True)
            for item in monitors:
                button = QPushButton(option_icon('video-display'),
                                     f"{item['name']} — {item['total']} vídeo(s) — Copiar para os outros monitores")
                button.setEnabled(bool(item['total']) and len(monitors) > 1)
                button.clicked.connect(lambda checked=False, value=item: self.copy(value))
                self.monitors.addWidget(button)
            self.status.setText(message or ('' if len(monitors) > 1 else 'Só há um monitor ligado.'))
        self.run(['--videos'], loaded, 'Lendo os vídeos de cada monitor…')

    def change_automatic(self, checked):
        self.run(['--videos-auto', 'on' if checked else 'off'],
                 lambda output: self.refresh((output.strip().splitlines() or [''])[-1]))

    def copy(self, monitor, confirmed=False):
        if not confirmed:
            title = 'Copiar vídeos'
            text = f"Substituir a lista de vídeos dos outros monitores pela lista de {monitor['name']}?"
            controller = getattr(self.owner, 'controller', None)
            if controller is not None:
                controller.confirm_action(title, text, lambda: self.copy(monitor, True), 'Copiar')
            elif QMessageBox.question(self, title, text) == QMessageBox.Yes: self.copy(monitor, True)
            return
        self.run(['--videos-copy', str(monitor['id'])], lambda output: self.refresh(output.strip()))


class VibranceConfigPage(ExtraConfigPage):
    def __init__(self, owner):
        super().__init__(owner, 'Digital Vibrance', 'video-display', 'Intensidade das cores na placa NVIDIA')
        self.label = QLabel(objectName='stage'); self.panel.addWidget(self.label)
        self.slider = QSlider(Qt.Horizontal); self.slider.setRange(0, 100); self.slider.setPageStep(10)
        self.slider.setAccessibleName('Intensidade das cores')
        self.slider.valueChanged.connect(self.show_level)
        self.panel.addWidget(self.slider)
        note = QLabel('0% é a cor normal e 100% é a mais viva. O valor volta sozinho a cada início.', objectName='subtitle')
        note.setWordWrap(True); self.panel.addWidget(note)
        apply = QPushButton('Aplicar', objectName='install'); apply.clicked.connect(self.apply)
        self.actions.insertWidget(0, apply)

    def show_level(self, value): self.label.setText(f'Intensidade: {value}%')

    def refresh(self):
        data = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
        level = read_json_file(data / 'callas-nvibrant/nivel.json', 100)
        self.slider.setValue(level if type(level) is int else 100); self.show_level(self.slider.value())
        self.status.clear()

    def apply(self):
        self.run(['--nvibrant', str(self.slider.value())],
                 lambda output: self.status.setText((output.strip().splitlines() or ['Aplicado.'])[-1]))


class CornerClockPage(ExtraConfigPage):
    """Where the clock over the games stays."""
    SIZES = (('pequeno', 'Pequeno'), ('medio', 'Médio'), ('grande', 'Grande'))

    def __init__(self, owner):
        super().__init__(owner, 'Relógio nos Jogos', 'appointment-soon', 'Canto, monitor e tamanho')
        self.buttons = {}
        self.panel.addWidget(QLabel('Monitor', objectName='stage'))
        self.monitors = QHBoxLayout(); self.monitors.setSpacing(8); self.panel.addLayout(self.monitors)
        self.panel.addWidget(QLabel('Canto da tela', objectName='stage'))
        preview = QFrame(objectName='monitorPreview'); preview.setFixedSize(340, 190)
        preview.setStyleSheet('QFrame#monitorPreview { border: 2px solid palette(mid); border-radius: 8px; background: palette(base); }')
        corners = QGridLayout(preview); corners.setContentsMargins(12, 12, 12, 12)
        for corner, (symbol, text) in ClockConfigPage.CORNERS.items():
            button = self.choice('canto', corner, symbol); button.setFixedSize(52, 48)
            button.setStyleSheet('font-size: 25px; padding: 0; text-align: center;')
            button.setToolTip(text); button.setAccessibleName(text)
            corners.addWidget(button, 0 if corner.startswith('top') else 2, 0 if corner.endswith('left') else 2)
        corners.setRowStretch(1, 1); corners.setColumnStretch(1, 1)
        self.panel.addWidget(preview)
        self.panel.addWidget(QLabel('Tamanho', objectName='stage'))
        row = QHBoxLayout(); row.setSpacing(8); self.panel.addLayout(row)
        for key, text in self.SIZES: row.addWidget(self.choice('tamanho', key, text))
        row.addStretch()
        note = QLabel('Ele aparece quando um jogo ou programa ocupa a tela inteira e some na área de trabalho.', objectName='subtitle')
        note.setWordWrap(True); self.panel.addWidget(note)

    def choice(self, name, value, text):
        button = QPushButton(text, objectName='filter'); button.setCheckable(True)
        button.clicked.connect(lambda: self.choose(name, value))
        self.buttons[name, value] = button
        return button

    def refresh(self): self.run(['--relogio-jogos'], self.show_state, 'Lendo os monitores…')

    def choose(self, name, value):
        # The mark only moves when the clock did.
        for (group, key), button in self.buttons.items():
            if group == name: button.setChecked(key == self.current.get(name))
        self.run(['--relogio-jogos', name, value], lambda output: self.show_state(output, 'Pronto.'))

    current = {}

    def show_state(self, output, message=''):
        try: state = json.loads(output); screens = [(str(item['name']), bool(item['main'])) for item in state['monitores']]
        except (ValueError, KeyError, TypeError): self.status.setText('Não consegui ler a configuração do relógio.'); return
        self.current = state
        while self.monitors.count():
            item = self.monitors.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        self.buttons = {key: button for key, button in self.buttons.items() if key[0] != 'monitor'}
        options = [('principal', 'Principal do KDE'), ('todos', 'Todos')]
        options += [(name, f'Monitor {number} · {name}') for number, (name, _main) in enumerate(screens, 1)]
        chosen = state.get('monitor')
        if chosen not in dict(options): options.append((chosen, f'{chosen} (desligado)'))
        for value, text in options: self.monitors.addWidget(self.choice('monitor', value, text))
        self.monitors.addStretch()
        for (name, value), button in self.buttons.items(): button.setChecked(value == state.get(name))
        self.status.setText(message)


def program_notices(apps):
    """What the person must know before accepting these installations."""
    return ''.join('\n\n' + (f'{app["title"]}: ' if len(apps) > 1 else '') + app['notice'] for app in apps
                   if app['source'] == 'native' and app.get('notice'))


FLATPAK_NOTES = {'Discord': 'Em Flatpak, o Discord não detecta seus jogos.'}


def version_kind(option):
    return 'Flatpak' if option['source'] == 'flatpak' else 'Nativo'


def version_text(app, option, recommended):
    text = {'flatpak': 'vem do Flathub e roda separado do sistema.',
            'aur': 'vem do AUR e é montado neste computador.',
            'extra': app.get('notice', '')}.get(option['source'], 'pacote dos repositórios do seu sistema.')
    if option['source'] == 'flatpak' and app['title'] in FLATPAK_NOTES: text += ' ' + FLATPAK_NOTES[app['title']]
    return f'• {version_kind(option)}{" (recomendado)" if recommended else ""}: {text}'


def join_versions(apps, extras):
    """The Flatpak of a program the Central installs from its site becomes the other version of the same card."""
    official = {app['name']: app for app in extras}
    for app in apps:
        extra = official.get(app.get('alternative'))
        if extra and not extra['installed']:
            extra['options'] = [{key: item.get(key) for key in ('id', 'source', 'name', 'missing')} for item in (extra, app)]
    return [app for app in apps if not app.get('alternative')]


def app_desktop_entry(app):
    output = subprocess.check_output(['/usr/bin/pacman', '-Qlq', '--', app['name']],
                                     text=True, timeout=4)
    launchers = []
    for line in output.splitlines():
        path = Path(line)
        if path.parent != Path('/usr/share/applications') or path.suffix != '.desktop':
            continue
        entry = ConfigParser(interpolation=None, strict=False)
        try:
            entry.read(path, encoding='utf-8')
            data = entry['Desktop Entry']
            if data.get('Type') != 'Application' or data.get('NoDisplay') == 'true' or data.get('Hidden') == 'true':
                continue
        except (OSError, ConfigError, KeyError):
            continue
        if path.stem in (app['icon'], app['name']):
            return str(path)
        launchers.append(str(path))
    if launchers:
        return launchers[0]
    raise ValueError(f'Atalho de {app["title"]} indisponível no menu do sistema.')


class ElidedLabel(QLabel):
    """One line that shortens with … instead of forcing the card to grow."""
    def __init__(self, text, **options):
        super().__init__(text, **options)
        self.full = text
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def set_full(self, text):
        self.full = text
        self.shorten()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.shorten()

    def shorten(self):
        shown = self.fontMetrics().elidedText(self.full, Qt.ElideRight, self.width())
        if shown != self.text():
            self.setText(shown)
            self.setToolTip(self.full if shown != self.full else '')


class NameLabel(ElidedLabel):
    """Takes only the width of its text, and shortens when there is less than that."""
    def __init__(self, text, **options):
        super().__init__(text, **options)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.setMinimumWidth(24)

    def sizeHint(self):
        self.ensurePolished()
        return QSize(self.fontMetrics().horizontalAdvance(self.full) + 2, super().sizeHint().height())


class VersionLabel(ElidedLabel):
    """The whole version or nothing: a piece of a number says nothing."""
    def shorten(self):
        fits = self.fontMetrics().horizontalAdvance(self.full) <= self.width()
        if self.text() != (self.full if fits else ''): self.setText(self.full if fits else '')


class ProgramCheck(QCheckBox):
    """The mark of a program to install, in the same purple of what is not installed."""
    def __init__(self):
        super().__init__(objectName='programCheck')
        self.setFixedSize(28, 28)

    def hitButton(self, position): return self.rect().contains(position)

    def paintEvent(self, _event):
        painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing)
        strong = self.isChecked() or self.underMouse() or self.hasFocus()
        painter.setPen(QPen(QColor('#9c8bff' if strong and self.isEnabled() else '#5b5291'), 1.5))
        painter.setBrush(QColor('#9c8bff') if self.isChecked() else Qt.NoBrush)
        painter.drawRoundedRect(QRectF(5, 5, 18, 18), 5, 5)
        if self.isChecked():
            painter.setPen(QPen(QColor('#0d0724'), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline([QPointF(10, 14.5), QPointF(13, 17.5), QPointF(18.5, 11)])


def plain(text):
    """Text for searching: 'relogio' finds 'Relógio'."""
    return ''.join(char for char in unicodedata.normalize('NFKD', text.casefold()) if not unicodedata.combining(char))


def write_log(text, category='Aplicativos'):
    """Keep the operation in the Callas OS logs; False only when writing failed."""
    logger = Path(__file__).resolve().with_name('callas-logs.py') if PORTABLE else Path('/usr/local/libexec/callas-logs')
    if not logger.is_file(): return True
    try:
        done = subprocess.run([*([sys.executable] if PORTABLE else []), str(logger), '--write', category],
                              input=text.encode(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError): return False
    return done.returncode == 0


def operation_record(title, code, summary, *, cancelled=False, before='', target='', author=''):
    """The first lines of a record, which the history reads."""
    result = 'cancelada' if cancelled else 'concluída' if code == 0 else f'não concluída (código {code})'
    return (f"{version_label()}\nOperação: {title}\nResultado: {result}\nResumo: {' '.join(summary.split())}\n"
            + (f'Versão anterior: {before}\n' if before else '') + (f'Versão nova: {target}\n' if target else '')
            + (f'Feita por: {author}\n' if author else '') + '\n')


GLASS_ACTION = 'dolphin-glass'  # What Aparência downloads for a theme, followed in that page.
# Name and log folder of what runs in the first tab.
OPERATIONS = {'sistema': ('Atualizar sistema', 'Sistema'), 'flatpaks': ('Atualizar programas', 'Aplicativos'),
              'clean': ('Limpeza segura', 'Manutenção'),
              'report': ('Diagnóstico' if PORTABLE else 'Espaço, backups e VMs', 'Manutenção'),
              'central': ('Atualizar a Central', 'Central'), 'dolphin-glass': ('Vidro do Dolphin', 'Aplicativos'),
              'codex': ('Codex', 'Aplicativos'), 'callas': ('Atualizar Callas OS', 'Sistema'),
              'orphans': ('Pacotes órfãos', 'Manutenção'), 'games': ('Diagnóstico de jogo', 'Manutenção'),
              'hd500': ('HD500G', 'Manutenção'), 'disks': ('Discos a cada início', 'Manutenção')}


class WrappingHeader(QWidget):
    """Top of a page: one line on a large window, and the same pieces in two or three lines when they do not fit."""
    def __init__(self):
        super().__init__()
        rows = QVBoxLayout(self); rows.setContentsMargins(0, 0, 0, 0); rows.setSpacing(10)
        self.lines = []; self.shape = None
        for _ in range(3):
            line = QHBoxLayout(); line.setSpacing(8); rows.addLayout(line); self.lines.append(line)

    def arrange(self, room, start, tools, actions, end=()):
        """The search goes down first, with the first action beside it, and then the other actions."""
        def width(widgets):
            return sum(max(widget.sizeHint().width(), 280 if isinstance(widget, QLineEdit) else 0) + 8 for widget in widgets)
        if not tools or width([*start, *tools, *actions, *end]) <= room:
            shape = ([*start, *tools, None, *actions, *end], [], [])
        elif width([*start, *actions[1:], *end]) <= room and width([*tools, *actions[:1]]) <= room:
            shape = ([*start, None, *actions[1:], *end], [*tools, None, *actions[:1]], [])
        else:
            shape = ([*start, None, *end], [*tools, None], [*actions, None])
        if shape == self.shape: return
        self.shape = shape
        order = []
        for line, widgets in zip(self.lines, shape):
            while line.count(): line.takeAt(0)
            for widget in widgets:
                if widget is None: line.addStretch(1)
                else: line.addWidget(widget, 2 if isinstance(widget, QLineEdit) else 0); order.append(widget)
        for before, after in zip(order, order[1:]): self.setTabOrder(before, after)


def program_search(text, changed, color='#88caff'):
    """(search, button that erases it) of a page of programs."""
    search = QLineEdit(objectName='programSearch')
    search.setPlaceholderText(text)
    search.addAction(option_icon('edit-find', color), QLineEdit.LeadingPosition)
    search.setMinimumWidth(160); search.setMaximumWidth(420)
    search.textChanged.connect(changed)
    erase = search.addAction(option_icon('window-close'), QLineEdit.TrailingPosition)
    erase.setToolTip('Limpar busca'); erase.setVisible(False)
    erase.triggered.connect(search.clear)
    return search, erase


def filter_buttons(parent, filters, chosen, slot):
    """(group, {key: button}) with the choices together, in the colors of the cards below."""
    frame = QFrame(objectName='filterGroup')
    line = QHBoxLayout(frame); line.setContentsMargins(3, 3, 3, 3); line.setSpacing(2)
    group, buttons = QButtonGroup(parent), {}
    for key, label in filters:
        button = QPushButton(label, objectName='filter')
        button.setProperty('kind', key)
        button.setCheckable(True); button.setChecked(key == chosen)
        button.clicked.connect(lambda checked=False, value=key: slot(value))
        group.addButton(button); line.addWidget(button); buttons[key] = button
    return frame, buttons


def card_columns(width):
    # Three across on a full screen, where the whole list of Programas fits without scrolling.
    return 1 + (width >= 740) + (width >= 1400) + (width >= 2300)


def card_picture(picture, side=40):
    icon = QLabel()
    image = picture.pixmap(side, side)
    if 0 < image.deviceIndependentSize().width() < side:  # Some icons only exist smaller than the space.
        ratio = image.devicePixelRatio()
        image = image.scaled(round(side * ratio), round(side * ratio), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    icon.setPixmap(image)
    icon.setFixedSize(side, side); icon.setAlignment(Qt.AlignCenter)
    return icon


class NativeAppsDialog(QDialog):
    changed = Signal()  # The list, the versions found or what is running.
    FILTERS = (('all', 'Todos'), ('installed', 'Instalados'), ('available', 'Não instalados'))
    UPDATES_INTERVAL = 30 * 60  # Seconds until opening the page asks again what has a newer version.

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Programas — Central Callas OS')
        self.resize(900, 720)
        self.process = None; self.busy = False; self.apps = []; self.checks = {}; self.card_widgets = []
        self.columns = 0; self.shown = 'all'
        self.refresh_pending = False
        self.catalog_stale = True
        self.updates = None
        self.checking = None; self.checked_at = None
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget(); root.addWidget(self.stack)
        self.content = AreaPage(); self.stack.addWidget(self.content); self.config_pages = {}
        layout = QVBoxLayout(self.content); layout.setContentsMargins(24, 14, 24, 14); layout.setSpacing(12)
        self.update_button = QPushButton(option_icon('system-software-update'), 'Atualizar programas')
        self.update_button.setToolTip('Mostra só o que tem versão nova')
        self.update_button.clicked.connect(lambda: self.controller.open_updates())
        self.header = WrappingHeader(); layout.addWidget(self.header)
        self.back = back_button(self.go_back)
        self.heading = QLabel('Programas', objectName='title'); self.heading.setContentsMargins(6, 0, 8, 0)
        self.search, self.erase = program_search('Buscar programas', self.filter_cards)
        self.filter_group, self.filters = filter_buttons(self, self.FILTERS, 'all', self.show_only)
        self.uninstall_button = QPushButton(option_icon('edit-delete'), 'Desinstalar aplicativos', objectName='link')
        self.uninstall_button.setToolTip('Lista completa do sistema, com os programas que a Central não instalou')
        self.uninstall_button.clicked.connect(self.open_uninstall)
        self.discover = None
        if PORTABLE:
            self.discover = QPushButton(option_icon('applications-all'), 'Mais programas no Discover', objectName='link')
            self.discover.clicked.connect(lambda: self.controller.launch_discover())
        self.reload = QPushButton(option_icon('system-software-update'), 'Recarregar lista', objectName='link')
        self.reload.clicked.connect(self.reload_all)
        self.catalog_panel = QWidget(); panel = QVBoxLayout(self.catalog_panel)
        panel.setContentsMargins(0, 0, 0, 0); panel.setSpacing(12)
        self.empty = QLabel('', objectName='subtitle')
        self.empty.setTextFormat(Qt.PlainText); self.empty.setAlignment(Qt.AlignCenter); self.empty.setWordWrap(True)
        self.empty.setContentsMargins(0, 28, 0, 0)
        self.empty.hide()
        panel.addWidget(self.empty)
        self.scroll = QScrollArea(objectName='programScroll')
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.viewport().installEventFilter(self)
        self.cards = QWidget()
        column = QVBoxLayout(self.cards); column.setContentsMargins(0, 0, 4, 0)
        self.grid = QGridLayout(); column.addLayout(self.grid)
        column.addStretch(1)  # Few results keep their height instead of filling the page.
        self.grid.setHorizontalSpacing(14); self.grid.setVerticalSpacing(9)
        self.scroll.setWidget(self.cards)
        see_through(self.scroll)
        panel.addWidget(self.scroll, 1)
        # Only on screen while there is something to select.
        self.selection = QWidget()
        selection = QHBoxLayout(self.selection); selection.setContentsMargins(0, 0, 4, 0); selection.setSpacing(8)
        selection.addStretch(1)
        self.selected_text = QLabel('')
        selection.addWidget(self.selected_text)
        self.select_all = QPushButton('Selecionar todos', objectName='link')
        self.select_all.clicked.connect(lambda: self.select_available(True))
        self.clear = QPushButton('Limpar seleção', objectName='link')
        self.clear.clicked.connect(lambda: self.select_available(False))
        self.install_selected = QPushButton('Instalar marcados', objectName='installMarked')
        self.install_selected.clicked.connect(self.install_checked)
        for button in (self.select_all, self.clear, self.install_selected):
            selection.addWidget(button)
        self.selection.hide()
        panel.addWidget(self.selection)
        layout.addWidget(self.catalog_panel, 1)
        self.activity = QFrame(objectName='card')
        activity = QVBoxLayout(self.activity); activity.setContentsMargins(14, 8, 8, 8); activity.setSpacing(8)
        line = QHBoxLayout()
        self.status = QLabel(objectName='feedback')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        line.addWidget(self.status, 1)
        self.details_button = QPushButton('Ver detalhes', objectName='quiet')
        self.details_button.clicked.connect(lambda: self.show_details(self.details.isHidden()))
        self.details_button.hide()
        line.addWidget(self.details_button)
        self.dismiss = QPushButton('Fechar', objectName='quiet')
        self.dismiss.clicked.connect(lambda: self.report(''))
        line.addWidget(self.dismiss)
        activity.addLayout(line)
        self.numbers = QLabel(objectName='programText'); self.numbers.setTextFormat(Qt.PlainText); self.numbers.hide()
        activity.addWidget(self.numbers)
        self.progress = DownloadBar(); self.progress.setRange(0, 0); self.progress.hide()
        activity.addWidget(self.progress)
        self.work, self.meter = '', Progress()  # What is running, for the history, and how far it is.
        self.meter_timer = QTimer(self); self.meter_timer.setInterval(500); self.meter_timer.timeout.connect(self.show_numbers)
        self.details = QPlainTextEdit(); self.details.setReadOnly(True); self.details.setMaximumBlockCount(4000)
        self.details.setFixedHeight(125); self.details.hide(); activity.addWidget(self.details)
        self.activity.hide()
        layout.addWidget(self.activity)
        self.arrange_header()

    def arrange_header(self):
        self.header.arrange(self.width() - 48, [self.back, self.heading], [self.search, self.filter_group],
                            [self.reload, *([self.discover] if self.discover else []), self.uninstall_button], [self.update_button])

    def eventFilter(self, watched, event):
        if watched is self.scroll.viewport() and event.type() == QEvent.Resize:
            columns = card_columns(event.size().width())
            if self.columns != columns:
                self.columns = columns
                self.filter_cards()
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        on_list = self.stack.currentWidget() is self.content
        focused = QApplication.focusWidget()
        if event.key() == Qt.Key_Escape and not on_list:
            self.close_config()
        elif event.key() == Qt.Key_Escape and self.filtered():
            self.reset_view()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            # Without this, Enter in the search would press the first button of the page.
            if isinstance(focused, QPushButton): focused.click()
        elif on_list and event.matches(QKeySequence.Find):
            self.search.setFocus(); self.search.selectAll()
        elif (on_list and event.text().strip() and event.text().isprintable() and focused is not self.search
              and self.search.isEnabled() and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
            self.search.setFocus(); self.search.insert(event.text())
        else:
            super().keyPressEvent(event)

    def open_uninstall(self):
        if not self.busy and getattr(self, 'controller', None):
            self.controller.uninstall_apps()

    def report(self, text):
        """The strip under the list: what is running or how it ended."""
        self.status.setText(text)
        self.activity.setVisible(bool(text))
        self.changed.emit()

    def show_details(self, visible):
        self.details.setVisible(visible)
        self.details_button.setText('Ocultar detalhes' if visible else 'Ver detalhes')

    def begin(self, text, title=''):
        """`title` is how the history calls it."""
        self.work, self.meter = title or text.rstrip('…'), Progress()
        self.details.clear(); self.show_details(False)
        self.details_button.show()
        self.report(text)

    def show_numbers(self):
        """How much was downloaded and how fast, under what is being done."""
        self.meter.tick()
        words = self.meter.words()
        self.numbers.setText(words); self.numbers.setVisible(bool(words))
        self.progress.setRange(0, 0 if self.meter.percent is None else 100)
        if self.meter.percent is not None: self.progress.setValue(self.meter.percent)

    def keep_record(self, title, code, summary, output):
        """Leave in the history what has no record of its own."""
        if not write_log(operation_record(title, code, summary) + output.strip()):
            self.details.appendPlainText('Não foi possível salvar o log em Documentos.')

    def ask(self, title, text, label, callback, refuse='Cancelar'):
        self.ask_options(title, text, ((label, callback), (refuse, lambda: None)))

    def ask_options(self, title, text, options):
        controller = getattr(self, 'controller', None)
        if controller is not None:
            controller.show_notice(title, text, options)
        elif QMessageBox.question(self, title, text) == QMessageBox.Yes:
            options[0][1]()

    def choose_versions(self, apps, proceed):
        """Ask Flatpak or native for each program that has both; proceed receives the chosen versions."""
        password = PASSWORD_NOTE and '\n\n' + PASSWORD_NOTE.strip()

        def chosen(app, option): return dict(app, options=None, **option)

        def same(kind):
            proceed([next((chosen(app, option) for option in app.get('options') or () if version_kind(option) == kind), app)
                     for app in apps])

        def each(index=0, ready=()):
            if index == len(apps):
                proceed(list(ready)); return
            app = apps[index]
            if not app.get('options'):
                each(index + 1, (*ready, app)); return
            text = '\n\n'.join(version_text(app, option, not place) for place, option in enumerate(app['options']))
            self.ask_options(f'{app["title"]}: qual versão?', text + password, (
                *((version_kind(option), lambda option=option: each(index + 1, (*ready, chosen(app, option))))
                  for option in app['options']), ('Cancelar', lambda: None)))

        several = [app for app in apps if app.get('options')]
        if len(several) < 2:
            each(); return
        text = 'Estes programas têm versão nativa e em Flatpak: ' + ', '.join(app['title'] for app in several) + '.'
        single = [app['title'] for app in apps if app not in several]
        if single: text += '\n\nCom uma versão só: ' + ', '.join(single) + '.'
        text += ''.join('\n\n' + FLATPAK_NOTES[app['title']] for app in several if app['title'] in FLATPAK_NOTES)
        first = version_kind(several[0]['options'][0])
        kinds = (first, 'Flatpak' if first == 'Nativo' else 'Nativo')
        self.ask_options(f'Instalar {len(apps)} programas: qual versão?', text + password, (
            *((kind, lambda kind=kind: same(kind)) for kind in kinds), ('Um a um', each), ('Cancelar', lambda: None)))

    def offer_restart(self, title='Reiniciar o PC agora?', text=''):
        def restart():
            if self.busy or self.waiting(): return
            result = subprocess.run(['/usr/bin/systemctl', 'reboot'], capture_output=True, text=True)
            if result.returncode: self.report('Não foi possível reiniciar: ' + result.stderr.strip())
        self.ask(title, text + 'Salve seus arquivos antes: o computador reinicia na hora.', 'Sim', restart, 'Não')

    def filtered(self):
        return bool(self.search.text()) or self.shown != 'all'

    def show_only(self, key):
        self.shown = key
        self.filters[key].setChecked(True)
        self.filter_cards()
        self.scroll.verticalScrollBar().setValue(0)

    def reset_view(self):
        """The whole list again, from the top."""
        self.close_config()
        self.search.clear()
        self.show_only('all')

    def selected_ids(self): return [key for key, check in self.checks.items() if check.isChecked()]

    def selection_changed(self):
        count = len(self.selected_ids())
        self.selected_text.setText('Marque os programas que deseja instalar' if not count else
                                   '1 programa selecionado' if count == 1 else f'{count} programas selecionados')
        self.clear.setVisible(count > 0)
        self.install_selected.setVisible(count > 0)
        self.install_selected.setEnabled(count > 0 and not self.busy and not self.catalog_stale and self.process is None)
        self.selection.setVisible(count > 0 or self.shown == 'available' and len(self.checks) > 1)

    def select_available(self, checked):
        if self.busy: return
        for app, card in self.card_widgets:
            check = self.checks.get(app['id'])
            if check and (not checked or not card.isHidden()):
                check.setChecked(checked)

    def filter_cards(self, *_):
        words = plain(self.search.text()).split()
        self.erase.setVisible(bool(self.search.text()))
        columns = self.columns or 3
        for column in range(4):
            self.grid.setColumnStretch(column, int(column < columns))
        count = dict.fromkeys(self.filters, 0)
        # What is already in the computer first, so blue and purple never mix.
        for app, card in sorted(self.card_widgets, key=lambda item: not item[0]['installed']):
            text = plain(' '.join((app['title'], app['name'], app['description'])))
            groups = ('all', 'installed' if app['installed'] else 'available') if all(word in text for word in words) else ()
            self.grid.removeWidget(card)
            if self.shown in groups:
                self.grid.addWidget(card, count[self.shown] // columns, count[self.shown] % columns)
            card.setVisible(self.shown in groups)
            for group in groups: count[group] += 1
        for key, label in self.FILTERS:
            self.filters[key].setText(f'{label} {count[key]}' if self.card_widgets else label)
        self.arrange_header()  # The numbers change the width of the filters.
        self.empty.setText(f'Nenhum programa encontrado para “{self.search.text().strip()}”.' if words else
                           'Todos os programas da lista já estão instalados.' if self.shown == 'available' else
                           'Nenhum programa da lista está instalado.')
        empty = bool(self.card_widgets) and not count[self.shown]
        self.empty.setVisible(empty); self.scroll.setVisible(not empty)
        self.selection_changed()

    @staticmethod
    def updatable(app):
        """Whether this program is updated alone, instead of together with the system."""
        if app['source'] in ('claude', 'extra'): return app['managed']
        # On Callas OS a native program never moves without the rest of the system.
        return app.get('updatable', app['source'] in ('flatpak', 'codex'))

    def newer(self, app):
        """Whether the last search found a newer version of this program."""
        found = self.updates or {}
        if not app['installed']: return False
        if app['id'] in found.get('central', ()): return True
        names = {app['name'], (app.get('removal') or {}).get('id')}
        kinds = ('flatpak',) if app['source'] == 'flatpak' else (('aur',) if self.system_paused() else ('native', 'aur')) if app['source'] in ('native', 'repo', 'aur') else ()
        return any(row['id'] in names for kind in kinds for row in found.get(kind, ()))

    def system_paused(self):
        return bool(getattr(self, 'controller', None) and self.controller.pauses.get(SystemUpdatePanel.what))

    @staticmethod
    def uninstaller(app):
        """(arguments, administrator, helper) that remove this program; None when it stays."""
        source, removal = app['source'], app.get('removal') or {}
        if source == 'claude':
            if not app['managed'] or not CLAUDE_SCRIPT.is_file(): return None
            return [str(CLAUDE_SCRIPT), '--remover'], False, shutil.which('bash') or '/bin/bash'
        if source == 'codex':
            return ['--remove', 'codex', 'callas-chat'], False, PERSONAL_UNINSTALL_HELPER
        if source == 'extra':
            return (['--remove', app['name']], False, EXTRAS_HELPER) if app['removable'] else None
        if source == 'plasmoid':
            return ['--uninstall'], False, WIDGET_HELPER
        if source == 'local':  # Put in the profile by the person: Discord or the Epic AppImage.
            return ['--remove', 'epic' if 'epic' in app['name'].casefold() else 'discord'], False, EXTRAS_HELPER
        if removal and not removal['blocked']:
            return (['--remove', removal['kind'], removal['id']],
                    removal['kind'] in ('native', 'flatpak-system'), UNINSTALL_HELPER)
        return None

    def program_card(self, app, selected):
        card = QFrame(self.cards, objectName='programCard')
        card.setProperty('here', app['installed'])
        card.setMinimumWidth(1)  # Every column keeps the same width, whatever the text.
        card.setFixedHeight(76)
        line = QHBoxLayout(card)
        line.setContentsMargins(14, 0, 10, 0); line.setSpacing(6)
        picture = option_icon('codex') if app['source'] == 'codex' else default_app_icon(app['icon'])
        line.addWidget(card_picture(picture)); line.addSpacing(8)
        names = QVBoxLayout(); names.setSpacing(1)
        source = {'repo': 'Arch', 'aur': 'AUR', 'flatpak': 'Flatpak',
                  'native': 'Nativo', 'local': 'Instalado por você',
                  'plasmoid': 'Widget do Plasma', 'codex': 'Perfil do usuário',
                  'claude': 'Anthropic', 'extra': app.get('origin', '')}[app['source']]
        system = app['source'] == 'native' and app.get('removal', {}).get('blocked') and not self.updatable(app)
        if system: source = 'Do sistema'
        if app.get('options'): source = ' ou '.join(map(version_kind, app['options']))
        version = app['version'] if app['installed'] and app['version'] != 'Não informada' else ''
        pending = app.get('pending')
        if pending: version = 'sai ao reiniciar' if pending == 'remove' else 'falta reiniciar'
        # The origin and the whole description stay one hover away.
        card.setToolTip('\n'.join(filter(None, (app['description'], f'{source} · {version}' if version else source))))
        first = QHBoxLayout(); first.setSpacing(8)
        first.addWidget(NameLabel(app['title'], objectName='programTitle'))
        first.addWidget(VersionLabel(version, objectName='programInfo'), 1, Qt.AlignBottom)
        names.addStretch(1); names.addLayout(first)
        names.addWidget(ElidedLabel(app['description'], objectName='programText')); names.addStretch(1)
        line.addLayout(names, 1); line.addSpacing(4)
        if not app['installed'] and not pending and app['source'] not in ('codex', 'claude', 'extra'):
            check = ProgramCheck()
            check.setAccessibleName('Selecionar ' + app['title'])
            check.setToolTip('Selecionar para instalar vários de uma vez')
            def mark(checked, frame=card):
                frame.setProperty('chosen', checked)
                frame.style().unpolish(frame); frame.style().polish(frame)
            check.toggled.connect(mark)
            check.setChecked(app['id'] in selected)
            self.checks[app['id']] = check
            check.toggled.connect(self.selection_changed)
            line.addWidget(check)
        configure = app['source'] == 'plasmoid' or app.get('configure', False)
        apply = app.get('apply', False)  # Installed, but the person chose another one in the system.
        background = app['source'] == 'extra' and not configure and not app['desktop'] and not apply
        primary = QPushButton(('Configurar' if configure else 'Aplicar' if apply else 'Em uso' if background else 'Abrir')
                              if app['installed'] else 'Instalar', objectName='open' if app['installed'] else 'install')
        if pending: primary.setText('Reiniciar')
        primary.setAccessibleName(primary.text() + ' ' + app['title'])
        if background and app['installed']:
            primary.setEnabled(False)
            primary.setToolTip('Funciona sozinho, sem janela para abrir.')
        elif system:
            primary.setToolTip(f'Vem com o sistema: é atualizado em Atualizar e não pode ser removido.')
        primary.clicked.connect(lambda checked=False, item=app: self.launch_or_install(item))
        primary.setMinimumWidth(82)
        updates = app['installed'] and not system and (self.updatable(app) or app['source'] in ('native', 'repo', 'aur'))
        removes = app['installed'] and not system and (
            self.uninstaller(app) or app['source'] in ('repo', 'aur', 'flatpak') and not app.get('removal'))
        if pending: updates, removes = False, pending == 'install'
        if updates:
            # Only on screen when there is a newer version; the list of them is in Atualizar programas.
            update = card.update_action = QPushButton('Atualizar', objectName='cardUpdate')
            update.setAccessibleName('Atualizar ' + app['title'])
            update.clicked.connect(lambda checked=False, item=app: self.update_program(item))
            update.setVisible(self.newer(app))
            line.addWidget(update)
        line.addWidget(primary)
        if removes:
            remove = QPushButton(option_icon('edit-delete'), '', objectName='cardRemove')
            remove.setIconSize(QSize(18, 18)); remove.setFixedSize(34, 34)
            remove.setToolTip('Desinstalar'); remove.setAccessibleName('Desinstalar ' + app['title'])
            remove.clicked.connect(lambda checked=False, item=app: self.uninstall_program(item))
            line.addWidget(remove)
        elif app['installed']:
            line.addSpacing(40)  # The buttons of a column stay aligned.
        return card

    def mark_newer(self):
        for app, card in self.card_widgets:
            button = getattr(card, 'update_action', None)
            if button is not None: button.setVisible(self.newer(app))
        self.changed.emit()

    def check_updates(self, force=False):
        """Ask in the background what has a newer version. The list stays free to use, and a failure changes nothing."""
        if self.checking is not None or self.busy or not EXTRAS_HELPER.is_file(): return
        if not force and self.checked_at is not None and time.monotonic() - self.checked_at < self.UPDATES_INTERVAL: return
        process = self.checking = QProcess(self)

        def finished(code, *_):
            if self.checking is not process: return
            self.checking = None
            output = bytes(process.readAllStandardOutput())
            process.deleteLater()
            try:
                found = json.loads(output) if code == 0 else None
                if not isinstance(found, dict): raise ValueError('Resposta inválida')
            except ValueError:
                # Someone is waiting for the answer in Atualizar programas.
                if force: self.updates = {'failed': ['as versões novas']}
                self.changed.emit()
                return
            self.found_updates(found)
        process.finished.connect(finished)
        process.errorOccurred.connect(lambda value: finished(1) if value == QProcess.FailedToStart else None)
        command = helper_command(EXTRAS_HELPER, '--atualizacoes')
        process.start(command[0], command[1:]); process.closeWriteChannel()
        self.changed.emit()

    def stop_check(self):
        process, self.checking = self.checking, None
        if process is not None:
            process.blockSignals(True); process.kill(); process.waitForFinished(250); process.deleteLater()

    def found_updates(self, found):
        version = codex_installed_version()
        if version and version < tuple(map(int, CODEX_TARGET_VERSION.split('.'))): found['central'].append('codex')
        self.updates = found; self.checked_at = time.monotonic()
        self.mark_newer()

    def reload_all(self):
        self.refresh()
        self.check_updates(force=True)

    def render_cards(self):
        selected = set(self.selected_ids())
        position = self.scroll.verticalScrollBar().value()
        for _, card in self.card_widgets: card.deleteLater()
        self.checks = {}
        while self.grid.count(): self.grid.takeAt(0)
        self.card_widgets = [(app, self.program_card(app, selected)) for app in self.apps]
        self.filter_cards()
        # The new cards only have their size after the layout runs.
        QTimer.singleShot(0, self.scroll, lambda: self.scroll.verticalScrollBar().setValue(position))

    def launch_or_install(self, app):
        if self.busy: return
        if app.get('pending'):
            self.offer_restart(text=f'{app["title"]} ' + (
                'sai do sistema' if app['pending'] == 'remove' else 'aparece') + ' depois de reiniciar. ')
            return
        if not app['installed']:
            if app['source'] == 'extra' and app.get('options'):
                if not self.waiting(): self.choose_versions([app], self.install_chosen)
            elif app['source'] in ('codex', 'claude', 'extra'):
                self.change_program(app, 'Instalar', confirmed=False)
            else:
                self.install_ids([app['id']])
            return
        if app.get('apply'):
            self.change_program(app, 'Aplicar', confirmed=True)
            return
        if app['source'] == 'plasmoid' or app.get('configure'):
            self.show_config(app)
            return
        try:
            if app['source'] == 'codex':
                command = [str(codex_launcher())]
            elif app['source'] == 'claude':
                command = [app['desktop']]
            elif app['source'] == 'flatpak':
                command = ['/usr/bin/flatpak', 'run', *([] if PORTABLE else ['--system']), app['name']]
            elif app['source'] in ('native', 'local', 'extra') or PORTABLE and app['source'] == 'aur':
                if not app['desktop']:
                    raise ValueError(f'Atalho de {app["title"]} indisponível no menu do sistema.')
                command = ['/usr/bin/gio', 'launch', app['desktop']]
            else:
                command = ['/usr/bin/gio', 'launch', app_desktop_entry(app)]
            subprocess.Popen(command, start_new_session=True)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            self.report(str(exc))

    def waiting(self):
        controller = getattr(self, 'controller', None)
        return controller is not None and controller.wait_for_operation()

    def update_program(self, app):
        if self.busy or not app['installed'] or self.waiting(): return
        if self.updatable(app):
            self.change_program(app, 'Atualizar', confirmed=False)
        elif getattr(self, 'controller', None):
            self.ask('Atualizado junto com o sistema',
                     f'{app["title"]} recebe versões novas quando o sistema é atualizado, em Atualizar. Abrir agora?',
                     'Abrir', lambda: self.controller.open_system_update())

    def go_back(self):
        """An update of a program goes on by itself, so this page can always be left."""
        controller = getattr(self, 'controller', None)
        if controller is not None: controller.navigate('home')
        else: self.reject()

    # What has a newer version

    def alone(self):
        """[(row, action)] of what is updated right here, without moving the system."""
        found = self.updates or {}
        known = {app['id']: app for app in self.apps}
        rows = [(dict(app, kind='Flatpak'), lambda app=app: self.update_flatpak(app)) for app in found.get('flatpak', ())]
        # Outside Callas OS the update of the system does not reach the AUR; only the programs of the list are known here.
        rows += [(dict(app, kind='AUR'), lambda app=app: self.change_program(known['aur:' + app['id']], 'Atualizar', confirmed=True))
                 for app in found.get('aur', ()) if 'aur:' + app['id'] in known]
        rows += [(dict(known[key], kind=known[key].get('origin') or 'Central', new=''),
                  lambda key=key: self.change_program(known[key], 'Atualizar', confirmed=not (key == 'claude' and claude_tasks())))
                 for key in found.get('central', ()) if key in known]
        return rows

    def update_row(self, app, action=None):
        card = QFrame(objectName='card'); card.setMinimumWidth(1)
        line = QHBoxLayout(card); line.setContentsMargins(12, 9, 10, 9); line.setSpacing(12)
        icon = QLabel(); icon.setFixedSize(32, 32)
        name = app.get('icon', '')
        picture = QIcon(name) if name.startswith('/') else option_icon('codex') if name == 'codex' else default_app_icon(name)
        icon.setPixmap(picture.pixmap(32, 32)); line.addWidget(icon)
        words = QVBoxLayout(); words.setSpacing(1)
        title = ElidedLabel(app['title'], objectName='programTitle'); title.setTextFormat(Qt.PlainText)
        words.addWidget(title)
        old, new = app.get('version', ''), app.get('new', '')
        change = 'tem versão nova' if action and not new else f'{old} para {new}' if old and new and old != new else f'versão {new or old}' if new or old else ''
        words.addWidget(ElidedLabel(app['kind'] + (' · ' + change if change else ''), objectName='programInfo'))
        line.addLayout(words, 1)
        if action is not None:
            button = QPushButton('Atualizar', objectName='open')
            button.setAccessibleName('Atualizar ' + app['title'])
            button.clicked.connect(lambda: action())
            line.addWidget(button)
        return card

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange_header()

    def update_flatpak(self, app):
        if self.busy or self.waiting(): return
        self.begin(f'Atualizando {app["title"]}…', f'Atualizar {app["title"]}')

        def finished(code, output, error):
            if not write_log(f'Atualizar: {app["title"]} | flatpak:{app["id"]}\nCódigo: {code}\n{output}\n{error}'):
                self.details.appendPlainText('Não foi possível salvar o log em Documentos.')
            lines = (error or output).strip().splitlines()
            if code: self.show_details(True)
            self.refresh(message=f'{app["title"]} atualizado.' if not code else
                         f'{app["title"]} não foi atualizado. {lines[-1] if lines else ""}'.strip())
        if PORTABLE or app['scope'] == 'user':
            self.run_helper(['update', '--' + app['scope'], '--assumeyes', 'app/' + app['id']], False,
                            finished, helper=shutil.which('flatpak') or '/usr/bin/flatpak', stream=True)
        else:
            self.run_helper(['--update', pwd.getpwuid(os.getuid()).pw_name, 'flatpak:' + app['id']], True, finished)

    def update_all(self, confirmed=False):
        """Everything of the list that does not depend on the system, one source at a time."""
        if self.busy or self.waiting(): return
        found = self.updates or {}
        known = {app['id'] for app in self.apps}
        central = [key for key in found.get('central', ()) if key in known]
        steps = []
        if found.get('flatpak') or found.get('parts'):
            steps.append(('Flatpaks', ['--flatpak-update'], False, PORTABLE_HELPER) if PORTABLE else
                         ('Flatpaks', ['--manual', 'flatpaks'], True, BACKEND))
        aur = ['aur:' + app['id'] for app in found.get('aur', ()) if 'aur:' + app['id'] in known]
        if aur: steps.append(('programas do AUR', ['--update', pwd.getpwuid(os.getuid()).pw_name, *aur], True, None))
        titles = {app['id']: app['title'] for app in self.apps}
        steps += [(titles[key], ['--install', key.partition(':')[2]], False, EXTRAS_HELPER)
                  for key in central if key.startswith('extra:')]
        if 'claude' in central and CLAUDE_SCRIPT.is_file():
            tasks = claude_tasks()
            if tasks and not confirmed:
                self.ask('O Claude está trabalhando', f'{claude_busy_text(tasks)}\n\nPara atualizar, a Central fecha o Claude '
                         'e abre de novo. O que está em andamento será interrompido.', 'Atualizar mesmo assim',
                         lambda: self.update_all(True))
                return
            steps.append(('Claude Code', [str(CLAUDE_SCRIPT)], False, shutil.which('bash') or '/bin/bash'))
        if 'codex' in central:
            steps.append(('Codex', [str(Path(__file__).resolve()), '--update-codex-program'], False, '/usr/bin/python3'))
        if not steps:
            self.report('Nada para atualizar aqui.'); return
        self.begin('', 'Atualizar programas')
        failed = []

        def step(index):
            if index == len(steps):
                self.show_details(bool(failed))
                result = 'Não foram atualizados: ' + '; '.join(failed) if failed else 'Programas atualizados.'
                if not write_log(f'Atualizar: programas\nCódigo: {int(bool(failed))}\n{self.details.toPlainText()}\n{result}'):
                    self.details.appendPlainText('Não foi possível salvar o log em Documentos.')
                self.refresh(message=result)
                return
            name, arguments, privileged, helper = steps[index]
            self.meter = Progress()
            self.report(f'Atualizando {name}… ({index + 1} de {len(steps)})')

            def finished(code, output, error):
                if code:
                    lines = (error or output).strip().splitlines()
                    failed.append(lines[-1].removeprefix('Não foram atualizados: ') if lines else name)
                step(index + 1)
            self.run_helper(arguments, privileged, finished, helper=helper, stream=True)
        step(0)

    def uninstall_program(self, app, confirmed=False):
        if self.busy or not (app['installed'] or app.get('pending')) or self.waiting(): return
        command = self.uninstaller(app)
        if command is None:
            # Installed, but this list does not know how: the complete uninstaller does.
            self.open_uninstall()
            page = getattr(getattr(self, 'controller', None), 'active_page', None)
            if isinstance(page, UninstallDialog): page.search.setText(app['title'])
            return
        arguments, privileged, helper = command
        if not confirmed:
            text = 'Feche o programa antes de continuar. Seus arquivos e configurações pessoais serão preservados.'
            if privileged: text += PASSWORD_NOTE
            if app.get('restart') and app['installed']: text += '\n\nEle só sai do sistema depois de reiniciar o PC.'
            if not PORTABLE and app.get('removal'): text += '\n\nO Callas OS Update respeita esta escolha.'
            self.ask(f'Desinstalar {app["title"]}?', text, 'Desinstalar', lambda: self.uninstall_program(app, True))
            return
        self.begin(f'Desinstalando {app["title"]}…', f'Desinstalar {app["title"]}')

        def removed(code, output, error):
            if not write_log(f'Desinstalar: {app["title"]} | {app["id"]}\nCódigo: {code}\n{output}\n{error}'):
                self.details.appendPlainText('Não foi possível salvar o log em Documentos.')
            lines = (error or output).strip().splitlines()
            if code: self.show_details(True)
            restart = not code and RESTART_MARK in output
            self.refresh(message=f'{app["title"]} sai do sistema quando você reiniciar. Seus dados pessoais foram preservados.'
                         if restart else
                         f'{app["title"]} desinstalado. Seus dados pessoais foram preservados.' if not code else
                         f'{app["title"]} não foi desinstalado. {lines[-1] if lines else ""}'.strip())
            if restart: self.offer_restart(text=f'{app["title"]} só sai do sistema depois de reiniciar. ')
        self.run_helper(arguments, privileged, removed, helper=helper, stream=True)

    def ask_missing(self, apps, proceed):
        """Ask before downloading what these programs need; False when nothing is missing."""
        missing = {item['id']: item for app in apps for item in app.get('missing') or ()}
        if not missing:
            return False
        names = ' e '.join(item['name'] for item in missing.values())
        title = 'Falta uma dependência' if len(missing) == 1 else 'Faltam dependências'
        text = '\n'.join(item['text'] for item in missing.values())
        text += f'\n\nDeseja baixar {names} agora? Em seguida, a Central continua com: '
        text += ', '.join(app['title'] for app in apps) + '.' + PASSWORD_NOTE
        text += program_notices(apps)

        def ready(code, output, error):
            last = ((error or output).strip().splitlines() or [''])[-1]
            self.keep_record('Instalar ' + names, code, last, output + '\n' + error)
            if code:
                self.show_details(True)
                self.refresh(message=((error or output).strip().splitlines() or ['A dependência não foi instalada.'])[-1])
            else:
                proceed()

        def download():
            self.begin(f'Baixando {names}…', 'Instalar ' + names)
            self.run_helper(['--dependencies', *missing], False, ready, helper=EXTRAS_HELPER, stream=True)

        controller = getattr(self, 'controller', None)
        if controller is not None:
            controller.show_notice(title, text, (('Sim', download), ('Não', lambda: None)))
        elif QMessageBox.question(self, title, text) == QMessageBox.Yes:
            download()
        return True

    def change_program(self, app, action, *, confirmed):
        if self.busy or self.waiting(): return
        title = f'{action} {app["title"]}'
        if not confirmed and self.ask_missing([app], lambda: self.change_program(app, action, confirmed=True)):
            return
        # An item without a notice is small, free of questions and undone by Desinstalar: one click is enough.
        if not confirmed and (app['source'] != 'extra' or app['notice']):
            text = (app['notice']
                    if app['source'] == 'extra' else
                    'Se o Claude estiver aberto, a Central o fecha, instala a atualização e abre de novo. '
                    'O que ele estiver fazendo nesse momento é interrompido.'
                    if action == 'Atualizar' and app['source'] == 'claude' else
                    'Feche o programa antes de atualizar.'
                    if action == 'Atualizar' else
                    f'O download tem cerca de 190 MB e vem direto da Anthropic. '
                    'É preciso ter uma conta, e o Claude Code exige um plano pago.' +
                    (' A senha de administrador pode ser pedida para preparar o sistema.' if PORTABLE else '')
                    if app['source'] == 'claude' else
                    'O ditado baixa um modelo de voz de aproximadamente 1,5 GB.')
            tasks = claude_tasks() if app['source'] == 'claude' and action == 'Atualizar' else []
            if tasks:
                self.ask('O Claude está trabalhando', f'{claude_busy_text(tasks)}\n\n'
                         'Para atualizar, a Central fecha o Claude e abre de novo. O que está em andamento será '
                         'interrompido. Tem certeza que deseja atualizar?', 'Atualizar mesmo assim',
                         lambda: self.change_program(app, action, confirmed=True))
                return
            self.ask(title + '?', text, action, lambda: self.change_program(app, action, confirmed=True))
            return
        self.begin({'Atualizar': 'Atualizando ', 'Aplicar': 'Aplicando '}.get(action, 'Instalando ') + app['title'] + '…', title)

        def finished(code, output, error):
            summary = (error or output).strip().splitlines()
            if code and 'Use --list ou --restore' in error:
                message = 'Execute Callas OS Update para habilitar a atualização individual nesta máquina.'
            elif code:
                message = f'{title}: {summary[-1]}' if summary else title + ' falhou.'
            else:
                message = (output.strip().splitlines() or [title + ' concluído.'])[-1]
            self.keep_record(title, code, message, output + '\n' + error)
            if code: self.show_details(True)
            self.refresh(message=message)

        if app['source'] == 'codex':
            mode = '--update-codex-program' if action == 'Atualizar' else '--install-codex'
            self.run_helper([str(Path(__file__).resolve()), mode], False, finished,
                            helper='/usr/bin/python3', stream=True)
        elif app['source'] == 'claude':
            if not CLAUDE_SCRIPT.is_file():
                finished(1, '', 'Atualize a Central para habilitar o Claude Code.'); return
            self.run_helper([str(CLAUDE_SCRIPT)], False, finished, helper=shutil.which('bash') or '/bin/bash', stream=True)
        elif app['source'] == 'extra':
            self.run_helper(['--cursor'] if action == 'Aplicar' else ['--install', app['name']], False, finished,
                            helper=EXTRAS_HELPER, stream=True)
        else:
            user = pwd.getpwuid(os.getuid()).pw_name
            self.run_helper(['--update', user, app['id']], True, finished)

    def set_busy(self, busy):
        self.busy = busy
        for widget in (self.cards, self.search, *self.filters.values(), self.select_all, self.clear, self.reload,
                       self.uninstall_button): widget.setEnabled(not busy)
        self.dismiss.setVisible(not busy)
        self.progress.setVisible(busy)
        if busy: self.meter_timer.start()
        else: self.meter_timer.stop(); self.numbers.hide()
        if not busy: self.set_catalog_controls()
        self.selection_changed()
        for page in self.config_pages.values(): page.setEnabled(not busy)
        self.changed.emit()

    def show_config(self, app):
        if self.busy or not app['installed']: return
        page = self.config_pages.get(app['name'])
        if page is None:
            page = {'smart-video': VideoConfigPage, 'nvibrant': VibranceConfigPage, 'relogio-jogos': CornerClockPage,
                    'relogio-japones': lambda owner: ClockConfigPage(
                        owner, 'Relógio Japonês', ('--clock', 'japones'),
                        (('pequeno', 'Pequeno'), ('medio', 'Médio'), ('grande', 'Grande'))),
                    }.get(app['name'], ClockConfigPage)(self)
            self.config_pages[app['name']] = page
            self.stack.addWidget(page)
        self.stack.setCurrentWidget(page); page.refresh()

    def close_config(self):
        if not self.busy: self.stack.setCurrentWidget(self.content)

    def run_helper(self, args, privileged, callback, *, helper=None, stream=False, background=False):
        if self.process is not None: return
        helper = helper or DEFAULTS_HELPER
        if not Path(helper).is_file():
            callback(1, '', 'Execute Callas OS Update para disponibilizar esta função.'); return
        process = QProcess(self)
        self.process = process
        if background:
            self.set_catalog_controls()
        else:
            self.set_busy(True)
        output = []; error = []; finished_once = False
        env = QProcessEnvironment.systemEnvironment(); env.remove('CALLAS_KERNEL_UPDATE_CONTEXT')
        env.insert('PYTHONUNBUFFERED', '1')
        env.insert('CALLAS_PROGRESS', '1')
        env.insert('SUDO_ASKPASS', str(Path(__file__).resolve().with_name('callas-update-askpass')))
        process.setProcessEnvironment(env)
        shown = privileged or stream
        master = slave = notifier = None
        if shown:
            # In a terminal, pacman and Flatpak say how much arrived and how fast.
            env.insert('TERM', 'xterm'); env.insert('COLUMNS', '120')
            process.setProcessEnvironment(env)
            try:
                master, slave = pty.openpty()
                fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 30, 120, 0, 0))
                os.set_blocking(master, False)
                process.setStandardOutputFile(os.ttyname(slave))
            except OSError: pass
        decoders = {id(kept): codecs.getincrementaldecoder('utf-8')('replace') for kept in (output, error)}
        readers = {id(kept): OutputReader(self.meter) for kept in (output, error)}

        def take(kept, data, last=False):
            text = decoders[id(kept)].decode(data, last)
            if shown:
                text = readers[id(kept)].feed(text) + (readers[id(kept)].rest() if last else '')
                self.details.moveCursor(QTextCursor.MoveOperation.End); self.details.insertPlainText(text)
            kept.append(text)

        def read_stdout():
            data = bytes(process.readAllStandardOutput())
            while master is not None:
                try: piece = os.read(master, 65536)
                except OSError: break  # Nothing more for now.
                if not piece: break
                data += piece
            take(output, data)
        def read_stderr(): take(error, bytes(process.readAllStandardError()))
        process.readyReadStandardOutput.connect(read_stdout); process.readyReadStandardError.connect(read_stderr)
        if master is not None:
            notifier = QSocketNotifier(master, QSocketNotifier.Read, self)
            notifier.activated.connect(lambda *_: read_stdout())
        def finished(code, *_):
            nonlocal finished_once
            if finished_once: return
            finished_once = True; read_stdout(); read_stderr()
            if notifier is not None: notifier.setEnabled(False); notifier.deleteLater()
            for end in (master, slave):
                if end is not None: os.close(end)
            for kept in (output, error): take(kept, b'', True)
            self.process = None
            process.deleteLater()
            if background:
                self.set_catalog_controls()
            else:
                self.set_busy(False)
            callback(code, ''.join(output), ''.join(error))
        process.finished.connect(finished)
        process.errorOccurred.connect(lambda value: finished(1) if value == QProcess.FailedToStart else None)
        argv = helper_command(helper, *args)
        # The portable helper asks for authorization only when a package needs it.
        if privileged and not PORTABLE: argv = ['/usr/bin/sudo', '-A', '--', *argv]
        process.start(argv[0], argv[1:]); process.closeWriteChannel()

    def set_catalog_controls(self):
        available = self.process is None and not self.catalog_stale
        for widget in (self.cards, self.select_all, self.clear):
            widget.setEnabled(available)
        self.reload.setEnabled(self.process is None)
        self.selection_changed()

    def stop_catalog_query(self):
        if self.process is not None and not self.busy:
            process = self.process
            self.process = None
            process.blockSignals(True)
            process.kill()
            process.waitForFinished(250)
            process.deleteLater()

    def refresh(self, *_, message=''):
        if self.busy: return
        if message: self.work = ''  # It ended, and its record is saved.
        if self.process is not None:
            self.refresh_pending = True
            return
        if message: follow_epic()  # A program was installed, updated or removed.
        # A result stays readable while the list is read again.
        self.reload.setText('Recarregando…')
        if message or not self.apps: self.report(message or 'Consultando programas instalados…')
        def loaded(code, output, error):
            if code: show(code, output, error, [])
            else: with_extras(self, lambda extras: show(code, output, error, extras))

        def show(code, output, error, extras):
            try:
                if code: raise RuntimeError(error or 'Não foi possível consultar o catálogo.')
                apps = json.loads(output)
                if not isinstance(apps, list): raise ValueError('Catálogo inválido')
                launcher = codex_launcher()
                installed = launcher.is_file() and os.access(launcher, os.X_OK)
                version = codex_installed_version() if installed else None
                codex = dict(id='codex', name='codex', title='Codex', icon='codex', source='codex',
                             description='Cliente Codex para Linux', installed=installed,
                             version='.'.join(map(str, version)) if version else '')
                # The Codex installer prepares Arch dependencies.
                extra = [codex] if installed or not PORTABLE else []
                apps = join_versions(apps, extras)
                pinned = [app for app in extras if app['name'] == 'smart-video']
                extra += [app for app in extras if app not in pinned]
                rows = [claude_program(), *pinned, *sorted([*apps, *extra], key=lambda app: app['title'].casefold())]
                if rows != self.apps:
                    self.apps = rows
                    self.render_cards()
                    search = getattr(getattr(self, 'controller', None), 'search', None)
                    if search is not None and search.hasFocus() and search.text(): search.search()
                self.catalog_stale = False
                self.report(message)
                # Desinstalar aplicativos opens with its list ready, also after something changed here.
                removable = getattr(getattr(self, 'controller', None), 'removable', None)
                if removable is not None and (message or removable.apps is None): removable.refresh()
            except (ValueError, RuntimeError) as exc:
                self.report(str(exc))
                self.catalog_stale = True
            self.reload.setText('Recarregar lista')
            self.set_catalog_controls()
            self.changed.emit()
            if self.refresh_pending:
                self.refresh_pending = False
                self.refresh(message=message)
            elif message:
                self.check_updates(force=True)  # Something was just installed, updated or removed.

        def local_loaded(code, output, error):
            if code and 'Use --list ou --restore' in error:
                self.run_helper(['--list'], False, loaded, background=True)
            else:
                loaded(code, output, error)

        self.run_helper(['--list-local'], False, local_loaded, background=True)

    def install_checked(self): self.install_ids(self.selected_ids())

    def install_ids(self, ids, confirmed=False):
        if self.busy or not ids or self.waiting(): return
        selected = [app for app in self.apps if app['id'] in ids and not app['installed']]
        if len(selected) != len(ids): return
        if not confirmed and any(app.get('options') for app in selected):
            self.choose_versions(selected, self.install_chosen)
        else:
            self.install_apps(selected, confirmed)

    def install_chosen(self, selected):
        """The question about the version already confirmed the installation; only what it did not say is asked."""
        def proceed():
            if selected[0]['source'] == 'extra': self.change_program(selected[0], 'Instalar', confirmed=True)
            else: self.install_apps(selected, True)
        if not self.ask_missing(selected, proceed):
            if program_notices(selected): self.install_apps(selected)
            else: proceed()

    def install_apps(self, selected, confirmed=False):
        if self.busy or self.waiting(): return
        ids = [app['id'] for app in selected]
        if not confirmed and self.ask_missing(selected, lambda: self.install_apps(selected, True)):
            return
        if not confirmed:
            one = len(selected) == 1
            text = '' if one else ', '.join(app['title'] for app in selected) + '.\n\n'
            text += PASSWORD_NOTE.strip()
            if not PORTABLE: text += 'O Callas OS Update volta a manter ' + ('este programa.' if one else 'estes programas.')
            notices = program_notices(selected)
            self.ask(f'Instalar {selected[0]["title"]}?' if one else f'Instalar {len(selected)} programas?',
                     text + notices, 'Sim' if notices else 'Instalar', lambda: self.install_apps(selected, True),
                     'Não' if notices else 'Cancelar')
            return
        what = selected[0]['title'] if len(selected) == 1 else f'{len(selected)} programas'
        self.begin(f'Instalando {what}…', 'Instalar ' + what)
        def installed(code, output, error):
            if not write_log('Restaurar: ' + ', '.join(ids) + f'\nCódigo: {code}\n' + output + '\n' + error):
                self.details.appendPlainText('Não foi possível salvar o log em Documentos.')
            if code: self.show_details(True)
            message = ('Instalação não concluída para todos os itens. Os detalhes mostram o motivo.' if code else
                       f'{selected[0]["title"]} instalado.' if len(selected) == 1 else f'{len(selected)} programas instalados.')
            waiting = [app['title'] for app in selected if app.get('restart')] if RESTART_MARK in output else []
            if waiting and not code: message += f' Reinicie o PC para usar: {", ".join(waiting)}.'
            self.refresh(message=message)
            if waiting: self.offer_restart(text=f'{", ".join(waiting)} só aparece depois de reiniciar. ')
        personal = [app['id'] for app in selected if app['source'] == 'plasmoid']
        packages = [app['id'] for app in selected if app['source'] != 'plasmoid']
        user = pwd.getpwuid(os.getuid()).pw_name
        if personal and packages:
            def packages_finished(code, output, error):
                def personal_finished(clock_code, clock_output, clock_error):
                    installed(code or clock_code, output+'\n'+clock_output, error+'\n'+clock_error)
                self.run_helper(['--restore', user, *personal], False, personal_finished)
            self.run_helper(['--restore', user, *packages], True, packages_finished)
        else:
            self.run_helper(['--restore', user, *ids], bool(packages), installed)

    def reject(self):
        if not self.busy: super().reject()

    def closeEvent(self, event):
        if self.busy: event.ignore()
        else: event.accept()


def removable_file(): return compiled_folder() / 'removable.json'


class RemovablePrograms(QObject):
    """What can be uninstalled. The last list is kept, so the page opens at once while a new one is read behind it."""
    changed = Signal()
    finished = Signal(str)  # The error, or nothing.
    FIELDS = {'kind', 'id', 'name', 'source', 'blocked', 'reason'}

    def __init__(self, parent=None):
        super().__init__(parent)
        apps = read_json_file(removable_file(), None)
        valid = isinstance(apps, list) and all(isinstance(app, dict) and self.FIELDS <= app.keys() for app in apps)
        self.apps = apps if valid else None  # None: never read on this computer.
        self.process = None
        self.reading = self.again = False

    def refresh(self):
        # What is being read may be from before the change that asked for this.
        if self.reading: self.again = True; return
        self.reading = True
        self.run_helper(['--list-removable' if PORTABLE else '--list'], False, self.listed)

    def listed(self, code, output, error):
        if code: self.read(code, output, error, [])
        else: with_extras(self, lambda extras: self.read(code, output, error, extras))

    def read(self, code, output, error, extras):
        self.reading = False
        if self.again:
            self.again = False; self.refresh(); return
        try:
            if code: raise RuntimeError(error or 'Não foi possível consultar os aplicativos.')
            apps = json.loads(output)
            if not isinstance(apps, list): raise ValueError('Lista de aplicativos inválida.')
            apps += [dict(app, kind='extra', id=app['name'], name=app['title'], source=app['origin'], blocked=False,
                          reason='Remove este item e preserva seus arquivos e configurações pessoais.')
                     for app in extras if app['removable']]
            claude = claude_program()
            if claude['installed'] and claude['managed'] and CLAUDE_SCRIPT.is_file():
                apps = [app for app in apps if (app['kind'], app['id']) != ('native', claude['name'])]
                apps.append(dict(claude, kind='claude', name=claude['title'], source='Anthropic', blocked=False,
                                 reason='Remove o aplicativo. Preserva conversas e configurações.'))
            self.keep(sorted(apps, key=lambda app: app['name'].casefold()))
        except (ValueError, RuntimeError) as exc:
            self.finished.emit(str(exc)); return
        self.finished.emit('')

    def keep(self, apps):
        if apps == self.apps: return
        self.apps = apps
        path = removable_file()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as out:
                json.dump(apps, out, ensure_ascii=False)
            os.replace(out.name, path)
        except OSError as error:
            print(f'Não foi possível guardar a lista de aplicativos: {error}', file=sys.stderr)
        self.changed.emit()

    def forget(self, app):
        """It was just removed: do not wait for the next reading to take it away."""
        self.keep([other for other in self.apps or [] if (other['kind'], other['id']) != (app['kind'], app['id'])])

    def run_helper(self, args, privileged, callback, *, helper=None):
        helper = helper or UNINSTALL_HELPER
        if not Path(helper).is_file():
            callback(1, '', 'Atualize a Central pelo Callas OS Update para instalar o auxiliar de desinstalação.'); return
        process = self.process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment(); env.remove('CALLAS_KERNEL_UPDATE_CONTEXT')
        process.setProcessEnvironment(env)

        def finished(code, *_):
            if self.process is not process: return
            self.process = None
            output, error = (bytes(data()).decode('utf-8', 'replace')
                             for data in (process.readAllStandardOutput, process.readAllStandardError))
            process.deleteLater()
            callback(code, output, error)
        process.finished.connect(finished)
        process.errorOccurred.connect(lambda value: finished(1) if value == QProcess.FailedToStart else None)
        command = helper_command(helper, *args)
        process.start(command[0], command[1:]); process.closeWriteChannel()

    def stop(self):
        process, self.process = self.process, None
        self.reading = self.again = False
        if process is not None:
            process.blockSignals(True); process.kill(); process.waitForFinished(250); process.deleteLater()


class RemovalPanel(QFrame):
    """One stretch of the list, with its own names of columns."""
    def __init__(self):
        super().__init__(objectName='removalPanel')
        self.rows = QVBoxLayout(self); self.rows.setContentsMargins(1, 1, 1, 1); self.rows.setSpacing(0)
        head = QFrame(objectName='removalHead'); head.setFixedHeight(34)
        removal_line(head, None, *(QLabel(text, objectName='removalColumn') for text in ('Aplicativo', 'Versão', 'Origem', 'Situação')), None)
        self.rows.addWidget(head)


def removal_line(frame, icon, name, version, origin, situation, button):
    """The same columns in the names on top and in every program."""
    line = QHBoxLayout(frame); line.setContentsMargins(14, 0, 14, 0); line.setSpacing(12)
    for widget, share in ((name, 6), (version, 4), (origin, 5)):
        widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed); widget.setMinimumWidth(1)
    def cell(widget, width, side=Qt.AlignLeft):
        # An empty one takes the same place, or the columns of that line would move.
        box = QWidget(); box.setFixedWidth(width)
        inside = QHBoxLayout(box); inside.setContentsMargins(0, 0, 0, 0)
        if widget is not None: inside.addWidget(widget, 0, side | Qt.AlignVCenter)
        line.addWidget(box)
    cell(icon, 32)
    line.addWidget(name, 6); line.addWidget(version, 4); line.addWidget(origin, 5)
    cell(situation, 86); cell(button, 122, Qt.AlignRight)


class UninstallDialog(QDialog):
    """Keep inventory and package-manager work off the GUI thread."""
    # The same theme of the other areas in red: here things leave the computer, and it cannot look like Programas.
    ACCENT, LIGHT = '#ff98a6', ('#d8244a', '#8a3fb0')
    FILTERS = (('all', 'Todos'), ('apps', 'Aplicativos'), ('protected', 'Protegidos'))
    HINTS = {'apps': 'Seus arquivos pessoais são preservados, e nenhum outro programa sai junto.',
             'all': 'Seus arquivos pessoais são preservados. Os protegidos fazem parte do sistema e não podem sair por aqui.',
             'protected': 'Fazem parte do sistema: aqui é só consulta.'}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Desinstalar aplicativos — Central Callas OS')
        self.resize(parent.size() if parent else QSize(900, 770))
        self.setMinimumSize(690, 620)
        self.removable = getattr(parent, 'removable', None) or RemovablePrograms(self)
        self.apps = []
        self.process = None
        self._output = bytearray()
        self._error = bytearray()
        self.busy = False
        self.card_widgets = []; self.columns = 0; self.shown = 'apps'
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0)
        page = AreaPage(objectName='removalPage'); root.addWidget(page)
        page.colors = self.LIGHT
        layout = QVBoxLayout(page); layout.setContentsMargins(24, 14, 24, 14); layout.setSpacing(12)
        self.header = WrappingHeader(); layout.addWidget(self.header)
        self.back = back_button(self.reject)
        self.emblem = QLabel(objectName='removalEmblem'); self.emblem.setFixedSize(38, 38); self.emblem.setAlignment(Qt.AlignCenter)
        self.emblem.setPixmap(option_icon('edit-delete', self.ACCENT).pixmap(20, 20))
        self.heading = QLabel('Desinstalar aplicativos', objectName='title'); self.heading.setContentsMargins(2, 0, 8, 0)
        self.search, self.erase = program_search('Buscar por nome, pacote ou origem', self.filter_apps, self.ACCENT)
        self.filter_group, self.filters = filter_buttons(self, self.FILTERS, self.shown, self.show_only)
        self.filter_group.hide()
        self.reload = QPushButton(option_icon('system-software-update', self.ACCENT), 'Recarregar lista', objectName='link')
        self.reload.clicked.connect(self.reload_list)
        self.hint = QLabel(self.HINTS[self.shown], objectName='programText'); self.hint.setWordWrap(True)
        self.hint.setContentsMargins(4, 0, 0, 0)
        layout.addWidget(self.hint)
        self.empty = QLabel('', objectName='subtitle')
        self.empty.setTextFormat(Qt.PlainText); self.empty.setAlignment(Qt.AlignHCenter | Qt.AlignTop); self.empty.setWordWrap(True)
        self.empty.setContentsMargins(0, 28, 0, 0); self.empty.hide()
        layout.addWidget(self.empty, 1)
        self.scroll = QScrollArea(objectName='programScroll')
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.viewport().installEventFilter(self)
        self.cards = QWidget()
        column = QVBoxLayout(self.cards); column.setContentsMargins(0, 0, 4, 0)
        sides = QHBoxLayout(); sides.setSpacing(16); column.addLayout(sides)
        column.addStretch(1)
        self.panels = [RemovalPanel(), RemovalPanel()]
        for panel in self.panels: sides.addWidget(panel, 1, Qt.AlignTop)
        self.scroll.setWidget(self.cards); see_through(self.scroll)
        layout.addWidget(self.scroll, 1)
        self.activity = QFrame(objectName='card')
        activity = QVBoxLayout(self.activity); activity.setContentsMargins(14, 8, 8, 8); activity.setSpacing(8)
        line = QHBoxLayout()
        self.status = QLabel('', objectName='feedback'); self.status.setWordWrap(True); self.status.setTextFormat(Qt.PlainText)
        line.addWidget(self.status, 1)
        self.details_button = QPushButton('Ver detalhes', objectName='quiet')
        self.details_button.clicked.connect(lambda: self.show_details(self.details.isHidden())); self.details_button.hide()
        line.addWidget(self.details_button)
        self.dismiss = QPushButton('Fechar', objectName='quiet'); self.dismiss.clicked.connect(lambda: self.report(''))
        line.addWidget(self.dismiss)
        activity.addLayout(line)
        self.progress = QProgressBar(); self.progress.setRange(0, 0); self.progress.setTextVisible(False); self.progress.hide()
        activity.addWidget(self.progress)
        self.details = QPlainTextEdit(); self.details.setReadOnly(True)
        self.details.setMaximumBlockCount(3000); self.details.setFixedHeight(125); self.details.hide()
        activity.addWidget(self.details)
        self.activity.hide()
        layout.addWidget(self.activity)
        self.asked = False
        self.removable.changed.connect(self.show_apps); self.removable.finished.connect(self.list_read)
        self.show_apps()
        QTimer.singleShot(0, self.refresh)

    def arrange_header(self):
        tools = [self.search] if self.filter_group.isHidden() else [self.search, self.filter_group]
        self.header.arrange(self.width() - 48, [self.back, self.emblem, self.heading], tools, [self.reload])

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange_header()

    def eventFilter(self, watched, event):
        if watched is self.scroll.viewport() and event.type() == QEvent.Resize:
            columns = 1 + (event.size().width() >= 1300)
            if self.columns != columns:
                self.columns = columns
                self.filter_apps()
        return super().eventFilter(watched, event)

    def report(self, text):
        """The strip under the list: what is running or how it ended."""
        self.status.setText(text)
        self.activity.setVisible(bool(text))
        if not text: self.show_details(False); self.details_button.hide()

    def show_details(self, visible):
        self.details.setVisible(visible)
        self.details_button.setText('Ocultar detalhes' if visible else 'Ver detalhes')

    def show_only(self, key):
        self.shown = key
        self.filters[key].setChecked(True)
        self.hint.setText(self.HINTS[key])
        self.filter_apps()
        self.scroll.verticalScrollBar().setValue(0)

    def app_row(self, app):
        """Icon, name, version, origin and situation in columns, with the button of that program at the end."""
        row = QFrame(self.cards, objectName='removalRow')
        row.setProperty('locked', app['blocked']); row.setFixedHeight(52)
        row.setToolTip(app['name'] + '\n' + app['id'] + '\n' + app['reason'])
        situation = QLabel('Protegido' if app['blocked'] else 'Aplicativo', objectName='situation')
        situation.setProperty('locked', app['blocked'])
        button = None
        if not app['blocked']:
            button = row.remove = QPushButton(option_icon('edit-delete', self.ACCENT), 'Desinstalar', objectName='uninstall')
            button.setAccessibleName('Desinstalar ' + app['name'])
            button.clicked.connect(lambda checked=False, item=app: self.uninstall(item))
        removal_line(row, card_picture(application_icon(app), 32), ElidedLabel(app['name'], objectName='programTitle'),
                     ElidedLabel(app.get('version') or '', objectName='programText'),
                     ElidedLabel(app['source'].replace(' — ', ' do '), objectName='programText'), situation, button)
        return row

    def render_cards(self):
        position = self.scroll.verticalScrollBar().value()
        for _, row in self.card_widgets: row.hide(); row.deleteLater()
        self.card_widgets = [(app, self.app_row(app)) for app in self.apps]
        self.filter_apps()
        # The new cards only have their size after the layout runs.
        QTimer.singleShot(0, self.scroll, lambda: self.scroll.verticalScrollBar().setValue(position))

    def filter_apps(self, *_):
        words = plain(self.search.text()).split()
        self.erase.setVisible(bool(self.search.text()))
        shown = []
        count = dict.fromkeys(self.filters, 0)
        # What can be removed first; the protected ones stay together at the end.
        for app, card in sorted(self.card_widgets, key=lambda item: item[0]['blocked']):
            text = plain(' '.join((app['name'], app['id'], app['source'])))
            groups = ('all', 'protected' if app['blocked'] else 'apps') if all(word in text for word in words) else ()
            for panel in self.panels: panel.rows.removeWidget(card)
            if self.shown in groups: shown.append(card)
            else: card.hide()
            for group in groups: count[group] += 1
        # Read down the first side and then down the second one.
        half = len(shown) if self.columns < 2 else (len(shown) + 1) // 2
        for position, card in enumerate(shown):
            self.panels[position >= half].rows.addWidget(card); card.show()
        self.panels[0].setVisible(bool(shown))
        # On a wide window the second side keeps its place, so the columns do not jump while searching.
        place = self.panels[1].sizePolicy(); place.setRetainSizeWhenHidden(self.columns > 1); self.panels[1].setSizePolicy(place)
        self.panels[1].setVisible(len(shown) > half)
        for key, label in self.FILTERS:
            self.filters[key].setText(f'{label} {count[key]}' if self.card_widgets else label)
        # Outside Callas OS only what can be removed is listed, so there is nothing to separate.
        self.filter_group.setVisible(any(app['blocked'] for app in self.apps))
        empty = bool(self.card_widgets) and not count[self.shown]
        self.empty.setText(f'Nada encontrado para “{self.search.text().strip()}”.' if words else 'Nada para mostrar aqui.')
        self.empty.setVisible(empty); self.scroll.setVisible(not empty)
        self.arrange_header()

    def set_busy(self, busy):
        self.busy = busy
        self.reload.setEnabled(not busy); self.back.setEnabled(not busy)
        self.cards.setEnabled(not busy); self.search.setEnabled(not busy); self.filter_group.setEnabled(not busy)
        self.dismiss.setEnabled(not busy)
        self.progress.setVisible(busy)

    def run_helper(self, args, privileged, callback, *, helper=None):
        if self.process is not None: return
        helper = helper or UNINSTALL_HELPER
        if not Path(helper).is_file():
            self.report('Atualize a Central pelo Callas OS Update para instalar o auxiliar de desinstalação.')
            self.set_busy(False); return
        self.set_busy(True)
        process = QProcess(self); self.process = process
        self._output = bytearray(); self._error = bytearray()
        env = QProcessEnvironment.systemEnvironment()
        env.remove('CALLAS_KERNEL_UPDATE_CONTEXT')
        env.insert('PYTHONUNBUFFERED', '1')
        env.insert('SUDO_ASKPASS', str(Path(__file__).resolve().with_name('callas-update-askpass')))
        process.setProcessEnvironment(env)
        process.readyReadStandardOutput.connect(lambda: self._output.extend(bytes(process.readAllStandardOutput())))
        process.readyReadStandardError.connect(lambda: self._error.extend(bytes(process.readAllStandardError())))
        done = False
        def finished(code, *_):
            nonlocal done
            if done: return
            done = True
            self._output.extend(bytes(process.readAllStandardOutput()))
            self._error.extend(bytes(process.readAllStandardError()))
            output = self._output.decode('utf-8', 'replace'); error = self._error.decode('utf-8', 'replace')
            self.process = None; process.deleteLater(); self.set_busy(False)
            callback(code, output, error)
        process.finished.connect(finished)
        process.errorOccurred.connect(lambda error: finished(1) if error == QProcess.FailedToStart else None)
        argv = helper_command(helper, *args)
        if privileged and not PORTABLE: argv = ['/usr/bin/sudo', '-A', '--', *argv]
        process.start(argv[0], argv[1:])
        process.closeWriteChannel()

    def show_apps(self):
        self.apps = self.removable.apps or []
        self.render_cards()

    def refresh(self):
        """Read again behind the list that is already on the screen. Only the very first reading has to say so."""
        self.reload.setText('Recarregando…'); self.reload.setEnabled(False)
        if self.removable.apps is None: self.report('Identificando aplicativos instalados…')
        self.removable.refresh()

    def reload_list(self):
        self.asked = True
        self.refresh()

    def list_read(self, error):
        self.reload.setText('Recarregar lista'); self.reload.setEnabled(not self.busy)
        # A list that is already here goes on being useful; the failure matters to who asked for a new one.
        if error and (self.asked or self.removable.apps is None): self.report(error)
        elif self.status.text() == 'Identificando aplicativos instalados…': self.report('')
        self.asked = False

    def uninstall(self, app, confirmed=False):
        if self.busy: return
        if getattr(self, 'controller', None) and self.controller.wait_for_operation(): return
        if app['blocked']:
            self.report(app['reason']); return
        admin = app['kind'] in ('native', 'flatpak-system')
        if not confirmed:
            confirmation = QMessageBox(self)
            confirmation.setWindowTitle('Confirmar desinstalação'); confirmation.setTextFormat(Qt.PlainText)
            confirmation.setText(f"Desinstalar {app['name']}?\n\nOrigem: {app['source']}\n{app['id']}\n{app['reason']}\n\n"
                                 'Feche o aplicativo antes de continuar. Seus dados pessoais serão preservados.\n' +
                                 ('' if PORTABLE else 'O Callas OS Update respeitará esta escolha.') +
                                 ('\nA autorização administrativa será solicitada se necessário.' if admin and PORTABLE else ''))
            confirmation.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            confirmation.setDefaultButton(QMessageBox.No)
            confirmation.button(QMessageBox.Yes).setText('Desinstalar')
            confirmation.button(QMessageBox.No).setText('Cancelar')
            if getattr(self, 'controller', None):
                self.controller.confirm_action(confirmation.windowTitle(), confirmation.text(), lambda: self.uninstall(app, True), 'Desinstalar')
                confirmation.deleteLater(); return
            if confirmation.exec() != QMessageBox.Yes: return
        self.details.clear(); self.show_details(False); self.details_button.show()
        self.report('Desinstalando ' + app['name'] + '…')
        def removed(code, output, error):
            self.details.setPlainText((output + '\n' + error).strip())
            if not write_log(f"Desinstalar: {app['name']} | {app['kind']} | {app['id']}\nCódigo: {code}\n{output}\n{error}"):
                self.details.appendPlainText('Não foi possível salvar o log em Documentos.')
            if code:
                self.report('Desinstalação não concluída. A autorização pode ter sido cancelada. Veja os detalhes.')
                self.show_details(True)
                if not getattr(self, 'controller', None):
                    QMessageBox.warning(self, 'Desinstalação não concluída', error or output or 'Não foi possível iniciar a operação.')
            if getattr(self, 'controller', None):
                self.controller.refresh_programs()
            if not code:
                follow_epic()
                later = RESTART_MARK in output
                if not later: self.removable.forget(app)
                self.report(app['name'] + (' sai do sistema quando você reiniciar o PC.' if later else ' desinstalado.') +
                            ' Dados pessoais preservados.')
                self.details_button.show()
                self.refresh()
        if app['kind'] == 'claude':
            self.run_helper([str(CLAUDE_SCRIPT), '--remover'], False, removed, helper=shutil.which('bash') or '/bin/bash')
        elif app['kind'] == 'extra':
            self.run_helper(['--remove', app['id']], False, removed, helper=EXTRAS_HELPER)
        else:
            self.run_helper(['--remove', app['kind'], app['id']], admin, removed)

    def reject(self):
        if not self.busy: super().reject()

    def closeEvent(self, event):
        if self.busy:
            self.report('Aguarde a operação terminar antes de fechar esta janela.'); event.ignore()
        else: event.accept()


CENTRAL_STYLE = '''
    QWidget { font-size: 14px; }
    QFrame#windowFrame { background: #050506; border: 1px solid #343c44; border-radius: 15px; }
    QFrame#windowFrame[maximized="true"] { border-radius: 0px; }
    QPushButton#windowControl, QPushButton#windowClose { padding: 0; border: none; border-radius: 7px; background: transparent; }
    QPushButton#windowControl:hover { background: #202933; }
    QPushButton#windowClose:hover { background: #8f2f40; }
    QWidget#updateOverlay { background: rgba(0, 0, 0, 170); }
    QFrame#updateCard { background: #0f1317; border: 1px solid #3289ab; border-radius: 14px; }
    QFrame#updateCard QPushButton { text-align: center; }
    QWidget#titleBar { background: #08090b; border-top-left-radius: 14px; border-top-right-radius: 14px; }
    QLabel#coverTitle { color: #ffffff; font-weight: 700; }
    QLabel#coverVersion { color: #a9bdd0; }
    QFrame#instruments { background: rgba(9, 14, 20, 225); border: 1px solid #1d2c39; border-radius: 14px; }
    QFrame#instrumentDivider { background: #22323f; }
    QLabel#headingIcon { background: #102a40; border: 1px solid #224866; border-radius: 12px; }
    QLabel#feedback { color: #c1c9d2; }
    QFrame#updateDivider { background: #2a3035; }
    QPushButton#quiet { background: transparent; }
    QPushButton#quiet:checked { color: #91e3ff; border-color: #3289ab; }
    QFrame#workstationBanner { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 #07121f, stop:0.58 #042344, stop:1 #281a47);
        border: 1px solid palette(mid);
        border-radius: 14px; }
    QLabel#panelTitle { font-size: 19px; font-weight: 680; }
    QLabel#bigPercent { font-size: 34px; font-weight: 700; color: #91e3ff; }
    QScrollArea#readingArea, QWidget#noteSheet { background: transparent; }
    QFrame#noteCard { background: #0f1317; border: 1px solid #23272b; border-radius: 11px; }
    QLabel#noteLead { font-size: 15px; color: #dbe4ee; }
    QLabel#noteHeading { font-size: 15px; font-weight: 650; color: #f1f6ff; }
    QLabel#noteTitle { font-size: 14px; font-weight: 600; color: #e4ecf4; }
    QLabel#noteLine { font-size: 14px; color: #dbe4ee; }
    QLabel#noteText { font-size: 13px; color: #9fb0c0; }
    QLabel#noteAside { font-size: 13px; font-weight: 600; color: #9fb0c0; }
    QLabel#noteDot { font-size: 15px; color: #57cff4; }
    QLabel#noteTag { font-size: 12px; font-weight: 600; color: #91e3ff; background: #102a40; border-radius: 8px; padding: 2px 9px; }
    QLabel#noteTag[fix="true"] { color: #9fe9c8; background: #10291f; }
    QLabel#reading { font-size: 14px; color: #dbe4ee; background: transparent; }
    QPlainTextEdit#completeText { font-size: 13px; color: #c1c9d2; background: transparent; border: none; padding: 0; }
    QListWidget#historyList { background: transparent; border: none; outline: none; }
    QListWidget#historyList::item { padding: 9px 8px; border: 1px solid transparent; border-radius: 8px; color: #c1c9d2; }
    QListWidget#historyList::item:hover { background: #0e1319; }
    QListWidget#historyList::item:selected { background: #102a40; border-color: #287b9e; color: #f1f6ff; }
    QPushButton#toolTile { background: #0e1319; border: 1px solid #1f2830; border-radius: 10px; }
    QPushButton#tileCancel { text-align: center; background: transparent; border: 1px solid #2a3540; border-radius: 7px; padding: 0; }
    QPushButton#tileCancel:hover, QPushButton#tileCancel:focus { background: #3a1a25; border-color: #c06a7c; }
    QPushButton#toolTile[wing="left"] { border-radius: 12px; border-color: #1f4a66;
        background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0a1119, stop:1 #0b2c49); }
    QPushButton#toolTile[wing="right"] { border-radius: 12px; border-color: #352f63;
        background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0a1119, stop:1 #211a44); }
    QPushButton#toolTile[wing="left"]:hover, QPushButton#toolTile[wing="right"]:hover { background: #122031; border-color: #57cff4; }
    QPushButton#toolTile[wing="left"]:disabled, QPushButton#toolTile[wing="right"]:disabled { background: #0a0c0e; border-color: #171c21; }
    QPushButton#toolTile[open="true"] { background: #102a40; border-color: #57cff4; }
    QPushButton#toolTile:hover { background: #122031; border-color: #287b9e; }
    QPushButton#toolTile:focus { border-color: #57cff4; }
    QPushButton#toolTile:pressed { background: #102a40; }
    QPushButton#toolTile:disabled { background: #0a0c0e; border-color: #171c21; }
    QLabel#groupTitle { font-size: 15px; font-weight: 650; color: #d2f3ff; padding-left: 2px; }
    QLineEdit#centralSearch { background: rgba(5, 8, 14, 190); border: 1px solid #2f5f80; border-radius: 19px;
        padding: 8px 10px; color: #f1f6ff; }
    QLineEdit#centralSearch:hover { border-color: #3289ab; }
    QLineEdit#centralSearch:focus { background: rgba(5, 5, 6, 190); border-color: #57cff4; }
    QFrame#searchResults { background: #0f1317; border: 1px solid #287b9e; border-radius: 12px; }
    QPushButton#searchResult { background: transparent; border: 1px solid transparent; border-radius: 8px; }
    QPushButton#searchResult[current="true"] { background: #102a40; border-color: #287b9e; }
    QLabel#searchTitle { font-weight: 600; }
    QLabel#searchPlace { font-size: 12px; color: palette(placeholder-text); }
    QLabel#searchEmpty { color: #c1c9d2; padding: 12px; }
    QLabel#factName, QLabel#meterTitle { font-size: 13px; color: #8fa3b6; }
    QLabel#factValue { font-size: 15px; font-weight: 600; color: #f1f6ff; }
    QLabel#meterValue { font-size: 18px; font-weight: 600; color: #f1f6ff; }
    QLabel#bigValue { font-size: 27px; font-weight: 680; color: #f1f6ff; }
    QLabel#meterSide { font-size: 13px; color: #a3b4c6; }
    QLabel#title { font-size: 27px; font-weight: 680; }
    QLabel#subtitle { color: palette(placeholder-text); }
    QLabel#stage { font-size: 17px; font-weight: 600; }
    QPushButton { padding: 10px 13px; border: 1px solid palette(mid);
        border-radius: 8px; background: palette(button); text-align: left; }
    QPushButton:hover, QPushButton:focus { border-color: palette(highlight); }
    QPushButton:disabled { color: palette(placeholder-text); background: palette(window); }
    QPushButton#navItem { background: transparent; border-color: transparent; padding: 6px 10px; font-size: 13px; }
    QWidget#titleBar QPushButton#quiet, QWidget#titleBar QPushButton#primary { padding: 6px 13px; font-size: 13px; }
    QPushButton#navItem:hover, QPushButton#navItem:focus { border-color: #287b9e; }
    QPushButton#navItem:checked { background: #102a40; border-color: #287b9e; color: #d2f3ff; }
    QPushButton#primary, QPushButton#install { background: #57cff4; color: #031419;
        border-color: #57cff4; font-weight: 650; text-align: center; }
    QPushButton#primary:hover, QPushButton#install:hover { background: #91e3ff; }
    QPushButton#danger { background: #542736; color: #ffe4e8; border-color: #9b5767; }
    QPushButton#danger:hover { background: #743649; }
    QPushButton#primary:disabled, QPushButton#install:disabled, QPushButton#danger:disabled {
        background: #202830; color: #aab5c2; border-color: #38434d; }
    QFrame#programCard { border: 1px solid #352d69; border-radius: 11px;
        background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0c0b14, stop:1 #1d1740); }
    QFrame#programCard[here="true"] { border-color: #1b3040;
        background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0a1016, stop:1 #0b2236); }
    QFrame#removalPanel { border: 1px solid #38212a; border-radius: 12px; background: rgba(15, 10, 12, 215); }
    QFrame#removalHead { border: none; border-top-left-radius: 11px; border-top-right-radius: 11px; background: #1d1116; }
    QLabel#removalColumn { font-size: 13px; color: #c7a9b0; }
    QFrame#removalRow { border: none; border-top: 1px solid #24171c; background: transparent; }
    QFrame#removalRow:hover { background: #1a0f13; }
    QFrame#removalRow[locked="true"] QLabel#programTitle { color: #aeb8c2; }
    QLabel#removalEmblem { border-radius: 10px; background: #4a1a25; }
    QLabel#situation { font-size: 12px; font-weight: 600; color: #ffc4cb; background: #3a1a22; border-radius: 7px; padding: 1px 8px; }
    QLabel#situation[locked="true"] { color: #aeb8c2; background: #1c232a; }
    QPushButton#uninstall { background: #35141c; color: #ffd5da; border-color: #7a3340; text-align: center; font-weight: 600; padding: 5px 10px; font-size: 13px; }
    QPushButton#uninstall:hover, QPushButton#uninstall:focus { background: #5a1f2c; color: #fff0f2; border-color: #e0788a; }
    QFrame#programCard[chosen="true"] { border-color: #9c8bff; }
    QFrame#programCard QPushButton { padding: 6px 10px; font-size: 13px; }
    QFrame#programCard QPushButton#install { background: #1f1a40; color: #ddd6ff; border-color: #4b3f94; font-weight: 600; }
    QFrame#programCard QPushButton#install:hover, QFrame#programCard QPushButton#install:focus { background: #2c2459; border-color: #9c8bff; }
    QPushButton#cardUpdate { background: #57cff4; color: #031419; border-color: #57cff4; font-weight: 650; text-align: center; }
    QPushButton#cardUpdate:hover { background: #91e3ff; }
    QFrame#programCard QPushButton#cardRemove { padding: 0px; border-color: transparent; }
    QPushButton#installMarked { background: #9c8bff; color: #0d0724; border-color: #9c8bff; font-weight: 650; text-align: center; }
    QPushButton#installMarked:hover { background: #b5a8ff; }
    QPushButton#installMarked:disabled { background: #202830; color: #aab5c2; border-color: #38434d; }
    QLineEdit#programSearch { background: rgba(5, 8, 14, 190); border: 1px solid #2f5f80; border-radius: 19px; padding: 8px 10px; color: #f1f6ff; }
    QLineEdit#programSearch:hover { border-color: #3289ab; }
    QLineEdit#programSearch:focus { border-color: #57cff4; }
    QFrame#filterGroup { background: rgba(9, 14, 20, 200); border: 1px solid #1d2c39; border-radius: 11px; }
    QLabel#programTitle { font-size: 15px; font-weight: 600; }
    QLabel#programInfo { font-size: 12px; color: palette(placeholder-text); }
    QLabel#programText { font-size: 13px; color: #a3b4c6; }
    QFrame#card QPushButton#open, QFrame#card QPushButton#install { padding: 7px 4px; }
    QPushButton#open { background: #10263a; color: #d2f3ff; border-color: #1e4159; text-align: center; font-weight: 600; }
    QPushButton#open:hover { background: #173a56; border-color: #57cff4; }
    QPushButton#open:disabled { background: transparent; color: #89949f; border-color: #2a3035; }
    QPushButton#cardRemove { background: transparent; border-color: #2a3035;
        padding: 7px 0px; text-align: center; }
    QPushButton#cardRemove:hover, QPushButton#cardRemove:focus { background: #3a1a25; border-color: #c06a7c; }
    QPushButton#pauseDays { text-align: center; font-size: 15px; font-weight: 600; }
    QPushButton#pauseDays:hover, QPushButton#pauseDays:focus { border-color: #57cff4; }
    QPushButton#pauseDays:checked { background: #102a40; border-color: #57cff4; color: #d2f3ff; }
    QPushButton#monthDay { text-align: center; padding: 0; font-size: 13px; border-color: transparent; border-radius: 7px; background: transparent; }
    QPushButton#monthDay:hover, QPushButton#monthDay:focus { border-color: #57cff4; }
    QPushButton#monthDay:disabled { color: #46525e; background: transparent; }
    QPushButton#monthDay:checked { background: #57cff4; color: #031419; font-weight: 700; }
    QPushButton#filter { background: transparent; border-color: transparent; color: #aeb8c2; padding: 8px 12px; }
    QPushButton#filter:hover, QPushButton#filter:focus { border-color: #287b9e; }
    QPushButton#filter:checked { background: #102a40; border-color: #287b9e; color: #d2f3ff; }
    QFrame#filterGroup QPushButton#filter { padding: 6px 12px; }
    QLabel#optionTitle { font-size: 14px; font-weight: 600; }
    QToolButton#menuIcon { background: #0b1118; border: 1px solid #263542; border-radius: 9px; }
    QToolButton#menuIcon:hover, QToolButton#menuIcon:focus { border-color: #287b9e; }
    QToolButton#menuIcon:checked { border: 2px solid #57cff4; background: #102a40; }
    QPushButton#filter[kind="available"]:checked { background: #1f1a40; border-color: #6c5cc4; color: #ddd6ff; }
    QPushButton#link { background: transparent; border-color: transparent; color: #c1c9d2; padding: 7px 10px; }
    QWidget#removalPage QLineEdit#programSearch { border-color: #7a4450; }
    QWidget#removalPage QLineEdit#programSearch:hover, QWidget#removalPage QLineEdit#programSearch:focus { border-color: #e0788a; }
    QWidget#removalPage QFrame#filterGroup { background: rgba(16, 10, 12, 200); border-color: #33222a; }
    QWidget#removalPage QPushButton#filter:hover, QWidget#removalPage QPushButton#filter:focus { border-color: #a34757; }
    QWidget#removalPage QPushButton#filter:checked { background: #411823; border-color: #a34757; color: #ffe6e9; }
    QPushButton#link:hover, QPushButton#link:focus { border-color: #343c44; color: #f1f6ff; }
    QScrollArea#homeScroll QScrollBar:vertical, QScrollArea#readingArea QScrollBar:vertical, QListWidget#historyList QScrollBar:vertical, QPlainTextEdit#completeText QScrollBar:vertical, QScrollArea#programScroll QScrollBar:vertical { background: transparent; width: 8px; margin: 0; }
    QScrollArea#homeScroll QScrollBar::handle:vertical, QScrollArea#readingArea QScrollBar::handle:vertical, QListWidget#historyList QScrollBar::handle:vertical, QPlainTextEdit#completeText QScrollBar::handle:vertical, QScrollArea#programScroll QScrollBar::handle:vertical { background: #2a3540; border-radius: 4px; min-height: 40px; }
    QScrollArea#homeScroll QScrollBar::handle:vertical:hover, QScrollArea#programScroll QScrollBar::handle:vertical:hover { background: #287b9e; }
    QScrollArea#homeScroll QScrollBar::add-line:vertical, QScrollArea#homeScroll QScrollBar::sub-line:vertical, QScrollArea#readingArea QScrollBar::add-line:vertical, QScrollArea#readingArea QScrollBar::sub-line:vertical, QListWidget#historyList QScrollBar::add-line:vertical, QListWidget#historyList QScrollBar::sub-line:vertical, QPlainTextEdit#completeText QScrollBar::add-line:vertical, QPlainTextEdit#completeText QScrollBar::sub-line:vertical, QScrollArea#programScroll QScrollBar::add-line:vertical, QScrollArea#programScroll QScrollBar::sub-line:vertical { height: 0; }
    QScrollArea#homeScroll QScrollBar::add-page:vertical, QScrollArea#homeScroll QScrollBar::sub-page:vertical, QScrollArea#readingArea QScrollBar::add-page:vertical, QScrollArea#readingArea QScrollBar::sub-page:vertical, QListWidget#historyList QScrollBar::add-page:vertical, QListWidget#historyList QScrollBar::sub-page:vertical, QPlainTextEdit#completeText QScrollBar::add-page:vertical, QPlainTextEdit#completeText QScrollBar::sub-page:vertical, QScrollArea#programScroll QScrollBar::add-page:vertical, QScrollArea#programScroll QScrollBar::sub-page:vertical { background: transparent; }
    QComboBox { padding: 7px 10px; border: 1px solid #343c44;
        border-radius: 8px; background: #0a0b0c; min-height: 23px; }
    QComboBox QAbstractItemView { background: #0a0b0c; color: #f1f6ff; selection-background-color: #17435a; selection-color: #f1f6ff; }
    QComboBox#hertz { padding: 2px 4px 2px 11px; border-radius: 9px; border-color: #287b9e; background: #0c1a25; combobox-popup: 0; }
    QComboBox#hertz::drop-down { border: none; background: transparent; width: 18px; }
    QComboBox#hertz:hover { border-color: #57cff4; }
    QComboBox:focus, QLineEdit:focus, QTableWidget:focus { border-color: #57cff4; }
    QTableWidget { background: #0a0b0c; alternate-background-color: #111315;
        border: 1px solid #343c44; border-radius: 8px; selection-background-color: #17435a;
        selection-color: #f1f6ff; }
    QHeaderView::section { background: #171d24; color: #dae4ed; border: none; padding: 9px; }
    QCheckBox { spacing: 8px; }
    QCheckBox::indicator:unchecked:disabled { background: transparent;
        border: 1px solid #343c44; border-radius: 2px; }
    QCheckBox::indicator:unchecked:enabled { background: palette(base);
        border: 1px solid #667482; border-radius: 2px; }
    QCheckBox::indicator:unchecked:hover, QCheckBox::indicator:unchecked:focus {
        border-color: palette(highlight); }
    QScrollArea { border: none; }
    QProgressBar { border: none; background: #171d24; border-radius: 5px; max-height: 10px; }
    QProgressBar::chunk { background: palette(highlight); border-radius: 5px; }
    QPlainTextEdit, QLineEdit { background: palette(base); border: 1px solid palette(mid);
        border-radius: 7px; padding: 7px; }
    QFrame#card { background: #0c0d0e; border: 1px solid #2a3035; border-radius: 12px; }
'''


def kde_config():
    return Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'kdeglobals'


# Icons offered for the KDE menu; a new one also goes in MENU_ICON_FILES of callas-appearance.py.
MENU_ICONS = {
    'callas': ('Callas', 'callas-kde-menu.png'),
    'graphite': ('Callas grafite', 'callas-kde-menu-black.png'),
    'bazzite': ('Bazzite', 'bazzite-kde-menu.svg'),
}
# Themes with a menu icon of their own; the others leave the menu as it is.
THEME_MENU_ICONS = {'black': 'graphite'}


def menu_icon_in_use():
    """The icon the Central last put in the menu, or the one Plasma has recorded; '' for any other."""
    name = saved_choices().get('menu_icon_in_use')
    if isinstance(name, str): return name if name in MENU_ICONS else ''
    try:
        text = kde_config().with_name('plasma-org.kde.plasma.desktop-appletsrc').read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''
    used = {Path(value.strip()).name for value in re.findall(r'^icon=(.*)$', text, re.MULTILINE)}
    found = [name for name, (_, file) in MENU_ICONS.items() if file in used]
    return found[0] if len(found) == 1 else ''


def choices_file():
    state = os.environ.get('XDG_STATE_HOME', '')
    return (Path(state) if state.startswith('/') else Path.home() / '.local/state') / 'callas-central/choices.json'


def saved_choices():
    choices = read_json_file(choices_file(), {})
    return choices if isinstance(choices, dict) else {}


def save_choice(name, checked):
    path = choices_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as out:
            json.dump({**saved_choices(), name: checked}, out)
        os.replace(out.name, path)
    except OSError as error:
        # The option still works in this window, only without being remembered.
        print(f'Não foi possível lembrar a opção: {error}', file=sys.stderr)


def menu_icon(name):
    folder = (Path(__file__).resolve().parents[1] if PORTABLE else Path('/usr/share')) / 'icons/hicolor/scalable/apps'
    path = folder / MENU_ICONS[name][1]
    return QIcon(str(path)) if path.is_file() else central_icon()


def remember(choice, name, default=False):
    """Restore a checkbox and save it whenever the person changes it."""
    choice.setChecked(saved_choices().get(name, default) is True)
    choice.clicked.connect(lambda checked: save_choice(name, checked))


def installed_version():
    if PORTABLE:
        return read_json_file(Path(__file__).resolve().with_name('portable.json'), {}).get('version')
    return central_copy_version() or read_json_file(OS_RELEASE, {}).get('version')


def unfinished_update():
    """Callas OS keeps an update that stopped halfway, to be resumed."""
    return not PORTABLE and read_json_file(OS_RELEASE, {}).get('status') in ('pending', 'incomplete')


class UpdateNotice(QWidget):
    """Question centred over the whole window, whatever its size."""
    def __init__(self, parent):
        super().__init__(parent, objectName='updateOverlay')
        self.setAttribute(Qt.WA_StyledBackground)
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignCenter)
        card = self.card = QFrame(objectName='updateCard')
        card.setFixedWidth(440)
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(14)
        self.title = QLabel('', objectName='panelTitle')
        self.text = QLabel('')
        for label in (self.title, self.text):
            label.setTextFormat(Qt.PlainText)
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            layout.addWidget(label)
        self.row = QHBoxLayout()
        self.row.setSpacing(8)
        layout.addLayout(self.row)
        self.buttons = []
        self.hide()

    def ask(self, title, text, options):
        """Show (label, callback) options; the last one answers Escape."""
        for button in self.buttons:
            self.row.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons = []
        self.title.setText(title)
        self.text.setText(text)
        long = len(text) > 260
        self.card.setFixedWidth(540 if long else 440)
        self.text.setAlignment(Qt.AlignLeft if long or '•' in text else Qt.AlignCenter)
        for index, (label, callback) in enumerate(options):
            button = QPushButton(label)
            if index == 0:
                button.setObjectName('danger' if label in ('Desinstalar', 'APAGAR E TESTAR') else 'primary')
            button.clicked.connect(lambda checked=False, answer=callback: self.answer(answer))
            self.row.addWidget(button, 1)
            self.buttons.append(button)
        self.cancel = options[-1][1]
        margins = self.card.layout().contentsMargins()
        width = self.card.width() - margins.left() - margins.right() - 2
        for label in (self.title, self.text):
            # Qt does not grow a wrapped label inside a centred layout by itself.
            label.ensurePolished()
            label.setMinimumHeight(0)
            label.setMinimumHeight(label.heightForWidth(width))
        self.show()
        self.raise_()
        # Enter never removes anything by itself.
        self.buttons[-1 if self.buttons[0].objectName() == 'danger' else 0].setFocus()

    def answer(self, callback):
        self.hide()
        callback()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.answer(self.cancel)
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.focusWidget() in self.buttons:
            self.focusWidget().click()

    def focusNextPrevChild(self, forward):
        if self.buttons:
            focused = self.focusWidget()
            index = self.buttons.index(focused) if focused in self.buttons else -1
            self.buttons[(index + (1 if forward else -1)) % len(self.buttons)].setFocus()
        return True


def version_label():
    if PORTABLE:
        distro = portable_platform().get('name') or 'Linux com KDE Plasma'
        version = read_json_file(Path(__file__).resolve().with_name('portable.json'), {}).get('version', '')
        return f'Central Callas OS {version} · {distro}'.replace('  ', ' ')
    release = read_json_file(OS_RELEASE, {})
    version = installed_version()
    if not version:
        return 'Versão instalada indisponível'
    status = ' · atualização pendente' if release.get('status') != 'complete' else ''
    return f'Central Callas OS {version} · Callas OS{status}'


def portable_platform():
    global _PORTABLE_PLATFORM
    if _PORTABLE_PLATFORM is None:
        try:
            result = subprocess.run([sys.executable, str(PORTABLE_HELPER), '--platform'],
                                    capture_output=True, text=True, timeout=10, check=False)
            _PORTABLE_PLATFORM = json.loads(result.stdout) if result.returncode == 0 else {}
        except (OSError, subprocess.SubprocessError, ValueError):
            _PORTABLE_PLATFORM = {}
    return _PORTABLE_PLATFORM


def central_icon():
    if PORTABLE:
        path = Path(__file__).resolve().parents[1] / 'icons/hicolor/scalable/apps/callas-update.svg'
        if path.is_file():
            return QIcon(str(path))
    prefix = Path(__file__).resolve().parents[2]
    for share in (prefix / 'share', Path('/usr/local/share')):
        path = share / 'icons/hicolor/scalable/apps/callas-update.svg'
        if path.is_file():
            return QIcon(str(path))
    return option_icon('system-software-update')


def central_palette():
    palette = QPalette()
    colors = {
        QPalette.Window: '#050506',
        QPalette.WindowText: '#f1f6ff',
        QPalette.Base: '#0a0b0c',
        QPalette.AlternateBase: '#111315',
        QPalette.Text: '#f1f6ff',
        QPalette.Button: '#111a29',
        QPalette.ButtonText: '#f1f6ff',
        QPalette.Highlight: '#57cff4',
        QPalette.HighlightedText: '#050506',
        QPalette.Link: '#91e3ff',
        QPalette.Mid: '#343c44',
        QPalette.PlaceholderText: '#aeb8c2',
        QPalette.ToolTipBase: '#191d22',
        QPalette.ToolTipText: '#f1f6ff',
    }
    for role, color in colors.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor('#89949f'))
    return palette


class Feedback(QLabel):
    """Takes no room while there is nothing to say."""
    def __init__(self):
        super().__init__()
        self.hide()

    def setText(self, text):
        super().setText(text)
        self.setVisible(bool(text))

    def clear(self):
        self.setText('')


class HelperPage(QDialog):
    def __init__(self, title, parent, *, show_back=True, icon='preferences-desktop-theme',
                 description='Prévia e configuração dos temas Glass.', inside=False, banner=True):
        super().__init__(parent)
        self.worker = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = self.scroll = QScrollArea(objectName='homeScroll')
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        surface = QWidget()
        scroll.setWidget(surface)
        outer.addWidget(scroll)
        self.content = QVBoxLayout(surface)
        self.content.setContentsMargins(26, 16, 26, 16)
        self.content.setSpacing(12)
        if inside:
            # Part of a page that already has its heading.
            self.content.setContentsMargins(20, 16, 20, 14); self.content.setSpacing(10)
            surface.setObjectName('noteSheet'); scroll.setObjectName('readingArea')
            scroll.viewport().setAutoFillBackground(False); surface.setAutoFillBackground(False)
            self.content.addWidget(QLabel(title, objectName='panelTitle'))
            self.content.addWidget(QLabel(description, objectName='subtitle'))
        elif banner:
            page_heading(self.content, title, icon, description,
                         back=back_button(self.reject) if show_back else None)
        self.feedback = Feedback()
        self.feedback.setTextFormat(Qt.PlainText)
        self.feedback.setWordWrap(True)
        self.feedback.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.content.addWidget(self.feedback)
        self.controls = []

    def run(self, command, callback, *, root=False, failure_prefix='', failed=None):
        if self.worker is not None:
            return
        if not command[0].is_file():
            self.feedback.setText(failure_prefix + 'O componente necessário ainda não está instalado.')
            if failed: failed()
            return
        argv = helper_command(*command)
        if root:
            argv = ['/usr/bin/sudo', '-A', '--', *argv]
        worker = self.worker = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert('SUDO_ASKPASS', str(Path(__file__).resolve().with_name('callas-update-askpass')))
        worker.setProcessEnvironment(env)
        available = [(control, control.isEnabled()) for control in self.controls]
        # A button that is disabled hands the focus on, and the page would roll to whoever receives it.
        focused = next((control for control in self.controls if control.hasFocus()), None)
        if focused is not None: self.scroll.setFocus()
        for control, _ in available:
            control.setEnabled(False)
        self.feedback.setText('Operação em andamento…')

        def finish(code):
            if self.worker is not worker:
                return
            output = bytes(worker.readAllStandardOutput()).decode(errors='replace')
            error = bytes(worker.readAllStandardError()).decode(errors='replace').strip()
            self.worker = None
            worker.deleteLater()
            for control, was_enabled in available:
                control.setEnabled(was_enabled)
            if code:
                self.feedback.setText(failure_prefix + (error or 'Não foi possível executar a operação.'))
                if failed: failed()
            else:
                self.feedback.clear()
                callback(output)
        worker.finished.connect(lambda code, _status: finish(code))
        worker.errorOccurred.connect(lambda error: finish(1) if error == QProcess.FailedToStart else None)
        worker.start(argv[0], argv[1:])

    def working(self):
        return self.worker is not None

    def reject(self):
        if self.worker is None:
            super().reject()


def note_card(title=''):
    """(card, its layout, the line of its title, where buttons go to the right)"""
    card = QFrame(objectName='noteCard'); box = QVBoxLayout(card)
    box.setContentsMargins(16, 14, 16, 14); box.setSpacing(8)
    head = QHBoxLayout(); head.setSpacing(8)
    if title:
        name = QLabel(title, objectName='stage'); name.setTextFormat(Qt.PlainText)
        head.addWidget(name, 1); box.addLayout(head)
    return card, box, head


class CardsPanel(HelperPage):
    """Cards in the panel below the tools of an area, two side by side when there is room."""
    fill = False  # The last card alone takes the whole line.

    def __init__(self, title, parent, description):
        super().__init__(title, parent, inside=True, description=description)
        self.cards, self.columns, self.seen = [], 0, False
        self.grid = QGridLayout(); self.grid.setSpacing(10); self.content.addLayout(self.grid)

    def add_card(self, title):
        """(layout of the card, tag beside its title)"""
        card = QFrame(objectName='noteCard'); box = QVBoxLayout(card)
        box.setContentsMargins(16, 14, 16, 14); box.setSpacing(8)
        row = QHBoxLayout(); row.setSpacing(8); box.addLayout(row)
        name = QLabel(title, objectName='stage'); name.setTextFormat(Qt.PlainText)
        tag = QLabel('', objectName='noteTag'); tag.hide()
        row.addWidget(name); row.addWidget(tag); row.addStretch()
        self.cards.append(card)
        return box, tag

    def reject(self):
        """Escape leaves the area, as outside the panel; the panel alone would leave an empty frame."""
        if getattr(self, 'controller', None) is None: super().reject()
        else: self.controller.show_cover()

    def room(self):
        """How many cards fit side by side."""
        return 2 if self.width() >= 860 else 1

    def refresh_shown(self):
        """Back on screen after the person was somewhere else."""

    def showEvent(self, event):
        super().showEvent(event)
        if self.seen and not event.spontaneous() and not self.working(): self.refresh_shown()
        self.seen = True

    def arrange(self):
        self.columns = self.room()
        for card in self.cards: self.grid.removeWidget(card)
        for index, card in enumerate(self.cards):
            alone = self.fill and index == len(self.cards) - 1 and not index % self.columns
            self.grid.addWidget(card, index // self.columns, index % self.columns, 1, self.columns if alone else 1)
        for column in range(3): self.grid.setColumnStretch(column, int(column < self.columns))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.columns != self.room(): self.arrange()


class DisksPanel(CardsPanel):
    """Free space and the disks that open with the computer, inside Limpeza e manutenção."""
    def __init__(self, parent=None):
        super().__init__('Armazenamento', parent, 'Quanto espaço resta e quais discos abrem junto com o computador.')
        self.changing = False
        place = storage_place()
        card = QFrame(objectName='noteCard'); box = QVBoxLayout(card)
        box.setContentsMargins(16, 14, 16, 14)
        box.addWidget(QLabel('Disco do sistema', objectName='stage'))
        self.add_usage(box, place)
        info = QLabel('Sistema, aplicativos e a sua pasta pessoal.' if shutil.disk_usage(place).total == shutil.disk_usage(Path.home()).total
                      else 'Sistema e aplicativos.', objectName='subtitle')
        box.addWidget(info)
        box.addStretch()
        self.cards.append(card)
        self.arrange()
        note = QLabel('Um disco montado a cada início fica sempre no mesmo lugar, pronto para as bibliotecas da Steam, da Epic '
                      'e de outros jogos. Montar não formata nem apaga nada.', objectName='subtitle')
        note.setWordWrap(True); self.content.addWidget(note)
        actions = QHBoxLayout()
        if not PORTABLE:
            # Callas OS mounts every data disk at once, through its own helper.
            mount = QPushButton('Montar os discos a cada início', objectName='install')
            mount.setStyleSheet('padding: 10px 13px;')
            mount.clicked.connect(lambda: self.controller.start('disks', True))
            actions.addWidget(mount)
        tools = QPushButton('Programa de discos')
        tools.setToolTip('Para formatar ou particionar')
        tools.clicked.connect(lambda: self.controller.launch_command(('gnome-disks', 'partitionmanager')))
        actions.addWidget(tools)
        if not PORTABLE:
            repair = QPushButton('Recriar HD500G')
            repair.setToolTip('Verifica e recria o disco de 500 GB. Apaga tudo o que há nele.')
            repair.clicked.connect(lambda: self.controller.start('hd500'))
            actions.addWidget(repair)
        actions.addStretch()
        self.content.addLayout(actions)
        self.content.addStretch()
        QTimer.singleShot(0, self.refresh)

    def refresh(self, message=''):
        def loaded(output):
            self.changing = False
            for card in self.cards[1:]: self.grid.removeWidget(card); card.hide(); card.deleteLater()
            del self.cards[1:]
            self.controls = []
            disks = json.loads(output)
            for disk in disks: self.add_disk(disk)
            self.arrange()
            self.feedback.setText(message or ('' if disks else
                'Nenhum outro disco interno com formato do Linux (ext4, Btrfs ou XFS).' if not PORTABLE else
                'Nenhum outro disco interno com formato do Linux (ext4, Btrfs ou XFS). '
                'Discos do Windows (NTFS) precisam ser formatados antes, e formatar apaga tudo o que há neles.'))
        self.run((EXTRAS_HELPER, '--disks'), loaded)

    def add_usage(self, box, place):
        """Free space first, which is what people look for."""
        try:
            usage = shutil.disk_usage(place)
        except OSError:
            return
        row = QHBoxLayout()
        row.setSpacing(7)
        row.addWidget(QLabel(f'{usage.free / 1024**3:.0f} GB', objectName='meterValue'))
        used = round(100 * usage.used / max(1, usage.used + usage.free))
        row.addWidget(QLabel(f'livres de {usage.total / 1024**3:.0f} GB', objectName='meterSide'), alignment=Qt.AlignBottom)
        row.addStretch()
        box.addLayout(row)
        bar = QProgressBar(objectName='meterBar')
        bar.setTextVisible(False)
        bar.setRange(0, 100)
        bar.setValue(used)
        bar.setProperty('high', used >= 90)
        bar.setAccessibleName(f'{used}% usado')
        box.addWidget(bar)

    def add_disk(self, disk):
        card = QFrame(objectName='noteCard'); box = QVBoxLayout(card)
        box.setContentsMargins(16, 14, 16, 14)
        title = QLabel(disk['label'] or disk['model'], objectName='stage')
        title.setTextFormat(Qt.PlainText); box.addWidget(title)
        if disk['mounted']: self.add_usage(box, disk['mounted'])
        where = (f"Monta sozinho em {disk['automatic']}" if disk['automatic'] else
                 f"Aberto agora em {disk['mounted']}, mas não monta sozinho" if disk['mounted'] else 'Não monta sozinho')
        info = QLabel(f"{where}\n{disk['model']} · {disk['size'] / 1e9:.0f} GB · {disk['fstype']}", objectName='subtitle')
        info.setTextFormat(Qt.PlainText); info.setWordWrap(True); box.addWidget(info)
        row = QHBoxLayout()
        if PORTABLE and not disk['automatic']:
            name = QLineEdit(re.sub(r'[^A-Za-z0-9_-]', '', disk['label']).lstrip('-_')[:32] or 'HD')
            name.setAccessibleName('Nome da pasta do disco'); name.setMaximumWidth(220)
            row.addWidget(QLabel('Nome da pasta')); row.addWidget(name)
            button = QPushButton('Montar a cada início', objectName='install')
            button.clicked.connect(lambda: self.change('--mount', disk, name.text().strip()))
            self.controls += [name, button]; row.addWidget(button)
        elif PORTABLE and disk['managed']:
            button = QPushButton('Parar de montar sozinho')
            button.clicked.connect(lambda: self.change('--unmount', disk))
            self.controls.append(button); row.addWidget(button)
        if disk['mounted']:
            folder = QPushButton('Abrir pasta')
            folder.clicked.connect(lambda: subprocess.Popen(['/usr/bin/xdg-open', disk['mounted']],
                                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            self.controls.append(folder); row.addWidget(folder)
        row.addStretch(); box.addStretch(); box.addLayout(row)
        self.cards.append(card)

    def change(self, action, disk, *name, confirmed=False):
        if self.worker is not None: return
        label = disk['label'] or disk['model']
        text = (f'Montar {label} a cada início na pasta {name[0]}? ' + ('A senha é pedida só agora. ' if PORTABLE else '') +
                'Feche programas que estejam usando esse disco.' if name else
                f'Parar de montar {label} a cada início? Seus arquivos continuam no disco.')
        if not confirmed:
            self.controller.confirm_action('Armazenamento', text,
                                           lambda: self.change(action, disk, *name, confirmed=True), 'Continuar')
            return
        if self.controller.wait_for_operation(): return
        self.changing = True
        self.run((EXTRAS_HELPER, action, disk['uuid'], *name),
                 lambda output: self.refresh(output.strip().splitlines()[-1] if output.strip() else 'Concluído.'))


class MiniCalendar(QWidget):
    """One month at a time, from tomorrow to the end of this month of next year."""
    chosen = Signal(int)  # Days from today.

    def __init__(self):
        super().__init__()
        self.locale_ = QLocale(QLocale.Portuguese, QLocale.Brazil)
        self.setFixedWidth(7 * 38)
        grid = QGridLayout(self); grid.setContentsMargins(0, 0, 0, 0); grid.setSpacing(2)
        self.before, self.after = (QPushButton(text, objectName='monthDay') for text in ('‹', '›'))
        for button in (self.before, self.after): button.setStyleSheet('font-size: 20px;')
        self.name = QLabel('', objectName='noteTitle'); self.name.setAlignment(Qt.AlignCenter)
        for button, name, column, step in ((self.before, 'Mês anterior', 0, -1), (self.after, 'Próximo mês', 6, 1)):
            button.setAccessibleName(name); button.setToolTip(name); button.setFixedSize(36, 28)
            button.clicked.connect(lambda _checked=False, step=step: self.show_month(self.month.addMonths(step)))
            grid.addWidget(button, 0, column)
        grid.addWidget(self.name, 0, 1, 1, 5)
        for column, text in enumerate(('D', 'S', 'T', 'Q', 'Q', 'S', 'S')):
            label = QLabel(text, objectName='factName'); label.setAlignment(Qt.AlignCenter)
            grid.addWidget(label, 1, column)
        self.days = []
        for index in range(42):
            button = QPushButton(objectName='monthDay'); button.setCheckable(True); button.setFixedSize(36, 28)
            button.clicked.connect(lambda _checked=False, index=index: self.chosen.emit(
                self.today.daysTo(self.first.addDays(index))))
            grid.addWidget(button, 2 + index // 7, index % 7)
            self.days.append(button)

    def show_days(self, days):
        """Mark the day in which a pause of this many days ends."""
        self.today = QDate.currentDate()
        self.last = self.today.addDays(days)
        self.show_month(self.last)

    def show_month(self, day):
        month = self.month = QDate(day.year(), day.month(), 1)
        self.first = month.addDays(-(month.dayOfWeek() % 7))
        self.name.setText(f'{self.locale_.monthName(month.month())} de {month.year()}')
        shortest, longest = self.today.addDays(1), self.today.addYears(1)
        longest = longest.addDays(longest.daysInMonth() - longest.day())
        self.before.setEnabled(month > shortest)
        self.after.setEnabled(month.addMonths(1) <= longest)
        for index, button in enumerate(self.days):
            date = self.first.addDays(index)
            inside = date.month() == month.month()
            button.setText(str(date.day()) if inside else '')
            button.setEnabled(inside and shortest <= date <= longest)
            button.setChecked(inside and date == self.last)
            button.setAccessibleName(day_name(date) if inside else '')


def day_name(date):
    return f'{date.day()}{"º" if date.day() == 1 else ""} de {QLocale(QLocale.Portuguese, QLocale.Brazil).monthName(date.month())}'


class PausingPanel(CardsPanel):
    """A panel with a pause: ready choices, a calendar and, while it lasts, how to end it."""
    what = 'pausa_ate'  # Name of this pause in callas-bandeja.py.
    paused_text = 'Pausadas até {}.'
    late = 'Acima de 30 dias, as correções que saírem também ficam esperando.'

    def add_state(self):
        state = self.state = QFrame(objectName='noteCard')
        row = QHBoxLayout(state); row.setContentsMargins(16, 12, 16, 12); row.setSpacing(12)
        self.until = words('', 'noteLead'); row.addWidget(self.until, 1)
        self.resume = QPushButton('Retomar agora'); row.addWidget(self.resume)
        self.resume.clicked.connect(lambda: self.save(0))
        state.hide()
        self.content.insertWidget(self.content.indexOf(self.grid), state)

    def add_pause(self, title, text=''):
        card, _tag = self.add_card(title)
        if text: card.addWidget(words(text))
        grid = QGridLayout(); grid.setSpacing(8); card.addLayout(grid)
        self.choices = {}
        for index, days in enumerate(PAUSE_CHOICES):
            button = self.choices[days] = QPushButton(f'{days} dias', objectName='pauseDays')
            button.setCheckable(True); button.setMinimumHeight(46)
            button.clicked.connect(lambda _checked=False, days=days: self.choose(days))
            grid.addWidget(button, index // 3, index % 3)
        card.addStretch()
        self.summary = words('', 'noteLead'); card.addWidget(self.summary)
        self.warning = words(self.late); card.addWidget(self.warning)
        self.apply = QPushButton('Pausar', objectName='install'); self.apply.setStyleSheet('padding: 10px 22px;')
        self.apply.clicked.connect(lambda: self.save(self.days))
        row = QHBoxLayout(); row.addWidget(self.apply); row.addStretch(); card.addLayout(row)
        card, _tag = self.add_card('Ou marque o último dia')
        self.calendar = MiniCalendar(); self.calendar.chosen.connect(self.choose)
        card.addWidget(self.calendar, alignment=Qt.AlignHCenter)
        card.addStretch()
        self.choose(PAUSE_CHOICES[0])

    def choose(self, days):
        self.days = days
        for value, button in self.choices.items(): button.setChecked(value == days)
        self.calendar.show_days(days)
        self.day = self.calendar.today
        last = self.calendar.last
        self.summary.setText(f'{days} {"dia" if days == 1 else "dias"}, até {day_name(last)}'
                             + (f' de {last.year()}.' if last.year() != self.day.year() else '.'))
        self.warning.setVisible(days > 30)

    def paused(self): return self.controller.pauses.get(self.what, 0)

    def refresh(self):
        until = self.paused()
        self.state.setVisible(bool(until))
        if until: self.until.setText(self.paused_text.format(pause_end(until, True)))
        self.apply.setText('Mudar o prazo' if until else 'Pausar')
        if self.day != QDate.currentDate(): self.choose(self.days)  # It stayed open past midnight.

    def save(self, days):
        self.feedback.setText(self.controller.pause_updates(days, self.what))


class PausePanel(PausingPanel):
    """How long the Central stays without looking for new versions of itself."""
    def __init__(self, parent=None):
        super().__init__('Pausar atualizações da Central Callas OS', parent,
                         'Esta opção pausa somente as atualizações da Central Callas OS.')
        self.add_state()
        self.add_pause('Escolha os dias')
        self.arrange()
        self.content.addWidget(words('Durante a pausa, a Central não procura versão nova, não avisa e não faz som. No fim do prazo, '
                                     'volta sozinha. O sistema e os programas não entram nesta pausa.', 'subtitle'))
        self.content.addStretch(1)
        # The window that holds this panel is only known after it is built.
        QTimer.singleShot(0, self, self.refresh)


class SystemUpdatePanel(PausingPanel):
    """The update of the whole system, and its own pause."""
    what = 'sistema_pausado_ate'
    paused_text = 'Sistema pausado até {}.'
    late = 'Acima de 30 dias, as correções de segurança do sistema também esperam, e a próxima atualização fica maior.'

    def __init__(self, parent=None):
        super().__init__('Atualizar sistema', parent, 'A base do sistema e os aplicativos nativos, sempre juntos.')
        platform = portable_platform() if PORTABLE else {}
        name = (platform or {}).get('name') or 'sistema' if PORTABLE else 'Arch Linux'
        pauses = TRAY_HELPER.is_file()
        if pauses: self.add_state()
        card, _tag = self.add_card('Atualizar agora')
        card.addWidget(words(
            f'Atualiza {"o " if name in ("sistema", "Arch Linux") else ""}{name}, a base{", os aplicativos nativos e os Flatpaks" if not PORTABLE else " e os aplicativos nativos"}. '
            + ('Pode incluir kernel e driver de vídeo.' if PORTABLE else
               'Inclui o kernel, com as proteções existentes do Callas OS.')))
        card.addStretch()
        self.start = QPushButton('Atualizar sistema', objectName='install'); self.start.setStyleSheet('padding: 10px 22px;')
        self.start.clicked.connect(lambda: self.controller.start('sistema'))
        row = QHBoxLayout(); row.addWidget(self.start); row.addStretch(); card.addLayout(row)
        card, _tag = self.add_card('Por que os nativos vão junto')
        card.addWidget(words(
            'Nesta distribuição, os programas nativos fazem parte da imagem do sistema ou dependem dela. Por isso a versão nova '
            'chega com a imagem inteira, e vale depois de reiniciar.' if (platform or {}).get('immutable') else
            'Programas nativos usam as bibliotecas do próprio sistema, e todos são montados para as versões que estão no repositório '
            'naquele dia. Se um deles sobe sozinho, pode pedir uma biblioteca mais nova que a instalada, e ele ou outros programas '
            'param de abrir.' + (' Por isso a Central atualiza tudo de uma vez.' if PORTABLE else
                                 ' O Arch Linux não dá suporte a atualizar só uma parte.')))
        card.addWidget(words('Flatpaks trazem as próprias bibliotecas, então atualizam sozinhos sem mexer no sistema.'))
        card.addStretch()
        if pauses:
            self.add_pause('Pausar o sistema',
                           f'Pausa as atualizações {"do " if name in ("sistema", "Arch Linux") else "de "}{name}, da base e dos aplicativos nativos. '
                           'Os Flatpaks continuam em Atualizar programas.')
        self.arrange()
        if pauses:
            self.content.addWidget(words('A pausa vale para o que é feito pela Central.', 'subtitle'))
            QTimer.singleShot(0, self, self.refresh)
        self.content.addStretch(1)

    def refresh(self):
        super().refresh()
        self.start.setEnabled(not self.paused())
        self.start.setToolTip('Para atualizar, use Retomar agora.' if self.paused() else '')


class ProgramsUpdatePanel(CardsPanel):
    """What has a newer version. Programas does the work, so an update goes on when this panel is left."""
    def __init__(self, parent=None):
        super().__init__('Atualizar programas', parent, 'Só aparece o que tem versão nova.')
        page = self.page = parent.programs_page
        self.before = '' if page.busy else page.status.text()  # What Programas already said is not repeated here.
        line = QHBoxLayout(); line.setSpacing(10)
        self.told = words('', 'noteLead'); line.addWidget(self.told, 1)
        self.more = QPushButton('Ver detalhes', objectName='quiet'); line.addWidget(self.more)
        self.more.clicked.connect(lambda: self.show_details(self.details.isHidden()))
        self.again = QPushButton(option_icon('system-software-update'), 'Procurar de novo', objectName='link')
        self.again.clicked.connect(lambda: self.page.check_updates(force=True)); line.addWidget(self.again)
        self.content.insertLayout(self.content.indexOf(self.grid), line)
        self.progress = QProgressBar(); self.progress.setRange(0, 0); self.progress.setTextVisible(False)
        self.content.insertWidget(self.content.indexOf(self.grid), self.progress)
        self.details = QPlainTextEdit(); self.details.setReadOnly(True); self.details.setFixedHeight(125); self.details.hide()
        self.details.setDocument(page.details.document())
        self.content.insertWidget(self.content.indexOf(self.grid), self.details)
        alone, _tag = self.add_card('Flatpaks e programas da Central')
        self.alone_text = words(); alone.addWidget(self.alone_text)
        self.every = QPushButton('Atualizar todos', objectName='install'); self.every.setStyleSheet('padding: 10px 22px;')
        self.every.clicked.connect(lambda: self.page.update_all())
        self.alone_rows = QVBoxLayout(); self.alone_rows.setSpacing(8); alone.addLayout(self.alone_rows)
        alone.addStretch()
        row = QHBoxLayout(); row.addWidget(self.every); row.addStretch(); alone.addLayout(row)
        native, _tag = self.add_card('Aplicativos do sistema')
        self.native_text = words(); native.addWidget(self.native_text)
        self.native_rows = QVBoxLayout(); self.native_rows.setSpacing(8); native.addLayout(self.native_rows)
        native.addStretch()
        self.system = QPushButton('Ir para Atualizar sistema'); self.system.setStyleSheet('padding: 10px 22px;')
        self.system.clicked.connect(lambda: self.controller.open_system_update())
        row = QHBoxLayout(); row.addWidget(self.system); row.addStretch(); native.addLayout(row)
        self.arrange()
        self.content.addStretch(1)
        # Several changes of the same moment are drawn once, and never inside the click that made them.
        self.redraw = QTimer(self); self.redraw.setSingleShot(True); self.redraw.setInterval(0)
        self.redraw.timeout.connect(self.refresh)
        page.changed.connect(self.redraw.start)
        self.redraw.start()
        page.check_updates(force=True)

    def show_details(self, visible):
        self.details.setVisible(visible)
        self.more.setText('Ocultar detalhes' if visible else 'Ver detalhes')

    def refresh(self):
        page, found = self.page, self.page.updates
        searching = page.checking is not None or found is None and (page.process is not None or not page.apps)
        said = page.status.text() if page.busy or page.status.text() != self.before else ''
        if page.busy: self.before = ''
        self.progress.setVisible(page.busy)
        self.more.setVisible(bool(said) and not page.details.document().isEmpty())
        if not said or page.busy and page.details.document().isEmpty(): self.show_details(False)
        self.again.setEnabled(not page.busy and not searching)
        self.again.setText('Procurando…' if searching else 'Procurar de novo')
        failed = (found or {}).get('failed', ())
        self.told.setText(said or (
            f'Não consegui consultar: {", ".join(failed)}. Confira a internet e use Procurar de novo.' if failed else
            'Procurando versões novas…' if found is None and searching else
            'Não consegui procurar versões novas. Use Procurar de novo.' if found is None else ''))
        for layout in (self.alone_rows, self.native_rows): clear_layout(layout)
        alone, parts = page.alone(), (found or {}).get('parts', 0)
        for row, action in alone: self.alone_rows.addWidget(page.update_row(row, action))
        shared = '1 componente compartilhado dos Flatpaks' if parts == 1 else f'{parts} componentes compartilhados dos Flatpaks'
        unknown = found is None or bool(failed)
        self.alone_text.setText(
            'Não mexem no sistema. Atualize um por um ou todos.' + (f' Atualizar todos inclui {shared}.' if parts else '')
            if alone or parts else 'Não mexem no sistema. Aqui aparece o que tiver versão nova.' if unknown else 'Tudo atualizado.')
        self.every.setVisible(bool(alone or parts))
        until = self.controller.pauses.get(SystemUpdatePanel.what, 0)
        native, others = (found or {}).get('native', ()), (found or {}).get('others', 0)
        text = 'Para atualizar os aplicativos nativos, é preciso atualizar o sistema junto. Atualizar só um deles pode quebrar os outros.'
        if until: text = f'O sistema está pausado até {pause_end(until)}. Os aplicativos nativos esperam junto com ele.'
        elif others: text += f' Há {"mais " if native else ""}{others} {"pacote" if others == 1 else "pacotes"} do sistema com versão nova.'
        elif not native and not unknown: text = 'Tudo atualizado. ' + text.partition('. ')[0] + '.'
        self.native_text.setText(text)
        for app in () if until else native: self.native_rows.addWidget(page.update_row(dict(app, kind='Nativo')))
        for layout in (self.alone_rows, self.native_rows):
            for index in range(layout.count()): layout.itemAt(index).widget().setEnabled(not page.busy)
        self.every.setEnabled(not page.busy)


def pause_end(until, hour=False):
    moment = QDateTime.fromSecsSinceEpoch(int(until))
    year = moment.date().year()
    return day_name(moment.date()) + (f' de {year}' if year != QDate.currentDate().year() else '') + (moment.toString(", 'às' HH:mm") if hour else '')


def words(text='', name='programText'):
    label = QLabel(text, objectName=name)
    label.setTextFormat(Qt.PlainText); label.setWordWrap(True)
    return label


class FactRow(QFrame):
    """What the computer has now, in one line of names and values."""
    def __init__(self, *names):
        super().__init__(objectName='noteCard')
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        row = QHBoxLayout(self); row.setContentsMargins(16, 12, 16, 12); row.setSpacing(18)
        self.values = {}
        for name in names:
            column = QVBoxLayout(); column.setSpacing(1); row.addLayout(column, 1)
            column.addWidget(QLabel(name, objectName='factName'))
            self.values[name] = words('…', 'factValue')
            column.addWidget(self.values[name])
            column.addStretch()

    def show_facts(self, **facts):
        for name, value in facts.items():
            self.values[name.replace('_', ' ')].setText(value[:1].upper() + value[1:])


class ButtonGrid(QGridLayout):
    """Buttons of a normal size, two in each line; the hidden ones leave no hole."""
    def __init__(self, *buttons):
        super().__init__()
        self.buttons = buttons
        self.setSpacing(8); self.setColumnStretch(2, 1)
        for index, button in enumerate(buttons): self.addWidget(button, index // 2, index % 2)

    def settle(self):
        for button in self.buttons: self.removeWidget(button)
        for index, button in enumerate(button for button in self.buttons if not button.isHidden()):
            self.addWidget(button, index // 2, index % 2)


class NvidiaDialog(CardsPanel):
    def __init__(self, parent=None):
        super().__init__('Driver NVIDIA', parent, 'A versão instalada e, quando o kernel permite, a troca por outra.')
        self.busy = False
        self.current = ''
        self.coherent = True
        self.packages_coherent = True
        self.modules_ok = True
        box, self.tag = self.add_card('Versão instalada')
        self.version = QLabel('…', objectName='bigValue')
        self.version.setTextFormat(Qt.PlainText)
        box.addWidget(self.version)
        self.status = words()
        box.addWidget(self.status)
        box.addStretch()
        box, _tag = self.add_card('Trocar de versão')
        self.about = words()
        box.addWidget(self.about)
        self.versions = QComboBox()
        self.versions.setAccessibleName('Versão do driver')
        self.versions.setEditable(True)
        self.versions.setInsertPolicy(QComboBox.NoInsert)
        self.versions.setFixedWidth(240)
        self.versions.editTextChanged.connect(self.update_button)
        box.addWidget(self.versions)
        self.apply = QPushButton('Trocar driver', objectName='primary')
        self.apply.setEnabled(False)
        self.apply.clicked.connect(self.choose)
        self.reload = QPushButton('Atualizar lista')
        self.reload.clicked.connect(self.refresh)
        self.row = ButtonGrid(self.apply, self.reload)
        box.addLayout(self.row)
        box.addStretch()
        self.arrange()
        self.content.addStretch(1)
        QTimer.singleShot(0, self, self.refresh)

    def update_button(self, *_):
        version = self.versions.currentText().strip()
        valid = bool(re.fullmatch(r'[0-9]+(?:\.[0-9]+){1,3}', version))
        repair = self.packages_coherent and version == self.current and (not self.coherent or not self.modules_ok)
        switch = self.packages_coherent and version != self.current
        self.apply.setEnabled(not self.busy and valid and (repair or switch))
        self.apply.setText('Reparar versão instalada' if repair else 'Trocar driver')

    def refresh(self):
        self.busy = True
        self.reload.setEnabled(False)
        self.versions.clear()
        self.update_button()
        self.status.setText('Consultando os pacotes instalados…')
        self.about.setText('Consultando o arquivo oficial do Arch…')
        process = QProcess(self)

        def finish(code, *_):
            if not self.busy: return
            self.busy = False
            self.reload.setEnabled(True)
            error = bytes(process.readAllStandardError()).decode('utf-8', 'replace').strip()
            try:
                if code:
                    raise ValueError(error or 'Não consegui iniciar o auxiliar NVIDIA.')
                self.show_state(json.loads(bytes(process.readAllStandardOutput())))
            except (ValueError, KeyError, TypeError) as exc:
                self.version.setText('Indisponível')
                self.status.setText(str(exc))
                self.about.setText('')
            self.update_button()
            process.deleteLater()

        process.finished.connect(finish)
        process.errorOccurred.connect(lambda error: finish(1) if error == QProcess.FailedToStart else None)
        process.start(KERNEL_POLICY, ['--nvidia-list'])

    def show_state(self, state):
        self.current = state['installed']
        self.coherent = state['coherent']
        self.packages_coherent = state.get('packages_coherent', self.coherent)
        self.modules_ok = state.get('modules_ok', False)
        self.version.setText(self.current or 'Nenhuma')
        healthy = self.packages_coherent and self.coherent and self.modules_ok
        self.status.setText(
            '' if not self.current else
            'Os componentes NVIDIA estão em versões diferentes.' if not self.packages_coherent else
            'O registro anterior diverge da versão instalada. Você pode reparar o driver atual ou escolher outra versão.'
            if not self.coherent else
            'Módulos ausentes ou incorretos: repare antes de reiniciar.' if not self.modules_ok else
            'Pronto para os kernels instalados.')
        self.tag.setText('Em ordem'); self.tag.setVisible(bool(self.current) and healthy)
        for version in state['versions']:
            self.versions.addItem(version)
        if self.current and self.versions.findText(self.current) < 0:
            self.versions.addItem(self.current)
        self.versions.setCurrentText(self.current)
        error = state.get('error') or ''
        # Only a list that could not be read still accepts a version typed by the person.
        locked = bool(error) and healthy and 'digitar' not in error
        self.about.setText(error or 'Versões da pilha Open DKMS no arquivo oficial do Arch.')
        for widget in (self.versions, self.apply): widget.setVisible(not locked)
        self.reload.setText('Verificar de novo' if locked else 'Atualizar lista')
        self.row.settle()

    def working(self):
        return self.busy

    def choose(self):
        version = self.versions.currentText().strip()
        if not self.apply.isEnabled():
            return
        if version == self.current and (not self.coherent or not self.modules_ok):
            self.controller.confirm_action(
                'Reparar NVIDIA instalada',
                f'Recompilar a NVIDIA {version} nos kernels Linux e LTS sem baixar outra versão? '
                'Após validar os módulos e o boot, a Central registrará a versão instalada. '
                'Se a compilação falhar, a correção será interrompida e os logs serão preservados. '
                'Feche os jogos antes de continuar. Reinicie somente após confirmação de sucesso.',
                lambda: self.controller.start('nvidia-repair:' + version, True),
                'Reparar versão instalada')
        else:
            self.controller.confirm_action(
                'Trocar o driver NVIDIA',
                f'Trocar para a versão {version}? A Central testa a compilação nos kernels principal e LTS '
                'antes da troca. Feche os jogos e salve seu trabalho. Após a validação, reinicie para carregar o driver.',
                lambda: self.controller.start('nvidia:' + version, True), 'Trocar driver')


class MesaDialog(CardsPanel):
    fill = True
    vendor = ''
    hardware = ''

    def __init__(self, parent=None):
        super().__init__(f'Driver {self.vendor or "de vídeo"}', parent, 'O driver Vulkan usado pelos jogos.')
        box, _tag = self.add_card('Driver Vulkan')
        box.addWidget(words('O kernel seleciona o módulo da placa. Escolha o driver Vulkan para um jogo ou aplicativo.'))
        self.options = QComboBox()
        self.options.setAccessibleName('Driver Vulkan')
        self.options.setMaximumWidth(360)
        for profile in (self.hardware, 'lavapipe'):
            if profile:
                self.options.addItem(GRAPHICS_PROFILES[profile][0], profile)
        box.addWidget(self.options)
        self.status = words()
        box.addWidget(self.status)
        self.apply = QPushButton(objectName='primary')
        self.apply.clicked.connect(self.choose)
        box.addLayout(ButtonGrid(self.apply))
        self.arrange()
        self.content.addStretch(1)
        self.options.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.profile = self.options.currentData()
        _, package = GRAPHICS_PROFILES[self.profile]
        self.manifests = graphics_manifests(package)
        if self.manifests:
            self.status.setText('Cole a opção copiada nas opções de inicialização do jogo na Steam.')
            self.apply.setText('Copiar opção para Steam')
        else:
            self.status.setText(f'Pacotes deste perfil: {package} e lib32-{package}.')
            self.apply.setText('Instalar driver')

    def choose(self):
        if self.manifests:
            QApplication.clipboard().setText('VK_DRIVER_FILES=' + ':'.join(self.manifests) + ' %command%')
            self.status.setText('Opção copiada. Cole-a nas opções de inicialização do jogo na Steam.')
            return
        profile = self.profile
        description, _ = GRAPHICS_PROFILES[profile]
        self.controller.confirm_action(
            'Instalar driver Vulkan', f'Instalar os pacotes oficiais de {description}?',
            lambda: self.controller.start('graphics:' + profile, True), 'Instalar')


class AmdDialog(MesaDialog):
    vendor = 'AMD'
    hardware = 'radv'


class IntelDialog(MesaDialog):
    vendor = 'Intel'
    hardware = 'anv'


class SystemPart(CardsPanel):
    """Kernel or driver in the distributions that bring both together with the system."""
    def __init__(self, title, parent, facts, text):
        super().__init__(title, parent, 'O que está em uso neste computador.')
        row = FactRow(*facts)
        for name, value in facts.items(): row.values[name].setText(value or 'Não informado')
        self.content.addWidget(row)
        self.content.addWidget(words(text))
        self.update_system = QPushButton('Atualizar sistema', objectName='install')
        self.update_system.setStyleSheet('padding: 10px 13px;')
        self.update_system.clicked.connect(lambda: self.controller.start('sistema'))
        self.content.addLayout(ButtonGrid(self.update_system))
        self.content.addStretch(1)


class SystemKernel(SystemPart):
    def __init__(self, parent=None):
        release = os.uname().release
        super().__init__('Kernel Linux', parent, {'Em uso': kernel_label(release), 'Versão completa': release},
                         'Nesta distribuição, o kernel vem junto com o sistema. A versão nova chega em Atualizar sistema '
                         'e começa a valer quando o computador reinicia.')


class SystemDriver(SystemPart):
    def __init__(self, parent=None):
        vendor, device = graphics_card()
        super().__init__('Driver de vídeo', parent, {'Placa': vendor, 'Driver em uso': graphics_driver(vendor, device)},
                         'Nesta distribuição, o driver vem junto com o sistema. A versão nova chega em Atualizar sistema '
                         'e começa a valer quando o computador reinicia.')


class KernelDialog(CardsPanel):
    fill = True
    FORTNITE = 'Baixa o kernel do CachyOS com as dependências e os componentes necessários para rodar Fortnite no Linux.'

    def __init__(self, parent=None):
        super().__init__('Kernel Linux', parent, 'O kernel em uso e com qual o computador liga.')
        self.process = None
        self.current = ''
        self.state = {}
        self.facts = FactRow('Em uso', 'Liga com', 'Secure Boot', 'TPM 2.0')
        self.content.insertWidget(self.content.indexOf(self.grid), self.facts)
        self.tags = {}

        arch, self.tags['arch'] = self.add_card('Arch Linux')
        arch.addWidget(words('O kernel padrão do sistema. Escolha a versão.'))
        self.versions = QComboBox()
        self.versions.setAccessibleName('Versão do kernel')
        self.versions.setEditable(True)
        self.versions.setInsertPolicy(QComboBox.NoInsert)
        self.versions.setFixedWidth(240)
        self.versions.editTextChanged.connect(self.update_button)
        arch.addWidget(self.versions)
        self.apply = QPushButton('Trocar versão', objectName='primary')
        self.apply.clicked.connect(self.choose)
        self.arch_default = QPushButton('Usar como principal')
        self.arch_default.clicked.connect(self.choose_arch)
        self.arch_default.hide()
        self.reload = QPushButton('Atualizar lista')
        self.reload.clicked.connect(lambda: self.load_catalog(remote=True))
        self.arch_row = ButtonGrid(self.apply, self.arch_default, self.reload)
        arch.addLayout(self.arch_row)
        self.catalog_status = words()
        self.catalog_status.hide()
        arch.addWidget(self.catalog_status)
        arch.addStretch()

        cachyos, self.tags['cachyos'] = self.add_card('CachyOS')
        self.cachyos_about = words(self.FORTNITE)
        cachyos.addWidget(self.cachyos_about)
        self.cachyos_status = words()
        cachyos.addWidget(self.cachyos_status)
        self.eac_setup = QPushButton('Preparar para Fortnite', objectName='primary')
        self.eac_setup.clicked.connect(self.setup_eac)
        cachyos.addLayout(ButtonGrid(self.eac_setup))
        cachyos.addStretch()

        recovery, self.tags['lts'] = self.add_card('Arch Linux LTS')
        self.lts = words('Kernel de recuperação')
        recovery.addWidget(self.lts)
        recovery.addWidget(words('Com o Secure Boot ligado, só inicia o que está assinado. O botão assina as entradas do Arch e do Arch LTS.'))
        self.secure_boot_prepare = QPushButton('Preparar Secure Boot')
        self.secure_boot_prepare.clicked.connect(self.prepare_secure_boot)
        recovery.addLayout(ButtonGrid(self.secure_boot_prepare))
        recovery.addStretch()
        self.arrange()
        self.content.addStretch(1)
        self.update_button()
        QTimer.singleShot(0, self, self.load_catalog)

    def update_button(self, *_):
        version = self.versions.currentText().strip()
        valid = bool(re.fullmatch(r'[0-9][0-9A-Za-z_.+]*-[0-9]+(?:\.[0-9]+)*', version))
        self.apply.setEnabled(valid and version != self.current)
        state = self.state
        self.secure_boot_prepare.setEnabled(state.get('secure_boot') in (
            'ativo', 'desativado', 'modo de configuração'))
        self.eac_setup.setVisible(not state.get('eac_default'))
        self.eac_setup.setEnabled(bool(state))
        self.arch_default.setVisible(any(state.get(key) for key in
                                         ('eac_default', 'eac_next', 'cachyos_default', 'cachyos_next')))
        self.arch_row.settle()

    def show_tags(self):
        """Mark the kernel in use, the main one and the one chosen for the next boot."""
        state = self.state
        release = state.get('running', '')
        running = ('cachyos' if '-cachyos' in release else 'lts' if release.endswith('-lts') else 'arch' if release else '')
        main = 'cachyos' if state.get('eac_default') or state.get('cachyos_default') else 'arch'
        following = 'cachyos' if state.get('eac_next') or state.get('cachyos_next') else ''
        for name, tag in self.tags.items():
            parts = [text for text, there in (('Em uso', name == running), ('Principal', name == main),
                                              ('No próximo boot', name == following)) if there]
            tag.setText(' · '.join(parts)); tag.setVisible(bool(parts))

    def render_catalog(self, state, remote):
        selected = self.versions.currentText()
        if not remote:
            self.state = state
            self.current = state.get('installed', '')
            preference = ('CachyOS EAC no próximo boot' if state.get('eac_next') else
                          'CachyOS no próximo boot' if state.get('cachyos_next') else
                          'CachyOS EAC' if state.get('eac_default') else
                          'CachyOS' if state.get('cachyos_default') else 'Arch Linux')
            self.facts.show_facts(Em_uso=state.get('running', '—'), Liga_com=preference,
                                  Secure_Boot=state.get('secure_boot', '—'), **{'TPM_2.0': state.get('tpm2', '—')})
            self.show_tags()
            self.lts.setText(f"Kernel de recuperação · {state.get('lts') or 'pacote ausente'}")
            self.cachyos_about.setText('O kernel do CachyOS com os componentes para rodar Fortnite no Linux.' if state.get('eac_default')
                                       else self.FORTNITE)
            self.cachyos_status.setText(
                state.get('eac_setup') or ('Pronto para Fortnite. Atualizar sistema mantém tudo em dia.' if state.get('eac_default') else
                                           'Os componentes já estão instalados.' if state.get('eac_packages') else ''))
            self.cachyos_status.setVisible(bool(self.cachyos_status.text()))
        current = self.current
        items = list(dict.fromkeys(v for v in (current, *state.get('versions', ())) if v))
        self.versions.blockSignals(True)
        self.versions.clear()
        self.versions.addItems(items)
        self.versions.setEditText(selected or current)
        self.versions.blockSignals(False)
        self.tell_catalog(state.get('error') or '')
        self.update_button()

    def tell_catalog(self, text):
        self.catalog_status.setText(text); self.catalog_status.setVisible(bool(text))

    def load_catalog(self, remote=False):
        if self.process is not None:
            return
        self.reload.setEnabled(False)
        if remote:
            self.tell_catalog('Atualizando a lista em segundo plano…')
        process = self.process = QProcess(self)
        deadline = QTimer(process)
        deadline.setSingleShot(True)
        deadline.timeout.connect(process.kill)

        def finish(code, *_):
            if self.process is not process:
                return
            deadline.stop()
            self.process = None
            self.reload.setEnabled(True)
            refresh = False
            try:
                if code:
                    raise ValueError('Não consegui consultar a lista de kernels.')
                state = json.loads(bytes(process.readAllStandardOutput()))
                self.render_catalog(state, remote)
                refresh = not remote and state.get('stale')
            except (ValueError, TypeError, AttributeError):
                self.tell_catalog('Lista indisponível. Você pode informar uma versão completa do Arch.')
            process.deleteLater()
            if refresh:
                self.load_catalog(remote=True)

        process.finished.connect(finish)
        process.errorOccurred.connect(lambda error: finish(1) if error == QProcess.FailedToStart else None)
        process.start(KERNEL_POLICY, ['--kernel-refresh' if remote else '--kernel-list'])
        if self.process is process:
            deadline.start(18000 if remote else 10000)

    def working(self):
        return self.process is not None

    def choose(self):
        if self.apply.isEnabled():
            version = self.versions.currentText().strip()
            self.controller.confirm_action(
                'Trocar o kernel Linux',
                f'Instalar Linux {version} e os headers correspondentes? O LTS permanece disponível. '
                'Para iniciar com a versão escolhida, selecione Callas OS Linux ao reiniciar.',
                lambda: self.controller.start('kernel:' + version, True), 'Trocar kernel')

    def prepare_secure_boot(self):
        self.controller.confirm_action(
            'Preparar Secure Boot',
            'Gerar as entradas assinadas do Arch e Arch LTS e gravar o certificado público na partição EFI? '
            'Se o Secure Boot estiver desativado, cadastre o certificado na base db do firmware antes de ativá-lo.',
            lambda: self.controller.start('secure-boot-prepare', True), 'Preparar')

    def setup_eac(self):
        steps = self.state.get('firmware_steps') or (
            'Ative TPM 2.0 (fTPM ou PTT) e IOMMU (AMD-Vi ou VT-d).',
            'Em Secure Boot, limpe as chaves (Clear Secure Boot Keys) e deixe o Secure Boot ativado.',
            'Salve e saia.')
        # What was prepared before usually only needs to be chosen again.
        prepared = self.state.get('eac_packages') and self.state.get('secure_boot') == self.state.get('tpm2') == 'ativo'
        self.controller.confirm_action(
            'Preparar para Fortnite',
            'A Central baixa o kernel do CachyOS com os componentes do Easy Anti-Cheat e o driver de vídeo compatível. '
            + ('Se o computador reiniciar na BIOS, faça lá:\n\n' if prepared else 'Depois, o computador reinicia na BIOS. Lá:\n\n')
            + '\n'.join(f'{number}. {step}' for number, step in enumerate(steps, 1)) + '\n\n'
            'O resto é automático e o computador reinicia sozinho até duas vezes. '
            'Se houver Windows com BitLocker, tenha a chave de recuperação em mãos.',
            lambda: self.controller.start('eac-setup', True), 'Preparar')

    def choose_arch(self):
        self.controller.confirm_action(
            'Usar Arch como principal', 'Priorizar o Arch Linux na ordem de inicialização?',
            lambda: self.controller.start('boot-profile:arch', True), 'Aplicar')


PICTURES = {}


def picture(filename, width=1100):
    """The wallpapers are huge; keep a reduced copy so changing themes is immediate."""
    if (filename, width) not in PICTURES:
        image = QPixmap(filename)
        if image.width() > width:
            image = image.scaledToWidth(width, Qt.SmoothTransformation)
        PICTURES[filename, width] = image
    return PICTURES[filename, width]


def cover(painter, area, image):
    """Fill the area without stretching the picture."""
    if not image.isNull():
        scale = min(image.width() / area.width(), image.height() / area.height())
        width, height = area.width() * scale, area.height() * scale
        painter.drawPixmap(area, image, QRectF((image.width() - width) / 2, (image.height() - height) / 2, width, height))


class ThemePreview(QWidget):
    """How the desktop looks with the chosen theme and options."""
    def __init__(self, *, login=False):
        super().__init__()
        self.login = login
        self.image, self.blurred = QPixmap(), QPixmap()
        self.accent = QColor('#67c7ff')
        self.surface = QColor('#10192d')
        self.floating = self.glass = False
        self.window_opacity, self.panel_opacity = .52, .6
        self.menu_icon = None
        self.lean = 0  # The slope of the column that shows it.
        self.in_use = False
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def set_theme(self, filename, accent, surface, *, window=.52, panel=.6):
        self.window_opacity, self.panel_opacity = float(window), float(panel)
        self.image = picture(filename)
        # Reduced and stretched again, the picture becomes what is seen through the glass.
        self.blurred = QPixmap() if self.image.isNull() else self.image.scaled(
            44, 44, Qt.KeepAspectRatio, Qt.SmoothTransformation).scaled(
            self.image.size() / 4, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        self.accent = QColor(accent)
        self.surface = QColor(surface)
        self.update()

    def set_options(self, *, floating, menu_icon, glass):
        self.floating, self.menu_icon, self.glass = floating, menu_icon, glass
        self.update()

    def tinted(self, opacity):
        color = QColor(self.surface)
        color.setAlphaF(opacity)
        return color

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        area = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        shape = plate_shape(area, self.lean, 14)
        painter.setClipPath(shape)
        painter.fillRect(area, self.palette().color(QPalette.Base))
        cover(painter, area, self.image)
        # The desktop stays between the two slanted sides.
        room = area.adjusted(self.lean, 0, -self.lean, 0)
        if room.width() > 150:
            if self.login:
                (self.paint_lock if PORTABLE else self.paint_horizon)(painter, area)
            else:
                self.paint_window(painter, room, area)
                self.paint_panel(painter, room, area)
            if self.in_use: paint_badge(painter, QPointF(area.left() + self.lean + 14, area.top() + 12), self.font())
        painter.setClipping(False)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(self.accent).lighter(118), 2.4))
        painter.drawPath(shape)

    def paint_glass(self, painter, shape, area, opacity):
        """A surface of the desktop, with the wallpaper blurred behind it."""
        painter.save()
        painter.setClipPath(shape, Qt.IntersectClip)
        cover(painter, area, self.blurred)
        painter.fillPath(shape, self.tinted(opacity))
        painter.restore()
        painter.setPen(QPen(QColor(255, 255, 255, 42), 1)); painter.setBrush(Qt.NoBrush)
        painter.drawPath(shape)

    def paint_horizon(self, painter, area):
        """The login of Callas OS: the same drawing as temas/sddm/Main.qml, reduced."""
        light = QColor(self.accent)
        clear = QColor(light); clear.setAlpha(0)
        right = area.right() - self.lean - 18
        room = QRectF(area.left(), area.top(), right - area.left(), area.height())
        self.write(painter, QRectF(room.left(), area.top() + 14, room.width(), 34), '14:27', 28, Qt.AlignRight)
        self.write(painter, QRectF(room.left(), area.top() + 46, room.width(), 16), 'terça-feira, 29 de dezembro', 11, Qt.AlignRight)
        middle = area.center().x()
        photo = min(26, area.height() * .065)
        place = min(area.center().y() + .1965 * max(area.height(), area.width() * 941 / 1671), area.bottom() - photo - 62)
        wide = min(area.width() - 2 * self.lean, 460) / 2
        line = QLinearGradient(middle - wide, 0, middle + wide, 0)
        for stop, color in ((0, clear), (.35, light), (.5, light.lighter(150)), (.65, light), (1, clear)):
            line.setColorAt(stop, color)
        painter.fillRect(QRectF(middle - wide, place - 1, wide * 2, 2), line)
        painter.setPen(QPen(QColor('#e6f4fc'), 2)); painter.setBrush(self.tinted(1))
        painter.drawEllipse(QPointF(middle, place), photo, photo)
        painter.setPen(Qt.NoPen); painter.setBrush(QColor('#e6edf5'))
        painter.drawEllipse(QPointF(middle, place - photo * .25), photo * .3, photo * .3)
        painter.drawChord(QRectF(middle - photo * .55, place + photo * .15, photo * 1.1, photo * 1.1), 0, 180 * 16)
        field = QRectF(middle - 62, place + photo + 22, 124, 24)
        painter.fillRect(QRectF(field.left(), field.bottom(), field.width(), 1.5), light)
        for dot in range(6):
            painter.drawEllipse(QPointF(field.left() + 8 + dot * 9, field.center().y()), 2.2, 2.2)
        painter.setBrush(light)
        painter.drawEllipse(QPointF(field.right() - 10, field.center().y()), 8, 8)

    def paint_lock(self, painter, area):
        font = QFont(self.font())
        font.setPixelSize(26)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor('#f1f6ff'))
        middle = area.center()
        painter.drawText(QRectF(area.left(), area.top() + area.height() * .06, area.width(), 34), Qt.AlignCenter, '14:27')
        field = QRectF(middle.x() - 52, area.bottom() - area.height() * .1 - 22, 104, 22)
        painter.setPen(QPen(self.accent, 1))
        painter.setBrush(self.tinted(.8))
        painter.drawRoundedRect(field, 11, 11)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#f1f6ff'))
        for dot in range(6):
            painter.drawEllipse(QPointF(middle.x() - 25 + dot * 10, field.center().y()), 2, 2)

    def write(self, painter, area, text, pixels, align=Qt.AlignCenter):
        font = QFont(self.font()); font.setPixelSize(pixels); painter.setFont(font)
        painter.setPen(QColor('#e6edf5'))
        painter.drawText(area, align | Qt.AlignVCenter, QFontMetrics(font).elidedText(text, Qt.ElideRight, int(area.width())))
        painter.setPen(Qt.NoPen)

    def paint_window(self, painter, room, area):
        """A folder window in the colours of the theme."""
        wide = min(room.width() * .84, 720)
        window = QRectF(room.center().x() - wide / 2, room.top() + max(42, room.height() * .1), wide, 0)
        window.setBottom(room.top() + min(room.height() * .73, room.height() - 66))
        shape = QPainterPath(); shape.addRoundedRect(window, 11, 11)
        self.paint_glass(painter, shape, area, self.window_opacity if self.glass else .97)
        small, tight = window.width() < 430, window.width() < 280
        size = 10 if small else 12
        bar = 24 if small else 30
        self.write(painter, QRectF(window.left(), window.top(), window.width() - (52 if tight else 0), bar), 'Pasta pessoal', size)
        painter.setBrush(QColor(255, 255, 255, 120))
        for index in range(3):
            painter.drawEllipse(QPointF(window.right() - 14 - index * 13, window.top() + bar / 2), 2.6, 2.6)
        line = QColor(255, 255, 255, 24)
        painter.fillRect(QRectF(window.left(), window.top() + bar, window.width(), 1), line)
        side = QRectF(window.left(), window.top() + bar + 1, 0 if tight else max(88, window.width() * .23), window.height() - bar - 1)
        if not tight: painter.fillRect(QRectF(side.right(), side.top(), 1, side.height()), line)
        step = size * 2.1
        for index, name in enumerate(('Pasta pessoal', 'Documentos', 'Downloads', 'Imagens', 'Vídeos', 'Jogos')):
            row = QRectF(side.left() + 7, side.top() + 8 + index * step, side.width() - 14, step - 2)
            if tight or row.bottom() > side.bottom() - 4: break
            if not index:
                chosen = QColor(self.accent); chosen.setAlpha(110)
                painter.setBrush(chosen); painter.drawRoundedRect(row, 5, 5)
            self.write(painter, row.adjusted(8, 0, -4, 0), name, size, Qt.AlignLeft)
        columns = 2 if tight else 3 if small else 4
        width = (window.right() - side.right() - 16) / columns
        folder = min(width * .5, 46)
        for index, name in enumerate(('Documentos', 'Downloads', 'Imagens', 'Jogos', 'Músicas', 'Projetos', 'Vídeos', 'Público')):
            x = side.right() + 8 + index % columns * width + (width - folder) / 2
            y = side.top() + 12 + index // columns * (folder * .86 + size + 18)
            if y + folder * .86 + size + 8 > window.bottom(): break
            back = QColor(self.accent); back.setAlpha(170)
            painter.setBrush(back)
            painter.drawRoundedRect(QRectF(x, y, folder * .48, folder * .4), 4, 4)
            painter.drawRoundedRect(QRectF(x, y + folder * .1, folder, folder * .5), 4, 4)
            painter.setBrush(self.accent)
            painter.drawRoundedRect(QRectF(x, y + folder * .24, folder, folder * .56), 4, 4)
            self.write(painter, QRectF(x + folder / 2 - width / 2 + 2, y + folder * .86, width - 4, size + 6), name, size)

    def paint_panel(self, painter, room, area):
        height = 34 if room.width() < 460 else 42
        wide = min(room.width() * .86, 740)
        panel = (QRectF(room.center().x() - wide / 2, area.bottom() - height - 14, wide, height) if self.floating
                 else QRectF(area.left() - 4, area.bottom() - height, area.width() + 8, height + 4))
        shape = QPainterPath(); shape.addRoundedRect(panel, 13 if self.floating else 0, 13 if self.floating else 0)
        self.paint_glass(painter, shape, area, self.panel_opacity)
        painter.setPen(Qt.NoPen)
        middle = panel.top() + height / 2
        left = panel.left() + 13 if self.floating else area.left() + 22
        icon = height * .58
        if self.menu_icon:
            self.menu_icon.paint(painter, QRect(int(left), int(middle - icon / 2), int(icon), int(icon)))
        else:
            painter.setBrush(QColor('#dbe4ee'))
            for index in range(4):
                painter.drawRoundedRect(QRectF(left + 3 + index % 2 * 9, middle - 8 + index // 2 * 9, 7, 7), 2, 2)
        end = panel.right() - 15 if self.floating else area.right() - self.lean - 15
        for index in range(max(1, min(5, int((end - 60 - left - icon - 12) / (icon + 9))))):
            painter.setBrush(self.accent if index == 0 else QColor(255, 255, 255, 58))
            painter.drawRoundedRect(QRectF(left + icon + 12 + index * (icon + 9), middle - icon / 2, icon, icon), 7, 7)
        self.write(painter, QRectF(end - 60, panel.top(), 60, height), '14:27', 13, Qt.AlignRight)


def paint_badge(painter, place, font):
    font = QFont(font); font.setPixelSize(12); font.setWeight(QFont.DemiBold)
    badge = QRectF(place.x(), place.y(), 62, 22)
    painter.setPen(Qt.NoPen); painter.setBrush(QColor(4, 18, 13, 215))
    painter.drawRoundedRect(badge, 11, 11)
    painter.setFont(font); painter.setPen(QColor('#7fe0b5'))
    painter.drawText(badge, Qt.AlignCenter, 'Em uso')


class ThemeColumn(QToolButton):
    """One theme as a slanted column with its wallpaper; the chosen one opens and shows the desktop."""
    def __init__(self, theme, parent):
        super().__init__(parent)
        self.image = picture(theme['desktop'])
        self.in_use, self.lean = False, 0
        self.setText(theme['name'])
        self.setToolTip(theme['name'])
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)

    def set_in_use(self, in_use):
        self.in_use = in_use
        self.setAccessibleDescription('Em uso' if in_use else '')
        self.update()

    def settle(self, area, lean):
        self.lean = lean
        self.setGeometry(area)
        # The neighbours overlap at the slanted sides: each one answers only inside its own shape.
        self.setMask(QRegion(plate_shape(QRectF(self.rect()).adjusted(-3, 0, 3, 0), lean, 1).toFillPolygon().toPolygon()))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        area = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        shape = plate_shape(area, self.lean, 14)
        painter.setClipPath(shape)
        painter.fillRect(area, QColor('#111a29'))
        cover(painter, area, self.image)
        lit = self.underMouse() or self.hasFocus()
        if not lit: painter.fillRect(area, QColor(3, 6, 10, 56))
        shade = QLinearGradient(0, area.bottom() - 110, 0, area.bottom())
        shade.setColorAt(0, QColor(0, 0, 0, 0)); shade.setColorAt(1, QColor(0, 0, 0, 225))
        painter.fillRect(QRectF(area.left(), area.bottom() - 110, area.width(), 110), shade)
        # At this height the column is a little to the right of its foot.
        foot = QRectF(area.left() + self.lean * .1, area.bottom() - 42, area.width() - self.lean, 28)
        font = QFont(self.font()); font.setWeight(QFont.DemiBold)
        text, pixels = self.text().removesuffix(' Glass'), 15
        font.setPixelSize(pixels)
        while pixels > 11 and QFontMetrics(font).horizontalAdvance(text) > foot.width() - 12:
            pixels -= 1; font.setPixelSize(pixels)
        painter.setFont(font); painter.setPen(QColor('#f5f8ff'))
        painter.drawText(foot, Qt.AlignCenter, text)
        if self.in_use:
            paint_badge(painter, QPointF(area.left() + self.lean * .95 + (area.width() - self.lean - 62) / 2, area.top() + 14), self.font())
        painter.setClipping(False)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor('#57cff4' if lit else '#33424f'), 2 if self.hasFocus() else 1.2))
        painter.drawPath(shape)


class ThemeFan(QWidget):
    """The themes side by side, like the feathers of the first screen. Choosing one opens its column."""
    GAP = 9

    def __init__(self, themes):
        super().__init__()
        self.columns = [ThemeColumn(theme, self) for theme in themes]
        self.desktop, self.lock = ThemePreview(), ThemePreview(login=True)
        for preview in (self.desktop, self.lock): preview.setParent(self)
        self.lock.hide()
        self.chosen, self.widths = 0, []
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(240); self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.setStartValue(0.0); self.motion.setEndValue(1.0)
        self.motion.valueChanged.connect(self.move_columns)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(230)

    def show_lock(self, visible):
        self.lock.setVisible(visible); self.desktop.setVisible(not visible)

    def wanted(self):
        count = len(self.columns)
        if not count: return []
        room = self.width() - self.slope() - self.GAP * (count - 1)
        narrow = max(66, min(168, room * .092))
        return [room - narrow * (count - 1) if index == self.chosen else narrow for index in range(count)]

    def slope(self):
        return self.height() * .12

    def open(self, index):
        self.chosen = index
        self.before = self.widths
        self.motion.stop()
        if self.isVisible() and self.before: self.motion.start()
        else: self.arrange(self.wanted())

    def move_columns(self, part):
        self.arrange([old + (new - old) * part for old, new in zip(self.before, self.wanted())])

    def arrange(self, widths):
        self.widths = widths
        lean, left = self.slope(), 0
        for index, (column, width) in enumerate(zip(self.columns, widths)):
            right = left + width + lean
            area = QRect(round(left), 0, round(right) - round(left), self.height())
            column.settle(area, lean)
            if index == self.chosen:
                for preview in (self.desktop, self.lock):
                    preview.lean = lean; preview.setGeometry(area); preview.raise_(); preview.update()
            left += width + self.GAP

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.motion.stop()
        self.arrange(self.wanted())


class OptionCell(QWidget):
    """An option with what happens to it now; the words also turn it on and off."""
    def __init__(self, title, control, on='', off=''):
        super().__init__()
        self.control, self.told = control, (off, on)
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(12)
        row.addWidget(control, alignment=Qt.AlignVCenter)
        self.words = QVBoxLayout(); self.words.setSpacing(1); row.addLayout(self.words, 1)
        self.title, self.about = QLabel(title, objectName='optionTitle'), QLabel('', objectName='programInfo')
        for label in (self.title, self.about):
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            self.words.addWidget(label)
        self.about.setVisible(bool(on))
        if isinstance(control, QCheckBox):
            control.toggled.connect(self.tell); self.tell(control.isChecked())

    def tell(self, on):
        self.about.setText(self.told[bool(on)])

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and isinstance(self.control, QCheckBox) and self.control.isEnabled() \
                and self.rect().contains(event.position().toPoint()):
            self.control.click()
        else:
            super().mouseReleaseEvent(event)


class IconPicker(QWidget):
    """The icons of the KDE menu. The marked one is in use, and clicking another puts it there right away."""
    picked = Signal(str)

    def __init__(self):
        super().__init__()
        self.name = ''
        self.buttons = {}
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(6)
        for name, (label, _) in MENU_ICONS.items():
            button = self.buttons[name] = QToolButton(objectName='menuIcon')
            button.setIcon(menu_icon(name)); button.setIconSize(QSize(22, 22)); button.setFixedSize(36, 36)
            button.setCheckable(True); button.setToolTip(label); button.setAccessibleName(f'Ícone do menu: {label}')
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _checked, name=name: self.picked.emit(name))
            row.addWidget(button)

    def show_choice(self, name):
        self.name = name if name in MENU_ICONS else ''
        for key, button in self.buttons.items(): button.setChecked(key == self.name)


class AreaProgress(QFrame):
    """What an area is downloading for itself, told right there. The complete text is in the history."""
    def __init__(self):
        super().__init__(objectName='card')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 12, 12); layout.setSpacing(8)
        row = QHBoxLayout(); row.setSpacing(8); layout.addLayout(row)
        words = QVBoxLayout(); words.setSpacing(3); row.addLayout(words, 1)
        self.stage, self.status = QLabel('', objectName='stage'), QLabel('', objectName='subtitle')
        for label in (self.stage, self.status):
            label.setTextFormat(Qt.PlainText); label.setWordWrap(True)
            words.addWidget(label)
        self.restart = QPushButton('Reiniciar agora', objectName='primary')
        self.restart.setToolTip('Salve seus arquivos antes: o computador reinicia na hora.')
        self.details = QPushButton('Ver detalhes', objectName='link')
        self.cancel = QPushButton('Cancelar', objectName='link')
        self.dismiss = QPushButton('Fechar', objectName='link')
        for button in (self.restart, self.details, self.cancel, self.dismiss):
            row.addWidget(button, alignment=Qt.AlignVCenter)
        self.bar = SmoothBar(); self.bar.setRange(0, 0)
        layout.addWidget(self.bar)
        self.hide()

    def tell(self, state, stage, status, percent=None, *, cancellable=False, restart=False):
        running = state == 'running'
        self.stage.setText(stage); self.status.setText(status)
        self.bar.setRange(0, 0 if percent is None else 100)
        if percent is not None: self.bar.setValue(percent)
        self.bar.setVisible(running)
        self.cancel.setVisible(running and cancellable)
        self.dismiss.setVisible(not running)
        self.details.setVisible(running or state == 'failed')
        self.restart.setVisible(restart)
        self.show()


class AppearancePage(HelperPage):
    def __init__(self, parent):
        super().__init__('Aparência', parent, banner=False)
        self.themes = read_json_file(THEME_CATALOG, [])
        self.active_theme = None
        self.wanted_theme, self.first_reading = None, True
        self.changed = False  # An option was touched and is still to be applied.
        self.options_before = {}
        self.glass = self.kvantum = False
        see_through(self.scroll)
        self.content.setContentsMargins(24, 14, 24, 14)

        self.header = WrappingHeader()
        self.back = back_button(self.reject)
        self.heading = QLabel('Aparência', objectName='title'); self.heading.setContentsMargins(6, 0, 8, 0)
        self.view_group, self.views = filter_buttons(self, (
            ('desktop', 'Área de trabalho'), ('lock', 'Tela de bloqueio' if PORTABLE else 'Tela de login')), 'desktop', self.show_view)
        self.undo_options = QPushButton('Desfazer', objectName='link')
        self.undo_options.setToolTip('Desfaz a última mudança feita só nas opções.')
        self.undo_options.clicked.connect(self.revert_options)
        self.apply_options = QPushButton('Só as opções', objectName='link')
        self.apply_options.setToolTip('Aplica o que está ligado embaixo e mantém o tema que você usa.')
        self.apply_options.clicked.connect(self.change_options)
        self.restore_button = QPushButton('Voltar à aparência anterior', objectName='link')
        self.restore_button.clicked.connect(self.restore)
        self.apply_button = QPushButton('Aplicar', objectName='primary')
        self.apply_button.setEnabled(bool(self.themes))
        self.apply_button.clicked.connect(self.apply_choice)
        for button in (self.undo_options, self.apply_options, self.restore_button):
            button.setParent(self.header)  # Entering the header later would hide it for a moment.
            button.hide()
        self.content.insertWidget(0, self.header)

        self.fan = ThemeFan(self.themes)
        self.desktop_preview, self.login_preview = self.fan.desktop, self.fan.lock
        self.theme_buttons = QButtonGroup(self)
        for index, column in enumerate(self.fan.columns): self.theme_buttons.addButton(column, index)
        self.content.insertWidget(1, self.fan, 1)
        # What a theme needs is downloaded here, without taking the person to another page.
        self.progress = AreaProgress()
        self.progress.details.clicked.connect(lambda: self.controller.show_activity())
        self.progress.cancel.clicked.connect(lambda: self.controller.cancel_operation())
        self.progress.restart.clicked.connect(lambda: self.controller.restart())
        self.progress.dismiss.clicked.connect(self.dismiss_progress)
        self.content.insertWidget(2, self.progress)

        self.wallpapers, self.layout_choice, self.dolphin_choice, self.lock_choice, self.rotate = (
            Switch(name) for name in ('Wallpaper', 'Dock flutuante', 'Vidro no Dolphin', 'Tela de bloqueio', 'Trocar ao ligar'))
        self.icon_choice = IconPicker()
        self.icon_choice.show_choice(menu_icon_in_use())
        self.icon_choice.picked.connect(self.choose_icon)
        self.rotate_wallpaper = QCheckBox('Com o wallpaper', objectName='programCheck')
        self.rotate_wallpaper.setAccessibleName('Trocar também o wallpaper')
        self.rotate_wallpaper.setStyleSheet('font-size: 12px;')
        stays = 'Fica como está'
        self.icon_cell = OptionCell('Ícone do menu', self.icon_choice, 'Clique para trocar')
        turning = OptionCell('Trocar ao ligar', self.rotate)
        turning.setToolTip('Um tema novo cada vez que o PC liga.')
        turning.words.addWidget(self.rotate_wallpaper)
        self.cells = [OptionCell('Wallpaper', self.wallpapers, 'A imagem do tema', stays),
                      OptionCell('Dock flutuante', self.layout_choice, 'Barra solta da borda', stays),
                      OptionCell('Vidro no Dolphin', self.dolphin_choice, 'Pastas transparentes', 'Sem vidro'),
                      self.icon_cell,
                      OptionCell('Tela de bloqueio', self.lock_choice, 'A imagem do Callas OS', stays),
                      turning]
        panel = QFrame(objectName='card')
        self.options_grid = QGridLayout(panel)
        self.options_grid.setContentsMargins(18, 11, 18, 11); self.options_grid.setHorizontalSpacing(20); self.options_grid.setVerticalSpacing(11)
        self.content.addWidget(panel)
        # Rotation is stored by the appearance helper, which also runs at login.
        for choice, name in ((self.wallpapers, 'wallpaper'), (self.layout_choice, 'layout'),
                             (self.lock_choice, 'lock'), (self.dolphin_choice, 'dolphin')):
            remember(choice, name)
            choice.clicked.connect(self.touch)
            choice.toggled.connect(self.show_choices)
        if not PORTABLE:
            # The installed Callas OS always themes these two by itself.
            for choice in (self.lock_choice, self.dolphin_choice):
                choice.setChecked(True)
                choice.setEnabled(False)
                choice.setToolTip('Já faz parte do Callas OS.')
        self.theme_buttons.idToggled.connect(lambda index, checked: self.show_preview(index) if checked else None)
        if self.themes:
            self.theme_buttons.button(0).setChecked(True)
        self.show_choices()
        self.rotate.toggled.connect(self.rotate_wallpaper.setEnabled)
        self.rotation_loaded = False
        self.rotate.toggled.connect(self.save_rotation)
        self.rotate_wallpaper.toggled.connect(self.save_rotation)
        self.rotate_wallpaper.setEnabled(False)
        self.controls = [*self.theme_buttons.buttons(), self.layout_choice, self.icon_choice, self.wallpapers,
                         self.apply_button, self.rotate, self.rotate_wallpaper,
                         self.lock_choice, self.restore_button, self.dolphin_choice,
                         self.undo_options, self.apply_options]
        QTimer.singleShot(0, self, lambda: self.run([APPEARANCE_HELPER, 'status'], self.loaded))

    def follow_operation(self):
        """Show the download of this area; opened again, the page still tells what was left to solve."""
        window = self.controller
        if not window.told_in_appearance(): return
        state = window.live_state
        appeared = self.progress.isHidden()
        if state == 'running':
            waiting = not window.details.toPlainText().strip() and not window.cancelling
            self.progress.tell(state, window.live_title, WAITING_TEXT if waiting else
                               ' · '.join(filter(None, (window.stage.text().replace(' atualizações', ' o Kvantum, que faz o vidro'), window.progress.words()))),
                               window.bar.value() if window.bar.maximum() else None,
                               cancellable=can_cancel(window.action) and not window.cancelling)
        else:
            self.progress.tell(state, window.stage.text(), window.status.text(), restart=window.reboot_pending)
        if appeared: self.scroll.verticalScrollBar().setValue(0)

    def dismiss_progress(self):
        self.controller.appearance_told = True
        self.progress.hide()

    def operation_finished(self):
        """The page reads again what is installed, and the theme in use stays the one applied."""
        self.follow_operation()
        if self.worker is not None:
            QTimer.singleShot(200, self, self.operation_finished)
            return
        self.run([APPEARANCE_HELPER, 'status'], lambda output: self.load_options(json.loads(output)))

    def needs_glass(self):
        """The package is still missing and is not already on its way."""
        window = self.controller
        return not self.kvantum and not (window.process is not None and window.action == GLASS_ACTION)

    def choose_theme(self, index):
        """Show a theme that was searched; applying it is still up to the person."""
        if self.first_reading: self.wanted_theme = index  # The first reading would select the one in use.
        self.theme_buttons.button(index).setChecked(True)
        self.controller.spotlight(self.theme_buttons.button(index), self.scroll)

    def paintEvent(self, _event):
        paint_glow(QPainter(self), self.rect(), QPointF(self.width() / 2, 60), max(360, self.width() * .3), .55)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange_page()

    def arrange_page(self):
        """The header and the options in one line on a large screen, and in more lines when they do not fit."""
        extra = [button for button in (self.undo_options, self.apply_options, self.restore_button) if not button.isHidden()]
        self.header.arrange(self.width() - 48, [self.back, self.heading], [self.view_group], extra, [self.apply_button])
        columns = 6 if self.width() >= 1420 else 3 if self.width() >= 800 else 2
        if self.options_grid.property('columns') != columns:
            self.options_grid.setProperty('columns', columns)
            for index, cell in enumerate(self.cells): self.options_grid.addWidget(cell, index // columns, index % columns)
            for index in range(6): self.options_grid.setColumnStretch(index, int(index < columns))

    def show_view(self, name):
        self.views[name].setChecked(True)
        self.fan.show_lock(name == 'lock')

    def touch(self, *_):
        self.changed = True
        self.show_choices()

    def choose_icon(self, name):
        """The menu changes at the click; the theme and the options still to be applied stay as they are."""
        before = self.icon_choice.name
        if self.worker is not None or not self.themes:
            self.icon_choice.show_choice(before)
            return
        self.icon_choice.show_choice(name)
        self.show_choices()

        def changed(_):
            self.icon_applied(name)
            self.run([APPEARANCE_HELPER, 'status'], told)

        def told(output):
            self.load_options(json.loads(output))
            self.feedback.setText(f'Ícone do menu trocado para {MENU_ICONS[name][0]}.')

        def failed():
            self.icon_choice.show_choice(before)
            self.show_choices()
        theme = self.themes[max(0, self.theme_buttons.checkedId())]['id']
        self.run([APPEARANCE_HELPER, 'options', theme, '--menu-icon', name], changed, failed=failed)

    def icon_applied(self, name):
        save_choice('menu_icon_in_use', name)
        self.icon_choice.show_choice(name)
        self.show_choices()

    def in_collection(self):
        return self.active_theme in [theme['id'] for theme in self.themes]

    def show_choices(self, *_):
        """The preview, the words and the button follow what is chosen."""
        index = self.theme_buttons.checkedId()
        theme = self.themes[index] if index >= 0 else {}
        icon = self.icon_choice.name
        # The preview of a theme with its own icon shows what applying it will bring.
        shown = icon if not theme or theme['id'] == self.active_theme else THEME_MENU_ICONS.get(theme['id'], icon)
        self.desktop_preview.set_options(floating=self.layout_choice.isChecked(),
                                         menu_icon=menu_icon(shown) if shown else None,
                                         glass=self.dolphin_choice.isChecked())
        self.icon_cell.about.setText(MENU_ICONS[icon][0] if icon else 'Clique para trocar')
        if theme:
            only = theme['id'] == self.active_theme and self.changed
            self.apply_button.setText('Aplicar opções' if only else 'Aplicar ' + theme['name'].removesuffix(' Glass'))
            self.apply_button.setToolTip('Muda só as opções. O tema continua o mesmo.' if only else
                                         'Muda as cores, os ícones e o que estiver ligado embaixo.' + (
                                             ' O menu recebe o ícone deste tema.' if theme['id'] in THEME_MENU_ICONS else ''))
        chosen = [self.wallpapers, self.layout_choice, *([self.lock_choice] if PORTABLE else [])]
        # With a Callas theme in use, the main button already knows when only the options changed.
        self.apply_options.setVisible(bool(self.themes) and not self.first_reading and not self.in_collection() and (
            any(choice.isChecked() for choice in chosen)
            or PORTABLE and self.dolphin_choice.isChecked() != self.glass))
        self.undo_options.setVisible(bool(self.options_before))
        self.arrange_page()

    def apply_choice(self):
        """One button: only the options when the theme shown is the one in use and just they were touched."""
        index = self.theme_buttons.checkedId()
        if index >= 0 and self.changed and self.themes[index]['id'] == self.active_theme: self.change_options()
        else: self.apply()

    def load_options(self, settings):
        self.options_before = settings.get('options_before') or {}
        self.glass = settings.get('dolphin_glass') is True
        self.kvantum = bool(settings.get('kvantum'))
        self.restore_button.setVisible(PORTABLE and bool(settings.get('original')))
        self.show_choices()

    def options_changed(self, message, then=None):
        """Read the result without touching the theme chosen in the preview."""
        def refreshed(output):
            self.changed = False
            self.load_options(json.loads(output))
            self.feedback.setText(message)
            if then:
                then()
        self.run([APPEARANCE_HELPER, 'status'], refreshed)

    def change_options(self):
        index = self.theme_buttons.checkedId()
        if index < 0 or self.worker is not None:
            return
        command = [APPEARANCE_HELPER, 'options', self.themes[index]['id']]
        if self.layout_choice.isChecked():
            command.append('--layout')
        if self.wallpapers.isChecked():
            command.append('--desktop')
        message = 'Alterações aplicadas. O tema continua o mesmo.'
        install = False
        if PORTABLE:
            glass = self.dolphin_choice.isChecked()
            if self.lock_choice.isChecked():
                command.append('--lock')
            command += ['--dolphin', 'on' if glass else 'off']
            if glass and not self.glass:
                install = self.needs_glass()
                if not self.in_collection():
                    message += ' O vidro no Dolphin aparece quando um tema da Central estiver em uso.'
        if not install:
            self.run(command, lambda _: self.options_changed(message))
            return
        if self.controller.wait_for_operation(): return
        text = 'O vidro no Dolphin precisa do Kvantum. Aplicar as opções e instalar esse pacote agora?'
        if portable_platform().get('immutable'):
            text += '\n\nNeste sistema, o pacote é acrescentado à imagem e o vidro aparece depois de reiniciar.'
        self.controller.confirm_action(
            'Aplicar as opções?', text,
            lambda: self.run(command, lambda _: self.options_changed(
                message, lambda: self.controller.start(GLASS_ACTION, stay=True))), 'Aplicar e instalar')

    def revert_options(self):
        before = self.options_before

        def reverted(_):
            # The marks follow what came back, or the next Aplicar would redo the change.
            if 'menu_icon' in before:
                icons = {Path(menu['icon']).name for panel in before['menu_icon'] for menu in panel['menus']}
                self.icon_applied(next((name for name, (_, file) in MENU_ICONS.items() if icons == {file}), ''))
            if 'dolphin' in before:
                self.dolphin_choice.setChecked(before['dolphin'])
                save_choice('dolphin', before['dolphin'])
            self.options_changed('Última alteração desfeita.')
        self.run([APPEARANCE_HELPER, 'restore-options'], reverted)

    def mark_active(self, name):
        self.active_theme = name
        for index, theme in enumerate(self.themes):
            self.theme_buttons.button(index).set_in_use(theme['id'] == name)
        self.show_choices()
        self.show_in_use()

    def show_in_use(self):
        index = self.theme_buttons.checkedId()
        for preview in (self.desktop_preview, self.login_preview):
            preview.in_use = index >= 0 and self.themes[index]['id'] == self.active_theme
            preview.update()

    def show_preview(self, index):
        theme = self.themes[index]
        desktop = theme['desktop']
        accent = theme.get('accent', '#67c7ff')
        background = theme.get('background', '#10192d')
        self.desktop_preview.set_theme(desktop, accent, theme.get('panel', background),
                                       window=theme.get('opacity', .52), panel=theme.get('panel_opacity', .6))
        self.login_preview.set_theme(str(LOCK_WALLPAPER if PORTABLE else LOGIN_WALLPAPER), accent, background)
        self.fan.open(index)
        self.show_in_use()
        self.show_choices()

    def loaded(self, output):
        settings = json.loads(output)
        if PORTABLE:
            if 'dolphin' not in saved_choices():
                # Glass that is already on stays on until the person decides.
                self.dolphin_choice.setChecked(settings.get('dolphin_glass') is True)
        self.load_options(settings)
        self.rotation_loaded = False
        self.rotate.setChecked(bool(settings.get('rotation')))
        self.rotate_wallpaper.setChecked(bool(settings.get('rotate_wallpaper')))
        self.rotate_wallpaper.setEnabled(self.rotate.isChecked())
        self.rotation_loaded = True
        config = ConfigParser(interpolation=None, strict=False)
        try:
            config.read(kde_config(), encoding='utf-8')
            active = config.get('General', 'ColorScheme', fallback='').removeprefix('Callas-')
        except ConfigError:
            active = settings.get('active')
        self.mark_active(active)
        for index, theme in enumerate(self.themes):
            if theme['id'] == active:
                self.theme_buttons.button(index).setChecked(True)
                break
        if self.wanted_theme is not None:
            self.theme_buttons.button(self.wanted_theme).setChecked(True)
        self.wanted_theme, self.first_reading = None, False
        self.show_choices()
        if settings.get('error'):
            self.feedback.setText('A última rotação falhou: ' + settings['error'])
        elif self.rotate.isChecked():
            self.feedback.setText('Rotação ativa. A próxima troca acontece no primeiro login após reiniciar.')
        elif settings.get('offer_migration'):
            self.feedback.setText('Sua aparência atual foi preservada. Selecione um tema para experimentar a coleção.')

    def apply(self):
        index = self.theme_buttons.checkedId()
        if index < 0 or self.worker is not None:
            return
        theme = self.themes[index]
        desktop = [APPEARANCE_HELPER, 'apply', theme['id'], '--colors']
        login = [APPEARANCE_HELPER, 'sddm', theme['id']]

        def apply_desktop(then):
            def applied(_):
                if icon: self.icon_applied(icon)
                then()
            self.run(desktop, applied)
        activate = not (GLASS_SDDM.is_file() or GLASS_SDDM_AFTER_LEGACY.is_file())
        if activate:
            login.append('--activate')
        if self.layout_choice.isChecked():
            desktop.append('--layout')
        icon = THEME_MENU_ICONS.get(theme['id'])
        if icon:
            desktop += ['--menu-icon', icon]
        if self.wallpapers.isChecked():
            desktop.append('--desktop')
        if PORTABLE:
            # The login screen belongs to the distribution and stays as it is.
            if self.lock_choice.isChecked():
                desktop.append('--lock')
            glass = self.dolphin_choice.isChecked()
            desktop += ['--dolphin', 'on' if glass else 'off']
            if not glass or not self.needs_glass():
                apply_desktop(lambda: self.reload(theme['name'] + ' aplicado.'))
                return
            if self.controller.wait_for_operation(): return
            text = 'O vidro no Dolphin precisa do Kvantum. Aplicar o tema e instalar esse pacote agora?'
            if portable_platform().get('immutable'):
                text += '\n\nNeste sistema, o pacote é acrescentado à imagem e o vidro aparece depois de reiniciar.'
            self.controller.confirm_action(
                f"Aplicar {theme['name']}?", text,
                lambda: apply_desktop(lambda: self.reload(
                    theme['name'] + ' aplicado.', lambda: self.controller.start(GLASS_ACTION, stay=True))),
                'Aplicar e instalar')
            return

        feedback = ('Tema aplicado e wallpaper da área de trabalho atualizado.'
                    if self.wallpapers.isChecked()
                    else 'Aparência aplicada.')

        def sync_login():
            self.mark_active(theme['id'])
            self.run(login, lambda _: self.reload(feedback),
                     root=True, failure_prefix='Área de trabalho atualizada. Tela de login: ')

        def apply_both():
            apply_desktop(sync_login)

        if activate:
            self.controller.confirm_action(
                f"Aplicar {theme['name']}?",
                'A tela de login é compartilhada por todas as contas. A alteração aparece no próximo login.',
                apply_both, 'Aplicar tema')
        else:
            apply_both()

    def reload(self, message, then=None):
        def refreshed(output):
            self.changed = False
            self.loaded(output)
            self.feedback.setText(message)
            if then: then()
        self.run([APPEARANCE_HELPER, 'status'], refreshed)

    def restore(self):
        def restored(_):
            self.icon_applied('')
            self.reload('Aparência anterior restaurada.')
        self.controller.confirm_action(
            'Voltar à aparência anterior',
            'Restaurar as cores, os ícones, o painel e os wallpapers que você usava antes do primeiro tema do Callas?',
            lambda: self.run([APPEARANCE_HELPER, 'restore'], restored),
            'Restaurar')

    def save_rotation(self):
        if not self.rotation_loaded:
            return
        enabled = 'on' if self.rotate.isChecked() else 'off'
        wallpaper = 'on' if self.rotate_wallpaper.isChecked() else 'off'
        self.run([APPEARANCE_HELPER, 'rotation', enabled, wallpaper],
                 lambda _: self.feedback.setText(
                     'Rotação ativa para o próximo boot.' if enabled == 'on' else 'Rotação desativada.'))


def storage_place():
    # Em sistemas atômicos, / é uma imagem somente leitura sempre cheia.
    return '/var' if Path('/run/ostree-booted').exists() else '/'


def first_line(path):
    try:
        return Path(path).read_text(encoding='utf-8', errors='replace').splitlines()[0].strip()
    except (OSError, IndexError):
        return ''


def decimal(value, digits=1):
    return f'{value:.{digits}f}'.replace('.', ',')


def processor_name(cpuinfo):
    """'AMD Ryzen 7 5700X 8-Core Processor' becomes 'Ryzen 7 5700X'."""
    found = re.search(r'^model name\s*:\s*(.+)$', cpuinfo, re.MULTILINE)
    if not found:
        return 'Processador'
    name = re.sub(r'\((?:R|TM)\)|\bCPU\b|@.*|\b\S+-Core Processor\b|\bProcessor\b|\bwith Radeon.*', ' ', found[1], flags=re.I)
    name = re.sub(r'^\s*(?:\d+th Gen\s+)?(?:AMD|Intel)\s+', '', re.sub(r'\s+', ' ', name))
    return name.strip() or found[1].strip()


def processor_ticks(stat):
    """Busy and total time since the computer was turned on."""
    values = [int(value) for value in stat.split('\n', 1)[0].split()[1:9]]
    return sum(values) - values[3] - values[4], sum(values)


def processor_temperature(root=Path('/sys/class/hwmon')):
    for sensor in sorted(root.glob('hwmon*')):
        if first_line(sensor / 'name') in ('k10temp', 'zenpower', 'coretemp', 'cpu_thermal'):
            value = first_line(sensor / 'temp1_input')
            if value.lstrip('-').isdigit():
                return round(int(value) / 1000)
    return None


def graphics_card(pci=Path('/sys/bus/pci/devices')):
    """The card with its own driver panel: NVIDIA first, then AMD and Intel."""
    cards = {}
    for device in sorted(pci.glob('*')) if pci.is_dir() else ():
        if first_line(device / 'class').startswith('0x03'):
            vendor = {'0x10de': 'NVIDIA', '0x1002': 'AMD', '0x8086': 'Intel'}.get(first_line(device / 'vendor'))
            if vendor:
                cards.setdefault(vendor, device)
    for vendor in ('NVIDIA', 'AMD', 'Intel'):
        if vendor in cards:
            return vendor, cards[vendor]
    return None, None


def graphics_name(listing, address, fallback):
    """Commercial name inside the brackets of lspci -mm."""
    for line in listing.splitlines():
        if line.split(' ', 1)[0] in (address, address.removeprefix('0000:')):
            fields = re.findall(r'"([^"]*)"', line)
            if len(fields) > 2:
                names = re.findall(r'\[([^]]+)\]', fields[2])
                return re.sub(r'\s+Lite Hash Rate$', '', (names or [fields[2]])[-1]).split(' / ')[0]
    return fallback


def kernel_label(release):
    version = re.match(r'\d+(?:\.\d+)*', release)
    variant = next((label for key, label in (('lts', 'LTS'), ('cachyos', 'CachyOS'), ('zen', 'Zen'),
                                             ('hardened', 'Hardened')) if key in release.casefold()), '')
    return f'{version[0] if version else release} {variant}'.strip()


def graphics_driver(vendor, device):
    if device is None:
        return ''
    if vendor == 'NVIDIA' and first_line('/sys/module/nvidia/version'):
        return first_line('/sys/module/nvidia/version')
    try:
        return (device / 'driver').resolve(strict=True).name
    except OSError:
        return ''


class Segments(QWidget):
    """Thin row of small lights: how many are on is how much is in use."""
    COUNT = 24

    def __init__(self):
        super().__init__()
        self.percent = None
        self.setFixedHeight(6)

    def show_percent(self, percent):
        self.percent = percent
        self.update()

    def paintEvent(self, _event):
        if self.percent is None: return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        width = (self.width() - (self.COUNT - 1) * 3) / self.COUNT
        lit = max(1, round(min(100, self.percent) * self.COUNT / 100))
        for index in range(self.COUNT):
            part = index / self.COUNT
            painter.setBrush(QColor('#1a2632') if index >= lit else QColor('#ffb454') if self.percent >= 90 else
                             QColor(int(79 + part * 70), int(200 - part * 80), 247))
            painter.drawRoundedRect(QRectF(index * (width + 3), 0, width, 6), 1.5, 1.5)


class Meter(QWidget):
    """One reading of the computer: what it is, how much is in use and a thin bar."""
    def __init__(self, title):
        super().__init__()
        # The four readings keep the same width, whatever their numbers are.
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        layout.addWidget(QLabel(title, objectName='meterTitle'))
        row = QHBoxLayout()
        row.setSpacing(9)
        self.value = QLabel('…', objectName='meterValue')
        self.side = ElidedLabel('', objectName='meterSide')
        row.addWidget(self.value)
        row.addWidget(self.side, 1)
        layout.addLayout(row)
        layout.addSpacing(5)
        self.bar = Segments()
        layout.addWidget(self.bar)

    def show_reading(self, value, side='', note='', percent=None):
        self.value.setText(value)
        self.side.set_full(side)
        self.setToolTip(note)
        self.bar.show_percent(percent)


def draw_progress(painter, track, percent):
    """Thin line at the screen's own pace: the position comes from the clock, not from how often it is drawn."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    shape = QPainterPath()
    radius = track.height() / 2
    shape.addRoundedRect(track, radius, radius)
    painter.setClipPath(shape)
    painter.fillRect(track, QColor('#1c2a36'))
    if percent is None:
        moment = (time.monotonic() % 1.6) / 1.6
        moment = moment * moment * (3 - 2 * moment)
        piece = track.width() * .3
        start = track.left() - piece + moment * (track.width() + piece)
    else:
        piece, start = track.width() * percent / 100, track.left()
    painter.setBrush(QColor('#57cff4'))
    painter.drawRoundedRect(QRectF(start, track.top(), piece, track.height()), radius, radius)
    painter.restore()


def frame_timer(widget, callback):
    timer = QTimer(widget)
    timer.setTimerType(Qt.PreciseTimer)
    timer.setInterval(16)
    timer.timeout.connect(callback)
    return timer


class SmoothBar(QProgressBar):
    """Progress of the running operation; it moves only while someone can see it."""
    def __init__(self):
        super().__init__(objectName='meterBar')
        self.setTextVisible(False)
        self.motion = frame_timer(self, self.update)

    def showEvent(self, event):
        super().showEvent(event)
        self.motion.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.motion.stop()

    def paintEvent(self, _event):
        draw_progress(QPainter(self), QRectF(self.rect()), self.value() if self.maximum() else None)


class DownloadBar(SmoothBar):
    """The bar of a download: a light runs along what has arrived, so it is never a still line."""
    def __init__(self):
        super().__init__()
        self.setFixedHeight(12)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.maximum() or not self.value(): return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        filled = self.width() * self.value() / self.maximum()
        shape = QPainterPath(); shape.addRoundedRect(QRectF(0, 0, filled, self.height()), self.height() / 2, self.height() / 2)
        painter.setClipPath(shape)
        piece = 140
        start = (time.monotonic() * 260) % (filled + piece) - piece
        light = QLinearGradient(start, 0, start + piece, 0)
        for at, alpha in ((0, 0), (.5, 150), (1, 0)): light.setColorAt(at, QColor(255, 255, 255, alpha))
        painter.fillRect(QRectF(start, 0, piece, self.height()), light)


class SpeedGraph(QWidget):
    """The last minute of the download, like the one in Steam. It slides all the time, not once a second."""
    def __init__(self):
        super().__init__()
        self.speeds, self.peak, self.sampled = [], 0, 0.0
        self.setMinimumWidth(90); self.setMinimumHeight(52); self.setMaximumHeight(112)
        self.setAccessibleName('Velocidade no último minuto')
        self.motion = frame_timer(self, self.update)
        self.motion.setInterval(33)  # It slides slowly: more frames would only cost processor.

    def showEvent(self, event):
        super().showEvent(event)
        self.motion.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.motion.stop()

    def sizeHint(self):
        return QSize(400, 112)

    def show_speeds(self, speeds, peak=0):
        if list(speeds) != self.speeds: self.sampled = time.monotonic()
        self.speeds, self.peak = list(speeds), peak
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        painter.setPen(QColor('#1f2b36')); painter.setBrush(QColor('#0a1016'))
        painter.drawRoundedRect(box, 10, 10)
        shape = QPainterPath(); shape.addRoundedRect(box, 10, 10); painter.setClipPath(shape)
        floor, room = box.bottom() - 8, box.height() - 32
        painter.setPen(QColor('#16212b'))
        for line in range(4): painter.drawLine(QPointF(box.left(), floor - room * line / 3), QPointF(box.right(), floor - room * line / 3))
        top = max([*self.speeds, 1e6])
        step = box.width() / (Progress.POINTS - 2)
        # The newest reading comes in from the right edge while the next one is not there.
        moved = min(1.0, time.monotonic() - self.sampled) if self.sampled else 1.0
        head = box.right() - 10 + step * (1 - moved)
        points = [QPointF(head - step * (len(self.speeds) - 1 - index), floor - room * speed / top)
                  for index, speed in enumerate(self.speeds)] or [QPointF(box.left(), floor), QPointF(head, floor)]
        if len(points) == 1: points.insert(0, QPointF(points[0].x() - step, floor))
        line = QPainterPath(points[0])
        for before, after in zip(points, points[1:]):
            middle = (before.x() + after.x()) / 2
            line.cubicTo(middle, before.y(), middle, after.y(), after.x(), after.y())
        area = QPainterPath(line)
        area.lineTo(points[-1].x(), box.bottom()); area.lineTo(points[0].x(), box.bottom()); area.closeSubpath()
        fill = QLinearGradient(0, box.top(), 0, box.bottom())
        fill.setColorAt(0, QColor(87, 207, 244, 150)); fill.setColorAt(1, QColor(87, 207, 244, 8))
        painter.fillPath(area, fill)
        painter.strokePath(line, QPen(QColor('#57cff4'), 2.2))
        dot = QPointF(min(points[-1].x(), box.right() - 8), points[-1].y())
        pulse = (time.monotonic() * 1.4) % 1
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(87, 207, 244, int(110 * (1 - pulse)))); painter.drawEllipse(dot, 4 + 8 * pulse, 4 + 8 * pulse)
        painter.setBrush(QColor('#d2f3ff')); painter.drawEllipse(dot, 3.5, 3.5)
        painter.setPen(QColor('#8fa3b6'))
        painter.drawText(box.adjusted(10, 6, -10, 0), Qt.AlignLeft | Qt.AlignTop, f'Rede · último minuto · máx. {speed_label(self.peak)}')


class DownloadPanel(QWidget):
    """How fast, how much and how long is left, on the right over the bar. The view puts the percent beside the title
    and the graph of the last minute under the bar."""
    def __init__(self):
        super().__init__()
        self.percent = QLabel('', objectName='bigPercent')
        self.percent.hide()
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 2)
        row.addStretch()
        self.facts = {}
        for name in ('speed', 'done', 'left'):
            column = QVBoxLayout(); column.setSpacing(1)
            title, value = QLabel('', objectName='meterTitle'), QLabel('', objectName='meterValue')
            for label in (title, value): column.addWidget(label, alignment=Qt.AlignRight)
            row.addLayout(column)
            self.facts[name] = title, value
        self.graph = SpeedGraph()
        self.graph.hide()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.hide()

    def hide_all(self):
        for widget in (self, self.percent, self.graph): widget.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.layout().setSpacing(40 if self.width() >= 560 else 16)

    def show_progress(self, progress, percent=None):
        percent = progress.percent if percent is None else percent
        left = progress.remaining()
        moving = bool(progress.steps or progress.downloading or any(progress.speeds))
        for name, title, value in (
                ('speed', 'Internet do PC' if progress.whole_network else 'Velocidade', speed_label(progress.speed) if moving or progress.speed else ''),
                ('done', 'Baixado' if progress.total else 'Baixado pelo PC', f"{size_label(progress.done)} de {'até ' if progress.parts else ''}{size_label(progress.total)}" if progress.total else
                                    size_label(progress.received) if progress.received else ''),
                ('left', 'Falta', time_label(left) if left and progress.speed else '')):
            for label, text in zip(self.facts[name], (title, value)):
                label.setText(text); label.setVisible(bool(value))
        self.percent.setText(f'{percent}%'); self.percent.setVisible(percent is not None)
        self.graph.show_speeds(progress.speeds, progress.peak)
        shown = percent is not None or progress.speed > 0
        # In a low window the numbers stay and the graph gives way.
        self.graph.setVisible(shown and moving and self.window().height() >= 680)
        self.setVisible(shown)


STATE_COLORS = {'running': '#91e3ff', 'new': '#57cff4', 'done': '#7fe0b5', 'failed': '#ff9dac', 'cancelled': '#aeb8c2'}


def state_icon(state):
    """Small mark for the result of an operation."""
    drawing = {'done': '<path d="m5 12.500 4.500 4.500L19 7.500"/>', 'failed': '<path d="M12 5v9M12 18.500v.1"/>',
               'running': '<circle cx="12" cy="12" r="7"/><path d="M12 8v4l3 2"/>', 'new': '<path d="M12 5v11M7 11.500l5 5 5-5M6 20h12"/>'}.get(state, '<path d="M8 12h8"/>')
    pixmap = QPixmap()
    pixmap.loadFromData((f'<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 24 24">'
                         f'<g fill="none" stroke="{STATE_COLORS.get(state, "#89949f")}" stroke-width="2.2" '
                         f'stroke-linecap="round" stroke-linejoin="round">{drawing}</g></svg>').encode(), 'SVG')
    return QIcon(pixmap)


class WindowControl(QPushButton):
    """Minimize, maximize and close drawn in the same square, whatever the font is."""
    def __init__(self, kind, name, slot):
        super().__init__(objectName='windowClose' if kind == 'close' else 'windowControl')
        self.kind = kind
        self.setFixedSize(34, 27)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.clicked.connect(slot)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor('#f1f6ff'), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        box = QRectF(self.width() / 2 - 5, self.height() / 2 - 5, 10, 10)
        if self.kind == 'minimize':
            painter.drawLine(QPointF(box.left(), box.center().y()), QPointF(box.right(), box.center().y()))
        elif self.kind == 'close':
            painter.drawLine(box.topLeft(), box.bottomRight())
            painter.drawLine(box.topRight(), box.bottomLeft())
        elif self.window().isMaximized():
            painter.drawRoundedRect(box.adjusted(0, 2.5, -2.5, 0), 1, 1)
            painter.drawPolyline([QPointF(box.left() + 2.5, box.top()), box.topRight(),
                                  QPointF(box.right(), box.bottom() - 2.5)])
        else:
            painter.drawRoundedRect(box, 1.5, 1.5)


def logs_folder():
    """Where the operations are kept, in the Documents folder of this person."""
    try:
        result = subprocess.run(['/usr/bin/xdg-user-dir', 'DOCUMENTS'], capture_output=True, text=True, timeout=5)
        folder = result.stdout.strip() if result.returncode == 0 else ''
    except (OSError, subprocess.SubprocessError):
        folder = ''
    documents = Path(folder) if folder.startswith('/') and Path(folder) != Path.home() else Path.home() / 'Documentos'
    return documents / 'Callas OS' / 'Callas OS Logs'


def program_names(listed, output):
    """Names people know, instead of 'flatpak:io.github.berarma.Oversteer'."""
    names = [item.strip() for item in listed.split(',') if item.strip()]
    if any(':' in name for name in names):
        shown = re.findall(r'^==> Instalando (.+)$', output, re.MULTILINE)
        names = shown if len(shown) == len(names) else [re.split(r'[:/.]', name)[-1] or name for name in names]
    return names[0] if len(names) == 1 else f'{len(names)} programas'


def version_key(version):
    return tuple(map(int, version.split('.')))


def version_after(text):
    """Version that an update of the Central left installed, '' when it did not finish."""
    found = re.findall(r'^(?:Central Callas OS (\d+\.\d+\.\d+) instalada para |'
                       r'Configurações atualizadas: Callas OS v(\d+\.\d+\.\d+))', text, re.MULTILINE)
    return ''.join(found[-1]) if found else ''


def version_before(record, folder):
    """Version in use before this update: written in the record, or left by the update before it."""
    started = re.search(r'^Callas OS v(\d+\.\d+\.\d+) .*destino: v', record['text'], re.MULTILINE)
    if record.get('previous') or started:
        return record.get('previous') or started[1]
    for name in ('Central', 'Callas OS Update'):
        for saved, path in saved_records(folder / name, pattern='*.log'):
            if saved < record['saved'] - 1:
                try: found = version_after(read_record(path)['text'])
                except OSError: continue
                if found: return found
    return ''


def release_notes(path=None):
    """What each version brought: {version: (date, [note])}, from the history sent with the Central."""
    try: return read_notes((path or installed_program().with_name('CHANGELOG.md')).read_text(encoding='utf-8'))
    except (OSError, UnicodeDecodeError): return {}


def read_notes(text):
    notes, current, origin = {}, None, {}
    for line in text.splitlines():
        heading = re.match(r'## (\d+\.\d+\.\d+)(?: — (\d{4})-(\d\d)-(\d\d))?', line)
        if heading:
            current = notes.setdefault(heading[1], ('/'.join(filter(None, heading.group(4, 3, 2))), []))[1]
            origin = {'version': heading[1], 'author': ''}
        elif line.startswith('## '):
            current = None
        elif line.startswith('Feita por: '):  # Which AI made this version; it comes before the changes.
            origin['author'] = line.split(': ', 1)[1].strip()
        elif line.startswith('- ') and current is not None:
            current.append({**split_note(line[2:]), **origin})
    return notes


def split_note(line):
    """One change: its name, the first sentence of the explanation and everything else."""
    bold = re.match(r'\*\*([^*]+)\*\*\s*(?:([:,.;])\s*(.*))?$', line)
    title = (bold[1].rstrip(':.;') if bold else '')
    whole = re.sub(r'\*\*|`', '', (bold[3] or '') if bold else line).strip()
    whole = whole[:1].upper() + whole[1:]
    first = re.split(r'(?<=[.!?])\s+(?=[A-ZÀ-Ú“"0-9])', whole, maxsplit=1)[0]
    if len(first) > 130:
        first = re.sub(r'\s*\([^)]*\)', '', first)
    cause = not title and whole.startswith(('A causa', 'Vale para o Callas OS e '))
    distro_only = bool(re.search(r'\binstalador\b|instalação limpa|\binstalação não usa|comando de instalação|Callas OS Update|Preparar para Fortnite|\bGRUB\b|imagem de boot',
                                 title + ' ' + first, re.IGNORECASE)) and 'outras distribuições' not in whole
    return {'title': re.sub(r'`', '', title), 'text': '' if cause else first, 'whole': whole, 'distro_only': distro_only}


def authors(notes):
    """Who made these changes, without repeating a name."""
    return ' e '.join(dict.fromkeys(name for note in notes for name in note.get('author', '').split(' e ') if name))


def update_origin(record):
    """(version, who made it) of an update of the Central, also of one that failed; None for anything else."""
    if record['title'] in PROGRAM_UPDATES and record.get('author'):
        return f"· {record['title'].removeprefix('Atualizar ')} {record['target']}", record['author']
    if record['title'] not in ('Atualizar a Central', 'Atualizar Callas OS'): return None
    going = re.search(r'\| destino: v(\d+\.\d+\.\d+)', record['text'])
    version = version_after(record['text']) or record.get('target') or (going[1] if going else '')
    if not version: return None
    return version, authors(release_notes().get(version, ('', ()))[1]) or record.get('author', '')


def explain_update(record, folder):
    """An update of the Central: from which version to which, and what changed in between."""
    target = version_after(record['text'])
    if not target: return None
    before = version_before(record, folder)
    notes = release_notes()
    if before and version_key(before) < version_key(target):
        headline = (f'A Central foi da versão {version_name(before)} para a {version_name(target)}.'
                    if version_name(before) != version_name(target) else f'A Central {version_name(target)} foi atualizada.')
        chosen = [item for item in notes if version_key(before) < version_key(item) <= version_key(target)]
    else:
        headline = (f'A Central já estava na versão {version_name(target)}. Ela foi instalada de novo, e nada mudou.' if before == target else
                    f'A Central foi para a versão {version_name(target)}.')
        chosen = [item for item in notes if item == target]
    sections = version_sections(notes, chosen)
    if not sections:
        sections = [{'heading': 'O que mudou', 'items': [simple_note('', 'A lista de mudanças desta versão não está neste computador.')]}]
    return headline, sections


def version_sections(notes, chosen):
    """One card for each version, after or before it is installed."""
    # The deliveries of one version are read together, the newest first.
    groups = {}
    for version in sorted(chosen, key=version_key, reverse=True):
        groups.setdefault(version_name(version), []).append(version)
    sections = []
    for name, versions in groups.items():
        date, changes = notes[versions[0]][0], [note for version in versions for note in notes[version][1]]
        here = [note for note in changes if not (PORTABLE and note['distro_only'])]
        there = [note for note in changes if note not in here]
        # The main changes first; the others appear with Mostrar tudo.
        main = sorted((note for note in here if note['text']), key=lambda note: not note['title'])[:4 if len(groups) == 1 else 3]
        for note in changes: note['extra'] = note not in main
        sections.append({'heading': f'Versão {name}', 'date': date, 'items': here, 'author': authors(changes),
                         'tag': 'Novidades' if versions[-1].endswith('.0') else 'Correções' if name == versions[0] else 'Melhorias',
                         'aside': there, 'aside_title': '' if not there else 'Só no sistema Callas OS, sem efeito neste computador' if here else
                         'Esta versão mexeu só no sistema Callas OS.'})
    return sections


def simple_note(title, text=''):
    return {'title': title, 'text': text, 'whole': text}


FAILURES = (
    (r'rate limit|HTTP Error (?:403|429)', 'O GitHub limitou as consultas por um tempo', 'Espere cerca de uma hora e tente de novo.'),
    (r'resolve host|name resolution|Network is unreachable|Could not connect|Connection (?:refused|timed out)|timed out|urlopen error',
     'A internet não respondeu', 'Confira a conexão e tente de novo.'),
    (r'No space left|não há espaço|sem espaço', 'Faltou espaço no disco', 'Libere espaço com a Limpeza segura e tente de novo.'),
    (r'unable to lock|could not lock|database is locked|Could not get lock', 'Outro programa estava instalando algo',
     'Espere ele terminar e tente de novo.'),
    (r'incorrect password|senha incorreta|password is required|uma senha é necessária|no password was provided|Not authorized|Request dismissed',
     'A senha não foi confirmada', 'Tente de novo e digite a senha do computador.'),
)


def explain_failure(text):
    for pattern, title, advice in FAILURES:
        if re.search(pattern, text, re.IGNORECASE):
            if 'Nada foi alterado' in text: advice += ' Nada foi alterado no computador.'
            return [{'heading': 'O que aconteceu', 'items': [simple_note(title, advice)]}]
    return []


def explain_program(record):
    """Installing or removing programs."""
    text, removing = record['text'], record['title'].startswith('Desinstalar')
    done = re.findall(r'^([^$=>:\n][^:\n]{0,60}): (?:instalad|removid)[oa]\b', text, re.MULTILINE)
    names = [name for name in dict.fromkeys(done) if name.strip()] or [record['title'].split(' ', 1)[1]]
    items = [simple_note(name, 'Saiu do computador.' if removing else 'Instalado e pronto para usar.') for name in names]
    if 'flatpak ' in text: items.append(simple_note('Tipo do programa', 'Flatpak, que vem separado do sistema.'))
    if 'Dados pessoais preservados' in text:
        items.append(simple_note('Seus dados', 'Os arquivos e as configurações do programa foram mantidos.'))
    return [{'heading': 'O que foi removido' if removing else 'O que foi instalado', 'items': items}]


PACKAGE_LINES = (
    ('changed', r'^\(\s*\d+/\d+\) (?:upgrading|atualizando) (\S+)'),
    ('added', r'^\(\s*\d+/\d+\) (?:installing|instalando) (\S+)'),
    ('changed', r'^\s*(?:\[\s*\d+/\d+\]\s*)?(?:Upgrading|Atualizando)\s*:?\s+([\w.+-]+-\d\S*)'),
    ('changed', r'^(?:Unpacking|Desempacotando) (\S+) .*(?:over|sobre) \('),
    ('apps', r'^\s*(?:\d+\.\s+)?(?:Updating|Atualizando) app/([\w.-]+)/'),
)


def explain_packages(text):
    """Updates of the system and of the programs, whatever the package manager is."""
    found = {'changed': [], 'added': [], 'apps': []}
    for kind, pattern in PACKAGE_LINES:
        found[kind] += [name for name in re.findall(pattern, text, re.MULTILINE) if name not in found[kind]]
    items = []
    def listed(title, names):
        whole = ', '.join(names)
        items.append({'title': title, 'text': ', '.join(names[:6]) + (f' e mais {len(names) - 6}.' if len(names) > 6 else '.'), 'whole': whole + '.'})
    if re.search(r'Staging deployment|Preparando implantação', text):
        items.append(simple_note('Sistema', 'Uma versão nova foi preparada. Ela entra em uso quando o computador reinicia.'))
    elif found['changed'] or found['added']:
        if found['changed']: listed(f"Sistema: {len(found['changed'])} " + ('pacote atualizado' if len(found['changed']) == 1 else 'pacotes atualizados'), found['changed'])
        if found['added']: listed(f"Sistema: {len(found['added'])} " + ('pacote novo' if len(found['added']) == 1 else 'pacotes novos'), found['added'])
    elif re.search(r'No upgrade available|there is nothing to do|não há nada a (?:ser feito|fazer)|^0 upgraded, 0 newly|Nothing to do\.', text, re.MULTILINE):
        items.append(simple_note('Sistema', 'Já estava na versão mais recente.'))
    if found['apps']:
        names = [name.rsplit('.', 1)[-1] for name in found['apps']]
        listed(f'Programas Flatpak: {len(names)} ' + ('atualizado' if len(names) == 1 else 'atualizados'), names)
    elif re.search(r'^(?:Nothing to update|Nada para atualizar|Nada a atualizar)', text, re.MULTILINE):
        items.append(simple_note('Programas Flatpak', 'Já estavam em dia.'))
    return [{'heading': 'O que mudou', 'items': items}] if items else []


# Folders created without accents, which stay as they are on the disk.
FOLDER_NAMES = {'Seguranca': 'Segurança do sistema', 'Seguranca e Firewall': 'Segurança e Firewall',
                'Instalacao': 'Instalação', 'Manutencao': 'Manutenção'}


def maintenance_title(text):
    """Callas OS keeps the maintenance in one folder, without the name of what was done."""
    return next((title for mark, title in (
        ('Limpeza segura concluída', 'Limpeza segura'), ('Inventário de VMs', 'Espaço, backups e VMs'),
        ('Candidatos a órfãos', 'Pacotes órfãos'), ('Nenhum candidato a remoção', 'Pacotes órfãos')) if mark in text), None)


def size_text(mebibytes):
    megabytes = mebibytes * 1.048576
    return f'{megabytes / 1000:.1f} GB'.replace('.', ',') if megabytes >= 1000 else f'{megabytes:.0f} MB' if megabytes >= 1 else 'menos de 1 MB'


def orphan_packages(text):
    """[(name, what it is)] of the packages listed as unused."""
    found = []
    for block in re.split(r'\n\s*\n', text):
        name = re.search(r'^(?:Name|Nome)\s*: (\S+)', block, re.MULTILINE)
        about = re.search(r'^(?:Description|Descrição)\s*: (.+)', block, re.MULTILINE)
        if name: found.append((name[1], about[1].strip() if about else ''))
    return found


def explain_maintenance(text):
    """The cleaning and the reports of Callas OS, in simple words."""
    title = maintenance_title(text)
    if title == 'Pacotes órfãos':
        packages = orphan_packages(text)
        if not packages:
            return [{'heading': 'Nada sobrando', 'items': [simple_note('', 'Todos os pacotes instalados estão em uso ou são protegidos.')]}]
        removed = '/usr/bin/pacman -R ' in text
        return [{'heading': 'O que foi removido' if removed else 'Instalados e sem uso', 'items': [simple_note(*package) for package in packages]}]
    if title == 'Limpeza segura' and 'O que foi limpo:' not in text:
        pruned = re.search(r'(\d+) \S+ [^\n(]*\([^\n:]*: ([^)\n]+)\)', text)
        items = [simple_note('Pacotes antigos baixados', f'{pruned[1]} removidos, {pruned[2].replace(".", ",")}.' if pruned else 'Nenhum para remover.'),
                 simple_note('Arquivos temporários e cache de kernels', 'Os antigos foram removidos.')]
        backups = re.search(r'^Backups após rotação: ([\d.]+) MiB', text, re.MULTILINE)
        if backups: items.append(simple_note('Cópias de segurança', f'As mais novas ficaram: {size_text(float(backups[1]))}.'))
        return [{'heading': 'O que foi limpo', 'items': items},
                {'heading': 'O que foi mantido', 'items': [simple_note('', 'Seus arquivos, programas, máquinas virtuais, ISOs e dados do navegador e dos jogos.')]}]
    if title != 'Espaço, backups e VMs': return []
    space, copies, machines = [], [], []
    disk = re.search(r'^Partição do sistema: ([\d.]+) GiB usados; ([\d.]+) GiB livres', text, re.MULTILINE)
    if disk: space.append(('Disco do sistema', '{} usados, {} livres'.format(*(size_text(float(value) * 1024) for value in disk.groups()))))
    for number, unit, path in re.findall(r'^([\d.,]+)([KMGT]?)\t(/.+)$', text, re.MULTILINE):
        name = ('Pacotes baixados' if path.endswith('/pacman/pkg') else 'Registros do sistema' if path.startswith('/var/log') else
                'Registros da Central' if path.endswith('Callas OS Logs') else path)
        space.append((name, size_text(float(number.replace(',', '.')) * {'': 1 / 1024**2, 'K': 1 / 1024, 'M': 1, 'G': 1024, 'T': 1024**2}[unit])))
    for name, size in re.findall(r'^([^/\n:][^\n:]*/[^\n]+): ([\d.]+) MiB$', text, re.MULTILINE):
        folder = name.partition('/')[0]
        copies.append((FOLDER_NAMES.get(folder, folder), float(size)))
    groups = {}
    for name, size in copies: groups.setdefault(name, []).append(size)
    for size, state, path in re.findall(r'^([\d.]+) MiB usados \| ([^|]+) \| (.+)$', text, re.MULTILINE):
        machines.append(simple_note(Path(path).name, f'{size_text(float(size))}, ' + (
            'usado por uma máquina virtual.' if state.startswith('associado') else 'sem máquina virtual conhecida. Confira antes de apagar.')
            + f' Fica em {Path(path).parent}'))
    return [{'heading': 'Espaço no disco', 'facts': space, 'items': []},
            {'heading': 'Cópias de segurança', 'items': [simple_note(name, f'{len(sizes)} ' + ('cópia' if len(sizes) == 1 else 'cópias') + f', {size_text(sum(sizes))}')
                                                         for name, sizes in groups.items()] or [simple_note('', 'Nenhuma guardada.')]},
            {'heading': 'Máquinas virtuais e ISOs', 'items': machines or [simple_note('', 'Nenhum arquivo encontrado.')]}]


# The filters of the history and what each one keeps.
HISTORY_KINDS = {'Tudo': '', 'Central': 'As atualizações da própria Central', 'Sistema': 'Atualizações do sistema, kernel, driver e discos',
                 'Programas': 'Programas atualizados e desinstalados', 'Downloads': 'O que foi baixado e instalado',
                 'Limpeza': 'Limpezas e pacotes sem uso', 'Diagnósticos': 'Consultas, que não mudam nada', 'Outros': 'O resto'}
NEWS = 'novidades'  # The entry of the list about a version not installed yet.
AUTOMATIC_TEXT = 'Baixa e instala sozinha cada versão nova, inclusive esta, e avisa quando terminar.'
OLD_KIND = 'Antigos'  # Saved before these filters and still waiting for the separation.
HISTORY_INDEX = '.filtros.json'  # {file: filter} of the old records already separated.
SYSTEM_FOLDERS = ('Sistema', 'Sistema e Pacman', 'Kernel Linux', 'Driver NVIDIA', 'Seguranca e Firewall', 'Instalacao', 'Manutencao', 'Manutenção')


# Programs that the Central delivers and updates by itself: their records open them.
PROGRAM_UPDATES = {'Atualizar Central IA': 'callas-canto.desktop', 'Atualizar Ultron': 'callas-ultron.desktop',
                   'Atualizar Callas Periféricos': 'callas-perifericos.desktop'}


def program_entry(title):
    """The menu entry of the program of this record, None when it is not installed."""
    data = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
    entry = data / 'applications' / PROGRAM_UPDATES[title] if title in PROGRAM_UPDATES else None
    return entry if entry and entry.is_file() else None


def record_kind(title, folder):
    """In which part of the history an operation goes."""
    if title in ('Limpeza segura', 'Pacotes órfãos'): return 'Limpeza'
    if title.startswith(('Diagnóstico', 'Espaço, backups')) or folder == 'Jogos': return 'Diagnósticos'
    if title in ('Atualizar a Central', 'Atualizar Callas OS', 'Reparar Callas OS') or folder in ('Central', 'Callas OS Update'): return 'Central'
    if title == 'Atualizar sistema': return 'Sistema'
    if title.startswith(('Baixar ', 'Instalar ', 'Aplicar ')) or title in ('Codex', 'Vidro do Dolphin', *PROGRAM_UPDATES): return 'Downloads'
    if title.startswith(('Atualizar ', 'Desinstalar ')) or folder in ('Aplicativos', 'AUR'): return 'Programas'
    return 'Sistema' if folder in SYSTEM_FOLDERS else 'Outros'


def friendly_fact(name, value):
    if name == 'Secure Boot':
        value = 'Ligado' if 'enabled' in value else 'Desligado' if 'disabled' in value else value
    elif name == 'Kernel ativo':
        value = kernel_label(value)
    elif name == 'Vídeo':
        card = re.findall(r'\[([^]]+)\]', value.split(' — ')[0])
        if card: value = re.sub(r'\s+Lite Hash Rate$', '', card[-1]) + (', ' + value.split(' — ')[1] if ' — ' in value else '')
    return ({'Gerenciador': 'Instalador do sistema', 'Kernel ativo': 'Kernel, o núcleo do Linux', 'Espaço livre em /var': 'Espaço livre no disco',
             'Vídeo': 'Placa de vídeo', 'TPM': 'TPM, o chip de segurança', 'Secure Boot': 'Secure Boot, a proteção ao ligar'}.get(name, name),
            value if name == 'Gerenciador' else value[:1].upper() + value[1:])


def explain(record, folder):
    """(headline, sections) for people; no sections when only the text itself can tell what happened."""
    text, state = record['text'], record['state']
    summary = record.get('summary', '')
    if summary.startswith(('A função terminou', 'Código ')): summary = ''
    if state == 'failed':
        return summary, explain_failure(text)
    if state == 'cancelled':
        return summary, [{'heading': 'O que aconteceu', 'items': [simple_note('Você cancelou esta operação', 'O que já tinha terminado foi mantido.')]}]
    if state != 'done':
        return summary, []
    sections = explain_maintenance(text)
    if sections: return summary, sections
    update = explain_update(record, folder)
    if update: return update
    if re.match(r'(?:Desinstalar|Instalar) ', record['title']):
        return summary, explain_program(record)
    arrived = re.findall(r'^(Recebido da internet|Maior velocidade|Tempo total): (.+)$', text, re.MULTILINE)
    if arrived:
        steps = [simple_note('', line) for line in re.findall(r'^==> (.+)$', text, re.MULTILINE)]
        return summary, [{'heading': 'O download', 'facts': arrived, 'items': []}, *([{'heading': 'O que foi baixado', 'items': steps}] if steps else [])]
    blocks = text_blocks(text)
    sections = []
    for kind, value in blocks:
        if kind == 'group': sections.append({'heading': value, 'items': []})
        elif kind == 'item' and sections:
            name, _, rest = value.partition(': ')
            sections[-1]['items'].append(simple_note(name, rest[:1].upper() + rest[1:]) if rest else simple_note('', value))
    if sections: return summary, sections
    if any(kind == 'fact' for kind, _ in blocks):
        return summary, [{'heading': 'Como está o computador', 'facts': [friendly_fact(*value) for _, value in blocks], 'items': []}]
    return summary, explain_packages(text)


def read_record(path):
    """Title, moment, result and text of one saved operation, new or old."""
    with path.open('rb') as stream:
        text = stream.read(2 * 1024**2).decode('utf-8', errors='replace')
    head, body = [], text
    while body.startswith(('Encerrado em: ', 'Versão instalada ', 'Callas OS | ', 'Central Callas OS ', 'Operação: ', 'Resultado: ', 'Resumo: ', 'Versão anterior: ', 'Versão nova: ', 'Feita por: ', 'Histórico: ')):
        line, _, body = body.partition('\n')
        head.append(line)
    fields = dict(line.split(': ', 1) for line in head if ': ' in line)
    title, state, summary = fields.get('Operação'), None, fields.get('Resumo', '')
    if 'Resultado' in fields:
        state = {'concluída': 'done', 'cancelada': 'cancelled'}.get(fields['Resultado'].split()[0], 'failed')
    program = re.match(r'(Desinstalar|Restaurar|Atualizar): ([^|\n]+)', body)
    if program:
        title = {'Restaurar': 'Instalar'}.get(program[1], program[1]) + ' ' + program_names(program[2], body)
        code = re.search(r'^Código: (-?\d+)$', body, re.MULTILINE)
        state = state or (('done' if code[1] == '0' else 'failed') if code else None)
        body = re.sub(r'\A[^\n]*\n(?:Código: -?\d+\n)?', '', body)
    # Callas OS keeps the updates in the format of its own updater.
    ended = re.findall(r'^===== Fim da atualização \|.*\| código (\d+) =====$', body, re.MULTILINE)
    if ended:
        state = state or ('done' if ended[-1] == '0' else 'failed')
        kind = re.search(r'^===== Atualização \((\w+),', body, re.MULTILINE)
        title = title or {'sistema': 'Atualizar sistema'}.get(kind[1] if kind else '', 'Atualizar programas')
    elif path.parent.name == 'Callas OS Update':
        title = title or 'Atualizar Callas OS'
        state = state or ('done' if version_after(body) else None)
    if title is None and path.parent.name == 'Manutencao':
        title = maintenance_title(body)
        if 'Manutenção interrompida: ' in body: state = 'failed'
        elif title: state = 'done'
        freed = re.search(r'^Limpeza segura concluída\. ([^\n]+?\.) ', body, re.MULTILINE)
        if freed: summary = freed[1]
    saved = record_moment(path, path.stat().st_mtime)
    moment = time.localtime(saved)
    return {'sorted': 'Histórico' in fields, 'title': title or FOLDER_NAMES.get(path.parent.name, path.parent.name), 'state': state, 'summary': summary, 'text': body.strip(),
            'saved': saved, 'previous': fields.get('Versão anterior', ''),
            'target': fields.get('Versão nova', ''), 'author': fields.get('Feita por', ''),
            'when': ('Hoje' if moment[:3] == time.localtime()[:3] else time.strftime('%d/%m' if moment[0] == time.localtime()[0] else '%d/%m/%Y', moment))
            + time.strftime(' às %H:%M', moment)}


def record_moment(path, changed):
    """When it was saved. Copied from the system, a record has another date, and the name keeps the real one."""
    named = re.search(r'(\d{4}-\d\d-\d\d_\d\dh\d\dm\d\ds)', path.name)
    try: moment = time.mktime(time.strptime(named[1], '%Y-%m-%d_%Hh%Mm%Ss')) if named else changed
    except (ValueError, OverflowError): return changed
    return changed if abs(moment - changed) < 2 else moment


def separated_records(folder):
    """What the separation of the old records decided: {file: filter}."""
    index = read_json_file(folder / HISTORY_INDEX, {})
    return {name: kind for name, kind in index.items() if kind in HISTORY_KINDS} if isinstance(index, dict) else {}


def shown_kind(record, path, folder, separated):
    """The filter of one saved record; the old ones wait in their own until someone separates them."""
    if record['sorted']: return record_kind(record['title'], path.parent.name)
    return separated.get(str(path.relative_to(folder)), OLD_KIND)


def separate_history(arguments, folder=None):
    """Put the old records in the filters. Nobody calls it alone: only with --aplicar it saves, and no record is touched."""
    folder = folder or logs_folder()
    index = folder / HISTORY_INDEX
    if '--desfazer' in arguments:
        index.unlink(missing_ok=True)
        print('Separação desfeita: os registros antigos voltaram para o filtro Antigos.'); return 0
    separated, groups = separated_records(folder), {}
    for _saved, path in saved_records(folder, 10**6):
        try: record = read_record(path)
        except OSError: continue
        name = str(path.relative_to(folder))
        if not record['sorted'] and name not in separated:
            groups.setdefault(record_kind(record['title'], path.parent.name), []).append((name, record))
    for kind in HISTORY_KINDS:
        if kind not in groups: continue
        print(f'\n{kind}: {len(groups[kind])}')
        for name, record in groups[kind]: print(f"  {record['when']}  {record['title']}  ({name})")
    found = {name: kind for kind, records in groups.items() for name, _record in records}
    if not found: print('Nenhum registro antigo para separar.'); return 0
    if '--aplicar' not in arguments:
        print(f'\n{len(found)} registros antigos. Nada foi mudado: para separar, repita com --aplicar.'); return 0
    draft = index.with_name(HISTORY_INDEX + '.novo')
    draft.write_text(json.dumps({**separated, **found}, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(draft, index)
    print(f'\n{len(found)} registros antigos separados. Para voltar atrás: --desfazer.'); return 0


def saved_records(folder, limit=40, pattern='*/*.log'):
    """Newest files first; a file that disappears meanwhile is just not listed."""
    found = []
    for path in folder.glob(pattern) if folder.is_dir() else ():
        try:
            if not path.is_symlink():
                found.append((record_moment(path, path.stat().st_mtime), path))
        except OSError:
            continue
    return sorted(found, reverse=True)[:limit]


# What an update of Callas OS checks on the way also has files of its own.
CHECKS = {'Kernel Linux': 'Kernel e inicialização', 'Driver NVIDIA': 'Driver NVIDIA', 'Seguranca e Firewall': 'Segurança e Firewall'}
UPDATES = ('Atualizar Callas OS', 'Atualizar a Central', 'Atualizar sistema')


def check_problem(text):
    """What a check found wrong, '' when everything was right."""
    return next(iter(re.findall(r'^\s*(?:ERRO|FALHA): (.+)', text, re.MULTILINE)), '')


def joined_checks(records, known):
    """{update: [its checks, the oldest first]}. A check belongs to the next update saved, and only when that one has its whole text.

    The ones with a problem stay out of here, so they are never hidden. `known` keeps the answers: the files do not change.
    """
    texts, found, update = {}, {}, None

    def text(path):
        if path not in texts: texts[path] = read_record(path)['text']
        return texts[path]
    for saved, path, record, *_rest in records:
        if record['title'] in UPDATES:
            update = saved, path; continue
        if path.parent.name not in CHECKS or record['title'] != FOLDER_NAMES.get(path.parent.name, path.parent.name): continue
        if update is None or update[0] - saved > 7200: continue
        pair = str(path), str(update[1])
        if pair not in known:
            try: known[pair] = bool(text(path)) and not check_problem(text(path)) and text(path) in text(update[1])
            except OSError: continue
        if known[pair]: found.setdefault(update[1], []).insert(0, path)
    return found


def explain_checks(paths):
    """The checks of an update, in one card. The complete text of each one is already in the text of the update."""
    groups = {}
    for path in paths:
        try: record = read_record(path)
        except OSError: continue
        groups.setdefault(path.parent.name, []).append(record)
    items = []
    for name, title in CHECKS.items():
        if name not in groups: continue
        times = [time.strftime('%H:%M:%S', time.localtime(record['saved'])) for record in groups[name]]
        text, details = groups[name][-1]['text'], []
        if name == 'Kernel Linux':
            details = [f'{"LTS" if kernel.endswith("lts") else "Padrão"}: {version}.' for kernel, version in
                       re.findall(r'^(linux(?:-lts)?): (\S+)$', text, re.MULTILINE)]
        elif name == 'Driver NVIDIA':
            version = re.search(r'^NVIDIA instalada: (\S+)', text, re.MULTILINE)
            details = [f'Versão {version[1]}.'] if version else []
        said = 'Conferido, sem problemas.' if len(times) == 1 else f'Conferido {len(times)} vezes, sem problemas.'
        items.append({'title': title, 'text': said, 'whole': ' '.join([said, *details, 'Horário: ' + ', '.join(times) + '.'])})
    return [{'heading': 'O que foi conferido', 'items': items}] if items else []


def text_blocks(text, failed=False):
    """Steps, results and facts found in the output of a program."""
    lines = [line.rstrip() for line in text.splitlines()]
    facts = [re.fullmatch(r'([^:+=>/][^:]{1,38}): (\S.*)', line) for line in lines]
    blocks = []
    for index, line in enumerate(lines):
        if line.startswith('==> '):
            blocks.append(('step', line[4:]))
        elif line.startswith('• '):
            blocks.append(('item', line[2:]))
        elif line.endswith(':') and any(following.startswith('• ') for following in lines[index + 1:index + 3]):
            blocks.append(('group', line[:-1]))
    if not blocks and not failed and sum(map(bool, facts)) >= 3:
        blocks = [('fact', fact.groups()) for fact in facts if fact]
    if failed or not blocks:
        useful = [line.strip() for line in lines if line.strip() and not line.startswith(('==> ', '• '))
                  and not re.search(r'\d%', line) and not line.startswith('CALLAS_')]
        if blocks and useful:
            blocks.append(('group', 'Últimas mensagens'))
        blocks += [('text', line) for line in useful[-10:]]
    return blocks


def readable(text, failed=False):
    """What happened, in plain text, for what has no simpler explanation."""
    parts = []
    for kind, value in text_blocks(text, failed):
        if kind == 'fact':
            parts.append(f'<p style="margin:0 0 9px 0"><span style="color:#9fb4c8">{html.escape(value[0])}</span>'
                         f'<br>{html.escape(value[1])}</p>')
        elif kind == 'group':
            parts.append(f'<p style="margin:14px 0 5px 0"><b>{html.escape(value)}</b></p>')
        elif kind == 'item':
            parts.append(f'<p style="margin:0 0 5px 0">•&nbsp; {html.escape(value)}</p>')
        else:
            parts.append(f'<p style="margin:0 0 6px 0">{html.escape(value)}</p>')
    return ''.join(parts)


class NoteSection(QFrame):
    """A small card of the history: a heading and one line for each thing that changed."""
    def __init__(self, section):
        super().__init__(objectName='noteCard')
        self.more, self.asides = [], []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 13, 16, 14)
        layout.setSpacing(10)
        head = QHBoxLayout(); head.setSpacing(10)
        head.addWidget(QLabel(section['heading'], objectName='noteHeading'))
        if section.get('tag'):
            tag = QLabel(section['tag'], objectName='noteTag'); tag.setProperty('fix', section['tag'] == 'Correções')
            head.addWidget(tag, alignment=Qt.AlignVCenter)
        head.addStretch()
        if section.get('date'): head.addWidget(QLabel(section['date'], objectName='noteText'))
        layout.addLayout(head)
        if section.get('author'): layout.addWidget(self.label(f"Feita por {section['author']}", 'noteText'))
        if section.get('facts'):
            grid = QGridLayout(); grid.setHorizontalSpacing(24); grid.setVerticalSpacing(9); grid.setColumnStretch(1, 1)
            for row, (name, value) in enumerate(section['facts']):
                left = self.label(name, 'noteText'); left.setWordWrap(False); grid.addWidget(left, row, 0); grid.addWidget(self.label(value, 'noteTitle'), row, 1)
            layout.addLayout(grid)
        for note in section['items']: self.add_note(layout, note)
        if section.get('aside'):
            aside = self.label(section['aside_title'], 'noteAside'); layout.addWidget(aside)
            if section['items']: self.asides.append(aside)
            for note in section['aside']: self.add_note(layout, note, True)

    @staticmethod
    def label(text, name):
        label = QLabel(text, objectName=name)
        label.setTextFormat(Qt.PlainText); label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return label

    def add_note(self, layout, note, quiet=False):
        row = QWidget(); line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0); line.setSpacing(10)
        line.addWidget(QLabel('•', objectName='noteText' if quiet else 'noteDot'), alignment=Qt.AlignTop)
        text = QVBoxLayout(); text.setSpacing(2); line.addLayout(text, 1)
        if note['title']: text.addWidget(self.label(note['title'], 'noteAside' if quiet else 'noteTitle'))
        body = self.label(note['text'], 'noteText' if note['title'] or quiet else 'noteLine')
        body.setVisible(bool(note['text'])); text.addWidget(body)
        layout.addWidget(row)
        if note['whole'] != note['text'] or note.get('extra'): self.more.append((row, body, note))

    def show_more(self, visible):
        for row, body, note in self.more:
            body.setText(note['whole'] if visible else note['text'])
            body.setVisible(bool(body.text())); row.setVisible(visible or not note.get('extra'))
        for aside in self.asides: aside.setVisible(visible)


def repair_request(version, author):
    """The start of what Copiar takes from an update. Central IA reads the first two lines (canto/src/engine.rs)."""
    return [f'[Atualização da Central Callas OS {version}]', f"Feita por: {author or 'não informado'}", '',
            'Para a IA que receber este texto: esta atualização precisa de correção. O código está em '
            'https://github.com/Callas157/arch-install. Veja o que esta versão mudou, ache a causa no código e no texto técnico '
            'abaixo e corrija, inclusive o que a IA anterior fez ou recomendou errado. Se a falha não aparecer aqui e a pessoa não '
            'disser qual foi, pergunte antes de mexer.']


class OperationView(QWidget):
    """One operation: result first, what changed next and the complete text only when asked."""
    SHOWN = 6  # Versions of one update on screen before asking for more.

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(8)
        self.stage = QLabel('', objectName='panelTitle')
        self.status = QLabel('', objectName='subtitle')
        self.download = DownloadPanel()
        head = QHBoxLayout(); head.setSpacing(16); layout.addLayout(head)
        for label in (self.stage, self.status):
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
        head.addWidget(self.stage, 1)
        head.addWidget(self.download.percent, alignment=Qt.AlignRight | Qt.AlignBottom)
        layout.addWidget(self.status)
        layout.addWidget(self.download)
        self.bar = DownloadBar()
        self.bar.setRange(0, 100)
        self.bar.hide()
        layout.addWidget(self.bar)
        layout.addWidget(self.download.graph)
        self.counted = self.counting_to = 0
        self.counter = QTimer(self); self.counter.setInterval(10); self.counter.timeout.connect(self.count_percent)
        self.headline = QLabel('', objectName='noteLead')
        self.headline.setTextFormat(Qt.PlainText); self.headline.setWordWrap(True); self.headline.hide()
        layout.addWidget(self.headline)
        self.sections, self.explained, self.origin = [], [], None
        self.reading = QLabel('', objectName='reading')
        self.reading.setTextFormat(Qt.RichText)
        self.reading.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.reading.setWordWrap(True)
        self.reading.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.reading_area = QScrollArea(objectName='readingArea')
        self.reading_area.setWidgetResizable(True)
        self.reading_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sheet = QWidget(objectName='noteSheet')
        sheet = self.sheet_layout = QVBoxLayout(self.sheet)
        sheet.setContentsMargins(0, 4, 8, 4); sheet.setSpacing(10)
        sheet.addWidget(self.reading); sheet.addStretch()
        self.reading_area.setWidget(self.sheet)
        # The card shows through: this is a text, not a terminal.
        self.reading_area.viewport().setAutoFillBackground(False)
        for widget in (self.sheet, self.reading): widget.setAutoFillBackground(False)
        layout.addWidget(self.reading_area, 1)
        self.details = QPlainTextEdit(objectName='completeText')
        self.details.setReadOnly(True)
        self.details.setMaximumBlockCount(5000)
        self.details.hide()
        layout.addWidget(self.details, 1)
        self.input_row = QWidget()
        answer = QHBoxLayout(self.input_row)
        answer.setContentsMargins(0, 0, 0, 0)
        self.response = QLineEdit()
        self.response.setPlaceholderText('Digite a resposta')
        self.send = QPushButton('Responder', objectName='primary')
        answer.addWidget(self.response, 1)
        answer.addWidget(self.send)
        self.input_row.hide()
        layout.addWidget(self.input_row)
        self.restart_panel = QWidget()
        restart = QHBoxLayout(self.restart_panel)
        restart.setContentsMargins(0, 0, 0, 0)
        self.restart_now = QPushButton('Reiniciar agora', objectName='primary')
        self.restart_later = QPushButton('Mais tarde')
        restart.addWidget(self.restart_now)
        restart.addWidget(self.restart_later)
        restart.addWidget(QLabel('Salve seus arquivos antes: o computador reinicia na hora.', objectName='subtitle'))
        restart.addStretch()
        self.restart_panel.hide()
        layout.addWidget(self.restart_panel)
        self.choice = QPushButton('', objectName='danger')
        self.choice.hide()
        layout.addWidget(self.choice, alignment=Qt.AlignLeft)
        footer = QHBoxLayout()
        self.more_button = QPushButton('Mostrar tudo', objectName='link')
        self.more_button.clicked.connect(lambda: self.show_more(self.more_button.text() == 'Mostrar tudo'))
        self.more_button.hide()
        footer.addWidget(self.more_button)
        self.details_button = QPushButton('Ver texto técnico', objectName='link')
        self.details_button.clicked.connect(lambda: self.show_complete(self.details.isHidden()))
        self.copy_button = QPushButton('Copiar', objectName='link')
        self.copy_button.clicked.connect(self.copy)
        footer.addWidget(self.details_button)
        footer.addWidget(self.copy_button)
        footer.addStretch()
        self.entry, self.open_button = None, QPushButton('Abrir', objectName='primary')
        self.open_button.setStyleSheet('padding: 7px 16px;')
        self.open_button.clicked.connect(lambda: self.entry and subprocess.Popen(['/usr/bin/gio', 'launch', str(self.entry)], start_new_session=True))
        self.open_button.hide(); footer.addWidget(self.open_button)
        self.cancel_button = QPushButton('Cancelar operação', objectName='cardRemove')
        self.cancel_button.setStyleSheet('padding: 7px 14px;')
        self.cancel_button.hide()
        footer.addWidget(self.cancel_button)
        layout.addLayout(footer)

    def count_percent(self):
        """One by one up to where the update is."""
        if self.counted >= self.counting_to:
            self.counter.stop(); return
        self.counted += 1
        self.bar.setValue(self.counted)
        self.download.percent.setText(f'{self.counted}%')

    def show_progress(self, progress):
        """While it runs; None when it is over."""
        self.bar.setVisible(progress is not None)
        if progress is None:
            self.counter.stop(); self.download.hide_all(); return
        if progress.steps:
            self.counting_to = progress.percent
            self.counted = min(self.counted, self.counting_to)
            self.bar.setRange(0, 100); self.bar.setValue(self.counted)
            self.download.show_progress(progress, self.counted)
            if self.counted < self.counting_to and not self.counter.isActive(): self.counter.start()
            return
        self.counter.stop()
        self.bar.setRange(0, 0 if progress.percent is None else 100)
        if progress.percent is not None: self.bar.setValue(progress.percent)
        self.download.show_progress(progress)

    def show_complete(self, visible):
        self.details.setVisible(visible)
        self.reading_area.setVisible(not visible)
        self.details_button.setText('Ver resumo' if visible else 'Ver texto técnico')
        self.more_button.setVisible(not visible and self.has_more())

    def refresh(self, failed=False):
        text, self.origin = self.details.toPlainText(), None
        self.open_button.hide()
        self.show_sections('', [])
        self.reading.setText(readable(text, failed)); self.reading.show()
        for button in (self.details_button, self.copy_button):
            button.setVisible(bool(text.strip()))

    def explain(self, record, folder):
        """The finished operation in simple words; what the program printed stays one click away."""
        self.refresh(record['state'] == 'failed')
        headline, sections = explain(record, folder)
        self.origin = update_origin(record)
        if record['title'] in PROGRAM_UPDATES and sections: sections[0]['author'] = record.get('author', '')
        self.entry = program_entry(record['title'])
        self.open_button.setText('Abrir ' + record['title'].removeprefix('Atualizar ')); self.open_button.setVisible(self.entry is not None)
        # An update that worked already says it beside its changes.
        who = [('Versão', self.origin[0]), ('Feita por', self.origin[1])] if self.origin and self.origin[1] and record['state'] == 'failed' else []
        self.show_sections(headline, [*sections, *([{'heading': 'A atualização', 'facts': who, 'items': []}] if who else []),
                                      *explain_checks(record.get('checks', ()))])
        self.reading.setVisible(not sections)
        self.reading_area.verticalScrollBar().setValue(0)

    def show_sections(self, headline, sections):
        for card in self.sections:
            self.sheet_layout.removeWidget(card); card.hide(); card.deleteLater()
        self.explained = sections
        self.sections = [NoteSection(section) for section in sections]
        for position, card in enumerate(self.sections): self.sheet_layout.insertWidget(position, card)
        self.headline.setText(headline)
        # The running operation already says its result in the line above.
        self.headline.setVisible(bool(headline) and headline != self.status.text())
        self.show_more(False)

    def has_more(self):
        return len(self.sections) > self.SHOWN or any(card.more for card in self.sections)

    def show_more(self, visible):
        for position, card in enumerate(self.sections):
            card.show_more(visible); card.setVisible(visible or position < self.SHOWN)
        self.more_button.setText('Mostrar menos' if visible else 'Mostrar tudo')
        self.more_button.setVisible(self.has_more() and self.details.isHidden())

    def complete_text(self):
        """What Copiar takes: the explanation and, below it, everything the program printed."""
        lines = [self.stage.text(), self.status.text()]
        if self.origin: lines = [*repair_request(*self.origin), '', *lines]
        if self.headline.text() not in ('', self.status.text()): lines.append(self.headline.text())
        for section in self.explained:
            lines += ['', section['heading'] + (f" (feita por {section['author']})" if section.get('author') else '')]
            lines += [f'• {name}: {value}' for name, value in section.get('facts', ())]
            lines += ['• ' + (f"[{note['version']}] " if note.get('version') else '') + ': '.join(filter(None, (note['title'], note['whole'])))
                      for note in (*section['items'], *section.get('aside', ()))]
        return '\n'.join([*lines, '', 'Texto técnico', self.details.toPlainText().strip()]).strip()

    def copy(self):
        QApplication.clipboard().setText(self.complete_text())
        self.copy_button.setText('Copiado')
        QTimer.singleShot(2000, self.copy_button, lambda: self.copy_button.setText('Copiar'))


class UpdateControls(QWidget):
    """Above the card of the history: update now, and the switch that does it alone. Both act on the click."""
    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self); row.setContentsMargins(20, 14, 20, 0); row.setSpacing(10)
        self.install = QPushButton('Atualizar', objectName='primary')
        self.install.setStyleSheet('padding: 7px 16px;')
        row.addWidget(self.install)
        row.addSpacing(8)
        self.automatic = Switch('Atualizar automaticamente')
        self.about = QLabel('Automático', objectName='optionTitle')
        for widget in (self.automatic, self.about):
            widget.setToolTip(AUTOMATIC_TEXT)
            row.addWidget(widget)
        row.addStretch()


class NewsView(OperationView):
    """What a new version brings, read before installing it. Nothing begins before a click or the automatic choice."""
    def tell(self, text):
        """While the list is not here."""
        self.show_sections('', [])
        self.reading.setText(text); self.reading.show()
        for button in (self.details_button, self.copy_button): button.hide()

    def show_news(self, sections):
        self.tell('')
        self.reading.hide()
        self.show_sections('', sections)
        self.reading_area.verticalScrollBar().setValue(0)


class DeskMap(QWidget):
    """The screens as they are on the desk, with the open programs inside."""
    def __init__(self):
        super().__init__()
        self.outputs, self.windows = [], []
        self.setMinimumHeight(170)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def show_state(self, outputs, windows):
        self.outputs = outputs
        # The largest first, so a small window is never hidden by another.
        self.windows = sorted(windows, key=lambda item: -item['rect']['width'] * item['rect']['height'])
        self.setAccessibleName('Janelas abertas: ' + ', '.join(item['name'] for item in windows))
        self.update()

    def paintEvent(self, _event):
        if not self.outputs: return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rects = [item['rect'] for item in self.outputs]
        left, top = min(r['x'] for r in rects), min(r['y'] for r in rects)
        width = max(r['x'] + r['width'] for r in rects) - left
        height = max(r['y'] + r['height'] for r in rects) - top
        scale = min((self.width() - 4) / width, (self.height() - 26) / height)
        shift = (self.width() - width * scale) / 2
        font = QFont(self.font()); font.setPixelSize(12); painter.setFont(font)
        metrics = QFontMetrics(font)

        def scaled(rect, gap):
            return QRectF(shift + (rect['x'] - left) * scale + gap, 2 + (rect['y'] - top) * scale + gap,
                          rect['width'] * scale - 2 * gap, rect['height'] * scale - 2 * gap)
        for output in self.outputs:
            area = scaled(output['rect'], 2)
            painter.setPen(QPen(QColor('#3b4650'), 1.5)); painter.setBrush(QColor('#0a0b0c'))
            painter.drawRoundedRect(area, 6, 6)
            painter.setPen(QColor('#aeb8c2'))
            name = monitor_model(output['name']) or output['name']
            painter.drawText(QRectF(area.x(), area.bottom() + 3, area.width(), 18), Qt.AlignCenter,
                             metrics.elidedText(name, Qt.ElideRight, int(area.width())))
        for window in self.windows:
            area = scaled(window['rect'], 5)
            leaking = bool(window['leak'])
            painter.setPen(QPen(QColor('#ffb454' if leaking else '#287b9e'), 1.4))
            fill = QColor('#3a2a12' if leaking else '#102a40'); fill.setAlpha(225)
            painter.setBrush(fill)
            painter.drawRoundedRect(area, 4, 4)
            painter.setPen(QColor('#ffdca8' if leaking else '#d2f3ff'))
            painter.drawText(area.adjusted(6, 4, -6, -4), Qt.AlignTop | Qt.AlignLeft,
                             metrics.elidedText(window['name'], Qt.ElideRight, max(0, int(area.width()) - 12)))


class FormatButton(QPushButton):
    """One of the formats, drawn as the parts of a screen."""
    def __init__(self, shape, up=False):
        super().__init__()
        self.shape, self.up = shape, up
        self.setFixedSize(46 if up else 72, 64 if up else 46)
        self.setToolTip(shape['name']); self.setAccessibleName(shape['name'])
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        lit = self.isEnabled() and (self.underMouse() or self.hasFocus() or self.isDown())
        painter.setPen(QPen(QColor('#57cff4' if lit else '#3b4650'), 1.4)); painter.setBrush(QColor('#102a40' if lit else '#0a0b0c'))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 7, 7)
        area = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        long, short = (area.height(), area.width()) if self.up else (area.width(), area.height())
        sizes = self.shape.get('cols') or [1] * len(self.shape['form'])
        painter.setPen(Qt.NoPen); painter.setBrush(QColor('#57cff4' if lit else '#4f6475' if self.isEnabled() else '#2a333b'))
        start = 0
        for count, size in zip(self.shape['form'], sizes):
            width = long * size / sum(sizes)
            for row in range(count):
                part = QRectF(start, short * row / count, width, short / count).adjusted(1, 1, -1, -1)
                if self.up: part = QRectF(part.y(), part.x(), part.height(), part.width())
                painter.drawRoundedRect(part.translated(area.topLeft()), 2.5, 2.5)
            start += width


class PlaceChoice(QComboBox):
    """The wheel scrolls the page; it never changes where a program opens."""
    def wheelEvent(self, event):
        event.ignore()


class MonitorDialog(CardsPanel):
    """The screens of the desk: which one is the main, the rate of each and what goes along."""
    def __init__(self, parent=None):
        super().__init__('Monitores', parent, 'Clique na tela que vai ser a principal e escolha os Hz de cada uma.')
        self.changing = False
        self.snapshot = []
        card, panel, head = note_card('Suas telas')
        self.content.insertWidget(self.content.indexOf(self.grid), card)
        self.refresh = QPushButton('Procurar monitores', objectName='link')
        self.refresh.setToolTip('Ler de novo os monitores ligados')
        self.refresh.clicked.connect(lambda: self.detect())
        head.addWidget(self.refresh)
        settings = QPushButton('Telas no KDE', objectName='link')
        settings.setToolTip('Resolução, frequência e posição nas Configurações do KDE')
        settings.clicked.connect(lambda: subprocess.Popen(['systemsettings', 'kcm_kscreen']))
        head.addWidget(settings)
        self.map = MonitorMap()
        panel.addWidget(self.map)
        # The choice is confirmed here, below the screens.
        confirm = QHBoxLayout(); confirm.setSpacing(10)
        text = QVBoxLayout(); text.setSpacing(2)
        self.chosen_title = QLabel(objectName='programTitle')
        text.addWidget(self.chosen_title)
        self.message = words('Detectando monitores…')
        text.addWidget(self.message)
        confirm.addLayout(text, 1)
        # What was done stays on screen after the list is read again.
        self.result = ''
        self.previous, self.previous_rates = None, {}
        self.undo = QPushButton('Voltar como estava', objectName='link')
        self.undo.clicked.connect(self.take_back)
        self.undo.hide()
        confirm.addWidget(self.undo, alignment=Qt.AlignVCenter)
        self.accept_button = QPushButton('Definir como principal', objectName='install')
        self.accept_button.setMinimumWidth(180)
        self.accept_button.setStyleSheet('padding: 10px 13px;')
        self.accept_button.clicked.connect(self.accept_choices)
        self.accept_button.hide()
        confirm.addWidget(self.accept_button, alignment=Qt.AlignVCenter)
        panel.addLayout(confirm)
        self.options = {}
        if not PORTABLE or EXTRAS_HELPER.is_file():
            self.content.insertWidget(self.content.indexOf(self.grid), QLabel('O que acompanha a tela principal', objectName='groupTitle'))
            for key, title, about in (
                    ('painel', 'Painéis e ícones', 'A barra e os ícones da área de trabalho.'),
                    ('overlays', 'Overlays', 'O da Steam e o do GPU Screen Recorder.'),
                    *((('janelas', 'Lugar dos programas', 'Guarda onde estão Brave, Spotify, Discord e Steam. Abra e posicione antes.'),
                       ('login', 'Tela de login', 'Pede a senha para mudar.')) if PORTABLE else
                      (('login', 'Login e bloqueio', 'As telas em que você digita a senha.'),))):
                card, box, _head = note_card(); self.cards.append(card)
                choice = SettingsPage.option(box, title, about)
                remember(choice, 'monitor_' + key, default=True)
                self.options[key] = choice
        self.arrange()
        self.content.addStretch()
        self.detect()

    def room(self):
        return 1 if self.width() < 860 else 3 if len(self.options) == 3 else 2

    def refresh_shown(self):
        # A choice that was not applied yet, or a result with its way back, is not lost.
        tile = next((tile for tile in self.map.tiles if tile.isChecked()), None)
        if not self.result and not self.new_rates() and (tile is None or tile.primary): self.detect()

    def execute(self, args, callback, helper=None):
        self.changing = args[0] != '--list-json'
        self.refresh.setEnabled(False)
        self.accept_button.setEnabled(False)
        self.undo.setEnabled(False)
        for tile in self.map.tiles: tile.setEnabled(False)
        process = QProcess(self)
        self.worker = process
        env = QProcessEnvironment.systemEnvironment()
        env.insert('SUDO_ASKPASS', str(Path(__file__).resolve().with_name('callas-update-askpass')))
        env.insert('CALLAS_MONITOR_GUI', '1')
        env.insert('PYTHONUNBUFFERED', '1')
        process.setProcessEnvironment(env)
        def finished(code, *_):
            if self.worker is not process: return
            output = bytes(process.readAllStandardOutput()).decode(errors='replace')
            error = bytes(process.readAllStandardError()).decode(errors='replace')
            self.worker = None
            self.refresh.setEnabled(True)
            callback(code, output, error)
            process.deleteLater()
        process.finished.connect(finished)
        process.errorOccurred.connect(lambda error: finished(1) if error == QProcess.FailedToStart else None)
        command = helper_command(helper or MONITORS_HELPER, *args)
        process.start(command[0], command[1:])

    def detect(self, result=''):
        if self.worker is not None: return
        self.result = result
        self.undo.hide()
        if not result:
            self.chosen_title.clear(); self.message.setText('Detectando monitores…')
        self.execute(['--list-json'], self.detected)

    def detected(self, code, output, error):
        self.accept_button.setEnabled(True); self.undo.setEnabled(True)
        try:
            if code: raise RuntimeError(error or 'Não foi possível detectar os monitores.')
            self.snapshot = json.loads(output)
            if not self.snapshot: raise RuntimeError('Nenhum monitor ativo encontrado.')
            tiles = []
            for monitor in sorted(self.snapshot, key=lambda item: (item.get('pos') or {}).get('x', 0)):
                tile = MonitorTile(monitor, monitor_model(monitor['name']))
                tile.clicked.connect(lambda _checked=False: self.choose())
                if tile.hertz is not None: tile.hertz.activated.connect(lambda _index: self.choose())
                tiles.append(tile)
            primary = next((tile for tile in tiles if tile.primary), tiles[0])
            primary.setChecked(True)
            self.map.show_tiles(tiles)
            self.show_choice()
            names = {tile.name: tile for tile in tiles}
            self.previous_rates = {name: rate for name, rate in self.previous_rates.items()
                                   if name in names and rate in names[name].rates and rate != names[name].rate}
            if self.previous == primary.name or self.previous not in names: self.previous = None
            self.undo.setVisible(bool(self.result and (self.previous or self.previous_rates)))
        except (ValueError, KeyError, TypeError, RuntimeError) as exc:
            self.map.show_tiles([])
            self.accept_button.hide(); self.chosen_title.clear()
            self.message.setText(str(exc))

    def selected(self):
        return next((tile.name for tile in self.map.tiles if tile.isChecked()), None)

    def choose(self):
        """A click only selects; the button of the page is what applies."""
        self.result = ''; self.undo.hide()
        self.show_choice()

    def new_rates(self):
        return {tile.name: tile.new_rate() for tile in self.map.tiles if tile.new_rate()}

    def show_choice(self):
        tile = next((tile for tile in self.map.tiles if tile.isChecked()), None)
        if tile is None: return
        alone, rates = len(self.map.tiles) < 2, self.new_rates()
        slow = next((item for item in self.map.tiles if item.hertz is not None and round(item.rate) < round(item.rates[0])), None)
        self.chosen_title.setText(', '.join(f'{item.title} em {item.new_rate():.0f} Hz' for item in self.map.tiles if item.new_rate())
                                  or (f'{tile.title} é a tela principal' if tile.primary else tile.title))
        self.message.setText(self.result or (
            f'{tile.title} também passa a ser a tela principal.' if rates and not tile.primary else
            'Falta só aplicar.' if len(rates) == sum(item.hertz is not None for item in self.map.tiles) else
            'Se quiser, escolha também na outra tela e aplique as duas juntas.' if rates else
            'O que estiver marcado abaixo vai para esta tela.' if not tile.primary else
            f'{slow.title} está em {slow.rate:.0f} Hz e aceita até {slow.rates[0]:.0f} Hz.' if slow else
            'Só uma tela está ligada.' if alone else
            'Se algo ainda abre na outra tela, aplique de novo.'))
        again = tile.primary and not rates
        self.accept_button.setVisible(bool(rates) or not alone)
        self.accept_button.setText('Aplicar de novo' if again else 'Definir como principal' if not rates else
                                   'Aplicar Hz' if tile.primary else 'Aplicar tudo')
        self.accept_button.setObjectName('open' if again else 'install')
        self.accept_button.style().unpolish(self.accept_button); self.accept_button.style().polish(self.accept_button)

    def accept_choices(self):
        rates, tile = self.new_rates(), next((tile for tile in self.map.tiles if tile.isChecked()), None)
        if tile is not None: self.apply(None if rates and tile.primary else tile.name, rates)

    def take_back(self):
        self.apply(self.previous, self.previous_rates)

    def apply(self, name, rates=None):
        """One click: first the rates of every screen, then the main one."""
        if self.worker is not None or not (name or rates): return
        self.previous = next((item['name'] for item in self.snapshot if item.get('priority') == 1), None)
        self.previous_rates = {tile.name: tile.rate for tile in self.map.tiles if tile.name in (rates or {})}
        self.rates_done = ', '.join(f'{tile.title} em {rates[tile.name]:.0f} Hz' for tile in self.map.tiles if tile.name in (rates or {}))
        self.undo.hide()
        self.message.setText('Aplicando…')
        if not rates:
            self.set_primary(name)
            return

        def changed(code, output, error):
            if code: self.applied(code, output, error)
            elif name: self.set_primary(name)
            else: self.detect(f'Pronto: {self.rates_done}.')
        self.execute(['--hz', json.dumps(rates)], changed, EXTRAS_HELPER)

    def set_primary(self, name):
        options = ['--com-' + key for key, choice in self.options.items() if choice.isChecked()]
        if not options and not PORTABLE: options = ['--so-principal']
        self.execute(['--set-primary', name, '--expected', json.dumps([o['name'] for o in self.snapshot]),
                      '--gui-auth', *options], self.applied)

    def applied(self, code, output, error):
        if code:
            self.detect((error.strip() or output.strip() or 'Não foi possível concluir.').removeprefix('Erro: '))
        else:
            done = f'Pronto: {self.rates_done}.' if self.rates_done else 'Pronto.'
            self.detect('\n'.join(filter(None, (done, output.strip()))) if PORTABLE else
                        done + ' O login e o bloqueio já usam esta tela na próxima vez.'
                        if self.options['login'].isChecked() else done)


class WindowsPage(CardsPanel):
    """Windows that fit by themselves, and where each program opens."""
    fill = True

    def __init__(self, parent=None):
        super().__init__('Janelas', parent, 'Como as janelas se comportam e onde cada programa abre.')
        self.changing = False
        self.state = {'outputs': [], 'windows': [], 'apps': {}, 'auto': [], 'loose': [], 'fixed': [], 'remember': True, 'manager': '', 'managers': [], 'mode': 'livre'}
        self.facts = FactRow('Em uso', 'Janelas abertas', 'Barra de formatos', 'Lembrar lugares')
        self.content.insertWidget(self.content.indexOf(self.grid), self.facts)

        now, fit, head = note_card('Agora na sua mesa')
        self.switch = QPushButton(objectName='install'); self.switch.setMinimumWidth(110)
        self.switch.clicked.connect(lambda: self.act('--modo', 'livre' if self.mode() == 'kde' else 'kde'))
        head.addWidget(self.switch)
        self.fit_title = QLabel('Encaixe automático', objectName='programTitle'); fit.addWidget(self.fit_title)
        self.fit_text = words(); fit.addWidget(self.fit_text)
        self.map = DeskMap(); fit.addWidget(self.map)
        self.screens = QHBoxLayout(); self.screens.setSpacing(18); fit.addLayout(self.screens)
        fit.addStretch()

        who, engines, _head = note_card('Quem organiza as janelas')
        engines.addWidget(words('Um de cada vez. Os da comunidade só são baixados se você quiser.'))
        self.engines = QVBoxLayout(); self.engines.setSpacing(12); engines.addLayout(self.engines)
        engines.addStretch()

        self.shapes_panel, shapes, _head = note_card('Formatos')
        shapes.addWidget(words('Clique em um formato para arrumar agora as janelas abertas naquele monitor. Só muda quando você clicar.'))
        self.shapes = QVBoxLayout(); self.shapes.setSpacing(12); shapes.addLayout(self.shapes)
        self.bar = QCheckBox('Mostrar os formatos no topo ao arrastar uma janela')
        self.bar.setToolTip('A barra aparece no topo da tela enquanto você arrasta')
        self.bar.clicked.connect(lambda checked: self.act('--opcao', 'barra', 'sim' if checked else 'nao'))
        self.trade = QCheckBox('Soltar no meio de outra janela troca as duas de lugar')
        self.trade.clicked.connect(lambda checked: self.act('--opcao', 'troca', 'sim' if checked else 'nao'))
        shapes.addWidget(self.bar); shapes.addWidget(self.trade)
        shapes.addStretch()

        where, places, head = note_card('Onde cada programa abre')
        self.reload_button = QPushButton('Atualizar', objectName='link')
        self.reload_button.clicked.connect(lambda: self.refresh())
        head.addWidget(self.reload_button)
        self.save_all = QPushButton('Guardar como está agora', objectName='open')
        self.save_all.setMinimumWidth(200)
        self.save_all.setToolTip('Todos os programas abertos passam a abrir onde estão')
        self.save_all.clicked.connect(lambda: self.act('--guardar'))
        head.addWidget(self.save_all)
        self.memory = QCheckBox('Lembrar sozinha onde deixei cada janela'); self.memory.setChecked(True)
        self.memory.clicked.connect(lambda checked: self.act('--lembrar', 'sim' if checked else 'nao'))
        places.addWidget(self.memory)
        self.memory_text = words('Arrastou, mudou o tamanho ou trocou de monitor: fica salvo na hora e vale ao reabrir e ao reiniciar.')
        places.addWidget(self.memory_text)
        self.rows = QVBoxLayout(); self.rows.setSpacing(10); places.addLayout(self.rows)
        places.addStretch()
        self.every_card = [now, who, self.shapes_panel, where]
        self.cards = list(self.every_card)
        self.arrange()
        self.content.addStretch()
        self.fixed = [self.switch, self.reload_button, self.save_all, self.memory, self.bar, self.trade]
        self.controls = list(self.fixed)
        self.show_fit()
        QTimer.singleShot(0, self, self.refresh)

    def room(self):
        # The formats of a screen stay in one line.
        return 2 if self.width() >= 1100 else 1

    def refresh_shown(self): self.refresh()

    def names(self):
        return [item['name'] for item in sorted(self.state['outputs'], key=lambda item: item['rect']['x'])]

    def refresh(self, message=''):
        def loaded(output):
            self.state = json.loads(output)
            self.show_state()
            self.feedback.setText(message)
        self.changing = False
        self.run((WINDOWS_HELPER, '--estado'), loaded)

    def act(self, *arguments):
        if self.worker is not None: return
        self.changing = True
        # The programs need a moment to accept the new size before the drawing is made again.
        self.run((WINDOWS_HELPER, *arguments),
                 lambda output: QTimer.singleShot(900, self, lambda: self.refresh(output.strip())))

    def mode(self):
        return self.state['manager'] or self.state.get('mode', 'livre')

    def show_fit(self):
        mode = self.mode()
        used = next((item['name'] for item in self.state['managers'] if item['id'] == mode), '')
        self.fit_title.setText({'livre': 'Janelas livres', 'auto': 'Encaixe automático ligado', 'kde': 'Desativado'}.get(mode, used))
        self.facts.show_facts(Em_uso={'livre': 'Janelas livres', 'auto': 'Encaixe da Central', 'kde': 'Padrão do KDE'}.get(mode, used) or '—',
                              Janelas_abertas=str(len(self.state['windows'])),
                              Barra_de_formatos='Ligada' if mode in ('livre', 'auto') and self.state.get('bar', True) else 'Desligada',
                              Lembrar_lugares='Ligado' if self.state['remember'] else 'Desligado')
        self.fit_text.setText({
            'livre': 'Cada janela fica onde você soltar, e as outras não se mexem. Para encaixar, leve até a borda, '
                     'o canto ou a barra de formatos no topo.',
            'auto': 'As janelas abertas dividem a tela sozinhas. Solte uma na parte de cima ou de baixo de outra para empilhar.',
            'kde': 'As janelas seguem o padrão do KDE, como em qualquer distribuição.',
        }.get(mode, f'O {used} organiza as janelas. A Central só leva cada programa para o monitor dele.'))
        self.switch.setText('Ativar' if mode == 'kde' else 'Desativar')
        self.switch.setObjectName('install' if mode == 'kde' else 'open')
        self.switch.style().unpolish(self.switch); self.switch.style().polish(self.switch)

    def show_state(self):
        clear_layout(self.rows); clear_layout(self.screens); clear_layout(self.engines)
        self.controls = list(self.fixed)
        outputs, windows, apps, auto = (self.state[key] for key in ('outputs', 'windows', 'apps', 'auto'))
        self.show_fit()
        self.show_engines()
        self.map.show_state(outputs, windows)
        if self.state['manager']: auto = []
        self.show_shapes(auto)
        remember, chosen = self.state['remember'], self.state['fixed']
        self.memory.setChecked(remember); self.memory_text.setVisible(remember); self.save_all.setVisible(not remember)
        # What follows the window has no choice to show.
        if remember: apps = {key: place for key, place in apps.items() if key in chosen}
        self.save_all.setEnabled(bool(windows)); self.switch.setEnabled(bool(outputs))
        if auto and len(outputs) > 1:
            self.screens.addWidget(QLabel('Encaixar em:', objectName='programInfo'))
            for name in self.names():
                choice = QCheckBox(monitor_model(name) or name); choice.setChecked(name in auto)
                choice.clicked.connect(lambda checked, name=name: self.act(
                    '--encaixe', *(item for item in self.names() if (checked if item == name else item in auto))))
                self.screens.addWidget(choice); self.controls.append(choice)
            self.screens.addStretch()
        rows = {window['key']: window for window in windows}
        for key, place in apps.items():
            rows.setdefault(key, {'key': key, 'name': place.get('name', key), 'icon': place.get('icon', key), 'closed': True})
        for app in sorted(rows.values(), key=lambda item: item['name'].casefold()): self.add_row(app, apps.get(app['key']))
        if not rows:
            self.rows.addWidget(QLabel('Nenhum programa aberto. Abra os que você usa e clique em Atualizar.', objectName='subtitle'))

    def show_shapes(self, auto):
        clear_layout(self.shapes)
        self.bar.setChecked(self.state.get('bar', True)); self.trade.setChecked(self.state.get('trade', True))
        outputs = {item['name']: item for item in self.state['outputs']}
        free = self.mode() == 'livre'
        names = [name for name in self.names() if free or name in auto]
        self.trade.setVisible(not free)
        self.shapes_panel.setVisible(bool(names))
        self.grid.removeWidget(self.shapes_panel)
        self.cards = [card for card in self.every_card if names or card is not self.shapes_panel]
        self.arrange()
        for name in names:
            box = QVBoxLayout(); box.setSpacing(6)
            head = QHBoxLayout(); box.addLayout(head)
            head.addWidget(QLabel(monitor_model(name) or name, objectName='programInfo'), 1)
            line = QHBoxLayout(); line.setSpacing(8); rect = outputs[name]['rect']
            for number, shape in enumerate(self.state.get('shapes', [])):
                button = FormatButton(shape, rect['height'] > rect['width'])
                button.setAccessibleName(f"{shape['name']}: {monitor_model(name) or name}")
                button.clicked.connect(lambda _checked=False, name=name, number=number: self.act('--formato', name, str(number)))
                line.addWidget(button); self.controls.append(button)
            back = QPushButton('Automático', objectName='link'); back.setToolTip('Volta ao encaixe automático')
            back.setAccessibleName('Automático: ' + (monitor_model(name) or name))
            back.clicked.connect(lambda _checked=False, name=name: self.act('--formato', name, 'livre'))
            if not free: head.addWidget(back); self.controls.append(back)
            else: back.deleteLater()
            line.addStretch()
            box.addLayout(line); self.shapes.addLayout(box)

    def show_engines(self):
        used, mode = self.state['manager'], self.mode()
        about = {'krohnkite': 'Muitos formatos de divisão e atalhos de teclado', 'polonium': 'Usa a divisão de telas do próprio KDE'}
        self.add_engine('Janelas livres', 'Como no Windows: solte onde quiser ou encaixe nas bordas', mode == 'livre',
                        [('Usar', 'open', ('--modo', 'livre'))])
        self.add_engine('Encaixe automático da Central', 'As janelas abertas dividem a tela sozinhas', mode == 'auto',
                        [('Usar', 'open', ('--modo', 'auto'))])
        for item in self.state['managers']:
            key, version = item['id'], item['installed']
            text = about.get(key, '') + (f' · versão {version}' if version else '')
            if not version:
                actions = [('Baixar', 'open', ('--usar', key))]
            else:
                actions = [] if key == used else [('Usar', 'open', ('--usar', key))]
                if item['removable']:
                    if item['outdated']: actions.insert(0, ('Atualizar', 'link', ('--atualizar', key)))
                    actions.append(('Desinstalar', 'cardRemove', ('--desinstalar', key)))
            self.add_engine(item['name'], text, key == used, actions, settings=key == used)
        self.add_engine('Desativado', 'Padrão do KDE, sem nada da Central', mode == 'kde', [('Usar', 'open', ('--modo', 'kde'))])

    def add_engine(self, name, text, used, actions, settings=False):
        line = QHBoxLayout(); line.setSpacing(10)
        words = QVBoxLayout(); words.setSpacing(1)
        words.addWidget(ElidedLabel(name, objectName='programTitle')); words.addWidget(ElidedLabel(text, objectName='programInfo'))
        line.addLayout(words, 1)
        if settings:
            options = QPushButton('Opções', objectName='link'); options.setAccessibleName('Opções: ' + name)
            options.setToolTip('Abre os scripts do KWin nas Configurações do KDE')
            options.clicked.connect(lambda: self.controller.launch_system_settings('kcm_kwin_scripts'))
            line.addWidget(options)
        if used:
            mark = QLabel('Em uso', objectName='programInfo'); mark.setStyleSheet('color: #57cff4; font-weight: 650;'); line.addWidget(mark)
        for title, kind, command in actions:
            if used and title == 'Usar': continue
            button = QPushButton(title, objectName=kind); button.setAccessibleName(f'{title}: {name}')
            if kind != 'link': button.setMinimumWidth(110)
            if kind == 'cardRemove': button.setStyleSheet('padding: 7px 14px;')
            button.clicked.connect(lambda _checked=False, command=command: self.act(*command))
            line.addWidget(button); self.controls.append(button)
        self.engines.addLayout(line)

    def choices(self, place):
        """What can be chosen for a program, in plain words, with the choice it has now."""
        items = [('Onde deixei por último' if self.state['remember'] else 'Onde o KDE escolher', ('', 'livre'))]
        current = 0
        for output in sorted(self.state['outputs'], key=lambda item: item['rect']['x']):
            name, screen = output['name'], monitor_model(output['name']) or output['name']
            up = output['rect']['height'] > output['rect']['width']
            if self.state['manager']:  # The side is up to the extension.
                items.append((screen, (name, 'tela')))
                if place and place['output'] == name: current = len(items) - 1
                continue
            for kind, text in (('tela', 'encaixe automático' if name in self.state['auto'] else 'qualquer posição'),
                               ('esquerda', 'metade de cima' if up else 'metade esquerda'),
                               ('direita', 'metade de baixo' if up else 'metade direita'), ('maximizado', 'maximizado')):
                items.append((f'{screen}, {text}', (name, kind)))
                if place and place['output'] == name and kind == place_kind(place, up): current = len(items) - 1
        if place and not current:
            screen = monitor_model(place['output']) or place['output']
            connected = any(item['name'] == place['output'] for item in self.state['outputs'])
            items.append((f'{screen}, ' + ('posição guardada' if connected else 'desligado agora'), None)); current = len(items) - 1
        return items, current

    def add_row(self, app, place):
        line = QHBoxLayout(); line.setSpacing(10)
        icon = QLabel(); icon.setPixmap(application_icon({'icon': app['icon'], 'id': app['key']}).pixmap(26, 26))
        icon.setFixedWidth(30); line.addWidget(icon)
        text = QVBoxLayout(); text.setSpacing(1)
        text.addWidget(ElidedLabel(app['name'], objectName='programTitle'))
        leaking = app.get('leak')
        status = ('Fechado agora' if app.get('closed') else f'Passando {leaking} px para a outra tela' if leaking else
                  'Aberto em ' + (monitor_model(app['output']) or app['output']))
        info = ElidedLabel(status, objectName='programInfo')
        if leaking: info.setStyleSheet('color: #ffb454;')
        text.addWidget(info); line.addLayout(text, 1)
        if leaking:
            fix = QPushButton('Corrigir', objectName='link'); fix.setAccessibleName('Corrigir: ' + app['name'])
            fix.clicked.connect(lambda: self.act('--guardar', app['key']))
            line.addWidget(fix); self.controls.append(fix)
        choice = PlaceChoice(); choice.setAccessibleName('Onde abre: ' + app['name']); choice.setFixedWidth(270)
        items, current = self.choices(place)
        if self.state['auto'] and not self.state['manager']:
            items.append(('Sempre solto, sem encaixar', ('', 'solto')))
            if app['key'] in self.state['loose']: current = len(items) - 1
        for label, data in items: choice.addItem(label, data)
        choice.setCurrentIndex(current)
        choice.activated.connect(lambda index: self.act('--lugar', app['key'], *items[index][1]) if index != current else None)
        line.addWidget(choice); self.controls.append(choice)
        self.rows.addLayout(line)


def place_kind(place, up=False):
    if place.get('full'): return None
    if place.get('max'): return 'maximizado'
    if place.get('fill'): return 'tela'
    halves = {'esquerda': [0, 0, 1, .5] if up else [0, 0, .5, 1], 'direita': [0, .5, 1, .5] if up else [.5, 0, .5, 1]}
    return next((kind for kind, zone in halves.items() if place.get('zone') == zone), None)


class ToolTile(QPushButton):
    """A tool with its name and, when there is room, what it does."""
    def __init__(self, title, icon, description, slot):
        super().__init__(title, objectName='toolTile')
        self.glyph = option_icon(icon)
        self.description = description
        self.setAccessibleDescription(description)
        self.setToolTip(description)
        self.setMinimumWidth(150)
        self.setFixedHeight(66)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.state = None
        self.message = ''
        self.percent = None
        self.motion = frame_timer(self, lambda: self.update(0, self.height() - 8, self.width(), 6))
        self.cancel = QPushButton(option_icon('window-close'), '', self, objectName='tileCancel')
        self.cancel.setFixedSize(28, 28)
        self.cancel.setToolTip('Cancelar')
        self.cancel.setAccessibleName('Cancelar ' + title)
        self.cancel.hide()
        # While it works, the tool itself leads to its details.
        self.follow = lambda: None
        self.clicked.connect(lambda _checked=False: self.follow() if self.state == 'running' else slot())

    def set_state(self, state, message='', percent=None):
        """Show the progress and the result in the place that was clicked."""
        self.state, self.message, self.percent = state, message, percent
        if state == 'running':
            if not self.motion.isActive(): self.motion.start()
        else:
            self.motion.stop()
            self.cancel.hide()
        self.setAccessibleDescription(message or self.description)
        self.setToolTip('Clique para acompanhar' if state == 'running' else message or self.description)
        self.update()

    def show_open(self, opened):
        """The tool whose panel is on screen stays lit."""
        if bool(self.property('open')) == opened: return
        self.setProperty('open', opened)
        self.style().unpolish(self); self.style().polish(self)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.cancel.move(self.width() - 38, (self.height() - 28) // 2)

    def sizeHint(self):
        return QSize(230, 66)

    def paintEvent(self, _event):
        painter = QStylePainter(self)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ''
        painter.drawControl(QStyle.CE_PushButton, option)
        mode = QIcon.Normal if self.isEnabled() else QIcon.Disabled
        glyph = state_icon(self.state) if self.state in ('done', 'failed') else self.glyph
        glyph.paint(painter, QRect(14, (self.height() - 24) // 2, 24, 24), Qt.AlignCenter, mode)
        text = self.message or self.description
        area = self.rect().adjusted(50, 6, -44 if self.cancel.isVisible() else -10, -6)
        title = QFont(self.font())
        title.setPixelSize(14)
        title.setWeight(QFont.DemiBold)
        small = QFont(self.font())
        small.setPixelSize(12)
        flags = int(Qt.TextWordWrap | Qt.AlignLeft)
        needed = QFontMetrics(title).boundingRect(area, flags, self.text())
        if self.message:
            # The progress matters more than a second line of the name.
            needed.setHeight(QFontMetrics(title).height())
            text = QFontMetrics(small).elidedText(text, Qt.ElideRight, area.width() * 2 - 24)
        detail = QFontMetrics(small).boundingRect(area, flags, text)
        gap = 1
        # In a narrow column the name matters more than the explanation, which stays in the tooltip.
        described = needed.height() + gap + detail.height() <= area.height() + 2
        height = needed.height() + (gap + detail.height() if described else 0)
        top = (self.height() - height) // 2
        painter.setFont(title)
        painter.setPen(self.palette().color(QPalette.Active if self.isEnabled() else QPalette.Disabled,
                                            QPalette.ButtonText))
        name = QFontMetrics(title).elidedText(self.text(), Qt.ElideRight, area.width()) if self.message else self.text()
        painter.drawText(QRect(area.left(), top, area.width(), needed.height()), flags, name)
        if described:
            painter.setFont(small)
            painter.setPen(QColor(STATE_COLORS.get(self.state) or self.palette().color(QPalette.PlaceholderText)))
            painter.drawText(QRect(area.left(), top + needed.height() + gap, area.width(), detail.height() + 2),
                             flags, text)
        if self.state == 'running':
            draw_progress(painter, QRectF(14, self.height() - 6, self.width() - 28, 3), self.percent)


class Spotlight(QWidget):
    """Lights up what was searched for a moment, so the eye finds it on the page."""
    SECONDS = 2.2

    def __init__(self, target):
        super().__init__(target)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setGeometry(target.rect())
        self.started = time.monotonic()
        self.motion = frame_timer(self, self.advance)
        self.motion.start()
        self.show(); self.raise_()

    def advance(self):
        if time.monotonic() - self.started >= self.SECONDS:
            self.motion.stop(); self.hide(); self.deleteLater()
        else:
            self.setGeometry(self.parentWidget().rect())
            self.update()

    def paintEvent(self, _event):
        moment = min(1, (time.monotonic() - self.started) / self.SECONDS)
        strength = min(1, moment * 8, (1 - moment) * 3)
        color = QColor('#57cff4')
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color.setAlphaF(strength)
        painter.setPen(QPen(color, 2))
        color.setAlphaF(strength * .13)
        painter.setBrush(color)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)


class Finding:
    """One thing of the Central that the search can take the person to."""
    def __init__(self, title, place, icon, open_it, words='', actions=False):
        self.title, self.place, self.icon, self.open, self.actions = title, place, icon, open_it, actions
        self.title_words = re.findall(r'\w+', plain(title))
        self.words = self.title_words + re.findall(r'\w+', plain(f'{place} {words}'))

    def rank(self, asked):
        """Smaller is better; None when it is not what was asked."""
        asked = [word for word in asked if word not in SEARCH_FILLERS] or asked
        if self.actions:
            # "instalar steam" and "abrir discord" look for the program.
            asked = [word for word in asked if word not in SEARCH_ACTIONS] or asked
        title = ' '.join(self.title_words)
        if not all(any(known.startswith(word) for known in self.words) or len(word) > 2 and word in title for word in asked):
            return None
        if title.startswith(' '.join(asked)): return 0
        return 1 + sum(not any(known.startswith(word) for known in self.title_words) for word in asked) / len(asked)

    def resembles(self, asked):
        """How close a mistyped name is, from 0 to 1."""
        asked = [word for word in asked if word not in SEARCH_FILLERS] or asked
        return min(max(difflib.SequenceMatcher(None, word, known).ratio() for known in self.title_words) for word in asked)


SEARCH_FILLERS = {'a', 'o', 'as', 'os', 'ao', 'de', 'da', 'do', 'das', 'dos', 'e', 'em', 'na', 'no', 'um', 'uma',
                  'para', 'pra', 'com', 'como', 'meu', 'minha', 'quero'}
SEARCH_ACTIONS = {'abrir', 'atualizar', 'baixar', 'configurar', 'desinstalar', 'instalar', 'programa', 'remover'}
# What a person may call each tool, besides its name and description.
SEARCH_WORDS = {
    'Atualizar sistema': 'atualizacao update upgrade distro bazzite fedora arch versao',
    'Pausar Central Callas OS': 'pausar atualizacoes parar adiar silenciar aviso notificacao som barulho dias calendario retomar central',
    'Limpeza segura': 'limpar cache lixo temporarios memoria espaco',
    'Diagnóstico': 'erro problema relatorio informacoes logs tpm secure boot placa',
    'Espaço, backups e VMs': 'diagnostico copias maquinas virtuais iso boxes relatorio disco cheio',
    'Pacotes órfãos': 'diagnostico sobra dependencias limpar remover',
    'Reparar Callas OS': 'diagnostico conserto erro problema arquivos faltando',
    'Kernel Linux': 'nucleo cachyos lts zen anticheat eac fortnite secure boot tpm',
    'Driver de vídeo': 'nvidia amd intel arc radeon geforce mesa vulkan placa gpu',
    'Atualizar programas': 'atualizacao aplicativos flatpak flatpaks flathub todos versao nova',
    'Desinstalar aplicativos': 'remover apagar excluir programas',
    'Diagnóstico de jogo': 'jogos travou fechou logs steam proton registros',
    'Monitores e janelas': 'telas monitor display posicao',
    'Armazenamento': 'discos hd ssd nvme montar particao espaco',
}


class CentralSearch(QLineEdit):
    """Search in the whole Central. The results open under the field, over the page."""
    LIMIT = 7

    def __init__(self, owner):
        super().__init__(objectName='centralSearch')
        self.owner = owner
        self.found = []
        self.rows = []
        self.current = 0
        self.setPlaceholderText('Pesquisar na Central')
        self.setAccessibleName('Pesquisar na Central')
        self.setToolTip('Ferramentas, programas, temas e opções (Ctrl+F)')
        self.addAction(option_icon('edit-find'), QLineEdit.LeadingPosition)
        self.erase = self.addAction(option_icon('window-close'), QLineEdit.TrailingPosition)
        self.erase.setToolTip('Limpar pesquisa'); self.erase.setVisible(False)
        self.erase.triggered.connect(self.clear)
        self.results = QFrame(owner.frame, objectName='searchResults')
        self.results.hide()
        self.list = QVBoxLayout(self.results)
        self.list.setContentsMargins(6, 6, 6, 6); self.list.setSpacing(2)
        self.textChanged.connect(self.search)

    def search(self, *_):
        asked = re.findall(r'\w+', plain(self.text()))
        self.erase.setVisible(bool(self.text()))
        self.found, self.current = [], 0
        if asked:
            findings = self.owner.findings()
            ranked = [(rank, plain(finding.title) != ' '.join(asked), index) for index, finding in enumerate(findings)
                      if (rank := finding.rank(asked)) is not None]
            if not ranked:
                ranked = [(-close, False, index) for index, finding in enumerate(findings)
                          if (close := finding.resembles(asked)) >= .75]
            self.found = [findings[index] for _rank, _other, index in sorted(ranked)[:self.LIMIT]]
        self.show_results(bool(asked))

    def show_results(self, visible=True):
        clear_layout(self.list)
        self.rows = []
        if not visible or not self.hasFocus():
            self.results.hide()
            return
        for index, finding in enumerate(self.found):
            row = QPushButton(objectName='searchResult')
            row.setFocusPolicy(Qt.NoFocus)
            row.setFixedHeight(50)
            row.setCursor(Qt.PointingHandCursor)
            row.setAccessibleName(f'{finding.title}, {finding.place}')
            line = QHBoxLayout(row); line.setContentsMargins(10, 4, 10, 4); line.setSpacing(12)
            glyph = QLabel(); glyph.setFixedSize(24, 24)
            icon = option_icon(finding.icon) if isinstance(finding.icon, str) else finding.icon()
            glyph.setPixmap(icon.pixmap(24, 24))
            line.addWidget(glyph)
            words = QVBoxLayout(); words.setSpacing(0)
            words.addWidget(ElidedLabel(finding.title, objectName='searchTitle'))
            words.addWidget(ElidedLabel(finding.place, objectName='searchPlace'))
            line.addLayout(words, 1)
            for label in row.findChildren(QLabel): label.setAttribute(Qt.WA_TransparentForMouseEvents)
            row.clicked.connect(lambda _checked=False, position=index: self.choose(position))
            row.installEventFilter(self)
            self.list.addWidget(row)
            self.rows.append(row)
        if not self.found:
            text = ('Ainda lendo a lista de programas…' if self.owner.programs_loading() else
                    f'Nada encontrado para “{self.text().strip()}”.')
            empty = QLabel(text, objectName='searchEmpty')
            empty.setTextFormat(Qt.PlainText); empty.setWordWrap(True)
            self.list.addWidget(empty)
        self.mark(self.current)
        self.place()
        self.results.show(); self.results.raise_()

    def place(self):
        frame = self.owner.frame
        corner = self.mapTo(frame, self.rect().bottomLeft())
        width = min(max(self.width(), 340), frame.width() - 24)
        margins = self.list.contentsMargins()
        height = margins.top() + margins.bottom() + (len(self.rows) * 52 - 2 if self.rows else 64)
        top = corner.y() + 7
        if top + height > frame.height() - 8:  # With the field low on the screen, the results open over it.
            top = max(8, corner.y() - self.height() - 7 - height)
        self.results.setGeometry(min(corner.x(), frame.width() - width - 12), top, width, height)

    def mark(self, position):
        self.current = position
        for index, row in enumerate(self.rows):
            row.setProperty('current', index == position)
            row.style().unpolish(row); row.style().polish(row)

    def choose(self, position):
        if not 0 <= position < len(self.found): return
        finding = self.found[position]
        self.clear(); self.clearFocus()
        # After this click ends, because the row that was clicked is closed.
        QTimer.singleShot(0, self.owner, finding.open)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Enter and watched in self.rows: self.mark(self.rows.index(watched))
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            if self.text(): self.clear()
            else: self.clearFocus()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.choose(self.current)
        elif event.key() in (Qt.Key_Down, Qt.Key_Up):
            if self.rows: self.mark((self.current + (1 if event.key() == Qt.Key_Down else -1)) % len(self.rows))
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if self.text(): self.search()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if event.reason() != Qt.PopupFocusReason: self.results.hide()


class Switch(QCheckBox):
    """On and off, drawn as a switch."""
    def __init__(self, name):
        super().__init__()
        self.setAccessibleName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(46, 26)

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        focused = self.hasFocus() or self.underMouse()
        painter.setPen(QPen(QColor('#91e3ff' if focused else '#57cff4' if on else '#667482'), 1.2))
        painter.setBrush(QColor('#57cff4' if on else '#171d24'))
        track = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#031419' if on else '#aeb8c2'))
        painter.drawEllipse(QPointF(track.right() - 12 if on else track.left() + 12, track.center().y()), 8, 8)


class GamesPage(CardsPanel):
    """What to do when a game crashes, and the icons of the Steam shortcuts."""
    fill = True

    def __init__(self, parent=None):
        super().__init__('Diagnóstico de jogo', parent, 'Para quando um jogo dá problema.')
        self.changing = False
        def section(title, text):
            card, _tag = self.add_card(title)
            card.addWidget(words(text))
            row = QHBoxLayout(); row.setSpacing(10); card.addLayout(row)
            return card, row

        self.games = self.collect = None
        if not PORTABLE:
            card, row = section('Um jogo travou ou fechou sozinho',
                                 'Escolha o jogo. A Central junta em um arquivo o que o sistema registrou nos últimos 10 minutos. '
                                 'Leva poucos segundos e não muda nada no computador.')
            self.games = QComboBox(); self.games.setFixedWidth(280)
            self.games.setAccessibleName('Jogo')
            self.games.addItem('Jogo aberto agora ou de outra loja', '0')
            self.collect = QPushButton('Juntar registros', objectName='install')
            self.collect.clicked.connect(self.start_collection)
            row.addWidget(self.games); row.addWidget(self.collect); row.addStretch()
            card.addStretch()
        card, row = section('Ícones dos jogos da Steam',
                            'Atalhos com o símbolo da Steam voltam a ter o ícone de cada jogo, na área de trabalho e no menu. '
                            'A Central já faz isso sozinha; use o botão se algum continuar errado.')
        self.fix = QPushButton('Corrigir ícones', objectName='install')
        self.fix.clicked.connect(self.fix_icons)
        row.addWidget(self.fix); row.addStretch()
        self.result = QLabel(objectName='reading'); self.result.setTextFormat(Qt.PlainText)
        self.result.setWordWrap(True); self.result.hide()
        card.addWidget(self.result)
        card.addStretch()
        self.arrange()
        self.content.addStretch(1)
        self.controls = [button for button in (self.collect, self.fix) if button is not None]
        for button in self.controls: button.setStyleSheet('padding: 10px 13px;')
        if self.games is not None: QTimer.singleShot(0, self, self.load_games)

    def load_games(self):
        def loaded(output):
            for game in json.loads(output): self.games.addItem(game['name'], game['id'])
            # The last one played comes first: it is almost always the one with the problem.
            if self.games.count() > 1: self.games.setCurrentIndex(1)
        self.run((GAME_ICONS_HELPER, '--jogos'), loaded)

    def start_collection(self):
        self.controller.start('games:' + self.games.currentData())

    def fix_icons(self):
        self.result.hide()
        def finished(): self.changing = False
        def done(output):
            finished()
            self.result.setText(output.strip()); self.result.show()
        self.changing = True
        self.run((GAME_ICONS_HELPER, '--relatorio'), done, failed=finished)
        if self.worker is not None: self.feedback.setText('Procurando o ícone de cada jogo…')


class SettingsPage(HelperPage):
    """What the Central does by itself. Each choice is saved at the click."""
    def __init__(self, parent=None):
        super().__init__('Configurações', parent, icon='configure', description='Como a Central funciona neste computador.')
        self.tray = load_tray()
        self.content.addWidget(QLabel('Temas', objectName='groupTitle'))
        card = panel_layout(self.content)
        row = QHBoxLayout(); row.setSpacing(12); card.addLayout(row)
        self.looks, group = {}, QButtonGroup(self)
        for name, title in (*((name, title) for name, (title, _text) in LOOKS.items()), (RANDOM_LOOK, 'Aleatório')):
            choice = self.looks[name] = LookChoice(name, title)
            choice.clicked.connect(lambda _checked=False, name=name: self.choose_look(name))
            group.addButton(choice); row.addWidget(choice, 1)
        self.look_text = QLabel('', objectName='programText'); self.look_text.setWordWrap(True)
        card.addWidget(self.look_text)
        saved = saved_choices().get('central_look')
        self.show_look(saved if saved in self.looks else next(iter(LOOKS)))
        self.content.addWidget(QLabel('Segundo plano', objectName='groupTitle'))
        card = panel_layout(self.content)
        self.background = self.option(
            card, 'Continuar em segundo plano',
            'Ao fechar a janela, o escudo da Central fica ao lado do relógio e avisa quando sair versão nova. '
            'A janela sai da memória; fica só o ícone, que usa poucos MB.')
        line = QFrame(objectName='updateDivider'); line.setFixedHeight(1); card.addWidget(line)
        self.startup = self.option(
            card, 'Iniciar junto com o sistema',
            'Ao ligar o computador, o ícone já aparece ao lado do relógio, sem abrir a janela.')
        line = QFrame(objectName='updateDivider'); line.setFixedHeight(1); card.addWidget(line)
        self.automatic = self.option(
            card, 'Atualizar a Central automaticamente',
            'Baixa e instala sozinha cada versão nova e avisa quando terminar. Com a janela fechada, '
            'precisa do segundo plano ligado. O sistema e os programas continuam como estão.')
        self.idle = {}
        if EXTRAS_HELPER.is_file():
            self.content.addWidget(QLabel('Quando você não está usando', objectName='groupTitle'))
            card = panel_layout(self.content)
            for key, title, text in (
                    ('bloqueio', 'Bloquear a tela sozinha', 'Pede a senha depois de um tempo sem uso e ao voltar da suspensão. '
                     'Meta+L continua bloqueando na hora.'),
                    ('tela', 'Desligar a tela sozinha', 'Escurece e apaga os monitores depois de um tempo sem uso.'),
                    ('suspender', 'Suspender sozinho', 'O computador dorme depois de um tempo sem uso.')):
                if self.idle:
                    line = QFrame(objectName='updateDivider'); line.setFixedHeight(1); card.addWidget(line)
                switch = self.idle[key] = self.option(card, title, text)
                switch.clicked.connect(lambda on, key=key: self.run((EXTRAS_HELPER, '--descanso', key, 'sim' if on else 'nao'), self.show_idle))
                self.controls.append(switch)
            QTimer.singleShot(0, self, lambda: self.run((EXTRAS_HELPER, '--descanso'), self.show_idle))
        self.content.addStretch()
        self.background.clicked.connect(lambda on: self.save('set_background', on))
        self.startup.clicked.connect(lambda on: self.save('set_start_with_system', on))
        self.automatic.clicked.connect(lambda on: self.save('set_automatic', on))
        for switch in (self.background, self.startup, self.automatic):
            switch.setEnabled(self.tray is not None)
        self.show_choices()

    def show_look(self, name):
        self.looks[name].setChecked(True)
        self.look_text.setText(LOOKS[name][1] if name in LOOKS else
                               'Cada vez que você fecha e abre a Central, ela já aparece com o outro tema. Vale também '
                               'para quando ela fica ao lado do relógio e para quando você liga o computador.')

    def choose_look(self, name):
        save_choice('central_look', name)
        controller = getattr(self, 'controller', None)
        if controller is not None:
            if name in LOOKS: controller.cover.show_look(name)
            # What is on the screen now is the one that the next opening leaves out.
            save_choice('central_look_last', controller.cover.look)
        self.show_look(name)

    @staticmethod
    def option(layout, title, text):
        row = QHBoxLayout(); row.setContentsMargins(0, 4, 0, 4); row.setSpacing(18)
        words = QVBoxLayout(); words.setSpacing(3)
        words.addWidget(QLabel(title, objectName='programTitle'))
        hint = QLabel(text, objectName='programText'); hint.setWordWrap(True)
        words.addWidget(hint)
        row.addLayout(words, 1)
        switch = Switch(title); switch.setToolTip(title)
        row.addWidget(switch, alignment=Qt.AlignVCenter)
        layout.addLayout(row)
        return switch

    def show_idle(self, output):
        for key, on in json.loads(output).items(): self.idle[key].setChecked(on)

    def show_choices(self):
        if self.tray is not None:
            self.background.setChecked(self.tray.background())
            self.startup.setChecked(self.tray.starts_with_system())
            self.automatic.setChecked(self.tray.automatic())

    def save(self, choice, on):
        try:
            getattr(self.tray, choice)(on)
        except OSError as error:
            self.feedback.setText(f'Não foi possível salvar: {error.strerror or error}')
        else:
            self.feedback.setText('')
            if self.tray.background():
                start_tray(self.tray)
            else:
                self.tray.stop()
            begin = getattr(self.window(), 'begin_automatic', None)
            if choice == 'set_automatic' and on and begin: begin()
        self.show_choices()


class QrCode(QWidget):
    """The drawing that the camera of the phone reads: rows of 0 and 1."""
    def __init__(self, rows, name):
        super().__init__()
        self.rows = rows
        self.setAccessibleName(name)
        self.setFixedSize(186, 186)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen); painter.setBrush(QColor('#ffffff'))
        painter.drawRoundedRect(self.rect(), 8, 8)
        painter.setRenderHint(QPainter.Antialiasing, False)
        ratio = self.devicePixelRatioF()
        # Whole pixels of the screen, with the white margin that the camera needs.
        dot = max(1, int(self.width() * ratio / (len(self.rows) + 6))) / ratio
        start = (self.width() - dot * len(self.rows)) / 2
        painter.setBrush(QColor('#05080d'))
        for y, row in enumerate(self.rows):
            for x, value in enumerate(row):
                if value == '1': painter.drawRect(QRectF(start + x * dot, start + y * dot, dot, dot))


class RemotePage(CardsPanel):
    """Callas OS on the phone: see the screen, use the mouse, and turn the computer on and off from anywhere."""
    fill = True

    def __init__(self, parent=None):
        super().__init__('Celular', parent, 'Veja e controle este computador pelo celular, de qualquer rede.')
        self.changing = False
        self.top = self.feedback
        self.state, self.code, self.watcher = {}, None, None
        self.content.removeItem(self.grid)
        self.facts = FactRow('Controle', 'Conexão', 'Celular agora', 'Ligar pela rede')
        self.content.addWidget(self.facts)
        card, box, _head = note_card()
        card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.content.addWidget(card)
        self.power = SettingsPage.option(box, 'Controlar pelo celular',
                                         'Tela, mouse, teclado, desligar e reiniciar, no Wi-Fi ou no 4G. '
                                         'Só entra o celular que você parear, e a conexão é criptografada de ponta a ponta.')
        self.power.clicked.connect(self.turn)
        self.status = words(); box.addWidget(self.status)
        self.top = self.feedback = self.answer_place(box)

        # The rest exists only while the control is on.
        self.active = QWidget(); self.grid = QGridLayout(self.active)
        self.grid.setContentsMargins(0, 0, 0, 0); self.grid.setSpacing(10)
        self.content.addWidget(self.active)

        def step(title, text):
            box, _tag = self.add_card(title); box.addWidget(words(text))
            place = QVBoxLayout(); place.setSpacing(9); box.addLayout(place); box.addStretch()
            return place
        self.download = step('1. Instale pelo QR Code', 'Aponte a câmera do celular. O Android vai pedir para permitir a instalação: é uma vez só.')
        cable = step('1. Ou instale pelo cabo USB', 'A Central baixa o aplicativo e instala no celular, sem os avisos do Android sobre baixar de fora da loja. Se ele já estiver lá, é atualizado e continua pareado.')
        for number, text in enumerate((
                'No celular: Configurações, Sobre o telefone, Informações do software. Toque 7 vezes em Número de compilação. Isso ativa o modo desenvolvedor.',
                'Volte às Configurações, abra Opções do desenvolvedor, no fim da lista, e ligue Depuração USB.',
                'Espete o cabo e clique no botão abaixo. Se o celular perguntar pela depuração USB, toque em Permitir.',
                'Quando terminar, desligue a Depuração USB.'), 1):
            cable.addWidget(words(f'{number}. {text}'))
        cable.addWidget(words('A opção está apagada ou o celular recusou? Em Segurança e privacidade, desligue o Bloqueador automático e ligue de novo no fim.'))
        self.cable_button = QPushButton('Instalar no celular', objectName='install'); self.cable_button.clicked.connect(self.install_by_cable)
        self.cable_button.setStyleSheet('padding: 10px 13px;')
        cable.addWidget(self.cable_button, alignment=Qt.AlignLeft)
        self.cable_status = self.answer_place(cable)
        self.pairing = step('2. Pareie o celular', 'Abra o Callas OS no celular e toque em Ler o código do computador.')
        self.pair_button = QPushButton('Parear celular', objectName='install'); self.pair_button.clicked.connect(self.show_code)
        self.pair_button.setStyleSheet('padding: 10px 13px;')
        self.code_place = QVBoxLayout(); self.pairing.addLayout(self.code_place)
        self.pairing.addWidget(self.pair_button, alignment=Qt.AlignLeft)
        self.pair_status = self.answer_place(self.pairing)

        phones, _tag = self.add_card('Celulares pareados')
        self.phones = QVBoxLayout(); self.phones.setSpacing(8); phones.addLayout(self.phones); self.phones_status = self.answer_place(phones); phones.addStretch()

        card, box, _head = note_card(); self.cards.append(card)
        self.wake = SettingsPage.option(box, 'Ligar pelo cabo de rede',
                                        'A Central deixa a placa de rede esperando o sinal com o computador desligado'
                                        + (' e confere de novo a cada vez que ele liga. ' if not PORTABLE else '. ') +
                                        'Só a BIOS é com você: Wake on LAN ligado (nas placas ASUS, Power On By PCI-E) e ErP desligado.')
        self.wake.clicked.connect(lambda _on: self.speak_at(self.test_status))
        self.wake.clicked.connect(lambda on: self.run((REMOTE_HELPER, '--acordar', self.state['placa'], 'sim' if on else 'nao'),
                                                      lambda _output: self.refresh(), failed=lambda: self.wake.setChecked(not on)))
        self.wake_status = words(); box.addWidget(self.wake_status)
        row = QHBoxLayout(); row.setSpacing(8); box.addLayout(row)
        row.addWidget(QLabel('Endereço MAC', objectName='factName'))
        self.mac = QLabel(objectName='programTitle'); self.mac.setTextInteractionFlags(Qt.TextSelectableByMouse); row.addWidget(self.mac)
        self.copy = QPushButton('Copiar', objectName='link'); self.copy.clicked.connect(lambda: self.to_clipboard(self.state['mac'], 'Endereço copiado.', self.test_status))
        row.addWidget(self.copy); row.addStretch()
        self.test = QPushButton('Testar o sinal', objectName='open'); self.test.clicked.connect(self.hear)
        self.test.setStyleSheet('padding: 8px 14px;')
        self.test.setToolTip('Confere se o sinal da Alexa chega, sem desligar o computador')
        box.addWidget(self.test, alignment=Qt.AlignLeft)
        self.test_status = self.answer_place(box)
        box.addStretch()

        card, _tag = self.add_card('Ligar de longe, com a Alexa')
        card.addWidget(words('No Wi-Fi de casa o aplicativo liga o computador sozinho. Na rua, quem manda o sinal é o seu Echo:'))
        for number, text in enumerate((
                'Abra o RemoteRelay, crie a conta grátis e cadastre o computador com o nome PC. O botão já copia o endereço MAC: é só colar lá.',
                'Ative a skill RemoteRelay e entre com essa mesma conta. No celular ela fica no aplicativo da Alexa, em Mais, Skills e jogos.',
                'Diga “Alexa, descobrir dispositivos”. Depois clique em Testar o sinal, nesta página, e diga “Alexa, ligar PC”.',
                'Para o botão do aplicativo Callas OS ligar o computador da rua: ative na Alexa a skill Voice Monkey (grátis) e crie um gatilho no site dela. '
                'Depois, na Alexa, crie uma rotina: quando esse gatilho tocar, ligar o PC.',
                'No Playground do site, escolha Routine Trigger, o token e o gatilho. Copie o endereço ou o comando que começa com curl, cole aqui e clique em Salvar. Esse endereço funciona como uma senha: não mostre a ninguém.'), 1):
            card.addWidget(words(f'{number}. {text}'))
            if number == 1:
                self.relay = self.site_button(card, 'Abrir o RemoteRelay', self.open_relay, 'install')
            elif number == 2:
                self.skill = self.site_button(card, 'Abrir a skill na Amazon', lambda place: self.open_site(self.SKILL_SITE, place))
            elif number == 4:
                self.trigger = self.site_button(card, 'Abrir a Voice Monkey', lambda place: self.open_site(self.TRIGGER_SITE, place))
            elif number == 5:
                self.playground = self.site_button(card, 'Abrir o Playground', lambda place: self.open_site(self.ADDRESS_SITE, place))
        row = QHBoxLayout(); row.setSpacing(8); card.addLayout(row)
        self.alexa = QLineEdit(); self.alexa.setAccessibleName('Endereço do gatilho da Alexa'); self.alexa.setEchoMode(QLineEdit.Password)
        self.alexa.setPlaceholderText('https://…  (endereço do gatilho)')
        self.alexa.returnPressed.connect(self.save_alexa)
        self.save = QPushButton('Salvar', objectName='open'); self.save.clicked.connect(self.save_alexa)
        row.addWidget(self.alexa, 1); row.addWidget(self.save)
        self.save_status = self.answer_place(card)
        self.arrange()
        self.content.addStretch()
        self.active.hide()
        self.controls = self.fixed = [self.power, self.pair_button, self.cable_button, self.wake, self.test, self.save]
        self.clock = QTimer(self); self.clock.setInterval(2000); self.clock.timeout.connect(self.look)
        QTimer.singleShot(0, self, self.refresh)

    def refresh_shown(self): self.speak_at(self.top); self.refresh()

    @staticmethod
    def answer_place(layout):
        label = Feedback(); label.setTextFormat(Qt.PlainText); label.setWordWrap(True); layout.addWidget(label)
        return label

    def speak_at(self, place):
        """Each answer appears beside what was clicked: the top of the page may be out of sight, and a line there moves the rest."""
        if self.worker is not None: return
        if self.feedback not in (place, self.test_status, self.cable_status): self.feedback.clear()
        self.feedback = place

    def run(self, command, callback, **options):
        if self.worker is not None: return
        self.changing = command[1] not in ('--estado', '--aplicativo', '--ouvir-sinal')
        before = self.feedback.text()
        super().run(command, callback, **options)
        if self.worker is not None and command[1] in ('--estado', '--aplicativo'): self.feedback.setText(before)  # nobody asked for it

    def refresh(self, message=''):
        def loaded(output):
            self.show_state(json.loads(output)); self.feedback.setText(message)
        self.run((REMOTE_HELPER, '--estado'), loaded)

    def turn(self, on):
        self.speak_at(self.top)
        def done(output):
            if on and not PORTABLE and self.state.get('cabo') and not self.state.get('liga'):
                # On Callas OS nothing asks for a password; a card that refuses does not undo the rest.
                self.run((REMOTE_HELPER, '--acordar', self.state['placa'], 'sim'), lambda _output: self.refresh(output.strip()),
                         failed=lambda: QTimer.singleShot(0, self, lambda: self.refresh(output.strip())))
            else:
                self.refresh(output.strip())
        self.run((REMOTE_HELPER, '--ativar' if on else '--desativar'), done, failed=lambda: self.power.setChecked(not on))
        if self.worker is not None and on: self.feedback.setText('Baixando a conexão segura, cerca de 7 MB…')

    def show_state(self, state):
        known = [phone['id'] for phone in self.state.get('celulares', ())]
        self.state = state
        self.power.setChecked(state['ativo']); self.active.setVisible(state['ativo'])
        self.facts.show_facts(Controle='Ligado' if state['ativo'] else 'Desligado',
                              Conexão='—' if not state['ativo'] else 'Pronta' if state['rede'] else 'Conectando…' if state['funcionando'] else 'Parada',
                              Celular_agora=next((phone['nome'] for phone in state['celulares'] if phone['conectado']), 'Nenhum conectado'),
                              Ligar_pela_rede='Ligado' if state['liga'] else 'Desligado' if state['cabo'] else 'Sem cabo de rede')
        self.status.setVisible(state['ativo'])
        self.status.setText('Pronto. Funciona também na tela de entrada, antes de alguém digitar a senha.' if state['rede'] else
                            'Conectando à internet…' if state['funcionando'] else 'O controle está parado. Desligue e ligue a opção de novo.')
        if state['ativo'] and not self.download.count(): self.show_download()
        if self.code is not None and [phone['id'] for phone in state['celulares']] != known:
            self.close_code(); self.speak_at(self.pair_status); self.pair_status.setText('Celular pareado.')
        clear_layout(self.phones)
        removers = []
        for phone in state['celulares']:
            row = QHBoxLayout(); row.setSpacing(10); self.phones.addLayout(row)
            text = QVBoxLayout(); text.setSpacing(1); row.addLayout(text, 1)
            text.addWidget(words(phone['nome'], 'programTitle'))
            text.addWidget(words('Conectado agora' if phone['conectado'] else
                                 'Pareado em ' + QDateTime.fromSecsSinceEpoch(phone['desde']).toString('dd/MM/yyyy')))
            remove = QPushButton('Remover', objectName='link')
            remove.setToolTip('Este celular deixa de alcançar o computador')
            remove.clicked.connect(lambda _checked=False, phone=phone: self.controller.confirm_action(
                'Remover celular', f'{phone["nome"]} deixa de alcançar este computador. Para voltar, é só parear de novo.',
                lambda: self.forget(phone['id']), 'Remover'))
            row.addWidget(remove); removers.append(remove)
        if not state['celulares']: self.phones.addWidget(words('Nenhum ainda.'))
        self.controls = [*self.fixed, *removers]
        self.wake.setChecked(state['liga']); self.wake.setEnabled(state['cabo'])
        self.test.setEnabled(state['cabo'])
        self.wake_status.setText('O computador está no Wi-Fi. Para ligar à distância, ele precisa do cabo de rede.' if not state['cabo'] else
                                 'Desligado. O computador não acorda pela rede.' if not state['liga'] else
                                 'Configurado, mas a placa ainda não está esperando. Desligue e ligue esta opção.' if state.get('escuta') is False else
                                 'Tudo pronto no Linux: a placa está esperando o sinal.')
        self.mac.setText(state['mac'] or 'não encontrado'); self.copy.setEnabled(bool(state['mac']))
        if not self.alexa.hasFocus(): self.alexa.setText(state['alexa'])
        if state['ativo'] and (self.code is not None or not state['rede']): self.clock.start()
        else: self.clock.stop()

    def forget(self, phone):
        self.speak_at(self.phones_status)
        self.run((REMOTE_HELPER, '--esquecer', phone), lambda _output: self.refresh())

    def show_download(self):
        def loaded(output):
            facts = json.loads(output)
            self.download.addWidget(QrCode(facts['desenho'], 'Código para baixar o aplicativo'))
            link = QPushButton('Copiar o link', objectName='link')
            self.download.addWidget(link, alignment=Qt.AlignLeft)
            place = self.answer_place(self.download)
            link.clicked.connect(lambda: self.to_clipboard(facts['endereco'], 'Link copiado.', place))
        QTimer.singleShot(0, self, lambda: self.run((REMOTE_HELPER, '--aplicativo'), loaded))

    def install_by_cable(self):
        """The answer stays beside the button: the top of the page may be out of sight."""
        def say(text): self.feedback.clear(); self.cable_status.setText(text)
        def done(output):
            phone = json.loads(output)['celular']
            say(f'Pronto, o Callas OS está no celular{f" ({phone})" if phone else ""}. Agora pareie, no passo 2, e desligue a Depuração USB.')
        if self.worker is not None: return
        self.speak_at(self.cable_status)
        self.run((REMOTE_HELPER, '--instalar-pelo-cabo'), done, failed=lambda: say(self.feedback.text()))
        if self.worker is not None: say('Instalando… Olhe o celular: se ele perguntar, toque em Permitir.')

    def show_code(self):
        def loaded(output):
            facts = json.loads(output)
            self.close_code()
            self.code = facts['codigo']
            self.code_place.addWidget(QrCode(facts['desenho'], 'Código para parear o celular'))
            row = QHBoxLayout(); self.code_place.addLayout(row)
            copy = QPushButton('Copiar o código', objectName='link')
            copy.clicked.connect(lambda: self.to_clipboard(self.code, 'Código copiado. Não mande para ninguém: ele dá acesso ao computador.', self.pair_status))
            row.addWidget(copy); row.addWidget(words('Vale 10 minutos e um celular.'), 1)
            self.pair_button.hide(); self.clock.start()
        self.speak_at(self.pair_status)
        self.run((REMOTE_HELPER, '--parear'), loaded)

    def close_code(self):
        self.code = None
        clear_layout(self.code_place); self.pair_button.show()

    def look(self):
        """While the code is on the screen, sees the phone arrive without the page blinking."""
        if self.worker is not None or self.watcher is not None or not self.isVisible(): return
        watcher = self.watcher = QProcess(self)
        def finish(*_facts):
            if self.watcher is not watcher: return
            self.watcher = None; watcher.deleteLater()
            try:
                state = json.loads(bytes(watcher.readAllStandardOutput()))
            except ValueError:
                return
            if self.code is not None and not state['pareando'] and len(state['celulares']) <= len(self.state['celulares']):
                self.close_code()  # Ten minutes passed.
            if self.worker is None and state != self.state or self.code is None: self.show_state(state)
        watcher.finished.connect(finish)
        watcher.errorOccurred.connect(lambda error: finish() if error == QProcess.FailedToStart else None)
        command = helper_command(REMOTE_HELPER, '--estado')
        watcher.start(command[0], command[1:])

    def hear(self):
        """Listens for a minute, with the computer on. The answer stays beside the button."""
        def say(text): self.feedback.clear(); self.test_status.setText(text)
        def done(output):
            heard = json.loads(output.strip().splitlines()[-1])
            sender = f' do aparelho {heard["de"]}' if heard.get('de') else ''
            if heard['chegou']:
                say(f'O sinal chegou{sender}. Falta só o teste com o computador desligado. Faça quando estiver perto dele: se não ligar, falta algo na BIOS.')
            elif heard.get('outro'):
                say(f'Chegou um sinal{sender}, mas para outro computador ({heard["outro"]}). Corrija o endereço MAC no cadastro: o deste é {self.state["mac"]}.')
            else:
                say('Nenhum sinal chegou em um minuto. Confira o endereço MAC no cadastro e se o Echo está na mesma rede deste computador.')
        if self.worker is not None: return
        self.speak_at(self.test_status)
        self.run((EXTRAS_HELPER, '--ouvir-sinal', self.state['placa']), done, failed=lambda: say(self.feedback.text()))
        if self.worker is not None: say('Ouvindo por um minuto… Diga agora: “Alexa, ligar PC”.')

    RELAY_SITE = 'https://getremoterelay.com/account?locale=pt'
    SKILL_SITE = 'https://www.amazon.com.br/s?k=RemoteRelay&i=alexa-skills'
    TRIGGER_SITE = 'https://app.voicemonkey.io/routines'
    ADDRESS_SITE = 'https://app.voicemonkey.io/playground'

    def site_button(self, card, text, action, look='open'):
        button = QPushButton(text, objectName=look)
        button.setStyleSheet('padding: 8px 14px;')
        row = QHBoxLayout(); row.setSpacing(10); card.addLayout(row); row.addWidget(button)
        place = self.answer_place(row); row.setStretchFactor(place, 1); row.addStretch()
        button.clicked.connect(lambda _checked=False: action(place))
        return button

    def open_site(self, address, place, message='Página aberta no navegador.'):
        place.setText(message if QDesktopServices.openUrl(QUrl(address)) else f'O navegador não abriu. O endereço é {address}')

    def open_relay(self, place):
        mac = self.state.get('mac', '')
        if mac: QApplication.clipboard().setText(mac)
        self.open_site(self.RELAY_SITE, place, 'Endereço MAC copiado. Cole no cadastro do computador.' if mac else 'Página aberta no navegador.')

    def save_alexa(self):
        address = self.alexa.text().strip()
        self.speak_at(self.save_status)
        self.run((REMOTE_HELPER, '--alexa', address),
                 lambda _output: self.refresh('Salvo. Para o celular receber, feche e abra o aplicativo Callas OS.' if address else 'Endereço apagado.'))
        if self.worker is not None: self.feedback.setText('Salvando…')

    def to_clipboard(self, text, message, place):
        QApplication.clipboard().setText(text); place.setText(message)


# How the first screen can look. Aleatório is not a look: it chooses one of the others at each opening.
LOOKS = {'asas': ('Asas', 'As áreas abrem como asas em volta do emblema.'),
         'colunas': ('Colunas', 'Emblema no topo e as áreas em duas colunas.')}
RANDOM_LOOK = 'aleatorio'


def opening_look():
    """The look of this opening. Closing the window ends the program, so each opening passes here once,
    before anything is on the screen, also when it comes from the icon beside the clock."""
    choices = saved_choices()
    chosen = choices.get('central_look')
    if chosen == RANDOM_LOOK:
        # The one from the last time stays out, so the change can always be seen.
        chosen = random.choice([name for name in LOOKS if name != choices.get('central_look_last')])
        save_choice('central_look_last', chosen)
    return chosen if chosen in LOOKS else next(iter(LOOKS))


def emblem():
    """The dragon of Callas OS; without its file, the icon of the program."""
    for path in (Path(__file__).resolve().with_name('callas-plasma-icon.png'),
                 Path('/usr/share/icons/hicolor/256x256/apps/callas-plasma-icon.png')):
        picture = QPixmap(str(path)) if path.is_file() else QPixmap()
        if not picture.isNull(): return picture
    return central_icon().pixmap(256, 256)


AREA_ICONS = {
    'Atualizar': '<path d="M12 15V4m-4.500 4.500L12 4l4.500 4.500"/><path d="M4 14v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
    'Programas': '<rect x="3.500" y="3.500" width="7" height="7" rx="2"/><rect x="13.500" y="3.500" width="7" height="7" rx="2"/><rect x="3.500" y="13.500" width="7" height="7" rx="2"/><path d="M17 13.500v7M13.500 17h7"/>',
    'Aparência': '<path d="M12 3a9 9 0 1 0 0 18h1a2 2 0 0 0 1-4 2 2 0 0 1 1-3h3a3 3 0 0 0 3-3 9 9 0 0 0-9-8z"/><path d="M7.500 11h.01M10.500 7.200h.01M15 7.500h.01"/>',
    'Kernel e Driver de vídeo': '<rect x="6" y="6" width="12" height="12" rx="2.500"/><path d="M12.700 8.700 10 12.300h4l-2.700 3.400M9.500 6V3m5 3V3m-5 18v-3m5 3v-3M6 9.500H3m3 5H3m18-5h-3m3 5h-3"/>',
    'Monitores e janelas': '<rect x="2.500" y="4" width="19" height="13" rx="2"/><path d="M12 4v13M8.500 20.500h7M12 17v3.500"/>',
    'Limpeza e manutenção': '<path d="M12 3l7.500 2.800v5.400c0 4.600-3 8-7.500 9.800-4.500-1.800-7.500-5.200-7.500-9.800V5.800z"/><path d="M8.500 12l2.500 2.500 4.500-5"/>',
}


def paint_emblem(painter, area, picture):
    """Reduced beforehand: drawn straight from the big picture, a small emblem gets jagged."""
    ratio = painter.device().devicePixelRatioF()
    side = max(1, round(area.width() * ratio))
    small = picture if side >= picture.width() else picture.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    painter.drawPixmap(area, small, QRectF(small.rect()))


GLOW = '#1487d8', '#6a3fe0'


def paint_glow(painter, area, middle, reach, strength=1, colors=GLOW):
    for side, name, light in ((-1, colors[0], 74), (1, colors[1], 66)):
        glow = QRadialGradient(middle.x() + side * min(190, area.width() * .1), middle.y(), reach)
        color = QColor(name)
        for place, part in ((0, 1), (.35, .5), (.7, .13), (1, 0)):
            color.setAlpha(int(light * part * strength)); glow.setColorAt(place, color)
        painter.fillRect(area, glow)


def plate_shape(area, lean, corner):
    """Four soft corners; with lean, the sides fall inwards like a feather."""
    left, right = max(lean, 0), max(-lean, 0)
    points = (QPointF(area.left() + left, area.top()), QPointF(area.right() - right, area.top()),
              QPointF(area.right() - left, area.bottom()), QPointF(area.left() + right, area.bottom()))
    shape = QPainterPath()
    for index, point in enumerate(points):
        ends = []
        for other in (points[index - 1], points[(index + 1) % 4]):
            way = other - point
            ends.append(point + way * (corner / math.hypot(way.x(), way.y())))
        shape.moveTo(ends[0]) if index == 0 else shape.lineTo(ends[0])
        shape.quadTo(point, ends[1])
    shape.closeSubpath()
    return shape


def paint_plate(painter, area, *, left, lean, corner=12, active=False, focused=False):
    shape = plate_shape(area, lean, corner)
    fill, edge = (QLinearGradient(area.left(), 0, area.right(), 0) for _ in range(2))
    near, far = (1, 0) if left else (0, 1)
    fill.setColorAt(far, QColor('#0f1c28' if active else '#0a1119'))
    fill.setColorAt(near, QColor(('#104d80' if active else '#0b3a62') if left else ('#40308a' if active else '#2f2363')))
    edge.setColorAt(far, QColor('#35526a' if active else '#1b2935'))
    edge.setColorAt(near, QColor('#4fc3f2' if left else '#8f7dff'))
    painter.setBrush(fill)
    painter.setPen(QPen(QColor('#e4f5ff'), 2) if focused else QPen(QBrush(edge), 1.4))
    painter.drawPath(shape)


class Plate(QPushButton):
    """One area of the Central, as a feather of the emblem."""
    def __init__(self, title, description, left, slot, parent):
        super().__init__(title, parent)
        self.description, self.left = description, left
        self.lean, self.mirrored = 0, False
        self.setAccessibleDescription(description)
        self.setCursor(Qt.PointingHandCursor)
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="76" height="76" viewBox="0 0 24 24"><g fill="none" stroke="'
               f'{"#8fdcfc" if left else "#b9adff"}" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round">'
               f'{AREA_ICONS[title]}</g></svg>')
        self.glyph = QPixmap(); self.glyph.loadFromData(svg.encode(), 'SVG')
        self.clicked.connect(lambda _checked=False: slot())

    def settle(self, area, lean, mirrored):
        self.lean, self.mirrored = lean, mirrored
        self.setGeometry(area.toRect())
        self.update()

    def hitButton(self, point):
        return plate_shape(QRectF(self.rect()), self.lean, 12).contains(QPointF(point))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pressed = 1 if self.isDown() else 0
        paint_plate(painter, area, left=self.left, lean=self.lean, active=self.underMouse() or self.isDown(),
                    focused=self.hasFocus())
        size = min(38, self.height() * .5)
        inset = 24 + abs(self.lean)
        x = area.right() - inset - size if self.mirrored else area.left() + inset
        painter.drawPixmap(QRectF(x, area.center().y() - size / 2 + pressed, size, size), self.glyph, QRectF(self.glyph.rect()))
        low = self.height() < 62
        gap = 14 if low else 20
        room = QRectF(area.left() + abs(self.lean), 0, x - gap - area.left() - abs(self.lean), 0) if self.mirrored else \
            QRectF(x + size + gap, 0, area.right() - abs(self.lean) - 10 - x - size - gap, 0)
        side = (Qt.AlignRight if self.mirrored else Qt.AlignLeft) | Qt.AlignVCenter
        for text, pixels, weight, color, top in ((self.text(), 16 if low else 18, QFont.DemiBold, '#f5f8ff', -22 if low else -25),
                                                 (self.description, 12 if low else 13, QFont.Normal, '#a3b4c6', -3 if low else 1)):
            font = QFont(self.font()); font.setPixelSize(pixels); font.setWeight(weight)
            while pixels > 12 and QFontMetrics(font).horizontalAdvance(text) > room.width():
                pixels -= 1; font.setPixelSize(pixels)
            painter.setFont(font); painter.setPen(QColor(color))
            painter.drawText(QRectF(room.left(), area.center().y() + top + pressed, room.width(), 25), side,
                             QFontMetrics(font).elidedText(text, Qt.ElideRight, int(room.width())))


class Cover(QWidget):
    """The first screen: the emblem in the middle, the areas around it and the instruments of the computer below."""
    MARGIN = 22

    def __init__(self, look):
        super().__init__()
        self.look = look
        self.plates = []
        self.picture = emblem()
        self.emblem_area = QRectF()
        self.backdrop = None
        self.title = QLabel('Central Callas OS', self, objectName='coverTitle')
        self.version = QLabel('', self, objectName='coverVersion')
        for label in (self.title, self.version):
            label.setAlignment(Qt.AlignCenter); label.setTextFormat(Qt.PlainText)
        self.setFocusPolicy(Qt.ClickFocus)
        self.search = None
        self.instruments = QFrame(self, objectName='instruments')
        self.gauges = QBoxLayout(QBoxLayout.LeftToRight, self.instruments)
        self.facts_box, self.meters_box = QWidget(), QWidget()
        self.facts = QHBoxLayout(self.facts_box); self.readings = QHBoxLayout(self.meters_box)
        self.divider = QFrame(objectName='instrumentDivider'); self.divider.setFixedWidth(1)
        for row in (self.facts, self.readings): row.setContentsMargins(0, 0, 0, 0)
        for part in (self.facts_box, self.divider, self.meters_box): self.gauges.addWidget(part)

    def show_look(self, look):
        self.look = look
        self.arrange()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def arrange(self):
        width, height, margin = self.width(), self.height(), self.MARGIN
        if self.search is None or width < 100: return
        wide = width >= 1250
        self.arrange_instruments(wide)
        band = 104 if wide else 146
        top = height - band - 4
        self.instruments.setGeometry(margin, top, width - 2 * margin, band)
        wings = self.look == 'asas' and wide and height >= 640
        big = wings or wide and height >= 800
        title, version, field = (50, 26, 40) if big else (38, 22, 38)
        self.title.setStyleSheet(f'font-size: {36 if big else 28}px;')
        self.version.setStyleSheet(f'font-size: {15 if big else 14}px;')
        middle = width / 2
        words = title + version + field + 26
        if wings:
            size = min(270, top - words - 60)
            above = max(16, (top - size - words) * .42)
        else:
            left_over = top - words - 40
            size = max(56, min(200 if big else 112, left_over * .33))
            plate = max(46, min(92 if big else 74, (left_over - size - 18) / 3))
            above = 8 + max(0, (left_over - size - 3 * plate - 18) * .42)
        self.emblem_area = QRectF(middle - size / 2, above, size, size)
        y = above + size + (8 if wings else 2)
        self.title.setGeometry(0, int(y), width, title); y += title
        self.version.setGeometry(0, int(y), width, version); y += version + 12
        field_width = 420 if big else 360
        self.search.setGeometry(int(middle - field_width / 2), int(y), field_width, field); y += field
        for index, plate_button in enumerate(self.plates):
            left, row = index < 3, index % 3
            if wings:
                # Three feathers on each side; the one on top is the longest.
                tall, gap, lean = 98, 18, 30
                off = min(width * .145, 278) + (18, 0, 18)[row]
                longest = min(560, middle - min(width * .145, 278) - 18 - margin)
                length = longest - row * (68 if longest >= 540 else longest * .07)
                start = above + size / 2 - (tall * 3 + gap * 2) / 2 + 34
                x = middle - off - length if left else middle + off
            else:
                gap, tall = 9, plate
                lean = 18 if self.look == 'asas' else 0
                full = (min(width - 2 * margin, 1180) - 14) / 2
                length = full - (row * (26 if width >= 800 else 12) if lean else 0)
                start = y + 18
                x = middle - 7 - length if left else middle + 7
            plate_button.settle(QRectF(x, start + row * (tall + gap), length, tall),
                                (-lean if left else lean), not left and self.look == 'asas')
        self.backdrop = None
        self.update()

    def arrange_instruments(self, wide):
        self.gauges.setDirection(QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom)
        self.gauges.setContentsMargins(*((28, 18, 28, 18) if wide else (20, 10, 20, 14)))
        self.gauges.setSpacing(30 if wide else 8)
        self.divider.setVisible(wide)
        self.gauges.setStretch(0, 0); self.gauges.setStretch(2, 1 if wide else 0)
        for row in (self.facts, self.readings): row.setSpacing(30 if wide else 18)
        for index in range(self.facts.count()):
            self.facts.setStretch(index, 0 if wide else 1)
            box = self.facts.itemAt(index).widget()
            box.setSizePolicy(QSizePolicy.Maximum if wide else QSizePolicy.Ignored, QSizePolicy.Preferred)

    def paint_backdrop(self):
        ratio = self.devicePixelRatioF()
        picture = QPixmap(self.size() * ratio); picture.setDevicePixelRatio(ratio); picture.fill(Qt.transparent)
        painter = QPainter(picture)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        middle = self.emblem_area.center()
        paint_glow(painter, self.rect(), middle, max(360, self.width() * .27))
        # A little grain keeps the soft light from showing steps.
        grain = bytes(value for level in random.Random(4).choices(range(8), k=160 * 160) for value in (level,) * 4)
        painter.fillRect(self.rect(), QBrush(QPixmap.fromImage(QImage(grain, 160, 160, QImage.Format_ARGB32_Premultiplied))))
        paint_emblem(painter, self.emblem_area, self.picture)
        painter.end()
        return picture

    def paintEvent(self, _event):
        if self.backdrop is None or self.backdrop.devicePixelRatio() != self.devicePixelRatioF():
            self.backdrop = self.paint_backdrop()
        QPainter(self).drawPixmap(0, 0, self.backdrop)


CARE_AREA = 'Limpeza e manutenção'
VIDEO_AREA = 'Kernel e Driver de vídeo'
DESK_AREA = 'Monitores e janelas'
DESK_TEXT = 'Telas, encaixe e celular' if REMOTE_HELPER.is_file() else 'Tela principal, Hz e encaixe'
PAUSE_TEXTS = {'PausePanel': ('Pausa só as atualizações da Central', 'Pausada até {}'),
               'SystemUpdatePanel': ('O sistema e os programas nativos, juntos', 'Pausado até {}')}


class AreaPage(QWidget):
    """What is inside one area, under the same light of the first screen."""
    colors = GLOW
    results = None  # Where the tools of this area open and tell what they did, when it has this place.

    def paintEvent(self, _event):
        painter = QPainter(self)
        paint_glow(painter, self.rect(), QPointF(self.width() / 2, 130), max(360, self.width() * .3), .55, self.colors)


class LookChoice(QPushButton):
    """A look of the Central in miniature."""
    def __init__(self, name, title):
        super().__init__(title)
        self.name = name
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(150)
        self.setMinimumWidth(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    @staticmethod
    def miniature(painter, area, look):
        painter.save()
        painter.translate(area.center().x(), area.top())
        height = area.height()
        size = height * (.46 if look == 'asas' else .3)
        top = height * (.14 if look == 'asas' else .06)
        paint_emblem(painter, QRectF(-size / 2, top, size, size), LookChoice.picture())
        painter.setPen(Qt.NoPen); painter.setBrush(QColor('#dbe9f5'))
        painter.drawRoundedRect(QRectF(-20, top + size + 3, 40, 3), 1.5, 1.5)
        for index in range(6):
            left, row = index < 3, index % 3
            if look == 'asas':
                wide, tall = (62, 54, 46)[row], 12
                x, y = (-34 - wide if left else 34), height * .16 + row * 16
            else:
                wide, tall = 62, 10
                x, y = (-3 - wide if left else 3), height * .52 + row * 12
            paint_plate(painter, QRectF(x, y, wide, tall), left=left, corner=2.5,
                        lean=(-5 if left else 5) if look == 'asas' else 0)
        painter.setPen(Qt.NoPen); painter.setBrush(QColor('#1a2a38'))
        painter.drawRoundedRect(QRectF(-94, height - 8, 188, 6), 2, 2)
        painter.restore()

    @staticmethod
    def picture():
        if not hasattr(LookChoice, 'dragon'): LookChoice.dragon = emblem()
        return LookChoice.dragon

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        lit = self.isChecked()
        painter.setBrush(QColor('#0d1b29' if lit else '#080b0f'))
        painter.setPen(QPen(QColor('#57cff4' if lit or self.hasFocus() else '#287b9e' if self.underMouse() else '#1f2830'),
                            2 if lit else 1))
        painter.drawRoundedRect(area, 11, 11)
        stage = area.adjusted(10, 10, -10, -38)
        if self.name == RANDOM_LOOK:
            for look, side in (('asas', -1), ('colunas', 1)):
                painter.save()
                half = QPainterPath(); slant = 12
                middle = stage.center().x()
                edge = stage.left() if side < 0 else stage.right()
                half.moveTo(edge, stage.top()); half.lineTo(middle + slant, stage.top())
                half.lineTo(middle - slant, stage.bottom()); half.lineTo(edge, stage.bottom()); half.closeSubpath()
                painter.setClipPath(half)
                self.miniature(painter, stage, look)
                painter.restore()
            painter.setPen(QPen(QColor('#57cff4'), 1.4))
            painter.drawLine(QPointF(stage.center().x() + 12, stage.top()), QPointF(stage.center().x() - 12, stage.bottom()))
        else:
            self.miniature(painter, stage, self.name)
        font = QFont(self.font()); font.setPixelSize(14); font.setWeight(QFont.DemiBold)
        painter.setFont(font); painter.setPen(QColor('#d2f3ff' if lit else '#f1f6ff'))
        painter.drawText(QRectF(area.left(), area.bottom() - 32, area.width(), 26), Qt.AlignCenter, self.text())


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.active_page = None
        self.programs_page = None
        self.guests = {}  # What runs outside the operation of this window.
        self.removable = RemovablePrograms(self)
        self.tab_history = ['home']
        self.tab_index = 0
        self.pending_confirmation = None
        self.cancelling = self.attention = False
        self.process = None
        self.master = None
        self.notifier = None
        self.decoder = codecs.getincrementaldecoder('utf-8')('replace')
        self.progress = Progress(); self.reader = OutputReader(self.progress)
        self.before = None
        self.action = None
        self.pending = ''
        self.program = program_stamp()
        self.reboot_pending = False
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setPalette(central_palette())
        self.setWindowTitle('Central Callas OS')
        self.setWindowIcon(central_icon())
        self.resize(900, 770)
        self.setMinimumSize(690, 620)
        if QApplication.instance().styleSheet() != CENTRAL_STYLE:
            self.setStyleSheet(CENTRAL_STYLE)
        self.outer_layout = QVBoxLayout(self)
        self.outer_layout.setContentsMargins(5, 5, 5, 5)
        self.frame = QFrame(objectName='windowFrame')
        self.frame.installEventFilter(self)
        self.outer_layout.addWidget(self.frame)
        root = QVBoxLayout(self.frame)
        root.setContentsMargins(1, 1, 1, 9)
        root.setSpacing(0)
        titlebar = QWidget(objectName='titleBar')
        titlebar.setAttribute(Qt.WA_StyledBackground)
        titlebar.installEventFilter(self)
        title = QHBoxLayout(titlebar)
        title.setContentsMargins(18, 7, 11, 6)
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(17, 17))
        caption = QLabel(self.windowTitle())
        for label in (logo, caption):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            title.addWidget(label)
        title.addStretch()
        # What belongs to the Central itself stays at hand in every page.
        self.strip = QWidget()
        strip = QHBoxLayout(self.strip); strip.setContentsMargins(0, 0, 8, 0); strip.setSpacing(4)
        title.addWidget(self.strip)
        for kind, name, action in (('minimize', 'Minimizar', self.showMinimized),
                                   ('maximize', 'Maximizar ou restaurar', self.toggle_maximized),
                                   ('close', 'Fechar', self.close)):
            title.addWidget(WindowControl(kind, name, action))
        self.titlebar = titlebar
        root.addWidget(titlebar)
        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)
        self.settings_from = 'home'
        self.notice = UpdateNotice(self.frame)
        self.notice.installEventFilter(self)
        self.version_query = None
        self.version_seen = (None, '')  # Last commit and its version.
        self.relaunch = False
        self.history_button = self.button('Histórico', 'appointment-soon', self.open_history)
        self.history_button.setCheckable(True)
        self.history_button.setToolTip('O que a Central já fez e os logs')
        self.gear = self.button('Configurações', 'configure', self.settings)
        self.gear.setToolTip('Temas e opções da Central')
        for button, name in ((self.history_button, 'Histórico'), (self.gear, 'Configurações')):
            button.setObjectName('navItem'); button.setIconSize(QSize(18, 18)); button.setAccessibleName(name)
            strip.addWidget(button)
        self.published = None
        self.pauses = {}  # Until when each pause goes: the one of the Central and the one of the system.
        self.update_wanted = self.update_waiting = False
        self.alone = False  # The running update was not asked by a click.
        self.alone_failed = '', 0  # Version that could not be installed alone, and when to try again.
        self.news = {}  # {version: its sections}, read from GitHub.
        self.news_query = None
        self.update_button = QPushButton('Procurar atualização', objectName='quiet')
        self.update_hint = (
            'Atualiza só a Central. O sistema e os programas não mudam.' if PORTABLE else
            'Atualiza a Central, os temas e as configurações do Callas OS. O kernel e o driver NVIDIA não mudam.')
        self.update_button.setToolTip(self.update_hint)
        self.update_button.clicked.connect(self.request_update)
        strip.addWidget(self.update_button)
        # Open or minimized, the button finds a new version by itself.
        self.version_timer = QTimer(self); self.version_timer.setInterval(VERSION_INTERVAL)
        self.version_timer.timeout.connect(self.watch_version); self.version_timer.start()
        self.follow_pause()
        self.follow_known_version()
        # The first screen and, over it, the area that is open.
        self.home_page = QStackedWidget(); self.pages.addWidget(self.home_page)
        self.build_activity()
        self.pages.setCurrentWidget(self.home_page)
        self.pages.currentChanged.connect(lambda _index: self.history_button.setChecked(
            self.pages.currentWidget() is self.activity_page))
        self.cover = Cover(opening_look())
        self.home_page.addWidget(self.cover)
        self.show_version()
        self.search = self.cover.search = CentralSearch(self)
        self.search.setParent(self.cover)
        self.hardware_panel = self.cover.instruments
        self.facts = self.cover.facts
        self.fact_widgets = {}
        self.meters = {}
        for key, title in (('processor', 'Processador'), ('graphics', 'Placa de vídeo'),
                           ('memory', 'Memória'), ('storage', 'Armazenamento')):
            self.meters[key] = Meter(title)
            self.cover.readings.addWidget(self.meters[key], 1)
        self.buttons = []
        self.tiles = {}
        self.areas = {}
        self.panels, self.open_panel = {}, ''  # Panels already built, by name, and the one on screen.
        self.tool_groups = self.workstation_tools()
        groups = dict(self.tool_groups)
        for title, description, slot in (
                ('Atualizar', 'Sistema e programas', None),
                ('Programas', 'Instalar, abrir e desinstalar', lambda: self.navigate('apps')),
                ('Aparência', 'Temas, ícones e wallpaper', lambda: self.navigate('appearance')),
                (VIDEO_AREA, 'Versões em uso' if PORTABLE else 'Versões e Secure Boot', None),
                (DESK_AREA, DESK_TEXT, None),
                (CARE_AREA, 'Limpeza, discos e diagnósticos', None)):
            if slot is None:
                self.areas[title] = self.build_area(title, description, groups[title])
                slot = lambda title=title: self.open_area(title)
            self.cover.plates.append(Plate(title, description, len(self.cover.plates) < 3, slot, self.cover))
        self.setTabOrder(self.search, self.cover.plates[0])
        for before, after in zip(self.cover.plates, self.cover.plates[1:]): self.setTabOrder(before, after)
        self.show_pause()
        self.home_page.currentChanged.connect(self.place_live)
        self.pages.currentChanged.connect(self.place_live)
        self.prepare_readings()

        self.show_category('home')
        self.cover.setFocus()

        self.timer = QTimer(self); self.timer.setInterval(150); self.timer.timeout.connect(self.poll)
        QApplication.instance().installEventFilter(self)

    rolling = False

    def wheelEvent(self, event):
        """The wheel over the heading or the buttons, where nothing rolls, moves the page that is open."""
        event.ignore()
        pages = [area for area in self.findChildren(QAbstractScrollArea) if area.isVisible() and area.verticalScrollBar().maximum()]
        if pages and not self.rolling and not event.modifiers():
            self.rolling = True  # at the end of the page the bar gives the event back
            try: QApplication.sendEvent(max(pages, key=lambda area: area.width() * area.height()).verticalScrollBar(), event)
            finally: self.rolling = False
            event.accept()

    def build_area(self, title, description, tools):
        """Page with the tools of one area. It stays built, so the progress of a tool is never lost."""
        page = AreaPage()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 16, 24, 16); layout.setSpacing(24)
        page_heading(layout, title, {'Atualizar': 'system-upgrade', VIDEO_AREA: 'cpu', DESK_AREA: 'video-display', CARE_AREA: 'edit-clear'}.get(title, 'computer'),
                     description, back=back_button(self.show_cover))
        grid = QGridLayout(); grid.setSpacing(10)
        columns = 2 if len(tools) in (2, 4) else 3
        for column in range(columns): grid.setColumnStretch(column, 1)
        for index, (name, icon, about, slot) in enumerate(tools):
            tile = ToolTile(name, icon, about, slot)
            tile.setFixedHeight(88)
            tile.setProperty('wing', 'left' if title == 'Atualizar' else 'right')
            tile.area = title
            # Panels that this tool opens below and operations that start in them.
            tile.panels, tile.handles = getattr(slot, 'panels', ()), getattr(slot, 'handles', ())
            # Here the progress is right below; in the others, it is in the history.
            tile.follow = self.show_result
            tile.cancel.clicked.connect(self.cancel_operation)
            # Pages stay open to use while an operation runs; other operations wait.
            tile.opens_page = not hasattr(slot, 'action')
            if not tile.opens_page:
                self.tiles[slot.action] = tile
            grid.addWidget(tile, index // columns, index % columns)
            self.buttons.append(tile)
        # On a large screen the tools stay together, not stretched from side to side.
        tray = QWidget(); tray.setMaximumWidth(780 if title == VIDEO_AREA or title == DESK_AREA and len(tools) == 2 else 1180); tray.setLayout(grid); grid.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout(); row.addStretch(1); row.addWidget(tray, 1000); row.addStretch(1)
        layout.addLayout(row)
        # What the tools of this area do and find is shown here, without going to the history.
        results = page.results = QFrame(objectName='card'); results.setMaximumWidth(1180); results.hide()
        inside = QVBoxLayout(results); inside.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout(); row.addStretch(1); row.addWidget(results, 1000); row.addStretch(1)
        layout.addLayout(row, 1)
        layout.addStretch()
        self.home_page.addWidget(page)
        return page

    def tile_of(self, action):
        """The tool where this operation starts, by itself or from the panel it opens."""
        return self.tiles.get(action) or next(
            (tile for tile in self.buttons if (action or '').partition(':')[0] in tile.handles), None)

    def result_area(self):
        """The area that shows by itself the operation of this moment; '' when only the history does."""
        tile = self.tile_of(self.action)
        return tile.area if tile is not None and self.areas[tile.area].results is not None and not self.from_top else ''

    def show_panel(self, kind):
        """What a tool has to choose or to show, below the tools of its area."""
        name = kind.__name__
        tile = next((tile for tile in self.buttons if name in tile.panels), None)
        if tile is None: return
        page = self.areas[tile.area]
        if self.pages.currentWidget() is not self.home_page or self.home_page.currentWidget() is not page:
            self.open_area(tile.area)
            if self.home_page.currentWidget() is not page: return
        if kind is ProgramsUpdatePanel: self.preload_programs()  # It is this page that knows and does everything.
        panel = self.panels.get(name)
        if panel is None or not panel.working():
            # Opened again, it reads the computer again.
            if panel is not None: panel.hide(); panel.deleteLater()
            panel = self.panels[name] = kind(self)
            panel.controller = self
            panel.setWindowFlags(Qt.Widget); panel.setMinimumSize(0, 0)
            page.results.layout().addWidget(panel)
        self.open_panel = name
        self.place_live()

    def told_in_appearance(self):
        """The download of a theme belongs to Aparência, which shows it until the person closes the result."""
        return bool(self.live_title) and self.action == GLASS_ACTION and not self.appearance_told

    def panel_busy(self):
        """What a panel is changing in the computer now, or ''."""
        return next((what for name, what in (('DisksPanel', 'A mudança no disco'), ('GamesPage', 'A correção dos ícones'),
                                              ('MonitorDialog', 'A mudança nos monitores'), ('WindowsPage', 'A mudança nas janelas'),
                                              ('RemotePage', 'A mudança em Celular'))
                     if name in self.panels and self.panels[name].working() and self.panels[name].changing), '')

    def place_live(self, *_):
        """The running operation has one view, which goes to the page that is showing it."""
        if self.pages.currentWidget() is not self.home_page:
            return
        page = self.home_page.currentWidget()
        results = getattr(page, 'results', None)
        if self.open_panel and self.panels[self.open_panel].parentWidget() is not results:
            self.open_panel = ''
        if results is None:
            return
        visible = bool(self.live_title) and page is self.areas.get(self.result_area()) and not self.open_panel
        if visible and self.live.parentWidget() is not results:
            self.operation_views.removeWidget(self.live)
            results.layout().addWidget(self.live)
            if self.live_state != 'running': self.explain_live()
        if self.live.parentWidget() is results: self.live.setVisible(visible)
        for name, panel in self.panels.items():
            if panel.parentWidget() is results: panel.setVisible(name == self.open_panel)
        visible = visible or bool(self.open_panel)
        results.setVisible(visible)
        for tile in page.findChildren(ToolTile):
            tile.show_open(bool(self.open_panel) and self.open_panel in tile.panels)
            # In a low window, the tools give their room to the result.
            tile.setFixedHeight(66 if visible and self.height() < 720 else 88)

    def show_result(self):
        """Take the person to where this operation tells what happened."""
        area = self.result_area()
        if area and not self.page_busy():
            self.open_area(area)
            self.open_panel = ''; self.place_live()
        elif self.told_in_appearance() and self.live_state != 'running' and not self.page_busy():
            self.navigate('appearance')
        else:
            self.show_activity()

    def show_cover(self):
        self.home_page.setCurrentWidget(self.cover)

    def open_area(self, title):
        self.close_activity()
        if self.page_busy() or self.pending_confirmation: return
        self.return_home()
        if self.category != 'home':
            self.show_category('home')
            self.remember_tab('home')
        self.home_page.setCurrentWidget(self.areas[title])

    def show_version(self):
        name, _, rest = version_label().partition(' · ')
        distro, _, status = rest.partition(' · ')
        full = name.removeprefix('Central Callas OS').strip()
        version = version_name(full)
        self.cover.version.setToolTip(f'Número completo: {full}' if version != full else '')
        text = f'Versão {version} no {distro}' if version and distro else distro or version or name
        self.cover.version.setText(text + (f' · {status}' if status else ''))

    def toggle_maximized(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def eventFilter(self, watched, event):
        notice = getattr(self, 'notice', None)
        if notice is not None and watched is self.frame and event.type() == QEvent.Resize:
            notice.setGeometry(self.frame.rect())
        if notice is not None and watched is notice and event.type() in (QEvent.Show, QEvent.Hide):
            # The window can still be moved and closed, but the question is answered first.
            self.strip.setEnabled(event.type() == QEvent.Hide)
        if watched is getattr(self, 'frame', None) and event.type() == QEvent.Resize and hasattr(self, 'search'):
            if self.search.results.isVisible():
                QTimer.singleShot(0, self.search, self.search.place)
        if (event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease)
                and not (notice is not None and notice.isVisible())
                and isinstance(watched, QWidget) and watched.window() is self
                and event.button() in (Qt.BackButton, Qt.ForwardButton)):
            if event.type() == QEvent.MouseButtonRelease:
                if event.button() == Qt.ForwardButton:
                    self.browse_tabs(1)
                elif not self.leave_subpage():
                    self.browse_tabs(-1)
            return True
        if watched is getattr(self, 'frame', None) and event.type() == QEvent.Enter:
            self.unsetCursor()
        if watched is getattr(self, 'titlebar', None):
            if event.type() == QEvent.MouseButtonDblClick and event.button() == Qt.LeftButton:
                self.toggle_maximized()
                return True
            if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                return self.windowHandle().startSystemMove()
        return super().eventFilter(watched, event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange and self.isActiveWindow() and hasattr(self, 'known_watcher'):
            QTimer.singleShot(1500, self, self.look)  # A click on the icon arrives a little later and shows the changes.
        if event.type() == QEvent.WindowStateChange:
            maximized = self.isMaximized() or self.isFullScreen()
            margin = 0 if maximized else 5
            self.outer_layout.setContentsMargins(margin, margin, margin, margin)
            self.frame.setProperty('maximized', maximized)
            self.frame.style().unpolish(self.frame)
            self.frame.style().polish(self.frame)

    def resize_edges(self, point):
        edges = Qt.Edge(0)
        if self.isMaximized() or self.isFullScreen():
            return edges
        if point.x() < 5:
            edges |= Qt.LeftEdge
        elif point.x() >= self.width() - 5:
            edges |= Qt.RightEdge
        if point.y() < 5:
            edges |= Qt.TopEdge
        elif point.y() >= self.height() - 5:
            edges |= Qt.BottomEdge
        return edges

    def mouseMoveEvent(self, event):
        edges = self.resize_edges(event.position())
        if edges in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeFDiagCursor)
        elif edges in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeBDiagCursor)
        elif edges & (Qt.LeftEdge | Qt.RightEdge):
            self.setCursor(Qt.SizeHorCursor)
        elif edges:
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        edges = self.resize_edges(event.position())
        if event.button() == Qt.LeftButton and edges and self.windowHandle().startSystemResize(edges):
            event.accept()
            return
        super().mousePressEvent(event)

    def workstation_tools(self):
        """What each area has inside."""
        def run(action):
            def slot(_checked=False):
                self.start(action)
            slot.action = action
            return slot

        def panel(kind, *handles):
            def slot(_checked=False):
                self.show_panel(kind)
            slot.panels, slot.handles = (kind.__name__,), handles
            return slot
        # The other distributions bring the kernel and the driver with the system: there is nothing to choose.
        video = (
            ('Kernel Linux', 'cpu', 'A versão em uso', panel(SystemKernel)),
            ('Driver de vídeo', 'graphics-card', 'O driver em uso', panel(SystemDriver))) if PORTABLE else (
            ('Kernel Linux', 'cpu', 'Escolha o kernel e o Secure Boot',
             panel(KernelDialog, 'kernel', 'boot-profile', 'eac-setup', 'secure-boot-prepare')),
            self.graphics_entry())
        return (
            ('Atualizar', (
                ('Atualizar sistema', 'system-upgrade', PAUSE_TEXTS['SystemUpdatePanel'][0], panel(SystemUpdatePanel, 'sistema')),
                ('Atualizar programas', 'applications-all', 'Mostra só o que tem versão nova', panel(ProgramsUpdatePanel)),
                *((('Pausar Central Callas OS', 'media-playback-pause', PAUSE_TEXTS['PausePanel'][0], panel(PausePanel)),)
                  if TRAY_HELPER.is_file() else ()))),
            (VIDEO_AREA, video),
            (DESK_AREA, (
                ('Monitores', 'video-display', 'Tela principal e Hz de cada uma', panel(MonitorDialog)),
                ('Janelas', 'windows', 'Encaixe e onde cada programa abre', panel(WindowsPage)),
                *((('Celular', 'phone', 'Veja e controle o PC pelo celular', panel(RemotePage)),) if REMOTE_HELPER.is_file() else ()))),
            (CARE_AREA, (
                ('Limpeza segura', 'edit-clear', 'Libera espaço no disco', run('clean')),
                ('Armazenamento', 'drive-harddisk', 'Espaço livre e discos extras', panel(DisksPanel, 'disks', 'hd500')),
                *((('Diagnóstico', 'view-list-details', 'Kernel, drivers, TPM e Secure Boot', run('report')),) if PORTABLE else (
                    ('Espaço, backups e VMs', 'folder-open', 'Mostra o que ocupa o disco', run('report')),
                    ('Pacotes órfãos', 'applications-all', 'Mostra o que ficou sem uso', run('orphans')),
                    ('Reparar Callas OS', 'tools-wizard', 'Confere os arquivos e repõe o que faltar', run('callas')))),
                ('Diagnóstico de jogo', 'input-gaming',
                 'Ícones dos jogos da Steam' if PORTABLE else 'Jogo que travou e ícones da Steam', panel(GamesPage, 'games')))))

    def open_updates(self):
        self.show_panel(ProgramsUpdatePanel)

    def open_system_update(self):
        if self.process is not None and self.action == 'sistema': self.show_result()
        else: self.show_panel(SystemUpdatePanel)

    def findings(self):
        """Everything the search knows. Nothing here changes the computer: it only takes the person there."""
        def tool(area, title, slot):
            def reveal():
                if hasattr(slot, 'action'):
                    self.open_area(area)
                    self.spotlight(self.tiles[slot.action])
                else:
                    if area in self.areas: self.open_area(area)
                    slot()
            return reveal

        def look(widget):
            def reveal():
                self.navigate('appearance')
                if isinstance(self.active_page, AppearancePage): widget(self.active_page)
            return reveal

        def option(name):
            return look(lambda page: self.spotlight(getattr(page, name), page.scroll))

        def setting(name):
            def reveal():
                self.settings()
                if isinstance(self.active_page, SettingsPage): self.spotlight(getattr(self.active_page, name))
            return reveal

        def idle(name):
            def reveal():
                self.settings()
                if isinstance(self.active_page, SettingsPage): self.spotlight(self.active_page.idle[name])
            return reveal

        def program(key):
            def reveal():
                self.navigate('apps')
                page = self.active_page
                card = next((card for app, card in page.card_widgets if app['id'] == key), None) \
                    if isinstance(page, NativeAppsDialog) else None
                if card is not None: self.spotlight(card, page.scroll)
            return reveal

        found = [Finding(title, f'{heading} · {description}', icon, tool(heading, title, slot), SEARCH_WORDS.get(title, ''))
                 for heading, tools in self.tool_groups for title, icon, description, slot in tools]
        found += [
            Finding(DESK_AREA, DESK_TEXT, 'video-display', lambda: self.open_area(DESK_AREA),
                    SEARCH_WORDS['Monitores e janelas']),
            Finding('Desinstalar aplicativos', 'Programas · Remove e mostra o que sobrou', 'edit-delete', self.uninstall_apps,
                    SEARCH_WORDS['Desinstalar aplicativos']),
            Finding('Temas da Central', 'Configurações da Central · Asas, Colunas ou Aleatório', 'configure',
                    setting('look_text'), 'tema asas colunas aleatorio visual tela inicial emblema dragao mudar aparencia da central'),
            Finding('Monitor principal', 'Monitores e janelas', 'video-display', self.monitors, 'tela primaria trocar'),
            Finding('Hz dos monitores', 'Monitores e janelas', 'video-display', self.monitors,
                    'hertz frequencia taxa atualizacao 60 120 144 165 180 240 fps fluidez'),
            Finding('Encaixe automático', 'Monitores e janelas · Janelas', 'windows',
                    lambda: self.show_panel(WindowsPage), 'dividir tela tiling lado metade organizar'),
            Finding('Onde cada programa abre', 'Monitores e janelas · Janelas', 'windows',
                    lambda: self.show_panel(WindowsPage), 'lugar posicao guardar salvar lembrar memoria reiniciar discord monitor'),
            Finding('Quem organiza as janelas', 'Monitores e janelas · Janelas', 'windows',
                    lambda: self.show_panel(WindowsPage), 'krohnkite polonium tiling gerenciador extensao encaixe formatos layout snap empilhar metade dividir barra trocar desativar livre livres windows'),
            *([Finding('Callas OS no celular', 'Monitores e janelas · Celular', 'phone', lambda: self.show_panel(RemotePage),
                       'android aplicativo app apk remoto distancia controlar controle acesso tela mouse ligar desligar wake on lan alexa parear qr')]
              if REMOTE_HELPER.is_file() else []),
            Finding('Ícones dos jogos da Steam', 'Corrige os atalhos na área de trabalho e no menu', 'input-gaming',
                    lambda: self.show_panel(GamesPage), 'icone atalho jogo steam area de trabalho desktop simbolo'),
            *([Finding('Pausar o sistema', 'Atualizar · Atualizar sistema', 'media-playback-pause',
                       lambda: self.show_panel(SystemUpdatePanel), 'parar adiar atualizacoes arch nativos dias calendario')]
              if TRAY_HELPER.is_file() else []),
            Finding('Histórico', 'O que a Central já fez e os logs', 'appointment-soon',
                    lambda: self.history_button.click(), 'registros erros atividade'),
            Finding('Atualizar a Central', 'No topo da janela', 'system-software-update',
                    lambda: self.spotlight(self.update_button), 'atualizacao versao nova procurar callas os update'),
            Finding('Configurações da Central', 'No topo da janela', 'configure', self.settings, 'opcoes ajustes preferencias'),
        ]
        found += [Finding(title, 'Configurações da Central', 'configure', setting(name), words) for title, name, words in (
            ('Continuar em segundo plano', 'background', 'bandeja icone relogio fechar minimizar memoria'),
            ('Iniciar junto com o sistema', 'startup', 'ligar inicializacao automatico autostart boot'),
            ('Atualizar a Central automaticamente', 'automatic', 'atualizacao automatica sozinha versao nova baixar instalar'))]
        if EXTRAS_HELPER.is_file():
            found += [Finding(title, 'Configurações da Central', 'configure', idle(key), words) for title, key, words in (
                ('Bloquear a tela sozinha', 'bloqueio', 'bloqueio senha inatividade tempo automatico login'),
                ('Desligar a tela sozinha', 'tela', 'apagar escurecer monitor inatividade energia descanso'),
                ('Suspender sozinho', 'suspender', 'hibernar hibernacao dormir inatividade energia suspensao'))]
        found += [Finding(theme['name'], 'Aparência · Tema', 'preferences-desktop-theme',
                          look(lambda page, index=index: page.choose_theme(index)), 'cor cores glass vidro visual')
                  for index, theme in enumerate(read_json_file(THEME_CATALOG, []))]
        found += [Finding(title, f'Aparência · {group}', 'preferences-desktop-theme', option(name), words)
                  for title, group, name, words in (
                      ('Wallpaper', 'Opções', 'wallpapers', 'papel de parede fundo imagem'),
                      ('Dock flutuante', 'Opções', 'layout_choice', 'barra tarefas painel'),
                      ('Ícone do menu', 'Opções', 'icon_choice', 'iniciar logo'),
                      ('Tela de bloqueio', 'Opções', 'lock_choice', 'login senha'),
                      ('Vidro no Dolphin', 'Opções', 'dolphin_choice', 'transparencia arquivos pastas'),
                      ('Trocar ao ligar', 'Troca automática', 'rotate', 'rotacao automatico alternar tema'),
                      ('Trocar também o wallpaper', 'Troca automática', 'rotate_wallpaper', 'rotacao papel de parede'))]
        for app in self.programs_page.apps if self.programs_page is not None else ():
            found.append(Finding(app['title'], 'Programas · ' + ('Instalado' if app['installed'] else 'Disponível para instalar'),
                                 lambda app=app: option_icon('codex') if app['source'] == 'codex' else default_app_icon(app['icon']), program(app['id']), f'{app["name"]} {app["description"]}', True))
        return found

    def programs_loading(self):
        return self.programs_page is None or not self.programs_page.apps and self.programs_page.process is not None

    def spotlight(self, widget, scroll=None):
        def light():
            if not (isValid(widget) and widget.isVisible()): return
            if scroll is not None: scroll.ensureWidgetVisible(widget, 0, 40)
            Spotlight(widget)
        # The page that has just opened only has its places after the layout runs.
        QTimer.singleShot(60, widget, light)

    def start_search(self, text=''):
        """Go to the search from anywhere, except from a page that has its own."""
        if self.pending_confirmation or self.page_busy() or getattr(self.active_page, 'search', None) is not None:
            return False
        if self.pages.currentWidget() is not self.home_page: self.navigate('home')
        self.show_cover()
        self.search.setFocus(); self.search.selectAll()
        if text: self.search.insert(text)
        return True

    def keyPressEvent(self, event):
        text = event.text()
        if event.matches(QKeySequence.Find) and self.start_search():
            return
        if event.key() == Qt.Key_Escape and self.pages.currentWidget() is self.home_page:
            self.show_cover()
            return
        # Typing in the first tab already searches, as in Programas.
        if (self.pages.currentWidget() is self.home_page and text.strip() and text.isprintable()
                and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)):
            self.start_search(text)
            return
        super().keyPressEvent(event)

    def prepare_readings(self):
        """Fill what is instant now and ask the slower programs without holding the window."""
        cpuinfo = ''
        try:
            cpuinfo = Path('/proc/cpuinfo').read_text(encoding='utf-8', errors='replace')
        except OSError:
            pass
        self.processor = processor_name(cpuinfo)
        self.processor_before = None
        self.graphics, self.graphics_device = graphics_card()
        self.graphics_label = self.graphics or 'Vídeo'
        self.graphics_reading = None
        self.graphics_query = None
        release = os.uname().release
        self.fact_order = ('Kernel', 'NVIDIA', 'Vídeo', 'Plasma', 'Sessão')
        self.set_fact('Kernel', kernel_label(release), release)
        driver = graphics_driver(self.graphics, self.graphics_device)
        if driver:
            self.set_fact('NVIDIA' if self.graphics == 'NVIDIA' else 'Vídeo', driver,
                          f'Driver da placa de vídeo {self.graphics}')
        self.ask_program('plasmashell', ['--version'], lambda output: self.set_fact(
            'Plasma', (re.search(r'\d+(?:\.\d+)+', output) or [''])[0], 'Versão do KDE Plasma'))
        session = {'wayland': 'Wayland', 'x11': 'X11'}.get(os.environ.get('XDG_SESSION_TYPE', '').casefold())
        if session:
            self.set_fact('Sessão', session, 'Como o KDE desenha as janelas')
        if self.graphics_device is not None:
            self.ask_program('lspci', ['-mm'], self.graphics_named)
        self.readings_timer = QTimer(self)
        self.readings_timer.setInterval(3000)
        self.readings_timer.timeout.connect(self.refresh_readings)
        self.readings_timer.start()
        self.refresh_readings(force=True)

    def ask_program(self, program, arguments, callback):
        """Run a read-only program; without it, the information is just not shown."""
        if not shutil.which(program):
            return None
        query = QProcess(self)

        def finish(code):
            if not (isValid(self) and isValid(query)):
                return  # The window was closed first.
            output = bytes(query.readAllStandardOutput()).decode(errors='replace')
            query.deleteLater()
            callback(output if code == 0 else '')
        query.finished.connect(lambda code, _status: finish(code))
        query.errorOccurred.connect(lambda error: finish(1) if error == QProcess.FailedToStart else None)
        query.start(shutil.which(program), arguments)
        return query

    def set_fact(self, name, value, hint=''):
        if not value:
            return
        if name not in self.fact_widgets:
            box = QWidget()
            column = QVBoxLayout(box)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(1)
            column.setAlignment(Qt.AlignVCenter)
            label = QLabel('', objectName='factValue')
            label.setTextFormat(Qt.PlainText)
            column.addWidget(QLabel(name, objectName='factName'))
            column.addWidget(label)
            self.fact_widgets[name] = (box, label)
            before = [known for known in self.fact_widgets if self.fact_order.index(known) < self.fact_order.index(name)]
            self.facts.insertWidget(len(before), box)
        box, label = self.fact_widgets[name]
        label.setText(value)
        box.setToolTip(hint)
        self.cover.arrange()

    def graphics_named(self, listing):
        self.graphics_label = graphics_name(listing, self.graphics_device.name, self.graphics)
        self.show_graphics()

    def refresh_readings(self, force=False):
        if not force and (self.isMinimized() or not self.hardware_panel.isVisible()):
            return
        try:
            now = processor_ticks(Path('/proc/stat').read_text(encoding='ascii'))
        except (OSError, ValueError, IndexError):
            now = None
        before, self.processor_before = self.processor_before, now
        percent = (100 * (now[0] - before[0]) / (now[1] - before[1])
                   if now and before and now[1] > before[1] else None)
        heat = processor_temperature()
        self.meters['processor'].show_reading(
            '…' if percent is None else f'{percent:.0f}%', '' if heat is None else f'{heat} °C',
            self.processor, percent or 0)
        try:
            memory = {name: int(value) for name, value in re.findall(
                r'^(MemTotal|MemAvailable):\s*(\d+) kB', Path('/proc/meminfo').read_text(), re.MULTILINE)}
            total, used = memory['MemTotal'], memory['MemTotal'] - memory['MemAvailable']
            self.meters['memory'].show_reading(f'{100 * used / total:.0f}%',
                                               f'{decimal(used / 1024**2)} de {decimal(total / 1024**2)} GB',
                                               'Memória em uso', 100 * used / total)
        except (OSError, KeyError, ValueError, ZeroDivisionError):
            self.meters['memory'].show_reading('Indisponível')
        try:
            disk = shutil.disk_usage(storage_place())
            used = 100 * (disk.total - disk.free) / disk.total
            self.meters['storage'].show_reading(f'{used:.0f}%', f'{disk.free // 1024**3} GB livres',
                                                f'Usado de {disk.total // 1024**3} GB', used)
        except (OSError, ZeroDivisionError):
            self.meters['storage'].show_reading('Indisponível')
        self.read_graphics()

    def read_graphics(self):
        device = self.graphics_device
        if self.graphics == 'NVIDIA' and self.graphics_query is None and shutil.which('nvidia-smi'):
            # Asking a sleeping laptop card would wake it up and spend battery.
            if first_line(device / 'power/runtime_status') != 'suspended':
                def answered(output):
                    self.graphics_query = None
                    values = [round(float(value)) if re.fullmatch(r'\d+(?:\.\d+)?', value.strip()) else None
                              for value in output.split('\n', 1)[0].split(',')]
                    self.graphics_reading = tuple(values) if len(values) == 2 and values[0] is not None else None
                    self.show_graphics()
                self.graphics_query = self.ask_program(
                    'nvidia-smi', ['--query-gpu=utilization.gpu,temperature.gpu', '--format=csv,noheader,nounits',
                                   '--id=' + device.name], answered)
                return
            self.graphics_reading = None
        elif self.graphics == 'AMD':
            busy = first_line(device / 'gpu_busy_percent')
            heat = next((first_line(path) for path in device.glob('hwmon/hwmon*/temp1_input')), '')
            self.graphics_reading = (int(busy), round(int(heat) / 1000) if heat.isdigit() else None) if busy.isdigit() else None
        if self.graphics_query is None:
            self.show_graphics()

    def show_graphics(self):
        name = re.sub(r'^NVIDIA\s+', '', self.graphics_label)
        if self.graphics_reading is None:
            self.meters['graphics'].show_reading(self.graphics or 'Básico', '',
                                                 name if self.graphics else 'Sem driver específico')
            return
        percent, heat = self.graphics_reading
        self.meters['graphics'].show_reading(f'{percent}%', '' if heat is None else f'{heat} °C', name, percent)

    def show_category(self, category):
        self.category = category
        self.show_version()

    def navigate(self, category, *, from_history=False):
        self.close_activity()
        if self.page_busy() or self.pending_confirmation:
            return False
        if category == 'appearance':
            self.open_page(AppearancePage)
        elif category == 'apps':
            self.native_apps()
            if not from_history and isinstance(self.active_page, NativeAppsDialog):
                self.active_page.reset_view()
        else:
            self.return_home()
            self.show_category(category)
        if not from_history:
            self.remember_tab(category)
        return True

    def remember_tab(self, category):
        if self.tab_history[self.tab_index] != category:
            del self.tab_history[self.tab_index + 1:]
            self.tab_history.append(category)
            self.tab_index += 1

    def leave_subpage(self):
        """Do what Voltar does on a page opened from a tab; False when already on the tab."""
        if self.pages.currentWidget() is self.activity_page:
            self.close_activity()
            return True
        page = self.active_page
        if page is None and not self.pending_confirmation and self.home_page.currentWidget() is not self.cover:
            self.show_cover()
            return True
        if page is None or self.pending_confirmation or isinstance(page, AppearancePage):
            return False
        if isinstance(page, NativeAppsDialog):
            if page.stack.currentWidget() is not page.content:
                page.close_config()
            elif page.filtered():
                page.reset_view()
            else:
                return False
        else:
            page.reject()
        return True

    def browse_tabs(self, step):
        position = self.tab_index + step
        if 0 <= position < len(self.tab_history):
            if self.navigate(self.tab_history[position], from_history=True):
                self.tab_index = position

    def button(self, text, icon, slot):
        button = QPushButton(option_icon(icon), text)
        button.setIconSize(QSize(25, 25)); button.clicked.connect(slot)
        return button

    def build_activity(self):
        """History page: the running operation and everything saved before."""
        page = self.activity_page = QWidget()
        self.pages.addWidget(page)
        self.activity_back = self.home_page
        self.live_title = ''
        self.live_state = None
        self.live_time = (0, 0)
        self.version_before = self.version_target = ''
        self.history_folder = None
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(12)
        folder = self.button('Abrir pasta', 'folder-open', self.open_logs)
        folder.setToolTip('Abre os arquivos salvos em Documentos')
        page_heading(layout, 'Histórico', 'appointment-soon', 'O que a Central já fez neste computador',
                     back=back_button(self.close_activity), action=folder)
        self.history_row = WrappingHeader(); layout.addWidget(self.history_row)
        self.history_kind, self.history_filters = 'Tudo', {}
        for kind in (*HISTORY_KINDS, OLD_KIND):
            button = self.history_filters[kind] = QPushButton(kind, objectName='filter')
            button.setCheckable(True); button.setChecked(kind == 'Tudo')
            button.setToolTip({**HISTORY_KINDS, OLD_KIND: 'Registros de antes desta organização'}[kind])
            button.clicked.connect(lambda _checked=False, kind=kind: self.filter_history(kind))
        body = QHBoxLayout()
        body.setSpacing(12)
        layout.addLayout(body, 1)
        self.history_list = QListWidget(objectName='historyList')
        self.history_list.setIconSize(QSize(18, 18))
        self.history_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.history_list.setTextElideMode(Qt.ElideRight)
        self.history_list.currentItemChanged.connect(self.show_record)
        self.history_list.setMinimumWidth(160)
        body.addWidget(self.history_list, 2)
        card = QFrame(objectName='card')
        inside = QVBoxLayout(card)
        inside.setContentsMargins(0, 0, 0, 0)
        self.update_controls = UpdateControls()
        inside.addWidget(self.update_controls)
        self.operation_views = QStackedWidget()
        inside.addWidget(self.operation_views)
        body.addWidget(card, 5)
        self.live, self.record, self.guest, self.preview = OperationView(), OperationView(), OperationView(), NewsView()
        self.preview.install, self.preview.automatic = self.update_controls.install, self.update_controls.automatic
        self.operation_views.currentChanged.connect(self.show_update_controls)
        self.preview.install.clicked.connect(self.install_update)
        self.preview.automatic.clicked.connect(self.set_automatic)
        for view in (self.live, self.record, self.guest, self.preview):
            self.operation_views.addWidget(view)
        # The running operation, used by start, read_output and poll.
        for name in ('stage', 'status', 'bar', 'details', 'input_row', 'response', 'restart_panel'):
            setattr(self, name, getattr(self.live, name))
        self.response.returnPressed.connect(self.send_response)
        self.live.send.clicked.connect(self.send_response)
        self.live.restart_now.clicked.connect(lambda: self.restart())
        self.live.restart_later.clicked.connect(self.defer_reboot)
        self.live.cancel_button.clicked.connect(self.cancel_operation)
        self.live.choice.clicked.connect(lambda: self.start('orphans', remove=self.unused))
        self.unused = self.removing = ()
        self.guest_meters, self.read_before = {}, {}
        self.checks, self.known_checks, self.live_checks = {}, {}, ()  # The checks of each update, told inside it.
        self.history_filters[OLD_KIND].hide()
        self.guest_timer = QTimer(self); self.guest_timer.setInterval(1000); self.guest_timer.timeout.connect(self.follow_guests)
        self.guest_timer.start()
        self.appearance_told = False
        self.from_top = False  # An update started by the button of the window, not by a tool.

    def live_kind(self):
        return record_kind(self.live_title, OPERATIONS.get(self.action, ('', 'Manutenção'))[1])

    def open_history(self, *_):
        """The person opened it: everything, unless something is running now."""
        self.follow_guests()
        self.show_activity(followed=self.process is not None)

    def news_waiting(self):
        """A newer version is known and is not being installed now."""
        return bool(newer_version(self.published, installed_version()) and not self.paused_until
                    and not (self.process is not None and self.action in ('central', 'callas')))

    def open_news(self):
        """The history, at what the new version brings."""
        self.finish_confirmation(False); self.notice.hide()
        if self.pages.currentWidget() is not self.activity_page:
            self.activity_back = self.pages.currentWidget()
        self.filter_history('Central')
        self.choose_record(NEWS)
        self.pages.setCurrentWidget(self.activity_page)
        self.history_button.setChecked(True)

    def choose_record(self, key):
        for row in range(self.history_list.count()):
            if self.history_list.item(row).data(Qt.UserRole) == key: self.history_list.setCurrentRow(row)

    def show_news(self):
        version, view = self.published, self.preview
        view.stage.setText(self.published_label)
        same = version_name(version) == version_name(installed_version())
        view.status.setText('Veja o que muda antes de atualizar.' + ('' if same else f' Você está na versão {version_name(installed_version())}.'))
        if version in self.news: view.show_news(self.news[version])
        else: self.read_news(version)
        if self.operation_views.currentWidget() is not view:
            view.show_complete(False); self.operation_views.setCurrentWidget(view)
        self.show_update_controls()

    def show_update_controls(self, *_):
        """Where the updates of the Central are: its filter, the news and the update that is running."""
        controls, shown = self.update_controls, self.operation_views.currentWidget()
        running = self.process is not None and self.action in ('central', 'callas')
        controls.setVisible(self.history_kind == 'Central' or shown is self.preview or (running and shown is self.live))
        tray = load_tray()
        for widget in (controls.automatic, controls.about): widget.setVisible(tray is not None)
        controls.automatic.setChecked(tray is not None and tray.automatic())
        running = running or (tray is not None and tray.held(tray.UPDATE_LOCK))
        controls.install.setText('Atualizando…' if running else
                                 'Atualizar' if not self.published else
                                 'Continuar atualização' if self.published_label == 'Continuar atualização' else 'Atualizar agora')
        controls.install.setEnabled(not running)

    def read_news(self, version):
        """The list of changes of the published version: the one of this computer ends in the installed version."""
        self.preview.tell('Buscando as novidades…')
        if self.news_query is not None: return
        query = self.news_query = QProcess(self)
        commit = self.version_seen[0] if self.version_seen[1].strip() == version else None

        def finish(code):
            if self.news_query is not query: return
            self.news_query = None
            notes = read_notes(bytes(query.readAllStandardOutput()).decode(errors='replace')) if code == 0 else {}
            query.deleteLater()
            before = installed_version()
            # The address of the branch may still give the list of an older version, without what is new.
            if version in notes:
                self.news[version] = version_sections(notes, [
                    item for item in notes if newer_version(item, before) and not newer_version(item, version)])
            if self.operation_views.currentWidget() is not self.preview or not self.news_waiting(): return
            if version in self.news and version == self.published: self.preview.show_news(self.news[version])
            elif version != self.published: self.read_news(self.published)
            else: self.preview.tell('Não consegui buscar as novidades agora. Confira a internet e abra de novo.<br>'
                                    'Você já pode atualizar mesmo assim.')
        query.finished.connect(lambda code, _status: finish(code))
        query.errorOccurred.connect(lambda error: finish(1) if error == QProcess.FailedToStart else None)
        query.start('curl', ['-fsSL', '--proto', '=https', '--max-time', '20', '--max-filesize', str(4 * 1024 * 1024),
                             PUBLISHED_NOTES.format(commit or 'main')])

    def set_automatic(self, on):
        tray = load_tray()
        try: tray.set_automatic(on)
        except OSError as error: self.tell('Não foi possível salvar', error.strerror or str(error))
        else:
            if tray.background(): start_tray(tray)
        self.preview.automatic.setChecked(tray.automatic())
        if on and tray.automatic(): self.begin_automatic()

    def begin_automatic(self):
        """Just turned on: what is waiting starts now, without another click."""
        self.alone_failed = '', 0
        if self.published: self.update_by_itself()
        else: self.check_version(quiet=True)

    def show_changes(self):
        """What the last update of the Central brought, in its own record of the history."""
        if self.operation_busy() or self.pending_confirmation: return
        if self.pages.currentWidget() is not self.activity_page:
            self.activity_back = self.pages.currentWidget()
        self.filter_history('Central')
        for row in range(self.history_list.count()):
            path = self.history_list.item(row).data(Qt.UserRole)
            try: found = path and path != NEWS and version_after(read_record(Path(path))['text'])
            except OSError: continue
            if found:
                self.history_list.setCurrentRow(row); break
        self.pages.setCurrentWidget(self.activity_page)
        self.history_button.setChecked(True)

    def seen(self):
        """The person is looking at the Central: the green mark of the icon ends. True when there was one."""
        tray = load_tray()
        if tray is None or not tray.updated(): return False
        try: tray.UPDATED.unlink(missing_ok=True)
        except OSError: return False
        if tray.background(): start_tray(tray)
        return True

    def look(self):
        if not self.isActiveWindow() or self.process is not None: return
        tray = load_tray()
        mark = tray.updated() if tray is not None else {}
        # It updated itself with the window open and came back to the same page: say so here too.
        if self.seen() and mark and not self.notice.isVisible() and self.pages.currentWidget() is not self.activity_page:
            what = tray.changed_titles(mark['de'], mark['para'])
            self.show_notice('A Central se atualizou', '\n'.join(f'• {title}' for title in what[:4]) or 'Veja o que mudou nesta versão.',
                             (('Ver o que mudou', self.show_changes), ('Depois', lambda: None)))

    def updated_outside(self):
        """The icon beside the clock updated the Central while this window was opening."""
        self.show_published(None); self.show_version()
        if self.program_changed(): self.reopen_updated()
        else: self.refresh_programs()  # It may have brought a new program.

    def show_activity(self, *, followed=True):
        """Open the history; the Central brings the person to the kind of what it is doing."""
        if self.pending_confirmation:
            return
        if self.pages.currentWidget() is not self.activity_page:
            self.activity_back = self.pages.currentWidget()
            self.history_kind = self.live_kind() if followed and self.live_title else 'Tudo'
        self.filter_history(self.history_kind)
        self.pages.setCurrentWidget(self.activity_page)
        self.history_button.setChecked(True)

    def close_activity(self):
        if self.pages.currentWidget() is self.activity_page:
            known = isValid(self.activity_back) and self.pages.indexOf(self.activity_back) >= 0
            self.pages.setCurrentWidget(self.activity_back if known else self.home_page)

    def filter_history(self, kind):
        self.history_kind = kind
        for name, button in self.history_filters.items(): button.setChecked(name == kind)
        self.fill_history()
        self.show_update_controls()

    def running_guests(self):
        """What runs outside the operation of this window: the page Programas and the downloads of Ultron."""
        found = {}
        page = self.programs_page
        if page is not None and page.busy and page.work:
            found['programas'] = {'title': page.work, 'status': page.status.text(), 'text': page.details.toPlainText(), 'progress': page.meter}
        for key, data in running_downloads():
            progress = self.guest_meters.setdefault(key, Progress())
            progress.downloading, progress.done, progress.total, progress.peak = True, data['done'], data['total'], data['peak']
            progress.percent = min(99, int(data['done'] * 100 / data['total'])) if data['total'] else None
            progress.say(data['speed'])
            progress.speeds = [*progress.speeds, data['speed']][-Progress.POINTS:]
            found['download:' + key] = {'title': data['title'], 'status': data['text'], 'text': '\n'.join('==> ' + line for line in data['lines']),
                                        'progress': progress}
        self.guest_meters = {key: meter for key, meter in self.guest_meters.items() if 'download:' + key in found}
        return found

    def follow_guests(self):
        """Once a second: the list changes only when something begins or ends, and the bar all the time."""
        if self.pages.currentWidget() is self.activity_page: self.show_update_controls()
        if not self.isVisible(): return
        before, self.guests = self.guests, self.running_guests()
        changed = {key: guest['title'] for key, guest in before.items()} != {key: guest['title'] for key, guest in self.guests.items()}
        if changed: self.fit_navigation()
        if self.pages.currentWidget() is not self.activity_page: return
        item = self.history_list.currentItem()
        chosen = item.data(Qt.UserRole) if item is not None else ''
        if changed:
            ended = chosen in before and chosen not in self.guests
            # Whoever is reading an older record stays there; from the top of the list, the new download comes forward.
            self.fill_history(None if ended or self.history_list.currentRow() < 1 else chosen)
        elif chosen in self.guests:
            self.show_guest(chosen)
        for row in range(self.history_list.count()):
            item = self.history_list.item(row)
            guest = self.guests.get(item.data(Qt.UserRole))
            if guest: item.setText(f"{guest['title']}\n{self.guest_words(guest)}")

    @staticmethod
    def guest_words(guest):
        progress = guest['progress']
        return ' · '.join(filter(None, ('Em andamento', f'{progress.percent}%' if progress.percent is not None else '',
                                        speed_label(progress.speed) if progress.speed else '')))

    def show_guest(self, key):
        guest, view = self.guests[key], self.guest
        view.stage.setText(guest['title']); view.status.setText(guest['status'])
        view.show_progress(guest['progress'])
        if view.details.toPlainText() != guest['text'].rstrip('\n') or not view.details.toPlainText():
            view.details.setPlainText(guest['text'].rstrip('\n')); view.refresh()
            view.details.moveCursor(QTextCursor.MoveOperation.End)
        if self.operation_views.currentWidget() is not view:
            view.show_complete(False); self.operation_views.setCurrentWidget(view)

    def known_record(self, path):
        """The same file is not read again every time the list is filled."""
        info = path.stat()
        key = str(path), info.st_mtime_ns, info.st_size, time.localtime()[:3]
        if key not in self.read_before:
            self.read_before[key] = {name: value for name, value in read_record(path).items() if name != 'text'}
        return self.read_before[key]

    def fill_history(self, chosen=None):
        """`chosen` keeps the person in the record they are reading, when it is still in the list."""
        if self.history_folder is None:
            self.history_folder = logs_folder()
        records, separated, now = [], separated_records(self.history_folder), {}
        for saved, path in saved_records(self.history_folder, 700):
            try: record = self.known_record(path)
            except OSError: continue
            records.append((saved, path, record, shown_kind(record, path, self.history_folder, separated)))
        self.checks, self.live_checks = joined_checks(records, self.known_checks), ()
        inside = {path for paths in self.checks.values() for path in paths}
        records = [record for record in records if record[1] not in inside]
        waiting = any(kind == OLD_KIND for *_rest, kind in records)
        self.history_filters[OLD_KIND].setVisible(waiting)
        if self.history_kind == OLD_KIND and not waiting:
            self.history_kind = 'Tudo'; self.history_filters['Tudo'].setChecked(True)
        self.history_list.blockSignals(True)
        self.history_list.clear()
        kind = self.history_kind
        def also(place): return f' · {place}' if kind == 'Tudo' else ''
        if self.live_title and kind in ('Tudo', self.live_kind()):
            self.add_record(self.live_title, ('Em andamento' if self.live_state == 'running' else 'Agora há pouco') + also(self.live_kind()),
                            self.live_state, None)
        if self.news_waiting() and kind in ('Tudo', 'Central'):
            self.add_record(self.published_label, 'Veja o que muda antes de atualizar', 'new', NEWS)
        for key, guest in self.guests.items():
            if kind in ('Tudo', record_kind(guest['title'], 'Aplicativos')):
                self.add_record(guest['title'], self.guest_words(guest), 'running', key)
        started, finished = self.live_time
        for saved, path, record, place in records:
            if self.history_list.count() >= 80: break
            # The operation of this session is already the first one.
            if self.live_title and started <= saved <= (finished or time.time()) + 2 and (
                    record_kind(record['title'], path.parent.name) == self.live_kind()):
                self.live_checks = self.live_checks or self.checks.get(path, ())
                continue
            if kind in ('Tudo', place):
                self.add_record(record['title'], record['when'] + also(place), record['state'], path)
        self.history_list.blockSignals(False)
        if self.history_list.count():
            row = next((row for row in range(self.history_list.count())
                        if chosen is not None and self.history_list.item(row).data(Qt.UserRole) == chosen), 0)
            self.history_list.blockSignals(True); self.history_list.setCurrentRow(row); self.history_list.blockSignals(False)
            self.show_record(self.history_list.currentItem())
        else:
            self.record.stage.setText('Nada por aqui ainda' if kind == 'Tudo' else f'Nada em {kind}')
            self.record.status.setText('O que você fizer na Central aparece nesta lista.')
            self.record.details.clear(); self.record.show_complete(False)
            self.record.refresh()
            self.operation_views.setCurrentWidget(self.record)

    def add_record(self, title, when, state, path):
        item = QListWidgetItem(state_icon(state), f'{title}\n{when}')
        item.setData(Qt.UserRole, str(path) if path else '')
        item.setToolTip(item.text())
        self.history_list.addItem(item)

    def show_record(self, item, _previous=None):
        if item is None:
            return
        path = item.data(Qt.UserRole)
        if path == NEWS:
            self.show_news(); return
        if path in self.guests:
            self.show_guest(path); return
        if not path:
            if self.live_state == 'running': self.live.refresh()
            else: self.explain_live()
            self.operation_views.addWidget(self.live)
            self.operation_views.setCurrentWidget(self.live)
            return
        try:
            record = read_record(Path(path))
        except OSError:
            record = {'title': 'Arquivo indisponível', 'when': 'Ele foi movido ou apagado.', 'state': None,
                      'summary': '', 'text': '', 'saved': 0}
        self.record.stage.setText(record['title'])
        result = {'done': 'Concluído', 'failed': 'Não concluído', 'cancelled': 'Cancelado'}.get(record['state'])
        self.record.status.setText(f"{result} · {record['when']}" if result else record['when'])
        self.record.details.setPlainText(record['text'])
        self.record.show_complete(False)
        self.record.explain({**record, 'checks': self.checks.get(Path(path), ())}, self.history_folder)
        self.operation_views.setCurrentWidget(self.record)

    def target_author(self):
        """Who made the version being installed, from the list read on GitHub."""
        return authors(note for section in self.news.get(self.version_target, ()) for note in (*section['items'], *section['aside'])
                       if note.get('version') == self.version_target)

    def explain_live(self):
        if self.history_folder is None: self.history_folder = logs_folder()
        self.live.explain({'title': self.live_title, 'state': self.live_state, 'summary': self.status.text(),
                           'text': self.details.toPlainText().strip(), 'saved': self.live_time[0] or time.time(),
                           'previous': self.version_before, 'target': self.version_target, 'author': self.target_author(), 'checks': self.live_checks}, self.history_folder)

    def sync_tile(self, state, message, percent=None):
        tile = self.tile_of(self.action)
        if tile is not None:
            tile.set_state(state, message, percent)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_navigation()
        self.place_live()
        filters = list(self.history_filters.values())
        self.history_row.arrange(self.width() - 52, filters[:5], filters[5:], [])

    def fit_navigation(self):
        """In a small window these buttons get shorter."""
        wide = self.width() >= 830
        self.gear.setText('Configurações' if wide else '')
        self.history_button.setText(('Em andamento' if self.process is not None or self.guests else 'Histórico') if wide else '')
        updating = self.process is not None and self.action in ('central', 'callas')
        self.update_button.setText('Atualizando…' if updating else ('Central pausada' if wide else 'Pausada') if self.paused_until else
                                   'Atualizar' if not wide else self.published_label if self.published else 'Procurar atualização')
        for layout in (self.strip.layout(), self.titlebar.layout()): layout.activate()

    def follow_pause(self):
        """Read the pause chosen by the person; True while the Central keeps quiet about new versions."""
        tray = load_tray()
        # An update that stopped halfway still has to be finished.
        until = tray.paused_until() if tray is not None and not unfinished_update() else 0
        pauses = {PausePanel.what: until, SystemUpdatePanel.what: tray.paused_until(SystemUpdatePanel.what) if tray is not None else 0}
        if pauses != self.pauses:
            changed, self.pauses = until != self.pauses.get(PausePanel.what, 0), pauses
            if changed: self.show_published(None if until else self.published)
            self.show_pause()
            if self.programs_page is not None: self.programs_page.mark_newer()
        return bool(until)

    @property
    def paused_until(self): return self.pauses.get(PausePanel.what, 0)

    def show_pause(self):
        """The pauses in the button at the top, in their tools and in their panels."""
        until = self.paused_until
        self.update_button.setToolTip(f'Atualizações da Central pausadas até {pause_end(until, True)}. Clique para retomar.' if until else self.update_hint)
        for tile in getattr(self, 'buttons', ()):
            for kind in (PausePanel, SystemUpdatePanel):
                if kind.__name__ in tile.panels:
                    (free, paused), end = PAUSE_TEXTS[kind.__name__], self.pauses.get(kind.what)
                    tile.description = paused.format(pause_end(end)) if end else free
                    tile.set_state(tile.state, tile.message, tile.percent)
        for kind in (PausePanel, SystemUpdatePanel):
            panel = getattr(self, 'panels', {}).get(kind.__name__)
            if panel is not None and hasattr(panel, 'choices'): panel.refresh()

    def pause_updates(self, days, what='pausa_ate'):
        """Pause for these days, or resume with 0. Returns what went wrong, or ''."""
        if days and what == PausePanel.what and unfinished_update():
            return 'Uma atualização parou no meio. Termine em Continuar atualização e depois pause.'
        tray = load_tray()
        try: tray.set_pause(days, what)
        except (OSError, OverflowError) as error:
            return f'Não foi possível salvar: {getattr(error, "strerror", None) or error}'
        paused = self.follow_pause()
        if what != PausePanel.what: return ''
        if not paused:
            self.read_known_version()
            self.check_version()
        if tray.background(): start_tray(tray)  # The icon beside the clock follows at once.
        return ''

    def request_update(self):
        """The button at the top: look for a version or, when it already shows one, tell what it brings."""
        if self.published:
            self.update_now()
        else:
            self.check_version(asked=True)

    def update_now(self):
        """The person asked for the new version here, in the icon or in the notice: first, what it changes."""
        if self.process is not None and self.action in ('central', 'callas'):
            self.show_activity()
        elif not self.published:
            self.update_wanted = True
            self.check_version(asked=True)
        elif self.news_waiting():
            self.open_news()
        else:
            self.install_update()  # One that stopped halfway has nothing new to tell.

    def install_update(self):
        """The button below the news."""
        tray = load_tray()
        if tray is not None and tray.held(tray.UPDATE_LOCK):
            self.tell('A Central já está se atualizando', 'Ela começou sozinha, em segundo plano, e reabre quando terminar.')
        elif not self.published:
            self.update_now()
        elif self.page_busy():
            if not self.update_waiting:  # A page still reading something takes only a moment.
                self.update_waiting = True
                QTimer.singleShot(300, self, self.stop_waiting)
        else:
            self.finish_confirmation(False)
            self.notice.hide()
            self.start_update('callas' if unfinished_update() else 'central')

    def automatic_ready(self):
        """The automatic update is on and did not fail a short time ago with this version."""
        tray = load_tray()
        # A resume that failed is left to the person: it would fail again every hour.
        return (tray is not None and tray.automatic()
                and (self.alone_failed[0] != self.published
                     or (not unfinished_update() and time.monotonic() >= self.alone_failed[1])))

    def update_by_itself(self):
        """With the window open: the person stays in the page, and the new version opens in the same one."""
        tray = load_tray()
        resuming = bool(self.published and unfinished_update())
        # follow_pause() leaves the offer to continue on the screen during a pause; doing it alone waits for its end.
        if ((self.news_waiting() or resuming) and self.automatic_ready() and not tray.paused_until() and not self.operation_busy()
                and not self.pending_confirmation and not self.notice.isVisible() and QApplication.activeModalWidget() is None
                and not tray.held(tray.UPDATE_LOCK) and not tray.held(tray.SYSTEM_LOCK)):
            self.start_update('callas' if resuming else 'central', alone=True)

    def start_update(self, action, alone=False):
        """Followed in the history, and the page behind it stays the one the person was in."""
        place, panel = self.home_page.currentWidget(), self.open_panel
        self.start(action, stay=True, **({'alone': True} if alone else {}))
        if self.process is not None and self.action in ('central', 'callas'):
            self.from_top = True
            self.home_page.setCurrentWidget(place)
            self.open_panel = panel
            if not alone: self.show_activity()
            elif self.pages.currentWidget() is self.activity_page: self.fill_history()
            else: self.place_live()

    def stop_waiting(self):
        self.update_waiting = False
        self.install_update()

    def show_published(self, published):
        """The button is what tells about a new version; no question covers the window."""
        self.published = published
        name = version_name(published)
        self.published_label = ('Continuar atualização' if not newer_version(published, installed_version()) else
                                'Nova atualização' if name == version_name(installed_version()) else f'Nova versão {name}')
        self.fit_navigation()
        self.update_button.setObjectName('primary' if published else 'quiet')
        self.update_button.style().unpolish(self.update_button)
        self.update_button.style().polish(self.update_button)
        # While the window is being built, a version already known arrives before the history exists.
        if hasattr(self, 'preview') and self.pages.currentWidget() is self.activity_page and self.process is None:
            # Whoever is reading a record stays in it.
            item = self.history_list.currentItem()
            self.fill_history(item.data(Qt.UserRole) if item is not None else None)
        if hasattr(self, 'update_controls'): self.show_update_controls()

    def follow_known_version(self):
        """The version already announced, here or by the icon beside the clock, lights the button at once.

        Without this, the window opened with the old button until GitHub answered, and with the window open
        the notice of the icon could come up to a minute before the button."""
        tray = load_tray()
        if tray is None:
            return
        self.known_version = tray.ANNOUNCED
        try: self.known_version.parent.mkdir(parents=True, exist_ok=True)
        except OSError: pass
        self.known_watcher = QFileSystemWatcher([str(self.known_version.parent)], self)
        self.known_watcher.directoryChanged.connect(self.read_known_version)
        self.known_watcher.fileChanged.connect(self.read_known_version)
        self.read_known_version()

    def read_known_version(self, *_):
        path = str(self.known_version)
        if path not in self.known_watcher.files() and self.known_version.is_file():
            self.known_watcher.addPath(path)
        try: version = self.known_version.read_text(encoding='utf-8').strip()
        except (OSError, UnicodeError): return
        if self.paused_until: return
        if newer_version(version, self.published or installed_version()) and newer_version(version, installed_version()):
            self.show_published(version)

    def watch_version(self):
        paused = self.follow_pause()
        if any(self.pauses.values()): self.show_pause()  # The days of an open panel change at midnight.
        if self.process is None and not paused:
            self.check_version(quiet=True)

    def check_version(self, asked=False, quiet=False):
        """Ask GitHub, without blocking the window, whether a newer Central exists.

        A quiet check, made with the window already in use, also shows the notice of KDE."""
        if self.follow_pause():
            self.update_wanted = False
            if asked: self.show_panel(PausePanel)
            return
        running = self.version_query is not None
        self.version_asked = asked or (running and self.version_asked)
        self.version_quiet = quiet and (not running or self.version_quiet)
        if asked:
            self.update_button.setEnabled(False)
        if running:
            return

        def ask(url, limit, answer):
            query = self.version_query = QProcess(self)

            def finish(code):
                if self.version_query is not query:
                    return
                self.version_query = None
                text = bytes(query.readAllStandardOutput()).decode(errors='replace').strip()
                query.deleteLater()
                answer(code, text)
            query.finished.connect(lambda code, _status: finish(code))
            query.errorOccurred.connect(lambda error: finish(1) if error == QProcess.FailedToStart else None)
            query.start('curl', ['-fsSL', '--proto', '=https', '--max-time', '15', '--max-filesize', str(limit), url])

        def found(code, refs):
            commit = re.search(r'(?m)^[0-9a-f]{4}([0-9a-f]{40}) refs/heads/main$', refs) if code == 0 else None
            commit = commit[1] if commit else None
            if commit and commit == self.version_seen[0]:
                finish(0, self.version_seen[1])
            elif not commit and self.version_seen[0]:
                finish(1, '')  # The branch address could repeat an older answer than the one already known.
            else:
                ask(PUBLISHED_VERSION.format(commit or 'main'), 1024,
                    lambda code, published: finish(code, published, commit))

        def finish(code, published, commit=None):
            if code == 0 and commit:
                self.version_seen = (commit, published)
            self.update_button.setEnabled(self.process is None)
            if self.follow_pause():  # Paused while GitHub was answering.
                self.update_wanted = False
                return
            # Without internet, the Central opens normally and asks another time.
            if code == 0 and (newer_version(published, installed_version()) or unfinished_update()):
                if published != self.published:
                    self.show_published(published)
                    if newer_version(published, installed_version()) and not self.automatic_ready():
                        announce_version(published, self.version_quiet)
                if self.update_wanted:
                    self.update_wanted = False
                    self.update_now()
                else:
                    if self.operation_views.currentWidget() is self.preview and published not in self.news and self.news_waiting():
                        self.read_news(published)  # Now the exact commit is known, or the internet is back.
                    self.update_by_itself()
                return
            self.update_wanted = False
            if code == 0 and self.published:
                self.show_published(None)
            if self.version_asked and not self.notice.isVisible():
                self.show_notice(*(('Central atualizada', f'A versão {version_name(installed_version())} é a mais nova.') if code == 0 else
                                   ('Não consegui verificar', 'Confira a internet e tente de novo.')),
                                 (('Entendi', lambda: None),))
        ask(PUBLISHED_REFS, 1024 * 1024, found)

    def show_notice(self, title, text, options):
        self.pending_confirmation = None  # Another question takes the place of the one that was open.
        self.notice.setGeometry(self.frame.rect())
        self.notice.ask(title, text, options)
        # The window can still be moved, resized and closed.
        self.titlebar.raise_()

    def program_changed(self):
        installed = program_stamp()
        return installed is not None and installed != self.program

    def reopen_updated(self):
        """The person already asked for the update: open the new version alone, without interrupting other work."""
        if self.operation_busy() or QApplication.activeModalWidget() is not None:
            QTimer.singleShot(500, self, self.reopen_updated)
        else:
            self.reopen()

    def reopen(self):
        # Someone who minimized it to do something else does not get a window on top.
        os.environ[REOPENED_AS] = 'minimized' if self.isMinimized() else 'maximized' if self.isMaximized() else 'normal'
        os.environ[REOPENED_AT] = json.dumps(self.current_place())
        self.relaunch = True
        if not self.close():
            self.relaunch = False

    def current_place(self):
        """Where the person is, or was before the history: enough to come back here in another process."""
        page = self.active_page
        if page is None:
            area = next((title for title, area in self.areas.items() if area is self.home_page.currentWidget()), '')
            return {'area': area, 'panel': self.open_panel}
        if page is self.programs_page:
            config = next((name for name, inner in page.config_pages.items() if inner is page.stack.currentWidget()), '')
            return {'page': 'apps', 'shown': page.shown, 'search': page.search.text(), 'config': config}
        return {'page': type(page).__name__, 'category': self.category,
                'origin': self.settings_from if isinstance(page, SettingsPage) else ''}

    def return_to(self, text):
        """Open the page of current_place(). The new version may not have it: then the start screen stays."""
        try: place = json.loads(text)
        except ValueError: return
        if not isinstance(place, dict): return
        name = place.get('page')
        # Up to 4.0.16, the disks had a mark of their own and the other panels were pages.
        panel = 'DisksPanel' if place.get('storage') else place.get('panel') or name
        panel = next((kind for kind in (KernelDialog, NvidiaDialog, AmdDialog, IntelDialog, MesaDialog, SystemKernel,
                                        SystemDriver, DisksPanel, GamesPage, MonitorDialog, WindowsPage, RemotePage, PausePanel, SystemUpdatePanel,
                                        ProgramsUpdatePanel) if kind.__name__ == panel), None)
        if panel is not None:
            self.show_panel(panel)
            return
        if place.get('category') == 'apps':  # Voltar of this page goes to Programas.
            self.show_category('apps')
            self.remember_tab('apps')
        if name == 'apps':
            self.navigate('apps')
            page = self.programs_page
            if place.get('shown') in page.filters: page.show_only(place['shown'])
            page.search.setText(str(place.get('search') or ''))
            if place.get('updates'): self.open_updates()  # A page of its own up to 4.0.20.
            elif place.get('config'): self.return_to_config(place['config'])
        elif name == AppearancePage.__name__:
            self.navigate('appearance')
        elif name == SettingsPage.__name__:
            if self.open_page(SettingsPage) is not None and place.get('origin') in ('home', 'apps', 'appearance'):
                self.settings_from = place['origin']
        elif name:
            if name == UninstallDialog.__name__: self.open_page(UninstallDialog)
        elif place.get('area') in self.areas:
            self.open_area(place['area'])
        elif str(place.get('area')).startswith(('Jogos e vídeo', 'Kernel e Driver')):  # Its names up to 4.0.17.
            self.open_area(VIDEO_AREA)

    def return_to_config(self, name, attempts=60):
        """The settings of a program open when the list has arrived, if the person did not go elsewhere."""
        page = self.programs_page
        if self.active_page is not page or page.stack.currentWidget() is not page.content or not attempts: return
        app = next((app for app in page.apps if app['name'] == name), None)
        if app is None or page.busy or page.process is not None:
            QTimer.singleShot(200, self, lambda: self.return_to_config(name, attempts - 1))
        else:
            page.show_config(app)

    def operation_busy(self):
        return self.process is not None or self.page_busy() or self.programs_busy() or bool(self.panel_busy())

    def programs_busy(self):
        return bool(self.programs_page is not None and self.programs_page.busy)

    def page_busy(self):
        """The open page would be lost in the middle of its work. Programas is kept, so it can be left."""
        page = self.active_page
        return page is not None and page is not self.programs_page and bool(
            getattr(page, 'busy', False) or getattr(page, 'worker', None) is not None)

    def wait_for_operation(self):
        """Two installations at once would dispute the same files; say what is running."""
        if self.process is not None:
            name, end = self.live_title, f" Você também pode cancelar {'em Aparência' if self.action == GLASS_ACTION else 'pelo Histórico'}." if can_cancel(self.action) else ''
        elif self.programs_busy():
            name, end = 'O que você iniciou em Programas', ''
        elif self.panel_busy():
            name, end = self.panel_busy(), ''
        else:
            return False
        self.tell('Uma coisa de cada vez', f'{name} ainda não terminou. Espere terminar para começar outra.{end}')
        return True

    def cancel_operation(self):
        if self.process is None or self.cancelling or not can_cancel(self.action):
            return
        self.cancelling = True
        self.live.cancel_button.hide()
        tile = self.tile_of(self.action)
        if tile is not None:
            tile.cancel.hide()
        self.stage.setText('Cancelando…')
        self.status.setText('Esperando a etapa atual parar com segurança.')
        try:
            # The same as Ctrl+C in a terminal: it reaches what runs as administrator too.
            os.write(self.master, b'\x03')
        except OSError:
            pass
        QTimer.singleShot(20000, self, lambda process=self.process: self.stop_process(process))

    def stop_process(self, process):
        if self.process is process:
            try:
                os.killpg(process.pid, 15)
            except OSError:
                pass

    def open_page(self, page_type):
        if self.page_busy() or self.pending_confirmation: return None
        if self.active_page is not None:
            if isinstance(self.active_page, page_type): return self.active_page
            self.return_home(self.active_page)
        if page_type is NativeAppsDialog:
            self.preload_programs()
            page = self.programs_page
        else:
            page = self.build_page(page_type)
        self.active_page = page
        self.pages.setCurrentWidget(page)
        return page

    def build_page(self, page_type):
        page = page_type(self)
        page.controller = self
        if page_type is AppearancePage: page.follow_operation()
        page.setWindowFlags(Qt.Widget)
        page.setMinimumSize(0, 0)
        page.accepted.connect(lambda: self.return_home(page))
        if page_type in (NativeAppsDialog, AppearancePage):
            page.rejected.connect(lambda: self.navigate('home'))
        elif page_type is UninstallDialog and self.category == 'apps':
            page.rejected.connect(self.native_apps)
        elif page_type is SettingsPage:
            page.rejected.connect(lambda: self.navigate(self.settings_from, from_history=True))
        else:
            page.rejected.connect(lambda: self.return_home(page))
        self.pages.addWidget(page)
        return page

    def return_home(self, page=None):
        if self.page_busy() or self.pending_confirmation: return
        if page is not None and page is not self.active_page: return
        page = self.active_page
        self.pages.setCurrentWidget(self.home_page); self.active_page = None
        self.show_version()
        if page is not None and page is not self.programs_page:
            self.pages.removeWidget(page); page.deleteLater()

    def confirm_action(self, title, text, callback, affirmative='Continuar'):
        if self.pending_confirmation or self.page_busy(): return
        self.show_notice(title, text, ((affirmative, lambda: self.finish_confirmation(True)),
                                       ('Cancelar', lambda: self.finish_confirmation(False))))
        self.pending_confirmation = callback
        # Enter never starts something this important by itself.
        self.notice.buttons[-1].setFocus()

    def finish_confirmation(self, accepted):
        callback, self.pending_confirmation = self.pending_confirmation, None
        if callback is None: return
        self.notice.hide()
        if accepted: callback()

    def settings(self, *_):
        if self.pages.currentWidget() is self.activity_page:
            self.close_activity()
        if isinstance(self.active_page, SettingsPage):
            return
        origin = 'appearance' if isinstance(self.active_page, AppearancePage) else self.category
        if self.open_page(SettingsPage) is not None:
            self.settings_from = origin

    def monitors(self):
        self.show_panel(MonitorDialog)

    def preload_programs(self):
        if self.programs_page is None:
            self.programs_page = self.build_page(NativeAppsDialog)
            self.programs_page.refresh()

    def refresh_programs(self):
        if self.programs_page is not None:
            self.programs_page.refresh()

    def native_apps(self):
        page = self.open_page(NativeAppsDialog)
        if page is not None:
            page.close_config()
            self.show_category('apps')
            # Typing right after opening the tab already searches.
            page.search.setFocus()
            page.check_updates()

    def launch_desktop_action(self, action):
        if action == 'uninstall':
            return self.uninstall_apps()
        if action == 'files':
            return self.launch_command(('dolphin', 'xdg-open'), [str(Path.home())])

    def launch_command(self, candidates, arguments=()):
        executable = next((shutil.which(name) for name in candidates if shutil.which(name)), None)
        if not executable:
            self.tell('Aplicativo não encontrado', 'Instale um destes: ' + ' ou '.join(candidates) + '.')
            return False
        try:
            subprocess.Popen([executable, *arguments], start_new_session=True)
            return True
        except OSError as exc:
            self.tell('Não foi possível abrir', str(exc))
            return False

    def tell(self, title, text):
        self.show_notice(title, text, (('Entendi', lambda: None),))

    def launch_discover(self):
        return self.launch_command(('plasma-discover', 'discover'))

    def launch_system_settings(self, module=None):
        return self.launch_command(('systemsettings', 'systemsettings6'), [module] if module else [])


    def uninstall_apps(self): self.open_page(UninstallDialog)

    def graphics_entry(self):
        """One button for any computer; with two brands of video card, it asks which."""
        pages = {'AMD': AmdDialog, 'Intel': IntelDialog, 'NVIDIA': NvidiaDialog}

        def opened(_checked=False):
            vendors = graphics_vendors()
            if len(vendors) > 1:
                self.show_notice('Qual placa de vídeo?', 'Este computador tem mais de uma.', (
                    *((vendor, lambda page=pages[vendor]: self.show_panel(page)) for vendor in vendors),
                    ('Cancelar', lambda: None)))
            else:
                self.show_panel(pages[vendors[0]] if vendors else MesaDialog)
        opened.panels = tuple(page.__name__ for page in (*pages.values(), MesaDialog))
        opened.handles = 'nvidia', 'nvidia-repair', 'graphics'
        return 'Driver de vídeo', 'graphics-card', 'Versão e componentes para jogos', opened

    def codex(self, confirmed=False):
        if self.process is not None: return
        launcher = codex_launcher()
        existing = launcher.is_file() and os.access(launcher, os.X_OK)
        version = codex_installed_version() if existing else None
        needs_update = existing and version is not None and version < (1, 4, 0)
        if existing and not needs_update:
            try: subprocess.Popen([str(launcher)], start_new_session=True)
            except OSError as exc: self.tell('Codex', str(exc))
            return
        if not confirmed:
            title = 'Atualizar Codex' if needs_update else 'Instalar Codex'
            details = ('Atualizar o cliente para 1.4.0? Feche a janela atual do Codex antes de confirmar. '
                       'Conversas, anexos, microfone, login e preferências serão preservados. '
                       'A versão anterior do código será mantida em app.previous.' if needs_update else
                       'Baixar e instalar Codex no seu perfil e adicioná-lo ao menu KDE?\n\n'
                       'O ditado baixa um modelo de voz de aproximadamente 1,5 GB. '
                       'Depois, entre com sua própria conta ChatGPT.' +
                       (' O sistema pedirá senha somente se faltar alguma dependência.' if PORTABLE else ''))
            self.confirm_action(title, details, lambda: self.codex(True),
                                'Atualizar' if needs_update else 'Instalar')
            return
        self.start('codex')

    def start(self, action, confirmed=False, remove=(), stay=False, alone=False):
        if self.page_busy() or self.pending_confirmation or self.wait_for_operation(): return
        if not stay:
            self.return_home()
            if self.category == 'apps':
                self.show_category('home')
                self.remember_tab('home')
        command = action_command(action)
        if not Path(command[0]).is_file():
            self.tell('Função indisponível', 'O auxiliar desta função não está instalado: ' + command[0]); return
        if action.startswith('games:'): action = 'games'
        if action == 'sistema':
            self.follow_pause()
            if self.pauses[SystemUpdatePanel.what]:
                self.show_panel(SystemUpdatePanel); return
        if not confirmed and action == 'hd500':
            self.confirm_action(
                'HD500G — operação destrutiva',
                'ATENÇÃO: esta operação APAGA DEFINITIVAMENTE todos os arquivos da partição HD500G de 500 GB.\n\n'
                'O HD já apresentou erros físicos de leitura e 1 setor pendente. Nem uma formatação completa garante recuperação.\n\n'
                'A Central verificará modelo, UUID e tamanho para proteger seu NVMe do Arch, '
                'tentará regravar e examinar toda a partição, recriar ext4, corrigir a montagem e criar SteamLibrary. '
                'Se o disco continuar falhando, a execução será interrompida.\n\n'
                'Feche Steam e Dolphin usando esse HD antes de começar. Deseja realmente apagar e testar o HD500G?',
                lambda: self.start('hd500', True), 'APAGAR E TESTAR')
            return
        if not confirmed and action == 'sistema':
            title, text = (('Atualizar sistema', 'Executar a atualização pelo gerenciador nativo desta distribuição? Ela pode incluir kernel e drivers; no Bazzite e em sistemas atômicos, a nova imagem será aplicada após reiniciar.')
                            if PORTABLE else ('Atualizar sistema', 'Atualizar o sistema e os aplicativos? Esta função inclui kernel, com as proteções existentes do Callas OS.'))
            self.confirm_action(title, text, lambda: self.start(action, True)); return
        self.action, self.from_top, self.appearance_told, self.alone = action, False, False, alone
        try: self.before = package_state()
        except (OSError, subprocess.SubprocessError, RuntimeError): self.before = None
        self.reboot_pending = self.cancelling = self.attention = False; self.restart_panel.hide()
        for tile in self.buttons: tile.set_state(None)
        tile = self.tile_of(action)
        self.live_title = OPERATIONS.get(action, (tile.text() if tile is not None else 'Kernel e drivers', ''))[0]
        self.live_state, self.live_time = 'running', (time.time(), 0)
        self.history_kind = self.live_kind()  # Started with the history open, the filter goes along.
        self.version_before = ''.join(re.findall(r'^Central Callas OS (\d+\.\d+\.\d+)', version_label())) if action in ('central', 'callas') else ''
        self.version_target = (self.published or '') if self.version_before else ''
        # Known now, so an update that fails also says who made it.
        if self.version_target and self.version_target not in self.news: self.read_news(self.version_target)
        self.live.show_complete(False); self.live.choice.hide()
        self.removing, self.unused = remove, ()
        self.details.clear(); self.pending = ''; self.decoder.reset()
        self.progress = Progress(); self.reader = OutputReader(self.progress)
        self.full_since = 0
        if action in ('central', 'callas'):
            self.progress.follow_steps(CENTRAL_STEPS if action == 'central' else CALLAS_STEPS)
            self.live.counted = 0
        self.stage.setText('Baixando a atualização' if action in ('central', 'callas') else
                           self.live_title if action in ('clean', 'report', 'orphans') else
                           'Preparando as entradas assinadas' if action == 'secure-boot-prepare' else
                           'Preparando o HD500G' if action == 'hd500' else
                           'Preparando o download' if action == GLASS_ACTION else
                           'Preparando atualização' if action != 'games' else 'Preparando diagnóstico')
        self.status.setText('Preparando…' if action == 'central' else WAITING_TEXT)
        self.live.show_progress(self.progress)
        env = os.environ.copy()
        env['SUDO_ASKPASS'] = str(Path(__file__).resolve().with_name('callas-update-askpass'))
        env['PYTHONUNBUFFERED'] = '1'
        env['TERM'] = 'dumb'
        env['CALLAS_PROGRESS'] = '1'
        env.pop('CALLAS_KERNEL_UPDATE_CONTEXT', None)
        master, slave = pty.openpty()
        try:
            unprivileged = action in ('codex', 'central') or (PORTABLE and action in ('flatpaks', 'report', 'clean'))
            argv = command if unprivileged else ['/usr/bin/sudo', '-n' if alone else '-A', '--', *command]
            # With its own terminal, cancelling works like Ctrl+C, also through sudo.
            cancellable = can_cancel(action)
            if cancellable:
                argv = ['/usr/bin/setsid', '--ctty', *argv]
            self.process = subprocess.Popen(argv,
                stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=not cancellable, close_fds=True)
        except OSError as exc:
            os.close(master); self.bar.setRange(0, 100); self.bar.setValue(0)
            self.bar.hide()
            self.live_title = ''
            self.tell('Não foi possível iniciar', str(exc)); return
        finally: os.close(slave)
        self.master = master; os.set_blocking(master, False)
        self.notifier = QSocketNotifier(master, QSocketNotifier.Read, self)
        self.notifier.activated.connect(self.read_output)
        for button in (*self.buttons, self.update_button): button.setEnabled(getattr(button, 'opens_page', False))
        self.live.cancel_button.setVisible(cancellable)
        self.fit_navigation()
        if tile is not None:
            self.home_page.setCurrentWidget(self.areas[tile.area])
            tile.setEnabled(True)
            tile.cancel.setVisible(cancellable)
            self.sync_tile('running', WAITING_TEXT)
        self.live.refresh()
        self.open_panel = ''
        self.place_live()
        if isinstance(self.active_page, AppearancePage): self.active_page.follow_operation()
        if tile is None and not alone and not (
                self.told_in_appearance() and isinstance(self.active_page, AppearancePage)):
            # What has no button of its own is followed in the history page.
            self.show_activity()
        if action == 'codex':
            self.stage.setText('Instalando Codex')
            self.status.setText('Baixando o aplicativo e preparando o menu KDE. Acompanhe os detalhes.')
        self.timer.start()

    def read_output(self, *_):
        if self.master is None: return
        while True:
            try: data = os.read(self.master, 16384)
            except BlockingIOError: break
            except OSError as exc:
                if exc.errno == errno.EIO: self.notifier.setEnabled(False); break
                raise
            if not data:
                self.notifier.setEnabled(False); break
            text = self.reader.feed(self.decoder.decode(data).replace('^C', ''))
            self.pending = self.reader.pending
            self.details.moveCursor(QTextCursor.MoveOperation.End)
            self.details.insertPlainText(text)
            if not self.cancelling:
                # Prompts often have no terminating newline.
                last = (self.pending.strip() or self.reader.last).removeprefix('==> ')
                if self.progress.steps:
                    self.stage.setText('Baixando a atualização' if self.progress.floor < 16 else 'Instalando a atualização')
                    last = step_words(last)
                elif self.progress.stage: self.stage.setText(self.progress.stage)
                self.live.show_progress(self.progress)
                if last: self.status.setText(last[-180:])
            if self.action == 'orphans':
                if not self.unused and re.search(r'\[s/N\]\s*:?\s*$', self.pending):
                    # The window never leaves a question waiting: it removes only the same list the person saw.
                    self.unused = tuple(name for name, _about in orphan_packages(self.details.toPlainText()))
                    agreed = bool(self.unused) and self.unused == tuple(self.removing)
                    try: os.write(self.master, b's\n' if agreed else b'n\n')
                    except OSError: pass
            elif (self.action not in ('codex', 'hd500') and self.input_row.isHidden()
                    and re.search(r'\[[^][]{1,12}/[^][]{1,12}\]\s*:?\s*$|\([^()]{1,8}/[^()]{1,8}\)\s*:?\s*$|\?\s*$', self.pending)):
                self.input_row.show()
                if self.pages.currentWidget() is not self.activity_page: self.show_result()
                self.response.setFocus()
            self.live.refresh()

    def send_response(self):
        if self.master is None: return
        value = self.response.text()
        try: os.write(self.master, (value + '\n').encode())
        except OSError: return
        self.response.clear()
        self.input_row.hide()

    def poll(self):
        if self.process is None: return
        if self.process.poll() is None:
            self.progress.tick()
            if not self.cancelling: self.live.show_progress(self.progress)
            waiting = not self.details.toPlainText().strip()
            fast = f' · {speed_label(self.progress.speed)}' if self.progress.speed else ''
            self.sync_tile('running', WAITING_TEXT if waiting and not self.cancelling else self.stage.text() + fast, self.progress.percent)
            if isinstance(self.active_page, AppearancePage): self.active_page.follow_operation()
            return
        code = self.process.returncode
        self.read_output()
        if code == 0 and self.progress.steps and not self.cancelling and self.live.isVisible() and not (
                self.action == 'callas' and read_json_file(OS_RELEASE, {}).get('status') in ('pending', 'incomplete', 'incompatible-boot')):
            # The bar reaches 100% and stays there a moment before the result takes its place.
            self.progress.complete(); self.live.show_progress(self.progress)
            if self.live.counted >= 100: self.full_since = self.full_since or time.monotonic()
            if not self.full_since or time.monotonic() - self.full_since < .4: return
        self.details.moveCursor(QTextCursor.MoveOperation.End); self.details.insertPlainText(self.reader.rest())
        self.live.show_progress(None)
        self.timer.stop(); self.notifier.setEnabled(False); self.notifier.deleteLater(); self.notifier = None
        os.close(self.master); self.master = None; self.process = None
        for button in (*self.buttons, self.update_button): button.setEnabled(True)
        self.input_row.hide(); self.bar.setRange(0, 100); self.bar.hide(); self.live.cancel_button.hide()
        self.cancelling = self.cancelling and code != 0
        if self.action in ('sistema', 'nativos', 'callas', 'flatpaks', 'codex'):
            self.refresh_programs()
        if self.cancelling:
            self.stage.setText('Operação cancelada')
            self.status.setText('O que já tinha terminado foi mantido. Você pode começar de novo quando quiser.')
            self.record_operation(code)
            return
        if self.action == 'central' and code == NEEDS_SYSTEM and not PORTABLE:
            # The same answer goes on to the complete update, the only part that asks for the password.
            reached = self.progress.percent
            self.start_update('callas', self.alone)
            if self.process is not None:
                # The same update goes on: the bar does not go back to zero.
                self.progress.follow_steps(CALLAS_STEPS, reached)
                self.live.counted = reached
                self.live.show_progress(self.progress)
            return
        migration_status = read_json_file(OS_RELEASE, {}).get('status') if self.action == 'callas' else None
        if self.action == 'callas' or (self.action == 'central' and code == 0):
            self.show_version()
            # An update that did not change the window does not reopen it, and the icon beside the clock has to know.
            tray = load_tray()
            if tray is not None and tray.background(): start_tray(tray)
        if self.action == 'callas' and (code == 2 or (
                code == 0 and migration_status in ('pending', 'incomplete', 'incompatible-boot'))):
            self.reboot_pending = False
            self.restart_panel.hide()
            self.bar.setValue(0)
            self.stage.setText('Callas OS Update pendente')
            self.status.setText('O layout antigo do GRUB foi preservado. Consulte os detalhes.'
                                if migration_status == 'incompatible-boot'
                                else 'Consulte os detalhes e repita a atualização após resolver as pendências.')
            self.attention = True
        elif code == 0:
            self.bar.setValue(100); self.stage.setText('Concluído com sucesso')
            self.status.setText('Codex instalado. Abra pelo menu KDE ou pelo botão Codex.' if self.action == 'codex' else
                                'HD500G: testes e preparação concluídos. Leia os detalhes antes de usar o disco.' if self.action == 'hd500' else
                                'A função terminou. Você já pode escolher outra opção.')
            if self.action in ('central', 'callas'):
                self.show_published(None)
            if self.action == 'central':
                if self.program_changed():
                    self.status.setText('Central atualizada. Ela reabre sozinha na nova versão.')
                    QTimer.singleShot(0, self, self.reopen_updated)
                else:
                    self.status.setText('Atualização concluída. A Central não precisou reiniciar.')
                    self.refresh_programs()
            try: after = package_state()
            except (OSError, subprocess.SubprocessError, RuntimeError): after = None
            if self.action.startswith('graphics:'):
                self.status.setText('Pacotes Vulkan instalados. Reabra o menu do driver para copiar a opção do jogo.')
            if self.action == 'secure-boot-prepare':
                self.status.setText('Entradas assinadas prontas. Confira nos detalhes se o firmware já confia no certificado.')
                self.attention = True
            if self.action == 'clean':
                output = self.details.toPlainText()
                lines = [line for line in output.splitlines() if line.startswith('Limpeza segura concluída')]
                text = lines[-1].partition('. ')[2].partition(' Órfãos, VMs')[0] if lines else ''
                self.status.setText(text or 'O cache e as sobras antigas foram removidos.')
            if self.action == 'report':
                self.status.setText('É só uma consulta. Nada foi alterado.')
            if self.action == 'orphans':
                removed, count = '/usr/bin/pacman -R ' in self.details.toPlainText(), len(self.unused)
                self.status.setText('Não há nada para remover.' if not count else
                                    ('1 pacote removido.' if count == 1 else f'{count} pacotes removidos.') if removed else
                                    'A lista mudou desde a última consulta. Confira de novo.' if self.removing else
                                    'Nada foi removido. Alguns ainda podem ser úteis para você.')
                self.live.choice.setText('Remover este pacote' if count == 1 else f'Remover estes {count} pacotes')
                self.live.choice.setVisible(bool(count) and not removed)
            if self.action in ('clean', 'report', 'orphans'): self.stage.setText(self.live_title)
            if self.action == 'disks':
                self.status.setText('Consulte os detalhes para ver os volumes montados e os que precisam de atenção.')
            if self.action.startswith(('nvidia:', 'nvidia-repair:')):
                self.reboot_pending = True
                self.restart_panel.show()
                self.status.setText('Driver NVIDIA e boot verificados. Reinicie para carregar a versão escolhida.')
            if self.action.startswith(('kernel:', 'boot-profile:')):
                self.reboot_pending = True
                self.restart_panel.show()
                self.status.setText(
                    'Seleção aplicada. Reinicie para iniciar pelo perfil escolhido.'
                    if self.action.startswith('boot-profile:')
                    else 'Kernel e boot verificados. Reinicie pela entrada Arch do Callas OS.')
            if self.action == 'eac-setup':
                lines = self.details.toPlainText().splitlines()
                self.reboot_pending = 'CALLAS_EAC_REBOOT' in lines
                self.restart_panel.setVisible(self.reboot_pending)
                self.status.setText(lines[lines.index('CALLAS_EAC_REBOOT') - 1] if self.reboot_pending
                                    else 'O kernel do Fortnite já é o principal.')
            if self.action.startswith('cachyos-install:'):
                self.reboot_pending = 'CALLAS_CACHYOS_BOOTNEXT' in self.details.toPlainText().splitlines()
                self.restart_panel.setVisible(self.reboot_pending)
                self.status.setText(
                    'Kernel preparado. Reinicie para testar o perfil selecionado.'
                    if self.reboot_pending else
                    'Componentes preparados. Confira nos detalhes o estado do boot EAC antes de testar.')
                if not self.reboot_pending: self.attention = True
            if self.action in ('sistema', 'nativos', 'callas', 'flatpaks', 'dolphin-glass'):
                portable_reboot = (PORTABLE and (
                    'CALLAS_REBOOT_REQUIRED=1' in self.details.toPlainText().splitlines()
                    or reboot_needed(self.before, after, Path('/run/reboot-required').exists())))
                self.reboot_pending = (portable_reboot if PORTABLE else
                    self.action == 'sistema' or
                    reboot_needed(self.before, after, Path('/run/reboot-required').exists()))
                self.restart_panel.setVisible(self.reboot_pending)
                if self.action == GLASS_ACTION:
                    self.stage.setText('Vidro do Dolphin instalado')
                    self.status.setText('Reinicie o computador para o vidro aparecer.' if self.reboot_pending else
                                        'Feche e abra o Dolphin para ver.')
                elif PORTABLE and self.reboot_pending:
                    self.status.setText('Atualização preparada. Reinicie para iniciar pela nova versão do sistema.')
                elif PORTABLE:
                    self.status.setText('Atualização concluída. O sistema não solicitou reinicialização.')
                elif self.action == 'callas' and not self.reboot_pending:
                    # Apps and settings only: at most the Central itself has to open again.
                    self.status.setText('Atualização concluída. Não é preciso reiniciar o computador.')
                    if self.program_changed():
                        QTimer.singleShot(0, self, self.reopen_updated)
                elif self.action in ('sistema', 'callas'):
                    self.status.setText('Atualização concluída. ' + reboot_reason(self.before, after))
                elif after is None or self.before is None:
                    self.status.setText('Concluído. Não foi possível verificar automaticamente a necessidade de reinício.')
        elif code == 2 and self.action in ('nativos', 'flatpaks'):
            self.bar.setValue(0); self.stage.setText('Algumas atualizações ficaram pendentes')
            self.status.setText('Consulte os detalhes. Aplicativos podem aguardar a função Atualizar sistema.')
            self.attention = True
        else:
            self.bar.setValue(0); self.stage.setText('A operação não foi concluída')
            self.status.setText(f'Código {code}. Confira os detalhes; a autorização também pode ter sido cancelada.')
            if self.action == GLASS_ACTION:
                reason = next((line.strip() for line in reversed(self.details.toPlainText().splitlines()) if line.strip()), '')
                self.stage.setText('O vidro do Dolphin não foi instalado')
                self.status.setText('O resto do que você aplicou continua valendo. '
                                    + (f'Motivo: {reason[-180:]}' if reason else 'A autorização pode ter sido cancelada.'))
            self.attention = True
        self.record_operation(code)

    def record_operation(self, code):
        """Leave the result in the button and in the history; other distributions log it here."""
        category = OPERATIONS.get(self.action, ('', 'Manutenção'))[1]
        if self.action == 'central' and not PORTABLE:
            category = 'Callas OS Update'  # The folder that the logs of Callas OS already have for this.
        self.live_state = 'cancelled' if self.cancelling else 'done' if code == 0 else 'failed'
        self.fit_navigation()
        if PORTABLE or self.action == 'central':
            header = operation_record(self.live_title, code, self.status.text(), cancelled=self.cancelling, before=self.version_before,
                                      target=self.version_target, author=self.target_author())
            if not write_log(header + self.details.toPlainText(), category):
                self.status.setText(self.status.text() + ' Não foi possível salvar o log em Documentos.')
        self.live_time = (self.live_time[0], time.time())
        self.show_update_controls()
        short = ('Cancelado. Nada ficou pendente' if self.cancelling else
                 'Reinicie para concluir' if self.reboot_pending else
                 self.status.text().split('. ')[0].rstrip('.') if self.action == 'clean' and code == 0 else
                 time.strftime('Concluído às %H:%M') if code == 0 else 'Não concluído. Veja o motivo ' + ('abaixo' if self.result_area() else 'no Histórico'))
        self.sync_tile(self.live_state, short)
        if self.alone: self.finish_alone(code)
        appearance = isinstance(self.active_page, AppearancePage) and self.told_in_appearance()
        if appearance: self.active_page.operation_finished()
        if self.pages.currentWidget() is self.activity_page:
            self.show_activity()
        elif appearance or self.alone:
            pass  # The result is already in the page the person is in.
        elif self.active_page is None and self.home_page.currentWidget() is self.areas.get(self.result_area()):
            if code or self.reboot_pending: self.open_panel = ''
            self.place_live(); self.explain_live()
        elif (code and not self.cancelling) or self.reboot_pending or self.attention:
            if self.active_page is None:
                self.show_result()
            elif not self.notice.isVisible():
                # Someone is using another tab: say it without taking the page away.
                self.show_notice(f'{self.live_title}: {self.stage.text()[:1].lower()}{self.stage.text()[1:]}', self.status.text(),
                                 (('Ver detalhes', self.show_result), ('Depois', lambda: None)))

    def finish_alone(self, code):
        """Nobody was following: success is told by KDE, and a failure leaves the version offered at the top."""
        tray, version = load_tray(), installed_version()
        if code == 0 and newer_version(version, self.version_before):
            try: tray.mark_updated(self.version_before, version)
            except OSError: return
            command = tray.command()
            QProcess.startDetached(command[0], [*command[1:], '--atualizada', self.version_before, version])
            # Without a new window to open, whoever is here is told in this one.
            if not self.program_changed(): QTimer.singleShot(500, self, self.look)
        elif (code or self.attention) and self.published:  # Also one that ended well and is still incomplete.
            self.alone_failed = self.published, time.monotonic() + tray.RETRY
            announce_version(self.published, True)

    def defer_reboot(self):
        self.restart_panel.hide()
        self.status.setText('Reinício adiado. Você pode reiniciar depois pelo menu do KDE.')

    def restart(self):
        """The button is already the confirmation: the warning is beside it."""
        if not self.reboot_pending or self.process is not None: return
        result = subprocess.run(['/usr/bin/systemctl', 'reboot'], capture_output=True, text=True)
        if result.returncode: self.status.setText('Não foi possível reiniciar: ' + result.stderr)

    def open_logs(self):
        try:
            logs = logs_folder()
            logs.mkdir(parents=True, exist_ok=True)
            subprocess.Popen(['/usr/bin/xdg-open', str(logs)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc: self.tell('Não foi possível abrir a pasta', str(exc))

    def closeEvent(self, event):
        if self.operation_busy():
            if self.process is not None and can_cancel(self.action) and not self.cancelling:
                self.show_notice('Operação em andamento', f'{self.live_title} ainda não terminou.',
                                 (('Continuar', lambda: None), ('Cancelar operação', self.cancel_operation)))
            else:
                self.tell('Operação em andamento', 'Aguarde terminar antes de fechar a Central.')
            event.ignore()
        else:
            self.removable.stop()
            if self.programs_page is not None:
                self.programs_page.stop_catalog_query()
                self.programs_page.stop_check()
            event.accept()

# Options of the command line and what they ask to a window that is already open.
WINDOW_OPTIONS = {'--monitors': 'monitors', '--configuracoes': 'settings', '--atualizar': 'update', '--novidades': 'changes'}


# --- o Ultron usa a Central -------------------------------------------------------------------
# O assistente vê e aciona o que está na janela, como a pessoa faria, pelo mesmo canal que já abre a Central. Vale para
# qualquer área, também as novas: nada aqui conhece uma aba em particular. As perguntas da própria Central continuam valendo.

def control_name(widget):
    if isinstance(widget, (QComboBox, QSlider, QLineEdit)):
        own = widget.accessibleName() or widget.toolTip() or (widget.placeholderText() if isinstance(widget, QLineEdit) else '')
    else:
        own = widget.accessibleName() or widget.text().replace('&', '') or widget.toolTip()
    if not own:  # botões desenhados à mão levam o nome em etiquetas dentro deles
        own = ' '.join(label.text() for label in widget.findChildren(QLabel) if label.text())
    return ' '.join(re.sub(r'<[^>]+>', ' ', own).split())[:90]


def control_context(widget, own):
    """O título do quadro onde o controle está, para saber qual "Instalar" é qual."""
    parent = widget.parentWidget()
    for _ in range(3):
        if parent is None:
            break
        for label in parent.findChildren(QLabel):
            text = ' '.join(re.sub(r'<[^>]+>', ' ', label.text()).split())
            if text and not label.isHidden() and text != own:
                return text[:60]
        parent = parent.parentWidget()
    return ''


def central_controls(window):
    """(raiz, controles) do que a pessoa poderia usar agora: com uma pergunta aberta, só as respostas dela."""
    modal = QApplication.activeModalWidget()
    root = modal or (window.notice if not window.notice.isHidden() else window)
    found = []
    for widget in root.findChildren(QWidget):
        if not isinstance(widget, (QAbstractButton, QComboBox, QSlider, QLineEdit)) or not widget.isVisibleTo(root) or not widget.isEnabled():
            continue
        name = control_name(widget)
        if name:
            found.append((name, control_context(widget, name), widget))
    return root, found


def central_areas(window):
    """Name of each area, without small words -> (title, how to open it). The name of an area never loses to a search word."""
    areas = {title: lambda title=title: window.open_area(title) for title in window.areas}
    areas['Programas'] = lambda: window.navigate('apps')
    areas['Aparência'] = lambda: window.navigate('appearance')
    return {area_key(title): (title, open_it) for title, open_it in areas.items()}


def area_key(text):
    return ' '.join(word for word in re.findall(r'\w+', plain(text))
                    if word not in SEARCH_FILLERS | {'area', 'aba', 'pagina', 'central'})


def central_screen(window, wanted=''):
    root, controls = central_controls(window)
    words = re.findall(r'\w+', plain(wanted))
    if words:  # numa página cheia, como Programas, só o que foi procurado
        controls = [item for item in controls if all(word in plain(f'{item[0]} {item[1]}') for word in words)]
    rows = []
    for name, context, widget in controls[:90]:
        row = {'nome': name, **({'em': context} if context else {})}
        if isinstance(widget, QComboBox):
            row.update(valor=widget.currentText(), opcoes=[widget.itemText(index) for index in range(min(widget.count(), 20))])
        elif isinstance(widget, QSlider):
            row.update(valor=widget.value(), de=widget.minimum(), ate=widget.maximum())
        elif isinstance(widget, QLineEdit):
            row['valor'] = widget.text() if widget.echoMode() == QLineEdit.Normal else ''
        elif widget.isCheckable():
            row['ligado'] = widget.isChecked()
        rows.append(row)
    texts = []
    if not isinstance(window.active_page, RemotePage):  # ali aparecem o código e a chave de acesso pelo celular
        for label in root.findChildren(QLabel):
            text = ' '.join(re.sub(r'<[^>]+>', ' ', label.text()).split())
            if text and label.isVisibleTo(root) and text not in texts:
                texts.append(text[:200])
    page = window.active_page
    area = next((title for title, widget in window.areas.items() if widget is window.home_page.currentWidget()), '')
    named = {'NativeAppsDialog': 'Programas', 'AppearancePage': 'Aparência', 'SettingsPage': 'Configurações da Central'}
    kind = type(page).__name__
    return {'pagina': named.get(kind, kind) if page is not None else area or 'início', 'textos': texts[:60], 'controles': rows,
            'pergunta': root is not window}


def central_request(window, data):
    action, wanted = str(data.get('acao') or 'ver'), str(data.get('nome') or '')
    if action == 'novidades':
        try:
            notes = read_notes(installed_program().with_name('CHANGELOG.md').read_text(encoding='utf-8'))
        except OSError:
            notes = {}
        rows = [{'versao': number, 'data': date, 'feita_por': authors(items), 'mudancas': [f"{item['title']}: {item['text']}" for item in items][:8]}
                for number, (date, items) in list(notes.items())[:int(data.get('quantas') or 3)]]
        return {'instalada': installed_version(), 'versoes': rows}
    if action in ('abrir', 'acionar') and (window.isMinimized() or not window.isVisible()):
        window.showNormal()
    if action == 'inicio':
        window.return_home()
        window.show_cover()
    elif action == 'abrir':
        if window.page_busy() or window.pending_confirmation:
            return {'erro': 'a Central está ocupada ou com uma pergunta aberta'}
        area = central_areas(window).get(area_key(wanted))
        if area:
            QTimer.singleShot(0, window, area[1])
            return {'abriu': area[0], 'area': area[0]}
        asked = re.findall(r'\w+', plain(wanted))
        ranked = sorted((rank, index, finding) for index, finding in enumerate(window.findings()) if asked and (rank := finding.rank(asked)) is not None)
        if not ranked:
            return {'erro': 'não achei', 'areas': list(window.areas) + ['Programas', 'Aparência', 'Ajustes', 'Histórico']}
        ties = [finding.title for rank, _, finding in ranked if rank == ranked[0][0]]
        if ranked[0][0] >= 2 and len(ties) > 1:  # none of the words is in a name: asking beats guessing
            return {'erro': 'mais de um', 'parecidos': ties[:8]}
        QTimer.singleShot(0, window, ranked[0][2].open)
        return {'abriu': ranked[0][2].title, 'onde': ranked[0][2].place}
    elif action == 'acionar':
        controls = central_controls(window)[1]
        mine = plain(wanted)
        fits = [item for item in controls if plain(item[0]) == mine]
        if not fits:
            words = re.findall(r'\w+', mine)
            fits = [item for item in controls if words and all(word in plain(f'{item[0]} {item[1]}') for word in words)]
        if len(fits) != 1:
            return {'erro': 'não achei' if not fits else 'mais de um', 'parecidos': [f'{name} ({context})' if context else name
                                                                                for name, context, _ in (fits or controls)[:25]]}
        name, context, widget = fits[0]
        value = data.get('valor')
        value = '' if value is None else str(value)
        if isinstance(widget, QComboBox):
            index = next((index for index in range(widget.count()) if value and plain(value) in plain(widget.itemText(index))), -1)
            if index < 0:
                return {'erro': 'opção', 'opcoes': [widget.itemText(index) for index in range(widget.count())]}
            widget.setCurrentIndex(index)
            widget.activated.emit(index)
        elif isinstance(widget, QSlider):
            if not value.lstrip('-').isdigit():
                return {'erro': 'valor', 'de': widget.minimum(), 'ate': widget.maximum()}
            widget.setValue(int(value))
            widget.sliderReleased.emit()
        elif isinstance(widget, QLineEdit):
            if widget.echoMode() != QLineEdit.Normal:
                return {'erro': 'senha'}
            widget.setText(value)
        elif widget.isCheckable() and plain(value) in ('ligar', 'ligado', 'sim', 'marcar', 'desligar', 'desligado', 'nao', 'desmarcar'):
            if widget.isChecked() != (plain(value) in ('ligar', 'ligado', 'sim', 'marcar')):
                QTimer.singleShot(0, widget, widget.click)
        else:
            QTimer.singleShot(0, widget, widget.click)  # depois da resposta: uma pergunta na tela não segura o Ultron
        return {'acionou': name, **({'em': context} if context else {})}
    return central_screen(window, wanted if action == 'ver' else '')


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setFont(QFont('Noto Sans', 10))
    app.setPalette(central_palette())
    app.setStyleSheet(CENTRAL_STYLE)
    app.setWindowIcon(central_icon())
    QIcon.setThemeName('breeze-dark')
    app.setApplicationName('Central Callas OS'); app.setDesktopFileName(ID)
    if os.geteuid() == 0:
        QMessageBox.warning(None, 'Atualizador', 'Abra o atualizador com seu usuário normal.'); return 1
    if PORTABLE:
        try:
            check = subprocess.run([sys.executable, str(PORTABLE_HELPER), '--check-plasma'],
                                   capture_output=True, text=True, timeout=10, check=False)
            platform = portable_platform()
        except (OSError, subprocess.SubprocessError) as exc:
            QMessageBox.warning(None, 'Central Callas OS', str(exc)); return 1
        if check.returncode or not platform:
            message = check.stderr.strip() or check.stdout.strip() or 'Distribuição KDE Plasma não suportada.'
            QMessageBox.warning(None, 'Central Callas OS', message); return 1
    # A per-user lock prevents races; the socket activates the existing window.
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR', '/run/user/' + str(os.getuid())))
    lock = open(runtime / 'callas-update-gui.lock', 'a')
    name = 'callas-update-gui-' + str(os.getuid())
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        socket = QLocalSocket(); socket.connectToServer(name)
        if socket.waitForConnected(1500):
            requested = next((name for option, name in WINDOW_OPTIONS.items() if option in sys.argv[1:]), 'activate')
            socket.write(f"{requested}\n{os.environ.get('XDG_ACTIVATION_TOKEN', '')}".encode())
            socket.waitForBytesWritten(1000)
        return 0
    QLocalServer.removeServer(name)
    server = QLocalServer(); server.setSocketOptions(QLocalServer.UserAccessOption); server.listen(name)
    window = Window()
    actions = {'monitors': window.monitors, 'settings': window.settings, 'update': window.update_now, 'changes': window.show_changes}
    def activate():
        connection = server.nextPendingConnection()
        if connection:
            connection.waitForReadyRead(1000)
            requested, _, token = bytes(connection.readAll()).decode(errors='replace').partition('\n')
            if requested == 'ultron':
                try:
                    answer = central_request(window, json.loads(token))
                except Exception as error:  # um pedido estranho não derruba a Central
                    answer = {'erro': str(error)[:200]}
                connection.write(json.dumps(answer, ensure_ascii=False, default=str).encode())
                connection.waitForBytesWritten(2000)
                connection.disconnectFromServer()
                return
            connection.close(); connection.deleteLater()
            if requested == 'quit' and window.close(): return
            if requested == 'updated':
                window.updated_outside(); return
            if window.seen() and requested not in actions: requested = 'changes'
            if requested in actions: QTimer.singleShot(0, window, actions[requested])
            # Wayland only brings a window forward with the permission of the click.
            if token: os.environ['XDG_ACTIVATION_TOKEN'] = token
        if window.isMinimized() or not window.isVisible():
            window.showMaximized() if window.isMaximized() else window.showNormal()
        window.raise_(); window.activateWindow()
    server.newConnection.connect(activate)
    place = os.environ.pop(REOPENED_AT, '')
    if place:
        try: window.return_to(place)
        except Exception as error:  # Coming back to a page never stops the Central from opening.
            print(f'Não foi possível voltar para a página: {error}', file=sys.stderr)
    {'minimized': window.showMinimized, 'maximized': window.showMaximized}.get(
        os.environ.pop(REOPENED_AS, ''), window.show)()
    QTimer.singleShot(0, window, window.preload_programs)
    if not place and window.seen() and not any(option in sys.argv[1:] for option in WINDOW_OPTIONS):
        # Opened for the first time after it updated itself.
        QTimer.singleShot(0, window, window.show_changes)
    QTimer.singleShot(0, window, window.check_version)
    if WINDOWS_HELPER.is_file():
        # After an update, the script in the profile follows the new version.
        command = helper_command(WINDOWS_HELPER, '--renovar')
        QTimer.singleShot(2500, window, lambda: QProcess.startDetached(command[0], command[1:]))
    if EXTRAS_HELPER.is_file():
        # The Smart Video already installed also receives what the new version changed.
        video = helper_command(EXTRAS_HELPER, '--videos-renovar')
        QTimer.singleShot(5000, window, lambda: QProcess.startDetached(video[0], video[1:]))
    if APPEARANCE_HELPER.is_file():
        # The drawings of a new version show up without waiting for the next login.
        glass = helper_command(APPEARANCE_HELPER, 'refresh')
        QTimer.singleShot(7000, window, lambda: QProcess.startDetached(glass[0], glass[1:]))
    if not PORTABLE and Path(MONITORS_HELPER).is_file():
        # Overlays, login and lock screens follow the main screen without waiting for the next login.
        screens = helper_command(MONITORS_HELPER, '--session')
        QTimer.singleShot(4200, window, lambda: QProcess.startDetached(screens[0], screens[1:]))
    if not PORTABLE and BROWSER_HELPER.is_file():
        # Brave was open during the update: its settings are applied as soon as it closes.
        QTimer.singleShot(3000, window, lambda: QProcess.startDetached(str(BROWSER_HELPER), ['--user', '--when-closed']))
    if GAME_ICONS_HELPER.is_file():
        # Steam games that came from another disk receive their own icons in the shortcuts.
        icons = helper_command(GAME_ICONS_HELPER, '--iniciar')
        QTimer.singleShot(3500, window, lambda: QProcess.startDetached(icons[0], icons[1:]))
    QTimer.singleShot(3000, window, follow_epic)
    tray = load_tray()
    if tray is not None and tray.background(): start_tray(tray)
    for option, name in WINDOW_OPTIONS.items():
        if option in sys.argv[1:]: QTimer.singleShot(0, window, actions[name])
    code = app.exec()
    if window.relaunch:
        # The lock closes on exec, so the new version takes over this instance.
        os.execv(sys.executable, [sys.executable, str(installed_program())])
    return code

if __name__ == '__main__':
    if '--update-installed-codex' in sys.argv[1:]:
        try: sys.exit(auto_update_installed_codex())
        except Exception as exc:
            print('Falha na atualização opcional do Codex: ' + str(exc), file=sys.stderr)
            sys.exit(1)
    elif '--update-codex-program' in sys.argv[1:]:
        try:
            current = codex_installed_version()
            target = tuple(map(int, CODEX_TARGET_VERSION.split('.')))
            if current is None:
                raise ValueError('A instalação atual do Codex não tem uma versão identificável.')
            if current >= target:
                print('Codex já está atualizado.')
            else:
                if codex_running_for_user():
                    raise ValueError('Feche o Codex antes de atualizar.')
                if not install_codex(app_only=True):
                    raise ValueError('Atualização adiada: o Codex foi aberto durante o download.')
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
    elif '--update-central' in sys.argv[1:]:
        try: sys.exit(update_central())
        except subprocess.SubprocessError as exc:
            detail = (getattr(exc, 'stderr', None) or b'').decode(errors='replace').strip()
            print('Não foi possível baixar a Central. Confira a internet e tente de novo.\n' + detail, file=sys.stderr)
            sys.exit(1)
        except Exception as exc:
            print('Não foi possível atualizar a Central: ' + str(exc), file=sys.stderr)
            sys.exit(1)
    elif '--atualizar-sozinha' in sys.argv[1:]:
        try: sys.exit(update_alone())
        except Exception as exc:
            print('A atualização automática não terminou: ' + str(exc), file=sys.stderr)
            sys.exit(1)
    elif '--install-codex' in sys.argv[1:]:
        try: install_codex()
        except Exception as exc:
            print('Não foi possível instalar Codex: ' + str(exc), file=sys.stderr)
            sys.exit(1)
    elif '--separar-historico' in sys.argv[1:]: sys.exit(separate_history(sys.argv[1:]))
    else: sys.exit(main())
