"""Alerta de bateria fraca: notificação do sistema e um som curto."""
from pathlib import Path
import shutil

from PySide6.QtCore import QProcess

from . import NOME
from .visual import LOGO, logo

LIMITE, REARME = 10, 15  # avisa aos 10%; só volta a avisar depois de passar de 15% ou ir para o cabo
SOM = Path(__file__).with_name('sons') / 'bateria-baixa.wav'
TOCADORES = ('pw-play', 'paplay', 'canberra-gtk-play', 'aplay')


def precisa(leitura):
    """O controle do Xbox só informa um nível, sem porcentagem: nele, o alerta vem em "baixa"."""
    if leitura.cabo or not leitura.ligado:
        return False
    return leitura.nivel <= LIMITE if leitura.nivel is not None else leitura.faixa in ('baixa', 'crítica')


def recuperou(leitura):
    return leitura.cabo or (leitura.nivel > REARME if leitura.nivel is not None else leitura.faixa not in ('baixa', 'crítica', ''))


def executar(central, programa, argumentos, terminou=None):
    processo = QProcess(central)
    processo.finished.connect(lambda *_: (terminou and terminou(bytes(processo.readAllStandardOutput())), processo.deleteLater()))
    processo.start(programa, argumentos)


def tocar(central):
    for nome in TOCADORES:
        if programa := shutil.which(nome):
            executar(central, programa, (['-f'] if nome.startswith('canberra') else []) + [str(SOM)])
            return


def avisar(central, aparelho, valor, som=True):
    titulo, corpo = f'{aparelho}: bateria em {valor}' if '%' in valor else f'{aparelho}: bateria {valor}', 'Está na hora de carregar.'
    if programa := shutil.which('notify-send'):
        # Urgente: fica na tela até ser fechada. O som é do aplicativo, então o do sistema fica de fora.
        executar(central, programa, ['--app-name', NOME, '--icon', str(LOGO), '--urgency', 'critical',
                                     '--hint', 'string:desktop-entry:callas-perifericos', '--hint', 'boolean:suppress-sound:true',
                                     '--action', 'default=Abrir', '--', titulo, corpo],
                 lambda saida: central.abrir('baterias') if saida.strip() == b'default' else None)
    else:
        central.bandeja.showMessage(titulo, corpo, logo(True))
    if som:
        tocar(central)
