"""Aparência: ícones próprios, cores da Central Callas OS e peças repetidas da janela."""
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QColorDialog, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

AZUL, CINZA, ALERTA = '#3d8bfd', '#8b93a3', '#ff5c5c'
LOGO = Path(__file__).with_name('icones') / 'callas-perifericos.svg'
BANDEJA = LOGO.with_name('bandeja.svg')
TRACOS = {
    'fone': '<path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="2.5" y="13.5" width="4.5" height="7" rx="1.8"/>'
            '<rect x="17" y="13.5" width="4.5" height="7" rx="1.8"/>',
    'mouse': '<rect x="6" y="2.5" width="12" height="19" rx="6"/><path d="M12 6v4"/>',
    'teclado': '<rect x="1.8" y="6" width="20.4" height="12.5" rx="2.2"/>'
               '<path d="M5.5 10h.01M9 10h.01M12.5 10h.01M16 10h.01M18.6 10h.01M5.5 14.5h.01M8.5 14.5h7M18.6 14.5h.01"/>',
    'controle': '<path d="M7.5 6.5h9a5 5 0 0 1 4.900 4.100l1 5.600a2.700 2.700 0 0 1-4.700 2.200L15.500 16h-7l-2.200 2.400'
                'a2.700 2.700 0 0 1-4.700-2.200l1-5.600a5 5 0 0 1 4.900-4.100z"/><path d="M8 9.500v3M6.500 11h3M15.500 10h.01M17.500 12h.01"/>',
    'baterias': '<rect x="2" y="7" width="17" height="10" rx="2.5"/><path d="M22 10.5v3M5.5 10v4M9 10v4M12.5 10v4"/>',
    'sobre': '<circle cx="12" cy="12" r="9.2"/><path d="M12 11v5.500M12 7.500h.01"/>',
    'geral': '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2.2"/><circle cx="9" cy="17" r="2.2"/>',
}
ESTILO = '''
QWidget { background: #0d1016; color: #e8ecf4; font-size: 14px; }
QWidget#lateral { background: #090b10; border-right: 1px solid #1d2330; }
QLabel { background: transparent; }
QLabel#titulo { font-size: 22px; font-weight: 700; }
QLabel#secao { font-size: 15px; font-weight: 600; }
QLabel#fraco { color: #98a1b3; font-size: 13px; }
QLabel#carga { font-size: 26px; font-weight: 700; }
QFrame#cartao { background: #141924; border: 1px solid #222a39; border-radius: 12px; }
QFrame#cartao QWidget { background: transparent; }
QPushButton { background: #1c2331; border: 1px solid #2c3649; border-radius: 8px; padding: 8px 14px; }
QPushButton:hover { background: #253049; border-color: #3d8bfd; }
QPushButton:focus { border-color: #3d8bfd; }
QPushButton:disabled { color: #5c6576; border-color: #1d2330; }
QPushButton#principal { background: #2467d1; border-color: #3d8bfd; font-weight: 600; }
QPushButton#principal:hover { background: #2f78ec; }
QPushButton#principal:disabled { background: #1c2331; border-color: #1d2330; }
QPushButton#menu { background: transparent; border: 1px solid transparent; text-align: left; padding: 11px 12px; }
QPushButton#menu:hover { background: #141924; }
QPushButton#menu:checked { background: #16233b; border-color: #2a4d86; font-weight: 600; }
QFrame#cartao QPushButton { background: #1c2331; }
QFrame#cartao QPushButton#principal { background: #2467d1; }
QFrame#cartao QComboBox, QFrame#cartao QSpinBox, QFrame#cartao QLineEdit, QFrame#cartao QTableWidget,
QFrame#cartao QListWidget, QLineEdit {
  background: #0d1016; border: 1px solid #2c3649; border-radius: 7px; padding: 5px 8px; selection-background-color: #2467d1; }
QFrame#cartao QComboBox:focus, QFrame#cartao QSpinBox:focus, QFrame#cartao QLineEdit:focus,
QFrame#cartao QTableWidget:focus, QFrame#cartao QListWidget:focus { border-color: #3d8bfd; }
QComboBox QAbstractItemView { background: #141924; border: 1px solid #2c3649; selection-background-color: #2467d1; }
QHeaderView::section { background: #141924; color: #98a1b3; border: 0; padding: 5px; }
QProgressBar { background: #263044; border: 0; border-radius: 4px; max-height: 8px; min-height: 8px; }
QProgressBar::chunk { background: #3d8bfd; border-radius: 4px; }
QProgressBar[baixa="true"]::chunk { background: #ff5c5c; }
QSlider::groove:horizontal { background: #263044; height: 6px; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #3d8bfd; border-radius: 3px; }
QSlider::handle:horizontal { background: #e8ecf4; width: 16px; margin: -5px 0; border-radius: 8px; }
QSlider::groove:vertical { background: #263044; width: 6px; border-radius: 3px; }
QSlider::handle:vertical { background: #e8ecf4; height: 16px; margin: 0 -5px; border-radius: 8px; }
QSlider::handle:focus { background: #3d8bfd; }
QTabWidget::pane { border: 0; }
QTabBar::tab { background: transparent; color: #98a1b3; padding: 9px 16px; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: #e8ecf4; border-bottom-color: #3d8bfd; }
QScrollArea { border: 0; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #2c3649; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QCheckBox { spacing: 10px; }
QCheckBox::indicator { width: 18px; height: 18px; border: 1px solid #56617a; border-radius: 5px; background: #0d1016; }
QCheckBox::indicator:hover, QCheckBox::indicator:focus { border-color: #3d8bfd; }
QCheckBox::indicator:checked { background: #2467d1; border-color: #3d8bfd; image: url("ICONES/marca.svg"); }
QComboBox::drop-down { border: 0; width: 26px; }
QComboBox::down-arrow { image: url("ICONES/baixo.svg"); width: 14px; height: 14px; }
QSpinBox::up-button, QSpinBox::down-button { border: 0; width: 22px; background: transparent; }
QSpinBox::up-arrow { image: url("ICONES/cima.svg"); width: 12px; height: 12px; }
QSpinBox::down-arrow { image: url("ICONES/baixo.svg"); width: 12px; height: 12px; }
'''.replace('ICONES', LOGO.parent.as_posix())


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
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{cor}" stroke-width="1.9" '
           f'stroke-linecap="round" stroke-linejoin="round">{TRACOS[nome]}</svg>')
    return desenhar(svg.encode(), (16, 22, 32, 48))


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
    if principal:
        novo.setObjectName('principal')
    novo.clicked.connect(lambda: acao())
    return novo


def cartao(pai, titulo='', explicacao=''):
    quadro = QFrame(objectName='cartao')
    coluna = QVBoxLayout(quadro)
    coluna.setContentsMargins(18, 16, 18, 16)
    coluna.setSpacing(10)
    if titulo:
        coluna.addWidget(texto(titulo, 'secao'))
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
    largas = [peca for peca in pecas if isinstance(peca, (QComboBox, Deslizante))]
    for peca in pecas:
        peca.setAccessibleName(titulo)
        fileira.addWidget(peca, 1 if peca in largas else 0)
    if not largas:
        fileira.addStretch()
    pai.addLayout(fileira)
    return rotulo


class SemRoda:
    """Rolar a página não pode mudar um ajuste sem querer."""

    def wheelEvent(self, evento):
        evento.ignore()


class Lista(SemRoda, QComboBox):
    def __init__(self):
        super().__init__()
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)


class Barra(SemRoda, QSlider):
    pass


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
        self.valor.setText(self.formato(self.ler()))


class Cor(QPushButton):
    mudou = Signal(str)

    def __init__(self, cor='0080ff'):
        super().__init__()
        self.setToolTip('Escolher a cor')
        self.setFixedSize(54, 30)
        self.clicked.connect(self._escolher)
        self.por(cor)

    def por(self, cor):
        self.cor = cor
        self.setStyleSheet(f'QPushButton {{ background: #{cor}; border: 1px solid #56617a; border-radius: 7px; padding: 0; }}'
                           'QPushButton:focus, QPushButton:hover { border: 2px solid #ffffff; }')

    def ler(self):
        return self.cor

    def _escolher(self):
        nova = QColorDialog.getColor(QColor('#' + self.cor), self.window(), 'Escolher a cor', QColorDialog.DontUseNativeDialog)
        if nova.isValid():
            self.por(nova.name()[1:])
            self.mudou.emit(self.cor)
