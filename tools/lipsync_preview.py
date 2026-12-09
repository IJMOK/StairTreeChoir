"""Lip-sync preview with sound: the six trees' mouths from lyric timing, without xLights.

    python -m tools.lipsync_preview data/songs/dominick.json --start 5 --end 21 \\
        --timing "Audio/Songs/Dominick the Donkey.timing.json" "Audio/Songs/Dominick the Donkey.snapped.timing.json"

Writes previews/<song>-lipsync-<start>-<end>.mp4 (not committed): one row of six trees per timing file,
labelled, with the song's audio, so two timings can be compared by eye and ear. Trees stand as they do
from the front (tree 6 left ... tree 1 right). Mouths follow the arrangement's singers
(arrange_song.track_windows: lead and backing tracks) and exactly the mouth layer tools/xl_timing.py
writes into the sequence (xLights' own breakdown, or the held-note rule per row with --sung), lit as
data/tree-layout.json's PHONEMES.
"""
from __future__ import annotations

import argparse
import json
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from tools.arrange_song import SHOW_FOLDER, TREES, backing_lines, track_windows
from tools.tree_layout import LAYOUT_FILE, PHONEMES, ROOT, phoneme_nodes

OUT_DIR = ROOT / "previews"
SCALE, GAP, DOT, FPS = 0.2, 24, 3.2, 20
BG, WOOD = (8, 8, 14), (40, 30, 22)
COL = {"mouth": (255, 30, 30), "eyes": (255, 255, 255), "outline": (0, 200, 0)}


def mouth_track(timing: dict, words: dict, mapping: dict, sung: bool = False) -> list[tuple[float, float, str]]:
    """(start, end, shape) in seconds: exactly the mouth layer xl_timing writes into the sequence
    (xLights' own breakdown, or the held-note rule with sung=True)."""
    from tools.xl_timing import track_layers
    return [(a / 1000, b / 1000, shape or "etc") for shape, a, b in track_layers(timing, words, mapping, sung=sung)[2]]


def shape_at(track, t: float) -> str:
    for a, b, s in track:
        if a <= t < b:
            return s
        if a > t:
            break
    return "rest"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("arrangement", type=Path)
    ap.add_argument("--timing", nargs="+", required=True, help="timing JSONs (show folder relative), one row each")
    ap.add_argument("--labels", nargs="+")
    ap.add_argument("--sung", nargs="+", type=int, help="per row: 1 = held-note mouths (xl_timing --sung), 0 = xLights' own")
    ap.add_argument("--arrangements", nargs="+", type=Path,
                    help="one arrangement per timing row (default: the main one for every row), e.g. the old splits")
    ap.add_argument("--start", type=float, required=True)
    ap.add_argument("--end", type=float, required=True)
    a = ap.parse_args(argv)
    import av

    arr = json.loads((ROOT / a.arrangement).read_text(encoding="utf-8"))
    layout = json.loads(LAYOUT_FILE.read_text(encoding="utf-8"))
    nodes, groups = layout["nodes"], layout["groups"]
    poly, bw, bh = layout["blank"]["polygon"], layout["blank"]["width"], layout["blank"]["height"]
    face = {g: set(range(lo, hi + 1)) for g, (lo, hi) in groups.items()}
    shapes = {s: set(phoneme_nodes(groups, spec)) for s, spec in PHONEMES.items()}
    always = face["outline"] | face["eye_left"] | face["eye_right"]
    from tools.xl_timing import load_dictionary
    words, mapping = load_dictionary()
    rows = []
    main_arr = arr
    for k, path in enumerate(a.timing):
        arr = json.loads((ROOT / a.arrangements[k]).read_text(encoding="utf-8")) if a.arrangements else main_arr
        timing = json.loads((SHOW_FOLDER / path).read_text(encoding="utf-8"))
        times = [(s["start_time"], s["end_time"]) for s in timing["segments"]]
        label = a.labels[k] if a.labels and k < len(a.labels) else Path(path).name.split(".")[-3] if \
            path.endswith(".snapped.timing.json") else "current"
        back = backing_lines(arr)
        sung = bool(a.sung[k]) if a.sung and k < len(a.sung) else False
        tracks = {arr["lyrics_track"]: mouth_track({"segments": [x for n, x in enumerate(timing["segments"], 1)
                                                                if n not in back]}, words, mapping, sung),
                  arr.get("backing_track"): mouth_track({"segments": [x for n, x in enumerate(timing["segments"], 1)
                                                                     if n in back]}, words, mapping, sung)}
        rows.append((label, tracks, {t: track_windows(arr, times, t) for t in TREES}))

    arr = main_arr
    tw, th = int(bw * SCALE), int(bh * SCALE)
    W = len(TREES) * (tw + GAP) + GAP + 90
    H = len(rows) * (th + GAP) + GAP + 20
    W, H = W + W % 2, H + H % 2
    font = ImageFont.load_default()
    order = sorted(TREES, reverse=True)          # tree 6 on the left, as they stand
    OUT_DIR.mkdir(exist_ok=True)
    out = OUT_DIR / f"{a.arrangement.stem}-lipsync-{a.start:g}-{a.end:g}.mp4"
    audio_in = av.open(str(SHOW_FOLDER / arr["audio"]))
    container = av.open(str(out), "w")
    vs = container.add_stream("libx264" if "libx264" in av.codecs_available else "mpeg4", rate=FPS)
    vs.width, vs.height, vs.pix_fmt = W, H, "yuv420p"
    vs.options = {"crf": "20"} if vs.codec_context.name == "libx264" else {}
    ast = container.add_stream("aac", rate=44100)
    ast.layout = "stereo"

    n_frames = int((a.end - a.start) * FPS)
    for f in range(n_frames):
        t = a.start + f / FPS
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        for r, (label, track, sing) in enumerate(rows):
            oy = GAP + r * (th + GAP)
            d.text((8, oy + th // 2), label, fill=(220, 220, 220), font=font)
            for i, tree in enumerate(order):
                ox = 90 + GAP + i * (tw + GAP)
                d.polygon([(ox + x * SCALE, oy + y * SCALE) for x, y in poly], fill=WOOD)
                on = [name for lo, hi, name in sing[tree] if lo <= t * 1000 < hi]
                lit = always | shapes[shape_at(track[on[0]], t) if on else "rest"]
                for n in nodes:
                    if n["n"] not in lit:
                        continue
                    c = COL["outline"] if n["n"] in face["outline"] else COL["eyes"] if n["n"] in always else COL["mouth"]
                    x, y = ox + n["x"] * SCALE, oy + n["y"] * SCALE
                    d.ellipse([x - DOT, y - DOT, x + DOT, y + DOT], fill=c)
                d.text((ox + tw // 2 - 4, oy + th + 2), str(tree), fill=(150, 150, 150), font=font)
        d.text((8, H - 16), f"{t:6.2f}s", fill=(200, 200, 200), font=font)
        frame = av.VideoFrame.from_image(img)
        for p in vs.encode(frame):
            container.mux(p)
    for p in vs.encode():
        container.mux(p)

    # audio: the same window of the song
    resampler = av.AudioResampler(format="fltp", layout="stereo", rate=44100)
    audio_in.seek(int(max(0, a.start - 1) / av.time_base))
    for frame in audio_in.decode(audio=0):
        ft = float(frame.pts * frame.time_base)
        if ft + frame.samples / frame.sample_rate < a.start:
            continue
        if ft > a.end:
            break
        for rf in resampler.resample(frame):
            rft = float(rf.pts * rf.time_base) if rf.pts is not None else ft
            skip = max(0, int((a.start - rft) * 44100))
            if skip:
                if skip >= rf.samples:
                    continue
                arr_ = rf.to_ndarray()[:, skip:]
                rf = av.AudioFrame.from_ndarray(arr_.copy(order="C"), format="fltp", layout="stereo")
                rf.sample_rate = 44100
            rf.pts = None
            for p in ast.encode(rf):
                container.mux(p)
    for p in ast.encode():
        container.mux(p)
    container.close()
    print("wrote", out)


if __name__ == "__main__":
    main()
