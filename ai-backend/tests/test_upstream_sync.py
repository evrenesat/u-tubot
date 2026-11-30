from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from upstream_sync_check import trial_merge  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "upstream_sync_check.py"
WORKFLOW = REPO / ".github" / "workflows" / "utubot-upstream-sync.yml"


def test_the_weekly_workflow_trial_merges_then_runs_the_app_tests():
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "schedule:" in text
    assert "cron:" in text
    assert "workflow_dispatch:" in text
    assert "scripts/upstream_sync_check.py" in text
    assert ":common:testStutubotDebugUnitTest" in text
    assert ":smarttubetv:assembleStutubotDebug" in text
    assert "git push" not in text


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        text=True,
        capture_output=True,
        check=True,
    )
    return result.stdout.strip()


def commit(repo: Path, message: str, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)


def new_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.invalid")
    return repo


def run_trial(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--repo",
            str(repo),
            "--upstream-ref",
            "e/master",
            "--mirror-ref",
            "o/master",
            "--base-ref",
            "o/main",
            "--branch",
            "sync/trial",
        ],
        capture_output=True,
        text=True,
    )


def test_a_clean_base_move_merges_the_mirror_into_a_branch_cut_from_main(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "base", {"common/build.gradle": "base\n"})
    git(repo, "branch", "o/main")
    git(repo, "branch", "o/master")
    git(repo, "checkout", "-q", "-b", "e/master")
    commit(repo, "upstream", {"upstream.txt": "new base\n"})

    result = run_trial(repo)

    assert result.returncode == 0, result.stderr
    assert "clean:" in result.stdout
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "sync/trial"
    assert (repo / "upstream.txt").read_text(encoding="utf-8") == "new base\n"
    assert git(repo, "rev-parse", "master") == git(repo, "rev-parse", "e/master")
    subprocess.run(
        ["git", "merge-base", "--is-ancestor", "e/master", "HEAD"],
        cwd=repo,
        check=True,
    )


def test_a_missing_ref_stops_before_any_checkout(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "base", {"common/build.gradle": "base\n"})
    git(repo, "branch", "o/main")
    git(repo, "branch", "o/master")
    git(repo, "checkout", "-q", "-b", "e/master")
    commit(repo, "upstream", {"upstream.txt": "new base\n"})

    trial = trial_merge(
        repo,
        upstream_ref="e/not-fetched",
        mirror_ref="o/master",
        base_ref="o/main",
        branch="sync/trial",
    )

    assert trial.ok is False
    assert trial.step == "prepare"
    assert "missing ref e/not-fetched" in trial.detail
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "e/master"


def test_a_conflict_when_master_meets_main_is_found_on_the_trial_branch(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "base", {"common/build.gradle": "line\n"})
    git(repo, "branch", "o/master")
    git(repo, "checkout", "-q", "-b", "e/master")
    commit(repo, "upstream", {"common/build.gradle": "upstream\n"})
    git(repo, "branch", "-f", "o/master", "e/master")
    git(repo, "checkout", "-q", "main")
    commit(repo, "main", {"common/build.gradle": "ours\n"})
    git(repo, "branch", "-f", "o/main", "main")

    result = run_trial(repo)

    assert result.returncode == 1
    assert "merge master into sync/trial did not finish" in result.stderr
    assert "  common/build.gradle" in result.stderr
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "sync/trial"
    assert git(repo, "status", "--porcelain") == ""


def test_a_dirty_work_tree_stops_before_any_checkout(tmp_path):
    repo = new_repo(tmp_path)
    commit(repo, "base", {"common/build.gradle": "base\n"})
    git(repo, "branch", "o/main")
    git(repo, "branch", "o/master")
    git(repo, "checkout", "-q", "-b", "e/master")
    commit(repo, "upstream", {"upstream.txt": "new base\n"})
    (repo / "common" / "build.gradle").write_text("uncommitted\n", encoding="utf-8")

    trial = trial_merge(
        repo,
        upstream_ref="e/master",
        mirror_ref="o/master",
        base_ref="o/main",
        branch="sync/trial",
    )

    assert trial.ok is False
    assert trial.step == "prepare"
    assert "tracked changes" in trial.detail
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "e/master"
