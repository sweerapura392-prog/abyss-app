import pytest

from abyss.core.application import AbyssApplication
from abyss.core.commands import (ENGINES, CommandController, CommandExecutor, safe_filename, unique_path,
                                 validate_url)
from abyss.intelligence.intents import parse_intent
from abyss.monitoring.mock_data import MockSampler, make_snapshot
from tests.test_intelligence import FakeOllama, server  # noqa: F401  (fixture + fake server reused)


@pytest.mark.parametrize("text,name,key,val", [
    ("search youtube for lofi beats", "search", "engine", "youtube"),
    ("Search for the best pizza", "search", "query", "the best pizza"),
    ("google cats on wikipedia", "search", "engine", "wikipedia"),
    ("please play Blinding Lights on youtube", "search", "play", True),
    ("open youtube", "open_site", "target", "youtube"),
    ("go to example.com", "open_site", "target", "example.com"),
    ("make a note: buy milk", "note", "text", "buy milk"),
    ("note: call mum", "note", "text", "call mum"),
    ("make a pdf saying hello there", "pdf_text", "text", "hello there"),
    ("create a pdf about black holes", "pdf_about", "topic", "black holes"),
    ("write a document on the roman empire", "pdf_about", "topic", "the roman empire"),
    ("save this conversation as a pdf", "pdf_chat", None, None),
    ("open my documents folder", "docs_folder", None, None),
])
def test_command_phrases(text, name, key, val):
    it = parse_intent(text)
    assert it and it.name == name
    if key:
        assert it.data[key] == val


def test_old_commands_still_win():
    assert parse_intent("open settings").name == "settings"
    assert parse_intent("what's my pc status").name == "status"
    assert parse_intent("remember that I like tea").name == "remember"
    assert parse_intent("how are you today") is None


def test_url_validation_blocks_dangerous_links():
    good = ["https://www.youtube.com/results?search_query=a", "http://example.org"]
    bad = ["file:///C:/Windows/system32", "javascript:alert(1)", "http://localhost:8080", "http://127.0.0.1",
           "https://user:pw@evil.com", "ftp://example.com", "https://nodot", "https://a b.com", ""]
    assert all(validate_url(u) for u in good)
    assert not any(validate_url(u) for u in bad)


def test_search_urls_are_encoded(settings):
    ex = CommandExecutor(settings)
    url = ex.search_url("youtube", "rock & roll/live ?")
    assert url == "https://www.youtube.com/results?search_query=rock+%26+roll%2Flive+%3F"
    assert ex.search_url("nope", "x") is None and ex.search_url("google", "  ") is None
    assert all(validate_url(t[1].format(q="x")) for t in ENGINES.values())


def test_sites_known_unknown_and_custom(settings):
    settings.set("commands.sites", {"work": "https://intranet.example.com", "bad": "javascript:alert(1)"})
    ex = CommandExecutor(settings)
    assert ex.site_url("YouTube") == ("https://www.youtube.com", True)
    assert ex.site_url("the github website") == ("https://github.com", True)
    assert ex.site_url("work") == ("https://intranet.example.com", True)
    assert ex.site_url("bad") == (None, False)
    assert ex.site_url("example.com") == ("https://example.com", False)      # unknown domain: flagged
    assert ex.site_url("my documents") == (None, False)


def test_notes_never_overwrite(settings, tmp_path):
    settings.set("commands.documents_dir", str(tmp_path / "docs"))
    ex = CommandExecutor(settings)
    a = ex.save_note("buy milk and eggs")
    b = ex.save_note("buy milk and eggs")
    assert a != b and a.read_text().strip() == "buy milk and eggs" and b.exists()
    assert a.parent == tmp_path / "docs"
    assert unique_path(tmp_path, "x", ".pdf") == tmp_path / "x.pdf"
    assert safe_filename("a/b:c*?<>|") == "abc" and safe_filename("///") == "Document"


def test_pdf_files_are_real(qapp, settings, tmp_path):
    settings.set("commands.documents_dir", str(tmp_path))
    ex = CommandExecutor(settings)
    p = ex.save_pdf("Plain", "First paragraph.\n\nSecond <b>paragraph</b> with ümlauts.")
    m = ex.save_pdf("Marked", "## Heading\n\n- one\n- two\n\nBody text.", markdown=True, footer="AI note")
    for f in (p, m):
        data = f.read_bytes()
        assert data.startswith(b"%PDF-") and b"%%EOF" in data[-64:] and len(data) > 1500


@pytest.fixture
def app(qapp, settings, tmp_path):
    settings.set("commands.documents_dir", str(tmp_path / "docs"))
    a = AbyssApplication(qapp, settings=settings, db_path=tmp_path / "c.db", sampler=MockSampler([make_snapshot()]),
                         idle_getter=lambda: None, with_tray=False, start_monitoring=False)
    opened, paths = [], []
    a.commands.ex._open_url = lambda u: opened.append(u) or True
    a.commands.ex._open_path = lambda p: paths.append(p) or True
    a.commands._confirm = lambda text: True
    a._opened, a._paths = opened, paths
    yield a
    a.shutdown()


def test_commands_are_off_by_default(app):
    assert app.settings.get("commands.enabled") is False
    assert "switched off" in app.run_intent(parse_intent("open youtube"))
    assert "switched off" in app.run_intent(parse_intent("make a note: hi"))
    assert app._opened == [] and not (app.commands.ex.docs_dir().glob("*") and list(app.commands.ex.docs_dir().glob("*")))


def test_search_and_open_flow_with_confirmation(app):
    app.settings.set("commands.enabled", True)
    seen = []
    app.commands._confirm = lambda text: seen.append(text) or False
    assert "won't open" in app.run_intent(parse_intent("search youtube for lofi"))
    assert app._opened == [] and "lofi" in seen[0]
    app.commands._confirm = lambda text: seen.append(text) or True
    reply = app.run_intent(parse_intent("play Blinding Lights on youtube"))
    assert app._opened == ["https://www.youtube.com/results?search_query=Blinding+Lights"]
    assert "can't start playback" in reply
    app.run_intent(parse_intent("open github"))
    assert app._opened[-1] == "https://github.com"
    assert "don't know" in app.run_intent(parse_intent("open my cat"))


def test_unknown_domain_is_always_confirmed(app):
    app.settings.set("commands.enabled", True)
    app.settings.set("commands.confirm_open", False)        # user turned confirmations off...
    asked = []
    app.commands._confirm = lambda t: asked.append(t) or True
    app.run_intent(parse_intent("open github"))              # known site: no prompt
    assert asked == []
    app.run_intent(parse_intent("open some-random-site.net"))
    assert len(asked) == 1 and app._opened[-1] == "https://some-random-site.net"   # ...unknown domains still ask


def test_notes_and_pdfs_via_chat(app, tmp_path):
    app.settings.set("commands.enabled", True)
    assert "Saved note" in app.run_intent(parse_intent("make a note: buy milk"))
    assert "Saved PDF" in app.run_intent(parse_intent("make a pdf saying meeting at noon"))
    assert "nothing to save" in app.run_intent(parse_intent("save this conversation as a pdf"))
    app.conversation.add("user", "hello")
    app.conversation.add("assistant", "hi there")
    assert "Saved the conversation" in app.run_intent(parse_intent("save this conversation as a pdf"))
    files = sorted(p.suffix for p in (tmp_path / "docs").iterdir())
    assert files == [".pdf", ".pdf", ".txt"]
    assert len(app._paths) == 3                              # files opened after saving
    app.settings.set("commands.open_after_save", False)
    app.run_intent(parse_intent("make a note: again"))
    assert len(app._paths) == 3


def test_ai_document_needs_ai(app):
    app.settings.set("commands.enabled", True)
    assert "needs my AI brain" in app.run_intent(parse_intent("make a pdf about volcanoes"))


def test_ai_document_end_to_end(app, server, qapp, tmp_path):   # noqa: F811
    s = app.settings
    s.set("commands.enabled", True)
    s.set("ai.enabled", True)
    s.set("ai.host", server)
    s.set("ai.model", "tiny:1b")
    delivered = []
    app.deliver = lambda t: delivered.append(t)
    assert "Writing a document about volcanoes" in app.run_intent(parse_intent("make a pdf about volcanoes"))
    app.ai._thread.join(10)
    qapp.processEvents()
    assert delivered and delivered[0].startswith("Saved PDF"), delivered
    pdfs = list((tmp_path / "docs").glob("*.pdf"))
    assert len(pdfs) == 1 and pdfs[0].read_bytes().startswith(b"%PDF-")
    assert app.commands._pending is None


def test_ai_document_failure_is_reported(app, qapp):
    s = app.settings
    s.set("commands.enabled", True)
    s.set("ai.enabled", True)
    s.set("ai.host", "http://127.0.0.1:9")
    s.set("ai.model", "tiny:1b")
    delivered = []
    app.deliver = lambda t: delivered.append(t)
    app.run_intent(parse_intent("make a pdf about volcanoes"))
    app.ai._thread.join(10)
    qapp.processEvents()
    assert delivered and "couldn't write" in delivered[0]
    assert app.commands._pending is None


def test_commands_tab_and_sites_setting(app):
    app.open_window("commands")
    w = app._windows["settings"]
    assert w.tabs.tabText(w.tabs.currentIndex()) == "Commands"
    w._set_sites("work=https://intranet.example.com, evil=javascript:alert(1), nokey")
    assert app.settings.get("commands.sites") == {"work": "https://intranet.example.com"}
