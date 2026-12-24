"""Foreground application and system idle time via the Win32 API (ctypes, no extra packages).
Only the process name is read by default; the window title is read only when allowed."""
import ctypes
import logging
import os
import time
from dataclasses import dataclass
from typing import Optional

import psutil

log = logging.getLogger(__name__)
_IS_WIN = os.name == "nt"


@dataclass
class ForegroundInfo:
    process: str
    exe_path: Optional[str] = None
    title: Optional[str] = None
    fullscreen: bool = False
    pid: int = 0


if _IS_WIN:
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]


def idle_seconds() -> Optional[float]:
    """Seconds since the last keyboard/mouse input (system-wide timestamp only; no keystrokes read)."""
    if not _IS_WIN:
        return None
    try:
        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        return max(0.0, (kernel32.GetTickCount() - info.dwTime) / 1000.0)
    except Exception:
        return None


def _is_fullscreen(hwnd) -> bool:
    try:
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        mon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(mon, ctypes.byref(mi))
        m = mi.rcMonitor
        return (rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom)
    except Exception:
        return False


def get_foreground(read_title=False) -> Optional[ForegroundInfo]:
    if not _IS_WIN:
        return None
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value or pid.value == os.getpid():
            return None
        proc = psutil.Process(pid.value)
        name = proc.name()
        try:
            exe = proc.exe()
        except (psutil.AccessDenied, psutil.ZombieProcess):
            exe = None
        title = None
        if read_title:
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            title = buf.value
        return ForegroundInfo(name, exe, title, _is_fullscreen(hwnd), pid.value)
    except (psutil.Error, OSError):
        return None
    except Exception:
        log.debug("foreground query failed", exc_info=True)
        return None


class ForegroundTracker:
    """Debounces foreground changes: a new app must stay in front for `stable_polls` polls."""

    def __init__(self, getter=get_foreground, stable_polls=2):
        self.getter = getter
        self.stable_polls = stable_polls
        self.current: Optional[ForegroundInfo] = None
        self._cand = None
        self._count = 0
        self._last_poll = time.monotonic()

    def poll(self, read_title=False):
        """Returns (info, changed)."""
        now = time.monotonic()
        elapsed, self._last_poll = now - self._last_poll, now
        info = self.getter(read_title) if self.getter is get_foreground else self.getter()
        name = info.process.lower() if info else None
        cur = self.current.process.lower() if self.current else None
        if name == cur:
            self._cand, self._count = None, 0
            if info:
                self.current = info
            return self.current, False, elapsed
        if name == self._cand:
            self._count += 1
        else:
            self._cand, self._count = name, 1
        if self._count >= self.stable_polls:
            self.current, self._cand, self._count = info, None, 0
            return self.current, True, elapsed
        return self.current, False, elapsed
