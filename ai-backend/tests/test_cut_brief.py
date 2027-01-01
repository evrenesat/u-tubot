"""Tests for the custom-cut brief module: what to keep, what to leave out, how long."""

from __future__ import annotations

import pytest

from utubot.cut_brief import (
    BRIEF_SYSTEM,
    CHECK_LINE_CHARS,
    CHECK_MAX_LINES,
    CHECK_SYSTEM,
    CutBrief,
    brief_instruction,
    brief_messages,
    check_messages,
    parse_brief,
    parse_check,
)


def test_limits_and_frozen_brief():
    assert CutBrief.__dataclass_params__.frozen is True
    brief = CutBrief(
        reading="Keep the race.",
        keep=("the race",),
        drop=("the ads",),
        target_s=None,
        needs_picture=False,
    )
    assert brief.reading == "Keep the race."
    assert brief.keep == ("the race",)
    assert brief.drop == ("the ads",)
    assert brief.target_s is None
    assert brief.needs_picture is False


def test_system_prompts_and_forbidden_phrase():
    assert BRIEF_SYSTEM.startswith("You read a viewer's request for a custom cut")
    assert CHECK_SYSTEM.startswith("You check a finished cut against")
    assert "director's cut" not in BRIEF_SYSTEM.lower()
    assert "director's cut" not in CHECK_SYSTEM.lower()


def test_brief_messages_shape_and_rules():
    messages = brief_messages(
        "Laat de race zien en sla de reclame over",
        {"title": "Grand Prix", "channel": "Race Channel"},
        [(0.0, "Intro"), (120.5, "Race")],
        1800,
    )
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[0]["content"] == BRIEF_SYSTEM
    assert messages[1]["role"] == "user"
    text = messages[1]["content"]
    assert "Laat de race zien en sla de reclame over" in text
    assert "Grand Prix" in text
    assert "Race Channel" in text
    assert "Intro" in text
    assert "Race" in text
    assert "1800" in text
    assert '"reading"' in text and '"keep"' in text and '"drop"' in text
    assert '"target_s"' in text and '"needs_picture"' in text
    assert "order" in text.lower()
    assert "null" in text.lower()
    assert "invent" in text.lower()


def test_parse_brief_valid_and_trimmed_clamped():
    data = {
        "reading": "  Keep the race.  ",
        "keep": ["  the race ", "", " "],
        "drop": ["the ads"],
        "target_s": 600,
        "needs_picture": True,
    }
    brief = parse_brief(data)
    assert brief.reading == "Keep the race."
    assert brief.keep == ("the race",)
    assert brief.drop == ("the ads",)
    assert brief.target_s == 600
    assert brief.needs_picture is True


def test_parse_brief_clamps_limits():
    data = {
        "reading": "x" * 400,
        "keep": [f"keep {i} " + "y" * 200 for i in range(10)],
        "drop": [f"drop {i} " + "z" * 200 for i in range(10)],
        "target_s": None,
        "needs_picture": False,
    }
    brief = parse_brief(data)
    assert len(brief.reading) == 240
    assert len(brief.keep) == 6
    assert len(brief.drop) == 6
    assert all(len(item) == 160 for item in brief.keep)
    assert all(len(item) == 160 for item in brief.drop)


def test_parse_brief_length_only_is_valid():
    brief = parse_brief(
        {
            "reading": "Make it ten minutes.",
            "keep": [],
            "drop": [],
            "target_s": 600,
            "needs_picture": False,
        }
    )
    assert brief.target_s == 600
    assert brief.keep == ()
    assert brief.drop == ()


@pytest.mark.parametrize(
    "data",
    [
        [],
        "text",
        {"reading": "  ", "keep": ["a"], "drop": [], "target_s": None},
        {"reading": "Keep it", "keep": [], "drop": [], "target_s": None},
    ],
)
def test_parse_brief_rejects_bad_data(data):
    with pytest.raises(ValueError) as exc:
        parse_brief(data)
    assert str(exc.value)


@pytest.mark.parametrize("target", [0, -10, "600", True, None, float("nan")])
def test_parse_brief_bad_target_becomes_none(target):
    brief = parse_brief(
        {
            "reading": "Keep it",
            "keep": ["race"],
            "drop": [],
            "target_s": target,
            "needs_picture": False,
        }
    )
    assert brief.target_s is None


def test_brief_instruction_words_first_and_no_length_line():
    brief = parse_brief(
        {
            "reading": "Keep the race and skip the ads.",
            "keep": ["the race", "the finish"],
            "drop": ["the ads"],
            "target_s": 600,
            "needs_picture": False,
        }
    )
    text = brief_instruction("Laat de race zien", brief)
    assert text.startswith("Laat de race zien")
    assert text.index("Understood as:") > text.index("Laat de race zien")
    assert "Keep: the race, the finish" in text
    assert "Leave out: the ads" in text
    assert "600" not in text
    assert "length" not in text.lower()


def test_brief_instruction_omits_empty_lists():
    brief = CutBrief(
        reading="Make it ten minutes.",
        keep=(),
        drop=(),
        target_s=600,
        needs_picture=False,
    )
    text = brief_instruction("make it ten minutes", brief)
    assert text.startswith("make it ten minutes")
    assert "Understood as: Make it ten minutes." in text
    assert "Keep:" not in text
    assert "Leave out:" not in text


def test_check_messages_clips_lines_and_lists_evenly():
    assert CHECK_LINE_CHARS == 160
    assert CHECK_MAX_LINES == 400
    brief = CutBrief(
        reading="Keep the race.",
        keep=("the race",),
        drop=("the ads",),
        target_s=None,
        needs_picture=False,
    )
    kept = [f"line {i} " + "k" * 200 for i in range(1000)]
    dropped = [f"drop {i} " + "d" * 200 for i in range(1000)]
    messages = check_messages("keep the race", brief, kept, dropped)
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[0]["content"] == CHECK_SYSTEM
    user = messages[1]["content"]
    assert "keep the race" in user
    assert "Keep the race." in user
    kept_lines = [line for line in user.splitlines() if line.startswith("line ")]
    drop_lines = [line for line in user.splitlines() if line.startswith("drop ")]
    assert len(kept_lines) == 400
    assert len(drop_lines) == 400
    assert all(len(line) <= 160 for line in kept_lines + drop_lines)
    assert kept_lines[0].startswith("line 0 ")
    assert kept_lines[-1].startswith("line 999 ")


def test_parse_check_ok_and_problem_and_malformed():
    assert parse_check({"ok": True, "problem": ""}) is None
    assert parse_check({"ok": False, "problem": "The race is missing."}) == "The race is missing."
    assert len(parse_check({"ok": False, "problem": "p" * 400})) == 300
    for bad in [
        None,
        [],
        "text",
        {"ok": "yes", "problem": ""},
        {"ok": False},
        {"ok": False, "problem": 12},
    ]:
        assert parse_check(bad) is None
