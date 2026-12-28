"""Logitech G733 por HID++ 2.0, direto no receptor."""
import time

from .aparelho import Aparelho
from .hid import Hidraw, localizar

VID, PID, INTERFACE = 0x046D, 0x0AB5, 3
BATERIA, LUZES, RETORNO, EQUALIZADOR, BOTOES = 0x1F20, 0x8070, 0x8300, 0x8310, 0x8010
LIGAR = 0x02  # toque curto no botão de ligar/desligar; o fone manda 02 e, logo depois, 00
MARCA = 0x0B  # identifica as nossas perguntas; o Solaar usa outras
DESLIGADA, FIXA, RESPIRAR, CICLO = 0x00, 0x01, 0x0A, 0x03
TENSAO = ((4186, 100), (4067, 90), (3989, 80), (3922, 70), (3859, 60), (3811, 50), (3778, 40), (3751, 30),
          (3717, 20), (3671, 10), (3646, 5), (3579, 2), (3500, 0))
FAIXAS = (32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)


def porcentagem(milivolts):
    if milivolts >= TENSAO[0][0]:
        return 100
    for (alto, cima), (baixo, base) in zip(TENSAO, TENSAO[1:]):
        if milivolts >= baixo:
            return round(base + (cima - base) * (milivolts - baixo) / (alto - baixo))
    return 0


def carga(dados):
    """(porcentagem, carregando) ou None quando o fone está desligado."""
    if len(dados) < 3 or not dados[2] & 1:
        return None
    return porcentagem(int.from_bytes(dados[:2], 'big')), bool(dados[2] & 2)


def efeito_bytes(luz):
    """Os dez parâmetros do efeito, na ordem que o fone espera."""
    saida = bytearray(10)
    cor = bytes.fromhex(luz.get('cor', '0080ff'))
    periodo = max(1000, min(20000, int(luz.get('periodo', 5000)))).to_bytes(2, 'big')
    brilho = max(1, min(100, int(luz.get('brilho', 100))))
    match luz['efeito']:
        case 0x01:
            saida[:3] = cor
        case 0x0A:
            saida[:3], saida[3:5], saida[6] = cor, periodo, brilho
        case 0x03:
            saida[5:7], saida[7] = periodo, brilho
    return bytes(saida)


def efeito_lido(identificador, dados):
    luz = {'efeito': identificador}
    if identificador in (FIXA, RESPIRAR):
        luz['cor'] = dados[:3].hex()
    if identificador == RESPIRAR:
        luz.update(periodo=int.from_bytes(dados[3:5], 'big'), brilho=dados[6])
    if identificador == CICLO:
        luz.update(periodo=int.from_bytes(dados[5:7], 'big'), brilho=dados[7])
    return luz


class Fone(Aparelho):
    chave, nome = 'fone', 'Logitech G733'

    def __init__(self, *argumentos):
        super().__init__(*argumentos)
        self.porta, self.indices, self.zonas = None, {}, []
        self.proxima, self.reaplicar = 0.0, True
        # Só a volta de um desligamento visto aqui conta como "ligou": abrir o app com o fone ligado não fala nada.
        self.falar, self.apagado, self.falhas = lambda nivel, ao_ligar: None, False, 0

    def desconectar(self):
        if self.porta:
            self.porta.fechar()
        self.porta, self.indices, self.zonas = None, {}, []
        self.proxima, self.reaplicar = 0.0, True

    # --- HID++ ---

    def perguntar(self, indice, funcao, *parametros, espera=1.0):
        pedido = bytes([0x11, 0xFF, indice, funcao | MARCA, *parametros])
        self.porta.escrever(pedido + bytes(20 - len(pedido)))

        def aceita(dados):
            if dados[0] in (0x10, 0x11) and dados[2] in (0xFF, 0x8F) and dados[3:5] == pedido[2:4]:
                return b''
            if dados[0] == 0x11 and dados[2:4] == pedido[2:4]:
                return dados[4:]
            self.novidade(dados)
            return None
        resposta = self.porta.ate(espera, aceita)
        if not resposta:
            raise TimeoutError('O fone não respondeu. Ligue o fone e tente de novo.')
        return resposta

    def recurso(self, codigo):
        if codigo not in self.indices:
            indice = self.perguntar(0, 0x00, codigo >> 8, codigo & 0xFF)[0]
            if not indice:
                raise RuntimeError('Este fone não tem esse ajuste.')
            self.indices[codigo] = indice
        return self.indices[codigo]

    # --- bateria ---

    def novidade(self, dados):
        """O fone avisa sozinho quando liga, desliga ou muda de carga."""
        if dados[0] == 0x11 and dados[2] == self.indices.get(BATERIA) and dados[3] == 0x00:
            self.registrar(carga(dados[4:]))
        elif dados[0] == 0x11 and dados[2] == self.indices.get(BOTOES) and dados[3] == 0x00:
            if dados[4] & LIGAR and self.leitura.ligado:
                self.falar(self.leitura.nivel, False)
        elif not self.leitura.ligado:
            self.proxima = 0.0  # algo chegou de um fone tido como desligado: pergunta já, sem esperar 5 s

    def registrar(self, valor, certeza=True):
        if valor is None:
            # Uma resposta perdida no rádio não é um desligamento; duas seguidas são.
            self.falhas += 1
            self.apagado = self.apagado or certeza or self.falhas > 1
            self.reaplicar = True
            self.proxima = time.monotonic() + 5
            self.atualizar(ligado=False, cabo=False, receptor=True, nota='')
            return
        self.proxima = time.monotonic() + 60
        nivel, carregando = valor
        # A carga vem da tensão, que oscila alguns milivolts: fora da tomada, uma pequena subida é só ruído.
        atual = self.leitura.nivel
        if self.leitura.ligado and not carregando and atual is not None and atual - 2 < nivel < atual + 4:
            nivel = atual
        self.atualizar(nivel=nivel, ligado=True, cabo=carregando, receptor=True, quando=self.agora(), nota='')
        ligou, self.apagado, self.falhas = self.apagado, False, 0
        if ligou:
            self.falar(nivel, True)

    def conhecer_botoes(self):
        """Descobre uma vez onde chegam os avisos dos botões. Sem isso, o resto do fone funciona igual."""
        try:
            self.recurso(BOTOES)
        except RuntimeError:
            self.indices[BOTOES] = None

    def passo(self):
        if self.porta is None:
            caminho = localizar(VID, PID, INTERFACE)
            if caminho is None:
                self.atualizar(ligado=False, cabo=False, receptor=False, nota='')
                self.fim.wait(1)
                return
            self.porta = Hidraw(caminho)
        if (dados := self.porta.ler(0.3)) is not None:
            self.novidade(dados)
        if time.monotonic() < self.proxima:
            return
        try:
            self.registrar(carga(self.perguntar(self.recurso(BATERIA), 0x00)))
            if self.leitura.ligado:
                self.conhecer_botoes()
            if self.leitura.ligado and self.reaplicar:
                self.reaplicar = False
                self.restaurar()
        except (TimeoutError, RuntimeError):
            self.registrar(None, certeza=False)

    # --- ajustes ---

    def mapa_de_luzes(self):
        if not self.zonas:
            indice = self.recurso(LUZES)
            zonas = []
            for zona in range(self.perguntar(indice, 0x00)[0]):
                total = self.perguntar(indice, 0x10, zona, 0xFF)[3]
                zonas.append([int.from_bytes(self.perguntar(indice, 0x20, zona, n)[2:4], 'big') for n in range(total)])
            self.zonas = zonas
        return self.zonas

    def ler_tudo(self):
        indice = self.recurso(LUZES)
        luzes = []
        for zona, efeitos in enumerate(self.mapa_de_luzes()):
            dados = self.perguntar(indice, 0xE0, zona)
            luzes.append(efeito_lido(efeitos[dados[1]] if dados[1] < len(efeitos) else DESLIGADA, dados[2:]))
        faixas = self.perguntar(self.recurso(EQUALIZADOR), 0x20, 0)[1:11]
        salvo = self.memoria.ler('fone_ajustes', {})
        return {'luzes': salvo.get('luzes') or luzes,
                'equalizador': [valor - 256 if valor > 127 else valor for valor in faixas],
                'retorno': self.perguntar(self.recurso(RETORNO), 0x00)[0],
                'desligar': self.perguntar(self.recurso(BATERIA), 0x10)[0]}

    def lembrar(self, chave, valor):
        self.memoria.por('fone_ajustes', {**self.memoria.ler('fone_ajustes', {}), chave: valor})

    def definir_luzes(self, luzes):
        indice, zonas = self.recurso(LUZES), self.mapa_de_luzes()
        self.perguntar(indice, 0x80, 1)
        for zona, luz in enumerate(luzes[:len(zonas)]):
            if luz['efeito'] not in zonas[zona]:
                raise RuntimeError('O fone não tem esse efeito.')
            self.perguntar(indice, 0x30, zona, zonas[zona].index(luz['efeito']), *efeito_bytes(luz))
        self.lembrar('luzes', luzes)

    def definir_equalizador(self, valores):
        if len(valores) != len(FAIXAS) or any(not -12 <= valor <= 12 for valor in valores):
            raise ValueError('Equalizador inválido.')
        self.perguntar(self.recurso(EQUALIZADOR), 0x30, 0x02, *(valor & 0xFF for valor in valores))
        self.lembrar('equalizador', list(valores))

    def definir_retorno(self, valor):
        self.perguntar(self.recurso(RETORNO), 0x10, max(0, min(100, valor)))
        self.lembrar('retorno', valor)

    def definir_desligar(self, minutos):
        self.perguntar(self.recurso(BATERIA), 0x20, max(0, min(255, minutos)))
        self.lembrar('desligar', minutos)

    def restaurar(self):
        """O fone esquece as luzes ao desligar; volta só o que foi escolhido neste aplicativo."""
        salvo = self.memoria.ler('fone_ajustes', {})
        for chave, definir in (('luzes', self.definir_luzes), ('equalizador', self.definir_equalizador),
                               ('retorno', self.definir_retorno), ('desligar', self.definir_desligar)):
            if chave in salvo:
                definir(salvo[chave])
