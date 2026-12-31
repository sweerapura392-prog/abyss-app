import json
import threading
import time

import pytest

from abyss.awareness.foreground_window import ForegroundInfo
from abyss.core import lifecycle
from abyss.core.application import AbyssApplication
from abyss.core.state_manager import Settings
from abyss.monitoring.mock_data import MockSampler, make_snapshot


@pytest.fixture
def make_app(qapp, settings, tmp_path):
    apps = []

    def factory(snap=None, idle=None, fg=None, **kw):
        settings.set("monitoring.interval", 0.05)
        a = AbyssApplication(qapp, settings=settings, db_path=tmp_path / "a.db",
                             sampler=MockSampler([snap or make_snapshot()]), idle_getter=lambda: idle,
                             foreground_getter=fg, with_tray=False, **kw)
        apps.append(a)
        return a

    yield factory
    for a in apps:
        a.shutdown()


def spin(qapp, seconds):
    end = time.time() + seconds
    while time.time() < end:
        qapp.processEvents()
        time.sleep(0.01)


def test_app_starts_reacts_and_shuts_down_cleanly(qapp, make_app, settings):
    settings.set("thresholds.cpu_temp.dwell", 0.2)
    before = threading.active_count()
    a = make_app(snap=make_snapshot(cpu_temp=95))
    spin(qapp, 1.5)
    assert a.reactions.levels.get("cpu_temp") == 3
    assert a.expressions.current == "shocked"
    a.shutdown()
    a.shutdown()                               # idempotent
    spin(qapp, 0.2)
    assert threading.active_count() <= before
    assert not a.face.isVisible()


def test_missing_sensors_do_not_trigger_reactions(qapp, make_app):
    snap = make_snapshot(cpu_temp=None, gpu_temp=None)
    snap["gpu"]["percent"] = None
    a = make_app(snap=snap)
    spin(qapp, 0.8)
    assert a.reactions.levels.get("cpu_temp", 0) == 0 and a.reactions.levels.get("gpu_temp", 0) == 0


def test_window_is_transparent_frameless_topmost(qapp, make_app):
    from PySide6.QtCore import Qt
    a = make_app()
    f = a.face
    assert f.testAttribute(Qt.WA_TranslucentBackground)
    assert f.windowFlags() & Qt.FramelessWindowHint
    assert f.windowFlags() & Qt.WindowStaysOnTopHint
    a.settings.set("appearance.always_on_top", False)
    a.settings.set("appearance.click_through", True)
    assert not (f.windowFlags() & Qt.WindowStaysOnTopHint)
    assert f.windowFlags() & Qt.WindowTransparentForInput


def test_position_persists(qapp, make_app, settings):
    a = make_app()
    a.face.move(123, 77)
    a.face.save_position()
    assert settings.get("appearance.position") == [123, 77]


def test_idle_sleep_and_wake(qapp, make_app):
    state = {"idle": 10.0}
    a = make_app()
    a.behaviour.idle_getter = lambda: state["idle"]
    a.behaviour.check_idle()
    assert a.behaviour.state == "awake"
    state["idle"] = 400
    a.behaviour.check_idle()
    a.expressions.update(0.016)
    assert a.behaviour.state == "sleepy" and a.expressions.current == "sleepy"
    state["idle"] = 1000
    a.behaviour.check_idle()
    a.expressions.update(0.016)
    assert a.expressions.current == "sleeping" and a.speaker.quiet
    state["idle"] = 1
    a.behaviour.check_idle()
    a.expressions.update(0.016)
    assert a.behaviour.state == "awake" and a.expressions.current == "surprised"


def test_foreground_app_reaction_and_encouragement(qapp, make_app, settings):
    cur = {"info": ForegroundInfo("Code.exe")}
    a = make_app(fg=lambda: cur["info"])
    a.tracker.stable_polls = 1
    a.behaviour.check_foreground()
    a.expressions.update(0.016)
    assert a.behaviour.category == "programming"
    assert a.expressions.requests["app"].name == "focused"
    settings.set("awareness.encourage_minutes", 0.001)
    a.behaviour.state = "awake"
    spoken = []
    a.bus.subscribe("speak", spoken.append)
    time.sleep(0.2)
    a.behaviour.check_foreground()
    spin(qapp, 0.1)
    assert "praise" in [s["key"] for s in spoken]


def test_awareness_off_in_privacy_mode(qapp, make_app, settings):
    a = make_app(fg=lambda: ForegroundInfo("Code.exe"))
    a.tracker.stable_polls = 1
    settings.set("privacy.privacy_mode", True)
    a.behaviour.check_foreground()
    assert a.behaviour.process is None


def test_random_events_do_not_interrupt_important_reactions(qapp, make_app):
    a = make_app()
    assert a.behaviour.run_random("giggle")
    a.expressions.request("worried", 55, source="alert")
    assert a.behaviour.run_random("giggle") is False
    a.behaviour.set_manual_sleep(True)
    a.expressions.drop("alert")
    assert a.behaviour.run_random("giggle") is False


def test_chat_intents_and_wipe(qapp, make_app):
    a = make_app()
    replies = []
    a.bus.subscribe("speak", replies.append)
    a.submit_text("remember that my favourite colour is teal")
    a.submit_text("be sarcastic")
    spin(qapp, 0.1)
    assert a.personality.preset == "sarcastic"
    assert any("teal" in m.content for m in a.memory.list())
    a.submit_text("remember that my password is hunter2")
    assert not any("hunter2" in m.content for m in a.memory.list())
    a.wipe_data()
    assert a.memory.list() == []


def test_notification_flow_requires_opt_in(qapp, make_app, settings):
    a = make_app()
    a.notifications.ingest("Outlook", "x")
    spin(qapp, 0.1)
    assert "notify" not in a.expressions.requests
    settings.set("privacy.notifications.enabled", True)
    a.perms.set_app_rule("Outlook")
    a.notifications.ingest("Outlook", "x")
    spin(qapp, 0.1)
    assert "notify" in a.expressions.requests


def test_secret_toggles_diagnostic_tab(qapp, make_app, settings):
    a = make_app()
    a.bus.publish("secret", "diagnostic_mode")
    spin(qapp, 0.1)
    assert settings.get("system.diagnostic_mode") is True
    assert a.diagnostics._debug_idx is not None
    a.diagnostics.refresh_debug()


def test_windows_construct(qapp, make_app):
    a = make_app()
    for name in ("settings", "memories", "talk", "status", "personality", "privacy", "voice", "appearance", "commands"):
        a.open_window(name)
    a.show_menu()
    a.menu.hide()
    s = a._windows["settings"]
    assert s.tabs.count() == 8
    a.submit_text("hello")
    spin(qapp, 0.1)


def test_voice_unavailable_is_graceful(qapp, make_app, settings):
    a = make_app()
    assert a.voice.start_listening() is False        # voice disabled
    settings.set("voice.enabled", True)
    assert a.voice.start_listening() is False        # no mic permission
    assert "Privacy" in a.voice.audio.error
    settings.set("privacy.microphone", True)
    ok = a.voice.start_listening()
    if not a.voice.audio.available():
        assert ok is False and "sounddevice" in a.voice.audio.error
    a.voice.stop_listening()
    assert a.voice.tts.speak("hi") in (True, False)


def test_settings_roundtrip_and_corruption(tmp_path):
    p = tmp_path / "s.json"
    s = Settings(path=p)
    s.set("appearance.size", 1.5)
    s.save()
    assert Settings(path=p).get("appearance.size") == 1.5
    p.write_text("{ not json")
    s2 = Settings(path=p)
    assert s2.get("appearance.size") == 1.0 and (tmp_path / "s.json.bak").exists()


def test_settings_import_ignores_bad_types_and_unknown_keys(tmp_path, settings):
    f = tmp_path / "in.json"
    f.write_text(json.dumps({"appearance": {"size": "huge", "glow": 1.7, "evil": 1}, "nope": {"a": 1}}))
    settings.import_from(f)
    assert settings.get("appearance.glow") == 1.7 and settings.get("appearance.size") == 1.0
    assert settings.get("nope") is None
    out = tmp_path / "out.json"
    settings.export_to(out)
    assert json.loads(out.read_text())["appearance"]["glow"] == 1.7


def test_privacy_defaults_are_conservative(settings):
    assert settings.get("privacy.microphone") is False
    assert settings.get("privacy.notifications.enabled") is False
    assert settings.get("ai.enabled") is False and settings.get("voice.enabled") is False
    assert settings.get("system.start_with_windows") is False and settings.get("system.auto_updates") is False
    assert settings.get("awareness.use_window_titles") is False and settings.get("awareness.track_usage") is False
    assert settings.get("ai.host").startswith("http://127.0.0.1")


def test_crash_record_roundtrip(tmp_path):
    lifecycle.crash_file().write_text(json.dumps({"ts": 1, "trace": "boom"}))
    assert lifecycle.take_crash_report()["trace"] == "boom"
    assert lifecycle.take_crash_report() is None


def test_shutdown_registry_continues_after_failure():
    r, order = lifecycle.ShutdownRegistry(), []
    r.add("a", lambda: order.append("a"))
    r.add("bad", lambda: 1 / 0)
    r.add("c", lambda: order.append("c"))
    r.run()
    assert order == ["c", "a"]


def test_long_running_stability(qapp, make_app, settings):
    """Accelerated soak: many frames, random events and metrics with no exceptions or thread growth."""
    a = make_app(snap=make_snapshot(cpu=97, ram=93, battery=15, charging=False))
    base = threading.active_count()
    end = time.time() + 4
    n = 0
    while time.time() < end:
        a.behaviour.run_random(a.personality.random_event())
        a.face._frame()
        a.face.grab()
        qapp.processEvents()
        n += 1
    assert n > 20 and threading.active_count() <= base
    for v in a.expressions.params.values():
        assert v == v           # no NaN
