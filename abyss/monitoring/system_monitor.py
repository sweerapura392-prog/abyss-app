import time

import psutil


class SystemMonitor:
    def sample(self):
        out = {"uptime_s": None, "process_count": None}
        try:
            out["uptime_s"] = max(0.0, time.time() - psutil.boot_time())
        except Exception:
            pass
        try:
            out["process_count"] = len(psutil.pids())
        except Exception:
            pass
        return out
