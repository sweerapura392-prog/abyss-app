"""GPU metrics through NVML (NVIDIA). Other vendors get temperature/fan via LibreHardwareMonitor
(passed in from the temperature monitor); load/VRAM stay None where no supported API exists."""
import logging

log = logging.getLogger(__name__)


class GpuMonitor:
    def __init__(self, use_nvml=True):
        self.nvml = None
        self.handle = None
        self.name = None
        self.status = "no GPU sensor"
        if use_nvml:
            self._init_nvml()

    def _init_nvml(self):
        try:
            import pynvml
            pynvml.nvmlInit()
            if pynvml.nvmlDeviceGetCount() < 1:
                self.status = "NVML found no device"
                return
            self.nvml = pynvml
            self.handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            name = pynvml.nvmlDeviceGetName(self.handle)
            self.name = name.decode() if isinstance(name, bytes) else str(name)
            self.status = "NVML"
        except Exception as e:
            self.nvml = None
            self.status = f"NVML unavailable ({type(e).__name__})"

    def sample(self, temps=None):
        out = {"name": self.name, "percent": None, "temp_c": None, "mem_used_mb": None, "mem_total_mb": None,
               "mem_percent": None, "fan_rpm": None, "fan_percent": None, "source": None}
        n = self.nvml
        if n and self.handle:
            out["source"] = "NVML"
            try:
                out["percent"] = float(n.nvmlDeviceGetUtilizationRates(self.handle).gpu)
            except Exception:
                pass
            try:
                out["temp_c"] = float(n.nvmlDeviceGetTemperature(self.handle, n.NVML_TEMPERATURE_GPU))
            except Exception:
                pass
            try:
                mem = n.nvmlDeviceGetMemoryInfo(self.handle)
                out["mem_used_mb"] = mem.used / 1048576
                out["mem_total_mb"] = mem.total / 1048576
                out["mem_percent"] = 100.0 * mem.used / mem.total if mem.total else None
            except Exception:
                pass
            try:
                out["fan_percent"] = float(n.nvmlDeviceGetFanSpeed(self.handle))
            except Exception:
                pass
        if temps:
            if out["temp_c"] is None and temps.get("gpu_temp") is not None:
                out["temp_c"] = temps["gpu_temp"]
                out["source"] = out["source"] or temps.get("source")
            if temps.get("gpu_fan_rpm") is not None:
                out["fan_rpm"] = temps["gpu_fan_rpm"]
        return out

    def shutdown(self):
        if self.nvml:
            try:
                self.nvml.nvmlShutdown()
            except Exception:
                pass
