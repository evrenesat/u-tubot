#!/usr/bin/env python3
"""Collect the facts that decide whether u-tubot development is moving, as one JSON document.

Read-only: it never changes anything. Each source is collected on its own; a failing source is
reported under "errors" and the rest still comes back. Forgejo is read first; GitHub is only the
read-only fallback while u-tubot is not on Forgejo yet (UTB-574, EVR-7).
"""
import datetime as dt
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

REPO = "evrenesat/u-tubot"
FLOW_REPO_TAG = "evrenesat/u-tubot"
CONDUKTOR_HOST = "prx-agent"
CONDUKTOR_CT = "310"
CONDUKTOR_TOKEN_FILE = "/var/lib/conduktor/tokens/utubot-watchdog"
CONDUKTOR_BIN = "/opt/conduktor/current/.venv/bin/conduktor"
BACKEND_HEALTH_URL = "https://svc.tail0fad23.ts.net/v1/health"
TV = os.environ.get("TV", "192.168.1.195:5555")
TV_PACKAGE = "dev.utubot.tv"
PASS_DIR = "/root/code/temp/happy-path"
ANDROID_LOCK = "/tmp/utubot-android.lock"
TV_INSTALL_LOG = "/root/code/temp/tv-install/log.txt"
TV_INSTALL_LOG_TAIL_LINES = 6
RELEASES_SHOWN = 3
OPEN_PRS_SHOWN = 30
CI_RUNS_SHOWN = 3
CMD_TIMEOUT_S = 90
HTTP_TIMEOUT_S = 15
TV_TIMEOUT_S = 20
GIB = 1024 ** 3


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def run(cmd, timeout=CMD_TIMEOUT_S, env=None):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    if p.returncode != 0:
        raise RuntimeError(f"{cmd[0]} exit {p.returncode}: {(p.stderr or p.stdout).strip()[:300]}")
    return p.stdout


def ck(*args):
    inner = (f"CONDUKTOR_URL=http://127.0.0.1:8080 CONDUKTOR_TOKEN_FILE={CONDUKTOR_TOKEN_FILE} "
             f"{CONDUKTOR_BIN} " + " ".join(shlex.quote(a) for a in args))
    return run(["ssh", "-n", "-o", "BatchMode=yes", CONDUKTOR_HOST,
                f"pct exec {CONDUKTOR_CT} -- bash -c {shlex.quote(inner)}"])


def http_json(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as r:
        return json.load(r)


def conduktor_facts():
    records = []
    for line in ck("task", "list", "--project", "UTB", "--status", "open").splitlines():
        parts = line.split("\t")
        if len(parts) >= 5:
            records.append({"key": parts[0], "status": parts[1], "state": parts[2], "title": parts[4]})
    flows = []
    for line in ck("flow", "list").splitlines():
        parts = line.split("\t")
        if len(parts) < 8 or parts[4] != FLOW_REPO_TAG:
            continue
        flow = {"id": parts[0], "state": parts[1], "round": parts[2], "pr": parts[5],
                "tier": parts[6], "title": parts[7]}
        show = ck("flow", "show", parts[0])
        m = re.search(r"^updated_at: (\S+)", show, re.M)
        flow["updated_at"] = m.group(1) if m else None
        m = re.search(r"^question_id: (\S+)", show, re.M)
        flow["question_id"] = None if not m or m.group(1) == "-" else m.group(1)
        events = re.findall(r"^\s+\d+\t(\S+)\t(\S+ -> \S+)\t(\S+)$", show, re.M)
        flow["last_events"] = [" ".join(e) for e in events[-3:]]
        flows.append(flow)
    questions = []
    for line in ck("question", "list").splitlines():
        parts = line.split("\t")
        if len(parts) >= 5 and parts[1].startswith("UTB-") and parts[2] == "open":
            questions.append({"id": parts[0], "record": parts[1], "title": parts[4]})
    return {"open_records": records, "flows": flows, "open_owner_questions": questions}


def forgejo_get(path):
    url, token = os.environ.get("FORGEJO_URL"), os.environ.get("FORGEJO_TOKEN")
    if not url or not token:
        return None
    try:
        return http_json(f"{url.rstrip('/')}/api/v1{path}", {"Authorization": f"token {token}"})
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            return None
        raise


def gh_json(args):
    return json.loads(run(["gh", *args]))


def pr_detail_github(pr_number):
    """Fetch detailed PR state from GitHub: reviews, checks, labels, merge state."""
    try:
        # Get PR with reviews and checks
        pr_data = gh_json(["pr", "view", str(pr_number), "-R", REPO, "--json",
                          "number,title,state,isDraft,labels,reviewDecision,statusCheckRollup,headRefName,mergeStateStatus"])
        # Get reviews
        reviews = gh_json(["api", f"repos/{REPO}/pulls/{pr_number}/reviews",
                          "--jq", '[.[] | {user: .user.login, state: .state, submitted_at: .submitted_at}]'])
        return {
            "number": pr_number,
            "title": pr_data.get("title"),
            "draft": pr_data.get("isDraft"),
            "labels": [l.get("name") for l in pr_data.get("labels", [])],
            "review_decision": pr_data.get("reviewDecision"),  # APPROVED, CHANGES_REQUESTED, REVIEW_REQUIRED
            "mergeable": pr_data.get("mergeStateStatus") == "CLEAN",
            "head_ref": pr_data.get("headRefName"),
            "reviews": reviews or [],
            "checks": [{"name": c.get("name"), "conclusion": c.get("conclusion")}
                      for c in (pr_data.get("statusCheckRollup") or []) if c.get("conclusion")]
        }
    except Exception as e:
        return {"number": pr_number, "error": str(e)[:200]}


def forge_facts():
    repo = forgejo_get(f"/repos/{REPO}")
    if repo is not None and not repo.get("mirror"):
        # releases and their APKs stay on GitHub after the flip (EVR-91: not imported, 11 GB); the gate and tv-install read them there
        releases = [{"tag_name": r["tag_name"], "target_commitish": r.get("target_commitish"),
                     "published_at": r["published_at"]}
                    for r in gh_json(["api", f"repos/{REPO}/releases?per_page={RELEASES_SHOWN}"])]
        prs = forgejo_get(f"/repos/{REPO}/pulls?state=open&limit={OPEN_PRS_SHOWN}") or []
        tasks = (forgejo_get(f"/repos/{REPO}/actions/tasks?limit={CI_RUNS_SHOWN}") or {}).get("workflow_runs", [])
        return {
            "source": "forgejo",
            "releases": [{"tag": r["tag_name"], "commit": r.get("target_commitish"),
                           "published_at": r.get("published_at") or r.get("created_at")} for r in releases],
            "open_prs": [{"number": p["number"], "title": p["title"], "draft": p["title"].startswith("WIP:"),
                          "updated_at": p["updated_at"]} for p in prs],
            "main_ci": [{"name": t.get("name"), "status": t.get("status"), "branch": t.get("head_branch"),
                         "created_at": t.get("created_at")} for t in tasks if t.get("head_branch") == "main"],
        }
    releases = gh_json(["api", f"repos/{REPO}/releases?per_page={RELEASES_SHOWN}"])
    prs = gh_json(["pr", "list", "-R", REPO, "--limit", str(OPEN_PRS_SHOWN),
                   "--json", "number,title,isDraft,updatedAt,headRefName,labels"])
    runs = gh_json(["run", "list", "-R", REPO, "-b", "main", "-L", str(CI_RUNS_SHOWN),
                    "--json", "workflowName,status,conclusion,createdAt,headSha"])
    
    # Enrich PRs with detailed review state (limit to avoid rate limit)
    detailed_prs = []
    for pr in prs[:10]:  # top 10 for detail
        detail = pr_detail_github(pr["number"])
        detailed_prs.append(detail)
    # Keep basic info for the rest
    for pr in prs[10:]:
        detailed_prs.append({
            "number": pr["number"],
            "title": pr["title"],
            "draft": pr["isDraft"],
            "updated_at": pr["updatedAt"],
            "head_ref": pr.get("headRefName"),
            "labels": [l.get("name") for l in pr.get("labels", [])]
        })
    
    return {
        "source": "github-readonly-fallback (u-tubot is not on Forgejo yet: EVR-7)",
        "releases": [{"tag": r["tag_name"], "commit": r.get("target_commitish"),
                      "published_at": r["published_at"]} for r in releases],
        "open_prs": detailed_prs,
        "main_ci": [{"name": r["workflowName"], "status": r["status"], "conclusion": r["conclusion"],
                     "created_at": r["createdAt"], "sha": r["headSha"][:10]} for r in runs],
    }


def gate_facts():
    passes = sorted(os.path.basename(p)[len("pass-"):-len(".json")] for p in glob.glob(f"{PASS_DIR}/pass-*.json"))
    tail = []
    if os.path.exists(TV_INSTALL_LOG):
        with open(TV_INSTALL_LOG, errors="replace") as f:
            tail = [l.rstrip() for l in f.readlines()[-TV_INSTALL_LOG_TAIL_LINES:]]
    running = []
    if subprocess.run(["flock", "-n", ANDROID_LOCK, "true"], capture_output=True).returncode != 0:
        running.append(f"android lock {ANDROID_LOCK} held (happy-path suite or another emulator job)")
    units = subprocess.run(["systemctl", "list-units", "--state=active,activating", "--no-legend", "--plain",
                            "utubot-gate-*", "utubot-tv-install-*"], capture_output=True, text=True).stdout
    running += [l.split()[0] for l in units.splitlines() if l.strip()]
    if subprocess.run(["pgrep", "-x", "tv-install"], capture_output=True).returncode == 0:
        running.append("tv-install process")
    return {"pass_versions": passes, "tv_install_log_tail": tail, "gate_or_install_running": running}


def tv_facts():
    subprocess.run(["adb", "connect", TV], capture_output=True, timeout=TV_TIMEOUT_S)
    out = run(["adb", "-s", TV, "shell", "dumpsys", "package", TV_PACKAGE], timeout=TV_TIMEOUT_S)
    ver = re.search(r"versionName=(\S+)", out)
    upd = re.search(r"lastUpdateTime=(.+)", out)
    return {"version": ver.group(1) if ver else None, "last_update": upd.group(1).strip() if upd else None}


def backend_facts():
    try:
        with urllib.request.urlopen(BACKEND_HEALTH_URL, timeout=HTTP_TIMEOUT_S) as r:
            return {"health_http": r.status, "body": r.read(200).decode(errors="replace")}
    except urllib.error.HTTPError as e:
        return {"health_http": e.code}


def host_facts():
    du = shutil.disk_usage("/")
    load1 = os.getloadavg()[0]
    heavy = subprocess.run(["pgrep", "-c", "-f", r"qemu-system|GradleDaemon|gradlew"], capture_output=True, text=True).stdout.strip()
    return {"p100_free_gib": round(du.free / GIB, 1), "load1": round(load1, 2), "cpus": os.cpu_count(),
            "heavy_processes": int(heavy or 0)}


def collect():
    facts = {"collected_at": now_utc().isoformat(timespec="seconds"), "errors": {}}
    for name, fn in (("conduktor", conduktor_facts), ("forge", forge_facts), ("gate", gate_facts),
                     ("tv", tv_facts), ("backend", backend_facts), ("host", host_facts)):
        try:
            facts[name] = fn()
        except Exception as e:  # each source is independent; report and continue
            facts[name] = None
            facts["errors"][name] = f"{type(e).__name__}: {e}"[:400]
    return facts


def record_key(ck_output):
    m = re.search(r"\b[A-Z]+-\d+\b", ck_output)
    if not m:
        raise RuntimeError(f"no record key in: {ck_output[:200]}")
    return m.group(0)


def main():
    json.dump(collect(), sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
