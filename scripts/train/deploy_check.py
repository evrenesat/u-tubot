#!/usr/bin/env python3
"""Is a merged commit live? The two questions behind `utubot-train await SHA`, answered from git and the backend's health. Standard library only.

- App: a merge that changes an app file starts a release, and the commit is live for the app when the newest release contains it (and the train
  says live). A merge with no app file starts none.
- Backend: `utubot-cd` deploys main to the server; a merge that changes `ai-backend/` is live for the backend when /v1/health reports a commit that
  contains it. A change with no backend file needs no deploy. A health answer that lists an optional part the server's config uses but that is not
  installed answers red, naming the part; a part the config does not use, or an answer without the field, stays as the commit says.

A check answers `ok`, `wait` or `red` with a plain reason. It runs as any user: the repository is the train's readable mirror.
"""
from __future__ import annotations

import json
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import utubot_ci_changes  # noqa: E402

OK, WAIT, RED = "ok", "wait", "red"
BACKEND_PREFIX = "ai-backend/"
RELEASE_WAIT_MAX_S = 4 * 3600
BACKEND_WAIT_MAX_S = 3 * 3600
UNKNOWN_COMMIT_WAIT_MAX_S = 2 * 3600  # the asked commit itself never reaching the mirror, counted from the first await
GIT_TIMEOUT_S = 30
HEALTH_TIMEOUT_S = 10


def git(repo: Path, *args: str, run=subprocess.run) -> tuple[int, str]:
    try:
        done = run(["git", "-c", "safe.directory=*", "-C", str(repo), *args], capture_output=True, text=True, timeout=GIT_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def resolve(repo: Path, ref: str, run=subprocess.run) -> str:
    code, out = git(repo, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}", run=run)
    return out.strip() if code == 0 else ""


def is_ancestor(repo: Path, older: str, newer: str, run=subprocess.run) -> bool:
    return git(repo, "merge-base", "--is-ancestor", older, newer, run=run)[0] == 0


def changed_files(repo: Path, base: str, head: str, run=subprocess.run) -> list[str] | None:
    """What `head` changed since it left `base` (three dots: the merge base), or None when git cannot say."""
    code, out = git(repo, "diff", "--name-only", f"{base}...{head}", run=run)
    return out.splitlines() if code == 0 else None


def commit_age_s(repo: Path, commit: str, now: float, run=subprocess.run) -> float:
    code, out = git(repo, "show", "-s", "--format=%ct", commit, run=run)
    return now - float(out.strip()) if code == 0 and out.strip().isdigit() else 0.0


def read_health(url: str, opener=urllib.request.urlopen) -> dict:
    """The health body the backend answers, or {} when it does not answer or answers garbage."""
    try:
        with opener(url, timeout=HEALTH_TIMEOUT_S) as reply:
            body = json.load(reply)
        return body if isinstance(body, dict) else {}
    except (OSError, ValueError):
        return {}


def used_missing_parts(body: dict) -> list[dict]:
    """The rows of `optional_missing` whose part the server's config uses; [] when the field is
    absent (an older server) or nothing used is missing."""
    rows = body.get("optional_missing")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict) and row.get("used")]


def release_check(repo: Path, sha: str, newest_commit: str, age_s: float, run=subprocess.run) -> tuple[str, str]:
    if not newest_commit:
        return WAIT, "no release is known yet"
    if is_ancestor(repo, sha, newest_commit, run):
        return OK, "the newest release contains it"
    files = changed_files(repo, newest_commit, sha, run)
    if files is None:
        return WAIT, "cannot compare it with the newest release"
    if not utubot_ci_changes.release_decision(True, files, True):
        return OK, "no app or suite file changed, so no release is made for it"
    if age_s > RELEASE_WAIT_MAX_S:
        return RED, f"no release contains it after {RELEASE_WAIT_MAX_S // 3600} h: the release build did not run or failed"
    return WAIT, "no release contains it yet"


def backend_check(repo: Path, sha: str, health_url: str, age_s: float, run=subprocess.run, opener=urllib.request.urlopen,
                  unknown_since: float | None = None, now: float = 0.0, refresh=None) -> tuple[str, str]:
    """The backend's answer for one commit. `age_s` (the commit's age) only judges a backend that runs a known older commit: after 3 h it did not deploy.
    A health answer with a commit this checkout does not know is not that: the checkout may simply be behind. The mirror is refreshed once (`refresh`)
    and looked at again; if it is still unknown that is a wait, and red only when the backend has reported no known commit for 3 h since the first time
    that was seen (`unknown_since`, which the tick records), never because the asked commit is old."""
    body = read_health(health_url, opener)
    missing = used_missing_parts(body)
    if missing:
        named = "; ".join(
            f"{row.get('part') or '?'}: {row.get('effect') or 'not installed'}" for row in missing
        )
        return RED, f"the backend runs without optional parts its config uses — {named}"
    short = str(body.get("commit") or "")
    served = resolve(repo, short, run) if short else ""
    if short and not served and refresh is not None:
        refresh()
        served = resolve(repo, short, run)
    if not served:
        if unknown_since and now - unknown_since > BACKEND_WAIT_MAX_S:
            return RED, "the backend has reported no commit this checkout knows for 3 h"
        if not short:
            return WAIT, "the backend's /v1/health does not answer with a commit"
        return WAIT, f"the backend runs {short}, which this checkout does not know yet"
    if is_ancestor(repo, sha, served, run):
        return OK, f"the backend runs {short}, which contains it"
    files = changed_files(repo, served, sha, run)
    if files is None:
        return WAIT, "cannot compare it with the backend's commit"
    if not any(name.startswith(BACKEND_PREFIX) for name in files):
        return OK, "no backend file changed, so no deploy is needed"
    if age_s > BACKEND_WAIT_MAX_S:
        return RED, f"the backend still runs {short} after {BACKEND_WAIT_MAX_S // 3600} h: utubot-cd did not deploy it (CI red, or a rollback)"
    return WAIT, f"the backend runs {short}, which does not contain it yet"


def unknown_commit(ref: str, now: float, first_seen: float | None) -> tuple[str, str]:
    waited = now - first_seen if first_seen else 0.0
    if waited > UNKNOWN_COMMIT_WAIT_MAX_S:
        return RED, f"{ref} did not reach the train's mirror in {UNKNOWN_COMMIT_WAIT_MAX_S // 3600} h"
    return WAIT, f"{ref} is not in the train's mirror yet"


def own_release(repo: Path, ref: str, newest_commit: str, now: float, first_seen: float | None = None, run=subprocess.run) -> tuple[str, str]:
    """(ok | wait | red, why): ok when the newest release's verdict counts for this commit, wait while the commit's own release is still to come."""
    sha = resolve(repo, ref, run)
    if not sha:
        return unknown_commit(ref, now, first_seen)
    return release_check(repo, sha, newest_commit, commit_age_s(repo, sha, now, run), run)


def check(repo: Path, ref: str, newest_commit: str, health_url: str, now: float, first_seen: float | None = None,
          run=subprocess.run, opener=urllib.request.urlopen, unknown_since: float | None = None, refresh=None) -> tuple[str, str]:
    """(ok | wait | red, why) for the app and the backend together; the first answer that is not ok wins."""
    sha = resolve(repo, ref, run)
    if not sha:
        return unknown_commit(ref, now, first_seen)
    age = commit_age_s(repo, sha, now, run)
    notes = []
    for verdict, why in (release_check(repo, sha, newest_commit, age, run), backend_check(repo, sha, health_url, age, run, opener, unknown_since, now, refresh)):
        if verdict != OK:
            return verdict, why
        notes.append(why)
    return OK, "; ".join(notes)
