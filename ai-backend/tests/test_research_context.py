"""Phone research context: the whole captions of the title sized to the answering alias's window, the other episodes of
the series, a stable prefix shared by every question on one title, and the spoiler zone after the position. Synthetic
captions only, no network."""

from __future__ import annotations

import json

from tests.test_research import GOOD, ask, finished, with_tv, world  # noqa: F401  (the `world` fixture)
from utubot.research import SPOILER_TYPE, spoiler_leaks
from utubot.research_context import (
    AFTER_HEAD,
    BEFORE_HEAD,
    BUDGET_NOTE,
    CUT_NOTE,
    NO_CAPTIONS_NOTE,
    CaptionLine,
    Episode,
    before_block,
    budget_chars,
    stable_context,
)

HOUR_S = 3600
LINE_S = 4.0
THREE_HOURS = [
    CaptionLine(i * LINE_S, f"Line {i} " + "words " * 12) for i in range(int(3 * HOUR_S / LINE_S))
]
TWIST = "The keeper is the father and he was never at the lighthouse."
SERIES_FILM = {
    "id": "imdb:tt9999",
    "name": "Blade Runner 2099",
    "imdb": "tt9999",
    "season": 1,
    "episode": 3,
    "stream_url": "https://films.example/br.mp4",
}
SERIES_STATE = {"screen": "film", "film": SERIES_FILM, "position_s": 60.0}


def _spoken_by_line(lines: list[CaptionLine]) -> str:
    return "\n".join(f"[{i}] {line.text}" for i, line in enumerate(lines))


def test_the_budget_is_the_window_share_minus_the_answer_reserve_in_characters():
    assert budget_chars(1_000_000, 0.6, 8000, 4) == (600_000 - 8000) * 4
    assert budget_chars(100_000, 0.3, 8000, 4) == (30_000 - 8000) * 4
    assert budget_chars(1000, 0.1, 8000, 4) == 0


def test_a_three_hour_transcript_fits_a_million_token_window():
    budget = budget_chars(1_000_000, 0.6, 8000, 4)
    text = stable_context(THREE_HOURS[:-1], [THREE_HOURS[-1]], [], budget, 0)
    assert "Line 0 " in text
    assert "Line 899 " in text
    assert "(the oldest captions" not in text
    assert len(text) <= budget


def test_a_small_window_keeps_the_newest_before_text_and_drops_the_oldest():
    budget = budget_chars(32_000, 0.6, 8000, 4)
    before = THREE_HOURS[:600]
    text = stable_context(before, [], [], budget, 0)
    assert len(text) <= budget
    assert "[00:00] Line 0 " not in text
    assert f"Line {len(before) - 1} " in text
    assert "(the oldest captions before the position are left out" in text
    kept = [line for line in before if f"] {line.text}" in text]
    assert kept and kept[0].start > before[0].start


def test_order_is_before_then_the_fenced_spoiler_zone_then_other_episodes():
    before = [CaptionLine(10, "before the position")]
    after = [CaptionLine(90, "a reveal later")]
    other = Episode("S01E02", "The second", [CaptionLine(5, "earlier episode line")])
    text = stable_context(before, after, [other], 100_000, 4)
    assert text.index(BEFORE_HEAD) < text.index(AFTER_HEAD) < text.index("S01E02")
    fenced = text[text.index(AFTER_HEAD) :]
    assert fenced.count("```") == 2
    assert "[01:30] a reveal later" in fenced
    assert "[00:10] before the position" in text[: text.index(AFTER_HEAD)]


def test_the_spoiler_zone_is_never_read_into_the_before_text():
    text = stable_context([CaptionLine(10, "x")], [CaptionLine(90, "reveal")], [], 100_000, 0)
    assert "reveal" not in text[: text.index(AFTER_HEAD)]


def test_other_episodes_come_previous_first_then_the_rest_nearest_first_and_are_capped():
    episodes = [
        Episode("S01E02", "Previous", [CaptionLine(0, "prev")]),
        Episode("S01E01", "Older", [CaptionLine(0, "older")]),
        Episode("S01E04", "Next", [CaptionLine(0, "next")]),
    ]
    text = stable_context([], [], episodes, 100_000, 2)
    assert text.index("S01E02") < text.index("S01E01")
    assert "S01E04" not in text
    assert "Other episode of this series, S01E02 Previous" in text


async def test_a_question_on_a_series_episode_gets_its_captions_and_the_other_episodes(
    env,
    world,  # noqa: F811
):
    svc = env.svc
    svc.transcripts.store_client_captions(
        SERIES_FILM["id"],
        "Whigham: Where were you last night?",
        "en",
        "manual",
        segments=[(10.0, 12.0, "Whigham: Where were you last night?"), (70.0, 72.0, TWIST)],
    )
    await with_tv(env, SERIES_STATE)
    ask_task = await ask(env, "Who is the keeper?")
    await finished(env, ask_task["id"])
    prompt = world.messages_of["write"][1]["content"]
    assert BEFORE_HEAD in prompt
    assert "Whigham: Where were you last night?" in prompt
    assert AFTER_HEAD in prompt
    assert prompt.index(BEFORE_HEAD) < prompt.index("Question: Who is the keeper?")


async def test_the_stable_prefix_is_identical_across_two_questions_on_one_title(
    env,
    world,  # noqa: F811
):
    svc = env.svc
    svc.transcripts.store_client_captions(
        SERIES_FILM["id"],
        "Whigham: Where were you last night? Nowhere I want to go back to.",
        "en",
        "manual",
        segments=[(10.0, 12.0, "Whigham: Where were you last night?"), (70.0, 72.0, TWIST)],
    )
    await with_tv(env, {**SERIES_STATE, "position_s": 65.0})
    first = await finished(env, (await ask(env, "Who is the keeper?"))["id"])
    first_prompt = world.messages_of["write"][1]["content"]
    await with_tv(env, {**SERIES_STATE, "position_s": 75.0})
    second = await finished(env, (await ask(env, "Where is the lighthouse?"))["id"])
    second_prompt = world.messages_of["write"][1]["content"]
    assert first["status"] == second["status"] == "done"
    stable_one = first_prompt[: first_prompt.index("Question: ")]
    stable_two = second_prompt[: second_prompt.index("Question: ")]
    assert stable_one == stable_two
    assert "Question: Who is the keeper?" in first_prompt
    assert "Question: Where is the lighthouse?" in second_prompt


def test_a_twist_only_after_the_position_stays_in_the_spoiler_block_only():
    spoiler = {"type": SPOILER_TYPE, "warning": "Spoiler about the ending", "markdown": TWIST}
    answer = {
        "spoken": "The keeper is the lighthouse operator.",
        "blocks": [{"type": "text", "markdown": "He runs the light [1]."}, spoiler],
    }
    assert spoiler_leaks(answer, {"markdown": "The lighthouse story."}) == []
    leaked = {
        "spoken": "Spoiler: the keeper is the father and he was never at the lighthouse.",
        "blocks": [{"type": "text", "markdown": "He runs the light."}, spoiler],
    }
    assert spoiler_leaks(leaked, None)


def test_the_spoiler_zone_names_the_rule_in_the_writer_prompt_and_the_after_text_is_fenced():
    text = stable_context([], [CaptionLine(90, TWIST)], [], 100_000, 0)
    assert "never state or hint at anything from here" in text
    assert "hidden spoiler block" in text
    assert text.count("```") == 2
    assert TWIST in text[text.index("```") :]


async def test_a_twist_after_the_position_reaches_the_writer_only_inside_the_spoiler_fence(
    env,
    world,  # noqa: F811
):
    env.svc.transcripts.store_client_captions(
        SERIES_FILM["id"],
        "Whigham: Where were you last night? " + TWIST,
        "en",
        "manual",
        segments=[(10.0, 12.0, "Whigham: Where were you last night?"), (70.0, 72.0, TWIST)],
    )
    await with_tv(env, {**SERIES_STATE, "position_s": 65.0})
    view = await finished(env, (await ask(env, "How does the keeper's story end?"))["id"])
    assert view["status"] == "done"
    prompt = world.messages_of["write"][1]["content"]
    fenced = prompt[prompt.index(AFTER_HEAD) : prompt.index("Question: ")]
    assert TWIST in fenced
    before_zone = prompt[: prompt.index(AFTER_HEAD)]
    assert TWIST not in before_zone
    assert prompt.count(TWIST) == 1


def test_the_spoiler_zone_never_pushes_the_context_past_the_budget():
    after = [CaptionLine(90 + i, "reveal " * 20) for i in range(400)]
    for budget in (500, 2000, 9000):
        text = stable_context([], after, [], budget, 0)
        assert len(text) <= budget


def test_a_budget_too_small_for_any_line_says_so_and_is_not_the_no_captions_note():
    text = stable_context([CaptionLine(10, "x" * 200)], [], [], 60, 0)
    assert text == ""
    assert BUDGET_NOTE != NO_CAPTIONS_NOTE


def test_the_cut_note_is_printed_when_lines_are_left_out_and_the_budget_holds_it():
    lines = [CaptionLine(i, f"line {i}") for i in range(50)]
    budget = len(BEFORE_HEAD) + 1 + len(CUT_NOTE) + 1 + 6 * 16
    text = before_block(lines, budget)
    assert len(text) <= budget
    assert CUT_NOTE in text
    assert "[00:49] line 49" in text


def test_no_cut_note_when_every_line_fits():
    lines = [CaptionLine(i, f"line {i}") for i in range(3)]
    assert CUT_NOTE not in before_block(lines, 10_000)


def test_a_quick_answer_gets_a_smaller_stable_block_than_an_accurate_one_on_the_same_title():
    lines = [CaptionLine(i * LINE_S, f"Line {i} " + "words " * 12) for i in range(3000)]
    quick = budget_chars(100_000, 0.3, 8000, 4)
    accurate = budget_chars(100_000, 0.6, 8000, 4)
    small = stable_context(lines, [], [], quick, 0)
    large = stable_context(lines, [], [], accurate, 0)
    assert len(small) <= quick < accurate
    assert len(small) < len(large)


async def test_quick_and_accurate_answers_use_their_own_share_of_the_window(
    env,
    world,  # noqa: F811
):
    env.svc.transcripts.store_client_captions(
        SERIES_FILM["id"],
        "Whigham: Where were you last night?",
        "en",
        "manual",
        segments=[(i * LINE_S, i * LINE_S + 2, f"Line {i} " + "words " * 12) for i in range(3000)],
    )
    env.svc.research.cfg.research.context_window_default = 100_000
    await with_tv(env, SERIES_STATE)
    await finished(env, (await ask(env, "quick: who is the keeper?"))["id"])
    quick = world.messages_of["write"][1]["content"]
    await finished(env, (await ask(env, "Who is the keeper, in depth?"))["id"])
    accurate = world.messages_of["write"][1]["content"]
    quick_stable = quick[: quick.index("Question: ")]
    accurate_stable = accurate[: accurate.index("Question: ")]
    assert quick_stable != accurate_stable
    assert len(quick_stable) < len(accurate_stable)


async def test_a_title_missing_from_the_cache_is_fetched_before_the_note_is_used(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    fetched = []

    async def fake_get(video_id, priority=0, recheck=False, want_words=False):
        fetched.append(video_id)
        raise env.svc.transcripts.__class__.__mro__[0] and __import__(
            "utubot.transcripts", fromlist=["NoCaptions"]
        ).NoCaptions(video_id)

    monkeypatch.setattr(env.svc.transcripts, "get", fake_get)
    await with_tv(env, {"screen": "player", "video_id": "abcdefghijk", "position_s": 5.0})
    await finished(env, (await ask(env, "Who is in this?"))["id"])
    assert fetched == ["abcdefghijk"]
    assert NO_CAPTIONS_NOTE in world.messages_of["write"][1]["content"]


async def test_a_twist_in_a_reply_is_refused_when_the_writer_puts_it_in_normal_text(
    env,
    world,  # noqa: F811
):
    env.svc.transcripts.store_client_captions(
        SERIES_FILM["id"],
        "Whigham: Where were you last night? " + TWIST,
        "en",
        "manual",
        segments=[(10.0, 12.0, "Whigham: Where were you last night?"), (70.0, 72.0, TWIST)],
    )
    leaking = {
        **GOOD,
        "spoken": TWIST,
        "blocks": [
            {"type": "text", "markdown": TWIST},
            {"type": SPOILER_TYPE, "warning": "Spoiler about the ending", "markdown": TWIST},
        ],
    }
    world.replies = [json.dumps(leaking), json.dumps(GOOD)]
    await with_tv(env, {**SERIES_STATE, "position_s": 65.0})
    view = await finished(env, (await ask(env, "How does the keeper's story end?"))["id"])
    assert view["status"] == "done"
    assert TWIST not in json.dumps(view["answer"]["spoken"])
    assert all(b.get("markdown") != TWIST for b in view["answer"]["blocks"] if b["type"] == "text")


def test_the_cap_keeps_the_nearest_episode_after_the_position_not_the_furthest():
    episodes = [
        Episode("S01E04", "Next", [CaptionLine(0, "next")]),
        Episode("S02E10", "Far", [CaptionLine(0, "far")]),
    ]
    text = stable_context([], [], episodes, 100_000, 1)
    assert "S01E04" in text and "S02E10" not in text
