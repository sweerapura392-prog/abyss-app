"""Scripted sensor data so every code path can be exercised on machines without sensors."""
import time


def make_snapshot(cpu=20.0, cpu_temp=45.0, ram=40.0, gpu=10.0, gpu_temp=40.0, battery=None, charging=None,
                  down=1000.0, up=500.0, connected=True):
    return {
        "ts": time.time(),
        "cpu": {"percent": cpu, "per_core": [cpu] * 4, "freq_mhz": 3200.0, "cores": 4, "trend": 0.0,
                "temp_c": cpu_temp},
        "gpu": {"name": "Mock GPU", "percent": gpu, "temp_c": gpu_temp, "mem_used_mb": 1024.0,
                "mem_total_mb": 8192.0, "mem_percent": 12.5, "fan_rpm": None, "fan_percent": None,
                "source": "mock"},
        "ram": {"total": 16 * 2**30, "available": 8 * 2**30, "used": 8 * 2**30, "percent": ram,
                "pressure": "normal", "swap_percent": 1.0},
        "disk": {"drives": [{"mount": "C:\\", "total": 10**12, "used": 4 * 10**11, "free": 6 * 10**11,
                             "percent": 40.0}], "system_percent": 40.0, "read_bps": 0.0, "write_bps": 0.0,
                 "busy_percent": None},
        "network": {"down_bps": down, "up_bps": up, "recv_total": 10**9, "sent_total": 10**8,
                    "connected": connected},
        "battery": {"present": battery is not None, "percent": battery, "charging": charging, "secs_left": None},
        "system": {"uptime_s": 3600.0, "process_count": 200},
        "fans": [],
        "sources": {"temperature": "mock", "temperature_status": "mock", "gpu": "mock"},
    }


class MockSampler:
    """Callable sampler yielding scripted snapshots; the last one repeats. Use `None` values to
    simulate unavailable sensors."""

    def __init__(self, script=None):
        self.script = list(script or [make_snapshot()])
        self.i = 0
        self.closed = False

    def __call__(self):
        snap = self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        snap = dict(snap)
        snap["ts"] = time.time()
        return snap

    def close(self):
        self.closed = True
