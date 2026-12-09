"""Snap lyric word starts to the singing itself, heard in a vocals-only stem.

    python -m tools.vocal_snap "Audio/Songs/<Sequence name>.mp3"          # writes <name>.snapped.timing.json
    python -m tools.vocal_snap "Audio/Songs/<Sequence name>.mp3" --dry-run

Paths are relative to the show folder (or absolute). The first run separates the vocals with Demucs
(htdemucs, CPU, ~3.5 min for a 2.5 min song) into Audio/Songs/<name>.vocals.wav and keeps it.

Why (Dominick, 9 Dec 2026): aligning on the vocals stem alone was no better overall than the full mix
and lost lines 21-22 by 3.5 s, but the stem shows where the brays really start (the first hee-haw of a
pair ~0.2 s before its timing). So the alignment stays as it is and only word starts move: each one to
the nearest vocal onset (a rise in the stem's loudness) within SNAP_S; on bracketed backing lines
(timing often LRCLIB's, line-level and late) each word takes its own onset within SNAP_BACKING_S, in order. A word never moves past its
neighbours (MIN_WORD_S kept either side), ends only move to keep words apart, and lyric_timing.tidy()
then makes lines safe for xLights again. First, lines Whisper lost (evenly spread words: the LRCLIB
fallback, which can be for another edit of the song) are re-aligned one at a time inside their gap. Judge the result by eye (tools.lipsync_preview): it can't be
scored against the same onsets it snapped to.
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from tools.arrange_song import SHOW_FOLDER
from tools.lyric_timing import tidy

SNAP_S, SNAP_BACKING_S, MIN_WORD_S = 0.12, 0.3, 0.1
SR, HOP = 16000, 160


def show_path(p: str | Path) -> Path:
    p = Path(p)
    return p if p.is_absolute() else SHOW_FOLDER / p


def stem_path(audio: Path) -> Path:
    return audio.with_name(audio.stem + ".vocals.wav")


def separate(audio: Path) -> Path:
    """The vocals stem next to the song, made once with Demucs."""
    out = stem_path(audio)
    if out.exists():
        return out
    with tempfile.TemporaryDirectory() as tmp:
        print(f"Separating vocals from {audio.name} with Demucs (a few minutes on the CPU)...")
        subprocess.run([sys.executable, "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs", "-o", tmp,
                        str(audio)], check=True)
        shutil.copy2(Path(tmp) / "htdemucs" / audio.stem / "vocals.wav", out)
    return out


def vocal_onsets(stem: Path) -> list[float]:
    """Times (s) where the singing starts a note: onsets in the stem, backtracked to the rise, that
    lead into something louder than what came before (so not reverb tails or breaths)."""
    import librosa
    import numpy as np

    y, _ = librosa.load(stem, sr=SR)
    rms = librosa.feature.rms(y=y, hop_length=HOP)[0]
    floor = float(np.percentile(rms, 30))
    out = []
    for t in librosa.onset.onset_detect(y=y, sr=SR, hop_length=HOP, units="time", backtrack=True):
        k = int(t * SR / HOP)
        before, after = rms[max(0, k - 5):k + 1].mean(), rms[k:k + 10].max()
        if after > max(1.5 * before, 1.3 * floor):   # brays are quiet in the stem (Demucs half-hears them)
            out.append(round(float(t), 3))
    return out


def fallback_lines(data: dict) -> list[int]:
    """Lines whose words are spread evenly: lyric_timing's LRCLIB fallback, where Whisper lost the
    line. Their place comes from LRCLIB, which can be for another edit of the song (Drummer Boy
    9 Dec 2026: ~5.5 s out, line 5 timed into a silent gap)."""
    out = []
    for i, seg in enumerate(data["segments"], 1):
        d = {round(w["end_time"] - w["start_time"], 2) for w in seg["words"]}
        if len(seg["words"]) > 2 and len(d) == 1:
            out.append(i)
    return out


def realign(data: dict, stem: Path, lines: list[int], backing: set[int] | None = None,
            model: str = "small.en", min_prob: float = 0.4) -> list[tuple[int, float, float, float]]:
    """Re-align each of `lines` on its own, on the vocals stem, inside the gap between the lines
    either side of it. Kept if Whisper's mean word probability reaches min_prob.
    Returns (line, old start, new start, probability) for every line tried."""
    import librosa
    import numpy as np
    import stable_whisper

    backing = backing or set()
    segs = data["segments"]
    y, _ = librosa.load(stem, sr=SR)
    m = stable_whisper.load_model(model, device="cpu")
    out = []
    for i in lines:
        # the gap to the nearest line on EITHER track: a window spanning the other track's singing
        # misleads Whisper (Drummer Boy line 5 landed 0.9 s early across a drum line)
        a = segs[i - 2]["end_time"] if i > 1 else 0.0
        b = segs[i]["start_time"] if i < len(segs) else len(y) / SR
        seg = segs[i - 1]
        r = m.align(y[int(a * SR):int(b * SR)].astype(np.float32), " ".join(w["text"] for w in seg["words"]),
                    language="en")
        got = [w for s in (r.segments if r else []) for w in s.words]
        prob = float(np.mean([w.probability for w in got])) if got else 0.0
        out.append((i, seg["start_time"], round(a + got[0].start, 3) if got else seg["start_time"], round(prob, 2)))
        if len(got) != len(seg["words"]) or prob < min_prob:
            continue
        for w, g in zip(seg["words"], got):
            w["start_time"], w["end_time"] = round(a + g.start, 3), round(a + g.end, 3)
        seg["start_time"], seg["end_time"] = seg["words"][0]["start_time"], seg["words"][-1]["end_time"]
    return out


def snap(data: dict, onsets: list[float], backing: set[int] | None = None
         ) -> tuple[dict, list[tuple[int, str, float, float]]]:
    """A copy of the timing with word starts snapped; the moves as (line, word, old, new).

    backing: line numbers on the backing track (tools/backing.py). Given, lead and backing lines are
    snapped as two separate sequences (they may overlap) and every backing line gets the one-onset-
    per-word treatment; not given, bracketed lines are the backing and everything is one sequence."""
    data = copy.deepcopy(data)
    numbered = list(enumerate(data["segments"], 1))
    if backing is None:
        moves = _snap_run(numbered, onsets, lambda i, seg: seg["text"].lstrip().startswith("("))
    else:
        moves = _snap_run([x for x in numbered if x[0] not in backing], onsets, lambda i, seg: False)
        moves += _snap_run([x for x in numbered if x[0] in backing], onsets, lambda i, seg: True)
        moves.sort()
    for seg in data["segments"]:
        seg["start_time"] = seg["words"][0]["start_time"]
        seg["end_time"] = max(seg["end_time"], seg["words"][-1]["end_time"])
    tidy(data, backing=backing)
    return data, moves


def _snap_run(numbered, onsets, is_backing) -> list[tuple[int, str, float, float]]:
    """Snap one sequence of (line number, segment) in place."""
    import bisect
    import itertools

    words = [(i, w, seg) for i, seg in numbered for w in seg["words"]]
    old = [w["start_time"] for _, w, _ in words]

    def within(t0: float, t1: float) -> list[float]:
        return onsets[bisect.bisect_left(onsets, t0):bisect.bisect_right(onsets, t1)]

    target = list(old)
    k = 0
    while k < len(words):
        i, _, seg = words[k]
        n = len(seg["words"])
        idx = list(range(k, k + n))
        lo = old[k - 1] + MIN_WORD_S if k else 0.0
        hi = old[k + n] - MIN_WORD_S if k + n < len(words) else seg["end_time"]
        if is_backing(i, seg):
            # Backing line: every word (a bray, an "ooh") is its own burst, so give each its own onset,
            # in order. Most words matched wins, then the smallest total move (Dominick line 5: the two
            # hee-haws squeezed into 0.38 s take the onsets at 11.99 and 12.28, not one at 12.28).
            cands = [[None] + [t for t in within(old[j] - SNAP_BACKING_S, old[j] + SNAP_BACKING_S) if lo <= t <= hi]
                     for j in idx]
            best, best_key = None, None
            if 0 < sum(len(c) for c in cands) and len(list(itertools.islice(itertools.product(*cands), 20001))) <= 20000:
                for pick in itertools.product(*cands):
                    starts = [old[j] if t is None else t for j, t in zip(idx, pick)]
                    if starts[0] < lo or any(b - a < MIN_WORD_S for a, b in zip(starts, starts[1:])):
                        continue
                    key = (sum(t is not None for t in pick), -sum(abs(s0 - old[j]) for j, s0 in zip(idx, starts)))
                    if best_key is None or key > best_key:
                        best, best_key = starts, key
            if best:
                for j, s0 in zip(idx, best):
                    target[j] = s0
        else:
            for j in idx:
                a0 = old[j - 1] + MIN_WORD_S if j else 0.0
                b0 = old[j + 1] - MIN_WORD_S if j + 1 < len(words) else words[j][1]["end_time"]
                near = [t for t in within(old[j] - SNAP_S, old[j] + SNAP_S) if a0 <= t <= b0]
                if near:
                    target[j] = min(near, key=lambda t: abs(t - old[j]))
        k += n

    moves, prev = [], None
    for j, (i, w, _) in enumerate(words):
        new = target[j]
        if prev is not None and new < prev + MIN_WORD_S:     # neighbours that both moved must stay apart
            new = old[j] if old[j] >= prev + MIN_WORD_S else round(prev + MIN_WORD_S, 3)
        prev = new
        if abs(new - old[j]) < 0.02:
            continue
        w["start_time"] = new
        if w["end_time"] < new + MIN_WORD_S:
            w["end_time"] = round(new + MIN_WORD_S, 3)
        if j and words[j - 1][1]["end_time"] > new:
            words[j - 1][1]["end_time"] = new
        moves.append((i, w["text"], old[j], new))
    return moves


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("audio", help="the song's MP3 (relative to the show folder or absolute)")
    ap.add_argument("--timing", help="timing JSON to snap (default <audio stem>.timing.json)")
    ap.add_argument("--out", help="default <audio stem>.snapped.timing.json")
    ap.add_argument("--song", type=Path, help="data/songs/<song>.json: its \"backing\" lines are their own track")
    ap.add_argument("--no-realign", action="store_true", help="leave lines Whisper lost where LRCLIB put them")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    audio = show_path(a.audio)
    timing = show_path(a.timing) if a.timing else audio.with_name(audio.stem + ".timing.json")
    data = json.loads(timing.read_text(encoding="utf-8"))
    onsets = vocal_onsets(separate(audio))
    backing = None
    if a.song:
        from tools.arrange_song import backing_lines
        backing = backing_lines(json.loads(a.song.read_text(encoding="utf-8"))) or None
    lost = fallback_lines(data)
    if lost and not a.no_realign:
        print(f"Re-aligning lines Whisper lost ({', '.join(map(str, lost))}) inside their gaps...")
        for i, old, new, prob in realign(data, stem_path(audio), lost, backing):
            kept = "kept" if prob >= 0.4 else "NOT kept (unsure)"
            print(f"line {i:3} {old:8.2f} -> {new:8.2f}  probability {prob:.2f}  {kept}")
    new, moves = snap(data, onsets, backing)
    for i, word, old, t in moves:
        print(f"line {i:3}  {word[:18]:18} {old:8.2f} -> {t:8.2f}  {t - old:+.2f}")
    earlier = sum(t < o for _, _, o, t in moves)
    print(f"{len(moves)} of {sum(len(s['words']) for s in data['segments'])} words moved "
          f"({earlier} earlier, {len(moves) - earlier} later); {len(onsets)} vocal onsets")
    if not a.dry_run:
        out = show_path(a.out) if a.out else audio.with_name(audio.stem + ".snapped.timing.json")
        out.write_text(json.dumps(new, indent=1, ensure_ascii=False), encoding="utf-8")
        print("wrote", out)


if __name__ == "__main__":
    main()
