"""A janelinha no topo do monitor principal: aparece quando ele é chamado, com ondas que seguem a voz.

O desenho é do KWin (`topo.qml`), o único que fica por cima de um jogo em tela cheia sem tirar o foco dele. Aqui ficam o que
mostrar e a conversa com ele pelo D-Bus. Fora do KDE nada disto acontece.
"""

import hashlib
import json
import logging
import shutil
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher, QDBusVirtualObject

from . import PROGRAM
from .som import STEP

log = logging.getLogger('ultron.callas')
SCRIPT = 'callas-ultron-topo'
HOLD = .7     # entre uma frase e outra ela não some
PATIENCE = 20  # o D-Bus desiste de uma resposta aos 25 segundos


class Top(QDBusVirtualObject):
    """Responde ao KWin. Com a janelinha fechada, a resposta espera até haver o que mostrar."""

    def __init__(self, parent, engine):
        super().__init__(parent)
        self.engine, self.on, self.shown, self.until = engine, False, '', 0.0
        self.waiting, self.last = None, 0.0
        self.bus = QDBusConnection.sessionBus()
        self.watcher = []
        self.clock = QTimer(self, interval=PATIENCE * 1000, singleShot=True)
        self.clock.timeout.connect(self.release)

    # --- ligar e desligar ---

    def start(self):
        if self.on or not self.bus.isConnected() or not self.bus.interface().isServiceRegistered('org.kde.KWin').value():
            return
        if not self.bus.registerVirtualObject('/Topo', self):
            log.warning('A janelinha do topo não conseguiu falar com o sistema')
            return
        self.on = True
        self.check()

    def stop(self):
        if not self.on:
            return
        self.on = False
        self.clock.stop()
        self.waiting = None
        self.bus.call(self.request('unloadScript', SCRIPT), timeout=1500)
        self.bus.unregisterObject('/Topo')

    @staticmethod
    def request(method, *arguments):
        message = QDBusMessage.createMethodCall('org.kde.KWin', '/Scripting', 'org.kde.kwin.Scripting', method)
        message.setArguments(list(arguments))
        return message

    def send(self, then, method, *arguments):
        watcher = QDBusPendingCallWatcher(self.bus.asyncCall(self.request(method, *arguments)), self)
        self.watcher.append(watcher)

        def done(*_):
            self.watcher.remove(watcher)
            answer = watcher.reply()
            if watcher.isError():
                log.warning('KWin: %s', watcher.error().message())
            elif self.on and then:
                then((answer.arguments() or [None])[0])
            watcher.deleteLater()
        watcher.finished.connect(done)

    def check(self):
        """O KWin pode ter reiniciado: aí o desenho precisa ser carregado de novo."""
        def loaded(yes):
            if not yes:
                self.send(lambda number: self.send(None, 'start') if number != -1 else log.warning('O KWin não carregou a janelinha'),
                          'loadDeclarativeScript', str(self.drawing()), SCRIPT)
        self.send(loaded, 'isScriptLoaded', SCRIPT)

    @staticmethod
    def drawing():
        # O KWin guarda o que já leu, inclusive a lista de cada pasta: um arquivo novo em uma pasta que ele já olhou não existe
        # para ele até a sessão recomeçar. Por isso cada versão do desenho tem a sua pasta.
        data = Path(__file__).with_name('topo.qml').read_bytes()
        file = PROGRAM / 'topo' / hashlib.sha256(data).hexdigest()[:12] / 'topo.qml'
        if not file.is_file():
            shutil.rmtree(file.parent.parent, ignore_errors=True)
            file.parent.mkdir(parents=True)
            file.write_bytes(data)
        return file

    # --- o que mostrar ---

    def mode(self):
        mouth, state = self.engine.mouth, self.engine.state
        now = ('ouvindo' if state == 'hearing' else 'falando' if mouth.busy or self.engine.live.speaking else
               'pensando' if state == 'thinking' or self.engine.turn.locked() or mouth.speaking else '')
        if not now and self.engine.live.talking:
            now = 'atento'  # a conversa continua aberta: ela fica no lugar, parada, até ele ser dispensado
        if now:
            self.shown, self.until = now, time.monotonic() + HOLD
        elif time.monotonic() > self.until:
            self.shown = ''
        return self.shown

    def levels(self, mode):
        if mode == 'ouvindo':
            return [self.engine.ears.level] * 2
        voice = self.engine.live.speaker if self.engine.live.speaking else self.engine.mouth
        if mode == 'falando' and (voice is not self.engine.mouth or voice.busy):
            start, wave = voice.wave
            place = max(0, int((time.monotonic() - start) / STEP))
            return wave[place:place + 4]
        return []

    def answer(self):
        mode = self.mode()
        return json.dumps({'modo': mode, 'forca': self.levels(mode)})

    def handleMessage(self, message, connection):  # noqa: N802
        if message.member() != 'Agora':
            return False
        self.last = time.monotonic()
        shown = (message.arguments() or [''])[0]
        if shown or self.mode():
            connection.send(message.createReply(self.answer()))
        else:
            message.setDelayedReply(True)
            self.waiting = QDBusMessage(message)
            self.clock.start()
        return True

    def introspect(self, path):
        return ('<interface name="br.com.callas.ultron.Topo"><method name="Agora"><arg direction="in" type="s"/>'
                '<arg direction="out" type="s"/></method></interface>')

    def release(self):
        message, self.waiting = self.waiting, None
        self.clock.stop()
        if message:
            self.bus.send(message.createReply(self.answer()))

    def changed(self):
        """O Ultron mudou de estado."""
        if not self.on or not self.mode():
            return
        if self.waiting:
            self.release()
        QTimer.singleShot(1500, self, self.seen)

    def seen(self):
        if self.on and not self.waiting and time.monotonic() - self.last > 1.4:
            self.check()
