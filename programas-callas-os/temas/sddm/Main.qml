import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import QtQuick.Layouts
import QtQuick.Shapes
import QtQuick.Window

Item {
    id: root

    readonly property color accent: config.accent || "#3daee9"
    readonly property color surface: config.surface || "#1d242d"
    readonly property color ink: "#f5f5f5"
    readonly property real unit: Math.min(width / 1920, height / 1080)
    // The light of the lake in the Callas OS wallpapers; the photo rises from it.
    readonly property real horizon: Math.min(
        height / 2 + 0.1965 * Math.max(height, width * 941 / 1671), height - 250 * unit)
    readonly property bool graphicsEffects: GraphicsInfo.api !== GraphicsInfo.Software
    readonly property string primaryOutput: config.primaryOutput || ""
    readonly property bool mainScreen: {
        const screens = Qt.application.screens
        if (screens.length < 2)
            return true
        for (const screen of screens) {
            if (primaryOutput && screen.name === primaryOutput)
                return Screen.name === primaryOutput
        }
        return Screen.name === screens[0].name
    }
    property bool authenticating: false
    property date now: new Date()
    readonly property var locale: Qt.locale("pt_BR")
    readonly property string loginName: manualUser.visible ? manualUser.text.trim() : accounts.currentValue || ""
    readonly property bool canLogin: !authenticating && loginName.length > 0 && sessions.currentIndex >= 0

    FontLoader { id: montserrat; source: "montserrat.ttc" }
    readonly property string face: montserrat.status === FontLoader.Ready ? montserrat.name : Application.font.family

    palette.window: root.surface
    palette.windowText: root.ink
    palette.base: Qt.darker(root.surface, 1.4)
    palette.text: root.ink
    palette.placeholderText: "#bbbbc1"
    palette.button: root.surface
    palette.buttonText: root.ink
    palette.highlight: root.accent
    palette.highlightedText: "#151519"

    function authenticate() {
        if (!canLogin)
            return
        authenticating = true
        message.text = ""
        showPassword.checked = false
        sddm.login(loginName, password.text, sessions.currentIndex)
    }

    component Glyph: Item {
        id: glyph
        property color color: root.ink
        required property string path
        Shape {
            width: 24
            height: 24
            transform: Scale { xScale: glyph.width / 24; yScale: glyph.height / 24 }
            ShapePath {
                fillColor: "transparent"
                strokeColor: glyph.color
                strokeWidth: 1.8
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: glyph.path }
            }
        }
    }

    component GlyphButton: Button {
        id: control
        required property string symbol
        property real glyphSize: 26 * root.unit
        property bool named: false
        Accessible.name: text
        hoverEnabled: true
        ToolTip.visible: !named && hovered && text.length > 0
        ToolTip.text: text
        ToolTip.delay: 550
        leftPadding: named ? 14 * root.unit : 0
        rightPadding: leftPadding
        contentItem: Item {
            implicitWidth: row.implicitWidth
            Row {
                id: row
                anchors.centerIn: parent
                spacing: 12 * root.unit
                Glyph {
                    width: control.glyphSize
                    height: width
                    path: control.symbol
                    color: control.enabled ? root.ink : "#8e8e94"
                }
                Text {
                    visible: control.named
                    height: control.glyphSize
                    verticalAlignment: Text.AlignVCenter
                    text: control.text
                    color: control.enabled ? root.ink : "#8e8e94"
                    font.family: root.face
                    font.pixelSize: 18 * root.unit
                    font.weight: Font.Medium
                }
            }
        }
        background: Rectangle {
            radius: 12 * root.unit
            color: control.down || control.hovered ? Qt.rgba(1, 1, 1, 0.14) : "transparent"
            border.width: control.visualFocus ? 1 : 0
            border.color: root.accent
        }
    }

    readonly property string eye: "M2 12 Q12 0 22 12 Q12 24 2 12 Z M9 12 A3 3 0 1 0 15 12 A3 3 0 1 0 9 12"
    readonly property string lock: "M5 10 H19 V21 H5 Z M8 10 V7 A4 4 0 0 1 16 7 V10 M12 14 V17"
    readonly property string arrow: "M7 9 L12 14 L17 9"
    readonly property string enter: "M5 12 H19 M13 6 L19 12 L13 18"

    Rectangle { anchors.fill: parent; color: root.surface }

    Image {
        id: wallpaper
        anchors.fill: parent
        source: config.wallpaper || "file:///usr/local/share/callas-os/glass/wallpapers/desktop/callas-wallpaper-mountains-moon-dark.png"
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
    }

    Timer {
        running: root.visible
        repeat: true
        interval: 1000
        onTriggered: root.now = new Date()
    }

    Rectangle {
        anchors.fill: parent
        visible: root.mainScreen
        gradient: Gradient {
            GradientStop { position: 0.66; color: "transparent" }
            GradientStop { position: 0.86; color: "#b0000000" }
            GradientStop { position: 1; color: "#d8000000" }
        }
    }

    Column {
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: 34 * root.unit
        anchors.rightMargin: 64 * root.unit
        visible: root.mainScreen

        Text {
            anchors.right: parent.right
            text: root.now.toLocaleTimeString(root.locale, "hh:mm")
            color: root.ink
            font.family: root.face
            font.pixelSize: 92 * root.unit
            font.weight: Font.Light
        }
        Text {
            anchors.right: parent.right
            text: root.now.toLocaleDateString(root.locale, "dddd, d 'de' MMMM")
            color: "#cfd5db"
            font.family: root.face
            font.pixelSize: 22 * root.unit
            font.weight: Font.Medium
        }
    }

    Repeater {
        id: avatars
        property int revision: 0
        model: userModel
        delegate: Item { required property string icon; visible: false }
        onItemAdded: revision += 1
        onItemRemoved: revision += 1
    }

    component Beam: Rectangle {
        required property real strength
        readonly property color tint: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, strength)
        anchors.centerIn: beams
        width: 1200 * root.unit
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: "transparent" }
            GradientStop { position: 0.35; color: tint }
            GradientStop { position: 0.5; color: Qt.lighter(tint, 1.5) }
            GradientStop { position: 0.65; color: tint }
            GradientStop { position: 1; color: "transparent" }
        }
    }

    Item {
        id: beams
        anchors.horizontalCenter: parent.horizontalCenter
        y: root.horizon
        visible: root.mainScreen
        Beam { height: 22 * root.unit; strength: 0.07 }
        Beam { height: 10 * root.unit; strength: 0.14 }
        Beam { height: Math.max(1, 2 * root.unit); strength: 1 }
        Shape {
            id: halo
            width: 300 * root.unit
            height: width
            anchors.centerIn: parent
            ShapePath {
                strokeColor: "transparent"
                fillGradient: RadialGradient {
                    centerX: halo.width / 2; centerY: centerX
                    focalX: centerX; focalY: centerX
                    centerRadius: halo.width / 2
                    GradientStop { position: 0.42; color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.24) }
                    GradientStop { position: 1; color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0) }
                }
                PathRectangle { width: halo.width; height: halo.height }
            }
        }
    }

    Item {
        id: card
        objectName: "loginCard"
        anchors.horizontalCenter: parent.horizontalCenter
        y: root.horizon - 67 * root.unit
        visible: root.mainScreen
        width: 420 * root.unit
        height: form.implicitHeight

        ColumnLayout {
            id: form
            anchors.left: parent.left
            anchors.right: parent.right
            spacing: 14 * root.unit

            Rectangle {
                id: avatarFrame
                objectName: "loginAvatar"
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 134 * root.unit
                Layout.preferredHeight: 134 * root.unit
                radius: width / 2
                color: Qt.darker(root.surface, 1.25)
                border.width: Math.max(2, 3 * root.unit)
                border.color: Qt.tint(root.accent, "#d9ffffff")

                Glyph {
                    anchors.centerIn: parent
                    width: 62 * root.unit
                    height: width
                    visible: avatar.status !== Image.Ready
                    path: "M8 7 A4 4 0 1 0 16 7 A4 4 0 1 0 8 7 M4 21 V18 Q4 13 12 13 Q20 13 20 18 V21 Z"
                }
                Image {
                    id: avatar
                    anchors.fill: parent
                    anchors.margins: Math.max(2, 3 * root.unit)
                    readonly property Item account: {
                        const revision = avatars.revision
                        return avatars.itemAt(accounts.currentIndex)
                    }
                    source: account && !manualUser.visible ? account.icon : ""
                    mipmap: true
                    fillMode: Image.PreserveAspectCrop
                    visible: status === Image.Ready
                    layer.enabled: visible && root.graphicsEffects
                    layer.effect: MultiEffect { maskEnabled: true; maskSource: avatarMask }
                    Rectangle {
                        id: avatarMask
                        anchors.fill: parent
                        visible: false
                        layer.enabled: root.graphicsEffects
                        radius: width / 2
                    }
                }
            }

            ComboBox {
                id: accounts
                Layout.fillWidth: true
                Layout.preferredHeight: 44 * root.unit
                visible: !manualUser.visible
                model: userModel
                textRole: "realName"
                valueRole: "name"
                currentIndex: userModel && userModel.count > 0 ? Math.max(0, userModel.lastIndex) : -1
                displayText: currentText || currentValue || ""
                Accessible.name: "Usuário"
                background: Rectangle {
                    radius: 12 * root.unit
                    color: accounts.visualFocus ? Qt.rgba(1, 1, 1, 0.11) : "transparent"
                }
                rightPadding: 0
                leftPadding: 0
                contentItem: Text {
                    text: accounts.displayText
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    color: root.ink
                    font.family: root.face
                    font.pixelSize: 32 * root.unit
                    font.weight: Font.DemiBold
                    font.italic: true
                    elide: Text.ElideRight
                }
                indicator: Glyph {
                    x: accounts.width - 42 * root.unit
                    y: (accounts.height - height) / 2
                    width: 21 * root.unit
                    height: width
                    path: root.arrow
                    visible: accounts.count > 1
                }
                delegate: ItemDelegate {
                    required property int index
                    required property string realName
                    required property string name
                    text: realName || name
                    width: accounts.width
                    highlighted: accounts.highlightedIndex === index
                }
                onActivated: {
                    password.clear()
                    password.forceActiveFocus()
                }
            }

            TextField {
                id: manualUser
                Layout.fillWidth: true
                Layout.preferredHeight: 44 * root.unit
                visible: userModel && (!userModel.containsAllUsers || userModel.count === 0)
                placeholderText: "Usuário"
                text: userModel ? userModel.lastUser : ""
                font.family: root.face
                font.pixelSize: 21 * root.unit
                font.weight: Font.Medium
                onAccepted: password.forceActiveFocus()
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 60 * root.unit
                radius: 12 * root.unit
                gradient: Gradient {
                    GradientStop { position: 0; color: "transparent" }
                    GradientStop { position: 1; color: "#73000000" }
                }
                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: Math.max(1, 2 * root.unit)
                    color: password.activeFocus ? root.accent : "#8e8e94"
                }

                Glyph {
                    anchors.left: parent.left
                    anchors.leftMargin: 4 * root.unit
                    anchors.verticalCenter: parent.verticalCenter
                    width: 26 * root.unit
                    height: width
                    path: root.lock
                }
                TextField {
                    id: password
                    objectName: "loginPassword"
                    anchors.fill: parent
                    leftPadding: 46 * root.unit
                    rightPadding: 104 * root.unit
                    placeholderText: "Senha"
                    Accessible.name: "Senha"
                    echoMode: showPassword.checked ? TextInput.Normal : TextInput.Password
                    enabled: !root.authenticating
                    focus: true
                    font.family: root.face
                    font.pixelSize: 21 * root.unit
                    font.weight: Font.Medium
                    background: null
                    onAccepted: root.authenticate()
                }
                GlyphButton {
                    id: showPassword
                    anchors.right: submit.left
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.rightMargin: 8 * root.unit
                    width: 42 * root.unit
                    height: width
                    text: checked ? "Ocultar senha" : "Mostrar senha"
                    symbol: checked ? root.eye + " M3 3 L21 21" : root.eye
                    checkable: true
                    enabled: !root.authenticating
                }
                Button {
                    id: submit
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    width: 42 * root.unit
                    height: width
                    padding: 0
                    text: "Entrar"
                    Accessible.name: text
                    enabled: root.canLogin
                    hoverEnabled: true
                    onClicked: root.authenticate()
                    background: Rectangle {
                        radius: width / 2
                        color: submit.down ? Qt.darker(root.accent, 1.25)
                               : submit.hovered ? Qt.lighter(root.accent, 1.2) : root.accent
                        opacity: submit.enabled ? 1 : 0.55
                        border.width: submit.visualFocus ? 2 : 0
                        border.color: root.ink
                    }
                    contentItem: Item {
                        Glyph {
                            anchors.centerIn: parent
                            width: 26 * root.unit
                            height: width
                            path: root.enter
                            color: "#06121a"
                        }
                    }
                }
            }

            Text {
                id: message
                Layout.fillWidth: true
                visible: text.length > 0
                color: "#ffa9ab"
                font.family: root.face
                font.pixelSize: 18 * root.unit
                font.weight: Font.Medium
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
                Accessible.name: text
            }
        }
    }

    Row {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: 50 * root.unit
        anchors.bottomMargin: 42 * root.unit
        spacing: 12 * root.unit
        visible: root.mainScreen
        GlyphButton {
            height: 48 * root.unit
            named: true
            text: sddm && !sddm.canSuspend && sddm.canHibernate ? "Hibernar" : "Suspender"
            symbol: "M15 3 A9 9 0 1 0 21 16 Q9 18 15 3 Z"
            enabled: sddm && (sddm.canSuspend || sddm.canHibernate)
            onClicked: sddm.canSuspend ? sddm.suspend() : sddm.hibernate()
        }
        GlyphButton {
            height: 48 * root.unit
            named: true
            text: "Reiniciar"
            symbol: "M20 4 V10 H14 M20 10 A8 8 0 1 0 20 15"
            enabled: sddm && sddm.canReboot
            onClicked: sddm.reboot()
        }
        GlyphButton {
            height: 48 * root.unit
            named: true
            text: "Desligar"
            symbol: "M12 2 V12 M7 5 A8.4 8.4 0 1 0 17 5"
            enabled: sddm && sddm.canPowerOff
            onClicked: sddm.powerOff()
        }
    }

    Shortcut {
        sequence: "F4"
        enabled: root.mainScreen && !root.authenticating && sessions.count > 1
        onActivated: sessionDialog.open()
    }
    Dialog {
        id: sessionDialog
        anchors.centerIn: parent
        title: "Sessão"
        modal: true
        standardButtons: Dialog.Ok
        onClosed: password.forceActiveFocus()
        ComboBox {
            id: sessions
            model: sessionModel
            textRole: "name"
            currentIndex: count ? Math.max(0, Math.min(sessionModel.lastIndex, count - 1)) : -1
            Accessible.name: "Sessão"
        }
    }

    // A tela de início termina em preto; o login surge dela sem clarão.
    Rectangle {
        id: curtain
        property bool open: wallpaper.status !== Image.Loading
        anchors.fill: parent
        z: 10
        color: "black"
        visible: opacity > 0
        opacity: open ? 0 : 1
        Behavior on opacity { NumberAnimation { duration: 700; easing.type: Easing.OutCubic } }
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            root.authenticating = false
            message.text = "Não foi possível entrar. Confira a senha."
            password.clear()
            password.forceActiveFocus()
        }
        function onLoginSucceeded() {
            password.clear()
        }
    }
}
