"""O que a sessão gráfica faz com cliques muito rápidos.

A libinput trata um clique de 10 ms seguido de outro como defeito do botão e entrega um só, longo, enquanto a macro roda. A Central
grava a exceção para o X6 em QUIRKS, mas a sessão só lê esse arquivo quando começa.
"""
import os
from pathlib import Path

QUIRKS, PROC = Path('/etc/libinput/local-overrides.quirks'), Path('/proc')
SESSOES = {'kwin_wayland', 'gnome-shell', 'Xorg', 'Hyprland', 'sway', 'niri', 'labwc', 'river', 'cosmic-comp'}
MINIMO = 30  # ms; a libinput separa os cliques a partir de 25


def inicio_da_sessao():
    """Quando começou o programa que lê o mouse, ou None se ele não for conhecido."""
    inicios = []
    try:
        ligado = next(int(linha.split()[1]) for linha in (PROC / 'stat').read_text().splitlines() if linha.startswith('btime'))
        for pasta in PROC.iterdir():
            if pasta.name.isdigit():
                try:
                    if (pasta / 'comm').read_text().strip() in SESSOES:
                        campos = (pasta / 'stat').read_text().rpartition(')')[2].split()
                        inicios.append(ligado + int(campos[19]) / os.sysconf('SC_CLK_TCK'))
                except (OSError, ValueError, IndexError):
                    continue
    except (OSError, StopIteration, ValueError):
        return None
    return max(inicios, default=None)


def cliques_rapidos():
    """'sim', 'entrar' (falta sair da sessão e entrar de novo) ou 'nao' (falta atualizar pela Central)."""
    try:
        if 'Callas Attack Shark X6' not in QUIRKS.read_text(encoding='utf-8'):
            return 'nao'
        inicio = inicio_da_sessao()
        return 'sim' if inicio is None or QUIRKS.stat().st_mtime < inicio else 'entrar'
    except (OSError, UnicodeError):
        return 'nao'
