"""Aparência: ícones próprios, cores da Central Callas OS e peças repetidas da janela."""
from pathlib import Path

import random

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QIcon, QImage, QLinearGradient, QPainter, QPalette, QPen, QPixmap, QRadialGradient)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QColorDialog, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QSlider, QStyle, QVBoxLayout, QWidget)

AZUL, ROXO, CINZA, ALERTA, CARGA = '#57cff4', '#9c8bff', '#8b93a3', '#ff5c5c', '#7fe0b5'
LARGURA = 1180  # em tela cheia, o conteúdo para aqui e fica no centro, como na Central
LOGO = Path(__file__).with_name('icones') / 'callas-perifericos.svg'
BANDEJA = LOGO.with_name('bandeja.svg')
TRACOS = {
    'fone': '<path fill="none" d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="2.5" y="13.5" width="4.5" height="7" rx="1.8"/>'
            '<rect x="17" y="13.5" width="4.5" height="7" rx="1.8"/>',
    'mouse': '<rect x="6" y="2.5" width="12" height="19" rx="6"/><path d="M12 6v4"/>',
    'teclado': '<rect x="1.8" y="6" width="20.4" height="12.5" rx="2.2"/>'
               '<path d="M5.5 10h.01M9 10h.01M12.5 10h.01M16 10h.01M18.6 10h.01M5.5 14.5h.01M8.5 14.5h7M18.6 14.5h.01"/>',
    'controle': '<path d="M7.5 6.5h9a5 5 0 0 1 4.900 4.100l1 5.600a2.700 2.700 0 0 1-4.700 2.200L15.500 16h-7l-2.200 2.400'
                'a2.700 2.700 0 0 1-4.700-2.200l1-5.600a5 5 0 0 1 4.900-4.100z"/><path d="M8 9.500v3M6.500 11h3M15.500 10h.01M17.500 12h.01"/>',
    'sobre': '<circle cx="12" cy="12" r="9.2"/><path d="M12 11v5.500M12 7.500h.01"/>',
    'geral': '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2.2"/><circle cx="9" cy="17" r="2.2"/>',
    'sair': '<path fill="none" d="M10 3.5H5.5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2H10M9.5 12h11m-4.5-4.5 4.5 4.5-4.5 4.5"/>',
}
ESTILO = '''
QWidget { color: #f1f6ff; font-size: 14px; }
QWidget#fundo { background: transparent; }
QFrame#janela { background: #050506; border: 1px solid #343c44; border-radius: 15px; }
QFrame#janela[cheia="true"] { border-radius: 0px; border-color: #050506; }
QWidget#barra { background: #08090b; border-top-left-radius: 14px; border-top-right-radius: 14px; }
QWidget#barra[cheia="true"] { border-radius: 0px; }
QPushButton#controle, QPushButton#fechar { padding: 0; border: none; border-radius: 7px; background: transparent; }
QPushButton#controle:hover { background: #202933; }
QPushButton#fechar:hover { background: #8f2f40; }
QDialog, QMessageBox { background: #0c0d0e; }
QLabel { background: transparent; }
QLabel#titulo { font-size: 27px; font-weight: 680; }
QLabel#painel { font-size: 19px; font-weight: 680; }
QLabel#secao { font-size: 15px; font-weight: 650; }
QLabel#fraco { color: #a3b4c6; font-size: 13px; }
QLabel#carga { font-size: 32px; font-weight: 700; }
QFrame#faixa { border: 1px solid #343c44; border-radius: 14px;
  background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #07121f, stop:0.58 #042344, stop:1 #281a47); }
QFrame#cartao { background: #0c0d0e; border: 1px solid #2a3035; border-radius: 12px; }
QPushButton#numero { background: #17212b; border: 1.5px solid #7f97ab; border-radius: 14px; padding: 0; font-weight: 700; }
QPushButton#numero[macro="true"] { background: #6d4fd0; border-color: #c3b0ff; }
QPushButton#numero:hover, QPushButton#numero:focus { border-color: #57cff4; }
QPushButton#numero:checked { background: #57cff4; border-color: #d2f3ff; color: #06141c; }
QFrame#nivel { background: #0f1317; border: 1px solid #23272b; border-radius: 11px; }
QFrame#nivel[usado="true"] { background: #102a40; border-color: #57cff4; }
QPushButton { background: #111a29; border: 1px solid #343c44; border-radius: 8px; padding: 9px 14px; }
QPushButton:hover, QPushButton:focus { border-color: #57cff4; }
QPushButton:disabled { color: #89949f; background: #0a0c0e; border-color: #23272b; }
QPushButton#principal { background: #57cff4; color: #031419; border-color: #57cff4; font-weight: 650; }
QPushButton#principal:hover, QPushButton#principal:focus { background: #91e3ff; }
QPushButton#principal:disabled { background: #202830; color: #aab5c2; border-color: #38434d; }
QPushButton#topo { background: transparent; border-color: transparent; padding: 6px 12px; font-size: 13px; }
QPushButton#topo:hover, QPushButton#topo:focus { border-color: #287b9e; }
QPushButton#topo:checked { background: #102a40; border-color: #287b9e; color: #d2f3ff; }
QPushButton#opcao { padding: 8px 13px; }
QPushButton#opcao:checked { background: #102a40; border-color: #57cff4; color: #d2f3ff; }
QPushButton#opcao:checked:disabled { background: #0e1a24; border-color: #2f5f80; color: #89949f; }
QPushButton#quadro, QPushButton#quadro[lado="roxo"] { border-radius: 12px; text-align: left; padding: 0; }
QPushButton#quadro { border-color: #1f4a66; background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0a1119, stop:1 #0b2c49); }
QPushButton#quadro[lado="roxo"] { border-color: #352f63;
  background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0a1119, stop:1 #211a44); }
QPushButton#quadro:hover, QPushButton#quadro:focus { border-color: #57cff4; }
QPushButton#quadro:checked { background: #102a40; border-color: #57cff4; }
QComboBox, QSpinBox, QLineEdit, QTableWidget, QListWidget { background: #0a0b0c; border: 1px solid #343c44; border-radius: 8px;
  padding: 7px 10px; selection-background-color: #17435a; selection-color: #f1f6ff; }
QComboBox:hover, QSpinBox:hover, QLineEdit:hover { border-color: #287b9e; }
QComboBox:focus, QSpinBox:focus, QLineEdit:focus, QTableWidget:focus, QListWidget:focus { border-color: #57cff4; }
QComboBox:disabled, QSpinBox:disabled, QLineEdit:disabled, QLabel:disabled, QCheckBox:disabled { color: #6b7782; }
QComboBox { combobox-popup: 0; }
QComboBox::drop-down { border: 0; width: 28px; }
QComboBox::down-arrow { image: url("ICONES/baixo.svg"); width: 14px; height: 14px; }
QComboBox QAbstractItemView { background: #0f1317; border: 1px solid #287b9e; border-radius: 10px; padding: 5px; outline: 0; }
QComboBox QAbstractItemView::item { min-height: 30px; padding: 0 8px; border-radius: 7px; }
QComboBox QAbstractItemView::item:hover, QComboBox QAbstractItemView::item:selected { background: #17435a; color: #f1f6ff; }
QListWidget { padding: 5px; outline: 0; }
QListWidget::item { padding: 8px; border-radius: 7px; }
QListWidget::item:selected { background: #102a40; color: #f1f6ff; }
QTableWidget { gridline-color: #1a2128; padding: 1px; }
QTableWidget QLineEdit { padding: 0 6px; border-radius: 4px; }
QHeaderView { background: #10151a; border: 0; padding: 0; }
QHeaderView::section { background: #10151a; color: #a3b4c6; border: 0; padding: 0 7px; }
QScrollArea { border: 0; background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 0; }
QScrollBar::handle:vertical { background: #2a3540; border-radius: 4px; min-height: 40px; }
QScrollBar::handle:vertical:hover { background: #287b9e; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSpinBox::up-button, QSpinBox::down-button { border: 0; width: 22px; background: transparent; }
QSpinBox::up-arrow { image: url("ICONES/cima.svg"); width: 12px; height: 12px; }
QSpinBox::down-arrow { image: url("ICONES/baixo.svg"); width: 12px; height: 12px; }
QToolTip { background: #191d22; color: #f1f6ff; border: 1px solid #343c44; padding: 5px; }
'''.replace('ICONES', LOGO.parent.as_posix())
# Fora do KDE, é o próprio programa que desenha o menu do ícone; no KDE, é o painel, com o tema da pessoa.
MENU = '''
QMenu { background: #0f1317; color: #f1f6ff; border: 1px solid #343c44; border-radius: 12px; padding: 7px; }
QMenu::item { padding: 8px 18px 8px 10px; border-radius: 8px; }
QMenu::item:selected { background: #17435a; }
QMenu::icon { padding-left: 8px; }
QMenu::separator { height: 1px; background: #23272b; margin: 6px 8px; }
'''


def paleta():
    cores = QPalette()
    for papel, cor in ((QPalette.Window, '#050506'), (QPalette.WindowText, '#f1f6ff'), (QPalette.Base, '#0a0b0c'), (QPalette.Text, '#f1f6ff'),
                       (QPalette.Button, '#111a29'), (QPalette.ButtonText, '#f1f6ff'), (QPalette.Highlight, AZUL),
                       (QPalette.HighlightedText, '#050506'), (QPalette.PlaceholderText, '#aeb8c2'), (QPalette.Link, '#91e3ff')):
        cores.setColor(papel, QColor(cor))
    return cores


def desenhar(svg, lados, alerta=False):
    desenho, resultado = QSvgRenderer(QByteArray(svg)), QIcon()
    for lado in lados:
        imagem = QPixmap(lado, lado)
        imagem.fill(Qt.transparent)
        pintor = QPainter(imagem)
        pintor.setRenderHint(QPainter.Antialiasing)
        desenho.render(pintor, QRectF(0, 0, lado, lado))
        if alerta:
            pintor.setPen(Qt.NoPen)
            pintor.setCompositionMode(QPainter.CompositionMode_Clear)  # um respiro entre o desenho e o ponto
            pintor.setBrush(Qt.black)
            pintor.drawEllipse(QRectF(lado * .55, -lado * .07, lado * .52, lado * .52))
            pintor.setCompositionMode(QPainter.CompositionMode_SourceOver)
            pintor.setBrush(QColor(ALERTA))
            pintor.drawEllipse(QRectF(lado * .62, 0, lado * .38, lado * .38))
        pintor.end()
        resultado.addPixmap(imagem)
    return resultado


def icone(nome, cor=AZUL):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{cor}" fill-opacity=".22" stroke="{cor}" stroke-width="1.9" '
           f'stroke-linecap="round" stroke-linejoin="round">{TRACOS[nome]}</svg>')
    return desenhar(svg.encode(), (16, 22, 32, 44, 48))


def logo(alerta=False):
    return desenhar(LOGO.read_bytes(), (16, 22, 24, 32, 48, 64, 128), alerta)


def bandeja(alerta=False):
    """Branco e chapado, como os outros ícones ao lado do relógio."""
    return desenhar(BANDEJA.read_bytes(), (16, 22, 24, 32, 44, 48, 64), alerta)


def texto(conteudo='', nome=''):
    rotulo = QLabel(conteudo)
    rotulo.setTextFormat(Qt.PlainText)
    rotulo.setWordWrap(True)
    rotulo.setObjectName(nome)
    return rotulo


def botao(titulo, acao, principal=False):
    novo = QPushButton(titulo)
    novo.setCursor(Qt.PointingHandCursor)
    if principal:
        novo.setObjectName('principal')
    novo.clicked.connect(lambda: acao())
    return novo


def cartao(pai, titulo='', explicacao=''):
    quadro = QFrame(objectName='cartao')
    coluna = QVBoxLayout(quadro)
    coluna.setContentsMargins(20, 16, 20, 18)
    coluna.setSpacing(12)
    if titulo:
        coluna.addWidget(texto(titulo, 'painel'))
    if explicacao:
        coluna.addWidget(texto(explicacao, 'fraco'))
    pai.addWidget(quadro)
    return coluna


def linha(pai, titulo, *pecas):
    fileira = QHBoxLayout()
    fileira.setSpacing(10)
    rotulo = QLabel(titulo)
    rotulo.setMinimumWidth(200)
    fileira.addWidget(rotulo)
    largas = [peca for peca in pecas if isinstance(peca, (QComboBox, Deslizante, Escolha))]
    for peca in pecas:
        peca.setAccessibleName(titulo)
        fileira.addWidget(peca, 1 if peca in largas else 0)
    if not largas:
        fileira.addStretch()
    pai.addLayout(fileira)
    return rotulo


def luz_de_fundo(pintor, area, centro, raio, forca=1):
    """A mesma luz da Central: azul de um lado, roxa do outro."""
    for cor, lado in (('#0f3c58', -1), ('#2c1d5c', 1)):
        meio = QPointF(centro.x() + lado * raio * .55, centro.y())
        brilho = QRadialGradient(meio, raio)
        for parte, alfa in ((0, 150), (.45, 70), (1, 0)):
            tom = QColor(cor)
            tom.setAlpha(round(alfa * forca))
            brilho.setColorAt(parte, tom)
        pintor.fillRect(area, brilho)
    if not hasattr(luz_de_fundo, 'grao'):  # um pouco de grão impede que a luz apareça em degraus
        grao = bytes(valor for nivel in random.Random(4).choices(range(8), k=160 * 160) for valor in (nivel,) * 4)
        luz_de_fundo.grao = QPixmap.fromImage(QImage(grao, 160, 160, QImage.Format_ARGB32_Premultiplied))
    pintor.fillRect(area, QBrush(luz_de_fundo.grao))


def porcento(leitura):
    """Quanto da barra acende; o controle do Xbox só informa um nível."""
    faixas = {'cheia': 100, 'alta': 80, 'normal': 60, 'baixa': 20, 'crítica': 5}
    return leitura.nivel if leitura.nivel is not None else faixas.get(leitura.faixa)


def pintar_carga(pintor, area, leitura):
    """Fileira de pequenas luzes, igual à dos medidores da Central."""
    quantas = max(8, min(24, int(area.width() // 13)))
    passo = (area.width() + 3) / quantas
    acesas = max(1, round((porcento(leitura) or 0) * quantas / 100)) if leitura.conhecida else 0
    pintor.setPen(Qt.NoPen)
    for numero in range(quantas):
        parte = numero / quantas
        if numero >= acesas:
            cor = QColor(150, 185, 215, 34)
        elif leitura.cabo:
            cor = QColor(CARGA)
        elif leitura.baixa:
            cor = QColor(ALERTA)
        elif not leitura.ligado:
            cor = QColor('#4a5b6b')
        else:
            cor = QColor(int(79 + parte * 70), int(200 - parte * 80), 247)
        pintor.setBrush(cor)
        pintor.drawRoundedRect(QRectF(area.left() + numero * passo, area.top(), passo - 3, area.height()), 2, 2)


class Aviso(QLabel):
    """Recado do rodapé. Sem recado e sem botões ao lado, o rodapé inteiro dá o lugar para a tela."""

    def __init__(self):
        super().__init__(objectName='fraco')
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)

    def setText(self, conteudo):
        super().setText(conteudo)
        if rodape := self.parentWidget():
            rodape.setVisible(bool(conteudo) or rodape.layout().count() > 1)


class Carga(QWidget):
    def __init__(self):
        super().__init__()
        self.leitura = None
        self.setFixedHeight(7)
        self.setAccessibleName('Bateria')

    def mostrar(self, leitura):
        self.leitura = leitura
        self.setAccessibleDescription(leitura.curta)
        self.update()

    def paintEvent(self, _):
        if self.leitura:
            pintor = QPainter(self)
            pintor.setRenderHint(QPainter.Antialiasing)
            pintar_carga(pintor, QRectF(self.rect()), self.leitura)


class Desenho:
    """Um SVG guardado já no tamanho em que aparece, para não ser refeito a cada pintura."""

    def __init__(self):
        self.svg, self.pronto, self.chave = QSvgRenderer(), QPixmap(), None

    def por(self, svg):
        self.svg.load(QByteArray(svg))
        self.chave = None

    def pintar(self, pintor, area, escala):
        tamanho = self.svg.viewBoxF().size().scaled(area.size(), Qt.KeepAspectRatio)
        if tamanho.isEmpty():
            return
        chave = round(tamanho.width() * escala), round(tamanho.height() * escala)
        if chave != self.chave:
            self.pronto, self.chave = QPixmap(*chave), chave
            self.pronto.fill(Qt.transparent)
            dentro = QPainter(self.pronto)
            dentro.setRenderHint(QPainter.Antialiasing)
            self.svg.render(dentro, QRectF(0, 0, *chave))
            dentro.end()
        lugar = QRectF(QPointF(), tamanho)
        lugar.moveCenter(area.center())
        pintor.setRenderHint(QPainter.SmoothPixmapTransform)
        pintor.drawPixmap(lugar, self.pronto, QRectF(self.pronto.rect()))


class Figura(QWidget):
    """O desenho de um aparelho dentro de uma tela."""

    def __init__(self):
        super().__init__()
        self.desenho = Desenho()

    def por(self, svg):
        self.desenho.por(svg)
        self.update()

    def paintEvent(self, _):
        self.desenho.pintar(QPainter(self), QRectF(self.rect()), self.devicePixelRatioF())


class Curto(QLabel):
    """Texto de uma linha só, cortado com reticências quando falta espaço."""

    def __init__(self, conteudo='', nome=''):
        super().__init__(objectName=nome)
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.por(conteudo)

    def por(self, conteudo):
        self.inteiro = conteudo
        self.cortar()

    def cortar(self):
        self.setText(self.fontMetrics().elidedText(self.inteiro, Qt.ElideRight, max(0, self.width())))

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self.cortar()

    def changeEvent(self, evento):
        super().changeEvent(evento)
        if evento.type() == evento.Type.FontChange:
            self.cortar()


class Quadro(QPushButton):
    """Uma parte dos ajustes do aparelho, com o que está valendo nela agora."""

    def __init__(self, titulo, sobre, roxo=False):
        super().__init__(objectName='quadro')
        self.setProperty('lado', 'roxo' if roxo else 'azul')
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(titulo)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        coluna = QVBoxLayout(self)
        coluna.setContentsMargins(16, 8, 14, 8)
        coluna.setSpacing(1)
        coluna.addStretch()
        self.sobre = Curto(sobre, 'fraco')
        for rotulo in (Curto(titulo, 'secao'), self.sobre):
            rotulo.setAttribute(Qt.WA_TransparentForMouseEvents)
            coluna.addWidget(rotulo)
        coluna.addStretch()

    def contar(self, sobre):
        self.sobre.por(sobre)
        self.setAccessibleDescription(sobre)


class Chave(QCheckBox):
    """Liga e desliga, com a bolinha que corre de um lado ao outro."""
    TRILHO = QSize(38, 22)

    def __init__(self, titulo):
        super().__init__(titulo)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(self.TRILHO.width() + 14 + self.fontMetrics().horizontalAdvance(self.text()), 30)

    def minimumSizeHint(self):
        return QSize(self.TRILHO.width() + 60, 30)

    def hitButton(self, ponto):
        return self.rect().contains(ponto)

    def enterEvent(self, evento):
        super().enterEvent(evento)
        self.update()

    def leaveEvent(self, evento):
        super().leaveEvent(evento)
        self.update()

    def paintEvent(self, _):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        trilho = QRectF(1, (self.height() - self.TRILHO.height()) / 2, self.TRILHO.width(), self.TRILHO.height())
        pintor.setOpacity(1 if self.isEnabled() else .45)
        ligada, foco = self.isChecked(), self.hasFocus() or self.underMouse()
        pintor.setPen(QPen(QColor(AZUL if foco or ligada else '#4a5661'), 1.4))
        pintor.setBrush(QColor(AZUL if ligada else '#10151a'))
        pintor.drawRoundedRect(trilho.adjusted(1, 1, -1, -1), 10, 10)
        pintor.setPen(Qt.NoPen)
        pintor.setBrush(QColor('#031419' if ligada else '#aeb8c2'))
        pintor.drawEllipse(QPointF(trilho.right() - 11 if ligada else trilho.left() + 11, trilho.center().y()), 6, 6)
        pintor.setPen(QColor('#f1f6ff'))
        inicio = self.TRILHO.width() + 12
        pintor.drawText(QRectF(inicio, 0, self.width() - inicio, self.height()), Qt.AlignVCenter | Qt.AlignLeft,
                        self.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.width() - inicio))


class SemRoda:
    """Rolar a página não pode mudar um ajuste sem querer."""

    def wheelEvent(self, evento):
        evento.ignore()


class Lista(SemRoda, QComboBox):
    def __init__(self):
        super().__init__()
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        self.setMaxVisibleItems(12)
        aberta = self.view().window()  # sem isto, a lista redonda abre dentro de um quadrado
        aberta.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        aberta.setAttribute(Qt.WA_TranslucentBackground)


class Barra(SemRoda, QSlider):
    """Clicar leva a bolinha até o ponto clicado, de onde já dá para arrastar."""
    BOTAO = 22

    def __init__(self, direcao):
        super().__init__(direcao)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        (self.setMinimumHeight if direcao == Qt.Horizontal else self.setMinimumWidth)(32)

    def ponto(self, lugar):
        deitada = self.orientation() == Qt.Horizontal
        return QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), round(lugar.x() if deitada else lugar.y()) - self.BOTAO // 2,
                                              (self.width() if deitada else self.height()) - self.BOTAO, not deitada)

    def mousePressEvent(self, evento):
        if evento.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self.setValue(self.ponto(evento.position()))

    def mouseMoveEvent(self, evento):
        if self.isSliderDown():
            self.setValue(self.ponto(evento.position()))

    def mouseReleaseEvent(self, _):
        self.setSliderDown(False)

    def paintEvent(self, _):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        pintor.setPen(Qt.NoPen)
        deitada = self.orientation() == Qt.Horizontal
        comprido, meio = (self.width(), self.height() / 2) if deitada else (self.height(), self.width() / 2)
        if not deitada:  # em pé, o mesmo desenho virado, com o começo embaixo
            pintor.translate(0, self.height())
            pintor.rotate(-90)
        x = self.BOTAO / 2 + (comprido - self.BOTAO) * (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        grosso = 8 if deitada else 6
        pintor.setBrush(QColor('#1a2632'))
        pintor.drawRoundedRect(QRectF(2, meio - grosso / 2, comprido - 4, grosso), grosso / 2, grosso / 2)
        cheia = QLinearGradient(0, 0, comprido, 0)
        cheia.setColorAt(0, QColor(AZUL if deitada else '#8f7bf6'))
        cheia.setColorAt(1, QColor('#8f7bf6' if deitada else AZUL))
        pintor.setBrush(cheia if self.isEnabled() else QColor('#2a3947'))
        pintor.drawRoundedRect(QRectF(2, meio - grosso / 2, x - 2, grosso), grosso / 2, grosso / 2)
        if self.hasFocus():
            pintor.setBrush(QColor(87, 207, 244, 70))
            pintor.drawEllipse(QPointF(x, meio), 13, 13)
        pintor.setBrush(QColor('#f1f6ff' if self.isEnabled() else '#56617a'))
        pintor.drawEllipse(QPointF(x, meio), 9.5, 9.5)


class Deslizante(QWidget):
    """Controle deslizante com o valor ao lado; `mudou` só dispara por ação da pessoa."""
    mudou = Signal(int)
    classe = Barra

    def __init__(self, minimo, maximo, formato=str, passo=1):
        super().__init__()
        self.formato, self.passo = formato, passo
        fileira = QHBoxLayout(self)
        fileira.setContentsMargins(0, 0, 0, 0)
        self.barra = self.classe(Qt.Horizontal)
        self.barra.setRange(minimo // passo, maximo // passo)
        self.valor = QLabel()
        self.valor.setMinimumWidth(80)
        self.valor.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        fileira.addWidget(self.barra, 1)
        fileira.addWidget(self.valor)
        self.valor.setText(formato(self.ler()))
        self.barra.valueChanged.connect(self._mostrar)

    def _mostrar(self, _):
        self.valor.setText(self.formato(self.ler()))
        self.mudou.emit(self.ler())

    def setAccessibleName(self, nome):
        self.barra.setAccessibleName(nome)

    def ler(self):
        return self.barra.value() * self.passo

    def por(self, valor):
        self.barra.blockSignals(True)
        self.barra.setValue(round(valor / self.passo))
        self.barra.blockSignals(False)
        self.barra.update()
        self.valor.setText(self.formato(self.ler()))


class Fluxo(QWidget):
    """Peças iguais em mais ou menos colunas, conforme a largura."""

    def __init__(self, pecas, minimo, maximo, espaco=10):
        super().__init__()
        self.pecas, self.minimo, self.maximo, self.colunas = pecas, minimo, maximo, 0
        self.grade = QGridLayout(self)
        self.grade.setContentsMargins(0, 0, 0, 0)
        self.grade.setSpacing(espaco)
        self.organizar(min(2, maximo))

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
        tamanho.setWidth(self.minimo)  # deixa a janela encolher; as colunas se ajustam em seguida
        return tamanho

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        espaco = self.grade.spacing()
        self.organizar(max(1, min(self.maximo, (self.width() + espaco) // (self.minimo + espaco))))


class Escolha(QWidget):
    """Botões lado a lado, com um só marcado; `mudou` só dispara por ação da pessoa."""
    mudou = Signal(int)

    def __init__(self, botoes):
        super().__init__()
        self.botoes, self.grupo = botoes, QButtonGroup(self)
        fileira = QHBoxLayout(self)
        fileira.setContentsMargins(0, 0, 0, 0)
        fileira.setSpacing(6)
        for codigo, peca in botoes.items():
            peca.setCheckable(True)
            peca.setCursor(Qt.PointingHandCursor)
            self.grupo.addButton(peca, codigo)
            fileira.addWidget(peca)
        fileira.addStretch()
        self.grupo.idClicked.connect(self.mudou.emit)

    def setAccessibleName(self, nome):
        """Cada botão já tem o próprio nome."""

    def ler(self):
        return self.grupo.checkedId() if self.grupo.checkedId() >= 0 else None

    def por(self, codigo):
        self.grupo.setExclusive(False)
        for chave, peca in self.botoes.items():
            peca.setChecked(chave == codigo)
        self.grupo.setExclusive(True)


def opcoes(nomes):
    """Escolha entre palavras: {código: nome}."""
    return Escolha({codigo: QPushButton(nome, objectName='opcao') for codigo, nome in nomes.items()})


def amostra(nome, cor):
    """Bolinha de uma cor; sem cor, o arco-íris."""
    peca = QPushButton()
    peca.setFixedSize(32, 32)
    peca.setToolTip(nome)
    peca.setAccessibleName(nome)
    fundo = cor or ('qconicalgradient(cx:0.5, cy:0.5, angle:0, stop:0 #ff3b3b, stop:0.17 #ffd52e, stop:0.33 #2fd94f, '
                    'stop:0.5 #2fe0f0, stop:0.67 #3f6bff, stop:0.83 #ff4fd0, stop:1 #ff3b3b)')
    peca.setStyleSheet(f'QPushButton {{ background: {fundo}; border: 3px solid #0c0d0e; border-radius: 16px; padding: 0; }}'
                       'QPushButton:hover, QPushButton:focus { border-color: #4a5661; }'
                       'QPushButton:checked { border-color: #57cff4; }'
                       'QPushButton:disabled { background: #1a2632; border-color: #0c0d0e; }')
    return peca


class Cor(QPushButton):
    mudou = Signal(str)

    def __init__(self, cor='0080ff'):
        super().__init__()
        self.setToolTip('Escolher a cor')
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(54, 32)
        self.clicked.connect(self._escolher)
        self.por(cor)

    def por(self, cor):
        self.cor = cor
        self.setStyleSheet(f'QPushButton {{ background: #{cor}; border: 1px solid #56617a; border-radius: 8px; padding: 0; }}'
                           'QPushButton:focus, QPushButton:hover { border: 2px solid #ffffff; }')

    def ler(self):
        return self.cor

    def _escolher(self):
        nova = QColorDialog.getColor(QColor('#' + self.cor), self.window(), 'Escolher a cor', QColorDialog.DontUseNativeDialog)
        if nova.isValid():
            self.por(nova.name()[1:])
            self.mudou.emit(self.cor)


class Cores(QWidget):
    """Cores prontas para um clique e, no fim, a cor em uso, que abre a escolha livre."""
    mudou = Signal(str)
    PRONTAS = (('Vermelho', 'ff2020'), ('Laranja', 'ff7a00'), ('Amarelo', 'ffd000'), ('Verde', '00e04a'), ('Ciano', '00d8ff'),
               ('Azul', '2050ff'), ('Roxo', '8a3cff'), ('Rosa', 'ff30c0'), ('Branco', 'ffffff'))

    def __init__(self):
        super().__init__()
        fileira = QHBoxLayout(self)
        fileira.setContentsMargins(0, 0, 0, 0)
        fileira.setSpacing(4)
        self.pecas = {}
        for nome, cor in self.PRONTAS:
            peca = self.pecas[cor] = amostra(nome, '#' + cor)
            peca.setCheckable(True)
            peca.setCursor(Qt.PointingHandCursor)
            peca.clicked.connect(lambda _, cor=cor: (self.por(cor), self.mudou.emit(cor)))
            fileira.addWidget(peca)
        self.livre = Cor()
        self.livre.setToolTip('Outra cor')
        self.livre.mudou.connect(lambda cor: (self.por(cor), self.mudou.emit(cor)))
        fileira.addSpacing(6)
        fileira.addWidget(self.livre)
        self.por('0080ff')

    def setAccessibleName(self, nome):
        self.livre.setAccessibleName(nome + ': outra cor')

    def por(self, cor):
        self.livre.por(cor)
        for codigo, peca in self.pecas.items():
            peca.setChecked(codigo == cor)

    def ler(self):
        return self.livre.ler()
