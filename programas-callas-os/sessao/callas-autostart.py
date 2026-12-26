#!/usr/bin/python3
"""Start Steam/Discord with the session only after the person has opened them once.

Menu launchers remain unchanged. Each application leaves its own files in the profile
the first time it opens, and nothing else creates them: they are the only release.
Restarting the computer never releases an application that was not opened by hand.
"""
import os
from pathlib import Path
import subprocess
import sys

APPS = frozenset(('steam', 'discord'))


def opened_before(app):
    if app not in APPS: raise ValueError('Aplicativo inválido')
    if app == 'steam':
        # The Steam launcher creates these links before showing its first window.
        return any(os.path.lexists(Path.home() / '.steam' / name) for name in ('steam', 'root'))
    config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    if not config.is_absolute(): raise ValueError('XDG_CONFIG_HOME precisa ser absoluto')
    try:
        # callas-inicio-kde prepares settings.json before Discord has ever opened.
        return any(entry.name != 'settings.json' for entry in (config / 'discord').iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return False


def main():
    if os.geteuid() == 0 or len(sys.argv) < 3:
        raise ValueError('Uso interno do autostart do usuário')
    app, command = sys.argv[1], sys.argv[2:]
    if not opened_before(app):
        print('Callas OS: ' + app + ' só inicia com o sistema depois de ser aberto uma vez pelo menu.')
        return
    if app == 'steam':
        try:
            subprocess.run(['/usr/local/libexec/callas-steam-libraries'], check=True, timeout=8)
        except FileNotFoundError:
            pass
        except (OSError, subprocess.SubprocessError) as error:
            print('Bibliotecas Steam do Callas OS: ' + str(error), file=sys.stderr)
    os.execvp(command[0], command)


if __name__ == '__main__':
    try: main()
    except Exception as error:
        print('Autostart do Callas OS: ' + str(error), file=sys.stderr); sys.exit(1)
