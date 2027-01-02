"""The two version histories behind GET /v1/changelog: app releases (from the release sync) and backend deploys."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from . import buildinfo, releasenotes
from .db import Database

CORRECTIONS_PATH = Path(__file__).with_name("changelog_corrections.json")

KINDS = ("app", "backend")
POLISH_TIMEOUT_S = 2.0
POLISH_PROMPT = (
    "Rewrite these release notes in plain words for people who use a TV app. Keep every line, its order and its leading label "
    "(New:, Fixed: or Changed:), at most {chars} characters per line, no new facts, no extra lines. Answer with the lines only."
)
DEFAULT_LIMIT = 50
MAX_LIMIT = 200


def _entry(row) -> dict:
    try:
        changes = json.loads(row["changes"])
    except json.JSONDecodeError:
        changes = []
    return {
        "kind": row["kind"],
        "version": row["version"],
        "at": row["at"],
        "commit": row["commit_sha"],
        "changes": changes,
    }


def history(db: Database, kind: str, limit: int = DEFAULT_LIMIT) -> list[dict]:
    """Newest first."""
    limit = max(1, min(limit, MAX_LIMIT))
    rows = db.all(
        "SELECT * FROM changelog WHERE kind=? ORDER BY at DESC, rowid DESC LIMIT ?", [kind, limit]
    )
    return [_entry(row) for row in rows]


def record_deploy(db: Database, build: buildinfo.Build, now: float | None = None) -> bool:
    """Record the running build unless the last recorded deploy already is this commit. True when a row was added."""
    last = db.one(
        "SELECT commit_sha, version FROM changelog WHERE kind='backend' ORDER BY at DESC, rowid DESC LIMIT 1"
    )
    if last is not None and (
        last["commit_sha"] == build.commit and last["version"] == build.version
    ):
        return False
    previous = last["commit_sha"] if last else ""
    changes = buildinfo.changes_between(build.root, previous, build.commit)
    added = db.execute_rc(
        "INSERT OR IGNORE INTO changelog(kind, version, at, commit_sha, changes) VALUES('backend', ?, ?, ?, ?)",
        [build.version, now if now is not None else time.time(), build.commit, json.dumps(changes)],
    )
    return added > 0


def _correction_is_wellformed(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    line = entry.get("line")
    if line is not None and not (
        isinstance(line, dict)
        and isinstance(line.get("group"), str)
        and isinstance(line.get("text"), str)
    ):
        return False
    was = entry.get("was") or []
    return isinstance(was, list) and all(isinstance(text, str) for text in was)


def load_corrections(path: Path | None = None) -> dict[int, dict]:
    """The committed corrections of app release lines, by pull request number; empty when the file is missing or broken.

    A malformed entry is skipped with a warning and the rest still load: one bad row never stops the history."""
    log = logging.getLogger(__name__)
    try:
        data = json.loads((path or CORRECTIONS_PATH).read_text(encoding="utf-8"))
        prs = data.get("prs")
    except (OSError, ValueError, AttributeError):
        log.info("changelog corrections not loaded", exc_info=True)
        return {}
    if not isinstance(prs, dict):
        log.info("changelog corrections not loaded: the file holds no prs object")
        return {}
    out: dict[int, dict] = {}
    for pr, entry in prs.items():
        try:
            number = int(pr)
        except ValueError:
            log.warning("changelog correction %r is not a pull request number, skipped", pr)
            continue
        if not _correction_is_wellformed(entry):
            log.warning("changelog correction %s is malformed, skipped", pr)
            continue
        out[number] = entry
    return out


def _correction_text(line: dict) -> str:
    return f"{line['group']}: {line['text']}"


# The source suffix a stored line made from a release body carries: " (PR 886, UTB-2000)", the release page's
# own form, a markdown link one too. The number inside is the line's pull request.
BODY_SOURCE_RE = re.compile(r"\s*\((?P<inner>(?:\[[^\]]*\]\([^)]*\)|[^()])*)\)\s*$")
BODY_PR_RE = re.compile(r"\bPR\s+(?P<pr>\d+)\b")


def _change_source(change: dict) -> tuple[int | None, str]:
    """(pull request, text) of a stored change: a line that never learned its pull request carries it as the
    release body's source suffix, read here so a correction finds the line it corrects."""
    text = str(change.get("text", ""))
    pr = change.get("pr")
    if isinstance(pr, int) and not isinstance(pr, bool):
        return pr, text
    match = BODY_SOURCE_RE.search(text)
    if match:
        found = BODY_PR_RE.search(match["inner"])
        if found:
            return int(found["pr"]), text
    return None, text


def apply_corrections(
    version: str, changes: list[dict], corrections: dict[int, dict] | None = None
) -> list[dict]:
    """An app release's stored changes with the committed corrections applied; idempotent.

    A change belongs to a correction by its pull request number — the release body's "(PR N, UTB-M)" source suffix
    counts as one — or, when the stored row never learned its pull request, by the line the old title rule gave
    (`was`), which only counts for the release the correction names: the same old line in two releases is each
    release's own. A null line drops the change; a line replaces it. A correction that names this version and
    matches no stored change adds its line, so a release that dropped the change learns it. The corrected changes
    carry the source keys, so a later rebuild leaves them as they are."""
    corrections = load_corrections() if corrections is None else corrections
    if not corrections:
        return changes
    out = list(changes)
    for pr, entry in sorted(corrections.items()):
        line = entry.get("line")
        was = set(entry.get("was") or [])
        own_version = entry.get("version") == version
        hits = []
        for index, change in enumerate(out):
            if not isinstance(change, dict):
                continue
            change_pr, change_text = _change_source(change)
            if change_pr == pr or (own_version and change_pr is None and change_text in was):
                hits.append(index)
        if not isinstance(line, dict):
            out = [change for index, change in enumerate(out) if index not in hits]
            continue
        text = _correction_text(line)
        fresh = {
            "group": releasenotes.group_of(text),
            "text": text,
            "pr": pr,
            "task": None,
            "pr_url": None,
        }
        if hits:
            first = out[hits[0]]
            fresh["task"] = first.get("task") if isinstance(first, dict) else None
            fresh["pr_url"] = first.get("pr_url") if isinstance(first, dict) else None
            out[hits[0]] = fresh
            out = [change for index, change in enumerate(out) if index not in hits[1:]]
        elif entry.get("version") == version:
            out.append(fresh)
    seen: set[str] = set()
    unique = []
    for change in out:
        key = str(change.get("text", "")) if isinstance(change, dict) else ""
        if key and key in seen:
            continue
        seen.add(key)
        unique.append(change)
    return unique


def _sourced_lines(notes: list[str]) -> list[str]:
    """The author's lines as written: kept whole when labelled (a safety clip only at TITLE_LINE_MAX), an unlabelled line
    stored under Changed:; no count and no "+ N smaller fixes"."""
    out = []
    for line in notes:
        text = line.strip()
        if not releasenotes.LABELLED_RE.match(text):
            text = f"{releasenotes.CHANGED}: {text}"
        out.append(releasenotes.clip(text, releasenotes.TITLE_LINE_MAX))
    return out


PHONE_HISTORY_LIMIT = 20


def record_phone_release(db: Database, feed: dict, published_at: float | None) -> bool:
    """Keep the phone feed's release (name, code, notes) the first time it is seen; a note edited later is updated in place.

    A feed that carries only the legacy `changelog` list keeps those lines as its notes, so the changelog and the phone's
    "What is new" still have them. The date is when the feed file was written, else now. True when a row was added or changed."""
    code = int(feed["versionCode"])
    name = feed.get("versionName")
    if not isinstance(name, str) or not name.strip():
        return False
    title = str(feed.get("notes_title", ""))
    notes = str(feed.get("notes", ""))
    if not notes:
        legacy = feed.get("changelog")
        if isinstance(legacy, list):
            notes = "\n".join(line for line in legacy if isinstance(line, str) and line.strip())
    row = db.one(
        "SELECT version_name, notes_title, notes FROM phone_changelog WHERE version_code=?", [code]
    )
    if row is not None and (row["version_name"], row["notes_title"], row["notes"]) == (
        name,
        title,
        notes,
    ):
        return False
    db.execute(
        "INSERT INTO phone_changelog(version_code, version_name, at, notes_title, notes) VALUES(?,?,?,?,?) "
        "ON CONFLICT(version_code) DO UPDATE SET version_name=excluded.version_name, notes_title=excluded.notes_title, notes=excluded.notes",
        [code, name, published_at or time.time(), title, notes],
    )
    return True


def phone_history(db: Database, limit: int = PHONE_HISTORY_LIMIT) -> list[dict]:
    """The phone releases, newest first, at most 20: version name and code, the date (UTC, ISO 8601), the title and the notes."""
    rows = db.all(
        "SELECT version_code, version_name, at, notes_title, notes FROM phone_changelog ORDER BY at DESC, version_code DESC LIMIT ?",
        [max(1, min(limit, PHONE_HISTORY_LIMIT))],
    )
    return [
        {
            "versionName": row["version_name"],
            "versionCode": row["version_code"],
            "date": datetime.fromtimestamp(row["at"], UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "notes_title": row["notes_title"],
            "notes": row["notes"],
        }
        for row in rows
    ]


def record_app_release(
    db: Database,
    version: str,
    notes: list[str],
    released_at: float | None,
    *,
    overwrite: bool,
    sources: list[dict | None] | None = None,
    corrections: dict[int, dict] | None = None,
) -> None:
    """Keep an app release's notes and release time. A release already stored keeps its row unless `overwrite`.

    With `sources` (the release's own source links, parallel to the notes) the lines are the author's: kept as
    written (a safety clip only at TITLE_LINE_MAX), every line kept and no short form; without them the short form
    (normalize) applies as before. The committed corrections are applied to either; `corrections` lets a caller
    that records many releases (a sync) load the file once."""
    if sources is not None:
        changes = releasenotes.as_changes(_sourced_lines(notes), sources)
    else:
        changes = releasenotes.as_changes(releasenotes.normalize(notes))
    changes = apply_corrections(version, changes, corrections)
    verb = "INSERT OR REPLACE" if overwrite else "INSERT OR IGNORE"
    db.execute(
        f"{verb} INTO changelog(kind, version, at, commit_sha, changes) VALUES('app', ?, ?, '', ?)",
        [version, released_at if released_at else time.time(), json.dumps(changes)],
    )


def _is_short_form(changes: list[dict]) -> bool:
    if any(isinstance(c, dict) and ("pr_url" in c or "task" in c) for c in changes):
        return True  # a sourced row: the author's lines, left alone by rebuild (both keys are on every change
        # of a sourced row, so a source with only a pr number is told apart too)
    texts = [str(c.get("text", "")) for c in changes]
    return len(texts) <= releasenotes.MAX_LINES + 1 and all(
        t == releasenotes.MAINTENANCE_ONLY
        or releasenotes.MORE_RE.match(t)
        or (releasenotes.LABELLED_RE.match(t) and len(t) <= releasenotes.MAX_LINE_CHARS)
        for t in texts
    )


def rebuild(db: Database, root: Path | None = None) -> int:
    """Bring every stored entry to the short form; the number of rows rewritten. Idempotent.

    App releases: their stored lines are shortened, except a sourced row (its changes carry the task and pr_url
    keys, null when the release does not know them), which keeps the author's lines as they are. Backend deploys:
    re-derived from the git history between the deploy and the one before it when the checkout has both commits,
    else their stored lines are shortened."""
    rows = db.all("SELECT rowid AS id, * FROM changelog ORDER BY kind, at, rowid")
    corrections = load_corrections()
    rewritten = 0
    previous_commit = {"app": "", "backend": ""}
    for row in rows:
        entry = _entry(row)
        kind = row["kind"]
        before = previous_commit[kind]
        previous_commit[kind] = row["commit_sha"] or ""
        if kind == "app":
            corrected = apply_corrections(row["version"], entry["changes"], corrections)
            if corrected != entry["changes"]:
                db.execute(
                    "UPDATE changelog SET changes=? WHERE rowid=?",
                    [json.dumps(corrected), row["id"]],
                )
                entry["changes"] = corrected
                rewritten += 1
        if _is_short_form(entry["changes"]):
            continue
        fresh = None
        if kind == "backend" and root is not None and row["commit_sha"]:
            fresh = buildinfo.changes_between(root, before, row["commit_sha"]) or None
        if fresh is None:
            lines = releasenotes.normalize(str(c.get("text", "")) for c in entry["changes"])
            fresh = releasenotes.as_changes(lines, empty_means_maintenance=kind == "backend")
        db.execute("UPDATE changelog SET changes=? WHERE rowid=?", [json.dumps(fresh), row["id"]])
        rewritten += 1
    return rewritten


async def polish(llm, task, lines: list[str], timeout_s: float = POLISH_TIMEOUT_S) -> list[str]:
    """The deterministic lines in plainer words from the configured fast alias; the lines themselves on any problem.

    Only shortening is allowed: a rewritten line that is longer than the one it replaces, or that changes its group, is
    thrown away with the whole answer, so the model can never add a fact or a claim the release did not make."""
    if not lines or llm is None or task is None:
        return lines
    prompt = POLISH_PROMPT.format(chars=releasenotes.MAX_LINE_CHARS)
    try:
        text = await asyncio.wait_for(
            llm.chat(
                task,
                [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": "\n".join(lines)},
                ],
                deadline_s=timeout_s,
            ),
            timeout_s,
        )
        rewritten = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
        ok = (
            len(rewritten) == len(lines)
            and all(
                releasenotes.LABELLED_RE.match(ln) and len(ln) <= releasenotes.MAX_LINE_CHARS
                for ln in rewritten
            )
            and all(
                releasenotes.group_of(new) == releasenotes.group_of(old) and len(new) <= len(old)
                for new, old in zip(rewritten, lines, strict=True)
            )
            or lines == [releasenotes.MAINTENANCE_ONLY]
        )
        return rewritten if ok and lines != [releasenotes.MAINTENANCE_ONLY] else lines
    except Exception:
        logging.getLogger(__name__).info("changelog wording kept deterministic", exc_info=True)
        return lines


async def polish_latest_deploy(
    db: Database, llm, task, timeout_s: float = POLISH_TIMEOUT_S
) -> bool:
    """Reword the newest backend entry. True when its text changed."""
    row = db.one(
        "SELECT rowid AS id, * FROM changelog WHERE kind='backend' ORDER BY at DESC, rowid DESC LIMIT 1"
    )
    if row is None:
        return False
    lines = [str(c.get("text", "")) for c in _entry(row)["changes"]]
    reworded = await polish(llm, task, lines, timeout_s)
    if reworded == lines:
        return False
    db.execute(
        "UPDATE changelog SET changes=? WHERE rowid=?",
        [json.dumps(releasenotes.as_changes(reworded)), row["id"]],
    )
    return True
