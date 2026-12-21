"""The watchdog reads releases from GitHub and fetches the release tag from the github remote (probe.py, watchdog.py)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import probe  # noqa: E402

SPEC = importlib.util.spec_from_file_location("watchdog", HERE / "watchdog.py")
watchdog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(watchdog)

GH_RELEASES = [
    {"tag_name": "utubot-v0.3.150", "published_at": "2026-12-06T23:00:00Z", "assets": []},
    {"tag_name": "utubot-v0.3.149", "published_at": "2026-12-05T10:00:00Z", "assets": []},
]


@pytest.fixture
def gh(monkeypatch):
    calls = []

    def fake_run(cmd, timeout=None, env=None):
        calls.append(cmd)
        if cmd[:2] == ["gh", "api"]:
            return json.dumps(GH_RELEASES)
        if cmd[:2] == ["gh", "pr"] or cmd[:2] == ["gh", "run"]:
            return "[]"
        raise AssertionError(f"unexpected command {cmd}")

    monkeypatch.setattr(probe, "run", fake_run)
    return calls


def test_forge_facts_reads_releases_from_github_when_forgejo_is_up(monkeypatch, gh):
    repo = {"mirror": False}

    def fake_forgejo_get(path):
        if path == f"/repos/{probe.REPO}":
            return repo
        if path.startswith(f"/repos/{probe.REPO}/releases"):
            raise AssertionError("releases must not come from Forgejo")
        return [] if "pulls" in path else {"workflow_runs": []}

    monkeypatch.setattr(probe, "forgejo_get", fake_forgejo_get)
    facts = probe.forge_facts()
    assert facts["source"] == "forgejo"
    assert [r["tag"] for r in facts["releases"]] == ["utubot-v0.3.150", "utubot-v0.3.149"]
    assert any(c[:2] == ["gh", "api"] and f"repos/{probe.REPO}/releases" in c[2] for c in gh)


def test_forge_facts_fallback_reads_releases_from_github(monkeypatch, gh):
    monkeypatch.setattr(probe, "forgejo_get", lambda path: None)
    facts = probe.forge_facts()
    assert facts["source"].startswith("github-readonly-fallback")
    assert [r["tag"] for r in facts["releases"]] == ["utubot-v0.3.150", "utubot-v0.3.149"]
    assert facts["releases"][0]["published_at"] == "2026-12-06T23:00:00Z"


def test_latest_release_sees_github_release_after_flip():
    facts = {"forge": {"releases": [{"tag": "utubot-v0.3.150", "published_at": "x"},
                                    {"tag": "utubot-v0.3.149", "published_at": "y"}]}}
    assert watchdog.latest_release(facts) == ("0.3.150", "x")


def test_release_gate_fetches_tag_from_github_remote(monkeypatch):
    commands = []
    monkeypatch.setattr(watchdog, "DRY_RUN", False)
    monkeypatch.setattr(watchdog, "systemd_run", lambda unit, cmd: commands.append((unit, cmd)))
    monkeypatch.setattr(watchdog, "automation_candidate", lambda *a: "KEY")
    facts = {
        "forge": {"releases": [{"tag": "utubot-v0.3.150", "published_at": "x"}]},
        "gate": {"gate_or_install_running": [], "pass_versions": []},
        "host": {"p100_free_gib": 100},
    }
    result = watchdog.act({"action": "run_release_gate", "version": "0.3.150"}, facts, [], {})
    assert result == "started gate for 0.3.150"
    assert len(commands) == 1
    unit, cmd = commands[0]
    assert unit == "utubot-gate-0-3-150"
    assert "git fetch -q github tag utubot-v0.3.150 && " in cmd
    assert "git show utubot-v0.3.150:scripts/happy_path_release.sh > /tmp/happy_path_release.0.3.150.sh" in cmd
    assert f"bash /tmp/happy_path_release.0.3.150.sh 0.3.150 && {watchdog.TV_INSTALL} --require-pass 0.3.150" in cmd


def test_release_gate_falls_back_to_release_commit_when_tag_missing(monkeypatch):
    commands = []
    monkeypatch.setattr(watchdog, "DRY_RUN", False)
    monkeypatch.setattr(watchdog, "systemd_run", lambda unit, cmd: commands.append((unit, cmd)))
    monkeypatch.setattr(watchdog, "automation_candidate", lambda *a: "KEY")
    sha = "0123456789abcdef0123456789abcdef01234567"
    facts = {
        "forge": {"releases": [{"tag": "utubot-v0.3.150", "commit": sha, "published_at": "x"}]},
        "gate": {"gate_or_install_running": [], "pass_versions": []},
        "host": {"p100_free_gib": 100},
    }
    assert watchdog.act({"action": "run_release_gate", "version": "0.3.150"}, facts, [], {}) == "started gate for 0.3.150"
    cmd = commands[0][1]
    assert f"{{ git fetch -q github tag utubot-v0.3.150 || {{ git fetch -q github {sha} && git tag -f utubot-v0.3.150 {sha}; }}; }} && " in cmd
    assert "ls-remote" not in cmd


def test_release_gate_ignores_invalid_release_commit(monkeypatch):
    commands = []
    monkeypatch.setattr(watchdog, "DRY_RUN", False)
    monkeypatch.setattr(watchdog, "systemd_run", lambda unit, cmd: commands.append((unit, cmd)))
    monkeypatch.setattr(watchdog, "automation_candidate", lambda *a: "KEY")
    facts = {
        "forge": {"releases": [{"tag": "utubot-v0.3.150", "commit": "main; rm -rf /", "published_at": "x"}]},
        "gate": {"gate_or_install_running": [], "pass_versions": []},
        "host": {"p100_free_gib": 100},
    }
    watchdog.act({"action": "run_release_gate", "version": "0.3.150"}, facts, [], {})
    cmd = commands[0][1]
    assert "rm -rf" not in cmd
    assert "git fetch -q github tag utubot-v0.3.150 && git show utubot-v0.3.150:" in cmd

def _git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


def _repo_with_github_remote(tmp_path):
    """A temp clone whose `github` remote is a bare repo that holds main with the release script."""
    bare, src, work = tmp_path / "gh.git", tmp_path / "src", tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(src)], check=True)
    (src / "scripts").mkdir()
    (src / "scripts" / "happy_path_release.sh").write_text('echo GATE-RAN "$1"\n')
    for key, value in (("user.email", "t@t"), ("user.name", "t")):
        _git(src, "config", key, value)
    _git(src, "add", ".")
    _git(src, "commit", "-qm", "release")
    _git(src, "remote", "add", "github", str(bare))
    _git(src, "push", "-q", "github", "main")
    _git(src, "tag", "utubot-v8.8.8")  # lightweight tag
    _git(src, "push", "-q", "github", "utubot-v8.8.8")
    subprocess.run(["git", "clone", "-q", "-o", "github", str(bare), str(work)], check=True)
    return bare, work, _git(src, "rev-parse", "HEAD")


def _run_emitted_gate(monkeypatch, tmp_path, work, commit):
    emitted = []
    monkeypatch.setattr(watchdog, "DRY_RUN", False)
    monkeypatch.setattr(watchdog, "systemd_run", lambda unit, cmd: emitted.append(cmd))
    monkeypatch.setattr(watchdog, "automation_candidate", lambda *a: "KEY")
    monkeypatch.setattr(watchdog, "UTUBOT_REPO_DIR", str(work))
    monkeypatch.setattr(watchdog, "TV_INSTALL", "true")
    monkeypatch.setattr(watchdog, "GATE_LOG", str(tmp_path / "gate.log"))
    facts = {"forge": {"releases": [{"tag": "utubot-v8.8.8", "commit": commit, "published_at": "x"}]},
             "gate": {"gate_or_install_running": [], "pass_versions": []}, "host": {"p100_free_gib": 1000}}
    assert watchdog.act({"action": "run_release_gate", "version": "8.8.8"}, facts, [], {}) == "started gate for 8.8.8"
    result = subprocess.run(["bash", "-c", emitted[0]], capture_output=True, text=True)
    return result.returncode, (tmp_path / "gate.log").read_text()


def test_emitted_gate_runs_with_a_lightweight_tag_on_github(monkeypatch, tmp_path):
    _, work, sha = _repo_with_github_remote(tmp_path)
    rc, log = _run_emitted_gate(monkeypatch, tmp_path, work, sha)
    assert rc == 0 and "GATE-RAN 8.8.8" in log


def test_emitted_gate_recreates_a_missing_tag_from_the_release_commit(monkeypatch, tmp_path):
    bare, work, sha = _repo_with_github_remote(tmp_path)
    _git(bare, "tag", "-d", "utubot-v8.8.8")
    _git(work, "tag", "-d", "utubot-v8.8.8")
    rc, log = _run_emitted_gate(monkeypatch, tmp_path, work, sha)
    assert rc == 0 and "GATE-RAN 8.8.8" in log
    assert _git(work, "rev-parse", "utubot-v8.8.8^{commit}") == sha


def test_emitted_gate_fails_when_the_tag_is_missing_and_the_commit_unknown(monkeypatch, tmp_path):
    bare, work, _ = _repo_with_github_remote(tmp_path)
    _git(bare, "tag", "-d", "utubot-v8.8.8")
    _git(work, "tag", "-d", "utubot-v8.8.8")
    rc, log = _run_emitted_gate(monkeypatch, tmp_path, work, "main")
    assert rc != 0 and "GATE-RAN" not in log


# PR automation tests (UTB-1286)


def test_findings_detects_pr_needing_final_review():
    """PR on a worker branch with no reviews needs final review."""
    facts = {
        "forge": {
            "open_prs": [{
                "number": 123,
                "title": "fix/feature: do something",
                "head_ref": "conduktor/UTB-1000",
                "draft": False,
                "labels": [],
                "review_decision": "REVIEW_REQUIRED",
                "reviews": [],
                "mergeable": True
            }]
        },
        "gate": {"gate_or_install_running": [], "pass_versions": []},
        "host": {"p100_free_gib": 100},
        "backend": {"health_http": 200},
    }
    state = {}
    findings = watchdog.findings(facts, state)
    assert any(f["id"] == "pr_needs_review:123" for f in findings)


def test_findings_detects_pr_ready_to_merge():
    """Approved PR on a worker branch is ready to merge."""
    facts = {
        "forge": {
            "open_prs": [{
                "number": 123,
                "title": "fix/feature: do something",
                "head_ref": "conduktor/UTB-1000",
                "draft": False,
                "labels": ["utubot-final-review"],
                "review_decision": "APPROVED",
                "reviews": [{"user": "reviewer", "state": "APPROVED"}],
                "mergeable": True
            }]
        },
        "gate": {"gate_or_install_running": [], "pass_versions": []},
        "host": {"p100_free_gib": 100},
        "backend": {"health_http": 200},
    }
    state = {}
    findings = watchdog.findings(facts, state)
    assert any(f["id"] == "pr_ready_to_merge:123" for f in findings)


def test_findings_detects_pr_changes_requested():
    """PR with CHANGES_REQUESTED needs a fix round."""
    facts = {
        "forge": {
            "open_prs": [{
                "number": 123,
                "title": "fix/feature: do something",
                "head_ref": "conduktor/UTB-1000",
                "draft": False,
                "labels": ["utubot-final-review"],
                "review_decision": "CHANGES_REQUESTED",
                "reviews": [{"user": "reviewer", "state": "CHANGES_REQUESTED"}],
                "mergeable": False
            }]
        },
        "gate": {"gate_or_install_running": [], "pass_versions": []},
        "host": {"p100_free_gib": 100},
        "backend": {"health_http": 200},
    }
    state = {}
    findings = watchdog.findings(facts, state)
    assert any(f["id"] == "pr_changes_requested:123" for f in findings)


def test_findings_escalates_pr_after_two_fix_rounds():
    """PR with 2+ rounds of CHANGES_REQUESTED should be escalated."""
    facts = {
        "forge": {
            "open_prs": [{
                "number": 123,
                "title": "fix/feature: do something",
                "head_ref": "conduktor/UTB-1000",
                "draft": False,
                "labels": ["utubot-final-review"],
                "review_decision": "CHANGES_REQUESTED",
                "reviews": [{"user": "reviewer", "state": "CHANGES_REQUESTED"}],
                "mergeable": False
            }]
        },
        "gate": {"gate_or_install_running": [], "pass_versions": []},
        "host": {"p100_free_gib": 100},
        "backend": {"health_http": 200},
    }
    state = {"pr_changes_requested": {"123": 2}}
    findings = watchdog.findings(facts, state)
    assert any(f["id"] == "pr_needs_escalation:123" for f in findings)


def test_findings_ignores_non_worker_prs():
    """PRs not on conduktor/UTB-* branches are ignored."""
    facts = {
        "forge": {
            "open_prs": [{
                "number": 123,
                "title": "dependabot: bump something",
                "head_ref": "dependabot/npm_and_yarn/foo-1.0.0",
                "draft": False,
                "labels": [],
                "review_decision": "REVIEW_REQUIRED",
                "reviews": [],
                "mergeable": True
            }]
        },
        "gate": {"gate_or_install_running": [], "pass_versions": []},
        "host": {"p100_free_gib": 100},
        "backend": {"health_http": 200},
    }
    state = {}
    findings = watchdog.findings(facts, state)
    assert not any(f["id"].startswith("pr_") for f in findings)


def test_findings_ignores_draft_prs():
    """Draft PRs are ignored."""
    facts = {
        "forge": {
            "open_prs": [{
                "number": 123,
                "title": "WIP: fix/feature: do something",
                "head_ref": "conduktor/UTB-1000",
                "draft": True,
                "labels": [],
                "review_decision": "REVIEW_REQUIRED",
                "reviews": [],
                "mergeable": False
            }]
        },
        "gate": {"gate_or_install_running": [], "pass_versions": []},
        "host": {"p100_free_gib": 100},
        "backend": {"health_http": 200},
    }
    state = {}
    findings = watchdog.findings(facts, state)
    assert not any(f["id"].startswith("pr_") for f in findings)
