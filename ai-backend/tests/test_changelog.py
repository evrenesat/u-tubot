from __future__ import annotations

import asyncio
import json
import logging
import subprocess
from pathlib import Path

import pytest

from tests.test_appsync import PIN, REPO, make_cfg  # noqa: F401
from utubot import appsync, buildinfo, changelog, releasenotes
from utubot.db import Database


def git(root: Path, *args: str, date: str | None = None) -> str:
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "PATH": "/usr/bin:/bin:/usr/local/bin",
    }
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env
    )
    return done.stdout.strip()


FIRST_DATE = "2026-11-26T14:30:00Z"
LATER_DATE = "2026-11-27T09:05:00Z"


@pytest.fixture
def repo(tmp_path) -> Path:
    root = tmp_path / "checkout"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / "utubot.version").write_text("0.3\n")
    commit(root, "feat/cuts: add director's cuts (#10)", date=FIRST_DATE)
    return root


def commit(root: Path, subject: str, date: str | None = None) -> str:
    (root / "f.txt").write_text(subject)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", subject, date=date)
    return git(root, "rev-parse", "HEAD")


def test_version_is_series_commit_time_and_sha(repo):
    build = buildinfo.derive_version(repo)
    head = git(repo, "rev-parse", "HEAD")
    assert build.version == f"0.3.202611261430+{head[:7]}"
    assert build.commit == head
    commit(repo, "fix/tv: stop the crash (#11)", date=LATER_DATE)
    later = buildinfo.derive_version(repo).version
    assert later.startswith("0.3.202611270905+")
    assert later > build.version


def test_version_uses_utc_for_the_commit_time(repo):
    commit(repo, "fix/tv: offset (#12)", date="2026-11-27T00:30:00+02:00")
    assert buildinfo.derive_version(repo).version.startswith("0.3.202611262230+")


def test_shallow_clone_reports_the_same_version_as_the_full_clone(repo, tmp_path):
    for day in range(2, 6):
        commit(repo, f"fix/tv: step {day} (#{day})", date=f"2026-11-{day:02d}T12:00:00Z")
    shallow = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{repo}", str(shallow)],
        check=True,
        capture_output=True,
    )
    assert git(shallow, "rev-list", "--count", "HEAD") == "1"
    head = git(repo, "rev-parse", "HEAD")
    cut = buildinfo.derive_version(shallow)
    assert cut.version == f"0.3.202611051200+{head[:7]}"
    assert cut.version == buildinfo.derive_version(repo).version


def test_version_falls_back_without_git(tmp_path):
    assert buildinfo.derive_version(None, "9.9.9") == buildinfo.Build("9.9.9")
    assert buildinfo.derive_version(tmp_path / "nothing", "9.9.9").version == "9.9.9"


def test_deploy_recorded_once_with_changes_since_previous(repo):
    db = Database(":memory:")
    first = buildinfo.derive_version(repo)
    assert changelog.record_deploy(db, first, now=100.0)
    assert not changelog.record_deploy(db, first, now=200.0)  # restart: no duplicate
    commit(repo, "fix/tv: stop the crash (#11)")
    commit(repo, "docs/readme: words (#12)")
    second = buildinfo.derive_version(repo)
    assert changelog.record_deploy(db, second, now=300.0)
    entries = changelog.history(db, "backend")
    assert [e["version"] for e in entries] == [second.version, first.version]
    assert entries[0]["changes"] == [
        {"group": "fixes", "text": "Fixed: stop the crash (TV)", "pr": None}
    ]
    assert entries[1]["changes"][0]["group"] == "features"
    assert entries[0]["commit"] == second.commit


def test_deploy_without_git_is_recorded_once(tmp_path):
    db = Database(":memory:")
    build = buildinfo.Build("0.2.0")
    assert changelog.record_deploy(db, build)
    assert not changelog.record_deploy(db, build)
    assert changelog.history(db, "backend")[0]["changes"] == []


async def test_changelog_endpoint(env):
    me = (await env.client.get("/v1/me")).json()
    assert me["backend_version"] == env.svc.build.version
    health = (await env.client.get("/v1/health")).json()
    assert health["version"] == env.svc.build.version
    backend = (await env.client.get("/v1/changelog?kind=backend")).json()
    assert backend["current"] == env.svc.build.version
    assert backend["entries"][0]["version"] == env.svc.build.version
    changelog.record_app_release(env.svc.db, "0.3.1", ["New: faster"], 1000.0, overwrite=False)
    changelog.record_app_release(env.svc.db, "0.3.2", ["Fixed: it"], 2000.0, overwrite=False)
    app = (await env.client.get("/v1/changelog?kind=app")).json()
    assert [e["version"] for e in app["entries"]] == ["0.3.2", "0.3.1"]
    assert app["entries"][0]["changes"][0]["text"] == "Fixed: it"
    assert (await env.client.get("/v1/changelog?kind=nope")).status_code == 400


async def test_changelog_needs_a_token(env):
    from tests.conftest import anon_client

    async with anon_client(env) as anon:
        assert (await anon.get("/v1/changelog")).status_code == 401


def test_release_history_keeps_notes_and_time(tmp_path):
    cfg = make_cfg(tmp_path)
    releases = [
        {
            "tag_name": "utubot-v0.3.5",
            "published_at": "2026-11-25T10:00:00Z",
            "body": "- ignored body\n",
        },
        {
            "tag_name": "utubot-v0.3.4",
            "published_at": "2026-11-20T10:00:00Z",
            "body": "- Older note\n- Another\n",
        },
        {"tag_name": "other-v1.0.0", "published_at": "2026-11-01T10:00:00Z", "body": "- x"},
    ]
    picked = appsync.ReleaseInfo("0.3.5", 3005, ["Manifest note"], [], True)
    appsync.record_history(cfg, releases, False, picked)
    appsync.record_history(cfg, releases, False, picked)
    db = Database(cfg.db_path)
    entries = changelog.history(db, "app")
    assert [e["version"] for e in entries] == ["0.3.5", "0.3.4"]
    assert [c["text"] for c in entries[0]["changes"]] == ["Changed: Manifest note"]
    assert [c["text"] for c in entries[1]["changes"]] == ["Changed: Older note", "Changed: Another"]
    assert entries[0]["at"] == 1795600800.0


def test_the_sources_of_a_release_reach_the_changelog_endpoint(tmp_path):
    cfg = make_cfg(tmp_path)
    lines = ["New: films browse in rows", "Fixed: the cut menu keeps its place"]
    sources = [
        {"pr": 736, "pr_url": "https://forge.example.com/o/r/pulls/736", "task": "UTB-1261"},
        None,
    ]
    picked = appsync.ReleaseInfo("0.3.5", 3005, lines, [], True, sources)
    appsync.record_history(
        cfg,
        [{"tag_name": "utubot-v0.3.5", "published_at": "2026-11-25T10:00:00Z", "body": ""}],
        False,
        picked,
    )
    db = Database(cfg.db_path)
    changes = changelog.history(db, "app")[0]["changes"]
    assert [c["text"] for c in changes] == lines
    assert changes[0]["pr"] == 736
    assert changes[0]["task"] == "UTB-1261"
    assert changes[0]["pr_url"] == "https://forge.example.com/o/r/pulls/736"
    # The row is sourced, so every change carries the two keys; the second line's source is none.
    assert changes[1]["pr"] is None and changes[1]["task"] is None and changes[1]["pr_url"] is None


def test_a_sourced_release_keeps_every_line_as_written(repo):
    db = Database(":memory:")
    long_line = "Fixed: " + "x" * 133
    assert len(long_line) == releasenotes.SOURCED_LINE_MAX
    lines = [
        "New: first",
        "Fixed: second",
        "Changed: third",
        "New: fourth",
        "Fixed: fifth",
        "Changed: sixth",
        "New: seventh",
        long_line,
    ]
    sources = [{"pr": n} for n in range(1, 9)]
    changelog.record_app_release(db, "0.3.5", lines, 1.0, overwrite=True, sources=sources)
    changes = changelog.history(db, "app")[0]["changes"]
    assert [c["text"] for c in changes] == lines
    assert [c["pr"] for c in changes] == list(range(1, 9))
    assert [c["task"] for c in changes] == [None] * 8
    assert [c["pr_url"] for c in changes] == [None] * 8
    before = changelog.history(db, "app")
    assert changelog.rebuild(db, repo) == 0
    assert changelog.history(db, "app") == before


def test_an_unlabelled_sourced_line_is_stored_under_changed():
    db = Database(":memory:")
    changelog.record_app_release(
        db, "0.3.5", ["films browse in rows"], 1.0, overwrite=True, sources=[{"pr": 1}]
    )
    change = changelog.history(db, "app")[0]["changes"][0]
    assert change["text"] == "Changed: films browse in rows"
    assert change["group"] == "other" and change["pr"] == 1


def test_sourced_rows_survive_rebuild_unchanged(repo):
    db = Database(":memory:")
    lines = [f"New: line {n}" for n in range(1, 8)]
    lines[-1] = "Fixed: " + "x" * 133
    sources = [{"pr": n, "pr_url": f"https://forge.example.com/o/r/pulls/{n}"} for n in range(1, 8)]
    changelog.record_app_release(db, "0.3.5", lines, 1.0, overwrite=True, sources=sources)
    before = changelog.history(db, "app")
    assert changelog.rebuild(db, repo) == 0
    assert changelog.history(db, "app") == before


def test_unsourced_rows_are_still_normalised_to_six_lines(repo):
    db = Database(":memory:")
    lines = [f"New: line {n}" for n in range(1, 9)]
    changelog.record_app_release(db, "0.3.5", lines, 1.0, overwrite=True)
    changes = changelog.history(db, "app")[0]["changes"]
    assert len(changes) == 7 and changes[-1]["text"] == "+ 2 smaller fixes"
    assert changelog.rebuild(db, repo) == 0


async def test_app_releases_are_never_sent_to_the_polish_model():
    from utubot.config import LLMTask

    class Spy:
        calls = 0

        async def chat(self, *a, **k):
            Spy.calls += 1
            return "New: reworded"

    db = Database(":memory:")
    changelog.record_app_release(
        db,
        "0.3.5",
        ["New: films row"],
        1.0,
        overwrite=True,
        sources=[{"pr": 1, "pr_url": "https://forge.example.com/o/r/pulls/1"}],
    )
    assert await changelog.polish_latest_deploy(db, Spy(), LLMTask(model="fast")) is False
    assert Spy.calls == 0


async def test_the_changelog_route_returns_pr_task_and_pr_url(env):
    changelog.record_app_release(
        env.svc.db,
        "0.3.9",
        ["New: films browse in rows"],
        1000.0,
        overwrite=True,
        sources=[
            {"pr": 736, "task": "UTB-1261", "pr_url": "https://forge.example.com/o/r/pulls/736"}
        ],
    )
    changelog.record_app_release(env.svc.db, "0.3.8", ["Fixed: it"], 900.0, overwrite=True)
    app = (await env.client.get("/v1/changelog?kind=app")).json()
    newest, older = app["entries"]
    assert newest["version"] == "0.3.9"
    assert newest["changes"][0] == {
        "group": "features",
        "text": "New: films browse in rows",
        "pr": 736,
        "task": "UTB-1261",
        "pr_url": "https://forge.example.com/o/r/pulls/736",
    }
    assert older["changes"][0] == {"group": "fixes", "text": "Fixed: it", "pr": None}
    assert "task" not in older["changes"][0] and "pr_url" not in older["changes"][0]


def test_deploy_with_only_internal_commits_says_maintenance_only(repo):
    db = Database(":memory:")
    changelog.record_deploy(db, buildinfo.derive_version(repo), now=1.0)
    commit(repo, "docs/readme: words (#12)")
    commit(repo, "ci/release: pin (#13)")
    changelog.record_deploy(db, buildinfo.derive_version(repo), now=2.0)
    assert [c["text"] for c in changelog.history(db, "backend")[0]["changes"]] == [
        "Maintenance only"
    ]


def _store(db, kind, version, at, sha, texts):
    changes = [{"group": "other", "text": t, "pr": None} for t in texts]
    db.execute(
        "INSERT INTO changelog(kind, version, at, commit_sha, changes) VALUES(?, ?, ?, ?, ?)",
        [kind, version, at, sha, json.dumps(changes)],
    )


def test_rebuild_shortens_stored_entries_and_is_idempotent(repo):
    db = Database(":memory:")
    wall = (
        "AI verdicts and summaries that are ready survive a restart of the app: "
        + "the TV keeps them " * 20
    )
    _store(db, "app", "0.3.1", 1.0, "", [wall, "feat/cuts: skip reads (#3)", "docs/x: words (#4)"])
    _store(db, "app", "0.3.2", 2.0, "", [f"fix/tv: thing {n}" for n in range(9)])
    first = buildinfo.derive_version(repo)
    commit(repo, "feat/captions: speaker labels (#21)")
    commit(repo, "test/captions: more cases (#22)")
    second = buildinfo.derive_version(repo)
    _store(db, "backend", first.version, 3.0, first.commit, ["Old long wall text " * 10])
    _store(
        db,
        "backend",
        second.version,
        4.0,
        second.commit,
        ["Captions: speaker labels", "Captions: more cases"],
    )
    assert changelog.rebuild(db, repo) == 4
    snapshot = [changelog.history(db, k) for k in changelog.KINDS]
    assert changelog.rebuild(db, repo) == 0
    assert [changelog.history(db, k) for k in changelog.KINDS] == snapshot
    app = {e["version"]: [c["text"] for c in e["changes"]] for e in changelog.history(db, "app")}
    assert app["0.3.1"] == [
        "Changed: AI verdicts and summaries that are ready survive a restart of the app",
        "New: skip reads (cuts)",
    ]
    assert len(app["0.3.2"]) == 7 and app["0.3.2"][-1] == "+ 3 smaller fixes"
    backend = changelog.history(db, "backend")
    assert [c["text"] for c in backend[0]["changes"]] == ["New: speaker labels (captions)"]
    assert all(
        len(c["text"]) <= releasenotes.MAX_LINE_CHARS
        for e in snapshot[0] + snapshot[1]
        for c in e["changes"]
    )


async def test_polish_falls_back_on_error_and_accepts_good_rewrites():
    from utubot.config import LLMTask

    class Boom:
        async def chat(self, *a, **k):
            raise RuntimeError("down")

    class Slow:
        async def chat(self, *a, **k):
            await asyncio.sleep(5)

    class Plain:
        def __init__(self, text):
            self.text = text

        async def chat(self, *a, **k):
            return self.text

    task = LLMTask(model="fast")
    lines = ["Fixed: stop the crash (TV)", "New: skip reads (cuts)"]
    assert await changelog.polish(Boom(), task, lines) == lines
    assert await changelog.polish(Slow(), task, lines, timeout_s=0.05) == lines
    assert (
        await changelog.polish(Plain("Fixed: the TV no longer crashes"), task, lines) == lines
    )  # wrong count
    good = "Fixed: no crash on resume\nNew: skip reads"
    assert await changelog.polish(Plain(good), task, lines) == good.splitlines()
    assert await changelog.polish(Plain("blah\nblah"), task, lines) == lines
    longer = (
        "Fixed: stop the crash on resume and on every other screen (TV)\nNew: skip reads (cuts)"
    )
    assert await changelog.polish(Plain(longer), task, lines) == lines  # it may only shorten
    other = "New: stop the crash (TV)\nNew: skip reads (cuts)"
    assert await changelog.polish(Plain(other), task, lines) == lines  # the group never changes


# UTB-2441: committed corrections of already published release lines.
def _corrections(tmp_path, monkeypatch, prs: dict) -> Path:
    path = tmp_path / "corrections.json"
    path.write_text(json.dumps({"prs": prs}))
    monkeypatch.setattr(changelog, "CORRECTIONS_PATH", path)
    return path


def _store_sourced(db, version, rows):
    changes = [
        {"group": releasenotes.group_of(text), "text": text, "pr": pr, "task": None, "pr_url": None}
        for text, pr in rows
    ]
    db.execute(
        "INSERT INTO changelog(kind, version, at, commit_sha, changes) VALUES('app', ?, 1.0, '', ?)",
        [version, json.dumps(changes)],
    )


def test_corrections_replace_drop_and_add_lines_and_are_idempotent(tmp_path, monkeypatch):
    _corrections(
        tmp_path,
        monkeypatch,
        {
            "972": {"version": "0.3.239", "line": None, "was": []},
            "890": {
                "version": "0.3.200",
                "line": {
                    "group": "New",
                    "text": "In the player the green key switches a x10 jump on and off",
                },
                "was": [],
            },
            "5": {
                "version": "0.3.10",
                "line": {"group": "Fixed", "text": "The phone no longer loses the microphone"},
                "was": ["Fixed: old unsourced title"],
            },
            "7": {
                "version": "0.3.11",
                "line": {"group": "New", "text": "Added by version"},
                "was": [],
            },
        },
    )
    db = Database(":memory:")
    _store_sourced(
        db,
        "0.3.239",
        [
            (
                "Changed: One command builds a branch, runs the happy path on it, and puts it on the TV...",
                972,
            )
        ],
    )
    _store_sourced(
        db,
        "0.3.200",
        [
            (
                'Changed: UTB-1899: The rule for a temporary "x10" seek jump (pure logic in the player...',
                890,
            )
        ],
    )
    _store(db, "app", "0.3.10", 5.0, "", ["Fixed: old unsourced title", "Fixed: a different line"])
    _store_sourced(db, "0.3.11", [("Fixed: kept", 9)])
    _store_sourced(db, "0.3.12", [("Fixed: other release", 9)])

    assert changelog.rebuild(db) == 4
    snapshot = changelog.history(db, "app")
    assert changelog.rebuild(db) == 0
    assert changelog.history(db, "app") == snapshot

    by_version = {e["version"]: e["changes"] for e in snapshot}
    assert by_version["0.3.239"] == []
    assert [c["text"] for c in by_version["0.3.200"]] == [
        "New: In the player the green key switches a x10 jump on and off"
    ]
    assert by_version["0.3.200"][0]["pr"] == 890
    assert [c["text"] for c in by_version["0.3.10"]] == [
        "Fixed: The phone no longer loses the microphone",
        "Fixed: a different line",
    ]
    assert by_version["0.3.10"][0]["pr"] == 5
    assert [c["text"] for c in by_version["0.3.11"]] == ["Fixed: kept", "New: Added by version"]
    assert [c["text"] for c in by_version["0.3.12"]] == ["Fixed: other release"]


def test_a_new_release_record_gets_the_corrections_too(tmp_path, monkeypatch):
    _corrections(
        tmp_path,
        monkeypatch,
        {"972": {"version": "0.3.239", "line": None, "was": []}},
    )
    db = Database(":memory:")
    changelog.record_app_release(
        db,
        "0.3.239",
        ["Changed: One command builds a branch"],
        1.0,
        overwrite=True,
        sources=[{"pr": 972, "task": "UTB-2374", "pr_url": None}],
    )
    assert changelog.history(db, "app")[0]["changes"] == []


# UTB-2480: the review findings of PR 983.
def test_the_same_was_text_in_two_versions_is_each_matched_to_its_own_release(
    tmp_path, monkeypatch
):
    # "Fixed: Find and fix" is the old line of seven corrections; a `was` match belongs to the release it names.
    _corrections(
        tmp_path,
        monkeypatch,
        {
            "884": {
                "version": "0.3.200",
                "line": {"group": "Fixed", "text": "the line of 884"},
                "was": ["Fixed: Find and fix"],
            },
            "961": {
                "version": "0.3.241",
                "line": {"group": "Fixed", "text": "the line of 961"},
                "was": ["Fixed: Find and fix"],
            },
        },
    )
    db = Database(":memory:")
    _store(db, "app", "0.3.200", 1.0, "", ["Fixed: Find and fix"])
    _store(db, "app", "0.3.241", 2.0, "", ["Fixed: Find and fix"])
    assert changelog.rebuild(db) == 2
    by_version = {
        e["version"]: [c["text"] for c in e["changes"]] for e in changelog.history(db, "app")
    }
    assert by_version["0.3.200"] == ["Fixed: the line of 884"]
    assert by_version["0.3.241"] == ["Fixed: the line of 961"]


def test_the_committed_was_texts_are_unique_within_a_version():
    corrections = changelog.load_corrections()
    seen: dict[tuple[str | None, str], int] = {}
    for pr, entry in corrections.items():
        for text in entry.get("was") or []:
            key = (entry.get("version"), text)
            assert key not in seen, (
                f"PR {pr} and {seen[key]} share the was text {text!r} of {key[0]}"
            )
            seen[key] = pr


def test_a_line_made_from_a_release_body_is_matched_by_the_pr_in_its_source_suffix(
    tmp_path, monkeypatch
):
    _corrections(
        tmp_path,
        monkeypatch,
        {
            "886": {"version": "0.3.197", "line": None, "was": []},
            "890": {
                "version": "0.3.200",
                "line": {"group": "New", "text": "the green key jump"},
                "was": [],
            },
        },
    )
    db = Database(":memory:")
    _store(db, "app", "0.3.197", 1.0, "", ["Fixed: Find and fix (PR 886, UTB-2000)"])
    _store(
        db,
        "app",
        "0.3.200",
        2.0,
        "",
        ["Changed: old (PR 890, UTB-1899)", "Changed: other (PR 891)"],
    )
    assert changelog.rebuild(db) == 2
    by_version = {e["version"]: e["changes"] for e in changelog.history(db, "app")}
    assert by_version["0.3.197"] == []
    assert [c["text"] for c in by_version["0.3.200"]] == [
        "New: the green key jump",
        "Changed: other (PR 891)",
    ]
    # The release page's link form of the suffix reads the same number.
    corrections = changelog.load_corrections()
    linked = [
        {
            "group": "other",
            "text": "Changed: old ([PR 890](https://forge.example/o/r/pulls/890), "
            "[UTB-1899](https://tasks.example/UTB-1899))",
            "pr": None,
            "task": None,
            "pr_url": None,
        }
    ]
    assert changelog.apply_corrections("0.3.200", linked, corrections) == [
        {
            "group": "features",
            "text": "New: the green key jump",
            "pr": 890,
            "task": None,
            "pr_url": None,
        }
    ]


def test_a_malformed_correction_entry_is_skipped_with_a_warning(tmp_path, monkeypatch, caplog):
    _corrections(
        tmp_path,
        monkeypatch,
        {
            "5": {
                "version": "0.3.10",
                "line": {"group": "Fixed", "text": "the good line"},
                "was": ["Fixed: old line"],
            },
            "6": {"version": "0.3.10", "line": "not a dict", "was": []},
            "7": {"version": "0.3.10", "line": None, "was": "not a list"},
            "eight": {"version": "0.3.10", "line": None, "was": []},
        },
    )
    with caplog.at_level(logging.WARNING, logger="utubot.changelog"):
        corrections = changelog.load_corrections()
    assert set(corrections) == {5}
    assert caplog.text.count("WARNING") >= 3
    # The history goes on with the entries that are well formed.
    db = Database(":memory:")
    _store(db, "app", "0.3.10", 1.0, "", ["Fixed: old line"])
    assert changelog.rebuild(db) == 1
    assert [c["text"] for c in changelog.history(db, "app")[0]["changes"]] == [
        "Fixed: the good line"
    ]


def test_record_history_loads_the_corrections_once_per_sync(tmp_path, monkeypatch):
    cfg = make_cfg(tmp_path)
    releases = [
        {"tag_name": "utubot-v0.3.5", "published_at": "2026-11-25T10:00:00Z", "body": "- a\n"},
        {"tag_name": "utubot-v0.3.4", "published_at": "2026-11-20T10:00:00Z", "body": "- b\n"},
        {"tag_name": "utubot-v0.3.3", "published_at": "2026-11-15T10:00:00Z", "body": "- c\n"},
    ]
    calls = []
    real = changelog.load_corrections
    monkeypatch.setattr(
        changelog, "load_corrections", lambda *a, **k: (calls.append(1), real(*a, **k))[1]
    )
    appsync.record_history(cfg, releases, False)
    assert len(calls) == 1
    db = Database(cfg.db_path)
    assert [e["version"] for e in changelog.history(db, "app")] == ["0.3.5", "0.3.4", "0.3.3"]


def test_the_committed_corrections_are_valid_plain_owner_lines():
    import importlib.util
    import sys

    path = Path(__file__).resolve().parents[2] / "scripts" / "utubot_changelog_line.py"
    spec = importlib.util.spec_from_file_location("utubot_changelog_line_for_corrections", path)
    checker = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = checker
    spec.loader.exec_module(checker)

    corrections = changelog.load_corrections()
    assert len(corrections) > 150
    lines = []
    for pr, entry in corrections.items():
        line = entry["line"]
        assert set(entry) >= {"line", "was", "version"}, pr
        if line is None:
            continue
        assert line["group"] in releasenotes.CHANGELOG_GROUPS, pr
        verdict, reason = checker.check(f"Changelog: {line['group']}: {line['text']}")
        assert verdict == "ok", (pr, reason, line["text"])
        assert "..." not in line["text"], pr
        lines.append(line["text"])
    assert len(lines) > 60


def test_the_corrections_of_the_0_3_239_pop_up_leave_it_empty():
    corrections = changelog.load_corrections()
    assert corrections[972]["line"] is None
    stored = [
        {
            "group": "other",
            "text": "Changed: One command builds a branch, runs the happy path on it, and puts it on the TV...",
            "pr": 972,
            "task": "UTB-2374",
            "pr_url": None,
        }
    ]
    assert changelog.apply_corrections("0.3.239", stored, corrections) == []


def test_phone_releases_are_recorded_once_and_an_edited_note_updates_the_row(tmp_path):
    db = Database(tmp_path / "t.sqlite")
    feed = {"versionCode": 11, "versionName": "0.3.8", "notes": "New: a", "notes_title": "0.3.8"}
    assert changelog.record_phone_release(db, feed, 1700000000.0) is True
    assert changelog.record_phone_release(db, feed, 1700000500.0) is False
    assert changelog.phone_history(db) == [
        {
            "versionName": "0.3.8",
            "versionCode": 11,
            "date": "2023-11-14T22:13:20Z",
            "notes_title": "0.3.8",
            "notes": "New: a",
        }
    ]
    assert (
        changelog.record_phone_release(db, {**feed, "notes": "New: a, fixed"}, 1700000500.0) is True
    )
    assert changelog.phone_history(db)[0]["notes"] == "New: a, fixed"
    assert changelog.phone_history(db)[0]["date"] == "2023-11-14T22:13:20Z"


def test_phone_history_is_newest_first_and_at_most_twenty(tmp_path):
    db = Database(tmp_path / "t.sqlite")
    for code in range(1, 27):
        changelog.record_phone_release(
            db, {"versionCode": code, "versionName": f"0.3.{code}"}, 1700000000.0 + code
        )
    entries = changelog.phone_history(db)
    assert len(entries) == 20
    assert [e["versionCode"] for e in entries][:3] == [26, 25, 24]
    assert changelog.phone_history(db, limit=2) == entries[:2]


def test_a_phone_release_with_only_the_legacy_changelog_keeps_those_lines_as_notes(tmp_path):
    db = Database(tmp_path / "t.sqlite")
    feed = {"versionCode": 11, "versionName": "0.3.8", "changelog": ["New: a", "Fixed: b"]}
    assert changelog.record_phone_release(db, feed, 1700000000.0) is True
    assert changelog.phone_history(db)[0]["notes"] == "New: a\nFixed: b"


def test_a_phone_release_without_a_plain_version_name_is_not_recorded(tmp_path):
    db = Database(tmp_path / "t.sqlite")
    assert changelog.record_phone_release(db, {"versionCode": 11}, 1700000000.0) is False
    assert (
        changelog.record_phone_release(db, {"versionCode": 11, "versionName": ""}, 1700000000.0)
        is False
    )
    assert changelog.phone_history(db) == []
