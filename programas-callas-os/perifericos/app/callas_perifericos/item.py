"""Ícone da bandeja publicado como Hardware, para o KDE o colocar ao lado do ícone de internet.

O Plasma não deixa arrastar os ícones: ele ordena pela categoria e, dentro dela, pelo nome. O Qt declara todo programa
como "Aplicativo", sem opção de mudar. Por isso, no KDE, o ícone e o menu são publicados aqui, sem passar pelo Qt.
"""
from array import array
import os
import sys

from PySide6.QtCore import QBuffer, QIODevice, QSocketNotifier, QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QSystemTrayIcon

from . import NOME
from .barramento import CHAMADA, ERRO, RESPOSTA, SINAL, Barramento

ITEM, MENU = 'org.kde.StatusNotifierItem', 'com.canonical.dbusmenu'
CAMINHO, CAMINHO_MENU = '/StatusNotifierItem', '/MenuBar'
TITULO = 'Periféricos Callas'  # em ordem alfabética, depois de Microfone (que aparece durante o uso) e colado em Redes
VIGIA, PROPRIEDADES = 'org.kde.StatusNotifierWatcher', 'org.freedesktop.DBus.Properties'


def imagens(icone):
    """[(largura, altura, pixels ARGB em ordem de rede)] de cada tamanho do ícone."""
    resultado = []
    for tamanho in icone.availableSizes():
        imagem = icone.pixmap(tamanho).toImage().convertToFormat(QImage.Format_ARGB32)
        pixels = array('I', bytes(imagem.constBits()))
        if sys.byteorder == 'little':
            pixels.byteswap()
        resultado.append((imagem.width(), imagem.height(), pixels.tobytes()))
    return resultado


def png(icone):
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    icone.pixmap(22, 22).save(buffer, 'PNG')
    return bytes(buffer.data())


class BandejaKDE(QSystemTrayIcon):
    """Usada como um QSystemTrayIcon; o do Qt nunca é mostrado, a menos que o D-Bus falhe."""

    def __init__(self, icone):
        super().__init__(icone)
        self.barramento = self.ouvinte = self.menu = None
        self.revisao, self.servico = 1, f'{ITEM}-{os.getpid()}-1'
        self.mudou_menu = QTimer(self, singleShot=True, interval=0)
        self.mudou_menu.timeout.connect(self.avisar_menu)

    # --- o que o aplicativo usa ---

    def show(self):
        if self.barramento:
            return
        try:
            self.barramento = Barramento()
            self.barramento.do_sistema('RequestName', 'su', (self.servico, 4))
            self.barramento.do_sistema('AddMatch', 's', (
                f"type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged',arg0='{VIGIA}'",))
            self.ouvinte = QSocketNotifier(self.barramento.soquete.fileno(), QSocketNotifier.Read, self)
            self.ouvinte.activated.connect(self.chegou)
            self.registrar()
            QTimer.singleShot(0, self.esvaziar)
        except OSError:
            self.desistir()

    def hide(self):
        self.desligar()
        super().hide()

    def setContextMenu(self, menu):
        self.menu = menu
        for acao in menu.actions():
            acao.changed.connect(self.mudou_menu.start)

    def setIcon(self, icone):
        super().setIcon(icone)
        self.sinal(CAMINHO, ITEM, 'NewIcon')

    def setToolTip(self, dica):
        if dica != self.toolTip():
            super().setToolTip(dica)
            self.sinal(CAMINHO, ITEM, 'NewToolTip')

    def showMessage(self, titulo, corpo, icone=None):
        if not self.barramento:
            return
        self.mandar(CHAMADA, 'susssasa{sv}i', (NOME, 0, 'callas-perifericos', titulo, corpo, [], {}, -1),
                    destino='org.freedesktop.Notifications', caminho='/org/freedesktop/Notifications',
                    interface='org.freedesktop.Notifications', membro='Notify')

    # --- conexão ---

    def desligar(self):
        if self.ouvinte:
            self.ouvinte.setEnabled(False)
            self.ouvinte.deleteLater()
        if self.barramento:
            self.barramento.fechar()
        self.barramento = self.ouvinte = None

    def desistir(self):
        """Sem o D-Bus próprio, vale o ícone comum do Qt: no lugar de sempre, mas presente."""
        self.desligar()
        if self.menu:
            super().setContextMenu(self.menu)
        super().show()

    def mandar(self, especie, assinatura='', corpo=(), **campos):
        if self.barramento:
            try:
                self.barramento.enviar(especie, assinatura, corpo, **campos)
            except OSError:
                self.desistir()

    def sinal(self, caminho, interface, membro, assinatura='', corpo=()):
        self.mandar(SINAL, assinatura, corpo, caminho=caminho, interface=interface, membro=membro)

    def registrar(self):
        self.mandar(CHAMADA, 's', (self.servico,), destino=VIGIA, caminho='/StatusNotifierWatcher', interface=VIGIA,
                    membro='RegisterStatusNotifierItem')

    def avisar_menu(self):
        self.revisao += 1
        self.sinal(CAMINHO_MENU, MENU, 'LayoutUpdated', 'ui', (self.revisao, 0))

    def chegou(self):
        try:
            self.barramento.receber()
        except OSError:
            self.desistir()
            return
        self.esvaziar()

    def esvaziar(self):
        for mensagem in self.barramento.pendentes() if self.barramento else ():
            if mensagem['especie'] == SINAL and mensagem['membro'] == 'NameOwnerChanged' and mensagem['corpo'][2]:
                self.registrar()  # o painel reiniciou
            if mensagem['especie'] != CHAMADA:
                continue
            try:
                assinatura, corpo = self.atender(mensagem)
                especie, extra = RESPOSTA, {}
            except (LookupError, TypeError, ValueError):
                especie, assinatura, corpo = ERRO, 's', ('Pedido não reconhecido.',)
                extra = {'erro': 'org.freedesktop.DBus.Error.UnknownMethod'}
            if mensagem['quer_resposta']:
                self.mandar(especie, assinatura, corpo, destino=mensagem['remetente'], resposta_a=mensagem['serie'], **extra)

    # --- respostas ao painel ---

    def propriedades(self, interface):
        if interface == MENU:
            return {'Version': ('u', 3), 'TextDirection': ('s', 'ltr'), 'Status': ('s', 'normal'), 'IconThemePath': ('as', [])}
        if interface != ITEM:
            return {}
        titulo, _, resto = self.toolTip().partition('\n')
        return {'Category': ('s', 'Hardware'), 'Id': ('s', NOME), 'Title': ('s', TITULO), 'Status': ('s', 'Active'), 'WindowId': ('i', 0),
                'IconName': ('s', ''), 'IconThemePath': ('s', ''), 'IconPixmap': ('a(iiay)', imagens(self.icon())),
                'OverlayIconName': ('s', ''), 'OverlayIconPixmap': ('a(iiay)', []), 'AttentionIconName': ('s', ''),
                'AttentionIconPixmap': ('a(iiay)', []), 'AttentionMovieName': ('s', ''),
                'ToolTip': ('(sa(iiay)ss)', ('', [], titulo or NOME, resto)), 'ItemIsMenu': ('b', False), 'Menu': ('o', CAMINHO_MENU)}

    def linha(self, numero):
        """Uma linha do menu; a de número 0 é o menu inteiro."""
        if numero == 0:
            return {'children-display': ('s', 'submenu')}
        acao = self.menu.actions()[numero - 1]
        dados = {'visible': ('b', acao.isVisible()), 'enabled': ('b', acao.isEnabled())}
        if acao.isSeparator():
            return {**dados, 'type': ('s', 'separator')}
        dados['label'] = ('s', acao.text().replace('_', '__'))
        if not acao.icon().isNull():
            dados['icon-data'] = ('ay', png(acao.icon()))
        return dados

    def evento(self, numero, tipo):
        if tipo == 'clicked' and 0 < numero <= len(self.menu.actions()):
            QTimer.singleShot(0, self.menu.actions()[numero - 1].trigger)

    def atender(self, mensagem):
        """(assinatura, corpo) da resposta. LookupError quando o pedido não existe."""
        interface, membro, corpo = mensagem['interface'], mensagem['membro'], mensagem['corpo']
        if interface == PROPRIEDADES:
            if membro == 'GetAll':
                return 'a{sv}', (self.propriedades(corpo[0]),)
            if membro == 'Get':
                return 'v', (self.propriedades(corpo[0])[corpo[1]],)
        elif interface == 'org.freedesktop.DBus.Peer' and membro == 'Ping':
            return '', ()
        elif interface == ITEM:
            if membro == 'ProvideXdgActivationToken':
                os.environ['XDG_ACTIVATION_TOKEN'] = corpo[0]  # deixa a janela vir para a frente no Wayland
                return '', ()
            if membro in ('Activate', 'SecondaryActivate', 'ContextMenu', 'Scroll'):
                if membro == 'Activate':
                    QTimer.singleShot(0, lambda: self.activated.emit(QSystemTrayIcon.Trigger))
                return '', ()
        elif interface == MENU:
            todas = range(1, len(self.menu.actions()) + 1)
            if membro == 'GetLayout':
                filhas = [('(ia{sv}av)', (n, self.linha(n), [])) for n in todas] if corpo[0] == 0 and corpo[1] != 0 else []
                return 'u(ia{sv}av)', (self.revisao, (corpo[0], self.linha(corpo[0]), filhas))
            if membro == 'GetGroupProperties':
                return 'a(ia{sv})', ([(n, self.linha(n)) for n in corpo[0] or (0, *todas) if 0 <= n <= len(todas)],)
            if membro == 'GetProperty':
                return 'v', (self.linha(corpo[0])[corpo[1]],)
            if membro == 'Event':
                self.evento(corpo[0], corpo[1])
                return '', ()
            if membro == 'EventGroup':
                for numero, tipo, *_ in corpo[0]:
                    self.evento(numero, tipo)
                return 'ai', ([],)
            if membro == 'AboutToShow':
                return 'b', (False,)
            if membro == 'AboutToShowGroup':
                return 'aiai', ([], [])
        raise LookupError(membro)


def criar(icone):
    no_kde = 'KDE' in os.environ.get('XDG_CURRENT_DESKTOP', '').split(':')
    return BandejaKDE(icone) if no_kde else QSystemTrayIcon(icone)
