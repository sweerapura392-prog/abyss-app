"""Simple built-in commands (used by chat and voice) and the offline fallback 'brain'.
These work with no language model at all."""
import re
from dataclasses import dataclass
from typing import Optional

from ..creature.personality_engine import PRESETS


@dataclass
class Intent:
    name: str
    arg: Optional[str] = None


_PATTERNS = [
    ("status", r"\b(pc|computer|system) (status|health)\b|\bhow('?s| is) (my|the) (pc|computer|system)\b|^status$|\bhow hot\b"),
    ("sleep", r"\b(go to sleep|sleep now|good ?night|take a nap)\b"),
    ("wake", r"\b(wake up|wake)\b"),
    ("remember", r"^(?:please )?remember(?: that|:)?\s+(.+)$"),
    ("list_memories", r"\bwhat do you (remember|know about me)\b"),
    ("settings", r"\bopen (the )?settings\b|^settings$"),
    ("diagnostics", r"\b(show|open) (the )?(diagnostics|stats)\b"),
    ("privacy_on", r"\bprivacy mode on\b|\benable privacy mode\b"),
    ("privacy_off", r"\bprivacy mode off\b|\bdisable privacy mode\b"),
    ("time", r"\bwhat('?s| is) the time\b|\bwhat time is it\b"),
    ("about", r"\bwho are you\b|\bwhat are you\b"),
]


def parse_intent(text) -> Optional[Intent]:
    t = (text or "").strip()
    low = t.lower().strip(" .!?")
    m = re.match(r"^(?:change|set|switch)(?: your)? personality to (\w+)$", low) or re.match(r"^be (\w+)$", low)
    if m and m.group(1) in PRESETS:
        return Intent("preset", m.group(1))
    for name, pat in _PATTERNS:
        m = re.search(pat, t if name == "remember" else low, re.I)
        if m:
            return Intent(name, m.group(1).strip() if name == "remember" and m.groups() else None)
    return None


class LocalBrain:
    """Rule-based small talk in the current personality; used when no AI model is available."""

    def __init__(self, personality, rng=None):
        self.pe = personality
        import random
        self.rng = rng or random.Random()

    def reply(self, text):
        low = (text or "").lower()
        if re.search(r"\b(hi|hello|hey|yo|sup)\b", low):
            return self.pe.line("greet") or "Hello.", "happy"
        if re.search(r"\b(thanks|thank you|good (job|girl|boy|creature))\b", low):
            self.pe.apply_event("praise")
            return (self.pe.line("pat") or "Thank you."), "happy"
        if re.search(r"\b(love|cute|nice)\b", low):
            self.pe.apply_event("praise")
            return (self.pe.line("pat") or "Aww."), "shy"
        if "?" in low:
            return ("I don't have a language model connected, so I can't think that deeply. "
                    "I can still tell you about your PC: just ask for 'status'."), "curious"
        return (self.pe.line("click") or "I'm listening."), "curious"
