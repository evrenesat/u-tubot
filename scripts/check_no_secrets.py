#!/usr/bin/env python3
"""The last pull request template box: no test or check contacts YouTube; no host, token or key in the tree.

    python3 scripts/check_no_secrets.py FILE...

Scans only the files it is given (the check run passes the changed ones), so it stays quick. Fails on:

* a test or check file that names a real YouTube host (escaped in this script's own patterns so they never match),
* a literal public IP address, a long base64 or hex string after `token`, `key`, `secret` or `password`,
  an `AKIA...` access key id or a `-----BEGIN ... PRIVATE KEY-----` block, in any file.

Known harmless matches go in scripts/check_allowlist.txt, one regex per line with a reason after `::`.
Standard library only.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ALLOWLIST_PATH = Path(__file__).resolve().parent / "check_allowlist.txt"
MAX_FILE_BYTES = 2_000_000

YOUTUBE_HOST = re.compile(r"youtube\.com|youtu\.be|googlevideo\.com")
SECRET_VALUE = re.compile(r"(?i)\b(token|key|secret|password)[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9+/=-]{24,})")
AWS_KEY_ID = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
PEM_KEY = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
IP_ADDRESS = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


def is_test_or_check(path: str) -> bool:
    parts = Path(path).parts
    if any(part in ("test", "tests") for part in parts):
        return True
    base = parts[-1].lower()
    return "test" in base or base.startswith("check")


def is_public_ip(host: str) -> bool:
    parts = host.split(".")
    if len(parts) != 4 or any(not p.isdigit() or int(p) > 255 for p in parts):
        return False
    first, second = int(parts[0]), int(parts[1])
    if first in (0, 10, 127):
        return False
    if (first, second) in ((169, 254), (192, 168)):
        return False
    return not (first == 172 and 16 <= second <= 31)


def load_allowlist(path=ALLOWLIST_PATH) -> list[tuple[re.Pattern, str]]:
    """(pattern, reason) per line of the allowlist; every line carries a reason after `::`."""
    entries: list[tuple[re.Pattern, str]] = []
    if not Path(path).exists():
        return entries
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        pattern, _, reason = line.partition("::")
        if not reason.strip():
            raise SystemExit(f"check_no_secrets: allowlist line needs a reason after '::': {line}")
        entries.append((re.compile(pattern.strip()), reason.strip()))
    return entries


def _allowed(line: str, allowlist) -> bool:
    return any(pattern.search(line) for pattern, _reason in allowlist)


def scan_text(path: str, text: str, allowlist=()) -> list[str]:
    findings: list[str] = []

    def add(lineno: int, rule: str, match: str) -> None:
        line = f"{path}:{lineno}: {rule}: {match.strip()}"
        if not _allowed(line, allowlist) and not _allowed(match, allowlist):
            findings.append(line)

    test_file = is_test_or_check(path)
    for lineno, line in enumerate(text.splitlines(), start=1):
        if test_file:
            for host in YOUTUBE_HOST.finditer(line):
                add(lineno, "YouTube host in a test or check file", host.group(0))
        for match in SECRET_VALUE.finditer(line):
            value = match.group(2)
            if any(c.isdigit() for c in value) and len(set(value)) > 1:
                add(lineno, "long secret-like value", match.group(0)[:80])
        for pattern, rule in ((AWS_KEY_ID, "AWS access key id"), (PEM_KEY, "private key block")):
            for match in pattern.finditer(line):
                add(lineno, rule, match.group(0)[:80])
        for match in IP_ADDRESS.finditer(line):
            if is_public_ip(match.group(0)):
                add(lineno, "public IP address", match.group(0))
    return findings


def scan_files(root, files, allowlist=()) -> list[str]:
    findings: list[str] = []
    for name in files:
        path = Path(root) / name
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if not raw or b"\0" in raw[:8000] or len(raw) > MAX_FILE_BYTES:
            continue
        findings += scan_text(name, raw.decode("utf-8", errors="replace"), allowlist)
    return findings


def main(argv: list[str], root=Path("."), allowlist_path=ALLOWLIST_PATH) -> int:
    allowlist = load_allowlist(allowlist_path)
    findings = scan_files(root, argv, allowlist)
    for finding in findings:
        print(finding)
    if findings:
        print(f"no-secrets: {len(findings)} finding(s) in {len(argv)} file(s); fix them or allow the line in scripts/check_allowlist.txt with a reason")
        return 1
    print(f"no-secrets: {len(argv)} file(s) clean")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))