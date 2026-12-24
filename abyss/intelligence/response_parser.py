import re

from ..creature.expression_engine import EXPRESSION_NAMES

_TAG = re.compile(r"\[\s*mood\s*:\s*([A-Za-z_ \-]+?)\s*\]", re.I)
ALIASES = {"very happy": "extremely_happy", "ecstatic": "extremely_happy", "joy": "happy", "mad": "angry",
           "scared": "worried", "anxious": "worried", "nervous": "worried", "tired": "sleepy", "calm": "relaxed",
           "afraid": "worried", "thinking": "focused", "amused": "playful", "smug": "evil_grin"}


def normalize_mood(raw):
    key = raw.strip().lower().replace("-", " ")
    key = ALIASES.get(key, key.replace(" ", "_"))
    return key if key in EXPRESSION_NAMES else None


def parse_response(text, max_chars=500):
    """Split an optional leading [mood: x] tag from the reply. Returns (clean_text, mood|None)."""
    mood = None
    m = _TAG.search(text or "")
    if m:
        mood = normalize_mood(m.group(1))
    clean = _TAG.sub("", text or "").strip()
    clean = re.sub(r"\s+\n", "\n", clean)
    if len(clean) > max_chars:
        clean = clean[:max_chars].rsplit(" ", 1)[0] + "..."
    return clean, mood
