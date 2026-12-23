#!/usr/bin/env python3
"""The u-tubot release train, the part that touches the host. Timer-driven, no model. Standard library only.

    driver.py tick [--dry-run]     collect the facts, do the one next action (train.next_action), write the status
    driver.py status               print the status line; exit 0 live, 75 wait, 1 red
    driver.py await [DEPLOY_TAG] [--timeout S]   wait until the status is no longer `wait`; same exit codes (Conduktor's install step)

State lives in $UTUBOT_TRAIN_DIR (default /var/lib/utubot-train, world readable): state.json (gate runs, one record per device),
status.json (what `status` and `await` read), runs.jsonl (one line per tick), gate-<version>-<n>.log. Docs: docs/development.md, "Release train".
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import train  # noqa: E402
import utubot_ci_changes  # noqa: E402

STATE_DIR = Path(os.environ.get("UTUBOT_TRAIN_DIR", "/var/lib/utubot-train"))
REPO = "evrenesat/u-tubot"
TAG_PREFIX = "utubot-v"
CLONE = Path(os.environ.get("UTUBOT_CLONE", "/root/code/u-tubot/u-tubot"))
CLONES = (CLONE, Path("/var/lib/conduktor/repos/u-tubot"))
PASS_DIR = Path(os.environ.get("PASS_DIR", "/root/code/temp/happy-path"))
FAIL_FILE = "last-fail-{version}.json"
PASS_FILE = "pass-{version}.json"
PHONE_APK_DIRS = (Path("/root/code/temp/phone-preview"), Path("/root/code/temp/phone-install/builds"))
PHONE_APK_GLOB = "utubot-phone-*.apk"
LEASE = "conduktor-lease"
LEASE_NAME = "android-build"
GATE_LEASE_WAIT_S = 120
GATE_TIMEOUT_S = 3600
ANDROID_LOCK = "/tmp/utubot-android.lock"
TV_INSTALL = "tv-install"
PHONE_INSTALL = "phone-install"
TV_PACKAGE = "dev.utubot.tv"
ADB_TIMEOUT_S = 20
SESSION_LINES_READ = 13
FILE_TIME_SLACK_S = 2
INSTALL_TIMEOUT_S = 900
OFF_COOLDOWN_S = 1200
TV_UNREACHABLE, TV_PLAYING, TV_REFUSED = 3, 4, 5
OFF_EXITS = (TV_UNREACHABLE, TV_PLAYING, TV_REFUSED)
EXIT_LIVE, EXIT_RED, EXIT_WAIT = 0, 1, 75
STATUS_EXIT = {train.LIVE: EXIT_LIVE, train.RED: EXIT_RED, train.WAIT: EXIT_WAIT}
AWAIT_TIMEOUT_S = 6 * 3600
AWAIT_POLL_S = 30
RUN_LOG_KEEP = 2000

# name, kind, adb address (TV) or serial (phone). The TCL is updated but the app is never launched on it (tv-install enforces it).
DEVICES = (
    ("tv-tcl", train.TV, "192.168.1.195:5555"),
    ("tv-onn", train.TV, "192.168.1.182:5555"),
    ("phone-xcover7", train.PHONE, "R5GL10H7K8N"),
    ("phone-s24", train.PHONE, "R3CXB0G2CMP"),
)


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def stamp() -> str:
    return now().isoformat(timespec="seconds")


def sh(argv, run=subprocess.run, timeout=ADB_TIMEOUT_S, env=None, cwd=None):
    """(exit code, output); a command that is missing or too slow is code 127 or 124, never an exception."""
    try:
        done = run(argv, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd)
    except FileNotFoundError:
        return 127, f"{argv[0]} is not installed"
    except subprocess.TimeoutExpired:
        return 124, f"{argv[0]} took longer than {timeout} s"
    return done.returncode, (done.stdout or "") + (done.stderr or "")


# ---------- facts ----------

def read_releases(run=subprocess.run) -> tuple[train.Release, ...]:
    code, out = sh(["gh", "api", f"repos/{REPO}/releases?per_page=100"], run, timeout=60)
    if code != 0:
        raise RuntimeError(f"cannot list the releases: {out.strip()[-200:]}")
    found: dict[str, train.Release] = {}
    for item in json.loads(out):
        tag = item.get("tag_name", "")
        if item.get("draft") or not re.fullmatch(rf"{TAG_PREFIX}\d+\.\d+\.\d+", tag):
            continue
        version = tag[len(TAG_PREFIX):]
        # a tag can have a published release and an older draft of the same name; the published one is the one that counts
        found.setdefault(version, train.Release(version, bool(item.get("prerelease"))))
    return tuple(found.values())


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def pass_versions(pass_dir: Path | None = None) -> frozenset[str]:
    found = set()
    for path in (pass_dir or PASS_DIR).glob("pass-*.json"):
        data = read_json(path)
        version = path.stem[len("pass-"):]
        if data.get("result") == "pass" and data.get("version") == version:
            found.add(version)
    return frozenset(found)


def failed_step(version: str, since: float, pass_dir: Path | None = None) -> str:
    """The first failed step of a fail file the run just wrote; empty when the run wrote none."""
    path = (pass_dir or PASS_DIR) / FAIL_FILE.format(version=version)
    try:
        if path.stat().st_mtime < since - FILE_TIME_SLACK_S:
            return ""
    except OSError:
        return ""
    for step in read_json(path).get("steps", []):
        if step.get("result") == "fail":
            return str(step.get("step", "?"))
    return ""


def lock_held(path: str) -> bool:
    """Read only: a missing lock file is free, one that cannot be opened counts as held."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        return True
    finally:
        os.close(fd)
    return False


def lease_free(run=subprocess.run) -> bool:
    code, _ = sh([LEASE, "--wait", "0", LEASE_NAME, "--", "true"], run, timeout=30)
    return code == 0


def gate_running() -> bool:
    """A suite or an install holds the Android lock; a worker's emulator holding the emulator lock blocks neither."""
    return lock_held(ANDROID_LOCK)


def newest_phone_apk() -> str:
    apks = [path for directory in PHONE_APK_DIRS for path in directory.glob(PHONE_APK_GLOB)]
    return max(apks, key=lambda path: path.stat().st_mtime).name if apks else ""


def phone_apk_path(name: str) -> Path | None:
    return next((directory / name for directory in PHONE_APK_DIRS if (directory / name).exists()), None)


def tv_in_use(address: str, run=subprocess.run) -> bool:
    """The same test tv-install uses: u-tubot has a media session in the playing state, or its playback screen is in front."""
    _, sessions = sh(["adb", "-s", address, "shell", "dumpsys", "media_session"], run)
    lines = sessions.splitlines()
    for index, line in enumerate(lines):
        if f"package={TV_PACKAGE}" in line and any("state=3" in later for later in lines[index:index + SESSION_LINES_READ]):
            return True
    _, activities = sh(["adb", "-s", address, "shell", "dumpsys", "activity", "activities"], run)
    front = next((line for line in activities.splitlines() if "mResumedActivity" in line or "topResumedActivity" in line), "")
    return bool(re.search(rf"{re.escape(TV_PACKAGE)}/.*Playback", front))


def probe_tv(address: str, run=subprocess.run) -> tuple[bool, str, bool]:
    """(reachable, installed version, in use)."""
    sh(["adb", "connect", address], run)
    code, _ = sh(["adb", "-s", address, "get-state"], run)
    if code != 0:
        return False, "", False
    _, package = sh(["adb", "-s", address, "shell", "dumpsys", "package", TV_PACKAGE], run)
    match = re.search(r"versionName=(\S+)", package)
    return True, match.group(1) if match else "", tv_in_use(address, run)


def collect(state: dict, run=subprocess.run) -> train.Facts:
    records = state.setdefault("devices", {})
    phone_wanted = newest_phone_apk()
    devices = []
    for name, kind, address in DEVICES:
        record = records.setdefault(name, {})
        failures, error = int(record.get("failures", 0)), str(record.get("last_error", ""))
        if kind == train.TV:
            reachable, installed, busy = probe_tv(address, run)
            if not reachable:
                error = error or "not reachable over adb"
            devices.append(train.Device(name, kind, reachable, busy, installed, failures, error))
        else:
            parked = (record.get("off_until") or "") > stamp()
            record["wanted"] = phone_wanted
            devices.append(train.Device(name, kind, not parked, False, str(record.get("installed", "")), failures, error, phone_wanted))
    runs = {version: tuple(train.GateRun(**item) for item in items) for version, items in state.get("gate_runs", {}).items()}
    return train.Facts(read_releases(run), pass_versions(), runs, lease_free(run), gate_running(), tuple(devices))


# ---------- actions ----------

def gate_command(version: str, script: Path) -> list[str]:
    return [LEASE, "--wait", str(GATE_LEASE_WAIT_S), LEASE_NAME, "--", "bash", str(script), version]


def fetch_gate_script(version: str, target: Path, run=subprocess.run) -> bool:
    """Write the gate script of the release's own tag to `target`; the checkout may be on an old commit without it."""
    tag = f"{TAG_PREFIX}{version}"
    git = ["git", "-C", str(CLONE)]
    if sh([*git, "rev-parse", "-q", "--verify", f"refs/tags/{tag}"], run)[0] != 0:
        for remote in ("github", "origin"):
            if sh([*git, "fetch", "-q", remote, f"refs/tags/{tag}:refs/tags/{tag}"], run, timeout=120)[0] == 0:
                break
    code, script = sh([*git, "show", f"{tag}:scripts/happy_path_release.sh"], run)
    if code != 0:
        return False
    target.write_text(script, encoding="utf-8")
    return True


def run_gate(version: str, state: dict, run=subprocess.run) -> train.GateRun:
    runs = state.setdefault("gate_runs", {}).setdefault(version, [])
    log = STATE_DIR / f"gate-{version}-{len(runs) + 1}.log"
    started = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "happy_path_release.sh"
        if fetch_gate_script(version, script, run):
            code, output = sh(gate_command(version, script), run, timeout=GATE_TIMEOUT_S, env=dict(os.environ, HOME="/root"), cwd=str(CLONE))
        else:
            code, output = 2, f"no scripts/happy_path_release.sh in {TAG_PREFIX}{version}"
    log.write_text(output, encoding="utf-8")
    outcome = train.classify_gate(code, version in pass_versions(), failed_step(version, started))
    runs.append({"outcome": outcome.outcome, "step": outcome.step})
    return outcome


def promote(version: str, run=subprocess.run) -> tuple[bool, str]:
    code, out = sh(["gh", "release", "edit", f"{TAG_PREFIX}{version}", "-R", REPO, "--prerelease=false", "--latest"], run, timeout=60)
    return code == 0, out.strip()[-200:]


def install_device(device: train.Device, address: str, version: str, state: dict, run=subprocess.run) -> tuple[str, str]:
    """('done' | 'off' | 'failed', detail). An off or busy device is not a failure."""
    record = state["devices"][device.name]
    if device.kind == train.TV:
        env = dict(os.environ, TV=address, WAIT_MAX_S="0", HOME="/root")
        code, out = sh([TV_INSTALL, "--require-pass", version], run, timeout=INSTALL_TIMEOUT_S, env=env)
    else:
        apk = phone_apk_path(version)
        if apk is None:
            return "failed", f"{version} is not in the phone APK folders"
        env = dict(os.environ, PHONE_SERIAL=address, HOME="/root")
        code, out = sh([PHONE_INSTALL, str(apk)], run, timeout=INSTALL_TIMEOUT_S, env=env)
        if code == 0:
            record["installed"] = version
    detail = out.strip().splitlines()[-1] if out.strip() else f"exit {code}"
    if code == 0:
        return "done", detail
    return ("off" if code in OFF_EXITS else "failed"), detail


def apply(action: train.Action, facts: train.Facts, state: dict, run=subprocess.run) -> str:
    if action.kind == train.GATE:
        outcome = run_gate(action.version, state, run)
        return f"gate {action.version}: {outcome.outcome}" + (f" at {outcome.step}" if outcome.step else "")
    if action.kind == train.PROMOTE:
        ok, detail = promote(action.version, run)
        return f"promote {action.version}: " + ("done" if ok else f"failed: {detail}")
    if action.kind == train.INSTALL:
        device = next(d for d in facts.devices if d.name == action.device)
        address = next(address for name, _, address in DEVICES if name == device.name)
        result, detail = install_device(device, address, action.version, state, run)
        record = state["devices"][device.name]
        if result == "done":
            record.update(failures=0, last_error="", off_until="")
        elif result == "off":
            record.update(last_error=detail, off_until=(now() + dt.timedelta(seconds=OFF_COOLDOWN_S)).isoformat(timespec="seconds"))
        else:
            record.update(failures=int(record.get("failures", 0)) + 1, last_error=detail)
        return f"install {action.version} on {device.name}: {result}: {detail}"
    return "nothing to do"


def status_record(facts: train.Facts, state: dict, did: str, run=subprocess.run) -> dict:
    verdict, line = train.summarize(facts)
    target = train.wanted(facts)
    devices = {
        device.name: {
            "wanted": device.wanted or (target.version if target else ""),
            "installed": device.installed,
            "last_error": device.last_error,
            "state": train.device_state(device, target),
        }
        for device in facts.devices
    }
    newest = train.candidate(facts)
    version = newest.version if newest else ""
    commit = commit_of(f"{TAG_PREFIX}{version}", CLONE, run) if version else ""
    return {"at": stamp(), "state": verdict, "line": line, "did": did, "newest": version, "newest_commit": commit, "devices": devices}


def write_json(path: Path, data: dict) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    temp.chmod(0o644)
    os.replace(temp, path)


def append_run(record: dict) -> None:
    path = STATE_DIR / "runs.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    lines = path.read_text(encoding="utf-8").splitlines()
    if len(lines) > RUN_LOG_KEEP:
        path.write_text("\n".join(lines[-RUN_LOG_KEEP:]) + "\n", encoding="utf-8")


def tick(dry_run: bool = False, run=subprocess.run) -> dict:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.chmod(0o755)
    state = read_json(STATE_DIR / "state.json")
    facts = collect(state, run)
    action = train.next_action(facts)
    did = f"would {action.kind} {action.version} {action.device}".strip() if dry_run else apply(action, facts, state, run)
    if not dry_run and action.kind != train.IDLE:
        facts = collect(state, run)
    record = status_record(facts, state, did if action.kind != train.IDLE else "idle", run)
    if not dry_run:
        write_json(STATE_DIR / "state.json", state)
        write_json(STATE_DIR / "status.json", record)
        append_run(record)
    return record


# ---------- reading the status ----------

def read_status() -> dict:
    return read_json(STATE_DIR / "status.json") or {"state": train.WAIT, "line": "the train has not run yet"}


def git_in(repo: Path, *args: str) -> list[str]:
    return ["git", "-c", "safe.directory=*", "-C", str(repo), *args]


def commit_of(ref: str, repo: Path = CLONE, run=subprocess.run) -> str:
    code, out = sh(git_in(repo, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}"), run)
    return out.strip() if code == 0 else ""


def deploy_check(deploy_tag: str, newest_commit: str, run=subprocess.run) -> tuple[str, str]:
    """Is the deployed commit in the release the status speaks of? ('ok' | 'wait' | 'unknown', why).
    A merge that changes no app file starts no release: nothing to wait for. Runs as any user: it reads the first of the clones
    it can open that knows the deploy tag, and the release commit that the root tick wrote into the status."""
    for repo in CLONES:
        commit = commit_of(deploy_tag, repo, run)
        if commit:
            break
    else:
        return "unknown", f"deploy tag {deploy_tag} is not in a clone this user can read, so it was not checked against the release"
    code, names = sh(git_in(repo, "diff", "--name-only", f"{commit}^", commit), run)
    if code != 0:
        return "unknown", f"cannot list the files of {deploy_tag}"
    if not utubot_ci_changes.release_decision(True, names.splitlines(), True):
        return "ok", f"{deploy_tag} changes no app file; no release is made for it"
    if newest_commit and sh(git_in(repo, "merge-base", "--is-ancestor", commit, newest_commit), run)[0] == 0:
        return "ok", f"the newest release contains {deploy_tag}"
    return "wait", f"no release contains {deploy_tag} yet"


def await_state(status: dict, deploy_tag: str, run=subprocess.run) -> tuple[str, str]:
    """(state, line) as the install step reports it."""
    state, line = status["state"], status["line"]
    if not deploy_tag or state == train.RED:
        return state, line
    verdict, why = deploy_check(deploy_tag, str(status.get("newest_commit", "")), run)
    if verdict == "wait":
        return train.WAIT, why
    return state, line if verdict == "ok" and state != train.LIVE else f"{line} ({why})"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="utubot-train")
    sub = parser.add_subparsers(dest="command", required=True)
    tick_parser = sub.add_parser("tick")
    tick_parser.add_argument("--dry-run", action="store_true")
    sub.add_parser("status")
    wait_parser = sub.add_parser("await")
    wait_parser.add_argument("deploy_tag", nargs="?", default="")
    wait_parser.add_argument("--timeout", type=int, default=AWAIT_TIMEOUT_S)
    args = parser.parse_args(argv)
    if args.command == "tick":
        record = tick(args.dry_run)
        print(f"train: {record['state']}: {record['line']} ({record['did']})")
        return EXIT_LIVE
    if args.command == "status":
        status = read_status()
        print(f"train: {status['state']}: {status['line']}")
        return STATUS_EXIT.get(status["state"], EXIT_WAIT)
    deadline = time.monotonic() + args.timeout
    while True:
        state, line = await_state(read_status(), args.deploy_tag)
        if state != train.WAIT or time.monotonic() >= deadline:
            print(f"train: {state}: {line}")
            return STATUS_EXIT.get(state, EXIT_WAIT)
        time.sleep(AWAIT_POLL_S)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
