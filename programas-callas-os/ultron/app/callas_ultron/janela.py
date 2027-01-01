"""A janela do Ultron: conversa, arquivos, vozes e o ícone ao lado do relógio."""

import locale
import math
import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QEvent, ClassInfo, QMimeData, QObject, QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtDBus import QDBusConnection
from PySide6.QtGui import (QAction, QActionGroup, QColor, QDesktopServices, QIcon, QPainter, QPainterPath, QPen,
                           QPixmap, QRadialGradient)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QRadioButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget)

from . import LOGS, PROGRAM, VERSION, VOICES, aprender, copia, ias, janelas, local, novidade, save_key, settle, topo, navegar

SOCKET = f'callas-ultron-{os.getuid()}'
AUTOSTART = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'autostart/callas-ultron.desktop'
RED = QColor('#ff3b30')
STATES = {  # texto, cor da esfera, agitação
    '': ('Iniciando...', '#8a5a5a', .3),
    'idle': ('Diga "Ultron" ou escreva', '#ff3b30', .35),
    'follow': ('Pode continuar falando', '#ff6a3a', .6),
    'hearing': ('Ouvindo você', '#ff8a4c', 1.3),
    'thinking': ('Pensando', '#ffb03a', 1.0),
    'speaking': ('Falando', '#ff2d2d', 1.6),
    'mudo': ('Microfone mudo. Clique no microfone para voltar', '#7d8394', .15),
    'na call': ('Conversando na call', '#ff6a3a', .9),
    'gravando': ('Gravando a sua voz', '#ff8a4c', 1.3),
    'paused': ('Microfone desligado', '#7d8394', .15),
    'error': ('Não encontrei o microfone', '#b45cff', .2),
    'sem modelo': ('Baixando o reconhecimento de voz', '#8a8fa3', .5),
}
DOING = {'copiar_minha_voz': 'Preparando a gravação', 'gravar_voz': 'Preparando a gravação', 'voz_no_microfone': 'Preparando a voz', 'conversar_na_call': 'Entrando na conversa', 'falar_na_call': 'Falando na call', 'ver_tela': 'Olhando a tela', 'web_search': 'Pesquisando', 'get_weather': 'Vendo o tempo', 'listar_pasta': 'Olhando a pasta',
         'ler_arquivo': 'Lendo o arquivo', 'ouvir_audio': 'Ouvindo o áudio', 'trocar_saida_de_som': 'Trocando o som',
         'investigar': 'Investigando', 'corrigir_arquivo': 'Preparando a correção', 'mover_som_de_programa': 'Trocando o som',
         'programar': 'Começando a programar', 'janela': 'Mexendo nas janelas', 'executar_comando': 'Rodando o comando', 'abrir_programa': 'Abrindo', 'abrir_site': 'Abrindo'}
STYLE = '''
* { font-size: 14px; color: #eceef5; }
#moldura { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #1d0c12, stop:.4 #0d0d15, stop:1 #07080d); border: 1px solid #3a1d25; border-radius: 18px; }
#moldura[cheia="sim"] { border: none; border-radius: 0; }
#marca { font-size: 12px; font-weight: 700; letter-spacing: 6px; color: #ff6a5c; }
#usando { color: #f3f4f8; background: #2a1518; border: 1px solid #ff3b30; border-radius: 9px; padding: 2px 10px; font-size: 12px; }
#usando:hover, #usando:focus { background: #3a1a20; }
#controle { border-radius: 13px; padding: 4px; }
#controle:hover, #controle:focus { background: #262b3b; }
#fechar { border-radius: 13px; padding: 4px; }
#fechar:hover, #fechar:focus { background: #c92a2a; }
#barra { background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.07); border-radius: 21px; }
QLabel { background: transparent; }
#secao { font-size: 12px; font-weight: 700; letter-spacing: 2px; color: #ff6a5c; }
QRadioButton, QCheckBox { spacing: 10px; }
QRadioButton::indicator, QCheckBox::indicator { width: 13px; height: 13px; border: 2px solid #8a8fa3; border-radius: 4px; }
QRadioButton::indicator { border-radius: 8px; }
QRadioButton::indicator:checked, QCheckBox::indicator:checked { background: #ff3b30; border-color: #ffb4ac; }
#titulo { font-size: 21px; font-weight: 700; letter-spacing: 3px; }
#situacao { color: #c3b4b8; }
#nome { font-size: 19px; font-weight: 600; }
#cartao { background: #141722; border: 1px solid #262b3b; border-radius: 12px; }
#cartao QLineEdit { padding: 8px; }
#cartao[uso="sim"] { border-color: #ff3b30; }
#guardada { color: #7fd69a; font-size: 13px; }
#aplicar { background: #c92a2a; border: 1px solid #c92a2a; border-radius: 11px; padding: 4px 12px; font-size: 12px; font-weight: 600; }
#aplicar:hover, #aplicar:focus { background: #e03535; }
#aplicar:disabled { background: #1c2030; border-color: #2f3549; color: #858ba0; }
#pequeno { color: #969cb0; font-size: 12px; }
#eu { background: #3a1a20; border: 1px solid #6b2a33; border-radius: 14px; padding: 9px 13px; }
#ele { background: #171a25; border: 1px solid #262b3b; border-radius: 14px; padding: 9px 13px; }
#campo { background: #141722; border: 1px solid #2b3042; border-radius: 19px; }
#campo[foco="sim"] { border: 1px solid #ff3b30; }
QLineEdit { background: transparent; border: none; padding: 7px 4px; selection-background-color: #a3262a; }
#chave { background: #141722; border: 1px solid #2b3042; border-radius: 10px; padding: 11px; }
#chave:focus { border-color: #ff3b30; }
QToolButton { background: transparent; border: none; border-radius: 16px; padding: 6px; }
QToolButton:hover, QToolButton:focus { background: #262b3b; }
QToolButton::menu-indicator { image: none; }
#principal { background: #c92a2a; border: none; border-radius: 10px; padding: 11px 18px; font-weight: 600; }
#principal:hover, #principal:focus { background: #e03535; }
#principal:disabled { background: #3a2226; color: #96888b; }
#comum { background: #1c2030; border: 1px solid #2f3549; border-radius: 10px; padding: 11px 18px; }
#comum:hover, #comum:focus { background: #272c40; }
#anexo { background: #1c2030; border: 1px solid #2f3549; border-radius: 11px; padding: 4px 10px; font-size: 12px; }
#anexo:hover, #anexo:focus { border-color: #ff3b30; }
#anexo:checked { background: #3a1a20; border-color: #ff3b30; }
QScrollArea, #conversa { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #333950; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; }
QMenu { background: #151825; border: 1px solid #2f3549; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 8px 26px 8px 14px; border-radius: 6px; }
QMenu::item:selected { background: #3a1a20; }
QMenu::item:disabled { color: #858ba0; }
QMenu::indicator { width: 14px; height: 14px; right: 8px; }
QMenu::separator { height: 1px; background: #2f3549; margin: 5px 8px; }
QMenu#escolha::item { padding-left: 30px; }
QMenu#escolha::indicator { left: 9px; }
QMessageBox { background: #11131c; }
QMessageBox QPushButton { background: #1c2030; border: 1px solid #2f3549; border-radius: 8px; padding: 8px 16px; }
'''


def draw_orb(painter, box, color, phase=0.0, energy=.3):
    """A esfera: núcleo aceso, anéis girando e pontos em órbita."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    center, radius = box.center(), min(box.width(), box.height()) / 2
    beat = 1 + .05 * energy * math.sin(phase * 3.1)
    glow = QRadialGradient(center, radius)
    for stop, alpha in ((0, 120), (.45, 60), (1, 0)):
        glow.setColorAt(stop, QColor(color.red(), color.green(), color.blue(), alpha))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(center, radius, radius)
    core = QRadialGradient(center - QPointF(radius * .1, radius * .12), radius * .42 * beat)
    core.setColorAt(0, QColor('#fff1e8'))
    core.setColorAt(.35, color.lighter(125))
    core.setColorAt(1, color.darker(230))
    painter.setBrush(core)
    painter.drawEllipse(center, radius * .36 * beat, radius * .36 * beat)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for index, (size, squash, speed) in enumerate(((.62, .34, 1), (.7, .5, -.7), (.78, .22, .5))):
        painter.save()
        painter.translate(center)
        painter.rotate(phase * 22 * speed + index * 60)
        line = QColor(color)
        line.setAlpha(190 - index * 40)
        painter.setPen(QPen(line, max(1, radius * .028)))
        wide, tall = radius * size, radius * size * squash * (1 + .16 * energy * math.sin(phase * 2.3 + index))
        painter.drawEllipse(QPointF(0, 0), wide, tall)
        angle = phase * (1.4 + energy) * speed + index * 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color.lighter(150))
        painter.drawEllipse(QPointF(wide * math.cos(angle), tall * math.sin(angle)), radius * .045, radius * .045)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.restore()


def orb_icon(color=RED):
    icon = QIcon()
    for size in (22, 32, 64, 128, 256):
        image = QPixmap(size, size)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        draw_orb(painter, QRectF(0, 0, size, size), color, .6, .3)
        painter.end()
        icon.addPixmap(image)
    return icon


class Orb(QWidget):
    def __init__(self, size):
        super().__init__()
        self.setFixedSize(size, size)
        self.color, self.goal, self.energy, self.phase = QColor('#8a5a5a'), QColor('#8a5a5a'), .3, 0.0
        self.timer = QTimer(self, interval=33, timeout=self.step)

    def showEvent(self, event):
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()  # escondido não gasta nada

    def set(self, color, energy):
        self.goal, self.energy = QColor(color), energy
        # Parado, meio passo por segundo a menos: quase nada de processador com a janela aberta.
        self.timer.setInterval(33 if energy > .4 else 66)

    def step(self):
        self.phase += self.timer.interval() / 1000 * (1 + self.energy)
        mix = lambda now, goal: round(now + (goal - now) * .15)  # noqa: E731
        self.color = QColor(mix(self.color.red(), self.goal.red()), mix(self.color.green(), self.goal.green()),
                            mix(self.color.blue(), self.goal.blue()))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        draw_orb(painter, QRectF(self.rect()), self.color, self.phase, self.energy)


def glyph(name, color='#c9cddb'):
    """Ícones de traço próprios: não dependem do tema da pessoa."""
    image = QPixmap(48, 48)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(color), 3.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    path = QPainterPath()
    if name == 'anexar':
        path.moveTo(34, 21)
        path.lineTo(21, 34)
        path.cubicTo(13, 41, 4, 31, 11, 24)
        path.lineTo(26, 10)
        path.cubicTo(32, 5, 40, 13, 34, 19)
        path.lineTo(21, 31)
        path.cubicTo(17, 34, 13, 30, 17, 26)
        path.lineTo(28, 15)
    elif name == 'enviar':
        path.moveTo(24, 38)
        path.lineTo(24, 11)
        path.moveTo(13, 22)
        path.lineTo(24, 11)
        path.lineTo(35, 22)
    elif name.startswith('microfone'):
        path.addRoundedRect(QRectF(18, 7, 12, 21), 6, 6)
        path.moveTo(11, 23)
        path.cubicTo(11, 40, 37, 40, 37, 23)
        path.moveTo(24, 36)
        path.lineTo(24, 42)
        if name.endswith('desligado'):
            path.moveTo(9, 8)
            path.lineTo(39, 40)
    elif name == 'voz':
        for x, half in ((9, 4), (16.5, 10), (24, 16), (31.5, 9), (39, 5)):
            path.moveTo(x, 24 - half)
            path.lineTo(x, 24 + half)
    elif name == 'menu':
        for x in (12, 24, 36):
            path.addEllipse(QPointF(x, 24), 1.6, 1.6)
    elif name == 'engrenagem':
        for step in range(8):
            angle = step * math.pi / 4
            path.moveTo(24 + 12 * math.cos(angle), 24 + 12 * math.sin(angle))
            path.lineTo(24 + 18 * math.cos(angle), 24 + 18 * math.sin(angle))
        path.addEllipse(QPointF(24, 24), 12, 12)
        path.addEllipse(QPointF(24, 24), 4, 4)
    elif name == 'chave':
        path.addEllipse(QPointF(16, 31), 8, 8)
        path.moveTo(22, 25)
        path.lineTo(38, 9)
        path.moveTo(32, 15)
        path.lineTo(38, 21)
    elif name == 'olho':
        path.moveTo(6, 24)
        path.cubicTo(14, 9, 34, 9, 42, 24)
        path.cubicTo(34, 39, 14, 39, 6, 24)
        path.addEllipse(QPointF(24, 24), 5, 5)
    elif name == 'minimizar':
        path.moveTo(14, 24)
        path.lineTo(34, 24)
    elif name == 'maximizar':
        path.addRoundedRect(QRectF(14, 14, 20, 20), 4, 4)
    elif name == 'fechar':
        path.moveTo(15, 15)
        path.lineTo(33, 33)
        path.moveTo(33, 15)
        path.lineTo(15, 33)
    elif name == 'parar':
        path.addRoundedRect(QRectF(15, 15, 18, 18), 3, 3)
    painter.drawPath(path)
    painter.end()
    return QIcon(image)


class Bubble(QLabel):
    def __init__(self, text, mine):
        super().__init__(text)
        self.setObjectName('eu' if mine else 'ele')
        self.setTextFormat(Qt.TextFormat.PlainText)  # o texto vem de fora: nunca vira HTML
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.fit()

    def setText(self, text):
        super().setText(text)
        self.fit()

    def fit(self):
        """Balão do tamanho do texto, até o limite que a janela dá."""
        self.ensurePolished()  # a letra certa só vale depois do estilo
        limit = getattr(self, 'limit', 380)
        wide = max(self.fontMetrics().horizontalAdvance(line) for line in (self.text() or ' ').split('\n')) + 36
        self.setFixedWidth(min(limit, max(46, wide)))


@ClassInfo({'D-Bus Interface': 'br.com.callas.ultron'})
class Answers(QObject):
    """Por onde o KWin responde quais janelas estão abertas."""

    def __init__(self, parent):
        super().__init__(parent)
        from . import audio
        self.windows = audio.windows = audio.Windows()
        janelas.ask = self.windows.ask
        bus = QDBusConnection.sessionBus()
        self.working = bus.registerObject('/Ultron', self, QDBusConnection.RegisterOption.ExportAllSlots) and bus.registerService('br.com.callas.ultron')

    @Slot(str)
    def janelas(self, text):
        self.windows.receive(text)


EDGE = 5  # a faixa em volta da moldura que estica a janela


class TitleBar(QWidget):
    """A barra de cima é dele: arrasta a janela, minimiza, maximiza e fecha."""

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.setFixedHeight(40)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 8, 10, 0)
        row.setSpacing(4)
        row.addWidget(QLabel('ULTRON', objectName='marca'))
        row.addSpacing(10)
        self.using = QToolButton(objectName='usando', toolTip='A inteligência que responde agora. Clique para escolher outra.',
                                 visible=False, cursor=Qt.CursorShape.PointingHandCursor, popupMode=QToolButton.ToolButtonPopupMode.InstantPopup)
        self.minds = QMenu(self.using, objectName='escolha')
        self.minds.aboutToShow.connect(window.fill_minds)
        self.using.setMenu(self.minds)
        row.addWidget(self.using, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch()
        self.gear = QToolButton(icon=glyph('engrenagem'), iconSize=QSize(18, 18), toolTip='Configurações', objectName='controle', visible=False,
                                cursor=Qt.CursorShape.PointingHandCursor)
        self.gear.setAccessibleName('Configurações')
        self.gear.clicked.connect(lambda: window.toggle_settings())
        row.addWidget(self.gear)
        for icon, tip, action in (('minimizar', 'Minimizar', window.showMinimized), ('maximizar', 'Maximizar', window.toggle_size), ('fechar', 'Fechar', window.close)):
            button = QToolButton(icon=glyph(icon), iconSize=QSize(18, 18), toolTip=tip, objectName='fechar' if icon == 'fechar' else 'controle')
            button.setAccessibleName(tip)
            button.clicked.connect(lambda _=False, action=action: action())
            row.addWidget(button)

    def mousePressEvent(self, event):
        handle = self.window_.windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle:
            handle.startSystemMove()

    def mouseDoubleClickEvent(self, event):
        self.window_.toggle_size()


class Window(QWidget):
    event_in = Signal(str, object)

    def __init__(self, engine_factory=None):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)  # moldura e botões são os dele, não os do KDE
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)  # para o cursor avisar que a borda estica
        self.setWindowTitle('Ultron')
        self.setAcceptDrops(True)
        self.resize(480, 760)
        self.setMinimumSize(380, 520)
        self.engine, self.factory, self.top = None, engine_factory, None
        self.files, self.answer, self.quitting, self.busy = [], None, False, False
        self.saved, self.disks, self.restarting, self.starting = [], [], False, False
        self.hidden = False
        self.event_in.connect(self.receive)
        self.pages = QStackedWidget()
        self.edge = QVBoxLayout(self)
        self.edge.setContentsMargins(EDGE, EDGE, EDGE, EDGE)
        self.frame = QFrame(objectName='moldura')
        self.frame.setCursor(Qt.CursorShape.ArrowCursor)
        self.edge.addWidget(self.frame)
        inside = QVBoxLayout(self.frame)
        inside.setContentsMargins(1, 1, 1, 1)
        inside.setSpacing(0)
        self.bar = TitleBar(self)
        inside.addWidget(self.bar)
        inside.addWidget(self.pages, 1)
        self.pages.addWidget(self.key_page())
        self.pages.addWidget(self.chat_page())
        self.pages.addWidget(self.minds_page())
        self.pages.addWidget(self.settings_page())
        self.tray = self.make_tray()
        self.look_for_copies()
        if ias.anyone():
            self.begin()
        else:
            self.key_field.setFocus()

    # --- chave ---

    def key_page(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(34, 30, 34, 30)
        box.setSpacing(14)
        box.addStretch()
        orb = Orb(170)
        orb.set('#ff3b30', .6)
        box.addWidget(orb, alignment=Qt.AlignmentFlag.AlignHCenter)
        title = QLabel('ULTRON', objectName='titulo', alignment=Qt.AlignmentFlag.AlignCenter)
        box.addWidget(title)
        text = QLabel('Falta só a chave gratuita de uma inteligência, que é quem pensa por ele. Escolha uma, crie a chave no site e cole aqui.',
                      objectName='situacao', wordWrap=True, alignment=Qt.AlignmentFlag.AlignCenter)
        box.addWidget(text)
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addStretch()
        self.key_choices = QButtonGroup(self)
        for place, who in enumerate(ias.FIRST):
            choice = QPushButton(ias.title(who), objectName='anexo', checkable=True)
            self.key_choices.addButton(choice, place)
            line.addWidget(choice)
        line.addStretch()
        box.addLayout(line)
        more = QPushButton('Adicionar mais IAs', objectName='anexo')
        more.clicked.connect(lambda: (self.more_minds.setChecked(True), self.show_minds()))
        box.addWidget(more, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.key_about = QLabel(objectName='pequeno', wordWrap=True, alignment=Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.key_about)
        self.key_site = QPushButton(objectName='comum')
        self.key_site.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(ias.PROVIDERS[self.key_who]['site'])))
        box.addWidget(self.key_site)
        self.key_choices.idClicked.connect(lambda place: (self.choose_key(ias.FIRST[place]), self.key_text.setText('Ela fica guardada só neste computador.')))
        self.key_choices.button(0).setChecked(True)
        self.choose_key(ias.FIRST[0])
        self.key_field = QLineEdit(objectName='chave', placeholderText='Cole a chave aqui')
        self.key_field.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_field.setAccessibleName('Chave')
        self.key_field.returnPressed.connect(self.check_key)
        self.key_field.textChanged.connect(lambda value: self.key_button.setEnabled(bool(value.strip())))
        box.addWidget(self.key_field)
        self.key_button = QPushButton('Salvar e começar', objectName='principal', enabled=False)
        self.key_button.clicked.connect(self.check_key)
        box.addWidget(self.key_button)
        self.key_text = QLabel('Ela fica guardada só neste computador.', objectName='pequeno', wordWrap=True,
                               alignment=Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.key_text)
        self.back_button = QPushButton('Trazer o Ultron de volta', objectName='comum', visible=False)
        self.back_button.clicked.connect(lambda: self.saved and self.bring_back(self.saved[0]))
        box.addWidget(self.back_button)
        self.key_back = QPushButton('Voltar', objectName='comum', visible=False)
        self.key_back.clicked.connect(lambda: self.pages.setCurrentIndex(1))
        box.addWidget(self.key_back)
        box.addStretch()
        return page

    def choose_key(self, who):
        self.key_who = who
        self.key_about.setText(ias.PROVIDERS[who]['about'] + ' Se o site não liberar a chave, escolha outra.')
        self.key_site.setText('Pegar a chave no site ' + ias.PROVIDERS[who]['of'])

    def check_key(self):
        value = self.key_field.text().strip()
        if not value or not self.key_button.isEnabled():
            return
        starts = ias.PROVIDERS[self.key_who]['starts']
        who = ias.recognise(value) or ('' if starts or value.startswith('sk-') else self.key_who)
        if not who:
            self.key_text.setText('Não reconheci essa chave.' + (f" A {ias.PROVIDERS[self.key_who]['of']} começa com {starts}" if starts else ''))
            return
        self.key_button.setEnabled(False)
        self.key_text.setText('Conferindo a chave...')
        threading.Thread(target=lambda: self.event_in.emit('chave', (who, value, ias.check(who, value))), daemon=True).start()

    def key_checked(self, who, value, answer):
        name = ias.PROVIDERS[who]['of']
        self.mind_rows[who]['note'] = 'Chave não aceita' if answer == 'recusada' else ''
        if answer == 'recusada':
            text = f'A chave {name} não foi aceita. Copie de novo no site e confira se veio inteira.'
        else:
            save_key(value, ias.PROVIDERS[who]['key'])
            ias.renew()
            text = f'Chave {name} guardada.' if answer == 'certa' else f'Chave {name} guardada, mas não consegui conferir agora.'
        self.key_button.setEnabled(True)
        self.key_text.setText('Ela fica guardada só neste computador.' if answer != 'recusada' else text)
        if self.pages.currentIndex() == 2 or answer == 'recusada':
            self.minds_text.setText(text)
            self.show_minds_state()
        else:
            self.key_field.clear()
            self.begin()
            if answer != 'certa':
                self.add(text + ' Se eu não responder, veja a internet.', False)
        if answer != 'recusada':
            self.mind_rows[who]['field'].clear()
            self.mind_rows[who]['changing'] = False
            self.show_minds_state()

    # --- inteligências ---

    def minds_page(self):
        """Uma linha por inteligência, na ordem em que elas assumem."""
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(22, 16, 22, 16)
        box.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(QLabel('Inteligências e chaves', objectName='nome'), 1)
        back = QPushButton('Voltar', objectName='anexo')
        back.clicked.connect(self.leave_minds)
        head.addWidget(back)
        box.addLayout(head)
        box.addWidget(QLabel('Cole a chave de API na linha de cada uma. Quando uma chega no limite, a próxima continua a conversa. Embaixo de cada uma diz se é grátis, e você não precisa de todas.',
                             objectName='situacao', wordWrap=True))
        line = QHBoxLayout()
        line.setSpacing(8)
        self.modes = QButtonGroup(self)
        for place, name in enumerate(ias.MODES.values()):
            choice = QPushButton(name, objectName='anexo', checkable=True)
            self.modes.addButton(choice, place)
            line.addWidget(choice)
        line.addStretch()
        self.modes.idClicked.connect(self.choose_mode)
        box.addLayout(line)
        self.mode_text = QLabel(objectName='pequeno', wordWrap=True)
        box.addWidget(self.mode_text)
        body = QWidget(objectName='conversa')
        rows = QVBoxLayout(body)
        rows.setContentsMargins(0, 4, 4, 4)
        rows.setSpacing(10)
        self.mind_rows = {'local': self.mind_row(rows, 'IA deste computador', 'Responde o papo e os pedidos simples, sem internet e sem limite. '
                                                 'Com jogo pesado, ou com a memória curta, ela fica desligada e só a nuvem responde.')}
        button = QPushButton('Baixar (7 GB)', objectName='anexo')
        button.clicked.connect(self.local_button)
        self.mind_rows['local']['line'].addWidget(button)
        self.mind_rows['local']['line'].addStretch()
        self.mind_rows['local']['button'] = button
        for who, data in ias.PROVIDERS.items():
            row = self.mind_rows[who] = self.mind_row(rows, data['title'], data['about'])
            field = QLineEdit(objectName='chave', placeholderText='Cole a chave aqui')
            field.setEchoMode(QLineEdit.EchoMode.Password)
            field.setAccessibleName('Chave da ' + data['title'])
            field.returnPressed.connect(lambda who=who: self.check_mind(who))
            site = QPushButton('Pegar a chave', objectName='anexo')
            site.clicked.connect(lambda _=False, page=data['site']: QDesktopServices.openUrl(QUrl(page)))
            saved = QLabel('✓ Chave guardada', objectName='guardada')
            clear = QLineEdit(objectName='chave', readOnly=True)
            clear.setAccessibleName('Chave guardada da ' + data['title'])
            eye = QToolButton(icon=glyph('olho'), iconSize=QSize(18, 18), checkable=True, cursor=Qt.CursorShape.PointingHandCursor)
            eye.toggled.connect(lambda on, who=who: self.reveal(who, on))
            copy = QPushButton('Copiar', objectName='anexo')
            copy.clicked.connect(lambda _=False, who=who: self.copy_key(who))
            apply = QPushButton('Aplicar', objectName='aplicar', enabled=False)
            apply.clicked.connect(lambda _=False, who=who: self.check_mind(who))
            field.textChanged.connect(lambda text, who=who: self.typed_key(who, text))
            change = QPushButton('Trocar', objectName='anexo')
            change.clicked.connect(lambda _=False, who=who: self.change_mind(who))
            remove = QPushButton('Remover', objectName='anexo')
            remove.clicked.connect(lambda _=False, who=who: self.remove_mind(who))
            row['line'].addWidget(saved, 1)
            row['line'].addWidget(field, 1)
            row['line'].addWidget(clear, 1)
            for button in (eye, copy, apply, site, change, remove):
                row['line'].addWidget(button)
            row.update(field=field, saved=saved, apply=apply, site=site, change=change, remove=remove, clear=clear, eye=eye, copy=copy, changing=False, note='')
        self.more_minds = QPushButton('Adicionar mais IAs', objectName='anexo', checkable=True)
        self.more_minds.toggled.connect(self.show_minds_state)
        rows.insertWidget(rows.indexOf(self.mind_rows[next(who for who, data in ias.PROVIDERS.items() if data.get('more'))]['card']), self.more_minds,
                          alignment=Qt.AlignmentFlag.AlignLeft)
        rows.addStretch()
        scroll = QScrollArea(widgetResizable=True, horizontalScrollBarPolicy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        box.addWidget(scroll, 1)
        self.minds_text = QLabel('As chaves ficam guardadas só neste computador.', objectName='pequeno', wordWrap=True)
        box.addWidget(self.minds_text)
        self.minds_timer = QTimer(self, interval=2000, timeout=self.show_minds_state)
        return page

    def mind_row(self, rows, title, about):
        card = QFrame(objectName='cartao')
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 11, 14, 12)
        box.setSpacing(6)
        top = QHBoxLayout()
        top.addWidget(QLabel(title), 1)
        state = QLabel(objectName='pequeno', wordWrap=True, alignment=Qt.AlignmentFlag.AlignRight)
        top.addWidget(state, 1)
        box.addLayout(top)
        box.addWidget(QLabel(about, objectName='pequeno', wordWrap=True))
        line = QHBoxLayout()
        line.setSpacing(8)
        box.addLayout(line)
        rows.addWidget(card)
        return {'state': state, 'line': line, 'card': card}

    def choose_mode(self, place):
        mode = list(ias.MODES)[place]
        if self.engine:
            self.minds_text.setText(self.engine.set_mind_mode(mode))
        self.show_mode()

    def show_mode(self):
        self.modes.button(list(ias.MODES).index(ias.MODE['now'])).setChecked(True)
        self.mode_text.setText({
            'auto': (f"Começa pela {ias.title(ias.MODE['first'])}. " if ias.MODE['first'] else '') +
                    'A nuvem responde e a IA deste computador aprende com ela, assumindo quando a nuvem falta. Com a chave do Gemini, a conversa é ao vivo.',
            'nuvem': 'Costuma ser o mais rápido. Com a chave da Groq, o áudio do que você fala com o Ultron também vai para ela virar texto.',
            'local': 'Funciona sem internet e nada do que você pede vai para as IAs da nuvem. É mais lento e sabe menos: a conversa ao vivo fica desligada.'}[ias.MODE['now']])

    def show_minds(self):
        self.hide_keys()
        self.show_mode()
        self.pages.setCurrentIndex(2)
        self.minds_text.setText('As chaves ficam guardadas só neste computador.')
        self.show_minds_state()
        self.minds_timer.start()

    def show_minds_state(self):
        if self.pages.currentIndex() != 2 or not self.isVisible():
            self.minds_timer.stop()
        for who in ias.PROVIDERS:
            state = ias.situation(who)
            row = self.mind_rows[who]
            # As menos usadas ficam guardadas até a pessoa pedir; com chave, aparecem sempre.
            row['card'].setVisible(not ias.PROVIDERS[who].get('more') or self.more_minds.isChecked() or state != 'Sem chave')
            row['state'].setText(row['note'] or state)
            self.mark(row, state == 'Em uso')
            if state == 'Sem chave':
                row['changing'] = False
            entry = state == 'Sem chave' or row['changing']
            if entry and row['eye'].isChecked():
                row['eye'].setChecked(False)
            shown = row['eye'].isChecked()
            row['eye'].setToolTip('Esconder a chave' if shown else 'Ver a chave')
            row['eye'].setAccessibleName(row['eye'].toolTip() + ' da ' + ias.PROVIDERS[who]['title'])
            row['saved'].setText('✕ Chave não aceita' if state == 'Chave recusada' else '✓ Chave guardada')
            for name, visible in (('field', entry), ('apply', entry), ('site', entry), ('saved', not entry and not shown), ('clear', shown),
                                  ('eye', not entry), ('copy', shown), ('change', state != 'Sem chave'), ('remove', not entry)):
                row[name].setVisible(visible)
            row['change'].setText('Cancelar' if row['changing'] else 'Trocar')
        row, state = self.mind_rows['local'], local.situation()
        if ias.LAST['who'] == ias.LOCAL and state == 'Pronta':
            state = 'Em uso'
        self.mark(row, state == 'Em uso')
        row['state'].setText(state)
        row['button'].setText('Remover' if local.installed() else 'Baixar (7 GB)')
        row['button'].setEnabled(state != 'Baixando' and (local.installed() or local.fits()))

    @staticmethod
    def mark(row, used):
        """A inteligência que está respondendo fica com a borda acesa."""
        if row['card'].property('uso') != ('sim' if used else ''):
            row['card'].setProperty('uso', 'sim' if used else '')
            row['card'].style().polish(row['card'])

    def reveal(self, who, on):
        row = self.mind_rows[who]
        row['clear'].setText(ias.key_of(who) if on else '')
        row['clear'].setCursorPosition(0)
        self.show_minds_state()

    def copy_key(self, who):
        data = QMimeData()
        data.setText(ias.key_of(who))
        data.setData('x-kde-passwordManagerHint', b'secret')  # o Klipper não guarda no histórico
        QApplication.clipboard().setMimeData(data)
        self.minds_text.setText(f"Chave {ias.PROVIDERS[who]['of']} copiada.")

    def hide_keys(self):
        for row in self.mind_rows.values():
            if 'eye' in row:
                row['eye'].setChecked(False)

    def typed_key(self, who, text):
        self.mind_rows[who]['apply'].setEnabled(bool(text.strip()))
        self.mind_rows[who]['note'] = ''

    def note(self, who, text):
        """O resultado aparece no cartão da própria IA, além do rodapé."""
        self.mind_rows[who]['note'] = text
        self.show_minds_state()

    def change_mind(self, who):
        row = self.mind_rows[who]
        row['changing'] = not row['changing']
        row['field'].clear()
        self.show_minds_state()
        if row['changing']:
            row['field'].setFocus()

    def remove_mind(self, who):
        save_key('', ias.PROVIDERS[who]['key'])
        ias.renew()
        if ias.LAST['who'] == who:
            ias.LAST['who'] = ''
        self.minds_text.setText(f"Chave {ias.PROVIDERS[who]['of']} removida deste computador.")
        self.show_minds_state()

    def leave_minds(self):
        self.hide_keys()
        if ias.anyone():
            self.begin()
        else:
            self.pages.setCurrentIndex(0)

    def check_mind(self, who):
        value = self.mind_rows[who]['field'].text().strip()
        if not value:
            return
        starts, other = ias.PROVIDERS[who]['starts'], ias.recognise(value)
        if other and other != who or starts and not value.startswith(starts):
            self.minds_text.setText(f"Essa chave é {ias.PROVIDERS[other]['of']}. Cole no lugar dela." if other else f"A chave {ias.PROVIDERS[who]['of']} começa com {starts}")
            self.note(who, 'Chave de outra IA')
            return
        self.minds_text.setText('Conferindo a chave...')
        self.note(who, 'Conferindo...')
        self.mind_rows[who]['apply'].setEnabled(False)
        threading.Thread(target=lambda: self.event_in.emit('chave', (who, value, ias.check(who, value))), daemon=True).start()

    def local_button(self):
        if local.installed():
            local.remove()
            self.minds_text.setText('A IA deste computador foi removida.')
            self.show_minds_state()
            return

        def run():
            try:
                local.install()
                local.wake()
                text = 'A IA deste computador está pronta. Agora eu converso mesmo sem internet.'
            except (RuntimeError, OSError) as error:
                text = str(error)
            self.event_in.emit('ia-local', text)
        self.minds_text.setText('Baixando. Pode fechar esta tela, eu aviso quando terminar.')
        threading.Thread(target=run, daemon=True).start()
        QTimer.singleShot(100, self.show_minds_state)

    # --- configurações ---

    def settings_page(self):
        """Uma tela inteira, com tudo à vista: nada de menu por cima da janela."""
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(22, 16, 14, 16)
        box.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(QLabel('Configurações', objectName='nome'), 1)
        back = QPushButton('Voltar', objectName='anexo')
        back.clicked.connect(self.toggle_settings)
        head.addWidget(back)
        box.addLayout(head)
        self.settings_scroll = QScrollArea(widgetResizable=True, horizontalScrollBarPolicy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        box.addWidget(self.settings_scroll, 1)
        return page

    def toggle_settings(self):
        if self.pages.currentIndex() == 3:
            self.pages.setCurrentIndex(1)
            self.text.setFocus()
        else:
            self.fill_settings()
            self.pages.setCurrentIndex(3)

    def fill_settings(self):
        place = self.settings_scroll.verticalScrollBar().value()
        body = QWidget(objectName='conversa')
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 8, 0)
        column.setSpacing(7)
        self.lay_out(self.options, column)
        column.addStretch()
        self.settings_scroll.setWidget(body)
        QTimer.singleShot(0, lambda: self.settings_scroll.verticalScrollBar().setValue(place))

    def lay_out(self, menu, column):
        for action in menu.actions():
            title = action.text().removesuffix('...')
            if action.isSeparator():
                column.addSpacing(10)
                if title:
                    column.addWidget(QLabel(title, objectName='secao'))
            elif inner := action.menu():
                if not action.isEnabled():
                    continue
                column.addSpacing(10)
                column.addWidget(QLabel(title, objectName='secao'))
                inner.aboutToShow.emit()  # o conteúdo que muda é montado na hora de mostrar
                self.lay_out(inner, column)
            elif not action.isEnabled():
                column.addWidget(QLabel(title, objectName='pequeno', wordWrap=True))
            else:
                if action.isCheckable():
                    group = action.actionGroup()
                    button = (QRadioButton if group and group.isExclusive() else QCheckBox)(title)
                    button.setAutoExclusive(False)
                    button.setChecked(action.isChecked())
                else:
                    button = QPushButton(title, objectName='anexo')
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                if action.toolTip() != action.text():
                    button.setToolTip(action.toolTip())
                button.clicked.connect(lambda _=False, action=action: self.choose_setting(action))
                column.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)

    def choose_setting(self, action):
        stays = action.isCheckable() or action is self.mic
        action.trigger()
        if self.pages.currentIndex() != 3:
            return
        if stays:
            QTimer.singleShot(0, self.fill_settings)  # depois do clique: o botão que o fez ainda existe
        else:
            self.pages.setCurrentIndex(1)  # o resultado aparece na conversa

    # --- conversa ---

    def chat_page(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(18, 14, 18, 16)
        box.setSpacing(10)
        box.addSpacing(18)
        self.above = QWidget()  # sem conversa na tela, o átomo fica no meio da janela
        box.addWidget(self.above, 1)
        self.orb = Orb(132)
        box.addWidget(self.orb, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.status = QLabel(STATES[''][0], objectName='situacao', wordWrap=True, alignment=Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.status)
        menu = self.options = QMenu(self)  # nunca aparece: a tela de configurações é montada a partir dele
        menu.addSection('Microfone')
        self.mic = menu.addAction(glyph('microfone'), 'Desligar o microfone', self.toggle_mic)
        sense = menu.addMenu('Sensibilidade do microfone')
        self.sense = QActionGroup(sense)
        for title, gain in (('Normal', 1.0), ('Alta', 2.0), ('Muito alta', 3.5)):
            action = sense.addAction(title)
            action.setCheckable(True)
            action.setData(gain)
            self.sense.addAction(action)
            action.triggered.connect(lambda _=False, gain=gain: self.engine and self.engine.keep('mic_ganho', gain))
        sense.aboutToShow.connect(self.show_sense)
        self.voice = menu.addMenu(glyph('voz'), 'Voz')
        self.voice.aboutToShow.connect(self.fill_voices)
        mind = menu.addMenu('Qual IA responde')
        self.mind = QActionGroup(mind)
        for title, mode in (('Híbrido: nuvem responde, a do computador aprende', 'auto'), ('Só a nuvem', 'nuvem'), ('Só a do computador', 'local')):
            action = mind.addAction(title)
            action.setCheckable(True)
            action.setData(mode)
            self.mind.addAction(action)
            action.triggered.connect(lambda _=False, mode=mode: self.pick_mind(mode))
        mind.addSeparator()
        self.learning = mind.addAction('Aprender com a nuvem')
        self.learning.setCheckable(True)
        self.learning.triggered.connect(lambda on: self.engine and self.engine.keep('aprender', on))
        self.learned = mind.addAction('')
        self.learned.setEnabled(False)
        mind.aboutToShow.connect(self.show_mind)
        menu.addAction(glyph('chave'), 'Inteligências e chaves de API', self.show_minds)
        menu.addSection('Geral')
        self.start_action = QAction('Iniciar com o sistema', self, checkable=True, checked=AUTOSTART.is_file())
        self.start_action.toggled.connect(set_autostart)
        menu.addAction(self.start_action)
        self.top_action = QAction('Mostrar no topo da tela', self, checkable=True, checked=True)
        self.top_action.toggled.connect(self.show_top)
        menu.addAction(self.top_action)
        self.chat_action = QAction('Exibir o chat', self, checkable=True, checked=False,
                                   toolTip='Mostra o texto da conversa. Desligado, a janela fica só com a animação.')
        menu.addAction(self.chat_action)
        self.free_action = QAction('Trabalhar sem pedir licença', self, checkable=True, checked=True,
                                   toolTip='Comandos comuns e mudanças nos seus arquivos rodam na hora. O que apaga, encerra ou envia algo continua pedindo um sim.')
        self.free_action.toggled.connect(lambda on: self.engine and self.engine.keep('livre', on))
        menu.addAction(self.free_action)
        self.copy_menu = menu.addMenu('Cópia de segurança')
        self.copy_menu.aboutToShow.connect(self.fill_copies)
        menu.addAction('Limpar a conversa', self.clear)
        menu.addSeparator()
        menu.addAction('Fechar o Ultron', self.leave)
        menu.addAction('Versão ' + VERSION).setEnabled(False)
        self.scroll = QScrollArea(widgetResizable=True, horizontalScrollBarPolicy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget(objectName='conversa')
        self.messages = QVBoxLayout(body)
        self.messages.setContentsMargins(0, 4, 4, 4)
        self.messages.setSpacing(9)
        self.messages.addStretch()
        self.scroll.setWidget(body)
        self.scroll.verticalScrollBar().rangeChanged.connect(lambda _low, high: self.scroll.verticalScrollBar().setValue(high))
        box.addWidget(self.scroll, 3)
        self.scroll.hide()
        self.below = QWidget()
        box.addWidget(self.below, 1)
        self.progress = QLabel(objectName='pequeno', visible=False, wordWrap=True)
        box.addWidget(self.progress)
        self.news = QWidget(visible=False)
        line = QHBoxLayout(self.news)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(QLabel('Há uma versão nova do Ultron.', objectName='pequeno'))
        renew = QPushButton('Atualizar e reabrir', objectName='anexo')
        renew.clicked.connect(self.restart)
        line.addWidget(renew)
        line.addStretch()
        box.addWidget(self.news)
        self.news_timer = QTimer(self, interval=60_000, timeout=self.look_for_news)
        self.news_timer.start()
        self.using_timer = QTimer(self, interval=1000, timeout=self.show_using)
        self.using_timer.start()
        self.question = QWidget(visible=False)
        answers = QHBoxLayout(self.question)
        answers.setContentsMargins(0, 0, 0, 0)
        for text in ('Sim', 'Não'):
            button = QPushButton(text, objectName='anexo')
            button.clicked.connect(lambda _=False, text=text: self.reply(text))
            answers.addWidget(button)
        answers.addStretch()
        box.addWidget(self.question)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        box.addLayout(self.chips)
        field = QFrame(objectName='campo')
        self.field = field
        row = QHBoxLayout(field)
        row.setContentsMargins(7, 3, 7, 3)
        row.addWidget(self.tool('anexar', 'Enviar arquivos', self.pick))
        self.chat_button = self.tool('olho', 'Exibir chat', self.toggle_chat)
        row.addWidget(self.chat_button)
        self.chat_action.toggled.connect(self.set_chat_visible)
        self.paint_chat_button()
        self.text = QLineEdit(placeholderText='Escreva ou solte um arquivo aqui')
        self.text.setAccessibleName('Mensagem para o Ultron')
        self.text.returnPressed.connect(self.send)
        row.addWidget(self.text, 1)
        self.mic_button = self.tool('microfone', 'Desligar o microfone', self.toggle_mic)
        row.addWidget(self.mic_button)
        self.send_button = self.tool('enviar', 'Enviar', self.send_or_stop)
        row.addWidget(self.send_button)
        box.addWidget(field)
        return page

    def tool(self, icon, tip, action=None):
        button = QToolButton(icon=glyph(icon), iconSize=QSize(21, 21), toolTip=tip, cursor=Qt.CursorShape.PointingHandCursor)
        button.setAccessibleName(tip)
        if action:
            button.clicked.connect(lambda: action())
        return button

    def begin(self):
        self.pages.setCurrentIndex(1)
        self.bar.gear.show()
        self.key_back.show()
        self.text.setFocus()
        if self.engine or self.starting:
            return
        self.starting = True
        self.set_state('')

        def load():
            try:
                engine = self.factory(self.event_in.emit) if self.factory else make_engine(self.event_in.emit)
                self.event_in.emit('motor', engine)
            except Exception as error:  # noqa: BLE001
                import logging
                logging.getLogger('ultron.callas').exception('O Ultron não iniciou')
                self.event_in.emit('aviso', f'Não consegui iniciar: {error}')
        threading.Thread(target=load, daemon=True).start()

    def receive(self, kind, value):
        match kind:
            case 'dispensado':
                navegar.stop_watching()
                self.hide()  # fica só na bandeja até ser chamado
            case 'reiniciar':
                QTimer.singleShot(4000, self.restart)  # dá tempo de ele dizer que vai e volta
            case 'motor':
                self.engine = value
                self.show_mic()
                self.show_using()
                self.engine.start()
                self.top = topo.Top(self, value)
                self.free_action.setChecked(value.s.get('livre', True))
                self.top_action.setChecked(value.s.get('topo', True))
                self.apply_chat(value.s.get('exibir_chat', False))
                if value.s.get('topo', True):
                    self.top.start()
            case 'falando':
                if self.top:
                    self.top.changed()
            case 'copias':
                self.disks, self.saved = value
                self.back_button.setVisible(bool(self.saved))
                if self.saved:
                    self.back_button.setToolTip(f"Cópia de {copia.when_text(self.saved[0]['when'])}, no disco {self.saved[0]['disk']}")
            case 'chave':
                self.key_checked(*value)
            case 'estado':
                self.set_state(value)
                if self.top:
                    self.top.changed()
            case 'pessoa':
                self.busy = True
                self.question.hide()
                if value:
                    self.add(value[0], True)
                self.answer = None
                self.show_send()
            case 'fazendo':
                if value.get('type') == 'tool' and value.get('phase') == 'start':
                    self.status.setText(DOING.get(value['name'], 'Trabalhando nisso') + '...')
            case 'resposta':
                if self.answer is None:
                    self.answer = self.add('', False)
                self.answer.setText(value.replace('```', '').strip())
            case 'fim':
                self.busy, self.answer = False, None
                self.show_send()
            case 'pergunta':
                self.question.setVisible(bool(value))
            case 'lembrete':
                self.add(value, False)
                if not self.isActiveWindow():
                    self.tray.showMessage('Ultron', value, orb_icon())
            case 'aviso':
                self.progress.setText(value)
                self.progress.show()
                QTimer.singleShot(9000, self.progress.hide)
            case 'ia-local':
                self.minds_text.setText(value)
                self.show_minds_state()
                self.receive('lembrete', value)
            case 'andamento':
                if value and self.pages.currentIndex() == 2:
                    self.minds_text.setText(value)
                self.progress.setText(value + '...' if value else '')
                self.progress.setVisible(bool(value))
            case 'microfone':
                self.show_mic()
            case 'foto da tela':
                self.hide_keys()
            case 'modo':
                self.show_mode()
            case 'inteligencias':
                self.bring()
                self.show_minds()
            case 'na call':
                self.add('Na call: ' + value, False)

    def set_state(self, state):
        text, color, energy = STATES.get(state, STATES['idle'])
        self.status.setText(text)
        self.orb.set(color, energy)
        self.tray.setToolTip('Ultron: ' + text)

    def add(self, text, mine):
        bubble = Bubble(text, mine)
        bubble.limit = self.bubble_limit()
        bubble.fit()
        row = QHBoxLayout()
        row.addWidget(bubble)
        row.insertStretch(0 if mine else 1)
        self.messages.addLayout(row)
        self.show_talk(True)
        while self.messages.count() > 121:  # uma conversa longa não pesa
            self.drop_row(1)
        return bubble

    def drop_row(self, index):
        row = self.messages.takeAt(index)
        while row.layout() and row.layout().count():
            item = row.layout().takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def bubble_limit(self):
        return max(240, int((self.width() - 46) * .84))  # pela janela: a conversa vazia fica escondida e não sabe a própria largura

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for bubble in self.findChildren(Bubble):
            bubble.limit = self.bubble_limit()
            bubble.fit()

    def clear(self):
        while self.messages.count() > 1:
            self.drop_row(1)
        self.show_talk(False)
        self.answer = None
        if self.engine:
            self.engine.history = []

    # --- arquivos ---

    def pick(self):
        paths, _ = QFileDialog.getOpenFileNames(self, 'Enviar para o Ultron')
        self.attach(paths)

    def attach(self, paths):
        for path in map(Path, paths):
            if path.is_file() and path not in self.files and len(self.files) < 5:
                self.files.append(path)
        self.show_files()
        self.text.setFocus()

    def show_files(self):
        while self.chips.count():
            item = self.chips.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for path in self.files:
            name = path.name if len(path.name) < 24 else path.name[:20] + '…'
            chip = QPushButton(name + '  ×', objectName='anexo', toolTip='Tirar ' + path.name)
            chip.clicked.connect(lambda _=False, path=path: (self.files.remove(path), self.show_files()))
            self.chips.addWidget(chip)
        self.chips.addStretch()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and self.pages.currentIndex() == 1:
            event.acceptProposedAction()
            self.highlight(True)

    def dragLeaveEvent(self, event):
        self.highlight(False)

    def dropEvent(self, event):
        self.highlight(False)
        self.attach([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()])

    def highlight(self, on):
        self.field.setProperty('foco', 'sim' if on else 'nao')
        self.field.style().unpolish(self.field)
        self.field.style().polish(self.field)

    def show_send(self):
        self.send_button.setIcon(glyph('parar' if self.busy else 'enviar'))
        self.send_button.setToolTip('Parar' if self.busy else 'Enviar')

    def send_or_stop(self):
        if self.busy and self.engine:
            self.engine.mouth.stop()
        else:
            self.send()

    def send(self):
        text = self.text.text().strip()
        if not self.engine or self.busy or not (text or self.files):
            return
        files, self.files = self.files, []
        self.show_files()
        self.text.clear()
        self.add('\n'.join([text, *('📎 ' + path.name for path in files)]).strip(), True)
        self.busy = True
        self.show_send()
        self.engine.mouth.stop()
        threading.Thread(target=self.engine.ask, args=(text, files, True), daemon=True).start()

    def reply(self, text):
        if self.engine and not self.busy:
            self.files = []
            self.text.setText(text)
            self.send()

    # --- microfone e vozes ---

    def toggle_mic(self):
        if self.engine and self.engine.s.get('mic_mudo'):
            from . import audio
            threading.Thread(target=self.engine.quietly, args=(audio.unmute_microphone,), daemon=True).start()
        elif self.engine:
            self.engine.listen(not self.engine.s['listening'])
            self.show_mic()

    def show_top(self, on):
        if self.top:
            self.engine.s['topo'] = on
            self.engine.save()
            self.top.start() if on else self.top.stop()

    def show_using(self):
        live = getattr(self.engine, 'live', None)
        if not live:
            return
        name = ias.current(live.talking or live.usable())
        self.bar.using.setText((f'Usando: {name}' if name else 'Sem IA no momento') + '  ▾')
        self.bar.using.setAccessibleName(f'Escolher a IA. {self.bar.using.text()[:-3]}')
        self.bar.using.show()

    def fill_minds(self):
        """As IAs da nuvem que têm chave; a daqui fica sempre ligada e não entra na escolha."""
        menu = self.bar.minds
        menu.clear()
        chosen = ias.MODE['first'] or ('auto' if ias.MODE['now'] == 'auto' else '')
        for who, title in [('auto', 'Automático'), *((who, data['title']) for who, data in ias.PROVIDERS.items() if ias.usable(who))]:
            state = ias.situation(who) if who != 'auto' else ''
            action = menu.addAction(f'{title}  ({state.lower()})' if state.startswith('No limite') else title)
            action.setCheckable(True)
            action.setChecked(who == chosen)
            action.triggered.connect(lambda _=False, who=who: self.choose_mind(who))
        menu.addSeparator()
        menu.addAction('Inteligências e chaves de API', self.show_minds)

    def choose_mind(self, who):
        self.pick_mind(who)
        self.show_using()

    def show_sense(self):
        now = self.engine.s.get('mic_ganho', 2.0) if self.engine else 2.0
        for action in self.sense.actions():
            action.setChecked(action.data() == now)

    def show_talk(self, any_):
        """O texto só aparece se a pessoa pediu. Sem ele, o átomo fica no meio."""
        visible = bool(any_) and self.chat_action.isChecked()
        self.scroll.setVisible(visible)
        self.above.setVisible(not visible)
        self.below.setVisible(not visible)

    def toggle_chat(self):
        self.chat_action.setChecked(not self.chat_action.isChecked())

    def set_chat_visible(self, on):
        if self.engine:
            self.engine.keep('exibir_chat', bool(on))
        self.paint_chat_button()
        self.show_talk(self.messages.count() > 1)

    def paint_chat_button(self):
        on = self.chat_action.isChecked()
        tip = 'Ocultar chat' if on else 'Exibir chat'
        self.chat_button.setIcon(glyph('olho', '#ff6a5c' if on else '#c9cddb'))
        self.chat_button.setToolTip(tip)
        self.chat_button.setAccessibleName(tip)

    def apply_chat(self, on):
        self.chat_action.blockSignals(True)
        self.chat_action.setChecked(bool(on))
        self.chat_action.blockSignals(False)
        self.paint_chat_button()
        self.show_talk(self.messages.count() > 1)

    def show_mic(self):
        on = self.engine.s['listening'] and not self.engine.s.get('mic_mudo')
        self.mic.setIcon(glyph('microfone' if on else 'microfone-desligado', '#c9cddb' if on else '#ff6b62'))
        self.mic.setText('Desligar o microfone' if on else 'Ligar o microfone')
        self.mic_action.setText(self.mic.text())
        self.mic_button.setIcon(self.mic.icon())
        self.mic_button.setToolTip(self.mic.text())
        self.mic_button.setAccessibleName(self.mic.text())
        self.bar.gear.setToolTip('Configurações' if on else 'Configurações (microfone desligado)')

    def pick_mind(self, mode):
        if self.engine:
            self.add(self.engine.set_mind_mode(mode), False)

    def show_mind(self):
        if not self.engine:
            return
        for action in self.mind.actions():
            action.setChecked(action.data() == ias.MODE['now'])
        self.learning.setChecked(self.engine.s.get('aprender', True))
        lessons, right, tries = aprender.score()
        self.learned.setText(f'{lessons} lições guardadas' + (f', acertou {round(100 * right / tries)}% nos treinos' if tries else ''))

    def open_voices(self):
        VOICES.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(VOICES)))

    def fill_voices(self):
        menu = self.voice
        menu.clear()
        if not self.engine:
            return
        group = QActionGroup(menu)
        current, kind = self.engine.s.get('voz', ''), self.engine.s.get('genero', 'masculina')
        for name, title, checked in (('masculina', 'Voz masculina', not current and kind == 'masculina'), ('feminina', 'Voz feminina', not current and kind == 'feminina'),
                                     *((name, name, name == current) for name in self.engine.voices())):
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(checked)
            group.addAction(action)
            action.triggered.connect(lambda _=False, name=name: self.pick_voice(name))
        menu.addSeparator()
        action = menu.addAction('Responder na hora, pelo Gemini')
        action.setCheckable(True)
        action.setChecked(self.engine.s.get('ao_vivo', True))
        action.triggered.connect(lambda on: self.engine.keep('ao_vivo', on))
        menu.addSeparator()
        menu.addAction('O Ultron imita um áudio ou vídeo...', lambda: self.new_voice('Fala com essa voz'))
        menu.addAction('O Ultron copia a minha voz', lambda: self.reply('Copia a minha voz'))
        menu.addAction('Abrir a pasta das vozes', self.open_voices)
        if current:
            menu.addAction(f'Esquecer a voz {current}', lambda: self.engine.forget_voice(current))
        menu.addSeparator()
        studio = self.engine.studio
        mine = menu.addMenu('Minha voz no microfone')
        group = QActionGroup(mine)

        def option(title, checked, work):
            action = mine.addAction(title)
            action.setCheckable(True)
            action.setChecked(checked)
            group.addAction(action)
            action.triggered.connect(lambda _=False: self.change_mine(work))
        option('Normal', not studio.kind, studio.normal)
        mine.addSeparator()
        for name in studio.effects():
            option(name.capitalize(), (studio.kind, studio.name) == ('efeito', name), lambda name=name: studio.effect(name))
        if self.engine.imitator.can_change() and self.engine.voices():
            mine.addSeparator()
            for name in self.engine.voices():
                option(name, (studio.kind, studio.name) == ('voz', name), lambda name=name: studio.voice(name))
        mine.addSeparator()
        mine.addAction('Usar a voz de um áudio ou vídeo...', lambda: self.new_voice('Aplica essa voz no meu microfone'))
        mine.addAction('Copiar a voz de quem fala na call...', self.copy_from_call)
        menu.addSeparator()
        menu.addAction('Use só a voz de quem deixou').setEnabled(False)

    # --- cópia de segurança ---

    def look_for_copies(self):
        """Fora da janela: um HD parado leva segundos para acordar."""
        def look():
            disks = copia.disks()
            self.event_in.emit('copias', (disks, copia.copies(disks)))
        threading.Thread(target=look, daemon=True).start()

    def fill_copies(self):
        self.look_for_copies()
        menu, state = self.copy_menu, copia.load()
        menu.clear()
        menu.addAction(copia.situation()).setEnabled(False)
        now = menu.addAction('Guardar agora', lambda: self.change_copy(copia.save))
        now.setEnabled(bool(state.get('disco')))
        menu.addSeparator()
        group = QActionGroup(menu)
        options = [(disk['uuid'], disk['name'], disk) for disk in self.disks]
        if state.get('disco') and state['disco'] not in [item[0] for item in options]:
            options.append((state['disco'], state.get('nome', 'Disco') + ' (não está ligado)', None))
        for number, title, disk in (*options, ('', 'Não guardar', None)):
            action = menu.addAction(title.replace('&', '&&'))
            action.setCheckable(True)
            action.setChecked(number == state.get('disco'))
            group.addAction(action)
            action.triggered.connect(lambda _=False, number=number, disk=disk: self.pick_disk(number, disk))
        menu.addSeparator()
        back = menu.addMenu('Trazer o Ultron de volta')
        back.setEnabled(bool(self.saved))
        for item in self.saved[:12]:
            back.addAction(f"{copia.when_text(item['when'])}, {item['disk']}".replace('&', '&&'), lambda item=item: self.bring_back(item))

    def pick_disk(self, number, disk):
        if disk:
            self.change_copy(lambda: copia.choose(disk) or copia.save() + ' Vou fazer isso todo dia.')
        elif not number:
            copia.store(disco='')

    def change_copy(self, work):
        def run():
            try:
                text = work()
            except (RuntimeError, OSError) as error:
                text = str(error)
            self.event_in.emit('lembrete', text)
            self.look_for_copies()
        threading.Thread(target=run, daemon=True).start()

    def bring_back(self, item):
        box = QMessageBox(QMessageBox.Icon.NoIcon, 'Trazer o Ultron de volta',
                          f"Trazer de volta o Ultron de {copia.when_text(item['when'])}? O que ele lembra agora fica guardado na pasta do Ultron.",
                          parent=self)
        yes = box.addButton('Trazer de volta', QMessageBox.ButtonRole.AcceptRole)
        box.addButton('Cancelar', QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is yes:
            copia.want_back(item['path'])
            self.restarting = True
            self.leave()

    def change_mine(self, work):
        def run():
            text = self.engine.quietly(work) or 'Não consegui mudar a voz do microfone.'
            self.engine.emit('lembrete', text)
        threading.Thread(target=run, daemon=True).start()

    def pick_voice(self, name):
        text = self.engine.choose_voice(name)
        self.add(text, False)
        self.engine.mouth.say(text)

    def new_voice(self, request):
        path, _ = QFileDialog.getOpenFileName(self, 'Escolha um áudio ou vídeo com uma pessoa falando', '',
                                              'Áudio e vídeo (*.mp3 *.wav *.ogg *.opus *.m4a *.flac *.aac *.mp4 *.webm *.mkv *.mov *.m4v *.avi *.ts)')
        if path and not self.busy:
            self.files = [Path(path)]
            self.text.setText(request)
            self.send()

    def copy_from_call(self):
        """Pela janela, ninguém na call ouve o pedido."""
        name, sure = QInputDialog.getText(self, 'Copiar a voz da call', 'De quem é a voz? Deixe só essa pessoa sem silenciar no Discord.')
        if sure:
            text = self.engine.call.copy(name)
            self.add(text, False)

    # --- janela, bandeja e saída ---

    def make_tray(self):
        tray = QSystemTrayIcon(orb_icon(), self)
        menu = QMenu(self)
        menu.addAction('Abrir o Ultron', self.bring)
        self.mic_action = menu.addAction('Desligar o microfone', self.toggle_mic)
        menu.addSeparator()
        menu.addAction('Fechar o Ultron', self.leave)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: reason == QSystemTrayIcon.ActivationReason.Trigger and self.toggle())
        tray.show()
        return tray

    def toggle(self):
        self.hide() if self.isVisible() and self.isActiveWindow() else self.bring()

    def edges(self, point):
        found = Qt.Edge(0)
        if not self.isMaximized():
            grab = EDGE + 6
            for near, edge in ((point.x() < grab, Qt.Edge.LeftEdge), (point.x() > self.width() - grab, Qt.Edge.RightEdge),
                               (point.y() < grab, Qt.Edge.TopEdge), (point.y() > self.height() - grab, Qt.Edge.BottomEdge)):
                if near:
                    found |= edge
        return found

    def mouseMoveEvent(self, event):
        edges = self.edges(event.position())
        side = bool(edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
        high = bool(edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
        falling = edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge)
        self.setCursor((Qt.CursorShape.SizeFDiagCursor if falling else Qt.CursorShape.SizeBDiagCursor) if side and high else
                       Qt.CursorShape.SizeHorCursor if side else Qt.CursorShape.SizeVerCursor if high else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and (edges := self.edges(event.position())) and self.windowHandle():
            self.windowHandle().startSystemResize(edges)

    def toggle_size(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, 'frame'):
            full = self.isMaximized()
            self.edge.setContentsMargins(*[0 if full else EDGE] * 4)
            self.frame.setProperty('cheia', 'sim' if full else '')
            self.frame.style().unpolish(self.frame)
            self.frame.style().polish(self.frame)

    def bring(self):
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def hideEvent(self, event):
        self.hide_keys()  # chave à mostra não fica esperando na janela
        super().hideEvent(event)

    def closeEvent(self, event):
        # Fechar a janela não cala o Ultron: ele continua ouvindo ao lado do relógio.
        if not self.quitting and self.engine and QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()
            self.hide()
            if not getattr(self, 'told', False):
                self.told = True
                self.tray.showMessage('Ultron', 'Continuo ouvindo aqui, ao lado do relógio.', orb_icon())
            return
        self.leave()

    def look_for_news(self):
        if self.news.isHidden() and novidade.waiting():
            self.news.show()

    def restart(self):
        self.restarting = True
        self.hidden = not self.isVisible()  # volta como estava: aberto, ou só na bandeja
        self.leave()

    def leave(self):
        self.quitting = True
        if self.engine:
            self.engine.close()
        if self.top:
            self.top.stop()
        self.tray.hide()
        QApplication.quit()


def make_engine(emit):
    from .motor import Engine
    return Engine(emit)


def set_autostart(on):
    if on:
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART.write_text('[Desktop Entry]\nType=Application\nName=Ultron\nIcon=callas-ultron\n'
                             f'Exec="{PROGRAM / "ultron"}" --bandeja\nX-KDE-autostart-after=panel\n', encoding='utf-8')
    else:
        AUTOSTART.unlink(missing_ok=True)


def other_copy(message):
    socket = QLocalSocket()
    socket.connectToServer(SOCKET)
    if not socket.waitForConnected(400):
        return False
    socket.write(message.encode())
    socket.waitForBytesWritten(400)
    return True


def update(app):
    """Uma janela pequena enquanto a versão nova entra. Depois ele reabre, já atualizado."""
    card = QWidget(objectName='fundo', windowTitle='Ultron')
    card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    box = QVBoxLayout(card)
    box.setContentsMargins(34, 26, 34, 26)
    box.setSpacing(12)
    orb = Orb(120)
    orb.set('#ff3b30', .6)
    box.addWidget(orb, alignment=Qt.AlignmentFlag.AlignHCenter)
    box.addWidget(QLabel('Atualizando o Ultron...', objectName='nome', alignment=Qt.AlignmentFlag.AlignCenter))
    box.addWidget(QLabel('Ele abre sozinho em seguida. Suas chaves, a memória e as vozes continuam aqui.', objectName='situacao', wordWrap=True,
                         alignment=Qt.AlignmentFlag.AlignCenter))
    card.setFixedWidth(400)
    if '--bandeja' not in sys.argv:
        card.show()
    work = threading.Thread(target=novidade.apply, daemon=True)
    work.start()
    clock = QTimer(app, interval=200, timeout=lambda: work.is_alive() or app.quit())
    clock.start()
    app.exec()
    os.execv(str(PROGRAM / 'ultron'), [str(PROGRAM / 'ultron'), *sys.argv[1:], novidade.DONE])


def plain_system_words():
    """O Qt liga o idioma do sistema inteiro, e aí os erros do próprio sistema vêm com acento. A biblioteca que abre áudio e vídeo
    (PyAV) lê essas mensagens como se não tivessem, e quebrava ao copiar uma voz. As mensagens do sistema ficam sem tradução."""
    locale.setlocale(locale.LC_MESSAGES, 'C')
    locale.setlocale(locale.LC_NUMERIC, 'C')  # com vírgula nos números, o acelerador de fala do FFmpeg falhava sempre


def main():
    import logging
    from logging.handlers import RotatingFileHandler

    told = settle() if '--sair' not in sys.argv else ''
    LOGS.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s',
                        handlers=[RotatingFileHandler(LOGS / 'ultron.log', maxBytes=500_000, backupCount=1, encoding='utf-8')])
    for noisy in ('httpx', 'httpcore', 'faster_whisper'):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    app = QApplication(sys.argv)
    plain_system_words()
    app.setApplicationName('Ultron')
    app.setDesktopFileName('callas-ultron')
    app.setQuitOnLastWindowClosed(False)
    if '--sair' in sys.argv:
        other_copy('sair')
        return 0
    if other_copy('abrir'):
        return 0
    app.setWindowIcon(orb_icon())
    app.setStyleSheet(STYLE)
    if novidade.DONE not in sys.argv and novidade.waiting():
        update(app)
    window = Window()
    window.answers = Answers(window)
    QLocalServer.removeServer(SOCKET)
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)

    def visit():
        client = server.nextPendingConnection()
        client.waitForReadyRead(400)
        window.leave() if bytes(client.readAll().data()) == b'sair' else window.bring()
    server.newConnection.connect(visit)
    server.listen(SOCKET)
    if '--bandeja' not in sys.argv or not ias.anyone():
        window.show()
    if told:
        window.add(told, False)
    code = app.exec()
    if window.restarting:
        import subprocess
        server.close()
        subprocess.Popen([str(PROGRAM / 'ultron'), *(['--bandeja'] if window.hidden else [])], start_new_session=True)
    logging.shutdown()
    sys.stdout.flush()
    os._exit(code)  # as threads de som e de IA ainda seguram bibliotecas nativas
