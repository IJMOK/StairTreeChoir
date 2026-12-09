"""Draft a song's lighting sections from its structure, and compare them with the hand-made ones.

    python -m tools.draft_lights data/songs/dominick.json            # draft vs the arrangement's sections
    python -m tools.draft_lights data/songs/dominick.json --write    # replace the sections with the draft
    python -m tools.draft_lights --all                               # boundary agreement for every song

Step 5 of the arranging rules (Rob, 9 Dec 2026: "lighting that follows the structure"). The rules:
  L1 boundaries come from the structure (tools/structure.py): a section starts on the beat at or just
     before its first word (a downbeat lead-in), so the look changes as the singing starts. A block
     longer than LONG_S is split at its widest gap between lines, so a 60 s verse isn't one look.
  L2 intro (before the first line, if at least MIN_S): the curtain opens (choir_curtain), eyes roll.
  L3 verses are per-tree looks (the singers bright, the rest dimmed) in the verse palette, eyes follow
     the singers; each verse a different look from VERSE_LOOKS.
  L4 choruses: the first is a per-tree look (call and response shows who sings), later ones are
     whole-choir pictures from CHORUS_LOOKS; every chorus has beat accents, every other beat, and
     the last chorus hits every beat. Choruses use the song's main palette, so they read as the same
     tune coming back.
  L5 instrumental breaks (tools/structure.py breaks): a whole-choir look (BREAK_LOOKS), eyes spin.
     The break starts BREAK_TAIL_S after the last word, so the last note isn't cut off.
  L6 tag: a per-tree shimmer in the main palette, eyes rainbow.
  L7 the end (after the last word, plus END_TAIL_S): choir_galaxy.
A song's flavour comes from "style" in its arrangement ("palette", "verse_palette", "verse_looks",
"chorus_looks", "break_looks"); without one, the palettes are read from its hand-made sections.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from tools.arrange_song import SHOW_FOLDER
from tools.structure import analyse
from tools.tree_layout import ROOT

LONG_S = 32.0          # split a block longer than this
MIN_S = 8.0            # shorter sections join the one before (a 4 s verse between gaps is not a new look)
MIN_CHORUS_S = 5.0     # a chorus earns its own look sooner
MIN_INTRO_S = 2.0
BREAK_LOOK_S = 8.0     # a gap this long gets an instrumental look (shorter gaps are breaths)
MIN_PART_S = 11.0      # a split block keeps both halves at least this long
LEAD_IN_S = 1.0        # a section starts on a beat at most this long before its first word
BREAK_TAIL_S = 0.6
END_TAIL_S = 1.0
VERSE_LOOKS = ["chase", "twinkle", "rainbow_wash", "shimmer"]
CHORUS_LOOKS = ["choir_rainbow", "choir_spiral", "choir_butterfly"]
FIRST_CHORUS = "marquee"
BREAK_LOOKS = ["choir_butterfly", "choir_rainbow"]
DEFAULT_PALETTE = "xmas"
DEFAULT_VERSE_PALETTE = "rainbow"
AGREE_S = 1.5          # a hand boundary within this of a draft one agrees


def style_of(arr: dict) -> dict:
    """The song's flavour: given, or read from its hand sections (the commonest colour list)."""
    st = dict(arr.get("style", {}))
    secs = arr.get("sections", [])
    lists = Counter(json.dumps(s["palette"]) for s in secs if isinstance(s.get("palette"), list))
    if "palette" not in st:
        st["palette"] = json.loads(lists.most_common(1)[0][0]) if lists else DEFAULT_PALETTE
    if "verse_palette" not in st:
        verse = [s.get("palette") for s in secs if "verse" in s.get("name", "") and s.get("palette")]
        st["verse_palette"] = verse[0] if verse else DEFAULT_VERSE_PALETTE
    return st


def lead_in(t: float, beats: list[float]) -> float:
    """The beat at or just before t (within LEAD_IN_S), else t itself."""
    before = [b for b in beats if t - LEAD_IN_S <= b <= t + 0.02]
    return round(before[-1] if before else t, 2)


def blocks(segs: list[dict]) -> list[dict]:
    """Runs of lines with the same structure label, long ones split: {kind, occurrence, first, last}
    (0-based line indexes)."""
    st = analyse(segs)["lines"]
    out = []
    for i, lab in enumerate(st):
        if out and out[-1]["label"] == lab and out[-1]["last"] == i - 1:
            out[-1]["last"] = i
        else:
            out.append({"label": lab, "kind": lab["kind"], "occurrence": lab["occurrence"], "first": i, "last": i})
    done = []
    todo = list(out)
    while todo:
        b = todo.pop(0)
        dur = segs[b["last"]]["end_time"] - segs[b["first"]]["start_time"]
        t0, t1 = segs[b["first"]]["start_time"], segs[b["last"]]["end_time"]
        cuts = [x for x in range(b["first"] + 1, b["last"] + 1)
                if segs[x]["start_time"] - t0 >= MIN_PART_S and t1 - segs[x - 1]["end_time"] >= MIN_PART_S]
        if dur > LONG_S and cuts:
            mid = (t0 + t1) / 2
            # the widest gap, nearer the middle on a tie
            cut = max(cuts,
                      key=lambda x: (round(segs[x]["start_time"] - segs[x - 1]["end_time"], 1),
                                     -abs(segs[x]["start_time"] - mid)))
            todo[:0] = [{**b, "last": cut - 1}, {**b, "first": cut}]
        else:
            done.append(b)
    for k, b in enumerate(done):          # parts of one split block: a, b, c ... in order
        prev = done[k - 1] if k else None
        b["part"] = prev["part"] + 1 if prev and prev["label"] == b["label"] and prev["last"] == b["first"] - 1 else 0
    return done


def draft(arr: dict, segs: list[dict], beats: list[float]) -> list[dict]:
    st = style_of(arr)
    pal, vpal = st["palette"], st["verse_palette"]
    verse_looks = st.get("verse_looks", VERSE_LOOKS)
    chorus_looks = st.get("chorus_looks", CHORUS_LOOKS)
    break_looks = st.get("break_looks", BREAK_LOOKS)
    breaks = {x: (s, e) for x, s, e in analyse(segs)["breaks"]}
    bl = blocks(segs)
    n_chorus = sum(1 for b in bl if b["kind"] == "chorus" and not b.get("part"))
    out: list[dict] = []          # each: name, start, look...; "until" filled from the next start

    def add(start: float, sec: dict) -> None:
        out.append({"start": start, **sec})

    first = lead_in(segs[0]["start_time"], beats)
    if first >= MIN_INTRO_S:
        out.append({"start": 0.0, "name": "intro", "look": "choir_curtain", "palette": pal, "eyes": "roll"})
    verse_k = chorus_k = break_k = 0
    for b in bl:
        x = b["first"]
        if x in breaks and breaks[x][1] - breaks[x][0] >= BREAK_LOOK_S:
            s, e = breaks[x]
            add(round(s + BREAK_TAIL_S, 2), {"name": f"break{break_k + 1}", "look": break_looks[break_k % len(break_looks)],
                                             "palette": pal, "eyes": "rainbow"})
            break_k += 1
        start = 0.0 if not out else lead_in(segs[x]["start_time"], beats)
        part = f"{chr(97 + b['part'])}" if b.get("part") else ""
        if b["kind"] == "verse":
            if not b.get("part"):
                verse_k += 1
            k = verse_k - 1 + b.get("part", 0)
            add(start, {"name": f"verse{verse_k}{part}", "look": verse_looks[k % len(verse_looks)],
                        "palette": vpal, "eyes": "follow"})
        elif b["kind"] == "chorus":
            if not b.get("part"):
                chorus_k += 1
            last = chorus_k == n_chorus and n_chorus > 1
            sec = {"name": f"chorus{chorus_k}{part}", "palette": pal, "accent": "colour_hit" if last else "flash",
                   "accent_every": 1 if last else 2}
            if chorus_k == 1:
                sec["look"], sec["eyes"] = FIRST_CHORUS, "follow"
            else:
                sec["look"] = chorus_looks[(chorus_k - 2 + b.get("part", 0)) % len(chorus_looks)]
            add(start, sec)
        else:
            add(start, {"name": f"tag{part}", "look": "shimmer", "palette": pal, "eyes": "rainbow"})
    add(round(segs[-1]["end_time"] + END_TAIL_S, 2), {"name": "end", "look": "choir_galaxy", "palette": pal})
    # L1: a section too short for its own look joins the one before (the intro and end stay)
    i = 1
    while i < len(out) - 1:
        dur = out[i + 1]["start"] - out[i]["start"]
        if dur < (MIN_CHORUS_S if out[i]["name"].startswith("chorus") else MIN_S) and out[i - 1]["name"] != "intro":
            if out[i - 1]["name"].startswith("break") and out[i + 1]["name"] != "end":
                out[i + 1]["start"] = out[i]["start"]     # the break still ends when the singing starts
            del out[i]
        else:
            i += 1
    count: Counter = Counter()
    for sec in out:                                       # renumber after the merges: verse1, verse1b, verse2 ...
        m = re.fullmatch(r"(verse|chorus|break)\d+([a-z]?)", sec["name"])
        if m:
            if not m.group(2):
                count[m.group(1)] += 1
            sec["name"] = f"{m.group(1)}{max(1, count[m.group(1)])}{m.group(2)}"
    sections = []
    for i, sec in enumerate(out):
        until = out[i + 1]["start"] if i + 1 < len(out) else 999
        sections.append({"name": sec["name"], "until": until, **{k: v for k, v in sec.items() if k not in ("name", "start")}})
    return sections


def boundaries(sections: list[dict]) -> list[float]:
    return [s["until"] for s in sections if s["until"] < 900]


def agreement(hand: list[float], drafted: list[float]) -> tuple[int, int, int]:
    """(hand boundaries matched by a draft one, hand count, draft count)."""
    hit = sum(1 for h in hand if any(abs(h - d) <= AGREE_S for d in drafted))
    return hit, len(hand), len(drafted)


def load(path: Path):
    arr = json.loads(path.read_text(encoding="utf-8"))
    segs = json.loads((SHOW_FOLDER / arr["lyrics_timing"]).read_text(encoding="utf-8"))["segments"]
    beats = json.loads((SHOW_FOLDER / arr["beats"]).read_text(encoding="utf-8"))
    return arr, segs, beats


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("arrangement", type=Path, nargs="?")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args(argv)
    if a.all:
        for path in sorted((ROOT / "data" / "songs").glob("*.json")):
            if path.stem.startswith("skit-") or "lyrics_timing" not in json.loads(path.read_text(encoding="utf-8")):
                continue
            arr, segs, beats = load(path)
            if not segs:
                continue
            hit, nh, nd = agreement(boundaries(arr["sections"]), boundaries(draft(arr, segs, beats)))
            print(f"{path.stem:24} {hit:2}/{nh:2} hand boundaries matched, draft has {nd:2}")
        return
    path = ROOT / a.arrangement
    arr, segs, beats = load(path)
    got = draft(arr, segs, beats)
    hand = boundaries(arr["sections"])
    for s in got:
        near = min(hand, key=lambda h: abs(h - s["until"]), default=None)
        mark = "  " if near is not None and abs(near - s["until"]) <= AGREE_S or s["until"] >= 900 else "++"
        extra = "".join(f" {k}={v}" for k, v in s.items() if k in ("accent", "accent_every", "eyes"))
        print(f"{mark} {s['name']:10} until {s['until']:7.2f}  {s['look']:16}{extra}")
    hit, nh, nd = agreement(hand, boundaries(got))
    print(f"{hit}/{nh} hand boundaries matched, draft has {nd}")
    if a.write:
        arr["sections"] = got
        path.write_text(json.dumps(arr, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print("wrote", path)


if __name__ == "__main__":
    main()
