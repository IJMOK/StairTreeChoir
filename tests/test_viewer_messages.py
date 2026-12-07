"""Viewer messages: the word filter, the intake rules and the web service (no network, no AI)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import json
import math
import threading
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


def tone_wav(seconds: float, rate: int = 24000) -> bytes:
    import io, math, wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(int(8000 * math.sin(2 * math.pi * 200 * i / rate)).to_bytes(2, "little", signed=True)
                               for i in range(int(seconds * rate))))
    return buf.getvalue()


def test_scene_lines():
    from viewer_messages import scene
    cast = scene.load_cast()
    assert set(cast) == {"Holly", "Ivy", "Noel", "Jingle", "Bramble", "Pip"}
    assert len({v.sid for v in cast.values()}) == 6                      # six different voices
    for msg_id in range(1, 13):
        lines = scene.lines(msg_id, "Merry Christmas all", cast)
        assert lines == scene.lines(msg_id, "Merry Christmas all", cast)  # the phone and add-on agree
        assert lines[1]["text"] == "Merry Christmas all" and 3 <= len(lines) <= 4
        assert lines[1]["character"] == scene.READERS[msg_id % 6]
        assert len({ln["character"] for ln in lines}) == len(lines)        # nobody speaks twice
        assert [ln["n"] for ln in lines] == list(range(len(lines)))
        assert all(ln["slot"] == cast[ln["character"]].slot for ln in lines)
        assert all(ln["lang"] in ("en-gb", "en-us") for ln in lines)
    assert all("Shh" not in a for a in scene.ANNOUNCE)
    assert scene.speakable("Shhh! Merry Christmas, shh") == "shush! Merry Christmas, shush"
    assert scene.speakable("Shush and Sheila") == "Shush and Sheila"


def test_hand_approved_messages_ask_the_phone_for_a_voice(monkeypatch, tmp_path):
    from tools.check_render import read_fseq
    from viewer_messages import render, scene
    monkeypatch.setattr("viewer_messages.intake.utcnow", lambda: SHOW)
    store = Store(":memory:")
    store.set_setting("auto_approve", "0")
    c = TestClient(create_app(cfg(), store, FakeModerator(), audio_dir=tmp_path))
    h = {"X-Shared-Secret": "s3cret"}
    msg_id = c.post("/api/message", json={"source": "web", "sender": "a", "text": "Hello trees"}, headers=h).json()["id"]
    assert c.get("/api/audio-needed").status_code == 401
    assert c.get("/api/audio-needed", headers=h).json() == []                 # held: nothing to say yet
    store.set_status(msg_id, "approved", "by hand", "rob")
    todo = c.get("/api/audio-needed", headers=h).json()
    assert [t["id"] for t in todo] == [msg_id]
    lines = todo[0]["lines"]
    assert lines == scene.lines(msg_id, "Hello trees", scene.load_cast())
    assert c.get(f"/api/message/{msg_id}/audio", headers=h).status_code == 404
    assert c.post(f"/api/message/{msg_id}/line/9", content=tone_wav(0.5), headers=h).status_code == 404
    for ln in lines[:-1]:
        r = c.post(f"/api/message/{msg_id}/line/{ln['n']}", content=tone_wav(1.0), headers=h)
        assert r.json() == {"ok": True, "complete": False}
    assert [ln["n"] for ln in c.get("/api/audio-needed", headers=h).json()[0]["lines"]] == [lines[-1]["n"]]
    r = c.post(f"/api/message/{msg_id}/line/{lines[-1]['n']}", content=tone_wav(1.0), headers=h).json()
    assert r["complete"] and r["seconds"] > len(lines)
    assert c.get("/api/audio-needed", headers=h).json() == []
    assert not list(tmp_path.glob("*.line*.wav"))                            # the pieces are tidied away
    wav = c.get(f"/api/message/{msg_id}/audio", headers=h)
    assert wav.status_code == 200 and wav.content[:4] == b"RIFF"
    assert c.get(f"/api/message/{msg_id}/audio").status_code == 401
    assert c.get(f"/api/message/{msg_id}/other", headers=h).status_code == 404
    # only the speaker's mouth moves: during the first line (Holly, slot 1) the other mouths rest
    raw, ch, n, step = read_fseq(tmp_path / f"{msg_id}.fseq")
    speaker = lines[0]["slot"] - 1
    mouth = list(render.MOUTH_WIDE) + list(render.MOUTH_SMALL)
    def lit(frame, slot):
        base = frame * ch + slot * render.TREE_CH
        return {node for node in mouth if raw[base + (node - 1) * 3]}
    first_line = range(render.LEAD_IN_MS // step + 2, render.LEAD_IN_MS // step + 18)
    assert any(lit(f, speaker) for f in first_line)
    assert all(not lit(f, s) for f in first_line for s in range(6) if s != speaker)


def test_held_messages_notify_rob_only(monkeypatch):
    from viewer_messages import notify
    sent = []
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout: sent.append(req) or __import__("io").BytesIO(b"[]"))
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    assert notify.held("notify.mobile_app_pixel_8a", 4, "Hi", "held") is None       # not in HA: off
    monkeypatch.setenv("SUPERVISOR_TOKEN", "t")
    assert notify.held("", 4, "Hi", "held") is None                                  # blank: off
    notify.held("notify.mobile_app_pixel_8a", 4, "Hi trees", "AI check unavailable").join()
    (req,) = sent
    assert req.full_url == "http://supervisor/core/api/services/notify/mobile_app_pixel_8a"
    body = json.loads(req.data)
    assert "Hi trees" in body["message"] and body["data"]["clickAction"] == notify.PANEL


# --- Gemini as the AI check (6 Dec 2026) ---------------------------------------------------------

def _gemini(text=None, finish="STOP", block=None):
    from viewer_messages.moderation import gemini_verdict
    data = {}
    if block:
        data["promptFeedback"] = {"blockReason": block}
    if text is not None or finish != "STOP":
        data["candidates"] = [{"finishReason": finish, "content": {"parts": [{"text": text or ""}]}}]
    return gemini_verdict(data)


def test_gemini_answers_are_read():
    assert _gemini('{"allowed": true, "reason": "festive"}') == Verdict(True, "festive")
    assert _gemini('{"allowed": false, "reason": "teasing"}').allowed is False


def test_gemini_fails_closed_or_refuses():
    assert _gemini(block="SAFETY").allowed is False            # Gemini's own block = refuse
    assert _gemini("", finish="SAFETY").allowed is False
    assert _gemini('{"allowed": tr', finish="MAX_TOKENS").allowed is None
    assert _gemini("not json").allowed is None
    assert _gemini('{"allowed": "yes", "reason": "x"}').allowed is None
    assert _gemini().allowed is None                            # no candidates


def test_gemini_used_when_its_key_is_set(monkeypatch):
    from viewer_messages.moderation import GeminiModerator, Moderator, make_moderator
    assert isinstance(make_moderator(cfg(gemini_api_key="k", anthropic_api_key="")), GeminiModerator)
    assert isinstance(make_moderator(cfg(gemini_api_key="", anthropic_api_key="")), Moderator)
    assert GeminiModerator("", "m").check("hi").allowed is None   # no key: held


def test_gemini_request_shape(monkeypatch):
    import json as _json
    import urllib.request
    from viewer_messages.moderation import GeminiModerator
    seen = {}

    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self):
            return _json.dumps({"candidates": [{"finishReason": "STOP", "content": {"parts": [
                {"text": '{"allowed": true, "reason": "ok"}'}]}}]}).encode()

    def fake(req, timeout):
        seen["url"], seen["key"], seen["body"] = req.full_url, req.get_header("X-goog-api-key"), _json.loads(req.data)
        return R()

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    assert GeminiModerator("secret", "gemini-3.5-flash-lite").check("Merry Christmas").allowed is True
    assert seen["url"].endswith("/models/gemini-3.5-flash-lite:generateContent") and seen["key"] == "secret"
    assert "Merry Christmas" in seen["body"]["contents"][0]["parts"][0]["text"]
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"


# --- clearer outdoors (7 Dec 2026) ---------------------------------------------------------------

def test_message_is_read_slower_and_nobody_rushes():
    from viewer_messages import scene
    cast = scene.load_cast()
    for msg_id in range(12):
        script = scene.lines(msg_id, "Merry Christmas from number nine", cast)
        for line in script:
            v = cast[line["character"]]
            limit = min(v.speed, scene.MAX_SPEED)
            expect = limit * scene.READ_SLOW if line["n"] == 1 else limit
            assert line["speed"] == round(expect, 3)
            assert line["speed"] <= scene.MAX_SPEED


def test_no_voice_sounds_faster_than_real_time_after_pitching():
    from viewer_messages import scene
    for v in scene.load_cast().values():          # a pitch shift by resampling speeds it up too
        assert v.speed * 2 ** (v.pitch / 12) <= 1.05, v.character


def test_outdoor_processing_hits_the_announcement_level():
    import array as _array
    from viewer_messages import scene
    rate = 24000
    quiet = _array.array("h", (int(2000 * math.sin(2 * math.pi * 400 * i / rate)) for i in range(rate)))
    out = scene._for_outdoors(quiet, rate)
    win = rate // 20
    rms = math.sqrt(sum(x * x for x in out[win:-win]) / (len(out) - 2 * win))
    assert -17 < 20 * math.log10(rms / 32768) < -13      # ~-15 dBFS
    assert max(abs(x) for x in out) <= 32767 * scene.PEAK + 1
    assert scene._for_outdoors(_array.array("h"), rate) == _array.array("h")


def test_our_own_lines_use_plain_words_not_noises():
    import re
    from viewer_messages import scene
    ours = list(scene.ANNOUNCE) + [scene.IVY_ANNOUNCES] + [x for v in scene.REACT.values() for x in v]
    for line in ours:
        words = set(re.findall(r"[a-z]+", line.lower()))
        assert not words & set(scene.NOISES), line


# --- Gemini voices (7 Dec 2026) ------------------------------------------------------------------

class FakeVoice:
    """Stands in for voice_gemini.GeminiVoice: a tone per line, or VoiceUnavailable."""
    def __init__(self, ok=True):
        self.ok, self.calls = ok, []

    def available(self, now=None):
        return True

    def speak(self, text, voice, style):
        from viewer_messages.voice_gemini import VoiceUnavailable
        self.calls.append((text, voice))
        if not self.ok:
            raise VoiceUnavailable("quota")
        return tone_wav(1.0)


def test_line_file_follows_the_words():
    from viewer_messages.voice_gemini import line_file
    a = line_file("Holly", "Places, everyone!")
    assert a == line_file("Holly", "Places, everyone!") and a.startswith("holly-") and a.endswith(".wav")
    assert a != line_file("Holly", "Places, everyone")            # any change in the words: a new file
    assert a != line_file("Ivy", "Places, everyone!")


def test_retry_after_reads_googles_wait():
    from viewer_messages.voice_gemini import _retry_after
    assert _retry_after("Please retry in 17h47m38s or upgrade") == 17 * 3600 + 47 * 60 + 38
    assert _retry_after("Please retry in 41.5s.") == 41.5
    assert _retry_after("no idea") == 3600


def test_gemini_voice_moves_to_the_next_model_when_one_is_used_up(monkeypatch):
    import base64, io, json as _json, urllib.error, urllib.request
    from viewer_messages import voice_gemini as vg
    tried = []

    class R:
        def __init__(self, body): self.body = body
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return self.body

    def fake(req, timeout):
        model = _json.loads(req.data)["model"]
        tried.append(model)
        if model == vg.MODELS[0]:
            msg = b'{"error":{"message":"limit: 10 requests per day. Please retry in 2h0m0s"}}'
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many", {}, io.BytesIO(msg))
        audio = base64.b64encode(tone_wav(0.2)).decode()
        return R(_json.dumps({"steps": [{"type": "model_output", "content": [{"type": "audio", "data": audio}]}]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    v = vg.GeminiVoice("k")
    assert v.speak("Hello", "Puck", "excited")[:4] == b"RIFF"
    assert tried == list(vg.MODELS)
    assert v.resting[vg.MODELS[0]] > 0                       # resting about two hours
    tried.clear()
    v.speak("Again", "Puck", "")                             # the used-up model isn't asked again
    assert tried == [vg.MODELS[1]]
    v.resting[vg.MODELS[1]] = 9e18
    assert not v.available()
    with pytest.raises(vg.VoiceUnavailable):
        v.speak("No", "Puck", "")


def test_approved_message_is_voiced_by_gemini_without_the_phone(monkeypatch, tmp_path):
    from viewer_messages import scene
    monkeypatch.setattr("viewer_messages.intake.utcnow", lambda: SHOW)
    store, voice = Store(":memory:"), FakeVoice()
    c = TestClient(create_app(cfg(db_path=str(tmp_path / "m.sqlite3")), store, FakeModerator(),
                              audio_dir=tmp_path / "audio", voice=voice))
    h = {"X-Shared-Secret": "s3cret"}
    r = c.post("/api/message", json={"source": "web", "sender": "a", "text": "Hello trees"}, headers=h).json()
    assert r["status"] == "approved"
    for t in threading.enumerate():
        if t.name.startswith("gemini-"):
            t.join(10)
    assert (tmp_path / "audio" / f"{r['id']}.wav").exists() and (tmp_path / "audio" / f"{r['id']}.fseq").exists()
    assert c.get("/api/audio-needed", headers=h).json() == []          # nothing left for the phone
    script = scene.lines(r["id"], "Hello trees", scene.load_cast())
    assert len(voice.calls) == len(script)                              # first time: every line voiced live
    kept = list((tmp_path / "gemini-lines").glob("*.wav"))
    assert len(kept) == len(script) - 1                                 # fixed lines kept; the message isn't
    assert not list((tmp_path / "audio").glob("*.line*.wav"))           # pieces tidied away


def test_gemini_failure_hands_the_scene_to_the_phone(monkeypatch, tmp_path):
    monkeypatch.setattr("viewer_messages.intake.utcnow", lambda: SHOW)
    store = Store(":memory:")
    c = TestClient(create_app(cfg(db_path=str(tmp_path / "m.sqlite3")), store, FakeModerator(),
                              audio_dir=tmp_path / "audio", voice=FakeVoice(ok=False)))
    h = {"X-Shared-Secret": "s3cret"}
    r = c.post("/api/message", json={"source": "web", "sender": "a", "text": "Hello trees"}, headers=h).json()
    for t in threading.enumerate():
        if t.name.startswith("gemini-"):
            t.join(10)
    todo = c.get("/api/audio-needed", headers=h).json()
    assert todo and todo[0]["id"] == r["id"] and len(todo[0]["lines"]) >= 3   # the phone does the whole scene
    assert not (tmp_path / "audio" / f"{r['id']}.wav").exists()
