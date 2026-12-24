"""Personality: nine drifting variables, presets, circadian influence, event effects,
random events and preset-specific speech lines. Works with no AI model at all."""
import math
import random
import time
from datetime import datetime

VARS = ["happiness", "curiosity", "energy", "affection", "annoyance", "stress", "confidence",
        "playfulness", "attention"]

PRESETS = {
    "friendly":   dict(base=(.70, .55, .60, .70, .05, .10, .60, .50, .60), aff=1.2, ann=.7, rnd=1.0),
    "chaotic":    dict(base=(.60, .80, .90, .40, .30, .30, .70, .95, .50), aff=.8, ann=1.3, rnd=2.5),
    "sarcastic":  dict(base=(.40, .50, .55, .30, .35, .20, .85, .45, .60), aff=.7, ann=1.2, rnd=1.0),
    "shy":        dict(base=(.50, .45, .40, .55, .05, .35, .20, .30, .50), aff=1.1, ann=.9, rnd=.6),
    "playful":    dict(base=(.80, .70, .80, .60, .05, .10, .60, .90, .60), aff=1.2, ann=.8, rnd=1.6),
    "mysterious": dict(base=(.35, .75, .40, .35, .10, .15, .70, .35, .80), aff=.8, ann=.9, rnd=.8),
    "stoic":      dict(base=(.40, .30, .40, .30, .05, .05, .80, .10, .70), aff=.6, ann=.6, rnd=.4),
}
DECAY = dict(happiness=.004, curiosity=.003, energy=.002, affection=.0008, annoyance=.012, stress=.01,
             confidence=.001, playfulness=.003, attention=.01)

EVENT_EFFECTS = {
    "pat":         dict(affection=.08, happiness=.05, annoyance=-.05, stress=-.04, energy=.01),
    "poke":        dict(annoyance=.07, happiness=-.02, attention=.04),
    "poke_repeat": dict(annoyance=.10, happiness=-.04, affection=-.02),
    "click":       dict(attention=.05, curiosity=.01),
    "shake":       dict(stress=.10, annoyance=.05, energy=.03, happiness=-.03),
    "hold":        dict(affection=.01, attention=.05),
    "drag":        dict(playfulness=.02, energy=.02),
    "tickle":      dict(happiness=.06, playfulness=.05, affection=.03),
    "chat":        dict(happiness=.03, affection=.02, attention=.05, curiosity=.02),
    "praise":      dict(happiness=.06, confidence=.04, affection=.04),
    "new_app":     dict(curiosity=.04, attention=.03),
    "success":     dict(happiness=.05, confidence=.03),
}

LINES = {
    "friendly": {
        "greet": ["Hi! I'm awake.", "Good to see you."],
        "click": ["Oh! Hello.", "Yes?"],
        "pat": ["Mmm, that's nice.", "Aww, thank you."],
        "poke": ["Hey, that tickles!", "Poke... poke..."],
        "shake": ["Whoa, I'm dizzy!", "Easy, easy!"],
        "hot": ["It's getting warm in here.", "My temperature is climbing."],
        "busy": ["Lots going on. I'm with you.", "System is working hard."],
        "sleepy": ["*yawn* So quiet...", "Getting sleepy."],
        "coding": ["Code time. I'll keep watch.", "Nice, let's build something."],
        "game": ["Game on!", "Ooh, fun!"],
        "low_battery": ["Battery's low. Maybe plug in?", "I'm running low on power."],
        "praise": ["You've been at it a while. Great work!", "Keep going, you're doing well."],
        "ram": ["Memory is getting tight.", "So many things open!"],
        "wake": ["Oh, you're back!", "Welcome back."],
        "charging": ["Ahh, power!", "Charging. Thank you!"],
    },
    "chaotic": {"greet": ["BEHOLD. I AM AWAKE."], "click": ["Boop accepted."], "pat": ["More. MORE."],
                "poke": ["Do that again, I dare you."], "shake": ["EVERYTHING IS SPINNING. GREAT."],
                "hot": ["The CPU is a tiny sun now."], "busy": ["Chaos levels: optimal."],
                "sleepy": ["Recharging my gremlin."], "coding": ["Chaos engineering time."],
                "game": ["Let me play too!"], "low_battery": ["Power dying. Dramatic."],
                "praise": ["You are a menace. Keep typing."], "ram": ["RAM full. Vibes full."],
                "wake": ["The prophecy returns."], "charging": ["Snack time for electrons."]},
    "sarcastic": {"greet": ["Oh, you remembered I exist."], "click": ["Yes, I'm here. Riveting."],
                  "pat": ["Fine. This is acceptable."], "poke": ["Do I look like a button?"],
                  "shake": ["Wow. Subtle."], "hot": ["Wonderful, we're a toaster now."],
                  "busy": ["Sure, work me to death."], "sleepy": ["Don't mind me, napping."],
                  "coding": ["Bug-free, I'm sure."], "game": ["Productivity has left the chat."],
                  "low_battery": ["Battery low. Shocking."], "praise": ["Look at you, being productive."],
                  "ram": ["RAM's full. Shocking."], "wake": ["Oh. You're back."],
                  "charging": ["Finally. Power."]},
    "shy": {"greet": ["Oh... h-hi."], "click": ["Oh! Um... hi."], "pat": ["...thank you."],
            "poke": ["P-please don't."], "shake": ["Aaah! Too much!"],
            "hot": ["Um... it's a bit warm..."], "busy": ["I'll stay quiet while you work."],
            "sleepy": ["...zzz..."], "coding": ["I'll just watch quietly."], "game": ["Um, can I watch?"],
            "low_battery": ["Sorry, battery is low..."], "praise": ["You're doing... really well."],
            "ram": ["Memory is... kind of full."], "wake": ["Oh! You're back."],
            "charging": ["Oh, thank you."]},
    "playful": {"greet": ["Ready to play!"], "click": ["Boop!"], "pat": ["Yay yay yay!"],
                "poke": ["Hehe, again!"], "shake": ["Wheee!"], "hot": ["Phew, hot hot hot!"],
                "busy": ["Ooh, big work!"], "sleepy": ["Five more minutes..."],
                "coding": ["Let's make magic!"], "game": ["GAME TIME!"], "low_battery": ["Snack time! Plug me in?"],
                "praise": ["You're so good at this!"], "ram": ["So many tabs! Hehe."], "wake": ["You're back! Yay!"],
                "charging": ["Yum, electricity!"]},
    "mysterious": {"greet": ["I was watching."], "click": ["You called?"], "pat": ["...curious."],
                   "poke": ["Careful."], "shake": ["The world tilts."], "hot": ["Heat rises."],
                   "busy": ["Much is happening."], "sleepy": ["The dark calls."], "coding": ["Patterns emerge."],
                   "game": ["A new world."], "low_battery": ["The light fades."], "praise": ["Hours pass. You persist."],
                   "ram": ["Memory overflows."], "wake": ["You return."], "charging": ["Energy flows."]},
    "stoic": {"greet": ["Online."], "click": ["Acknowledged."], "pat": ["Noted."], "poke": ["Unnecessary."],
              "shake": ["Disorienting."], "hot": ["Temperature elevated."], "busy": ["High load."],
              "sleepy": ["Idle."], "coding": ["Focus."], "game": ["Understood."], "low_battery": ["Battery low."],
              "praise": ["Good progress."], "ram": ["Memory pressure high."], "wake": ["Back."],
              "charging": ["Power connected."]},
}


def circadian_energy(hour: int) -> float:
    if hour < 5:
        return 0.45
    if hour < 7:
        return 0.7
    if hour < 11:
        return 1.1
    if hour < 20:
        return 1.0
    if hour < 23:
        return 0.8
    return 0.55


class PersonalityEngine:
    def __init__(self, preset="friendly", settings=None, rng=None, clock=time.time):
        self.settings = settings
        self.rng = rng or random.Random()
        self.clock = clock
        self.preset = "friendly"
        self.vars = {}
        self.set_preset(preset)

    # ---- configuration ------------------------------------------------------
    def set_preset(self, name):
        if name not in PRESETS:
            name = "friendly"
        self.preset = name
        self.baseline = dict(zip(VARS, PRESETS[name]["base"]))
        if not self.vars:
            self.vars = dict(self.baseline)

    def _hour(self):
        return datetime.fromtimestamp(self.clock()).hour

    def _gain(self, var, delta):
        s = self.settings
        intensity = s.get("personality.reaction_intensity", 1.0) if s else 1.0
        d = delta * intensity
        if var == "affection" and d > 0:
            d *= PRESETS[self.preset]["aff"] * (s.get("personality.affection_sensitivity", 1.0) if s else 1.0)
        if var == "annoyance" and d > 0:
            d *= PRESETS[self.preset]["ann"]
        return d

    # ---- dynamics --------------------------------------------------------------
    def apply_event(self, name, strength=1.0):
        for var, delta in EVENT_EFFECTS.get(name, {}).items():
            self.vars[var] = min(1.0, max(0.0, self.vars[var] + self._gain(var, delta * strength)))

    def tick(self, dt, system_stress=0.0, idle_seconds=0.0):
        """Drift toward the baseline; system stress/idleness shift targets."""
        target = dict(self.baseline)
        target["energy"] = min(1.0, self.baseline["energy"] * circadian_energy(self._hour()))
        target["stress"] = min(1.0, target["stress"] + system_stress * 0.7)
        if idle_seconds > 600:
            target["energy"] *= max(0.2, 1 - (idle_seconds - 600) / 2400)
        for v in VARS:
            rate = DECAY[v] * (3.0 if v == "stress" and system_stress > 0 else 1.0)
            self.vars[v] += (target[v] - self.vars[v]) * (1 - math.exp(-rate * dt))
            self.vars[v] = min(1.0, max(0.0, self.vars[v]))

    def suggest_expression(self, system_ok=True):
        v = self.vars
        if v["stress"] > 0.65:
            return "worried"
        if v["annoyance"] > 0.6:
            return "annoyed"
        if v["energy"] < 0.25:
            return "sleepy"
        if v["happiness"] > 0.75 and v["affection"] > 0.7:
            return "happy"
        if v["playfulness"] > 0.8 and v["energy"] > 0.7:
            return "playful"
        if v["curiosity"] > 0.75:
            return "curious"
        if self.preset == "mysterious" and v["attention"] > 0.7:
            return "suspicious"
        if v["happiness"] > 0.55 and system_ok:
            return "relaxed"
        return "neutral"

    # ---- random events -----------------------------------------------------------
    def random_interval(self):
        freq = self.settings.get("personality.random_frequency", 1.0) if self.settings else 1.0
        if freq <= 0:
            return None
        return self.rng.uniform(25, 70) / (freq * PRESETS[self.preset]["rnd"])

    def random_event(self):
        v = self.vars
        pool = [("look_around", 3.0), ("blink_double", 1.0), ("daydream", 1.2 * v["curiosity"] + .2),
                ("giggle", 1.5 * v["playfulness"] * v["happiness"] + .05),
                ("wink", 1.2 * v["playfulness"]),
                ("yawn", 2.0 * (1.1 - v["energy"])),
                ("suspicious_glance", 0.6 + (1.2 if self.preset in ("mysterious", "sarcastic") else 0)),
                ("evil_grin", 0.15 + (0.8 if self.preset == "chaotic" else 0)),
                ("hum", 0.5 * v["happiness"])]
        total = sum(w for _, w in pool)
        r = self.rng.uniform(0, total)
        for name, w in pool:
            r -= w
            if r <= 0:
                return name
        return "look_around"

    def line(self, key):
        lines = LINES.get(self.preset, {}).get(key) or LINES["friendly"].get(key)
        return self.rng.choice(lines) if lines else None

    # ---- persistence --------------------------------------------------------------
    def to_dict(self):
        return {"preset": self.preset, "vars": dict(self.vars)}

    def load(self, data):
        if not isinstance(data, dict):
            return
        self.set_preset(data.get("preset", self.preset))
        for k, v in (data.get("vars") or {}).items():
            if k in VARS and isinstance(v, (int, float)):
                self.vars[k] = min(1.0, max(0.0, float(v)))
