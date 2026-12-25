"""FreeWolf F75 (Shinetek). O receptor responde à consulta de bateria; no cabo ele vira outro USB."""
import time

from .aparelho import Aparelho
from .hid import Hidraw, localizar, trafego

VID, RECEPTOR, CABO, INTERFACE = 0x1A2C, 0x8FFF, 0xA073, 0
CONSULTA = bytes.fromhex('00aa55cc330e') + bytes(59)
BRILHO, VELOCIDADE, CORES = 4, 4, 8  # brilho e velocidade vão de 0 a 4; a última cor é o arco-íris
FIXO, ESTRELAS, ESPECTRO = 6, 1, 4
EFEITOS = 20
# Minutos até o RGB apagar -> opção do teclado, que só conhece 2, 15 e 30. Em 5, 8 e 10 ele fica em 15, e o app apaga antes.
REPOUSO = {2: 1, 5: 2, 8: 2, 10: 2, 15: 2}
PELO_APP = (5, 8, 10)


def interpretar(dados):
    if len(dados) >= 6 and dados[:5] == CONSULTA[1:6] and dados[5] <= 100:
        return dados[5]
    return None


def pacote_luz(efeito, brilho, velocidade, cor):
    """O teclado só aceita os quatro juntos. Fora da faixa conhecida, nada é montado."""
    for valor, limite in ((efeito, EFEITOS), (brilho, BRILHO + 1), (velocidade, VELOCIDADE + 1), (cor, CORES)):
        if not 0 <= valor < limite:
            raise ValueError('Ajuste de luz inválido.')
    return (bytes.fromhex('00aa55cc3307') + bytes((efeito, brilho, velocidade, 0, cor))).ljust(65, b'\0')


def pacote_repouso(minutos):
    if minutos not in REPOUSO:
        raise ValueError('Tempo inválido.')
    return (bytes.fromhex('00aa55cc330c') + bytes((REPOUSO[minutos],))).ljust(65, b'\0')


class Teclado(Aparelho):
    chave, nome, pausa = 'teclado', 'FreeWolf F75', 1.0

    def __init__(self, *argumentos):
        super().__init__(*argumentos)
        self.proxima, self.anterior, self.consultado, self.contador = 0.0, None, 0.0, None
        self.pacotes, self.uso, self.ignorar, self.tentar = [], time.monotonic(), 0.0, 0.0

    def consultar(self, caminho):
        porta = Hidraw(caminho)
        try:
            porta.escrever(CONSULTA)
            return porta.ate(1.5, interpretar)
        finally:
            porta.fechar()
            self.ignorar = time.monotonic() + 3

    def luz(self):
        """Última luz enviada por aqui, ou None: o teclado não informa a que está em uso."""
        return self.memoria.ler('teclado_luz')

    def definir_luz(self, luz):
        self.enviar(pacote_luz(**luz))
        self.memoria.por('teclado_luz', luz)
        self.memoria.por('teclado_apagado', False)
        self.uso = time.monotonic()

    def repouso(self):
        return self.memoria.ler('teclado_minutos')

    def definir_repouso(self, minutos):
        if minutos in PELO_APP and not self.luz():
            raise OSError('Escolha primeiro um efeito: é ele que volta quando você usar o teclado de novo.')
        self.enviar(pacote_repouso(minutos))
        self.memoria.por('teclado_minutos', minutos)
        self.uso = time.monotonic()

    def em_uso(self, agora):
        """Uma tecla gera ao menos dois pacotes em 3 s; parado, o teclado manda só um aviso a cada 5 s. Nada é enviado."""
        if agora < self.ignorar:  # a consulta do próprio app também conta como tráfego
            self.pacotes = []
            return False
        total = sum(trafego(caminho) or 0 for pid in (CABO, RECEPTOR) if (caminho := localizar(VID, pid, INTERFACE)))
        self.pacotes = [(quando, valor) for quando, valor in self.pacotes if agora - quando <= 3.5 and valor <= total] + [(agora, total)]
        return total - self.pacotes[0][1] >= 2

    def descansar(self, agora):
        """Apaga no tempo escolhido, com o brilho no nível zero, e devolve a mesma luz na primeira tecla."""
        usando, luz, apagado = self.em_uso(agora), self.luz(), self.memoria.ler('teclado_apagado', False)
        if usando:
            self.uso = agora
        if not luz or agora < self.tentar:
            return
        minutos = self.repouso()
        apagar = not apagado and minutos in PELO_APP and luz['brilho'] and self.leitura.ligado and agora - self.uso >= minutos * 60
        if apagar or apagado and usando:
            try:
                self.enviar(pacote_luz(**{**luz, 'brilho': 0} if apagar else luz))
                self.memoria.por('teclado_apagado', bool(apagar))
            except OSError:
                self.tentar = agora + (15 if apagar else 2)

    def desconectar(self):
        if self.fim.is_set() and self.luz() and self.memoria.ler('teclado_apagado', False):
            try:  # sem o app aberto, ninguém acenderia de novo
                self.enviar(pacote_luz(**self.luz()))
                self.memoria.por('teclado_apagado', False)
            except OSError:
                pass  # acende na primeira tecla da próxima vez que o app abrir

    def enviar(self, pacote):
        """Só a ligação escolhida na chave do teclado responde; o ajuste vai por ela, uma vez, e o teclado não confirma."""
        for pid in (CABO, RECEPTOR):
            caminho = localizar(VID, pid, INTERFACE)
            if caminho and self.consultar(caminho) is not None:
                time.sleep(0.1)  # intervalo do programa oficial depois de uma resposta
                porta = Hidraw(caminho)
                try:
                    porta.escrever(pacote)
                finally:
                    porta.fechar()
                return
        raise OSError('O teclado não respondeu, e nada foi alterado. Aperte uma tecla e tente de novo.')

    def passo(self):
        cabo, receptor = (localizar(VID, pid, INTERFACE) for pid in (CABO, RECEPTOR))
        caminho = cabo or receptor
        if caminho != self.anterior:
            self.anterior, self.proxima = caminho, 0.0
        if caminho is None:
            self.atualizar(ligado=False, cabo=False, receptor=False, nota='')
            return
        self.descansar(time.monotonic())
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
