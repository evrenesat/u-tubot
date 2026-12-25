#!/usr/bin/env python3
"""The preview build's packaged manifest keeps its own provider authority; needs the Android SDK and Gradle.

    python3 scripts/check_preview_manifest.py

Runs `:smarttubetv:processStutubotDebugManifestForPackage` with `-PappIdSuffix=.preview` and asserts every packaged
manifest declares the package and the search provider authority `dev.utubot.tv.preview` and none keeps the main
manifest's `org.smarttube` literal authority: provider authorities are unique per device, so a preview that shared
the release app's one is refused with INSTALL_FAILED_CONFLICTING_PROVIDER and cannot install beside it. The plain
build takes the same authority from the same `${applicationId}` manifest (scripts/tests/test_preview_authority.py).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFESTS = ROOT / "smarttubetv" / "build" / "intermediates" / "packaged_manifests" / "stutubotDebug" / "processStutubotDebugManifestForPackage"
APP_ID = "dev.utubot.tv.preview"
LITERAL = 'android:authorities="org.smarttube"'


def build_preview_manifest() -> None:
    done = subprocess.run(
        [
            "./gradlew", "--no-daemon", "--console=plain",
            ":smarttubetv:processStutubotDebugManifestForPackage",
            "-PappIdSuffix=.preview",
        ],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if done.returncode != 0:
        print(done.stdout[-4000:])
        raise SystemExit(f"the preview manifest build failed with exit code {done.returncode}")


def packaged_manifests() -> list[Path]:
    found = sorted(MANIFESTS.glob("*/AndroidManifest.xml"))
    if not found:
        raise SystemExit(f"no packaged manifest under {MANIFESTS}")
    return found


def check(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    errors = []
    if f'package="{APP_ID}"' not in text:
        errors.append(f"{path}: no package=\"{APP_ID}\"")
    if f'android:authorities="{APP_ID}"' not in text:
        errors.append(f"{path}: no provider authority \"{APP_ID}\"")
    if LITERAL in text:
        errors.append(f'{path}: keeps the literal authority {LITERAL}, which collides with the release app')
    return errors


def main() -> int:
    build_preview_manifest()
    errors = [error for path in packaged_manifests() for error in check(path)]
    for error in errors:
        print(error)
    print(f"check_preview_manifest: {'fail' if errors else 'pass'} ({len(packaged_manifests())} manifests)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())