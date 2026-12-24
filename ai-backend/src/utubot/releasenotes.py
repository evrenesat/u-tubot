"""Short, plain release notes from PR titles (squash-merge subjects).

Standard library only: `scripts/utubot_release.py` loads this file by path, so the app releases and the backend deploys follow
one set of rules.

A version gets at most MAX_LINES lines, each at most MAX_LINE_CHARS long and starting with "New:", "Fixed:" or "Changed:",
then "+ N smaller fixes". Internal work (docs, tests, CI, refactors, plans, devlog, parity/contract text, dependency bumps) is
skipped; a version with nothing left says "Maintenance only" (backend) or has no lines (app).

The source of a new release note is the `Changelog:` line a pull request body carries (the rule of `AGENTS.md`):
`parse_changelog_lines` reads it, `scripts/utubot_changelog_line.py` checks it; the title rules above stay the fallback
for pull requests without the line. `resolve` turns one squash commit into a line (its `Changelog:` line, else the title
rule through `from_title`), `fix_round` names the review rounds of a pull request and `grouped` puts the lines of a
release under New, Fixed and Changed; the release script renders them with their source.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

MAX_LINES = 6
MAX_LINE_CHARS = 90
ELLIPSIS = "..."
MIN_HEAD_CHARS = 12
MAINTENANCE_ONLY = "Maintenance only"

NEW, FIXED, CHANGED = "New", "Fixed", "Changed"
GROUP_OF_LABEL = {NEW: "features", FIXED: "fixes", CHANGED: "other"}

PR_SUFFIX_RE = re.compile(r"\s*\(#(\d+)\)\s*$")
SUBJECT_RE = re.compile(r"^(?P<type>[A-Za-z]+)(?:/(?P<scope>[^:]+))?:\s*(?P<text>.+)$")
LABELLED_RE = re.compile(r"^(New|Fixed|Changed): \S")
MORE_RE = re.compile(r"^\+ \d+ smaller fixes?$")
BULLET_PREFIX_RE = re.compile(r"^\s*[-*]\s+")

# Allow/deny table. A subject is user-visible unless one of the deny rules matches.
LABEL_OF_TYPE = {
    "feat": NEW,
    "feature": NEW,
    "add": NEW,
    "fix": FIXED,
    "bugfix": FIXED,
    "hotfix": FIXED,
}
DENY_TYPES = frozenset(
    {
        "docs", "doc", "test", "tests", "ci", "chore", "refactor", "style", "build", "perf",
        "deps", "plan", "plans", "devlog", "parity", "contract", "release", "revert", "format", "lint",
    }
)  # fmt: skip
DENY_SCOPES = frozenset(
    {
        "docs", "doc", "test", "tests", "ci", "plan", "plans", "devlog", "parity", "contract",
        "deps", "release", "workflow", "workflows", "lint", "format", "changelog", "dev",
    }
)  # fmt: skip
DENY_TEXT_RE = re.compile(
    r"\b(devlog|changelog|parity|contract|bump(?:s|ed)?|dependenc\w+|dependabot|refactor\w*|"
    r"formatting|reformat\w*|lint\w*|ruff|plans?|workflows?|ci|unit tests?|tests?)\b",
    re.IGNORECASE,
)
# A change whose files are all under these is internal, whatever its title says.
INTERNAL_PATHS = (
    "docs/", "ai/", "plans/", ".github/", "scripts/", "assets/", "ai-backend/tests/", "ai-backend/deploy/",
    "extension/tests/", "DEVLOG", "ai-backend/DEVLOG", "CHANGELOG.md", "AGENTS.md", "README.md",
)  # fmt: skip
FIX_WORDS_RE = re.compile(r"\b(fix|fixes|fixed|no longer|stops?|crash\w*|fail\w*)\b", re.IGNORECASE)
NEW_WORDS_RE = re.compile(r"^(add|adds|new|support|introduce\w*)\b", re.IGNORECASE)
SCOPE_NAMES = {"tv": "TV", "web": "web UI", "ui": "web UI", "webui": "web UI"}


def clip(text: str, room: int) -> str:
    if len(text) <= room:
        return text
    cut = text[: max(room - len(ELLIPSIS), 1)]
    cut = cut.rsplit(" ", 1)[0] if " " in cut else cut
    return cut.rstrip(" ,;:-") + ELLIPSIS


def _line(label: str, text: str, scope: str = "") -> str:
    text = " ".join(text.split()).rstrip(".")
    suffix = ""
    if scope and scope.lower() not in text.lower():
        suffix = f" ({scope})"
    head = f"{label}: "
    return head + clip(text, MAX_LINE_CHARS - len(head) - len(suffix)) + suffix


def _paths_internal(paths: Iterable[str] | None) -> bool:
    if paths is None:
        return False
    names = [p for p in paths if p]
    return bool(names) and all(p.startswith(INTERNAL_PATHS) for p in names)


def strip_pr(subject: str) -> tuple[str, int | None]:
    pr = PR_SUFFIX_RE.search(subject)
    return PR_SUFFIX_RE.sub("", subject).strip(), int(pr[1]) if pr else None


def _prose_line(text: str) -> str | None:
    """A line written as prose (an old CHANGELOG bullet): its first sentence, labelled."""
    head, sep, tail = text.partition(": ")
    if sep and len(head) < MIN_HEAD_CHARS and tail:
        text = tail
    first = re.split(r"(?<=[a-z0-9)])\.\s|: | \(", text, maxsplit=1)[0]
    first = first if len(first) >= MIN_HEAD_CHARS else text
    if DENY_TEXT_RE.search(first):
        return None
    label = FIXED if FIX_WORDS_RE.search(first) else NEW if NEW_WORDS_RE.match(first) else CHANGED
    return _line(label, first)


def to_line(subject: str, paths: Iterable[str] | None = None) -> str | None:
    """One PR title (or an older note line) as a short user-facing line; None when a user would not notice it."""
    text, _pr = strip_pr(BULLET_PREFIX_RE.sub("", subject.strip()))
    if not text or MORE_RE.match(text) or text == MAINTENANCE_ONLY:
        return None
    if _paths_internal(paths):
        return None
    if LABELLED_RE.match(text) and len(text) <= MAX_LINE_CHARS:
        return text
    match = SUBJECT_RE.match(text)
    if match and match["type"].lower() in {
        *LABEL_OF_TYPE,
        *DENY_TYPES,
        "change",
        "update",
        "improve",
    }:
        kind = match["type"].lower()
        scope = (match["scope"] or "").strip().lower().replace("/", " ").replace("-", " ")
        if kind in DENY_TYPES or scope.split(" ")[0] in DENY_SCOPES:
            return None
        body = match["text"].strip()
        if DENY_TEXT_RE.search(body):
            return None
        return _line(LABEL_OF_TYPE.get(kind, CHANGED), body, SCOPE_NAMES.get(scope, scope))
    if len(text) > MAX_LINE_CHARS or match:
        return _prose_line(text)
    if DENY_TEXT_RE.search(text):
        return None
    label = FIXED if FIX_WORDS_RE.search(text) else NEW if NEW_WORDS_RE.match(text) else CHANGED
    return _line(label, text)


# The `Changelog:` line of a pull request body (the rule of `AGENTS.md`, checked by scripts/utubot_changelog_line.py).
CHANGELOG_LINE_MAX = 140
# A stored line that carries its source keeps the author's cap, the same as the checker's (imported, not retyped).
SOURCED_LINE_MAX = CHANGELOG_LINE_MAX
CHANGELOG_NONE = "none"
CHANGELOG_GROUPS = (NEW, FIXED, CHANGED)
GROUP_BY_WORD = {word.lower(): word for word in CHANGELOG_GROUPS}
# Words a plain owner-facing sentence never names; the rule of `AGENTS.md` lists them.
INTERNAL_WORDS = ("refactor", "test", "contract", "devlog", "parity", "CI")  # fmt: skip
INTERNAL_WORD_RE = re.compile(r"\b(" + "|".join(INTERNAL_WORDS) + r")\b", re.IGNORECASE)
CHANGELOG_LINE_RE = re.compile(r"^\s*(?:[-*]\s*)?Changelog:\s*(?P<rest>.*?)\s*$", re.IGNORECASE)
CHANGELOG_GROUP_RE = re.compile(r"^(?P<group>New|Fixed|Changed):\s*(?P<text>.*)$", re.IGNORECASE)
TASK_KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,9}-\d{1,7})\b")
PR_LINE_RE = re.compile(r"^\s*PR:\s*(?P<ref>.+)$", re.IGNORECASE)


@dataclass(frozen=True)
class Line:
    """One user-facing change: its group, the plain sentence, and its source (the pull request, the owner task)."""

    group: str
    text: str
    pr: int | None = None
    task: str | None = None


def parse_changelog_lines(text: str | None) -> list[Line | None]:
    """Every `Changelog:` line of a PR or squash-commit body, in the order they appear; `None` stands for
    `Changelog: none`.

    The pull request number is read from the body's `PR: <url>` line and the owner task key from the text (the first
    one it names); both stay None when the text carries neither. A line whose group word is missing or unknown is not
    an entry: the checker names it, a release falls back to the title."""
    text = text or ""
    pr = _pr_number(text)
    task = _task_key(text)
    found: list[Line | None] = []
    for raw in text.splitlines():
        match = CHANGELOG_LINE_RE.match(raw)
        if not match:
            continue
        rest = match["rest"]
        if rest.lower() == CHANGELOG_NONE:
            found.append(None)
            continue
        group = CHANGELOG_GROUP_RE.match(rest)
        if group is None:
            continue
        sentence = " ".join(group["text"].split()).rstrip(".")
        found.append(Line(GROUP_BY_WORD[group["group"].lower()], sentence, pr, task))
    return found


def parse_changelog_line(text: str | None) -> Line | None:
    """The one `Changelog:` line of a PR or squash-commit body; None when there is no such line (the caller falls
    back to the title)."""
    lines = parse_changelog_lines(text)
    return lines[0] if lines else None


def plain_line(line: Line | None) -> str:
    """The line as the owner reads it, "<Group>: <text>"; empty for a `none` line."""
    return f"{line.group}: {line.text}" if line is not None else ""


def _pr_number(text: str) -> int | None:
    """The pull request number of a body: the last number of its `PR: <url>` line."""
    for raw in text.splitlines():
        match = PR_LINE_RE.match(raw)
        if match:
            numbers = re.findall(r"\d+", match["ref"])
            if numbers:
                return int(numbers[-1])
    return None


def _task_key(text: str) -> str | None:
    """The owner task key the text names (`UTB-1325`), the first one when it names several."""
    match = TASK_KEY_RE.search(text)
    return match[1] if match else None


# The review rounds of a pull request land as their own squash commits ("Review fixes for PR 650 (UTB-1129)",
# "Fix review of PR 650"); one feature and its review rounds stay one line in the owner's words.
FIX_ROUND_RE = re.compile(r"\bReview fixes for PR\s+(?P<pr>\d{1,7})\b", re.IGNORECASE)
FIX_REVIEW_RE = re.compile(r"\bFix review of PR\s+(?P<pr>\d{1,7})\b", re.IGNORECASE)


def fix_round(subject: str | None) -> int | None:
    """The pull request a review-round subject reviews, or None when the subject is not one."""
    for pattern in (FIX_ROUND_RE, FIX_REVIEW_RE):
        match = pattern.search(subject or "")
        if match:
            return int(match["pr"])
    return None


def from_title(subject: str) -> Line | None:
    """A commit without a `Changelog:` line: today's title rule on its subject as a line, with the pull request and
    the task the subject names."""
    line = to_line(subject)
    if line is None:
        return None
    group, _, text = line.partition(": ")
    return Line(group, text, strip_pr(subject)[1], _task_key(subject))


def resolve(message: str) -> Line | None:
    """One squash commit as a notes line: its `Changelog:` line when the body carries one, its title when it does not.

    `Changelog: none` and a review round without a line of its own give None, so the commit leaves the notes: a review
    round is merged into the line of the pull request it reviews when that pull request is in the same release, and
    dropped when it is not, so a feature and its review rounds stay one line. The pull request number comes from the
    body's `PR:` line or the subject's `(#N)` suffix; the task key from the first one the message names."""
    subject, _, body = message.partition("\n")
    pr = _pr_number(message)
    if pr is None:
        pr = strip_pr(subject)[1]
    task = _task_key(message)
    found = parse_changelog_lines(body)
    if found:
        line = found[0]
        if line is None:
            return None
        return Line(line.group, line.text, pr, task)
    if fix_round(subject) is not None:
        return None
    line = from_title(subject)
    return None if line is None else Line(line.group, line.text, pr, task)


def grouped(lines: Iterable[Line]) -> list[Line]:
    """The lines under New, Fixed and Changed, in that order, each group in the order the commits came; the same plain
    line twice is one line. No cap and no "+ N smaller fixes": a release lists every line it has."""
    order = {group: index for index, group in enumerate(CHANGELOG_GROUPS)}
    seen: set[str] = set()
    out: list[Line] = []
    for line in sorted(lines, key=lambda item: order.get(item.group, len(order))):
        text = plain_line(line)
        if text in seen:
            continue
        seen.add(text)
        out.append(line)
    return out


def cap(lines: Iterable[str]) -> list[str]:
    """Drop duplicates, keep MAX_LINES lines, count the rest."""
    unique = list(dict.fromkeys(lines))
    if len(unique) <= MAX_LINES:
        return unique
    rest = len(unique) - MAX_LINES
    return [*unique[:MAX_LINES], f"+ {rest} smaller {'fix' if rest == 1 else 'fixes'}"]


def summarize(subjects: Iterable[tuple[str, Iterable[str] | None]] | Iterable[str]) -> list[str]:
    """Short lines for a list of PR titles (each optionally paired with its changed paths), newest first."""
    lines: list[str] = []
    for item in subjects:
        subject, paths = (item, None) if isinstance(item, str) else item
        line = to_line(subject, paths)
        if line:
            lines.append(line)
    return cap(lines)


def normalize(lines: Iterable[str]) -> list[str]:
    """Stored note lines in the short form (idempotent: short lines stay as they are)."""
    lines = list(lines)
    kept = [line for line in lines if not MORE_RE.match(line.strip())]
    previous_more = [line.strip() for line in lines if MORE_RE.match(line.strip())]
    result = summarize(kept)
    if previous_more and len(result) <= MAX_LINES:
        result.append(previous_more[0])
    return result


def group_of(line: str) -> str:
    return GROUP_OF_LABEL.get(line.split(":", 1)[0], "other")


def as_changes(
    lines: Iterable[str],
    sources: Iterable[dict | None] | None = None,
    *,
    empty_means_maintenance: bool = False,
) -> list[dict]:
    """The stored shape of note lines: {"group", "text", "pr"}, plus "task" and "pr_url" when `sources` is given
    (parallel to `lines`): the two keys are then present on every change, null when the line's source does not
    carry them, so a sourced row is told from an unsourced one even when the release knows no task and no PR url."""
    lines = list(lines) or ([MAINTENANCE_ONLY] if empty_means_maintenance else [])
    given = sources is not None
    sources = list(sources) if sources else []
    out: list[dict] = []
    for index, line in enumerate(lines):
        change: dict = {"group": group_of(line), "text": line, "pr": None}
        if given:
            change["task"] = None
            change["pr_url"] = None
        source = sources[index] if index < len(sources) else None
        if isinstance(source, dict):
            pr = source.get("pr")
            if isinstance(pr, int) and not isinstance(pr, bool):
                change["pr"] = pr
            task = source.get("task")
            if isinstance(task, str) and task:
                change["task"] = task
            url = source.get("pr_url")
            if isinstance(url, str) and url:
                change["pr_url"] = url
        out.append(change)
    return out
