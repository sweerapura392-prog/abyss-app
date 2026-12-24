from collections import deque

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QGridLayout, QLabel, QPlainTextEdit, QProgressBar, QTabWidget, QVBoxLayout, QWidget)


def human_bytes(n):
    if n is None:
        return "n/a"
    for u in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} PB"


def fmt(v, unit="", d=0):
    return "n/a" if v is None else f"{v:.{d}f}{unit}"


class Sparkline(QWidget):
    def __init__(self, color="#35e6ff"):
        super().__init__()
        self.setMinimumHeight(46)
        self.color = QColor(color)
        self.values = deque(maxlen=120)

    def push(self, v):
        self.values.append(v)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(10, 21, 35))
        vals = [v for v in self.values]
        if len(vals) < 2:
            return
        w, h = self.width(), self.height()
        path = QPainterPath()
        started = False
        for i, v in enumerate(vals):
            if v is None:
                started = False
                continue
            x, y = i * w / (self.values.maxlen - 1), h - 4 - (min(max(v, 0), 100) / 100) * (h - 8)
            if not started:
                path.moveTo(x, y)
                started = True
            else:
                path.lineTo(x, y)
        p.setPen(QPen(self.color, 1.8))
        p.drawPath(path)


class DiagnosticsWindow(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("abyssWindow")
        self.setWindowTitle("Abyss - PC Status")
        self.resize(460, 560)
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)
        main = QWidget()
        g = QGridLayout(main)
        self.bars, self.labels = {}, {}
        rows = [("cpu", "CPU"), ("gpu", "GPU"), ("ram", "RAM"), ("disk", "Disk (system)")]
        for r, (k, name) in enumerate(rows):
            g.addWidget(QLabel(name), r, 0)
            b = QProgressBar()
            b.setRange(0, 100)
            b.setFormat("n/a")
            g.addWidget(b, r, 1)
            lab = QLabel("")
            lab.setObjectName("dim")
            g.addWidget(lab, r, 2)
            self.bars[k], self.labels[k] = b, lab
        self.cpu_spark, self.ram_spark = Sparkline("#35e6ff"), Sparkline("#8a5cff")
        g.addWidget(QLabel("CPU history"), len(rows), 0)
        g.addWidget(self.cpu_spark, len(rows), 1, 1, 2)
        g.addWidget(QLabel("RAM history"), len(rows) + 1, 0)
        g.addWidget(self.ram_spark, len(rows) + 1, 1, 1, 2)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.PlainText)
        g.addWidget(self.info, len(rows) + 2, 0, 1, 3)
        g.setRowStretch(len(rows) + 3, 1)
        self.tabs.addTab(main, "Overview")
        self.debug = QPlainTextEdit()
        self.debug.setReadOnly(True)
        self._debug_idx = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_debug)
        self.apply_diagnostic_mode()

    def apply_diagnostic_mode(self):
        on = bool(self.app.settings.get("system.diagnostic_mode", False))
        if on and self._debug_idx is None:
            self._debug_idx = self.tabs.addTab(self.debug, "Diagnostic")
        elif not on and self._debug_idx is not None:
            self.tabs.removeTab(self._debug_idx)
            self._debug_idx = None

    def showEvent(self, e):
        self.timer.start(1000)
        snap = self.app.monitoring.latest()
        if snap:
            self.update_metrics(snap)
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def _set(self, key, pct, text=""):
        b = self.bars[key]
        if pct is None:
            b.setValue(0)
            b.setFormat("unavailable")
        else:
            b.setValue(int(pct))
            b.setFormat(f"{pct:.0f}%")
        self.labels[key].setText(text)

    def update_metrics(self, m):
        if not self.isVisible():
            return
        cpu, gpu, ram, disk = m["cpu"], m["gpu"], m["ram"], m["disk"]
        self._set("cpu", cpu.get("percent"), f"{fmt(cpu.get('temp_c'), ' C')}  {fmt(cpu.get('freq_mhz'), ' MHz')}")
        self._set("gpu", gpu.get("percent"), f"{fmt(gpu.get('temp_c'), ' C')}  {gpu.get('name') or ''}")
        self._set("ram", ram.get("percent"), f"{human_bytes(ram.get('used'))} / {human_bytes(ram.get('total'))}")
        self._set("disk", disk.get("system_percent"), f"busy {fmt(disk.get('busy_percent'), '%')}")
        self.cpu_spark.push(cpu.get("percent"))
        self.ram_spark.push(ram.get("percent"))
        net, bat, sysm = m["network"], m["battery"], m["system"]
        up = sysm.get("uptime_s")
        lines = [
            f"Network: down {human_bytes(net.get('down_bps'))}/s, up {human_bytes(net.get('up_bps'))}/s, "
            f"{'connected' if net.get('connected') else 'not connected' if net.get('connected') is not None else 'status unknown'}",
            f"Battery: " + (f"{bat['percent']:.0f}% ({'charging' if bat.get('charging') else 'on battery'})"
                            if bat.get("present") else "no battery"),
            f"Uptime: {'n/a' if up is None else f'{int(up // 3600)}h {int(up % 3600 // 60)}m'}, "
            f"processes: {fmt(sysm.get('process_count'))}",
            f"GPU memory: {fmt(gpu.get('mem_used_mb'), ' MB')} / {fmt(gpu.get('mem_total_mb'), ' MB')}, "
            f"fan: {fmt(gpu.get('fan_rpm'), ' rpm') if gpu.get('fan_rpm') is not None else fmt(gpu.get('fan_percent'), '%')}",
            "Fans: " + (", ".join(f"{f['name']} {f['rpm']:.0f} rpm" for f in m.get("fans", [])[:4]) or "n/a"),
            f"Sensors: temperature - {m['sources'].get('temperature_status')}; GPU - {m['sources'].get('gpu')}",
        ]
        self.info.setText("\n".join(lines))

    def refresh_debug(self):
        if self._debug_idx is None:
            return
        a = self.app
        reqs = sorted(a.expressions.requests.values(), key=lambda r: -r.priority)
        lines = [f"expression: {a.expressions.current}", f"fps: {a.face.fps_actual:.0f}",
                 f"gaze mode: {a.animation.mode}   blinks: {a.animation.blink_count} "
                 f"(double {a.animation.double_blink_count})",
                 f"idle state: {a.behaviour.state}   app: {a.behaviour.process} [{a.behaviour.category}]",
                 f"preset: {a.personality.preset}", "personality:"]
        lines += [f"  {k:11s} {v:.2f}" for k, v in a.personality.vars.items()]
        lines += ["reaction levels: " + str(a.reactions.levels), "active requests:"]
        lines += [f"  p{r.priority:<3} {r.source:18s} {r.name}" for r in reqs]
        lines.append(f"monitor samples: {a.monitoring.samples_taken}")
        self.debug.setPlainText("\n".join(lines))
