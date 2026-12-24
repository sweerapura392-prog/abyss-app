"""Temperatures and fan speeds. Sources, in order: LibreHardwareMonitor (WMI, Windows) and
psutil sensors (Linux/macOS). If nothing reports, values are None; nothing is ever invented."""
import logging
import math
import os
import time

import psutil

log = logging.getLogger(__name__)
_com_ready = False


def _valid_temp(v):
    """0 or negative readings from LHM mean 'sensor not supported', not a real temperature."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or v <= 0 or v > 150:
        return None
    return v


def parse_lhm_sensors(rows):
    """rows: iterable of dicts(name, type, value, identifier). Returns the sensor summary."""
    cpu_t, gpu_t, fans, gpu_fan = {}, {}, [], None
    for r in rows:
        ident = (r.get("identifier") or "").lower()
        name = r.get("name") or ""
        typ = (r.get("type") or "")
        val = r.get("value")
        if typ == "Temperature":
            v = _valid_temp(val)
            if v is None:
                continue
            if ident.startswith(("/intelcpu", "/amdcpu")):
                cpu_t[name] = v
            elif ident.startswith("/gpu"):
                gpu_t[name] = v
        elif typ == "Fan":
            try:
                rpm = float(val)
            except (TypeError, ValueError):
                continue
            if math.isnan(rpm) or rpm < 0:
                continue
            fans.append({"name": name, "rpm": rpm})
            if ident.startswith("/gpu"):
                gpu_fan = rpm if gpu_fan is None else max(gpu_fan, rpm)

    def pick(d, prefs):
        for p in prefs:
            for k, v in d.items():
                if p.lower() in k.lower():
                    return v
        return max(d.values()) if d else None

    return {"cpu_temp": pick(cpu_t, ["package", "tctl", "tdie", "average", "cpu"]),
            "gpu_temp": pick(gpu_t, ["gpu core", "core", "gpu"]),
            "gpu_fan_rpm": gpu_fan, "fans": fans}


class LibreHardwareMonitorSource:
    NAMESPACE = r"root\LibreHardwareMonitor"

    def __init__(self):
        self._svc = None
        self._next_try = 0.0
        self.status = "not queried"

    def _connect(self):
        global _com_ready
        import pythoncom
        import win32com.client
        if not _com_ready:
            pythoncom.CoInitialize()
            _com_ready = True
        loc = win32com.client.Dispatch("WbemScripting.SWbemLocator")
        return loc.ConnectServer(".", self.NAMESPACE)

    def read(self):
        if os.name != "nt":
            self.status = "LibreHardwareMonitor is Windows-only"
            return None
        now = time.monotonic()
        if self._svc is None:
            if now < self._next_try:
                return None
            try:
                self._svc = self._connect()
            except Exception:
                self._next_try = now + 30
                self.status = "LibreHardwareMonitor is not running (start it to enable temperatures/fans)"
                return None
        try:
            items = self._svc.ExecQuery("SELECT Name, SensorType, Value, Identifier FROM Sensor "
                                        "WHERE SensorType='Temperature' OR SensorType='Fan'")
            rows = [{"name": i.Name, "type": i.SensorType, "value": i.Value, "identifier": i.Identifier}
                    for i in items]
            self.status = "LibreHardwareMonitor"
            return parse_lhm_sensors(rows)
        except Exception:
            self._svc = None
            self._next_try = now + 15
            self.status = "LibreHardwareMonitor connection lost"
            return None


class TemperatureMonitor:
    def __init__(self, use_lhm=True):
        self.lhm = LibreHardwareMonitorSource() if use_lhm else None
        self.status = "unavailable"
        self.source = None

    def sample(self):
        out = {"cpu_temp": None, "gpu_temp": None, "gpu_fan_rpm": None, "fans": [], "source": None}
        if self.lhm is not None:
            r = self.lhm.read()
            self.status = self.lhm.status
            if r and (r["cpu_temp"] is not None or r["gpu_temp"] is not None or r["fans"]):
                out.update(r)
                out["source"] = "LibreHardwareMonitor"
        if out["cpu_temp"] is None and hasattr(psutil, "sensors_temperatures"):
            try:
                temps = psutil.sensors_temperatures() or {}
                for key in ("coretemp", "k10temp", "cpu_thermal", "zenpower"):
                    if key in temps and temps[key]:
                        vals = [_valid_temp(t.current) for t in temps[key]]
                        vals = [v for v in vals if v is not None]
                        if vals:
                            out["cpu_temp"] = max(vals)
                            out["source"] = out["source"] or "psutil"
                            break
            except Exception:
                pass
        if not out["fans"] and hasattr(psutil, "sensors_fans"):
            try:
                for name, lst in (psutil.sensors_fans() or {}).items():
                    for f in lst:
                        out["fans"].append({"name": f.label or name, "rpm": float(f.current)})
            except Exception:
                pass
        self.source = out["source"]
        return out
