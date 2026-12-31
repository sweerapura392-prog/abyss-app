"""Opt-in commands: web search / open a site in the browser, and create notes and PDFs.

Everything here is OFF until the user switches it on (Settings > Commands). Websites are only opened in the
user's own browser (after a confirmation by default); files are only ever created in one folder and never
overwrite or delete anything. The AI can *suggest* text for a document but never runs a command itself."""
import html
import logging
import os
import re
import subprocess
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus, urlparse

log = logging.getLogger(__name__)

ENGINES = {
    "google": ("Google", "https://www.google.com/search?q={q}"),
    "duckduckgo": ("DuckDuckGo", "https://duckduckgo.com/?q={q}"),
    "bing": ("Bing", "https://www.bing.com/search?q={q}"),
    "youtube": ("YouTube", "https://www.youtube.com/results?search_query={q}"),
    "wikipedia": ("Wikipedia", "https://en.wikipedia.org/w/index.php?search={q}"),
    "github": ("GitHub", "https://github.com/search?q={q}"),
    "reddit": ("Reddit", "https://www.reddit.com/search/?q={q}"),
    "maps": ("Google Maps", "https://www.google.com/maps/search/{q}"),
}
DEFAULT_SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "wikipedia": "https://www.wikipedia.org", "github": "https://github.com", "reddit": "https://www.reddit.com",
    "maps": "https://www.google.com/maps", "spotify": "https://open.spotify.com", "netflix": "https://www.netflix.com",
    "twitch": "https://www.twitch.tv", "chatgpt": "https://chatgpt.com", "x": "https://x.com",
    "twitter": "https://x.com", "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com",
    "linkedin": "https://www.linkedin.com", "amazon": "https://www.amazon.com", "whatsapp": "https://web.whatsapp.com",
    "discord": "https://discord.com/app", "news": "https://news.google.com",
}
MAX_TEXT = 20000


def validate_url(url):
    """Only plain http(s) links to real hostnames: no file:, javascript:, localhost, IPs or embedded logins."""
    try:
        u = urlparse(url)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or not host or len(url) > 2000 or u.username or u.password:
        return False
    if host == "localhost" or "." not in host or re.fullmatch(r"[\d.]+", host) or ":" in host:
        return False
    return bool(re.fullmatch(r"[a-z0-9.-]+", host)) and not host.startswith((".", "-")) and not host.endswith(".")


def safe_filename(text, fallback="Document", limit=50):
    name = re.sub(r"[^\w\- ]+", "", text or "", flags=re.UNICODE).strip()
    name = re.sub(r"\s+", " ", name)[:limit].strip()
    return name or fallback


def unique_path(folder: Path, base: str, ext: str) -> Path:
    p = folder / f"{base}{ext}"
    n = 2
    while p.exists():                       # never overwrite an existing file
        p = folder / f"{base} ({n}){ext}"
        n += 1
    return p


def write_pdf(path: Path, title: str, body: str, markdown=False, footer=None):
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPdfWriter, QTextDocument
    doc = QTextDocument()
    doc.setDefaultFont(QFont("Segoe UI", 11))
    doc.setDefaultStyleSheet("h1{font-size:22pt} h2{font-size:15pt} p,li{font-size:11pt} .f{color:#666;font-size:9pt}")
    if markdown:
        doc.setMarkdown(f"# {title}\n\n{body[:MAX_TEXT]}" if not body.lstrip().startswith("# ") else body[:MAX_TEXT])
        if footer:
            cur = doc.rootFrame().lastCursorPosition()
            cur.insertHtml(f'<hr><p class="f">{html.escape(footer)}</p>')
    else:
        paras = "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in body[:MAX_TEXT].split("\n\n"))
        doc.setHtml(f"<h1>{html.escape(title)}</h1>{paras}"
                    + (f'<hr><p class="f">{html.escape(footer)}</p>' if footer else ""))
    w = QPdfWriter(str(path))
    w.setPageSize(QPageSize(QPageSize.A4))
    w.setPageMargins(QMarginsF(20, 20, 20, 20), QPageLayout.Millimeter)
    w.setTitle(title)
    w.setCreator("Abyss")
    doc.print_(w)
    return path


def default_open_path(path):
    try:
        if os.name == "nt":
            os.startfile(str(path))                                    # noqa: S606 (user-initiated)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True
    except Exception:
        log.exception("could not open %s", path)
        return False


class CommandExecutor:
    def __init__(self, settings, url_opener=None, path_opener=None):
        self.settings = settings
        self._open_url = url_opener or (lambda u: webbrowser.open(u, new=2))
        self._open_path = path_opener or default_open_path

    def enabled(self):
        return bool(self.settings.get("commands.enabled", False))

    # ---- web ---------------------------------------------------------------------
    def default_engine(self):
        e = self.settings.get("commands.search_engine", "google")
        return e if e in ENGINES else "google"

    def search_url(self, engine, query):
        engine = (engine or self.default_engine()).lower()
        if engine not in ENGINES or not query.strip():
            return None
        return ENGINES[engine][1].format(q=quote_plus(query.strip()[:300]))

    def sites(self):
        sites = dict(DEFAULT_SITES)
        for k, v in (self.settings.get("commands.sites", {}) or {}).items():
            if isinstance(v, str) and validate_url(v):
                sites[str(k).lower()] = v
        return sites

    def site_url(self, target):
        """Returns (url, known). Unknown but valid-looking domains are allowed but flagged (always confirmed)."""
        t = re.sub(r"^(the |a )", "", target.strip().lower())
        t = re.sub(r"\s+(website|site|page|web ?app)$", "", t)
        if t in self.sites():
            return self.sites()[t], True
        cand = t if "://" in t else "https://" + t.replace(" ", "")
        if "." in t and validate_url(cand):
            return cand, False
        return None, False

    def open_url(self, url):
        if not validate_url(url):
            return False
        try:
            return bool(self._open_url(url))
        except Exception:
            log.exception("browser failed")
            return False

    # ---- files ---------------------------------------------------------------------
    def docs_dir(self) -> Path:
        custom = (self.settings.get("commands.documents_dir", "") or "").strip()
        p = Path(custom) if custom else Path.home() / "Documents" / "Abyss"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def save_note(self, text):
        text = text.strip()[:MAX_TEXT]
        stamp = datetime.now().strftime("%Y-%m-%d %H-%M")
        title = safe_filename(" ".join(text.split()[:5]), "Note")
        path = unique_path(self.docs_dir(), f"Note {stamp} - {title}", ".txt")
        path.write_text(text + "\n", encoding="utf-8")
        return path

    def save_pdf(self, title, body, markdown=False, footer=None):
        path = unique_path(self.docs_dir(), safe_filename(title), ".pdf")
        write_pdf(path, title, body, markdown, footer)
        return path

    def open_path(self, path):
        return self._open_path(path)


class CommandController:
    """Connects intents to the executor, handles confirmation and the AI-written-document flow."""

    OFF = "Commands are switched off. Turn them on in Settings > Commands first."
    FOOTER = "Written by Abyss's local AI model. It can make mistakes, so check anything important."

    def __init__(self, app, executor=None, confirm=None):
        self.app = app
        self.ex = executor or CommandExecutor(app.settings)
        self._confirm = confirm or self._dialog_confirm
        self._pending = None
        app.ai.document_ready.connect(self._doc_ready)
        app.ai.document_failed.connect(self._doc_failed)

    def _dialog_confirm(self, text):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(QMessageBox.Question, "Abyss", text, QMessageBox.Yes | QMessageBox.No)
        box.setDefaultButton(QMessageBox.No)
        box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        return box.exec() == QMessageBox.Yes

    def _ask(self, text, force=False):
        if not force and not self.app.settings.get("commands.confirm_open", True):
            return True
        return bool(self._confirm(text))

    def _opened(self, path):
        if self.app.settings.get("commands.open_after_save", True):
            self.ex.open_path(path)

    def handle(self, it):
        if not self.ex.enabled():
            return self.OFF
        d = it.data or {}
        n = it.name
        if n == "search":
            return self._search(d["engine"], d["query"], d.get("play", False))
        if n == "open_site":
            return self._open_site(d["target"])
        if n == "note":
            p = self.ex.save_note(d["text"])
            self._opened(p)
            return f"Saved note: {p.name} (in {p.parent})"
        if n == "pdf_text":
            p = self.ex.save_pdf(" ".join(d["text"].split()[:6]), d["text"])
            self._opened(p)
            return f"Saved PDF: {p.name} (in {p.parent})"
        if n == "pdf_chat":
            turns = list(self.app.conversation.turns)
            if not turns:
                return "We haven't talked yet, so there's nothing to save."
            body = "\n\n".join(f"{'You' if t['role'] == 'user' else 'Abyss'}: {t['content']}" for t in turns)
            p = self.ex.save_pdf("Conversation with Abyss " + datetime.now().strftime("%Y-%m-%d %H-%M"), body)
            self._opened(p)
            return f"Saved the conversation: {p.name} (in {p.parent})"
        if n == "pdf_about":
            return self._pdf_about(d["topic"])
        if n == "docs_folder":
            self.ex.open_path(self.ex.docs_dir())
            return f"Opening {self.ex.docs_dir()}"
        return "I'm not sure how to do that."

    def _search(self, engine, query, play):
        engine = engine or self.ex.default_engine()
        url = self.ex.search_url(engine, query)
        if not url:
            return f"I can't search '{engine}'."
        label = ENGINES[engine][0]
        if not self._ask(f"Open {label} search for \"{query}\" in your browser?\n\n{url}"):
            return "Okay, I won't open it."
        if not self.ex.open_url(url):
            return "I couldn't open your browser."
        if play:
            return (f"I opened YouTube search results for \"{query}\". I can't start playback myself, "
                    "so pick a video there.")
        return f"Opened {label} search for \"{query}\"."

    def _open_site(self, target):
        url, known = self.ex.site_url(target)
        if not url:
            return f"I don't know a website called '{target}'. You can add one in Settings > Commands."
        host = urlparse(url).hostname
        if not self._ask(f"Open {host} in your browser?\n\n{url}", force=not known):
            return "Okay, I won't open it."
        return f"Opened {host}." if self.ex.open_url(url) else "I couldn't open your browser."

    def _pdf_about(self, topic):
        ai = self.app.ai
        if not (ai.enabled() and self.app.settings.get("ai.model")):
            return ("Writing a document needs my AI brain, which isn't on. I can still make a PDF from your own "
                    "words: say \"make a pdf saying ...\".")
        if self._pending:
            return "I'm still writing the last document."
        self._pending = topic
        ai.ask_document(topic)
        return f"Writing a document about {topic}. I'll tell you when it's saved."

    def _doc_ready(self, topic, text):
        self._pending = None
        lines = text.strip().splitlines()
        title = topic.capitalize()
        if lines and lines[0].startswith("# "):
            title, text = lines[0][2:].strip() or title, "\n".join(lines[1:]).strip()
        try:
            p = self.ex.save_pdf(title, text, markdown=True, footer=self.FOOTER)
        except Exception as e:
            log.exception("PDF creation failed")
            self.app.deliver(f"I wrote it but couldn't save the PDF ({e}).")
            return
        self._opened(p)
        self.app.deliver(f"Saved PDF: {p.name} (in {p.parent})")

    def _doc_failed(self, msg):
        self._pending = None
        self.app.deliver(msg)
