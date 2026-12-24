"""Memories, interaction history, usage stats, milestones and conversation log.
High-frequency writes (interactions, app usage) are buffered and flushed in batches."""
import json
import logging
import re
import threading
import time
from collections import defaultdict
from datetime import date

from .memory_models import Memory

log = logging.getLogger(__name__)
_WORD = re.compile(r"[a-z0-9']{3,}")


class MemoryManager:
    def __init__(self, db, privacy=None, settings=None):
        self.db = db
        self.privacy = privacy
        self.settings = settings
        self._buf_lock = threading.Lock()
        self._interactions = []
        self._usage = defaultdict(float)
        self._usage_cat = {}

    # ---- memories ----------------------------------------------------
    def add(self, kind, content, importance=0.5, ttl_days=None, source="user", allow_sensitive=False):
        content = (content or "").strip()
        if not content:
            return None
        sensitive = bool(self.privacy and self.privacy.is_sensitive(content))
        if sensitive and not allow_sensitive:
            log.info("refusing to store memory that looks sensitive")
            return None
        if source != "user" and self.privacy and not self.privacy.memory_allowed():
            return None
        now = time.time()
        if ttl_days is None and self.settings and kind in ("event", "notification", "note"):
            ttl_days = self.settings.get("privacy.memory_retention_days", 90)
        expires = now + ttl_days * 86400 if ttl_days else None
        return self.db.execute(
            "INSERT INTO memories(kind,content,importance,created_at,updated_at,expires_at,source,sensitive)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (kind, content, float(importance), now, now, expires, source, int(sensitive)))

    def get(self, mem_id):
        rows = self.db.query("SELECT * FROM memories WHERE id=?", (mem_id,))
        return Memory.from_row(rows[0]) if rows else None

    def list(self, kind=None, limit=500):
        self.purge_expired()
        if kind:
            rows = self.db.query("SELECT * FROM memories WHERE kind=? ORDER BY created_at DESC LIMIT ?", (kind, limit))
        else:
            rows = self.db.query("SELECT * FROM memories ORDER BY created_at DESC LIMIT ?", (limit,))
        return [Memory.from_row(r) for r in rows]

    def update(self, mem_id, content=None, importance=None, ttl_days=None, clear_expiry=False):
        m = self.get(mem_id)
        if not m:
            return False
        if content is not None:
            content = content.strip()
            if not content:
                return False
            m.content = content
        if importance is not None:
            m.importance = float(importance)
        if clear_expiry:
            m.expires_at = None
        elif ttl_days is not None:
            m.expires_at = time.time() + ttl_days * 86400
        self.db.execute("UPDATE memories SET content=?, importance=?, expires_at=?, updated_at=?, sensitive=? WHERE id=?",
                        (m.content, m.importance, m.expires_at, time.time(),
                         int(bool(self.privacy and self.privacy.is_sensitive(m.content))), mem_id))
        return True

    def delete(self, mem_id):
        self.db.execute("DELETE FROM memories WHERE id=?", (mem_id,))

    def delete_all(self, kind=None):
        if kind:
            self.db.execute("DELETE FROM memories WHERE kind=?", (kind,))
        else:
            self.db.execute("DELETE FROM memories")

    def purge_expired(self):
        self.db.execute("DELETE FROM memories WHERE expires_at IS NOT NULL AND expires_at < ?", (time.time(),))

    def relevant(self, query, n=5, kinds=("fact", "preference")):
        """Keyword-overlap retrieval; never returns sensitive entries."""
        words = set(_WORD.findall((query or "").lower()))
        q = ",".join("?" * len(kinds))
        rows = self.db.query(f"SELECT * FROM memories WHERE kind IN ({q}) AND sensitive=0", tuple(kinds))
        now = time.time()
        scored = []
        for r in rows:
            if r["expires_at"] and r["expires_at"] < now:
                continue
            overlap = len(words & set(_WORD.findall(r["content"].lower())))
            score = overlap * 2 + r["importance"] + (0.2 if now - r["created_at"] < 7 * 86400 else 0)
            if overlap or r["importance"] >= 0.8:
                scored.append((score, r))
        scored.sort(key=lambda s: s[0], reverse=True)
        return [Memory.from_row(r) for _, r in scored[:n]]

    # ---- buffered logs -----------------------------------------------
    def record_interaction(self, gesture, region=None):
        with self._buf_lock:
            self._interactions.append((time.time(), gesture, region))

    def add_app_seconds(self, app, category, seconds):
        with self._buf_lock:
            self._usage[app] += seconds
            self._usage_cat[app] = category

    def flush(self):
        with self._buf_lock:
            inter, self._interactions = self._interactions, []
            usage, self._usage = dict(self._usage), defaultdict(float)
            cats = dict(self._usage_cat)
        if inter and (self.privacy is None or self.privacy.memory_allowed()):
            self.db.executemany("INSERT INTO interactions(ts,gesture,region) VALUES(?,?,?)", inter)
        if usage and (self.privacy is None or self.privacy.usage_tracking_allowed()):
            day = date.today().isoformat()
            self.db.executemany(
                "INSERT INTO app_usage(day,app,category,seconds) VALUES(?,?,?,?) "
                "ON CONFLICT(day,app) DO UPDATE SET seconds=seconds+excluded.seconds",
                [(day, a, cats.get(a, ""), s) for a, s in usage.items()])

    def interaction_counts(self):
        self.flush()
        return {r["gesture"]: r["n"] for r in
                self.db.query("SELECT gesture, COUNT(*) n FROM interactions GROUP BY gesture")}

    def app_usage_today(self):
        self.flush()
        return self.db.query("SELECT app, category, seconds FROM app_usage WHERE day=? ORDER BY seconds DESC",
                             (date.today().isoformat(),))

    def log_mood(self, expression, variables):
        if self.privacy is None or self.privacy.memory_allowed():
            self.db.execute("INSERT INTO moods(ts,expression,vars) VALUES(?,?,?)",
                            (time.time(), expression, json.dumps(variables)))

    def preferred_expressions(self, n=3):
        rows = self.db.query("SELECT expression, COUNT(*) c FROM moods GROUP BY expression ORDER BY c DESC LIMIT ?", (n,))
        return [r["expression"] for r in rows]

    # ---- hardware history --------------------------------------------
    def add_stats(self, row):
        self.db.execute("INSERT INTO stats_history VALUES(?,?,?,?,?,?,?,?,?)",
                        (time.time(), row.get("cpu"), row.get("ram"), row.get("gpu"), row.get("cpu_temp"),
                         row.get("gpu_temp"), row.get("disk"), row.get("net_down"), row.get("net_up")))
        self.db.execute("DELETE FROM stats_history WHERE ts < ?", (time.time() - 14 * 86400,))

    def stats_since(self, minutes):
        return self.db.query("SELECT * FROM stats_history WHERE ts > ? ORDER BY ts", (time.time() - minutes * 60,))

    # ---- key/value, stats, milestones ---------------------------------
    def kv_get(self, key, default=None):
        rows = self.db.query("SELECT value FROM kv WHERE key=?", (key,))
        if not rows:
            return default
        try:
            return json.loads(rows[0]["value"])
        except ValueError:
            return default

    def kv_set(self, key, value):
        self.db.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (key, json.dumps(value)))

    def bump_stat(self, name, n=1):
        stats = self.kv_get("stats", {})
        stats[name] = stats.get(name, 0) + n
        self.kv_set("stats", stats)
        return stats[name]

    def stats(self):
        return self.kv_get("stats", {})

    def birth(self):
        b = self.kv_get("birth")
        if b is None:
            b = time.time()
            self.kv_set("birth", b)
        return b

    def age_days(self):
        return (time.time() - self.birth()) / 86400

    def add_milestone(self, key, data=None):
        if self.db.query("SELECT 1 FROM milestones WHERE key=?", (key,)):
            return False
        self.db.execute("INSERT INTO milestones(key,ts,data) VALUES(?,?,?)", (key, time.time(), json.dumps(data)))
        return True

    def milestones(self):
        return self.db.query("SELECT * FROM milestones ORDER BY ts")

    # ---- conversation --------------------------------------------------
    def add_turn(self, role, content):
        self.db.execute("INSERT INTO conversation(ts,role,content) VALUES(?,?,?)", (time.time(), role, content))
        self.db.execute("DELETE FROM conversation WHERE id NOT IN (SELECT id FROM conversation ORDER BY id DESC LIMIT 200)")

    def recent_turns(self, n=8):
        rows = self.db.query("SELECT role, content FROM conversation ORDER BY id DESC LIMIT ?", (n,))
        return list(reversed(rows))

    def clear_conversation(self):
        self.db.execute("DELETE FROM conversation")

    # ---- privacy actions -----------------------------------------------
    def export_json(self):
        self.flush()
        return {"memories": [m.__dict__ for m in self.list()],
                "milestones": self.milestones(), "stats": self.stats(),
                "interaction_counts": self.interaction_counts(),
                "conversation": self.recent_turns(200)}

    def wipe(self):
        """Delete every stored record (memories, logs, history, conversation)."""
        with self._buf_lock:
            self._interactions.clear()
            self._usage.clear()
        for t in ("memories", "interactions", "moods", "app_usage", "stats_history", "milestones", "conversation"):
            self.db.execute(f"DELETE FROM {t}")
        self.db.execute("DELETE FROM kv WHERE key NOT IN ('birth')")
