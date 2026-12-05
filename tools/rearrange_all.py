"""Re-arrange and re-render every song and skit sequence in xLights, one after another.

    python -m tools.rearrange_all [--only rockin-around goodnight ...] [--from twelve-days]

For when something every arrangement depends on changes (5 Dec 2026: the trees' gaze, once slot 1
turned out to be on the right). For each data/songs/<stem>.json: open "<sequence>.xsq" from the show
folder through the xLights API, apply the arrangement (tools/arrange_song.py renders and saves it),
close it. xLights must be running with its API on (Preferences > Output > API Port A, 49913).
Loops have their own: python -m tools.loops --xlights. Getting the renders onto FPP is a separate step.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from tools import arrange_song
from tools.tree_layout import ROOT

SONGS = ROOT / "data" / "songs"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", nargs="+", help="just these (file stems)")
    ap.add_argument("--from", dest="start", help="start at this stem (to resume)")
    args = ap.parse_args(argv)
    stems = sorted(p.stem for p in SONGS.glob("*.json"))
    if args.only:
        stems = [s for s in stems if s in args.only]
    if args.start:
        stems = stems[stems.index(args.start):]
    failed = []
    for n, stem in enumerate(stems, 1):
        arr = json.loads((SONGS / f"{stem}.json").read_text(encoding="utf-8"))
        seq = arr["sequence"]
        path = arrange_song.SHOW_FOLDER / f"{seq}.xsq"
        t0 = time.time()
        try:
            if not path.exists():
                raise RuntimeError(f"no {path.name} in the show folder")
            r = arrange_song.call({"cmd": "openSequence", "seq": str(path).replace("\\", "/"), "force": "true"})
            if r.get("seq") != seq:
                raise RuntimeError(f"opening gave {r}")
            arrange_song.main([str(SONGS / f"{stem}.json")])
            print(f"[{n}/{len(stems)}] {seq}: done in {time.time() - t0:.0f}s", flush=True)
        except (Exception, SystemExit) as e:
            failed.append(stem)
            print(f"[{n}/{len(stems)}] {seq}: FAILED {e}", flush=True)
        finally:
            try:
                arrange_song.call({"cmd": "closeSequence", "force": "true"})
            except Exception:
                pass
    print(f"done: {len(stems) - len(failed)} ok, {len(failed)} failed {failed}")


if __name__ == "__main__":
    main()
