"""Viewer messages: the word filter, the intake rules and the web service (no network, no AI)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from viewer_messages.app import create_app  # noqa: E402
from viewer_messages.config import Config  # noqa: E402
from viewer_messages.intake import handle, in_show_hours  # noqa: E402
from viewer_messages.moderation import Verdict  # noqa: E402
from viewer_messages.store import Store  # noqa: E402
from viewer_messages.textfilter import check_text, clean  # noqa: E402

SHOW = datetime(2026, 12, 12, 17, 0, tzinfo=timezone.utc)   # 5pm in London (GMT in December)


class FakeModerator:
    def __init__(self, allowed: bool | None = True, reason: str = "fine") -> None:
        self.verdict = Verdict(allowed, reason)
        self.seen: list[str] = []

    def check(self, text: str) -> Verdict:
        self.seen.append(text)
        return self.verdict


def cfg(**kw) -> Config:
    base = dict(shared_secret="s3cret", db_path=":memory:", admin_from=("testclient",))
    base.update(kw)
    return Config(**base)


# --- the word filter -------------------------------------------------------------------------

BAD = [
    "fuck off", "F U C K", "f.u.c.k", "f-u-c-k this", "fuuuuuck", "phuck", "fuk", "fck u",
    "sh1t", "$hit happens", "s h i t", "what the fuckity", "whatthefuck", "motherfucker",
    "you wanker", "w4nker", "c*nt", "kunt", "cunts", "bollocks", "b0ll0cks", "twat",
    "arsehole", "piss off", "pissed", "bastards", "biiitch", "dickhead", "knobhead",
    "tosser", "slutty", "nazi", "ｆｕｃｋ",  # full-width letters
    "fu​ck",  # zero-width space inside
    "fцck",  # Cyrillic letter (rejected as not Latin)
]

GOOD = [
    "Merry Christmas from Scunthorpe!", "Happy Christmas Nana Jean!", "Well done Year 3 on the nativity",
    "Love from Essex", "Hello class 4B", "Bob says hi", "Grass is greener at number 9?",
    "Have a cracking Christmas", "Shitake mushrooms for tea", "Assume the trees are singing",
    "Happy birthday Dickens fans", "A peacock and a cockerel walk into a bar", "Cumin in the curry",
    "Merry Christmas to Mum and Dad", "Ho ho ho!", "I love the trees", "See you at the show",
    "Count down to Christmas", "Passing by, love it!", "Titanic fan says hello",
]


@pytest.mark.parametrize("text", BAD)
def test_bad_words_are_caught(text):
    assert not check_text(text, 120).ok, text


@pytest.mark.parametrize("text", GOOD)
def test_innocent_messages_pass(text):
    r = check_text(text, 120)
    assert r.ok, (text, r.reason, r.detail)


def test_clean_drops_emoji_and_calms_shouting():
    assert clean("MERRY CHRISTMAS EVERYONE 🎄🎅") == "Merry christmas everyone"
    assert clean("  hello   there \n") == "hello there"


def test_length_after_cleaning():
    assert check_text("Hi " * 40, 120).ok                      # 119 chars once trimmed
    r = check_text("Merry Christmas! " * 10, 120)
    assert not r.ok and r.reason == "too_long"


@pytest.mark.parametrize("text", [
    "visit www.example.com", "go to shop.co.uk", "mail me a@b.com", "follow @santa123",
    "ring 07700 900123", "call 01234567",
])
def test_contact_details_and_links_rejected(text):
    r = check_text(text, 120)
    assert not r.ok and r.reason == "contact", (text, r.reason)


def test_empty_and_non_latin():
    assert check_text("🎄🎄🎄", 120).reason == "empty"
    assert check_text("Привет", 120).reason == "not_latin"


# --- intake rules --------------------------------------------------------------------------------

def test_show_hours_4_to_9_london():
    c = cfg()
    assert in_show_hours(c, SHOW)
    assert in_show_hours(c, datetime(2026, 12, 12, 16, 0, tzinfo=timezone.utc))
    assert not in_show_hours(c, datetime(2026, 12, 12, 15, 59, tzinfo=timezone.utc))
    assert not in_show_hours(c, datetime(2026, 12, 12, 21, 0, tzinfo=timezone.utc))


def test_outside_hours_is_refused_and_not_stored():
    store, mod = Store(":memory:"), FakeModerator()
    out = handle(cfg(), store, mod, source="whatsapp", sender="+447700900001", text="Hello trees",
                 now=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc))
    assert out.status == "rejected" and out.reason == "outside_hours" and out.id is None
    assert store.recent() == [] and mod.seen == []


def test_clean_message_is_auto_approved_with_speak_text():
    store, mod = Store(":memory:"), FakeModerator()
    out = handle(cfg(), store, mod, source="whatsapp", sender="+447700900001",
                 text="HAPPY CHRISTMAS NANA JEAN 🎄", now=SHOW)
    assert out.status == "approved" and out.speak == "Happy christmas nana jean"
    assert mod.seen == ["Happy christmas nana jean"]
    row = store.get(out.id)
    assert row["sender_hash"] != "+447700900001" and "7700" not in row["sender_hash"]


def test_ai_rejects_and_ai_unsure_holds():
    store = Store(":memory:")
    out = handle(cfg(), store, FakeModerator(False, "teasing"), source="sms", sender="a",
                 text="Dave at number 12 is smelly", now=SHOW)
    assert out.status == "rejected" and out.speak == ""
    out = handle(cfg(), store, FakeModerator(None, "AI unreachable"), source="sms", sender="b",
                 text="Merry Christmas all", now=SHOW)
    assert out.status == "pending" and out.speak == ""


def test_word_filter_runs_before_the_ai():
    store, mod = Store(":memory:"), FakeModerator()
    out = handle(cfg(), store, mod, source="sms", sender="a", text="sh1t trees", now=SHOW)
    assert out.status == "rejected" and mod.seen == []


def test_rate_limit_per_sender():
    store, mod, c = Store(":memory:"), FakeModerator(), cfg()
    assert handle(c, store, mod, source="sms", sender="a", text="one", now=SHOW).status == "approved"
    out = handle(c, store, mod, source="sms", sender="a", text="two", now=SHOW + timedelta(minutes=5))
    assert out.reason == "rate_limited"
    assert handle(c, store, mod, source="sms", sender="b", text="three", now=SHOW).status == "approved"
    t = SHOW + timedelta(minutes=11)
    assert handle(c, store, mod, source="sms", sender="a", text="four", now=t).status == "approved"
    t += timedelta(minutes=11)
    assert handle(c, store, mod, source="sms", sender="a", text="five", now=t).status == "approved"
    t += timedelta(minutes=11)
    assert handle(c, store, mod, source="sms", sender="a", text="six", now=t).reason == "rate_limited"  # 3 a day


def test_duplicates_and_full_queue():
    store, mod = Store(":memory:"), FakeModerator()
    c = cfg(max_waiting=2)
    handle(c, store, mod, source="sms", sender="a", text="Merry Christmas", now=SHOW)
    assert handle(c, store, mod, source="sms", sender="b", text="merry christmas", now=SHOW).reason == "duplicate"
    handle(c, store, mod, source="sms", sender="c", text="Ho ho ho", now=SHOW)
    assert handle(c, store, mod, source="sms", sender="d", text="Jingle bells", now=SHOW).reason == "busy"


def test_auto_approve_off_holds_everything():
    store = Store(":memory:")
    store.set_setting("auto_approve", "0")
    out = handle(cfg(), store, FakeModerator(), source="sms", sender="a", text="Merry Christmas", now=SHOW)
    assert out.status == "pending"


# --- the web service --------------------------------------------------------------------------------

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr("viewer_messages.intake.utcnow", lambda: SHOW)
    store = Store(":memory:")
    app = create_app(cfg(), store, FakeModerator())
    return TestClient(app), store


def test_api_needs_the_secret(client):
    c, _ = client
    body = {"source": "whatsapp", "sender": "+447700900001", "text": "Hello"}
    assert c.post("/api/message", json=body).status_code == 401
    assert c.post("/api/message", json=body, headers={"X-Shared-Secret": "nope"}).status_code == 401
    r = c.post("/api/message", json=body, headers={"X-Shared-Secret": "s3cret"})
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["speak"] == "Hello"


def test_audio_upload_only_for_approved(client):
    c, store = client
    h = {"X-Shared-Secret": "s3cret"}
    msg_id = c.post("/api/message", json={"source": "sms", "sender": "a", "text": "Hello"}, headers=h).json()["id"]
    wav = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 28
    assert c.post(f"/api/message/{msg_id}/audio", content=wav, headers=h).json() == {"ok": True}
    assert c.post(f"/api/message/{msg_id}/audio", content=b"not a wav", headers=h).status_code == 400
    store.set_status(msg_id, "rejected")
    assert c.post(f"/api/message/{msg_id}/audio", content=wav, headers=h).status_code == 409


def test_review_page_and_actions(client):
    c, store = client
    h = {"X-Shared-Secret": "s3cret"}
    msg_id = c.post("/api/message", json={"source": "sms", "sender": "a", "text": "Hi <b>x</b>"}, headers=h).json()["id"]
    page = c.get("/")
    assert page.status_code == 200 and "sent: Hi &lt;b&gt;x&lt;/b&gt;" in page.text  # raw shown escaped
    assert c.post(f"/review/{msg_id}", data={"action": "reject"}, follow_redirects=False).status_code == 303
    assert store.get(msg_id)["status"] == "rejected"
    c.post("/settings", data={"auto_approve": "0"})
    assert store.get_setting("auto_approve", "1") == "0"


def test_review_page_is_ingress_only():
    app = create_app(cfg(admin_from=("172.30.32.2",)), Store(":memory:"), FakeModerator())
    assert TestClient(app).get("/").status_code == 403


def test_hand_approved_messages_ask_the_phone_for_a_voice(monkeypatch, tmp_path):
    monkeypatch.setattr("viewer_messages.intake.utcnow", lambda: SHOW)
    store = Store(":memory:")
    store.set_setting("auto_approve", "0")
    c = TestClient(create_app(cfg(), store, FakeModerator(), audio_dir=tmp_path))
    h = {"X-Shared-Secret": "s3cret"}
    msg_id = c.post("/api/message", json={"source": "web", "sender": "a", "text": "Hello trees"}, headers=h).json()["id"]
    assert c.get("/api/audio-needed").status_code == 401
    assert c.get("/api/audio-needed", headers=h).json() == []                 # held: nothing to say yet
    store.set_status(msg_id, "approved", "by hand", "rob")
    assert c.get("/api/audio-needed", headers=h).json() == [{"id": msg_id, "speak": "Hello trees"}]
    assert c.get(f"/api/message/{msg_id}/audio", headers=h).status_code == 404
    (tmp_path / f"{msg_id}.wav").write_bytes(b"RIFF....WAVE")
    assert c.get("/api/audio-needed", headers=h).json() == []
    r = c.get(f"/api/message/{msg_id}/audio", headers=h)
    assert r.status_code == 200 and r.content == b"RIFF....WAVE"
    assert c.get(f"/api/message/{msg_id}/audio").status_code == 401
    assert c.get(f"/api/message/{msg_id}/other", headers=h).status_code == 404
