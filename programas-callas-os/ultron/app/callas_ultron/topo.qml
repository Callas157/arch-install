// A janelinha do Ultron no topo da tela. Quem desenha é o KWin, porque só ele fica por cima de um jogo em tela cheia.
// Parada, ela não desenha nem conta tempo: um pedido fica em espera no Ultron, e é respondido quando alguém o chama.
import QtQuick
import QtQml
import QtQuick.Window as Desktop
import org.kde.kwin

Item {
    id: root
    property string mode: ""         // "", "ouvindo", "pensando" ou "falando"
    property var coming: []          // a força da voz nos próximos instantes
    property real strength: 0
    property real phase: 0
    property real open: 0            // 0 recolhida, 1 aberta
    property int failures: 0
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
            again.interval = root.mode ? 120 : 10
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

    // Um relógio só, a 30 quadros, e apenas enquanto ela está na tela: não segue os 180 Hz do monitor.
    Timer {
        interval: 33
        repeat: true
        running: root.mode !== "" || root.open > 0
        onTriggered: {
            root.phase += .033
            root.open = root.mode !== "" ? Math.min(1, root.open + .045) : Math.max(0, root.open - .07)
            const target = root.mode === "pensando" ? .12 : root.coming.length ? root.coming[0] : 0
            if (root.coming.length > 1 && Math.floor(root.phase / .06) !== Math.floor((root.phase - .033) / .06)) root.coming = root.coming.slice(1)
            root.strength += (target - root.strength) * (target > root.strength ? .55 : .3)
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
            height: 30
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
                    readonly property real grown: root.open * root.open * (3 - 2 * root.open)
                    width: 56 + (view.width - 56) * grown
                    height: view.height * 2
                    x: (view.width - width) / 2
                    y: -view.height - view.height * (1 - grown)
                    radius: 15
                    color: Qt.rgba(.05, .04, .06, .78)
                    border.color: Qt.rgba(1, .45, .38, .5)
                    border.width: 1
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: glass.y + view.height
                    height: view.height - 2
                    spacing: 4
                    opacity: Math.max(0, root.open * 2 - 1)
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
                            color: root.mode === "ouvindo" ? "#ffd9c7" : root.mode === "pensando" ? "#ffb03a" : "#ff5a4d"
                        }
                    }
                }
            }
        }
    }
}
