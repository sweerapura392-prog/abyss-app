from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

ITEMS = [("talk", "Talk"), ("status", "PC Status"), ("personality", "Personality"), ("memories", "Memories"),
         ("settings", "Settings"), ("appearance", "Change Appearance"), ("voice", "Voice"), ("privacy", "Privacy"),
         ("sleep", "Sleep"), ("exit", "Exit")]


class InteractionMenu(QWidget):
    action = Signal(str)

    def __init__(self):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        grid = QGridLayout(self)
        grid.setContentsMargins(14, 14, 14, 14)
        grid.setSpacing(6)
        self.buttons = {}
        for i, (key, label) in enumerate(ITEMS):
            b = QPushButton(label)
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumWidth(118)
            if key == "exit":
                b.setObjectName("danger")
            b.clicked.connect(lambda _=False, k=key: self._pick(k))
            grid.addWidget(b, i // 2, i % 2)
            self.buttons[key] = b

    def set_sleeping(self, sleeping):
        self.buttons["sleep"].setText("Wake" if sleeping else "Sleep")

    def _pick(self, key):
        self.hide()
        self.action.emit(key)

    def popup_near(self, face_rect):
        self.adjustSize()
        x = face_rect.center().x() - self.width() // 2
        y = face_rect.top() - self.height() + 30
        if y < 0:
            y = face_rect.bottom() - 30
        self.move(QPoint(max(0, x), y))
        self.show()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(2, 2, -2, -2), 18, 18)
        p.fillPath(path, QColor(7, 11, 20, 240))
        p.strokePath(path, QPen(QColor(53, 230, 255, 190), 1.5))
