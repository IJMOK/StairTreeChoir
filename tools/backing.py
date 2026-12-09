"""Backing lines: find them, give them to the trees not singing the lead, put them on their own track.

    python -m tools.backing data/songs/drummer-boy.json            # show what it would do
    python -m tools.backing data/songs/drummer-boy.json --apply    # write the arrangement + track files

Why (Rob, 9 Dec 2026, after reviewing Dominick): backing parts (hee-haws, "pa rum pum pum pum", la-las)
were behind many of the split and sync problems. One lyric track forced them to take turns with the
lead, and the splits ignored that they are a different set of voices. Rob decided: backing is sung by
all the trees not on the lead.

A line is backing if it is wholly in brackets (LRCLIB marks backing vocals that way) or every word
is a vocable (VOCABLES: pa, rum, pum, la, ooh, hee-haw ...). "backing" in the arrangement overrides
the detection when present (the review page's "is backing" / "is lead" tags edit it). A line Rob gave
singers in a review (data/feedback/) keeps them.

--apply writes into data/songs/<song>.json:
  "backing": [line numbers]; each backing line's group = every tree not in the lead line it answers
  (the nearest lead line before it, else after; all six if the lead is everyone);
  "backing_track": the lead track's name + "B";
and next to the song's timing (show folder):
  <name>.lead.timing.json / <name>.backing.timing.json, the two xLights tracks. Line numbers stay those
  of <name>.timing.json, which keeps every line. The xsq needs both tracks (sequence closed):
    python -m tools.xl_timing add "<seq>" "<lead json>" --name <lyrics_track> --replace
    python -m tools.xl_timing add "<seq>" "<backing json>" --name <backing_track> --replace
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from tools.arrange_song import SHOW_FOLDER, TREES
from tools.lyric_timing import tidy
from tools.tree_layout import ROOT

VOCABLES = {"pa", "rum", "pum", "pa-rum", "rum-pum", "la", "la-la", "la-ee-oh-da", "da", "dee", "doo", "doo-wop",
            "ooh", "oo", "ah", "aah", "ahh", "hee", "haw", "hee-haw", "fa", "fa-la", "na", "na-na", "sha", "bop",
            "ba", "dum", "ding", "dong", "ding-dong", "shoo", "wop", "whoa", "mm", "hmm"}


def norm(word: str) -> str:
    return re.sub(r"[^a-z\-]", "", word.lower()).strip("-")


def is_backing_text(text: str) -> bool:
    t = text.strip()
    if re.fullmatch(r"\(.*\)", t):
        return True
    words = [norm(w) for w in t.split()]
    words = [w for w in words if w]
    return bool(words) and all(w in VOCABLES or all(p in VOCABLES for p in w.split("-")) for w in words)


def detect(segments: list[dict]) -> list[int]:
    return [i for i, s in enumerate(segments, 1) if is_backing_text(s["text"])]


def group_name(groups: dict, trees: list[int]) -> str:
    want = sorted(trees)
    for name, members in groups.items():
        if sorted(members) == want:
            return name
    name = "all" if want == list(TREES) else "".join(map(str, want))
    if name in groups:
        name = "t" + name
    groups[name] = want
    return name


def answer_groups(arr: dict, n_lines: int, backing: list[int]) -> dict[int, list[int]]:
    """Backing line -> trees: every tree not in the lead line it answers."""
    back = set(backing)
    lead = [i for i in range(1, n_lines + 1) if i not in back and str(i) in arr["lines"]]
    out = {}
    for b in backing:
        before = [i for i in lead if i < b]
        ref = before[-1] if before else next((i for i in lead if i > b), None)
        singers = set(arr["groups"][arr["lines"][str(ref)]]) if ref else set()
        out[b] = sorted(set(TREES) - singers) or list(TREES)
    return out


def reviewed(song: str) -> dict[int, list[int]]:
    """Lines Rob gave singers in a review (data/feedback/<song>.json, latest review wins): kept as he set them."""
    path = ROOT / "data" / "feedback" / f"{song}.json"
    out = {}
    for review in (json.loads(path.read_text(encoding="utf-8"))["reviews"] if path.exists() else []):
        for n, item in review["lines"].items():
            if sorted(item["trees"]) != sorted(item["was"]):
                out[int(n)] = sorted(item["trees"])
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("arrangement", type=Path)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--redetect", action="store_true", help="ignore an existing \"backing\" list")
    a = ap.parse_args(argv)
    path = ROOT / a.arrangement if not a.arrangement.is_absolute() else a.arrangement
    arr = json.loads(path.read_text(encoding="utf-8"))
    timing_path = SHOW_FOLDER / arr["lyrics_timing"]
    timing = json.loads(timing_path.read_text(encoding="utf-8"))
    segs = timing["segments"]
    backing = sorted(arr["backing"]) if "backing" in arr and not a.redetect else detect(segs)
    groups = answer_groups(arr, len(segs), backing)
    for b, trees in reviewed(path.stem).items():
        if b in groups and trees:
            groups[b] = trees
            print(f"line {b:3} kept as reviewed: {trees}")
    for b in backing:
        old = arr["lines"].get(str(b))
        print(f"line {b:3} {segs[b - 1]['start_time']:7.2f}  {old} {arr['groups'].get(old)} -> {groups[b]}")
    print(f"{len(backing)} backing lines of {len(segs)}")
    if not a.apply:
        return
    for b, trees in groups.items():
        arr["lines"][str(b)] = group_name(arr["groups"], trees)
    arr["backing"] = backing
    arr.setdefault("backing_track", arr["lyrics_track"] + "B")
    path.write_text(json.dumps(arr, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    tidy(timing, backing=set(backing))
    timing_path.write_text(json.dumps(timing, indent=1, ensure_ascii=False), encoding="utf-8")
    stem = timing_path.name.removesuffix(".timing.json")
    for kind, keep in (("lead", lambda i: i not in backing), ("backing", lambda i: i in backing)):
        out = timing_path.with_name(f"{stem}.{kind}.timing.json")
        out.write_text(json.dumps({"segments": [s for i, s in enumerate(segs, 1) if keep(i)]}, indent=1,
                                  ensure_ascii=False), encoding="utf-8")
        print("wrote", out)
    print(f"wrote {path.relative_to(ROOT)} (backing_track {arr['backing_track']})")


if __name__ == "__main__":
    main()
