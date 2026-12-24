from collections import deque


class ConversationManager:
    """Short rolling history. Only persisted when the user enabled it, and never sensitive text."""

    def __init__(self, settings, memory=None, privacy=None):
        self.settings, self.memory, self.privacy = settings, memory, privacy
        self.turns = deque(maxlen=60)
        if memory is not None and settings.get("ai.remember_conversations", False):
            for t in memory.recent_turns(20):
                self.turns.append({"role": t["role"], "content": t["content"]})

    def add(self, role, content):
        content = (content or "").strip()
        if not content:
            return
        self.turns.append({"role": role, "content": content})
        if (self.memory is not None and self.settings.get("ai.remember_conversations", False)
                and (self.privacy is None or (self.privacy.memory_allowed() and not self.privacy.is_sensitive(content)))):
            self.memory.add_turn(role, content)

    def recent(self):
        n = int(self.settings.get("ai.context_turns", 8)) * 2
        return list(self.turns)[-n:] if n > 0 else []

    def clear(self):
        self.turns.clear()
        if self.memory is not None:
            self.memory.clear_conversation()
