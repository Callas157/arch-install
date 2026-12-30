"""O Ultron se atualiza sozinho ao abrir: a Central já traz a versão nova junto dela, faltava alguém pôr no lugar."""

import logging
import os
import re
import subprocess
import tarfile
from pathlib import Path

from . import PROGRAM, VERSION

log = logging.getLogger('ultron.callas')
DONE = '--atualizado'  # quem reabre depois da troca não tenta de novo, mesmo se ela falhou


def number(text):
    return tuple(int(part) for part in re.findall(r'\d+', text))


def central():
    """A pasta da Central: a que instalou o Ultron, ou os lugares de costume."""
    places = [Path('/usr/local/lib/callas-update'), Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'callas-central']
    try:
        places.insert(0, Path((PROGRAM / 'central').read_text(encoding='utf-8').strip()))
    except OSError:
        pass
    return next((place for place in places if (place / 'callas-extras.py').is_file() and (place / 'callas-ultron.tar.gz').is_file()), None)


def waiting():
    """A versão que a Central tem e ainda não foi para o lugar, ou ''."""
    try:
        with tarfile.open(central() / 'callas-ultron.tar.gz') as package:
            text = package.extractfile('app/callas_ultron/__init__.py').read().decode()
        found = re.search(r"^VERSION = '([\d.]+)'", text, re.M)[1]
        return found if number(found) > number(VERSION) else ''
    except (OSError, KeyError, TypeError, AttributeError, tarfile.TarError):
        return ''


def apply():
    """Instala pela própria Central. As bibliotecas que não mudaram ficam; costuma levar alguns segundos."""
    try:
        result = subprocess.run(['/usr/bin/python3', str(central() / 'callas-extras.py'), '--install', 'ultron'], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=1800)
    except (OSError, TypeError, subprocess.SubprocessError) as error:
        log.warning('Atualização: %s', error)
        return False
    log.info('Atualização: %s', 'pronta' if not result.returncode else result.stderr.strip()[-400:])
    return not result.returncode
