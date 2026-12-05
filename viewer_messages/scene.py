"""A viewer message as a little scene for the six characters (Rob, 5 Dec 2026):
Holly announces it, one character reads it (taking turns, message to message), one or two others react.

Every line is spoken on the message phone by Kokoro in that character's voice (data/voices.json,
"kokoro"). The phone sends one WAV per line; assemble() joins them (each character's pitch applied
here), and builds a mouth track per tree so only the speaker's mouth moves.

The scene is worked out from the message id and text alone, so the phone and the add-on always
agree on it without storing it.
"""

from __future__ import annotations

import array
import json
import math
import random
import re
import wave
from dataclasses import dataclass
from pathlib import Path

from . import lipsync

HERE = Path(__file__).resolve().parent
VOICES = (HERE.parent / "data" / "voices.json", HERE / "voices.json")   # repo, then the add-on's bundled copy

GAP_MS = 250            # between lines
ANNOUNCER = "Holly"
READERS = ("Ivy", "Noel", "Jingle", "Bramble", "Pip", "Holly")   # whose turn, by message id

ANNOUNCE = (
    "Places, everyone! We've got a message!",
    "Shush, everyone! A message has come in!",
    "Ooh, a message! Quiet please!",
    "Attention, choir! We have a message.",
)
# Warm and general: they must suit any message that passed the filters, happy or sad.
REACT = {
    "Holly": ("Thank you! That's lovely.", "Wonderful. Thank you!"),
    "Ivy": ("Aww, that's lovely!", "Aww, thank you!"),
    "Noel": ("Bravo! Merry Christmas!", "Simply marvellous."),
    "Jingle": ("Yay! Merry Christmas!", "Ooh, I love messages!"),
    "Bramble": ("Hmm? Oh. Lovely. Merry Christmas.", "I wasn't asleep. Lovely."),
    "Pip": ("Merry Christmas!", "Ooh, thank you!"),
}


@dataclass(frozen=True)
class Voice:
    character: str
    slot: int        # 1-6, the tree in the sequence
    sid: int         # Kokoro speaker number
    speed: float
    pitch: float     # semitones, applied by assemble()
    lang: str = "en-gb"   # pronunciation: en-gb or en-us (the American voices)


def load_cast(path: Path | None = None) -> dict[str, Voice]:
    src = path or next((p for p in VOICES if p.exists()), None)
    if src is None:
        raise FileNotFoundError("data/voices.json")
    chars = json.loads(src.read_text(encoding="utf-8"))["characters"]
    return {name: Voice(name, c["slot"], k["sid"], float(k.get("speed", 1.0)), float(k.get("pitch", 0)),
                        k.get("lang", "en-gb"))
            for name, c in chars.items() if (k := c.get("kokoro"))}


# Kokoro spells some interjections out ("Shh" -> "S H H"): say them as words instead.
SAY_AS = ((re.compile(r"\b[Ss][Hh]+\b"), "shush"), (re.compile(r"\b[Pp]s+t\b"), "psst"))


def speakable(text: str) -> str:
    for pattern, word in SAY_AS:
        text = pattern.sub(word, text)
    return text


def lines(msg_id: int, text: str, cast: dict[str, Voice]) -> list[dict]:
    """The scene: [{n, character, slot, text, sid, speed, lang}] in speaking order."""
    rng = random.Random(f"{msg_id}:{text}")
    reader = READERS[msg_id % len(READERS)]
    announcer = ANNOUNCER if reader != ANNOUNCER else "Ivy"
    others = [c for c in REACT if c not in (reader, announcer) and c in cast]
    reactors = rng.sample(others, k=min(len(others), rng.choice((1, 2))))
    script = [(announcer, rng.choice(ANNOUNCE) if announcer == ANNOUNCER else "Ooh, a message! Holly, you read it!"),
              (reader, text)]
    script += [(c, rng.choice(REACT[c])) for c in reactors]
    out = []
    for n, (who, said) in enumerate(script):
        v = cast[who]
        out.append({"n": n, "character": who, "slot": v.slot, "text": speakable(said), "sid": v.sid,
                    "speed": v.speed, "lang": v.lang})
    return out


# --- joining the phone's WAVs -------------------------------------------------------------------

def _read(path: Path) -> tuple[array.array, int]:
    with wave.open(str(path)) as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{path.name}: expected 16-bit mono")
        a = array.array("h")
        a.frombytes(w.readframes(w.getnframes()))
        return a, w.getframerate()


TONES_HZ = (4800, 9600)   # Kokoro int8's steady whine (rate / 5 and its double at 24 kHz), heard as a beep


def _notch(a: array.array, rate: int, f0: float, q: float = 25.0) -> array.array:
    """Remove one steady tone (RBJ biquad notch), leaving the voice alone."""
    if f0 >= rate / 2:
        return a
    w0 = 2 * math.pi * f0 / rate
    alpha = math.sin(w0) / (2 * q)
    a0 = 1 + alpha
    b0, b1, b2 = 1 / a0, -2 * math.cos(w0) / a0, 1 / a0
    a1, a2 = -2 * math.cos(w0) / a0, (1 - alpha) / a0
    out = array.array("h", bytes(2 * len(a)))
    x1 = x2 = y1 = y2 = 0.0
    for i, x in enumerate(a):
        y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, x, y1, y
        out[i] = max(-32768, min(32767, int(y)))
    return out


def _repitch(a: array.array, semitones: float) -> array.array:
    """Resample so it plays `semitones` higher (and correspondingly faster); 0 leaves it alone."""
    if not semitones:
        return a
    f = 2 ** (semitones / 12)
    n = int(len(a) / f)
    out = array.array("h", bytes(2 * n))
    for i in range(n):
        x = i * f
        j = int(x)
        k = min(j + 1, len(a) - 1)
        out[i] = int(a[j] + (a[k] - a[j]) * (x - j))
    return out


def _write(path: Path, a: array.array, rate: int) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(a.tobytes())


def assemble(script: list[dict], wavs: list[Path], out_wav: Path, cast: dict[str, Voice],
             lead_in_ms: int, frame_ms: int = 50, slots: int = 6) -> list[list[str]]:
    """Join the lines into out_wav (with lead_in_ms of silence first, to match the sequence's fade-in)
    and return each tree's mouth track (frames after the lead-in), speakers only."""
    rate = None
    pieces: list[tuple[int, array.array, str]] = []
    for line, path in zip(script, wavs):
        a, r = _read(path)
        if rate is None:
            rate = r
        elif r != rate:
            raise ValueError("lines have different sample rates")
        for hz in TONES_HZ:
            a = _notch(a, rate, hz)
        pieces.append((line["slot"], _repitch(a, cast[line["character"]].pitch), line["text"]))
    per_frame = rate * frame_ms // 1000
    gap = array.array("h", bytes(2 * (rate * GAP_MS // 1000 // per_frame) * per_frame))
    audio = array.array("h", bytes(2 * (rate * lead_in_ms // 1000)))
    frames_total = 0
    spans = []
    for i, (slot, a, said) in enumerate(pieces):
        nf = math.ceil(len(a) / per_frame)
        a.extend(bytes(2 * (nf * per_frame - len(a))))       # whole frames, so everything stays in step
        tmp = out_wav.with_suffix(f".part{i}.wav")
        _write(tmp, a, rate)
        mouth = lipsync.timeline(said, tmp, frame_ms)[:nf]
        tmp.unlink()
        mouth += ["rest"] * (nf - len(mouth))
        spans.append((slot, frames_total, mouth))
        audio.extend(a)
        frames_total += nf
        if i < len(pieces) - 1:
            audio.extend(gap)
            frames_total += len(gap) // per_frame
    _write(out_wav, audio, rate)
    tracks = [["rest"] * frames_total for _ in range(slots)]
    for slot, start, mouth in spans:
        tracks[slot - 1][start:start + len(mouth)] = mouth
    return tracks
