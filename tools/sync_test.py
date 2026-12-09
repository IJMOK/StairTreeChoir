"""Sync test: find how early the mouths should move to look in time on the real show.

    python -m tools.sync_test        # writes "Sync Test.fseq" and Audio/Skits/sync-test.wav to the show folder

Step 6 of the arranging rules (Rob, 9 Dec 2026: "the sync offset"). How early a mouth must open to
look in time depends on the rig, not the song: FPP's USB sound card buffers the audio (sound late),
DDP over Wi-Fi and WLED delay the pixels (light late), and the eye reads a mouth as in time when it
opens a little before the sound. So it is measured once on site, with this piece, not guessed.

The piece (FPP playlist "Sync Test", not scheduled: play it from FPP's Status page or Home
Assistant's playlist picker): a click every second, a higher click every fourth. On every click
each tree snaps its mouth open (AI) for 150 ms, but each tree opens a different number of frames
EARLY: in part 1 (green outlines) slot 1 (on the right) is 0 ms early, slot 2 50 ms, ... slot 6
250 ms; in part 2 (blue outlines) the order is reversed (slot 1 is 250 ms early), so a tree's place
in the line can't bias the answer. Watch from where the audience stands and say which tree looks
in time in each part: the two answers should agree (part 1 slot s and part 2 slot 7-s are the same
lead). That lead goes into data/sync.json and the mouth layers of every timing track move by it
(tools/xl_timing.py add).

The FSEQ is written directly (uncompressed FSEQ v2, header as FPP's src/fseq/FSEQFile.cpp
V2FSEQFile::writeHeader writes it: 32-byte header, no compression blocks or sparse ranges, an "mf"
variable header naming the audio, channel data at an offset rounded up to 4).
"""
from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path

from tools.arrange_song import FRAME_MS, SHOW_FOLDER
from tools.tree_layout import ROOT

NAME = "Sync Test"
MEDIA = "sync-test.wav"
AUDIO_DIR = "Audio/Skits"
SLOTS = 6
PIXELS = 92
CHANNELS = SLOTS * PIXELS * 3
RATE = 44100
LEADS_MS = [k * FRAME_MS for k in range(SLOTS)]   # slot 1 .. 6 in part 1; reversed in part 2
OPEN_MS = 150
PART_CLICKS = 32
PARTS = ((2000, "#00A000", LEADS_MS), (2000 + PART_CLICKS * 1000 + 3000, "#0040FF", LEADS_MS[::-1]))
LENGTH_MS = PARTS[1][0] + PART_CLICKS * 1000 + 2000
DIM = 0.35            # outline brightness, so the mouth is what you look at


def groups() -> dict[str, tuple[int, int]]:
    return {k: tuple(v) for k, v in json.loads((ROOT / "data" / "tree-layout.json").read_text(encoding="utf-8"))["groups"].items()}


def clicks() -> list[tuple[int, int]]:
    """(time ms, part index) of every click."""
    return [(start + k * 1000, p) for p, (start, _, _) in enumerate(PARTS) for k in range(PART_CLICKS)]


def frames() -> bytes:
    g = groups()
    n = LENGTH_MS // FRAME_MS
    out = bytearray(n * CHANNELS)
    rgb = lambda h, f=1.0: bytes(round(int(h[i:i + 2], 16) * f) for i in (1, 3, 5))
    white = b"\xff\xff\xff"

    def light(frame: int, slot: int, group: str, colour: bytes) -> None:
        a, b = g[group]
        base = frame * CHANNELS + (slot - 1) * PIXELS * 3
        for node in range(a, b + 1):
            out[base + (node - 1) * 3: base + node * 3] = colour

    opens = [(t, p) for t, p in clicks()]
    for f in range(n):
        t = f * FRAME_MS
        part = 0 if t < PARTS[1][0] - 1500 else 1
        outline = rgb(PARTS[part][1], DIM)
        for slot in range(1, SLOTS + 1):
            light(f, slot, "outline", outline)
            light(f, slot, "eye_left", white)
            light(f, slot, "eye_right", white)
            light(f, slot, "lip", white)
            lead = PARTS[part][2][slot - 1]
            if any(p == part and c - lead <= t < c - lead + OPEN_MS for c, p in opens):
                light(f, slot, "mouth_wide", white)
    return bytes(out)


def fseq(data: bytes, media: str) -> bytes:
    mf = media.encode() + b"\0"
    var = struct.pack("<H", 4 + len(mf)) + b"mf" + mf
    offset = (32 + len(var) + 3) // 4 * 4
    head = b"PSEQ" + struct.pack("<HBBHII", offset, 2, 2, 32, CHANNELS, len(data) // CHANNELS)
    head += bytes([FRAME_MS, 0, 0, 0, 0, 0]) + struct.pack("<Q", 0x5354_4320_5359_4e43)   # fixed id: deterministic
    return (head + var).ljust(offset, b"\0") + data


def audio() -> bytes:
    """16-bit mono: 30 ms clicks, 1.5 kHz, 3 kHz every fourth."""
    n = LENGTH_MS * RATE // 1000
    buf = [0] * n
    for k, (t, _) in enumerate(clicks()):
        freq = 3000 if k % 4 == 0 else 1500
        s0 = t * RATE // 1000
        for i in range(int(0.03 * RATE)):
            env = math.exp(-i / (0.006 * RATE))
            buf[s0 + i] = int(26000 * env * math.sin(2 * math.pi * freq * i / RATE))
    return struct.pack(f"<{n}h", *buf)


def main() -> None:
    seq = SHOW_FOLDER / f"{NAME}.fseq"
    seq.write_bytes(fseq(frames(), MEDIA))
    wav = SHOW_FOLDER / AUDIO_DIR / MEDIA
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(audio())
    print(f"wrote {seq} ({LENGTH_MS / 1000:.0f} s) and {wav}")
    for p, (start, colour, leads) in enumerate(PARTS, 1):
        print(f"part {p} from {start / 1000:.0f} s, outline {colour}: " +
              ", ".join(f"slot {s} {lead} ms early" for s, lead in enumerate(leads, 1)))


if __name__ == "__main__":
    main()
