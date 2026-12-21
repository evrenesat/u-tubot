#!/usr/bin/env python3
"""u-tubot watchdog: one run = probe, deterministic findings, Haiku decision, guarded actions.

Run by utubot-watchdog.timer every 30 minutes on p100. Haiku (modelgate alias utubot-watchdog)
may only choose the actions in ACTIONS; the executor re-checks each one. Every action that keeps
the workflow going is logged in Conduktor as an automation candidate. Problems it cannot fix are
escalated: a held UTB record plus one line in ESCALATIONS, which wakes the Utubot chat through
utubot-watchdog-wait. Docs: README.md next to this file, Conduktor UTB-572.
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
MODELGATE_URL = os.environ.get("MODELGATE_URL", "http://modelgate.tail0fad23.ts.net:8787/v1")
MODEL_ALIAS = os.environ.get("WATCHDOG_MODEL", "utubot-watchdog")
MODEL_TIMEOUT_S = 120
MODEL_MAX_TOKENS = 8000
UTUBOT_REPO_DIR = "/root/code/u-tubot/u-tubot"
TV_INSTALL = "/root/.local/bin/tv-install"
GATE_LOG = "/root/code/temp/tv-install/log.txt"
UNIT_HOME = "/root"
UNIT_PATH = "/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

MIN_FREE_GIB = 25
GATE_GRACE_MIN = 25
GATE_MAX_ATTEMPTS = 2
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
ACTIONS = ("run_release_gate", "tv_install", "storage_cleanup", "comment", 
           "pr_final_review", "merge_pr", "queue_fix_round", "escalate_pr")


def now():
    return dt.datetime.now(dt.timezone.utc)


def parse_ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def minutes_since(s):
    t = parse_ts(s)
    return (now() - t).total_seconds() / 60 if t else None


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

def latest_release(facts):
    rel = ((facts.get("forge") or {}).get("releases") or [])
    tags = [r for r in rel if r["tag"].startswith("utubot-v")]
    if not tags:
        return None, None
    best = max(tags, key=lambda r: vkey(r["tag"][len("utubot-v"):]))
    return best["tag"][len("utubot-v"):], best["published_at"]


def release_commit(facts, tag):
    rel = ((facts.get("forge") or {}).get("releases") or [])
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
    if ver and ver not in passes and not running:
        age = minutes_since(published) or 0
        tried = state.get("gate_attempts", {}).get(ver, 0)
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
            add(f"flow_question:{fl['id']}", "escalate", f"{fl['id']} waits on question {fl['question_id']}: {fl['title']}")
        elif idle is not None and idle >= FLOW_STALL_MIN:
            add(f"flow_stalled:{fl['id']}:{fl['state']}", "escalate",
                f"{fl['id']} has been in state '{fl['state']}' for {idle:.0f} min: {fl['title']}")

    for run in ((facts.get("forge") or {}).get("main_ci") or [])[:1]:
        if run.get("conclusion") not in (None, "", "success", "skipped") or run.get("status") == "failure":
            add(f"ci_red:{run.get('sha') or run.get('created_at')}", "escalate",
                f"latest main run '{run.get('name')}' ended {run.get('conclusion') or run.get('status')}")

    backend = facts.get("backend") or {}
    state["backend_fails"] = 0 if backend.get("health_http") == 200 else state.get("backend_fails", 0) + 1
    if state["backend_fails"] >= BACKEND_FAILS_TO_ESCALATE:
        add("backend_down", "escalate", f"backend health failed {state['backend_fails']} runs in a row: {backend}")

    free = (facts.get("host") or {}).get("p100_free_gib")
    if free is not None and free < MIN_FREE_GIB:
        add("disk_low", "act", f"p100 free disk {free} GiB is under the {MIN_FREE_GIB} GiB reserve")
    
    # PR review automation findings (UTB-1286)
    for pr in ((facts.get("forge") or {}).get("open_prs") or []):
        pr_num = pr.get("number")
        if not pr_num:
            continue
        
        # Detect PRs from conduktor worker branches that need final review
        head_ref = pr.get("head_ref") or ""
        if not head_ref.startswith("conduktor/UTB-"):
            continue
        
        # Skip WIP/draft PRs
        if pr.get("draft"):
            continue
        
        labels = pr.get("labels") or []
        review_decision = pr.get("review_decision")
        reviews = pr.get("reviews") or []
        
        # Check if PR needs final review (no reviews yet, no label)
        if not reviews and "utubot-final-review" not in labels:
            add(f"pr_needs_review:{pr_num}", "act",
                f"PR #{pr_num} ({head_ref}) needs final review: {pr.get('title')}")
        # PR has utubot-final-review label: review is done
        elif "utubot-final-review" in labels:
            if review_decision == "APPROVED":
                add(f"pr_ready_to_merge:{pr_num}", "act", 
                    f"PR #{pr_num} ({head_ref}) is approved and ready to merge: {pr.get('title')}")
            elif review_decision == "CHANGES_REQUESTED":
                # Check how many times we've requested changes
                changes_count = state.get("pr_changes_requested", {}).get(str(pr_num), 0)
                if changes_count >= 2:
                    add(f"pr_needs_escalation:{pr_num}", "escalate",
                        f"PR #{pr_num} ({head_ref}) has {changes_count} rounds of CHANGES_REQUESTED, needs coordinator: {pr.get('title')}")
                else:
                    add(f"pr_changes_requested:{pr_num}", "act",
                        f"PR #{pr_num} ({head_ref}) needs fixes (round {changes_count + 1}): {pr.get('title')}")
    
    return out


# ---------- model ----------

def ask_model(facts, found, state):
    token = os.environ.get("MG_TOKEN")
    if not token:
        raise RuntimeError("MG_TOKEN not set (vault item modelgate-client-utubot-dev missing?)")
    with open(f"{HERE}/prompt.md") as f:
        system = f.read()
    recent = [e for e in state.get("escalated", {}).values()]
    user = ("## Findings from deterministic checks\n" + json.dumps(found, indent=1) +
            "\n\n## Already escalated (key, when)\n" + json.dumps(recent, indent=1) +
            "\n\n## Your recent actions\n" + json.dumps(state.get("recent_actions", [])[-10:], indent=1) +
            "\n\n## Snapshot\n" + json.dumps(facts, indent=1))
    body = {"model": MODEL_ALIAS, "max_tokens": MODEL_MAX_TOKENS, "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    req = urllib.request.Request(f"{MODELGATE_URL}/chat/completions", data=json.dumps(body).encode(),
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


def act(a, facts, found, state):
    kind = a.get("action")
    if kind not in ACTIONS:
        return f"refused: unknown action {kind}"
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
        script = f"/tmp/happy_path_release.{ver}.sh"
        attempts = state.setdefault("gate_attempts", {})
        if attempts.get(ver, 0) >= GATE_MAX_ATTEMPTS:
            return f"refused: gate for {ver} already tried {attempts[ver]} times"
        attempts[ver] = attempts.get(ver, 0) + 1
        sha = release_commit(facts, tag)
        if sha and re.fullmatch(r"[0-9a-f]{40}", sha):
            fetch = f"{{ git fetch -q github tag {tag} || {{ git fetch -q github {sha} && git tag -f {tag} {sha}; }}; }} && "
        else:
            fetch = f"git fetch -q github tag {tag} && "
        cmd = (f"set -o pipefail; cd {UTUBOT_REPO_DIR} && {{ echo \"$(date -Is) watchdog gate {ver}\"; "
               f"{fetch}"
               f"git show {tag}:scripts/happy_path_release.sh > {script} && chmod +x {script} && "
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
    
    # PR automation actions (UTB-1286)
    if kind == "pr_final_review":
        pr_num = int(a.get("pr", 0))
        pr_title = str(a.get("title", ""))
        # Find the PR in the facts to get its head ref
        pr_data = None
        for pr in ((facts.get("forge") or {}).get("open_prs") or []):
            if pr.get("number") == pr_num:
                pr_data = pr
                break
        if not pr_data:
            return f"refused: PR #{pr_num} not found in open PRs"
        
        head_ref = pr_data.get("head_ref", "")
        if not head_ref.startswith("conduktor/UTB-"):
            return f"refused: PR #{pr_num} is not a worker branch ({head_ref})"
        
        # Run the final review using the coordinator's review chain
        # This would call the final review script/chain
        review_script = "/root/code/temp/reviews-final.sh"  # Placeholder - needs to exist
        if not os.path.exists(review_script):
            return f"refused: final review script {review_script} not found"
        
        cmd = f"bash {shlex.quote(review_script)} {pr_num} {shlex.quote(head_ref)}"
        systemd_run(f"utubot-pr-review-{pr_num}", 
                    f"{cmd} >> /root/code/temp/utubot-watchdog/pr-reviews.log 2>&1")
        automation_candidate(state, "pr_final_review", 
                           f"Started final review for PR #{pr_num} ({head_ref}): {pr_title}")
        return f"started final review for PR #{pr_num}"
    
    if kind == "merge_pr":
        pr_num = int(a.get("pr", 0))
        # Find the PR in the facts
        pr_data = None
        for pr in ((facts.get("forge") or {}).get("open_prs") or []):
            if pr.get("number") == pr_num:
                pr_data = pr
                break
        if not pr_data:
            return f"refused: PR #{pr_num} not found in open PRs"
        
        head_ref = pr_data.get("head_ref", "")
        if not head_ref.startswith("conduktor/UTB-"):
            return f"refused: PR #{pr_num} is not a worker branch ({head_ref})"
        
        if pr_data.get("review_decision") != "APPROVED":
            return f"refused: PR #{pr_num} is not approved (review: {pr_data.get('review_decision')})"
        
        if not pr_data.get("mergeable"):
            return f"refused: PR #{pr_num} is not mergeable"
        
        # Call forge_merge.py to merge it
        merge_script = "/root/code/temp/forge_merge.py"  # Placeholder - needs to exist
        if not os.path.exists(merge_script):
            return f"refused: merge script {merge_script} not found"
        
        cmd = f"python3 {shlex.quote(merge_script)} {pr_num}"
        systemd_run(f"utubot-pr-merge-{pr_num}",
                    f"{cmd} >> /root/code/temp/utubot-watchdog/pr-merges.log 2>&1")
        automation_candidate(state, "merge_pr",
                           f"Started merge for PR #{pr_num} ({head_ref}) - approved and ready")
        return f"started merge for PR #{pr_num}"
    
    if kind == "queue_fix_round":
        pr_num = int(a.get("pr", 0))
        pr_data = None
        for pr in ((facts.get("forge") or {}).get("open_prs") or []):
            if pr.get("number") == pr_num:
                pr_data = pr
                break
        if not pr_data:
            return f"refused: PR #{pr_num} not found in open PRs"
        
        head_ref = pr_data.get("head_ref", "")
        if not head_ref.startswith("conduktor/UTB-"):
            return f"refused: PR #{pr_num} is not a worker branch ({head_ref})"
        
        if pr_data.get("review_decision") != "CHANGES_REQUESTED":
            return f"refused: PR #{pr_num} does not need fixes (review: {pr_data.get('review_decision')})"
        
        # Track the number of times we've queued fixes for this PR
        changes_count = state.setdefault("pr_changes_requested", {}).get(str(pr_num), 0)
        state["pr_changes_requested"][str(pr_num)] = changes_count + 1
        
        # Queue a fix round on the SAME branch (not a new PR)
        # This would notify the worker to push fixes to the same branch
        fix_script = "/root/code/temp/queue-fix-round.sh"  # Placeholder - needs to exist
        if not os.path.exists(fix_script):
            return f"refused: fix round script {fix_script} not found"
        
        cmd = f"bash {shlex.quote(fix_script)} {pr_num} {shlex.quote(head_ref)}"
        systemd_run(f"utubot-pr-fix-{pr_num}",
                    f"{cmd} >> /root/code/temp/utubot-watchdog/pr-fixes.log 2>&1")
        automation_candidate(state, "queue_fix_round",
                           f"Queued fix round {changes_count + 1} for PR #{pr_num} ({head_ref}) on the same branch")
        return f"queued fix round {changes_count + 1} for PR #{pr_num}"
    
    if kind == "escalate_pr":
        pr_num = int(a.get("pr", 0))
        pr_data = None
        for pr in ((facts.get("forge") or {}).get("open_prs") or []):
            if pr.get("number") == pr_num:
                pr_data = pr
                break
        if not pr_data:
            return f"refused: PR #{pr_num} not found in open PRs"
        
        head_ref = pr_data.get("head_ref", "")
        title = pr_data.get("title", "")
        changes_count = state.get("pr_changes_requested", {}).get(str(pr_num), 0)
        
        # Create a held record for the coordinator
        out = ck("task", "new", "--project", "UTB", "--hold", 
                f"PR #{pr_num} needs coordinator attention after {changes_count} fix rounds")
        rec = probe.record_key(out)
        ck("comment", rec, 
           f"PR #{pr_num} ({head_ref}) has been through {changes_count} rounds of CHANGES_REQUESTED and still needs work.\n\n"
           f"Title: {title}\n\n"
           f"The watchdog cannot fix this automatically. The coordinator should:\n"
           f"1. Review the PR and the review comments\n"
           f"2. Decide if the PR can be closed, merged as-is, or needs manual fixes\n"
           f"3. Update the worker task if needed")
        
        automation_candidate(state, "escalate_pr",
                           f"Escalated PR #{pr_num} ({head_ref}) to coordinator after {changes_count} fix rounds")
        return f"escalated PR #{pr_num} to coordinator as {rec}"
    
    return "refused"


def escalate(state, esc, source):
    key = str(esc.get("key") or esc.get("title"))[:120]
    if DRY_RUN:
        return f"dry-run: would escalate {key}: {esc.get('title')}"
    seen = state.setdefault("escalated", {})
    prev = seen.get(key)
    if prev and (now() - parse_ts(prev["at"])).total_seconds() < ESCALATE_COOLDOWN_H * 3600:
        return f"already escalated {key} at {prev['at']}"
    title = str(esc.get("title") or key)[:100]
    out = ck("task", "new", "--project", "UTB", "--hold", f"Watchdog escalation: {title}")
    rec = probe.record_key(out)
    ck("comment", rec, f"**{title}**\n- Why: {esc.get('why', '')}\n- Evidence: {esc.get('evidence', '')}\n"
                       f"- Raised by: watchdog ({source}); key `{key}`. The Utubot chat was woken for it (UTB-572).")
    entry = {"at": now().isoformat(timespec="seconds"), "key": key, "record": rec, "title": title}
    seen[key] = entry
    append_jsonl(ESCALATIONS, entry)
    return f"escalated {key} as {rec}"


def main():
    os.makedirs(STATE_DIR, exist_ok=True)
    state = load_state()
    started = now()
    rec = {"at": started.isoformat(timespec="seconds")}
    try:
        facts = probe.collect()
        found = findings(facts, state)
        rec["findings"] = [f["id"] for f in found]
        digest = hashlib.sha1(json.dumps(sorted(rec["findings"])).encode()).hexdigest()[:12]
        since_call = minutes_since(state.get("last_model_call"))
        need = bool(found) and (digest != state.get("last_digest") or since_call is None or since_call >= MODEL_RECHECK_MIN)
        need = need or since_call is None or since_call >= HEARTBEAT_MIN
        results = []
        if need:
            try:
                decision = ask_model(facts, found, state)
                state["model_fails"] = 0
                state["last_model_call"] = started.isoformat(timespec="seconds")
                state["last_digest"] = digest
                rec["assessment"] = decision.get("assessment")
                rec["usage"] = decision.get("usage")
                for a in (decision.get("actions") or [])[:3]:
                    try:
                        results.append(act(a, facts, found, state))
                    except Exception as e:
                        results.append(f"failed {a.get('action')}: {e}")
                        escalate(state, {"key": f"action_failed:{a.get('action')}", "title": f"Watchdog action {a.get('action')} failed",
                                         "why": str(e)[:500], "evidence": json.dumps(a)}, "executor")
                if any(r.startswith("started") for r in results):
                    state["last_digest"] = None  # look again next run, so a failed action is noticed in 30 min
                if decision.get("escalate"):
                    results.append(escalate(state, decision["escalate"], "haiku"))
            except Exception as e:
                state["model_fails"] = state.get("model_fails", 0) + 1
                results.append(f"model failed: {type(e).__name__}: {str(e)[:200]}")
                if state["model_fails"] >= MODEL_FAILS_TO_ESCALATE:
                    for f in found:
                        if f["kind"] in ("escalate", "act"):
                            results.append(escalate(state, {"key": f["id"], "title": f["text"][:90],
                                                            "why": "deterministic check; the watchdog model is unreachable, so no action was tried",
                                                            "evidence": f["text"]}, "fallback"))
                    results.append(escalate(state, {"key": "model_unreachable", "title": "Watchdog model unreachable",
                                                    "why": str(e)[:300], "evidence": f"{state['model_fails']} failed calls to {MODEL_ALIAS}"}, "fallback"))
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
