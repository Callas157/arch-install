"""A janela, sem moldura do sistema como a da Central, e a tela inicial com os aparelhos sobre a mesa."""
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from . import NOME
from .desenhos import TAMANHOS
from .pagina_mouse import PaginaMouse
from .pagina_teclado import PaginaTeclado
from .paginas import PaginaControle, PaginaFone, PaginaGeral, PaginaSobre
from .visual import AZUL, CARGA, ESTILO, Desenho, logo, luz_de_fundo, paleta, pintar_carga, texto

# Altura de cada desenho em relação ao fone: juntos, parecem estar na mesma mesa.
ALTURAS = {'fone': 1, 'teclado': .8, 'mouse': .94, 'controle': .84}
BORDA = 5  # faixa em volta da janela que serve para mudar o tamanho


class Aparelho(QPushButton):
    """Um aparelho da mesa: o desenho com a luz dele, o nome e a carga. Clicar abre os ajustes."""
    TEXTO = 92

    def __init__(self, central, chave, pai):
        super().__init__(pai)
        self.central, self.chave, self.desenho, self.leitura = central, chave, Desenho(), None
        self.nome = central.aparelhos[chave].nome
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setAccessibleName(self.nome)

    def mostrar(self, leitura):
        self.leitura = leitura
        self.setAccessibleDescription(f'{leitura.curta}. {leitura.situacao()}')
        self.setToolTip(leitura.nota)
        self.desenho.por(self.central.desenho(self.chave))
        self.update()

    def enterEvent(self, evento):
        super().enterEvent(evento)
        self.update()

    def leaveEvent(self, evento):
        super().leaveEvent(evento)
        self.update()

    def paintEvent(self, _):
        if self.leitura is None:
            return
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        area, leitura = QRectF(self.rect()), self.leitura
        if self.underMouse() or self.hasFocus():
            pintor.setPen(QPen(QColor(AZUL), 1.4))
            pintor.setBrush(QColor(16, 42, 64, 110))
            pintor.drawRoundedRect(area.adjusted(1, 1, -1, -1), 16, 16)
        espaco = QRectF(12, 12, area.width() - 24, area.height() - self.TEXTO - 18)
        alto = espaco.height() * ALTURAS[self.chave]
        self.desenho.pintar(pintor, QRectF(espaco.left(), espaco.center().y() - alto / 2, espaco.width(), alto), self.devicePixelRatioF())
        y, letra = area.height() - self.TEXTO, QFont(self.font())

        def escrever(lugar, conteudo, pixels, cor, peso=QFont.Normal, lado=Qt.AlignHCenter):
            letra.setPixelSize(pixels)
            letra.setWeight(peso)
            pintor.setFont(letra)
            pintor.setPen(QColor(cor))
            pintor.drawText(lugar, lado | Qt.AlignVCenter, QFontMetrics(letra).elidedText(conteudo, Qt.ElideRight, int(lugar.width())))
        escrever(QRectF(8, y, area.width() - 16, 24), self.nome, 16, '#f1f6ff', QFont.DemiBold)
        letra.setPixelSize(20)
        letra.setWeight(QFont.Bold)
        valor = leitura.valor.capitalize()
        largo = QFontMetrics(letra).horizontalAdvance(valor) + 2
        total = min(area.width() - 28, max(170, min(260, largo + 190)))
        inicio = (area.width() - total) / 2
        escrever(QRectF(inicio, y + 26, largo, 28), valor, 20, '#f1f6ff' if leitura.ligado else '#a3b4c6', QFont.Bold, Qt.AlignLeft)
        pintar_carga(pintor, QRectF(inicio + largo + 12, y + 37, total - largo - 12, 6), leitura)
        escrever(QRectF(8, y + 56, area.width() - 16, 20), leitura.nota if leitura.nota and not (leitura.ligado and leitura.conhecida)
                 else leitura.situacao().replace('Desligado · última', 'Última'), 13,
                 CARGA if leitura.cabo else '#8fa3b6')


class Inicio(QWidget):
    """A mesa: só os aparelhos conhecidos, no maior tamanho que couber na janela."""
    chave = 'baterias'
    ORDEM = ('fone', 'teclado', 'mouse', 'controle')
    VAO, MAIOR = 14, 460

    def __init__(self, central):
        super().__init__(objectName='fundo')
        self.central = central
        self.setFocusPolicy(Qt.ClickFocus)
        self.aparelhos = {}
        for chave in self.ORDEM:
            peca = self.aparelhos[chave] = Aparelho(central, chave, self)
            peca.clicked.connect(lambda _, chave=chave: central.abrir(chave))
        self.vazio = QWidget(self, objectName='fundo')
        coluna = QVBoxLayout(self.vazio)
        coluna.setSpacing(8)
        figura = QLabel()
        figura.setPixmap(logo().pixmap(112, 112))
        for peca in (figura, texto('Nenhum aparelho por aqui', 'titulo'),
                     texto('Conecte o receptor USB do fone, do mouse ou do teclado, ou ligue o controle. Ele aparece sozinho.', 'fraco')):
            peca.setAlignment(Qt.AlignCenter)
            coluna.addWidget(peca)

    def abrir(self):
        pass

    def atualizar(self, chave, leitura):
        self.aparelhos[chave].mostrar(leitura)
        self.arrumar()

    def largura(self, chave, alto):
        largo, cheio = TAMANHOS[chave]
        return max(214, alto * ALTURAS[chave] * largo / cheio + 24)

    def caber(self, fileiras):
        """Altura do desenho com esta divisão em fileiras."""
        alto = (self.height() - 24 - self.VAO * (len(fileiras) - 1)) / len(fileiras) - Aparelho.TEXTO - 18
        alto = min(self.MAIOR, alto)
        while alto > 40 and any(sum(self.largura(c, alto) for c in f) + self.VAO * (len(f) - 1) > self.width() - 32 for f in fileiras):
            alto -= 4
        return alto

    def arrumar(self):
        presentes = [chave for chave in self.ORDEM if self.central.visivel(chave)]
        for chave, peca in self.aparelhos.items():
            peca.setVisible(chave in presentes)
        self.vazio.setVisible(not presentes)
        self.vazio.setGeometry(max(0, (self.width() - 520) // 2), max(0, (self.height() - 300) // 2), min(520, self.width()), 260)
        if not presentes:
            return
        divisoes = [[presentes]] + [[presentes[:n], presentes[n:]] for n in range(len(presentes) - 1, 0, -1)]
        if len(presentes) == 4 and self.height() >= 560:
            del divisoes[0]  # em tela cheia, quatro em linha ficam perdidos no meio: três em cima e o controle embaixo
        fileiras = max(divisoes, key=self.caber)
        alto = self.caber(fileiras)
        peca_alta = alto + Aparelho.TEXTO + 18
        y = (self.height() - len(fileiras) * peca_alta - self.VAO * (len(fileiras) - 1)) / 2
        for fileira in fileiras:
            larguras = [self.largura(chave, alto) for chave in fileira]
            # O espaço que sobra separa os aparelhos, sem jogá-los para os cantos.
            vao = min(64, max(self.VAO, (self.width() - 48 - sum(larguras)) / (len(fileira) + 1)))
            x = (self.width() - sum(larguras) - vao * (len(fileira) - 1)) / 2
            for chave, largo in zip(fileira, larguras):
                self.aparelhos[chave].setGeometry(round(x), round(y), round(largo), round(peca_alta))
                x += largo + vao
            y += peca_alta + self.VAO

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self.arrumar()


class Controle(QPushButton):
    """Minimizar, maximizar e fechar, com o mesmo desenho da Central."""

    def __init__(self, tipo, nome, acao):
        super().__init__(objectName='fechar' if tipo == 'fechar' else 'controle')
        self.tipo = tipo
        self.setFixedSize(34, 27)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAccessibleName(nome)
        self.setToolTip(nome)
        self.clicked.connect(lambda: acao())

    def paintEvent(self, evento):
        super().paintEvent(evento)
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        pintor.setPen(QPen(QColor('#f1f6ff'), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        caixa = QRectF(self.width() / 2 - 5, self.height() / 2 - 5, 10, 10)
        if self.tipo == 'minimizar':
            pintor.drawLine(QPointF(caixa.left(), caixa.center().y()), QPointF(caixa.right(), caixa.center().y()))
        elif self.tipo == 'fechar':
            pintor.drawLine(caixa.topLeft(), caixa.bottomRight())
            pintor.drawLine(caixa.topRight(), caixa.bottomLeft())
        elif self.window().isMaximized():
            pintor.drawRoundedRect(caixa.adjusted(0, 2.5, -2.5, 0), 1, 1)
            pintor.drawPolyline([QPointF(caixa.left() + 2.5, caixa.top()), caixa.topRight(), QPointF(caixa.right(), caixa.bottom() - 2.5)])
        else:
            pintor.drawRoundedRect(caixa, 1.5, 1.5)


class Palco(QStackedWidget):
    """As telas, todas sob a mesma luz."""

    def paintEvent(self, _):
        inicio = self.currentIndex() == 0
        luz_de_fundo(QPainter(self), self.rect(), QPointF(self.width() / 2, self.height() * .4 if inicio else 120),
                     max(360, self.width() * .34), 1 if inicio else .6)


class Janela(QMainWindow):
    def __init__(self, central):
        super().__init__()
        self.central = central
        self.setWindowTitle(NOME)
        self.setWindowIcon(logo())
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setPalette(paleta())
        self.setStyleSheet(ESTILO)
        self.resize(1100, 780)
        self.setMinimumSize(800, 500)
        fora = QWidget(objectName='fundo')
        fora.setMouseTracking(True)
        self.volta = QVBoxLayout(fora)
        self.volta.setContentsMargins(BORDA, BORDA, BORDA, BORDA)
        self.moldura = QFrame(objectName='janela')
        self.moldura.installEventFilter(self)
        self.volta.addWidget(self.moldura)
        coluna = QVBoxLayout(self.moldura)
        coluna.setContentsMargins(1, 1, 1, 9)
        coluna.setSpacing(0)
        coluna.addWidget(self.montar_barra())
        self.pilha = Palco()
        coluna.addWidget(self.pilha, 1)
        self.paginas = {}
        for classe in (Inicio, PaginaFone, PaginaMouse, PaginaTeclado, PaginaControle, PaginaGeral, PaginaSobre):
            pagina = self.paginas[classe.chave] = classe(central)
            self.pilha.addWidget(pagina)
        self.pilha.currentChanged.connect(self.marcar)
        self.setCentralWidget(fora)
        for chave, aparelho in central.aparelhos.items():
            self.recebeu(chave, aparelho.leitura)

    def montar_barra(self):
        self.barra = QWidget(objectName='barra')
        self.barra.setAttribute(Qt.WA_StyledBackground)
        self.barra.installEventFilter(self)
        fileira = QHBoxLayout(self.barra)
        fileira.setContentsMargins(18, 7, 11, 6)
        figura, nome = QLabel(), QLabel(NOME)
        figura.setPixmap(logo().pixmap(20, 20))
        for peca in (figura, nome):
            peca.setAttribute(Qt.WA_TransparentForMouseEvents)
            fileira.addWidget(peca)
        fileira.addStretch()
        self.botoes = {}
        for chave, titulo in (('geral', 'Avisos e início'), ('sobre', 'Sobre')):
            peca = self.botoes[chave] = QPushButton(titulo, objectName='topo')
            peca.setCheckable(True)
            peca.setCursor(Qt.PointingHandCursor)
            peca.clicked.connect(lambda _, chave=chave: self.ir('baterias' if self.pilha.currentWidget() is self.paginas[chave] else chave))
            fileira.addWidget(peca)
        fileira.addSpacing(8)
        for tipo, titulo, acao in (('minimizar', 'Minimizar', self.showMinimized), ('maximizar', 'Maximizar ou restaurar', self.alternar),
                                   ('fechar', 'Fechar', self.close)):
            fileira.addWidget(Controle(tipo, titulo, acao))
        return self.barra

    def marcar(self):
        for chave, peca in self.botoes.items():
            peca.setChecked(self.pilha.currentWidget() is self.paginas[chave])

    def ir(self, chave=None):
        if chave in self.paginas:
            self.pilha.setCurrentWidget(self.paginas[chave])
        self.marcar()
        self.show()
        if self.isMinimized():
            self.showMaximized() if self.windowState() & Qt.WindowMaximized else self.showNormal()
        self.raise_()
        self.activateWindow()
        self.pilha.currentWidget().setFocus()  # nenhum botão começa marcado
        self.pilha.currentWidget().abrir()

    def recebeu(self, chave, leitura):
        self.paginas[chave].mostrar(leitura)
        self.paginas['baterias'].atualizar(chave, leitura)

    def redesenhar(self, chave):
        """A luz de um aparelho mudou: o desenho dele muda junto."""
        self.paginas[chave].desenhar()
        self.paginas['baterias'].aparelhos[chave].mostrar(self.central.aparelhos[chave].leitura)

    # --- o que a moldura do sistema faria ---

    def alternar(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def changeEvent(self, evento):
        super().changeEvent(evento)
        if evento.type() == QEvent.WindowStateChange:
            cheia = self.isMaximized() or self.isFullScreen()
            margem = 0 if cheia else BORDA
            self.volta.setContentsMargins(margem, margem, margem, margem)
            for peca in (self.moldura, self.barra):
                peca.setProperty('cheia', cheia)
                peca.style().unpolish(peca)
                peca.style().polish(peca)

    def eventFilter(self, dono, evento):
        if dono is getattr(self, 'moldura', None) and evento.type() == QEvent.Enter:
            self.unsetCursor()
        if dono is getattr(self, 'barra', None) and evento.type() in (QEvent.MouseButtonDblClick, QEvent.MouseButtonPress) \
                and evento.button() == Qt.LeftButton:
            if evento.type() == QEvent.MouseButtonDblClick:
                self.alternar()
                return True
            return self.windowHandle().startSystemMove()
        return super().eventFilter(dono, evento)

    def bordas(self, ponto):
        lados = Qt.Edge(0)
        if self.isMaximized() or self.isFullScreen():
            return lados
        if ponto.x() < BORDA:
            lados |= Qt.LeftEdge
        elif ponto.x() >= self.width() - BORDA:
            lados |= Qt.RightEdge
        if ponto.y() < BORDA:
            lados |= Qt.TopEdge
        elif ponto.y() >= self.height() - BORDA:
            lados |= Qt.BottomEdge
        return lados

    def mouseMoveEvent(self, evento):
        lados = self.bordas(evento.position())
        if lados in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeFDiagCursor)
        elif lados in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeBDiagCursor)
        elif lados & (Qt.LeftEdge | Qt.RightEdge):
            self.setCursor(Qt.SizeHorCursor)
        elif lados:
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(evento)

    def mousePressEvent(self, evento):
        lados = self.bordas(evento.position())
        if evento.button() == Qt.LeftButton and lados and self.windowHandle().startSystemResize(lados):
            evento.accept()
        elif evento.button() == Qt.BackButton:
            self.ir('baterias')
        else:
            super().mousePressEvent(evento)

    def keyPressEvent(self, evento):
        if evento.key() == Qt.Key_Escape:
            self.ir('baterias')
        else:
            super().keyPressEvent(evento)

    def closeEvent(self, evento):
        # Fechar só esconde: as leituras continuam na bandeja. Sair fica no menu do ícone.
        evento.ignore()
        self.hide()
