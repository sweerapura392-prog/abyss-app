"""SQLite wrapper: one connection, a lock, WAL mode, corruption recovery."""
import logging
import sqlite3
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS memories(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, content TEXT NOT NULL,
  importance REAL DEFAULT 0.5, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  expires_at REAL, source TEXT DEFAULT 'user', sensitive INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_mem_kind ON memories(kind);
CREATE TABLE IF NOT EXISTS interactions(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, gesture TEXT, region TEXT);
CREATE TABLE IF NOT EXISTS moods(ts REAL, expression TEXT, vars TEXT);
CREATE TABLE IF NOT EXISTS app_usage(day TEXT, app TEXT, category TEXT, seconds REAL, PRIMARY KEY(day, app));
CREATE TABLE IF NOT EXISTS stats_history(ts REAL, cpu REAL, ram REAL, gpu REAL, cpu_temp REAL,
  gpu_temp REAL, disk REAL, net_down REAL, net_up REAL);
CREATE TABLE IF NOT EXISTS milestones(key TEXT PRIMARY KEY, ts REAL, data TEXT);
CREATE TABLE IF NOT EXISTS conversation(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, role TEXT, content TEXT);
"""


class Database:
    def __init__(self, path):
        self.path = None if str(path) == ":memory:" else Path(path)
        self._lock = threading.RLock()
        self._conn = self._open(str(path))

    def _open(self, target):
        try:
            return self._connect(target)
        except sqlite3.DatabaseError:
            if self.path is None:
                raise
            log.exception("database corrupt; moving it aside and starting fresh")
            self.path.replace(self.path.with_suffix(f".corrupt-{int(time.time())}"))
            return self._connect(target)

    def _connect(self, target):
        conn = sqlite3.connect(target, check_same_thread=False, timeout=10)
        conn.row_factory = sqlite3.Row
        if self.path is not None:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                conn.close()
                raise sqlite3.DatabaseError("quick_check failed")
        conn.executescript(SCHEMA)
        conn.commit()
        return conn

    def execute(self, sql, params=()):
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur.lastrowid

    def executemany(self, sql, rows):
        if not rows:
            return
        with self._lock:
            self._conn.executemany(sql, rows)
            self._conn.commit()

    def query(self, sql, params=()):
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def close(self):
        with self._lock:
            try:
                self._conn.commit()
                self._conn.close()
            except sqlite3.Error:
                pass
