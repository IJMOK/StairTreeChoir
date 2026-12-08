"""Put the Kokoro voice model on the message phone (the app speaks the characters' lines with it).

    python -m tools.phone_voice_model

Downloads kokoro-multi-lang-v1_0 (sherpa-onnx's tts-models release, ~330 MB, Apache-2.0) once
into phone-app/libs/ (gitignored), unpacks it, and adb-pushes it to the app's own folder,
Android/data/uk.stairtree.inbox/files/kokoro/. Install the app first (python -m tools.build_phone_app
--install), so the folder belongs to it.
"""

from __future__ import annotations

import os
import subprocess
import tarfile
import urllib.error
import urllib.request
from pathlib import Path

from tools.build_phone_app import LIBS

NAME = "kokoro-multi-lang-v1_0"   # the full model (Rob, 5 Dec 2026): the int8 one whines at 4.8 kHz
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{NAME}.tar.bz2"
PHONE_DIR = "/sdcard/Android/data/uk.stairtree.inbox/files/kokoro"
NEEDED = ("model.onnx", "voices.bin", "tokens.txt", "lexicon-gb-en.txt", "espeak-ng-data", "dict")


def adb() -> str:
    return os.environ.get("ADB") or str(next(Path(os.environ["LOCALAPPDATA"]).glob(
        "Microsoft/WinGet/Packages/Google.PlatformTools*/platform-tools/adb.exe")))


def main() -> None:
    LIBS.mkdir(parents=True, exist_ok=True)
    model = LIBS / NAME
    if not all((model / n).exists() for n in NEEDED):
        archive = LIBS / f"{NAME}.tar.bz2"
        for _ in range(3):   # GitHub's CDN sometimes drops big downloads part-way
            try:
                urllib.request.urlretrieve(URL, archive)
                break
            except urllib.error.ContentTooShortError:
                print("  download cut short, retrying")
        with tarfile.open(archive) as t:
            t.extractall(LIBS, filter="data")
        missing = [n for n in NEEDED if not (model / n).exists()]
        if missing:
            raise SystemExit(f"model incomplete: {missing}")
    subprocess.run([adb(), "shell", "mkdir", "-p", PHONE_DIR], check=True)
    subprocess.run([adb(), "push", f"{model}/.", PHONE_DIR + "/"], check=True)
    print(f"Kokoro model on the phone at {PHONE_DIR}")


if __name__ == "__main__":
    main()
