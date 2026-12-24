#!/usr/bin/env python3
"""Is a merged commit live? The two questions behind `utubot-train await SHA`, answered from git and the backend's health. Standard library only.

- App: a merge that changes an app file starts a release, and the commit is live for the app when the newest release contains it (and the train
  says live). A merge with no app file starts none.
- Backend: `utubot-cd` deploys main to the server; a merge that changes `ai-backend/` is live for the backend when /v1/health reports a commit that
  contains it. A change with no backend file needs no deploy.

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
UNKNOWN_COMMIT_WAIT_MAX_S = 2 * 3600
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


def read_health(url: str, opener=urllib.request.urlopen) -> str | None:
    """The commit the backend reports: a short sha, '' when it answers with no commit, None when it does not answer.

    A body that is not an object counts as an answer with no commit; only a refused connection, a timeout, a bad
    status or a body that is not JSON at all is "does not answer".
    """
    try:
        with opener(url, timeout=HEALTH_TIMEOUT_S) as reply:
            body = json.load(reply)
    except (OSError, ValueError):
        return None
    return str(body.get("commit") or "") if isinstance(body, dict) else ""


def release_check(repo: Path, sha: str, newest_commit: str, waited_s: float, run=subprocess.run) -> tuple[str, str]:
    """Whether the app side is live for `sha`. `waited_s` is how long the train has waited for this ref (see `check`)."""
    if not newest_commit:
        return WAIT, "no release is known yet"
    if is_ancestor(repo, sha, newest_commit, run):
        return OK, "the newest release contains it"
    files = changed_files(repo, newest_commit, sha, run)
    if files is None:
        return WAIT, "cannot compare it with the newest release"
    if not utubot_ci_changes.release_decision(True, files, True):
        return OK, "no app file changed, so no release is made for it"
    if waited_s > RELEASE_WAIT_MAX_S:
        return RED, f"no release contains it after {RELEASE_WAIT_MAX_S // 3600} h: the release build did not run or failed"
    return WAIT, "no release contains it yet"


def backend_check(repo: Path, sha: str, health_url: str, waited_s: float, run=subprocess.run, opener=urllib.request.urlopen) -> tuple[str, str]:
    """Whether the backend runs `sha` or a later commit. `waited_s` is how long the train has waited for this ref."""
    short = read_health(health_url, opener)
    served = resolve(repo, short, run) if short else ""
    if not served:
        # the three ways a deploy stays invisible are different faults, so the reason names the one that happened
        if short is None:
            fact = "is not answering"
        elif not short:
            fact = "answers with no commit"
        else:
            fact = f"reports {short}, which this mirror does not know"
        hours = BACKEND_WAIT_MAX_S // 3600
        if waited_s > BACKEND_WAIT_MAX_S:
            return RED, f"after {hours} h the backend {fact}"
        return WAIT, f"the backend's /v1/health {fact}"
    if is_ancestor(repo, sha, served, run):
        return OK, f"the backend runs {short}, which contains it"
    files = changed_files(repo, served, sha, run)
    if files is None:
        return WAIT, "cannot compare it with the backend's commit"
    if not any(name.startswith(BACKEND_PREFIX) for name in files):
        return OK, "no backend file changed, so no deploy is needed"
    if waited_s > BACKEND_WAIT_MAX_S:
        return RED, f"the backend still runs {short} after {BACKEND_WAIT_MAX_S // 3600} h: utubot-cd did not deploy it (CI red, or a rollback)"
    return WAIT, f"the backend runs {short}, which does not contain it yet"


def check(repo: Path, ref: str, newest_commit: str, health_url: str, now: float, first_seen: float | None = None,
          run=subprocess.run, opener=urllib.request.urlopen) -> tuple[str, str]:
    """(ok | wait | red, why) for the app and the backend together; the first answer that is not ok wins."""
    sha = resolve(repo, ref, run)
    if not sha:
        waited = now - first_seen if first_seen else 0.0
        if waited > UNKNOWN_COMMIT_WAIT_MAX_S:
            return RED, f"{ref} did not reach the train's mirror in {UNKNOWN_COMMIT_WAIT_MAX_S // 3600} h"
        return WAIT, f"{ref} is not in the train's mirror yet"
    # The wait is what the train has given this ref, not how old the commit is: an install step that starts hours
    # after the merge would otherwise be red on its first call, with no wait at all for the deploy it awaits.
    waited = (now - first_seen) if first_seen else commit_age_s(repo, sha, now, run)
    notes = []
    for verdict, why in (release_check(repo, sha, newest_commit, waited, run), backend_check(repo, sha, health_url, waited, run, opener)):
        if verdict != OK:
            return verdict, why
        notes.append(why)
    return OK, "; ".join(notes)
