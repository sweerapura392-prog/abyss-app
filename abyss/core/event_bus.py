"""Thread-safe publish/subscribe bus. Publishing from any thread delivers handlers on the
thread that owns the bus (the GUI thread) through a queued Qt signal."""
import logging
from collections import defaultdict

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)


class EventBus(QObject):
    _emitted = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._subs = defaultdict(list)
        self._emitted.connect(self._dispatch)

    def subscribe(self, topic, handler):
        self._subs[topic].append(handler)
        return handler

    def unsubscribe(self, topic, handler):
        try:
            self._subs[topic].remove(handler)
        except ValueError:
            pass

    def publish(self, topic, payload=None):
        self._emitted.emit(topic, payload)

    def _dispatch(self, topic, payload):
        for handler in list(self._subs.get(topic, ())):
            try:
                handler(payload)
            except Exception:
                log.exception("event handler failed for topic %r", topic)
