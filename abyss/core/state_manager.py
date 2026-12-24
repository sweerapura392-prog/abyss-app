"""Persistent settings with dotted-key access, change listeners, atomic saves and
corruption recovery."""
import copy
import json
import logging
import os
import threading
from pathlib import Path

from .paths import data_dir, resource

log = logging.getLogger(__name__)


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load_defaults() -> dict:
    defaults = {}
    try:
        defaults = json.loads(resource("config", "default_settings.json").read_text("utf-8"))
        defaults["thresholds"] = json.loads(resource("config", "thresholds.json").read_text("utf-8"))
    except Exception:
        log.exception("could not read bundled default settings")
    return defaults


def _compatible(default, value) -> bool:
    if default is None or value is None:
        return True
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, (int, float)):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, type(default))


def _filter_known(defaults: dict, incoming: dict) -> dict:
    out = {}
    for k, v in incoming.items():
        if k not in defaults:
            continue
        d = defaults[k]
        if isinstance(d, dict) and isinstance(v, dict):
            out[k] = v if not d else _filter_known(d, v)
        elif _compatible(d, v):
            out[k] = v
    return out


class Settings:
    def __init__(self, path=None, defaults=None):
        self.path = Path(path) if path else data_dir() / "settings.json"
        self._defaults = defaults if defaults is not None else load_defaults()
        self._data = copy.deepcopy(self._defaults)
        self._lock = threading.RLock()
        self._listeners = []
        self._dirty = False
        self.load()

    # ---- persistence -------------------------------------------------
    def load(self):
        if not self.path.exists():
            return
        try:
            user = json.loads(self.path.read_text("utf-8"))
            if not isinstance(user, dict):
                raise ValueError("settings root is not an object")
            with self._lock:
                self._data = deep_merge(self._defaults, user)
        except Exception:
            log.exception("settings file unreadable; keeping a backup and using defaults")
            try:
                self.path.replace(self.path.with_suffix(".json.bak"))
            except OSError:
                pass

    def save(self):
        with self._lock:
            payload = json.dumps(self._data, indent=2, ensure_ascii=False)
            self._dirty = False
        tmp = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(payload, "utf-8")
            os.replace(tmp, self.path)
        except OSError:
            log.exception("could not save settings")
            self._dirty = True

    def flush(self):
        if self._dirty:
            self.save()

    # ---- access ------------------------------------------------------
    def get(self, key, default=None):
        with self._lock:
            node = self._data
            for part in key.split("."):
                if isinstance(node, dict) and part in node:
                    node = node[part]
                else:
                    return default
            return node

    def set(self, key, value):
        parts = key.split(".")
        with self._lock:
            node = self._data
            for p in parts[:-1]:
                nxt = node.get(p)
                if not isinstance(nxt, dict):
                    nxt = node[p] = {}
                node = nxt
            if key and node.get(parts[-1]) == value and parts[-1] in node:
                return
            node[parts[-1]] = value
            self._dirty = True
        for fn in list(self._listeners):
            try:
                fn(key, value)
            except Exception:
                log.exception("settings listener failed")

    def on_change(self, fn):
        self._listeners.append(fn)

    def reset(self):
        with self._lock:
            self._data = copy.deepcopy(self._defaults)
            self._dirty = True
        for fn in list(self._listeners):
            fn("*", None)

    def as_dict(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._data)

    # ---- import / export --------------------------------------------
    def export_to(self, path):
        Path(path).write_text(json.dumps(self.as_dict(), indent=2), "utf-8")

    def import_from(self, path) -> int:
        """Merge a settings file. Unknown keys and wrongly-typed values are ignored."""
        incoming = json.loads(Path(path).read_text("utf-8"))
        if not isinstance(incoming, dict):
            raise ValueError("not a settings file")
        clean = _filter_known(self._defaults, incoming)
        with self._lock:
            self._data = deep_merge(self._data, clean)
            self._dirty = True
        for fn in list(self._listeners):
            fn("*", None)
        return len(clean)
