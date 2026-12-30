#!/usr/bin/env python3
"""The automatic extension release, the part that touches the host. Timer-driven, no model. Standard library only.

    driver.py tick [--dry-run]        look at main and at what the server serves; when main has a higher extension version whose commit passed
                                      conduktor/gate: clean checkout of that commit, build, lint, sign unlisted at Mozilla, live check of the
                                      SIGNED package in a real Firefox against the live server, copy the package and then updates.json to
                                      svc, check the public download by hash. --dry-run reads and decides, and does nothing else.
    driver.py status [--json]         print the last status line; exit 0 idle or released, 75 wait, 1 failed
    driver.py live-check XPI [--no-video]   the live check alone, for a package that is already signed (a rehearsal)
    driver.py allow-resign VERSION    a person's word that Mozilla does not hold VERSION: lifts the block on signing it again

Every failure ends as one swarm line to conduktor-dev naming the step. Mozilla is never retried: before it is called, `signed-versions.log`
(append-only, fsynced, never pruned) records `started`; a version with a `started` and no kept package is blocked until a person runs
`allow-resign` (only a failure that provably came before the upload, exit 2 or 3 of sign.sh, is recorded as `aborted` and may be tried again).
The signed package is written straight into signed/<version>/ and reused by every later run. At most 3 signing tries a day (counted from the
ledger, so a lost state file cannot reset it), and 0.1.0 is never signed. The channel is unlisted: never a public listing.
Secrets stay in the environment of the child that needs them: never in an argument, a log line or a message.

Required in the environment: $UTUBOT_FORGEJO, the Forgejo base URL (no default; the service gets it from a drop-in
EnvironmentFile or an Environment= line, e.g. via `systemctl edit utubot-ext-release`), and $FORGEJO_TOKEN, which
`vault-run forgejo-conduktor-bot` injects. Without $UTUBOT_FORGEJO the first forge() call stops with a clear error.

State lives in $UTUBOT_EXT_RELEASE_DIR (default /var/lib/utubot-ext-release): state.json, status.json, signed/, tools/ (the pinned Firefox
and geckodriver), logs/, work/, tick.lock. `touch hold` in it pauses the timer. Docs: docs/development.md, "Extension release".
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import dataclasses
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan  # noqa: E402

CODE_DIR = Path(__file__).resolve().parent
STATE_DIR = Path(os.environ.get("UTUBOT_EXT_RELEASE_DIR", "/var/lib/utubot-ext-release"))
REPO = "evrenesat/u-tubot"
EXTENSION_ID = "extension@utubot.dev"
PUBLIC_EXT = os.environ.get("UTUBOT_PUBLIC_EXT", "https://utubot.evren.io/ext")
UPDATES_URL = f"{PUBLIC_EXT}/updates.json"
PACKAGE_URL = PUBLIC_EXT + "/u-tubot-{version}.xpi"
SERVER_ADDRESS = os.environ.get("UTUBOT_LIVE_SERVER", "utubot.evren.io")
WANTED_VIDEO = os.environ.get("UTUBOT_LIVE_VIDEO", "dQw4w9WgXcQ")
VIDEO_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
AMO_KEY_ITEM = "addons.mozilla.org api key"
SWARM_FROM = os.environ.get("UTUBOT_SWARM_FROM", "utubot")
SWARM_TO = "conduktor-dev"
SVC_SHELL = os.environ.get(
    "UTUBOT_SVC_SHELL",
    "ssh ops-agent 'ssh -i /root/.ssh/svc-deploy -o IdentitiesOnly=yes -o BatchMode=yes "
    "-o UserKnownHostsFile=/root/.ssh/svc-deploy-known-hosts root@192.168.1.97 bash -s'",
)
SVC_ENV = (
    "cd /opt/u-tubot/ai-backend && set -a && . /etc/utubot/env >/dev/null 2>&1; set +a\n"
    "export UTUBOT_CONFIG=/etc/utubot/config.toml HOME=/var/lib/utubot\n"
)
SVC_EXT_DIR = "/var/lib/utubot/app/ext"
SVC_DB = "/var/lib/utubot/utubot.sqlite"
SVC_OWNER = "owner"
SVC_UNIT = "utubot"
KEEP_PACKAGES = 5
PAIR_WINDOW_MARGIN_S = 5
LEDGER_FILE = "signed-versions.log"
LEDGER_EVENTS = ("started", "aborted", "signed", "released")
PRE_UPLOAD_EXITS = (2, 3)
LIVE_TRIES_PER_DAY = 3
LOG_KEEP_S = 14 * 24 * 3600
TEST_DEVICE_LABEL = "Firefox%"
HTTP_TIMEOUT_S = 30
SVC_TIMEOUT_S = 180
NPM_TIMEOUT_S = 900
SIGN_TIMEOUT_S = 1200
LIVE_TIMEOUT_S = 900
PUBLIC_CHECK_TRIES = 3
PUBLIC_CHECK_PAUSE_S = 5
DETAIL_CHARS = 200
LOCK_FILE = "tick.lock"
PAIR_LINE = re.compile(r"pairing code for \S+: (\S+)")
CHILD_ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "XDG_RUNTIME_DIR")


class StepError(Exception):
    def __init__(self, step: str, detail: str, code: int | None = None):
        super().__init__(f"{step}: {detail}")
        self.step = step
        self.detail = detail
        self.code = code
        self.log = ""


SECRET_VALUES: set[str] = set()
TOKEN_PATTERNS = (
    re.compile(r"eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*"),
    re.compile(r"(?i)\b(?:jwt|bearer|token)[ :=]+[\w.~+/-]{16,}"),
    re.compile(r"(?i)(?:AMO_JWT_\w+|api[_-]?(?:key|secret))[ :=]+\S+"),
    re.compile(r"\b[0-9a-fA-F]{64}\b"),
)
REDACTED = "<redacted>"


def redact(text: str) -> str:
    """Nothing that looks like a key or token, and none of the secret values this process knows, leaves in a log line or a message."""
    for value in SECRET_VALUES:
        if value:
            text = text.replace(value, REDACTED)
    for pattern in TOKEN_PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def short(text: str) -> str:
    line = next((row.strip() for row in reversed(redact(text).strip().splitlines()) if row.strip()), "")
    return line[:DETAIL_CHARS]


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Host:
    """Everything that touches the world; tests replace it."""

    def __init__(self, state_dir: Path = STATE_DIR):
        self.dir = state_dir
        self.now = time.time

    def run(self, argv: list[str], *, timeout: float | None = None, input: str | None = None, env: dict[str, str] | None = None, cwd=None) -> subprocess.CompletedProcess:
        """A child in its own process group (a timeout kills the whole group), with the minimal environment unless the caller gives one."""
        process = subprocess.Popen(  # noqa: S603 - argv lists only
            argv, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env=env if env is not None else child_env(), cwd=cwd, start_new_session=True,
        )
        try:
            out, err = process.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise
        return subprocess.CompletedProcess(argv, process.returncode, out, err)

    def http(self, url: str, *, auth: bool = False, binary: bool = False, method: str = "GET", payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        token = os.environ.get("FORGEJO_TOKEN")
        if auth and token:
            request.add_unredirected_header("Authorization", f"token {token}")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as response:  # noqa: S310 - the forge and the public host only
            body = response.read()
        if binary:
            return body
        if not body.strip():
            return None
        return json.loads(body)

    def svc(self, script: str) -> subprocess.CompletedProcess:
        return self.run(["bash", "-c", SVC_SHELL], input=SVC_ENV + script, timeout=SVC_TIMEOUT_S)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


def child_env(**extra: str) -> dict[str, str]:
    env = {key: os.environ[key] for key in CHILD_ENV_KEEP if key in os.environ}
    env.update(extra)
    return env


def read_json(path: Path, default):
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return default
    except OSError:
        raise
    try:
        return json.loads(text)
    except ValueError:
        path.replace(path.with_name(f"{path.name}.corrupt-{int(time.time())}"))
        return default


def write_json(path: Path, value) -> None:
    """The file is complete or absent: written to a temporary name, fsynced, renamed, the directory fsynced."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(value, indent=2, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    fsync_dir(path.parent)


def fsync_dir(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def ledger_append(host: Host, version: str, event: str, detail: str = "") -> None:
    """One fsynced line in the append-only ledger of what was sent to Mozilla. It is never pruned and never rewritten."""
    path = host.dir / LEDGER_FILE
    line = f"{int(host.now())} {version} {event} {detail}".rstrip() + "\n"
    descriptor = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        size = os.fstat(descriptor).st_size
        if size and os.pread(descriptor, 1, size - 1) != b"\n":
            line = "\n" + line
        os.write(descriptor, line.encode())
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    fsync_dir(host.dir)


def ledger_read(host: Host) -> list[tuple[float, str, str, str]]:
    rows = []
    try:
        text = (host.dir / LEDGER_FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        return rows
    for line in text.splitlines():
        parts = line.split(maxsplit=3)
        if len(parts) >= 3 and parts[0].isdigit():
            rows.append((float(parts[0]), parts[1], parts[2], parts[3] if len(parts) > 3 else ""))
    return rows


def ledger_summary(host: Host) -> tuple[tuple[float, ...], dict[str, str], dict[str, str]]:
    """(the times of every signing try, the last event per version, the commit of the last `started` per version)."""
    tries: list[float] = []
    last: dict[str, str] = {}
    commits: dict[str, str] = {}
    for at, version, event, detail in ledger_read(host):
        if event not in LEDGER_EVENTS:
            event = "started"
        if event == "started":
            tries.append(at)
            commits[version] = detail.split()[0] if detail else ""
        last[version] = event
    return tuple(tries), last, commits


def forgejo_url() -> str:
    url = os.environ.get("UTUBOT_FORGEJO")
    if not url:
        raise RuntimeError("UTUBOT_FORGEJO is not set (see docs/development.md, 'Extension release')")
    return url


def forge(host: Host, path: str, **kwargs):
    return host.http(f"{forgejo_url()}/api/v1/repos/{REPO}{path}", auth=True, **kwargs)


def served_version(host: Host) -> str | None:
    try:
        updates = host.http(UPDATES_URL)["addons"][EXTENSION_ID]["updates"]
        return max((entry["version"] for entry in updates), key=plan.version_key)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def gate_state(host: Host, sha: str) -> str | None:
    statuses = forge(host, f"/commits/{sha}/status").get("statuses") or []
    return next((row.get("status") for row in statuses if row.get("context") == plan.GATE_CONTEXT), None)


def kept_package(host: Host, version: str) -> Path | None:
    package = host.dir / "signed" / version / f"u-tubot-{version}.xpi"
    return package if package.exists() else None


def collect_facts(host: Host, state: dict) -> tuple[plan.Facts, list[str]]:
    problems: list[str] = []
    sha = version = gate = None
    try:
        sha = forge(host, "/branches/main")["commit"]["id"]
        version = base64.b64decode(forge(host, f"/contents/extension/version?ref={sha}")["content"]).decode().strip()
        gate = gate_state(host, sha)
    except (OSError, ValueError, KeyError, TypeError) as error:
        problems.append(f"forge: {type(error).__name__}: {error}")
    tries, last, commits = ledger_summary(host)
    kept = version is not None and kept_package(host, version) is not None
    signed_record = state.get("signed") or {}
    release_sha = signed_record.get("sha") if signed_record.get("version") == version else commits.get(version)
    release_sha = release_sha or sha
    tagged = None
    if version is not None and release_sha is not None:
        try:
            tag = forge(host, f"/tags/utubot-ext-v{version}")
            if ((tag or {}).get("commit") or {}).get("sha") == release_sha:
                tagged = version
        except urllib.error.HTTPError as error:
            if error.code != 404:
                problems.append(f"forge tag: HTTP {error.code}")
        except (OSError, ValueError, TypeError) as error:
            problems.append(f"forge tag: {type(error).__name__}: {error}")
    failure = state.get("failure") or {}
    facts = plan.Facts(
        now=host.now(),
        main_sha=sha,
        main_version=version,
        gate=gate,
        served_version=served_version(host),
        hold=(host.dir / "hold").exists(),
        signed_version=version if kept else None,
        tagged_version=tagged,
        sign_blocked=version is not None and last.get(version) in ("started", "signed") and not kept,
        sign_tries=tries,
        last_failure_at=failure.get("at"),
        last_failure_version=failure.get("version"),
    )
    return facts, problems


def log_path(host: Host, version: str, step: str) -> Path:
    path = host.dir / "logs" / f"{version}-{step}-{int(host.now())}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    return path


def write_log(path: Path, text: str) -> None:
    path.write_text(redact(text), encoding="utf-8")
    path.chmod(0o600)


def prune_logs(host: Host) -> None:
    for path in (host.dir / "logs").glob("*.log"):
        with contextlib.suppress(OSError):
            if host.now() - path.stat().st_mtime > LOG_KEEP_S:
                path.unlink()


def run_step(host: Host, version: str, step: str, argv: list[str], *, timeout: int, **kwargs) -> subprocess.CompletedProcess:
    log = log_path(host, version, step)
    try:
        result = host.run(argv, timeout=timeout, **kwargs)
    except subprocess.TimeoutExpired:
        raise StepError(step, f"took longer than {timeout // 60} min") from None
    except OSError as error:
        raise StepError(step, f"could not start {os.path.basename(argv[0])}: {error}") from None
    text = f"$ {' '.join(argv[:3])} ...\n{result.stdout}\n{result.stderr}"
    write_log(log, text)
    if result.returncode != 0:
        error = StepError(step, f"{os.path.basename(argv[0])} exit {result.returncode}: {short(result.stderr) or short(result.stdout)}", result.returncode)
        error.log = redact(text)
        raise error
    return result


def checkout(host: Host, sha: str | None, version: str) -> Path:
    """A clean tree of exactly this commit, from the forge's archive of it."""
    if not sha:
        raise StepError("checkout", "the commit on main could not be read")
    work = host.dir / "work"
    target = work / f"{version}-{sha[:12]}"
    shutil.rmtree(work, ignore_errors=True)
    target.mkdir(parents=True)
    try:
        archive = forge(host, f"/archive/{sha}.tar.gz", binary=True)
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            tar.extractall(target, filter="data")
    except (OSError, tarfile.TarError, ValueError) as error:
        raise StepError("checkout", f"{type(error).__name__}: {str(error)[:DETAIL_CHARS]}") from None
    roots = [entry for entry in target.iterdir() if entry.is_dir()]
    tree = roots[0] if len(roots) == 1 else target
    found = (tree / "extension" / "version").read_text(encoding="utf-8").strip() if (tree / "extension" / "version").exists() else None
    if found != version:
        raise StepError("checkout", f"extension/version at {sha[:8]} is {found!r}, not {version}")
    return tree


def build(host: Host, tree: Path, version: str) -> None:
    ext = tree / "extension"
    env = child_env(UTUBOT_EXT_UPDATE_URL=UPDATES_URL)
    run_step(host, version, "build", ["npm", "ci", "--no-audit", "--no-fund", "--prefer-offline"], timeout=NPM_TIMEOUT_S, cwd=ext, env=env)
    run_step(host, version, "build", ["node", "scripts/release.mjs", "--dry-run", "--out", str(host.dir / "work" / "dry")], timeout=NPM_TIMEOUT_S, cwd=ext, env=env)


def assert_unlisted(tree: Path) -> None:
    """The signing script of the tree being built runs with the Mozilla keys: it must name the unlisted channel and no other."""
    text = (tree / "extension" / "scripts" / "release.mjs").read_text(encoding="utf-8")
    channels = re.findall(r"channel\s*:\s*[\"']([a-z]+)[\"']", text)
    if channels != ["unlisted"]:
        raise StepError("sign", f"release.mjs names the channels {channels}, not only unlisted; nothing was sent to Mozilla")


def check_signed_package(version: str, directory: Path) -> Path:
    """The kept package and updates.json must be what Firefox will accept: signed, this version and id, pointing at this server."""
    package = directory / f"u-tubot-{version}.xpi"
    updates = directory / "updates.json"
    try:
        with zipfile.ZipFile(package) as archive:
            names = set(archive.namelist())
            manifest = json.loads(archive.read("manifest.json"))
        entry = json.loads(updates.read_text(encoding="utf-8"))["addons"][EXTENSION_ID]["updates"][0]
        digest = sha256_of(package)
    except (OSError, zipfile.BadZipFile, KeyError, IndexError, ValueError) as error:
        raise StepError("sign", f"the signed package or updates.json is unreadable: {type(error).__name__}") from None
    if "META-INF/mozilla.rsa" not in names:
        raise StepError("sign", "the package carries no Mozilla signature")
    gecko = manifest.get("browser_specific_settings", {}).get("gecko", {})
    if manifest.get("version") != version or gecko.get("id") != EXTENSION_ID or gecko.get("update_url") != UPDATES_URL:
        raise StepError("sign", f"the package is {manifest.get('version')} / {gecko.get('id')} / {gecko.get('update_url')}, not {version} / {EXTENSION_ID} / {UPDATES_URL}")
    if entry.get("version") != version or entry.get("update_hash") != f"sha256:{digest}" or entry.get("update_link") != PACKAGE_URL.format(version=version):
        raise StepError("sign", "updates.json does not describe the signed package")
    return package


def ensure_tag(host: Host, version: str, sha: str) -> None:
    """The forge tag utubot-ext-v<version> must point at the released main commit: create it, or move a stale tag."""
    name = f"utubot-ext-v{version}"
    try:
        existing = forge(host, f"/tags/{name}")
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise StepError("tag", f"reading {name} failed: HTTP {error.code}") from None
        existing = None
    except OSError as error:
        raise StepError("tag", f"reading {name} failed: {type(error).__name__}") from None
    if existing is not None:
        commit = (existing.get("commit") or {}).get("sha")
        if commit == sha:
            return
        try:
            forge(host, f"/tags/{name}", method="DELETE")
        except urllib.error.HTTPError as error:
            raise StepError("tag", f"removing {name} failed: HTTP {error.code}") from None
        except OSError as error:
            raise StepError("tag", f"removing {name} failed: {type(error).__name__}") from None
    try:
        forge(host, "/tags", method="POST", payload={"tag_name": name, "target": sha})
    except urllib.error.HTTPError as error:
        raise StepError("tag", f"{name} could not be created: HTTP {error.code}") from None
    except OSError as error:
        raise StepError("tag", f"{name} could not be created: {type(error).__name__}") from None


def fsync_file(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_updates(directory: Path, version: str, package: Path) -> None:
    """updates.json for a signed package, in the shape release.mjs writes it (used when a crash left the package without it)."""
    with zipfile.ZipFile(package) as archive:
        gecko = json.loads(archive.read("manifest.json")).get("browser_specific_settings", {}).get("gecko", {})
    entry = {
        "version": version,
        "update_link": PACKAGE_URL.format(version=version),
        "update_hash": f"sha256:{sha256_of(package)}",
        "applications": {"gecko": {"strict_min_version": gecko.get("strict_min_version", "")}},
    }
    write_json(directory / "updates.json", {"addons": {EXTENSION_ID: {"updates": [entry]}}})


def adopt(host: Host, version: str) -> dict | None:
    """The record of a package that is kept on disk for this version (a restart or a lost state file does not make it unsigned)."""
    directory = host.dir / "signed" / version
    package = directory / f"u-tubot-{version}.xpi"
    if package.exists() and not (directory / "updates.json").exists():
        write_updates(directory, version, package)
    if kept_package(host, version) is None:
        return None
    package = check_signed_package(version, directory)
    _, _, commits = ledger_summary(host)
    return {"version": version, "package": package.name, "sha256": sha256_of(package), "sha": commits.get(version) or None, "checked": False, "published": False}


def sign(host: Host, state: dict, tree: Path, sha: str, version: str) -> dict:
    """Signs once. `started` is in the fsynced ledger before Mozilla is called; the package is written straight into its durable directory."""
    if plan.version_key(version) in plan.FORBIDDEN_VERSIONS:
        raise StepError("sign", f"{version} is never signed")
    assert_unlisted(tree)
    if gate_state(host, sha) != plan.GATE_PASSED:
        raise StepError("sign", f"conduktor/gate is no longer success for {sha[:8]}; nothing was sent to Mozilla")
    directory = host.dir / "signed" / version
    if directory.exists():
        directory.replace(directory.with_name(f".{version}.unfinished-{int(host.now())}"))
    directory.mkdir(parents=True)
    ledger_append(host, version, "started", sha)
    try:
        run_step(
            host, version, "sign",
            ["vault-run", AMO_KEY_ITEM, "--", "bash", str(CODE_DIR / "sign.sh"), str(tree / "extension"), version, str(directory)],
            timeout=SIGN_TIMEOUT_S, env=child_env(UTUBOT_EXT_UPDATE_URL=UPDATES_URL),
        )
    except StepError as error:
        if error.code in PRE_UPLOAD_EXITS:
            ledger_append(host, version, "aborted", f"exit {error.code}")
            raise
        raise StepError("sign", f"{error.detail} (the version stays blocked: a person must look at Mozilla)", error.code) from None
    package = check_signed_package(version, directory)
    for kept in (package, directory / "updates.json"):
        fsync_file(kept)
    fsync_dir(directory)
    ledger_append(host, version, "signed", sha256_of(package))
    record = {"version": version, "package": package.name, "sha256": sha256_of(package), "sha": sha, "checked": False, "published": False}
    state["signed"] = record
    save_state(host, state)
    return record


def ensure_tools(host: Host, tree: Path, version: str) -> Path:
    """The pinned Firefox and geckodriver of the e2e suite, kept outside the throwaway checkout; fetched again when tools.lock changes."""
    tools = host.dir / "tools"
    lock = tree / "extension" / "tests" / "e2e" / "tools.lock"
    wanted = sha256_of(lock)
    stamp = tools / "lock.sha256"
    if (tools / "firefox" / "firefox").exists() and (tools / "geckodriver").exists() and stamp.exists() and stamp.read_text().strip() == wanted:
        return tools
    shutil.rmtree(tools, ignore_errors=True)
    snippet = "import pathlib, sys; sys.path.insert(0, sys.argv[1]); import download_tools; download_tools.main(pathlib.Path(sys.argv[2]))"
    run_step(host, version, "live_check", ["python3", "-c", snippet, str(lock.parent), str(tools)], timeout=NPM_TIMEOUT_S, env=child_env())
    stamp.write_text(wanted + "\n", encoding="utf-8")
    return tools


def svc_ok(host: Host, step: str, script: str, version: str, *, keep_log: bool = True) -> str:
    try:
        result = host.svc(script)
    except (subprocess.TimeoutExpired, OSError) as error:
        raise StepError(step, f"svc did not answer: {type(error).__name__}") from None
    if keep_log:
        write_log(log_path(host, version, f"{step}-svc"), result.stdout + "\n" + result.stderr)
    if result.returncode != 0:
        raise StepError(step, f"svc exit {result.returncode}: {short(result.stderr) or short(result.stdout)}")
    return result.stdout


def svc_devices(host: Host, version: str) -> list[str]:
    out = svc_ok(host, "live_check", f".venv/bin/utubot user devices {SVC_OWNER}\n", version)
    return [line.split()[0] for line in out.splitlines() if line.strip()]


def svc_pair_code(host: Host, version: str) -> str:
    out = svc_ok(host, "live_check", f".venv/bin/utubot user pair {SVC_OWNER}\n", version, keep_log=False)
    match = PAIR_LINE.search(out)
    if not match:
        raise StepError("live_check", "svc gave no pairing code")
    SECRET_VALUES.add(match.group(1))
    return match.group(1)


def svc_pick_video(host: Host, version: str) -> tuple[str, str]:
    """The video of the live check and the epoch seconds on svc: a video with a stored transcript and cached summaries."""
    out = svc_ok(
        host, "live_check",
        f"date +%s\nsqlite3 -readonly {SVC_DB} \"select t.video_id || '|' || (select count(*) from summaries s where s.video_id = t.video_id) "
        "from (select distinct video_id from transcripts) t\"\n",
        version,
    )
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    rows = []
    for line in lines[1:]:
        video, _, count = line.partition("|")
        if VIDEO_PATTERN.match(video) and count.isdigit() and int(count) > 0:
            rows.append((video, int(count)))
    video = plan.pick_video(rows, WANTED_VIDEO)
    if video is None:
        raise StepError("live_check", "the server has no video with a stored transcript and a cached summary")
    return video, lines[0]


def svc_transcript_state(host: Host, video: str, version: str) -> str:
    return svc_ok(host, "live_check", f"sqlite3 -readonly {SVC_DB} \"select video_id, source, fetched_at from transcripts where video_id = '{video}' order by 1, 2, 3\"\n", version).strip()


def svc_summary_requests(host: Host, video: str, since: str, version: str) -> int:
    out = svc_ok(
        host, "live_check",
        f"journalctl -u {SVC_UNIT} --since @{int(since)} --no-pager | grep -c 'GET /v1/videos/{video}/summary.* 200' || true\n",
        version,
    )
    return int(out.strip().splitlines()[-1]) if out.strip() else 0


def live_check(host: Host, tree: Path, package: Path, version: str, *, with_video: bool = True) -> dict:
    ext = tree / "extension"
    e2e = ext / "tests" / "e2e"
    tools = ensure_tools(host, tree, version)
    video, since = svc_pick_video(host, version)
    skew = int(since) - int(host.now())
    before = svc_transcript_state(host, video, version) if with_video else ""
    devices_before = svc_devices(host, version)
    code = svc_pair_code(host, version)
    shots = host.dir / "work" / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    window_file = host.dir / "work" / "pair-window.json"
    window_file.unlink(missing_ok=True)
    argv = [
        "uv", "run", "-q", "--project", str(e2e), "python", str(CODE_DIR / "live_check.py"),
        "--xpi", str(package), "--tools", str(tools), "--user-js", str(e2e / "user.js"),
        "--server", SERVER_ADDRESS, "--video", video, "--shots", str(shots), "--window-file", str(window_file),
    ] + ([] if with_video else ["--no-video"])
    failure: StepError | None = None
    leftover: StepError | None = None
    try:
        run_step(host, version, "live_check", argv, timeout=LIVE_TIMEOUT_S, env=child_env(UTUBOT_PAIR_CODE=code, SE_OFFLINE="true"))
    except StepError as error:
        failure = error
    log_text = failure.log if failure else ""
    try:
        revoke_test_device(host, version, devices_before, window_file, skew, expect_device=failure is None)
    except StepError as error:
        leftover = error
    if failure:
        fail_line = next((row for row in log_text.splitlines() if row.startswith("FAIL ")), None)
        detail = fail_line[5:DETAIL_CHARS] if fail_line else failure.detail
        raise StepError("live_check", f"{detail} ({leftover.detail})" if leftover else detail)
    if leftover:
        raise leftover
    if with_video:
        if svc_transcript_state(host, video, version) != before:
            raise StepError("live_check", f"the server fetched a transcript of {video} during the check")
        if svc_summary_requests(host, video, since, version) < 1:
            raise StepError("live_check", f"the server log shows no answered summary request for {video}")
    return {"video": video, "shots": str(shots)}


def revoke_test_device(host: Host, version: str, before: list[str], window_file: Path, skew: int, *, expect_device: bool) -> None:
    """Revokes the device the live check paired: new since before the check, a Firefox, and made while its pairing code was being redeemed
    (the window is moved by the clock difference to svc). On any doubt (none after a passed pairing, or several such devices) nothing
    is revoked and the failure names the situation."""
    window = read_json(window_file, None)
    if window is None or "to" not in window:
        if expect_device:
            raise StepError("live_check", "the pairing window was not recorded; the test device was not revoked")
        extra = [device for device in svc_devices(host, version) if device not in before]
        if extra:
            raise StepError("live_check", f"a test device may have been left paired and was not revoked: {' '.join(extra)}")
        return
    try:
        low = int(window["from"]) + skew - PAIR_WINDOW_MARGIN_S
        high = int(window["to"]) + skew + PAIR_WINDOW_MARGIN_S
        out = svc_ok(
            host, "live_check",
            f"sqlite3 -readonly {SVC_DB} \"select id from device_tokens where user = '{SVC_OWNER}' and device like '{TEST_DEVICE_LABEL}' "
            f"and created_at between {low} and {high}\"\n",
            version,
        )
        inside = out.split()
        added = [device for device in svc_devices(host, version) if device not in before and device in inside]
        if len(added) == 1:
            svc_ok(host, "live_check", f".venv/bin/utubot user revoke {added[0]}\n", version)
        elif added:
            raise StepError("live_check", f"the test device could not be told from others and was not revoked: {' '.join(added)}")
        elif expect_device:
            raise StepError("live_check", "the paired test device was not found, so it was not revoked")
    except StepError as error:
        if "not revoked" in error.detail or "was not found" in error.detail:
            raise
        raise StepError("live_check", f"the test device could not be revoked: {error.detail}") from None


def encode_block(path: Path) -> str:
    return base64.encodebytes(path.read_bytes()).decode()


def publish(host: Host, record: dict, version: str) -> None:
    keep = host.dir / "signed" / version
    package = keep / record["package"]
    updates = keep / "updates.json"
    script = (
        "set -eu\n"
        f"D={SVC_EXT_DIR}\n"
        'put() { tmp="$D/.$1.tmp"; base64 -d > "$tmp"; echo "$2  $tmp" | sha256sum -c - >/dev/null; '
        '[ ! -e "$D/updates.json" ] || chown --reference="$D/updates.json" "$tmp"; chmod 0644 "$tmp"; mv -f "$tmp" "$D/$1"; }\n'
        f"put {record['package']} {record['sha256']} <<'B64'\n{encode_block(package)}B64\n"
        f"put updates.json {sha256_of(updates)} <<'B64'\n{encode_block(updates)}B64\n"
        f"ls $D/u-tubot-*.xpi | sort -V | head -n -{KEEP_PACKAGES} | xargs -r rm -f\n"
    )
    svc_ok(host, "publish", script, version)


def verify_public(host: Host, record: dict, version: str) -> None:
    last = "no answer"
    for attempt in range(PUBLIC_CHECK_TRIES):
        if attempt:
            host.sleep(PUBLIC_CHECK_PAUSE_S)
        try:
            body = host.http(PACKAGE_URL.format(version=version), binary=True)
            if hashlib.sha256(body).hexdigest() != record["sha256"]:
                last = "the public download differs from the signed package"
                continue
            if served_version(host) != version:
                last = f"updates.json serves {served_version(host)}, not {version}"
                continue
            return
        except OSError as error:
            last = f"{type(error).__name__}: {error}"
    raise StepError("verify", last[:DETAIL_CHARS])


def save_state(host: Host, state: dict) -> None:
    write_json(host.dir / "state.json", state)


def report(host: Host, text: str) -> bool:
    result = host.run(["conduktor-swarm", SWARM_FROM, "swarm", "send", SWARM_TO, redact(text)], timeout=HTTP_TIMEOUT_S)
    return result.returncode == 0


def release(host: Host, state: dict, facts: plan.Facts, progress: dict) -> str:
    version, sha = facts.main_version, facts.main_sha
    record = state.get("signed") if (state.get("signed") or {}).get("version") == version else None
    if record is not None and kept_package(host, version) is None:
        record = None
    progress["step"] = "sign"
    record = record or adopt(host, version)
    release_sha = (record or {}).get("sha") or sha
    progress["step"] = "checkout"
    tree = checkout(host, release_sha, version)
    if record is None:
        progress["step"] = "build"
        build(host, tree, version)
        progress["step"] = "sign"
        record = sign(host, state, tree, sha, version)
    state["signed"] = record
    package = host.dir / "signed" / version / record["package"]
    already_published = plan.version_key(version) <= plan.version_key(facts.served_version)
    if not record["checked"] and not already_published:
        progress["step"] = "live_check"
        recent = [at for at in state.get("live_tries", []) if host.now() - at < plan.DAY_S]
        if len(recent) >= LIVE_TRIES_PER_DAY:
            raise StepError("live_check", f"{LIVE_TRIES_PER_DAY} live checks of YouTube pages in the last 24 h; no more today")
        state["live_tries"] = [*recent, host.now()]
        save_state(host, state)
        live_check(host, tree, package, version)
        record["checked"] = True
        save_state(host, state)
    progress["step"] = "tag"
    ensure_tag(host, version, release_sha)
    record["tagged"] = True
    save_state(host, state)
    if not record["published"]:
        progress["step"] = "publish"
        if already_published:
            record["published"] = True
            save_state(host, state)
        else:
            publish(host, record, version)
            record["published"] = True
            save_state(host, state)
    progress["step"] = "verify"
    verify_public(host, record, version)
    return f"{version} is released: signed, checked in Firefox, published, public download matches"


def fail(host: Host, state: dict, version: str, error: StepError) -> str:
    now = host.now()
    previous = state.get("failure") or {}
    line = f"ext-release: {version} failed at {error.step}: {error.detail}"
    if plan.should_report(error.step, previous.get("reported_step"), previous.get("reported_at"), now):
        delivered = False
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            delivered = report(host, line)
        reported = {"reported_step": error.step, "reported_at": now} if delivered else {}
    else:
        reported = {key: previous[key] for key in ("reported_step", "reported_at") if key in previous}
    state["failure"] = {"version": version, "step": error.step, "detail": error.detail, "at": now, **reported}
    save_state(host, state)
    return line


def status_line(state_name: str, text: str) -> str:
    return f"ext-release: {state_name}: {text}"


def write_status(host: Host, state_name: str, text: str, extra: dict | None = None) -> str:
    line = status_line(state_name, text)
    write_json(host.dir / "status.json", {"state": state_name, "line": line, "at": host.now(), **(extra or {})})
    return line


def dry_run_report(host: Host, facts: plan.Facts, decision: plan.Decision, problems: list[str]) -> list[str]:
    rows = [
        f"main commit:      {facts.main_sha}",
        f"main version:     {facts.main_version}",
        f"conduktor/gate:   {facts.gate}",
        f"served version:   {facts.served_version}",
        f"signed (on disk): {facts.signed_version}",
        f"sign blocked:     {facts.sign_blocked}",
        f"signing tries 24h: {plan.tries_today(facts)} of {plan.SIGN_TRIES_PER_DAY}",
        f"hold file:        {facts.hold}",
        f"decision:         {decision.kind}: {decision.line}",
    ]
    rows += [f"problem:          {problem}" for problem in problems]
    try:
        video, _ = svc_pick_video(host, "dry-run")
        rows.append(f"svc reachable:    yes; the live check would use video {video} (stored transcript, cached summaries)")
        listing = svc_ok(host, "dry_run", f"ls {SVC_EXT_DIR}\n", "dry-run").split()
        rows.append(f"svc ext dir:      {' '.join(listing)}")
    except StepError as error:
        rows.append(f"svc reachable:    no ({error.detail})")
    if decision.kind == plan.Kind.RUN:
        rows.append("would do:         " + ", ".join(plan.STEPS) + " (nothing is signed, copied or opened in a dry run)")
    return rows


def tick(host: Host, *, dry_run: bool) -> tuple[int, list[str]]:
    token = os.environ.get("FORGEJO_TOKEN")
    if token:
        SECRET_VALUES.add(token)
    state = read_json(host.dir / "state.json", {})
    facts, problems = collect_facts(host, state)
    decision = plan.next_action(facts)
    out: list[str] = []
    if dry_run:
        out += dry_run_report(host, facts, decision, problems)
        out.append(status_line(decision.kind, decision.line + " (dry run)"))
        return 0, out
    prune_logs(host)
    if decision.kind == plan.Kind.REFUSE:
        previous = state.get("refused") or {}
        if plan.should_report("refuse", previous.get("step"), previous.get("at"), host.now()):
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                if report(host, f"ext-release: {decision.line}"):
                    state["refused"] = {"step": "refuse", "at": host.now()}
                    save_state(host, state)
        out.append(write_status(host, "refuse", decision.line))
        return 1, out
    if decision.kind != plan.Kind.RUN:
        out.append(write_status(host, decision.kind, decision.line))
        return (0 if decision.kind == plan.Kind.IDLE else 75), out
    progress = {"step": "checkout"}
    try:
        text = release(host, state, facts, progress)
    except StepError as error:
        failure = error
    except Exception as error:  # noqa: BLE001 - whatever breaks is one failure line with its step, never a silent crash
        failure = StepError(progress["step"], f"{type(error).__name__}: {short(str(error))}")
    else:
        state.pop("failure", None)
        save_state(host, state)
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            report(host, f"ext-release: {text}")
        out.append(write_status(host, "released", text))
        return 0, out
    line = fail(host, state, facts.main_version, failure)
    out.append(write_status(host, "failed", line[len("ext-release: "):], {"step": failure.step}))
    return 1, out


def locked(host: Host):
    host.dir.mkdir(parents=True, exist_ok=True)
    handle = open(host.dir / LOCK_FILE, "w")  # noqa: SIM115 - held for the process
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def main(argv: list[str] | None = None, host: Host | None = None) -> int:
    parser = argparse.ArgumentParser(prog="utubot-ext-release")
    sub = parser.add_subparsers(dest="command", required=True)
    tick_parser = sub.add_parser("tick")
    tick_parser.add_argument("--dry-run", action="store_true")
    status_parser = sub.add_parser("status")
    status_parser.add_argument("--json", action="store_true")
    check_parser = sub.add_parser("live-check")
    check_parser.add_argument("xpi", type=Path)
    check_parser.add_argument("--no-video", action="store_true")
    allow_parser = sub.add_parser("allow-resign")
    allow_parser.add_argument("version")
    args = parser.parse_args(argv)
    host = host or Host()

    if args.command == "status":
        record = read_json(host.dir / "status.json", None)
        if record is None:
            print("ext-release: wait: no tick has run yet")
            return 75
        print(json.dumps(record) if args.json else record["line"])
        return {"idle": 0, "released": 0, "failed": 1, "refuse": 1}.get(record["state"], 75)

    handle = locked(host)
    if handle is None:
        print("ext-release: busy: another tick is running")
        return 0 if args.command == "tick" else 1
    with handle:
        if args.command == "allow-resign":
            if not plan.VERSION_PATTERN.fullmatch(args.version):
                print(f"ext-release: {args.version!r} is not a plain X.Y.Z version")
                return 1
            ledger_append(host, args.version, "released", "by a person")
            print(f"ext-release: {args.version} may be signed again (a person checked that Mozilla does not hold it)")
            return 0
        if args.command == "tick":
            code, lines = tick(host, dry_run=args.dry_run)
            print("\n".join(lines))
            return code
        state = read_json(host.dir / "state.json", {})
        facts, _ = collect_facts(host, state)
        try:
            tree = checkout(host, facts.main_sha, facts.main_version or "")
            result = live_check(host, tree, args.xpi.resolve(), facts.main_version, with_video=not args.no_video)
        except StepError as error:
            print(f"ext-release: failed: {error.step}: {error.detail}")
            return 1
        print(f"ext-release: live check ok: {json.dumps(result)}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
