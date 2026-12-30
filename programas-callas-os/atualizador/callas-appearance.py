#!/usr/bin/python3
"""Glass Collection resources and per-session Plasma 6 application."""
import argparse
import ast
from configparser import ConfigParser, Error as ConfigError
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shlex
import stat
import subprocess
import tempfile
import time


THEMES = {
    'blue': ('Callas Blue', '#3daee9', '#1d242d', '#88caff'),
    'sunset': ('Sunset Glass', '#f59e0b', '#1c181c', '#ffbd63'),
    'violet': ('Violet Glass', '#a879f5', '#27232e', '#c5a5ff'),
    'emerald': ('Emerald Glass', '#10b981', '#172923', '#6ee7b7'),
    'crimson': ('Crimson Glass', '#ef4444', '#2c1d21', '#fca5a5'),
    'black': ('Black Glass', '#a8a8a8', '#000000', '#e2e2e2'),
}
# Floating panel and popup backgrounds, in that order.
PLASMA_SURFACES = {
    'blue': ('#243c52', '#1a2c40'),
    'sunset': ('#493128', '#31252a'),
    'violet': ('#3b2f51', '#29243a'),
    'emerald': ('#214238', '#192f2a'),
    'crimson': ('#47272f', '#342128'),
    'black': ('#2a2a2a', '#050505'),
}
# Panel, popup and Dolphin opacity. The preview in the Central draws with these same values.
DEFAULT_OPACITY = ('0.60', '0.80', '.52')
# Over a dark wallpaper, pure black looks solid at any opacity: Black has a lighter and thinner glass.
GLASS_OPACITY = {'black': ('0.45', '0.80', '.45')}
# Folder base, front and edge colours; the other themes use their accent.
FOLDER_COLORS = {'black': ('#262626', '#525252', '#9e9e9e')}
BLUE_DESKTOP = 'wallpapers/desktop/callas-wallpaper-14-mountains-moon.jpg'
BLUE_GREETER = 'login/background.png'
DARK_GREETER = 'wallpapers/desktop/callas-wallpaper-mountains-moon-dark.png'
LEGACY_BLACK_GREETER = 'login/callas-login-black.jpg'
SYSTEM_LOCK = Path('/usr/share/callas-os/lockscreen/background.jpg')
ASSETS = Path('/usr/local/share/callas-os/glass')
GREETER = Path('/usr/share/sddm/themes/callas-glass')
SDDM_CONFIG = Path('/etc/sddm.conf.d/90-callas-glass.conf')
SDDM_MAIN_CONFIG = Path('/etc/sddm.conf')
SDDM_SYSTEM_CONFIG = Path('/usr/lib/sddm/sddm.conf.d')
SDDM_MANAGED = b'# Gerenciado pelo Callas OS Glass\n[Theme]\nCurrent=callas-glass\n'
SDDM_LEGACY_BREEZE = b'# Tema gerenciado por Callas KDE\n[Theme]\nCurrent=breeze\n'
VISUAL_REVISION = 14
MENU_ICON = Path('/usr/share/icons/hicolor/scalable/apps/callas-kde-menu.png')
# The first one is the default. The Central offers them all, with the names in MENU_ICONS there.
MENU_ICON_FILES = {'callas': 'callas-kde-menu.png', 'graphite': 'callas-kde-menu-black.png',
                   'bazzite': 'bazzite-kde-menu.svg'}
LEGACY_MENU_ICON = Path('/usr/share/icons/hicolor/256x256/apps/callas-plasma-icon.png')
CENTRAL_ENTRY = 'io.github.Callas157.AtualizadorDoSistema.desktop'
LOCKER_UI = Path('/usr/share/plasma/shells/org.kde.plasma.desktop/contents/lockscreen/LockScreenUi.qml')
PHONE_CARD = Path('/etc/tmpfiles.d/callas-remoto.conf')
LOCKER_HOOK = Path('/etc/pacman.d/hooks/95-callas-lock-style.hook')
NATIVE_LOCK_CLOCK = """        Clock {
            id: clock
            property Item shadow: clockShadow
            visible: y > 0 && config.alwaysShowClock
            anchors.horizontalCenter: parent.horizontalCenter
            y: (mainBlock.userList.y + mainStack.y)/2 - height/2
            Layout.alignment: Qt.AlignBaseline
        }
"""
NATIVE_WALLPAPER_FADER = """        WallpaperFader {
            anchors.fill: parent
            state: lockScreenRoot.uiVisible ? "on" : "off"
            mainStack: mainStack
            footer: footer
            clock: clock
            alwaysShowClock: config.alwaysShowClock && !config.hideClockWhenIdle

            Component.onCompleted: source = wallpaper
        }
"""
GLASS_LOCK_VISIBILITY = """        Binding {
            target: mainStack
            property: "opacity"
            value: lockScreenRoot.uiVisible ? 1 : 0
        }

        Binding {
            target: footer
            property: "opacity"
            value: lockScreenRoot.uiVisible ? 1 : 0
        }
"""
# KDE asks for the password on the screen where the mouse is. Callas OS asks on the main one, chosen in the Central.
# The library is one for all the screens of the locker; without a connected choice, everything stays as in KDE.
LOCKER_MONITOR = LOCKER_UI.with_name('callas-principal.js')
LOCK_MONITOR_LIBRARY = """.pragma library
// Callas OS: main screen of the lock screen, chosen in the Central.
var output = "%s"
var screens = []
function connected(list) {
    for (let i = 0; output !== "" && i < list.length; ++i)
        if (list[i].name === output) return true
    return false
}
function wake() {
    for (const show of screens) {
        try { show() } catch (error) { }  // A screen that was unplugged.
    }
}
"""
LOCK_MONITOR_EDITS = (
    ('import org.kde.breeze.components\n',
     'import org.kde.breeze.components\nimport "callas-principal.js" as Callas\n'),
    ('        property bool seenPositionChange: false\n', """        property bool seenPositionChange: false
        // Callas OS: the password appears only on the main screen; the others wake it up.
        readonly property bool callasChosen: Callas.connected(Application.screens)
        readonly property bool callasOther: callasChosen && Screen.name !== Callas.output
        readonly property bool callasMain: callasChosen && !callasOther
        function callasShow() {
            if (!callasMain) return;
            if (uiVisible) fadeoutTimer.restart();
            else uiVisible = true;
            Window.window.requestActivate();
        }
"""),
    ("""        onUiVisibleChanged: {
            if (uiVisible) {
                Window.window.requestActivate();
""", """        onUiVisibleChanged: {
            if (uiVisible && callasOther) {
                uiVisible = false;
                Callas.wake();
                return;
            }
            if (uiVisible) {
                Window.window.requestActivate();
"""),
    ('        Component.onCompleted: launchAnimation.start();\n', """        Component.onCompleted: {
            launchAnimation.start();
            Callas.screens.push(callasShow);
        }
"""),
    ('                if(!active) {\n', '                if(!active && !lockScreenRoot.callasMain) {\n'),
    ('                lockScreenUiVisible: lockScreenRoot.uiVisible\n',
     '                lockScreenUiVisible: lockScreenRoot.uiVisible || lockScreenRoot.callasOther\n'),
)
GLASS_LOCK_STYLE = """        // Callas Horizonte: decoration only; the native MainBlock handles unlocking.
        CallasHorizonte {
            id: callasHorizonte
            anchors.fill: parent
            shown: lockScreenRoot.uiVisible
            own: mainStack.currentItem === mainBlock
            block: mainBlock
            session: sessionManagement
            account: users.count ? users.get(0) : null
            bottomRoom: footer.height
            showCard: clock.visible && lockScreenRoot.callasOther !== true  // one screen, as the password
        }

        Binding {
            target: mainStack
            property: "y"
            value: callasHorizonte.promptTop - mainStack.height / 2
        }

        Column {
            id: clock
            property Item shadow: clockShadow
            property date now: new Date()
            readonly property real unit: callasHorizonte.unit
            visible: config.alwaysShowClock && (lockScreenRoot.uiVisible || !config.hideClockWhenIdle)
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.topMargin: 34 * unit
            anchors.rightMargin: 64 * unit

            Timer {
                interval: 1000
                running: clock.visible
                repeat: true
                onTriggered: clock.now = new Date()
            }

            Text {
                anchors.right: parent.right
                text: Qt.formatTime(clock.now, Qt.locale(), Locale.ShortFormat)
                color: "#f5f5f5"
                font.family: callasHorizonte.face
                font.pixelSize: 92 * clock.unit
                font.weight: Font.Light
            }

            Text {
                anchors.right: parent.right
                text: clock.now.toLocaleDateString(Qt.locale("pt_BR"), "dddd, d 'de' MMMM")
                color: "#cfd5db"
                font.family: callasHorizonte.face
                font.pixelSize: 22 * clock.unit
                font.weight: Font.Medium
            }
        }
        // Callas Horizonte: end.
"""
# What earlier versions wrote in the same place.
OLD_LOCK_STYLE = re.compile(r'        // Callas Glass: decoration only.*?\n        Rectangle \{\n            id: callasUnlockCard\n'
                            r'.*?\n        \}\n|        // Callas Horizonte: decoration only.*?// Callas Horizonte: end\.\n', re.S)
LOCK_HORIZON = LOCKER_UI.with_name('CallasHorizonte.qml')
# The same drawing as temas/sddm/Main.qml. The password field and its button stay the ones from KDE, only dressed.
LOCK_HORIZON_QML = r"""import QtQuick
import QtCore
import QtQuick.Controls as QQC2
import QtQuick.Effects
import QtQuick.Layouts
import QtQuick.Shapes
import org.kde.kirigami as Kirigami

Item {
    id: root

    property bool shown: false
    property bool own: true
    property Item block
    property var session
    property var account
    property real bottomRoom: 0
    property bool showCard: false

    readonly property real unit: Math.min(width / 1920, height / 1080)
    // The light of the lake in the Callas OS wallpapers; the photo rises from it.
    readonly property real horizon: Math.min(
        height / 2 + 0.1965 * Math.max(height, width * 941 / 1671), height - 250 * unit)
    readonly property real promptTop: horizon + 108 * unit
    readonly property color accent: Kirigami.Theme.highlightColor
    readonly property color surface: Kirigami.Theme.backgroundColor
    readonly property color ink: "#f5f5f5"
    readonly property string face: montserrat.status === FontLoader.Ready ? montserrat.name : Kirigami.Theme.defaultFont.family
    readonly property bool graphicsEffects: GraphicsInfo.api !== GraphicsInfo.Software

    FontLoader { id: montserrat; source: "file:///usr/share/sddm/themes/callas-glass/montserrat.ttc" }

    function tint(strength) { return Qt.rgba(accent.r, accent.g, accent.b, strength) }

    // If a KDE update changes these pieces, they keep the look of KDE and still work.
    function dress() {
        const box = block ? block.mainPasswordBox : null
        if (!box) return
        try {
            box.background = fieldBackground.createObject(box)
            box.color = Qt.binding(() => root.ink)
            box.placeholderTextColor = "#bbbbc1"
            box.font.family = Qt.binding(() => root.face)
            box.font.weight = Font.Medium
            box.font.pointSize = Qt.binding(() => Math.max(1, 21 * root.unit * 0.75))
            // The eye follows the colours of the field.
            box.Kirigami.Theme.inherit = false
            box.Kirigami.Theme.textColor = "#f5f5f5"
            box.leftPadding = Qt.binding(() => 46 * root.unit)
            const row = box.parent, button = row.children[1], column = row.parent.parent
            row.spacing = 0
            column.Layout.maximumWidth = Qt.binding(() => 420 * root.unit)
            button.background = buttonBackground.createObject(button, { control: button })
            button.contentItem = buttonArrow.createObject(button)
        } catch (error) { console.warn("Callas Horizonte:", error) }
        // The photo, the name and these buttons are drawn here.
        try { block.userList.opacity = 0; block.actionItemsVisible = false } catch (error) { }
    }
    Component.onCompleted: dress()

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

    // Callas Cartão: what remoto/callas-remoto.py says about the phone. The same text in the login and in the lock screen.
    component CardWords: Text {
        textFormat: Text.PlainText
        color: root.ink
        font.family: root.face
        font.pixelSize: 16 * root.unit
        font.weight: Font.Medium
    }
    component CardFact: Column {
        property string title
        property string value
        spacing: 3 * root.unit
        CardWords { text: parent.title; color: "#b4b4b8"; font.pixelSize: 14 * root.unit }
        CardWords { text: parent.value; font.weight: Font.DemiBold }
    }

    component PhoneCard: Rectangle {
        id: card
        property var says: ({})
        readonly property bool alive: Math.abs(Date.now() / 1000 - Number(says.batida || 0)) < 30
        readonly property bool joined: says.estado === "conectado"
        readonly property bool found: joined || says.estado === "senha"
        readonly property color soft: "#b4b4b8"
        readonly property color ground: Qt.darker(root.surface, 2)  // of the theme: Black is black
        // Without a colour in the theme, the shield has none either.
        readonly property bool grey: root.accent.hsvSaturation < 0.1

        function age(since) {
            const minutes = Math.max(0, Math.floor((Date.now() / 1000 - since) / 60)), hours = Math.floor(minutes / 60)
            if (hours >= 24)
                return Math.floor(hours / 24) + (hours < 48 ? " dia" : " dias")
            return hours > 0 ? hours + " h " + minutes % 60 + " min" : minutes + " min"
        }
        function read() {
            const file = note.createObject(card), next = {}
            for (const key of ["batida", "estado", "nome", "internet", "ligado", "novidades"])
                next[key] = String(file.value(key, ""))
            file.destroy()
            says = next
        }

        width: 392 * root.unit
        height: lines.height + 34 * root.unit
        radius: 16 * root.unit
        color: Qt.rgba(ground.r, ground.g, ground.b, 0.83)
        border.width: Math.max(1, root.unit)
        border.color: "#22ffffff"
        opacity: alive ? 1 : 0

        Component {
            id: note
            Settings { category: "remoto"; location: "file:///run/callas-remoto/estado.ini" }
        }
        Timer {
            interval: 1000
            running: card.visible
            repeat: true
            triggeredOnStart: true
            onTriggered: card.read()
        }

        Column {
            id: lines
            x: 20 * root.unit
            y: 18 * root.unit
            width: parent.width - 2 * x

            Item {
                width: parent.width
                height: 44 * root.unit
                Shape {
                    id: shield
                    width: 64
                    height: 64
                    transform: Scale { xScale: root.unit / 2; yScale: root.unit / 2 }
                    ShapePath {
                        strokeColor: "transparent"
                        fillGradient: LinearGradient {
                            x1: 10; y1: 6; x2: 50; y2: 60
                            GradientStop { position: 0; color: card.grey ? "#ffffff" : "#7df0ff" }
                            GradientStop { position: 0.45; color: card.grey ? "#b4b4b8" : "#3f9dff" }
                            GradientStop { position: 1; color: card.grey ? "#6e6e73" : "#8a4dff" }
                        }
                        PathSvg { path: "M58 10 L32 2 L6 10 V31 C6 46 17 56.5 32 62 C43 58 51.7 51.3 55.7 42.5 L46.5 38.5 C43.8 44.5 39.2 48.9 32 52 C21.5 47.5 15.5 40.5 15.5 31 V17 L32 12 L48.5 17 V24 L58 20 Z" }
                    }
                    ShapePath { strokeColor: "transparent"; fillColor: card.grey ? "#ffffff" : "#d5fbff"; PathSvg { path: "M33 18.5 V31.5 H24 Z" } }
                    ShapePath { strokeColor: "transparent"; fillColor: card.grey ? "#c8c8cc" : "#62c9ff"; PathSvg { path: "M33 18.5 V31.5 H42 Z" } }
                    ShapePath { strokeColor: "transparent"; fillColor: card.grey ? "#97979c" : "#4b8dff"; PathSvg { path: "M33 44.5 V31.5 H24 Z" } }
                    ShapePath { strokeColor: "transparent"; fillColor: card.grey ? "#5f5f64" : "#7a45f0"; PathSvg { path: "M33 44.5 V31.5 H42 Z" } }
                }
                CardWords {
                    x: 44 * root.unit
                    height: 32 * root.unit
                    verticalAlignment: Text.AlignVCenter
                    text: "Central"
                    font.pixelSize: 20 * root.unit
                    font.weight: Font.DemiBold
                }
                CardWords {
                    anchors.right: parent.right
                    height: 32 * root.unit
                    verticalAlignment: Text.AlignVCenter
                    text: "ativa"
                    color: "#d3d3d6"
                }
            }

            Item {
                width: parent.width
                height: 42 * root.unit
                Glyph {
                    x: 4 * root.unit
                    anchors.verticalCenter: parent.verticalCenter
                    width: 24 * root.unit
                    height: width
                    color: card.found ? root.accent : "#a5a5aa"
                    path: "M8.9 2.5 H15.1 Q17.5 2.5 17.5 4.9 V19.1 Q17.5 21.5 15.1 21.5 H8.9 Q6.5 21.5 6.5 19.1 V4.9 Q6.5 2.5 8.9 2.5 Z M10.6 18.8 H13.4"
                }
                CardWords {
                    x: 44 * root.unit
                    width: parent.width - x - (card.found ? tag.width + 12 * root.unit : 0)
                    height: parent.height
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                    text: card.found ? card.says.nome : "Aguardando o celular"
                    color: card.found ? root.ink : card.soft
                    font.pixelSize: 18 * root.unit
                    font.weight: card.found ? Font.DemiBold : Font.Medium
                }
                CardWords {
                    id: tag
                    anchors.right: parent.right
                    height: parent.height
                    verticalAlignment: Text.AlignVCenter
                    visible: card.found
                    text: card.joined ? "conectado" : "falta a senha"
                    color: !card.joined ? "#f2b84b" : card.grey ? root.ink : root.accent
                }
            }

            Item { width: 1; height: 10 * root.unit }
            Rectangle { width: parent.width; height: Math.max(1, root.unit); color: "#1fffffff" }
            Item { width: 1; height: 12 * root.unit }

            Row {
                spacing: 44 * root.unit
                CardFact { title: "Internet"; value: card.says.internet === "1" ? "ok" : "sem sinal" }
                CardFact { title: "PC ligado"; value: card.age(Number(card.says.ligado || 0)) }
                CardFact {
                    readonly property string news: card.says.novidades || ""
                    visible: news !== ""
                    title: "Sistema"
                    value: news === "0" ? "em dia" : news === "1" ? "1 atualização" : news + " atualizações"
                }
            }
        }
    }
    // Callas Cartão: end.

    PhoneCard {
        x: 64 * root.unit
        y: 52 * root.unit
        visible: root.showCard
    }

    Component {
        id: fieldBackground
        Rectangle {
            id: field
            implicitHeight: 60 * root.unit
            radius: 12 * root.unit
            gradient: Gradient {
                GradientStop { position: 0; color: "transparent" }
                GradientStop { position: 1; color: "#73000000" }
            }
            Rectangle {
                anchors.left: parent.left
                anchors.bottom: parent.bottom
                // Under the button too, as one line.
                width: parent.width + parent.height
                height: Math.max(1, 2 * root.unit)
                color: root.accent
            }
            Glyph {
                anchors.left: parent.left
                anchors.leftMargin: 4 * root.unit
                anchors.verticalCenter: parent.verticalCenter
                width: 26 * root.unit
                height: width
                path: "M5 10 H19 V21 H5 Z M8 10 V7 A4 4 0 0 1 16 7 V10 M12 14 V17"
            }
        }
    }
    Component {
        id: buttonBackground
        Item {
            id: disc
            property Item control
            Rectangle {
                anchors.centerIn: parent
                width: 42 * root.unit
                height: width
                radius: width / 2
                color: !disc.control ? root.accent : disc.control.down ? Qt.darker(root.accent, 1.25)
                       : disc.control.hovered ? Qt.lighter(root.accent, 1.2) : root.accent
                border.width: disc.control && disc.control.visualFocus ? 2 : 0
                border.color: root.ink
            }
        }
    }
    Component {
        id: buttonArrow
        Item {
            Glyph {
                anchors.centerIn: parent
                width: 26 * root.unit
                height: width
                path: "M5 12 H19 M13 6 L19 12 L13 18"
                color: "#06121a"
            }
        }
    }

    component Beam: Rectangle {
        required property real strength
        anchors.centerIn: beams
        width: 1200 * root.unit
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: "transparent" }
            GradientStop { position: 0.35; color: root.tint(strength) }
            GradientStop { position: 0.5; color: Qt.lighter(root.tint(strength), 1.5) }
            GradientStop { position: 0.65; color: root.tint(strength) }
            GradientStop { position: 1; color: "transparent" }
        }
    }

    Item {
        anchors.fill: parent
        opacity: root.shown ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Kirigami.Units.longDuration } }

        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0.66; color: "transparent" }
                GradientStop { position: 0.86; color: "#b0000000" }
                GradientStop { position: 1; color: "#d8000000" }
            }
        }

        Item {
            id: beams
            anchors.horizontalCenter: parent.horizontalCenter
            y: root.horizon
            Beam { height: 22 * root.unit; strength: 0.07 }
            Beam { height: 10 * root.unit; strength: 0.14 }
            Beam { height: Math.max(1, 2 * root.unit); strength: 1 }
        }

        Item {
            anchors.horizontalCenter: parent.horizontalCenter
            y: root.horizon
            visible: root.own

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
                        GradientStop { position: 0.42; color: root.tint(0.24) }
                        GradientStop { position: 1; color: root.tint(0) }
                    }
                    PathRectangle { width: halo.width; height: halo.height }
                }
            }
            Rectangle {
                id: frame
                anchors.centerIn: parent
                width: 134 * root.unit
                height: width
                radius: width / 2
                color: Qt.darker(Kirigami.Theme.backgroundColor, 1.25)
                border.width: Math.max(2, 3 * root.unit)
                border.color: Qt.tint(root.accent, "#d9ffffff")
                Glyph {
                    anchors.centerIn: parent
                    width: 62 * root.unit
                    height: width
                    visible: photo.status !== Image.Ready
                    path: "M8 7 A4 4 0 1 0 16 7 A4 4 0 1 0 8 7 M4 21 V18 Q4 13 12 13 Q20 13 20 18 V21 Z"
                }
                Image {
                    id: photo
                    anchors.fill: parent
                    anchors.margins: Math.max(2, 3 * root.unit)
                    source: root.account ? root.account.icon : ""
                    mipmap: true
                    fillMode: Image.PreserveAspectCrop
                    visible: status === Image.Ready
                    layer.enabled: visible && root.graphicsEffects
                    layer.effect: MultiEffect { maskEnabled: true; maskSource: photoMask }
                    Rectangle {
                        id: photoMask
                        anchors.fill: parent
                        visible: false
                        layer.enabled: root.graphicsEffects
                        radius: width / 2
                    }
                }
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: frame.bottom
                anchors.topMargin: 14 * root.unit
                text: root.account ? root.account.realName : ""
                textFormat: Text.PlainText
                color: root.ink
                font.family: root.face
                font.pixelSize: 32 * root.unit
                font.weight: Font.DemiBold
                font.italic: true
            }
        }

        component PowerButton: QQC2.AbstractButton {
            id: control
            required property string symbol
            height: 48 * root.unit
            leftPadding: 14 * root.unit
            rightPadding: leftPadding
            hoverEnabled: true
            focusPolicy: Qt.TabFocus
            background: Rectangle {
                radius: 12 * root.unit
                color: control.down || control.hovered ? Qt.rgba(1, 1, 1, 0.14) : "transparent"
                border.width: control.visualFocus ? 1 : 0
                border.color: root.accent
            }
            contentItem: Row {
                spacing: 12 * root.unit
                Glyph {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 26 * root.unit
                    height: width
                    path: control.symbol
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: control.text
                    color: root.ink
                    font.family: root.face
                    font.pixelSize: 18 * root.unit
                    font.weight: Font.Medium
                }
            }
        }
        Row {
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.rightMargin: 50 * root.unit
            anchors.bottomMargin: Math.max(42 * root.unit, root.bottomRoom + 6)
            spacing: 12 * root.unit
            visible: root.own
            PowerButton {
                visible: root.session && root.session.canSwitchUser
                text: "Trocar usuário"
                symbol: "M5 8 A4 4 0 1 0 13 8 A4 4 0 1 0 5 8 M2 21 Q2 14 9 14 Q16 14 16 21 M16 4 A4 4 0 0 1 16 12 M19 15 Q22 17 22 21"
                onClicked: root.session.switchUser()
            }
            PowerButton {
                visible: root.session && (root.session.canSuspend || root.session.canHibernate)
                text: root.session && !root.session.canSuspend && root.session.canHibernate ? "Hibernar" : "Suspender"
                symbol: "M15 3 A9 9 0 1 0 21 16 Q9 18 15 3 Z"
                onClicked: root.session.canSuspend ? root.session.suspend() : root.session.hibernate()
            }
        }
    }
}
"""
ICON_NOTICE_DELAY = .3
DOLPHIN_LAUNCHER = Path('/usr/local/libexec/callas-dolphin')
DOLPHIN_STYLE = Path('/usr/local/lib/callas-os/qt6/plugins/styles/libcallas-dolphin-style.so')
# KWin only loads an effect built for its exact version, so each KWin update builds it again.
# A running KWin keeps the code of a name that it has already loaded: a change in the effect needs a new name here.
DOLPHIN_CORNERS = Path('/usr/lib/qt6/plugins/kwin/effects/plugins/callas-moldura-2.so')
OLD_DOLPHIN_CORNERS = [DOLPHIN_CORNERS.with_name(name) for name in ('callas-cantos.so', 'callas-moldura.so')]
DOLPHIN_CORNERS_SOURCE = Path('/usr/local/lib/callas-os/callas-dolphin-corners.cpp')
DOLPHIN_CORNERS_HOOK = Path('/etc/pacman.d/hooks/95-callas-dolphin-corners.hook')
CHANGE_ICONS = '/usr/lib/plasma-changeicons'
DOLPHIN_CLASS = r'(?i)^(?:org[.]kde[.])?dolphin(?: +(?:org[.]kde[.])?dolphin)?$'
LAYOUT_SCRIPT = """
const existing = panels();
const bottom = existing.filter(panel => panel.location === 'bottom');
const selected = bottom.length ? bottom : (existing.length === 1 ? existing : []);
if (!selected.length) throw new Error('Não encontrei um painel que possa ajustar.');
selected.forEach(panel => {
    panel.location = 'bottom';
    panel.height = 60;
    panel.opacity = 'translucent';
    panel.floating = true;
});
"""

# Plasma glues the dock to the edge while a window touches it, and the room it reserves is smaller than its own
# drawing. This invisible widget reserves the rest, so a maximized window never touches the dock.
DOCK_SPACER = 'org.callasos.dock-livre'
DOCK_SPACER_QML = """import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.layershell as LayerShell

PlasmoidItem {
    preferredRepresentation: fullRepresentation
    Plasmoid.status: PlasmaCore.Types.PassiveStatus
    fullRepresentation: Item {
        id: spot
        Layout.minimumWidth: 0; Layout.preferredWidth: 0; Layout.maximumWidth: 0
        // While the dock is being built this is still the first monitor, so wait for it to settle.
        readonly property string monitor: Screen.name
        onMonitorChanged: { reserve.active = false; settle.restart() }
        Timer { id: settle; interval: 500; running: true; onTriggered: reserve.active = true }
        Loader {
            id: reserve
            active: false
            sourceComponent: Window {
                readonly property var where: Qt.application.screens.find(s => s.name === spot.monitor) ?? null
                screen: where
                // LayerShell takes the monitor from the position, not from the screen above.
                x: where ? where.virtualX + 10 : 0
                y: where ? where.virtualY + 10 : 0
                visible: where !== null
                width: 1; height: 18
                color: "transparent"
                flags: Qt.FramelessWindowHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
                LayerShell.Window.scope: "callas-dock-livre"
                LayerShell.Window.layer: LayerShell.Window.LayerBottom
                LayerShell.Window.anchors: LayerShell.Window.AnchorBottom
                LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
                LayerShell.Window.exclusionZone: 18
            }
        }
    }
}
"""
DOCK_SPACER_SCRIPT = """
panels().filter(panel => panel.location === 'bottom' && panel.height === 60 && panel.floating
                && panel.hiding === 'none').forEach(panel => {
    if (!panel.widgets('org.callasos.dock-livre').length) panel.addWidget('org.callasos.dock-livre');
});
"""
LAYER_SHELL = ('/usr/lib/qt6/qml', '/usr/lib64/qt6/qml', '/usr/lib/x86_64-linux-gnu/qt6/qml',
               '/usr/lib/aarch64-linux-gnu/qt6/qml')

# The standalone Central keeps every resource in the user's own folders.
PORTABLE = Path(__file__).resolve().with_name('portable.json').is_file()
USER_DATA = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
if PORTABLE:
    APP = Path(__file__).resolve().parent
    ASSETS = APP / 'glass'
    SYSTEM_LOCK = ASSETS / 'wallpapers/lockscreen/background.jpg'
    MENU_ICON = USER_DATA / 'icons/hicolor/scalable/apps/callas-kde-menu.png'
    DOLPHIN_LAUNCHER = APP / 'callas-dolphin.py'
    CHANGE_ICONS = next((path for path in (
        '/usr/lib/plasma-changeicons', '/usr/libexec/plasma-changeicons',
        '/usr/lib64/libexec/plasma-changeicons', '/usr/lib/x86_64-linux-gnu/libexec/plasma-changeicons',
        '/usr/lib/aarch64-linux-gnu/libexec/plasma-changeicons') if Path(path).is_file()), None)
DOLPHIN_MARKER = '# Gerenciado pelo Callas OS Glass\n'
# Programs that show a file in its folder open Dolphin by this name, without going through its shortcut.
DOLPHIN_SERVICE = 'org.freedesktop.FileManager1'
KVANTUM_STYLES = ('/usr/lib/qt6/plugins', '/usr/lib64/qt6/plugins', '/usr/lib/x86_64-linux-gnu/qt6/plugins',
                  '/usr/lib/aarch64-linux-gnu/qt6/plugins')


def menu_icon_path(name):
    return MENU_ICON.with_name(MENU_ICON_FILES[name])


def source_wallpaper(theme, role):
    if role == 'desktop':
        return BLUE_DESKTOP if theme == 'blue' else f'wallpapers/desktop/callas-wallpaper-{theme}.jpg'
    if role == 'lock':
        return 'wallpapers/lockscreen/background.jpg'
    return DARK_GREETER


def wallpaper(assets, theme, role):
    return assets / source_wallpaper(theme, role)


def rgb(color):
    return tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))


def mix(left, right, ratio):
    return '#' + ''.join(f'{round(a * (1 - ratio) + b * ratio):02x}' for a, b in zip(rgb(left), rgb(right)))


def triple(color):
    return ','.join(map(str, rgb(color)))


def scheme(theme):
    name, accent, background, secondary = THEMES[theme]
    panel, menu = PLASMA_SURFACES[theme]
    header = mix(background, panel, .55)
    text = '#f5f5f5'
    dark = '#141416'
    groups = {
        'Window': (background, text),
        'View': (mix(background, '#000000', .20), text),
        'Button': (mix(background, '#ffffff', .08), text),
        'Tooltip': (mix(menu, '#ffffff', .08), text),
        'Complementary': (menu, text),
        'Header': (header, text),
        'Selection': (accent, dark),
    }
    result = f'[General]\nName={name}\nColorScheme=Callas-{theme}\nAccentColor={triple(accent)}\n'
    for group, (base, fg) in groups.items():
        selection = group == 'Selection'
        muted = mix(fg, base, .26)
        result += (
            f'\n[Colors:{group}]\nBackgroundNormal={triple(base)}\n'
            f'BackgroundAlternate={triple(mix(base, fg, .08))}\nForegroundNormal={triple(fg)}\n'
            f'ForegroundInactive={triple(muted)}\nForegroundLink={triple(dark if selection else secondary)}\n'
            f'ForegroundVisited={triple(dark if selection else secondary)}\nDecorationFocus={triple(accent)}\n'
            f'DecorationHover={triple(secondary)}\nForegroundNegative={triple(dark if selection else "#ffa9ab")}\n'
            f'ForegroundNeutral={triple(dark if selection else "#ffcd86")}\n'
            f'ForegroundPositive={triple(dark if selection else "#87dfaa")}\n'
        )
    result += (
        f'\n[WM]\nactiveBackground={triple(header)}\nactiveForeground={triple(text)}\n'
        f'inactiveBackground={triple(header)}\ninactiveForeground={triple(mix(text, header, .26))}\n'
    )
    return result


def atomic(path, data, mode=0o644):
    if path.is_file() and not path.is_symlink() and path.stat().st_mode & 0o777 == mode and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def refresh_lock_style(root=Path('/')):
    """Apply only to the supported stock Plasma layout, including after package upgrades."""
    path = root / LOCKER_UI.relative_to('/')
    if not path.is_file() or path.is_symlink():
        return False
    source = path.read_text(encoding='utf-8')
    horizon = root / LOCK_HORIZON.relative_to('/')
    mode = stat.S_IMODE(path.stat().st_mode)
    if GLASS_LOCK_VISIBILITY in source and (GLASS_LOCK_STYLE in source or len(OLD_LOCK_STYLE.findall(source)) == 1):
        # First the drawing: the page does not open without it.
        atomic(horizon, LOCK_HORIZON_QML.encode())
        if GLASS_LOCK_STYLE not in source:
            atomic(path, OLD_LOCK_STYLE.sub(lambda _: GLASS_LOCK_STYLE, source).encode(), mode)
        return True
    if (source.count(NATIVE_LOCK_CLOCK) != 1 or source.count(NATIVE_WALLPAPER_FADER) != 1
            or source.count('            id: mainStack\n') != 1):
        return False
    themed = source.replace(NATIVE_LOCK_CLOCK, GLASS_LOCK_STYLE, 1)
    themed = themed.replace(NATIVE_WALLPAPER_FADER, GLASS_LOCK_VISIBILITY, 1)
    atomic(horizon, LOCK_HORIZON_QML.encode())
    atomic(path, themed.encode(), mode)
    return True


def refresh_lock_monitor(output=None, root=Path('/')):
    """Password of the lock screen only on the main screen; without a name, the choice already made stays."""
    path, library = (root / item.relative_to('/') for item in (LOCKER_UI, LOCKER_MONITOR))
    if output and not re.fullmatch(r'[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)+', output):
        raise ValueError('Saída de vídeo inválida para a tela de bloqueio.')
    if not path.is_file() or path.is_symlink() or library.is_symlink():
        return False
    source = path.read_text(encoding='utf-8')
    if not all(new in source for _, new in LOCK_MONITOR_EDITS):
        if any(source.count(old) != 1 for old, _ in LOCK_MONITOR_EDITS):
            return False
        for old, new in LOCK_MONITOR_EDITS:
            source = source.replace(old, new, 1)
    if output is None:
        chosen = re.search(r'(?m)^var output = "([a-zA-Z0-9-]*)"$',
                           library.read_text(encoding='utf-8') if library.is_file() else '')
        output = chosen[1] if chosen else ''
    # First the library: the page does not open without it.
    atomic(library, (LOCK_MONITOR_LIBRARY % output).encode())
    atomic(path, source.encode(), stat.S_IMODE(path.stat().st_mode))
    return True


def retire_legacy_desktop_overrides(root):
    overrides = {
        'usr/share/plasma/shells/org.kde.plasma.desktop/contents/updates/callas-panel-translucent-v2.js':
            b'panels().forEach(function (panel) {\n    panel.opacity = "translucent";\n});\n',
        'etc/xdg/autostart/callas-limpar-atalhos-desktop.desktop': (
            '[Desktop Entry]\nType=Application\nName=Limpar atalhos automáticos da área de trabalho\n'
            'Exec=/usr/local/libexec/callas-limpar-atalhos-desktop\n'
            'OnlyShowIn=KDE;\nNoDisplay=true\nStartupNotify=false\n').encode(),
    }
    for relative, original in overrides.items():
        path = root / relative
        if path.is_file() and not path.is_symlink() and path.read_bytes() == original:
            path.unlink(missing_ok=True)


def provision(stage, root=Path('/'), *, clean=False):
    """Install resources from the existing immutable release stage."""
    mask = os.umask(0o022)
    try:
        provision_resources(stage, root)
        refresh_lock_style(root)
        refresh_lock_monitor(root=root)
        # Where the service of the phone leaves what the card shows: the login screen cannot read the folder of the person.
        rule = root / PHONE_CARD.relative_to('/')
        atomic(rule, b'# Callas OS: cartao da Central no login e no bloqueio.\nd /run/callas-remoto 1775 root wheel -\n')
        if root == Path('/') and Path('/run/systemd/system').is_dir():
            subprocess.run(['/usr/bin/systemd-tmpfiles', '--create', str(rule)], check=False)
        hook = f"""[Trigger]
Operation = Install
Operation = Upgrade
Type = Path
Target = {LOCKER_UI.relative_to('/')}

[Action]
Description = Atualizando a aparência do bloqueio Glass...
When = PostTransaction
Exec = /usr/local/libexec/callas-appearance refresh-lock-style
"""
        atomic(root / LOCKER_HOOK.relative_to('/'), hook.encode())
        if clean:
            selection = root / SDDM_CONFIG.relative_to('/')
            if not selection.exists() and not selection.is_symlink():
                atomic(selection, SDDM_MANAGED)
        else:
            retire_legacy_desktop_overrides(root)
        finish_revision(root / ASSETS.relative_to('/'))
    finally:
        os.umask(mask)


def finish_revision(resources):
    """The last step: a Central that opens in the middle of an update still sees the old number and waits."""
    atomic(resources / 'revision', str(VISUAL_REVISION).encode())


def revision_ready():
    try:
        return (ASSETS / 'revision').read_text(encoding='utf-8').strip() == str(VISUAL_REVISION)
    except (OSError, UnicodeError):
        return False


def provision_resources(stage, root):
    resources = root / ASSETS.relative_to('/')
    for icon in (*map(menu_icon_path, MENU_ICON_FILES), LEGACY_MENU_ICON):
        atomic(root / icon.relative_to('/'), (stage / icon.name).read_bytes())
    art = runpy.run_path(str(stage / 'glass-art.py'))
    search = art['stock_search_field'](root)
    backgrounds = {source_wallpaper(theme, role) for theme in THEMES
                   for role in ('desktop', 'login', 'lock')}
    backgrounds.update((BLUE_GREETER, LEGACY_BLACK_GREETER))
    for name in sorted(backgrounds):
        atomic(resources / name, (stage / Path(name).name).read_bytes())
    provision_themes(stage, root / 'usr/local/share', art, search)
    # Keep the other default path used by earlier installations in sync.
    default_lock = resources / source_wallpaper('blue', 'lock')
    atomic(root / SYSTEM_LOCK.relative_to('/'), default_lock.read_bytes())
    write_catalog(resources)
    provision_dolphin(stage, root)
    greeter = root / GREETER.relative_to('/')
    for name in ('Main.qml', 'metadata.desktop', 'montserrat.ttc'):
        atomic(greeter / name, (stage / name).read_bytes())
    name, accent, base, _ = THEMES['blue']
    original = (ASSETS / DARK_GREETER).as_uri()
    atomic(greeter / 'theme.conf', f'[General]\naccent={accent}\nsurface={base}\nwallpaper={original}\n'.encode())
    # Replace older Callas OS defaults in both supported SDDM themes.
    glass_legacy = [ASSETS / BLUE_GREETER, ASSETS / LEGACY_BLACK_GREETER]
    glass_legacy.extend(ASSETS / 'callas-glass' / f'greeter-{theme}.jpg'
                        for theme in THEMES if theme != 'blue')
    migrate_greeter_wallpaper(greeter / 'theme.conf.user', 'wallpaper', glass_legacy, original)
    breeze_legacy = [Path('/usr/share/callas-os/login/background.png')]
    migrate_greeter_wallpaper(greeter.with_name('breeze') / 'theme.conf.user', 'background',
                              breeze_legacy, str(ASSETS / DARK_GREETER))

    entry = b'''[Desktop Entry]
Name=Callas OS Glass
Type=Application
OnlyShowIn=KDE;
Exec=/usr/local/libexec/callas-appearance startup
NoDisplay=true
'''
    atomic(root / 'etc/xdg/autostart/callas-appearance.desktop', entry)


def dock_spacer_ready():
    """Without the package or KDE's LayerShell, the widget would only show an error in the dock."""
    share = USER_DATA if PORTABLE else Path('/usr/local/share')
    return (share / 'plasma/plasmoids' / DOCK_SPACER / 'metadata.json').is_file() and any(
        Path(folder, 'org/kde/layershell/qmldir').is_file() for folder in LAYER_SHELL)


def provision_themes(stage, share, art, search):
    spacer = share / 'plasma/plasmoids' / DOCK_SPACER
    atomic(spacer / 'contents/ui/main.qml', DOCK_SPACER_QML.encode())
    atomic(spacer / 'metadata.json', json.dumps({
        'KPackageStructure': 'Plasma/Applet', 'NoDisplay': True, 'X-Plasma-API-Minimum-Version': '6.0',
        'KPlugin': {'Id': DOCK_SPACER, 'Name': 'Dock livre (Central Callas OS)', 'License': 'GPL-2.0-or-later',
                    'Version': '1.0', 'Category': 'Utilities'}}).encode())
    for theme in THEMES:
        identifier = f'Callas-{theme}'
        atomic(share / 'color-schemes' / f'{identifier}.colors', scheme(theme).encode())
        style = share / 'plasma/desktoptheme' / identifier
        metadata = {'KPlugin': {'Id': identifier, 'Name': THEMES[theme][0], 'Version': f'1.{VISUAL_REVISION}',  # Plasma drops its cached frames.
                                 'License': 'GPL-2.0-or-later', 'EnabledByDefault': True},
                    'X-Plasma-API': '5.0'}
        atomic(style / 'metadata.json', json.dumps(metadata).encode())
        atomic(style / 'plasmarc', b'[Settings]\nFallbackTheme=breeze-dark\n')
        atomic(style / 'colors', scheme(theme).encode())
        panel, menu = PLASMA_SURFACES[theme]
        art['install'](stage, share, theme, THEMES[theme], panel=panel, menu=menu, write=atomic, search=search,
                       opacity=GLASS_OPACITY.get(theme, DEFAULT_OPACITY)[:2], folders=FOLDER_COLORS.get(theme))
        package_id = f'org.callasos.glass.{theme}'
        package = share / 'plasma/look-and-feel' / package_id
        metadata['KPackageStructure'] = 'Plasma/LookAndFeel'
        metadata['KPlugin']['Id'] = package_id
        metadata.pop('X-Plasma-API', None)
        atomic(package / 'metadata.json', json.dumps(metadata).encode())
        defaults = (
            f'[kdeglobals][General]\nColorScheme={identifier}\n'
            f'\n[kdeglobals][Icons]\nTheme={identifier}\n'
            f'\n[plasmarc][Theme]\nname={identifier}\n'
        )
        atomic(package / 'contents/defaults', defaults.encode())


def write_catalog(resources):
    catalog = [
        {'id': theme, 'name': name, 'desktop': str(wallpaper(ASSETS, theme, 'desktop')),
         'login': str(wallpaper(ASSETS, theme, 'login')),
         'accent': accent, 'background': background, 'highlight': highlight,
         'surface': mix(background, accent, .04),
         'opacity': GLASS_OPACITY.get(theme, DEFAULT_OPACITY)[2],
         'panel_opacity': GLASS_OPACITY.get(theme, DEFAULT_OPACITY)[0],
         'panel': PLASMA_SURFACES[theme][0], 'menu': PLASMA_SURFACES[theme][1]}
        for theme, (name, accent, background, highlight) in THEMES.items()
    ]
    atomic(resources / 'catalog.json', json.dumps(catalog, ensure_ascii=False).encode())


def provision_portable(stage):
    """Install the same collection for one user, without touching the system."""
    art = runpy.run_path(str(stage / 'glass-art.py'))
    for name in MENU_ICON_FILES.values():
        atomic(MENU_ICON.with_name(name), (stage / name).read_bytes())
    backgrounds = {source_wallpaper(theme, role) for theme in THEMES for role in ('desktop', 'login', 'lock')}
    for name in sorted(backgrounds):
        atomic(ASSETS / name, (stage / Path(name).name).read_bytes())
    provision_themes(stage, USER_DATA, art, art['stock_search_field'](Path('/')))
    write_catalog(ASSETS)
    finish_revision(ASSETS)


def migrate_greeter_wallpaper(path, key, legacy_paths, replacement):
    if path.is_symlink() or not path.is_file():
        return
    old_values = (value for old in legacy_paths for value in (str(old), old.as_uri()))
    values = b'|'.join(re.escape(value.encode()) for value in old_values)
    line = rb'(?m)^([ \t]*' + key.encode() + rb'[ \t]*=[ \t]*)(?:' + values + rb')(?=[ \t]*\r?$)'
    original = path.read_bytes()
    migrated = re.sub(line, lambda match: match[1] + replacement.encode(), original)
    if migrated != original:
        atomic(path, migrated, stat.S_IMODE(path.stat().st_mode))


def build_dolphin_style(source, target):
    moc = '/usr/lib/qt6/moc'
    compiler = '/usr/bin/g++'
    pkg_config = '/usr/bin/pkg-config'
    if not all(Path(tool).is_file() for tool in (moc, compiler, pkg_config)):
        print('Dolphin: estilo Glass indisponível sem as ferramentas de compilação do Qt 6.', flush=True)
        return
    try:
        with tempfile.TemporaryDirectory(prefix='callas-dolphin-') as scratch:
            build = Path(scratch)
            cpp = build / source.name
            cpp.write_bytes(source.read_bytes())
            cpp.with_suffix('.json').write_text('{"Keys":["callas-glass"]}', encoding='utf-8')
            cflags = shlex.split(subprocess.check_output(
                [pkg_config, '--cflags', 'Qt6Widgets'], text=True, timeout=8))
            libraries = shlex.split(subprocess.check_output(
                [pkg_config, '--libs', 'Qt6Widgets'], text=True, timeout=8))
            command([moc, *cflags, str(cpp), '-o', str(cpp.with_suffix('.moc'))])
            output = build / target.name
            command([compiler, '-std=c++17', '-shared', '-fPIC', '-O2', *cflags,
                     str(cpp), '-o', str(output), *libraries])
            atomic(target, output.read_bytes())
    except (OSError, subprocess.SubprocessError) as error:
        detail = getattr(error, 'stderr', None) or str(error)
        print(f'Dolphin: não foi possível instalar o estilo Glass ({detail.strip()}).', flush=True)


def build_dolphin_corners(source, target):
    """The KWin effect that rounds Dolphin. Without it, Dolphin keeps the corners of Breeze."""
    moc, compiler, pkg_config = '/usr/lib/qt6/moc', '/usr/bin/g++', '/usr/bin/pkg-config'
    headers = Path('/usr/include/kwin/effect/effecthandler.h')
    if not all(Path(needed).is_file() for needed in (moc, compiler, pkg_config, headers, source)):
        print('Dolphin: cantos arredondados indisponíveis sem as ferramentas de compilação do KWin.', flush=True)
        return
    modules = ('Qt6Widgets', 'Qt6DBus', 'Qt6Quick', 'epoxy', 'xcb', 'libdrm', 'wayland-server')
    try:
        with tempfile.TemporaryDirectory(prefix='callas-dolphin-') as scratch:
            build = Path(scratch)
            cpp = build / 'callas-dolphin-corners.cpp'
            cpp.write_bytes(source.read_bytes())
            cpp.with_suffix('.json').write_text(json.dumps({'KPlugin': {
                'Name': 'Cantos do Dolphin (Central Callas OS)', 'Category': 'Appearance',
                'License': 'GPL-2.0-or-later', 'EnabledByDefault': True}}), encoding='utf-8')
            cflags = ['-I/usr/include/kwin', '-I/usr/include/KDecoration3',
                      *(f'-I{folder}' for folder in sorted(Path('/usr/include/KF6').iterdir()) if folder.is_dir()),
                      *shlex.split(subprocess.check_output([pkg_config, '--cflags', *modules], text=True, timeout=8))]
            libraries = shlex.split(subprocess.check_output([pkg_config, '--libs', 'Qt6Widgets'], text=True, timeout=8))
            command([moc, *cflags, str(cpp), '-o', str(cpp.with_suffix('.moc'))])
            output = build / target.name
            command([compiler, '-std=c++23', '-shared', '-fPIC', '-O2', *cflags, str(cpp), '-o', str(output),
                     '-lkwin', '-lkdecorations3', '-lKF6CoreAddons', '-lKF6ConfigCore', '-lKF6ColorScheme',
                     '-lKF6GuiAddons', *libraries])
            # A new file, never the one that KWin may have open.
            atomic(target, output.read_bytes(), 0o755)
            for old in OLD_DOLPHIN_CORNERS:
                target.with_name(old.name).unlink(missing_ok=True)
    except (OSError, subprocess.SubprocessError) as error:
        detail = getattr(error, 'stderr', None) or str(error)
        print(f'Dolphin: não foi possível instalar os cantos arredondados ({detail.strip()[-400:]}).', flush=True)


def dolphin_service(path, *, glass=True):
    """Folders opened by other programs get the same glass."""
    if path.is_symlink() or (path.is_file() and not path.read_text(encoding='utf-8').startswith(DOLPHIN_MARKER)):
        return
    if glass:
        # Without SystemdService, which would start the plain Dolphin.
        atomic(path, (f'{DOLPHIN_MARKER}[D-BUS Service]\nName={DOLPHIN_SERVICE}\n'
                      f'Exec="{DOLPHIN_LAUNCHER}" --daemon\n').encode())
    else:
        path.unlink(missing_ok=True)


def provision_dolphin(stage, root):
    source = root / 'usr/share/applications/org.kde.dolphin.desktop'
    if not source.is_file():
        return
    launcher = str(DOLPHIN_LAUNCHER)
    atomic(root / DOLPHIN_LAUNCHER.relative_to('/'), (stage / 'callas-dolphin.py').read_bytes(), 0o755)
    entry = root / 'usr/local/share/applications/org.kde.dolphin.desktop'
    marker = '# Gerenciado pelo Callas OS Glass\n'
    if entry.is_symlink() or (entry.is_file() and not entry.read_text(encoding='utf-8').startswith(marker)):
        return
    text = source.read_text(encoding='utf-8')
    text, changed = re.subn(r'(?m)^Exec=(?:/usr/bin/)?dolphin(?=\s|$)', f'Exec={launcher}', text)
    if changed:
        text = re.sub(r'(?mi)^DBusActivatable=true$', 'DBusActivatable=false', text)
        build_dolphin_style(stage / 'callas-dolphin-style.cpp', root / DOLPHIN_STYLE.relative_to('/'))
        corners = root / DOLPHIN_CORNERS_SOURCE.relative_to('/')
        # A Central older than this file does not bring it.
        if (stage / 'callas-dolphin-corners.cpp').is_file():
            atomic(corners, (stage / 'callas-dolphin-corners.cpp').read_bytes())
        build_dolphin_corners(corners, root / DOLPHIN_CORNERS.relative_to('/'))
        atomic(root / DOLPHIN_CORNERS_HOOK.relative_to('/'), b'''[Trigger]
Operation = Install
Operation = Upgrade
Type = Package
Target = kwin

[Action]
Description = Refazendo os cantos arredondados do Dolphin...
When = PostTransaction
Exec = /usr/local/libexec/callas-appearance refresh-dolphin-corners
''')
        atomic(entry, (marker + text).encode())
        dolphin_service(root / f'usr/local/share/dbus-1/services/{DOLPHIN_SERVICE}.service')


def sddm_theme_configuration(candidate=None, *, omit=()):
    def fragments(directory):
        if not directory.is_dir():
            return set()
        return {path for path in directory.iterdir() if not path.name.startswith('.') and path.is_file()}

    local = fragments(SDDM_CONFIG.parent)
    if candidate is not None:
        local.add(candidate)
    settings = {}
    # SDDM reads the vendor directory, administrator fragments and then /etc/sddm.conf.
    for path in [*sorted(fragments(SDDM_SYSTEM_CONFIG)), *sorted(local), SDDM_MAIN_CONFIG]:
        if path in omit:
            continue
        if path == candidate:
            lines = SDDM_MANAGED.decode().splitlines()
        elif path.is_file():
            lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
        else:
            continue
        section = ''
        for line in lines:
            line = line.partition('#')[0].strip()
            key, separator, value = line.partition('=')
            if not separator and line.startswith('[') and line.endswith(']'):
                section = line[1:-1]
            if separator and section == 'Theme' and key.strip() in ('Current', 'ThemeDir'):
                settings[key.strip()] = (value.strip(), path)
    return settings


def sddm(theme, *, set_wallpaper=False, keep_palette=False, activate=False, deactivate=False, primary_output=None):
    if os.geteuid() != 0:
        raise ValueError('O greeter é compartilhado e requer autorização administrativa.')
    legacy_selection = SDDM_CONFIG.with_name('99-callas-kde-breeze.conf')
    after_legacy = SDDM_CONFIG.with_name('99-callas-os-glass.conf')
    managed = (SDDM_CONFIG, after_legacy)
    for path in managed:
        if path.is_symlink() or (path.exists() and (not path.is_file() or path.read_bytes() != SDDM_MANAGED)):
            raise ValueError(f'A configuração do login em {path} foi modificada fora do Callas OS.')
    if deactivate:
        selected, source = sddm_theme_configuration(omit=managed).get('Current', ('', None))
        if selected == 'callas-glass':
            raise ValueError(f'O SDDM ainda seleciona Glass em {source}. Escolha outro tema na configuração do SDDM.')
        for path in managed:
            path.unlink(missing_ok=True)
        return
    if not (GREETER / 'Main.qml').is_file():
        raise ValueError('O tema Callas OS Glass do SDDM não está instalado.')
    login_manager = subprocess.run(['/usr/bin/systemctl', 'is-active', '--quiet', 'plasmalogin.service'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    if login_manager.returncode == 0:
        raise ValueError('Plasma Login Manager está ativo. Configure a tela de login nas Configurações do Sistema.')

    settings = sddm_theme_configuration()
    selected, source = settings.get('Current', ('', None))
    pending_selection = None
    if selected != 'callas-glass' and (activate or any(path.is_file() for path in managed)):
        pending_selection = SDDM_CONFIG
        settings = sddm_theme_configuration(pending_selection)
        selected, source = settings.get('Current', ('', None))
        if (source == legacy_selection and not legacy_selection.is_symlink()
                and legacy_selection.read_bytes() == SDDM_LEGACY_BREEZE):
            pending_selection = after_legacy
            settings = sddm_theme_configuration(pending_selection)
            selected, source = settings.get('Current', ('', None))
    if selected != 'callas-glass':
        if source is not None:
            raise ValueError(f'O tema definido em {source} tem prioridade. Selecione Glass na configuração do SDDM.')
        raise ValueError('Ative o tema compartilhado no SDDM antes de sincronizar sua paleta.')
    directory, source = settings.get('ThemeDir', (str(GREETER.parent), None))
    if Path(directory) != GREETER.parent:
        raise ValueError(f'O diretório de temas do SDDM em {source} é {directory}. '
                         f'Para selecionar Glass, use {GREETER.parent}.')

    config = ConfigParser(interpolation=None)
    config.optionxform = str
    destination = GREETER / 'theme.conf.user'
    config.read(destination, encoding='utf-8')
    if not config.has_section('General'):
        config.add_section('General')
    general = config['General']
    _, accent, base, _ = THEMES[theme]
    if not keep_palette:
        general.update(accent=accent, surface=base)
    if set_wallpaper:
        general['wallpaper'] = wallpaper(ASSETS, theme, 'login').as_uri()
    if primary_output is not None:
        if primary_output and not re.fullmatch(r'[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)+', primary_output):
            raise ValueError('Saída de vídeo inválida para a tela de login.')
        general['primaryOutput'] = primary_output
    from io import StringIO
    output = StringIO()
    config.write(output, space_around_delimiters=False)
    atomic(destination, output.getvalue().encode())
    if pending_selection is not None:
        atomic(pending_selection, SDDM_MANAGED)


def command(argv):
    result = subprocess.run(argv, check=True, timeout=25, text=True, capture_output=True)
    if 'org.kde.PlasmaShell.evaluateScript' in argv and 'CALLAS_APPLIED' not in result.stdout:
        raise ValueError('O Plasma não confirmou a aplicação: ' + result.stdout.strip())
    return result.stdout


def plasma(script):
    return ['gdbus', 'call', '--session', '--dest', 'org.kde.plasmashell',
            '--object-path', '/PlasmaShell', '--method', 'org.kde.PlasmaShell.evaluateScript',
            script + '\nprint("CALLAS_APPLIED");']


def desktop_script(image):
    return """
const containers = desktops();
if (!containers.length) throw new Error('Não encontrei áreas de trabalho.');
containers.forEach(desktop => {
    desktop.wallpaperPlugin = 'org.kde.image';
    desktop.currentConfigGroup = ['Wallpaper', 'org.kde.image', 'General'];
    desktop.writeConfig('Image', %s);
    desktop.reloadConfig();
});
""" % json.dumps(image.as_uri())


def menu_icon_migration_script():
    legacy = ['callas-plasma-icon', str(LEGACY_MENU_ICON), 'start-here-kde', 'start-here-kde-symbolic']
    legacy += [f'/usr/local/share/icons/Callas-{theme}/scalable/apps/{LEGACY_MENU_ICON.name}' for theme in THEMES]
    return """
const currentPanels = panels();
if (!currentPanels.length) throw new Error('Não encontrei painéis do Plasma.');
const legacyIcons = %s;
currentPanels.forEach(panel => panel.widgets('org.kde.plasma.kickoff').forEach(menu => {
    menu.currentConfigGroup = ['General'];
    if (legacyIcons.includes(String(menu.readConfig('icon', 'start-here-kde-symbolic')))) {
        menu.writeConfig('icon', %s);
        menu.reloadConfig();
    }
}));
""" % (json.dumps(legacy), json.dumps(str(MENU_ICON)))


SNAPSHOT_SCRIPT = """
print('CALLAS_SNAPSHOT:' + JSON.stringify({
    panels: panels().map(panel => ({id: panel.id, location: panel.location, height: panel.height,
        opacity: panel.opacity, floating: panel.floating,
        hiding: panel.hiding, spacer: panel.widgets('org.callasos.dock-livre').length > 0,
        menus: panel.widgets('org.kde.plasma.kickoff').map(menu => {
            menu.currentConfigGroup = ['General'];
            return {id: menu.id, icon: String(menu.readConfig('icon', 'start-here-kde-symbolic'))};
        })})),
    desktops: desktops().map(desktop => {
        desktop.currentConfigGroup = ['Wallpaper', 'org.kde.image', 'General'];
        return {id: desktop.id, plugin: desktop.wallpaperPlugin, image: String(desktop.readConfig('Image', ''))};
    })
}));
"""
MENU_SCRIPT = """
panels().forEach(panel => panel.widgets('org.kde.plasma.kickoff').forEach(menu => {
    menu.currentConfigGroup = ['General'];
    menu.writeConfig('icon', %s);
    menu.reloadConfig();
}));
"""
RESTORE_SCRIPT = """
const saved = %s;
const centralIcons = %s;
panels().forEach(panel => {
    const old = saved.panels.find(item => item.id === panel.id);
    if (!old) return;
    // Only an option of the Central that changed the panel records its shape.
    if ('height' in old) {
        panel.location = old.location;
        panel.height = old.height;
        panel.opacity = old.opacity;
        panel.floating = old.floating;
        if (!old.spacer) panel.widgets('org.callasos.dock-livre').forEach(widget => widget.remove());
    }
    panel.widgets('org.kde.plasma.kickoff').forEach(menu => {
        const icon = old.menus.find(item => item.id === menu.id);
        if (!icon) return;
        menu.currentConfigGroup = ['General'];
        // An icon chosen by hand after the theme stays.
        if (!centralIcons.includes(String(menu.readConfig('icon', '')))) return;
        menu.writeConfig('icon', icon.icon);
        menu.reloadConfig();
    });
});
desktops().forEach(desktop => {
    const old = saved.desktops.find(item => item.id === desktop.id);
    if (!old) return;
    desktop.currentConfigGroup = ['Wallpaper', 'org.kde.image', 'General'];
    desktop.writeConfig('Image', old.image);
    desktop.wallpaperPlugin = old.plugin;
    desktop.reloadConfig();
});
"""


def plasma_reply(output):
    """Decode the string tuple printed by gdbus."""
    try:
        text = ast.literal_eval(output.strip())[0]
        # Plasma joins consecutive print() calls without a line break.
        reply, _ = json.JSONDecoder().raw_decode(text.split('CALLAS_SNAPSHOT:', 1)[1])
        if not reply['desktops']:
            raise ValueError('nenhuma área de trabalho')
        return reply
    except (ValueError, SyntaxError, LookupError, TypeError) as error:
        raise ValueError('O Plasma não informou a aparência atual; nada foi alterado.') from error


def kvantum_available():
    return (Path('/usr/share/Kvantum/KvArcDark/KvArcDark.kvconfig').is_file()
            and any(Path(folder, 'styles/libkvantum.so').is_file() for folder in KVANTUM_STYLES))


class Session:
    def __init__(self, config, state, assets=ASSETS, *, data=None, run=command):
        self.config = config
        self.directory = state
        self.assets = assets
        self.data = data
        self.run = run

    @property
    def state_file(self):
        return self.directory / 'settings.json'

    def read(self):
        try:
            return json.loads(self.state_file.read_bytes())
        except FileNotFoundError:
            return {}

    def write(self, state):
        atomic(self.state_file, json.dumps(state, ensure_ascii=False).encode() + b'\n', 0o600)

    @contextmanager
    def lock(self):
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (self.directory / 'lock').open('a') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    def set_rotation(self, enabled, wallpaper_enabled, *, boot_id=None):
        with self.lock():
            state = self.read()
            if enabled and not state.get('rotation') and boot_id:
                state['skip_boot'] = boot_id
            state.pop('error', None)
            state.update(rotation=enabled, rotate_wallpaper=wallpaper_enabled)
            self.write(state)

    def apply(self, theme, *, colors=False, layout=False, desktop=False, menu_icon=None, boot_id=None):
        with self.lock():
            state = self.read()
            if colors and boot_id:
                state['skip_boot'] = boot_id
            self.forget_options(state, layout=layout, desktop=desktop, menu_icon=menu_icon)
            self._apply(theme, state, colors=colors, layout=layout, desktop=desktop)
            if menu_icon:
                self.run(plasma(MENU_SCRIPT % json.dumps(str(menu_icon_path(menu_icon)))))

    def forget_options(self, state, **changed):
        """A theme that changes the same things replaces what the options could undo."""
        before = {part: value for part, value in state.pop('options_before', {}).items() if not changed.get(part)}
        if before:
            state['options_before'] = before

    def glass_entry(self):
        entry = self.data / 'applications/org.kde.dolphin.desktop'
        return entry.is_file() and entry.read_text(encoding='utf-8').startswith(DOLPHIN_MARKER)

    def apply_options(self, theme, *, layout=False, desktop=False, menu_icon=None, lock=False, dolphin=None):
        """Change only these options, keeping the theme, and record how to undo it."""
        if theme not in THEMES:
            raise ValueError('Tema fora da Glass Collection.')
        with self.lock():
            state = self.read()
            if PORTABLE:
                self.record_original(state)
            before = {}
            # What is already in place is skipped, so applying twice does not lose the way back.
            if layout or desktop or menu_icon:
                current = plasma_reply(self.run(plasma(SNAPSHOT_SCRIPT)))
                panels = current['panels']
                shaped = [panel for panel in panels if panel['location'] == 'bottom'] or panels
                loose = dock_spacer_ready()
                if layout and not (shaped and all(
                        (panel['location'], panel['height'], panel['opacity'], panel['floating'])
                        == ('bottom', 60, 'translucent', True) and (panel.get('spacer') or not loose or panel.get('hiding') != 'none')
                        for panel in shaped)):
                    before['layout'] = [{key: panel.get(key) for key in ('id', 'location', 'height', 'opacity', 'floating',
                                                                         'spacer')}
                                        for panel in panels]
                image = wallpaper(self.assets, theme, 'desktop').as_uri()
                if desktop and any((item['plugin'], item['image']) != ('org.kde.image', image)
                                   for item in current['desktops']):
                    before['desktop'] = current['desktops']
                if menu_icon and any(menu['icon'] != str(menu_icon_path(menu_icon))
                                     for panel in panels for menu in panel['menus']):
                    before['menu_icon'] = [{'id': panel['id'], 'menus': panel['menus']} for panel in panels]
            if lock:
                saved = self.lock_state()
                if saved != {'plugin': 'org.kde.image', 'image': SYSTEM_LOCK.as_uri()}:
                    before['lock'] = saved
            if dolphin is not None:
                glass = state.get('dolphin_glass')
                glass = self.glass_entry() if glass is None else glass
                if glass != dolphin:
                    before['dolphin'] = glass
            if not before:
                return
            state['options_before'] = before
            self._apply(theme, state, layout='layout' in before, desktop='desktop' in before)
            self.write(state)
            if 'menu_icon' in before:
                self.run(plasma(MENU_SCRIPT % json.dumps(str(menu_icon_path(menu_icon)))))
            if 'lock' in before:
                self.write_lock('org.kde.image', SYSTEM_LOCK.as_uri())
            if 'dolphin' in before:
                self.switch_glass(state, dolphin)

    def switch_glass(self, state, glass):
        state['dolphin_glass'] = glass
        self.portable_dolphin(glass=glass)
        self.run(['kbuildsycoca6', '--noincremental'])
        self.write(state)

    def restore_options(self):
        with self.lock():
            state = self.read()
            before = state.get('options_before')
            if not before:
                raise ValueError('Não há alteração destas opções para reverter.')
            panels = {}
            for panel in before.get('layout', []) + before.get('menu_icon', []):
                panels.setdefault(panel['id'], {'menus': []}).update(panel)
            if panels or 'desktop' in before:
                saved = {'panels': list(panels.values()), 'desktops': before.get('desktop', [])}
                self.run(plasma(RESTORE_SCRIPT % (json.dumps(saved), json.dumps(
                    [str(menu_icon_path(name)) for name in MENU_ICON_FILES]))))
            if 'lock' in before:
                self.write_lock(before['lock']['plugin'], before['lock']['image'])
            if 'dolphin' in before:
                self.switch_glass(state, before['dolphin'])
            del state['options_before']
            self.write(state)

    def migrate_lock_wallpaper(self):
        with self.lock():
            state = self.read()
            if state.get('lock_wallpaper_migrated'):
                return
            path = self.config / 'kscreenlockerrc'
            if not path.is_symlink():
                group = ['--file', str(path), '--group', 'Greeter']
                plugin = self.run(['kreadconfig6', *group, '--key', 'WallpaperPlugin',
                                   '--default', 'org.kde.image']).rstrip('\n')
                if plugin == 'org.kde.image':
                    image_key = [*group, '--group', 'Wallpaper', '--group', plugin,
                                 '--group', 'General', '--key', 'Image']
                    current = self.run(['kreadconfig6', *image_key]).rstrip('\n')
                    old_files = [ASSETS / BLUE_GREETER, ASSETS / 'lockscreen/background.jpg',
                                 ASSETS / source_wallpaper('black', 'lock')]
                    old_files.extend(ASSETS / 'callas-glass' / f'greeter-{theme}.jpg'
                                     for theme in THEMES if theme != 'blue')
                    if not current or any(current in (str(old), old.as_uri()) for old in old_files):
                        self.run(['kwriteconfig6', *image_key, SYSTEM_LOCK.as_uri()])
                        try:
                            self.run(['gdbus', 'call', '--session', '--dest', 'org.kde.screensaver',
                                      '--object-path', '/ScreenSaver', '--method', 'org.kde.screensaver.configure'])
                        except (OSError, subprocess.SubprocessError):
                            pass  # The locker also reads the setting on the next login.
            self.write({**state, 'lock_wallpaper_migrated': True})

    def migrate_menu_icon(self):
        with self.lock():
            state = self.read()
            if not state.get('menu_icon_migrated'):
                self.run(plasma(menu_icon_migration_script()))
                self.write({**state, 'menu_icon_migrated': True})

    def migrate_central_icon(self):
        entry = self.data / 'applications' / CENTRAL_ENTRY
        if not entry.is_file() or entry.is_symlink():
            return
        text = entry.read_text(encoding='utf-8')
        current = re.search(r'(?m)^Icon=(.+)$', text)
        if not current:
            return
        if re.fullmatch(r'/usr/local/share/icons/(?:hicolor|Callas-[a-z]+)/scalable/apps/callas-update\.svg',
                        current[1]):
            updated = text[:current.start()] + 'Icon=callas-update' + text[current.end():]
            atomic(entry, updated.encode(), stat.S_IMODE(entry.stat().st_mode))

    def key(self, file, group, name, default=''):
        return self.run(['kreadconfig6', '--file', file, '--group', group, '--key', name,
                         '--default', default]).rstrip('\n')

    def lock_key(self, *groups):
        base = ['--file', 'kscreenlockerrc', '--group', 'Greeter']
        for group in groups:
            base += ['--group', group]
        return base

    def lock_state(self):
        plugin = self.run(['kreadconfig6', *self.lock_key(), '--key', 'WallpaperPlugin',
                           '--default', 'org.kde.image']).rstrip('\n')
        image = self.run(['kreadconfig6', *self.lock_key('Wallpaper', 'org.kde.image', 'General'),
                          '--key', 'Image']).rstrip('\n')
        return {'plugin': plugin, 'image': image}

    def snapshot(self):
        """Record what the first Callas theme replaces, so the user can go back."""
        return {'scheme': self.key('kdeglobals', 'General', 'ColorScheme', 'BreezeDark'),
                'accent': self.key('kdeglobals', 'General', 'AccentColor'),
                'icons': self.key('kdeglobals', 'Icons', 'Theme', 'breeze-dark'),
                'style': self.key('plasmarc', 'Theme', 'name', 'default'),
                'lock': self.lock_state(),
                'plasma': plasma_reply(self.run(plasma(SNAPSHOT_SCRIPT)))}

    def write_lock(self, plugin, image):
        target = self.lock_key('Wallpaper', 'org.kde.image', 'General')
        self.run(['kwriteconfig6', *target, '--key', 'Image', *([image] if image else ['--delete'])])
        self.run(['kwriteconfig6', *self.lock_key(), '--key', 'WallpaperPlugin', plugin])
        try:
            self.run(['gdbus', 'call', '--session', '--dest', 'org.kde.screensaver',
                      '--object-path', '/ScreenSaver', '--method', 'org.kde.screensaver.configure'])
        except (OSError, subprocess.SubprocessError):
            pass  # The locker also reads the setting on the next login.

    def record_original(self, state):
        if 'original' not in state:
            original = self.snapshot()
            if original['scheme'].startswith('Callas-'):
                original.update(scheme='BreezeDark', icons='breeze-dark', style='default')
            state['original'] = original
            self.write(state)

    def apply_portable(self, theme, *, colors=False, layout=False, desktop=False, lock=False, dolphin=None,
                       menu_icon=None, boot_id=None):
        with self.lock():
            state = self.read()
            self.record_original(state)
            self.forget_options(state, layout=layout, desktop=desktop, menu_icon=menu_icon, lock=lock,
                                dolphin=dolphin is not None)
            if colors and boot_id:
                state['skip_boot'] = boot_id
            if dolphin is not None:
                state['dolphin_glass'] = dolphin
                self.write(state)
            if colors:
                self.portable_dolphin(glass=state.get('dolphin_glass', kvantum_available()))
            self._apply(theme, state, colors=colors, layout=layout, desktop=desktop)
            if menu_icon:
                self.run(plasma(MENU_SCRIPT % json.dumps(str(menu_icon_path(menu_icon)))))
            if lock:
                self.write_lock('org.kde.image', SYSTEM_LOCK.as_uri())

    def restore_portable(self):
        with self.lock():
            state = self.read()
            original = state.get('original')
            if not original:
                raise ValueError('Nenhuma aparência anterior foi registrada neste perfil.')
            if CHANGE_ICONS:
                self.run([CHANGE_ICONS, original['icons']])
            self.run(['plasma-apply-colorscheme', original['scheme']])
            if original['accent']:
                self.run(['kwriteconfig6', '--file', 'kdeglobals', '--group', 'General',
                          '--key', 'AccentColor', original['accent']])
            self.run(['plasma-apply-desktoptheme', original['style']])
            self.run(plasma(RESTORE_SCRIPT % (json.dumps(original['plasma']),
                                               json.dumps([str(menu_icon_path(name)) for name in MENU_ICON_FILES]))))
            self.write_lock(original['lock']['plugin'], original['lock']['image'])
            self.portable_dolphin(glass=False)
            decoration = self.config / 'breezerc'
            if decoration.is_file() and not decoration.is_symlink():
                text = decoration.read_text(encoding='utf-8')
                trimmed = re.sub(r'\n*\[Windeco Exception \d+\]\nEnabled=true\nExceptionType=0\nExceptionPattern='
                                 + re.escape(DOLPHIN_CLASS) + r'\nMask=16\nBorderSize=0\nHideTitleBar=false\n\Z',
                                 '\n', text).lstrip('\n')
                if trimmed != text:
                    atomic(decoration, trimmed.encode(), stat.S_IMODE(decoration.stat().st_mode))
            self.run(['kbuildsycoca6', '--noincremental'])
            self.autostart(False)
            for name in ('original', 'active', 'rotation', 'rotate_wallpaper', 'planned_boot', 'planned_theme', 'error',
                         'dolphin_glass', 'options_before'):
                state.pop(name, None)
            self.write(state)

    def autostart(self, enabled):
        path = self.config / 'autostart/callas-appearance.desktop'
        if enabled:
            atomic(path, ('[Desktop Entry]\nName=Callas OS Glass\nType=Application\nOnlyShowIn=KDE;\n'
                          f'Exec="{Path(__file__).resolve()}" startup\nNoDisplay=true\n').encode())
        else:
            path.unlink(missing_ok=True)

    def portable_dolphin(self, *, glass):
        """Open Dolphin through the glass launcher, which stays plain until Kvantum is ready."""
        entry = self.data / 'applications/org.kde.dolphin.desktop'
        if entry.is_symlink() or (entry.is_file()
                                  and not entry.read_text(encoding='utf-8').startswith(DOLPHIN_MARKER)):
            return
        source = Path('/usr/share/applications/org.kde.dolphin.desktop')
        service = self.data / f'dbus-1/services/{DOLPHIN_SERVICE}.service'
        if not glass or not source.is_file():
            entry.unlink(missing_ok=True)
            dolphin_service(service, glass=False)
            return
        text, changed = re.subn(r'(?m)^Exec=(?:/usr/bin/)?dolphin(?=\s|$)', lambda _: f'Exec="{DOLPHIN_LAUNCHER}"',
                                source.read_text(encoding='utf-8'))
        if changed:
            text = re.sub(r'(?mi)^DBusActivatable=true$', 'DBusActivatable=false', text)
            atomic(entry, (DOLPHIN_MARKER + text).encode())
            dolphin_service(service)

    def refresh_titlebar_icons(self):
        """Tell KWin the new icon theme first, then make it drop the icons already drawn."""
        try:
            self.run(['gdbus', 'emit', '--session', '--object-path', '/KGlobalSettings',
                      '--signal', 'org.kde.KGlobalSettings.notifyChange', '5', '0'])
            time.sleep(ICON_NOTICE_DELAY)
            # The first group updates the theme name; the others redraw with it.
            for group in range(6):
                self.run(['gdbus', 'emit', '--session', '--object-path', '/KIconLoader',
                          '--signal', 'org.kde.KIconLoader.iconChanged', str(group)])
        except (OSError, subprocess.SubprocessError) as error:
            print(f'O ícone da janela muda no próximo login ({error}).', flush=True)

    def round_dolphin(self, path):
        if path.is_symlink():
            return
        text = path.read_text(encoding='utf-8') if path.is_file() else ''
        if f'ExceptionPattern={DOLPHIN_CLASS}' in text.splitlines():
            return
        groups = sorted(int(index) for index in re.findall(r'(?m)^\[Windeco Exception (\d+)\]$', text))
        if groups != list(range(len(groups))):
            return
        # Native Breeze exception keeps the titlebar and lets KWin clip the bottom corners.
        rule = (f'[Windeco Exception {len(groups)}]\nEnabled=true\nExceptionType=0\n'
                f'ExceptionPattern={DOLPHIN_CLASS}\nMask=16\nBorderSize=0\nHideTitleBar=false\n')
        mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
        atomic(path, (text.rstrip('\n') + '\n\n' + rule if text else rule).encode(), mode)
        try:
            self.run(['gdbus', 'emit', '--session', '--object-path', '/KWin',
                      '--signal', 'org.kde.KWin.reloadConfig'])
        except (OSError, subprocess.SubprocessError):
            print('O Breeze carregará a moldura do Dolphin no próximo login.', flush=True)

    def _apply(self, theme, state, *, colors=False, layout=False, desktop=False):
        if theme not in THEMES:
            raise ValueError('Tema fora da Glass Collection.')
        if not (colors or layout or desktop):
            return
        files = set()
        decoration = self.config / 'breezerc'
        if colors:
            files.update(('kdeglobals', 'plasmarc'))
            if not decoration.is_symlink():
                files.add(decoration.name)
        if layout or desktop:
            files.add('plasma-org.kde.plasma.desktop-appletsrc')
        if layout:
            files.add('plasmashellrc')
        paths = [self.config / name for name in sorted(files)]
        if colors and self.data is not None:
            entry = self.data / 'applications' / CENTRAL_ENTRY
            if entry.is_file() and not entry.is_symlink():
                paths.append(entry)
        backup = {}
        for path in paths:
            if path.is_symlink():
                raise ValueError(f'Configuração do KDE com link simbólico: {path}')
            backup[path] = (path.read_bytes(), stat.S_IMODE(path.stat().st_mode)) if path.exists() else None
        if desktop and not wallpaper(self.assets, theme, 'desktop').is_file():
            raise ValueError('Wallpaper do tema indisponível: desktop.')
        try:
            if colors:
                identifier = f'Callas-{theme}'
                config = ConfigParser(interpolation=None, strict=False)
                try:
                    config.read(self.config / 'kdeglobals', encoding='utf-8')
                    current = config.get('General', 'ColorScheme', fallback='')
                    icons = config.get('Icons', 'Theme', fallback='')
                except (OSError, ConfigError, UnicodeError):
                    current = icons = ''
                if current == identifier:
                    # Plasma skips opening the updated scheme when its existing ID matches.
                    self.run(['kwriteconfig6', '--file', 'kdeglobals', '--group', 'General',
                              '--key', 'ColorScheme', ''])
                # Dolphin re-renders cached folder pixmaps on a palette change. Its
                # icon loader must already point at the new theme when that happens.
                if CHANGE_ICONS:
                    if icons.startswith('Callas-'):
                        # The dock and KWin keep cached icons between two themes of the collection.
                        self.run([CHANGE_ICONS, 'breeze-dark'])
                    self.run([CHANGE_ICONS, identifier])
                self.run(['plasma-apply-colorscheme', identifier])
                self.run(['plasma-apply-desktoptheme', identifier])
            if layout or desktop:
                script = LAYOUT_SCRIPT if layout else ''
                if layout and dock_spacer_ready():
                    script += DOCK_SPACER_SCRIPT
                if desktop:
                    script += desktop_script(wallpaper(self.assets, theme, 'desktop'))
                self.run(plasma(script))
            if colors and self.data is not None:
                self.migrate_central_icon()
                # Plasma's task models refresh both open windows and launchers on a KSycoca rebuild.
                self.run(['kbuildsycoca6', '--noincremental'])
            if colors:
                self.round_dolphin(decoration)
                self.refresh_titlebar_icons()
            state.pop('error', None)
            if colors:
                state.update(active=theme, migrated=True, visual_revision=VISUAL_REVISION)
                state.pop('offer_migration', None)
            self.write(state)
        except Exception:
            for path, stored in backup.items():
                if stored:
                    atomic(path, *stored)
                else:
                    path.unlink(missing_ok=True)
            raise
        if colors and DOLPHIN_LAUNCHER.is_file():
            try:
                self.run([str(DOLPHIN_LAUNCHER), '--refresh-glass'])
            except (OSError, subprocess.SubprocessError) as error:
                detail = getattr(error, 'stderr', None) or str(error)
                print(detail.strip(), flush=True)

    def load_corners(self):
        """KWin only looks for new effects at login, so the Central loads this one in the session that is open."""
        if PORTABLE or not DOLPHIN_CORNERS.is_file():
            return
        settings = ConfigParser(interpolation=None, strict=False)
        try:
            settings.read(self.config / 'kwinrc', encoding='utf-8')
        except (OSError, ConfigError, UnicodeError):
            return
        if any(settings.get('Plugins', f'{effect.stem}Enabled', fallback='true').lower() == 'false'
               for effect in (DOLPHIN_CORNERS, *OLD_DOLPHIN_CORNERS)):
            return  # Turned off by hand in KDE.

        def effects(method, effect=DOLPHIN_CORNERS):
            return self.run(['gdbus', 'call', '--session', '--dest', 'org.kde.KWin', '--object-path', '/Effects',
                             '--method', f'org.kde.kwin.Effects.{method}', effect.stem])
        if 'true' in effects('isEffectLoaded'):
            return
        # The one from an earlier version would dispute the same window.
        for old in OLD_DOLPHIN_CORNERS:
            effects('unloadEffect', old)
        if 'true' not in effects('loadEffect'):
            print('Dolphin: o KWin não carregou os cantos arredondados.', flush=True)

    def refresh(self):
        """Show the drawings of a new version without waiting for the next login."""
        with self.lock():
            state = self.read()
            config = ConfigParser(interpolation=None, strict=False)
            try:
                config.read(self.config / 'plasmarc', encoding='utf-8')
                current = config.get('Theme', 'name', fallback='')
            except (OSError, ConfigError, UnicodeError):
                current = ''
            if current.removeprefix('Callas-') not in THEMES or not revision_ready():
                return
            self.load_corners()
            if state.get('glass_revision', 0) >= VISUAL_REVISION:
                return
            # Plasma only reads the drawings again when the theme changes.
            self.run(['plasma-apply-desktoptheme', 'breeze-dark'])
            try:
                time.sleep(1)
            finally:
                self.run(['plasma-apply-desktoptheme', current])
            # In another distribution, only the dock that the Central has already changed.
            if (not PORTABLE or state.get('original')) and dock_spacer_ready():
                self.run(plasma(DOCK_SPACER_SCRIPT))
            if PORTABLE and state.get('dolphin_glass'):
                self.portable_dolphin(glass=True)
            if DOLPHIN_LAUNCHER.is_file():
                self.run([str(DOLPHIN_LAUNCHER), '--refresh-glass'])
            self.write({**state, 'glass_revision': VISUAL_REVISION})

    def rotate(self, boot_id):
        with self.lock():
            state = self.read()
            if (not state.get('rotation') or state.get('success_boot') == boot_id
                    or state.get('skip_boot') == boot_id):
                return
            config = ConfigParser(interpolation=None, strict=False)
            try:
                config.read(self.config / 'kdeglobals', encoding='utf-8')
                current = config.get('General', 'ColorScheme', fallback='').removeprefix('Callas-')
            except (OSError, ConfigError, UnicodeError):
                current = ''
            last = current if current in THEMES else state.get('active', 'blue')
            selected = state.get('planned_theme') if state.get('planned_boot') == boot_id else None
            if selected not in THEMES:
                selected = secrets.choice([theme for theme in THEMES if theme != last])
            state.update(planned_boot=boot_id, planned_theme=selected)
            self.forget_options(state, desktop=state.get('rotate_wallpaper'))
            self.write(state)
            try:
                self._apply(selected, {**state, 'success_boot': boot_id},
                            colors=True, desktop=bool(state.get('rotate_wallpaper')))
            except Exception as error:
                state['error'] = (getattr(error, 'stderr', None) or str(error)).strip()
                self.write(state)
                raise

    def stock_profile(self):
        user = ConfigParser(interpolation=None, strict=False)
        standard = ConfigParser(interpolation=None, strict=False)
        plasma_style = ConfigParser(interpolation=None, strict=False)
        try:
            user.read(self.config / 'kdeglobals', encoding='utf-8')
            standard.read('/usr/share/color-schemes/BreezeDark.colors', encoding='utf-8')
            plasma_style.read(self.config / 'plasmarc', encoding='utf-8')
        except (OSError, ConfigError, UnicodeError):
            return False
        if (user.get('General', 'ColorScheme', fallback='') != 'BreezeDark'
                or user.get('KDE', 'LookAndFeelPackage', fallback='') != 'org.kde.breezedark.desktop'
                or user.get('General', 'AccentColor', fallback='')
                or user.get('Icons', 'Theme', fallback='breeze') not in ('breeze', 'breeze-dark')
                or plasma_style.get('Theme', 'name', fallback='default') not in ('default', 'breeze', 'breeze-dark')):
            return False
        for group in user.sections():
            if group.startswith('Colors:') or group == 'WM':
                if not standard.has_section(group) or any(
                        standard.get(group, key, fallback=None) != value for key, value in user.items(group)):
                    return False
        return True

    def startup(self, boot_id):
        with self.lock():
            state = self.read()
            if not state.get('migrated'):
                if state.get('clean'):
                    self._apply('blue', {**state, 'clean': False}, colors=True, layout=True)
                elif self.stock_profile():
                    self._apply('blue', state, colors=True)
                else:
                    self.write({**state, 'migrated': True, 'offer_migration': True})
            elif state.get('visual_revision', 0) < VISUAL_REVISION:
                current = ConfigParser(interpolation=None, strict=False)
                try:
                    current.read(self.config / 'kdeglobals', encoding='utf-8')
                    identifier = current.get('General', 'ColorScheme', fallback='')
                    icons = current.get('Icons', 'Theme', fallback='breeze')
                except (OSError, ConfigError, UnicodeError):
                    identifier, icons = '', ''
                selected = identifier.removeprefix('Callas-')
                if (identifier.startswith('Callas-') and selected in THEMES
                        and (icons in ('breeze', 'breeze-dark') or icons.startswith('Callas-'))):
                    self._apply(selected, state, colors=True)
                else:
                    self.write({**state, 'visual_revision': VISUAL_REVISION})
        self.rotate(boot_id)

    def startup_when_ready(self, boot_id):
        for delay in (0, 2, 4, 8, 12):
            if delay:
                time.sleep(delay)
            try:
                self.run(plasma(''))
                if PORTABLE:
                    # Another distribution's look is never migrated automatically.
                    self.rotate(boot_id)
                    return
                self.migrate_lock_wallpaper()
                self.startup(boot_id)
                self.migrate_menu_icon()
                return
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                last_error = error
        with self.lock():
            state = self.read()
            if (state.get('rotation') and state.get('success_boot') != boot_id
                    and state.get('skip_boot') != boot_id):
                state['error'] = (getattr(last_error, 'stderr', None) or str(last_error)).strip()
                self.write(state)
        raise last_error


def portable_main(args):
    if os.geteuid() == 0:
        raise ValueError('Use a conta da sessão gráfica para alterar a aparência.')
    if args.command == 'provision':
        provision_portable(args.stage)
        return
    config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    state = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'callas-appearance'
    session = Session(config, state, assets=ASSETS, data=USER_DATA)
    boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    if args.command == 'apply':
        session.apply_portable(args.theme, colors=args.colors, layout=args.layout, desktop=args.desktop,
                               lock=args.lock, dolphin={'on': True, 'off': False}.get(args.dolphin),
                               menu_icon=args.menu_icon, boot_id=boot_id)
    elif args.command == 'options':
        session.apply_options(args.theme, layout=args.layout, desktop=args.desktop, menu_icon=args.menu_icon,
                              lock=args.lock, dolphin={'on': True, 'off': False}.get(args.dolphin))
    elif args.command == 'restore-options':
        session.restore_options()
    elif args.command == 'rotation':
        session.set_rotation(args.enabled == 'on', args.wallpaper == 'on', boot_id=boot_id)
        session.autostart(args.enabled == 'on')
    elif args.command == 'startup':
        session.startup_when_ready(boot_id)
    elif args.command == 'refresh':
        session.refresh()
    elif args.command == 'restore':
        session.restore_portable()
    elif args.command == 'status':
        print(json.dumps({**session.read(), 'kvantum': kvantum_available()}, ensure_ascii=False))
    else:
        raise ValueError('Esta função depende do Callas OS instalado.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    apply = commands.add_parser('apply')
    apply.add_argument('theme', choices=THEMES)
    for option in ('colors', 'layout', 'desktop'):
        apply.add_argument(f'--{option}', action='store_true')
    # Without a name it means the Callas icon, as the older Central asks for it.
    apply.add_argument('--menu-icon', nargs='?', const='callas', choices=MENU_ICON_FILES)
    # A Central antiga pode continuar aberta durante a instalação desta versão.
    apply.add_argument('--lock', action='store_true', help=argparse.SUPPRESS)
    apply.add_argument('--dolphin', choices=('on', 'off'), help=argparse.SUPPRESS)
    options = commands.add_parser('options', help='Mudar só estas opções, sem trocar o tema.')
    options.add_argument('theme', choices=THEMES)
    for option in ('layout', 'desktop', 'lock'):
        options.add_argument(f'--{option}', action='store_true')
    options.add_argument('--menu-icon', choices=MENU_ICON_FILES)
    options.add_argument('--dolphin', choices=('on', 'off'))
    provision_parser = commands.add_parser('provision')
    provision_parser.add_argument('stage', type=Path)
    provision_parser.add_argument('--clean', action='store_true')
    rotation = commands.add_parser('rotation')
    rotation.add_argument('enabled', choices=('on', 'off'))
    rotation.add_argument('wallpaper', choices=('on', 'off'))
    greeter = commands.add_parser('sddm', help='Configurar o tema compartilhado de login.')
    greeter.add_argument('theme', choices=THEMES)
    greeter.add_argument('--wallpaper', action='store_true')
    greeter.add_argument('--keep-palette', action='store_true')
    greeter.add_argument('--primary-output')
    activation = greeter.add_mutually_exclusive_group()
    activation.add_argument('--activate', action='store_true')
    activation.add_argument('--deactivate', action='store_true')
    commands.add_parser('lock-monitor', help='Tela que pede a senha no bloqueio.').add_argument('output')
    for option in ('startup', 'status', 'mark-clean', 'migrate-menu-icon', 'migrate-lock-wallpaper', 'refresh-lock-style',
                   'refresh-dolphin-corners', 'refresh', 'restore', 'restore-options'):
        commands.add_parser(option)
    args = parser.parse_args()
    try:
        if PORTABLE:
            portable_main(args)
            return
        if args.command == 'sddm':
            sddm(args.theme, set_wallpaper=args.wallpaper, keep_palette=args.keep_palette,
                 activate=args.activate, deactivate=args.deactivate, primary_output=args.primary_output)
            return
        if args.command == 'provision':
            if os.geteuid() != 0:
                raise ValueError('A instalação dos recursos requer acesso administrativo.')
            provision(args.stage, clean=args.clean)
            return
        if args.command == 'lock-monitor':
            if os.geteuid() != 0:
                raise ValueError('A tela de bloqueio é compartilhada e requer autorização administrativa.')
            if not refresh_lock_monitor(args.output):
                raise ValueError('A tela de bloqueio desta versão do Plasma não foi reconhecida e ficou como estava.')
            return
        if args.command == 'refresh-lock-style':
            if os.geteuid() != 0:
                raise ValueError('A aparência global do bloqueio requer acesso administrativo.')
            refresh_lock_monitor()
            if not refresh_lock_style():
                print('Layout do bloqueio do Plasma não reconhecido. Foi mantido o visual original.', flush=True)
            return
        if args.command == 'refresh-dolphin-corners':
            if os.geteuid() != 0:
                raise ValueError('Os cantos do Dolphin são do sistema e requerem acesso administrativo.')
            build_dolphin_corners(DOLPHIN_CORNERS_SOURCE, DOLPHIN_CORNERS)
            return
        if os.geteuid() == 0:
            raise ValueError('Use a conta da sessão gráfica para alterar a aparência.')
        config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
        state = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'callas-appearance'
        data = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
        session = Session(config, state, data=data)
        boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        if args.command == 'apply':
            session.apply(args.theme, colors=args.colors, layout=args.layout, desktop=args.desktop,
                          menu_icon=args.menu_icon, boot_id=boot_id)
        elif args.command == 'options':
            # The lock screen and Dolphin already belong to the installed Callas OS.
            session.apply_options(args.theme, layout=args.layout, desktop=args.desktop, menu_icon=args.menu_icon)
        elif args.command == 'restore-options':
            session.restore_options()
        elif args.command == 'rotation':
            session.set_rotation(args.enabled == 'on', args.wallpaper == 'on', boot_id=boot_id)
        elif args.command == 'startup':
            session.startup_when_ready(boot_id)
        elif args.command == 'refresh':
            session.refresh()
        elif args.command == 'migrate-lock-wallpaper':
            session.migrate_lock_wallpaper()
        elif args.command == 'migrate-menu-icon':
            session.migrate_menu_icon()
        elif args.command == 'mark-clean':
            with session.lock():
                session.write({**session.read(), 'clean': True})
        else:
            print(json.dumps(session.read(), ensure_ascii=False))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        details = getattr(error, 'stderr', None) or str(error)
        parser.exit(1, f'Erro de aparência: {details.strip()}\n')


if __name__ == '__main__':
    main()
