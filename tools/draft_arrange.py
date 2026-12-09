"""Draft who sings each line from the song's structure and Rob's arranging rules, and score it.

    python -m tools.draft_arrange data/songs/dominick.json            # draft vs the arrangement, line by line
    python -m tools.draft_arrange data/songs/dominick.json --write    # write the draft into the arrangement

Step 3 of the arranging rules (Rob, 9 Dec 2026). Rules so far, from Rob's Dominick review:
  R1 backing answers the lead: a backing line between lead lines goes to every tree not on the lead
     (tools/backing.py); a run of backing lines that ends a block with no lead after it (the la-las)
     is everyone.
  R2 first chorus = call and response: its lead lines on LEAD_GROUP, backing on the rest (R1);
     later choruses: everyone, backing included.
  R3 verses hand on by sentence and build: one group holds a whole sentence (lines up to a full stop,
     question mark or exclamation, at most 4 lines), then the next takes over, building from pairs
     (VERSE_GROUPS, rotating) to trios (TRIOS, alternating) to everyone on the last sentence (verse_size).
  R4 tag: a line before a run of repeats is a solo (SOLO_TREE: Bramble shouts "Buon Natale"), and the
     repeats pass from tree to tree, 1 to 6.
The score compares the draft with the arrangement (for Dominick, every line is Rob's): exact
matches, and the average overlap of the tree sets (Jaccard), so a near miss counts for something.
Where the draft disagrees with Rob, a rule is missing or wrong.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from tools.arrange_song import SHOW_FOLDER, TREES
from tools.backing import group_name, is_backing_text
from tools.structure import analyse
from tools.tree_layout import ROOT

LEAD_GROUP = [1, 2, 5, 6]
TRIOS = [[1, 2, 3], [4, 5, 6]]
VERSE_GROUPS = [[1, 2], [5, 6], [3, 4]]
BUILD_GROUP = [1, 2, 3, 4, 5, 6]
SOLO_TREE = 5
ALL = list(TREES)


def verse_size(k: int, n: int) -> int:
    """How many trees sing sentence k of n in a verse: it builds from pairs to trios to everyone
    (Rob, 9 Dec 2026). The first half are pairs, then trios, the last sentence everyone
    (1 sentence: a pair; 2: pair then everyone; 3: pair, trio, everyone; 4: pair, pair, trio, everyone)."""
    if n == 1:
        return 2
    if k == n - 1:
        return 6
    return 2 if k / (n - 1) < 0.5 else 3


def sentences(segs, idx: list[int]) -> list[list[int]]:
    """Group line indexes into sentences (end on . ? ! or after 4 lines)."""
    out, cur = [], []
    for i in idx:
        cur.append(i)
        if re.search(r"[.?!]\W*$", segs[i]["text"].strip()) or len(cur) == 4:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def draft(segs: list[dict], backing: set[int] | None = None) -> list[list[int]]:
    """Trees for every line (0-based list)."""
    n = len(segs)
    st = analyse(segs)["lines"]
    back = backing if backing is not None else {i + 1 for i, s in enumerate(segs) if is_backing_text(s["text"])}
    out: list[list[int] | None] = [None] * n
    rot = trio = 0
    i = 0
    while i < n:
        lab = st[i]
        j = i
        while j + 1 < n and st[j + 1] == lab:
            j += 1
        block = list(range(i, j + 1))
        lead = [x for x in block if x + 1 not in back]
        if lab["kind"] == "chorus":
            for x in block:
                out[x] = LEAD_GROUP if lab["occurrence"] == 1 and x in lead else ALL
        elif lab["kind"] == "tag":
            for k, x in enumerate(block):
                same_next = x + 1 < n and segs[x + 1]["text"].strip() == segs[x]["text"].strip()
                same_prev = x > 0 and segs[x - 1]["text"].strip() == segs[x]["text"].strip()
                out[x] = [SOLO_TREE] if not (same_next or same_prev) else None
            reps = [x for x in block if out[x] is None]
            for k, x in enumerate(reps):
                out[x] = [ALL[k % len(ALL)]]
        else:
            sents = sentences(segs, lead)
            for k, sent in enumerate(sents):
                size = verse_size(k, len(sents))
                if size == 2:
                    g = VERSE_GROUPS[rot % len(VERSE_GROUPS)]
                    rot += 1
                elif size == 3:
                    g = TRIOS[trio % len(TRIOS)]
                    trio += 1
                else:
                    g = BUILD_GROUP
                for x in sent:
                    out[x] = g
        # R1: backing in this block answers the lead before it; a closing run with no lead after is everyone
        for x in block:
            if x + 1 not in back or lab["kind"] == "tag" or (lab["kind"] == "chorus" and lab["occurrence"] > 1):
                continue
            before = [y for y in block if y < x and y + 1 not in back]
            after = [y for y in block if y > x and y + 1 not in back]
            if not after:
                out[x] = ALL
            elif before:
                out[x] = sorted(set(ALL) - set(out[before[-1]])) or ALL
            else:
                out[x] = sorted(set(ALL) - set(out[after[0]])) or ALL
        i = j + 1
    return [sorted(g) for g in out]


def score(want: list[list[int]], got: list[list[int]]) -> tuple[float, float]:
    exact = sum(a == b for a, b in zip(want, got)) / len(want)
    jac = sum(len(set(a) & set(b)) / len(set(a) | set(b)) if (a or b) else 1 for a, b in zip(want, got)) / len(want)
    return exact, jac


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("arrangement", type=Path)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    path = ROOT / a.arrangement
    arr = json.loads(path.read_text(encoding="utf-8"))
    segs = json.loads((SHOW_FOLDER / arr["lyrics_timing"]).read_text(encoding="utf-8"))["segments"]
    back = {int(x) for x in arr["backing"]} if "backing" in arr else None
    got = draft(segs, back)
    want = [sorted(arr["groups"][arr["lines"][str(i)]]) if str(i) in arr["lines"] else [] for i in range(1, len(segs) + 1)]
    st = analyse(segs)["lines"]
    for i, (w, g) in enumerate(zip(want, got), 1):
        mark = "  " if w == g else "XX"
        print(f"{mark} {i:3} {st[i - 1]['kind'][:6]:6} {''.join(map(str, w)):7} draft {''.join(map(str, g)):7} {segs[i - 1]['text'][:38]}")
    e, j = score(want, got)
    print(f"exact {e:.0%}, overlap {j:.0%} over {len(segs)} lines")
    if a.write:
        for i, g in enumerate(got, 1):
            arr["lines"][str(i)] = group_name(arr["groups"], g)
        path.write_text(json.dumps(arr, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print("wrote", path)


if __name__ == "__main__":
    main()
