#!/usr/bin/env python3
"""The `Changelog:` line of a pull request body: one plain line for the owner, or the merge is told to fix it.

Standard library only; the rules and the parser live in `ai-backend/src/utubot/releasenotes.py`, loaded by path like
`scripts/utubot_release.py` does. Every pull request of u-tubot carries exactly one line

    Changelog: Fixed: The TV no longer loses the film position after a pause.

(`New:`, `Fixed:` or `Changed:`, then one plain sentence of what the owner can now do or no longer suffers) or, for a
change the owner cannot notice,

    Changelog: none

The release notes are built from those lines, so a missing or malformed line means a change the owner never sees. The
merge step runs this checker before it squash-merges; it never edits a body and never retries.

    --body-file PATH      read the body from a file
    (no argument)         read the body from stdin

Verdict on stdout: `changelog: ok`, `changelog: none` or `changelog: fail: <reason>` (the first check that fails, in
the rule's order). Exit 0 when the line is ok or `none`, 1 when it fails, 2 when the body cannot be read (the reason
on stderr). Reading the pull request over the forge API (`--repo`, `--pr`) is not in this slice.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

RULES_PATH = Path(__file__).resolve().parents[1] / "ai-backend" / "src" / "utubot" / "releasenotes.py"
_spec = importlib.util.spec_from_file_location("utubot_releasenotes", RULES_PATH)
RELEASENOTES = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = RELEASENOTES  # the dataclasses of the file resolve their module by name
_spec.loader.exec_module(RELEASENOTES)  # the same rules as the backend's deploy notes

CHANGELOG_LINE_RE = RELEASENOTES.CHANGELOG_LINE_RE
CHANGELOG_GROUP_RE = RELEASENOTES.CHANGELOG_GROUP_RE
CHANGELOG_LINE_MAX = RELEASENOTES.CHANGELOG_LINE_MAX
CHANGELOG_NONE = RELEASENOTES.CHANGELOG_NONE
INTERNAL_WORD_RE = RELEASENOTES.INTERNAL_WORD_RE
_group_words = [f"'{word}:'" for word in RELEASENOTES.CHANGELOG_GROUPS]
GROUP_WORDS = f"{', '.join(_group_words[:-1])} or {_group_words[-1]}"


def check(body: str) -> tuple[str, str]:
    """(verdict, reason): the verdict of the body and the first check that fails, in the rule's order."""
    lines = [match for raw in body.splitlines() if (match := CHANGELOG_LINE_RE.match(raw))]
    if not lines:
        return (
            "fail",
            "no 'Changelog:' line; add 'Changelog: New|Fixed|Changed: <plain sentence>' or 'Changelog: none'",
        )
    if len(lines) > 1:
        return "fail", f"the body has {len(lines)} 'Changelog:' lines; keep exactly one"
    rest = lines[0]["rest"]
    if rest.lower() == CHANGELOG_NONE:
        return "none", ""
    group = CHANGELOG_GROUP_RE.match(rest)
    if group is None:
        return "fail", f"the line has no {GROUP_WORDS} group"
    text = " ".join(group["text"].split())
    if not text:
        return "fail", "the sentence after the group is empty"
    if len(text) > CHANGELOG_LINE_MAX:
        return "fail", f"the sentence is {len(text)} characters, over the {CHANGELOG_LINE_MAX} cap"
    internal = INTERNAL_WORD_RE.search(text)
    if internal is not None:
        return "fail", f"the sentence contains the internal word '{internal[0]}'"
    return "ok", ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--body-file", help="a file holding the pull request body; stdin when absent")
    args = parser.parse_args(argv)
    if args.body_file:
        try:
            body = Path(args.body_file).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            print(f"changelog: cannot read {args.body_file}: {error}", file=sys.stderr)
            return 2
    else:
        body = sys.stdin.read()
    verdict, reason = check(body)
    print(f"changelog: {verdict}" if verdict != "fail" else f"changelog: fail: {reason}")
    return 1 if verdict == "fail" else 0


if __name__ == "__main__":
    raise SystemExit(main())
