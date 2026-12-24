"""Início com a sessão e troca do Callas Baterias e do Solaar, sempre reversível."""
import os
from pathlib import Path
import shutil
import subprocess

from .estado import CONFIG, ESTADO, gravar

INICIO = CONFIG / 'autostart/callas-perifericos.desktop'
ANTIGOS = ('callas-baterias.desktop', 'io.github.pwr_solaar.solaar.desktop', 'solaar.desktop',
           'attackshark-tray.desktop', 'freewolf-battery.desktop')
OCULTO = '[Desktop Entry]\nType=Application\nName=Substituído pelo Callas Periféricos\nHidden=true\n'
COPIAS = ESTADO / 'antigos'
SISTEMA = Path('/etc/xdg/autostart')
FLATPAK = 'io.github.pwr_solaar.solaar'


def lancador():
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'callas-perifericos/callas-perifericos'


def inicia_sozinho():
    return INICIO.is_file()


def iniciar_sozinho(ligar):
    if ligar:
        gravar(INICIO, '[Desktop Entry]\nType=Application\nName=Callas Periféricos\n'
                       f'Exec="{lancador()}" --bandeja\nIcon=callas-perifericos\nTerminal=false\n')
    else:
        INICIO.unlink(missing_ok=True)


def comando(*argumentos):
    if shutil.which(argumentos[0]):
        try:
            subprocess.run(argumentos, stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            pass


def antigos_presentes():
    """Os que ainda abrem com a sessão. Um arquivo do usuário vale mais que o do sistema, e Hidden=true o desativa."""
    def abre(nome):
        for caminho in (CONFIG / 'autostart' / nome, SISTEMA / nome):
            if caminho.is_file():
                return 'Hidden=true' not in caminho.read_text(encoding='utf-8', errors='replace')
        return False
    return [nome for nome in ANTIGOS if abre(nome)]


def antigos_desligados():
    return (COPIAS / 'desligados').is_file()


def desligar_antigos():
    """Guarda cada início automático como estava e o oculta. Nenhum programa é desinstalado."""
    if antigos_desligados():
        return
    COPIAS.mkdir(parents=True, exist_ok=True)
    nomes = antigos_presentes()
    for nome in nomes:
        original = CONFIG / 'autostart' / nome
        if original.is_file():
            shutil.copy2(original, COPIAS / nome)
        else:
            (COPIAS / nome).unlink(missing_ok=True)
        gravar(original, OCULTO)
    gravar(COPIAS / 'desligados', '\n'.join(nomes))
    comando('systemctl', '--user', 'stop', 'callas-baterias.service')
    comando('flatpak', 'kill', FLATPAK)
    comando('pkill', '-u', str(os.getuid()), '-x', 'solaar')


def religar_antigos():
    if not antigos_desligados():
        return
    for nome in (COPIAS / 'desligados').read_text(encoding='utf-8').split():
        alvo = CONFIG / 'autostart' / nome
        if (COPIAS / nome).is_file():
            shutil.copy2(COPIAS / nome, alvo)
        elif alvo.is_file() and alvo.read_text(encoding='utf-8') == OCULTO:
            alvo.unlink()
    (COPIAS / 'desligados').unlink()
