"""Coordinates the optional local model. Inference runs on a worker thread; results come back as
Qt signals. If the model is unavailable, the built-in LocalBrain answers instead."""
import logging
import threading

from PySide6.QtCore import QObject, Signal

from .ollama_client import INSTALL_GUIDE, OllamaClient, OllamaError
from .response_parser import parse_response

log = logging.getLogger(__name__)


class AIManager(QObject):
    token = Signal(str)
    finished = Signal(str, str, bool)   # text, mood, used_ai
    document_ready = Signal(str, str)   # topic, markdown text
    document_failed = Signal(str)
    failed = Signal(str)

    def __init__(self, settings, context, conversation, local_brain, parent=None):
        super().__init__(parent)
        self.settings, self.context, self.conversation, self.brain = settings, context, conversation, local_brain
        self._cancel = threading.Event()
        self._thread = None
        self.last_error = None

    def enabled(self):
        return bool(self.settings.get("ai.enabled", False))

    def client(self):
        return OllamaClient(self.settings.get("ai.host", "http://127.0.0.1:11434"),
                            float(self.settings.get("ai.timeout", 90)))

    def status(self):
        """Blocking; call from a worker. Never raises."""
        info = {"installed": OllamaClient.is_installed(), "running": False, "models": [], "message": "",
                "guide": INSTALL_GUIDE}
        try:
            c = self.client()
        except OllamaError as e:
            info["message"] = str(e)
            return info
        info["running"] = c.is_running()
        if info["running"]:
            try:
                info["models"] = [m["name"] for m in c.list_models()]
            except OllamaError as e:
                info["message"] = str(e)
        else:
            info["message"] = "Ollama is installed but not running." if info["installed"] else "Ollama is not installed."
        return info

    def test(self):
        try:
            return self.client().test_connection(self.settings.get("ai.model") or None)
        except OllamaError as e:
            return False, str(e)

    def busy(self):
        return self._thread is not None and self._thread.is_alive()

    def cancel(self):
        self._cancel.set()

    def stop(self):
        self._cancel.set()
        if self._thread:
            self._thread.join(2.0)

    def ask(self, text, metrics=None, foreground=None):
        """Always results in exactly one `finished` or `failed` signal."""
        if self.busy():
            self.failed.emit("Still thinking about the last message...")
            return
        self.conversation.add("user", text)
        if not self.enabled() or not self.settings.get("ai.model"):
            self._fallback(text)
            return
        history = self.conversation.recent()[:-1]
        self._cancel.clear()
        self._thread = threading.Thread(target=self._run, args=(text, history, metrics, foreground),
                                        name="abyss-ai", daemon=True)
        self._thread.start()

    def _fallback(self, text, note=None):
        reply, mood = self.brain.reply(text)
        if note:
            reply = f"{reply}\n({note})"
        self.conversation.add("assistant", reply)
        self.finished.emit(reply, mood, False)

    def _run(self, text, history, metrics, foreground):
        try:
            client = self.client()
            model = self.settings.get("ai.model")
            msgs = self.context.build(text, history, metrics, foreground)
            opts = {"temperature": float(self.settings.get("ai.temperature", 0.8)),
                    "num_predict": int(self.settings.get("ai.max_tokens", 160))}
            parts = []
            for piece in client.chat_stream(model, msgs, opts, self._cancel):
                parts.append(piece)
                self.token.emit(piece)
            if self._cancel.is_set():
                return
            clean, mood = parse_response("".join(parts))
            if not clean:
                raise OllamaError("The model returned an empty reply.")
            self.conversation.add("assistant", clean)
            self.last_error = None
            self.finished.emit(clean, mood or "neutral", True)
        except OllamaError as e:
            self.last_error = str(e)
            log.warning("AI request failed: %s", e)
            self._fallback(text, note="AI offline: " + str(e)[:120])
        except Exception as e:
            log.exception("unexpected AI failure")
            self.last_error = str(e)
            self._fallback(text, note="AI error; using built-in brain")

    DOC_PROMPT = ("You write short, clear documents. Start with a title line beginning with '# ', then well-organised "
                  "content in simple Markdown (short paragraphs, bullet lists, '##' headings), about 250-450 words. "
                  "Do not invent statistics, quotes or sources; if you are not sure of a fact, say so. "
                  "No preamble and no closing remarks.")

    def ask_document(self, topic):
        """Asynchronously writes a document; ends in exactly one document_ready or document_failed signal."""
        if self.busy():
            self.document_failed.emit("I'm still busy with another request.")
            return
        if not self.enabled() or not self.settings.get("ai.model"):
            self.document_failed.emit("My AI brain isn't on, so I can't write documents.")
            return
        self._cancel.clear()
        self._thread = threading.Thread(target=self._run_doc, args=(topic,), name="abyss-ai-doc", daemon=True)
        self._thread.start()

    def _run_doc(self, topic):
        try:
            msgs = [{"role": "system", "content": self.DOC_PROMPT},
                    {"role": "user", "content": f"Write a document about: {topic}"}]
            opts = {"temperature": 0.6, "num_predict": int(self.settings.get("ai.doc_tokens", 700))}
            text = "".join(self.client().chat_stream(self.settings.get("ai.model"), msgs, opts, self._cancel)).strip()
            if self._cancel.is_set():
                return
            if not text:
                raise OllamaError("The model returned an empty reply.")
            self.document_ready.emit(topic, text)
        except OllamaError as e:
            log.warning("document request failed: %s", e)
            self.document_failed.emit(f"The AI couldn't write it: {str(e)[:120]}")
        except Exception:
            log.exception("unexpected document failure")
            self.document_failed.emit("Something went wrong while writing the document.")
