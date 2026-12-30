"""The watchdog reads releases from GitHub and fetches the release tag from the github remote (probe.py, watchdog.py)."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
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


def test_latest_release_ignores_drafts():
    """A draft release must not be seen by latest_release even if it is newer."""
    facts = {"forge": {"releases": [
        {"tag": "utubot-v0.3.165", "draft": True, "published_at": None},
        {"tag": "utubot-v0.3.170", "published_at": "t"}
    ]}}
    assert watchdog.latest_release(facts) == ("0.3.170", "t")


def test_latest_release_ignores_a_draft_with_a_higher_version():
    """A draft with a higher version number must be ignored."""
    facts = {"forge": {"releases": [
        {"tag": "utubot-v0.3.171", "draft": True, "published_at": None},
        {"tag": "utubot-v0.3.170", "published_at": "t"}
    ]}}
    assert watchdog.latest_release(facts) == ("0.3.170", "t")


def test_release_commit_skips_the_draft_with_the_same_tag():
    """When two releases have the same tag, skip the draft one."""
    facts = {"forge": {"releases": [
        {"tag": "utubot-v0.3.152", "draft": True, "commit": "aaa"},
        {"tag": "utubot-v0.3.152", "draft": False, "commit": "bbb"}
    ]}}
    assert watchdog.release_commit(facts, "utubot-v0.3.152") == "bbb"


def test_forge_facts_keeps_the_draft_flag(monkeypatch, gh):
    """The draft flag must be passed through from GitHub API to facts."""
    gh_releases_with_draft = [
        {"tag_name": "utubot-v0.3.150", "published_at": "2026-12-06T23:00:00Z", "assets": [], "draft": False},
        {"tag_name": "utubot-v0.3.151", "published_at": None, "assets": [], "draft": True},
    ]

    def fake_run(cmd, timeout=None, env=None):
        calls.append(cmd)
        if cmd[:2] == ["gh", "api"]:
            return json.dumps(gh_releases_with_draft)
        if cmd[:2] == ["gh", "pr"] or cmd[:2] == ["gh", "run"]:
            return "[]"
        raise AssertionError(f"unexpected command {cmd}")

    calls = []
    monkeypatch.setattr(probe, "run", fake_run)
    monkeypatch.setattr(probe, "forgejo_get", lambda path: None)
    facts = probe.forge_facts()
    assert facts["source"].startswith("github-readonly-fallback")
    assert facts["releases"][0]["tag"] == "utubot-v0.3.150"
    assert facts["releases"][0]["draft"] is False
    assert facts["releases"][1]["tag"] == "utubot-v0.3.151"
    assert facts["releases"][1]["draft"] is True


def test_forge_facts_asks_github_for_enough_releases(monkeypatch, gh):
    """The gh api command must ask for 30 releases to handle drafts."""
    monkeypatch.setattr(probe, "forgejo_get", lambda path: None)
    probe.forge_facts()
    assert any("per_page=30" in " ".join(c) for c in gh)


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
    _git(src, "tag", "utubot-v9.9.9")  # lightweight tag
    _git(src, "push", "-q", "github", "utubot-v9.9.9")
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
    # the extracted script goes where this test owns it, not into a fixed /tmp name another run may hold
    script_dir = tmp_path / "gate-scripts"
    script_dir.mkdir()
    monkeypatch.setattr(watchdog, "GATE_SCRIPT_DIR", str(script_dir))
    facts = {"forge": {"releases": [{"tag": "utubot-v9.9.9", "commit": commit, "published_at": "x"}]},
             "gate": {"gate_or_install_running": [], "pass_versions": []}, "host": {"p100_free_gib": 1000}}
    assert watchdog.act({"action": "run_release_gate", "version": "9.9.9"}, facts, [], {}) == "started gate for 9.9.9"
    result = subprocess.run(["bash", "-c", emitted[0]], capture_output=True, text=True)
    return result.returncode, (tmp_path / "gate.log").read_text()


def test_emitted_gate_writes_the_extracted_script_under_its_own_directory(monkeypatch, tmp_path):
    """The gate script path is the watchdog's, so a run never writes over a file another run holds (UTB-1272)."""
    _, work, sha = _repo_with_github_remote(tmp_path)
    rc, log = _run_emitted_gate(monkeypatch, tmp_path, work, sha)
    assert rc == 0 and "GATE-RAN 9.9.9" in log
    assert (tmp_path / "gate-scripts" / "happy_path_release.9.9.9.sh").is_file()


def test_emitted_gate_runs_with_a_lightweight_tag_on_github(monkeypatch, tmp_path):
    _, work, sha = _repo_with_github_remote(tmp_path)
    rc, log = _run_emitted_gate(monkeypatch, tmp_path, work, sha)
    assert rc == 0 and "GATE-RAN 9.9.9" in log


def test_emitted_gate_recreates_a_missing_tag_from_the_release_commit(monkeypatch, tmp_path):
    bare, work, sha = _repo_with_github_remote(tmp_path)
    _git(bare, "tag", "-d", "utubot-v9.9.9")
    _git(work, "tag", "-d", "utubot-v9.9.9")
    rc, log = _run_emitted_gate(monkeypatch, tmp_path, work, sha)
    assert rc == 0 and "GATE-RAN 9.9.9" in log
    assert _git(work, "rev-parse", "utubot-v9.9.9^{commit}") == sha


def test_emitted_gate_fails_when_the_tag_is_missing_and_the_commit_unknown(monkeypatch, tmp_path):
    bare, work, _ = _repo_with_github_remote(tmp_path)
    _git(bare, "tag", "-d", "utubot-v9.9.9")
    _git(work, "tag", "-d", "utubot-v9.9.9")
    rc, log = _run_emitted_gate(monkeypatch, tmp_path, work, "main")
    assert rc != 0 and "GATE-RAN" not in log


def test_gate_facts_reports_a_held_emulator_lock(monkeypatch, tmp_path):
    """The emulator lock of scripts/happy_path/emulator_up.sh is a fact of its own: a worker's emulator holding it
    is normal and must not block a gate or the owner's TV install (UTB-1272, UTB-1300)."""
    real_run = subprocess.run
    android, emulator = tmp_path / "android.lock", tmp_path / "emulator.lock"
    monkeypatch.setattr(probe, "PASS_DIR", str(tmp_path))
    monkeypatch.setattr(probe, "TV_INSTALL_LOG", str(tmp_path / "absent.log"))
    monkeypatch.setattr(probe, "ANDROID_LOCK", str(android))
    monkeypatch.setattr(probe, "EMULATOR_LOCK", str(emulator))

    class FakeSubprocess:
        @staticmethod
        def run(cmd, **kw):
            return real_run(["true" if cmd[0] == "pgrep" else "false"], capture_output=True)

    monkeypatch.setattr(probe, "subprocess", FakeSubprocess)
    # the holder says so once it has the lock, so the check below is not a race against its start-up
    marker = tmp_path / "held"
    holder = subprocess.Popen(["flock", "-n", str(emulator), "-c", f"touch '{marker}'; sleep 5"])
    try:
        for _ in range(50):
            if marker.exists():
                break
            time.sleep(0.1)
        assert marker.exists(), "the holder never took the emulator lock"
        facts = probe.gate_facts()
    finally:
        holder.kill()
        holder.wait()
    assert facts["emulator_lock"] == "held", facts
    assert facts["android_lock"] == "free", facts
    assert not any("emulator lock" in line for line in facts["gate_or_install_running"]), facts
    assert not any("android lock" in line for line in facts["gate_or_install_running"]), facts


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root opens every file")
def test_gate_facts_tells_a_lock_it_cannot_open_from_a_held_one(monkeypatch, tmp_path):
    """A lock file this probe cannot open (another uid's, or a mode that refuses us) is not a held lock: reporting
    it as held made the watchdog refuse every gate forever (UTB-1300)."""
    closed = tmp_path / "closed.lock"
    closed.write_text("x")
    closed.chmod(0o000)
    missing = tmp_path / "missing.lock"
    assert probe.lock_state(closed).startswith("cannot-open"), probe.lock_state(closed)
    assert probe.lock_state(missing) == "free", "a lock nobody took is free"
    assert not missing.exists(), "the probe must not create the lock file: under fs.protected_regular=2 a lock file " \
                                "of another non-root uid cannot be opened with O_CREAT or for writing, so creating " \
                                "one here would lock out the next uid that takes it with `flock FILE ...`"


def test_gate_facts_reports_a_held_android_lock(monkeypatch, tmp_path):
    """The android lock means a suite or a gate is running, so it still blocks one (UTB-1272)."""
    real_run = subprocess.run
    android, emulator = tmp_path / "android.lock", tmp_path / "emulator.lock"
    monkeypatch.setattr(probe, "PASS_DIR", str(tmp_path))
    monkeypatch.setattr(probe, "TV_INSTALL_LOG", str(tmp_path / "absent.log"))
    monkeypatch.setattr(probe, "ANDROID_LOCK", str(android))
    monkeypatch.setattr(probe, "EMULATOR_LOCK", str(emulator))

    class FakeSubprocess:
        @staticmethod
        def run(cmd, **kw):
            return real_run(["true" if cmd[0] == "pgrep" else "false"], capture_output=True)

    monkeypatch.setattr(probe, "subprocess", FakeSubprocess)
    marker = tmp_path / "held"
    holder = subprocess.Popen(["flock", "-n", str(android), "-c", f"touch '{marker}'; sleep 5"])
    try:
        for _ in range(50):
            if marker.exists():
                break
            time.sleep(0.1)
        assert marker.exists(), "the holder never took the android lock"
        facts = probe.gate_facts()
    finally:
        holder.kill()
        holder.wait()
    assert facts["android_lock"] == "held", facts
    assert any(line.startswith(f"android lock {android}") for line in facts["gate_or_install_running"]), facts


def test_two_recent_tries_raise_gate_failing():
    """Two gate attempts within 12 hours trigger escalation."""
    import datetime as dt
    one_hour_ago = (dt.datetime.now(dt.UTC) - dt.timedelta(hours=1)).isoformat()
    facts = {
        "forge": {"releases": [{"tag": "utubot-v9.9.9", "published_at": "2020-01-01T00:00:00Z"}]},
        "gate": {"pass_versions": []},
    }
    state = {"gate_attempts": {"9.9.9": [one_hour_ago, one_hour_ago]}}
    found = watchdog.findings(facts, state)
    assert any(f["id"] == "gate_failing:9.9.9" and f["kind"] == "escalate" for f in found)


def test_old_tries_expire():
    """Gate attempts older than 12 hours do not count."""
    import datetime as dt
    thirteen_hours_ago = (dt.datetime.now(dt.UTC) - dt.timedelta(hours=13)).isoformat()
    facts = {
        "forge": {"releases": [{"tag": "utubot-v9.9.9", "published_at": "2020-01-01T00:00:00Z"}]},
        "gate": {"pass_versions": []},
    }
    state = {"gate_attempts": {"9.9.9": [thirteen_hours_ago, thirteen_hours_ago]}}
    found = watchdog.findings(facts, state)
    assert any(f["id"] == "gate_missing:9.9.9" and f["kind"] == "act" for f in found)
    assert not any(f["id"] == "gate_failing:9.9.9" for f in found)


def test_old_int_state_is_dropped():
    """An old integer gate_attempts value is treated as 0 tries."""
    facts = {
        "forge": {"releases": [{"tag": "utubot-v9.9.9", "published_at": "2020-01-01T00:00:00Z"}]},
        "gate": {"pass_versions": []},
    }
    state = {"gate_attempts": {"9.9.9": 2}}
    found = watchdog.findings(facts, state)
    assert any(f["id"] == "gate_missing:9.9.9" for f in found)
    assert not any(f["id"] == "gate_failing:9.9.9" for f in found)


def test_pass_clears_the_count():
    """When a version passes, its gate_attempts entry is removed."""
    facts = {
        "forge": {"releases": [{"tag": "utubot-v9.9.9", "published_at": "2020-01-01T00:00:00Z"}]},
        "gate": {"pass_versions": ["9.9.9"]},
    }
    state = {"gate_attempts": {"9.9.9": ["2026-12-01T10:00:00", "2026-12-01T11:00:00"]}}
    watchdog.findings(facts, state)
    assert "9.9.9" not in state.get("gate_attempts", {})


def test_release_gate_stores_timestamps(monkeypatch):
    """The act function stores ISO timestamps, not integers."""
    commands = []
    monkeypatch.setattr(watchdog, "DRY_RUN", False)
    monkeypatch.setattr(watchdog, "systemd_run", lambda unit, cmd: commands.append((unit, cmd)))
    monkeypatch.setattr(watchdog, "automation_candidate", lambda *a: "KEY")
    facts = {
        "forge": {"releases": [{"tag": "utubot-v9.9.9", "published_at": "x"}]},
        "gate": {"gate_or_install_running": [], "pass_versions": []},
        "host": {"p100_free_gib": 100},
    }
    state = {}
    result = watchdog.act({"action": "run_release_gate", "version": "9.9.9"}, facts, [], state)
    assert result == "started gate for 9.9.9"
    attempts = state.get("gate_attempts", {}).get("9.9.9")
    assert isinstance(attempts, list)
    assert len(attempts) == 1
    assert "T" in attempts[0] and ":" in attempts[0]


GATE_FACTS = {
    "forge": {"releases": [{"tag": "utubot-v0.3.150", "published_at": "x"}]},
    "gate": {"gate_or_install_running": [], "pass_versions": []},
    "host": {"p100_free_gib": 100},
}


def _no_model(monkeypatch):
    def boom(*args, **kw):
        raise AssertionError("ask_model must not be called")

    monkeypatch.setattr(watchdog, "ask_model", boom)


def test_rule_actions_table():
    """Each act finding names one rule action, in the order the findings came; escalate findings are the model's and the human's."""
    found = [
        {"id": "gate_missing:0.3.170", "kind": "act", "text": "no pass"},
        {"id": "tv_behind:0.3.170", "kind": "act", "text": "TV behind"},
        {"id": "disk_low", "kind": "act", "text": "disk"},
        {"id": "ci_red:x", "kind": "escalate", "text": "CI red"},
    ]
    assert watchdog.rule_actions(found) == [
        {"action": "run_release_gate", "version": "0.3.170"},
        {"action": "tv_install", "version": "0.3.170"},
        {"action": "storage_cleanup"},
    ]


def test_run_rules_starts_the_gate_without_a_model(monkeypatch):
    """A release is gated by rule, so an unreachable model no longer leaves it ungated (UTB-1337)."""
    commands = []
    monkeypatch.setattr(watchdog, "DRY_RUN", False)
    monkeypatch.setattr(watchdog, "systemd_run", lambda unit, cmd: commands.append((unit, cmd)))
    monkeypatch.setattr(watchdog, "automation_candidate", lambda *a: "KEY")
    _no_model(monkeypatch)
    found = [{"id": "gate_missing:0.3.150", "kind": "act", "text": "no pass"}]
    assert watchdog.run_rules(found, dict(GATE_FACTS), {}) == ["started gate for 0.3.150"]
    assert len(commands) == 1


def test_model_may_not_start_a_gate(monkeypatch):
    """The executor refuses a rule action from the model, so the two never mix."""
    commands = []
    monkeypatch.setattr(watchdog, "DRY_RUN", False)
    monkeypatch.setattr(watchdog, "systemd_run", lambda unit, cmd: commands.append((unit, cmd)))
    result = watchdog.act({"action": "run_release_gate", "version": "0.3.150"}, dict(GATE_FACTS), [], {},
                          allowed=watchdog.MODEL_ACTIONS)
    assert result.startswith("refused")
    assert commands == []


def test_a_failed_rule_action_is_escalated(monkeypatch):
    """A rule action that raises is escalated under its own key, exactly like a model action that fails."""
    keys = []
    monkeypatch.setattr(watchdog, "DRY_RUN", False)

    def boom(unit, cmd):
        raise RuntimeError("systemd-run failed")

    monkeypatch.setattr(watchdog, "systemd_run", boom)
    monkeypatch.setattr(watchdog, "automation_candidate", lambda *a: "KEY")
    monkeypatch.setattr(watchdog, "escalate", lambda state, esc, source, open_keys=(): keys.append(esc["key"]))
    found = [{"id": "gate_missing:0.3.150", "kind": "act", "text": "no pass"}]
    assert watchdog.run_rules(found, dict(GATE_FACTS), {}) == ["failed run_release_gate: systemd-run failed"]
    assert keys == ["action_failed:run_release_gate"]


def test_a_run_gates_the_release_and_needs_no_model(monkeypatch, tmp_path, capsys):
    """With the model unreachable the gate still starts and the gate_missing finding is not escalated (UTB-2384)."""
    import datetime as dt
    commands, esc_keys = [], []
    published = (dt.datetime.now(dt.UTC) - dt.timedelta(minutes=60)).isoformat(timespec="seconds")
    facts = {"forge": {"releases": [{"tag": "utubot-v0.3.150", "published_at": published}]},
             "gate": {"gate_or_install_running": [], "pass_versions": []}, "host": {"p100_free_gib": 100}}
    monkeypatch.setattr(watchdog, "DRY_RUN", False)
    monkeypatch.setattr(watchdog, "STATE_DIR", str(tmp_path))
    monkeypatch.setattr(watchdog, "STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setattr(watchdog, "RUN_LOG", str(tmp_path / "runs.jsonl"))
    monkeypatch.setattr(watchdog, "ESCALATIONS", str(tmp_path / "escalations.jsonl"))
    monkeypatch.setattr(watchdog, "systemd_run", lambda unit, cmd: commands.append((unit, cmd)))
    monkeypatch.setattr(watchdog, "automation_candidate", lambda *a: "KEY")
    monkeypatch.setattr(probe, "collect", lambda: facts)

    def unreachable(*args, **kw):
        raise RuntimeError("the gateway is down")

    def fake_escalate(state, esc, source, open_keys=()):
        esc_keys.append(esc["key"])
        return f"escalated {esc['key']}"

    monkeypatch.setattr(watchdog, "ask_model", unreachable)
    monkeypatch.setattr(watchdog, "escalate", fake_escalate)
    watchdog.save_state({"model_fails": watchdog.MODEL_FAILS_TO_ESCALATE - 1})
    watchdog.main()
    rec = json.loads(capsys.readouterr().out)
    assert "started gate for 0.3.150" in rec["results"]
    assert len(commands) == 1
    assert esc_keys == ["model_unreachable"], "a gate that started is not escalated"


def _escalation_env(monkeypatch, tmp_path, at):
    """escalate() with no Conduktor and no chat: record the calls and the escalation lines in tmp."""
    calls, lines = [], tmp_path / "escalations.jsonl"
    monkeypatch.setattr(watchdog, "DRY_RUN", False)
    monkeypatch.setattr(watchdog, "ESCALATIONS", str(lines))
    monkeypatch.setattr(watchdog, "ck", lambda *args: (calls.append(args), "UTB-9999")[1])
    esc = {"key": "k", "title": "t", "why": "why text", "evidence": "evidence text"}
    state = {"escalated": {"k": {"at": at, "key": "k", "record": "UTB-1", "title": "t"}}}
    return esc, state, calls, lines


OLD = "2020-01-01T00:00:00+00:00"


def test_a_cause_that_is_still_open_gets_a_comment_on_its_record(monkeypatch, tmp_path):
    """The same cause must not open a second held record: it comments on the open one (UTB-526-4)."""
    esc, state, calls, lines = _escalation_env(monkeypatch, tmp_path, OLD)
    assert watchdog.escalate(state, esc, "haiku", ["UTB-1"]) == "updated k on UTB-1"
    assert [c[0] for c in calls] == ["comment"] and calls[0][1] == "UTB-1"
    assert "still true: why text" in calls[0][2] and "Evidence: evidence text" in calls[0][2]
    assert len(lines.read_text().splitlines()) == 1
    assert json.loads(lines.read_text())["record"] == "UTB-1"
    assert state["escalated"]["k"]["at"] != OLD


def test_a_closed_cause_gets_a_new_record(monkeypatch, tmp_path):
    """When the record is closed the cause is raised again, as before."""
    esc, state, calls, lines = _escalation_env(monkeypatch, tmp_path, OLD)
    assert watchdog.escalate(state, esc, "haiku", []) == "escalated k as UTB-9999"
    assert [c[0] for c in calls] == ["task", "comment"] and calls[0][1] == "new"


def test_recent_escalation_is_skipped(monkeypatch, tmp_path):
    import datetime as dt
    at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    esc, state, calls, _ = _escalation_env(monkeypatch, tmp_path, at)
    assert watchdog.escalate(state, esc, "haiku", ["UTB-1"]).startswith("already escalated")
    assert calls == []


def test_ask_model_without_gateway_url_raises_a_clear_error(monkeypatch):
    """The gateway address is never defaulted: without GATEWAY_URL the model call stops with a message that names the variable (UTB-876-3)."""
    monkeypatch.delenv("GATEWAY_URL", raising=False)
    monkeypatch.setenv("GATEWAY_TOKEN", "t")
    with pytest.raises(RuntimeError) as exc:
        watchdog.ask_model({}, [], {})
    assert "GATEWAY_URL is not set" in str(exc.value)
    assert "scripts/watchdog/README.md" in str(exc.value)


def test_backend_health_without_a_url_raises_a_clear_error(monkeypatch):
    """probe reads BACKEND_HEALTH_URL lazily so importing it still works, but the health check itself stops with a clear error."""
    monkeypatch.delenv("BACKEND_HEALTH_URL", raising=False)
    with pytest.raises(RuntimeError) as exc:
        probe.backend_facts()
    assert "BACKEND_HEALTH_URL is not set" in str(exc.value)


RUN_SH_ENV = """GATEWAY_ITEM=gateway-item
GATEWAY_FIELD=GATEWAY_TOKEN
GATEWAY_URL=https://gateway.example.com/v1
BACKEND_HEALTH_URL=https://backend.example.com/v1/health
WATCHDOG_MODEL=utubot-watchdog
"""


def _run_run_sh(tmp_path, env_text):
    """Run run.sh against a temp env file and a stub vault-run that records the environment it was called with."""
    env_file = tmp_path / "env"
    env_file.write_text(env_text)
    seen = tmp_path / "seen.env"
    stub = tmp_path / "vault-run"
    stub.write_text('#!/bin/sh\nenv | sort > "$WATCHDOG_STUB_SEEN"\n')
    stub.chmod(0o755)
    environ = {**os.environ, "WATCHDOG_ENV_FILE": str(env_file), "WATCHDOG_VAULT_RUN": str(stub),
               "WATCHDOG_STUB_SEEN": str(seen)}
    return subprocess.run(["bash", str(HERE / "run.sh")], capture_output=True, text=True, env=environ), seen


def test_run_sh_exports_the_addresses_to_the_pass(tmp_path):
    """Sourcing the env file only sets shell variables; run.sh must export them, or the probe and the model call never see them."""
    done, seen = _run_run_sh(tmp_path, RUN_SH_ENV)
    assert done.returncode == 0, done.stderr
    shown = dict(line.split("=", 1) for line in seen.read_text().splitlines() if "=" in line)
    assert shown["GATEWAY_URL"] == "https://gateway.example.com/v1"
    assert shown["BACKEND_HEALTH_URL"] == "https://backend.example.com/v1/health"
    assert shown["WATCHDOG_MODEL"] == "utubot-watchdog"


def test_run_sh_stops_when_a_required_address_is_missing(tmp_path):
    """A missing GATEWAY_URL or BACKEND_HEALTH_URL is visible at start, not swallowed into a pass's errors map."""
    for missing in ("GATEWAY_URL", "BACKEND_HEALTH_URL"):
        env_text = "".join(line for line in RUN_SH_ENV.splitlines(keepends=True) if not line.startswith(missing + "="))
        done, _ = _run_run_sh(tmp_path, env_text)
        assert done.returncode != 0, missing
        assert missing in done.stderr, missing


def _ck_stub(monkeypatch, tmp_path, show=None, lines_name="escalations.jsonl"):
    calls = []
    lines = tmp_path / lines_name
    monkeypatch.setattr(watchdog, "DRY_RUN", False)
    monkeypatch.setattr(watchdog, "ESCALATIONS", str(lines))

    def fake_ck(*args):
        calls.append(args)
        if args[:2] == ("task", "new"):
            return "UTB-1234"
        if args[:2] == ("task", "show"):
            if show is not None:
                return show
            rec = args[2]
            return f"{rec}\topen\trun\tnew task queued\ntitle: x\n"
        return "ok"

    monkeypatch.setattr(watchdog, "ck", fake_ck)
    return calls, lines


def test_a_stalled_flow_is_info_and_its_escalation_is_refused(monkeypatch, tmp_path):
    """Conduktor's Stuck list and Repairs cover flows: flow findings are info and a flow_ key is refused (UTB-3287)."""
    calls, lines = _ck_stub(monkeypatch, tmp_path)
    facts = {"conduktor": {"flows": [
        {"id": "flow-1", "state": "checks", "title": "stalled", "updated_at": OLD, "question_id": None},
        {"id": "flow-2", "state": "ask", "title": "waiting", "updated_at": OLD, "question_id": "q-1"},
    ]}}
    found = watchdog.findings(facts, {})
    flows = [f for f in found if f["id"].startswith("flow_")]
    assert len(flows) == 2 and all(f["kind"] == "info" for f in flows)
    assert not any(f["kind"] == "escalate" and f["id"].startswith("flow_") for f in found)
    state = {}
    result = watchdog.escalate(
        state,
        {"key": "flow_stalled:flow-1:checks", "title": "stalled", "why": "w", "evidence": "e"},
        "haiku",
        [],
    )
    assert result.startswith("refused")
    assert calls == [] and not lines.exists()


def test_two_red_nights_give_one_task_and_one_comment(monkeypatch, tmp_path):
    """A red nightly check has the stable key ci_red: the second night comments on the one task (UTB-3287)."""
    calls, lines = _ck_stub(monkeypatch, tmp_path)
    night1 = {"forge": {"main_ci": [{"name": "ci", "status": "completed", "conclusion": "failure", "sha": "aaa"}]}}
    night2 = {"forge": {"main_ci": [{"name": "ci", "status": "completed", "conclusion": "failure", "sha": "bbb"}]}}
    f1 = watchdog.findings(night1, {})
    f2 = watchdog.findings(night2, {})
    assert [f["id"] for f in f1 if f["id"].startswith("ci_red")] == ["ci_red"]
    assert [f["id"] for f in f2 if f["id"].startswith("ci_red")] == ["ci_red"]
    esc = {"key": "ci_red", "title": "Main CI red", "why": "latest main run failed", "evidence": "conclusion failure"}
    state = {}
    assert watchdog.escalate(state, esc, "haiku", []) == "escalated ci_red as UTB-1234"
    state["escalated"]["ci_red"]["at"] = OLD
    assert watchdog.escalate(state, esc, "haiku", ["UTB-1234"]) == "updated ci_red on UTB-1234"
    new_tasks = [c for c in calls if c[:2] == ("task", "new")]
    assert len(new_tasks) == 1
    comments = [c for c in calls if c[0] == "comment" and c[1] == "UTB-1234"]
    assert len(comments) == 2 and any("still true" in c[2] for c in comments)
    assert len(lines.read_text().splitlines()) == 2


def test_the_filed_task_is_not_on_hold_and_carries_the_three_headings(monkeypatch, tmp_path):
    """A repository fault is filed for a worker with its finding, evidence and Files/Tests/Acceptance (UTB-3287)."""
    calls, _ = _ck_stub(monkeypatch, tmp_path)
    esc = {"key": "ci_red", "title": "Main CI red", "why": "the nightly check failed",
           "evidence": "run 42 conclusion failure"}
    assert watchdog.escalate({}, esc, "haiku", []) == "escalated ci_red as UTB-1234"
    new = [c for c in calls if c[:2] == ("task", "new")][0]
    assert "--hold" not in new
    assert "--description" in new
    description = new[new.index("--description") + 1]
    assert "the nightly check failed" in description
    assert "run 42 conclusion failure" in description
    for heading in ("Files", "Tests", "Acceptance"):
        assert heading in description
    assert "sh scripts/check.sh --base origin/main" in description
    assert "worker finds the cause first and names the files it changes" in description
    assert "The fault of this report is gone and the watchdog does not report it again" in description


def test_a_machine_fault_is_filed_as_a_record(monkeypatch, tmp_path):
    """source_down, backend_down and disk_low are machine faults: a record, not a work task (UTB-3287)."""
    for key in ("source_down:conduktor", "backend_down", "disk_low"):
        calls, lines = _ck_stub(monkeypatch, tmp_path, lines_name=f"{key.replace(':', '_')}.jsonl")
        esc = {"key": key, "title": "Machine fault", "why": "w", "evidence": "e"}
        assert watchdog.escalate({}, esc, "haiku", []).startswith("escalated")
        new = [c for c in calls if c[:2] == ("task", "new")][0]
        assert "--record" in new
        assert "--hold" not in new and "--description" not in new
        assert len(lines.read_text().splitlines()) == 1


def test_a_fault_absent_twice_closes_its_task_once_absent_does_not(monkeypatch, tmp_path):
    """An open escalation absent for two runs in a row is commented and cancelled; one absent run changes nothing (UTB-3287)."""
    calls, _ = _ck_stub(monkeypatch, tmp_path)
    state = {"escalated": {"ci_red": {"at": OLD, "key": "ci_red", "record": "UTB-1", "title": "ci red"}}}
    facts = {"conduktor": {"open_records": [
        {"key": "UTB-1", "status": "open", "state": "run", "title": "ci red"}
    ]}}
    assert watchdog.close_over(state, [], facts, ["UTB-1"]) == []
    assert not any(c[0] in ("comment", "task") and c[1] in ("UTB-1", "cancel") for c in calls)
    assert state["absent"]["ci_red"]["count"] == 1
    results = watchdog.close_over(state, [], facts, ["UTB-1"])
    assert any(r.startswith("closed ci_red on UTB-1") for r in results)
    assert any(c[0] == "comment" and c[1] == "UTB-1" and c[2].startswith("over since ") for c in calls)
    assert any(c == ("task", "cancel", "UTB-1") for c in calls)
    assert "ci_red" not in state["escalated"] and "ci_red" not in state["absent"]


def test_an_absent_fault_is_not_closed_while_someone_works_or_the_record_is_closed(monkeypatch, tmp_path):
    """The close waits for nobody working on the record, and never touches a record that is not open (UTB-3287)."""
    worked = "UTB-1\topen\trun\trunning (run-7)\ntitle: ci red\nref: run-7\n"
    calls, _ = _ck_stub(monkeypatch, tmp_path, show=worked)
    state = {"escalated": {"ci_red": {"at": OLD, "key": "ci_red", "record": "UTB-1", "title": "ci red"}}}
    facts = {"conduktor": {"open_records": [
        {"key": "UTB-1", "status": "open", "state": "run", "title": "ci red"}
    ]}}
    watchdog.close_over(state, [], facts, ["UTB-1"])
    watchdog.close_over(state, [], facts, ["UTB-1"])
    assert not any(c[0] == "comment" or c[:2] == ("task", "cancel") for c in calls)
    assert state["absent"]["ci_red"]["count"] == 2

    calls2, _ = _ck_stub(monkeypatch, tmp_path)
    state2 = {"escalated": {"ci_red": {"at": OLD, "key": "ci_red", "record": "UTB-1", "title": "ci red"}}}
    watchdog.close_over(state2, [], facts, [])
    watchdog.close_over(state2, [], facts, [])
    assert not any(c[0] == "comment" or c[:2] == ("task", "cancel") for c in calls2)


def test_dry_run_writes_nothing(monkeypatch, tmp_path, capsys):
    """A dry run makes no ck calls and changes no state or log file, including the absent close (UTB-3287)."""
    calls = []

    def fake_ck(*args):
        calls.append(args)
        raise AssertionError("ck must not be called in dry run")

    monkeypatch.setattr(watchdog, "DRY_RUN", True)
    monkeypatch.setattr(watchdog, "ck", fake_ck)
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    state_file = state_dir / "state.json"
    initial = json.dumps({"escalated": {"ci_red": {"at": OLD, "key": "ci_red", "record": "UTB-1", "title": "ci red"}},
                          "absent": {"ci_red": {"count": 1, "since": OLD}}})
    state_file.write_text(initial)
    monkeypatch.setattr(watchdog, "STATE_DIR", str(state_dir))
    monkeypatch.setattr(watchdog, "STATE_FILE", str(state_file))
    monkeypatch.setattr(watchdog, "RUN_LOG", str(state_dir / "runs.jsonl"))
    monkeypatch.setattr(watchdog, "ESCALATIONS", str(state_dir / "escalations.jsonl"))
    facts = {"conduktor": {"open_records": [
        {"key": "UTB-1", "status": "open", "state": "run", "title": "ci red"}
    ]}, "forge": {"main_ci": [{"name": "ci", "status": "completed", "conclusion": "failure", "sha": "aaa"}]}}
    monkeypatch.setattr(probe, "collect", lambda: facts)
    monkeypatch.setattr(watchdog, "ask_model",
                        lambda *a, **kw: {"assessment": "x", "actions": [], "escalate": None})
    state = watchdog.load_state()
    watchdog.escalate(state, {"key": "ci_red", "title": "ci", "why": "w", "evidence": "e"}, "haiku", ["UTB-1"])
    watchdog.main()
    assert calls == []
    assert state_file.read_text() == initial
    assert not (state_dir / "runs.jsonl").exists()
    assert not (state_dir / "escalations.jsonl").exists()


def test_a_source_outage_does_not_count_as_absence(monkeypatch, tmp_path):
    """A finding whose source probe failed is unobservable, not absent, so its open task stays open (UTB-3287)."""
    for key, sources in (("ci_red", {"forge": "RuntimeError: gh failed"}),
                         ("disk_low", {"host": "RuntimeError: disk probe failed"}),
                         ("gate_failing:9.9.9", {"forge": "RuntimeError: gh failed",
                                                  "gate": "RuntimeError: gate probe failed"})):
        calls, _ = _ck_stub(monkeypatch, tmp_path, lines_name=f"{key.replace(':', '_')}.jsonl")
        state = {"escalated": {key: {"at": OLD, "key": key, "record": "UTB-1", "title": key}}}
        facts = {"conduktor": {"open_records": [
            {"key": "UTB-1", "status": "open", "state": "run", "title": key}
        ]}, "errors": sources}
        assert watchdog.close_over(state, [], facts, ["UTB-1"]) == []
        assert watchdog.close_over(state, [], facts, ["UTB-1"]) == []
        assert not any(c[0] == "comment" or c[:2] == ("task", "cancel") for c in calls)
        assert key in state["escalated"]
        assert key not in state.get("absent", {})


def test_ongoing_non_finding_escalations_stay_open_and_keep_one_task(monkeypatch, tmp_path):
    """action_failed and model_unreachable have no deterministic finding; absence never closes or re-files them."""
    calls, lines = _ck_stub(monkeypatch, tmp_path)
    state = {"escalated": {
        "action_failed:run_release_gate": {"at": OLD, "key": "action_failed:run_release_gate",
                                           "record": "UTB-1", "title": "action failed"},
        "model_unreachable": {"at": OLD, "key": "model_unreachable", "record": "UTB-2",
                              "title": "model unreachable"},
    }}
    facts = {"conduktor": {"open_records": [
        {"key": "UTB-1", "status": "open", "state": "run", "title": "action failed"},
        {"key": "UTB-2", "status": "open", "state": "run", "title": "model unreachable"},
    ]}}
    assert watchdog.close_over(state, [], facts, ["UTB-1", "UTB-2"]) == []
    assert watchdog.close_over(state, [], facts, ["UTB-1", "UTB-2"]) == []
    assert not any(c[0] == "comment" or c[:2] == ("task", "cancel") for c in calls)
    assert "action_failed:run_release_gate" in state["escalated"]
    assert "model_unreachable" in state["escalated"]
    assert watchdog.escalate(
        state,
        {"key": "action_failed:run_release_gate", "title": "action failed", "why": "still fails", "evidence": "e"},
        "executor",
        ["UTB-1"],
    ) == "updated action_failed:run_release_gate on UTB-1"
    assert not any(c[:2] == ("task", "new") for c in calls)
    assert watchdog.escalate(
        state,
        {"key": "model_unreachable", "title": "model unreachable", "why": "still down", "evidence": "e"},
        "fallback",
        ["UTB-2"],
    ) == "updated model_unreachable on UTB-2"
    assert not any(c[:2] == ("task", "new") for c in calls)
    assert len(lines.read_text().splitlines()) == 2


def test_one_absent_run_followed_by_the_finding_returning_resets_the_count(monkeypatch, tmp_path):
    """Two absences must be consecutive: the finding returning clears the absent count (UTB-3287)."""
    calls, _ = _ck_stub(monkeypatch, tmp_path)
    state = {"escalated": {"ci_red": {"at": OLD, "key": "ci_red", "record": "UTB-1", "title": "ci red"}}}
    facts = {"conduktor": {"open_records": [
        {"key": "UTB-1", "status": "open", "state": "run", "title": "ci red"}
    ]}, "forge": {"main_ci": [{"name": "ci", "status": "completed", "conclusion": "failure", "sha": "aaa"}]}}
    found = watchdog.findings(facts, {})
    assert watchdog.close_over(state, [], facts, ["UTB-1"]) == []
    assert state["absent"]["ci_red"]["count"] == 1
    assert watchdog.close_over(state, found, facts, ["UTB-1"]) == []
    assert "ci_red" not in state["absent"]
    assert watchdog.close_over(state, [], facts, ["UTB-1"]) == []
    assert state["absent"]["ci_red"]["count"] == 1
    assert not any(c[0] == "comment" or c[:2] == ("task", "cancel") for c in calls)
    results = watchdog.close_over(state, [], facts, ["UTB-1"])
    assert any(r.startswith("closed ci_red on UTB-1") for r in results)
    assert any(c == ("task", "cancel", "UTB-1") for c in calls)


def test_a_flow_escalation_with_another_key_or_title_is_refused(monkeypatch, tmp_path):
    """A flow escalation is refused even when its key does not start with flow_ (UTB-3287)."""
    for esc in (
        {"key": "flow-1 stalled", "title": "stalled flow", "why": "w", "evidence": "e"},
        {"title": "flow-1 stalled", "why": "w", "evidence": "e"},
        {"key": "stalled flow-378", "title": "stalled", "why": "w", "evidence": "e"},
    ):
        calls, lines = _ck_stub(monkeypatch, tmp_path, lines_name="flow_other.jsonl")
        result = watchdog.escalate({}, esc, "haiku", [])
        assert result.startswith("refused"), esc
        assert calls == [] and not lines.exists()


def test_source_down_failure_does_not_count_as_absence(monkeypatch, tmp_path):
    """A failing source resets the absent count of its source_down escalation instead of counting it absent (UTB-3287)."""
    for src in watchdog.SOURCE_NAMES:
        key = f"source_down:{src}"
        assert watchdog.deterministic_sources(key) == (src,)
        calls, _ = _ck_stub(monkeypatch, tmp_path, lines_name=f"{src}_source.jsonl")
        state = {"escalated": {key: {"at": OLD, "key": key, "record": "UTB-1", "title": key}},
                 "absent": {key: {"count": 1, "since": OLD}}}
        conduit = {"open_records": [{"key": "UTB-1", "status": "open", "state": "run", "title": key}]}
        facts = {"conduktor": None if src == "conduktor" else conduit,
                 "errors": {src: "RuntimeError: probe failed"}}
        assert watchdog.close_over(state, [], facts, ["UTB-1"]) == []
        assert key not in state.get("absent", {})
        assert key in state["escalated"]
        assert not any(c[0] == "comment" or c[:2] == ("task", "cancel") for c in calls)


def test_conduktor_outage_resets_absent_counts_for_present_and_conduktor_findings(monkeypatch, tmp_path):
    """A Conduktor probe failure still resets absent counts for findings present and for conduktor-sourced faults (UTB-3287)."""
    calls, _ = _ck_stub(monkeypatch, tmp_path, lines_name="conduktor_outage.jsonl")
    state = {"escalated": {
        "ci_red": {"at": OLD, "key": "ci_red", "record": "UTB-1", "title": "ci red"},
        "source_down:conduktor": {"at": OLD, "key": "source_down:conduktor", "record": "UTB-2",
                                  "title": "conduktor down"},
    }, "absent": {"ci_red": {"count": 1, "since": OLD},
                 "source_down:conduktor": {"count": 1, "since": OLD}}}
    outage = {"conduktor": None,
              "forge": {"main_ci": [{"name": "ci", "status": "completed", "conclusion": "failure", "sha": "aaa"}]},
              "errors": {"conduktor": "RuntimeError: conduktor probe failed"}}
    found = watchdog.findings(outage, {})
    assert any(f["id"] == "ci_red" for f in found)
    assert watchdog.close_over(state, found, outage, []) == []
    assert "ci_red" not in state["absent"]
    assert "source_down:conduktor" not in state["absent"]
    assert not any(c[0] == "comment" or c[:2] == ("task", "cancel") for c in calls)

    healthy = {"conduktor": {"open_records": [
        {"key": "UTB-1", "status": "open", "state": "run", "title": "ci red"},
        {"key": "UTB-2", "status": "open", "state": "run", "title": "conduktor down"},
    ]}, "forge": {"main_ci": [{"name": "ci", "status": "completed", "conclusion": "success"}]}}
    assert watchdog.close_over(state, [], healthy, ["UTB-1", "UTB-2"]) == []
    assert state["absent"]["ci_red"]["count"] == 1
    assert not any(c == ("task", "cancel", "UTB-1") for c in calls)
    results = watchdog.close_over(state, [], healthy, ["UTB-1", "UTB-2"])
    assert any(r.startswith("closed ci_red on UTB-1") for r in results)


def test_a_legacy_ci_red_sha_escalation_is_normalised_and_not_duplicated(monkeypatch, tmp_path):
    """An open escalation filed under the old ci_red:<sha> key keeps one task when CI stays red (UTB-3287)."""
    calls, lines = _ck_stub(monkeypatch, tmp_path, lines_name="legacy_ci_escalate.jsonl")
    state = {"escalated": {"ci_red:aaa": {"at": OLD, "key": "ci_red:aaa", "record": "UTB-1", "title": "ci red"}}}
    esc = {"key": "ci_red", "title": "Main CI red", "why": "latest main run failed", "evidence": "failure"}
    assert watchdog.escalate(state, esc, "haiku", ["UTB-1"]) == "updated ci_red on UTB-1"
    assert "ci_red:aaa" not in state["escalated"] and "ci_red" in state["escalated"]
    assert state["escalated"]["ci_red"]["record"] == "UTB-1"
    assert not any(c[:2] == ("task", "new") for c in calls)
    assert any(c[0] == "comment" and c[1] == "UTB-1" for c in calls)
    assert len(lines.read_text().splitlines()) == 1
    assert json.loads(lines.read_text().splitlines()[0])["key"] == "ci_red"


def test_a_legacy_ci_red_sha_escalation_closes_when_ci_recovers(monkeypatch, tmp_path):
    """An open escalation filed under the old ci_red:<sha> key is observed absent and closed once CI is green (UTB-3287)."""
    calls, _ = _ck_stub(monkeypatch, tmp_path, lines_name="legacy_ci_close.jsonl")
    state = {"escalated": {"ci_red:aaa": {"at": OLD, "key": "ci_red:aaa", "record": "UTB-1", "title": "ci red"}}}
    facts = {"conduktor": {"open_records": [
        {"key": "UTB-1", "status": "open", "state": "run", "title": "ci red"}
    ]}, "forge": {"main_ci": [{"name": "ci", "status": "completed", "conclusion": "success"}]}}
    assert watchdog.deterministic_sources("ci_red:aaa") == ("forge",)
    assert watchdog.close_over(state, [], facts, ["UTB-1"]) == []
    assert state["absent"]["ci_red"]["count"] == 1
    results = watchdog.close_over(state, [], facts, ["UTB-1"])
    assert any(r.startswith("closed ci_red on UTB-1") for r in results)
    assert any(c == ("task", "cancel", "UTB-1") for c in calls)


def test_a_legacy_ci_red_sha_is_present_while_ci_is_red(monkeypatch, tmp_path):
    """The old ci_red:<sha> key is not treated as absent while the stable ci_red finding is present (UTB-3287)."""
    calls, _ = _ck_stub(monkeypatch, tmp_path, lines_name="legacy_ci_red.jsonl")
    state = {"escalated": {"ci_red:aaa": {"at": OLD, "key": "ci_red:aaa", "record": "UTB-1", "title": "ci red"}},
             "absent": {"ci_red:aaa": {"count": 1, "since": OLD}}}
    facts = {"conduktor": {"open_records": [
        {"key": "UTB-1", "status": "open", "state": "run", "title": "ci red"}
    ]}, "forge": {"main_ci": [{"name": "ci", "status": "completed", "conclusion": "failure", "sha": "bbb"}]}}
    found = watchdog.findings(facts, {})
    assert any(f["id"] == "ci_red" for f in found)
    assert watchdog.close_over(state, found, facts, ["UTB-1"]) == []
    assert not state.get("absent")
    assert not any(c[0] == "comment" or c[:2] == ("task", "cancel") for c in calls)
