"""Maps process names to categories and reactions. Users can add their own rules."""
CATEGORY_APPS = {
    "programming": ["code.exe", "code - insiders.exe", "devenv.exe", "pycharm64.exe", "idea64.exe", "webstorm64.exe",
                    "clion64.exe", "rider64.exe", "sublime_text.exe", "notepad++.exe", "cursor.exe", "windsurf.exe",
                    "windowsterminal.exe", "wt.exe", "powershell.exe", "pwsh.exe", "cmd.exe", "git-bash.exe",
                    "android studio.exe", "studio64.exe", "eclipse.exe", "zed.exe", "vim.exe", "nvim.exe"],
    "browser": ["chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "arc.exe"],
    "game": ["steam.exe", "epicgameslauncher.exe", "eldenring.exe", "cs2.exe", "valorant.exe", "dota2.exe",
             "fortniteclient-win64-shipping.exe", "minecraft.exe", "javaw.exe", "gta5.exe", "leagueclient.exe",
             "overwatch.exe", "robloxplayerbeta.exe", "witcher3.exe", "cyberpunk2077.exe", "hl2.exe", "bg3.exe",
             "baldursgate3.exe", "factorio.exe", "rocketleague.exe", "apexlegends.exe", "r5apex.exe"],
    "video_editing": ["premiere pro.exe", "adobe premiere pro.exe", "afterfx.exe", "resolve.exe", "davinciresolve.exe",
                      "vegas*.exe", "blender.exe", "kdenlive.exe", "shotcut.exe", "obs64.exe", "obs32.exe"],
    "video": ["vlc.exe", "mpv.exe", "mpc-hc64.exe", "potplayermini64.exe", "netflix.exe", "wmplayer.exe", "movies.exe"],
    "music": ["spotify.exe", "musicbee.exe", "foobar2000.exe", "itunes.exe", "tidal.exe", "amazonmusic.exe",
              "applemusic.exe", "winamp.exe", "deezer.exe"],
    "communication": ["discord.exe", "slack.exe", "teams.exe", "ms-teams.exe", "zoom.exe", "telegram.exe",
                      "whatsapp.exe", "signal.exe", "skype.exe", "outlook.exe", "thunderbird.exe", "olk.exe"],
    "office": ["winword.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "acrobat.exe", "acrord32.exe", "soffice.exe",
               "notion.exe", "obsidian.exe", "sumatrapdf.exe"],
    "utility": ["taskmgr.exe", "explorer.exe", "regedit.exe", "mmc.exe", "control.exe", "systemsettings.exe",
                "perfmon.exe", "resmon.exe", "librehardwaremonitor.exe", "hwinfo64.exe", "msiafterburner.exe"],
}

CATEGORY_REACTIONS = {
    "programming": ("focused", "coding"),
    "game": ("excited", "game"),
    "video_editing": ("focused", None),
    "video": ("relaxed", None),
    "music": ("relaxed", None),
    "communication": ("curious", None),
    "office": ("focused", None),
    "utility": ("curious", None),
    "browser": (None, None),
}


class AppClassifier:
    def __init__(self, custom_rules=None):
        self.exact = {}
        self.patterns = []
        for cat, names in CATEGORY_APPS.items():
            for n in names:
                if "*" in n:
                    self.patterns.append((n, cat))
                else:
                    self.exact[n] = cat
        self.custom = []
        self.set_custom_rules(custom_rules or [])

    def set_custom_rules(self, rules):
        """rule: {"match": "app.exe or substring", "category": "...", "expression": "...", "label": "..."}"""
        self.custom = [r for r in rules if isinstance(r, dict) and r.get("match")]

    def classify(self, process_name, title=None, fullscreen=False, gpu_percent=None):
        """Returns (category, expression, speech_key, rule_label)."""
        name = (process_name or "").lower()
        for r in self.custom:
            m = str(r["match"]).lower()
            if name == m or m in name or (title and m in title.lower()):
                return (r.get("category", "custom"), r.get("expression"), r.get("speech"), r.get("label", m))
        cat = self.exact.get(name)
        if cat is None:
            import fnmatch
            for pat, c in self.patterns:
                if fnmatch.fnmatch(name, pat):
                    cat = c
                    break
        if cat is None and fullscreen and gpu_percent is not None and gpu_percent > 55:
            cat = "game"      # unknown fullscreen app with a busy GPU: probably a game
        if cat is None and title and cat != "game":
            t = title.lower()
            if any(w in t for w in ("youtube", "netflix", "twitch", "prime video", "disney+")):
                cat = "video"
        if cat is None:
            return ("other", None, None, None)
        expr, speech = CATEGORY_REACTIONS.get(cat, (None, None))
        return (cat, expr, speech, None)
