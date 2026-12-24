from abyss.awareness.application_classifier import AppClassifier
from abyss.awareness.foreground_window import ForegroundInfo, ForegroundTracker, get_foreground, idle_seconds
from abyss.awareness.notification_manager import NotificationManager, categorize
from abyss.security.permission_manager import PermissionManager
from abyss.security.privacy_manager import PrivacyManager


def test_classifier_builtin_and_custom():
    c = AppClassifier([{"match": "myeditor", "category": "programming", "expression": "excited"}])
    assert c.classify("Code.exe")[:2] == ("programming", "focused")
    assert c.classify("steam.exe")[0] == "game"
    assert c.classify("spotify.exe")[1] == "relaxed"
    assert c.classify("MyEditor64.exe")[:2] == ("programming", "excited")
    assert c.classify("unknown.exe")[0] == "other"
    assert c.classify("unknown.exe", fullscreen=True, gpu_percent=90)[0] == "game"
    assert c.classify("chrome.exe", title="Cats - YouTube")[0] == "browser"   # titles only when passed in


def test_foreground_graceful_on_non_windows():
    import os
    if os.name != "nt":
        assert get_foreground() is None and idle_seconds() is None


def test_tracker_debounces_alt_tab():
    seq = iter([ForegroundInfo("a.exe"), ForegroundInfo("b.exe"), ForegroundInfo("a.exe"), ForegroundInfo("b.exe"),
                ForegroundInfo("b.exe"), ForegroundInfo("b.exe")])
    t = ForegroundTracker(getter=lambda: next(seq), stable_polls=2)
    changes = [t.poll()[1] for _ in range(6)]
    assert changes == [False, False, False, False, True, False]
    assert t.current.process == "b.exe"


class Bus:
    def __init__(self):
        self.ev = []

    def publish(self, t, p=None):
        self.ev.append((t, p))


def test_notifications_denied_by_default_and_filtered_by_permissions(settings):
    priv = PrivacyManager(settings)
    perm = PermissionManager(settings, priv)
    bus = Bus()
    nm = NotificationManager(settings, perm, bus)
    assert nm.ingest("Outlook", "Subject", sender="Bob") is None and nm.dropped == 1
    settings.set("privacy.notifications.enabled", True)
    assert nm.ingest("Outlook", "Subject") is None          # app itself not allowed yet
    perm.set_app_rule("Outlook")
    p = nm.ingest("Outlook", "Secret subject", sender="Bob")
    assert p["category"] == "mail" and p["text"] is None and p["sender"] is None   # content flags default off
    settings.set("privacy.notifications.show_sender", True)
    settings.set("privacy.notifications.show_text", True)
    p = nm.ingest("Outlook", "Hello", sender="Bob")
    assert p["text"] == "Hello" and p["sender"] == "Bob"
    settings.set("privacy.privacy_mode", True)
    assert nm.ingest("Outlook", "x") is None                 # global privacy mode wins


def test_notification_content_not_stored_unless_enabled(settings, tmp_path):
    from abyss.memory.database import Database
    from abyss.memory.memory_manager import MemoryManager
    priv = PrivacyManager(settings)
    perm = PermissionManager(settings, priv)
    mem = MemoryManager(Database(tmp_path / "n.db"), priv, settings)
    nm = NotificationManager(settings, perm, Bus(), mem)
    settings.set("privacy.notifications.enabled", True)
    perm.set_app_rule("Slack")
    nm.ingest("Slack", "hi")
    assert mem.list("notification") == []
    settings.set("privacy.notifications.store_content", True)
    nm.ingest("Slack", "hi")
    assert len(mem.list("notification")) == 1


def test_microphone_requires_both_permission_and_voice_enabled(settings):
    perm = PermissionManager(settings, PrivacyManager(settings))
    assert not perm.microphone_allowed()
    settings.set("privacy.microphone", True)
    assert not perm.microphone_allowed()
    settings.set("voice.enabled", True)
    assert perm.microphone_allowed()


def test_privacy_mode_disables_awareness(settings):
    priv = PrivacyManager(settings)
    perm = PermissionManager(settings, priv)
    assert perm.awareness_allowed() and not perm.window_titles_allowed()
    priv.set_privacy_mode(True)
    assert not perm.awareness_allowed()


def test_sensitive_redaction():
    p = PrivacyManager.redact("pass: abc and card 4111 1111 1111 1111")
    assert "4111" not in p and "[redacted]" in p
    assert categorize("Discord") == "message"
