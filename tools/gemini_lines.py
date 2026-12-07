"""Voice the scenes' fixed lines (announcements, reactions) with Gemini into data/gemini-lines/.

    python -m tools.gemini_lines            # what's missing, as far as today's free quota goes
    python -m tools.gemini_lines --list     # what's there and what isn't

The add-on (viewer_messages/voice_gemini.py) uses these instead of spending its free quota (10 a day
per model) on lines that never change, and voices only the viewer's own words live. A missing line
is voiced live and kept on the Pi too, so this is a head start, not a must. Run it after 08:00 UK
(the quota resets at midnight Pacific), then `python -m tools.addon_bundle` and redeploy.
The key: GEMINI_API_KEY, or the add-on's option fetched over ssh (homeassistant).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import time

from tools.tree_layout import ROOT
from viewer_messages import scene
from viewer_messages.voice_gemini import GeminiVoice, VoiceUnavailable, line_file

OUT = ROOT / "data" / "gemini-lines"


def fixed_lines() -> list[tuple[str, str]]:
    """(character, text) for every line a scene can use apart from the message itself."""
    out = [("Holly", t) for t in scene.ANNOUNCE] + [("Ivy", scene.IVY_ANNOUNCES)]
    out += [(who, scene.speakable(t)) for who, ts in scene.REACT.items() for t in ts]
    return [(who, scene.speakable(t)) for who, t in out]


def api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "")
    if key:
        return key
    cmd = ('curl -s -H "Authorization: Bearer $SUPERVISOR_TOKEN" '
           'http://supervisor/addons/local_stair_tree_messages/info | jq -r .data.options.gemini_api_key')
    return subprocess.run(["ssh", "-o", "ConnectTimeout=8", "homeassistant", cmd],
                          capture_output=True, text=True, timeout=30).stdout.strip()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)
    cast = scene.load_cast()
    todo = [(w, t) for w, t in fixed_lines() if not (OUT / line_file(w, t)).exists()]
    if args.list:
        for w, t in fixed_lines():
            print(("  have " if (OUT / line_file(w, t)).exists() else "  MISS ") + f"{w:8} {t}")
        print(f"{len(fixed_lines()) - len(todo)} of {len(fixed_lines())} lines voiced")
        return
    if not todo:
        print("all fixed lines are voiced")
        return
    voice = GeminiVoice(api_key())
    OUT.mkdir(parents=True, exist_ok=True)
    done = 0
    for who, text in todo:
        v = cast[who]
        try:
            wav = voice.speak(text, v.gemini_voice, v.gemini_style)
        except VoiceUnavailable as e:
            print(f"stopped ({e}): {len(todo) - done} lines left for another day")
            break
        (OUT / line_file(who, text)).write_bytes(wav)
        done += 1
        print(f"{who:8} {text}")
        time.sleep(21)       # the free tier also limits requests per minute
    print(f"voiced {done}; now python -m tools.addon_bundle and redeploy the add-on")


if __name__ == "__main__":
    main()
