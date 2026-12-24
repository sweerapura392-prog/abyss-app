import psutil


class BatteryMonitor:
    def sample(self):
        try:
            b = psutil.sensors_battery()
        except Exception:
            b = None
        if b is None:
            return {"present": False, "percent": None, "charging": None, "secs_left": None}
        secs = b.secsleft if isinstance(b.secsleft, (int, float)) and b.secsleft >= 0 else None
        return {"present": True, "percent": float(b.percent), "charging": bool(b.power_plugged), "secs_left": secs}
