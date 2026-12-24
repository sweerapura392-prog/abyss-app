import time

import pytest

from abyss.memory.database import Database
from abyss.memory.memory_manager import MemoryManager
from abyss.security.privacy_manager import PrivacyManager


@pytest.fixture
def mm(settings, tmp_path):
    return MemoryManager(Database(tmp_path / "t.db"), PrivacyManager(settings), settings)


def test_crud(mm):
    i = mm.add("fact", "My cat is called Miso", importance=0.9)
    assert mm.get(i).content == "My cat is called Miso"
    assert mm.update(i, content="My cat is called Miso Soup")
    assert mm.list("fact")[0].content.endswith("Soup")
    mm.delete(i)
    assert mm.get(i) is None


def test_sensitive_data_refused(mm):
    for text in ("my password is hunter2", "card 4111 1111 1111 1111", "api_key = abc",
                 "sk-abcdefghijklmnopqrstuvwxyz123"):
        assert mm.add("fact", text) is None
    assert mm.list() == []
    i = mm.add("fact", "I like tea")
    assert not mm.update(i, content="")      # empty edit refused


def test_expiry(mm):
    i = mm.add("event", "temp", ttl_days=1)
    mm.db.execute("UPDATE memories SET expires_at=? WHERE id=?", (time.time() - 5, i))
    assert mm.list() == []


def test_relevant_retrieval_excludes_sensitive_and_ranks(mm):
    mm.add("fact", "User loves hiking in the mountains", importance=0.4)
    mm.add("fact", "User works as a nurse", importance=0.4)
    mm.add("fact", "Unrelated trivia", importance=0.1)
    got = [m.content for m in mm.relevant("any hiking plans?")]
    assert got[0].startswith("User loves hiking")
    assert "Unrelated trivia" not in got


def test_buffered_interactions_are_batched(mm):
    for _ in range(25):
        mm.record_interaction("pat", "forehead")
    assert mm.db.query("SELECT COUNT(*) c FROM interactions")[0]["c"] == 0   # not written yet
    mm.flush()
    assert mm.interaction_counts() == {"pat": 25}


def test_privacy_mode_blocks_automatic_writes(mm, settings):
    settings.set("privacy.privacy_mode", True)
    mm.record_interaction("click")
    mm.flush()
    assert mm.db.query("SELECT COUNT(*) c FROM interactions")[0]["c"] == 0
    assert mm.add("event", "auto thing", source="system") is None
    assert mm.add("fact", "explicit user fact") is not None    # explicit user action still allowed


def test_stats_milestones_and_birth(mm):
    assert mm.bump_stat("pat") == 1 and mm.bump_stat("pat", 2) == 3
    assert mm.add_milestone("x") and not mm.add_milestone("x")
    assert abs(mm.age_days()) < 0.01


def test_wipe_deletes_everything_but_birth(mm):
    mm.add("fact", "a")
    mm.bump_stat("pat")
    mm.add_turn("user", "hi")
    birth = mm.birth()
    mm.wipe()
    assert mm.list() == [] and mm.stats() == {} and mm.recent_turns() == []
    assert mm.birth() == birth


def test_corrupt_database_is_replaced(tmp_path):
    p = tmp_path / "bad.db"
    p.write_bytes(b"this is not a sqlite file" * 100)
    db = Database(p)
    db.execute("INSERT INTO kv VALUES('a','1')")
    assert db.query("SELECT * FROM kv")[0]["key"] == "a"
    assert list(tmp_path.glob("bad.corrupt-*"))
