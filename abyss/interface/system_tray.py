from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def make_icon(size=64):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(7, 11, 20))
    p.setPen(QColor(53, 230, 255))
    p.drawEllipse(2, 2, size - 4, size - 4)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(53, 230, 255))
    for cx in (size * 0.34, size * 0.66):
        p.drawEllipse(int(cx - size * 0.09), int(size * 0.28), int(size * 0.18), int(size * 0.28))
    p.setBrush(QColor(4, 14, 26))
    for cx in (size * 0.36, size * 0.64):
        p.drawEllipse(int(cx - size * 0.04), int(size * 0.38), int(size * 0.08), int(size * 0.1))
    p.setPen(QColor(53, 230, 255))
    p.drawArc(int(size * 0.35), int(size * 0.55), int(size * 0.3), int(size * 0.2), 200 * 16, 140 * 16)
    p.end()
    return QIcon(pm)


class SystemTray:
    def __init__(self, app):
        self.app = app
        self.icon = QSystemTrayIcon(make_icon())
        self.icon.setToolTip("Project Abyss")
        m = QMenu()
        self.act = {}

        def add(key, text, fn, checkable=False):
            a = QAction(text, m)
            a.setCheckable(checkable)
            a.triggered.connect(fn)
            m.addAction(a)
            self.act[key] = a
            return a

        add("show", "Show / hide creature", app.toggle_visible)
        add("talk", "Talk...", lambda: app.open_window("talk"))
        add("status", "PC status", lambda: app.open_window("status"))
        add("settings", "Settings", lambda: app.open_window("settings"))
        m.addSeparator()
        add("sleep", "Sleep", app.toggle_sleep, True)
        add("privacy", "Privacy mode", lambda c: app.privacy.set_privacy_mode(c), True)
        add("clickthrough", "Click-through", lambda c: app.settings.set("appearance.click_through", c), True)
        add("listen", "Listen (toggle microphone)", app.toggle_listen)
        m.addSeparator()
        add("exit", "Exit", app.quit)
        self.menu = m
        self.icon.setContextMenu(m)
        self.icon.activated.connect(lambda r: app.toggle_visible() if r == QSystemTrayIcon.Trigger else None)
        self.sync()

    def sync(self):
        s = self.app.settings
        self.act["privacy"].setChecked(bool(s.get("privacy.privacy_mode")))
        self.act["clickthrough"].setChecked(bool(s.get("appearance.click_through")))
        self.act["sleep"].setChecked(self.app.behaviour.manual_sleep)

    def show(self):
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.icon.show()

    def set_mic(self, on):
        self.icon.setToolTip("Project Abyss - MICROPHONE ACTIVE" if on else "Project Abyss")

    def hide(self):
        self.icon.hide()
