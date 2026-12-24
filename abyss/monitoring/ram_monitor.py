import psutil


def pressure_label(percent):
    if percent is None:
        return None
    if percent < 60:
        return "low"
    if percent < 80:
        return "normal"
    if percent < 92:
        return "high"
    return "critical"


class RamMonitor:
    def sample(self):
        vm = psutil.virtual_memory()
        try:
            swap = psutil.swap_memory().percent
        except Exception:
            swap = None
        pct = float(vm.percent)
        label = pressure_label(pct)
        if swap is not None and swap > 80 and label in ("normal", "high"):
            label = "high" if label == "normal" else "critical"
        return {"total": vm.total, "available": vm.available, "used": vm.total - vm.available,
                "percent": pct, "pressure": label, "swap_percent": swap}
