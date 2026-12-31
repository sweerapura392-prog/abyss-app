import json
import os
import socket
import stat
import sys
import time

import pytest

from abyss.intelligence.bundled_ollama import BundledOllama
from abyss.intelligence.ollama_client import OllamaClient

FAKE_SERVER = '''
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
port = int(os.environ["OLLAMA_HOST"].split(":")[1])
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _j(self, o):
        b = json.dumps(o).encode(); self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        self._j({"version": "fake"} if self.path == "/api/version" else {"models": [{"name": "tiny:1b", "size": 1}]})
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0))); self._j({"done": True})
HTTPServer(("127.0.0.1", port), H).serve_forever()
'''


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Bus:
    def __init__(self):
        self.events = []

    def publish(self, t, p=None):
        self.events.append((t, p))


def make_bundle(tmp_path, model="tiny:1b", crash=False):
    ai = tmp_path / "ai"
    (ai / "engine").mkdir(parents=True)
    (ai / "models").mkdir()
    (ai / "engine" / "fake_server.py").write_text(FAKE_SERVER)
    sh = ai / "engine" / "ollama"
    sh.write_text("#!/bin/sh\nexit 1\n" if crash else f'#!/bin/sh\nexec "{sys.executable}" "$(dirname "$0")/fake_server.py"\n')
    sh.chmod(sh.stat().st_mode | stat.S_IEXEC)
    port = free_port()
    (ai / "bundle.json").write_text(json.dumps({"engine": "engine/ollama", "models": "models", "model": model,
                                                "port": port}))
    return ai, port


def wait_state(b, want, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if b.state.startswith(want):
            return True
        time.sleep(0.1)
    return False


def test_without_bundle_nothing_happens(settings, tmp_path):
    b = BundledOllama(settings, ai_dir=tmp_path / "nothing")
    assert not b.available() and b.start_async() is False
    assert "install the 'Abyss + AI'" in b.status_text()
    b.stop()


def test_starts_on_private_port_publishes_and_stops(settings, tmp_path):
    ai, port = make_bundle(tmp_path)
    bus = Bus()
    b = BundledOllama(settings, bus=bus, ai_dir=ai)
    assert b.start_async()
    assert wait_state(b, "ready"), b.state
    assert b.proc is not None and b.proc.poll() is None
    assert OllamaClient(f"http://127.0.0.1:{port}").is_running()
    assert port != 11434                                   # never the default Ollama port
    assert bus.events == [("bundled_ready", {"host": f"http://127.0.0.1:{port}", "model": "tiny:1b"})]
    proc = b.proc
    b.stop()
    assert proc.poll() is not None                          # engine process is gone
    assert not OllamaClient(f"http://127.0.0.1:{port}").is_running(timeout=0.5)


def test_apply_enables_ai_once_and_respects_later_opt_out(settings, tmp_path):
    from abyss.memory.database import Database
    from abyss.memory.memory_manager import MemoryManager
    ai, port = make_bundle(tmp_path)
    mem = MemoryManager(Database(tmp_path / "m.db"))
    b = BundledOllama(settings, mem, ai_dir=ai)
    payload = {"host": f"http://127.0.0.1:{port}", "model": "tiny:1b"}
    assert b.apply(payload) is True
    assert settings.get("ai.enabled") is True and settings.get("ai.model") == "tiny:1b"
    assert settings.get("ai.host") == payload["host"]
    settings.set("ai.enabled", False)                        # user turns the AI off
    assert b.apply(payload) is False
    assert settings.get("ai.enabled") is False               # not switched back on at next launch


def test_reuses_engine_already_running_on_our_port(settings, tmp_path):
    ai, port = make_bundle(tmp_path)
    first = BundledOllama(settings, ai_dir=ai)
    first.start_async()
    assert wait_state(first, "ready")
    second = BundledOllama(settings, ai_dir=ai)              # e.g. after an Abyss restart
    second.start_async()
    assert wait_state(second, "ready")
    assert second.proc is None and second._adopted
    first.stop()


def test_disabled_by_setting(settings, tmp_path):
    ai, _ = make_bundle(tmp_path)
    settings.set("ai.use_bundled_engine", False)
    assert BundledOllama(settings, ai_dir=ai).start_async() is False


def test_missing_model_is_reported(settings, tmp_path):
    ai, _ = make_bundle(tmp_path, model="other:7b")
    b = BundledOllama(settings, ai_dir=ai)
    b.start_async()
    assert wait_state(b, "failed")
    assert "not found" in b.state
    b.stop()


def test_engine_crash_is_reported_not_raised(settings, tmp_path):
    ai, _ = make_bundle(tmp_path, crash=True)
    b = BundledOllama(settings, ai_dir=ai)
    b.start_async()
    assert wait_state(b, "failed")
    assert "exited" in b.state
    b.stop()


def test_corrupt_bundle_json_is_ignored(settings, tmp_path):
    ai = tmp_path / "ai"
    ai.mkdir()
    (ai / "bundle.json").write_text("{nope")
    assert not BundledOllama(settings, ai_dir=ai).available()
