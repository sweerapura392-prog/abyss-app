from abyss.creature.animation_engine import AnimationEngine
from abyss.creature.behaviour_engine import Speaker
from abyss.creature.expression_engine import ExpressionController
from abyss.creature.face_widget import region_at
from abyss.creature.gesture_detector import GestureDetector
from abyss.creature.interaction_engine import InteractionEngine
from abyss.creature.personality_engine import PersonalityEngine


def names(gs):
    return [g.name for g in gs]


def test_click_and_double_click():
    d = GestureDetector()
    d.press((10, 10), "body", t=0)
    assert names(d.release(t=0.05)) == ["click"]
    d.press((10, 10), "body", t=0.2)
    assert names(d.release(t=0.25)) == ["double_click"]


def test_repeated_poking():
    d = GestureDetector()
    out = []
    for i in range(5):
        d.press((0, 0), "body", t=i * 0.6)
        out += names(d.release(t=i * 0.6 + 0.05))
    assert "poke_repeat" in out and out.count("click") == 5


def test_slow_clicks_are_not_poking():
    d = GestureDetector()
    out = []
    for i in range(6):
        d.press((0, 0), "body", t=i * 5.0)
        out += names(d.release(t=i * 5.0 + 0.05))
    assert "poke_repeat" not in out


def test_drag_then_drop():
    d = GestureDetector()
    d.press((0, 0), "mouth", t=0)
    out = names(d.move((20, 0), t=0.1)) + names(d.move((60, 5), t=0.2))
    assert out == ["drag_start"]
    assert names(d.release(t=0.3)) == ["drop"]


def test_pat_on_forehead_is_stroking_not_dragging():
    d = GestureDetector()
    d.press((100, 50), "forehead", t=0)
    out = []
    x = 100
    for i, step in enumerate([8, 8, -16, -16, 16, 16, -16, -16, 16, 16, -16, 16]):
        x += step
        out += names(d.move((x, 50), t=0.1 * (i + 1)))
    assert "pat" in out and "drag_start" not in out
    assert "pat_continue" in out
    assert names(d.release(t=2.0)) == ["pat_end"]


def test_long_pull_on_forehead_drags():
    d = GestureDetector()
    d.press((100, 50), "forehead", t=0)
    out = names(d.move((130, 50), t=0.1)) + names(d.move((180, 50), t=0.2))
    assert "drag_start" in out


def test_shake_detected_during_drag():
    d = GestureDetector()
    d.press((0, 0), "body", t=0)
    d.move((20, 0), t=0.05)
    out, x, t = [], 20, 0.05
    for i in range(10):
        x += 40 if i % 2 == 0 else -40
        t += 0.08
        out += names(d.move((x, 0), t=t))
    assert "shake" in out


def test_hold():
    d = GestureDetector()
    d.press((0, 0), "body", t=0)
    assert names(d.tick(t=0.3)) == []
    assert names(d.tick(t=0.7)) == ["hold_start"]
    assert names(d.release(t=1.0)) == ["hold_end"]


def test_right_button_is_push_to_talk():
    d = GestureDetector()
    assert names(d.press((0, 0), "body", button="right", t=0)) == ["ptt_start"]
    assert names(d.release(t=1)) == ["ptt_end"]


def test_regions():
    assert region_at(160 - 58, 130 - 18) == "left_eye"
    assert region_at(160 + 58, 130 - 18) == "right_eye"
    assert region_at(160, 130 - 80) == "forehead"
    assert region_at(160, 130 + 56) == "mouth"
    assert region_at(160 + 110, 130 + 40) == "right_cheek"
    assert region_at(2, 2) is None


class Bus:
    def __init__(self):
        self.events = []

    def publish(self, t, p=None):
        self.events.append((t, p))


def make_engine(settings, clock):
    ex = ExpressionController(clock=clock)
    pe = PersonalityEngine("friendly")
    bus = Bus()
    sp = Speaker(pe, settings, bus, clock=clock)
    menu = []
    ie = InteractionEngine(ex, pe, AnimationEngine(), sp, None, settings, bus, on_menu=lambda: menu.append(1),
                           clock=clock)
    return ie, ex, pe, bus, menu


def test_engine_reactions(settings, clock):
    from abyss.creature.gesture_detector import Gesture
    ie, ex, pe, bus, menu = make_engine(settings, clock)
    ie.handle(Gesture("click", "left_eye"))
    ex.update(0.016)
    assert ex.current == "surprised"
    ie.handle(Gesture("double_click"))
    assert menu
    a0 = pe.vars["affection"]
    ie.handle(Gesture("pat", "forehead"))
    ex.update(0.016)
    assert ex.current == "extremely_happy" and pe.vars["affection"] > a0
    ie.handle(Gesture("shake"))
    ex.update(0.016)
    assert ex.current == "dizzy"


def test_poke_escalates_to_angry(settings, clock):
    from abyss.creature.gesture_detector import Gesture
    ie, ex, pe, *_ = make_engine(settings, clock)
    ie.handle(Gesture("poke_repeat", "body", {"count": 4}))
    ex.update(0.016)
    assert ex.current == "annoyed"
    clock.advance(10)
    ie.handle(Gesture("poke_repeat", "body", {"count": 8}))
    ex.update(0.016)
    assert ex.current == "angry"


def test_secret_sequence_and_tickle(settings, clock):
    from abyss.creature.gesture_detector import Gesture
    ie, ex, pe, bus, _ = make_engine(settings, clock)
    for r in ["left_eye", "left_eye", "right_eye", "right_eye", "mouth"]:
        clock.advance(0.3)
        ie.handle(Gesture("click", r))
    assert ("secret", "diagnostic_mode") in bus.events
    clock.advance(20)
    for _ in range(6):
        clock.advance(0.3)
        ie.handle(Gesture("click", "mouth"))
    ex.update(0.016)
    assert ex.current == "laughing"
