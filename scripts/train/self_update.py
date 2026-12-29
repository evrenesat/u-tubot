#!/usr/bin/env python3
"""The train's own code updates itself from main, at the start of a tick. Standard library only.

The copy installed on p100 was of 24 Dec on 29 Dec, so UTB-2845 and UTB-3078 were merged but not live. Every tick the driver compares
the files it runs (`train.py`, `driver.py`, `deploy_check.py`, `self_update.py`, `utubot_ci_changes.py`) and the two device installers
with `refs/heads/main` in the mirror, fetched by this same tick. When they differ and no gate worker runs, the files of that commit go to a
temporary directory and `driver.py status` is run from there: a copy that answers with a train line replaces the installed files, each one by
a rename inside its own directory so that no reader ever sees half a file and a tick killed in the middle leaves whole ones (the old set
stays in `/var/lib/utubot-train/previous`) and its commit is recorded in `status.json` as `train_commit`; the new code runs at the next tick.
A copy that does not answer is not installed and `status.json` says why in one plain line. The systemd units are no code: when only they
differ, the line says a person must run `install.sh`.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

STATE_DIR = Path(os.environ.get("UTUBOT_TRAIN_DIR", "/var/lib/utubot-train"))
LIB = Path(os.environ.get("UTUBOT_TRAIN_LIB", "/usr/local/lib/utubot-train"))
TOOLS_DIR = Path(os.environ.get("UTUBOT_TRAIN_TOOLS", "/root/.local/bin"))
UNITS_DIR = Path(os.environ.get("UTUBOT_TRAIN_UNITS", "/etc/systemd/system"))
MIRROR = Path(os.environ.get("UTUBOT_TRAIN_MIRROR", str(STATE_DIR / "repo.git")))
PREVIOUS = STATE_DIR / "previous"
REF = "refs/heads/main"
GIT_TIMEOUT_S = 60
CHECK_TIMEOUT_S = 120
# What `driver.py status` exits with when it ran: live, wait or red. A copy that crashed exits with another code, or prints no line.
STATUS_EXITS = (0, 1, 75)
LINE_PREFIX = "train: "
CODE_MODE = 0o644
TOOL_MODE = 0o755

# The files the train runs, their name where they are installed and their path in the repository. `self_update.py` is among them:
# the driver imports it, so a staged copy cannot run without it.
CODE = (
    ("train.py", "scripts/train/train.py"),
    ("driver.py", "scripts/train/driver.py"),
    ("deploy_check.py", "scripts/train/deploy_check.py"),
    ("self_update.py", "scripts/train/self_update.py"),
    ("utubot_ci_changes.py", "scripts/utubot_ci_changes.py"),
)
# The device installers, in the root user's bin. install.sh copies them from scripts/devices (the device-tools entries are symlinks),
# so that is what the mirror is asked for.
TOOLS = (
    ("tv-install", "scripts/devices/tv-install"),
    ("phone-install", "scripts/devices/phone-install"),
)
UNITS = (
    ("utubot-train.service", "scripts/train/systemd/utubot-train.service"),
    ("utubot-train.timer", "scripts/train/systemd/utubot-train.timer"),
)
UNITS_LINE = "the systemd units on main differ from the installed ones: a person must run scripts/train/install.sh on p100"


@dataclass(frozen=True)
class Result:
    """What one tick's look at the code said. `commit` is the commit the installed files are at (empty when this tick cannot tell),
    `line` is one plain line for the status (empty when there is nothing to say) and `updated` says the files were replaced."""

    commit: str = ""
    line: str = ""
    updated: bool = False


def sh(argv, run=subprocess.run, timeout: int = GIT_TIMEOUT_S, cwd: str | None = None) -> tuple[int, bytes, bytes]:
    """(exit code, stdout, stderr); a command that is missing is 127 and one that is too slow 124, never an exception."""
    try:
        done = run(argv, capture_output=True, timeout=timeout, cwd=cwd)
    except subprocess.TimeoutExpired:
        return 124, b"", b""
    except OSError:
        return 127, b"", b""
    return done.returncode, done.stdout or b"", done.stderr or b""


def git(*args: str, run=subprocess.run) -> tuple[int, bytes]:
    return sh(["git", "-c", "safe.directory=*", "-C", str(MIRROR), *args], run)[:2]


def head(run=subprocess.run) -> str:
    """The commit main points at in the mirror, or "" when the mirror does not have it."""
    code, out = git("rev-parse", "-q", "--verify", f"{REF}^{{commit}}", run=run)
    return out.decode("utf-8", "replace").strip() if code == 0 else ""


def blob(ref: str, path: str, run=subprocess.run) -> bytes | None:
    """The bytes of `path` at `ref`, or None when the mirror does not have it."""
    code, out = git("show", f"{ref}:{path}", run=run)
    return out if code == 0 else None


def read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def differing(entries, folder: Path, run=subprocess.run) -> list[str]:
    """The names of `entries` whose installed file is not what main has; one the mirror does not have is left alone."""
    found = []
    for name, repo_path in entries:
        want = blob(REF, repo_path, run)
        if want is not None and read(folder / name) != want:
            found.append(name)
    return found


def stage(commit: str, folder: Path, run=subprocess.run) -> Path | None:
    """Write the files of `commit` into `folder` (a `code` and a `tools` subfolder); None when the mirror lacks one of them."""
    for kind, entries, mode in (("code", CODE, CODE_MODE), ("tools", TOOLS, TOOL_MODE)):
        target = folder / kind
        target.mkdir(parents=True, exist_ok=True)
        for name, repo_path in entries:
            data = blob(commit, repo_path, run)
            if data is None:
                return None
            (target / name).write_bytes(data)
            (target / name).chmod(mode)
    return folder / "code"


def runs(code_dir: Path, run=subprocess.run) -> bool:
    """True when the staged copy answers `status` the way the train does: one of its three exit codes and a train line last."""
    code, out, _ = sh([sys.executable, "-I", "driver.py", "status"], run, timeout=CHECK_TIMEOUT_S, cwd=str(code_dir))
    if code not in STATUS_EXITS:
        return False
    lines = [line for line in out.decode("utf-8", "replace").splitlines() if line.strip()]
    return bool(lines) and lines[-1].startswith(LINE_PREFIX)


def swap(staged: Path, target: Path, mode: int) -> None:
    """Keep what is installed in PREVIOUS, then put the staged file in its place. The new bytes go to a temporary name in the target's own
    directory (renaming from the staging directory would cross filesystems) and `os.replace` moves it there, so a reader sees the old file
    or the new one, never half of either; a tick killed in between leaves whole files that differ from main, and the next tick repairs them."""
    if target.is_file():
        shutil.copy2(target, PREVIOUS / target.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=str(target.parent), prefix=f".{target.name}.", suffix=".new")
    temp = Path(name)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(staged.read_bytes())
        temp.chmod(mode)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def replace(folder: Path) -> None:
    """Put the staged files where they are run from, keeping the set they replace."""
    PREVIOUS.mkdir(parents=True, exist_ok=True)
    for name, _ in CODE:
        swap(folder / "code" / name, LIB / name, CODE_MODE)
    for name, _ in TOOLS:
        swap(folder / "tools" / name, TOOLS_DIR / name, TOOL_MODE)


def update(run=subprocess.run, worker_up: bool = False) -> Result:
    """One look at the train's own code: compare it with main and, when it differs and no gate worker runs, install the copy of main
    that answers `status`. The new code runs at the next tick; this one carries on with the code it loaded."""
    try:
        return _update(run, worker_up)
    except OSError as exc:
        return Result(line=f"the train could not update its code: {exc}")


def _update(run, worker_up: bool) -> Result:
    commit = head(run)
    if not commit:
        return Result()
    units = bool(differing(UNITS, UNITS_DIR, run))
    behind = differing(CODE, LIB, run) + differing(TOOLS, TOOLS_DIR, run)
    if not behind:
        return Result(commit, UNITS_LINE if units else "")
    if worker_up:
        return Result(line="the code on main differs from the installed one and a gate worker is running: the update waits for the next tick")
    with tempfile.TemporaryDirectory() as tmp:
        code_dir = stage(commit, Path(tmp), run)
        if code_dir is None:
            return Result(line=f"the mirror has no train code at {commit[:7]}: nothing is installed")
        if not runs(code_dir, run):
            return Result(line=f"the copy of {commit[:7]} does not run: it is not installed and the train keeps its code")
        replace(Path(tmp))
    lines = [f"the train installed its code from {commit[:7]}"]
    if units:
        lines.append(UNITS_LINE)
    return Result(commit, "; ".join(lines), True)
