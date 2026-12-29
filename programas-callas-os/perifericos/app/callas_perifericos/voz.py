"""Fala a carga do fone em português. As frases já vêm gravadas: não precisa de internet nem de programa de voz."""
from pathlib import Path
import shutil

from PySide6.QtCore import QObject, QTimer

from .alerta import executar

FRASES = Path(__file__).with_name('sons') / 'bateria'
MODELOS = {'masculina': 'Masculina', 'feminina': 'Feminina'}  # a pasta das frases e o nome na tela; a primeira é a padrão
FONE = 'Logitech_G733'  # parte do nome que o PipeWire e o PulseAudio dão à saída do fone
ESPERA = 1500  # ao ligar, o fone toca o próprio aviso e só depois recebe som do PC
INTERVALO = 4000  # maior que a frase mais longa: dois toques seguidos não sobrepõem a voz


def saida_do_fone(lista):
    """Nome da saída do G733 em `pactl list short sinks`, ou vazio."""
    for linha in lista.decode(errors='replace').splitlines():
        campos = linha.split('\t')
        if len(campos) > 1 and FONE in campos[1]:
            return campos[1]
    return ''


def comando(frase, saida, volume=100):
    """Tocador e opções. A voz sai no fone mesmo quando a saída padrão do PC é outra.

    O volume vai de 0 a 100 e só vale para a voz. Os dois tocadores ficam iguais ao controle de volume do sistema: o paplay já usa
    essa escala; o pw-play recebe a amplitude, que nela é o cubo."""
    parte = max(0, min(100, volume)) / 100
    for nome, destino, som in (('pw-play', '--target=', f'{parte ** 3:.4f}'), ('paplay', '--device=', str(round(parte * 65536)))):
        if programa := shutil.which(nome):
            return programa, [*([destino + saida] if saida else []), '--volume=' + som, str(frase)]
    return None


class Voz(QObject):
    def __init__(self, central):
        super().__init__(central)
        self.central = central
        self.ocupada = QTimer(self, singleShot=True, interval=INTERVALO)

    @property
    def modelo(self):
        escolhido = self.central.config.ler('voz_modelo')
        return escolhido if escolhido in MODELOS else next(iter(MODELOS))

    @property
    def volume(self):
        return self.central.config.ler('voz_volume', 100)

    def falar(self, nivel, ao_ligar=False):
        if nivel is None or self.ocupada.isActive() or not self.central.config.ler('voz', True):
            return
        self.ocupada.start()
        QTimer.singleShot(ESPERA if ao_ligar else 0, self, lambda: self.procurar(nivel))

    def procurar(self, nivel):
        if pactl := shutil.which('pactl'):
            executar(self.central, pactl, ['list', 'short', 'sinks'], lambda lista: self.tocar(nivel, saida_do_fone(lista)))
        else:
            self.tocar(nivel, '')

    def tocar(self, nivel, saida):
        if pedido := comando(FRASES / self.modelo / f'{max(0, min(100, nivel))}.ogg', saida, self.volume):
            executar(self.central, *pedido)
