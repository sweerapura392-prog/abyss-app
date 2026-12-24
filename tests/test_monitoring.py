import threading
import time

from abyss.monitoring.mock_data import MockSampler, make_snapshot
from abyss.monitoring.monitoring_manager import MonitoringManager, SystemSampler
from abyss.monitoring.ram_monitor import pressure_label
from abyss.monitoring.temperature_monitor import TemperatureMonitor, parse_lhm_sensors


ROWS = [
    {"name": "CPU Package", "type": "Temperature", "value": 61.0, "identifier": "/intelcpu/0/temperature/17"},
    {"name": "Core #1", "type": "Temperature", "value": 55.0, "identifier": "/intelcpu/0/temperature/0"},
    {"name": "GPU Core", "type": "Temperature", "value": 48.0, "identifier": "/gpu-nvidia/0/temperature/0"},
    {"name": "Bogus", "type": "Temperature", "value": 0.0, "identifier": "/amdcpu/0/temperature/3"},
    {"name": "CPU Fan", "type": "Fan", "value": 1200.0, "identifier": "/lpc/nct/0/fan/1"},
    {"name": "GPU Fan", "type": "Fan", "value": 0.0, "identifier": "/gpu-nvidia/0/fan/0"},
    {"name": "Broken", "type": "Temperature", "value": None, "identifier": "/intelcpu/0/temperature/9"},
]


def test_lhm_parsing_prefers_package_ignores_zero_and_none():
    r = parse_lhm_sensors(ROWS)
    assert r["cpu_temp"] == 61.0 and r["gpu_temp"] == 48.0
    assert r["gpu_fan_rpm"] == 0.0            # a stopped fan is a real 0, not "unavailable"
    assert len(r["fans"]) == 2


def test_lhm_parsing_with_no_sensors_returns_none_not_zero():
    r = parse_lhm_sensors([])
    assert r["cpu_temp"] is None and r["gpu_temp"] is None and r["fans"] == []
    r = parse_lhm_sensors([{"name": "x", "type": "Temperature", "value": 0, "identifier": "/intelcpu/0/t/1"}])
    assert r["cpu_temp"] is None


def test_temperature_never_invented(monkeypatch):
    import psutil
    monkeypatch.setattr(psutil, "sensors_temperatures", lambda: {}, raising=False)
    t = TemperatureMonitor(use_lhm=True)
    out = t.sample()
    assert out["cpu_temp"] is None and out["gpu_temp"] is None and out["source"] is None


def test_real_sampler_shape_and_unavailable_values():
    s = SystemSampler()
    s()
    time.sleep(0.2)
    snap = s()
    for k in ("cpu", "gpu", "ram", "disk", "network", "battery", "system", "fans", "sources"):
        assert k in snap
    assert 0 <= snap["ram"]["percent"] <= 100
    assert snap["cpu"]["percent"] is not None and len(snap["cpu"]["per_core"]) >= 1
    assert snap["gpu"]["percent"] is None or 0 <= snap["gpu"]["percent"] <= 100
    assert snap["battery"]["present"] in (True, False)
    if not snap["battery"]["present"]:
        assert snap["battery"]["percent"] is None
    s.close()


def test_pressure_labels():
    assert [pressure_label(x) for x in (10, 70, 85, 95, None)] == ["low", "normal", "high", "critical", None]


def test_failing_sensor_does_not_break_snapshot():
    s = SystemSampler()

    def boom():
        raise RuntimeError("sensor died")
    s.ram.sample = boom
    snap = s()
    assert snap["ram"] == {"percent": None}
    s.close()


def test_manager_thread_publishes_history_and_stops_cleanly(settings):
    settings.set("monitoring.interval", 0.05)
    before = threading.active_count()
    mm = MonitoringManager(settings, sampler=MockSampler([make_snapshot(cpu=10), make_snapshot(cpu=90)]))
    mm.start()
    time.sleep(0.5)
    mm.stop()
    assert mm.samples_taken >= 5 and len(mm.history) == mm.samples_taken
    assert mm.latest()["cpu"]["percent"] == 90
    assert threading.active_count() <= before
    assert mm.sampler.closed


def test_long_running_stability_no_thread_or_history_growth(settings):
    settings.set("monitoring.interval", 0.05)
    settings.set("monitoring.history_samples", 50)
    mm = MonitoringManager(settings, sampler=MockSampler())
    base = threading.active_count()
    for _ in range(3):                         # start/stop cycles
        mm.start()
        time.sleep(0.4)
        mm.stop()
    mm.start()
    time.sleep(1.5)
    assert threading.active_count() == base + 1
    assert len(mm.history) <= 50
    mm.stop()
    assert threading.active_count() == base


def test_history_written_in_batches(settings, tmp_path):
    from abyss.memory.database import Database
    from abyss.memory.memory_manager import MemoryManager
    settings.set("monitoring.interval", 0.02)
    settings.set("monitoring.db_history_interval", 0.3)
    mem = MemoryManager(Database(tmp_path / "m.db"))
    mm = MonitoringManager(settings, sampler=MockSampler(), memory=mem)
    mm.start()
    time.sleep(1.0)
    mm.stop()
    rows = mem.stats_since(5)
    assert 1 <= len(rows) <= 4 and rows[0]["gpu_temp"] == 40.0   # ~50 samples, only a handful of writes
