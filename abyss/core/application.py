"""Composition root: builds every subsystem, wires events and owns shutdown."""
import logging
import time

from PySide6.QtCore import QObject
from PySide6.QtGui import QColor

from ..awareness.application_classifier import AppClassifier
from ..awareness.foreground_window import ForegroundTracker, idle_seconds
from ..awareness.notification_manager import NotificationManager
from ..creature import achievements
from ..creature.animation_engine import AnimationEngine
from ..creature.behaviour_engine import BehaviourEngine, ReactionEngine, Speaker
from ..creature.expression_engine import EXPRESSIONS, ExpressionController, load_expression_pack
from ..creature.face_widget import FaceWidget, Style
from ..creature.interaction_engine import InteractionEngine
from ..creature.personality_engine import PersonalityEngine
from ..intelligence.ai_manager import AIManager
from ..intelligence.bundled_ollama import BundledOllama
from ..intelligence.context_builder import ContextBuilder, describe_pc
from ..intelligence.conversation_manager import ConversationManager
from ..intelligence.intents import Intent, LocalBrain, parse_intent
from ..interface.chat_window import ChatWindow
from ..interface.diagnostics_window import DiagnosticsWindow
from ..interface.interaction_menu import InteractionMenu
from ..interface.memory_window import MemoryWindow
from ..interface.settings_window import SettingsWindow
from ..interface.speech_bubble import SpeechBubble
from ..interface.system_tray import SystemTray
from ..interface.theme import load_skins
from ..memory.database import Database
from ..memory.memory_manager import MemoryManager
from ..monitoring.monitoring_manager import MonitoringManager
from ..security.permission_manager import PermissionManager
from ..security.privacy_manager import PrivacyManager
from ..voice.audio_manager import VoiceManager
from . import lifecycle
from .commands import CommandController
from .event_bus import EventBus
from .paths import data_dir, resource
from .scheduler import Scheduler
from .sound import SoundManager
from .state_manager import Settings

log = logging.getLogger(__name__)
COMMAND_INTENTS = {"search", "open_site", "note", "pdf_text", "pdf_chat", "pdf_about", "docs_folder"}


class AbyssApplication(QObject):
    def __init__(self, qapp, settings=None, db_path=None, sampler=None, idle_getter=None, foreground_getter=None,
                 start_monitoring=True, show=True, with_tray=True):
        super().__init__()
        self.qapp = qapp
        qapp.setQuitOnLastWindowClosed(False)
        self._down = False
        self.shutdown_reg = lifecycle.ShutdownRegistry()
        self.settings = settings or Settings()
        s = self.settings
        self.bus = EventBus()
        self.scheduler = Scheduler()
        self.sounds = SoundManager(s)

        # data + privacy
        self.privacy = PrivacyManager(s)
        self.perms = PermissionManager(s, self.privacy)
        self.db = Database(db_path or data_dir() / "abyss.db")
        self.memory = MemoryManager(self.db, self.privacy, s)
        self.memory.birth()
        self.memory.purge_expired()

        # creature core
        self._load_expression_packs()
        self.expressions = ExpressionController()
        self.animation = AnimationEngine()
        self.personality = PersonalityEngine(s.get("personality.preset", "friendly"), s)
        self.personality.load(self.memory.kv_get("personality"))
        if self.personality.preset != s.get("personality.preset"):
            self.personality.set_preset(s.get("personality.preset"))
        self.speaker = Speaker(self.personality, s, self.bus)
        self.reactions = ReactionEngine(self.expressions, self.personality, self.speaker, s)

        # awareness
        self.classifier = AppClassifier(s.get("awareness.custom_rules", []))
        self.tracker = ForegroundTracker(**({"getter": foreground_getter} if foreground_getter else {}))
        self.notifications = NotificationManager(s, self.perms, self.bus, self.memory)

        # windows
        self.skins = load_skins()
        self.style = Style()
        self.face = FaceWidget(s, self.expressions, self.animation, self.style)
        self.apply_style()
        self.bubble = SpeechBubble()
        self.menu = InteractionMenu()
        self.interaction = InteractionEngine(self.expressions, self.personality, self.animation, self.speaker,
                                             self.memory, s, self.bus, self.sounds, on_menu=self.show_menu)
        self.behaviour = BehaviourEngine(s, self.expressions, self.animation, self.personality, self.speaker,
                                         self.reactions, self.memory, self.bus, self.scheduler, self.classifier,
                                         self.tracker, self.perms, self.interaction,
                                         idle_getter=idle_getter or idle_seconds)

        # monitoring, AI, voice
        self.monitoring = MonitoringManager(s, self.bus, sampler, self.memory)
        self.conversation = ConversationManager(s, self.memory, self.privacy)
        self.context = ContextBuilder(s, self.privacy, self.memory, self.personality, self.expressions)
        self.ai = AIManager(s, self.context, self.conversation, LocalBrain(self.personality))
        self.voice = VoiceManager(s, self.perms, self.bus)
        self.bundled = BundledOllama(s, self.memory, self.bus)
        self.commands = CommandController(self)

        # lazily built windows
        self._windows = {}
        self.diagnostics = DiagnosticsWindow(self)
        self.tray = SystemTray(self) if with_tray else None

        self._wire()
        self.face.restore_position()
        if show:
            self.face.show()
            if self.tray:
                self.tray.show()
        self.behaviour.start()
        self.bundled.start_async()
        self.scheduler.every("settings_flush", 5, s.flush)
        report = lifecycle.take_crash_report()
        if report:
            log.warning("recovered from a previous crash: %s", report.get("trace", "")[-400:])
            self.speaker.say_text("I'm back. I crashed earlier; details are in the log.")
        if start_monitoring:
            self.monitoring.start()
        if self.perms.notifications_enabled():
            self.notifications.start_listener()

    # ---- setup ----------------------------------------------------------------------------
    def _load_expression_packs(self):
        for folder in (resource("assets", "expressions"), data_dir() / "expression_packs"):
            if folder.exists():
                for f in sorted(folder.glob("*.json")):
                    try:
                        load_expression_pack(f)
                    except Exception:
                        log.exception("bad expression pack %s", f)

    def apply_style(self):
        s = self.settings
        sk = self.skins.get(s.get("appearance.skin", "abyss"), self.skins["abyss"])
        self.style.base = QColor(s.get("appearance.eye_color") or sk["base"])
        self.style.accent = QColor(sk["accent"])
        self.style.roundness = float(sk.get("roundness", 1.0))

    def _wire(self):
        b, s = self.bus, self.settings
        b.subscribe("metrics", self._on_metrics)
        b.subscribe("speak", self._on_speak)
        b.subscribe("notification", self.behaviour.on_notification)
        b.subscribe("secret", lambda _: s.set("system.diagnostic_mode", not s.get("system.diagnostic_mode", False)))
        b.subscribe("mic_active", self._on_mic)
        b.subscribe("bundled_ready", self._on_bundled_ready)
        b.subscribe("speaking", lambda on: setattr(self.animation, "talking", bool(on)))
        b.subscribe("voice_text", lambda t: self.submit_text(t, via_voice=True))
        b.subscribe("voice_error", lambda e: self.speaker.say_text(str(e)[:140], key="error"))
        self.face.gesture.connect(self.interaction.handle)
        self.face.ptt.connect(self._ptt)
        self.face.hover.connect(self.interaction.hover)
        self.face.moved.connect(lambda: self.bubble.reposition(self.face.frameGeometry()) if self.bubble.isVisible() else None)
        self.menu.action.connect(self.on_menu_action)
        self.ai.finished.connect(self._on_ai_reply)
        self.ai.failed.connect(lambda m: self.speaker.say_text(m, key="error"))
        s.on_change(self._on_setting)

    # ---- event handlers --------------------------------------------------------------------------
    def _on_metrics(self, snap):
        self.behaviour.on_metrics(snap)
        self.diagnostics.update_metrics(snap)

    def _on_speak(self, ev):
        self.bubble.show_text(ev["text"], self.face.frameGeometry())
        if ev.get("key") not in ("error",) and self.settings.get("voice.speak_reactions", False):
            self.voice.speak(ev["text"])

    def _on_bundled_ready(self, payload):
        if self.bundled.apply(payload):
            self.speaker.say_text("My AI brain is ready. Try talking to me!", key="ai_ready")

    def _on_mic(self, on):
        self.face.set_listening(bool(on))
        if self.tray:
            self.tray.set_mic(bool(on))

    def _ptt(self, pressed):
        if self.settings.get("voice.push_to_talk") != "right_mouse":
            return
        self.set_listening(pressed)

    def set_listening(self, on):
        if on:
            if not self.voice.start_listening():
                msg = self.voice.audio.error or "Voice is disabled (Settings > Voice)."
                self.speaker.say_text(msg[:140], key="error")
        else:
            self.voice.stop_listening()

    def toggle_listen(self):
        self.set_listening(not self.voice.audio.active)

    def _on_ai_reply(self, text, mood, used_ai):
        if mood and mood in EXPRESSIONS:
            self.expressions.request(mood, priority=50, duration=4.0, source="ai", min_hold=2.0)
        self.speaker.say_text(text, key="reply")
        chat = self._windows.get("talk")
        if chat:
            chat.add("creature", text)
        if self.settings.get("voice.speak_replies", True):
            self.voice.speak(text)

    def _on_setting(self, key, _value):
        s = self.settings
        try:
            if key == "*" or key.startswith("appearance"):
                self.apply_style()
                self.face.apply_settings()
                if self.tray:
                    self.tray.sync()
            if key == "*" or key == "personality.preset":
                self.personality.set_preset(s.get("personality.preset"))
            if key == "*" or key.startswith("thresholds"):
                self.reactions.rebuild()
            if key == "*" or key == "system.start_with_windows":
                lifecycle.set_autostart(bool(s.get("system.start_with_windows")))
            if key == "*" or key in ("system.log_level", "system.log_to_file"):
                lifecycle.setup_logging(s.get("system.log_level", "INFO"), s.get("system.log_to_file", True))
            if key == "*" or key == "system.diagnostic_mode":
                self.diagnostics.apply_diagnostic_mode()
            if key == "*" or key == "awareness.custom_rules":
                self.classifier.set_custom_rules(s.get("awareness.custom_rules", []))
            if key == "*" or key.startswith("privacy"):
                if self.privacy.privacy_mode and self.voice.audio.active:
                    self.voice.stop_listening()
                if self.perms.notifications_enabled():
                    self.notifications.start_listener()
                else:
                    self.notifications.stop_listener()
                if self.tray:
                    self.tray.sync()
        except Exception:
            log.exception("applying setting %r failed", key)

    # ---- user-facing actions -----------------------------------------------------------------------
    def show_menu(self):
        self.menu.set_sleeping(self.behaviour.manual_sleep)
        self.menu.popup_near(self.face.frameGeometry())

    def toggle_visible(self):
        self.face.setVisible(not self.face.isVisible())

    def toggle_sleep(self):
        self.behaviour.set_manual_sleep(not self.behaviour.manual_sleep)
        if self.tray:
            self.tray.sync()

    def open_window(self, name):
        if name == "status":
            self.diagnostics.show()
            self.diagnostics.raise_()
            return
        if name in ("settings", "personality", "appearance", "voice", "privacy", "commands"):
            w = self._windows.get("settings") or self._windows.setdefault("settings", SettingsWindow(self))
            w.show_tab({"settings": "Appearance", "personality": "Personality", "appearance": "Appearance",
                        "voice": "Voice", "privacy": "Privacy", "commands": "Commands"}[name])
            if name == "personality":
                w.refresh_personality()
            return
        if name == "memories":
            w = self._windows.get("memories") or self._windows.setdefault("memories", MemoryWindow(self))
        elif name == "talk":
            w = self._windows.get("talk")
            if w is None:
                w = self._windows["talk"] = ChatWindow(self)
                w.submitted.connect(self.submit_text)
                w.ptt.connect(self.set_listening)
        else:
            return
        w.show()
        w.raise_()
        w.activateWindow()

    def on_menu_action(self, key):
        if key == "sleep":
            self.toggle_sleep()
        elif key == "exit":
            self.quit()
        elif key == "status":
            self.open_window("status")
        else:
            self.open_window(key)

    # ---- conversation ---------------------------------------------------------------------------------
    def submit_text(self, text, via_voice=False):
        text = (text or "").strip()
        if not text:
            return
        chat = self._windows.get("talk")
        if via_voice and chat:
            chat.add("you", text)
        self.memory.bump_stat("chat")
        self.personality.apply_event("chat")
        intent = parse_intent(text)
        if intent:
            reply = self.run_intent(intent)
            self.conversation.add("user", text)
            self.conversation.add("assistant", reply)
            self.deliver(reply)
            return
        fg = None
        if self.behaviour.category and self.perms.awareness_allowed():
            fg = f"{self.behaviour.process} ({self.behaviour.category})"
        self.ai.ask(text, self.monitoring.latest(), fg)

    def deliver(self, text):
        """Show a reply everywhere: speech bubble, open chat window, and voice if enabled."""
        self.speaker.say_text(text, key="reply")
        chat = self._windows.get("talk")
        if chat:
            chat.add("creature", text)
        if self.settings.get("voice.speak_replies", True):
            self.voice.speak(text)

    def run_intent(self, it: Intent):
        s = self.settings
        if it.name in COMMAND_INTENTS:
            return self.commands.handle(it)
        if it.name == "status":
            self.expressions.request("focused", 40, 3.0, "intent", min_hold=1.5)
            return describe_pc(self.monitoring.latest()) + "."
        if it.name == "sleep":
            self.behaviour.set_manual_sleep(True)
            return "Okay. Sleeping."
        if it.name == "wake":
            self.behaviour.set_manual_sleep(False)
            return "I'm up!"
        if it.name == "remember":
            mid = self.memory.add("fact", it.arg, importance=0.7, ttl_days=None)
            return "Okay, I'll remember that." if mid else "That looks sensitive (password, key or card), so I won't store it."
        if it.name == "list_memories":
            mems = self.memory.list("fact", limit=5)
            return "I remember: " + "; ".join(m.content for m in mems) if mems else "You haven't told me anything to remember yet."
        if it.name == "preset":
            s.set("personality.preset", it.arg)
            return f"Switching to {it.arg}."
        if it.name == "settings":
            self.open_window("settings")
            return "Opening settings."
        if it.name == "diagnostics":
            self.open_window("status")
            return "Here's your PC status."
        if it.name == "privacy_on":
            self.privacy.set_privacy_mode(True)
            return "Privacy mode on."
        if it.name == "privacy_off":
            self.privacy.set_privacy_mode(False)
            return "Privacy mode off."
        if it.name == "time":
            return time.strftime("It's %H:%M.")
        if it.name == "about":
            return "I'm Abyss, a small creature living in your computer. Everything I do stays on this machine."
        return "I'm not sure."

    def wipe_data(self):
        self.memory.wipe()
        self.conversation.clear()
        self.personality.vars = dict(self.personality.baseline)
        self.speaker.say_text("All stored data deleted.")

    # ---- shutdown ----------------------------------------------------------------------------------------
    def shutdown(self):
        if self._down:
            return
        self._down = True
        steps = [
            ("scheduler", self.scheduler.stop_all),
            ("monitoring", self.monitoring.stop),
            ("notifications", self.notifications.stop_listener),
            ("voice", self.voice.shutdown),
            ("ai", self.ai.stop),
            ("bundled ai engine", self.bundled.stop),
            ("save state", lambda: (self.memory.kv_set("personality", self.personality.to_dict()),
                                    self.memory.flush(), self.settings.save())),
            ("face", lambda: (self.face.save_position(), self.settings.save(), self.face.close())),
            ("windows", lambda: [w.close() for w in list(self._windows.values()) + [self.bubble, self.menu, self.diagnostics]]),
            ("tray", lambda: self.tray and self.tray.hide()),
            ("database", self.db.close),
        ]
        for name, fn in reversed(steps):      # registry runs last-added first
            self.shutdown_reg.add(name, fn)
        self.shutdown_reg.run()

    def quit(self):
        self.shutdown()
        self.qapp.quit()
