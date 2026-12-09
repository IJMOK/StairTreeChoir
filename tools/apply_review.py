"""Apply a review exported from tools/review_page.py to the song's arrangement, and log the feedback.

    python -m tools.apply_review <song>.review.json [--dry-run]

- Lines whose trees changed get a group with exactly those trees: an existing group of the song if one
  matches, else a new one named after the slots (e.g. "135"; "" for nobody).
- Every changed, tagged or noted line goes into data/feedback/<song>.json, along with the review's notes on
  the whole song. The log has line numbers, trees, tags and notes but no lyrics. It is the material for
  the arranging rules (what Rob changes, again and again, becomes a rule in arrange_song).
Re-run arrange_song (and check_render) on the song afterwards.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEEDBACK = ROOT / "data" / "feedback"


def group_for(groups: dict, trees: list[int]) -> str:
    want = sorted(trees)
    for name, members in groups.items():
        if sorted(members) == want:
            return name
    name = "".join(str(t) for t in want) or "nobody"
    groups[name] = want
    return name


def apply(review: dict, dry_run: bool = False) -> list[str]:
    path = ROOT / review["file"]
    arr = json.loads(path.read_text(encoding="utf-8"))
    report = []
    for n, item in sorted(review["lines"].items(), key=lambda kv: int(kv[0])):
        if sorted(item["trees"]) == sorted(item["was"]):
            continue
        old = arr["lines"].get(n)
        if not item["trees"]:
            arr["lines"].pop(n, None)
            new = "(nobody)"
        else:
            new = group_for(arr["groups"], item["trees"])
            arr["lines"][n] = new
        report.append(f"line {n}: {old} {item['was']} -> {new} {sorted(item['trees'])}")
    back = set(arr.get("backing", []))
    flips = {int(n): ("is backing" in item.get("tags", [])) for n, item in review["lines"].items()
             if {"is backing", "is lead"} & set(item.get("tags", []))}
    for n, is_back in sorted(flips.items()):
        if is_back != (n in back):
            back.add(n) if is_back else back.discard(n)
            report.append(f"line {n}: now {'backing' if is_back else 'lead'}")
    if flips:
        arr["backing"] = sorted(back)
        if back:
            arr.setdefault("backing_track", arr["lyrics_track"] + "B")
        report.append("backing changed: re-run python -m tools.backing --apply for the track files")
    used = set(arr["lines"].values())
    if not dry_run:
        path.write_text(json.dumps(arr, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        FEEDBACK.mkdir(exist_ok=True)
        log_path = FEEDBACK / f"{review['song']}.json"
        log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else {"song": review["song"],
                                                                                          "reviews": []}
        log["reviews"].append({"exported": review.get("exported"), "general": review.get("general", ""),
                               "lines": review["lines"]})
        log_path.write_text(json.dumps(log, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        report.append(f"logged to {log_path.relative_to(ROOT)}")
    unused = [g for g in arr["groups"] if g not in used]
    if unused:
        report.append(f"groups no longer used (kept): {', '.join(unused)}")
    return report


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("review", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    review = json.loads(a.review.read_text(encoding="utf-8"))
    for line in apply(review, a.dry_run):
        print(line)
    tags = [t for item in review["lines"].values() for t in item.get("tags", [])]
    if tags:
        print("tags:", ", ".join(f"{t} x{tags.count(t)}" for t in sorted(set(tags))))


if __name__ == "__main__":
    main()
