import os
from pathlib import Path
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_BACKEND', 'software')
from PySide6.QtCore import QObject, Property, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication, QStandardItem, QStandardItemModel
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parents[2]


class GreeterModel(QStandardItemModel):
    lastIndex = Property(int, lambda self: self.last_index, constant=True)
    lastUser = Property(str, lambda self: 'callas', constant=True)
    containsAllUsers = Property(bool, lambda self: True, constant=True)
    count = Property(int, lambda self: self.rowCount(), constant=True)

    def __init__(self, roles, values, last_index=0):
        super().__init__()
        self.last_index = last_index
        self.setItemRoleNames({Qt.UserRole + i: name.encode() for i, name in enumerate(roles)})
        for row in values:
            item = QStandardItem()
            for i, data in enumerate(row):
                item.setData(data, Qt.UserRole + i)
            self.appendRow(item)


class Greeter(QObject):
    loginFailed = Signal()
    loginSucceeded = Signal()
    canPowerOff = Property(bool, lambda self: True, constant=True)
    canReboot = Property(bool, lambda self: True, constant=True)
    canSuspend = Property(bool, lambda self: True, constant=True)
    canHibernate = Property(bool, lambda self: False, constant=True)

    def __init__(self):
        super().__init__()
        self.requests = []

    @Slot(str, str, int)
    def login(self, user, password, session):
        self.requests.append((user, password, session))


class SddmGlassTests(unittest.TestCase):
    def test_login_uses_remembered_session_without_showing_session_picker(self):
        app = QGuiApplication.instance() or QGuiApplication([])
        self.assertIsNotNone(app)
        view = QQuickView()
        users = GreeterModel(('name', 'realName', 'icon'), [('callas', 'Callas', '')])
        sessions = GreeterModel(('name',), [('Plasma (X11)',), ('Plasma (Wayland)',)], last_index=1)
        greeter = Greeter()
        for key, value in {
            'userModel': users, 'sessionModel': sessions, 'sddm': greeter,
            'config': {'accent': '#a3a3a3', 'surface': '#101012',
                       'wallpaper': QUrl.fromLocalFile(str(ROOT / 'assets/wallpapers/desktop/callas-wallpaper-mountains-moon-dark.png')).toString()},
        }.items():
            view.rootContext().setContextProperty(key, value)
        view.setResizeMode(QQuickView.SizeRootObjectToView)
        view.resize(1280, 720)
        view.setSource(QUrl.fromLocalFile(str(ROOT / 'programas-callas-os/temas/sddm/Main.qml')))
        self.assertEqual(view.status(), QQuickView.Ready, view.errors())
        view.show()
        QTest.qWait(80)
        root = view.rootObject()
        avatar = root.findChild(QObject, 'loginAvatar')
        self.assertIsNotNone(avatar)
        self.assertGreater(avatar.property('width'), 94)
        self.assertLess(avatar.property('y'), 1)
        exposed = [item.property('currentText') for item in root.findChildren(QObject)
                   if item.property('visible') and item.property('currentText')]
        self.assertNotIn('Plasma (Wayland)', exposed)
        password = root.findChild(QObject, 'loginPassword')
        self.assertIsNotNone(password)
        password.setProperty('text', 'test-password')
        password.forceActiveFocus()
        # The password must never be readable on screen, whatever is clicked.
        for item in root.findChildren(QObject):
            self.assertFalse(item.property('checkable'), item.property('text'))
        self.assertEqual(len(password.property('displayText')), len('test-password'))
        self.assertNotIn('test', password.property('displayText'))
        QTest.keyClick(view, Qt.Key_Return)
        self.assertEqual(greeter.requests, [('callas', 'test-password', 1)])
        greeter.loginFailed.emit()
        self.assertFalse(root.property('authenticating'))
        self.assertEqual(password.property('text'), '')
        self.assertTrue(password.property('activeFocus'))
        view.close()
