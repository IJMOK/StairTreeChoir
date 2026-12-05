"""Decide what happens to an incoming message, and what to reply to the sender.

Order: show hours -> per-sender rate limit -> word filter -> duplicate -> queue full -> AI check.
Auto-approve (Rob, 5 Dec 2026) means a message that passes everything goes straight to
'approved'; if the AI can't answer, it's held ('pending') for Rob instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from zoneinfo import ZoneInfo

from .config import Config
from .moderation import Moderator
from .store import Store, sender_hash, since, utcnow
from .textfilter import check_text

# What the phone sends back to the sender. Kept short, friendly and vague about why.
REPLIES = {
    "approved": "Thank you! The trees will say your message soon 🎄",
    "pending": "Thank you! The elves are just checking your message 🎄",
    "outside_hours": "The trees take messages from 4pm to 9pm. Try again then! 🎄",
    "rate_limited": "One message every {gap} minutes please (and {daily} a day) 🎄",
    "too_long": "That's a bit long for the trees! Please keep it under {max_chars} characters.",
    "busy": "The trees have lots to say right now. Please try again in a little while.",
    "duplicate": "The trees have already had that one tonight!",
    "rejected": "Sorry, the trees can't say that one.",
}


@dataclass(frozen=True)
class Outcome:
    id: int | None      # None if not stored (outside hours, rate limited)
    status: str         # approved, pending, rejected
    reason: str
    reply: str
    speak: str          # the cleaned text for the phone to turn into speech (only when approved)


def in_show_hours(cfg: Config, now: datetime) -> bool:
    local = now.astimezone(ZoneInfo(cfg.timezone)).time()
    return time.fromisoformat(cfg.show_start) <= local < time.fromisoformat(cfg.show_end)


def _reply(cfg: Config, key: str) -> str:
    return REPLIES[key].format(gap=cfg.per_sender_gap_min, daily=cfg.per_sender_daily, max_chars=cfg.max_chars)


def handle(cfg: Config, store: Store, moderator: Moderator, *, source: str, sender: str, text: str,
           now: datetime | None = None) -> Outcome:
    now = now or utcnow()
    who = sender_hash(cfg.shared_secret, source, sender)

    if not in_show_hours(cfg, now):
        return Outcome(None, "rejected", "outside_hours", _reply(cfg, "outside_hours"), "")

    recent = store.sender_times(who, since(hours=24, now=now))
    gap = since(minutes=cfg.per_sender_gap_min, now=now)
    if len(recent) >= cfg.per_sender_daily or any(t >= gap for t in recent):
        return Outcome(None, "rejected", "rate_limited", _reply(cfg, "rate_limited"), "")

    def reject(reason: str, reply_key: str, cleaned: str, detail: str = "", by: str = "filter") -> Outcome:
        msg_id = store.add(source=source, sender_hash=who, raw=text, text=cleaned, status="rejected",
                           reason=f"{reason}: {detail}" if detail else reason, decided_by=by, when=now)
        return Outcome(msg_id, "rejected", reason, _reply(cfg, reply_key), "")

    result = check_text(text, cfg.max_chars)
    if not result.ok:
        key = "too_long" if result.reason == "too_long" else "rejected"
        return reject(result.reason, key, result.text, result.detail)
    if store.is_duplicate(result.text, since(hours=cfg.duplicate_hours, now=now)):
        return reject("duplicate", "duplicate", result.text)
    if store.count_status("approved") + store.count_status("pending") >= cfg.max_waiting:
        return reject("busy", "busy", result.text)

    if cfg.ai_moderation:
        verdict = moderator.check(result.text)
        if verdict.allowed is False:
            return reject("ai", "rejected", result.text, verdict.reason, by="ai")
        ai_note = verdict.reason
        held = verdict.allowed is None
    else:
        ai_note, held = "AI check off", False

    auto = store.get_setting("auto_approve", "1" if cfg.auto_approve else "0") == "1"
    status = "approved" if auto and not held else "pending"
    msg_id = store.add(source=source, sender_hash=who, raw=text, text=result.text, status=status,
                       reason=ai_note, decided_by="ai" if cfg.ai_moderation else "filter", when=now)
    return Outcome(msg_id, status, ai_note, _reply(cfg, status), result.text if status == "approved" else "")
