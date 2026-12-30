// A janelinha do Ultron no topo da tela. Quem desenha é o KWin, porque só ele fica por cima de um jogo em tela cheia.
// Parada, ela não desenha nem conta tempo: um pedido fica em espera no Ultron, e é respondido quando alguém o chama.
import QtQuick
import QtQml
import QtQuick.Window as Desktop
import org.kde.kwin

Item {
    id: root
    property string mode: ""         // "", "atento", "ouvindo", "pensando" ou "falando"
    property var coming: []          // a força da voz nos próximos instantes
    property real strength: 0
    property real phase: 0
    property real open: 0            // 0 recolhida, 1 aberta
    property int failures: 0
    property real before: 0
    readonly property bool moving: mode !== "" ? open < 1 : open > 0
    readonly property var screen: Workspace.screenOrder.length ? Workspace.screenOrder[0] : Workspace.activeScreen

    DBusCall {
        id: ask
        service: "br.com.callas.ultron"
        path: "/Topo"
        dbusInterface: "br.com.callas.ultron.Topo"
        method: "Agora"
        arguments: [root.mode]
        onFinished: answer => {
            root.failures = 0
            const said = JSON.parse(answer[0])
            root.mode = said.modo
            root.coming = said.forca
            again.interval = root.mode === "atento" ? 200 : root.mode ? 120 : 10
            again.restart()
        }
        onFailed: {
            root.mode = ""
            root.failures += 1
            again.interval = root.failures < 3 ? 1000 : 15000
            again.restart()
        }
    }
    Timer { id: again; onTriggered: ask.call() }
    Component.onCompleted: ask.call()

    // Um relógio só, e apenas enquanto ela está na tela: rápido no instante em que desce ou sobe, e depois a 30 quadros,
    // sem seguir os 180 Hz do monitor.
    Timer {
        interval: root.moving ? 8 : 33
        repeat: true
        running: root.mode === "atento" ? root.moving || root.strength > .01 : root.mode !== "" || root.open > 0  // atenta, ela não desenha
        onTriggered: {
            const now = Date.now(), step = Math.min(.05, Math.max(.001, (now - root.before) / 1000)), last = root.phase
            root.before = now
            root.phase += step
            root.open = root.mode !== "" ? Math.min(1, root.open + step / 1.1) : Math.max(0, root.open - step / .6)
            const target = root.mode === "pensando" ? .12 : root.coming.length ? root.coming[0] : 0
            if (root.coming.length > 1 && Math.floor(root.phase / .06) !== Math.floor(last / .06)) root.coming = root.coming.slice(1)
            root.strength += (target - root.strength) * (1 - Math.exp(-step * (target > root.strength ? 24 : 11)))
        }
    }

    // Solta em um Instantiator: dentro de um Item ela esperaria uma janela mãe que não existe.
    Instantiator {
        model: 1
        delegate: Desktop.Window {
            id: view
            property bool broken: false
            property bool outputOnly: true  // o KWin lê esta: o clique passa para o jogo
            readonly property var area: root.screen ? root.screen.geometry : Qt.rect(0, 0, 0, 0)
            flags: Qt.BypassWindowManagerHint | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                   | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
            color: "transparent"
            title: "Ultron falando"
            width: 116
            height: 36  // 30 dela e uma folga para o balanço no fim da descida
            x: Math.round(area.x + (area.width - width) / 2)
            y: area.y
            visible: root.open > 0 && !broken && area.width > 0
            // Sem aceleração 3D, um erro que ninguém trata fecha o KWin.
            onSceneGraphError: (error, message) => { broken = true; console.warn("Ultron no topo:", message) }

            Item {
                anchors.fill: parent
                clip: true
                // Colada na borda de cima: a metade que sobra do vidro fica fora da janela, e só os cantos de baixo são redondos.
                Rectangle {
                    id: glass
                    readonly property int tall: 30
                    // Desce de fora da tela, passa um pouco do lugar e assenta; no caminho, se alarga.
                    readonly property real fall: { const t = Math.min(1, root.open / .8) - 1; return 1 + 3 * t * t * t + 2 * t * t }
                    readonly property real wide: { const t = Math.max(0, Math.min(1, (root.open - .3) / .7)); return t * t * (3 - 2 * t) }
                    width: 44 + (view.width - 44) * wide
                    height: tall * 2
                    x: (view.width - width) / 2
                    y: -tall * 2 + tall * fall
                    radius: 15
                    color: Qt.rgba(.05, .04, .06, .78)
                    border.color: Qt.rgba(1, .45, .38, .5)
                    border.width: 1
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: glass.y + glass.tall
                    height: glass.tall - 2
                    spacing: 4
                    opacity: Math.max(0, root.open * 2.5 - 1.5)
                    Repeater {
                        model: 11
                        Rectangle {
                            required property int index
                            readonly property real middle: 1 - Math.abs(index - 5) / 7.5
                            readonly property real wave: root.mode === "pensando" ? .5 + .5 * Math.sin(root.phase * 5 - index * .75)
                                                         : .62 + .38 * Math.sin(root.phase * 11 + index * 1.9)
                            anchors.verticalCenter: parent.verticalCenter
                            width: 3
                            height: Math.round(3 + 19 * Math.min(1, root.strength * (root.mode === "pensando" ? 2.4 : 1)) * middle * wave)
                            radius: 1.5
                            color: root.mode === "ouvindo" || root.mode === "atento" ? "#ffd9c7" : root.mode === "pensando" ? "#ffb03a" : "#ff5a4d"
                        }
                    }
                }
            }
        }
    }
}
