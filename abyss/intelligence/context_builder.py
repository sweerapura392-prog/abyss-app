"""Builds the controlled context given to the local model. Only what the user allowed is shared,
and privacy mode reduces it to the creature's mood."""
from ..creature.expression_engine import EXPRESSION_NAMES
from ..creature.personality_engine import VARS

STYLE = {
    "friendly": "warm, kind and encouraging", "chaotic": "unpredictable, hyper, funny and a little unhinged",
    "sarcastic": "dry, witty and teasing but never cruel", "shy": "soft-spoken, hesitant and sweet",
    "playful": "cheerful, silly and energetic", "mysterious": "calm, cryptic and poetic",
    "stoic": "terse, calm and matter-of-fact",
}


def _fmt(v, unit="", digits=0):
    return "unavailable" if v is None else f"{v:.{digits}f}{unit}"


def describe_pc(m):
    if not m:
        return "No sensor data yet."
    cpu, gpu, ram, bat = m["cpu"], m["gpu"], m["ram"], m["battery"]
    parts = [f"CPU {_fmt(cpu.get('percent'), '%')} (temp {_fmt(cpu.get('temp_c'), ' C')})",
             f"RAM {_fmt(ram.get('percent'), '%')}",
             f"GPU {_fmt(gpu.get('percent'), '%')} (temp {_fmt(gpu.get('temp_c'), ' C')})"]
    if bat.get("present"):
        parts.append(f"battery {_fmt(bat.get('percent'), '%')} ({'charging' if bat.get('charging') else 'on battery'})")
    return ", ".join(parts)


class ContextBuilder:
    def __init__(self, settings, privacy, memory, personality, expressions):
        self.settings, self.privacy, self.memory = settings, privacy, memory
        self.pe, self.ex = personality, expressions

    def system_prompt(self, user_text, metrics=None, foreground=None):
        mood = ", ".join(f"{k} {self.pe.vars[k]:.1f}" for k in VARS)
        lines = [
            "You are Abyss, a small digital creature that lives on the user's desktop, with a glowing face.",
            f"Personality: {self.pe.preset} - {STYLE.get(self.pe.preset, 'friendly')}.",
            f"Your current expression: {self.ex.current}. Inner state (0-1): {mood}.",
            "Reply in character in one or two SHORT sentences, plain text, no markdown, no emoji.",
            "Start your reply with a tag like [mood: happy] using one of: " + ", ".join(EXPRESSION_NAMES) + ".",
            "You can only talk; you cannot run commands or access files. Never invent system readings.",
        ]
        if self.privacy.ai_context_allows("pc_stats"):
            lines.append("Computer status right now: " + describe_pc(metrics) + ".")
        if foreground and self.privacy.ai_context_allows("app"):
            lines.append(f"The user is currently using: {foreground}.")
        if self.privacy.ai_context_allows("memories") and self.memory:
            mems = self.memory.relevant(user_text, n=5)
            if mems:
                lines.append("Things the user told you to remember:")
                lines += [f"- {m.content}" for m in mems]
        extra = (self.settings.get("ai.system_prompt_extra", "") or "").strip()
        if extra:
            lines.append(extra[:500])
        return "\n".join(lines)

    def build(self, user_text, history, metrics=None, foreground=None):
        msgs = [{"role": "system", "content": self.system_prompt(user_text, metrics, foreground)}]
        msgs += [{"role": h["role"], "content": h["content"]} for h in history]
        msgs.append({"role": "user", "content": user_text})
        return msgs
