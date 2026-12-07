"""Settings for the message service.

In the add-on, Home Assistant writes the add-on's options to /data/options.json; that's where the
shared secret and the Anthropic API key live (never in git). For local runs, point
VIEWER_MESSAGES_OPTIONS at a JSON file, or set the two secrets in the environment (.env).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, fields
from pathlib import Path

OPTIONS_FILE = Path("/data/options.json")


@dataclass
class Config:
    shared_secret: str = ""            # the phone sends it in the X-Shared-Secret header
    anthropic_api_key: str = ""        # AI moderation; empty = every message is held for Rob
    max_chars: int = 120               # Rob, 5 Dec 2026
    show_start: str = "16:00"          # messages are only taken in show hours (Rob: 4-9pm)
    show_end: str = "21:00"
    timezone: str = "Europe/London"
    auto_approve: bool = True          # Rob: auto-approve once every filter has passed
    ai_moderation: bool = True         # ask the AI (Gemini or Claude) as the last filter; if it can't answer, hold
    ai_model: str = "claude-opus-5-5"
    gemini_api_key: str = ""           # Rob, 6 Dec 2026: Gemini free tier; used instead of Claude when set
    gemini_model: str = "gemini-3.5-flash-lite"   # free tier, Google's pick for new projects (Dec 2026)
    gemini_voices: bool = True         # Rob, 7 Dec 2026: voice scenes with Gemini TTS when it can (voice_gemini.py)
    per_sender_gap_min: int = 10       # one message per sender per 10 minutes
    per_sender_daily: int = 3          # and at most 3 a day
    max_waiting: int = 20              # approved but not yet played; beyond this, "busy"
    duplicate_hours: int = 24          # the same text again within this is refused
    # Playback on FPP (playback.py). OFF until Rob has watched a test outside show night.
    notify_service: str = "notify.mobile_app_pixel_8a"   # Rob's phone only: a message is held for him
    fpp_enabled: bool = False
    fpp_host: str = "192.168.0.220"
    fpp_password: str = ""
    fpp_playlists: tuple[str, ...] = ("Show", "Waiting", "Village Special", "Saturday Special")
    fpp_never: tuple[str, ...] = ("Waiting Asleep",)   # checked first: these never take a message
    fpp_poll_s: float = 5.0
    inflight_timeout_s: float = 900.0  # a long song plus slack
    db_path: str = "/data/messages.sqlite3"
    admin_from: tuple[str, ...] = ("172.30.32.2",)  # HA ingress proxy; the review page is ingress-only

    @classmethod
    def load(cls) -> "Config":
        path = Path(os.environ.get("VIEWER_MESSAGES_OPTIONS", OPTIONS_FILE))
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        known = {f.name for f in fields(cls)}
        cfg = cls(**{k: v for k, v in data.items() if k in known})
        cfg.shared_secret = cfg.shared_secret or os.environ.get("VIEWER_MESSAGES_SECRET", "")
        cfg.anthropic_api_key = cfg.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        cfg.gemini_api_key = cfg.gemini_api_key or os.environ.get("GEMINI_API_KEY", "")
        for name in ("admin_from", "fpp_playlists", "fpp_never"):
            if isinstance(getattr(cfg, name), list):
                setattr(cfg, name, tuple(getattr(cfg, name)))
        return cfg
