"""Frames for a message: every tree says it (Rob, 5 Dec 2026: all trees speak).

Same channel map as the show (CLAUDE.md §2): 6 slots x 92 RGB pixels = 1,656 channels, slot s from
(s-1)*276. Node groups and mouth shapes are CLAUDE.md §3 (tests check them against
data/tree-layout.json). Colours follow the rendered skits: red mouth, white eyes; the outline
breathes slowly in green so a message looks different from a song. Eyes blink now and then.
"""

from __future__ import annotations

import math
import random
import wave
from pathlib import Path

from . import fseq, lipsync

SLOTS = 6
NODES = 92
TREE_CH = NODES * 3
CHANNELS = SLOTS * TREE_CH
STEP_MS = 50                      # the show's frame time (every rendered .fseq is 50 ms)

OUTLINE = range(1, 60)
MOUTH_WIDE = range(60, 69)
MOUTH_SMALL = range(69, 74)
LIP = range(74, 81)
EYES = range(81, 93)

_LIP_INNER5 = range(75, 80)
_SMALL_MID3 = range(70, 73)
_LIP_MID3 = range(76, 79)
SHAPES: dict[str, tuple[int, ...]] = {
    "rest": tuple(LIP),
    "MBP": tuple(_LIP_INNER5),
    "etc": tuple(LIP) + tuple(MOUTH_SMALL),
    "E": tuple(LIP) + tuple(MOUTH_SMALL),
    "L": tuple(LIP) + tuple(MOUTH_SMALL),
    "FV": tuple(LIP) + tuple(_SMALL_MID3),
    "AI": tuple(LIP) + tuple(MOUTH_WIDE),
    "O": tuple(MOUTH_SMALL) + tuple(_LIP_INNER5),
    "U": tuple(_SMALL_MID3) + tuple(_LIP_MID3),
    "WQ": tuple(_SMALL_MID3) + tuple(_LIP_MID3),
}

MOUTH_RGB = (255, 0, 0)
EYE_RGB = (255, 255, 255)
OUTLINE_RGB = (0, 200, 40)
LEAD_IN_MS = 400                  # faces wake up before the voice starts...
LEAD_OUT_MS = 600                 # ...and settle after it ends
BLINK_FRAMES = 3


def _blinks(frames: int, rng: random.Random) -> set[int]:
    out, f = set(), rng.randint(20, 50)
    while f < frames:
        out.update(range(f, f + BLINK_FRAMES))
        f += rng.randint(50, 100)          # every 2.5-5 s
    return out


def frames_for(phonemes: list[str], seed: int = 0) -> list[bytes]:
    """Every tree mouths the same phonemes."""
    return frames_for_tracks([phonemes] * SLOTS, seed)


def frames_for_tracks(tracks: list[list[str]], seed: int = 0) -> list[bytes]:
    """One phoneme track per tree (all the same length), framed by the lead-in and lead-out."""
    lead_in, lead_out = LEAD_IN_MS // STEP_MS, LEAD_OUT_MS // STEP_MS
    seqs = [["rest"] * lead_in + list(t) + ["rest"] * lead_out for t in tracks]
    seqs += [["rest"] * len(seqs[0])] * (SLOTS - len(seqs))
    n = len(seqs[0])
    rng = random.Random(seed)
    blinks = {s: _blinks(n, rng) for s in range(SLOTS)}
    out = []
    for f in range(n):
        fade = min(1.0, f / lead_in, (n - 1 - f) / lead_out) if lead_in and lead_out else 1.0
        fade = max(0.0, fade)
        breathe = 0.75 + 0.25 * math.sin(2 * math.pi * f * STEP_MS / 3000)
        frame = bytearray(CHANNELS)
        for s in range(SLOTS):
            base = s * TREE_CH

            def put(node: int, rgb: tuple[int, int, int], k: float = 1.0) -> None:
                i = base + (node - 1) * 3
                frame[i:i + 3] = bytes(int(c * k * fade) for c in rgb)

            for node in OUTLINE:
                put(node, OUTLINE_RGB, breathe)
            if f not in blinks[s]:
                for node in EYES:
                    put(node, EYE_RGB)
            for node in SHAPES.get(seqs[s][f], SHAPES["rest"]):
                put(node, MOUTH_RGB)
        out.append(bytes(frame))
    return out


def render(text: str, wav_path: Path, out_path: Path, media_name: str = "", seed: int = 0) -> int:
    """Write the message's .fseq (every tree says it); returns its length in ms (lead-in + speech + lead-out).
    The WAV gets LEAD_IN_MS of silence added at the front, so the voice starts as the mouths do."""
    phonemes = lipsync.timeline(text, wav_path, STEP_MS)
    pad_start(wav_path, LEAD_IN_MS)
    return render_tracks([phonemes] * SLOTS, out_path, media_name, seed)


def render_tracks(tracks: list[list[str]], out_path: Path, media_name: str = "", seed: int = 0) -> int:
    """Write an .fseq from one mouth track per tree (its WAV must already start with LEAD_IN_MS of silence)."""
    frames = frames_for_tracks(tracks, seed)
    out_path.write_bytes(fseq.build(frames, CHANNELS, STEP_MS, media_name))
    return len(frames) * STEP_MS


def pad_start(wav_path: Path, ms: int) -> None:
    """Put `ms` of silence at the front of a WAV, in place."""
    with wave.open(str(wav_path)) as w:
        params, data = w.getparams(), w.readframes(w.getnframes())
    silence = bytes(params.nchannels * params.sampwidth * (params.framerate * ms // 1000))
    with wave.open(str(wav_path), "wb") as w:
        w.setparams(params)
        w.writeframes(silence + data)
