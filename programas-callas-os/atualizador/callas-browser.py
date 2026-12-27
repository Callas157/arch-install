#!/usr/bin/python3
"""Shared Brave/Origin policies and visual defaults, preserving personal data."""
import argparse
import configparser
import fcntl
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import tempfile
import time

VARIANTS = {'brave-bin': ('Brave-Browser', 'brave-flags.conf'),
            'brave-origin-bin': ('Brave-Origin', 'brave-origin-flags.conf')}
EXTENSIONS = {'ExtensionSettings': {name: {'installation_mode': 'normal_installed',
    'update_url': 'https://clients2.google.com/service/update2/crx'} for name in
    ('dlnejlppicbjfcfcedcflplfjajinajd', 'kdbmhfkmnlmbkgbabkdealhhbfhlmmon')}}
FRAMED, WAITING = 'brave-botoes.json', 'brave-pendente'
# Without GNOME, the default answer has only the close button, so the browser would hide the other two.
BUTTONS = "[org.gnome.desktop.wm.preferences]\nbutton-layout=':minimize,maximize,close'\n"
RECOMMENDED = dict(RestoreOnStartup=5, ShowHomeButton=True, HomepageIsNewTabPage=True, BookmarkBarEnabled=True)


def check_path(path):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Caminho simbólico preservado: ' + str(path))


def atomic(path, data, before=None, guard=None, mode=0o644):
    check_path(path); path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.callas-browser-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(data); stream.flush(); os.fsync(stream.fileno()); os.fchmod(stream.fileno(), mode)
        if before is not None:
            after = path.stat()
            if (before.st_ino, before.st_mtime_ns, before.st_size) != (after.st_ino, after.st_mtime_ns, after.st_size):
                raise RuntimeError('Preferências alteradas durante a configuração; arquivo preservado.')
        if guard and guard(): return False
        os.replace(temporary, path); return True
    finally: Path(temporary).unlink(missing_ok=True)


def visual(data, frame=True):
    # True: the browser draws its own buttons beside the tabs. False: the KDE title bar appears above them.
    if frame: data.setdefault('browser', {})['custom_chrome_frame'] = True
    data.setdefault('browser', {})
    data['browser']['show_home_button'] = True; data['homepage_is_newtabpage'] = True
    data.setdefault('bookmark_bar', {})['show_on_all_tabs'] = True
    data.setdefault('intl', {})['accept_languages'] = 'pt-BR,pt,en-US,en'
    data['intl']['selected_languages'] = 'pt-BR,pt,en-US,en'
    data.setdefault('tab_search', {})['pinned_to_tabstrip'] = True
    data.setdefault('everything_menu', {})['pinned_to_tabstrip'] = True
    actions = data.setdefault('toolbar', {}).setdefault('pinned_actions', [])
    if 'kActionTabSearch' not in actions: actions.append('kActionTabSearch')
    return data


def repair(path, guard=None, frame=True):
    check_path(path); before = path.stat() if path.exists() else None
    data = json.loads(path.read_text()) if before else {}
    if not isinstance(data, dict): raise ValueError('Preferências inválidas; arquivo preservado.')
    mode = stat.S_IMODE(before.st_mode) if before else 0o644
    return atomic(path, json.dumps(visual(data, frame), ensure_ascii=False, separators=(',', ':')) + '\n', before, guard, mode)


def window_buttons(root):
    """Default of the computer, so a browser opened before the Central already shows the three buttons."""
    schemas = root / 'usr/share/glib-2.0/schemas'; path = schemas / '90_callas-window-buttons.gschema.override'
    if not (schemas / 'org.gnome.desktop.wm.preferences.gschema.xml').is_file(): return
    if path.is_file() and path.read_text() == BUTTONS: return
    atomic(path, BUTTONS)
    try: subprocess.run(['glib-compile-schemas', str(schemas)], check=True, umask=0o022)
    except (OSError, subprocess.SubprocessError):
        path.unlink()  # Tried again next time.
        print('Aviso: os botões de minimizar e maximizar entram ao abrir a Central.')


def configure_system(root=Path('/')):
    # Both stable builds read this policy directory (including Origin).
    for relative, data in (('managed/callas-bonjourr.json', EXTENSIONS), ('recommended/callas-defaults.json', RECOMMENDED)):
        atomic(root / 'etc/brave/policies' / relative, json.dumps(data, indent=2) + '\n')
    for package in VARIANTS:
        folder = root / 'opt' / package
        if folder.is_dir(): repair(folder / 'initial_preferences')
    window_buttons(root)


def running(package, proc=Path('/proc')):
    for process in proc.iterdir():
        if not process.name.isdecimal(): continue
        try:
            if process.stat().st_uid != os.getuid(): continue
            args = (process / 'cmdline').read_bytes().split(b'\0')
            command = os.fsdecode(args[0]) if args else ''
        except (FileNotFoundError, ProcessLookupError, PermissionError): continue
        try: executable = os.readlink(process / 'exe')
        except (FileNotFoundError, ProcessLookupError, PermissionError): executable = command
        if any(value.startswith('/opt/' + package + '/') for value in (command, executable)): return True
        if executable.startswith(('/opt/brave-bin/', '/opt/brave-origin-bin/')): continue
        if command == 'brave' and not executable.startswith('/'): return True
        launcher = 'brave-origin' if package == 'brave-origin-bin' else 'brave'
        if not command.startswith('/opt/') and Path(command).name in (launcher, launcher + '-browser'): return True
    return False


def state_file(name, home=None):
    return (home or Path.home()) / '.local/state/callas-central' / name


def framed(home):
    """Profiles that already received their own buttons: from then on, the choice made in the browser stays."""
    try: value = json.loads(state_file(FRAMED, home).read_text())
    except (OSError, ValueError): return []
    return value if isinstance(value, list) else []


def configure_user(home=None, config=None):
    home = home or Path.home(); config = config or home / '.config'; pending = False
    for package, (profile, flags) in VARIANTS.items():
        path = config / flags; check_path(path)
        lines = path.read_text().splitlines() if path.exists() else []
        lines = [line for line in lines if not line.startswith('--lang=')]
        if '--password-store=kwallet6' not in lines: lines.append('--password-store=kwallet6')
        lines.append('--lang=pt-BR'); atomic(path, '\n'.join(lines) + '\n', mode=0o600)
        folder = config / 'BraveSoftware' / profile
        preferences = [p / 'Preferences' for p in folder.iterdir()
                       if p.is_dir() and (p.name == 'Default' or p.name.startswith('Profile ')) and (p / 'Preferences').exists()] if folder.exists() else []
        if not preferences: continue
        if running(package):
            print(profile + ' aberto: perfil preservado; o ajuste entra quando ele for fechado.'); pending = True; continue
        for pref in preferences:
            done = framed(home)
            if not repair(pref, guard=lambda: running(package), frame=str(pref) not in done): pending = True
            elif str(pref) not in done: atomic(state_file(FRAMED, home), json.dumps([*done, str(pref)]) + '\n')
    waiting = state_file(WAITING, home)
    if pending: atomic(waiting, '')
    else: waiting.unlink(missing_ok=True)
    return pending


def finish(home=None, config=None, pause=1, farewell=8):
    """What an open browser left for later: the Central calls this, and it waits for the browser to close.

    An open browser writes its own preferences when it closes, so nothing changed before that would last."""
    waiting = state_file(WAITING, home)
    if not waiting.is_file(): return False
    with open(waiting.with_name(WAITING + '.lock'), 'w') as lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: return True  # Another one is already waiting.
        limit, before = [], None
        # At the end of the session the browser closes together with this: give it time to save.
        signal.signal(signal.SIGTERM, lambda *_: limit or limit.append(time.monotonic() + farewell))
        while waiting.is_file():
            # One of the two may close while the other stays open.
            still = {package for package in VARIANTS if running(package)}
            if (still != before or not still) and not configure_user(home, config): return False
            before = still
            if limit and time.monotonic() > limit[0]: return True
            time.sleep(pause)
    return False


def default_browser(config, desktop='brave-origin.desktop'):
    # Clean installation only; Update never changes the user's browser choice.
    for path, section, values in (
        (config / 'mimeapps.list', 'Default Applications', {key: desktop for key in
            ('x-scheme-handler/http', 'x-scheme-handler/https', 'text/html', 'application/xhtml+xml')}),
        (config / 'kdeglobals', 'General', {'BrowserApplication': desktop})):
        check_path(path)
        parser = configparser.ConfigParser(interpolation=None, strict=False); parser.optionxform = str
        if path.exists(): parser.read_string(path.read_text())
        if not parser.has_section(section): parser.add_section(section)
        for key, value in values.items(): parser.set(section, key, value)
        import io
        stream = io.StringIO(); parser.write(stream); atomic(path, stream.getvalue(), mode=0o600)


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--system', action='store_true')
    parser.add_argument('--user', action='store_true')
    parser.add_argument('--when-closed', action='store_true')
    default = parser.add_mutually_exclusive_group()
    default.add_argument('--default-origin', action='store_true')
    default.add_argument('--default-brave', action='store_true')
    args = parser.parse_args()
    if args.system and not args.user and not (args.default_origin or args.default_brave):
        if os.geteuid() != 0: raise ValueError('Requer autorização administrativa.')
        configure_system(); return 0
    if args.user and not args.system:
        if os.geteuid() == 0: raise ValueError('Configure o perfil como usuário normal.')
        config = Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config')))
        if args.when_closed: return 2 if finish(config=config) else 0
        pending = configure_user(config=config)
        if args.default_origin or args.default_brave:
            applications = Path('/usr/share/applications')
            variants = ('brave-origin.desktop', 'brave-browser.desktop') if args.default_brave else ('brave-origin.desktop',)
            desktop = next((name for name in variants if (applications / name).is_file()), None)
            if desktop is None:
                raise RuntimeError('Brave não está instalado; padrão anterior preservado.')
            default_browser(config, desktop)
        return 2 if pending else 0
    raise ValueError('Use --system ou --user [--default-brave]')


if __name__ == '__main__':
    try: raise SystemExit(main())
    except Exception as error:
        print(str(error)); raise SystemExit(1)
