#!/usr/bin/env python3
"""Helpers for the Firefox extension release: write its update manifest and guard the next version.

    python3 scripts/utubot_extension_release.py updates --version VERSION --link URL --hash HEX --out updates.json
    python3 scripts/utubot_extension_release.py version-guard --version VERSION --tags-file TAGS

The functions are pure over strings and JSON so their unit tests need no network.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path

ADDON_ID = "extension@utubot.dev"
GECKO_MIN_VERSION = "140.0"
GECKO_ANDROID_MIN_VERSION = "142.0"
VERSION = re.compile(r"^\d+\.\d+\.\d+$")
TAG = re.compile(r"^utubot-ext-v(\d+\.\d+\.\d+)$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


def version_tuple(value: str) -> tuple[int, int, int]:
    text = value.strip()
    if not VERSION.match(text):
        raise ValueError(f"version must look like X.Y.Z, got {value!r}")
    return tuple(int(part) for part in text.split("."))


def tag_version(tag: str) -> tuple[int, int, int] | None:
    text = tag.strip().removeprefix("refs/tags/")
    match = TAG.match(text)
    return tuple(int(part) for part in match.group(1).split(".")) if match else None


def version_guard(version: str, tags: Iterable[str]) -> tuple[bool, str]:
    """A version is allowed only when its tag does not exist and it is higher than every extension tag."""
    current = version_tuple(version)
    existing = [parsed for parsed in (tag_version(tag) for tag in tags) if parsed is not None]
    if not existing:
        return True, f"utubot-ext-v{version} is the first extension release"
    newest = max(existing)
    if current == newest:
        return False, f"utubot-ext-v{version} already exists; releases only go forward"
    if current < newest:
        return (
            False,
            f"version {version} is not higher than the newest extension tag {'.'.join(str(part) for part in newest)}",
        )
    return True, f"utubot-ext-v{version} is higher than every existing extension tag"


def updates_manifest(version: str, update_link: str, update_hash: str) -> dict[str, object]:
    version_tuple(version)
    if not update_link.startswith("https://"):
        raise ValueError("update_link must be an HTTPS URL")
    digest = update_hash.strip().removeprefix("sha256:")
    if not SHA256.match(digest):
        raise ValueError("update_hash must be a 64-character hexadecimal SHA-256 digest")
    return {
        "addons": {
            ADDON_ID: {
                "updates": [
                    {
                        "version": version.strip(),
                        "update_link": update_link,
                        "update_hash": f"sha256:{digest}",
                        "applications": {
                            "gecko": {"strict_min_version": GECKO_MIN_VERSION},
                            "gecko_android": {"strict_min_version": GECKO_ANDROID_MIN_VERSION},
                        },
                    }
                ]
            }
        }
    }


def updates_command(args: argparse.Namespace) -> int:
    try:
        manifest = updates_manifest(args.version, args.link, args.hash)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    text = json.dumps(manifest, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


def guard_command(args: argparse.Namespace) -> int:
    tags = Path(args.tags_file).read_text(encoding="utf-8").splitlines()
    try:
        allowed, reason = version_guard(args.version, tags)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    if not allowed:
        print(reason, file=sys.stderr)
        return 1
    print(reason)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    updates = commands.add_parser("updates", help="write the Firefox update manifest")
    updates.add_argument("--version", required=True)
    updates.add_argument("--link", required=True)
    updates.add_argument("--hash", required=True)
    updates.add_argument("--out", help="write the JSON file instead of stdout")
    updates.set_defaults(run=updates_command)

    guard = commands.add_parser(
        "version-guard", help="check that a version is untagged and higher than every existing tag"
    )
    guard.add_argument("--version", required=True)
    guard.add_argument("--tags-file", required=True)
    guard.set_defaults(run=guard_command)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
