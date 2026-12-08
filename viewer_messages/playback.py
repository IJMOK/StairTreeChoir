"""Hands approved, rendered messages to FPP, one at a time, between songs.

Rules (Rob, 5 Dec 2026: show hours only, max one between songs; never disturb the show):
- off unless the add-on option fpp_enabled is on;
- only in show hours, and only while FPP is already playing one of the allowed playlists
  (the shows and Waiting loops: never announcements, Goodnight, Night, Morning, Countdown);
  it never starts the show from idle;
- one message in flight: upload its WAV + .fseq + a one-item playlist, "Insert Playlist After
  Current", then wait until FPP has played it before the next (FPP holds only one inserted playlist);
- played messages' files and playlists are deleted from FPP afterwards;
- if a message hasn't played within inflight_timeout_s it's held on the review page for Rob.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config
from .fpp import FPP, message_playlist
from .intake import in_show_hours
from .store import Store, utcnow

log = logging.getLogger(__name__)


def names(msg_id: int) -> tuple[str, str, str]:
    """(playlist, sequence file, media file) on FPP for a message."""
    return f"Viewer message {msg_id}", f"viewer-message-{msg_id}.fseq", f"viewer-message-{msg_id}.wav"


def allowed(cfg: Config, playlist: str) -> bool:
    if any(playlist.startswith(x) for x in cfg.fpp_never):
        return False
    return any(playlist.startswith(x) for x in cfg.fpp_playlists)


@dataclass
class Inflight:
    msg_id: int
    since: float
    seen: bool = False


@dataclass
class Player:
    cfg: Config
    store: Store
    fpp: FPP
    audio_dir: Path
    inflight: Inflight | None = None
    _stop: threading.Event = field(default_factory=threading.Event)

    def ready_files(self, msg_id: int) -> tuple[Path, Path] | None:
        wav, seq = self.audio_dir / f"{msg_id}.wav", self.audio_dir / f"{msg_id}.fseq"
        return (wav, seq) if wav.exists() and seq.exists() else None

    def next_ready(self):
        for row in self.store.db.execute("SELECT * FROM messages WHERE status = 'approved' ORDER BY id"):
            if self.ready_files(row["id"]):
                return row
        return None

    def tick(self, now: float | None = None) -> str:
        """One step; returns what it did (for the log and tests)."""
        now = time.time() if now is None else now
        if self.inflight:
            return self._watch(now)
        if not in_show_hours(self.cfg, utcnow()):
            return "outside show hours"
        row = self.next_ready()
        if row is None:
            return "nothing ready"
        status = self.fpp.status()
        playing = status.get("status_name") == "playing"
        current = (status.get("current_playlist") or {}).get("playlist", "")
        if not playing or not allowed(self.cfg, current):
            return f"waiting: FPP is {status.get('status_name')} {current!r}"
        self._send(row["id"])
        self.inflight = Inflight(row["id"], now)
        return f"inserted message {row['id']} after the current item of {current!r}"

    def _send(self, msg_id: int) -> None:
        wav, seq = self.ready_files(msg_id)
        playlist, seq_name, media_name = names(msg_id)
        self.fpp.upload("Music", media_name, wav.read_bytes())
        self.fpp.upload("Sequences", seq_name, seq.read_bytes())
        self.fpp.save_playlist(playlist, message_playlist(playlist, seq_name, media_name))
        self.fpp.insert_after_current(playlist)
        self.store.set_status(msg_id, "playing", "sent to FPP", "player")

    def _watch(self, now: float) -> str:
        fl = self.inflight
        playlist, seq_name, _ = names(fl.msg_id)
        status = self.fpp.status()
        ours = ((status.get("current_playlist") or {}).get("playlist") == playlist
                or status.get("current_sequence") == seq_name)
        if ours:
            fl.seen = True
            return f"message {fl.msg_id} playing"
        if fl.seen:
            self.store.set_status(fl.msg_id, "played", "", "player")
            self._cleanup(fl.msg_id)
            self.inflight = None
            return f"message {fl.msg_id} played"
        if now - fl.since > self.cfg.inflight_timeout_s:
            self.store.set_status(fl.msg_id, "pending", "didn't play: check FPP, then approve again", "player")
            self._cleanup(fl.msg_id)
            self.inflight = None
            return f"message {fl.msg_id} timed out"
        return f"message {fl.msg_id} queued after the current item"

    def _cleanup(self, msg_id: int) -> None:
        playlist, seq_name, media_name = names(msg_id)
        for call in (lambda: self.fpp.delete_playlist(playlist),
                     lambda: self.fpp.delete_file("Sequences", seq_name),
                     lambda: self.fpp.delete_file("Music", media_name)):
            try:
                call()
            except Exception as e:  # tidying up must never stop playback
                log.warning("cleanup of message %s: %s", msg_id, e)

    def run(self) -> None:
        last = ""
        while not self._stop.is_set():
            try:
                did = self.tick()
            except Exception as e:
                did = f"FPP error: {e.__class__.__name__}"
            if did != last:
                log.info("player: %s", did)
                last = did
            self._stop.wait(self.cfg.fpp_poll_s)

    def start(self) -> threading.Thread:
        t = threading.Thread(target=self.run, name="fpp-player", daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        self._stop.set()
