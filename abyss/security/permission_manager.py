"""Explicit, per-feature permissions. Everything sensitive defaults to denied."""


class PermissionManager:
    def __init__(self, settings, privacy):
        self.settings = settings
        self.privacy = privacy

    # microphone
    def microphone_allowed(self) -> bool:
        return bool(self.settings.get("privacy.microphone", False)) and \
            bool(self.settings.get("voice.enabled", False))

    def set_microphone(self, allowed: bool):
        self.settings.set("privacy.microphone", bool(allowed))

    # application awareness
    def awareness_allowed(self) -> bool:
        return bool(self.settings.get("awareness.enabled", True)) and not self.privacy.privacy_mode

    def window_titles_allowed(self) -> bool:
        return bool(self.settings.get("awareness.use_window_titles", False)) and self.awareness_allowed()

    # notifications
    def notifications_enabled(self) -> bool:
        return bool(self.settings.get("privacy.notifications.enabled", False)) and not self.privacy.privacy_mode

    def app_rule(self, app: str) -> dict:
        apps = self.settings.get("privacy.notifications.apps", {}) or {}
        return apps.get((app or "").lower(), {})

    def notification_allowed(self, app: str) -> bool:
        return self.notifications_enabled() and bool(self.app_rule(app).get("allowed", False))

    def can_show_sender(self, app: str) -> bool:
        return self.notification_allowed(app) and bool(self.settings.get("privacy.notifications.show_sender")) \
            and bool(self.app_rule(app).get("show_sender", True))

    def can_show_text(self, app: str) -> bool:
        return self.notification_allowed(app) and bool(self.settings.get("privacy.notifications.show_text")) \
            and bool(self.app_rule(app).get("show_text", True))

    def can_store_notifications(self) -> bool:
        return bool(self.settings.get("privacy.notifications.store_content", False)) and not self.privacy.privacy_mode

    def set_app_rule(self, app: str, allowed=True, show_sender=True, show_text=True):
        apps = dict(self.settings.get("privacy.notifications.apps", {}) or {})
        apps[app.lower()] = {"allowed": allowed, "show_sender": show_sender, "show_text": show_text}
        self.settings.set("privacy.notifications.apps", apps)

    def remove_app_rule(self, app: str):
        apps = dict(self.settings.get("privacy.notifications.apps", {}) or {})
        apps.pop(app.lower(), None)
        self.settings.set("privacy.notifications.apps", apps)
