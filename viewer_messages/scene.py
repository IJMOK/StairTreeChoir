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

GAP_MS = 400            # between lines (250 was too quick to follow outdoors, Rob 7 Dec 2026)
READ_SLOW = 0.9         # the message itself is read 10% slower than the character talks
MAX_SPEED = 1.05        # nobody speaks faster than this
ANNOUNCER = "Holly"
READERS = ("Ivy", "Noel", "Jingle", "Bramble", "Pip", "Holly")   # whose turn, by message id

# Plain words only (Rob, 7 Dec 2026): Kokoro mangles noises like "Hmm", "Oh", "Ooh", "Aww" and "Shh"
# into odd synthetic syllables, so no line uses them. tests check this.
ANNOUNCE = (
    "Places, everyone! We've got a message!",
    "Quiet please, everyone! A message has come in!",
    "Look, everyone, a message! Quiet please!",
    "Attention, choir! We have a message.",
)
IVY_ANNOUNCES = "A message! Holly, you read this one!"     # when it's Holly's turn to read
# Warm and general: they must suit any message that passed the filters, happy or sad.
REACT = {
    "Holly": ("Thank you! That's lovely.", "Wonderful. Thank you!"),
    "Ivy": ("That's so lovely!", "Thank you so much!"),
    "Noel": ("Bravo! Merry Christmas!", "Simply marvellous."),
    "Jingle": ("Hooray! Merry Christmas!", "I love messages!"),
    "Bramble": ("Is it morning? Lovely. Merry Christmas.", "I wasn't asleep. Lovely."),
    "Pip": ("Merry Christmas!", "Thank you!"),
}
NOISES = ("hmm", "oh", "ooh", "aww", "shh", "shush", "yay", "um", "uh", "ah")   # never in our own lines


@dataclass(frozen=True)
class Voice:
    character: str
    slot: int        # 1-6, the tree in the sequence
    sid: int         # Kokoro speaker number
    speed: float
    pitch: float     # semitones, applied by assemble()
    lang: str = "en-gb"   # pronunciation: en-gb or en-us (the American voices)
    gemini_voice: str = ""   # Gemini's prebuilt voice (voice_gemini.py); blank = Kokoro only
    gemini_style: str = ""   # how Gemini should sound: a description of the character


def load_cast(path: Path | None = None) -> dict[str, Voice]:
    src = path or next((p for p in VOICES if p.exists()), None)
    if src is None:
        raise FileNotFoundError("data/voices.json")
    chars = json.loads(src.read_text(encoding="utf-8"))["characters"]
    return {name: Voice(name, c["slot"], k["sid"], float(k.get("speed", 1.0)), float(k.get("pitch", 0)),
                        k.get("lang", "en-gb"), (c.get("gemini") or {}).get("voice", ""),
                        (c.get("gemini") or {}).get("style", ""))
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
    script = [(announcer, rng.choice(ANNOUNCE) if announcer == ANNOUNCER else IVY_ANNOUNCES),
              (reader, text)]
    script += [(c, rng.choice(REACT[c])) for c in reactors]
    out = []
    for n, (who, said) in enumerate(script):
        v = cast[who]
        speed = min(v.speed, MAX_SPEED) * (READ_SLOW if n == 1 else 1.0)   # line 1 is the message
        out.append({"n": n, "character": who, "slot": v.slot, "text": speakable(said), "sid": v.sid,
                    "speed": round(speed, 3), "lang": v.lang})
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


def _biquad(a, b0: float, b1: float, b2: float, a0: float, a1: float, a2: float) -> list[float]:
    """One RBJ biquad over the samples (floats out, so stages can follow without clipping)."""
    b0, b1, b2, a1, a2 = b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0
    out = [0.0] * len(a)
    x1 = x2 = y1 = y2 = 0.0
    for i, x in enumerate(a):
        y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, x, y1, y
        out[i] = y
    return out


def _to_pcm(f: list[float]) -> array.array:
    return array.array("h", (max(-32768, min(32767, int(y))) for y in f))


def _notch(a: array.array, rate: int, f0: float, q: float = 25.0) -> array.array:
    """Remove one steady tone (RBJ biquad notch), leaving the voice alone."""
    if f0 >= rate / 2:
        return a
    w0 = 2 * math.pi * f0 / rate
    alpha = math.sin(w0) / (2 * q)
    return _to_pcm(_biquad(a, 1, -2 * math.cos(w0), 1, 1 + alpha, -2 * math.cos(w0), 1 - alpha))


# --- making it carry outdoors (Rob, 7 Dec 2026: "difficult to pick up in front of the choir") ------
HIGHPASS_HZ = 120       # small outdoor speakers: the boom below this only muddies the words
PRESENCE_HZ, PRESENCE_DB = 3000, 4.0   # consonants: where speech intelligibility lives
TARGET_DBFS = -15.0     # average level while speaking: the show's own announcements measure -15 to -16
PEAK = 0.89             # -1 dBFS ceiling


def _for_outdoors(a: array.array, rate: int) -> array.array:
    """High-pass, presence lift, loudness to match the announcements, gentle peak limit."""
    if not a:
        return a
    w0 = 2 * math.pi * HIGHPASS_HZ / rate
    alpha = math.sin(w0) / (2 * 0.707)
    c = math.cos(w0)
    f = _biquad(a, (1 + c) / 2, -(1 + c), (1 + c) / 2, 1 + alpha, -2 * c, 1 - alpha)
    w0 = 2 * math.pi * PRESENCE_HZ / rate
    A = 10 ** (PRESENCE_DB / 40)
    alpha = math.sin(w0) / (2 * 1.0)
    c = math.cos(w0)
    f = _biquad(f, 1 + alpha * A, -2 * c, 1 - alpha * A, 1 + alpha / A, -2 * c, 1 - alpha / A)
    win = max(1, rate // 20)                        # loudness of the 50 ms windows that are speech
    levels = [sum(y * y for y in f[i:i + win]) / win for i in range(0, len(f) - win + 1, win)]
    speech = [m for m in levels if m > (32768 * 10 ** (-45 / 20)) ** 2]
    if not speech:
        return _to_pcm(f)
    rms = math.sqrt(sum(speech) / len(speech))
    gain = 32768 * 10 ** (TARGET_DBFS / 20) / rms
    ceiling, knee = 32767 * PEAK, 32767 * PEAK * 0.7
    out = array.array("h", bytes(2 * len(f)))
    for i, y in enumerate(f):
        y *= gain
        m = abs(y)
        if m > knee:                                # soft knee: peaks bend under the ceiling
            m = knee + (ceiling - knee) * math.tanh((m - knee) / (ceiling - knee))
            y = math.copysign(m, y)
        out[i] = int(y)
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
             lead_in_ms: int, frame_ms: int = 50, slots: int = 6, pitched: bool = True) -> list[list[str]]:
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
        semitones = cast[line["character"]].pitch if pitched else 0   # pitch is for Kokoro voices only
        pieces.append((line["slot"], _repitch(a, semitones), line["text"]))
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
    _write(out_wav, _for_outdoors(audio, rate), rate)
    tracks = [["rest"] * frames_total for _ in range(slots)]
    for slot, start, mouth in spans:
        tracks[slot - 1][start:start + len(mouth)] = mouth
    return tracks
