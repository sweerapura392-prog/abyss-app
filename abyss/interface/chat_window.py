import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget


class ChatWindow(QWidget):
    submitted = Signal(str)
    ptt = Signal(bool)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("abyssWindow")
        self.setWindowTitle("Abyss - Talk")
        self.resize(420, 480)
        lay = QVBoxLayout(self)
        self.status = QLabel("")
        self.status.setObjectName("dim")
        lay.addWidget(self.status)
        self.view = QTextBrowser()
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Say something... (try: status, search youtube for lofi, make a note: ...)")
        self.edit.returnPressed.connect(self._send)
        self.send = QPushButton("Send")
        self.send.clicked.connect(self._send)
        self.mic = QPushButton("Hold to talk")
        self.mic.pressed.connect(lambda: self.ptt.emit(True))
        self.mic.released.connect(lambda: self.ptt.emit(False))
        row.addWidget(self.edit, 1)
        row.addWidget(self.mic)
        row.addWidget(self.send)
        lay.addLayout(row)
        self.add("creature", "Hello. I'm here.")

    def showEvent(self, e):
        s = self.app.settings
        ai = "local AI model" if s.get("ai.enabled") and s.get("ai.model") else "built-in brain (no AI model)"
        voice = "voice on" if s.get("voice.enabled") else "voice off"
        self.status.setText(f"Brain: {ai}   |   {voice}")
        self.mic.setVisible(bool(s.get("voice.enabled")))
        self.edit.setFocus()
        super().showEvent(e)

    def add(self, who, text):
        name, color = ("You", "#9ad8ff") if who == "you" else ("Abyss", "#35e6ff")
        self.view.append(f'<p><b style="color:{color}">{name}:</b> {html.escape(text).replace(chr(10), "<br>")}</p>')

    def _send(self):
        t = self.edit.text().strip()
        if t:
            self.edit.clear()
            self.add("you", t)
            self.submitted.emit(t)
