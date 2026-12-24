"""Expression model: every expression is a set of face parameters. A prioritised request
queue picks what to show, and critically-damped springs blend smoothly between them."""
import json
import logging
import math
import time
from dataclasses import dataclass, field
from typing import Optional

log = logging.getLogger(__name__)

# name: (default, min, max)
PARAMS = {
    "eye_open": (1.0, 0.0, 1.6),      # vertical eye opening
    "eye_scale": (1.0, 0.6, 1.4),     # overall eye size
    "eye_arc": (0.0, -1.0, 1.0),      # +1 happy ^ ^ eyes, -1 closed/sleeping eyes
    "lid_tilt": (0.0, -1.0, 1.0),     # +angry (inner lower)  -sad (inner higher)
    "lid_cover": (0.0, 0.0, 0.9),     # upper lid coverage (sleepy / focused)
    "lower_lid": (0.0, 0.0, 1.0),     # cheek lift (smiling eyes)
    "pupil": (0.5, 0.1, 1.0),         # pupil dilation
    "asym": (0.0, -1.0, 1.0),         # +right eye/brow raised
    "wink": (0.0, -1.0, 1.0),         # +1 right eye winks, -1 left eye winks
    "brow_y": (0.0, -1.0, 1.0),
    "brow_tilt": (0.0, -1.0, 1.0),
    "mouth_curve": (0.15, -1.0, 1.0),
    "mouth_open": (0.0, 0.0, 1.0),
    "mouth_width": (0.5, 0.15, 1.0),
    "mouth_wave": (0.0, 0.0, 1.0),
    "tongue": (0.0, 0.0, 1.0),
    "blush": (0.0, 0.0, 1.0),
    "tear": (0.0, 0.0, 1.0),
    "sweat": (0.0, 0.0, 1.0),
    "zzz": (0.0, 0.0, 1.0),
    "spiral": (0.0, 0.0, 1.0),
    "jitter": (0.0, 0.0, 1.0),
    "tmix": (0.0, 0.0, 1.0),          # mix toward tint colour
    "tr": (0.2, 0.0, 1.0), "tg": (0.9, 0.0, 1.0), "tb": (1.0, 0.0, 1.0),
    "gaze_gain": (1.0, 0.0, 1.0),     # how strongly eyes follow targets
    "gaze_bias": (0.0, -1.0, 1.0),    # constant vertical gaze offset
    "bob": (1.0, 0.0, 2.5),           # idle motion amplitude
}
NEUTRAL = {k: v[0] for k, v in PARAMS.items()}


def _tint(r, g, b, mix):
    return {"tr": r, "tg": g, "tb": b, "tmix": mix}


EXPRESSIONS = {
    "neutral": {},
    "happy": dict(lower_lid=0.45, mouth_curve=0.8, mouth_width=0.55, brow_y=0.2, blush=0.15, pupil=0.6),
    "extremely_happy": dict(eye_arc=1.0, mouth_curve=1.0, mouth_open=0.6, mouth_width=0.7, blush=0.5, brow_y=0.5,
                            bob=1.4, **_tint(0.7, 0.95, 1.0, 0.3)),
    "sad": dict(lid_tilt=-0.7, lid_cover=0.15, eye_open=0.9, mouth_curve=-0.7, mouth_width=0.4, brow_y=-0.2,
                brow_tilt=-0.8, pupil=0.62, bob=0.6, gaze_bias=0.25, **_tint(0.35, 0.5, 1.0, 0.5)),
    "angry": dict(lid_tilt=0.95, lid_cover=0.2, mouth_curve=-0.5, mouth_width=0.55, brow_tilt=0.9, brow_y=-0.3,
                  pupil=0.22, jitter=0.15, **_tint(1.0, 0.15, 0.25, 0.85)),
    "annoyed": dict(lid_cover=0.45, lid_tilt=0.2, mouth_curve=-0.15, mouth_width=0.35, brow_tilt=0.3, pupil=0.35,
                    **_tint(1.0, 0.55, 0.3, 0.3)),
    "curious": dict(eye_open=1.15, asym=0.7, brow_y=0.55, mouth_curve=0.1, mouth_open=0.18, mouth_width=0.25,
                    pupil=0.65),
    "confused": dict(asym=0.9, brow_y=0.3, brow_tilt=-0.3, mouth_curve=0.0, mouth_wave=1.0, mouth_width=0.35,
                     pupil=0.35, **_tint(0.7, 0.5, 1.0, 0.25)),
    "surprised": dict(eye_open=1.3, eye_scale=1.08, pupil=0.3, brow_y=1.0, mouth_open=0.6, mouth_width=0.22,
                      mouth_curve=0.0),
    "shocked": dict(eye_open=1.5, eye_scale=1.18, pupil=0.12, brow_y=1.0, mouth_open=1.0, mouth_width=0.34,
                    mouth_curve=-0.1, jitter=0.2, **_tint(1.0, 1.0, 1.0, 0.35)),
    "sleepy": dict(lid_cover=0.55, eye_open=0.85, mouth_curve=0.0, mouth_open=0.15, mouth_width=0.3, brow_y=-0.3,
                   bob=0.5, gaze_gain=0.3),
    "sleeping": dict(eye_open=0.0, eye_arc=-0.7, mouth_curve=0.05, mouth_open=0.12, mouth_width=0.25, zzz=1.0,
                     bob=0.7, gaze_gain=0.0, brow_y=-0.3, **_tint(0.4, 0.6, 1.0, 0.3)),
    "excited": dict(eye_open=1.2, pupil=0.85, lower_lid=0.2, mouth_curve=0.9, mouth_open=0.5, mouth_width=0.65,
                    brow_y=0.7, blush=0.1, bob=1.9, **_tint(0.6, 0.5, 1.0, 0.3)),
    "embarrassed": dict(lid_cover=0.15, blush=1.0, mouth_wave=0.6, mouth_curve=0.0, mouth_width=0.3,
                        brow_tilt=-0.4, brow_y=0.2, gaze_gain=0.2, sweat=0.5, **_tint(1.0, 0.5, 0.7, 0.3)),
    "shy": dict(lid_cover=0.2, blush=0.8, mouth_curve=0.2, mouth_width=0.25, brow_tilt=-0.3, pupil=0.6,
                gaze_gain=0.3, gaze_bias=0.35, **_tint(1.0, 0.6, 0.8, 0.2)),
    "evil_grin": dict(lid_tilt=0.55, lid_cover=0.3, mouth_curve=1.0, mouth_open=0.35, mouth_width=0.95,
                      brow_tilt=0.8, brow_y=-0.1, pupil=0.2, **_tint(0.7, 0.2, 1.0, 0.8)),
    "laughing": dict(eye_arc=1.0, mouth_open=1.0, mouth_curve=1.0, mouth_width=0.75, brow_y=0.6, blush=0.3,
                     tear=0.3, jitter=0.5, bob=2.0),
    "crying": dict(lid_tilt=-0.6, lid_cover=0.2, mouth_curve=-0.9, mouth_open=0.5, mouth_width=0.5, brow_tilt=-0.9,
                   brow_y=-0.2, tear=1.0, jitter=0.35, **_tint(0.3, 0.5, 1.0, 0.5)),
    "worried": dict(lid_tilt=-0.45, brow_tilt=-0.7, brow_y=0.35, mouth_curve=-0.2, mouth_wave=0.5,
                    mouth_width=0.35, pupil=0.35, **_tint(0.4, 0.6, 1.0, 0.2)),
    "focused": dict(lid_cover=0.3, lid_tilt=0.15, eye_open=0.85, brow_tilt=0.25, mouth_curve=0.0, mouth_width=0.3,
                    gaze_gain=0.3, bob=0.3, **_tint(0.4, 1.0, 1.0, 0.2)),
    "exhausted": dict(lid_cover=0.6, lid_tilt=-0.2, eye_open=0.7, mouth_curve=-0.2, mouth_open=0.25,
                      mouth_width=0.4, brow_y=-0.5, bob=0.4, sweat=0.4, gaze_gain=0.2, **_tint(0.5, 0.6, 0.7, 0.3)),
    "playful": dict(wink=1.0, mouth_curve=0.8, mouth_open=0.3, mouth_width=0.6, tongue=1.0, brow_y=0.4, asym=0.3,
                    lower_lid=0.2, bob=1.3, **_tint(0.5, 0.8, 1.0, 0.2)),
    "suspicious": dict(lid_cover=0.45, lid_tilt=0.3, brow_tilt=0.4, asym=-0.5, mouth_curve=-0.1, mouth_width=0.3,
                       pupil=0.35, **_tint(0.4, 1.0, 0.6, 0.15)),
    "relaxed": dict(eye_open=0.75, lid_cover=0.15, lower_lid=0.3, mouth_curve=0.45, mouth_width=0.5, brow_y=0.1,
                    bob=0.6, **_tint(0.2, 1.0, 0.8, 0.15)),
    "overstimulated": dict(eye_open=1.3, pupil=1.0, jitter=1.0, mouth_wave=1.0, mouth_open=0.3, mouth_width=0.5,
                           brow_y=0.8, sweat=0.3, **_tint(1.0, 0.2, 0.9, 0.5)),
    "dizzy": dict(spiral=1.0, eye_open=1.1, mouth_wave=0.8, mouth_curve=0.0, mouth_open=0.2, mouth_width=0.4,
                  brow_tilt=-0.3, jitter=0.4, gaze_gain=0.0, **_tint(0.7, 0.5, 1.0, 0.3)),
}
REQUIRED_25 = ["neutral", "happy", "extremely_happy", "sad", "angry", "annoyed", "curious", "confused",
               "surprised", "shocked", "sleepy", "sleeping", "excited", "embarrassed", "shy", "evil_grin",
               "laughing", "crying", "worried", "focused", "exhausted", "playful", "suspicious", "relaxed",
               "overstimulated"]
EXPRESSION_NAMES = REQUIRED_25 + ["dizzy"]


def target_params(name, extra=None, registry=None):
    reg = registry if registry is not None else EXPRESSIONS
    out = dict(NEUTRAL)
    out.update(reg.get(name, {}))
    if extra:
        for k, v in extra.items():
            if k in out:
                out[k] = v
    return out


def load_expression_pack(path, registry=None):
    """Merge a user expression pack ({"name": {param: value}}) into the registry."""
    registry = EXPRESSIONS if registry is None else registry
    data = json.loads(open(path, encoding="utf-8").read())
    added = 0
    for name, overrides in data.items():
        if not isinstance(overrides, dict):
            continue
        clean = {k: float(v) for k, v in overrides.items()
                 if k in PARAMS and isinstance(v, (int, float)) and not isinstance(v, bool)}
        registry[str(name)] = clean
        added += 1
    return added


@dataclass
class Request:
    name: str
    priority: int
    source: str
    started: float
    ends_at: Optional[float]
    min_until: float
    extra: dict = field(default_factory=dict)


class ExpressionController:
    def __init__(self, clock=time.monotonic, stiffness=130.0, damping=17.0, registry=None):
        self.clock = clock
        self.k = stiffness
        self.d = damping
        self.registry = registry if registry is not None else EXPRESSIONS
        self.params = dict(NEUTRAL)
        self._vel = {k: 0.0 for k in NEUTRAL}
        self.requests = {}
        self.current_req: Optional[Request] = None
        self.current = "neutral"
        self.on_change = None
        self._hold_until = 0.0

    # ---- requests ------------------------------------------------------
    def request(self, name, priority=10, duration=None, source="misc", min_hold=1.5, extra=None):
        if name not in self.registry:
            log.warning("unknown expression %r", name)
            return False
        now = self.clock()
        old = self.requests.get(source)
        if old and old.name == name and old.priority == priority and old.extra == (extra or {}):
            # refresh timing only; keep original start so it does not look like a new request
            old.ends_at = None if duration is None else now + duration
            return True
        self.requests[source] = Request(name, priority, source, now, None if duration is None else now + duration,
                                        now + min_hold, dict(extra or {}))
        return True

    def clear(self, source):
        """End a source's request, but let it linger until its minimum hold time passes."""
        r = self.requests.get(source)
        if r:
            r.ends_at = max(self.clock(), r.min_until)

    def drop(self, source):
        self.requests.pop(source, None)

    # ---- per-frame update ------------------------------------------------
    def _select(self, now):
        for src in [s for s, r in self.requests.items() if r.ends_at is not None and now >= r.ends_at]:
            del self.requests[src]
        best = max(self.requests.values(), key=lambda r: (r.priority, r.started), default=None)
        cur = self.current_req
        if cur is not None and best is not cur and self.requests.get(cur.source) is cur:
            # keep showing the current expression until its minimum hold ends unless preempted
            if now < self._hold_until and (best is None or best.priority <= cur.priority):
                return cur
        return best

    def update(self, dt):
        now = self.clock()
        chosen = self._select(now)
        if chosen is not self.current_req:
            self.current_req = chosen
            name = chosen.name if chosen else "neutral"
            self._hold_until = now + (1.0 if chosen is None else max(0.0, chosen.min_until - now))
            if name != self.current:
                self.current = name
                if self.on_change:
                    try:
                        self.on_change(name)
                    except Exception:
                        log.exception("expression change handler failed")
        target = target_params(self.current, chosen.extra if chosen else None, self.registry)
        dt = min(max(dt, 0.0), 0.05)
        steps = max(1, int(math.ceil(dt / 0.016))) if dt > 0 else 0
        h = dt / steps if steps else 0
        for _ in range(steps):
            for key, (_, lo, hi) in PARAMS.items():
                x, v = self.params[key], self._vel[key]
                v += (self.k * (target[key] - x) - self.d * v) * h
                x += v * h
                if x < lo or x > hi:
                    x = min(max(x, lo), hi)
                    v = 0.0
                self.params[key], self._vel[key] = x, v
        return self.params

    def snap_to(self, name):
        """Jump instantly (used by tests and the renderer for still frames)."""
        t = target_params(name, None, self.registry)
        self.params = dict(t)
        self._vel = {k: 0.0 for k in NEUTRAL}
        self.current = name
