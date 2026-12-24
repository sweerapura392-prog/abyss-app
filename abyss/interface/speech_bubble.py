from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget


class SpeechBubble(QWidget):
    """Small frameless bubble that floats above the creature."""

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._text = ""
        self._anchor = None
        self._font = QFont("Segoe UI", 10)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_text(self, text, anchor, ms=None):
        """anchor: global QRect of the creature window."""
        self._text, self._anchor = text, anchor
        fm = QFontMetrics(self._font)
        r = fm.boundingRect(0, 0, 260, 400, Qt.TextWordWrap, text)
        self.resize(r.width() + 32, r.height() + 28 + 10)
        self.reposition(anchor)
        self.show()
        self.raise_()
        self.update()
        self._timer.start(ms or int(min(9000, max(2800, 1800 + len(text) * 60))))

    def reposition(self, anchor):
        self._anchor = anchor
        if anchor is None:
            return
        x = anchor.center().x() - self.width() // 2
        y = anchor.top() + 20 - self.height()
        if y < 0:
            y = anchor.bottom() - 20
        self.move(QPoint(max(0, x), y))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        body = QRectF(2, 2, self.width() - 4, self.height() - 14)
        path = QPainterPath()
        path.addRoundedRect(body, 14, 14)
        tail = QPainterPath()
        cx = self.width() / 2
        tail.moveTo(cx - 8, body.bottom())
        tail.lineTo(cx, body.bottom() + 9)
        tail.lineTo(cx + 8, body.bottom())
        path = path.united(tail)
        p.fillPath(path, QColor(8, 16, 28, 238))
        p.strokePath(path, QPen(QColor(53, 230, 255, 200), 1.5))
        p.setFont(self._font)
        p.setPen(QColor(216, 246, 255))
        p.drawText(body.adjusted(14, 8, -14, -8), Qt.TextWordWrap | Qt.AlignCenter, self._text)
