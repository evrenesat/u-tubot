#!/usr/bin/env python3
"""The u-tubot release train, the part that touches the host. Timer-driven, no model. Standard library only.

    driver.py tick [--dry-run]     collect the facts, do what train.next_actions says, write the status. Two tracks that never wait for
                                   each other: the suite (a detached worker, see gate-worker) and the installs (all devices at once).
    driver.py status [--json]      print the status line; exit 0 live, 75 wait, 1 red
    driver.py await [DEPLOY_TAG] [--timeout S] [--json]   wait until the status is no longer `wait`; same exit codes (Conduktor's install step)
    driver.py gate-worker VERSION [--priority]   (started by a tick as a transient unit) hold gate.lock, wait for a machine under the limits
                                   (train.MIN_FREE_MB), then for the two host leases (the suite's own and `android-build`)
    driver.py gate-exec            (inside both leases) run the suite for the newest release and record the result with the machine readings

The last stdout line of tick, status and await is `train: <state>: <plain line> | <code>: <subject>, ...`; the codes after ` | ` are the
reasons (train.Reason): device_off, device_in_use, install_pending, install_failing, gate_waiting_host, gate_waiting_machine, gate_running,
not_promoted.

State lives in $UTUBOT_TRAIN_DIR (default /var/lib/utubot-train, world readable): state.json (one record per device, busy-since),
gates.json (gate runs, written by the worker), gate-target.json (the newest release, written by every tick), gate-worker.json (what the
worker is doing), status.json (what `status` and `await` read), runs.jsonl (one line per tick), gate-<version>-<n>.log.

Every tick fetches the mirror and then `self_update`s: the installed code is compared with the main this tick just fetched and, when it
differs and no gate worker runs, the copy of main that answers `status` replaces it (the old set stays in /var/lib/utubot-train/previous).
The new code runs at the next tick; status.json names the commit the train is at as `train_commit` and says in one plain line
(`train_update`) what this tick did, or why it did not.

Required in the environment: $UTUBOT_HEALTH_URL, the backend health URL the `await` check reads (no default; the service gets
it from a drop-in EnvironmentFile or an Environment= line, e.g. via `systemctl edit utubot-train`). Without it a tick stops
with a clear error.

Docs: docs/development.md, "Release train".
"""
from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import datetime as dt
import hashlib
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import deploy_check  # noqa: E402
import self_update  # noqa: E402
import train  # noqa: E402

STATE_DIR = Path(os.environ.get("UTUBOT_TRAIN_DIR", "/var/lib/utubot-train"))
REPO = "evrenesat/u-tubot"
TAG_PREFIX = "utubot-v"
CLONE = Path(os.environ.get("UTUBOT_CLONE", "/root/code/u-tubot/u-tubot"))
MIRROR = STATE_DIR / "repo.git"
WAKER_URL = os.environ.get("TV_WAKER_URL", "http://192.168.1.214:8942")
WAKER_TOKEN_ENV = "TV_WAKER_TOKEN"
WAKER_TIMEOUT_S = 8
WAKER_NAMES = {"tv-tcl": "tcl", "tv-onn": "onn"}
STALE_AFTER_S = 24 * 3600
PASS_DIR = Path(os.environ.get("PASS_DIR", "/root/code/temp/happy-path"))
FAIL_FILE = "last-fail-{version}.json"
PASS_FILE = "pass-{version}.json"
# The phone build of a release is fetched once into the state dir and installed from there; the loose APK folders of
# the days before the phone had a release are gone.
PHONE_DIR = Path(os.environ.get("PHONE_DIR") or str(STATE_DIR / "phone"))
PHONE_APK_RE = re.compile(r"^utubot-phone-(\d+\.\d+\.\d+)\.apk$")
PHONE_DOWNLOAD_TIMEOUT_S = 300
LEASE = "conduktor-lease"
LEASE_NAME = "android-build"
SUITE_LEASE_NAME = "suite-host"  # the machine is the suite's while it runs; Conduktor's worker takes the same lease before a new job
LEASE_DIR = Path(os.environ.get("CONDUKTOR_HOST_LEASE_DIR") or "/run/lock/conduktor-lease")
GATE_LEASE_WAIT_S = 120
GATE_PRIORITY_WAIT_S = 3600
GATE_MACHINE_WAIT_S = 1800  # at most this long the worker waits for enough free memory (train.MIN_FREE_MB)
GATE_CPU_WEIGHT = 10000  # the most systemd gives; every Conduktor run has 100, so the suite goes first and they only get slower
CGROUP_FILE = "/proc/self/cgroup"
CGROUP_ROOT = Path("/sys/fs/cgroup")
GATE_MACHINE_POLL_S = 60
LOADAVG_FILE = "/proc/loadavg"
MEMINFO_FILE = "/proc/meminfo"
GATE_TIMEOUT_S = 3600
GATE_UNIT_MAX_S = 3 * 3600
GATE_PRIORITY_NICE = -5
SYSTEMD_RUN = "systemd-run"
HOLDER_CHARS = 80
INSTALL_WORKERS = 4
ANDROID_LOCK = "/tmp/utubot-android.lock"
GATE_LOCK_FILE, GATES_FILE, GATE_TARGET_FILE, GATE_WORKER_FILE, TICK_LOCK_FILE = "gate.lock", "gates.json", "gate-target.json", "gate-worker.json", "tick.lock"
TV_INSTALL = "tv-install"
PHONE_INSTALL = "phone-install"
TV_PACKAGE = "dev.utubot.tv"
ADB_TIMEOUT_S = 20
SESSION_LINES_READ = 13
FILE_TIME_SLACK_S = 2
INSTALL_TIMEOUT_S = 900
TV_UNREACHABLE, TV_PLAYING, TV_REFUSED, INSTALL_BUSY = 3, 4, 5, 6
OFF_EXITS = (TV_UNREACHABLE, TV_PLAYING, TV_REFUSED)
EXIT_LIVE, EXIT_RED, EXIT_WAIT = 0, 1, 75
STATUS_EXIT = {train.LIVE: EXIT_LIVE, train.RED: EXIT_RED, train.WAIT: EXIT_WAIT}
AWAIT_TIMEOUT_S = 6 * 3600
AWAIT_POLL_S = 30
RUN_LOG_KEEP = 2000

# name, kind, adb address (TV) or serial (phone), and the TV's serial number (empty for phones and the TCL).
# A TV with a serial is found by that serial: its address is the first guess. The TCL is updated but the app is never launched on it (tv-install enforces it).
DEVICES = (
    ("tv-tcl", train.TV, "192.168.1.195:5555", ""),
    ("tv-onn", train.TV, "192.168.1.130:5555", "GUSA2431032935"),
    ("phone-xcover7", train.PHONE, "R5GL10H7K8N", ""),
    ("phone-s24", train.PHONE, "R3CXB0G2CMP", ""),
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
        found.setdefault(version, train.Release(version, bool(item.get("prerelease")), phone_build(item)))
    return tuple(found.values())


def phone_build(release: dict) -> str:
    """The version of the phone build a release carries (utubot-phone-<version>.apk), or "" when it carries none."""
    for asset in release.get("assets") or []:
        match = PHONE_APK_RE.match(str((asset or {}).get("name", "")))
        if match:
            return match[1]
    return ""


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


def host_load() -> train.HostLoad:
    """What the machine looks like now: the 1-minute load average and the memory free (MemAvailable, in MiB). A file that cannot
    be read leaves its number at 0, which is over the memory limit: an unreadable /proc holds a suite back, it does not let it start blind."""
    try:
        load = float(Path(LOADAVG_FILE).read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        load = 0.0
    try:
        lines = Path(MEMINFO_FILE).read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    free_mb = 0
    for name in ("MemAvailable", "MemFree"):
        parts = next((line.split() for line in lines if line.startswith(name + ":")), [])
        if len(parts) > 1 and parts[1].isdigit():
            free_mb = int(parts[1]) // 1024
            break
    return train.HostLoad(load, free_mb)


def cpu_stall_s() -> float:
    """Seconds so far in which some process of this unit's control group was ready and waited for the processor; 0 when it cannot be read."""
    try:
        group = Path(CGROUP_FILE).read_text(encoding="utf-8").strip().splitlines()[-1].split("::", 1)[1].lstrip("/")
        some = (CGROUP_ROOT / group / "cpu.pressure").read_text(encoding="utf-8").splitlines()[0]
        return int(some.rsplit("total=", 1)[1]) / 1_000_000
    except (OSError, ValueError, IndexError):
        return 0.0


def wait_for_machine(wait_s: int = GATE_MACHINE_WAIT_S, poll_s: int = GATE_MACHINE_POLL_S, load=host_load,
                     sleep=time.sleep, clock=time.monotonic) -> train.HostLoad | None:
    """The machine once enough memory is free (train.MIN_FREE_MB), or None when it stayed busy past `wait_s`: a suite that never
    started records nothing, as one that never got the lease records nothing."""
    until = clock() + wait_s
    while True:
        reading = load()
        if not reading.busy():
            return reading
        if clock() >= until:
            return None
        sleep(poll_s)


def gate_running() -> bool:
    """A suite or an install holds the Android lock; a worker's emulator holding the emulator lock blocks neither."""
    return lock_held(ANDROID_LOCK)


def lease_holder() -> str:
    """What holds the host lease now, in a few words (the lock file names its holder), or empty."""
    try:
        text = (LEASE_DIR / f"{LEASE_NAME}.lock").read_text(encoding="utf-8")
    except OSError:
        return ""
    command = next((line[len("command "):] for line in text.splitlines() if line.startswith("command ")), "")
    return command[:HOLDER_CHARS]


def gate_lock_path() -> str:
    return str(STATE_DIR / GATE_LOCK_FILE)


def load_gates(state: dict) -> dict:
    """Gate runs per version, `{version: [{outcome, step}]}`. Only the gate worker writes them (gates.json); the runs a former
    version kept in state.json count until the first tick has moved them."""
    data = read_json(STATE_DIR / GATES_FILE)
    return data["runs"] if isinstance(data.get("runs"), dict) else dict(state.get("gate_runs", {}))


def minutes_since(stamp_text: str) -> int:
    try:
        return max(0, int((now() - dt.datetime.fromisoformat(stamp_text)).total_seconds() // 60))
    except ValueError:
        return 0


def track_busy(state: dict, blocked: bool) -> int:
    """Minutes the suite has been held back by a busy host; the start is remembered in state.json and forgotten when it is not held back."""
    if not blocked:
        state.pop("gate_busy_since", None)
        return 0
    return minutes_since(state.setdefault("gate_busy_since", stamp()))


def phone_apk(version: str, run=subprocess.run) -> Path | None:
    """The signed phone build of a release: fetched into the state dir once, kept there, and checked against the
    SHA-256 the release's own release.json gives it."""
    folder = PHONE_DIR / version
    path = folder / f"utubot-phone-{version}.apk"
    if path.is_file():
        return path
    folder.mkdir(parents=True, exist_ok=True)
    sh(
        ["gh", "release", "download", f"{TAG_PREFIX}{version}", "--repo", REPO,
         "--pattern", path.name, "--dir", str(folder)],
        run,
        timeout=PHONE_DOWNLOAD_TIMEOUT_S,
    )
    if not path.is_file():
        return None
    want = phone_sha256(version, folder, run)
    if want and hashlib.sha256(path.read_bytes()).hexdigest() != want:
        path.unlink(missing_ok=True)
        return None
    return path


def phone_sha256(version: str, folder: Path, run=subprocess.run) -> str:
    """The SHA-256 release.json gives the phone build, or "" when the release has none or says nothing about it."""
    code, _ = sh(
        ["gh", "release", "download", f"{TAG_PREFIX}{version}", "--repo", REPO, "--pattern",
         "release.json", "--dir", str(folder), "--clobber"],
        run,
        timeout=PHONE_DOWNLOAD_TIMEOUT_S,
    )
    if code != 0:
        return ""
    phone = read_json(folder / "release.json").get("phone")
    return str(phone.get("sha256", "")) if isinstance(phone, dict) else ""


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


def adb_address_serial(address: str, run=subprocess.run) -> str:
    """The serial number of the device at `address`, or empty when it does not answer."""
    sh(["adb", "connect", address], run)
    code, _ = sh(["adb", "-s", address, "get-state"], run)
    if code != 0:
        return ""
    code, out = sh(["adb", "-s", address, "shell", "getprop", "ro.serialno"], run)
    return out.strip() if code == 0 else ""


def adb_devices(run=subprocess.run) -> list[str]:
    """The identifiers `adb devices` lists as connected devices."""
    _, out = sh(["adb", "devices"], run)
    found = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            found.append(parts[0])
    return found


def mdns_addresses(text: str) -> list[str]:
    """The host:port addresses in the output of `adb mdns services`, once each."""
    seen = []
    for address in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}:\d+\b", text):
        if address not in seen:
            seen.append(address)
    return seen


def resolve_tv(address: str, serial: str, run=subprocess.run) -> str | None:
    """The address to install on: without a serial the address itself; with one, the address when its serial matches, otherwise
    a connected device (`adb devices`) or an mDNS one (`adb mdns services`) whose serial matches; None when none matches."""
    if not serial:
        return address
    if adb_address_serial(address, run) == serial:
        return address
    seen = {address}
    for candidate in adb_devices(run):
        if candidate in seen:
            continue
        seen.add(candidate)
        if adb_address_serial(candidate, run) == serial:
            return candidate
    _, mdns = sh(["adb", "mdns", "services"], run)
    for candidate in mdns_addresses(mdns):
        if candidate in seen:
            continue
        seen.add(candidate)
        if adb_address_serial(candidate, run) == serial:
            return candidate
    return None


def probe_tv(address: str, run=subprocess.run, waker_busy: bool | None = None) -> tuple[bool, str, bool]:
    """(reachable, installed version, in use). The waker's answer about playback wins when there is one."""
    sh(["adb", "connect", address], run)
    code, _ = sh(["adb", "-s", address, "get-state"], run)
    if code != 0:
        return False, "", False
    _, package = sh(["adb", "-s", address, "shell", "dumpsys", "package", TV_PACKAGE], run)
    match = re.search(r"versionName=(\S+)", package)
    return True, match.group(1) if match else "", tv_in_use(address, run) if waker_busy is None else waker_busy


def waker_busy(name: str, opener=urllib.request.urlopen) -> bool | None:
    """The TV waker's verdict (busy rules; paused counts as idle), or None when it does not answer or no token is set."""
    token = os.environ.get(WAKER_TOKEN_ENV, "")
    short = WAKER_NAMES.get(name)
    if not token or not short:
        return None
    request = urllib.request.Request(f"{WAKER_URL}/state?tv={short}", headers={"Authorization": f"Bearer {token}"})
    try:
        with opener(request, timeout=WAKER_TIMEOUT_S) as reply:
            return bool(json.load(reply)["busy"])
    except (OSError, ValueError, KeyError):
        return None


def phones_in_mdns(run=subprocess.run) -> str:
    return sh(["adb", "mdns", "services"], run)[1]


def seen_state(record: dict, reachable: bool) -> bool:
    """Remember when a device was last reachable; True when it has been off for more than a day (or never seen)."""
    if reachable:
        record["last_seen"] = stamp()
        return False
    last = record.get("last_seen")
    return not last or (now() - dt.datetime.fromisoformat(last)).total_seconds() > STALE_AFTER_S


def collect(state: dict, run=subprocess.run, waker=waker_busy) -> train.Facts:
    records = state.setdefault("devices", {})
    releases = read_releases(run)
    phone_wanted = train.newest_phone(releases)
    mdns = phones_in_mdns(run)
    devices = []
    for name, kind, address, serial in DEVICES:
        record = records.setdefault(name, {})
        failures, error = int(record.get("failures", 0)), str(record.get("last_error", ""))
        if kind == train.TV:
            resolved = resolve_tv(address, serial, run)
            if resolved is None:
                reachable, installed, busy = False, "", False
            else:
                reachable, installed, busy = probe_tv(resolved, run, waker_busy=waker(name))
            if not reachable:
                error = error or "not reachable over adb"
            stale = seen_state(record, reachable)
            device = train.Device(name, kind, reachable, busy, installed, failures, error, stale=stale)
        else:
            reachable = address in mdns
            stale = seen_state(record, reachable)
            record["wanted"] = phone_wanted
            device = train.Device(name, kind, reachable, False, str(record.get("installed", "")), failures, error, phone_wanted, stale)
        if not reachable and failures:
            # a device that went off is a new start: when it comes back it gets its install again, whatever failed before
            record.update(failures=0)
            device = dataclasses.replace(device, failures=0)
        devices.append(device)
    runs = {version: tuple(train.GateRun(**item) for item in items) for version, items in load_gates(state).items()}
    passes = pass_versions()
    worker_up = lock_held(gate_lock_path())
    info = read_json(STATE_DIR / GATE_WORKER_FILE) if worker_up else {}
    free = lease_free(run)
    phase = str(info.get("phase", ""))
    facts = train.Facts(releases, passes, runs, free, worker_up or gate_running(), tuple(devices), 0, "", str(info.get("version", "")), phase, host_load())
    newest = train.candidate(facts)
    wants_gate = newest is not None and newest.version not in passes and train.gate_verdict(runs.get(newest.version, ()))[0] == "open"
    blocked = wants_gate and ((not worker_up and not free) or phase in (train.LEASE_PHASE, train.MACHINE_PHASE))
    return dataclasses.replace(facts, busy_minutes=track_busy(state, blocked), holder=lease_holder() if blocked else "")


# ---------- actions ----------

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


def run_gate(version: str, run=subprocess.run, load=host_load, stall=cpu_stall_s) -> train.GateRun:
    """Run the suite of one release now (the caller holds both host leases) and record the result in gates.json, with the machine
    before the run and when it ended."""
    runs = read_json(STATE_DIR / GATES_FILE).get("runs", {})
    log = STATE_DIR / f"gate-{version}-{len(runs.get(version, [])) + 1}.log"
    started = time.time()
    before, stall_before = load(), stall()
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "happy_path_release.sh"
        if fetch_gate_script(version, script, run):
            code, output = sh(["bash", str(script), version], run, timeout=GATE_TIMEOUT_S, env=dict(os.environ, HOME="/root"), cwd=str(CLONE))
        else:
            code, output = 2, f"no scripts/happy_path_release.sh in {TAG_PREFIX}{version}"
    after = load()
    stalled = round(max(0.0, stall() - stall_before) / max(1.0, time.time() - started), 4)
    watch = train.HostWatch(before, after, stalled)
    log.write_text(output + f"\nmachine before: {before.text()}; at the end: {after.text()}; waited for the processor {stalled:.0%} of the time\n", encoding="utf-8")
    outcome = train.classify_gate(code, version in pass_versions(), failed_step(version, started), watch)
    data = read_json(STATE_DIR / GATES_FILE)
    data.setdefault("runs", {}).setdefault(version, []).append(dataclasses.asdict(outcome))
    write_json(STATE_DIR / GATES_FILE, data)
    return outcome


def own_command(*args: str) -> list[str]:
    return [sys.executable, "-I", str(Path(__file__).resolve()), *args]


def lease_argv(priority: bool, wait: int, name: str, inner: list[str]) -> list[str]:
    """`conduktor-lease` holding `name` while `inner` runs; with `--priority` when asked, so the waiters in line give way."""
    return [LEASE, *(["--priority"] if priority else []), "--wait", str(wait), name, "--", *inner]


def start_gate(action: train.Action, run=subprocess.run) -> str:
    """Start the gate worker as its own transient unit, so the tick does not wait for the suite and the suite outlives the tick."""
    version = action.version
    unit = f"utubot-train-gate-{version.replace('.', '-')}-{int(time.time())}"
    command = [
        SYSTEMD_RUN, "--no-block", "--collect", f"--unit={unit}", f"--property=RuntimeMaxSec={GATE_UNIT_MAX_S}", f"--property=CPUWeight={GATE_CPU_WEIGHT}",
        "--setenv=HOME=/root", f"--setenv=PATH={os.environ.get('PATH', '')}", f"--setenv=UTUBOT_TRAIN_DIR={STATE_DIR}",
        f"--setenv=UTUBOT_CLONE={CLONE}", f"--setenv=PASS_DIR={PASS_DIR}",
    ]
    if action.priority:
        command.append(f"--nice={GATE_PRIORITY_NICE}")
    code, out = sh([*command, *own_command("gate-worker", version, *(["--priority"] if action.priority else []))], run, timeout=60)
    if code != 0:
        return f"gate {version}: could not start the worker: {out.strip()[-200:]}"
    return f"gate {version}: started" + (f" with priority ({action.why})" if action.priority else "")


def gate_worker(version: str, priority: bool, run=subprocess.run, wait_machine=wait_for_machine) -> int:
    """Hold gate.lock, wait for enough free memory (nothing is held while it waits, so a busy host keeps its other work),
    then for the two host leases (the suite's own machine and `android-build`, with priority when asked so the holders in line give way)
    and run gate-exec inside both. Nothing is recorded when the machine or a lease never came: waiting is not a result."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(gate_lock_path(), "a+", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("gate worker: another one is running")
            return 0
        worker_file = STATE_DIR / GATE_WORKER_FILE
        try:
            write_json(worker_file, {"version": version, "since": stamp(), "phase": train.MACHINE_PHASE, "priority": priority})
            if wait_machine() is None:
                print(f"gate worker {version}: the machine had too little free memory for {GATE_MACHINE_WAIT_S} s; nothing was run and nothing is recorded")
                return 0
            write_json(worker_file, {**read_json(worker_file), "phase": train.LEASE_PHASE})
            wait = GATE_PRIORITY_WAIT_S if priority else GATE_LEASE_WAIT_S
            command = lease_argv(priority, GATE_LEASE_WAIT_S, SUITE_LEASE_NAME,
                                 lease_argv(priority, wait, LEASE_NAME, own_command("gate-exec")))
            budget = wait + GATE_LEASE_WAIT_S + GATE_TIMEOUT_S + GATE_TIMEOUT_S // 10
            code, out = sh(command, run, timeout=budget, env=dict(os.environ, HOME="/root"), cwd=str(CLONE))
            print(f"gate worker {version}{' (priority)' if priority else ''}: lease command exit {code}\n{out.strip()[-500:]}")
        finally:
            worker_file.unlink(missing_ok=True)
    return 0


def gate_exec(run=subprocess.run, load=host_load, stall=cpu_stall_s) -> int:
    """Inside both host leases: run the suite for the newest release as of now, so releases published while the worker waited are skipped."""
    version = str(read_json(STATE_DIR / GATE_TARGET_FILE).get("version", ""))
    runs = {v: tuple(train.GateRun(**item) for item in items) for v, items in load_gates({}).items()}
    if not version or version in pass_versions() or train.gate_verdict(runs.get(version, ()))[0] != "open":
        print(f"gate: nothing to run for {version or 'no release'}")
        return 0
    worker_file = STATE_DIR / GATE_WORKER_FILE
    write_json(worker_file, {**read_json(worker_file), "version": version, "phase": train.RUNNING_PHASE, "started": stamp()})
    outcome = run_gate(version, run, load, stall)
    print(f"gate {version}: {outcome.outcome}" + (f" at {outcome.step}" if outcome.step else ""))
    return 0


def promote(version: str, run=subprocess.run) -> tuple[bool, str]:
    code, out = sh(["gh", "release", "edit", f"{TAG_PREFIX}{version}", "-R", REPO, "--prerelease=false", "--latest"], run, timeout=60)
    return code == 0, out.strip()[-200:]


def install_device(device: train.Device, address: str, version: str, state: dict, run=subprocess.run) -> tuple[str, str]:
    """('done' | 'off' | 'busy' | 'failed', detail). An off device, or one another installer is working on, is not a failure."""
    record = state["devices"][device.name]
    if device.kind == train.TV:
        env = dict(os.environ, TV=address, WAIT_MAX_S="0", HOME="/root")
        code, out = sh([TV_INSTALL, "--require-pass", version], run, timeout=INSTALL_TIMEOUT_S, env=env)
    else:
        apk = phone_apk(version, run)
        if apk is None:
            return "failed", f"the release {version} has no phone build to install"
        env = dict(os.environ, PHONE_SERIAL=address, HOME="/root")
        code, out = sh([PHONE_INSTALL, str(apk)], run, timeout=INSTALL_TIMEOUT_S, env=env)
        if code == 0:
            record["installed"] = version
    detail = out.strip().splitlines()[-1] if out.strip() else f"exit {code}"
    if code == 0:
        return "done", detail
    if code == INSTALL_BUSY:
        return "busy", detail
    return ("off" if code in OFF_EXITS else "failed"), detail


def install_one(action: train.Action, facts: train.Facts, state: dict, run=subprocess.run) -> str:
    device = next(d for d in facts.devices if d.name == action.device)
    guess, serial = next((address, serial) for name, _, address, serial in DEVICES if name == device.name)
    address = resolve_tv(guess, serial, run)
    if address is None:
        detail = f"no device with serial {serial} answers"
        state["devices"][device.name]["last_error"] = detail
        return f"install {action.version} on {device.name}: off: {detail}"
    result, detail = install_device(device, address, action.version, state, run)
    record = state["devices"][device.name]
    if result == "done":
        record.update(failures=0, last_error="")
    elif result == "failed":
        record.update(failures=int(record.get("failures", 0)) + 1, last_error=detail)
    elif result == "off":
        record.update(last_error=detail)
    return f"install {action.version} on {device.name}: {result}: {detail}"


def apply_all(actions: list[train.Action], facts: train.Facts, state: dict, run=subprocess.run) -> str:
    """The suite worker is started first (it does not wait), then the promotion, then every install at once."""
    done = []
    for action in actions:
        if action.kind == train.GATE:
            done.append(start_gate(action, run))
    for action in actions:
        if action.kind == train.PROMOTE:
            ok, detail = promote(action.version, run)
            done.append(f"promote {action.version}: " + ("done" if ok else f"failed: {detail}"))
    installs = [action for action in actions if action.kind == train.INSTALL]
    if installs:
        with concurrent.futures.ThreadPoolExecutor(max_workers=INSTALL_WORKERS) as pool:
            done.extend(pool.map(lambda action: install_one(action, facts, state, run), installs))
    return "; ".join(done) or "nothing to do"


def status_record(facts: train.Facts, state: dict, did: str, run=subprocess.run, update: self_update.Result | None = None) -> dict:
    verdict, line, reasons = train.assess(facts)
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
    commit = deploy_check.resolve(MIRROR, f"{TAG_PREFIX}{version}", run) if version else ""
    gate = {"version": facts.gate_version, "phase": facts.gate_phase, "busy_minutes": facts.busy_minutes, "holder": facts.holder,
            "machine": facts.host.text() if facts.host else ""}
    return {
        "at": stamp(), "state": verdict, "line": line, "reasons": [reason.as_dict() for reason in reasons], "did": did,
        "newest": version, "newest_commit": commit, "gate": gate, "devices": devices,
        "train_commit": update.commit if update else "", "train_update": update.line if update else "",
    }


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


def reasons_of(status: dict) -> list[train.Reason]:
    return [
        train.Reason(str(item.get("code", "")), str(item.get("subject", "")), int(item.get("minutes", 0)), str(item.get("holder", "")))
        for item in status.get("reasons", [])
        if isinstance(item, dict) and item.get("code")
    ]


def health_url() -> str:
    url = os.environ.get("UTUBOT_HEALTH_URL")
    if not url:
        raise RuntimeError("UTUBOT_HEALTH_URL is not set (see docs/development.md, 'Release train')")
    return url


def status_line(state: str, line: str, reasons: list[train.Reason]) -> str:
    return f"train: {state}: {line}{train.reason_suffix(reasons)}"


def watch_backend(state: dict, run=subprocess.run, opener=urllib.request.urlopen) -> dict:
    """What the backend reports, for `await`: its commit, whether the mirror knows it (the mirror is refreshed once when not), and since when it has
    reported no known commit (the start is kept in state.json; empty while it does)."""
    short = str(deploy_check.read_health(health_url(), opener).get("commit") or "")
    known = bool(short) and bool(deploy_check.resolve(MIRROR, short, run))
    if short and not known:
        refresh_mirror(run)
        known = bool(deploy_check.resolve(MIRROR, short, run))
    if known:
        state.pop("backend_unknown_since", None)
    else:
        state.setdefault("backend_unknown_since", time.time())
    return {"commit": short, "known": known, "unknown_since": state.get("backend_unknown_since", 0)}


def migrate_gates(state: dict) -> None:
    """The first tick of this version moves the gate runs from state.json to gates.json, where the worker writes them."""
    path = STATE_DIR / GATES_FILE
    if not path.exists():
        write_json(path, {"runs": state.pop("gate_runs", {})})


def keep_commit(update: self_update.Result) -> self_update.Result:
    """The commit the installed code is at: what this tick learned, or what the last status said when it could not tell."""
    if update.commit:
        return update
    return dataclasses.replace(update, commit=str(read_status().get("train_commit", "")))


def tick(dry_run: bool = False, run=subprocess.run) -> dict:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.chmod(0o755)
    with open(STATE_DIR / TICK_LOCK_FILE, "a+", encoding="utf-8") as lock:
        if not dry_run:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return {**read_status(), "did": "another tick is running"}
        update = self_update.Result()
        state = read_json(STATE_DIR / "state.json")
        if not dry_run:
            migrate_gates(state)
            refresh_mirror(run)
            update = keep_commit(self_update.update(run=run, worker_up=lock_held(gate_lock_path())))
        facts = collect(state, run)
        newest = train.candidate(facts)
        if newest is not None and not dry_run:
            write_json(STATE_DIR / GATE_TARGET_FILE, {"version": newest.version, "at": stamp()})
        actions = train.next_actions(facts)
        if dry_run:
            did = "; ".join(f"would {a.kind} {a.version} {a.device}".strip() for a in actions) or "idle"
        else:
            did = apply_all(actions, facts, state, run) if actions else "idle"
        if actions and not dry_run:
            facts = collect(state, run)
        record = status_record(facts, state, did, run, update)
        if not dry_run:
            record["backend"] = watch_backend(state, run)
            write_json(STATE_DIR / "state.json", state)
            write_json(STATE_DIR / "status.json", record)
            append_run(record)
        return record


# ---------- reading the status ----------

def read_status() -> dict:
    return read_json(STATE_DIR / "status.json") or {"state": train.WAIT, "line": "the train has not run yet"}


def refresh_mirror(run=subprocess.run) -> None:
    """Keep a world-readable mirror of main and the release tags, fetched anonymously from the public copy, for `await`."""
    git = ["git", "-c", "safe.directory=*"]
    sh([*git, "-C", str(CLONE), "fetch", "-q", "github", "+refs/heads/main:refs/remotes/github/main", "+refs/tags/utubot-v*:refs/tags/utubot-v*"], run, timeout=180)
    if not MIRROR.exists():
        sh([*git, "init", "-q", "--bare", str(MIRROR)], run)
    sh([*git, "-C", str(MIRROR), "fetch", "-q", "--force", str(CLONE), "+refs/remotes/github/main:refs/heads/main", "+refs/tags/utubot-v*:refs/tags/utubot-v*"], run, timeout=180)
    sh(["chmod", "-R", "a+rX", str(MIRROR)], run)


def refresh_if_root() -> None:
    """The mirror belongs to the root tick; an await that runs as root may refresh it too, any other user cannot and the tick does it within 5 minutes."""
    if os.geteuid() == 0:
        refresh_mirror()


def await_state(status: dict, ref: str, first_seen: float | None = None, run=subprocess.run, opener=urllib.request.urlopen) -> tuple[str, str]:
    """(state, line) as the install step reports it: the train's own verdict, and with a commit also that this commit is live.
    A red newest release is no verdict on a commit whose own release is still to come: a repair that has just merged waits for it."""
    state, line = status["state"], status["line"]
    if not ref:
        return state, line
    if state == train.RED:
        verdict, why = deploy_check.own_release(MIRROR, ref, str(status.get("newest_commit", "")), time.time(), first_seen, run)
        if verdict == deploy_check.WAIT:
            return train.WAIT, f"{why} ({line})"
        return state, line if verdict == deploy_check.OK else why
    backend = status.get("backend") if isinstance(status.get("backend"), dict) else {}
    verdict, why = deploy_check.check(MIRROR, ref, str(status.get("newest_commit", "")), health_url(), time.time(), first_seen, run, opener,
                                      backend.get("unknown_since") or None, refresh_if_root)
    if verdict == deploy_check.RED:
        return train.RED, why
    if verdict == deploy_check.WAIT:
        return train.WAIT, why
    return state, f"{line} ({why})"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="utubot-train")
    sub = parser.add_subparsers(dest="command", required=True)
    tick_parser = sub.add_parser("tick")
    tick_parser.add_argument("--dry-run", action="store_true")
    status_parser = sub.add_parser("status")
    status_parser.add_argument("--json", action="store_true")
    wait_parser = sub.add_parser("await")
    wait_parser.add_argument("ref", nargs="?", default="")
    wait_parser.add_argument("--first-seen", type=float, default=None)
    wait_parser.add_argument("--timeout", type=int, default=AWAIT_TIMEOUT_S)
    wait_parser.add_argument("--json", action="store_true")
    worker_parser = sub.add_parser("gate-worker")
    worker_parser.add_argument("version")
    worker_parser.add_argument("--priority", action="store_true")
    sub.add_parser("gate-exec")
    args = parser.parse_args(argv)
    if args.command == "tick":
        record = tick(args.dry_run)
        print(f"did: {record['did']}")
        print(status_line(record["state"], record["line"], reasons_of(record)))
        return EXIT_LIVE
    if args.command == "gate-worker":
        return gate_worker(args.version, args.priority)
    if args.command == "gate-exec":
        return gate_exec()
    if args.command == "status":
        status = read_status()
        print(json.dumps(status) if args.json else status_line(status["state"], status["line"], reasons_of(status)))
        return STATUS_EXIT.get(status["state"], EXIT_WAIT)
    deadline = time.monotonic() + args.timeout
    while True:
        status = read_status()
        state, line = await_state(status, args.ref, args.first_seen)
        if state != train.WAIT or time.monotonic() >= deadline:
            reasons = reasons_of(status)
            if args.json:
                print(json.dumps({**status, "state": state, "line": line}))
            else:
                print(status_line(state, line, reasons))
            return STATUS_EXIT.get(state, EXIT_WAIT)
        time.sleep(AWAIT_POLL_S)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
