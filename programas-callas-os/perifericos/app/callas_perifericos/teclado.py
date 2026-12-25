"""FreeWolf F75 (Shinetek). O receptor responde à consulta de bateria; no cabo ele vira outro USB."""
import time

from .aparelho import Aparelho
from .hid import Hidraw, localizar, trafego

VID, RECEPTOR, CABO, INTERFACE = 0x1A2C, 0x8FFF, 0xA073, 0
CONSULTA = bytes.fromhex('00aa55cc330e') + bytes(59)


def interpretar(dados):
    if len(dados) >= 6 and dados[:5] == CONSULTA[1:6] and dados[5] <= 100:
        return dados[5]
    return None


class Teclado(Aparelho):
    chave, nome, pausa = 'teclado', 'FreeWolf F75', 1.0

    def __init__(self, *argumentos):
        super().__init__(*argumentos)
        self.proxima, self.anterior, self.consultado, self.contador = 0.0, None, 0.0, None

    def consultar(self, caminho):
        porta = Hidraw(caminho)
        try:
            porta.escrever(CONSULTA)
            return porta.ate(1.5, interpretar)
        finally:
            porta.fechar()

    def passo(self):
        cabo, receptor = (localizar(VID, pid, INTERFACE) for pid in (CABO, RECEPTOR))
        caminho = cabo or receptor
        if caminho != self.anterior:
            self.anterior, self.proxima = caminho, 0.0
        if caminho is None:
            self.atualizar(ligado=False, cabo=False, receptor=False, nota='')
            return
        # Desligado, o receptor fica mudo: se algo chegou por ele, o teclado acordou e já pode ser consultado.
        acordou = not self.leitura.ligado and trafego(caminho) != self.contador and time.monotonic() - self.consultado > 4
        if time.monotonic() < self.proxima and not acordou:
            return
        nivel = None
        try:
            nivel = self.consultar(caminho)
        except OSError:
            if not cabo:
                self.proxima = time.monotonic() + 15
                raise
        finally:
            self.consultado, self.contador = time.monotonic(), trafego(caminho)
        # O receptor não alcança o teclado enquanto ele está em USB; aí vale a última carga conhecida.
        self.proxima = time.monotonic() + (60 if nivel is not None else 15)
        campos = {} if nivel is None else {'nivel': nivel, 'quando': self.agora()}
        nota = 'No cabo, o teclado não informou a carga: esta é a última conhecida.' if cabo and nivel is None else ''
        self.atualizar(ligado=bool(cabo) or nivel is not None, cabo=bool(cabo), receptor=True, nota=nota, **campos)
