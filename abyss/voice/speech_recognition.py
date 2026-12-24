"""Offline speech-to-text with faster-whisper. The model is loaded from local files only; the
app never downloads anything by itself (run `python -m abyss.tools.fetch_models` explicitly)."""
import logging
import threading

from ..core.paths import data_dir

log = logging.getLogger(__name__)


class SpeechRecognizer:
    def __init__(self, settings):
        self.settings = settings
        self._model = None
        self._lock = threading.Lock()

    @staticmethod
    def available():
        try:
            import faster_whisper  # noqa: F401
            return True
        except Exception:
            return False

    def model_dir(self):
        return data_dir() / "models" / "whisper"

    def status(self):
        if not self.available():
            return "faster-whisper is not installed (pip install faster-whisper)"
        size = self.settings.get("voice.stt_model", "base")
        return f"faster-whisper ready (model '{size}', loaded on first use)"

    def load(self):
        with self._lock:
            if self._model is not None:
                return self._model
            if not self.available():
                raise RuntimeError("faster-whisper is not installed.")
            from faster_whisper import WhisperModel
            size = self.settings.get("voice.stt_model", "base")
            try:
                self._model = WhisperModel(size, device="cpu", compute_type="int8",
                                           download_root=str(self.model_dir()), local_files_only=True)
            except Exception as e:
                raise RuntimeError(f"Speech model '{size}' is not downloaded. Run: python -m abyss.tools.fetch_models "
                                   f"--whisper {size}  ({type(e).__name__})")
            return self._model

    def transcribe(self, audio):
        model = self.load()
        lang = self.settings.get("voice.stt_language", "en") or None
        segments, _ = model.transcribe(audio, language=lang, vad_filter=True, beam_size=1)
        return " ".join(s.text.strip() for s in segments).strip()
