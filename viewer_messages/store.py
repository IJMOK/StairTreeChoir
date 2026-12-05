"""The message queue, in SQLite.

status: pending (held for Rob on the review page), approved (waiting to be spoken),
playing (handed to FPP), played, rejected. Senders are stored only as a keyed hash (sender_hash), never as a number.
"""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    received_at TEXT NOT NULL,          -- UTC ISO 8601
    source TEXT NOT NULL,               -- whatsapp, sms, web
    sender_hash TEXT NOT NULL,
    raw TEXT NOT NULL,                  -- as sent (review page only)
    text TEXT NOT NULL,                 -- cleaned: what the trees say
    status TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    decided_by TEXT NOT NULL DEFAULT '', -- filter, ai, rob
    played_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_sender ON messages(sender_hash, received_at);
CREATE INDEX IF NOT EXISTS ix_status ON messages(status, id);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

STATUSES = ("pending", "approved", "playing", "played", "rejected")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def sender_hash(secret: str, source: str, sender: str) -> str:
    key = (secret or "no-secret").encode()
    return hmac.new(key, f"{source}:{sender.strip().lower()}".encode(), hashlib.sha256).hexdigest()[:20]


class Store:
    def __init__(self, path: str | Path) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # settings that Rob can flip on the review page
    def get_setting(self, key: str, default: str) -> str:
        row = self.db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.db:
            self.db.execute("INSERT INTO settings(key, value) VALUES(?, ?) "
                            "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    def add(self, *, source: str, sender_hash: str, raw: str, text: str, status: str,
            reason: str = "", decided_by: str = "", when: datetime | None = None) -> int:
        assert status in STATUSES
        with self.db:
            cur = self.db.execute(
                "INSERT INTO messages(received_at, source, sender_hash, raw, text, status, reason, decided_by) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                ((when or utcnow()).isoformat(), source, sender_hash, raw, text, status, reason, decided_by))
        return int(cur.lastrowid)

    def set_status(self, msg_id: int, status: str, reason: str = "", decided_by: str = "rob") -> bool:
        assert status in STATUSES
        with self.db:
            played = utcnow().isoformat() if status == "played" else None
            cur = self.db.execute(
                "UPDATE messages SET status = ?, reason = ?, decided_by = ?, played_at = COALESCE(?, played_at) "
                "WHERE id = ?", (status, reason, decided_by, played, msg_id))
        return cur.rowcount == 1

    def get(self, msg_id: int) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM messages WHERE id = ?", (msg_id,)).fetchone()

    def recent(self, limit: int = 100) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    def next_approved(self) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM messages WHERE status = 'approved' ORDER BY id LIMIT 1").fetchone()

    def count_status(self, status: str) -> int:
        return self.db.execute("SELECT COUNT(*) FROM messages WHERE status = ?", (status,)).fetchone()[0]

    def sender_times(self, sender_hash: str, since: datetime) -> list[datetime]:
        """When this sender's accepted messages (anything not rejected) arrived since `since`."""
        rows = self.db.execute(
            "SELECT received_at FROM messages WHERE sender_hash = ? AND received_at >= ? AND status != 'rejected'",
            (sender_hash, since.isoformat())).fetchall()
        return [datetime.fromisoformat(r[0]) for r in rows]

    def is_duplicate(self, text: str, since: datetime) -> bool:
        row = self.db.execute(
            "SELECT 1 FROM messages WHERE lower(text) = lower(?) AND received_at >= ? AND status != 'rejected' LIMIT 1",
            (text, since.isoformat())).fetchone()
        return row is not None


def since(hours: float = 0, minutes: float = 0, now: datetime | None = None) -> datetime:
    return (now or utcnow()) - timedelta(hours=hours, minutes=minutes)
