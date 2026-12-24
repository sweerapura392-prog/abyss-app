"""Turns raw press/move/release events into gestures: click, double_click, poke_repeat,
pat, drag, shake, hold, push-to-talk. Pure logic with an injectable clock for testing."""
import math
import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class Gesture:
    name: str
    region: str = None
    data: dict = field(default_factory=dict)


class GestureDetector:
    MOVE_THRESHOLD = 6
    HOLD_SECONDS = 0.6
    DOUBLE_CLICK = 0.35
    POKE_WINDOW = 3.0
    POKE_COUNT = 4
    PAT_REVERSALS = 2
    PAT_MAX_SPREAD = 90
    SHAKE_REVERSALS = 4
    SHAKE_WINDOW = 1.0
    PAT_REGIONS = ("forehead",)

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._st = None
        self._clicks = deque()
        self._last_click = None
        self._last_shake = -10.0

    # ---- events ------------------------------------------------------------
    def press(self, gpos, region, button="left", t=None):
        t = self.clock() if t is None else t
        if button == "right":
            self._st = {"mode": "ptt", "t0": t}
            return [Gesture("ptt_start", region)]
        self._st = {"mode": "pending", "start": gpos, "last": gpos, "t0": t, "region": region,
                    "rev": 0, "sign": 0, "xrev": deque(), "xsign": 0, "last_pat": t}
        return []

    def move(self, gpos, t=None):
        st = self._st
        out = []
        if not st or st["mode"] == "ptt":
            return out
        t = self.clock() if t is None else t
        dx = gpos[0] - st["last"][0]
        dist = math.hypot(gpos[0] - st["start"][0], gpos[1] - st["start"][1])
        mode = st["mode"]

        if mode in ("pending", "hold"):
            if dist < self.MOVE_THRESHOLD:
                st["last"] = gpos
                return out
            if mode == "hold":
                out.append(Gesture("hold_end", st["region"]))
                st["mode"] = mode = "drag"
                out.append(Gesture("drag_start", st["region"]))
            elif st["region"] in self.PAT_REGIONS:
                if abs(dx) >= 2:
                    sign = 1 if dx > 0 else -1
                    if st["sign"] and sign != st["sign"]:
                        st["rev"] += 1
                    st["sign"] = sign
                if st["rev"] >= self.PAT_REVERSALS and dist < self.PAT_MAX_SPREAD:
                    st["mode"] = mode = "pat"
                    st["last_pat"] = t
                    out.append(Gesture("pat", st["region"]))
                elif dist >= 60 and st["rev"] < self.PAT_REVERSALS:
                    st["mode"] = mode = "drag"
                    out.append(Gesture("drag_start", st["region"]))
            else:
                st["mode"] = mode = "drag"
                out.append(Gesture("drag_start", st["region"]))

        if mode == "pat" and t - st["last_pat"] >= 0.45:
            st["last_pat"] = t
            out.append(Gesture("pat_continue", st["region"]))
        elif mode == "drag":
            if abs(dx) >= 10:
                sign = 1 if dx > 0 else -1
                if st["xsign"] and sign != st["xsign"]:
                    st["xrev"].append(t)
                st["xsign"] = sign
            while st["xrev"] and t - st["xrev"][0] > self.SHAKE_WINDOW:
                st["xrev"].popleft()
            if len(st["xrev"]) >= self.SHAKE_REVERSALS and t - self._last_shake > 2.0:
                self._last_shake = t
                st["xrev"].clear()
                out.append(Gesture("shake", st["region"]))
        st["last"] = gpos
        return out

    def tick(self, t=None):
        st = self._st
        if st and st["mode"] == "pending":
            t = self.clock() if t is None else t
            if t - st["t0"] >= self.HOLD_SECONDS:
                st["mode"] = "hold"
                return [Gesture("hold_start", st["region"])]
        return []

    def release(self, gpos=None, t=None):
        st, self._st = self._st, None
        if not st:
            return []
        t = self.clock() if t is None else t
        mode, region = st["mode"], st["region"] if "region" in st else None
        if mode == "ptt":
            return [Gesture("ptt_end")]
        if mode == "pat":
            return [Gesture("pat_end", region)]
        if mode == "drag":
            return [Gesture("drop", region)]
        if mode == "hold":
            return [Gesture("hold_end", region)]
        # a click
        out = []
        last = self._last_click
        if last and t - last[0] <= self.DOUBLE_CLICK:
            self._last_click = None
            # the two clicks of a double click do not count as pokes
            for _ in range(min(1, len(self._clicks))):
                self._clicks.pop()
            out.append(Gesture("double_click", region))
            return out
        self._last_click = (t, region)
        self._clicks.append((t, region))
        while self._clicks and t - self._clicks[0][0] > self.POKE_WINDOW:
            self._clicks.popleft()
        out.append(Gesture("click", region))
        if len(self._clicks) >= self.POKE_COUNT:
            out.append(Gesture("poke_repeat", region, {"count": len(self._clicks)}))
        return out

    def recent_click_regions(self, window=5.0, t=None):
        t = self.clock() if t is None else t
        return [r for (ts, r) in self._clicks if t - ts <= window]
