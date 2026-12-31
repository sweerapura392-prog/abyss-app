"""Simple built-in commands (used by chat and voice) and the offline fallback 'brain'.
These work with no language model at all."""
import re
from dataclasses import dataclass
from typing import Optional

from ..core.commands import DEFAULT_SITES
from ..creature.personality_engine import PRESETS


@dataclass
class Intent:
    name: str
    arg: Optional[str] = None
    data: Optional[dict] = None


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


ENGINE_WORDS = "youtube|google|wikipedia|bing|duckduckgo|github|reddit|maps"
_LOCAL_OPEN = {"settings", "the settings", "diagnostics", "the diagnostics", "stats", "the stats"}
_CMD = [
    ("docs_folder", r"^(?:open|show) (?:my |the )?(?:abyss )?(?:documents|files|notes) folder$", lambda m: {}),
    ("pdf_chat", r"^save (?:this |the |our )?(?:conversation|chat)(?: as (?:a )?pdf| to pdf)?$", lambda m: {}),
    ("pdf_about", r"^(?:make|create|write|generate)(?: me)?(?: a| an)? (?:pdf|document|doc)"
                  r" (?:about|on|of|for|explaining) (.+)$", lambda m: {"topic": m.group(1)}),
    ("pdf_text", r"^(?:make|create|write|save)(?: me)?(?: a| an)? pdf (?:saying|that says|with|containing|:)\s*(.+)$",
     lambda m: {"text": m.group(1)}),
    ("note", r"^(?:make|create|write|take|save)(?: me)?(?: a| an)?(?: quick)? note"
             r"(?: (?:that|saying|to say))?\s*[:\-]?\s*(.+)$", lambda m: {"text": m.group(1)}),
    ("note", r"^note\s*[:\-]\s*(.+)$", lambda m: {"text": m.group(1)}),
    ("search", r"^play (.+?)(?: (?:on|in|from) youtube)?$",
     lambda m: {"engine": "youtube", "query": m.group(1), "play": True}),
    ("search", r"^(?:search|look up|google)\s+(.+?)\s+(?:on|in|using)\s+(" + ENGINE_WORDS + r")$",
     lambda m: {"engine": m.group(2), "query": m.group(1)}),
    ("search", r"^(?:search|look up|browse)\s+(" + ENGINE_WORDS + r")\s+(?:for\s+)?(.+)$",
     lambda m: {"engine": m.group(1), "query": m.group(2)}),
    ("search", r"^(?:search|look up|google)\s+(?:for\s+)?(.+)$", lambda m: {"engine": None, "query": m.group(1)}),
    ("open_site", r"^(open|go to|launch|visit)\s+(.+)$", lambda m: {"verb": m.group(1).lower(), "target": m.group(2)}),
]


def _parse_command(t):
    t = t.strip().rstrip(".!?").strip()
    t = re.sub(r"^(?:please |can you |could you |hey abyss,? |abyss,? )+", "", t, flags=re.I)
    for name, pat, build in _CMD:
        m = re.match(pat, t, re.I)
        if m:
            data = build(m)
            if name == "open_site":
                tgt = data["target"].lower().strip()
                if tgt in _LOCAL_OPEN:
                    return None
                # "go to sleep" must not become a website: "go to" needs a known site name or a real domain
                if data["verb"] == "go to" and "." not in tgt and tgt not in DEFAULT_SITES:
                    return None
            return Intent(name, None, data)
    return None


def parse_intent(text) -> Optional[Intent]:
    t = (text or "").strip()
    cmd = _parse_command(t)
    if cmd:
        return cmd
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
