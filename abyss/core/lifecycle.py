"""Logging, crash recovery, single-instance lock, autostart and shutdown ordering."""
import json
import logging
import logging.handlers
import os
import subprocess
import sys
import threading
import time
import traceback

from .paths import data_dir, root_dir

log = logging.getLogger(__name__)
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "ProjectAbyss"


def setup_logging(level="INFO", to_file=True):
    root = logging.getLogger()
    root.setLevel(getattr(logging, str(level).upper(), logging.INFO))
    for h in list(root.handlers):
        root.removeHandler(h)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.addHandler(sh)
    if to_file:
        try:
            logdir = data_dir() / "logs"
            logdir.mkdir(exist_ok=True)
            fh = logging.handlers.RotatingFileHandler(
                logdir / "abyss.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
            fh.setFormatter(fmt)
            root.addHandler(fh)
        except OSError:
            pass


def crash_file():
    return data_dir() / "crash.json"


def install_excepthooks():
    def record(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log.critical("unhandled exception:\n%s", text)
        try:
            crash_file().write_text(json.dumps({"ts": time.time(), "trace": text}), "utf-8")
        except OSError:
            pass

    def sys_hook(t, e, tb):
        record(t, e, tb)

    def thread_hook(args):
        record(args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = sys_hook
    threading.excepthook = thread_hook


def take_crash_report():
    """Return and clear the previous crash record, if any (crash recovery)."""
    p = crash_file()
    if not p.exists():
        return None
    try:
        rec = json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        rec = {"ts": time.time(), "trace": "unreadable crash record"}
    try:
        p.unlink()
    except OSError:
        pass
    return rec


class SingleInstance:
    def __init__(self, name="abyss"):
        from PySide6.QtCore import QLockFile
        self._lock = QLockFile(str(data_dir() / f"{name}.lock"))
        self._lock.setStaleLockTime(5000)

    def acquire(self) -> bool:
        return self._lock.tryLock(100)

    def release(self):
        self._lock.unlock()


class ShutdownRegistry:
    """Callbacks run in reverse registration order; one failing never blocks the rest."""

    def __init__(self):
        self._fns = []

    def add(self, name, fn):
        self._fns.append((name, fn))

    def run(self):
        while self._fns:
            name, fn = self._fns.pop()
            try:
                fn()
            except Exception:
                log.exception("shutdown step %r failed", name)


def _run_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pyw):
        exe = pyw
    return f'"{exe}" "{root_dir() / "main.py"}"'


def set_autostart(enabled: bool) -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, _run_command())
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        log.exception("could not change autostart")
        return False


def autostart_enabled() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except Exception:
        return False


def supervise(extra_args=(), max_restarts=3, window=120.0) -> int:
    """Run the app in a child process and restart it if it crashes."""
    starts = []
    while True:
        now = time.monotonic()
        starts = [t for t in starts if now - t < window]
        if len(starts) > max_restarts:
            log.error("application keeps crashing; giving up")
            return 1
        starts.append(now)
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--child", *extra_args]
        else:
            cmd = [sys.executable, str(root_dir() / "main.py"), "--child", *extra_args]
        code = subprocess.call(cmd)
        if code in (0, 2):  # clean exit / single-instance refusal
            return code
        log.warning("child exited with code %s; restarting", code)
        time.sleep(1.0)
