"""Ícone da bandeja, janela e ligação com os monitores."""
import getpass
import hashlib
from pathlib import Path
import signal
import sys
import time

from PySide6.QtCore import QCoreApplication, QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QButtonGroup, QHBoxLayout, QMainWindow, QMenu, QPushButton, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget

from . import NOME, alerta, estado, item, sistema
from .controle import Controle
from .fone import Fone
from .mouse import Mouse
from .pagina_mouse import PaginaMouse
from .pagina_teclado import PaginaTeclado
from .paginas import PaginaBaterias, PaginaControle, PaginaFone, PaginaGeral, PaginaSobre
from .teclado import Teclado
from .visual import AZUL, CINZA, ESTILO, bandeja, icone, logo, texto
from .voz import Voz

PAGINAS = (PaginaBaterias, PaginaFone, PaginaMouse, PaginaTeclado, PaginaControle, PaginaGeral, PaginaSobre)
PARADO = 60  # segundos sem sinal até o aparelho sair da lista da bandeja


class Central(QObject):
    """Recebe as leituras das linhas dos aparelhos e as entrega à interface."""
    leu = Signal(str, object)
    respondeu = Signal(object, object, str)
    fone_falou = Signal(object, bool)

    def __init__(self, iniciar=True):
        super().__init__()
        self.config = estado.Arquivo(estado.CONFIG / 'callas-perifericos/config.json')
        memoria = estado.Arquivo(estado.ESTADO / 'estado.json')
        self.aparelhos = {classe.chave: classe(memoria, self.leu.emit) for classe in (Fone, Mouse, Teclado, Controle)}
        self.respondeu.connect(lambda resposta, resultado, erro: resposta(resultado, erro))
        self.leu.connect(self.recebeu)
        self.voz = Voz(self)
        self.fone_falou.connect(self.voz.falar)
        self.aparelhos['fone'].falar = self.fone_falou.emit
        self.avisados, self.janela = set(), None
        self.bandeja = item.criar(bandeja())
        self.menu = QMenu()
        self.linhas, self.esperas = {}, {}
        for chave in self.aparelhos:
            self.linhas[chave] = self.menu.addAction('', lambda c=chave: self.abrir(c))
            self.linhas[chave].setVisible(False)  # aparece quando o aparelho der sinal
            self.esperas[chave] = QTimer(self, singleShot=True, interval=PARADO * 1000)
            self.esperas[chave].timeout.connect(lambda c=chave: self.ocultar(c))
        self.menu.addSeparator()
        self.menu.addAction('Abrir configurações', lambda: self.abrir('baterias'))
        self.menu.addAction('Sobre', lambda: self.abrir('sobre'))
        self.menu.addAction('Sair', QApplication.quit)
        self.bandeja.setContextMenu(self.menu)
        self.bandeja.activated.connect(self.clicou)
        for chave, aparelho in self.aparelhos.items():
            self.recebeu(chave, aparelho.leitura)
        if iniciar:
            for aparelho in self.aparelhos.values():
                aparelho.start()

    def visivel(self, chave):
        leitura = self.aparelhos[chave].leitura
        return leitura.receptor or leitura.conhecida

    def clicou(self, motivo):
        if motivo == QSystemTrayIcon.Trigger:
            if self.janela and self.janela.isVisible() and self.janela.isActiveWindow():
                self.janela.hide()
            else:
                self.abrir()

    def abrir(self, chave=None):
        if self.janela is None:
            self.janela = Janela(self)
        self.janela.ir(chave)

    def pedir(self, aparelho, tarefa, resposta):
        aparelho.pedir(tarefa, lambda resultado, erro: self.respondeu.emit(resposta, resultado, erro))

    def recebeu(self, chave, leitura):
        acao = self.linhas[chave]
        acao.setText(f'{self.aparelhos[chave].nome}: {leitura.curta}')
        acao.setIcon(icone(chave, AZUL if leitura.ligado else CINZA))
        if leitura.ligado:
            self.esperas[chave].stop()
            acao.setVisible(True)
        elif acao.isVisible() and not self.esperas[chave].isActive():
            self.esperas[chave].start()
        self.resumir()
        if alerta.recuperou(leitura):
            self.avisados.discard(chave)
        elif alerta.precisa(leitura) and chave not in self.avisados and self.config.ler('avisar', True):
            self.avisados.add(chave)
            alerta.avisar(self, self.aparelhos[chave].nome, leitura.valor, self.config.ler('som', True))
        if self.janela:
            self.janela.recebeu(chave, leitura)

    def ocultar(self, chave):
        self.linhas[chave].setVisible(False)
        self.resumir()

    def resumir(self):
        """Dica e ponto vermelho do ícone, só com os aparelhos que estão na lista."""
        na_lista = [chave for chave, acao in self.linhas.items() if acao.isVisible()]
        self.bandeja.setToolTip('\n'.join(self.linhas[chave].text() for chave in na_lista) or NOME)
        leituras = [self.aparelhos[chave].leitura for chave in na_lista]
        self.bandeja.setIcon(bandeja(any(leitura.baixa and not leitura.cabo for leitura in leituras)))

    def encerrar(self):
        for aparelho in self.aparelhos.values():
            aparelho.parar()
        for aparelho in self.aparelhos.values():
            if aparelho.is_alive():
                aparelho.join(4)


class Janela(QMainWindow):
    def __init__(self, central):
        super().__init__()
        self.central = central
        self.setWindowTitle(NOME)
        self.setWindowIcon(logo())
        self.setStyleSheet(ESTILO)
        self.resize(940, 700)
        self.setMinimumSize(720, 480)
        corpo = QWidget()
        fileira = QHBoxLayout(corpo)
        fileira.setContentsMargins(0, 0, 0, 0)
        fileira.setSpacing(0)
        lateral = QWidget(objectName='lateral')
        lateral.setFixedWidth(220)
        coluna = QVBoxLayout(lateral)
        coluna.setContentsMargins(12, 20, 12, 16)
        coluna.setSpacing(5)
        coluna.addWidget(texto(NOME, 'secao'))
        coluna.addSpacing(12)
        self.paginas, self.botoes, self.pilha = {}, {}, QStackedWidget()
        grupo = QButtonGroup(self)
        for classe in PAGINAS:
            pagina = classe(central)
            item = QPushButton(icone(classe.chave), '  ' + {'fone': 'Fone', 'mouse': 'Mouse', 'teclado': 'Teclado',
                                                             'controle': 'Controle'}.get(classe.chave, classe.titulo), objectName='menu')
            item.setCheckable(True)
            item.clicked.connect(lambda _, chave=classe.chave: self.ir(chave))
            grupo.addButton(item)
            if classe.chave == 'geral':
                coluna.addStretch()
            coluna.addWidget(item)
            self.pilha.addWidget(pagina)
            self.paginas[classe.chave], self.botoes[classe.chave] = pagina, item
        fileira.addWidget(lateral)
        fileira.addWidget(self.pilha, 1)
        self.setCentralWidget(corpo)
        for chave, aparelho in central.aparelhos.items():
            self.recebeu(chave, aparelho.leitura)
        self.botoes['baterias'].setChecked(True)

    def ir(self, chave=None):
        if chave in self.paginas:
            self.botoes[chave].setChecked(True)
            self.pilha.setCurrentWidget(self.paginas[chave])
        self.show()
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        self.pilha.currentWidget().abrir()

    def recebeu(self, chave, leitura):
        self.botoes[chave].setVisible(self.central.visivel(chave))
        self.paginas[chave].mostrar(leitura)
        self.paginas['baterias'].atualizar(chave, leitura)

    def closeEvent(self, evento):
        # Fechar só esconde: as leituras continuam na bandeja. Sair fica no menu do ícone.
        evento.ignore()
        self.hide()


def canal():
    return 'callas-perifericos-' + hashlib.sha256((getpass.getuser() + str(Path.home())).encode()).hexdigest()[:12]


def ja_aberto(pedido):
    ligacao = QLocalSocket()
    ligacao.connectToServer(canal())
    if not ligacao.waitForConnected(500):
        return False
    ligacao.write(pedido.encode())
    ligacao.waitForBytesWritten(500)
    ligacao.disconnectFromServer()
    return True


def main(argumentos=None):
    argumentos = sys.argv[1:] if argumentos is None else argumentos
    so_bandeja = '--bandeja' in argumentos
    pagina = next((a for a in argumentos if not a.startswith('-')), '')
    if '--iniciar-sozinho' in argumentos:
        sistema.iniciar_sozinho(True)
        return 0
    if '--desfazer' in argumentos:
        sistema.iniciar_sozinho(False)
        sistema.religar_antigos()
        return 0
    if '--sair' in argumentos:
        app = QCoreApplication([NOME])
        ja_aberto('sair')
        for _ in range(50):  # espera a versão aberta terminar antes de trocar os arquivos
            if not ja_aberto(''):
                break
            time.sleep(0.1)
        return 0
    app = QApplication([NOME])
    app.setApplicationName(NOME)
    app.setDesktopFileName('callas-perifericos')
    app.setWindowIcon(logo())
    app.setQuitOnLastWindowClosed(False)
    if ja_aberto('' if so_bandeja else 'abrir ' + pagina):
        return 0
    servidor = QLocalServer()
    servidor.setSocketOptions(QLocalServer.UserAccessOption)
    QLocalServer.removeServer(canal())
    servidor.listen(canal())
    central = Central()

    def chamado():
        ligacao = servidor.nextPendingConnection()

        def ler():
            pedido = bytes(ligacao.readAll()).decode(errors='ignore')
            if pedido == 'sair':
                app.quit()
            elif pedido.startswith('abrir'):
                central.abrir(pedido[6:].strip() or None)
        ligacao.readyRead.connect(ler)
        ligacao.disconnected.connect(ligacao.deleteLater)
        if ligacao.bytesAvailable():
            ler()
    servidor.newConnection.connect(chamado)

    # No início da sessão o painel pode ainda não existir; o ícone espera por ele.
    def mostrar_icone():
        if QSystemTrayIcon.isSystemTrayAvailable():
            central.bandeja.show()
            espera.stop()
    espera = QTimer(interval=1000)
    espera.timeout.connect(mostrar_icone)
    espera.start()
    mostrar_icone()
    if not so_bandeja:
        central.abrir(pagina or None)
    for sinal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sinal, lambda *_: app.quit())
    pulso = QTimer(interval=500)  # deixa o Python tratar os sinais acima
    pulso.timeout.connect(lambda: None)
    pulso.start()
    codigo = app.exec()
    central.bandeja.hide()
    central.encerrar()
    return codigo
