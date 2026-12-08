"""Build the message phone's relay app (phone-app/) into phone-app/build/stairtree-inbox.apk.

    python -m tools.build_phone_app [--install]

No Gradle or Android Studio: aapt2 -> javac -> d8 -> zipalign -> apksigner, straight from the SDK.
Needs a JDK 17+ (JAVA_HOME, else the Microsoft OpenJDK 21 winget install) and an Android SDK
(ANDROID_HOME, else C:/Users/User/Android/sdk) with platforms/android-36 and build-tools/36.1.0.
Signs with a private key kept outside the repo (~/.android/stairtree-inbox.jks): keep it, or
the phone will refuse updates over the installed app. --install also installs it over adb.

Speech is Kokoro, run on the phone by sherpa-onnx (k2-fsa, Apache-2.0): its AAR and the Kotlin
standard library it needs are downloaded once into phone-app/libs/ (gitignored), checked against the
hashes below. The Kokoro model itself (~150 MB) is not in the APK: tools/phone_voice_model.py pushes it.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path

from tools.tree_layout import ROOT

APP = ROOT / "phone-app"
BUILD = APP / "build"
OUT = BUILD / "stairtree-inbox.apk"
PLATFORM = "android-36"
BUILD_TOOLS = "36.1.0"
MIN_SDK, TARGET_SDK = 33, 36
VERSION_CODE, VERSION_NAME = 1, "0.1"
LIBS = APP / "libs"
DEPS = {   # file -> (url, sha256)
    "sherpa-onnx-2.0.3.aar": (
        "https://github.com/k2-fsa/sherpa-onnx/releases/download/v2.0.3/sherpa-onnx-2.0.3.aar",
        "4c766e2e74c9d33d595338c21fe3b305c73ba45d47e96a235675c33142a2ec50"),
    "kotlin-stdlib-2.1.21.jar": (
        "https://repo1.maven.org/maven2/org/jetbrains/kotlin/kotlin-stdlib/2.1.21/kotlin-stdlib-2.1.21.jar",
        "263bdc679e1f62012db7b091796279b6d71cf36f4797a98ff1ace05835f201c8"),
}
ABI = "arm64-v8a"   # the Pixel 8a
KEYSTORE = Path.home() / ".android" / "stairtree-inbox.jks"
KEY_PASS = "stairtree"   # a private sideload key, like a debug key; the file itself is the secret


def java_home() -> Path:
    if os.environ.get("JAVA_HOME") and (Path(os.environ["JAVA_HOME"]) / "bin" / "javac.exe").exists():
        return Path(os.environ["JAVA_HOME"])
    found = sorted(Path("C:/Program Files/Microsoft").glob("jdk-2*"))
    if not found:
        raise SystemExit("no JDK 17+ found: set JAVA_HOME")
    return found[-1]


def sdk() -> Path:
    return Path(os.environ.get("ANDROID_HOME", "C:/Users/User/Android/sdk"))


def fetch_deps() -> tuple[list[Path], list[tuple[Path, str]]]:
    """(jars for javac/d8, [(native .so, its path in the APK)]), downloading and checking once."""
    LIBS.mkdir(parents=True, exist_ok=True)
    for name, (url, sha) in DEPS.items():
        f = LIBS / name
        if not f.exists() or hashlib.sha256(f.read_bytes()).hexdigest() != sha:
            print(f"  downloading {name}")
            urllib.request.urlretrieve(url, f)
            if hashlib.sha256(f.read_bytes()).hexdigest() != sha:
                f.unlink()
                raise SystemExit(f"{name}: wrong checksum")
    aar_dir = LIBS / "sherpa-onnx"
    if not (aar_dir / "classes.jar").exists():
        with zipfile.ZipFile(LIBS / "sherpa-onnx-2.0.3.aar") as z:
            z.extractall(aar_dir)
    jars = [aar_dir / "classes.jar", LIBS / "kotlin-stdlib-2.1.21.jar"]
    natives = [(so, f"lib/{ABI}/{so.name}") for so in sorted((aar_dir / "jni" / ABI).glob("*.so"))]
    return jars, natives


def run(cmd: list, env: dict) -> None:
    print("  " + " ".join(str(c) for c in cmd[:3]) + " ...")
    subprocess.run([str(c) for c in cmd], check=True, env=env)


def build() -> Path:
    jdk, sdk_root = java_home(), sdk()
    bt = sdk_root / "build-tools" / BUILD_TOOLS
    android_jar = sdk_root / "platforms" / PLATFORM / "android.jar"
    env = dict(os.environ, JAVA_HOME=str(jdk), PATH=f"{jdk / 'bin'}{os.pathsep}{os.environ['PATH']}")
    if BUILD.exists():
        shutil.rmtree(BUILD)
    (BUILD / "gen").mkdir(parents=True)
    (BUILD / "classes").mkdir()
    (BUILD / "dex").mkdir()

    run([bt / "aapt2.exe", "compile", "--dir", APP / "res", "-o", BUILD / "res.zip"], env)
    run([bt / "aapt2.exe", "link", "-I", android_jar, "--manifest", APP / "AndroidManifest.xml",
         "--min-sdk-version", MIN_SDK, "--target-sdk-version", TARGET_SDK,
         "--version-code", VERSION_CODE, "--version-name", VERSION_NAME,
         "--java", BUILD / "gen", "-o", BUILD / "base.apk", BUILD / "res.zip"], env)
    jars, natives = fetch_deps()
    sources = sorted((APP / "src").rglob("*.java")) + sorted((BUILD / "gen").rglob("*.java"))
    run([jdk / "bin" / "javac.exe", "--release", "17", "-Xlint:-options", "-encoding", "UTF-8",
         "-classpath", os.pathsep.join(str(x) for x in [android_jar, *jars]), "-d", BUILD / "classes", *sources], env)
    # --release 17 checks against the JDK's own API; android.jar on the classpath supplies Android's
    classes = sorted((BUILD / "classes").rglob("*.class"))
    run([bt / "d8.bat", "--release", "--min-api", MIN_SDK, "--lib", android_jar,
         "--output", BUILD / "dex", *classes, *jars], env)
    with zipfile.ZipFile(BUILD / "base.apk", "a", zipfile.ZIP_DEFLATED) as z:
        for dex in sorted((BUILD / "dex").glob("classes*.dex")):
            z.write(dex, dex.name)
        for so, arc in natives:   # stored, so zipalign -p page-aligns them and Android maps them in place
            z.write(so, arc, compress_type=zipfile.ZIP_STORED)
    run([bt / "zipalign.exe", "-p", "-f", "4", BUILD / "base.apk", BUILD / "aligned.apk"], env)

    if not KEYSTORE.exists():
        KEYSTORE.parent.mkdir(parents=True, exist_ok=True)
        run([jdk / "bin" / "keytool.exe", "-genkeypair", "-keystore", KEYSTORE, "-alias", "inbox",
             "-keyalg", "RSA", "-keysize", "3072", "-validity", "10000", "-storepass", KEY_PASS,
             "-keypass", KEY_PASS, "-dname", "CN=Stair Tree Inbox"], env)
    run([bt / "apksigner.bat", "sign", "--ks", KEYSTORE, "--ks-pass", f"pass:{KEY_PASS}",
         "--ks-key-alias", "inbox", "--out", OUT, BUILD / "aligned.apk"], env)
    run([bt / "apksigner.bat", "verify", OUT], env)
    print(f"built {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")
    return OUT


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--install", action="store_true", help="install on the phone over adb")
    args = ap.parse_args()
    apk = build()
    if args.install:
        adb = os.environ.get("ADB") or str(next(Path(os.environ["LOCALAPPDATA"]).glob(
            "Microsoft/WinGet/Packages/Google.PlatformTools*/platform-tools/adb.exe")))
        subprocess.run([adb, "install", "-r", str(apk)], check=True)


if __name__ == "__main__":
    main()
