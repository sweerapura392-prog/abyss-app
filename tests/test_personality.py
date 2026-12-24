import random

from abyss.creature.personality_engine import LINES, PRESETS, VARS, PersonalityEngine


def test_presets_complete_and_in_range():
    for name in PRESETS:
        p = PersonalityEngine(name, rng=random.Random(1))
        assert set(p.vars) == set(VARS)
        assert all(0 <= v <= 1 for v in p.vars.values())
        assert p.line("pat")
        assert name in LINES


def test_pat_raises_affection_poke_raises_annoyance():
    p = PersonalityEngine("friendly")
    a0, n0 = p.vars["affection"], p.vars["annoyance"]
    p.apply_event("pat")
    assert p.vars["affection"] > a0
    for _ in range(5):
        p.apply_event("poke_repeat")
    assert p.vars["annoyance"] > n0 + 0.25


def test_values_stay_clamped():
    p = PersonalityEngine("chaotic")
    for _ in range(500):
        p.apply_event("pat")
        p.apply_event("shake")
    assert all(0 <= v <= 1 for v in p.vars.values())


def test_decay_returns_toward_baseline():
    p = PersonalityEngine("friendly")
    for _ in range(10):
        p.apply_event("poke_repeat")
    high = p.vars["annoyance"]
    for _ in range(2000):
        p.tick(2.0)
    assert p.vars["annoyance"] < high * 0.3


def test_system_stress_raises_stress():
    p = PersonalityEngine("friendly")
    for _ in range(300):
        p.tick(2.0, system_stress=1.0)
    assert p.vars["stress"] > 0.5
    assert p.suggest_expression() == "worried"


def test_affection_sensitivity_setting(settings):
    settings.set("personality.affection_sensitivity", 2.0)
    a, b = PersonalityEngine("friendly", settings), PersonalityEngine("friendly")
    a.vars["affection"] = b.vars["affection"] = 0.1
    a.apply_event("pat")
    b.apply_event("pat")
    assert a.vars["affection"] > b.vars["affection"]


def test_random_events_vary_and_respect_zero_frequency(settings):
    p = PersonalityEngine("chaotic", settings, rng=random.Random(5))
    events = {p.random_event() for _ in range(300)}
    assert len(events) >= 5
    settings.set("personality.random_frequency", 0)
    assert p.random_interval() is None


def test_serialisation_roundtrip():
    p = PersonalityEngine("shy")
    p.apply_event("pat")
    q = PersonalityEngine("friendly")
    q.load(p.to_dict())
    assert q.preset == "shy" and q.vars == p.vars
    q.load({"vars": {"energy": 5, "bogus": 1}})   # bad data is clamped / ignored
    assert q.vars["energy"] == 1.0


def test_circadian_energy_lower_at_night():
    import time
    night = PersonalityEngine("friendly", clock=lambda: time.mktime((2026, 1, 1, 3, 0, 0, 0, 0, -1)))
    day = PersonalityEngine("friendly", clock=lambda: time.mktime((2026, 1, 1, 10, 0, 0, 0, 0, -1)))
    for _ in range(3000):
        night.tick(2.0)
        day.tick(2.0)
    assert night.vars["energy"] < day.vars["energy"]
