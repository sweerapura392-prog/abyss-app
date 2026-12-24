import json
import time

from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)


class MemoryWindow(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("abyssWindow")
        self.setWindowTitle("Abyss - Memories")
        self.resize(640, 440)
        lay = QVBoxLayout(self)
        info = QLabel("Everything Abyss remembers is listed here. You can edit or delete any of it.")
        info.setObjectName("dim")
        lay.addWidget(info)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["ID", "Kind", "Memory", "Importance", "Expires"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.setColumnWidth(2, 320)
        self.table.doubleClicked.connect(self.edit)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        for text, fn, name in [("Add", self.add, ""), ("Edit", self.edit, ""), ("Delete", self.delete, ""),
                               ("Export...", self.export, ""), ("Delete ALL", self.delete_all, "danger")]:
            b = QPushButton(text)
            if name:
                b.setObjectName(name)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        lay.addLayout(row)

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    def refresh(self):
        mems = self.app.memory.list()
        self.table.setRowCount(len(mems))
        for r, m in enumerate(mems):
            exp = time.strftime("%Y-%m-%d", time.localtime(m.expires_at)) if m.expires_at else "never"
            for c, v in enumerate([m.id, m.kind, m.content, f"{m.importance:.1f}", exp]):
                self.table.setItem(r, c, QTableWidgetItem(str(v)))

    def _selected_id(self):
        r = self.table.currentRow()
        return int(self.table.item(r, 0).text()) if r >= 0 else None

    def add(self):
        text, ok = QInputDialog.getText(self, "Add memory", "What should I remember?")
        if ok and text.strip():
            if self.app.memory.add("fact", text, importance=0.7, ttl_days=None) is None:
                QMessageBox.warning(self, "Not saved", "That looks like sensitive data (password, key, card number), "
                                                       "so I won't store it.")
            self.refresh()

    def edit(self, *_):
        mid = self._selected_id()
        if mid is None:
            return
        m = self.app.memory.get(mid)
        text, ok = QInputDialog.getText(self, "Edit memory", "Memory:", text=m.content)
        if ok and text.strip():
            if self.app.privacy.is_sensitive(text):
                QMessageBox.warning(self, "Not saved", "That looks like sensitive data, so I won't store it.")
            else:
                self.app.memory.update(mid, content=text)
            self.refresh()

    def delete(self):
        mid = self._selected_id()
        if mid is not None:
            self.app.memory.delete(mid)
            self.refresh()

    def delete_all(self):
        if QMessageBox.question(self, "Delete all memories", "Delete every stored memory? This cannot be undone.") \
                == QMessageBox.Yes:
            self.app.memory.delete_all()
            self.refresh()

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export memories", "abyss_memories.json", "JSON (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.app.memory.export_json(), f, indent=2, default=str)
