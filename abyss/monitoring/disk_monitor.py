import logging
import os
import time

import psutil

log = logging.getLogger(__name__)


class _PdhBusy:
    """Windows '% Disk Time' via PDH (English counter names, so locale-independent)."""

    def __init__(self):
        self.q = self.c = None
        if os.name != "nt":
            return
        try:
            import win32pdh
            self.w = win32pdh
            self.q = win32pdh.OpenQuery()
            self.c = win32pdh.AddEnglishCounter(self.q, r"\PhysicalDisk(_Total)\% Disk Time")
            win32pdh.CollectQueryData(self.q)
        except Exception:
            self.q = self.c = None

    def read(self):
        if not self.q:
            return None
        try:
            self.w.CollectQueryData(self.q)
            _, v = self.w.GetFormattedCounterValue(self.c, self.w.PDH_FMT_DOUBLE)
            return max(0.0, min(100.0, v))
        except Exception:
            return None


class DiskMonitor:
    def __init__(self):
        self._prev = None
        self._pdh = _PdhBusy()

    def sample(self):
        drives = []
        try:
            parts = psutil.disk_partitions(all=False)
        except Exception:
            parts = []
        for p in parts:
            if "cdrom" in (p.opts or "") or not p.fstype:
                continue
            try:
                u = psutil.disk_usage(p.mountpoint)
                drives.append({"mount": p.mountpoint, "total": u.total, "used": u.used, "free": u.free,
                               "percent": u.percent})
            except Exception:
                continue
        root = (os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else "/"
        sys_pct = None
        for d in drives:
            if d["mount"].upper() == root.upper():
                sys_pct = d["percent"]
        if sys_pct is None and drives:
            sys_pct = drives[0]["percent"]
        out = {"drives": drives, "system_percent": sys_pct, "read_bps": None, "write_bps": None,
               "busy_percent": None}
        try:
            io = psutil.disk_io_counters()
            now = time.monotonic()
            if io is not None:
                if self._prev:
                    dt = now - self._prev[0]
                    if dt > 0:
                        out["read_bps"] = max(0.0, (io.read_bytes - self._prev[1]) / dt)
                        out["write_bps"] = max(0.0, (io.write_bytes - self._prev[2]) / dt)
                        bt = getattr(io, "busy_time", None)
                        if bt is not None and self._prev[3] is not None:
                            out["busy_percent"] = max(0.0, min(100.0, (bt - self._prev[3]) / (dt * 10.0)))
                self._prev = (now, io.read_bytes, io.write_bytes, getattr(io, "busy_time", None))
        except Exception:
            pass
        if out["busy_percent"] is None:
            out["busy_percent"] = self._pdh.read()
        return out
