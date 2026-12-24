"""Background sampling thread. Publishes a snapshot dict on the bus; keeps a ring buffer for
the diagnostics graphs and periodically writes averaged history to SQLite."""
import logging
import threading
import time
from collections import deque

from .battery_monitor import BatteryMonitor
from .cpu_monitor import CpuMonitor
from .disk_monitor import DiskMonitor
from .gpu_monitor import GpuMonitor
from .network_monitor import NetworkMonitor
from .ram_monitor import RamMonitor
from .system_monitor import SystemMonitor
from .temperature_monitor import TemperatureMonitor

log = logging.getLogger(__name__)


def _guard(fn, default):
    try:
        return fn()
    except Exception:
        log.debug("sensor failed", exc_info=True)
        return default


class SystemSampler:
    """Collects every sensor into one snapshot. Any sensor can fail independently."""

    def __init__(self, settings=None):
        g = (lambda k, d: settings.get(k, d)) if settings else (lambda k, d: d)
        self.cpu = CpuMonitor()
        self.ram = RamMonitor()
        self.temp = TemperatureMonitor(use_lhm=g("monitoring.use_librehardwaremonitor", True))
        self.gpu = GpuMonitor(use_nvml=g("monitoring.use_nvml", True))
        self.disk = DiskMonitor()
        self.net = NetworkMonitor()
        self.battery = BatteryMonitor()
        self.system = SystemMonitor()

    def __call__(self):
        temps = _guard(self.temp.sample, {"cpu_temp": None, "gpu_temp": None, "gpu_fan_rpm": None,
                                          "fans": [], "source": None})
        cpu = _guard(self.cpu.sample, {"percent": None, "per_core": [], "freq_mhz": None, "cores": None,
                                       "trend": None, "temp_c": None})
        cpu["temp_c"] = temps.get("cpu_temp")
        gpu = _guard(lambda: self.gpu.sample(temps), {"name": None, "percent": None, "temp_c": None})
        return {
            "ts": time.time(), "cpu": cpu, "gpu": gpu,
            "ram": _guard(self.ram.sample, {"percent": None}),
            "disk": _guard(self.disk.sample, {"drives": [], "system_percent": None}),
            "network": _guard(self.net.sample, {"down_bps": None, "up_bps": None, "connected": None}),
            "battery": _guard(self.battery.sample, {"present": False, "percent": None, "charging": None}),
            "system": _guard(self.system.sample, {"uptime_s": None, "process_count": None}),
            "fans": temps.get("fans", []),
            "sources": {"temperature": temps.get("source"), "temperature_status": self.temp.status,
                        "gpu": self.gpu.status},
        }

    def close(self):
        self.gpu.shutdown()


class MonitoringManager:
    def __init__(self, settings, bus=None, sampler=None, memory=None):
        self.settings = settings
        self.bus = bus
        self.memory = memory
        self.sampler = sampler or SystemSampler(settings)
        self.history = deque(maxlen=int(settings.get("monitoring.history_samples", 300)))
        self._latest = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._acc = []
        self._last_db = time.monotonic()
        self.samples_taken = 0

    @property
    def interval(self):
        return max(0.05, float(self.settings.get("monitoring.interval", 2.0)))

    def latest(self):
        with self._lock:
            return self._latest

    def sample_once(self):
        snap = self.sampler()
        with self._lock:
            self._latest = snap
            self.history.append(snap)
        self.samples_taken += 1
        self._accumulate(snap)
        if self.bus is not None:
            self.bus.publish("metrics", snap)
        return snap

    def _accumulate(self, s):
        self._acc.append(s)
        every = float(self.settings.get("monitoring.db_history_interval", 60))
        if self.memory is None or time.monotonic() - self._last_db < every:
            return
        self._last_db = time.monotonic()

        def avg(get):
            vals = [v for v in (get(x) for x in self._acc) if v is not None]
            return sum(vals) / len(vals) if vals else None

        row = {"cpu": avg(lambda x: x["cpu"].get("percent")), "ram": avg(lambda x: x["ram"].get("percent")),
               "gpu": avg(lambda x: x["gpu"].get("percent")), "cpu_temp": avg(lambda x: x["cpu"].get("temp_c")),
               "gpu_temp": avg(lambda x: x["gpu"].get("temp_c")),
               "disk": avg(lambda x: x["disk"].get("system_percent")),
               "net_down": avg(lambda x: x["network"].get("down_bps")),
               "net_up": avg(lambda x: x["network"].get("up_bps"))}
        self._acc = []
        try:
            self.memory.add_stats(row)
        except Exception:
            log.exception("could not store stats history")

    def _run(self):
        while not self._stop.is_set():
            t0 = time.monotonic()
            try:
                self.sample_once()
            except Exception:
                log.exception("monitoring sample failed")
            self._stop.wait(max(0.01, self.interval - (time.monotonic() - t0)))

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="abyss-monitor", daemon=True)
        self._thread.start()

    def stop(self, timeout=3.0):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)
            alive = self._thread.is_alive()
            self._thread = None
            if alive:
                log.warning("monitor thread did not stop in time")
        close = getattr(self.sampler, "close", None)
        if close:
            close()
