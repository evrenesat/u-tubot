"""scripts/utubot_release.py, the helpers of the release workflow (it lives next to the workflows, not in the package)."""

from __future__ import annotations

import importlib.util
import json
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "utubot_release.py"
spec = importlib.util.spec_from_file_location("utubot_release", SCRIPT)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def fake_aapt2(
    tmp_path: Path, code: int = 3004, version: str = "0.3.4", package: str = "dev.utubot.tv"
) -> str:
    path = tmp_path / "aapt2"
    path.write_text(
        "#!/bin/sh\n"
        f"echo \"package: name='{package}' versionCode='{code}' versionName='{version}' platformBuildVersionName='17'\"\n"
    )
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def make_apks(directory: Path, version: str, abis=("arm64-v8a", "universal")) -> None:
    directory.mkdir(exist_ok=True)
    for abi in abis:
        (directory / f"u-tubot_{version}_{abi}.apk").write_bytes(f"apk {abi}".encode())


def fake_aapt2_named(tmp_path: Path, table: dict[str, tuple[str, int, str]]) -> str:
    """An aapt2 that answers per APK file name: {file: (package, versionCode, versionName)}."""
    cases = "\n".join(
        f"  {name}) echo \"package: name='{package}' versionCode='{code}' versionName='{version}'\" ;;"
        for name, (package, code, version) in table.items()
    )
    path = tmp_path / "aapt2"
    path.write_text(
        '#!/bin/sh\nlast=""\nfor a in "$@"; do last="$a"; done\n'
        'case "$(basename "$last")" in\n' + cases + "\n  *) exit 3 ;;\nesac\n"
    )
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def compare_answer(messages: list[str], total: int | None = None) -> str:
    """A fake compare answer: the totals and the messages, the shape `commit_messages` reads."""
    return json.dumps(
        {
            "total": len(messages) if total is None else total,
            "got": len(messages),
            "messages": messages,
        }
    )


@pytest.fixture(autouse=True)
def no_link_bases(monkeypatch):
    monkeypatch.delenv("UTUBOT_PR_URL_BASE", raising=False)
    monkeypatch.delenv("UTUBOT_TASK_URL_BASE", raising=False)


def manifest_argv(tmp_path: Path, notes: Path) -> list[str]:
    return [
        "manifest",
        "--dir",
        str(tmp_path / "rel"),
        "--tag",
        "utubot-v0.3.4",
        "--version",
        "0.3.4",
        "--aapt2",
        fake_aapt2(tmp_path),
        "--notes",
        str(notes),
    ]


def test_next_version_counts_the_patch_of_the_series():
    assert release.next_version("0.3", ["0.2.0", "0.2.2"]) == "0.3.0"
    assert release.next_version("0.3", ["0.2.2", "0.3.0", "0.3.4", "junk"]) == "0.3.5"
    assert release.next_version("0.10", ["0.9.12", "0.10.1"]) == "0.10.2"
    assert release.next_version("0.3", []) == "0.3.0"


def test_next_version_refuses_to_go_backwards_or_take_a_bad_series():
    with pytest.raises(ValueError, match="not newer"):
        release.next_version("0.2", ["0.2.2", "0.3.0"])
    for bad in ("0", "0.3.1", "a.b", ""):
        with pytest.raises(ValueError, match="must hold"):
            release.next_version(bad, [])


def test_previous_version():
    existing = ["0.2.0", "0.2.2", "0.3.0", "0.3.1"]
    assert release.previous_version("0.3.1", existing) == "0.3.0"
    assert release.previous_version("0.3.2", existing) == "0.3.1"
    assert release.previous_version("0.2.0", existing) is None


def test_bullets_become_the_changelog():
    assert release.bullets("- one\n* two\ntext\n\nFull changelog: x") == ["one", "two"]


def test_wrapped_bullets_are_joined():
    text = "- first line\n  second line\n  third\n- next\n\n  indented after a blank is not part of it\nplain"
    assert release.bullets(text) == ["first line second line third", "next"]


def test_manifest_lists_hashes_codes_and_abis(tmp_path):
    make_apks(tmp_path / "rel", "0.3.4", abis=("universal", "arm64-v8a", "x86"))
    manifest = release.build_manifest(
        tmp_path / "rel", "utubot-v0.3.4", "0.3.4", fake_aapt2(tmp_path), ["a"], "ab" * 32
    )
    assert manifest["version_code"] == 3004
    assert manifest["abis"] == ["arm64-v8a", "x86", "universal"]
    assert manifest["files"]["universal"]["sha256"] == release.file_sha256(
        tmp_path / "rel" / "u-tubot_0.3.4_universal.apk"
    )
    assert manifest["signing_cert_sha256"] == "ab" * 32
    release.write_checksums(tmp_path / "rel", manifest)
    sums = (tmp_path / "rel" / "SHA256SUMS").read_text().splitlines()
    assert [line.split("  ")[1] for line in sums] == sorted(line.split("  ")[1] for line in sums)
    assert len(sums) == 3


def test_phone_apk_is_the_name_the_train_and_the_feed_look_for():
    assert release.phone_apk_name("0.3.7") == "utubot-phone-0.3.7.apk"
    assert release.PHONE_APK_NAME_RE.match("utubot-phone-0.3.7.apk")
    assert not release.PHONE_APK_NAME_RE.match("u-tubot_0.3.7_arm64-v8a.apk")


def test_manifest_records_the_phone_apk_and_its_checksum(tmp_path):
    make_apks(tmp_path / "rel", "0.3.4", abis=("universal",))
    (tmp_path / "rel" / release.phone_apk_name("0.3.4")).write_bytes(b"phone apk")
    aapt2 = fake_aapt2_named(
        tmp_path,
        {
            "u-tubot_0.3.4_universal.apk": ("dev.utubot.tv", 3004, "0.3.4"),
            "utubot-phone-0.3.4.apk": ("dev.utubot.phone", 3004, "0.3.4"),
        },
    )
    manifest = release.build_manifest(tmp_path / "rel", "utubot-v0.3.4", "0.3.4", aapt2, [], None)
    assert manifest["phone"] == {
        "file": "utubot-phone-0.3.4.apk",
        "sha256": release.file_sha256(tmp_path / "rel" / "utubot-phone-0.3.4.apk"),
        "size": (tmp_path / "rel" / "utubot-phone-0.3.4.apk").stat().st_size,
    }
    release.write_checksums(tmp_path / "rel", manifest)
    sums = (tmp_path / "rel" / "SHA256SUMS").read_text().splitlines()
    assert "utubot-phone-0.3.4.apk" in [line.split("  ")[1] for line in sums]
    assert len(sums) == 2


def test_manifest_leaves_the_phone_out_when_there_is_none(tmp_path):
    make_apks(tmp_path / "rel", "0.3.4", abis=("universal",))
    manifest = release.build_manifest(
        tmp_path / "rel", "t", "0.3.4", fake_aapt2(tmp_path), [], None
    )
    assert "phone" not in manifest


def test_manifest_rejects_a_phone_apk_that_is_not_the_phone(tmp_path):
    make_apks(tmp_path / "rel", "0.3.4", abis=("universal",))
    (tmp_path / "rel" / "utubot-phone-0.3.4.apk").write_bytes(b"phone apk")
    aapt2 = fake_aapt2_named(
        tmp_path,
        {
            "u-tubot_0.3.4_universal.apk": ("dev.utubot.tv", 3004, "0.3.4"),
            "utubot-phone-0.3.4.apk": ("dev.utubot.tv", 3004, "0.3.4"),
        },
    )
    with pytest.raises(ValueError, match="expected dev.utubot.phone"):
        release.build_manifest(tmp_path / "rel", "t", "0.3.4", aapt2, [], None)


def test_manifest_rejects_wrong_name_package_or_version(tmp_path):
    make_apks(tmp_path / "rel", "0.3.4")
    with pytest.raises(ValueError, match="does not look like"):
        release.build_manifest(tmp_path / "rel", "t", "0.3.5", fake_aapt2(tmp_path), [], None)
    with pytest.raises(ValueError, match="expected dev.utubot.tv"):
        release.build_manifest(
            tmp_path / "rel", "t", "0.3.4", fake_aapt2(tmp_path, version="0.3.3"), [], None
        )
    with pytest.raises(ValueError, match="expected dev.utubot.tv"):
        release.build_manifest(
            tmp_path / "rel", "t", "0.3.4", fake_aapt2(tmp_path, package="other.app"), [], None
        )
    with pytest.raises(ValueError, match="no u-tubot"):
        release.build_manifest(tmp_path / "none", "t", "0.3.4", fake_aapt2(tmp_path), [], None)


def test_manifest_command_writes_the_files(tmp_path, capsys):
    make_apks(tmp_path / "rel", "0.3.4")
    notes = tmp_path / "notes.md"
    notes.write_text("- fixed it\n\nSigning certificate SHA-256: `x`\n")
    argv = [
        "manifest",
        "--dir",
        str(tmp_path / "rel"),
        "--tag",
        "utubot-v0.3.4",
        "--version",
        "0.3.4",
        "--aapt2",
        fake_aapt2(tmp_path),
        "--notes",
        str(notes),
    ]
    assert release.main(argv) == 0
    data = json.loads((tmp_path / "rel" / "release.json").read_text())
    assert data["changelog"] == ["fixed it"]
    assert "signing_cert_sha256" not in data
    assert release.main(argv[:6] + ["0.3.5"] + argv[7:]) == 1
    assert "error:" in capsys.readouterr().err


def test_notes_are_short_user_visible_lines_from_pr_titles(monkeypatch):
    calls = []

    def fake_gh(path, jq):
        calls.append(path)
        return compare_answer(
            [
                "fix/tv: stop the crash on resume (#5)",
                "docs/plan: more words (#4)",
                "feat/cuts: skip sponsor reads (#3)",
            ]
        )

    monkeypatch.setattr(release, "gh_api", fake_gh)
    text = release.release_notes("o/r", "0.3.1", "sha", ["0.3.0"], "ab" * 32)
    # the lines are grouped (New before Fixed) and each carries its pull request
    assert text.startswith(
        "- New: skip sponsor reads (cuts) (PR 3)\n- Fixed: stop the crash on resume (TV) (PR 5)\n\n"
    )
    assert "docs" not in text
    assert f"`{'ab' * 32}`" in text
    assert "compare/utubot-v0.3.0...utubot-v0.3.1" in text
    assert any("compare/utubot-v0.3.0...sha" in c for c in calls)


def test_notes_say_maintenance_only_without_visible_changes(monkeypatch):
    monkeypatch.setattr(
        release, "gh_api", lambda path, jq: compare_answer(["ci/release: pin (#1)"])
    )
    assert release.release_notes("o/r", "0.3.1", "sha", ["0.3.0"], None).startswith(
        "Maintenance only"
    )


def test_release_notes_use_the_full_message_not_only_the_subject(monkeypatch):
    monkeypatch.setattr(
        release,
        "gh_api",
        lambda path, jq: compare_answer(
            [
                "UTB-1325: Films: episode details for series (#444)\n"
                "\n"
                "Changelog: New: episode details for a series\n"
                "\n"
                "PR: http://192.168.1.211:3000/evrenesat/u-tubot/pulls/444\n"
            ]
        ),
    )
    text = release.release_notes("o/r", "0.3.1", "sha", ["0.3.0"], None)
    assert "- New: episode details for a series (PR 444, UTB-1325)" in text
    assert "Films: episode details for series" not in text


def test_commit_messages_ask_for_a_full_page_and_warn_when_the_answer_is_short(monkeypatch, capsys):
    calls = []

    def fake_gh(path, jq):
        calls.append(path)
        return compare_answer(["fix/tv: a (#1)"] * 250, total=300)

    monkeypatch.setattr(release, "gh_api", fake_gh)
    messages = release.commit_messages("o/r", "utubot-v0.3.0", "sha")
    assert len(messages) == 250
    assert "per_page=250" in calls[0]
    out = capsys.readouterr().out
    assert "::warning::" in out and "300" in out and "250" in out


def test_two_changelog_lines_use_the_first_and_warn(monkeypatch, capsys):
    monkeypatch.setattr(
        release,
        "gh_api",
        lambda path, jq: compare_answer(
            ["feat/a: one (#1)\n\nChangelog: New: the first\n\nChangelog: New: the second\n"]
        ),
    )
    text = release.release_notes("o/r", "0.3.1", "sha", ["0.3.0"], None)
    assert "- New: the first (PR 1)" in text
    assert "the second" not in text
    assert "::warning::" in capsys.readouterr().out


def test_a_fix_round_is_merged_into_the_line_of_its_pr(monkeypatch):
    monkeypatch.setattr(
        release,
        "gh_api",
        lambda path, jq: compare_answer(
            [
                "UTB-1267: Review fixes for PR 731 (UTB-1254) (#746)\n",
                "UTB-1254: Films: episode details (#731)\n"
                "\n"
                "Changelog: New: episode details for a series\n"
                "\n"
                "PR: http://192.168.1.211:3000/evrenesat/u-tubot/pulls/731\n",
            ]
        ),
    )
    text = release.release_notes("o/r", "0.3.1", "sha", ["0.3.0"], None)
    assert text.count("- New:") == 1
    assert "Review fixes" not in text
    assert "(PR 731, UTB-1254)" in text


def test_a_fix_round_of_a_pr_not_in_the_release_is_dropped(monkeypatch):
    monkeypatch.setattr(
        release,
        "gh_api",
        lambda path, jq: compare_answer(["UTB-1267: Review fixes for PR 731 (UTB-1254) (#746)\n"]),
    )
    text = release.release_notes("o/r", "0.3.1", "sha", ["0.3.0"], None)
    assert text.startswith("Maintenance only")
    assert "Review fixes" not in text


def test_a_fix_round_with_its_own_line_is_kept(monkeypatch):
    monkeypatch.setattr(
        release,
        "gh_api",
        lambda path, jq: compare_answer(
            [
                "UTB-1267: Review fixes for PR 731 (UTB-1254) (#746)\n"
                "\n"
                "Changelog: Fixed: the cut menu no longer jumps\n"
            ]
        ),
    )
    text = release.release_notes("o/r", "0.3.1", "sha", ["0.3.0"], None)
    assert "- Fixed: the cut menu no longer jumps (PR 746, UTB-1267)" in text


def test_the_pr_and_the_task_are_links_when_the_environment_gives_the_bases(monkeypatch):
    monkeypatch.setenv("UTUBOT_PR_URL_BASE", "https://forge.example/u-tubot/pulls")
    monkeypatch.setenv("UTUBOT_TASK_URL_BASE", "https://tasks.example/task")
    monkeypatch.setattr(
        release,
        "gh_api",
        lambda path, jq: compare_answer(
            [
                "UTB-1325: Films (#444)\n"
                "\n"
                "Changelog: New: films browse\n"
                "\n"
                "PR: http://192.168.1.211:3000/evrenesat/u-tubot/pulls/444\n"
            ]
        ),
    )
    text = release.release_notes("o/r", "0.3.1", "sha", ["0.3.0"], None)
    assert (
        "- New: films browse ([PR 444](https://forge.example/u-tubot/pulls/444), "
        "[UTB-1325](https://tasks.example/task/UTB-1325))" in text
    )


def test_notes_write_the_lines_file_beside_the_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(
        release,
        "gh_api",
        lambda path, jq: compare_answer(
            [
                "UTB-1325: Films (#444)\n"
                "\n"
                "Changelog: New: films browse\n"
                "\n"
                "PR: http://192.168.1.211:3000/evrenesat/u-tubot/pulls/444\n"
            ]
        ),
    )
    out = tmp_path / "notes.md"
    tags = tmp_path / "tags.txt"
    tags.write_text("0.3.0\n")
    argv = [
        "notes",
        "--repo",
        "o/r",
        "--version",
        "0.3.1",
        "--sha",
        "s",
        "--tags",
        str(tags),
        "--out",
        str(out),
    ]
    assert release.main(argv) == 0
    payload = json.loads(Path(f"{out}.lines.json").read_text())
    assert payload["lines"] == ["New: films browse"]
    assert payload["sources"] == [{"pr": 444, "task": "UTB-1325", "pr_url": None}]


def test_the_manifest_has_changelog_sources_parallel_to_changelog(tmp_path):
    make_apks(tmp_path / "rel", "0.3.4")
    notes = tmp_path / "notes.md"
    notes.write_text("- Fixed: the cut menu no longer jumps (PR 746, UTB-1267)\n")
    Path(f"{notes}.lines.json").write_text(
        json.dumps(
            {
                "lines": ["Fixed: the cut menu no longer jumps"],
                "sources": [
                    {
                        "pr": 746,
                        "task": "UTB-1267",
                        "pr_url": "https://forge.example/u-tubot/pulls/746",
                    }
                ],
            }
        )
    )
    assert release.main(manifest_argv(tmp_path, notes)) == 0
    data = json.loads((tmp_path / "rel" / "release.json").read_text())
    assert data["changelog"] == ["Fixed: the cut menu no longer jumps"]
    assert data["changelog_sources"] == [
        {"pr": 746, "task": "UTB-1267", "pr_url": "https://forge.example/u-tubot/pulls/746"}
    ]


def test_the_manifest_changelog_has_no_pr_suffix(tmp_path):
    make_apks(tmp_path / "rel", "0.3.4")
    notes = tmp_path / "notes.md"
    notes.write_text("- Fixed: the cut menu no longer jumps (PR 746, UTB-1267)\n")
    Path(f"{notes}.lines.json").write_text(
        json.dumps(
            {
                "lines": ["Fixed: the cut menu no longer jumps"],
                "sources": [{"pr": 746, "task": "UTB-1267", "pr_url": None}],
            }
        )
    )
    assert release.main(manifest_argv(tmp_path, notes)) == 0
    data = json.loads((tmp_path / "rel" / "release.json").read_text())
    assert data["changelog"] == ["Fixed: the cut menu no longer jumps"]
    assert "(PR" not in " ".join(data["changelog"])


def test_more_than_twenty_lines_are_cut_in_both_lists_with_a_warning(tmp_path, capsys):
    make_apks(tmp_path / "rel", "0.3.4")
    notes = tmp_path / "notes.md"
    notes.write_text("")
    Path(f"{notes}.lines.json").write_text(
        json.dumps(
            {
                "lines": [f"Fixed: line {n}" for n in range(25)],
                "sources": [{"pr": n, "task": None, "pr_url": None} for n in range(25)],
            }
        )
    )
    assert release.main(manifest_argv(tmp_path, notes)) == 0
    data = json.loads((tmp_path / "rel" / "release.json").read_text())
    assert data["changelog"] == [f"Fixed: line {n}" for n in range(20)]
    assert data["changelog_sources"] == [{"pr": n, "task": None, "pr_url": None} for n in range(20)]
    out = capsys.readouterr().out
    assert "::warning::" in out and "25" in out and "5 cut" in out


def test_a_missing_or_broken_lines_file_falls_back_to_the_notes_bullets(tmp_path, capsys):
    make_apks(tmp_path / "rel", "0.3.4")
    notes = tmp_path / "notes.md"
    notes.write_text("- fixed it\n\nSigning certificate SHA-256: `x`\n")
    argv = manifest_argv(tmp_path, notes)
    assert release.main(argv) == 0
    data = json.loads((tmp_path / "rel" / "release.json").read_text())
    assert data["changelog"] == ["fixed it"]
    assert "changelog_sources" not in data
    capsys.readouterr()
    Path(f"{notes}.lines.json").write_text("{not json")
    assert release.main(argv) == 0
    data = json.loads((tmp_path / "rel" / "release.json").read_text())
    assert data["changelog"] == ["fixed it"]
    assert "changelog_sources" not in data
    assert "::warning::" in capsys.readouterr().out


def test_rewrite_notes_dry_run_then_apply(monkeypatch, capsys):
    bodies = {
        "utubot-v0.3.0": "- first\n",
        "utubot-v0.3.1": "- docs/x: words (#1)\n- fix/tv: stop the crash (#2)\n\nSigning certificate SHA-256: `ab`\n",
    }

    def fake_gh(path, jq):
        if path.startswith("repos/o/r/releases?"):
            return "\n".join(bodies)
        return bodies[path.rsplit("/", 1)[1]]

    edits = []
    monkeypatch.setattr(release, "gh_api", fake_gh)
    monkeypatch.setattr(release.subprocess, "run", lambda argv, **kw: edits.append(argv))
    release.rewrite_notes("o/r", apply=False)
    assert edits == []
    release.rewrite_notes("o/r", apply=True)
    assert len(edits) == 1 and edits[0][3] == "utubot-v0.3.1"
    assert edits[0][-1] == "- Fixed: stop the crash (TV)\n\nSigning certificate SHA-256: `ab`\n"


def test_notes_never_fail_with_the_new_reader(tmp_path, monkeypatch, capsys):
    def broken(path, jq):
        raise subprocess.CalledProcessError(1, "gh")

    monkeypatch.setattr(release, "gh_api", broken)
    out = tmp_path / "notes.md"
    tags = tmp_path / "tags.txt"
    tags.write_text("0.3.0\n")
    argv = [
        "notes",
        "--repo",
        "o/r",
        "--version",
        "0.3.1",
        "--sha",
        "s",
        "--tags",
        str(tags),
        "--out",
        str(out),
    ]
    assert release.main(argv) == 0
    assert out.read_text().startswith("Maintenance only")
    # cmd_notes reads the reader that also gives the lines; when it fails the stub is written and no lines file
    monkeypatch.setattr(
        release,
        "release_notes_with_lines",
        lambda *a: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    other = tmp_path / "other.md"
    argv2 = argv[:10] + [str(other)]
    assert release.main(argv2) == 0
    assert other.read_text().startswith("Maintenance only")
    assert not Path(f"{other}.lines.json").exists()
    assert "fell back to a stub" in capsys.readouterr().out


# UTB-2441: the files of each commit decide whether it can give a release line.
def test_a_commit_that_changed_only_developer_files_gives_no_line_and_is_named_in_the_log(
    monkeypatch, capsys
):
    subjects = [
        "UTB-2374: One command builds a branch, runs the happy path on it, and puts it on the TV in minutes (#972)",
        "UTB-2259: The stream choice follows the link, so a weak link no longer gets the 4K file first (#954)",
    ]
    files = {
        "s972": ["DEVLOG-utubot.md", "docs/development.md", "scripts/utubot-preview"],
        "s954": ["common/src/main/java/A.java"],
    }

    def fake_gh(path, jq):
        if "/commits/" in path:
            return json.dumps(files[path.rsplit("/", 1)[1]])
        return json.dumps({"total": 2, "got": 2, "messages": subjects, "shas": ["s972", "s954"]})

    monkeypatch.setattr(release, "gh_api", fake_gh)
    text = release.release_notes("o/r", "0.3.239", "sha", ["0.3.238"], None)
    assert text.startswith(
        "- Fixed: The stream choice follows the link, so a weak link no longer gets the 4K file first (PR 954"
    )
    assert "One command builds" not in text
    out = capsys.readouterr().out
    assert "::notice::no release line for UTB-2374" in out and "only internal files changed" in out
    assert "::notice::no release line for UTB-2259" not in out


def test_a_release_with_only_developer_commits_says_maintenance_only(monkeypatch):
    def fake_gh(path, jq):
        if "/commits/" in path:
            return json.dumps(["scripts/utubot-preview"])
        return json.dumps(
            {
                "total": 1,
                "got": 1,
                "messages": ["UTB-2374: One command builds it (#972)"],
                "shas": ["s"],
            }
        )

    monkeypatch.setattr(release, "gh_api", fake_gh)
    assert release.release_notes("o/r", "0.3.239", "sha", ["0.3.238"], None).startswith(
        "Maintenance only"
    )


def test_an_unreadable_file_list_judges_the_commit_by_its_message_alone(monkeypatch):
    def fake_gh(path, jq):
        if "/commits/" in path:
            raise subprocess.CalledProcessError(1, "gh")
        return json.dumps(
            {
                "total": 1,
                "got": 1,
                "messages": ["UTB-5: The picker marks image tracks as not supported (#5)"],
                "shas": ["s"],
            }
        )

    monkeypatch.setattr(release, "gh_api", fake_gh)
    text = release.release_notes("o/r", "0.3.1", "sha", ["0.3.0"], None)
    assert "- Changed: The picker marks image tracks as not supported (PR 5" in text


# UTB-2480: one failed file fetch means the API is down; the remaining commits are not asked one by one.
def test_after_the_first_failed_file_fetch_the_remaining_commits_are_not_asked(monkeypatch):
    asked = []

    def fake_gh(path, jq):
        asked.append(path)
        if "/commits/" in path:
            raise subprocess.CalledProcessError(1, "gh")
        return json.dumps(
            {
                "total": 3,
                "got": 3,
                "messages": [
                    "UTB-5: The picker marks image tracks as not supported (#5)",
                    "UTB-6: Subtitles can be turned on (#6)",
                    "UTB-7: The cut menu keeps its place (#7)",
                ],
                "shas": ["s5", "s6", "s7"],
            }
        )

    monkeypatch.setattr(release, "gh_api", fake_gh)
    text = release.release_notes("o/r", "0.3.1", "sha", ["0.3.0"], None)
    assert sum("/commits/" in a for a in asked) == 1
    assert "- Changed: The picker marks image tracks as not supported (PR 5" in text
    assert "- Changed: Subtitles can be turned on (PR 6" in text
    assert "- Changed: The cut menu keeps its place (PR 7" in text


def test_the_file_fetch_stops_only_on_a_failure_and_the_later_commits_keep_their_lists(monkeypatch):
    asked = []

    def fake_gh(path, jq):
        asked.append(path)
        if "/commits/" in path:
            sha = path.rsplit("/", 1)[1]
            if sha == "s6":
                raise subprocess.CalledProcessError(1, "gh")
            return json.dumps(["scripts/utubot-preview"])
        return json.dumps(
            {
                "total": 3,
                "got": 3,
                "messages": [
                    "UTB-5: The picker marks image tracks as not supported (#5)",
                    "UTB-6: Subtitles can be turned on (#6)",
                    "UTB-7: The cut menu keeps its place (#7)",
                ],
                "shas": ["s5", "s6", "s7"],
            }
        )

    monkeypatch.setattr(release, "gh_api", fake_gh)
    text = release.release_notes("o/r", "0.3.1", "sha", ["0.3.0"], None)
    # s5's list is internal (scripts/): no line; s6 failed and s7 was never asked: both judged by their message
    assert "- Changed: Subtitles can be turned on (PR 6" in text
    assert "- Changed: The cut menu keeps its place (PR 7" in text
    assert "picker marks image tracks" not in text
    assert sum("/commits/" in a for a in asked) == 2
