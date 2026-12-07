"""The watchdog reads releases from GitHub and fetches the release tag from the github remote (probe.py, watchdog.py)."""

from __future__ import annotations

import importlib.util
import json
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
