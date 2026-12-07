"""Copy the viewer_messages package into the add-on folder, ready to copy to the Pi 5's /addons.

    python -m tools.addon_bundle

Home Assistant builds an add-on from its own folder only, so the package has to sit inside it.
The copy is gitignored; viewer_messages/ at the repo root is the master. data/voices.json goes
in with it (the characters' voices), and data/gemini-lines/ (fixed lines voiced by Gemini).
"""

from __future__ import annotations

import shutil

from tools.tree_layout import ROOT

SRC = ROOT / "viewer_messages"
ADDON = ROOT / "ha-addon" / "stair_tree_messages"


def main() -> None:
    dest = ADDON / "viewer_messages"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(SRC, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy(ROOT / "data" / "voices.json", dest / "voices.json")   # the characters' voices (scene.py)
    lines = ROOT / "data" / "gemini-lines"            # the fixed lines in Gemini voices (voice_gemini.py)
    if lines.exists():
        shutil.copytree(lines, dest / "gemini-lines")
    print(f"copied {SRC.name}/ into {dest.relative_to(ROOT)}; now copy {ADDON.relative_to(ROOT)} to /addons on the Pi 5")


if __name__ == "__main__":
    main()
