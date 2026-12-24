from __future__ import annotations

import pytest

from utubot import releasenotes as rn

TITLES = [
    ("feat/cuts: add skip to the next scene (#4)", "New: add skip to the next scene (cuts)"),
    (
        "fix/tv: stop the crash when opening settings (#11)",
        "Fixed: stop the crash when opening settings (TV)",
    ),
    (
        "fix/web: summaries no longer vanish on reload (#12)",
        "Fixed: summaries no longer vanish on reload (web UI)",
    ),
    ("feat/captions: speaker labels (#13)", "New: speaker labels (captions)"),
    (
        "feat/summaries: show the summary in the TV panel (#14)",
        "New: show the summary in the TV panel (summaries)",
    ),
    ("Plain subject here (#2)", "Changed: Plain subject here"),
]
INTERNAL = [
    "docs/parity: name parity matrix rows by stable id (#194)",
    "test/cuts: more cases (#1)",
    "ci/release: pin the actions (#2)",
    "refactor/cuts: split the service (#3)",
    "chore/deps: bump httpx (#5)",
    "docs: plan for the next step (#6)",
    "feat/app: devlog entry for checkpoint 3 (#7)",
    "style/format: ruff format (#8)",
    "fix/contract: wording of the contract text (#9)",
]


@pytest.mark.parametrize(("title", "line"), TITLES)
def test_title_becomes_one_short_line(title, line):
    assert rn.to_line(title) == line


@pytest.mark.parametrize("title", INTERNAL)
def test_internal_changes_are_skipped(title):
    assert rn.to_line(title) is None


def test_changes_only_under_internal_paths_are_skipped():
    assert rn.to_line("fix/cuts: tidy", ["docs/a.md", "ai/b.md"]) is None
    assert rn.to_line("fix/cuts: tidy", ["docs/a.md", "ai-backend/src/utubot/cuts.py"])


def test_long_titles_are_clipped():
    line = rn.to_line("feat/captions: " + "very long words " * 20)
    assert len(line) <= rn.MAX_LINE_CHARS and line.endswith("...") or line.endswith(")")
    assert len(line) <= rn.MAX_LINE_CHARS


def test_at_most_six_lines_then_a_count():
    lines = rn.summarize([f"fix/tv: problem number {n}" for n in range(10)])
    assert len(lines) == 7 and lines[-1] == "+ 4 smaller fixes"
    assert rn.summarize([f"fix/tv: problem number {n}" for n in range(7)])[-1] == "+ 1 smaller fix"
    assert all(len(line) <= rn.MAX_LINE_CHARS for line in lines)


def test_duplicates_collapse_and_empty_stays_empty():
    assert rn.summarize(["fix/tv: same (#1)", "fix/tv: same (#2)"]) == ["Fixed: same (TV)"]
    assert rn.summarize(INTERNAL) == []


def test_normalize_is_idempotent_and_shortens_prose():
    wall = (
        "Retry really tries again: besides asking the backend again, it now makes the backend forget a failure. "
        * 3
    )
    once = rn.normalize([f"- {wall}", "feat/cuts: skip (#3)", "docs/x: y"])
    assert once == ["Changed: Retry really tries again", "New: skip (cuts)"]
    assert rn.normalize(once) == once
    capped = rn.summarize([f"fix/tv: problem number {n}" for n in range(10)])
    assert rn.normalize(capped) == capped


def test_a_plain_line_is_one_entry():
    body = (
        "Some words.\n\nChangelog: Fixed: The TV no longer loses the film position after a pause.\n"
    )
    assert rn.parse_changelog_line(body) == rn.Line(
        "Fixed", "The TV no longer loses the film position after a pause"
    )
    assert (
        rn.parse_changelog_line("changelog: changed: the settings screen opens faster").group
        == "Changed"
    )
    assert rn.parse_changelog_line("no line at all") is None
    assert rn.parse_changelog_line(None) is None


def test_none_stands_for_the_none_line():
    assert rn.parse_changelog_lines("- Changelog: none") == [None]
    assert rn.parse_changelog_line("Changelog: NONE") is None
    assert rn.plain_line(None) == ""


def test_a_line_without_a_group_is_not_an_entry():
    assert rn.parse_changelog_lines("Changelog: the settings open faster") == []
    assert rn.parse_changelog_line("Changelog:") is None


def test_the_sentence_is_plain():
    assert (
        rn.parse_changelog_line("Changelog: New:  the  films   shelf  \n").text == "the films shelf"
    )
    assert rn.parse_changelog_line("Changelog: Fixed: done.").text == "done"


def test_plain_line_renders_the_group_and_the_text():
    assert rn.plain_line(rn.Line("New", "films browse in rows")) == "New: films browse in rows"
    assert rn.plain_line(
        rn.parse_changelog_line("Changelog: Fixed: the cut menu keeps its place")
    ) == ("Fixed: the cut menu keeps its place")


def test_two_lines_are_two_entries():
    assert rn.parse_changelog_lines("Changelog: none\nChangelog: New: a second one\n") == [
        None,
        rn.Line("New", "a second one"),
    ]


def test_the_pr_and_the_task_key_are_read_from_the_squash_body():
    body = (
        "UTB-1325: Films: episode details for series (#444)\n"
        "\n"
        "Changelog: New: episode details for a series\n"
        "\n"
        "PR: http://192.168.1.211:3000/evrenesat/u-tubot/pulls/444\n"
    )
    line = rn.parse_changelog_line(body)
    assert line.pr == 444
    assert line.task == "UTB-1325"


def test_a_commit_with_a_changelog_line_gives_that_line():
    message = (
        "UTB-1325: Films: episode details for series (#444)\n"
        "\n"
        "Changelog: New: episode details for a series\n"
        "\n"
        "PR: http://192.168.1.211:3000/evrenesat/u-tubot/pulls/444\n"
    )
    assert rn.resolve(message) == rn.Line("New", "episode details for a series", 444, "UTB-1325")


def test_changelog_none_leaves_the_commit_out():
    assert rn.resolve("fix/tv: stop the crash (#5)\n\nChangelog: none\n") is None


def test_a_commit_without_the_line_falls_back_to_the_title_rule():
    assert rn.resolve("fix/tv: stop the crash on resume (#5)\n") == rn.Line(
        "Fixed", "stop the crash on resume (TV)", 5, None
    )
    assert rn.resolve("docs/plan: more words (#4)\n") is None


def test_an_over_long_line_is_used_as_written():
    sentence = (
        "the films shelf now opens faster " * 6
    ).strip()  # over CHANGELOG_LINE_MAX; the checker is UTB-1325-1's job
    assert len(sentence) > rn.CHANGELOG_LINE_MAX
    line = rn.resolve(f"feat/films: y (#1)\n\nChangelog: New: {sentence}\n")
    assert line is not None and line.text == sentence


def test_a_review_fixes_subject_is_a_fix_round():
    assert rn.fix_round("Review fixes for PR 650 (UTB-1129)") == 650
    assert rn.fix_round("UTB-1267: Review fixes for PR 731 (UTB-1254) (#746)") == 731


def test_a_fix_review_subject_is_a_fix_round():
    assert rn.fix_round("Fix review of PR 731") == 731
    assert rn.fix_round("fix/tv: stop the crash (#5)") is None


def test_a_fix_round_without_its_own_line_gives_no_line():
    assert rn.resolve("UTB-1267: Review fixes for PR 731 (UTB-1254) (#746)\n") is None


def test_a_fix_round_with_its_own_line_is_kept():
    message = (
        "UTB-1267: Review fixes for PR 731 (UTB-1254) (#746)\n"
        "\n"
        "Changelog: Fixed: the cut menu no longer jumps\n"
    )
    assert rn.resolve(message) == rn.Line("Fixed", "the cut menu no longer jumps", 746, "UTB-1267")


def test_the_task_key_is_read_from_subject_or_body():
    assert rn.resolve("UTB-1325: Films (#444)\n\nChangelog: New: films browse\n").task == "UTB-1325"
    assert (
        rn.resolve("feat/films: browse (#445)\n\nChangelog: New: films browse\n\nUTB-1325\n").task
        == "UTB-1325"
    )


def test_the_pr_number_comes_from_the_pr_line_or_the_suffix():
    message = (
        "feat/films: browse (#445)\n"
        "\n"
        "Changelog: New: films browse\n"
        "\n"
        "PR: https://forge.example/u-tubot/pulls/445\n"
    )
    assert rn.resolve(message).pr == 445
    assert rn.resolve("feat/films: browse\n\nChangelog: New: films browse\n").pr is None


def test_from_title_wraps_the_title_rule():
    assert rn.from_title("fix/tv: stop the crash on resume (#5)") == rn.Line(
        "Fixed", "stop the crash on resume (TV)", 5, None
    )
    assert rn.from_title("docs/plan: more words (#4)") is None


def test_grouped_puts_new_fixed_changed_in_order():
    lines = [rn.Line("Fixed", "b"), rn.Line("New", "a"), rn.Line("Changed", "c")]
    assert [line.text for line in rn.grouped(lines)] == ["a", "b", "c"]


def test_grouped_keeps_commit_order_and_drops_duplicate_texts():
    lines = [rn.Line("Fixed", "b"), rn.Line("Fixed", "a"), rn.Line("Fixed", "b")]
    assert [line.text for line in rn.grouped(lines)] == ["b", "a"]


def test_as_changes_carries_the_source_keys_when_sources_are_given():
    lines = ["New: one", "Fixed: two"]
    sources = [
        {
            "pr": 7,
            "task": "UTB-1261",
            "pr_url": "https://forge.example.com/o/r/pulls/7",
            "extra": "x",
        },
        {"pr": None, "task": None, "pr_url": None},
    ]
    assert rn.as_changes(lines, sources) == [
        {
            "group": "features",
            "text": "New: one",
            "pr": 7,
            "task": "UTB-1261",
            "pr_url": "https://forge.example.com/o/r/pulls/7",
        },
        {"group": "fixes", "text": "Fixed: two", "pr": None, "task": None, "pr_url": None},
    ]
    # A source with only a pr number still marks the row: the two keys ride along as null, so rebuild tells a
    # sourced row from an unsourced one without a task and without a pr_url.
    assert rn.as_changes(lines, [{"pr": 1}, {"pr": 2}]) == [
        {"group": "features", "text": "New: one", "pr": 1, "task": None, "pr_url": None},
        {"group": "fixes", "text": "Fixed: two", "pr": 2, "task": None, "pr_url": None},
    ]
    assert rn.as_changes(lines, [None]) == [
        {"group": "features", "text": "New: one", "pr": None, "task": None, "pr_url": None},
        {"group": "fixes", "text": "Fixed: two", "pr": None, "task": None, "pr_url": None},
    ]
    assert rn.as_changes(lines) == [
        {"group": "features", "text": "New: one", "pr": None},
        {"group": "fixes", "text": "Fixed: two", "pr": None},
    ]


def test_sourced_line_max_is_the_changelog_line_cap():
    assert rn.SOURCED_LINE_MAX == rn.CHANGELOG_LINE_MAX == 140
