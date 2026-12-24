"""What the creature does on its own: reacting to system state (with hysteresis, dwell times and
cooldowns), application awareness, idle/sleep, mood baseline, random behaviour and speech."""
import logging
import random
import time

from ..awareness import foreground_window as fw
from . import achievements

log = logging.getLogger(__name__)


class LevelTracker:
    """Multi-level threshold tracker with hysteresis (`margin`) and dwell time: a level change
    only happens after the new level has been continuously indicated for `dwell` seconds."""

    def __init__(self, levels, margin=3.0, dwell=5.0, invert=False):
        self.invert = invert
        self.levels = [-l for l in levels] if invert else list(levels)
        self.margin, self.dwell = margin, dwell
        self.level = 0
        self._cand = None
        self._since = 0.0

    def update(self, value, now):
        if value is None:
            target = 0
        else:
            v = -value if self.invert else value
            target = self.level
            while target < len(self.levels) and v >= self.levels[target]:
                target += 1
            while target > 0 and v < self.levels[target - 1] - self.margin:
                target -= 1
        if target == self.level:
            self._cand = None
            return self.level
        if target != self._cand:
            self._cand, self._since = target, now
        if now - self._since >= self.dwell:
            self.level, self._cand = target, None
        return self.level


class Speaker:
    """Rate-limited speech bubbles. Emits 'speak' on the bus for the bubble/voice layers."""

    def __init__(self, personality, settings, bus=None, rng=None, clock=time.monotonic):
        self.pe, self.settings, self.bus = personality, settings, bus
        self.rng = rng or random.Random()
        self.clock = clock
        self._last_global = -1e9
        self._last_key = {}
        self.quiet = False

    def _enabled(self):
        return bool(self.settings.get("personality.speech_bubbles", True)) and not self.quiet

    def say(self, key, chance=1.0, cooldown=2.0, global_gap=0.0, force=False):
        if not self._enabled() and not force:
            return False
        now = self.clock()
        if now - self._last_key.get(key, -1e9) < cooldown:
            return False
        if now - self._last_global < global_gap:
            return False
        freq = float(self.settings.get("personality.bubble_frequency", 1.0))
        if not force and self.rng.random() > chance * min(1.0, freq):
            return False
        text = self.pe.line(key)
        if not text:
            return False
        self._last_key[key] = self._last_global = now
        if self.bus:
            self.bus.publish("speak", {"text": text, "key": key})
        return True

    def alert(self, key):
        """System alerts: long per-key cooldown and a global gap so they never nag."""
        return self.say(key, cooldown=600.0, global_gap=20.0)

    def say_text(self, text, key="text"):
        if not self._enabled():
            return False
        self._last_global = self.clock()
        if self.bus:
            self.bus.publish("speak", {"text": text, "key": key})
        return True


RULES = {
    # source: {level: (expression, priority, extra, speech_key)}
    "cpu_temp": {1: ("worried", 55, {}, "hot"), 2: ("worried", 60, {"sweat": 1.0}, "hot"),
                 3: ("shocked", 66, {"sweat": 1.0, "jitter": 0.6}, "hot")},
    "gpu_temp": {1: ("worried", 56, {"sweat": 0.6}, "hot"), 2: ("shocked", 62, {"sweat": 1.0, "jitter": 0.5}, "hot")},
    "ram_percent": {1: ("worried", 48, {}, "ram"), 2: ("overstimulated", 54, {"sweat": 0.5}, "ram")},
    "gpu_load_percent": {1: ("excited", 32, {}, None)},
    "cpu_load_percent": {1: ("focused", 30, {}, "busy"), 2: ("exhausted", 38, {"sweat": 0.5}, "busy")},
    "battery_percent": {1: ("worried", 50, {}, "low_battery"), 2: ("worried", 57, {"sweat": 0.6, "tear": 0.4}, "low_battery")},
}
ALERT_TOGGLES = {"cpu_temp": "alerts_cpu", "gpu_temp": "alerts_gpu", "gpu_load_percent": "alerts_gpu",
                 "cpu_load_percent": "alerts_cpu", "ram_percent": "alerts_ram", "battery_percent": "alerts_battery"}


class ReactionEngine:
    def __init__(self, expressions, personality, speaker, settings, clock=time.monotonic):
        self.ex, self.pe, self.speaker, self.settings, self.clock = expressions, personality, speaker, settings, clock
        self.levels = {}
        self.trackers = {}
        self._prev_charging = None
        self.rebuild()

    def rebuild(self):
        th = self.settings.get("thresholds", {}) or {}
        for key in RULES:
            c = th.get(key) or {}
            levels = c.get("levels")
            if not levels:
                continue
            old = self.trackers.get(key)
            tr = LevelTracker(levels, c.get("margin", 3), c.get("dwell", 5), c.get("invert", False))
            if old:
                tr.level = min(old.level, len(levels))
            self.trackers[key] = tr

    @property
    def system_ok(self):
        return all(v == 0 for v in self.levels.values())

    def pressure(self):
        return min(1.0, sum(self.levels.values()) / 4.0)

    def _values(self, snap):
        cpu, gpu, ram, bat = snap.get("cpu", {}), snap.get("gpu", {}), snap.get("ram", {}), snap.get("battery", {})
        battery = None
        if bat.get("present") and bat.get("percent") is not None:
            battery = 100.0 if bat.get("charging") else bat["percent"]
        return {"cpu_temp": cpu.get("temp_c"), "gpu_temp": gpu.get("temp_c"), "ram_percent": ram.get("percent"),
                "gpu_load_percent": gpu.get("percent"), "cpu_load_percent": cpu.get("percent"),
                "battery_percent": battery}

    def on_metrics(self, snap):
        now = self.clock()
        mon = self.settings.get("monitoring", {}) or {}
        values = self._values(snap)
        for key, tracker in self.trackers.items():
            enabled = mon.get(ALERT_TOGGLES.get(key, ""), True)
            level = tracker.update(values.get(key) if enabled else None, now)
            prev = self.levels.get(key, 0)
            if level == prev:
                continue
            self.levels[key] = level
            src = "sys_" + key
            if level == 0:
                self.ex.clear(src)
            else:
                expr, prio, extra, speech = RULES[key].get(level, RULES[key][max(RULES[key])])
                self.ex.request(expr, priority=prio, source=src, min_hold=4.0, extra=extra)
                if level > prev and speech:
                    self.speaker.alert(speech)
        bat = snap.get("battery", {})
        charging = bat.get("charging") if bat.get("present") else None
        if charging and self._prev_charging is False:
            self.ex.request("happy", priority=45, duration=5.0, source="charging", min_hold=3.0)
            self.speaker.say("charging", cooldown=600.0, global_gap=10.0)
        if charging is not None:
            self._prev_charging = charging


class BehaviourEngine:
    def __init__(self, settings, expressions, animation, personality, speaker, reactions, memory, bus,
                 scheduler, classifier, tracker, permissions, interaction=None, rng=None,
                 idle_getter=fw.idle_seconds):
        self.settings, self.ex, self.anim, self.pe = settings, expressions, animation, personality
        self.speaker, self.reactions, self.memory, self.bus = speaker, reactions, memory, bus
        self.sched, self.classifier, self.tracker, self.perm = scheduler, classifier, tracker, permissions
        self.interaction = interaction
        self.rng = rng or random.Random()
        self.idle_getter = idle_getter
        self.state = "awake"             # awake | sleepy | sleeping
        self.manual_sleep = False
        self.category = None
        self.process = None
        self.last_metrics = None
        self._coding_s = 0.0
        self._gap_s = 0.0
        self._idle_s = 0.0
        self.diagnostic_mode = bool(settings.get("system.diagnostic_mode", False))

    # ---- lifecycle ----------------------------------------------------------------
    def start(self):
        s = self.sched
        s.every("mood", 10, self.update_mood)
        s.every("idle", 5, self.check_idle)
        s.every("foreground", 1.5, self.check_foreground)
        s.every("personality", 2, self.tick_personality)
        s.every("autosave", 60, self.autosave)
        s.every("moodlog", 300, self.log_mood)
        self._schedule_random()
        self.update_mood()
        self.speaker.say("greet", force=True)

    def _schedule_random(self):
        interval = self.pe.random_interval()
        self.sched.after("random", interval if interval else 120.0, self._random_tick)

    def _random_tick(self):
        try:
            if self.pe.random_interval() is not None:
                self.run_random(self.pe.random_event())
        finally:
            self._schedule_random()

    # ---- metrics ---------------------------------------------------------------------
    def on_metrics(self, snap):
        self.last_metrics = snap
        self.reactions.on_metrics(snap)

    # ---- periodic tasks ----------------------------------------------------------------
    def tick_personality(self):
        self.pe.tick(2.0, self.reactions.pressure(), self._idle_s)

    def update_mood(self):
        if self.state == "sleeping" or self.manual_sleep:
            return
        self.ex.request(self.pe.suggest_expression(self.reactions.system_ok), priority=10, source="mood", min_hold=8.0)

    def log_mood(self):
        self.memory.log_mood(self.ex.current, self.pe.vars)

    def autosave(self):
        self.memory.kv_set("personality", self.pe.to_dict())
        self.memory.flush()
        self.settings.flush()
        for title in achievements.check(self.memory):
            self.bus.publish("achievement", title)
            self.speaker.say_text(f"Achievement unlocked: {title}")

    # ---- idle / sleep ------------------------------------------------------------------------
    def check_idle(self):
        idle = self.idle_getter()
        if idle is None:
            return
        self._idle_s = idle
        th = self.settings.get("thresholds.idle_seconds", {}) or {}
        sleepy, sleeping = th.get("sleepy", 300), th.get("sleeping", 900)
        new = "sleeping" if idle >= sleeping else "sleepy" if idle >= sleepy else "awake"
        if new == self.state:
            return
        old, self.state = self.state, new
        if new == "awake":
            self.ex.clear("idle")
            self.speaker.quiet = self.manual_sleep
            if old == "sleeping":
                self.ex.request("surprised", priority=40, duration=1.3, source="wake", min_hold=1.0)
                self.speaker.say("wake", cooldown=30.0)
            self.update_mood()
        elif new == "sleepy":
            self.ex.request("sleepy", priority=25, source="idle", min_hold=5.0)
            self.speaker.say("sleepy", cooldown=900.0)
        else:
            self.ex.request("sleeping", priority=26, source="idle", min_hold=5.0)
            self.speaker.quiet = True

    def set_manual_sleep(self, on):
        self.manual_sleep = bool(on)
        if on:
            self.ex.request("sleeping", priority=58, source="manual_sleep", min_hold=2.0)
            self.speaker.quiet = True
        else:
            self.ex.clear("manual_sleep")
            self.speaker.quiet = self.state == "sleeping"
            self.ex.request("surprised", priority=40, duration=1.2, source="wake", min_hold=1.0)
            self.speaker.say("wake", force=True)

    # ---- application awareness -------------------------------------------------------------------
    def check_foreground(self):
        if not self.perm.awareness_allowed():
            if self.process is not None:
                self.process, self.category = None, None
                self.ex.clear("app")
            return
        info, changed, elapsed = self.tracker.poll(read_title=self.perm.window_titles_allowed())
        elapsed = min(elapsed, 5.0)
        if info is None:
            return
        if self.category == "programming":
            self._coding_s += elapsed
            self._gap_s = 0.0
        else:
            self._gap_s += elapsed
            if self._gap_s > 120:
                self._coding_s = 0.0
        if self.category and self.memory and self.settings.get("awareness.track_usage", False):
            self.memory.add_app_seconds(info.process, self.category, elapsed)
        limit = float(self.settings.get("awareness.encourage_minutes", 45)) * 60
        if self._coding_s >= limit and self.state == "awake":
            self._coding_s = 0.0
            self.ex.request("happy", priority=35, duration=3.5, source="encourage", min_hold=2.0)
            self.speaker.say("praise", cooldown=60.0)
        if changed:
            self.process = info.process
            gpu = (self.last_metrics or {}).get("gpu", {}).get("percent")
            cat, expr, speech, _label = self.classifier.classify(info.process, info.title, info.fullscreen, gpu)
            self.category = cat
            self.pe.apply_event("new_app", 0.5)
            if expr:
                self.ex.request(expr, priority=20, source="app", min_hold=3.0)
            else:
                self.ex.clear("app")
            if speech:
                self.speaker.say(speech, chance=0.6, cooldown=900.0, global_gap=30.0)
            self.bus.publish("foreground", {"process": info.process, "category": cat})

    # ---- notifications -----------------------------------------------------------------------------
    def on_notification(self, payload):
        if self.manual_sleep:
            return
        urgent = payload.get("category") in ("system",)
        self.ex.request("surprised" if urgent else "curious", priority=40, duration=2.5, source="notify", min_hold=1.5)
        self.anim.look_at(0.6, -0.5, 1.2)
        if payload.get("text") or payload.get("sender"):
            txt = " - ".join(x for x in (payload.get("app"), payload.get("sender"), payload.get("text")) if x)
            self.speaker.say_text(txt[:140], key="notification")

    # ---- random events ---------------------------------------------------------------------------------
    def run_random(self, event):
        if self.state == "sleeping" or self.manual_sleep:
            return False
        if any(r.priority >= 40 for r in self.ex.requests.values()):
            return False                      # never interrupt something important
        r, anim = self.rng, self.anim
        if event == "look_around":
            anim.look_at(r.uniform(-.9, .9), r.uniform(-.4, .4), 1.2)
        elif event == "blink_double":
            anim.force_blink(True)
        elif event == "daydream":
            self.ex.request("relaxed", 18, 4.0, "rand", min_hold=2.0, extra={"gaze_bias": -0.35})
            anim.look_at(0.5, -0.7, 3.0)
        elif event == "giggle":
            self.ex.request("laughing", 22, 1.6, "rand", min_hold=1.2)
        elif event == "wink":
            self.ex.request("playful", 22, 1.5, "rand", min_hold=1.0)
        elif event == "yawn":
            self.ex.request("sleepy", 22, 2.4, "rand", min_hold=1.5,
                            extra={"mouth_open": 1.0, "mouth_width": 0.38, "eye_arc": -0.35, "lid_cover": 0.5})
        elif event == "suspicious_glance":
            self.ex.request("suspicious", 22, 2.0, "rand", min_hold=1.2)
            anim.look_away(1.5)
        elif event == "evil_grin":
            self.ex.request("evil_grin", 22, 2.5, "rand", min_hold=2.0)
        elif event == "hum":
            self.ex.request("happy", 18, 2.0, "rand", min_hold=1.0)
        else:
            return False
        self.bus.publish("random_event", event)
        return True
