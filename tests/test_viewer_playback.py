"""Viewer messages, playback side: lip-sync, faces, the FSEQ writer and the FPP worker (fake FPP)."""

from __future__ import annotations

import array
import json
import math
import wave
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tools.check_render import read_fseq
from tools.tree_layout import LAYOUT_FILE
from viewer_messages import fseq, lipsync, render
from viewer_messages.config import Config
from viewer_messages.fpp import INSERT_COMMAND, message_playlist
from viewer_messages.playback import Player, allowed, names
from viewer_messages.store import Store

SHOW = datetime(2026, 12, 12, 17, 0, tzinfo=timezone.utc)


def make_wav(path: Path, pattern: list[tuple[float, bool]], rate: int = 24000) -> Path:
    """Tone bursts (True) and silences (False), seconds each; like TTS output at 24 kHz."""
    samples = array.array("h")
    for secs, loud in pattern:
        for i in range(int(secs * rate)):
            samples.append(int(9000 * math.sin(2 * math.pi * 180 * i / rate)) if loud else 0)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return path


# --- groups and shapes match the tree ---------------------------------------------------------

def test_node_groups_match_the_layout():
    layout = json.loads(LAYOUT_FILE.read_text(encoding="utf-8"))
    groups = layout.get("groups") or {}
    if not groups:
        pytest.skip("layout has no named groups")
    want = {"outline": render.OUTLINE, "mouth_wide": render.MOUTH_WIDE, "mouth_small": render.MOUTH_SMALL,
            "lip": render.LIP}
    for name, rng in want.items():
        g = groups[name]
        nodes = list(range(g[0], g[1] + 1)) if isinstance(g, list) and len(g) == 2 else list(g)
        assert nodes == list(rng), name


def test_every_shape_keeps_a_top_lip_and_stays_in_the_mouth():
    mouth = set(render.MOUTH_WIDE) | set(render.MOUTH_SMALL) | set(render.LIP)
    for ph in lipsync.PHONEMES:
        nodes = set(render.SHAPES[ph])
        assert nodes <= mouth, ph
        assert nodes & set(render.LIP), f"{ph} has no top lip"   # Rob, 24 Oct 2026


# --- lip-sync ------------------------------------------------------------------------------

def test_word_shapes():
    assert [s for s, _ in lipsync.word_shapes("Merry")] == ["MBP", "etc", "WQ", "E"]   # "er" is one sound
    assert [s for s, _ in lipsync.word_shapes("moon")] == ["MBP", "U", "etc"]
    assert [s for s, _ in lipsync.word_shapes("five")] == ["FV", "AI", "FV"]       # silent e dropped
    assert lipsync.text_words("Hi 2 you!")[1] == lipsync.word_shapes("two")


def test_timeline_follows_the_voice(tmp_path):
    wav = make_wav(tmp_path / "m.wav", [(0.5, False), (1.0, True), (0.5, False), (1.0, True), (0.5, False)])
    tl = lipsync.timeline("Merry Christmas everyone", wav)
    assert len(tl) == 70                                   # 3.5 s at 50 ms
    assert set(tl[:9]) == {"rest"} and set(tl[-9:]) == {"rest"}
    assert set(tl[31:39]) == {"rest"}                      # the pause in the middle
    assert len(set(tl[10:30])) > 3                         # the mouth moves while it sounds


def test_silent_wav_keeps_the_mouth_shut(tmp_path):
    wav = make_wav(tmp_path / "s.wav", [(1.0, False)])
    assert set(lipsync.timeline("Hello", wav)) == {"rest"}


# --- FSEQ ----------------------------------------------------------------------------------

def test_fseq_round_trips_through_the_show_reader(tmp_path):
    frames = [bytes([i % 256]) * render.CHANNELS for i in range(7)]
    p = tmp_path / "x.fseq"
    p.write_bytes(fseq.build(frames, render.CHANNELS, 50, "viewer-message-1.wav"))
    raw, ch, n, step = read_fseq(p)
    assert (ch, n, step) == (render.CHANNELS, 7, 50)
    assert raw == b"".join(frames)
    b = p.read_bytes()
    assert b[:4] == b"PSEQ" and b[7] == 2 and int.from_bytes(b[4:6], "little") % 4 == 0
    assert b"mf" in b[32:int.from_bytes(b[4:6], "little")] and b"viewer-message-1.wav" in b


def test_fseq_rejects_wrong_frame_sizes():
    with pytest.raises(ValueError):
        fseq.build([b"\0" * 5], 6, 50)


def test_render_writes_all_six_trees(tmp_path):
    wav = make_wav(tmp_path / "m.wav", [(0.3, False), (1.2, True), (0.3, False)])
    out = tmp_path / "m.fseq"
    ms = render.render("Happy Christmas", wav, out, "m.wav")
    raw, ch, n, step = read_fseq(out)
    assert ms == n * step and ch == 1656 and step == 50
    mid = n // 2 * ch
    for slot in range(6):
        base = mid + slot * 276
        assert raw[base:base + 3] != b"\0\0\0"                       # outline lit
        lip = base + (74 - 1) * 3
        assert raw[lip:lip + 3] == bytes(render.MOUTH_RGB) or raw[lip + 3:lip + 6] == bytes(render.MOUTH_RGB)
    assert raw[:ch] == bytes(ch)                                      # fades up from dark


# --- the FPP worker ------------------------------------------------------------------------

class FakeFPP:
    def __init__(self) -> None:
        self.state = {"status_name": "playing", "current_playlist": {"playlist": "Show A"}, "current_sequence": "Jingle Bells.fseq"}
        self.calls: list[tuple] = []

    def status(self) -> dict:
        return self.state

    def upload(self, folder, name, data):
        self.calls.append(("upload", folder, name, len(data)))

    def save_playlist(self, name, playlist):
        self.calls.append(("playlist", name, playlist["mainPlaylist"][0]["sequenceName"]))

    def insert_after_current(self, playlist):
        self.calls.append(("insert", playlist))
        return "Playlist Inserted"

    def delete_file(self, folder, name):
        self.calls.append(("delete", folder, name))

    def delete_playlist(self, name):
        self.calls.append(("delete_playlist", name))


@pytest.fixture
def player(tmp_path, monkeypatch):
    monkeypatch.setattr("viewer_messages.playback.utcnow", lambda: SHOW)
    store = Store(":memory:")
    cfg = Config(db_path=":memory:", fpp_enabled=True, inflight_timeout_s=600)
    p = Player(cfg, store, FakeFPP(), tmp_path)
    return p


def add_ready(p: Player, text: str = "Hello trees") -> int:
    msg_id = p.store.add(source="web", sender_hash="x", raw=text, text=text, status="approved", when=SHOW)
    (p.audio_dir / f"{msg_id}.wav").write_bytes(b"RIFF....WAVE")
    (p.audio_dir / f"{msg_id}.fseq").write_bytes(b"PSEQ")
    return msg_id


def test_allowed_playlists():
    cfg = Config()
    assert allowed(cfg, "Show A") and allowed(cfg, "Show B Christmas Eve") and allowed(cfg, "Waiting")
    for name in ("Waiting Asleep", "Announce 17", "Goodnight", "Night", "Morning", "Countdown", ""):
        assert not allowed(cfg, name), name


def test_full_cycle(player):
    msg_id = add_ready(player)
    playlist, seq, media = names(msg_id)
    assert player.tick(0).startswith("inserted")
    kinds = [c[0] for c in player.fpp.calls]
    assert kinds == ["upload", "upload", "playlist", "insert"] and ("insert", playlist) in player.fpp.calls
    assert player.store.get(msg_id)["status"] == "playing"
    assert "queued" in player.tick(10)                       # the song is still going
    player.fpp.state = {"status_name": "playing", "current_playlist": {"playlist": playlist}, "current_sequence": seq}
    assert "playing" in player.tick(20)
    player.fpp.state = {"status_name": "playing", "current_playlist": {"playlist": "Show A"}, "current_sequence": "Silent Night.fseq"}
    assert player.tick(30) == f"message {msg_id} played"
    assert player.store.get(msg_id)["status"] == "played"
    assert ("delete", "Sequences", seq) in player.fpp.calls and ("delete", "Music", media) in player.fpp.calls
    assert ("delete_playlist", playlist) in player.fpp.calls


def test_one_at_a_time(player):
    first, second = add_ready(player, "one"), add_ready(player, "two")
    player.tick(0)
    player.tick(5)
    inserts = [c for c in player.fpp.calls if c[0] == "insert"]
    assert inserts == [("insert", names(first)[0])]           # the second waits its turn
    assert player.store.get(second)["status"] == "approved"


def test_never_starts_the_show_or_interrupts_other_playlists(player):
    add_ready(player)
    for state in ({"status_name": "idle", "current_playlist": {"playlist": ""}},
                  {"status_name": "playing", "current_playlist": {"playlist": "Announce 17"}},
                  {"status_name": "playing", "current_playlist": {"playlist": "Night"}},
                  {"status_name": "paused", "current_playlist": {"playlist": "Show A"}}):
        player.fpp.state = state
        assert player.tick(0).startswith("waiting"), state
    assert player.fpp.calls == []


def test_outside_show_hours_does_nothing(player, monkeypatch):
    monkeypatch.setattr("viewer_messages.playback.utcnow", lambda: datetime(2026, 12, 12, 22, 0, tzinfo=timezone.utc))
    add_ready(player)
    assert player.tick(0) == "outside show hours" and player.fpp.calls == []


def test_unrendered_messages_wait(player):
    msg_id = player.store.add(source="web", sender_hash="x", raw="hi", text="hi", status="approved", when=SHOW)
    assert player.tick(0) == "nothing ready"
    assert player.store.get(msg_id)["status"] == "approved"


def test_timeout_holds_for_rob(player):
    msg_id = add_ready(player)
    player.tick(0)
    assert "timed out" in player.tick(601)
    row = player.store.get(msg_id)
    assert row["status"] == "pending" and "didn't play" in row["reason"]
    assert player.inflight is None


def test_message_playlist_shape():
    pl = message_playlist("Viewer message 3", "viewer-message-3.fseq", "viewer-message-3.wav")
    item = pl["mainPlaylist"][0]
    assert item["type"] == "both" and item["sequenceName"].endswith(".fseq") and item["mediaName"].endswith(".wav")
    assert pl["repeat"] == 0 and INSERT_COMMAND == "Insert Playlist After Current"
