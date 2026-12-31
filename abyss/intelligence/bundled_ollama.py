r"""Runs the AI engine that ships inside the 'Abyss + AI' installer.

Layout (created by the installer build): <install dir>\ai\bundle.json, ai\engine\ollama.exe, ai\models\...
The engine runs on its OWN private port (default 11435) with its OWN model folder, so it never touches an
Ollama the user may already have. It is started when Abyss starts, stopped when Abyss exits, and on Windows is
placed in a Job Object so it is killed even if Abyss crashes. Without ai\bundle.json this module does nothing."""
import json
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..core.paths import data_dir
from .ollama_client import OllamaClient

log = logging.getLogger(__name__)
CREATE_NO_WINDOW = 0x08000000


class BundledOllama:
    def __init__(self, settings, memory=None, bus=None, ai_dir=None):
        self.settings, self.memory, self.bus = settings, memory, bus
        self.ai_dir = Path(ai_dir) if ai_dir else self.default_dir()
        self.proc = None
        self.state = "not bundled"
        self._job = None
        self._thread = None
        self._stop = threading.Event()
        self._adopted = False

    @staticmethod
    def default_dir():
        env = os.environ.get("ABYSS_AI_DIR")
        if env:
            return Path(env)
        if getattr(sys, "frozen", False):
            return Path(sys.executable).parent / "ai"
        return Path(__file__).resolve().parents[2] / "ai"

    def locate(self):
        try:
            meta = json.loads((self.ai_dir / "bundle.json").read_text("utf-8"))
            engine = self.ai_dir / meta["engine"]
            if not engine.exists() or not meta.get("model"):
                return None
        except (OSError, ValueError, KeyError):
            return None
        meta["_engine"], meta["_models"] = engine, self.ai_dir / meta.get("models", "models")
        meta["port"] = int(meta.get("port", 11435))
        return meta

    def available(self):
        return self.locate() is not None

    def enabled(self):
        return bool(self.settings.get("ai.use_bundled_engine", True))

    def host(self, meta=None):
        meta = meta or self.locate()
        return f"http://127.0.0.1:{meta['port']}" if meta else None

    def status_text(self):
        if not self.available():
            return "No bundled AI (install the 'Abyss + AI' version to get one)"
        return f"Bundled AI engine: {self.state}"

    # ---- start ---------------------------------------------------------------------
    def start_async(self):
        if not self.enabled() or not self.available():
            return False
        if self._thread and self._thread.is_alive():
            return True
        self._stop.clear()
        self.state = "starting"
        self._thread = threading.Thread(target=self._run, name="abyss-bundled-ai", daemon=True)
        self._thread.start()
        return True

    def _run(self):
        try:
            self._start()
        except Exception as e:
            log.exception("bundled AI failed to start")
            self.state = f"failed ({e})"

    def _start(self):
        meta = self.locate()
        client = OllamaClient(self.host(meta), timeout=10)
        if client.is_running(timeout=1.0):           # engine from a previous run of ours: reuse it
            self._adopted = True
        else:
            self._spawn(meta)
            deadline = time.monotonic() + 90
            while not client.is_running(timeout=1.0):
                if self._stop.is_set():
                    return
                if self.proc.poll() is not None:
                    raise RuntimeError(f"engine exited with code {self.proc.returncode}; see logs\\ollama.log")
                if time.monotonic() > deadline:
                    raise RuntimeError("engine did not become ready within 90 s")
                time.sleep(0.4)
        names = [m["name"] for m in client.list_models()]
        if meta["model"] not in names:
            raise RuntimeError(f"bundled model '{meta['model']}' not found (found: {', '.join(names) or 'none'})")
        self.state = "ready"
        if self.bus:
            self.bus.publish("bundled_ready", {"host": self.host(meta), "model": meta["model"]})
        try:                                         # warm the model so the first chat is fast
            client._request("/api/generate", {"model": meta["model"], "keep_alive": "10m"}, timeout=120)
        except Exception:
            log.debug("model preload failed", exc_info=True)

    def _spawn(self, meta):
        logdir = data_dir() / "logs"
        logdir.mkdir(parents=True, exist_ok=True)
        logf = open(logdir / "ollama.log", "ab")
        env = dict(os.environ, OLLAMA_HOST=f"127.0.0.1:{meta['port']}", OLLAMA_MODELS=str(meta["_models"]),
                   OLLAMA_KEEP_ALIVE="10m", OLLAMA_NOPRUNE="1")
        kw = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}
        self.proc = subprocess.Popen([str(meta["_engine"]), "serve"], env=env, stdout=logf, stderr=logf,
                                     stdin=subprocess.DEVNULL, cwd=str(meta["_engine"].parent), **kw)
        self._kill_on_close(self.proc)

    def _kill_on_close(self, proc):
        """Windows: put the engine in a Job Object that dies with Abyss, even after a hard crash."""
        if os.name != "nt":
            return
        try:
            import ctypes
            from ctypes import wintypes as w

            class BASIC(ctypes.Structure):
                _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", w.DWORD),
                            ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", w.DWORD), ("f", ctypes.c_size_t),
                            ("g", w.DWORD), ("h", w.DWORD)]

            class IOC(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in "abcdef"]

            class EXT(ctypes.Structure):
                _fields_ = [("Basic", BASIC), ("Io", IOC), ("a", ctypes.c_size_t), ("b", ctypes.c_size_t),
                            ("c", ctypes.c_size_t), ("d", ctypes.c_size_t)]

            k32 = ctypes.windll.kernel32
            k32.CreateJobObjectW.restype = w.HANDLE
            job = k32.CreateJobObjectW(None, None)
            info = EXT()
            info.Basic.LimitFlags = 0x2000                      # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            k32.AssignProcessToJobObject(job, w.HANDLE(int(proc._handle)))
            self._job = job                                     # keep the handle alive for the app's lifetime
        except Exception:
            log.debug("job object setup failed", exc_info=True)

    # ---- settings (call on the GUI thread) -----------------------------------------------
    def apply(self, payload):
        """Point the AI settings at the bundled engine. Enables AI + selects the model on first run only,
        so a user who later turns the AI off keeps it off. Returns True on first run."""
        self.settings.set("ai.host", payload["host"])
        first = not (self.memory.kv_get("bundled_ai_configured") if self.memory else False)
        if first:
            self.settings.set("ai.model", payload["model"])
            self.settings.set("ai.enabled", True)
            if self.memory:
                self.memory.kv_set("bundled_ai_configured", True)
        return first

    # ---- stop ----------------------------------------------------------------------------------
    def stop(self):
        self._stop.set()
        p, self.proc = self.proc, None
        if p is not None and p.poll() is None:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, timeout=10,
                                   creationflags=CREATE_NO_WINDOW)
                else:
                    p.terminate()
                    try:
                        p.wait(3)
                    except subprocess.TimeoutExpired:
                        p.kill()
            except Exception:
                log.exception("could not stop the bundled engine")
        if self._thread:
            self._thread.join(2.0)
            self._thread = None
        if self.available():
            self.state = "stopped"
