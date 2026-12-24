#!/usr/bin/env python3
"""The automatic extension release, the part that touches the host. Timer-driven, no model. Standard library only.

    driver.py tick [--dry-run]        look at main and at what the server serves; when main has a higher extension version whose commit passed
                                      conduktor/gate: clean checkout of that commit, build, lint, sign unlisted at Mozilla, live check of the
                                      SIGNED package in a real Firefox against the live server, copy the package and then updates.json to
                                      svc, check the public download by hash. --dry-run reads and decides, and does nothing else.
    driver.py status [--json]         print the last status line; exit 0 idle or released, 75 wait, 1 failed
    driver.py live-check XPI [--no-video]   the live check alone, for a package that is already signed (a rehearsal)

Every failure ends as one swarm line to conduktor-dev naming the step. Mozilla is never retried in a loop: a version is signed once (the signed
file is kept and reused by later runs), at most 3 signing tries a day, and 0.1.0 is never signed. The channel is unlisted: never a public listing.
Secrets stay in the environment of the child that needs them: never in an argument, a log line or a message.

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
FORGEJO = os.environ.get("UTUBOT_FORGEJO", "https://forge.tail0fad23.ts.net")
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
PAIR_WINDOW_MARGIN_S = 3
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
    def __init__(self, step: str, detail: str):
        super().__init__(f"{step}: {detail}")
        self.step = step
        self.detail = detail


def short(text: str) -> str:
    line = next((row.strip() for row in reversed(text.strip().splitlines()) if row.strip()), "")
    return line[:DETAIL_CHARS]


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Host:
    """Everything that touches the world; tests replace it."""

    def __init__(self, state_dir: Path = STATE_DIR):
        self.dir = state_dir
        self.now = time.time

    def run(self, argv: list[str], **kwargs) -> subprocess.CompletedProcess:
        return subprocess.run(argv, capture_output=True, text=True, **kwargs)

    def http(self, url: str, *, auth: bool = False, binary: bool = False):
        request = urllib.request.Request(url)
        token = os.environ.get("FORGEJO_TOKEN")
        if auth and token:
            request.add_header("Authorization", f"token {token}")
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as response:  # noqa: S310 - the forge and the public host only
            body = response.read()
        return body if binary else json.loads(body)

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
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def forge(host: Host, path: str, **kwargs):
    return host.http(f"{FORGEJO}/api/v1/repos/{REPO}{path}", auth=True, **kwargs)


def served_version(host: Host) -> str | None:
    try:
        updates = host.http(UPDATES_URL)["addons"][EXTENSION_ID]["updates"]
        return max((entry["version"] for entry in updates), key=plan.version_key)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def collect_facts(host: Host, state: dict) -> tuple[plan.Facts, list[str]]:
    problems: list[str] = []
    sha = version = gate = None
    try:
        sha = forge(host, "/branches/main")["commit"]["id"]
        version = base64.b64decode(forge(host, f"/contents/extension/version?ref={sha}")["content"]).decode().strip()
        statuses = forge(host, f"/commits/{sha}/status").get("statuses") or []
        gate = next((row.get("status") for row in statuses if row.get("context") == plan.GATE_CONTEXT), None)
    except (OSError, ValueError, KeyError, TypeError) as error:
        problems.append(f"forge: {type(error).__name__}: {error}")
    signed = state.get("signed") or {}
    failure = state.get("failure") or {}
    facts = plan.Facts(
        now=host.now(),
        main_sha=sha,
        main_version=version,
        gate=gate,
        served_version=served_version(host),
        hold=(host.dir / "hold").exists(),
        signed_version=signed.get("version"),
        sign_tries=tuple(state.get("sign_tries") or ()),
        last_failure_at=failure.get("at"),
        last_failure_version=failure.get("version"),
    )
    return facts, problems


def log_path(host: Host, version: str, step: str) -> Path:
    path = host.dir / "logs" / f"{version}-{step}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    return path


def run_step(host: Host, version: str, step: str, argv: list[str], *, timeout: int, **kwargs) -> subprocess.CompletedProcess:
    log = log_path(host, version, step)
    try:
        result = host.run(argv, timeout=timeout, **kwargs)
    except subprocess.TimeoutExpired:
        raise StepError(step, f"took longer than {timeout // 60} min") from None
    except OSError as error:
        raise StepError(step, f"could not start {os.path.basename(argv[0])}: {error}") from None
    log.write_text(f"$ {' '.join(argv[:3])} ...\n{result.stdout}\n{result.stderr}", encoding="utf-8")
    log.chmod(0o600)
    if result.returncode != 0:
        raise StepError(step, f"{os.path.basename(argv[0])} exit {result.returncode}: {short(result.stderr) or short(result.stdout)}")
    return result


def checkout(host: Host, sha: str, version: str) -> Path:
    """A clean tree of exactly this commit, from the forge's archive of it."""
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


def check_signed_package(version: str, out: Path) -> tuple[Path, Path]:
    package = out / f"u-tubot-{version}.xpi"
    updates = out / "updates.json"
    if not package.exists() or not updates.exists():
        raise StepError("sign", "the signing run left no package or no updates.json")
    with zipfile.ZipFile(package) as archive:
        names = set(archive.namelist())
        manifest = json.loads(archive.read("manifest.json"))
    if "META-INF/mozilla.rsa" not in names:
        raise StepError("sign", "the package carries no Mozilla signature")
    gecko = manifest.get("browser_specific_settings", {}).get("gecko", {})
    if manifest.get("version") != version or gecko.get("id") != EXTENSION_ID:
        raise StepError("sign", f"the package is {manifest.get('version')} / {gecko.get('id')}, not {version} / {EXTENSION_ID}")
    entry = json.loads(updates.read_text(encoding="utf-8"))["addons"][EXTENSION_ID]["updates"][0]
    if entry["version"] != version or entry["update_hash"] != f"sha256:{sha256_of(package)}":
        raise StepError("sign", "updates.json does not describe the signed package")
    return package, updates


def sign(host: Host, state: dict, tree: Path, version: str) -> dict:
    """Signs once. The try is counted and saved before Mozilla is called, so a crash cannot hide it."""
    if version in plan.FORBIDDEN_VERSIONS:
        raise StepError("sign", f"{version} is never signed")
    state.setdefault("sign_tries", []).append(host.now())
    save_state(host, state)
    out = host.dir / "work" / "signed"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    run_step(
        host, version, "sign",
        ["vault-run", AMO_KEY_ITEM, "--", "bash", str(CODE_DIR / "sign.sh"), str(tree / "extension"), version, str(out)],
        timeout=SIGN_TIMEOUT_S, env=child_env(UTUBOT_EXT_UPDATE_URL=UPDATES_URL),
    )
    package, updates = check_signed_package(version, out)
    keep = host.dir / "signed"
    shutil.rmtree(keep, ignore_errors=True)
    keep.mkdir(parents=True)
    shutil.copy2(package, keep / package.name)
    shutil.copy2(updates, keep / "updates.json")
    record = {"version": version, "package": package.name, "sha256": sha256_of(keep / package.name), "signed_at": host.now(), "checked": False, "published": False}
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


def svc_ok(host: Host, step: str, script: str, version: str) -> str:
    try:
        result = host.svc(script)
    except (subprocess.TimeoutExpired, OSError) as error:
        raise StepError(step, f"svc did not answer: {type(error).__name__}") from None
    log_path(host, version, f"{step}-svc").write_text(result.stdout + "\n" + result.stderr, encoding="utf-8")
    if result.returncode != 0:
        raise StepError(step, f"svc exit {result.returncode}: {short(result.stderr) or short(result.stdout)}")
    return result.stdout


def svc_devices(host: Host, version: str) -> list[str]:
    out = svc_ok(host, "live_check", f".venv/bin/utubot user devices {SVC_OWNER}\n", version)
    return [line.split()[0] for line in out.splitlines() if line.strip()]


def svc_pair_code(host: Host, version: str) -> str:
    out = svc_ok(host, "live_check", f".venv/bin/utubot user pair {SVC_OWNER}\n", version)
    match = PAIR_LINE.search(out)
    if not match:
        raise StepError("live_check", "svc gave no pairing code")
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
    before = svc_transcript_state(host, video, version) if with_video else ""
    devices_before = svc_devices(host, version)
    code = svc_pair_code(host, version)
    shots = host.dir / "work" / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    window_file = host.dir / "work" / "pair-window.json"
    argv = [
        "uv", "run", "-q", "--project", str(e2e), "python", str(CODE_DIR / "live_check.py"),
        "--xpi", str(package), "--tools", str(tools), "--user-js", str(e2e / "user.js"),
        "--server", SERVER_ADDRESS, "--video", video, "--shots", str(shots), "--window-file", str(window_file),
    ] + ([] if with_video else ["--no-video"])
    window_file.unlink(missing_ok=True)
    failure: StepError | None = None
    leftover: StepError | None = None
    try:
        run_step(host, version, "live_check", argv, timeout=LIVE_TIMEOUT_S, env=child_env(UTUBOT_PAIR_CODE=code, SE_OFFLINE="true"))
    except StepError as error:
        failure = error
    try:
        revoke_test_device(host, version, devices_before, window_file)
    except StepError as error:
        leftover = error
    if failure:
        text = log_path(host, version, "live_check").read_text(encoding="utf-8")
        fail_line = next((row for row in text.splitlines() if row.startswith("FAIL ")), None)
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


def revoke_test_device(host: Host, version: str, before: list[str], window_file: Path) -> None:
    """Revokes the device the live check paired: new since before the check, and made while its pairing code was being redeemed. On any doubt
    (none, or several such devices, e.g. another person paired at the same moment) nothing is revoked and the failure names them."""
    window = read_json(window_file, None)
    if window is None or "to" not in window:
        return
    try:
        out = svc_ok(
            host, "live_check",
            f"sqlite3 -readonly {SVC_DB} \"select id from device_tokens where user = '{SVC_OWNER}' and created_at between "
            f"{window['from'] - PAIR_WINDOW_MARGIN_S} and {window['to'] + PAIR_WINDOW_MARGIN_S}\"\n",
            version,
        )
        inside = out.split()
        added = [device for device in svc_devices(host, version) if device not in before and device in inside]
        if len(added) == 1:
            svc_ok(host, "live_check", f".venv/bin/utubot user revoke {added[0]}\n", version)
        elif added:
            raise StepError("live_check", f"the test device could not be told from others and was not revoked: {' '.join(added)}")
    except StepError as error:
        if "was not revoked" in error.detail:
            raise
        raise StepError("live_check", f"the test device could not be revoked: {error.detail}") from None


def encode_block(path: Path) -> str:
    return base64.encodebytes(path.read_bytes()).decode()


def publish(host: Host, record: dict, version: str) -> None:
    keep = host.dir / "signed"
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


def report(host: Host, text: str) -> None:
    host.run(["conduktor-swarm", SWARM_FROM, "swarm", "send", SWARM_TO, text], timeout=HTTP_TIMEOUT_S)


def release(host: Host, state: dict, facts: plan.Facts) -> str:
    version, sha = facts.main_version, facts.main_sha
    record = state.get("signed") if (state.get("signed") or {}).get("version") == version else None
    tree = checkout(host, sha, version)
    if record is None:
        build(host, tree, version)
        record = sign(host, state, tree, version)
    package = host.dir / "signed" / record["package"]
    if not record["checked"]:
        live_check(host, tree, package, version)
        record["checked"] = True
        save_state(host, state)
    if not record["published"]:
        publish(host, record, version)
        record["published"] = True
        save_state(host, state)
    verify_public(host, record, version)
    return f"{version} is released: signed, checked in Firefox, published, public download matches"


def fail(host: Host, state: dict, version: str, error: StepError) -> str:
    now = host.now()
    previous = state.get("failure") or {}
    line = f"ext-release: {version} failed at {error.step}: {error.detail}"
    if plan.should_report(error.step, previous.get("reported_step"), previous.get("reported_at"), now):
        try:
            report(host, line)
            reported = {"reported_step": error.step, "reported_at": now}
        except (OSError, subprocess.SubprocessError):
            reported = {}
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
        f"signed (state):   {facts.signed_version}",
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
    state = read_json(host.dir / "state.json", {})
    facts, problems = collect_facts(host, state)
    decision = plan.next_action(facts)
    out: list[str] = []
    if dry_run:
        out += dry_run_report(host, facts, decision, problems)
        out.append(status_line(decision.kind, decision.line + " (dry run)"))
        return 0, out
    if decision.kind != plan.Kind.RUN:
        out.append(write_status(host, decision.kind, decision.line))
        return (1 if decision.kind == plan.Kind.REFUSE else 0 if decision.kind == plan.Kind.IDLE else 75), out
    try:
        text = release(host, state, facts)
    except StepError as error:
        out.append(write_status(host, "failed", fail(host, state, facts.main_version, error)[len("ext-release: "):], {"step": error.step}))
        return 1, out
    state.pop("failure", None)
    save_state(host, state)
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        report(host, f"ext-release: {text}")
    out.append(write_status(host, "released", text))
    return 0, out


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
        return 0
    with handle:
        if args.command == "tick":
            code, lines = tick(host, dry_run=args.dry_run)
            print("\n".join(lines))
            return code
        state = read_json(host.dir / "state.json", {})
        facts, _ = collect_facts(host, state)
        try:
            tree = checkout(host, facts.main_sha, facts.main_version)
            result = live_check(host, tree, args.xpi.resolve(), facts.main_version, with_video=not args.no_video)
        except StepError as error:
            print(f"ext-release: failed: {error.step}: {error.detail}")
            return 1
        print(f"ext-release: live check ok: {json.dumps(result)}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
