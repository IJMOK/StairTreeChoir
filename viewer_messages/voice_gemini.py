"""The characters' voices from Google Gemini's speech generation (Rob, 7 Dec 2026: "Gemini sounds way
better" than Kokoro, which is flat, with no natural rise and fall).

Free tier, so it's rationed: each TTS model allows only 10 requests a day (they reset at midnight
Pacific, 08:00 in the UK). So:
- the viewer's own words are voiced live, trying each model in turn (MODELS: two models, two quotas);
- the fixed lines (announcements, reactions) come from a library of WAVs, voiced once and kept:
  data/gemini-lines/ in the repo (made on the PC by tools/gemini_lines.py, bundled into the add-on),
  then /data/gemini-lines/ on the Pi, which fills itself whenever a missing line has to be voiced live;
- anything that fails (quota, no internet, a refusal) raises VoiceUnavailable, and the add-on lets the
  phone voice the whole scene in Kokoro instead, so a scene never mixes the two.

Interactions API (aistudio.google.com/docs/speech-generation, read 7 Dec 2026): POST /v1beta/interactions,
a user_input text with a speech_metadata "style" annotation, response_format audio, one prebuilt voice;
the answer is a RIFF WAV, 24 kHz 16-bit mono, base64 in steps[].content[].data.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

log = logging.getLogger(__name__)

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
API_REVISION = "2026-05-20"
MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")   # each has its own 10-a-day free quota
HERE = Path(__file__).resolve().parent
LIBRARIES = (HERE.parent / "data" / "gemini-lines", HERE / "gemini-lines")   # repo, then the add-on's copy


class VoiceUnavailable(Exception):
    pass


def line_file(character: str, text: str) -> str:
    """The library file name for a fixed line: changes whenever the words (or the speaker) do."""
    digest = hashlib.sha1(f"{character}|{text}".encode()).hexdigest()[:12]
    return f"{character.lower()}-{digest}.wav"


def find_line(character: str, text: str, extra: Path | None = None) -> Path | None:
    name = line_file(character, text)
    for d in (*LIBRARIES, *((extra,) if extra else ())):
        p = d / name
        if p.exists():
            return p
    return None


def _retry_after(message: str) -> float:
    """Seconds from Google's "Please retry in 17h47m38s"; an hour if it doesn't say."""
    m = re.search(r"retry in ((?:\d+h)?(?:\d+m)?(?:[\d.]+s)?)", message)
    if not m or not m.group(1):
        return 3600.0
    total = 0.0
    for value, unit in re.findall(r"([\d.]+)([hms])", m.group(1)):
        total += float(value) * {"h": 3600, "m": 60, "s": 1}[unit]
    return total or 3600.0


class GeminiVoice:
    def __init__(self, api_key: str, models: tuple[str, ...] = MODELS, timeout: float = 30.0) -> None:
        self.api_key, self.models, self.timeout = api_key, models, timeout
        self.resting: dict[str, float] = {}     # model -> time its quota comes back

    def available(self, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        return bool(self.api_key) and any(self.resting.get(m, 0) <= now for m in self.models)

    def speak(self, text: str, voice: str, style: str) -> bytes:
        """A WAV of `text` in `voice`, or VoiceUnavailable."""
        if not self.api_key:
            raise VoiceUnavailable("no key")
        last = "every model is resting"
        for model in self.models:
            if self.resting.get(model, 0) > time.time():
                continue
            try:
                return self._call(model, text, voice, style)
            except urllib.error.HTTPError as e:
                try:
                    detail = json.loads(e.read()).get("error", {}).get("message", "")
                except (ValueError, AttributeError):
                    detail = ""
                if e.code == 429:
                    wait = _retry_after(detail)
                    self.resting[model] = time.time() + wait
                    log.warning("Gemini voice %s: free quota used up, back in %.0f min", model, wait / 60)
                    last = "quota"
                    continue
                log.warning("Gemini voice %s: HTTP %s %s", model, e.code, detail[:200])
                last = f"HTTP {e.code}"
            except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, StopIteration) as e:
                log.warning("Gemini voice %s: %s", model, e.__class__.__name__)
                last = e.__class__.__name__
        raise VoiceUnavailable(last)

    def _call(self, model: str, text: str, voice: str, style: str) -> bytes:
        content = {"type": "text", "text": text}
        if style:
            content["annotations"] = [{"type": "speech_metadata", "style": style}]
        body = {"model": model, "input": [{"type": "user_input", "content": [content]}],
                "response_format": {"type": "audio"},
                "generation_config": {"speech_config": [{"voice": voice}]}}
        req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                     headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json",
                                              "Api-Revision": API_REVISION})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            data = json.loads(r.read())
        item = next(c for s in data.get("steps", []) for c in s.get("content", []) if c.get("type") == "audio")
        wav = base64.b64decode(item["data"])
        if wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
            raise ValueError("not a WAV")
        return wav
