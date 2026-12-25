"""Seção do teclado: brilho, cor, efeitos em cartões e tempo até o RGB apagar."""
import math

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QPushButton, QScrollArea, QSizePolicy, QSlider, QStyle, QWidget

from . import teclado
from .paginas import Pagina
from .visual import Barra, Deslizante, cartao, linha, texto

LARGURA = 980  # em tela cheia, o conteúdo para aqui e fica no centro
CORES = (('Vermelho', '#ff3b3b'), ('Verde', '#2fd94f'), ('Azul', '#3f6bff'), ('Amarelo', '#ffd52e'), ('Rosa', '#ff4fd0'),
         ('Ciano', '#2fe0f0'), ('Branco', '#ffffff'), ('Arco-íris', ''))
# Nome e desenho de cada efeito: a força da luz, de 0 a 1, em cada ponto de uma miniatura de 12 x 4 teclas.
EFEITOS = (
    (6, 'Cor fixa', lambda x, y: 1),
    (7, 'Respiração', lambda x, y: 1 - math.hypot(x - 5.5, (y - 1.5) * 2) / 8),
    (4, 'Ciclo de cores', lambda x, y: 1),
    (0, 'Ondas horizontais', lambda x, y: (x % 6) / 5),
    (2, 'Ondas verticais', lambda x, y: (y + 1) / 4),
    (1, 'Estrelas', lambda x, y: (x * 7 + y * 5) % 11 in (0, 4)),
    (3, 'Expansão dupla', lambda x, y: abs(x - 5.5) / 5.5),
    (5, 'Caleidoscópio', lambda x, y: (abs(x - 5.5) + abs(y - 1.5)) % 3 / 2),
    (8, 'Cruzamento', lambda x, y: (x if y % 2 else 11 - x) / 11),
    (9, 'Aurora', lambda x, y: .5 + .5 * math.sin(x / 2 + y)),
    (10, 'Respiração por tecla', lambda x, y: {(3, 1): 1, (8, 2): .7, (6, 0): .4}.get((x, y), 0)),
    (11, 'Panorama', lambda x, y: 1 - abs(x - 5.5) / 6),
    (12, 'Serpente', lambda x, y: (y == 1 and 2 <= x <= 7) or (x == 7 and y == 2) or (y == 3 and 7 <= x <= 9)),
    (13, 'Tornado', lambda x, y: .5 + .5 * math.sin(math.atan2(y - 1.5, x - 5.5) * 2 + math.hypot(x - 5.5, y - 1.5))),
    (14, 'Três acima e abaixo', lambda x, y: (x // 3 + y // 2) % 2),
    (15, 'Chuva', lambda x, y: max(0, 1 - ((x * 5) % 7 - y) % 7 / 3)),
    (16, 'Cata-vento', lambda x, y: (x > 5) != (y > 1)),
    (17, 'Senoidal', lambda x, y: abs(y - 1.5 - 1.5 * math.sin(x / 1.75)) < .8),
    (18, 'Cavalgada', lambda x, y: ((x + y) % 4) / 3),
    (19, 'Entrelaçado', lambda x, y: (x + y) % 2))
MARCADO = 'QPushButton:checked { background: #16233b; border: 2px solid #3d8bfd; }'


class BarraTeclado(Barra):
    """Clicar leva o botão até o ponto clicado, de onde já dá para arrastar."""
    BOTAO = 22

    def __init__(self, direcao):
        super().__init__(direcao)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setPageStep(1)
        self.setMinimumHeight(32)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet('QSlider::groove:horizontal { background: #263044; height: 8px; border-radius: 4px; }'
                           'QSlider::sub-page:horizontal { background: #3d8bfd; border-radius: 4px; }'
                           f'QSlider::handle:horizontal {{ background: #e8ecf4; width: {self.BOTAO}px; margin: -7px 0;'
                           ' border-radius: 11px; }'
                           'QSlider::sub-page:horizontal:disabled { background: #263044; }'
                           'QSlider::handle:horizontal:disabled { background: #56617a; }')

    def mousePressEvent(self, evento):
        if evento.button() == Qt.LeftButton:
            self.setValue(QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), round(evento.position().x()) - self.BOTAO // 2,
                                                         self.width() - self.BOTAO))
        super().mousePressEvent(evento)

    def wheelEvent(self, evento):
        if self.hasFocus():  # só depois de um clique: rolar a página não muda o ajuste
            QSlider.wheelEvent(self, evento)
        else:
            evento.ignore()


class DeslizanteTeclado(Deslizante):
    classe = BarraTeclado


class CartaoEfeito(QPushButton):
    """Miniatura do efeito com o nome embaixo, na cor escolhida."""

    def __init__(self, nome, desenho):
        super().__init__()
        self.nome, self.desenho, self.cor, self.arco = nome, desenho, '', nome in ('Ciclo de cores', 'Estrelas')
        self.setCheckable(True)
        self.setAccessibleName(nome)
        self.setFixedHeight(92)
        self.setMinimumWidth(130)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(MARCADO)

    def paintEvent(self, evento):
        super().paintEvent(evento)
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        pintor.setOpacity(1 if self.isEnabled() else .35)
        passo, lado = 9, 7
        esquerda, topo = (self.width() - 12 * passo + 2) / 2, 14
        pintor.setPen(Qt.NoPen)
        for x in range(12):
            for y in range(4):
                luz = min(1, max(0, float(self.desenho(x, y))))
                cor = QColor.fromHsvF(x / 12, .8, 1) if self.arco or not self.cor else QColor(self.cor)
                fundo = QColor('#263044')
                pintor.setBrush(QColor(*(round(a + (b - a) * luz) for a, b in zip(fundo.getRgb()[:3], cor.getRgb()[:3]))))
                pintor.drawRoundedRect(QRectF(esquerda + x * passo, topo + y * passo, lado, lado), 2, 2)
        pintor.setPen(QColor('#e8ecf4'))
        letra = self.font()
        letra.setPixelSize(12)
        pintor.setFont(letra)
        pintor.drawText(QRectF(4, 58, self.width() - 8, 28), Qt.AlignCenter, self.nome)


class Grade(QWidget):
    """Reorganiza os cartões em mais ou menos colunas conforme a largura."""

    def __init__(self, pecas):
        super().__init__()
        self.pecas, self.colunas = pecas, 0
        self.grade = QGridLayout(self)
        self.grade.setContentsMargins(0, 0, 0, 0)
        self.grade.setSpacing(10)
        self.organizar(4)

    def organizar(self, colunas):
        if colunas == self.colunas:
            return
        for coluna in range(max(colunas, self.colunas)):
            self.grade.setColumnStretch(coluna, int(coluna < colunas))
        self.colunas = colunas
        for numero, peca in enumerate(self.pecas):
            self.grade.addWidget(peca, numero // colunas, numero % colunas)

    def minimumSizeHint(self):
        tamanho = super().minimumSizeHint()
        tamanho.setWidth(130)  # deixa a janela encolher; as colunas se ajustam em seguida
        return tamanho

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self.organizar(next((n for n in (5, 4, 2) if n * 140 - 10 <= self.width()), 1))


class Escolha(QWidget):
    """Botões lado a lado, com um só marcado; `mudou` só dispara por ação da pessoa."""
    mudou = Signal(int)

    def __init__(self, botoes):
        super().__init__()
        self.botoes, self.grupo = botoes, QButtonGroup(self)
        fileira = QHBoxLayout(self)
        fileira.setContentsMargins(0, 0, 0, 0)
        fileira.setSpacing(6)
        for codigo, botao in botoes.items():
            botao.setCheckable(True)
            botao.setCursor(Qt.PointingHandCursor)
            self.grupo.addButton(botao, codigo)
            fileira.addWidget(botao)
        fileira.addStretch()
        self.grupo.idClicked.connect(self.mudou.emit)

    def setAccessibleName(self, nome):
        """Cada botão já tem o próprio nome."""

    def ler(self):
        return self.grupo.checkedId() if self.grupo.checkedId() >= 0 else None

    def por(self, codigo):
        self.grupo.setExclusive(False)
        for chave, botao in self.botoes.items():
            botao.setChecked(chave == codigo)
        self.grupo.setExclusive(True)


def amostra(nome, cor):
    botao = QPushButton()
    botao.setFixedSize(30, 30)
    botao.setToolTip(nome)
    botao.setAccessibleName(nome)
    fundo = cor or ('qconicalgradient(cx:0.5, cy:0.5, angle:0, stop:0 #ff3b3b, stop:0.17 #ffd52e, stop:0.33 #2fd94f, '
                    'stop:0.5 #2fe0f0, stop:0.67 #3f6bff, stop:0.83 #ff4fd0, stop:1 #ff3b3b)')
    botao.setStyleSheet(f'QPushButton {{ background: {fundo}; border: 3px solid #141924; border-radius: 15px; padding: 0; }}'
                        'QPushButton:hover, QPushButton:focus { border-color: #56617a; }'
                        'QPushButton:checked { border-color: #3d8bfd; }'
                        'QPushButton:disabled { background: #263044; border-color: #141924; }')
    return botao


def opcao_tempo(minutos):
    botao = QPushButton(f'{minutos} min')
    botao.setAccessibleName(f'{minutos} minutos')
    botao.setStyleSheet('QPushButton { padding: 8px 10px; }' + MARCADO)
    return botao


class PaginaTeclado(Pagina):
    chave, titulo = 'teclado', 'FreeWolf F75'

    def montar(self):
        self.coluna.parentWidget().setMaximumWidth(LARGURA)
        self.findChild(QScrollArea).setAlignment(Qt.AlignHCenter)
        coluna = cartao(self.coluna, 'Bateria')
        coluna.addWidget(texto('Em 2,4 GHz, a carga é lida a cada minuto. Com o cabo ligado e a chave do teclado em USB, '
                               'ele aparece como carregando.'))
        luzes = cartao(self.coluna, 'Brilho do RGB', 'Escolha um efeito abaixo; depois é só ajustar aqui. O teclado recebe tudo junto '
                       'e não informa o que está em uso.')
        self.luzes = luzes.parentWidget()
        self.brilho = DeslizanteTeclado(0, teclado.BRILHO, lambda v: f'{v * 25}%' if v else 'Mínimo')
        self.velocidade = DeslizanteTeclado(0, teclado.VELOCIDADE, lambda v: f'{v + 1} de {teclado.VELOCIDADE + 1}')
        self.cor = Escolha({codigo: amostra(*cor) for codigo, cor in enumerate(CORES)})
        rotulo = linha(luzes, 'Brilho', self.brilho)
        self.rotulo_velocidade = linha(luzes, 'Velocidade', self.velocidade)
        self.rotulo_cor = linha(luzes, 'Cor', self.cor)
        for peca in (rotulo, self.rotulo_velocidade, self.rotulo_cor):
            peca.setMinimumWidth(100)  # cabe na menor janela
            peca.setMaximumWidth(100)
        luzes.addWidget(texto('No próprio teclado: Fn + seta para cima ou para baixo muda o brilho.', 'fraco'))
        efeitos = cartao(self.coluna, 'Efeitos')
        self.quadro_efeitos = efeitos.parentWidget()
        self.cartoes, self.efeito = {codigo: CartaoEfeito(nome, desenho) for codigo, nome, desenho in EFEITOS}, QButtonGroup(self)
        for codigo, peca in self.cartoes.items():
            self.efeito.addButton(peca, codigo)
        efeitos.addWidget(Grade(list(self.cartoes.values())))
        tempo = cartao(self.coluna, 'Tempo até o RGB apagar', 'Sem uso, o teclado apaga as luzes para poupar bateria. Em 5, 8 '
                       'e 10 minutos, quem apaga e acende é este programa, que precisa ficar aberto ao lado do relógio.')
        self.descanso = tempo.parentWidget()
        self.repouso = Escolha({minutos: opcao_tempo(minutos) for minutos in teclado.REPOUSO})
        tempo.addWidget(self.repouso)
        macros = cartao(self.coluna, 'Macros')
        macros.addWidget(texto('Ainda não disponíveis neste aplicativo. O FreeWolf F75 usa um protocolo que não foi publicado. '
                               'As funções das teclas Fn continuam funcionando no próprio teclado.'))
        self.relogio = QTimer(self, singleShot=True, interval=300)
        self.relogio.timeout.connect(self.enviar)
        luz = self.aparelho.luz() or {'efeito': None, 'brilho': teclado.BRILHO, 'velocidade': 2, 'cor': len(CORES) - 1}
        if luz['efeito'] in self.cartoes:
            self.cartoes[luz['efeito']].setChecked(True)
        self.brilho.por(luz['brilho'])
        self.velocidade.por(luz['velocidade'])
        self.cor.por(luz['cor'])
        self.repouso.por(self.aparelho.repouso())
        for sinal in (self.efeito.idClicked, self.brilho.mudou, self.velocidade.mudou, self.cor.mudou):
            sinal.connect(lambda _: self.mudou())
        self.repouso.mudou.connect(self.mudou_repouso)
        self.ajustar()
        self.ligar(False)

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        lado = 28 + max(0, self.width() - LARGURA) // 2
        self.rodape.setContentsMargins(lado, 10, lado, 16)

    def ligar(self, ligado):
        for quadro in (self.luzes, self.quadro_efeitos, self.descanso):
            quadro.setEnabled(ligado)

    def mostrar(self, leitura):
        super().mostrar(leitura)
        self.ligar(leitura.ligado)

    def escolhido(self):
        return self.efeito.checkedId() if self.efeito.checkedId() >= 0 else None

    def ajustar(self):
        efeito = self.escolhido()
        for peca in (self.brilho, self.cor, self.velocidade):
            peca.setEnabled(efeito is not None)
        for peca in (self.cor, self.rotulo_cor):
            peca.setVisible(efeito not in (teclado.ESTRELAS, teclado.ESPECTRO))
        for peca in (self.velocidade, self.rotulo_velocidade):
            peca.setVisible(efeito != teclado.FIXO)
        for peca in self.cartoes.values():
            peca.cor = CORES[self.cor.ler()][1]
            peca.update()

    def mudou(self):
        self.ajustar()
        if self.escolhido() is not None:
            self.relogio.start()

    def enviar(self):
        luz = {'efeito': self.escolhido(), 'brilho': self.brilho.ler(), 'velocidade': self.velocidade.ler(), 'cor': self.cor.ler()}
        if luz['efeito'] is not None:
            self.pedir(lambda: self.aparelho.definir_luz(luz), self.enviado)

    def mudou_repouso(self, minutos):
        self.pedir(lambda: self.aparelho.definir_repouso(minutos), self.tempo_enviado)

    def tempo_enviado(self, _, erro):
        self.repouso.por(self.aparelho.repouso())  # se falhou, volta a marcar o tempo que vale
        self.enviado(_, erro)

    def enviado(self, _, erro):
        if not erro:
            self.aviso.setText('Enviado ao teclado.')
