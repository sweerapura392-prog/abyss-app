import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from abyss.creature.expression_engine import ExpressionController
from abyss.creature.personality_engine import PersonalityEngine
from abyss.intelligence.ai_manager import AIManager
from abyss.intelligence.context_builder import ContextBuilder
from abyss.intelligence.conversation_manager import ConversationManager
from abyss.intelligence.intents import LocalBrain, parse_intent
from abyss.intelligence.ollama_client import OllamaClient, OllamaError
from abyss.intelligence.response_parser import parse_response
from abyss.memory.database import Database
from abyss.memory.memory_manager import MemoryManager
from abyss.security.privacy_manager import PrivacyManager


class FakeOllama(BaseHTTPRequestHandler):
    models = ["tiny:1b"]

    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/version":
            self._send({"version": "0.0-test"})
        elif self.path == "/api/tags":
            self._send({"models": [{"name": m, "size": 1} for m in self.models]})
        else:
            self._send({}, 404)

    def do_POST(self):
        n = int(self.headers["Content-Length"])
        req = json.loads(self.rfile.read(n))
        FakeOllama.last = req
        if req["model"] not in self.models:
            return self._send({"error": f"model '{req['model']}' not found"}, 404)
        self.send_response(200)
        self.end_headers()
        for piece in ["[mood: ", "happy] ", "Hello ", "there!"]:
            self.wfile.write((json.dumps({"message": {"content": piece}, "done": False}) + "\n").encode())
        self.wfile.write((json.dumps({"done": True}) + "\n").encode())


@pytest.fixture
def server():
    srv = HTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def build(settings, tmp_path):
    priv = PrivacyManager(settings)
    mem = MemoryManager(Database(tmp_path / "ai.db"), priv, settings)
    pe, ex = PersonalityEngine("friendly"), ExpressionController()
    conv = ConversationManager(settings, mem, priv)
    ctx = ContextBuilder(settings, priv, mem, pe, ex)
    return AIManager(settings, ctx, conv, LocalBrain(pe)), ctx, mem, conv


def test_remote_hosts_are_rejected():
    for host in ("http://example.com:11434", "http://192.168.1.5:11434", "https://api.openai.com"):
        with pytest.raises(OllamaError):
            OllamaClient(host)
    OllamaClient("http://localhost:11434")


def test_client_against_fake_server(server):
    c = OllamaClient(server)
    assert c.is_running()
    assert [m["name"] for m in c.list_models()] == ["tiny:1b"]
    assert c.test_connection("tiny:1b")[0] is True
    ok, msg = c.test_connection("missing:7b")
    assert not ok and "not installed" in msg
    with pytest.raises(OllamaError) as e:
        c.chat("missing:7b", [{"role": "user", "content": "x"}])
    assert "ollama pull" in str(e.value) or "not found" in str(e.value)


def test_unreachable_server_is_handled():
    c = OllamaClient("http://127.0.0.1:9")
    assert c.is_running() is False
    ok, msg = c.test_connection()
    assert not ok and msg
    with pytest.raises(OllamaError):
        c.list_models()


def test_ai_manager_streams_and_parses_mood(qapp, settings, tmp_path, server):
    settings.set("ai.enabled", True)
    settings.set("ai.host", server)
    settings.set("ai.model", "tiny:1b")
    ai, ctx, mem, conv = build(settings, tmp_path)
    got = []
    ai.finished.connect(lambda t, m, used: got.append((t, m, used)))
    ai.ask("hello")
    ai._thread.join(5)
    qapp.processEvents()
    assert got == [("Hello there!", "happy", True)]
    assert conv.recent()[-1]["content"] == "Hello there!"
    sent = FakeOllama.last["messages"]
    assert sent[0]["role"] == "system" and "[mood:" in sent[0]["content"]


def test_ai_failure_falls_back_to_builtin_brain(qapp, settings, tmp_path):
    settings.set("ai.enabled", True)
    settings.set("ai.host", "http://127.0.0.1:9")
    settings.set("ai.model", "tiny:1b")
    ai, *_ = build(settings, tmp_path)
    got = []
    ai.finished.connect(lambda t, m, used: got.append((t, used)))
    ai.ask("hi there")
    ai._thread.join(10)
    qapp.processEvents()
    assert len(got) == 1 and got[0][1] is False and "AI offline" in got[0][0]
    assert ai.last_error


def test_ai_disabled_uses_builtin_brain_synchronously(qapp, settings, tmp_path):
    ai, *_ = build(settings, tmp_path)
    got = []
    ai.finished.connect(lambda t, m, used: got.append(used))
    ai.ask("hello")
    assert got == [False]


def test_context_respects_privacy_settings(settings, tmp_path):
    from abyss.monitoring.mock_data import make_snapshot
    ai, ctx, mem, conv = build(settings, tmp_path)
    mem.add("fact", "User's dog is named Rex", importance=0.9)
    snap = make_snapshot(cpu=33)
    p = ctx.system_prompt("how is my dog Rex", snap, "code.exe (programming)")
    assert "CPU 33%" in p and "Rex" in p and "code.exe" not in p      # app sharing is off by default
    settings.set("ai.include_app", True)
    assert "code.exe" in ctx.system_prompt("x", snap, "code.exe (programming)")
    settings.set("privacy.privacy_mode", True)
    p = ctx.system_prompt("how is my dog Rex", snap, "code.exe (programming)")
    assert "CPU" not in p and "Rex" not in p and "code.exe" not in p


def test_unavailable_sensors_are_reported_as_unavailable(settings, tmp_path):
    from abyss.monitoring.mock_data import make_snapshot
    ai, ctx, *_ = build(settings, tmp_path)
    p = ctx.system_prompt("x", make_snapshot(cpu_temp=None))
    assert "temp unavailable" in p


def test_response_parser():
    assert parse_response("[mood: Very Happy] Yay!") == ("Yay!", "extremely_happy")
    assert parse_response("No tag here") == ("No tag here", None)
    assert parse_response("[mood: nonsense] hi") == ("hi", None)
    assert len(parse_response("word " * 400)[0]) <= 504


def test_conversation_persistence_is_opt_in_and_skips_secrets(settings, tmp_path):
    ai, ctx, mem, conv = build(settings, tmp_path)
    conv.add("user", "hello")
    assert mem.recent_turns() == []
    settings.set("ai.remember_conversations", True)
    conv.add("user", "hello again")
    conv.add("user", "my password is swordfish")
    assert [t["content"] for t in mem.recent_turns()] == ["hello again"]


def test_intents():
    assert parse_intent("What's my PC status?").name == "status"
    assert parse_intent("remember that my sister is Ana").arg == "my sister is Ana"
    assert parse_intent("be sarcastic").arg == "sarcastic"
    assert parse_intent("go to sleep").name == "sleep"
    assert parse_intent("tell me a story") is None
