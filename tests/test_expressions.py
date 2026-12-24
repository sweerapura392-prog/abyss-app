import itertools
import random

from abyss.creature.animation_engine import AnimationEngine
from abyss.creature.behaviour_engine import LevelTracker
from abyss.creature.expression_engine import (EXPRESSIONS, PARAMS, REQUIRED_25, ExpressionController,
                                              load_expression_pack, target_params)


def settle(c, seconds=2.0):
    for _ in range(int(seconds / 0.016)):
        c.update(0.016)


def test_all_25_required_expressions_exist_and_differ():
    assert len(REQUIRED_25) == 25
    for n in REQUIRED_25:
        assert n in EXPRESSIONS
    for a, b in itertools.combinations(REQUIRED_25, 2):
        ta, tb = target_params(a), target_params(b)
        dist = sum(abs(ta[k] - tb[k]) for k in PARAMS)
        assert dist > 0.15, f"{a} and {b} look identical"


def test_transition_converges_without_nan_or_range_violation(clock):
    c = ExpressionController(clock=clock)
    for name in REQUIRED_25:
        c.request(name, 50, source="t", min_hold=0)
        for _ in range(150):
            clock.advance(0.016)
            c.update(0.016)
        tgt = target_params(name)
        for k, (d, lo, hi) in PARAMS.items():
            assert lo <= c.params[k] <= hi
            assert abs(c.params[k] - tgt[k]) < 0.05, (name, k)


def test_priority_preemption_and_min_hold(clock):
    c = ExpressionController(clock=clock)
    c.request("relaxed", 10, source="mood", min_hold=0)
    c.update(0.016)
    assert c.current == "relaxed"
    c.request("worried", 55, source="alert", min_hold=5)
    c.update(0.016)
    assert c.current == "worried"           # higher priority preempts immediately
    c.request("happy", 20, source="other", min_hold=0)
    c.clear("alert")                          # lingers until min_hold ends
    clock.advance(1.0)
    c.update(0.016)
    assert c.current == "worried"
    clock.advance(5.0)
    c.update(0.016)
    assert c.current == "happy"


def test_duration_expiry_returns_to_neutral(clock):
    c = ExpressionController(clock=clock)
    c.request("surprised", 70, duration=1.0, source="x", min_hold=0.2)
    c.update(0.016)
    assert c.current == "surprised"
    clock.advance(2.0)
    c.update(0.016)
    assert c.current == "neutral"


def test_unknown_expression_rejected(clock):
    assert ExpressionController(clock=clock).request("nope") is False


def test_expression_pack(tmp_path):
    p = tmp_path / "pack.json"
    p.write_text('{"test_face": {"mouth_curve": 1, "bogus": 3}}')
    reg = {}
    assert load_expression_pack(p, reg) == 1
    assert reg["test_face"] == {"mouth_curve": 1.0}


def test_hysteresis_prevents_flicker():
    t = LevelTracker([75, 85], margin=3, dwell=8)
    now = 0.0
    changes = 0
    last = 0
    for i in range(200):                      # value oscillates across the threshold every 2 s
        now += 2.0
        lvl = t.update(80 if i % 2 else 70, now)
        changes += lvl != last
        last = lvl
    assert changes == 0
    for _ in range(10):                       # sustained heat does escalate
        now += 2.0
        lvl = t.update(90, now)
    assert lvl == 2
    for _ in range(10):                       # and de-escalates only below threshold - margin
        now += 2.0
        lvl = t.update(84, now)
    assert lvl == 2
    for _ in range(10):
        now += 2.0
        lvl = t.update(70, now)
    assert lvl == 0


def test_inverted_tracker_for_battery():
    t = LevelTracker([20, 10], margin=3, dwell=0, invert=True)
    assert t.update(50, 0) == 0
    assert t.update(18, 1) == 1
    assert t.update(8, 2) == 2
    assert t.update(100, 3) == 0


def test_blinking_is_random_and_double_blinks_happen():
    a = AnimationEngine(random.Random(7))
    intervals, last, t = [], 0.0, 0.0
    prev = 0
    for _ in range(int(300 / 0.016)):
        a.tick(0.016)
        t += 0.016
        assert 0.0 <= a.blink <= 1.0
        if a.blink_count != prev:
            intervals.append(round(t - last, 2))
            last, prev = t, a.blink_count
    assert 40 < a.blink_count < 250
    assert a.double_blink_count > 0
    assert len(set(intervals)) > 20           # not metronomic


def test_no_blink_when_eyes_closed():
    a = AnimationEngine(random.Random(1))
    for _ in range(int(60 / 0.016)):
        a.tick(0.016, can_blink=False)
    assert a.blink_count == 0


def test_gaze_follows_cursor_then_wanders():
    a = AnimationEngine(random.Random(3))
    for _ in range(60):
        a.set_cursor(0.9, -0.5)
        a.tick(0.016)
    assert a.gaze[0] > 0.6 and a.gaze[1] < -0.2 and a.mode == "cursor"
    for _ in range(int(12 / 0.016)):          # cursor stops moving
        a.tick(0.016)
    assert a.mode == "wander"


def test_every_expression_renders_visible_pixels(qapp):
    from PySide6.QtGui import QImage, QPainter, QColor
    from abyss.creature.face_widget import LH, LW, Style, render_face
    anim = AnimationEngine()
    for name in list(REQUIRED_25) + ["dizzy"]:
        c = ExpressionController()
        c.snap_to(name)
        img = QImage(LW, LH, QImage.Format_ARGB32_Premultiplied)
        img.fill(QColor(0, 0, 0, 0))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        render_face(p, anim.compose(c.params), Style(), 1.0)
        p.end()
        opaque = sum(1 for y in range(0, LH, 4) for x in range(0, LW, 4) if img.pixelColor(x, y).alpha() > 200)
        assert opaque > 40, name
        assert img.pixelColor(2, 2).alpha() == 0   # background stays transparent
