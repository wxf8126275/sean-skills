"""Compile an offline, single-module Java Android app using the SDK command tools."""

import argparse
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "app/AndroidManifest.xml"
OUTPUT = ROOT / "docs/.sean"


def run(*command):
    subprocess.run(command, check=True, cwd=ROOT, timeout=60)


def compile_java(directory, sources, *extra):
    run("javac", "-encoding", "UTF-8", "--release", "8", "-d", directory, *extra, *sources)


def test(directory):
    domain = [path for path in (ROOT / "app/src").rglob("*.java") if path.name != "MainActivity.java"]
    compile_java(directory, [*domain, *sorted((ROOT / "tests").glob("*.java"))])
    package = ET.parse(MANIFEST).getroot().attrib["package"]
    run("java", "-ea", "-cp", directory, package + ".Acceptance")


def build(directory):
    sdk = Path(os.getenv("ANDROID_HOME") or os.getenv("ANDROID_SDK_ROOT") or "~/Android/Sdk").expanduser()
    platform = sdk / "platforms/android-35/android.jar"
    tools = sdk / "build-tools/35.0.0"
    if not platform.is_file() or not tools.is_dir():
        raise SystemExit(f"Android SDK 不完整，请检查 ANDROID_HOME、Platform 35、Build Tools 35.0.0。当前目录 {sdk}")
    raw = directory / "raw.apk"
    aligned = directory / "aligned.apk"
    signed = directory / "app-debug.apk"
    classes = directory / "classes"
    classes.mkdir()
    run(tools / "aapt2", "link", "-I", platform, "--manifest", MANIFEST, "-o", raw)
    compile_java(classes, sorted((ROOT / "app/src").rglob("*.java")), "-cp", platform)
    run(tools / "d8", "--min-api", "26", "--lib", platform, "--output", directory,
        *sorted(classes.rglob("*.class")))
    with zipfile.ZipFile(raw, "a") as bundle:
        for dex in sorted(directory.glob("classes*.dex")):
            bundle.write(dex, dex.name)
    run(tools / "zipalign", "4", raw, aligned)
    key = OUTPUT / "debug.p12"
    if key.is_symlink():
        raise SystemExit("调试证书路径不支持符号链接")
    if not key.exists():
        run("keytool", "-genkeypair", "-keystore", directory / key.name, "-storetype", "PKCS12",
            "-storepass", "android", "-alias", "localdebug", "-keyalg", "RSA", "-keysize", "2048",
            "-validity", "3650", "-dname", "CN=Android Debug,O=Local,C=US")
        (directory / key.name).chmod(0o600)
        (directory / key.name).replace(key)
    run(tools / "apksigner", "sign", "--ks", key, "--ks-pass", "pass:android", "--ks-key-alias",
        "localdebug", "--out", signed, aligned)
    run(tools / "apksigner", "verify", "--verbose", signed)
    run(tools / "zipalign", "-c", "4", signed)
    with zipfile.ZipFile(signed) as bundle:
        if not {"classes.dex", "AndroidManifest.xml"}.issubset(bundle.namelist()):
            raise SystemExit("APK 缺少代码或清单")
    signed.replace(OUTPUT / signed.name)
    print("APK OK", OUTPUT / signed.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["test", "build"])
    args = parser.parse_args()
    required = ("java", "javac") if args.step == "test" else ("java", "javac", "keytool")
    missing = [tool for tool in required if not shutil.which(tool)]
    if missing:
        raise SystemExit(f"未找到 JDK 工具 {', '.join(missing)}，请将 JDK 的 bin 目录加入 PATH 后重试")
    if OUTPUT.resolve() != OUTPUT:
        raise SystemExit("构建目录不支持符号链接")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT) as temporary:
        try:
            {"test": test, "build": build}[args.step](Path(temporary))
        except (OSError, subprocess.SubprocessError) as exc:
            raise SystemExit(f"Android 构建工具运行失败 {exc}") from exc


if __name__ == "__main__":
    main()
