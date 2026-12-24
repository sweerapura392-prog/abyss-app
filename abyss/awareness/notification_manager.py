"""Opt-in notification awareness. Nothing is read unless the user enabled notifications AND
allowed the specific app. Content is shown only per the permission flags, never transmitted,
and never stored unless 'store content' is on.

Sources:
  * `ingest()` - for authorised integrations running in this process or user automation.
  * Windows notification listener (WinRT via the optional `winsdk` package). Windows only
    grants listener access to packaged apps in many configurations; if access is denied the
    feature simply stays idle (see README limitations)."""
import asyncio
import logging
import os
import threading
import time

log = logging.getLogger(__name__)

CATEGORY_HINTS = {
    "mail": ("mail", "outlook", "thunderbird", "gmail"),
    "message": ("discord", "slack", "teams", "whatsapp", "telegram", "signal", "messages", "messenger"),
    "calendar": ("calendar", "reminder"),
    "system": ("security", "update", "defender", "windows", "battery"),
}


def categorize(app: str) -> str:
    a = (app or "").lower()
    for cat, words in CATEGORY_HINTS.items():
        if any(w in a for w in words):
            return cat
    return "other"


class NotificationManager:
    def __init__(self, settings, permissions, bus=None, memory=None):
        self.settings = settings
        self.perm = permissions
        self.bus = bus
        self.memory = memory
        self.dropped = 0
        self._seen = set()
        self._stop = threading.Event()
        self._thread = None
        self.listener_status = "not started"

    def ingest(self, app, title=None, body=None, sender=None):
        """Returns the payload that was published, or None if the user's permissions block it."""
        if not self.perm.notification_allowed(app):
            self.dropped += 1
            return None
        payload = {"app": app, "category": categorize(app), "ts": time.time(),
                   "sender": sender if self.perm.can_show_sender(app) else None,
                   "text": (title or body) if self.perm.can_show_text(app) else None}
        if self.perm.can_store_notifications() and self.memory:
            self.memory.add("notification", f"{app}: {sender or ''} {title or ''}".strip(), importance=0.2,
                            ttl_days=7, source="notification")
        if self.bus:
            self.bus.publish("notification", payload)
        return payload

    # ---- optional WinRT listener ------------------------------------------------
    def start_listener(self):
        if os.name != "nt" or not self.perm.notifications_enabled():
            self.listener_status = "disabled"
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._poll, name="abyss-notify", daemon=True)
        self._thread.start()

    def stop_listener(self):
        self._stop.set()
        if self._thread:
            self._thread.join(2.0)
            self._thread = None

    def _poll(self):
        try:
            from winsdk.windows.ui.notifications import NotificationKinds
            from winsdk.windows.ui.notifications.management import (UserNotificationListener,
                                                                    UserNotificationListenerAccessStatus)
        except Exception:
            self.listener_status = "winsdk not installed"
            return
        listener = UserNotificationListener.current

        async def access():
            return await listener.request_access_async()

        try:
            status = asyncio.run(access())
        except Exception as e:
            self.listener_status = f"access request failed ({type(e).__name__})"
            return
        if status != UserNotificationListenerAccessStatus.ALLOWED:
            self.listener_status = "Windows denied notification access"
            return
        self.listener_status = "listening"

        async def fetch():
            return await listener.get_notifications_async(NotificationKinds.TOAST)

        while not self._stop.wait(3.0):
            if not self.perm.notifications_enabled():
                continue
            try:
                for n in asyncio.run(fetch()):
                    if n.id in self._seen:
                        continue
                    self._seen.add(n.id)
                    app = n.app_info.display_info.display_name
                    if not self.perm.notification_allowed(app):      # check before touching any text
                        self.dropped += 1
                        continue
                    texts = [t.text for t in n.notification.visual.get_binding("ToastGeneric").get_text_elements()]
                    self.ingest(app, title=texts[0] if texts else None, sender=None)
                if len(self._seen) > 500:
                    self._seen.clear()
            except Exception:
                log.debug("notification poll failed", exc_info=True)
