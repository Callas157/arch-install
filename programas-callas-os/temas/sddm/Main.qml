import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import QtQuick.Window

Item {
    id: root
    property color accent: config.accent || "#3daee9"
    property color surface: config.surface || "#1d242d"
    palette.window: root.surface
    palette.windowText: "#f5f5f5"
    palette.base: Qt.darker(root.surface, 1.15)
    palette.text: "#f5f5f5"
    palette.placeholderText: "#b8c3cf"
    palette.button: Qt.lighter(root.surface, 1.3)
    palette.buttonText: "#f5f5f5"
    palette.highlight: root.accent
    palette.highlightedText: "#141416"
    property string primaryOutput: config.primaryOutput || ""
    property bool mainScreen: {
        const outputs = Qt.application.screens
        if (outputs.length < 2)
            return true
        for (let i = 0; i < outputs.length; ++i)
            if (primaryOutput && outputs[i].name === primaryOutput)
                return Screen.name === primaryOutput
        return Screen.name === outputs[0].name
    }
    property bool authenticating: false
    property string loginName: manualUser.visible ? manualUser.text : accounts.currentValue || ""
    Repeater {
        id: avatars
        property int revision: 0
        model: userModel
        delegate: Item { required property string icon; visible: false }
        onItemAdded: revision += 1
        onItemRemoved: revision += 1
    }
    property date now: new Date()
    property var locale: Qt.locale("pt_BR")

    Rectangle {
        anchors.fill: parent
        color: root.surface
    }

    Image {
        anchors.fill: parent
        source: config.wallpaper || "file:///usr/local/share/callas-os/glass/login/background.png"
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
    }

    Timer {
        running: root.visible
        repeat: true
        interval: 1000
        onTriggered: root.now = new Date()
    }

    Column {
        anchors {
            right: parent.right
            top: parent.top
            margins: Math.min(parent.width, parent.height) * 0.045
        }
        visible: root.mainScreen
        Text {
            text: root.now.toLocaleTimeString(root.locale, "hh:mm")
            color: "white"
            font.pixelSize: 42
            horizontalAlignment: Text.AlignRight
            width: parent.width
        }
        Text {
            text: root.now.toLocaleDateString(root.locale, "dddd, d 'de' MMMM")
            color: "white"
            font.pixelSize: 16
        }
    }

    Rectangle {
        id: card
        anchors.centerIn: parent
        visible: root.mainScreen
        width: Math.min(440, root.width - 38)
        height: Math.min(form.implicitHeight + 44, root.height - 30)
        radius: 22
        border.color: root.accent
        border.width: 2
        color: Qt.rgba(root.surface.r, root.surface.g, root.surface.b, 0.92)

        Flickable {
            anchors.fill: parent
            anchors.margins: 22
            contentHeight: form.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            ColumnLayout {
                id: form
                width: card.width - 44
                spacing: 10

                Rectangle {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: 88
                    Layout.preferredHeight: 88
                    radius: width / 2
                    color: root.surface
                    border.width: 2
                    border.color: root.accent

                    Image {
                        id: avatar
                        anchors.fill: parent
                        anchors.margins: 4
                        readonly property Item account: {
                            const revision = avatars.revision;
                            return avatars.itemAt(accounts.currentIndex);
                        }
                        source: account && !manualUser.visible ? account.icon : ""
                        fillMode: Image.PreserveAspectCrop
                        layer.enabled: status === Image.Ready && GraphicsInfo.api !== GraphicsInfo.Software
                        layer.effect: MultiEffect {
                            maskEnabled: true
                            maskSource: avatarMask
                        }
                        Rectangle {
                            id: avatarMask
                            anchors.fill: parent
                            radius: width / 2
                            layer.enabled: true
                            visible: false
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: avatar.status !== Image.Ready
                        text: accounts.displayText.slice(0, 1).toUpperCase()
                        color: "white"
                        font.pixelSize: 32
                    }
                }

                ComboBox {
                    id: accounts
                    Layout.fillWidth: true
                    model: userModel
                    textRole: "realName"
                    valueRole: "name"
                    displayText: currentText || currentValue || ""
                    delegate: ItemDelegate {
                        required property int index
                        required property string realName
                        required property string name
                        text: realName || name
                        width: accounts.width
                        highlighted: accounts.highlightedIndex === index
                    }
                    currentIndex: userModel ? Math.max(0, userModel.lastIndex) : -1
                    Accessible.name: "Usuário"
                    visible: !manualUser.visible
                    onActivated: password.clear()
                }
                TextField {
                    id: manualUser
                    Layout.fillWidth: true
                    placeholderText: "Usuário"
                    visible: userModel && (!userModel.containsAllUsers || userModel.count === 0)
                    text: userModel ? userModel.lastUser : ""
                    onAccepted: password.forceActiveFocus()
                }

                RowLayout {
                    Layout.fillWidth: true

                    TextField {
                        id: password
                        Layout.fillWidth: true
                        placeholderText: "Senha"
                        echoMode: reveal.checked ? TextInput.Normal : TextInput.Password
                        enabled: !root.authenticating
                        focus: true
                        onAccepted: submit.clicked()
                    }
                    Button {
                        id: reveal
                        text: checked ? "Ocultar" : "Mostrar"
                        checkable: true
                        Accessible.name: checked ? "Ocultar senha" : "Mostrar senha"
                    }
                }

                Text {
                    id: message
                    Layout.fillWidth: true
                    color: "#ffa9ab"
                    wrapMode: Text.WordWrap
                    visible: text.length > 0
                    Accessible.name: text
                }

                Button {
                    id: submit
                    text: "Entrar"
                    Layout.fillWidth: true
                    enabled: !root.authenticating && root.loginName.length > 0 && sessions.currentIndex >= 0
                    background: Rectangle {
                        radius: 7
                        color: root.accent
                        opacity: submit.enabled ? 1 : 0.5
                    }
                    contentItem: Text {
                        text: submit.text
                        color: "#141416"
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    onClicked: {
                        if (!enabled)
                            return
                        root.authenticating = true
                        message.text = ""
                        sddm.login(root.loginName, password.text, sessions.currentIndex)
                    }
                }

                ComboBox {
                    id: sessions
                    Layout.fillWidth: true
                    model: sessionModel
                    textRole: "name"
                    currentIndex: sessionModel ? Math.max(0, sessionModel.lastIndex) : -1
                    Accessible.name: "Sessão"
                }

                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    Button { text: "Desligar"; enabled: sddm && sddm.canPowerOff; onClicked: sddm.powerOff() }
                    Button { text: "Reiniciar"; enabled: sddm && sddm.canReboot; onClicked: sddm.reboot() }
                    Button {
                        text: sddm && sddm.canSuspend ? "Suspender" : "Hibernar"
                        enabled: sddm && (sddm.canSuspend || sddm.canHibernate)
                        onClicked: sddm.canSuspend ? sddm.suspend() : sddm.hibernate()
                    }
                }
            }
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
