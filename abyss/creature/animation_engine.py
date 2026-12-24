"""Procedural life: blinking (random intervals, double blinks), gaze (cursor following,
wandering, looking away), breathing, brow twitches and talking-mouth motion."""
import math
import random


def _smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


class AnimationEngine:
    CLOSE, HOLD, OPEN = 0.07, 0.04, 0.11

    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.t = 0.0
        # blink
        self.blink = 0.0
        self.blink_scale = 1.0           # >1 = blinks less often (sleepy)
        self._phase = None
        self._phase_t = 0.0
        self._double_next = False
        self.blink_count = 0
        self.double_blink_count = 0
        self._next_blink = self._schedule_blink()
        # gaze
        self.gaze = [0.0, 0.0]
        self._gv = [0.0, 0.0]
        self._target = [0.0, 0.0]
        self.cursor = None
        self._cursor_still = 0.0
        self.idle_look_seconds = 8.0
        self._wander_left = 0.0
        self._look_until = 0.0
        self._look_target = (0.0, 0.0)
        self._saccade = 0.0
        self._sac = [0.0, 0.0]
        self.mode = "cursor"
        # idle motion
        self.bob_y = 0.0
        self.breath = 1.0
        self.brow_twitch = 0.0
        self._twitch_in = self.rng.uniform(3, 9)
        self.mouth_micro = 0.0
        self.talking = False
        self.talk_open = 0.0

    # ---- blinking -------------------------------------------------------
    def _schedule_blink(self):
        base = self.rng.uniform(0.5, 1.4) if self.rng.random() < 0.15 else self.rng.uniform(2.2, 6.0)
        return base * self.blink_scale

    def force_blink(self, double=False):
        if self._phase is None:
            self._phase, self._phase_t = "close", 0.0
            self._double_next = double

    def _tick_blink(self, dt, can_blink):
        if self._phase is None:
            self._next_blink -= dt
            if self._next_blink <= 0 and can_blink:
                self._phase, self._phase_t = "close", 0.0
                self._double_next = self.rng.random() < 0.18
            elif self._next_blink <= 0:
                self._next_blink = self._schedule_blink()
            self.blink = 0.0 if self._phase is None else self.blink
            return
        self._phase_t += dt
        if self._phase == "close":
            self.blink = _smooth(self._phase_t / self.CLOSE)
            if self._phase_t >= self.CLOSE:
                self._phase, self._phase_t = "hold", 0.0
        elif self._phase == "hold":
            self.blink = 1.0
            if self._phase_t >= self.HOLD:
                self._phase, self._phase_t = "open", 0.0
        else:
            self.blink = 1.0 - _smooth(self._phase_t / self.OPEN)
            if self._phase_t >= self.OPEN:
                self.blink, self._phase = 0.0, None
                self.blink_count += 1
                if self._double_next:
                    self._double_next = False
                    self.double_blink_count += 1
                    self._next_blink = self.rng.uniform(0.08, 0.18)
                else:
                    self._next_blink = self._schedule_blink()

    # ---- gaze -------------------------------------------------------------
    def set_cursor(self, nx, ny):
        """Normalised cursor direction relative to the face, each in [-1, 1]."""
        nx, ny = max(-1, min(1, nx)), max(-1, min(1, ny))
        if self.cursor is None or abs(nx - self.cursor[0]) + abs(ny - self.cursor[1]) > 0.03:
            self._cursor_still = 0.0
        self.cursor = (nx, ny)

    def look_at(self, x, y, seconds=1.5):
        self._look_target, self._look_until = (x, y), self.t + seconds

    def look_away(self, seconds=2.0):
        side = self.rng.choice((-1, 1))
        self.look_at(0.85 * side, self.rng.uniform(0.1, 0.5), seconds)

    def _pick_target(self):
        if self._look_until > self.t:
            self.mode = "look"
            return self._look_target
        if self.cursor is not None and self._cursor_still < self.idle_look_seconds:
            self.mode = "cursor"
            return self.cursor
        self.mode = "wander"
        self._wander_left -= self._dt
        if self._wander_left <= 0:
            self._wander_left = self.rng.uniform(1.2, 3.8)
            if self.rng.random() < 0.25:
                self._wander_tgt = (0.0, 0.0)
            else:
                a, r = self.rng.uniform(0, math.tau), self.rng.uniform(0.2, 0.85)
                self._wander_tgt = (math.cos(a) * r, math.sin(a) * r * 0.6)
        return getattr(self, "_wander_tgt", (0.0, 0.0))

    # ---- main tick ----------------------------------------------------------
    def tick(self, dt, can_blink=True):
        dt = min(max(dt, 0.0), 0.1)
        self._dt = dt
        self.t += dt
        self._cursor_still += dt
        self._tick_blink(dt, can_blink)

        tx, ty = self._pick_target()
        self._saccade -= dt
        if self._saccade <= 0:
            self._saccade = self.rng.uniform(0.1, 0.35)
            self._sac = [self.rng.uniform(-0.025, 0.025), self.rng.uniform(-0.025, 0.025)]
        k, d = 260.0, 32.0
        for i, tgt in enumerate((tx + self._sac[0], ty + self._sac[1])):
            self._gv[i] += (k * (tgt - self.gaze[i]) - d * self._gv[i]) * dt
            self.gaze[i] += self._gv[i] * dt
            self.gaze[i] = max(-1.2, min(1.2, self.gaze[i]))

        self.bob_y = math.sin(self.t * 1.3) * 2.0 + math.sin(self.t * 0.53 + 1.0) * 1.0
        self.breath = 1.0 + math.sin(self.t * 1.3) * 0.008
        self._twitch_in -= dt
        if self._twitch_in <= 0:
            self.brow_twitch = self.rng.uniform(0.15, 0.35) * self.rng.choice((-1, 1))
            self._twitch_in = self.rng.uniform(4, 11)
        self.brow_twitch *= math.exp(-3.0 * dt)
        self.mouth_micro = math.sin(self.t * 0.7) * 0.03 + math.sin(self.t * 1.9 + 2) * 0.015
        if self.talking:
            target = 0.25 + 0.45 * abs(math.sin(self.t * 11.0)) * (0.6 + 0.4 * math.sin(self.t * 3.7) ** 2)
        else:
            target = 0.0
        self.talk_open += (target - self.talk_open) * min(1.0, dt * 18)

    def compose(self, params):
        """Combine spring-smoothed expression parameters with procedural motion."""
        s = dict(params)
        s["eye_open"] = s["eye_open"] * (1.0 - self.blink)
        gain = s["gaze_gain"]
        s["gaze_x"] = self.gaze[0] * gain
        s["gaze_y"] = self.gaze[1] * gain + s["gaze_bias"]
        s["brow_y"] = max(-1.0, min(1.0, s["brow_y"] + self.brow_twitch))
        s["mouth_curve"] = max(-1.0, min(1.0, s["mouth_curve"] + self.mouth_micro))
        s["mouth_open"] = max(s["mouth_open"], self.talk_open)
        s["bob_y"] = self.bob_y * s["bob"]
        s["breath"] = self.breath
        s["blink"] = self.blink
        return s
