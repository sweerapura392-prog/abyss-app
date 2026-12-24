"""Minimal Ollama client over the standard library. Only loopback hosts are accepted so the
AI can never be pointed at a remote/cloud endpoint, and system proxies are bypassed."""
import json
import logging
import os
import shutil
import urllib.error
import urllib.request
from urllib.parse import urlparse

log = logging.getLogger(__name__)
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}


class OllamaError(Exception):
    pass


INSTALL_GUIDE = """Setting up the optional local AI brain (Ollama)

1. Install Ollama for Windows from https://ollama.com/download (one-time download; afterwards everything runs offline).
2. Open a terminal and download a small model, for example:
       ollama pull llama3.2:3b        (about 2 GB, good on most PCs)
       ollama pull qwen2.5:1.5b       (smaller, for low-end machines)
3. Make sure Ollama is running (its tray icon is visible, or run `ollama serve`).
4. In Abyss: Settings > AI > enable, then press 'Refresh' and pick your model.
5. Use 'Test connection' to confirm. Abyss keeps working with its built-in personality if Ollama is missing.

Abyss only talks to Ollama on this computer (127.0.0.1)."""


class OllamaClient:
    def __init__(self, host="http://127.0.0.1:11434", timeout=90):
        parsed = urlparse(host if "://" in host else "http://" + host)
        if (parsed.hostname or "") not in LOCAL_HOSTS and f"[{parsed.hostname}]" not in LOCAL_HOSTS:
            raise OllamaError("Only a local Ollama server (127.0.0.1 / localhost) is allowed.")
        self.base = f"{parsed.scheme}://{parsed.netloc}"
        self.timeout = timeout
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    # ---- discovery ------------------------------------------------------------
    @staticmethod
    def is_installed():
        if shutil.which("ollama"):
            return True
        for var in ("LOCALAPPDATA", "ProgramFiles"):
            base = os.environ.get(var)
            if base and os.path.exists(os.path.join(base, "Programs" if var == "LOCALAPPDATA" else "", "Ollama", "ollama.exe")):
                return True
        return False

    def _request(self, path, data=None, timeout=None, stream=False):
        req = urllib.request.Request(self.base + path, data=None if data is None else json.dumps(data).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            resp = self._opener.open(req, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            try:
                body = json.loads(body).get("error", body)
            except ValueError:
                pass
            raise OllamaError(f"Ollama returned HTTP {e.code}: {body}")
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise OllamaError(f"Ollama is not reachable at {self.base} ({getattr(e, 'reason', e)})")
        return resp if stream else json.loads(resp.read().decode("utf-8"))

    def is_running(self, timeout=1.5):
        try:
            self._request("/api/version", timeout=timeout)
            return True
        except (OllamaError, ValueError):
            return False

    def list_models(self):
        data = self._request("/api/tags", timeout=5)
        return [{"name": m.get("name"), "size": m.get("size", 0)} for m in data.get("models", [])]

    # ---- chat -----------------------------------------------------------------------
    def chat_stream(self, model, messages, options=None, cancel=None):
        if not model:
            raise OllamaError("No model selected.")
        resp = self._request("/api/chat", {"model": model, "messages": messages, "stream": True,
                                           "options": options or {}}, stream=True)
        try:
            for raw in resp:
                if cancel is not None and cancel.is_set():
                    return
                line = raw.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if "error" in obj:
                    err = str(obj["error"])
                    if "not found" in err.lower():
                        err += f"  (install it with: ollama pull {model})"
                    raise OllamaError(err)
                piece = (obj.get("message") or {}).get("content", "")
                if piece:
                    yield piece
                if obj.get("done"):
                    return
        except (OSError, TimeoutError) as e:
            raise OllamaError(f"Connection to Ollama was interrupted ({e})")
        finally:
            resp.close()

    def chat(self, model, messages, options=None):
        return "".join(self.chat_stream(model, messages, options))

    def test_connection(self, model=None):
        """Returns (ok, human readable message)."""
        if not self.is_running():
            if not self.is_installed():
                return False, "Ollama does not appear to be installed. See the setup guide."
            return False, "Ollama is installed but its service is not running. Start Ollama and try again."
        try:
            models = self.list_models()
        except OllamaError as e:
            return False, str(e)
        if not models:
            return False, "Ollama is running but has no models. Run: ollama pull llama3.2:3b"
        if model:
            if model not in [m["name"] for m in models]:
                return False, f"Model '{model}' is not installed. Installed: {', '.join(m['name'] for m in models)}"
            try:
                self.chat(model, [{"role": "user", "content": "Say OK."}], {"num_predict": 8})
            except OllamaError as e:
                return False, f"Model failed to load or respond: {e}"
        return True, f"Connected. {len(models)} model(s) available."
