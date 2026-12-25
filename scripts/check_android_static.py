#!/usr/bin/env python3
"""Android checks that need no SDK: Java files parse, resource and manifest XML files are well formed.

    python3 scripts/check_android_static.py --all
    python3 scripts/check_android_static.py FILE...

It does not compile anything and runs no unit test. Kotlin files, symbols, resources ids and the unit tests
need the Android SDK and Gradle (`scripts/check.sh --heavy` on a host that has them).
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_PARTS = ("exoplayer-amzn", "node_modules", "build/", "dist/")
JAVAC_PARSE_ONLY = ("-proc:none", "-XDshould-stop.ifNoError=PARSE", "-XDshould-stop.ifError=PARSE")
EXIT_FAIL = 1


def wanted(rel: str) -> str | None:
    """'java' or 'xml' for a file this check reads, else None."""
    if any(part in rel for part in SKIP_PARTS):
        return None
    if rel.endswith(".java"):
        return "java"
    if rel.endswith(".xml") and ("/res/" in rel or rel.endswith("AndroidManifest.xml")):
        return "xml"
    return None


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, check=True)
    return out.stdout.splitlines()


def check_xml(paths: list[str]) -> list[str]:
    errors = []
    for rel in paths:
        try:
            ET.parse(ROOT / rel)
        except (ET.ParseError, OSError) as exc:
            errors.append(f"{rel}: {exc}")
    return errors


def check_java(paths: list[str], run=subprocess.run, which=shutil.which) -> list[str]:
    if not paths:
        return []
    if which("javac") is None:
        return ["javac is not installed: the Java files were not parsed"]
    with tempfile.TemporaryDirectory() as out:
        done = run(["javac", *JAVAC_PARSE_ONLY, "-d", out, *paths], cwd=ROOT, capture_output=True, text=True)
    return [] if done.returncode == 0 else done.stderr.strip().splitlines()[-40:]


def main(argv: list[str]) -> int:
    names = tracked_files() if argv == ["--all"] else argv
    java = [n for n in names if wanted(n) == "java" and (ROOT / n).exists()]
    xml = [n for n in names if wanted(n) == "xml" and (ROOT / n).exists()]
    errors = check_xml(xml) + check_java(java)
    print(f"android static: {len(java)} Java files parsed, {len(xml)} XML files read")
    print("android static: NOT checked here: Kotlin, symbols, resource ids, the unit tests (they need the Android SDK)")
    for line in errors:
        print(line)
    return EXIT_FAIL if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
