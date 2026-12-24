"""Dependency and environment diagnostics: python -m abyss.tools.setup_check"""
import importlib
import os
import platform
import sys

CHECKS = [
    ("PySide6", "PySide6", True, "pip install PySide6"),
    ("psutil", "psutil", True, "pip install psutil"),
    ("numpy", "numpy", True, "pip install numpy"),
    ("pywin32 (Windows APIs, SAPI voice, LibreHardwareMonitor)", "win32com.client", os.name == "nt", "pip install pywin32"),
    ("nvidia-ml-py (NVIDIA GPU)", "pynvml", False, "pip install nvidia-ml-py"),
    ("sounddevice (microphone)", "sounddevice", False, "pip install sounddevice"),
    ("faster-whisper (speech recognition)", "faster_whisper", False, "pip install faster-whisper"),
    ("winsdk (notification listener)", "winsdk", False, "pip install winsdk"),
]


def run(out=print):
    problems = 0
    out(f"Python {platform.python_version()} on {platform.platform()}")
    if sys.version_info < (3, 12):
        out("  [!] Python 3.12 or newer is required")
        problems += 1
    for label, mod, required, hint in CHECKS:
        try:
            importlib.import_module(mod)
            out(f"  [ok]  {label}")
        except Exception:
            tag = "FAIL" if required else "optional"
            out(f"  [{tag}] {label}  ->  {hint}")
            problems += 1 if required else 0
    try:
        from ..intelligence.ollama_client import OllamaClient
        c = OllamaClient()
        out(f"  [{'ok' if c.is_installed() else 'info'}]  Ollama installed: {c.is_installed()}")
        running = c.is_running()
        out(f"  [{'ok' if running else 'info'}]  Ollama running: {running}")
        if running:
            out("        models: " + (", ".join(m['name'] for m in c.list_models()) or "none"))
    except Exception as e:
        out(f"  [info] Ollama check failed: {e}")
    try:
        from ..monitoring.temperature_monitor import TemperatureMonitor
        t = TemperatureMonitor()
        r = t.sample()
        out(f"  [info] Temperatures: cpu={r['cpu_temp']} gpu={r['gpu_temp']} ({t.status})")
    except Exception as e:
        out(f"  [info] Temperature check failed: {e}")
    try:
        import sounddevice as sd
        out(f"  [info] Audio input devices: {[d['name'] for d in sd.query_devices() if d['max_input_channels'] > 0][:4]}")
    except Exception:
        pass
    out("All required dependencies present." if not problems else f"{problems} required problem(s) found.")
    return problems


if __name__ == "__main__":
    sys.exit(1 if run() else 0)
