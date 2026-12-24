"""Named QTimer tasks. Exceptions inside tasks are logged, never propagated."""
import logging

from PySide6.QtCore import QObject, QTimer

log = logging.getLogger(__name__)


class Scheduler(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._timers = {}

    def _make(self, name, seconds, fn, single):
        self.cancel(name)
        t = QTimer(self)
        t.setSingleShot(single)
        t.setInterval(max(1, int(seconds * 1000)))

        def run():
            try:
                fn()
            except Exception:
                log.exception("scheduled task %r failed", name)
            if single:
                self._timers.pop(name, None)

        t.timeout.connect(run)
        self._timers[name] = t
        t.start()

    def every(self, name, seconds, fn):
        self._make(name, seconds, fn, False)

    def after(self, name, seconds, fn):
        self._make(name, seconds, fn, True)

    def cancel(self, name):
        t = self._timers.pop(name, None)
        if t:
            t.stop()
            t.deleteLater()

    def stop_all(self):
        for name in list(self._timers):
            self.cancel(name)
