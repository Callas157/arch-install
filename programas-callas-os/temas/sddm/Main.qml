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
    readonly property real unit: Math.min(width / 640, height / 850)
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
        property real glyphSize: 24 * root.unit
        Accessible.name: text
        hoverEnabled: true
        ToolTip.visible: hovered && text.length > 0
        ToolTip.text: text
        ToolTip.delay: 550
        contentItem: Item {
            Glyph {
                anchors.centerIn: parent
                width: control.glyphSize
                height: width
                path: control.symbol
                color: control.enabled ? root.ink : "#8e8e94"
            }
        }
        background: Rectangle {
            radius: 7 * root.unit
            color: control.down || control.hovered ? Qt.rgba(1, 1, 1, 0.14) : "transparent"
            border.width: control.visualFocus ? 1 : 0
            border.color: root.accent
        }
    }

    readonly property string eye: "M2 12 Q12 0 22 12 Q12 24 2 12 Z M9 12 A3 3 0 1 0 15 12 A3 3 0 1 0 9 12"
    readonly property string lock: "M5 10 H19 V21 H5 Z M8 10 V7 A4 4 0 0 1 16 7 V10 M12 14 V17"
    readonly property string arrow: "M7 9 L12 14 L17 9"
    readonly property string enter: "M13 4 H20 V20 H13 M3 12 H15 M11 8 L15 12 L11 16"

    Rectangle { anchors.fill: parent; color: root.surface }

    Image {
        id: wallpaper
        anchors.fill: parent
        source: config.wallpaper || "file:///usr/local/share/callas-os/glass/login/background.png"
        fillMode: Image.PreserveAspectCrop
        verticalAlignment: Image.AlignTop
        asynchronous: true
    }

    Timer {
        running: root.visible
        repeat: true
        interval: 1000
        onTriggered: root.now = new Date()
    }

    Column {
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: 17 * root.unit
        anchors.rightMargin: 24 * root.unit
        visible: root.mainScreen

        Text {
            width: parent.width
            text: root.now.toLocaleTimeString(root.locale, "hh:mm")
            color: root.ink
            font.pixelSize: 53 * root.unit
            horizontalAlignment: Text.AlignRight
        }
        Text {
            text: root.now.toLocaleDateString(root.locale, "ddd, d 'de' MMMM 'de' yyyy")
            color: root.ink
            font.pixelSize: 17 * root.unit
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

    Item {
        id: card
        objectName: "loginCard"
        anchors.centerIn: parent
        visible: root.mainScreen
        width: 402 * root.unit
        height: form.implicitHeight + 38 * root.unit
        readonly property real radius: 27 * root.unit

        Loader {
            anchors.fill: parent
            active: root.graphicsEffects && card.visible && wallpaper.status === Image.Ready
            sourceComponent: Item {
                ShaderEffectSource {
                    id: sampledWallpaper
                    visible: false
                    sourceItem: wallpaper
                    sourceRect: Qt.rect(card.x, card.y, card.width, card.height)
                }
                Rectangle {
                    id: blurMask
                    anchors.fill: parent
                    radius: card.radius
                    layer.enabled: true
                    visible: false
                }
                MultiEffect {
                    anchors.fill: parent
                    source: sampledWallpaper
                    autoPaddingEnabled: false
                    blurEnabled: true
                    blur: 0.9
                    blurMax: 48
                    maskEnabled: true
                    maskSource: blurMask
                }
            }
        }

        Rectangle {
            anchors.fill: parent
            radius: card.radius
            border.width: Math.max(1, root.unit * 1.5)
            border.color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.76)
            gradient: Gradient {
                GradientStop {
                    position: 0
                    color: Qt.rgba(root.surface.r, root.surface.g, root.surface.b, root.graphicsEffects ? 0.84 : 0.96)
                }
                GradientStop {
                    position: 1
                    color: Qt.rgba(0.028, 0.028, 0.035, root.graphicsEffects ? 0.88 : 0.98)
                }
            }
        }

        ColumnLayout {
            id: form
            anchors.top: parent.top
            anchors.topMargin: 18 * root.unit
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 34 * root.unit
            anchors.rightMargin: 34 * root.unit
            spacing: 10 * root.unit

            Glyph {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 43 * root.unit
                Layout.preferredHeight: 43 * root.unit
                color: Qt.lighter(root.accent, 1.5)
                path: "M12 2 L21 5 Q21 17 12 22 Q3 17 3 5 Z M7 15 L12 7 L17 15 M10 12 H14"
            }

            Rectangle {
                id: avatarFrame
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 88 * root.unit
                Layout.preferredHeight: 88 * root.unit
                radius: width / 2
                color: Qt.darker(root.surface, 1.25)
                border.width: Math.max(1, 2 * root.unit)
                border.color: Qt.lighter(root.accent, 1.25)

                Glyph {
                    anchors.centerIn: parent
                    width: 49 * root.unit
                    height: width
                    visible: avatar.status !== Image.Ready
                    path: "M8 7 A4 4 0 1 0 16 7 A4 4 0 1 0 8 7 M4 21 V18 Q4 13 12 13 Q20 13 20 18 V21 Z"
                }
                Image {
                    id: avatar
                    anchors.fill: parent
                    anchors.margins: Math.max(2, 4 * root.unit)
                    readonly property Item account: {
                        const revision = avatars.revision
                        return avatars.itemAt(accounts.currentIndex)
                    }
                    source: account && !manualUser.visible ? account.icon : ""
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
                Layout.preferredHeight: 34 * root.unit
                visible: !manualUser.visible
                model: userModel
                textRole: "realName"
                valueRole: "name"
                currentIndex: userModel && userModel.count > 0 ? Math.max(0, userModel.lastIndex) : -1
                displayText: currentText || currentValue || ""
                Accessible.name: "Usuário"
                background: Rectangle {
                    radius: 7 * root.unit
                    color: accounts.visualFocus ? Qt.rgba(1, 1, 1, 0.11) : "transparent"
                }
                rightPadding: 0
                leftPadding: 0
                contentItem: Text {
                    text: accounts.displayText
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    color: root.ink
                    font.pixelSize: 23 * root.unit
                    font.weight: Font.DemiBold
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
                Layout.preferredHeight: 39 * root.unit
                visible: userModel && (!userModel.containsAllUsers || userModel.count === 0)
                placeholderText: "Usuário"
                text: userModel ? userModel.lastUser : ""
                font.pixelSize: 21 * root.unit
                onAccepted: password.forceActiveFocus()
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 50 * root.unit
                radius: 10 * root.unit
                color: Qt.rgba(0, 0, 0, 0.56)
                border.width: Math.max(1, root.unit)
                border.color: password.activeFocus ? root.accent : "#737378"

                Glyph {
                    anchors.left: parent.left
                    anchors.leftMargin: 17 * root.unit
                    anchors.verticalCenter: parent.verticalCenter
                    width: 21 * root.unit
                    height: width
                    path: root.lock
                }
                TextField {
                    id: password
                    objectName: "loginPassword"
                    anchors.fill: parent
                    leftPadding: 49 * root.unit
                    rightPadding: 53 * root.unit
                    placeholderText: "Senha"
                    Accessible.name: "Senha"
                    echoMode: showPassword.checked ? TextInput.Normal : TextInput.Password
                    enabled: !root.authenticating
                    focus: true
                    font.pixelSize: 22 * root.unit
                    background: null
                    onAccepted: root.authenticate()
                }
                GlyphButton {
                    id: showPassword
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.rightMargin: 4 * root.unit
                    width: 42 * root.unit
                    height: 40 * root.unit
                    glyphSize: 22 * root.unit
                    text: checked ? "Ocultar senha" : "Mostrar senha"
                    symbol: checked ? root.eye + " M3 3 L21 21" : root.eye
                    checkable: true
                    enabled: !root.authenticating
                }
            }

            Text {
                id: message
                Layout.fillWidth: true
                visible: text.length > 0
                color: "#ffa9ab"
                font.pixelSize: 18 * root.unit
                wrapMode: Text.WordWrap
                Accessible.name: text
            }

            Button {
                id: submit
                Layout.fillWidth: true
                Layout.preferredHeight: 54 * root.unit
                text: "Entrar"
                enabled: root.canLogin
                hoverEnabled: true
                onClicked: root.authenticate()
                background: Rectangle {
                    radius: 10 * root.unit
                    color: Qt.darker(root.accent, submit.down ? 1.75 : submit.hovered ? 1.27 : 1.48)
                    opacity: submit.enabled ? 1 : 0.55
                    border.width: Math.max(1, submit.visualFocus ? 2 : 1)
                    border.color: Qt.lighter(root.accent, 1.18)
                }
                contentItem: Item {
                    Row {
                        anchors.centerIn: parent
                        spacing: 9 * root.unit
                        Glyph {
                            width: 23 * root.unit
                            height: width
                            anchors.verticalCenter: parent.verticalCenter
                            path: root.enter
                        }
                        Text {
                            text: submit.text
                            color: root.ink
                            font.pixelSize: 24 * root.unit
                            font.weight: Font.DemiBold
                        }
                    }
                }
            }

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: 29 * root.unit
                GlyphButton {
                    Layout.preferredWidth: 50 * root.unit
                    Layout.preferredHeight: 47 * root.unit
                    text: "Desligar"
                    symbol: "M12 2 V12 M7 5 A8.4 8.4 0 1 0 17 5"
                    enabled: sddm && sddm.canPowerOff
                    onClicked: sddm.powerOff()
                }
                GlyphButton {
                    Layout.preferredWidth: 50 * root.unit
                    Layout.preferredHeight: 47 * root.unit
                    text: "Reiniciar"
                    symbol: "M20 4 V10 H14 M20 10 A8 8 0 1 0 20 15"
                    enabled: sddm && sddm.canReboot
                    onClicked: sddm.reboot()
                }
                GlyphButton {
                    Layout.preferredWidth: 50 * root.unit
                    Layout.preferredHeight: 47 * root.unit
                    text: sddm && !sddm.canSuspend && sddm.canHibernate ? "Hibernar" : "Suspender"
                    symbol: "M15 3 A9 9 0 1 0 21 16 Q9 18 15 3 Z"
                    enabled: sddm && (sddm.canSuspend || sddm.canHibernate)
                    onClicked: sddm.canSuspend ? sddm.suspend() : sddm.hibernate()
                }
            }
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
