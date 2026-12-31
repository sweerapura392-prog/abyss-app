"""Tabbed settings. Every control writes straight to Settings (live preview)."""
import shutil
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSlider, QSpinBox,
                               QDoubleSpinBox, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..core.paths import data_dir
from ..creature.expression_engine import load_expression_pack
from ..creature.personality_engine import PRESETS, VARS
from ..intelligence.ollama_client import INSTALL_GUIDE
from .theme import load_skins, skin_unlocked


class _Bridge(QObject):
    done = Signal(object)


class SettingsWindow(QWidget):
    TABS = ["Appearance", "Personality", "Monitoring", "AI", "Voice", "Privacy", "Commands", "System"]

    def __init__(self, app):
        super().__init__()
        self.app, self.s = app, app.settings
        self.setObjectName("abyssWindow")
        self.setWindowTitle("Abyss - Settings")
        self.resize(560, 640)
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)
        self._bridge = _Bridge()
        self._bridge.done.connect(lambda fn: fn())
        for name in self.TABS:
            w = QWidget()
            self.tabs.addTab(w, name)
            form = QFormLayout(w)
            form.setLabelAlignment(Qt.AlignRight)
            getattr(self, "_build_" + name.lower())(form)
        self.timer = None

    def show_tab(self, name):
        if name in self.TABS:
            self.tabs.setCurrentIndex(self.TABS.index(name))
        self.show()
        self.raise_()
        self.activateWindow()

    # ---- widget helpers -----------------------------------------------------------
    def check(self, form, label, key, note=None):
        c = QCheckBox(note or "")
        c.setChecked(bool(self.s.get(key)))
        c.toggled.connect(lambda v: self.s.set(key, bool(v)))
        form.addRow(label, c)
        return c

    def slider(self, form, label, key, lo, hi, div=100.0, unit=""):
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        sl = QSlider(Qt.Horizontal)
        sl.setRange(int(lo * div), int(hi * div))
        sl.setValue(int(float(self.s.get(key, lo)) * div))
        val = QLabel(f"{sl.value() / div:.2f}{unit}")
        val.setMinimumWidth(50)
        sl.valueChanged.connect(lambda v: (val.setText(f"{v / div:.2f}{unit}"), self.s.set(key, v / div)))
        h.addWidget(sl)
        h.addWidget(val)
        form.addRow(label, row)
        return sl

    def combo(self, form, label, key, items, data=None):
        c = QComboBox()
        for i, it in enumerate(items):
            c.addItem(it, data[i] if data else it)
        idx = c.findData(self.s.get(key))
        c.setCurrentIndex(max(0, idx))
        c.currentIndexChanged.connect(lambda _: self.s.set(key, c.currentData()))
        form.addRow(label, c)
        return c

    def spin(self, form, label, key, lo, hi, step=1, suffix="", floating=False):
        sp = QDoubleSpinBox() if floating else QSpinBox()
        sp.setRange(lo, hi)
        sp.setSingleStep(step)
        sp.setSuffix(suffix)
        sp.setValue(self.s.get(key, lo))
        sp.valueChanged.connect(lambda v: self.s.set(key, v))
        form.addRow(label, sp)
        return sp

    def button(self, text, fn, name=None):
        b = QPushButton(text)
        if name:
            b.setObjectName(name)
        b.clicked.connect(lambda _=False: fn())
        return b

    def in_thread(self, work, then):
        def run():
            r = work()
            self._bridge.done.emit(lambda: then(r))
        threading.Thread(target=run, daemon=True).start()

    # ---- tabs ------------------------------------------------------------------------------
    def _build_appearance(self, f):
        self.slider(f, "Creature size", "appearance.size", 0.5, 2.0)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.color_btn = self.button("Pick eye colour...", self._pick_color)
        h.addWidget(self.color_btn)
        h.addWidget(self.button("Use skin colour", lambda: self.s.set("appearance.eye_color", "")))
        f.addRow("Eye colour", row)
        self.slider(f, "Glow intensity", "appearance.glow", 0.0, 2.0)
        self.slider(f, "Animation speed", "appearance.animation_speed", 0.3, 2.5)
        self.slider(f, "Transparency (opacity)", "appearance.opacity", 0.2, 1.0)
        self.skin_combo = QComboBox()
        self._fill_skins()
        self.skin_combo.currentIndexChanged.connect(
            lambda _: self.s.set("appearance.skin", self.skin_combo.currentData()) if self.skin_combo.currentData() else None)
        f.addRow("Skin", self.skin_combo)
        self.check(f, "Always on top", "appearance.always_on_top")
        self.check(f, "Click-through", "appearance.click_through", "Mouse passes through (use tray to turn off)")
        self.spin(f, "Frame rate", "appearance.fps", 10, 60, 5, " fps")
        f.addRow("Position", self.button("Reset position", lambda: (self.s.set("appearance.position", None),
                                                                    self.app.face.restore_position())))
        f.addRow("Themes", self.button("Import theme (.json)...", self._import_theme))
        f.addRow("Expressions", self.button("Import expression pack (.json)...", self._import_pack))

    def _fill_skins(self):
        self.skin_combo.blockSignals(True)
        self.skin_combo.clear()
        stats, age = self.app.memory.stats(), self.app.memory.age_days()
        for key, sk in load_skins().items():
            ok = skin_unlocked(sk, stats, age)
            self.skin_combo.addItem(sk["name"] if ok else f"{sk['name']} (locked)", key if ok else None)
        self.skin_combo.setCurrentIndex(max(0, self.skin_combo.findData(self.s.get("appearance.skin"))))
        self.skin_combo.blockSignals(False)

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self.s.get("appearance.eye_color") or "#35e6ff"), self)
        if c.isValid():
            self.s.set("appearance.eye_color", c.name())

    def _import_theme(self):
        p, _ = QFileDialog.getOpenFileName(self, "Import theme", "", "JSON (*.json)")
        if p:
            (data_dir() / "themes").mkdir(exist_ok=True)
            shutil.copy(p, data_dir() / "themes")
            self._fill_skins()

    def _import_pack(self):
        p, _ = QFileDialog.getOpenFileName(self, "Import expression pack", "", "JSON (*.json)")
        if p:
            try:
                n = load_expression_pack(p)
                (data_dir() / "expression_packs").mkdir(exist_ok=True)
                shutil.copy(p, data_dir() / "expression_packs")
                QMessageBox.information(self, "Imported", f"{n} expression(s) loaded.")
            except Exception as e:
                QMessageBox.warning(self, "Import failed", str(e))

    def _build_personality(self, f):
        self.combo(f, "Preset", "personality.preset", [p.capitalize() for p in PRESETS], list(PRESETS))
        self.slider(f, "Random behaviour", "personality.random_frequency", 0.0, 3.0)
        self.slider(f, "Affection sensitivity", "personality.affection_sensitivity", 0.2, 2.5)
        self.slider(f, "Reaction intensity", "personality.reaction_intensity", 0.3, 2.0)
        self.check(f, "Speech bubbles", "personality.speech_bubbles")
        self.slider(f, "Bubble frequency", "personality.bubble_frequency", 0.0, 1.0)
        self.bars = {}
        for v in VARS:
            b = QProgressBar()
            b.setRange(0, 100)
            self.bars[v] = b
            f.addRow(v.capitalize(), b)
        f.addRow(self.button("Refresh live state", self.refresh_personality))

    def refresh_personality(self):
        for v, b in self.bars.items():
            b.setValue(int(self.app.personality.vars[v] * 100))

    def _build_monitoring(self, f):
        self.spin(f, "Update interval", "monitoring.interval", 0.5, 30, 0.5, " s", True)
        self.check(f, "CPU alerts", "monitoring.alerts_cpu")
        self.check(f, "GPU alerts", "monitoring.alerts_gpu")
        self.check(f, "RAM alerts", "monitoring.alerts_ram")
        self.check(f, "Battery alerts", "monitoring.alerts_battery")
        self.check(f, "Use LibreHardwareMonitor (temperatures/fans)", "monitoring.use_librehardwaremonitor")
        self.check(f, "Use NVML (NVIDIA GPUs)", "monitoring.use_nvml")
        labels = {"cpu_temp": ("CPU temperature (C)", "warm / hot / critical"),
                  "gpu_temp": ("GPU temperature (C)", "warm / critical"),
                  "ram_percent": ("RAM usage (%)", "high / critical"),
                  "cpu_load_percent": ("CPU load (%)", "busy / extreme"),
                  "gpu_load_percent": ("GPU load (%)", "heavy"),
                  "battery_percent": ("Battery (%)", "low / critical")}
        for key, (name, hint) in labels.items():
            levels = list(self.s.get(f"thresholds.{key}.levels", []))
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            for i, val in enumerate(levels):
                sp = QSpinBox()
                sp.setRange(1, 120)
                sp.setValue(int(val))
                sp.valueChanged.connect(lambda v, k=key, idx=i: self._set_level(k, idx, v))
                h.addWidget(sp)
            h.addWidget(QLabel(hint))
            f.addRow(name, row)

    def _set_level(self, key, idx, v):
        levels = list(self.s.get(f"thresholds.{key}.levels"))
        levels[idx] = v
        self.s.set(f"thresholds.{key}.levels", levels)

    def _build_ai(self, f):
        self.check(f, "Enable local AI", "ai.enabled", "Uses Ollama on this computer only")
        self.check(f, "Use bundled AI engine", "ai.use_bundled_engine", "Only present in the 'Abyss + AI' installer")
        self.status_lbl = QLabel(self.app.bundled.status_text())
        self.status_lbl.setWordWrap(True)
        f.addRow("Status", self.status_lbl)
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setCurrentText(self.s.get("ai.model", ""))
        self.model_combo.currentTextChanged.connect(lambda t: self.s.set("ai.model", t.strip()))
        f.addRow("Model", self.model_combo)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.button("Refresh models", self.refresh_ai))
        h.addWidget(self.button("Test connection", self.test_ai))
        h.addWidget(self.button("Setup guide", lambda: QMessageBox.information(self, "Ollama setup", INSTALL_GUIDE)))
        f.addRow("", row)
        self.spin(f, "Temperature", "ai.temperature", 0.0, 2.0, 0.1, "", True)
        self.spin(f, "Max reply tokens", "ai.max_tokens", 16, 1024, 16)
        self.spin(f, "Conversation memory (turns)", "ai.context_turns", 0, 30)
        self.check(f, "Remember conversations", "ai.remember_conversations", "Store chat history locally")
        self.check(f, "Share PC stats with the model", "ai.include_pc_stats")
        self.check(f, "Share foreground app with the model", "ai.include_app")
        self.check(f, "Share relevant memories with the model", "ai.include_memories")
        ed = QLineEdit(self.s.get("ai.system_prompt_extra", ""))
        ed.setPlaceholderText("Extra instructions for the model (optional)")
        ed.textChanged.connect(lambda t: self.s.set("ai.system_prompt_extra", t))
        f.addRow("Extra prompt", ed)

    def refresh_ai(self):
        self.status_lbl.setText("Checking...")

        def then(info):
            cur = self.model_combo.currentText()
            self.model_combo.blockSignals(True)
            self.model_combo.clear()
            self.model_combo.addItems(info["models"])
            self.model_combo.setCurrentText(cur or (info["models"][0] if info["models"] else ""))
            self.model_combo.blockSignals(False)
            self.s.set("ai.model", self.model_combo.currentText().strip())
            self.status_lbl.setText(self.app.bundled.status_text() + "\n" + f"installed: {info['installed']}, running: {info['running']}, "
                                    f"models: {len(info['models'])}. {info['message']}")
        self.in_thread(self.app.ai.status, then)

    def test_ai(self):
        self.status_lbl.setText("Testing (the model may need a moment to load)...")
        self.in_thread(self.app.ai.test, lambda r: self.status_lbl.setText(("OK: " if r[0] else "Problem: ") + r[1]))

    def _build_voice(self, f):
        self.check(f, "Enable voice", "voice.enabled")
        v = self.app.voice
        self.status_v = QLabel(f"STT: {v.stt.status()}\nTTS: {v.tts.status()}")
        self.status_v.setWordWrap(True)
        f.addRow("Status", self.status_v)
        self.combo(f, "Speech recognition model", "voice.stt_model", ["tiny", "base", "small", "medium"])
        self.combo(f, "Voice engine", "voice.tts_engine", ["auto", "piper", "sapi"])
        voices = v.tts.voices()
        if voices:
            self.combo(f, "Voice", "voice.tts_voice", ["(default)"] + voices, [""] + voices)
        self.slider(f, "Volume", "voice.volume", 0.0, 1.0)
        self.slider(f, "Speed", "voice.speed", 0.5, 2.0)
        self.spin(f, "Pitch", "voice.pitch", -10, 10)
        self.combo(f, "Push-to-talk", "voice.push_to_talk", ["Hold right mouse button on creature", "Chat window button only"],
                   ["right_mouse", "chat_button"])
        self.check(f, "Speak reactions", "voice.speak_reactions", "Say spontaneous bubbles out loud")
        self.check(f, "Speak replies", "voice.speak_replies")
        f.addRow("Note", QLabel("The microphone also needs permission under Privacy.\nIt is only open while you hold push-to-talk."))

    def _build_privacy(self, f):
        self.check(f, "Global privacy mode", "privacy.privacy_mode", "Pauses awareness, notifications, memory and AI context")
        self.check(f, "Allow microphone", "privacy.microphone")
        self.check(f, "Application awareness", "awareness.enabled")
        self.check(f, "Read window titles", "awareness.use_window_titles", "Off by default; only used to spot video sites")
        self.check(f, "Track app usage", "awareness.track_usage", "Stores app names + seconds locally")
        self.check(f, "Memory enabled", "privacy.memory_enabled")
        self.spin(f, "Keep events (days)", "privacy.memory_retention_days", 1, 3650)
        self.check(f, "Notification awareness", "privacy.notifications.enabled")
        self.check(f, "Show notification sender", "privacy.notifications.show_sender")
        self.check(f, "Show notification text", "privacy.notifications.show_text")
        self.check(f, "Store notification content", "privacy.notifications.store_content")
        self.app_table = QTableWidget(0, 3)
        self.app_table.setHorizontalHeaderLabels(["App", "Sender", "Text"])
        self.app_table.setMaximumHeight(120)
        f.addRow("Allowed apps", self.app_table)
        self.new_app = QLineEdit()
        self.new_app.setPlaceholderText("App name as Windows shows it, e.g. Outlook")
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.new_app)
        h.addWidget(self.button("Allow", self._allow_app))
        h.addWidget(self.button("Remove selected", self._remove_app))
        f.addRow("", row)
        self._fill_apps()
        f.addRow("", self.button("Delete ALL stored data...", self._wipe, "danger"))

    def _fill_apps(self):
        apps = self.s.get("privacy.notifications.apps", {}) or {}
        self.app_table.setRowCount(len(apps))
        for r, (name, rule) in enumerate(sorted(apps.items())):
            for c, v in enumerate([name, "yes" if rule.get("show_sender", True) else "no",
                                   "yes" if rule.get("show_text", True) else "no"]):
                self.app_table.setItem(r, c, QTableWidgetItem(v))

    def _allow_app(self):
        if self.new_app.text().strip():
            self.app.perms.set_app_rule(self.new_app.text().strip())
            self.new_app.clear()
            self._fill_apps()

    def _remove_app(self):
        r = self.app_table.currentRow()
        if r >= 0:
            self.app.perms.remove_app_rule(self.app_table.item(r, 0).text())
            self._fill_apps()

    def _wipe(self):
        if QMessageBox.question(self, "Delete all data", "Delete every memory, interaction log, statistic and "
                                "conversation? The creature's personality state resets too.") == QMessageBox.Yes:
            self.app.wipe_data()

    def _build_commands(self, f):
        note = QLabel("Lets you say or type things like \"search YouTube for lofi\", \"open github\", \"make a note: ...\", "
                      "\"make a pdf about ...\". Off by default. Abyss only opens links in your own browser, and only creates "
                      "new files in the folder below; it never edits or deletes your files.")
        note.setWordWrap(True)
        note.setObjectName("dim")
        f.addRow(note)
        self.check(f, "Allow commands", "commands.enabled", "Web search, open sites, create notes and PDFs")
        self.check(f, "Ask before opening websites", "commands.confirm_open", "Recommended")
        self.check(f, "Open new files after saving", "commands.open_after_save")
        self.combo(f, "Default search engine", "commands.search_engine", ["Google", "DuckDuckGo", "Bing"],
                   ["google", "duckduckgo", "bing"])
        sites = self.s.get("commands.sites", {}) or {}
        ed = QLineEdit(", ".join(f"{k}={v}" for k, v in sites.items()))
        ed.setPlaceholderText("Extra sites: name=https://example.com, ...")
        ed.editingFinished.connect(lambda: self._set_sites(ed.text()))
        f.addRow("My sites", ed)
        from ..core.commands import CommandExecutor
        folder = CommandExecutor(self.s).docs_dir()
        f.addRow("Files are saved in", QLabel(str(folder)))
        f.addRow("", self.button("Open that folder", lambda: self.app.commands.ex.open_path(folder)))

    def _set_sites(self, text):
        from ..core.commands import validate_url
        out = {}
        for part in text.split(","):
            if "=" in part:
                k, v = part.split("=", 1)
                if k.strip() and validate_url(v.strip()):
                    out[k.strip().lower()] = v.strip()
        self.s.set("commands.sites", out)

    def _build_system(self, f):
        self.check(f, "Start with Windows", "system.start_with_windows")
        self.check(f, "Minimise to tray", "system.minimize_to_tray")
        c = QCheckBox("No updater is included; this stays off")
        c.setEnabled(False)
        f.addRow("Automatic updates", c)
        self.combo(f, "Log level", "system.log_level", ["DEBUG", "INFO", "WARNING", "ERROR"])
        self.check(f, "Log to file", "system.log_to_file")
        self.check(f, "Diagnostic mode", "system.diagnostic_mode", "Adds a Diagnostic tab to PC Status")
        self.check(f, "Crash supervisor", "system.supervised", "Restart automatically after a crash")
        f.addRow("Log folder", QLabel(str(data_dir() / "logs")))
        f.addRow("Configuration", self.button("Export...", self._export))
        f.addRow("", self.button("Import...", self._import))
        f.addRow("", self.button("Reset all settings", self._reset, "danger"))

    def _export(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export configuration", "abyss_settings.json", "JSON (*.json)")
        if p:
            self.s.export_to(p)

    def _import(self):
        p, _ = QFileDialog.getOpenFileName(self, "Import configuration", "", "JSON (*.json)")
        if p:
            try:
                n = self.s.import_from(p)
                QMessageBox.information(self, "Imported", f"{n} section(s) imported. Reopen this window to see them.")
            except Exception as e:
                QMessageBox.warning(self, "Import failed", str(e))

    def _reset(self):
        if QMessageBox.question(self, "Reset", "Reset every setting to defaults?") == QMessageBox.Yes:
            self.s.reset()
