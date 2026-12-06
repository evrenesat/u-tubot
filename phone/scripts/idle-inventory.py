"""Regenerates phone/app/src/test/resources/idle-inventory.txt from the source trees.

Run from the repository root after a change that adds or removes a background loop:
    python3 phone/scripts/idle-inventory.py
Existing comments are kept; a new entry gets "# NEW: say what it is and when it stops", which
IdleCostGuardTest and phone-idle.test.mjs refuse until it is replaced. Same rules as the tests.
"""

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
PHONE_SRC = ROOT / "phone/app/src/main/java"
PAGE_SRC = ROOT / "ai-backend/src/utubot/web/ui/js/phone"
INVENTORY = ROOT / "phone/app/src/test/resources/idle-inventory.txt"

KOTLIN_PROBES = [
    ("while (true)", re.compile(r"\bwhile\s*\(\s*true\s*\)"), False),
    ("PeriodicWorkRequestBuilder", re.compile(r"\bPeriodicWorkRequestBuilder\b"), False),
    ("AlarmManager", re.compile(r"\bAlarmManager\b"), False),
    ("WakeLock", re.compile(r"\bWakeLock\b"), False),
    ("registerReceiver", re.compile(r"\bregisterReceiver\b"), False),
    ("Timer(", re.compile(r"\bTimer\("), False),
    ("postDelayed", re.compile(r"\bpostDelayed\b"), False),
    ("delay(", re.compile(r"\bdelay\("), True),
]
PAGE_PROBES = [
    ("setInterval", re.compile(r"\bsetInterval\b"), False),
    ("wait_ms", re.compile(r"\bwait_ms\b"), False),
    ("EventSource", re.compile(r"\bEventSource\b"), False),
    ("WebSocket", re.compile(r"\bWebSocket\b"), False),
    ("setTimeout(", re.compile(r"\bsetTimeout\("), True),
]
LOOP_WORDS = re.compile(r"\b(while|for|do)\b")


def scan_file(path, probes, skip_prefix):
    counts = {}
    stack = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        code = raw.split("//", 1)[0].strip()
        opens_loop = bool(LOOP_WORDS.search(code))
        in_loop = opens_loop or any(stack)
        if not (skip_prefix and code.startswith(skip_prefix)):
            for name, rx, needs_loop in probes:
                if rx.search(code) and (in_loop or not needs_loop):
                    counts[name] = counts.get(name, 0) + 1
        for ch in code:
            if ch == "{":
                stack.append(opens_loop)
            elif ch == "}" and stack:
                stack.pop()
    return counts


def scan_tree(base, suffix, probes, skip_prefix):
    found = {}
    for path in sorted(base.rglob("*" + suffix)):
        rel = path.relative_to(base).as_posix() if base != PAGE_SRC else path.name
        for name, n in scan_file(path, probes, skip_prefix).items():
            found[(rel, name)] = n
    return found


def scan_all():
    entries = {}
    for (rel, name), n in scan_tree(PHONE_SRC, ".kt", KOTLIN_PROBES, "import ").items():
        entries[("phone", rel, name)] = n
    for (rel, name), n in scan_tree(PAGE_SRC, ".js", PAGE_PROBES, "").items():
        entries[("page", rel, name)] = n
    return entries


def read_comments():
    comments = {}
    if not INVENTORY.exists():
        return comments
    pending = ""
    for line in INVENTORY.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            pending = line[1:].strip()
        elif line.strip():
            domain, rel, name, _ = line.split("|")
            comments[(domain, rel, name)] = pending
            pending = ""
    return comments


def main():
    entries = scan_all()
    old = read_comments()
    lines = [
        "# Background loops of the phone app (phone) and the phone page (page): file | probe | count.",
        "# Each entry has a comment line above it: what it is and when it stops. Regenerate with",
        "# python3 phone/scripts/idle-inventory.py after a change that adds or removes a loop.",
        "",
    ]
    for key in sorted(entries):
        comment = old.get(key) or "NEW: say what it is and when it stops"
        lines.append("# " + comment)
        domain, rel, name = key
        lines.append(f"{domain}|{rel}|{name}|{entries[key]}")
    INVENTORY.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(entries)} entries to {INVENTORY.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
