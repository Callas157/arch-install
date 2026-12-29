"""A janela do Ultron: conversa, arquivos, vozes e o ícone ao lado do relógio."""

import math
import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import ClassInfo, QObject, QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtDBus import QDBusConnection
from PySide6.QtGui import (QAction, QActionGroup, QColor, QDesktopServices, QIcon, QPainter, QPainterPath, QPen,
                           QPixmap, QRadialGradient)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget)

from . import LOGS, PROGRAM, copia, read_key, save_key, settle

SOCKET = f'callas-ultron-{os.getuid()}'
KEY_PAGE = 'https://build.nvidia.com/settings/api-keys'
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
DOING = {'copiar_minha_voz': 'Preparando a gravação', 'voz_no_microfone': 'Preparando a voz', 'conversar_na_call': 'Entrando na conversa', 'falar_na_call': 'Falando na call', 'ver_tela': 'Olhando a tela', 'web_search': 'Pesquisando', 'get_weather': 'Vendo o tempo', 'listar_pasta': 'Olhando a pasta',
         'ler_arquivo': 'Lendo o arquivo', 'ouvir_audio': 'Ouvindo o áudio', 'trocar_saida_de_som': 'Trocando o som',
         'investigar': 'Investigando', 'corrigir_arquivo': 'Preparando a correção', 'mover_som_de_programa': 'Trocando o som',
         'abrir_programa': 'Abrindo', 'abrir_site': 'Abrindo'}
STYLE = '''
* { font-size: 14px; color: #eceef5; }
#fundo { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #170b10, stop:.45 #0c0d14, stop:1 #090a10); }
QLabel { background: transparent; }
#titulo { font-size: 21px; font-weight: 700; letter-spacing: 3px; }
#situacao { color: #b4b9c9; }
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
#anexo:hover { border-color: #ff3b30; }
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
        bus = QDBusConnection.sessionBus()
        self.working = bus.registerObject('/Ultron', self, QDBusConnection.RegisterOption.ExportAllSlots) and bus.registerService('br.com.callas.ultron')

    @Slot(str)
    def janelas(self, text):
        self.windows.receive(text)


class Window(QWidget):
    event_in = Signal(str, object)

    def __init__(self, engine_factory=None):
        super().__init__()
        self.setObjectName('fundo')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle('Ultron')
        self.setAcceptDrops(True)
        self.resize(480, 760)
        self.setMinimumSize(380, 520)
        self.engine, self.factory = None, engine_factory
        self.files, self.answer, self.quitting, self.busy = [], None, False, False
        self.saved, self.disks, self.restarting = [], [], False
        self.event_in.connect(self.receive)
        self.pages = QStackedWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.pages)
        self.pages.addWidget(self.key_page())
        self.pages.addWidget(self.chat_page())
        self.tray = self.make_tray()
        self.look_for_copies()
        if read_key():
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
        text = QLabel('Falta só a chave gratuita da NVIDIA, que é a IA que responde por ele. Crie a chave no site, copie e cole aqui.',
                      objectName='situacao', wordWrap=True, alignment=Qt.AlignmentFlag.AlignCenter)
        box.addWidget(text)
        site = QPushButton('Pegar a chave no site da NVIDIA', objectName='comum')
        site.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(KEY_PAGE)))
        box.addWidget(site)
        self.key_field = QLineEdit(objectName='chave', placeholderText='Cole a chave aqui (começa com nvapi-)')
        self.key_field.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_field.setAccessibleName('Chave da NVIDIA')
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

    def check_key(self):
        value = self.key_field.text().strip()
        if not value or not self.key_button.isEnabled():
            return
        if not value.startswith('nvapi-'):
            self.key_text.setText('Essa chave não parece ser da NVIDIA. Ela começa com nvapi-.')
            return
        self.key_button.setEnabled(False)
        self.key_text.setText('Conferindo a chave...')
        threading.Thread(target=lambda: self.event_in.emit('chave', (value, test_key(value))), daemon=True).start()

    def key_checked(self, value, answer):
        self.key_button.setEnabled(True)
        if answer == 'recusada':
            self.key_text.setText('A NVIDIA não aceitou essa chave. Copie de novo no site e confira se veio inteira.')
            return
        save_key(value)
        self.key_field.clear()
        self.key_text.setText('Ela fica guardada só neste computador.')
        self.begin()
        if answer != 'certa':
            self.add('A chave foi guardada, mas não consegui conferir agora. Se eu não responder, veja a internet.', False)

    # --- conversa ---

    def chat_page(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(18, 14, 18, 16)
        box.setSpacing(10)
        top = QHBoxLayout()
        self.orb = Orb(84)
        top.addWidget(self.orb)
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addStretch()
        names.addWidget(QLabel('ULTRON', objectName='titulo'))
        self.status = QLabel(STATES[''][0], objectName='situacao', wordWrap=True)
        names.addWidget(self.status)
        names.addStretch()
        top.addLayout(names, 1)
        self.mic = self.tool('microfone', 'Ligar ou desligar o microfone', self.toggle_mic)
        self.voice = self.tool('voz', 'Escolher a voz')
        self.voice.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.voice.setMenu(QMenu(self))
        self.voice.menu().aboutToShow.connect(self.fill_voices)
        more = self.tool('menu', 'Mais opções')
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        menu.addAction('Chave da NVIDIA', self.show_key)
        self.start_action = QAction('Iniciar com o sistema', self, checkable=True, checked=AUTOSTART.is_file())
        self.start_action.toggled.connect(set_autostart)
        menu.addAction(self.start_action)
        self.copy_menu = menu.addMenu('Cópia de segurança')
        self.copy_menu.aboutToShow.connect(self.fill_copies)
        menu.addAction('Limpar a conversa', self.clear)
        menu.addSeparator()
        menu.addAction('Fechar o Ultron', self.leave)
        more.setMenu(menu)
        for button in (self.mic, self.voice, more):
            top.addWidget(button, alignment=Qt.AlignmentFlag.AlignTop)
        box.addLayout(top)
        self.scroll = QScrollArea(widgetResizable=True, horizontalScrollBarPolicy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget(objectName='conversa')
        self.messages = QVBoxLayout(body)
        self.messages.setContentsMargins(0, 4, 4, 4)
        self.messages.setSpacing(9)
        self.messages.addStretch()
        self.scroll.setWidget(body)
        self.scroll.verticalScrollBar().rangeChanged.connect(lambda _low, high: self.scroll.verticalScrollBar().setValue(high))
        box.addWidget(self.scroll, 1)
        self.progress = QLabel(objectName='pequeno', visible=False, wordWrap=True)
        box.addWidget(self.progress)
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
        self.text = QLineEdit(placeholderText='Escreva ou solte um arquivo aqui')
        self.text.setAccessibleName('Mensagem para o Ultron')
        self.text.returnPressed.connect(self.send)
        row.addWidget(self.text, 1)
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
        self.key_back.show()
        self.text.setFocus()
        if self.engine:
            return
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
            case 'motor':
                self.engine = value
                self.show_mic()
                if self.messages.count() == 1:
                    self.add('Ultron online. Pode me chamar pelo nome, escrever ou soltar um arquivo aqui.', False)
                self.engine.start()
            case 'copias':
                self.disks, self.saved = value
                self.back_button.setVisible(bool(self.saved))
                if self.saved:
                    self.back_button.setToolTip(f"Cópia de {copia.when_text(self.saved[0]['when'])}, no disco {self.saved[0]['disk']}")
            case 'chave':
                self.key_checked(*value)
            case 'estado':
                self.set_state(value)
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
            case 'andamento':
                self.progress.setText(value + '...' if value else '')
                self.progress.setVisible(bool(value))
            case 'microfone':
                self.show_mic()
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
        return max(240, int((self.scroll.viewport().width() or 440) * .84))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for bubble in self.findChildren(Bubble):
            bubble.limit = self.bubble_limit()
            bubble.fit()

    def clear(self):
        while self.messages.count() > 1:
            self.drop_row(1)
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

    def show_mic(self):
        on = self.engine.s['listening'] and not self.engine.s.get('mic_mudo')
        self.mic.setIcon(glyph('microfone' if on else 'microfone-desligado', '#c9cddb' if on else '#ff6b62'))
        self.mic.setToolTip('Desligar o microfone' if on else 'Ligar o microfone')
        self.mic_action.setText(self.mic.toolTip())

    def fill_voices(self):
        menu = self.voice.menu()
        menu.clear()
        if not self.engine:
            return
        group = QActionGroup(menu)
        current = self.engine.s.get('voz', '')
        for name, title in (('', 'Voz do Ultron'), *((name, name) for name in self.engine.voices())):
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(name == current)
            group.addAction(action)
            action.triggered.connect(lambda _=False, name=name: self.pick_voice(name))
        menu.addSeparator()
        menu.addAction('O Ultron imita um áudio...', lambda: self.new_voice('Fala com essa voz'))
        menu.addAction('O Ultron copia a minha voz', lambda: self.reply('Copia a minha voz'))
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
        mine.addAction('Usar a voz de um áudio...', lambda: self.new_voice('Aplica essa voz no meu microfone'))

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
        text = self.engine.choose_voice(name or 'normal')
        self.add(text, False)
        self.engine.mouth.say(text)

    def new_voice(self, request):
        path, _ = QFileDialog.getOpenFileName(self, 'Escolha um áudio com uma pessoa falando', '',
                                              'Áudio e vídeo (*.mp3 *.wav *.ogg *.opus *.m4a *.flac *.aac *.mp4 *.webm *.mkv)')
        if path and not self.busy:
            self.files = [Path(path)]
            self.text.setText(request)
            self.send()

    # --- janela, bandeja e saída ---

    def show_key(self):
        self.pages.setCurrentIndex(0)
        self.key_field.setFocus()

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

    def bring(self):
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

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

    def leave(self):
        self.quitting = True
        if self.engine:
            self.engine.close()
        self.tray.hide()
        QApplication.quit()


def test_key(value):
    """'certa', 'recusada' ou '' quando não deu para saber."""
    import httpx

    from . import cerebro
    url, _name, model = cerebro.brain.PROVIDERS['nvidia']
    url = os.environ.get('ULTRON_API_BASE', url)
    try:
        answer = httpx.post(url + '/chat/completions', headers={'Authorization': 'Bearer ' + value}, timeout=20,
                            json={'model': model, 'max_tokens': 1, 'messages': [{'role': 'user', 'content': 'oi'}]})
    except httpx.HTTPError:
        return ''
    return 'recusada' if answer.status_code in (401, 403) else 'certa' if answer.is_success else ''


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
    if '--bandeja' not in sys.argv or not read_key():
        window.show()
    if told:
        window.add(told, False)
    code = app.exec()
    if window.restarting:
        import subprocess
        server.close()
        subprocess.Popen([str(PROGRAM / 'ultron')], start_new_session=True)
    logging.shutdown()
    sys.stdout.flush()
    os._exit(code)  # as threads de som e de IA ainda seguram bibliotecas nativas
