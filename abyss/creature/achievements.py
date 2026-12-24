"""Local achievements and creature milestones. Nothing leaves the machine."""
ACHIEVEMENTS = [
    ("first_pat", "pat", 1, "First pat"),
    ("pats_25", "pat", 25, "Gentle hands (25 pats)"),
    ("first_chat", "chat", 1, "First words"),
    ("chat_10", "chat", 10, "Chatterbox (10 messages)"),
    ("clicks_100", "click", 100, "Persistent (100 clicks)"),
    ("poked_50", "poke_repeat", 50, "Menace (50 pokes)"),
    ("shake_5", "shake", 5, "Shaken, not stirred"),
    ("tickle_1", "tickle", 1, "Ticklish"),
    ("secret_1", "secret", 1, "Secret keeper"),
]
AGE_MILESTONES = [(1, "age_1d", "One day old"), (7, "age_7d", "One week together"),
                  (30, "age_30d", "One month together"), (365, "age_365d", "One year together")]


def check(memory):
    """Return a list of newly unlocked achievement titles."""
    stats = memory.stats()
    new = []
    for key, stat, need, title in ACHIEVEMENTS:
        if stats.get(stat, 0) >= need and memory.add_milestone(key, {"title": title}):
            new.append(title)
    age = memory.age_days()
    for days, key, title in AGE_MILESTONES:
        if age >= days and memory.add_milestone(key, {"title": title}):
            new.append(title)
    return new
