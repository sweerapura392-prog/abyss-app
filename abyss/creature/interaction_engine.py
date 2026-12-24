"""Maps gestures to expressions, personality changes, speech and memory."""
import logging
import time

log = logging.getLogger(__name__)

CLICK_REACTIONS = {
    "left_eye": ("surprised", 1.0), "right_eye": ("surprised", 1.0), "forehead": ("surprised", 0.9),
    "mouth": ("embarrassed", 1.2), "left_cheek": ("shy", 1.2), "right_cheek": ("shy", 1.2),
    "body": ("surprised", 0.9), None: ("surprised", 0.9),
}
SECRET_SEQUENCE = ["left_eye", "left_eye", "right_eye", "right_eye", "mouth"]
STAT_GESTURES = {"click", "double_click", "pat", "poke_repeat", "shake", "hold_start", "drag_start"}


class InteractionEngine:
    def __init__(self, expressions, personality, animation, speaker, memory=None, settings=None, bus=None,
                 sounds=None, on_menu=None, clock=time.monotonic):
        self.ex, self.pe, self.anim, self.speaker = expressions, personality, animation, speaker
        self.memory, self.settings, self.bus, self.sounds = memory, settings, bus, sounds
        self.on_menu = on_menu
        self.clock = clock
        self._clicks = []              # (t, region)
        self.last_interaction = clock()
        self.counts = {}

    def _intensity(self):
        return self.settings.get("personality.reaction_intensity", 1.0) if self.settings else 1.0

    def _req(self, name, prio, dur, source, hold=0.6, extra=None):
        self.ex.request(name, priority=prio, duration=None if dur is None else dur * max(0.5, self._intensity()),
                        source=source, min_hold=hold, extra=extra)

    def _stat(self, name):
        self.counts[name] = self.counts.get(name, 0) + 1
        if self.memory:
            try:
                self.memory.bump_stat(name)
            except Exception:
                log.debug("stat bump failed", exc_info=True)

    def _sound(self, event):
        if self.sounds:
            self.sounds.play(event)

    # ---- main entry --------------------------------------------------------------
    def handle(self, g):
        name, region = g.name, g.region
        if name not in ("pat_continue", "ptt_start", "ptt_end", "drop", "pat_end", "hold_end"):
            self.last_interaction = self.clock()
        if name in STAT_GESTURES:
            self._stat(name if name != "double_click" else "double_click")
            if self.memory:
                self.memory.record_interaction(name, region)
        fn = getattr(self, "_g_" + name, None)
        if fn:
            fn(g)
        if self.bus:
            self.bus.publish("gesture_handled", g)

    # ---- handlers ---------------------------------------------------------------------
    def _g_click(self, g):
        t = self.clock()
        self._clicks = [(ts, r) for ts, r in self._clicks if t - ts < 6.0] + [(t, g.region)]
        self.pe.apply_event("poke" if g.region in ("left_eye", "right_eye") else "click")
        expr, dur = CLICK_REACTIONS.get(g.region, CLICK_REACTIONS[None])
        self._req(expr, 70, dur, "interact", hold=0.5)
        if g.region in ("left_eye", "right_eye"):
            self.anim.force_blink()
            self.anim.look_away(1.0)
        self.speaker.say("click", chance=0.35)
        self._check_secrets(t)

    def _check_secrets(self, t):
        regions = [r for ts, r in self._clicks if t - ts < 6.0]
        if regions[-5:] == SECRET_SEQUENCE:
            self._clicks.clear()
            self._stat("secret")
            self._req("evil_grin", 85, 3.0, "secret", hold=2.5)
            self.speaker.say_text("You found a secret. Hidden diagnostics toggled.")
            if self.bus:
                self.bus.publish("secret", "diagnostic_mode")
            return
        recent_mouth = [1 for ts, r in self._clicks if r == "mouth" and t - ts < 4.0]
        if len(recent_mouth) >= 6:
            self._clicks.clear()
            self._stat("tickle")
            self.pe.apply_event("tickle")
            self._req("laughing", 78, 2.5, "tickle", hold=2.0)
            self.speaker.say_text("Hahaha! Stop, that tickles!")

    def _g_double_click(self, g):
        if self.on_menu:
            self.on_menu()

    def _g_poke_repeat(self, g):
        self.pe.apply_event("poke_repeat")
        n = g.data.get("count", 4)
        if n >= 7:
            self._req("angry", 75, 3.0, "poke", hold=2.0)
        else:
            self._req("annoyed", 74, 2.5, "poke", hold=1.5)
        self.speaker.say("poke", chance=0.8)

    def _g_pat(self, g):
        self.pe.apply_event("pat")
        self._req("extremely_happy", 72, 1.4, "pat", hold=1.0, extra={"blush": 0.7})
        self.speaker.say("pat", chance=0.9)
        self._sound("pat")

    def _g_pat_continue(self, g):
        self.pe.apply_event("pat", 0.4)
        self._req("extremely_happy", 72, 1.4, "pat", hold=1.0, extra={"blush": 0.7})

    def _g_pat_end(self, g):
        self.ex.clear("pat")

    def _g_hold_start(self, g):
        v = self.pe.vars
        expr = "annoyed" if v["annoyance"] > 0.5 else "happy" if v["affection"] > 0.6 else "worried"
        self.pe.apply_event("hold")
        self._req(expr, 68, None, "hold", hold=0.8)

    def _g_hold_end(self, g):
        self.ex.clear("hold")

    def _g_drag_start(self, g):
        self.ex.clear("hold")
        self.pe.apply_event("drag")
        expr = "excited" if self.pe.vars["playfulness"] > 0.6 else "surprised"
        self._req(expr, 66, None, "drag", hold=0.8)

    def _g_drop(self, g):
        self.ex.clear("drag")
        self._req("relaxed", 60, 1.2, "drop", hold=0.8)

    def _g_shake(self, g):
        self.pe.apply_event("shake")
        self._req("dizzy", 80, 4.0, "shake", hold=3.0)
        self.speaker.say("shake", chance=0.9)

    def hover(self, inside):
        if inside:
            self.pe.apply_event("click", 0.1)
            self.ex.request("curious", priority=15, source="hover", min_hold=1.0)
        else:
            self.ex.clear("hover")
