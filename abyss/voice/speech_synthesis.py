"""Offline text-to-speech. Engines: Piper (if its executable and a voice model are present) or the
built-in Windows SAPI voices. Speech runs on its own worker thread and never blocks the UI."""
import logging
import os
import queue
import shutil
import subprocess
import tempfile
import threading
from xml.sax.saxutils import escape

from ..core.paths import data_dir

log = logging.getLogger(__name__)


class SpeechSynthesizer:
    def __init__(self, settings, bus=None):
        self.settings, self.bus = settings, bus
        self._q = queue.Queue(maxsize=3)
        self._thread = None
        self._stop = threading.Event()
        self.speaking = False

    # ---- engine discovery --------------------------------------------------------
    def piper_paths(self):
        exe = shutil.which("piper") or shutil.which("piper.exe")
        pdir = data_dir() / "piper"
        if not exe and (pdir / "piper.exe").exists():
            exe = str(pdir / "piper.exe")
        voice = self.settings.get("voice.tts_voice", "")
        models = (data_dir() / "models" / "piper")
        model = None
        if models.exists():
            cands = sorted(models.glob("*.onnx"))
            for c in cands:
                if voice and voice in c.name:
                    model = c
            model = model or (cands[0] if cands else None)
        return exe, model

    @staticmethod
    def sapi_available():
        if os.name != "nt":
            return False
        try:
            import win32com.client  # noqa: F401
            return True
        except Exception:
            return False

    def engine(self):
        pref = self.settings.get("voice.tts_engine", "auto")
        exe, model = self.piper_paths()
        if pref in ("auto", "piper") and exe and model:
            return "piper"
        if pref in ("auto", "sapi") and self.sapi_available():
            return "sapi"
        return None

    def status(self):
        e = self.engine()
        return {"piper": "engine: Piper", "sapi": "engine: Windows SAPI"}.get(e, "no offline TTS engine found")

    def voices(self):
        if not self.sapi_available():
            return []
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            try:
                v = win32com.client.Dispatch("SAPI.SpVoice")
                return [v.GetVoices().Item(i).GetDescription() for i in range(v.GetVoices().Count)]
            finally:
                pythoncom.CoUninitialize()
        except Exception:
            return []

    # ---- speaking ------------------------------------------------------------------
    def speak(self, text):
        text = (text or "").strip()
        if not text or self.engine() is None:
            return False
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._worker, daemon=True, name="abyss-tts")
            self._thread.start()
        try:
            self._q.put_nowait(text[:400])
        except queue.Full:
            try:
                self._q.get_nowait()
                self._q.put_nowait(text[:400])
            except (queue.Empty, queue.Full):
                pass
        return True

    def _set_speaking(self, on):
        self.speaking = on
        if self.bus:
            self.bus.publish("speaking", on)

    def _worker(self):
        while not self._stop.is_set():
            try:
                text = self._q.get(timeout=0.5)
            except queue.Empty:
                continue
            if text is None:
                break
            self._set_speaking(True)
            try:
                if self.engine() == "piper":
                    self._speak_piper(text)
                else:
                    self._speak_sapi(text)
            except Exception:
                log.warning("speech failed", exc_info=True)
            finally:
                self._set_speaking(False)

    def _speak_sapi(self, text):
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        try:
            v = win32com.client.Dispatch("SAPI.SpVoice")
            name = self.settings.get("voice.tts_voice", "")
            if name:
                vs = v.GetVoices()
                for i in range(vs.Count):
                    if name.lower() in vs.Item(i).GetDescription().lower():
                        v.Voice = vs.Item(i)
                        break
            v.Volume = int(max(0.0, min(1.0, float(self.settings.get("voice.volume", 0.8)))) * 100)
            v.Rate = int(max(-10, min(10, (float(self.settings.get("voice.speed", 1.0)) - 1.0) * 10)))
            pitch = int(max(-10, min(10, self.settings.get("voice.pitch", -2))))
            v.Speak(f'<pitch absmiddle="{pitch}">{escape(text)}</pitch>', 8)   # 8 = SVSFIsXML
        finally:
            pythoncom.CoUninitialize()

    def _speak_piper(self, text):
        exe, model = self.piper_paths()
        speed = max(0.5, min(2.0, float(self.settings.get("voice.speed", 1.0))))
        with tempfile.TemporaryDirectory() as td:
            wav = os.path.join(td, "out.wav")
            subprocess.run([exe, "--model", str(model), "--output_file", wav, "--length_scale", str(1 / speed)],
                           input=text.encode("utf-8"), capture_output=True, timeout=60, check=True)
            self._scale_volume(wav, float(self.settings.get("voice.volume", 0.8)))
            if os.name == "nt":
                import winsound
                winsound.PlaySound(wav, winsound.SND_FILENAME)
            else:
                try:
                    import sounddevice as sd
                    import soundfile as sf
                    data, sr = sf.read(wav)
                    sd.play(data, sr)
                    sd.wait()
                except Exception:
                    log.debug("no playback backend for piper output")

    @staticmethod
    def _scale_volume(path, volume):
        import wave
        import numpy as np
        with wave.open(path, "rb") as w:
            params, frames = w.getparams(), w.readframes(w.getnframes())
        if params.sampwidth != 2:
            return
        a = (np.frombuffer(frames, dtype=np.int16).astype(np.float32) * max(0.0, min(1.0, volume)))
        with wave.open(path, "wb") as w:
            w.setparams(params)
            w.writeframes(a.astype(np.int16).tobytes())

    def stop(self):
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break

    def shutdown(self):
        self._stop.set()
        self.stop()
        try:
            self._q.put_nowait(None)
        except queue.Full:
            pass
        if self._thread:
            self._thread.join(2.0)
            self._thread = None
