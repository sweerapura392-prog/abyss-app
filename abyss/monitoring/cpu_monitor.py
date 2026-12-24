import logging
from collections import deque

import psutil

log = logging.getLogger(__name__)


class CpuMonitor:
    def __init__(self):
        self._hist = deque(maxlen=20)
        psutil.cpu_percent(interval=None)
        psutil.cpu_percent(interval=None, percpu=True)

    def sample(self):
        out = {"percent": None, "per_core": [], "freq_mhz": None, "cores": psutil.cpu_count(logical=True),
               "trend": None, "temp_c": None}
        try:
            out["percent"] = psutil.cpu_percent(interval=None)
            out["per_core"] = psutil.cpu_percent(interval=None, percpu=True)
            self._hist.append(out["percent"])
        except Exception:
            log.debug("cpu_percent failed", exc_info=True)
        try:
            f = psutil.cpu_freq()
            if f and f.current:
                out["freq_mhz"] = round(f.current, 0)
        except Exception:
            pass
        h = list(self._hist)
        if len(h) >= 10:
            out["trend"] = round(sum(h[-5:]) / 5 - sum(h[-10:-5]) / 5, 1)
        return out
