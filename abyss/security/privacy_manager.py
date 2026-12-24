"""Privacy policy in one place: sensitive-text detection, privacy mode, what may be stored
or shared with the local AI."""
import re

_PATTERNS = [
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),                               # card-like numbers
    re.compile(r"(?i)\b(pass(word|wd|phrase)?|pwd|secret|token|api[_ -]?key|private key)\b\s*[:=is]"),
    re.compile(r"(?i)\b(sk|pk|ghp|gho|xox[bap])[-_][A-Za-z0-9_\-]{16,}"),  # key-like tokens
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),                                  # US SSN shape
    re.compile(r"(?i)\b(iban|cvv|cvc|pin code)\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]


class PrivacyManager:
    def __init__(self, settings):
        self.settings = settings

    @property
    def privacy_mode(self) -> bool:
        return bool(self.settings.get("privacy.privacy_mode", False))

    def set_privacy_mode(self, on: bool):
        self.settings.set("privacy.privacy_mode", bool(on))

    @staticmethod
    def is_sensitive(text: str) -> bool:
        return any(p.search(text or "") for p in _PATTERNS)

    @staticmethod
    def redact(text: str) -> str:
        for p in _PATTERNS:
            text = p.sub("[redacted]", text or "")
        return text

    def memory_allowed(self) -> bool:
        return bool(self.settings.get("privacy.memory_enabled", True)) and not self.privacy_mode

    def usage_tracking_allowed(self) -> bool:
        return bool(self.settings.get("awareness.track_usage", False)) and not self.privacy_mode

    def ai_context_allows(self, kind: str) -> bool:
        """kind: 'pc_stats' | 'app' | 'memories'. Privacy mode shares only the mood."""
        if self.privacy_mode:
            return False
        key = {"pc_stats": "ai.include_pc_stats", "app": "ai.include_app",
               "memories": "ai.include_memories"}.get(kind)
        return bool(self.settings.get(key, False)) if key else False
