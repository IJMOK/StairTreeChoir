"""Mouth shapes for a spoken message, from its text and its WAV.

Rhubarb has no ARM build for the add-on, and we already know the words, so this is simpler:
1. the text becomes a sequence of mouth shapes, letter by letter (digraphs first: th, sh, ee, oo...),
   using the tree's phoneme set (CLAUDE.md §3: rest, MBP, etc, E, L, FV, AI, O, U, WQ);
2. the WAV's loudness, frame by frame, says when the voice is sounding and when it pauses;
3. the shapes are spread over the sounding frames in order, word by word, weighted (vowels hold
   longer than consonants); pauses close the mouth to rest.
On a seven-pixel mouth that reads as speech; exact phoneme timing would not show.
"""

from __future__ import annotations

import array
import re
import wave
from pathlib import Path

PHONEMES = ("rest", "MBP", "etc", "E", "L", "FV", "AI", "O", "U", "WQ")

# Longest match first. Vowel sounds hold longer (weight) than consonants.
RULES: list[tuple[str, str, float]] = [
    ("tion", "etc", 1.0), ("ough", "O", 1.2), ("augh", "O", 1.2),
    ("igh", "AI", 1.2), ("ee", "E", 1.2), ("ea", "E", 1.2), ("ie", "E", 1.0), ("ey", "E", 1.0),
    ("oo", "U", 1.2), ("ou", "WQ", 1.2), ("ow", "O", 1.2), ("oa", "O", 1.2), ("oi", "O", 1.2),
    ("oy", "O", 1.2), ("ew", "U", 1.2), ("ue", "U", 1.0), ("ai", "AI", 1.2), ("ay", "AI", 1.2),
    ("au", "O", 1.2), ("aw", "O", 1.2), ("er", "etc", 1.0), ("ir", "etc", 1.0), ("ur", "etc", 1.0),
    ("ar", "AI", 1.2), ("or", "O", 1.2),
    ("th", "L", 0.7), ("sh", "etc", 0.7), ("ch", "etc", 0.7), ("ph", "FV", 0.7), ("wh", "WQ", 0.7),
    ("qu", "WQ", 0.8), ("ck", "etc", 0.5), ("ng", "etc", 0.5), ("ll", "L", 0.6), ("mm", "MBP", 0.6),
    ("a", "AI", 1.0), ("e", "E", 0.9), ("i", "AI", 0.9), ("o", "O", 1.0), ("u", "U", 0.9), ("y", "E", 0.8),
    ("m", "MBP", 0.6), ("b", "MBP", 0.6), ("p", "MBP", 0.6), ("f", "FV", 0.6), ("v", "FV", 0.6),
    ("l", "L", 0.6), ("w", "WQ", 0.6), ("r", "WQ", 0.5),
    ("c", "etc", 0.5), ("d", "etc", 0.5), ("g", "etc", 0.5), ("h", "etc", 0.3), ("j", "etc", 0.5),
    ("k", "etc", 0.5), ("n", "etc", 0.5), ("s", "etc", 0.5), ("t", "etc", 0.5), ("x", "etc", 0.6),
    ("z", "etc", 0.5),
]
DIGITS = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six",
          "7": "seven", "8": "eight", "9": "nine"}


def word_shapes(word: str) -> list[tuple[str, float]]:
    """A word's mouth shapes with weights. A silent final e is dropped; repeats are merged."""
    w = re.sub(r"[^a-z]", "", word.lower())
    if len(w) > 3 and w.endswith("e") and w[-2] not in "aeiouy":
        w = w[:-1]
    out: list[tuple[str, float]] = []
    i = 0
    while i < len(w):
        for pat, shape, weight in RULES:
            if w.startswith(pat, i):
                if out and out[-1][0] == shape:
                    out[-1] = (shape, out[-1][1] + weight)
                else:
                    out.append((shape, weight))
                i += len(pat)
                break
        else:
            i += 1
    return out


def text_words(text: str) -> list[list[tuple[str, float]]]:
    text = re.sub(r"\d", lambda m: f" {DIGITS[m.group()]} ", text)
    return [s for s in (word_shapes(w) for w in re.findall(r"[A-Za-z']+", text)) if s]


def loudness(wav_path: Path, frame_ms: int) -> list[float]:
    """RMS of each frame, 0-1, from a 16-bit PCM WAV (mono or stereo)."""
    with wave.open(str(wav_path)) as w:
        if w.getsampwidth() != 2:
            raise ValueError("expected 16-bit PCM WAV")
        rate, chans = w.getframerate(), w.getnchannels()
        samples = array.array("h", w.readframes(w.getnframes()))
    if chans > 1:
        samples = samples[::chans]
    per = max(1, rate * frame_ms // 1000)
    out = []
    for start in range(0, len(samples), per):
        chunk = samples[start:start + per]
        out.append((sum(s * s for s in chunk) / len(chunk)) ** 0.5 / 32768 if chunk else 0.0)
    return out


def voiced_frames(levels: list[float]) -> list[bool]:
    """Which frames are speech: above a threshold set from the loudest part, with one-frame
    dropouts filled so syllables don't flicker shut."""
    if not levels:
        return []
    peak = sorted(levels)[int(len(levels) * 0.95)] or max(levels)
    threshold = max(peak * 0.12, 0.004)
    v = [lvl > threshold for lvl in levels]
    for i in range(1, len(v) - 1):
        if not v[i] and v[i - 1] and v[i + 1]:
            v[i] = True
    return v


def timeline(text: str, wav_path: Path, frame_ms: int = 50) -> list[str]:
    """One phoneme per frame for the whole WAV."""
    voiced = voiced_frames(loudness(wav_path, frame_ms))
    shapes = [s for word in text_words(text) for s in word]
    out = ["rest"] * len(voiced)
    speech = [i for i, v in enumerate(voiced) if v]
    if not shapes or not speech:
        return out
    total = sum(w for _, w in shapes)
    pos = 0.0
    for shape, weight in shapes:
        a = int(round(pos / total * len(speech)))
        pos += weight
        b = max(a + 1, int(round(pos / total * len(speech))))
        for k in speech[a:min(b, len(speech))]:
            out[k] = shape
    return out
