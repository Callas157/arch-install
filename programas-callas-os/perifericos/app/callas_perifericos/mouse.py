"""Attack Shark X6 (Beken). Leitura e escrita dos blocos de ajuste, sem o programa do Windows.

Formato conferido com as notas de rust-shark, ATKsoft, attack-shark-x11-driver e attack-shark-r1-rs (MIT).
O relatório 0x10 inicia a gravação de firmware e não pode ser lido nem enviado: `_permitido` barra qualquer outro
relatório além dos listados aqui.
"""
from dataclasses import dataclass, field
import time

from .aparelho import Aparelho
from .estado import Leitura
from .hid import Hidraw, localizar
from .registro import Registro

VID, RECEPTOR, CABO, INTERFACE = 0x1D57, 0xFA60, 0xFA61, 2
DPI, LUZ, TAXA, BOTOES, MACRO, LICENCA = 0x04, 0x05, 0x06, 0x08, 0x09, 0xA0
BLOCOS = {DPI: 56, LUZ: 15, TAXA: 9, BOTOES: 59}       # tamanho declarado pelo fabricante
ENVIO = {DPI: 52, LUZ: 13, TAXA: 9, BOTOES: 59, MACRO: 64}  # tamanho aceito pela interface USB
SOMA = {DPI: 50, LUZ: 11, BOTOES: 57}                  # posição da soma de verificação
MACRO_LIDA, MAX_PASSOS, MAX_ESPERA = 131, 50, 50000
SILENCIO = 30.0
PRESENCA = 6.0  # o mesmo prazo do programa oficial
USO_MINIMO = 2 * 3600  # segundos sem fio para aprender o ritmo de descarga
RITMO_INICIAL = 1.0  # % por hora de uso até a primeira recarga ensinar o ritmo de verdade; o fabricante anuncia o dobro disso
LUZES = ((0, 'Desligada'), (1, 'Cor fixa'), (5, 'Cor de cada DPI'), (2, 'Respirar'), (4, 'Respirar trocando de cor'),
         (6, 'Respirar com a cor do DPI'), (3, 'Neon'), (7, 'Arco-íris'))
TAXAS = ((8, 125), (4, 250), (2, 500), (1, 1000))
VEZES, ATE_TECLA, SEGURANDO = 0, 1, 2
RITMO_CARGA = 40.0  # % por hora no cabo: a fabricante fala em 2 a 3 horas para encher
QUASE_CHEIA = 95  # até onde a estimativa sobe no cabo sem o mouse dizer que encheu
CLIQUES_DA_VOLTA = 23  # a macro de clique sem parar que o programa original gravou no X6 do Callas
RITMO = 1.0  # o programa oficial espera um segundo depois de cada parte da macro
VARIADOS = 50  # avisos diferentes anotados por resumo
RESUMO, PERGUNTA = 600, 3600  # de quanto em quanto tempo o registro resume e, se a pessoa ligar, pergunta ao mouse


def soma(dados):
    return (sum(dados) & 0xFFFF).to_bytes(2, 'big')


def conferir(relatorio, dados):
    """Só aceita um bloco completo e íntegro."""
    tamanho = ENVIO[relatorio]
    if len(dados) < tamanho or dados[0] != relatorio or dados[1] - BLOCOS[relatorio] not in (0, 2):
        raise RuntimeError('O mouse respondeu com um bloco inesperado. Nada foi alterado.')
    if relatorio == TAXA:
        integro = dados[3] ^ dados[4] == 0xFF
    else:
        fim = SOMA[relatorio]
        integro = soma(dados[3:fim]) == bytes(dados[fim:fim + 2])
    if not integro:
        raise RuntimeError('A leitura do mouse veio incompleta. Tente de novo.')
    return bytes([relatorio, BLOCOS[relatorio]]) + bytes(dados[2:tamanho])


def fechar_bloco(dados):
    dados = bytearray(dados)
    relatorio = dados[0]
    dados[1] = BLOCOS[relatorio]
    if relatorio in SOMA:
        fim = SOMA[relatorio]
        dados[fim:fim + 2] = soma(dados[3:fim])
    return bytes(dados)


@dataclass
class Macro:
    nome: str = 'Macro'
    passos: list = field(default_factory=list)   # [código, pressionada, espera em ms]
    modo: int = VEZES
    vezes: int = 1

    @classmethod
    def de_dados(cls, dados):
        return cls(str(dados['nome']), [list(passo) for passo in dados['passos']], int(dados['modo']), int(dados['vezes']))

    def dados(self):
        return dict(nome=self.nome, passos=[list(passo) for passo in self.passos], modo=self.modo, vezes=self.vezes)

    def igual(self, outra):
        return (self.pares(), self.modo, self.voltas) == (outra.pares(), outra.modo, outra.voltas)

    @property
    def voltas(self):
        return max(1, min(255, self.vezes)) if self.modo == VEZES else 1

    def pares(self):
        saida = []
        for codigo, pressionada, espera in self.passos:
            espera = max(0, min(MAX_ESPERA, int(espera)))
            direcao = 0 if pressionada else 0x80
            if espera <= 1270:
                saida.append((direcao | max(1, round(espera / 10)), codigo))
            else:
                blocos, resto = divmod(espera, 200)
                saida += [(direcao | max(1, round(resto / 10)), codigo), (blocos, 0x03)]
        return saida

    def verificar(self):
        if not self.passos:
            raise ValueError(f'A macro “{self.nome}” está vazia.')
        if len(self.pares()) > MAX_PASSOS:
            raise ValueError(f'A macro “{self.nome}” passou de {MAX_PASSOS} passos, o limite do mouse. '
                             'Esperas acima de 1,27 s contam como dois.')
        presas = set()
        for codigo, pressionada, _ in self.passos:
            (presas.add if pressionada else presas.discard)(codigo)
        if presas:
            raise ValueError(f'A macro “{self.nome}” termina com uma tecla presa. Acrescente a soltura dela.')

    def pacotes(self, posicao, cabo=False):
        self.verificar()
        logico = bytearray(MACRO_LIDA)
        logico[:4] = MACRO, 0x83, posicao, self.modo
        logico[7] = self.voltas
        pares = self.pares()
        logico[28] = len(pares)
        for indice, par in enumerate(pares):
            logico[29 + indice * 2:31 + indice * 2] = par
        logico[129:131] = soma(logico[3:129])
        pacotes = []
        for pagina in range(3):
            parte = logico[3 + 60 * pagina:63 + 60 * pagina]
            tamanho = 0x0C if pagina == 2 and not cabo else 0x40
            pacotes.append(bytes([MACRO, tamanho, posicao, pagina]) + bytes(parte) + bytes(60 - len(parte)))
        return pacotes

    @classmethod
    def lida(cls, dados, posicao):
        """Interpreta a macro guardada no mouse; None quando a posição está vazia."""
        if len(dados) < MACRO_LIDA or dados[0] != MACRO or dados[2] != posicao:
            raise RuntimeError('O mouse respondeu com uma macro inesperada.')
        if dados[3] == 0xFF or not 0 < dados[28] <= MAX_PASSOS:
            return None
        if soma(dados[3:129]) not in (bytes(dados[129:131]), bytes(dados[129:131])[::-1]):
            raise RuntimeError('A leitura da macro veio incompleta. Tente de novo.')
        passos = []
        for indice in range(dados[28]):
            tempo, codigo = dados[29 + indice * 2:31 + indice * 2]
            if codigo == 0x03 and passos:
                passos[-1][2] = passos[-1][2] // 10 * 10 + tempo * 200
            else:
                passos.append([codigo, not tempo & 0x80, (tempo & 0x7F) * 10])
        nome = bytes(dados[8:28]).split(b'\0')[0].decode(errors='ignore').strip()
        return cls(nome, passos, dados[3] if dados[3] in (0, 1, 2) else VEZES, max(1, dados[7]))


class Ajustes:
    """Visão editável dos blocos lidos do mouse. O que não é conhecido fica como estava."""

    def __init__(self, blocos):
        self.originais = {relatorio: bytes(dados) for relatorio, dados in blocos.items()}
        self.blocos = {relatorio: bytearray(dados) for relatorio, dados in blocos.items()}

    def alterados(self):
        return [fechar_bloco(self.blocos[r]) for r in self.blocos
                if fechar_bloco(self.blocos[r]) != fechar_bloco(self.originais[r])]

    # DPI: passos de 50, até 26000
    def dpis(self):
        b = self.blocos[DPI]
        return [((b[8 + i] | b[16 + i] << 8) + 1) * 50 for i in range(8) if b[5] >> i & 1]

    def cores(self):
        return [bytes(self.blocos[DPI][25 + i * 3:28 + i * 3]).hex() for i in range(8)]

    @property
    def dpi_atual(self):
        return min(self.blocos[DPI][24], 8) - 1

    def definir_dpis(self, valores, cores, atual):
        if not 1 <= len(valores) <= 8 or not 0 <= atual < len(valores):
            raise ValueError('Quantidade de DPIs inválida.')
        b = self.blocos[DPI]
        b[5] = (1 << len(valores)) - 1
        for i, (valor, cor) in enumerate(zip(valores, cores)):
            bruto = max(1, min(520, round(valor / 50))) - 1
            b[8 + i], b[16 + i] = bruto & 0xFF, bruto >> 8
            b[25 + i * 3:28 + i * 3] = bytes.fromhex(cor)
        b[24] = atual + 1

    def sensor(self):
        b = self.blocos[DPI]
        return {'linha': bool(b[3] & 1), 'ondulacao': bool(b[4]), 'sincronia': bool(b[7])}

    def definir_sensor(self, linha, ondulacao, sincronia):
        b = self.blocos[DPI]
        b[3], b[6] = b[3] & 0xF0 | linha, int(linha)
        b[4], b[7] = int(ondulacao), int(sincronia)

    def luz(self):
        b = self.blocos[LUZ]
        return {'modo': b[3] >> 4, 'velocidade': max(4, min(8, 9 - (b[4] & 15))), 'brilho': max(1, min(8, b[5] & 15)),
                'cor': bytes(b[6:9]).hex(), 'dormir': b[9] / 2, 'dormir_fundo': b[4] & 0xF0 | b[5] >> 4,
                'resposta': b[10] * 2}

    def definir_luz(self, modo, velocidade, brilho, cor, dormir, dormir_fundo, resposta):
        b = self.blocos[LUZ]
        fundo = max(1, min(60, int(dormir_fundo)))
        b[3] = modo << 4 | b[3] & 15
        b[4] = fundo & 0xF0 | 9 - max(4, min(8, velocidade))
        # O programa original manda brilho 8 em todos os modos, menos na cor fixa.
        b[5] = (fundo & 15) << 4 | (max(1, min(8, brilho)) if modo == 1 else 8)
        b[6:9] = bytes.fromhex(cor)
        b[9] = max(1, min(60, round(dormir * 2)))
        b[10] = max(2, min(25, round(resposta / 2)))

    @property
    def taxa(self):
        return self.blocos[TAXA][3]

    @taxa.setter
    def taxa(self, codigo):
        if codigo not in dict(TAXAS):
            raise ValueError('Taxa inválida.')
        self.blocos[TAXA][3:5] = codigo, codigo ^ 0xFF

    def botao(self, posicao):
        return tuple(self.blocos[BOTOES][3 + posicao * 3:6 + posicao * 3])

    def definir_botao(self, posicao, codigo):
        self.blocos[BOTOES][3 + posicao * 3:6 + posicao * 3] = bytes(codigo)

    def verificar_botoes(self):
        if (2, 0, 0) not in [self.botao(posicao) for posicao in (0, 1, 2, 4, 5, 6, 7)]:
            raise ValueError('Deixe pelo menos um botão como clique esquerdo.')


def carga_confiavel(tag, nivel, cabo, historico, passou=0.0, estavel=True, agora=None, cheia=True):
    """Decide a carga a mostrar: (nível, se é estimada, histórico atualizado).

    Os X6 de identificação 0x10 informam 100% fora do cabo e também enquanto carregam. O do Callas disse 100% por 51 minutos antes
    de avisar que estava cheio, então só esse aviso (`cheia`) vale como 100%. Sem fio, a carga parte da última medida e desce conforme o tempo de uso, no ritmo aprendido entre duas recargas. Antes da
    primeira medida no cabo não há o que mostrar: devolve None no lugar do 100% que o mouse inventa.
    Se o mouse mostrar menos de 100% sem fio uma vez, ele informa a carga de verdade e a estimativa deixa de valer.
    """
    h = dict(historico)
    medida, uso, ritmo_atual = h.get('cabo'), h.get('uso', 0.0), h.get('ritmo') or RITMO_INICIAL

    def estimada():
        return max(1, round(medida[0] - ritmo_atual * h['uso'] / 3600))
    if cabo and tag == 0x10 and nivel == 100 and not cheia and not h.get('confiavel'):
        if not medida:
            return None, False, h
        minimo = min(uso, max(0.0, (medida[0] - QUASE_CHEIA) / ritmo_atual * 3600))
        h['uso'] = max(minimo, uso - passou * RITMO_CARGA / ritmo_atual)
        return estimada(), True, h
    if cabo:
        if uso and not estavel:
            return nivel, False, h  # logo após conectar, a primeira medida pode vir errada
        if medida and uso >= USO_MINIMO and medida[0] - nivel >= 10:
            ritmo = (medida[0] - nivel) / (uso / 3600)
            h['ritmo'] = round((h['ritmo'] + ritmo) / 2 if h.get('ritmo') else ritmo, 3)
        h['cabo'], h['uso'] = [nivel, time.time() if agora is None else agora], 0.0
        return nivel, False, h
    if nivel < 100:
        h['confiavel'] = True
    if tag != 0x10 or h.get('confiavel'):
        return nivel, False, h
    h['uso'] = uso + passou
    if not medida:
        return None, False, h
    return estimada(), True, h


class Mouse(Aparelho):
    chave, nome = 'mouse', 'Attack Shark X6'

    def __init__(self, *argumentos):
        super().__init__(*argumentos)
        self.porta, self.caminho, self.no_cabo = None, None, False
        self.ultimo, self.busca, self.desde, self.salvo = 0.0, 0.0, 0.0, 0.0
        self.historico = dict(self.memoria.ler('mouse_carga', {}))
        self.registro = Registro(self.memoria.caminho.with_name('mouse-registro.csv'))
        self.vistos, self.bruto, self.avisos_recebidos = set(), '', 0
        self.proximo_resumo, self.proxima_pergunta, self.ja_visto = 0.0, 0.0, False
        self.anunciada = (None, False)  # última conexão anotada; uma falha de leitura reabre a porta sem mudar nada
        if self.leitura.estimada and not self.historico.get('cabo'):
            self.leitura = Leitura()  # o 100% que versões anteriores guardavam sem nunca terem medido

    def desconectar(self):
        if self.porta:
            self.porta.fechar()
        self.porta, self.caminho = None, None

    def passo(self):
        if time.monotonic() >= self.busca:
            self.busca = time.monotonic() + 1
            cabo = localizar(VID, CABO, INTERFACE)
            caminho = cabo or localizar(VID, RECEPTOR, INTERFACE)
            if caminho != self.caminho:
                self.desconectar()
                if caminho:
                    self.porta = Hidraw(caminho)
                self.caminho, self.no_cabo, self.ultimo = caminho, bool(cabo), 0.0
                self.desde = time.monotonic()
                self.atualizar(ligado=bool(cabo), cabo=bool(cabo), receptor=bool(caminho), nota='')
            if (caminho, bool(cabo)) != self.anunciada:
                self.anunciada = (caminho, bool(cabo))
                if caminho is None:  # tiraram tudo: a falha de leitura já tinha fechado a porta
                    self.atualizar(ligado=False, cabo=False, receptor=False, nota='')
                self.vistos.clear()
                self.anotar('conexão' if self.ja_visto else 'app aberto')
                self.ja_visto, self.proximo_resumo = True, time.monotonic() + RESUMO
        if self.porta is None:
            self.fim.wait(0.5)
            return
        if (dados := self.porta.ler(0.4)) is not None:
            self.receber(dados)
        elif self.leitura.ligado and not self.no_cabo and time.monotonic() - self.ultimo > SILENCIO:
            self.atualizar(ligado=False, cabo=False, nota='')
            self.vistos.clear()  # o primeiro aviso da volta é anotado
            self.anotar('sem sinal')
        if self.memoria.ler('mouse_perguntar') and time.monotonic() >= self.proxima_pergunta and self.acordado():
            self.perguntar()
        if self.ja_visto and time.monotonic() >= self.proximo_resumo:
            self.resumir()

    # --- registro da bateria, para acompanhar por dias como o mouse se comporta ---

    def run(self):
        super().run()
        if self.ja_visto:
            self.anotar('app fechado')

    def anotar(self, evento, avisos=''):
        uso = self.historico.get('uso')
        self.registro.anotar(evento, 'nenhuma' if not self.caminho else 'cabo' if self.no_cabo else 'sem fio', self.bruto,
                             self.leitura.valor, '' if uso is None else f'{uso / 3600:.2f}', avisos)

    def resumir(self):
        self.proximo_resumo = time.monotonic() + RESUMO
        self.anotar('resumo', self.avisos_recebidos)
        self.avisos_recebidos = 0
        self.vistos.clear()

    def acordado(self):
        return self.porta is not None and (self.no_cabo or bool(self.ultimo) and time.monotonic() - self.ultimo < PRESENCA)

    def perguntar_de_hora_em_hora(self, ligado):
        self.proxima_pergunta = 0.0
        self.memoria.por('mouse_perguntar', bool(ligado))

    def perguntar(self):
        """Lê um ajuste, como o botão Ler do mouse, e anota o que ele avisa em seguida. Nada é gravado nele."""
        self.proxima_pergunta = time.monotonic() + PERGUNTA
        self.vistos.clear()
        try:
            self.ler_bloco(TAXA, BLOCOS[TAXA])
        except (OSError, IndexError):
            self.anotar('pergunta sem resposta')
        else:
            self.anotar('pergunta respondida')
        self.vistos.clear()  # o que ele avisar em seguida é anotado pela leitura de sempre

    def receber(self, dados):
        self.interpretar(dados)
        self.bruto = bytes(dados[:8]).hex()
        self.avisos_recebidos += 1
        if self.bruto not in self.vistos and len(self.vistos) < VARIADOS:  # um aviso que mude sempre não apaga o histórico
            self.vistos.add(self.bruto)
            self.anotar('aviso')

    def interpretar(self, dados):
        """Bateria: 03 <identificação> 40 <1 bateria, 2 cheia, 3 carregando> <0 a 10, ou 0 a 100 em outros lotes>.

        O programa oficial também aceita 03 10 60 <1 a 10>, só com o nível. Um nível abaixo de 10 ali é uma medida real.
        """
        if len(dados) < 5 or dados[0] != 0x03:
            return
        if dados[1:3] == b'\x10\x60' and 1 <= dados[3] < 10 and not self.no_cabo:
            self.historico = {**self.historico, 'cabo': [dados[3] * 10, time.time()], 'uso': 0.0}
            self.memoria.por('mouse_carga', self.historico)
            return
        if dados[2] != 0x40:
            return
        nivel = dados[4] * (1 if dados[1] == 0xE5 else 10)
        if nivel > 100:
            return
        agora = time.monotonic()
        cabo = self.no_cabo or dados[3] in (2, 3)  # a base de carga fala pelo receptor
        passou = agora - self.ultimo if self.ultimo and agora - self.ultimo < 10 else 0.0
        self.ultimo = agora
        antes = self.historico
        nivel, estimada, self.historico = carga_confiavel(dados[1], nivel, cabo, antes, passou, agora - self.desde > 10,
                                                          cheia=dados[3] == 2)
        trocou = any(self.historico.get(chave) != antes.get(chave) for chave in ('confiavel', 'ritmo')) or \
            self.historico.get('cabo', [None])[0] != antes.get('cabo', [None])[0] or \
            bool(self.historico.get('uso')) != bool(antes.get('uso'))
        if self.no_cabo and self.historico.get('relato') != dados[:5].hex():
            self.historico['relato'], trocou = dados[:5].hex(), True  # para conferir depois o que o mouse informou no cabo
        if trocou or agora - self.salvo > 300:
            self.salvo = agora
            self.memoria.por('mouse_carga', self.historico)
        nota = ''
        if nivel is None:
            nota = 'A carga aparece quando o mouse avisar que encheu' if cabo else 'Deixe no cabo até encher para medir a carga'
        elif estimada and cabo:
            nota = 'Valor estimado. Ele vira 100% quando o mouse avisar que encheu.'
        elif estimada:
            nota = 'Sem fio, este mouse informa sempre 100%. O valor é estimado pelo tempo de uso desde a última carga completa.'
        self.atualizar(nivel=nivel, ligado=True, cabo=cabo, receptor=True, estimada=estimada, quando=self.agora(), nota=nota)

    # --- ajustes; tudo roda na linha do mouse, uma operação por vez ---
    #
    # Sem fio, segue o programa oficial: só envia com o mouse acordado (um aviso de bateria nos últimos 6 s), espera
    # a confirmação de cada bloco e para no primeiro que falhar. Os ajustes vêm da cópia guardada, não do rádio.

    def _permitido(self, relatorio):
        if self.porta is None:
            raise OSError('Mouse desconectado.')
        if relatorio not in ENVIO:
            raise ValueError('Relatório não permitido.')
        if not self.no_cabo and not (self.ultimo and time.monotonic() - self.ultimo < PRESENCA):
            raise OSError('O mouse está dormindo ou fora de alcance. Mexa nele e tente de novo.')

    def esperar(self, segundos):
        """Pausa sem deixar de ouvir os avisos de bateria, que dizem se o mouse continua acordado."""
        self.porta.ate(segundos, self.receber)

    def ler_bloco(self, relatorio, tamanho, parametro=1):
        """O mouse só responde depois de uma licença por leitura."""
        self._permitido(relatorio)
        for tentativa in range(3 if self.no_cabo else 1):
            self.esperar(0.4 + tentativa)
            self._permitido(relatorio)
            self.porta.gravar_ajuste(bytes([LICENCA, relatorio, tamanho, 0, parametro, 0, 0, 0]))
            self.esperar(0.5)
            if self.porta.ler_ajuste(LICENCA, 8)[1] == 1:
                dados = self.porta.ler_ajuste(relatorio, max(64, tamanho))
                if len(dados) > 1 and dados[0] == relatorio and dados[1] - tamanho in (0, 2):  # exato no cabo, +2 no receptor
                    return dados
        raise OSError('O mouse não respondeu. Mexa nele e tente de novo.')

    def guardar(self, ajustes, macros):
        self.memoria.por('mouse_ajustes', {
            'blocos': {str(r): bytes(dados).hex() for r, dados in ajustes.originais.items()},
            'macros': {str(posicao): macro.dados() for posicao, macro in macros.items() if macro}})

    def copia(self):
        """Os ajustes da última leitura ou gravação, ou None."""
        try:
            salvo = self.memoria.ler('mouse_ajustes')
            blocos = {int(r): conferir(int(r), bytes.fromhex(texto)) for r, texto in salvo['blocos'].items()}
            if set(blocos) != set(BLOCOS):
                return None
            return Ajustes(blocos), {int(p): Macro.de_dados(dados) for p, dados in salvo['macros'].items()}
        except (AttributeError, KeyError, TypeError, ValueError, RuntimeError):
            return None

    def ler_ajustes(self, do_mouse=False):
        """(ajustes, {posição do botão: macro guardada nela})."""
        if not self.no_cabo and not do_mouse and (copia := self.copia()):
            return copia
        ajustes = Ajustes({r: conferir(r, self.ler_bloco(r, tamanho)) for r, tamanho in BLOCOS.items()})
        macros = {}
        for posicao in range(18):
            tipo, _, numero = ajustes.botao(posicao)
            if tipo == 0x12 and 1 <= numero <= 18:
                macros[posicao] = Macro.lida(self.ler_bloco(MACRO, MACRO_LIDA, numero), numero)
        self.guardar(ajustes, macros)
        return ajustes, macros

    def enviar(self, dados, tentativas=10, espera=0.5):
        """Envia um bloco e devolve se o mouse confirmou."""
        dados = bytes(dados[:ENVIO.get(dados[0])])

        def confirmacao(recebido):
            if len(recebido) >= 5 and recebido[0] == 0x03 and recebido[2] == 0x50 and recebido[4] == dados[0]:
                return recebido[3] == 0
            self.receber(recebido)
            return None
        for _ in range(tentativas):
            self._permitido(dados[0])
            self.porta.gravar_ajuste(dados)
            if self.porta.ate(espera, confirmacao):
                return True
        return False

    def enviar_bloco(self, bloco):
        """Como o programa oficial: repete até a confirmação e dá meio segundo ao mouse antes do próximo envio."""
        confirmou = self.enviar(bloco)
        self.esperar(0.5)
        return confirmou

    def enviar_macro(self, posicao, macro):
        for _ in range(5):
            # O mouse só confirma a última das três partes, quando a soma fecha. O segundo de espera vale mesmo com a confirmação:
            # é o tempo que o programa oficial dá ao mouse para gravar cada parte.
            for pacote in macro.pacotes(posicao + 1, self.no_cabo):
                inicio = time.monotonic()
                confirmou = self.enviar(pacote, 1, RITMO)
                self.esperar(max(0.0, RITMO - (time.monotonic() - inicio)))
            if self.no_cabo:
                guardada = Macro.lida(self.ler_bloco(MACRO, MACRO_LIDA, posicao + 1), posicao + 1)
                confirmou = guardada is not None and guardada.igual(macro)
            if confirmou:
                self.esperar(0.5)
                return
        raise RuntimeError(f'O mouse não guardou a macro “{macro.nome}”. Mexa nele e aplique de novo.')

    def gravar_ajustes(self, blocos, macros=()):
        """Na ordem do programa oficial (X6.exe, 0x414060): DPI, luz, taxa, botões e, por último, as macros.

        O bloco dos botões vai sempre antes das macros, mesmo sem mudança: o programa oficial nunca envia uma sem o outro.
        """
        copia = None
        if self.no_cabo:
            self.ler_bloco(TAXA, BLOCOS[TAXA])  # falha aqui, antes de gravar, se o mouse não responder
        else:
            self._permitido(TAXA)
            copia = self.copia()
            if copia is None:
                raise OSError('Leia os ajustes do mouse antes de gravar.')
        blocos = sorted(blocos, key=lambda bloco: bloco[0])
        if macros and not any(bloco[0] == BOTOES for bloco in blocos):
            blocos.append(copia[0].originais[BOTOES] if copia else conferir(BOTOES, self.ler_bloco(BOTOES, BLOCOS[BOTOES])))
        for bloco in blocos:
            confirmou = self.enviar_bloco(bloco)
            if copia:
                if not confirmou:
                    raise OSError('O mouse parou de confirmar e a gravação foi interrompida. Mexa nele e aplique de novo.')
                copia = Ajustes({**copia[0].originais, bloco[0]: bytes(bloco)}), copia[1]
                self.guardar(*copia)
        for posicao, macro in macros:
            if copia:
                copia[1].pop(posicao, None)  # se falhar no meio, a cópia não diz que a macro está lá
                self.guardar(*copia)
            self.enviar_macro(posicao, macro)
            if copia:
                copia[1][posicao] = Macro.de_dados(macro.dados())
                self.guardar(*copia)
        if copia:
            return copia
        ajustes, guardadas = self.ler_ajustes()
        if any(fechar_bloco(ajustes.originais[bloco[0]]) != fechar_bloco(bloco) for bloco in blocos):
            raise RuntimeError('O mouse não guardou todas as mudanças. Mexa nele e aplique de novo.')
        return ajustes, guardadas
