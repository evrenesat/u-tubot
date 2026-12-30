#!/usr/bin/env python3
"""u-tubot watchdog: one run = probe, deterministic findings, rule actions, Haiku decision, guarded actions.

Run by utubot-watchdog.timer every 30 minutes on p100. The three actions that keep a release moving
(the gate, the TV install, the disk cleanup) are run by fixed rules before the model is asked, so a
release is gated even when the model is unreachable; Haiku (model alias utubot-watchdog) may only
choose `comment`, and the executor re-checks every action against the caller it is allowed for. Every
action that keeps the workflow going is logged in Conduktor as an automation candidate. Problems it
cannot fix are escalated: a held UTB record plus one line in ESCALATIONS, which wakes the Utubot chat
through utubot-watchdog-wait. Docs: README.md next to this file, Conduktor UTB-572.
"""
import datetime as dt
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import probe  # noqa: E402

STATE_DIR = os.environ.get("WATCHDOG_STATE_DIR", "/root/code/temp/utubot-watchdog")
STATE_FILE = f"{STATE_DIR}/state.json"
RUN_LOG = f"{STATE_DIR}/runs.jsonl"
ESCALATIONS = f"{STATE_DIR}/escalations.jsonl"
MODEL_ALIAS = os.environ.get("WATCHDOG_MODEL", "utubot-watchdog")
MODEL_TIMEOUT_S = 120
MODEL_MAX_TOKENS = 8000
UTUBOT_REPO_DIR = "/root/code/u-tubot/u-tubot"
TV_INSTALL = "/root/.local/bin/tv-install"
GATE_LOG = "/root/code/temp/tv-install/log.txt"
GATE_SCRIPT_DIR = os.environ.get("WATCHDOG_GATE_SCRIPT_DIR", "/tmp")
UNIT_HOME = "/root"
UNIT_PATH = "/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

MIN_FREE_GIB = 25
GATE_GRACE_MIN = 25
GATE_MAX_ATTEMPTS = 2
GATE_ATTEMPT_WINDOW_H = 12
FLOW_STALL_MIN = 120
BACKEND_FAILS_TO_ESCALATE = 2
SOURCE_FAILS_TO_ESCALATE = 2
MODEL_FAILS_TO_ESCALATE = 2
MODEL_RECHECK_MIN = 120
HEARTBEAT_MIN = 360
ESCALATE_COOLDOWN_H = 6
COMMENT_COOLDOWN_H = 6
COMMENT_MAX_CHARS = 1500
RUN_LOG_KEEP_LINES = 2000
DRY_RUN = "--dry-run" in sys.argv
RULE_ACTIONS = ("run_release_gate", "tv_install", "storage_cleanup")
MODEL_ACTIONS = ("comment",)
MAX_ACTIONS_PER_RUN = 3
ACTIONS = RULE_ACTIONS + MODEL_ACTIONS


def now():
    return dt.datetime.now(dt.timezone.utc)


def parse_ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def minutes_since(s):
    t = parse_ts(s)
    return (now() - t).total_seconds() / 60 if t else None


def gate_tries(state, ver):
    """Count gate attempts within the window; returns 0 for old int-based state."""
    stored = state.get("gate_attempts", {}).get(ver)
    if not isinstance(stored, list):
        return 0
    cutoff_min = GATE_ATTEMPT_WINDOW_H * 60
    return sum(1 for ts in stored if (minutes_since(ts) or 999) < cutoff_min)


def vkey(v):
    return tuple(int(x) for x in v.split(".") if x.isdigit())


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, STATE_FILE)


def append_jsonl(path, obj):
    with open(path, "a") as f:
        f.write(json.dumps(obj) + "\n")


def trim_log(path, keep):
    try:
        with open(path) as f:
            lines = f.readlines()
    except OSError:
        return
    if len(lines) > keep:
        with open(path, "w") as f:
            f.writelines(lines[-keep:])


# ---------- deterministic findings ----------

def published_releases(facts):
    """Return releases list without entries where draft is true."""
    rel = ((facts.get("forge") or {}).get("releases") or [])
    return [r for r in rel if not r.get("draft")]


def latest_release(facts):
    rel = published_releases(facts)
    tags = [r for r in rel if r["tag"].startswith("utubot-v")]
    if not tags:
        return None, None
    best = max(tags, key=lambda r: vkey(r["tag"][len("utubot-v"):]))
    return best["tag"][len("utubot-v"):], best["published_at"]


def release_commit(facts, tag):
    rel = published_releases(facts)
    return next((r.get("commit") for r in rel if r["tag"] == tag), None)


def findings(facts, state):
    out = []
    add = lambda fid, kind, text: out.append({"id": fid, "kind": kind, "text": text})
    errors = facts.get("errors") or {}
    fails = state.setdefault("source_fails", {})
    for src in ("conduktor", "forge", "gate", "backend", "host"):
        fails[src] = fails.get(src, 0) + 1 if src in errors else 0
        if fails[src] >= SOURCE_FAILS_TO_ESCALATE:
            add(f"source_down:{src}", "escalate", f"{src} probe failed {fails[src]} runs in a row: {errors[src]}")

    gate = facts.get("gate") or {}
    running = gate.get("gate_or_install_running") or []
    passes = gate.get("pass_versions") or []
    ver, published = latest_release(facts)
    if ver in passes:
        state.get("gate_attempts", {}).pop(ver, None)
    if ver and ver not in passes and not running:
        age = minutes_since(published) or 0
        tried = gate_tries(state, ver)
        if tried >= GATE_MAX_ATTEMPTS:
            add(f"gate_failing:{ver}", "escalate", f"the gate for release {ver} ran {tried} times without a pass; see {GATE_LOG} "
                                                   f"and /tmp/utubot-happy-path/release-{ver}")
        elif age >= GATE_GRACE_MIN:
            add(f"gate_missing:{ver}", "act", f"release {ver} ({age:.0f} min old) has no happy-path pass and no gate is running "
                                              f"(watchdog attempts so far: {tried})")
    tv_ver = (facts.get("tv") or {}).get("version")
    if tv_ver and passes:
        best_pass = max(passes, key=vkey)
        if vkey(best_pass) > vkey(tv_ver) and not running:
            add(f"tv_behind:{best_pass}", "act", f"TV runs {tv_ver}; {best_pass} passed the suite and is not installed")
    if tv_ver and tv_ver not in passes:
        add(f"tv_unvetted:{tv_ver}", "info", f"TV runs {tv_ver}, which never passed the suite (in-app updater, UTB-526)")

    for fl in ((facts.get("conduktor") or {}).get("flows") or []):
        idle = minutes_since(fl.get("updated_at"))
        if fl.get("question_id"):
            add(f"flow_question:{fl['id']}", "info", f"{fl['id']} waits on question {fl['question_id']}: {fl['title']}")
        elif idle is not None and idle >= FLOW_STALL_MIN:
            add(f"flow_stalled:{fl['id']}:{fl['state']}", "info",
                f"{fl['id']} has been in state '{fl['state']}' for {idle:.0f} min: {fl['title']}")

    for run in ((facts.get("forge") or {}).get("main_ci") or [])[:1]:
        if run.get("conclusion") not in (None, "", "success", "skipped") or run.get("status") == "failure":
            add("ci_red", "escalate",
                f"latest main run '{run.get('name')}' ended {run.get('conclusion') or run.get('status')}")

    backend = facts.get("backend") or {}
    state["backend_fails"] = 0 if backend.get("health_http") == 200 else state.get("backend_fails", 0) + 1
    if state["backend_fails"] >= BACKEND_FAILS_TO_ESCALATE:
        add("backend_down", "escalate", f"backend health failed {state['backend_fails']} runs in a row: {backend}")

    free = (facts.get("host") or {}).get("p100_free_gib")
    if free is not None and free < MIN_FREE_GIB:
        add("disk_low", "act", f"p100 free disk {free} GiB is under the {MIN_FREE_GIB} GiB reserve")
    return out


def rule_actions(found):
    """The action each `act` finding asks for, in the order the findings came; a fixed rule, not the model's choice."""
    out = []
    for f in found:
        if f.get("kind") != "act":
            continue
        name, _, ver = str(f.get("id", "")).partition(":")
        if name == "gate_missing" and ver:
            out.append({"action": "run_release_gate", "version": ver})
        elif name == "tv_behind" and ver:
            out.append({"action": "tv_install", "version": ver})
        elif name == "disk_low":
            out.append({"action": "storage_cleanup"})
    return out


# ---------- model ----------

def gateway_url():
    url = os.environ.get("GATEWAY_URL")
    if not url:
        raise RuntimeError("GATEWAY_URL is not set (see scripts/watchdog/README.md)")
    return url


def ask_model(facts, found, state):
    url = gateway_url()
    token = os.environ.get("GATEWAY_TOKEN")
    if not token:
        raise RuntimeError("GATEWAY_TOKEN is not set (see scripts/watchdog/README.md)")
    with open(f"{HERE}/prompt.md") as f:
        system = f.read()
    recent = [e for e in state.get("escalated", {}).values()]
    user = ("## Findings from deterministic checks\n" + json.dumps(found, indent=1) +
            "\n\n## Already escalated (key, when)\n" + json.dumps(recent, indent=1) +
            "\n\n## Your recent actions\n" + json.dumps(state.get("recent_actions", [])[-10:], indent=1) +
            "\n\n## Snapshot\n" + json.dumps(facts, indent=1))
    body = {"model": MODEL_ALIAS, "max_tokens": MODEL_MAX_TOKENS, "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    req = urllib.request.Request(f"{url}/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=MODEL_TIMEOUT_S) as r:
        resp = json.load(r)
    text = (resp["choices"][0]["message"].get("content") or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"no JSON in model answer (finish {resp['choices'][0].get('finish_reason')}): {text[:200]!r}")
    decision = json.loads(text[start:end + 1])
    decision["usage"] = resp.get("usage")
    return decision


# ---------- actions ----------

def ck(*args):
    return probe.ck(*args)


def automation_candidate(state, action, detail):
    """Every workflow-sustaining action is a candidate for real automation: log it in Conduktor."""
    records = state.setdefault("candidate_records", {})
    key = records.get(action)
    if not key:
        out = ck("task", "new", "--project", "UTB", "--hold", f"Automation candidate (watchdog): {action}")
        key = probe.record_key(out)
        records[action] = key
        ck("comment", key, f"The u·tubot watchdog had to do '{action}' to keep work moving. Each run that needs it adds "
                           "a comment here. Fix the pipeline so this is no longer needed, then close this record (UTB-572).")
    ck("comment", key, f"{now().strftime('%d %b %H:%M UTC')}: {detail}")
    return key


def systemd_run(unit, command):
    subprocess.run(["systemd-run", f"--unit={unit}", "--collect", "--quiet", "--property=Nice=10",
                    f"--setenv=HOME={UNIT_HOME}", f"--setenv=PATH={UNIT_PATH}",
                    "/bin/bash", "-c", command], check=True, capture_output=True, text=True)


def act(a, facts, found, state, allowed=ACTIONS):
    kind = a.get("action")
    if kind not in allowed:
        return f"refused: {kind} is not allowed here"
    if DRY_RUN:
        return f"dry-run: would {kind} {json.dumps(a)}"
    gate = facts.get("gate") or {}
    running = gate.get("gate_or_install_running") or []
    passes = gate.get("pass_versions") or []
    free = (facts.get("host") or {}).get("p100_free_gib") or 0
    if kind == "run_release_gate":
        ver = str(a.get("version", ""))
        latest, _ = latest_release(facts)
        if ver != latest or ver in passes or running:
            return f"refused: gate for {ver} not needed (latest {latest}, passes {passes}, running {len(running)})"
        if free < MIN_FREE_GIB:
            return f"refused: p100 free disk {free} GiB under reserve"
        tag = f"utubot-v{ver}"
        script = f"{GATE_SCRIPT_DIR}/happy_path_release.{ver}.sh"
        attempts = state.setdefault("gate_attempts", {})
        tried = gate_tries(state, ver)
        if tried >= GATE_MAX_ATTEMPTS:
            return f"refused: gate for {ver} already tried {tried} times in the window"
        stored = attempts.get(ver)
        if not isinstance(stored, list):
            stored = []
        stored.append(now().isoformat(timespec="seconds"))
        attempts[ver] = stored
        sha = release_commit(facts, tag)
        if sha and re.fullmatch(r"[0-9a-f]{40}", sha):
            fetch = f"{{ git fetch -q github tag {tag} || {{ git fetch -q github {sha} && git tag -f {tag} {sha}; }}; }} && "
        else:
            fetch = f"git fetch -q github tag {tag} && "
        cmd = (f"set -o pipefail; cd {UTUBOT_REPO_DIR} && {{ echo \"$(date -Is) watchdog gate {ver}\"; "
               f"{fetch}"
               f"git show {tag}:scripts/happy_path_release.sh > {script} && "
               f"bash {script} {ver} && {TV_INSTALL} --require-pass {ver}; }} >> {GATE_LOG} 2>&1")
        systemd_run(f"utubot-gate-{ver.replace('.', '-')}", cmd)
        automation_candidate(state, "run_release_gate",
                             f"release {ver} had no happy-path run; started the gate (suite, then TV install on pass). "
                             "Releases made by flow merges do not trigger the gate.")
        return f"started gate for {ver}"
    if kind == "tv_install":
        ver = str(a.get("version", ""))
        tv_ver = (facts.get("tv") or {}).get("version")
        if ver not in passes or running or (tv_ver and vkey(ver) <= vkey(tv_ver)):
            return f"refused: install {ver} not needed or not vetted (TV {tv_ver}, passes {passes})"
        systemd_run(f"utubot-tv-install-{ver.replace('.', '-')}",
                    f"{TV_INSTALL} --require-pass {shlex.quote(ver)} >> {GATE_LOG} 2>&1")
        automation_candidate(state, "tv_install", f"TV was on {tv_ver}; started tv-install --require-pass {ver}.")
        return f"started tv-install {ver}"
    if kind == "storage_cleanup":
        if free >= MIN_FREE_GIB:
            return f"refused: free disk {free} GiB is above the reserve"
        subprocess.run(["systemctl", "start", "storage-apt-autoclean.service", "storage-docker-cache.service"],
                       check=True, capture_output=True, text=True, timeout=600)
        automation_candidate(state, "storage_cleanup", f"p100 free disk was {free} GiB; ran the native cleanup services.")
        return "ran storage cleanup"
    if kind == "comment":
        rec, text = str(a.get("record", "")), str(a.get("text", "")).strip()
        open_keys = {r["key"] for r in ((facts.get("conduktor") or {}).get("open_records") or [])}
        last = state.setdefault("comment_times", {}).get(rec)
        if not rec.startswith("UTB-") or rec not in open_keys or not text:
            return f"refused: {rec} is not an open UTB record"
        if last and (now() - parse_ts(last)).total_seconds() < COMMENT_COOLDOWN_H * 3600:
            return f"refused: commented on {rec} less than {COMMENT_COOLDOWN_H} h ago"
        ck("comment", rec, "Watchdog: " + text[:COMMENT_MAX_CHARS])
        state["comment_times"][rec] = now().isoformat(timespec="seconds")
        return f"commented on {rec}"
    return "refused"


def is_machine_fault(key):
    return key.startswith("source_down:") or key in ("backend_down", "disk_low")


def escalation_description(esc, title):
    return (f"Finding: {title}\n"
            f"{esc.get('why', '')}\n"
            f"Evidence: {esc.get('evidence', '')}\n\n"
            f"Files:\nThe worker finds the cause first and names the files it changes.\n\n"
            f"Tests:\nsh scripts/check.sh --base origin/main\n\n"
            f"Acceptance:\nThe fault of this report is gone and the watchdog does not report it again.")


FLOW_ID_RE = re.compile(r"\bflow[-_ ]?\d+\b", re.I)


def is_flow_escalation(key, esc):
    text = " ".join(str(esc.get(field) or "") for field in ("title", "why", "evidence"))
    if key.startswith("flow_") or "flow_stalled" in key or "flow_question" in key:
        return True
    return bool(FLOW_ID_RE.search(key) or FLOW_ID_RE.search(text))


def escalate(state, esc, source, open_keys=()):
    key = str(esc.get("key") or esc.get("title"))[:120]
    if is_flow_escalation(key, esc):
        return f"refused: {key} is a flow finding; Conduktor's Stuck list and Repairs cover flows"
    if DRY_RUN:
        return f"dry-run: would escalate {key}: {esc.get('title')}"
    if key.startswith("ci_red:"):
        key = "ci_red"
    seen = state.setdefault("escalated", {})
    if key == "ci_red":
        _normalise_ci_red(seen, open_keys, state.get("absent"))
    prev = seen.get(key)
    if prev and (now() - parse_ts(prev["at"])).total_seconds() < ESCALATE_COOLDOWN_H * 3600:
        return f"already escalated {key} at {prev['at']}"
    title = str(esc.get("title") or key)[:100]
    if prev and prev.get("record") and prev["record"] in open_keys:
        ck("comment", prev["record"], f"{now().strftime('%d %b %H:%M UTC')} still true: {esc.get('why', '')} "
                                      f"Evidence: {esc.get('evidence', '')}")
        entry = {"at": now().isoformat(timespec="seconds"), "key": key, "record": prev["record"],
                 "title": prev.get("title") or title}
        seen[key] = entry
        append_jsonl(ESCALATIONS, entry)
        return f"updated {key} on {prev['record']}"
    if is_machine_fault(key):
        out = ck("task", "new", "--project", "UTB", "--record", f"Watchdog escalation: {title}")
    else:
        out = ck("task", "new", "--project", "UTB", "--description", escalation_description(esc, title),
                 f"Watchdog escalation: {title}")
    rec = probe.record_key(out)
    ck("comment", rec, f"**{title}**\n- Why: {esc.get('why', '')}\n- Evidence: {esc.get('evidence', '')}\n"
                       f"- Raised by: watchdog ({source}); key `{key}`. The Utubot chat was woken for it (UTB-572).")
    entry = {"at": now().isoformat(timespec="seconds"), "key": key, "record": rec, "title": title}
    seen[key] = entry
    append_jsonl(ESCALATIONS, entry)
    return f"escalated {key} as {rec}"


def _fmt_time(value):
    t = parse_ts(value)
    return t.strftime("%d %b %H:%M UTC") if t else value


def task_is_worked(rec):
    try:
        show = ck("task", "show", rec)
    except Exception:
        return True
    first = None
    ref = False
    for line in show.splitlines():
        parts = line.split("\t")
        if len(parts) >= 4 and parts[0] == rec:
            first = parts
        if line.startswith("ref:"):
            ref = True
    if first is None:
        return False
    if first[2] != "run":
        return False
    return ref or str(first[3]).startswith("running")


SOURCE_NAMES = ("conduktor", "forge", "gate", "backend", "host")


def deterministic_sources(key):
    """Sources needed to observe a deterministic finding absent; None for a key no finding produces."""
    if key.startswith("source_down:"):
        src = key[len("source_down:"):]
        return (src,) if src in SOURCE_NAMES else None
    for prefix, sources in (("gate_failing:", ("forge", "gate")), ("gate_missing:", ("forge", "gate")),
                            ("tv_behind:", ("tv", "gate")), ("tv_unvetted:", ("tv", "gate")),
                            ("flow_question:", ("conduktor",)), ("flow_stalled:", ("conduktor",))):
        if key.startswith(prefix) and key[len(prefix):]:
            return sources
    if key == "ci_red" or (key.startswith("ci_red:") and key[len("ci_red:"):]):
        return ("forge",)
    if key == "backend_down":
        return ("backend",)
    if key == "disk_low":
        return ("host",)
    return None


def _finding_present(key, ids):
    return key in ids or (key.startswith("ci_red:") and "ci_red" in ids)


def _normalise_ci_red(seen, open_keys, absent=None):
    existing = seen.get("ci_red")
    if existing and existing.get("record") in open_keys:
        return
    for old_key, entry in list(seen.items()):
        if old_key.startswith("ci_red:") and entry.get("record") in open_keys:
            entry = dict(entry)
            entry["key"] = "ci_red"
            seen.pop(old_key)
            seen["ci_red"] = entry
            if absent is not None and old_key in absent:
                if "ci_red" not in absent:
                    absent["ci_red"] = absent.pop(old_key)
                else:
                    absent.pop(old_key)
            break


def close_over(state, found, facts, open_keys):
    """Close open escalations whose deterministic finding has been observed absent in two runs in a row."""
    ids = {f["id"] for f in found}
    errors = facts.get("errors") or {}
    seen = state.get("escalated", {})
    if (facts.get("conduktor") is None) or errors.get("conduktor"):
        if not DRY_RUN:
            absent = state.setdefault("absent", {})
            for key in set(seen) | set(absent):
                sources = deterministic_sources(key)
                if sources is None or _finding_present(key, ids) or any(src in errors for src in sources):
                    absent.pop(key, None)
        return []
    absent = state.setdefault("absent", {})
    if not DRY_RUN:
        _normalise_ci_red(seen, open_keys, absent)
    results = []
    for key, entry in list(seen.items()):
        rec = entry.get("record")
        if not rec or rec not in open_keys:
            if not DRY_RUN:
                absent.pop(key, None)
            continue
        sources = deterministic_sources(key)
        if sources is None or any(src in errors for src in sources):
            if not DRY_RUN:
                absent.pop(key, None)
            continue
        if _finding_present(key, ids):
            if not DRY_RUN:
                absent.pop(key, None)
            continue
        info = absent.get(key) or {}
        count = info.get("count", 0) + 1
        since = info.get("since") or now().isoformat(timespec="seconds")
        if DRY_RUN:
            if count >= 2:
                results.append(f"dry-run: would close {key} on {rec} (over since {_fmt_time(since)})")
            continue
        absent[key] = {"count": count, "since": since}
        if count < 2:
            continue
        if task_is_worked(rec):
            results.append(f"skipped {key} on {rec}: someone works on it")
            continue
        try:
            ck("comment", rec, f"over since {_fmt_time(since)}")
            ck("task", "cancel", rec)
        except Exception as e:
            results.append(f"failed close {key} on {rec}: {e}")
            continue
        seen.pop(key, None)
        absent.pop(key, None)
        results.append(f"closed {key} on {rec} (over since {_fmt_time(since)})")
    return results


def run_rules(found, facts, state, open_keys=()):
    """Run the actions the findings ask for as fixed rules, without asking the model and before it."""
    results = []
    for a in rule_actions(found)[:MAX_ACTIONS_PER_RUN]:
        try:
            results.append(act(a, facts, found, state, allowed=RULE_ACTIONS))
        except Exception as e:
            results.append(f"failed {a.get('action')}: {e}")
            escalate(state, {"key": f"action_failed:{a.get('action')}", "title": f"Watchdog action {a.get('action')} failed",
                             "why": str(e)[:500], "evidence": json.dumps(a)}, "executor", open_keys)
    return results


def main():
    if not DRY_RUN:
        os.makedirs(STATE_DIR, exist_ok=True)
    state = load_state()
    started = now()
    rec = {"at": started.isoformat(timespec="seconds")}
    try:
        facts = probe.collect()
        open_keys = [r["key"] for r in ((facts.get("conduktor") or {}).get("open_records") or [])]
        found = findings(facts, state)
        rec["findings"] = [f["id"] for f in found]
        results = close_over(state, found, facts, open_keys)
        results += run_rules(found, facts, state, open_keys)
        if any(r.startswith("started") for r in results):
            state["last_digest"] = None  # look again next run, so a failed action is noticed in 30 min
        digest = hashlib.sha1(json.dumps(sorted(rec["findings"])).encode()).hexdigest()[:12]
        since_call = minutes_since(state.get("last_model_call"))
        need = bool(found) and (digest != state.get("last_digest") or since_call is None or since_call >= MODEL_RECHECK_MIN)
        need = need or since_call is None or since_call >= HEARTBEAT_MIN
        if need:
            try:
                decision = ask_model(facts, found, state)
                state["model_fails"] = 0
                state["last_model_call"] = started.isoformat(timespec="seconds")
                state["last_digest"] = digest
                rec["assessment"] = decision.get("assessment")
                rec["usage"] = decision.get("usage")
                for a in (decision.get("actions") or [])[:MAX_ACTIONS_PER_RUN]:
                    try:
                        results.append(act(a, facts, found, state, allowed=MODEL_ACTIONS))
                    except Exception as e:
                        results.append(f"failed {a.get('action')}: {e}")
                        escalate(state, {"key": f"action_failed:{a.get('action')}", "title": f"Watchdog action {a.get('action')} failed",
                                         "why": str(e)[:500], "evidence": json.dumps(a)}, "executor", open_keys)
                if any(r.startswith("started") for r in results):
                    state["last_digest"] = None  # look again next run, so a failed action is noticed in 30 min
                if decision.get("escalate"):
                    results.append(escalate(state, decision["escalate"], "haiku", open_keys))
            except Exception as e:
                state["model_fails"] = state.get("model_fails", 0) + 1
                results.append(f"model failed: {type(e).__name__}: {str(e)[:200]}")
                if state["model_fails"] >= MODEL_FAILS_TO_ESCALATE:
                    for f in found:
                        if f["kind"] == "escalate":
                            results.append(escalate(state, {"key": f["id"], "title": f["text"][:90],
                                                            "why": "deterministic check; the watchdog model is unreachable, so no action was tried",
                                                            "evidence": f["text"]}, "fallback", open_keys))
                    results.append(escalate(state, {"key": "model_unreachable", "title": "Watchdog model unreachable",
                                                    "why": str(e)[:300], "evidence": f"{state['model_fails']} failed calls to {MODEL_ALIAS}"},
                                            "fallback", open_keys))
        else:
            results.append("no model call: nothing new")
        state.setdefault("recent_actions", []).extend(
            {"at": rec["at"], "result": r} for r in results if not r.startswith(("no model", "refused")))
        state["recent_actions"] = state["recent_actions"][-20:]
        rec["results"] = results
    except Exception as e:
        rec["error"] = f"{type(e).__name__}: {e}"
        state["run_fails"] = state.get("run_fails", 0) + 1
        if state["run_fails"] >= SOURCE_FAILS_TO_ESCALATE:
            append_jsonl(ESCALATIONS, {"at": rec["at"], "key": "watchdog_crash", "record": None,
                                       "title": f"Watchdog run crashed {state['run_fails']} times: {rec['error'][:200]}"})
    else:
        state["run_fails"] = 0
    rec["seconds"] = round((now() - started).total_seconds(), 1)
    if DRY_RUN:
        print(json.dumps(rec, indent=1))
        return
    save_state(state)
    append_jsonl(RUN_LOG, rec)
    trim_log(RUN_LOG, RUN_LOG_KEEP_LINES)
    print(json.dumps(rec))


if __name__ == "__main__":
    main()
