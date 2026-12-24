"""Microphone capture (push-to-talk only) and the VoiceManager that ties STT + TTS together.
The microphone is never opened unless the user granted permission and explicitly started
listening; `mic_active` is published whenever it is open so the UI can show a clear indicator."""
import logging
import threading

log = logging.getLogger(__name__)
SAMPLE_RATE = 16000
MAX_SECONDS = 20


class AudioManager:
    def __init__(self, permissions, bus=None):
        self.perm, self.bus = permissions, bus
        self._stream = None
        self._chunks = []
        self._lock = threading.Lock()
        self.active = False
        self.error = None

    @staticmethod
    def available():
        try:
            import sounddevice  # noqa: F401
            import numpy  # noqa: F401
            return True
        except Exception:
            return False

    def start(self):
        if self.active:
            return True
        if not self.perm.microphone_allowed():
            self.error = "Microphone access is disabled (Settings > Privacy)."
            return False
        if not self.available():
            self.error = "sounddevice is not installed."
            return False
        import sounddevice as sd
        self._chunks = []

        def cb(indata, frames, t, status):
            with self._lock:
                if sum(len(c) for c in self._chunks) < SAMPLE_RATE * MAX_SECONDS:
                    self._chunks.append(indata.copy())

        try:
            self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=cb)
            self._stream.start()
        except Exception as e:
            self.error = f"Could not open the microphone: {e}"
            self._stream = None
            return False
        self.active, self.error = True, None
        if self.bus:
            self.bus.publish("mic_active", True)
        return True

    def stop(self):
        """Close the microphone and return mono float32 samples (or None)."""
        import numpy as np
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                log.debug("closing stream failed", exc_info=True)
            self._stream = None
        was = self.active
        self.active = False
        if was and self.bus:
            self.bus.publish("mic_active", False)
        with self._lock:
            chunks, self._chunks = self._chunks, []
        if not chunks:
            return None
        return np.concatenate(chunks)[:, 0]


class VoiceManager:
    def __init__(self, settings, permissions, bus=None):
        from .speech_recognition import SpeechRecognizer
        from .speech_synthesis import SpeechSynthesizer
        self.settings, self.perm, self.bus = settings, permissions, bus
        self.audio = AudioManager(permissions, bus)
        self.stt = SpeechRecognizer(settings)
        self.tts = SpeechSynthesizer(settings, bus)
        self._timer = None
        self._worker = None

    def enabled(self):
        return bool(self.settings.get("voice.enabled", False))

    def status(self):
        return {"enabled": self.enabled(), "mic_permission": self.perm.microphone_allowed(),
                "capture": self.audio.available(), "stt": self.stt.status(), "tts": self.tts.status()}

    def start_listening(self):
        if not self.enabled():
            return False
        ok = self.audio.start()
        if ok:
            self._timer = threading.Timer(MAX_SECONDS, self.stop_listening)
            self._timer.daemon = True
            self._timer.start()
        elif self.bus and self.audio.error:
            self.bus.publish("voice_error", self.audio.error)
        return ok

    def stop_listening(self):
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if not self.audio.active:
            return
        audio = self.audio.stop()
        if audio is None or len(audio) < SAMPLE_RATE * 0.3:
            return
        self._worker = threading.Thread(target=self._transcribe, args=(audio,), daemon=True, name="abyss-stt")
        self._worker.start()

    def _transcribe(self, audio):
        try:
            text = self.stt.transcribe(audio)
        except Exception as e:
            log.warning("transcription failed: %s", e)
            if self.bus:
                self.bus.publish("voice_error", str(e))
            return
        if text and self.bus:
            self.bus.publish("voice_text", text)

    def speak(self, text):
        if self.enabled():
            self.tts.speak(text)

    def shutdown(self):
        if self._timer:
            self._timer.cancel()
        if self.audio.active:
            self.audio.stop()
        self.tts.shutdown()
        if self._worker:
            self._worker.join(2.0)
