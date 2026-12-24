"""Skins (colour palettes) and the shared dark-cyber Qt stylesheet."""
import json
import logging

from ..core.paths import data_dir, resource

log = logging.getLogger(__name__)

BUILTIN_SKINS = {
    "abyss":  {"name": "Abyss",  "base": "#35e6ff", "accent": "#8a5cff", "roundness": 1.0, "unlock": None},
    "ember":  {"name": "Ember",  "base": "#ff9a3c", "accent": "#ff4d6d", "roundness": 0.55, "unlock": {"stat": "pat", "count": 25}},
    "toxic":  {"name": "Toxic",  "base": "#6bff7a", "accent": "#d4ff3c", "roundness": 0.7, "unlock": {"stat": "age_days", "count": 1}},
    "royal":  {"name": "Royal",  "base": "#b98cff", "accent": "#ff5cd6", "roundness": 1.0, "unlock": {"stat": "chat", "count": 10}},
    "mono":   {"name": "Mono",   "base": "#e8f4ff", "accent": "#9aa7b4", "roundness": 0.5, "unlock": {"stat": "click", "count": 100}},
}


def load_skins():
    skins = dict(BUILTIN_SKINS)
    for folder in (resource("assets", "themes"), data_dir() / "themes"):
        if not folder.exists():
            continue
        for f in sorted(folder.glob("*.json")):
            try:
                d = json.loads(f.read_text("utf-8"))
                if isinstance(d, dict) and "base" in d:
                    d.setdefault("name", f.stem)
                    d.setdefault("accent", "#8a5cff")
                    d.setdefault("roundness", 1.0)
                    d.setdefault("unlock", None)
                    skins[f.stem] = d
            except Exception:
                log.exception("bad theme file %s", f)
    return skins


def skin_unlocked(skin: dict, stats: dict, age_days: float) -> bool:
    u = skin.get("unlock")
    if not u:
        return True
    value = age_days if u["stat"] == "age_days" else stats.get(u["stat"], 0)
    return value >= u["count"]


QSS = """
* { font-family: 'Segoe UI', 'Inter', 'Noto Sans', sans-serif; font-size: 13px; color: #d8f6ff; }
QWidget#abyssWindow, QDialog, QMainWindow { background: #070b14; }
QTabWidget::pane { border: 1px solid #16324a; border-radius: 8px; background: #0a111d; top: -1px; }
QTabBar::tab { background: #0a111d; border: 1px solid #16324a; padding: 7px 14px; margin-right: 2px;
               border-top-left-radius: 8px; border-top-right-radius: 8px; color: #7fb7cc; }
QTabBar::tab:selected { background: #0f1c2e; color: #35e6ff; border-bottom-color: #0f1c2e; }
QLabel#title { font-size: 16px; color: #35e6ff; font-weight: 600; }
QLabel#dim { color: #6f93a6; }
QPushButton { background: #0d1a2b; border: 1px solid #1d4f6e; border-radius: 10px; padding: 7px 14px; }
QPushButton:hover { background: #12304a; border-color: #35e6ff; }
QPushButton:pressed { background: #1a4666; }
QPushButton:disabled { color: #48606c; border-color: #12283a; }
QPushButton#danger { border-color: #7a2a3a; } QPushButton#danger:hover { border-color: #ff4d6d; background: #2a1020; }
QLineEdit, QTextEdit, QTextBrowser, QPlainTextEdit, QListWidget, QTableWidget, QSpinBox, QDoubleSpinBox, QComboBox {
    background: #0a1523; border: 1px solid #16324a; border-radius: 8px; padding: 4px 6px;
    selection-background-color: #1d6f8f; }
QComboBox QAbstractItemView { background: #0a1523; selection-background-color: #1d6f8f; }
QSlider::groove:horizontal { height: 4px; background: #16324a; border-radius: 2px; }
QSlider::handle:horizontal { background: #35e6ff; width: 14px; margin: -6px 0; border-radius: 7px; }
QSlider::sub-page:horizontal { background: #1d8fb0; border-radius: 2px; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #1d4f6e; border-radius: 4px; background: #0a1523; }
QCheckBox::indicator:checked { background: #35e6ff; }
QProgressBar { background: #0a1523; border: 1px solid #16324a; border-radius: 6px; text-align: center; height: 14px; }
QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #1d8fb0, stop:1 #8a5cff); border-radius: 5px; }
QGroupBox { border: 1px solid #16324a; border-radius: 8px; margin-top: 12px; padding-top: 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; color: #7fb7cc; }
QScrollBar:vertical { background: #070b14; width: 10px; } QScrollBar::handle:vertical { background: #16324a; border-radius: 5px; }
QMenu { background: #0a111d; border: 1px solid #1d4f6e; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 6px; } QMenu::item:selected { background: #12304a; }
QToolTip { background: #0a111d; border: 1px solid #1d4f6e; color: #d8f6ff; }
"""
