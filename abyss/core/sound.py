"""Optional sound effects: drop <event>.wav into assets/sounds or <data dir>/sounds."""
import logging
import os

from .paths import data_dir, resource

log = logging.getLogger(__name__)


class SoundManager:
    def __init__(self, settings=None):
        self.settings = settings
        self.enabled = True

    def find(self, event):
        for folder in (data_dir() / "sounds", resource("assets", "sounds")):
            f = folder / f"{event}.wav"
            if f.exists():
                return f
        return None

    def play(self, event):
        if not self.enabled or os.name != "nt":
            return False
        f = self.find(event)
        if not f:
            return False
        try:
            import winsound
            winsound.PlaySound(str(f), winsound.SND_FILENAME | winsound.SND_ASYNC)
            return True
        except Exception:
            log.debug("sound failed", exc_info=True)
            return False
