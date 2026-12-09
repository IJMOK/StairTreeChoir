"""A song's structure from its lyric timing: choruses, verses, the tag, instrumental breaks.

    python -m tools.structure data/songs/dominick.json        # print it, line by line

Step 2 of the arranging rules (Rob, 9 Dec 2026): rules like "call and response in the first chorus,
everyone in the later ones" need to know which lines are a chorus and which time round it is.

- chorus: a block of 3+ consecutive lines whose words come back later as a block (the longest such
  blocks first; occurrence 1, 2, 3 ... in order). Not a block of one line repeated (that is a tag or
  refrain), nor one of backing lines only (a refrain inside the verse, Drummer Boy's drums). A verse sung twice with the same words counts too:
  for arranging, "the same words again" is what matters.
- verse: the lines between choruses, split where the singing stops for BREAK_S or more.
- tag: lines after the last chorus that repeat one short line, or the last block when nothing follows
  it but the end ("Me and my drum" x5, the hee-haws at the end of Dominick).
- breaks: gaps of BREAK_S or more with no singing (instrumentals), as (after line, start, end).
Backing lines (tools/backing.py) are part of whichever block they sit in.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from tools.arrange_song import SHOW_FOLDER
from tools.backing import is_backing_text
from tools.tree_layout import ROOT

BREAK_S = 6.0      # Drummer Boy pauses 4.4 s inside a verse; the instrumentals here are 7 s or more
MIN_BLOCK = 3


def key(text: str) -> str:
    return " ".join(re.sub(r"[^a-z' ]", " ", text.lower()).split())


def analyse(segments: list[dict]) -> dict:
    keys = [key(s["text"]) for s in segments]
    n = len(keys)
    label: list[dict | None] = [None] * n
    # repeated blocks, longest first
    blocks = []
    for i in range(n):
        for j in range(i + 1, n):
            k = 0
            while j + k < n and i + k < j and keys[i + k] == keys[j + k]:
                k += 1
            if k >= MIN_BLOCK:
                blocks.append((k, i, j))
    blocks.sort(key=lambda b: (-b[0], b[1]))
    chorus_id = 0
    for k, i, j in blocks:
        if any(label[x] for x in range(i, i + k)) or any(label[x] for x in range(j, j + k)):
            continue
        if len(set(keys[i:i + k])) == 1:        # one line over and over: a tag or a refrain, not a chorus
            continue
        if all(is_backing_text(segments[x]["text"]) for x in range(i, i + k)):
            continue                            # backing only ("pa rum ... rum pum pum pum"): part of the verse
        # every occurrence of this block (not already taken)
        starts = [s for s in range(n - k + 1) if keys[s:s + k] == keys[i:i + k]
                  and not any(label[x] for x in range(s, s + k))]
        taken, last = [], -k
        for s in starts:
            if s >= last + k:
                taken.append(s)
                last = s
        if len(taken) < 2:
            continue
        chorus_id += 1
        for occ, s in enumerate(taken, 1):
            for x in range(s, s + k):
                label[x] = {"kind": "chorus", "block": chorus_id, "occurrence": occ, "first_line": s + 1}
    # tag: after the last chorus, lines that repeat one short line (or the final stretch)
    last_chorus = max((x for x in range(n) if label[x]), default=-1)
    tail = [x for x in range(last_chorus + 1, n)]
    if tail and len({keys[x] for x in tail}) <= max(2, len(tail) // 2):
        for x in tail:
            label[x] = {"kind": "tag", "block": 0, "occurrence": 1, "first_line": tail[0] + 1}
    # verses: the rest, split at choruses and long gaps
    verse = 0
    for x in range(n):
        if label[x]:
            continue
        new = x == 0 or label[x - 1] is not None and label[x - 1]["kind"] != "verse" or \
            segments[x]["start_time"] - segments[x - 1]["end_time"] >= BREAK_S
        if new:
            verse += 1
            first = x + 1
        label[x] = {"kind": "verse", "block": verse, "occurrence": verse, "first_line": first}
    breaks = [(x, segments[x - 1]["end_time"], segments[x]["start_time"]) for x in range(1, n)
              if segments[x]["start_time"] - segments[x - 1]["end_time"] >= BREAK_S]
    return {"lines": label, "breaks": breaks}


def sections(result: dict) -> list[tuple[int, int, dict]]:
    """Runs of lines in the same block occurrence: (first line, last line, label)."""
    out = []
    for i, lab in enumerate(result["lines"], 1):
        if out and out[-1][2]["kind"] == lab["kind"] and out[-1][2]["block"] == lab["block"] \
                and out[-1][2]["occurrence"] == lab["occurrence"] and out[-1][1] == i - 1:
            out[-1] = (out[-1][0], i, lab)
        else:
            out.append((i, i, lab))
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("arrangement", type=Path)
    a = ap.parse_args(argv)
    arr = json.loads((ROOT / a.arrangement).read_text(encoding="utf-8"))
    segs = json.loads((SHOW_FOLDER / arr["lyrics_timing"]).read_text(encoding="utf-8"))["segments"]
    res = analyse(segs)
    brk = {x + 1: (s, e) for x, s, e in res["breaks"]}
    for a0, b0, lab in sections(res):
        if a0 in brk:
            s, e = brk[a0]
            print(f"            ~ break {s:6.1f}-{e:6.1f}s ({e - s:.1f}s)")
        name = {"chorus": f"chorus {chr(64 + lab['block'])} #{lab['occurrence']}",
                "verse": f"verse {lab['block']}", "tag": "tag"}[lab["kind"]]
        print(f"lines {a0:3}-{b0:3}  {segs[a0 - 1]['start_time']:6.1f}s  {name:14} {segs[a0 - 1]['text'][:40]}")


if __name__ == "__main__":
    main()
