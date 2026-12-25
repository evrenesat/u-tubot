"""Phone research context: the whole captions of the title sized to the answering alias's window, the other episodes of
the series, a stable prefix shared by every question on one title, and the spoiler zone after the position. Synthetic
captions only, no network."""

from __future__ import annotations

import json
import logging
import random
import time

from tests.test_research import GOOD, PAGE_URL, ask, finished, with_tv, world  # noqa: F401
from tests.test_screens import PLAYER
from utubot.research import (
    HIDDEN_NGRAM,
    SERIES_ROWS_SQL,
    SPOILER_NGRAM,
    redact_spoiler_leaks,
    spoiler_leaks,
)
from utubot.research_context import (
    AFTER_HEAD,
    BEFORE_HEAD,
    BUDGET_NOTE,
    CUT_NOTE,
    LATER_HEAD,
    NO_CAPTIONS_NOTE,
    OTHER_HEAD,
    CaptionLine,
    Episode,
    before_block,
    budget_chars,
    hidden_runs,
    stable_captions,
)
from utubot.transcripts import NoCaptions

HOUR_S = 3600
LINE_S = 4.0
THREE_HOURS = [
    CaptionLine(i * LINE_S, f"Line {i} " + "words " * 12) for i in range(int(3 * HOUR_S / LINE_S))
]
TWIST = "The keeper is the father and he was never at the lighthouse."


def test_the_budget_is_the_window_share_minus_the_answer_reserve_in_characters():
    assert budget_chars(1_000_000, 0.6, 8000, 4) == (600_000 - 8000) * 4
    assert budget_chars(100_000, 0.3, 8000, 4) == (30_000 - 8000) * 4
    assert budget_chars(1000, 0.1, 8000, 4) == 0


def test_a_three_hour_transcript_fits_a_million_token_window():
    budget = budget_chars(1_000_000, 0.6, 8000, 4)
    text = stable_captions(THREE_HOURS[:-1], [THREE_HOURS[-1]], [], budget, 0).text
    assert "Line 0 " in text
    assert "Line 899 " in text
    assert "(the oldest captions" not in text
    assert len(text) <= budget


def test_a_small_window_keeps_the_newest_before_text_and_drops_the_oldest():
    budget = budget_chars(32_000, 0.6, 8000, 4)
    before = THREE_HOURS[:600]
    text = stable_captions(before, [], [], budget, 0).text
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
    text = stable_captions(before, after, [other], 100_000, 4).text
    assert text.index(BEFORE_HEAD) < text.index(AFTER_HEAD) < text.index("S01E02")
    fenced = text[text.index(AFTER_HEAD) :]
    assert fenced.count("```") == 2
    assert "[01:30] a reveal later" in fenced
    assert "[00:10] before the position" in text[: text.index(AFTER_HEAD)]


def test_the_spoiler_zone_is_never_read_into_the_before_text():
    text = stable_captions([CaptionLine(10, "x")], [CaptionLine(90, "reveal")], [], 100_000, 0).text
    assert "reveal" not in text[: text.index(AFTER_HEAD)]


def test_other_episodes_come_previous_first_then_the_rest_nearest_first_and_are_capped():
    episodes = [
        Episode("S01E02", "Previous", [CaptionLine(0, "prev")]),
        Episode("S01E01", "Older", [CaptionLine(0, "older")]),
        Episode("S01E04", "Next", [CaptionLine(0, "next")]),
    ]
    text = stable_captions([], [], episodes, 100_000, 2).text
    assert text.index("S01E02") < text.index("S01E01")
    assert "S01E04" not in text
    assert "Other episode of this series, S01E02 Previous" in text


def test_the_spoiler_zone_names_the_rule_in_the_writer_prompt_and_the_after_text_is_fenced():
    text = stable_captions([], [CaptionLine(90, TWIST)], [], 100_000, 0).text
    assert "never state or hint at anything from here" in text
    assert "hidden spoiler block" in text
    assert text.count("```") == 2
    assert TWIST in text[text.index("```") :]


def test_the_spoiler_zone_never_pushes_the_context_past_the_budget():
    after = [CaptionLine(90 + i, "reveal " * 20) for i in range(400)]
    for budget in (500, 2000, 9000):
        text = stable_captions([], after, [], budget, 0).text
        assert len(text) <= budget


def test_a_budget_too_small_for_any_line_says_so_and_is_not_the_no_captions_note():
    text = stable_captions([CaptionLine(10, "x" * 200)], [], [], 60, 0).text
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
    small = stable_captions(lines, [], [], quick, 0).text
    large = stable_captions(lines, [], [], accurate, 0).text
    assert len(small) <= quick < accurate
    assert len(small) < len(large)


def test_the_cap_keeps_the_nearest_episode_after_the_position_not_the_furthest():
    episodes = [
        Episode("S01E04", "Next", [CaptionLine(0, "next")]),
        Episode("S02E10", "Far", [CaptionLine(0, "far")]),
    ]
    text = stable_captions([], [], episodes, 100_000, 1).text
    assert "S01E04" in text and "S02E10" not in text


def test_nothing_in_gives_the_empty_string():
    text = stable_captions([], [], [], 100_000, 4).text
    assert text == ""


def test_max_other_zero_adds_no_episode():
    episodes = [Episode("S01E02", "The second", [CaptionLine(5, "earlier episode line")])]
    text = stable_captions([], [], episodes, 100_000, 0).text
    assert "S01E02" not in text


def test_an_episode_without_lines_adds_no_heading():
    episodes = [Episode("S01E02", "The second", [])]
    text = stable_captions([], [], episodes, 100_000, 4).text
    assert text == ""


def test_a_later_episode_is_written_inside_a_spoiler_fence():
    later = Episode("S01E04", "The next", [CaptionLine(5, "a later line")], later=True)
    text = stable_captions([], [], [later], 100_000, 4).text
    assert LATER_HEAD.format(code="S01E04", title="The next") in text
    assert "never state or hint at anything from here" in text
    assert "hidden spoiler block" in text
    assert text.count("```") == 2
    assert text.index("```") < text.index("a later line") < text.rindex("```")
    assert OTHER_HEAD not in text


def test_an_earlier_episode_is_written_without_a_fence():
    earlier = Episode("S01E02", "The previous", [CaptionLine(5, "an earlier line")])
    text = stable_captions([], [], [earlier], 100_000, 4).text
    assert OTHER_HEAD.format(code="S01E02", title="The previous") in text
    assert "```" not in text
    assert LATER_HEAD not in text


def test_a_later_episode_block_never_pushes_the_context_past_the_budget():
    later = Episode(
        "S01E04", "The next", [CaptionLine(5 + i, "x" * 40) for i in range(20)], later=True
    )
    for budget in (400, 900, 5000):
        text = stable_captions([], [], [later], budget, 4).text
        assert len(text) <= budget
        assert text.count("```") == 2


# ---- the writer reads the whole captions of the title that is playing (UTB-1097-2) ------------

FILM_ID = "imdb:tt9999"
# a question about the screen without a picture word, so quick mode stays free of the vision call
ABOUT_SCREEN = "What happens in this episode?"


def _film(position_s=65.0):
    return {
        "screen": "film",
        "film": {
            "id": FILM_ID,
            "name": "Blade Runner 2099",
            "stream_url": "https://films.example/br.mp4",
            "season": 1,
            "episode": 3,
        },
        "position_s": position_s,
    }


def _stable_prefix(prompt: str) -> str:
    return prompt[: prompt.index("Question: ")]


async def test_a_question_on_a_film_gets_its_whole_captions_before_the_question(env, world):  # noqa: F811
    env.svc.transcripts.store_client_captions(
        FILM_ID,
        "Where were they actually trying to go?",
        "en",
        "manual",
        segments=[(10.0, 12.0, "the first caption line"), (20.0, 22.0, "a second line")],
    )
    await with_tv(env, _film(65.0))
    view = await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    assert view["status"] == "done"
    prompt = world.messages_of["write"][1]["content"]
    assert BEFORE_HEAD in prompt
    assert "the first caption line" in prompt
    assert prompt.index(BEFORE_HEAD) < prompt.index("Question: ")


async def test_the_stable_prefix_is_identical_across_two_questions_in_one_bucket(env, world):  # noqa: F811
    env.svc.transcripts.store_client_captions(
        FILM_ID,
        "some captions here",
        "en",
        "manual",
        segments=[(10.0, 12.0, "a line"), (30.0, 32.0, "another line")],
    )
    await with_tv(env, _film(65.0))
    first = await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    first_prompt = world.messages_of["write"][1]["content"]
    await with_tv(env, _film(75.0))  # the same 30 s bucket as 65 s
    second = await finished(
        env, (await ask(env, "Describe this scene in detail", mode="quick"))["id"]
    )
    second_prompt = world.messages_of["write"][1]["content"]
    assert first["status"] == second["status"] == "done"
    assert _stable_prefix(first_prompt) == _stable_prefix(second_prompt)
    assert _stable_prefix(first_prompt)  # the block is there, not empty


async def test_a_twist_after_the_position_reaches_the_writer_only_inside_the_spoiler_fence(
    env,
    world,  # noqa: F811
):
    # the twist sits more than `transcript_window_s` (90) after the pause, so the near-position context never
    # repeats it and the only place it can appear is the fenced spoiler zone of the stable block
    env.svc.transcripts.store_client_captions(
        FILM_ID,
        "a line and a twist",
        "en",
        "manual",
        segments=[(10.0, 12.0, "a before line"), (200.0, 202.0, TWIST)],
    )
    await with_tv(env, _film(65.0))
    view = await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    assert view["status"] == "done"
    prompt = world.messages_of["write"][1]["content"]
    assert prompt.count(TWIST) == 1
    assert prompt.index(AFTER_HEAD) < prompt.index(TWIST)
    assert TWIST not in prompt[: prompt.index(AFTER_HEAD)]


async def test_quick_and_accurate_answers_use_their_own_share_of_the_window(env, world):  # noqa: F811
    env.svc.transcripts.store_client_captions(
        FILM_ID,
        "3000 lines",
        "en",
        "manual",
        segments=[(i * LINE_S, i * LINE_S + 2, f"Line {i} " + "words " * 12) for i in range(3000)],
    )
    env.svc.cfg.research.context_window_default = 100_000
    await with_tv(env, _film(100_000.0))  # every line is before the pause
    await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    quick = world.messages_of["write"][1]["content"]
    await finished(env, (await ask(env, "What happens in this film?", mode="accurate"))["id"])
    accurate = world.messages_of["write"][1]["content"]
    assert len(_stable_prefix(quick)) < len(_stable_prefix(accurate))


async def test_a_title_without_stored_captions_gets_the_no_captions_note(env, world):  # noqa: F811
    await with_tv(env, _film(65.0))  # nothing stored
    view = await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    assert view["status"] == "done"
    assert NO_CAPTIONS_NOTE in world.messages_of["write"][1]["content"]


async def test_a_budget_too_small_for_the_captions_gets_the_budget_note(env, world):  # noqa: F811
    env.svc.cfg.research.context_window_default = 1000
    env.svc.cfg.research.answer_reserve_tokens = 290  # quick: (300 - 290) tokens * 4 = 40 chars
    env.svc.transcripts.store_client_captions(
        FILM_ID, "x" * 60, "en", "manual", segments=[(10.0, 12.0, "x" * 60)]
    )
    await with_tv(env, _film(65.0))
    view = await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    assert view["status"] == "done"
    prompt = world.messages_of["write"][1]["content"]
    assert BUDGET_NOTE in prompt
    assert NO_CAPTIONS_NOTE not in prompt


async def test_an_unknown_alias_uses_the_default_window_and_a_listed_alias_uses_its_own(env, world):  # noqa: F811
    alias = env.svc.research._write_alias(True)
    lines = [(i * 4.0, i * 4.0 + 2, f"Line {i} " + "words " * 8) for i in range(100)]
    env.svc.transcripts.store_client_captions(
        FILM_ID, "one hundred lines", "en", "manual", segments=lines
    )
    env.svc.cfg.research.context_window_default = 1000  # tiny: any block here is the budget note
    env.svc.cfg.research.context_windows = {
        alias: 1_000_000
    }  # the answering alias's own huge window
    await with_tv(env, _film(100_000.0))
    await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    listed = world.messages_of["write"][1]["content"]
    assert BEFORE_HEAD in listed and BUDGET_NOTE not in listed
    env.svc.cfg.research.context_windows = {}  # the alias is unknown now: the default window
    await with_tv(env, _film(100_000.0))
    await finished(env, (await ask(env, "Describe this scene in detail", mode="quick"))["id"])
    assert BUDGET_NOTE in world.messages_of["write"][1]["content"]


async def test_a_playing_video_missing_from_the_cache_is_fetched_in_accurate_mode_only(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    calls: list[str] = []

    async def fake_get(video_id, priority=0, recheck=False, want_words=False):
        calls.append(video_id)
        raise NoCaptions(video_id)

    monkeypatch.setattr(env.svc.transcripts, "get", fake_get)
    await with_tv(env, PLAYER)
    await finished(env, (await ask(env, "Who is this?", mode="accurate"))["id"])
    assert calls == ["abcdefghijk"]  # fetched once, the failure is not retried in this question
    assert NO_CAPTIONS_NOTE in world.messages_of["write"][1]["content"]
    calls.clear()
    await finished(env, (await ask(env, "Who is this?", mode="quick"))["id"])
    assert calls == []  # quick mode stays quick: it never waits for YouTube


async def test_a_watch_along_question_never_gets_a_line_after_the_pause(env, world):  # noqa: F811
    env.svc.transcripts.store_client_captions(
        FILM_ID,
        "a line and a twist",
        "en",
        "manual",
        segments=[(10.0, 12.0, "a before line"), (200.0, 202.0, TWIST)],
    )
    await with_tv(env, _film(65.0))
    accepted = env.svc.research.submit("owner", ABOUT_SCREEN, "quick", None, no_future=True)
    view = await finished(env, int(accepted["id"]))
    assert view["status"] == "done"
    prompt = world.messages_of["write"][1]["content"]
    assert AFTER_HEAD not in prompt
    assert TWIST not in prompt


async def test_untimed_captions_are_fenced_as_after_the_position_and_dropped_for_watch_along(
    env,
    world,  # noqa: F811
):
    env.svc.transcripts.store_client_captions(
        FILM_ID, "the whole untimed transcript text", "en", "manual"
    )  # no segments: no times
    await with_tv(env, _film(65.0))
    await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    prompt = world.messages_of["write"][1]["content"]
    assert AFTER_HEAD in prompt
    assert prompt.index(AFTER_HEAD) < prompt.index("the whole untimed transcript text")
    accepted = env.svc.research.submit(
        "owner", "Describe this scene in detail", "quick", None, no_future=True
    )
    await finished(env, int(accepted["id"]))
    watch = world.messages_of["write"][1]["content"]
    assert AFTER_HEAD not in watch
    assert "the whole untimed transcript text" not in watch


async def test_a_question_that_is_not_about_the_screen_carries_no_captions(env, world):  # noqa: F811
    env.svc.transcripts.store_client_captions(
        FILM_ID, "captions", "en", "manual", segments=[(10.0, 12.0, "a caption line")]
    )
    await with_tv(env, _film(65.0))
    view = await finished(env, (await ask(env, "How tall is Mount Everest?", mode="quick"))["id"])
    assert view["status"] == "done"
    assert BEFORE_HEAD not in world.messages_of["write"][1]["content"]


async def test_the_give_up_round_sends_the_same_block_as_the_first_round(env, world, monkeypatch):  # noqa: F811
    from tests.test_research_resolve import GIVEUP_ANSWER

    world.replies = [json.dumps(GIVEUP_ANSWER)]  # the first reply gives up, so a second round runs
    world.search_results = []  # no sources: the give-up answer needs no links block
    env.svc.transcripts.store_client_captions(
        PLAYER["video_id"],
        "captions",
        "en",
        "manual",
        segments=[(10.0, 12.0, "a before line")],
    )
    prompts: list[str] = []
    original = env.svc.research._log_prompt

    def spy(task_id, messages, stable):
        prompts.append(messages[1]["content"])
        return original(task_id, messages, stable)

    monkeypatch.setattr(env.svc.research, "_log_prompt", spy)
    await with_tv(env, PLAYER)
    view = await finished(env, (await ask(env, "Who is this?", mode="accurate"))["id"])
    assert view["status"] == "done"
    assert len(prompts) == 2  # the first round and the give-up round
    assert _stable_prefix(prompts[0]) == _stable_prefix(prompts[1])
    assert BEFORE_HEAD in _stable_prefix(prompts[0])


async def test_the_prompt_log_line_has_the_size_and_never_the_text(env, world, caplog):  # noqa: F811
    env.svc.transcripts.store_client_captions(
        FILM_ID, "captions", "en", "manual", segments=[(10.0, 12.0, "the secret caption text")]
    )
    await with_tv(env, _film(65.0))
    with caplog.at_level(logging.INFO, logger="utubot.research"):
        await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    lines = [
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith("research prompt:")
    ]
    assert lines, "no research prompt log line"
    line = lines[0]
    assert "estimated_tokens=" in line
    assert "stable_prefix_chars=" in line
    assert "stable_prefix_set=True" in line
    assert "the secret caption text" not in line
    assert ABOUT_SCREEN not in line


# ---- the other episodes of the series join the context (UTB-1097-4) ----------------------------

SERIES_ID = "tt0204993"
OTHER_SERIES_ID = "tt0000001"


def _store_episode(
    env,
    video_id: str,
    title: str,
    season: int,
    episode: int,
    *,
    imdb: str = SERIES_ID,
    kind: str = "film",
    lines: tuple[tuple[float, float, str], ...] = ((10.0, 12.0, "a line of that episode"),),
) -> None:
    env.svc.transcripts.store_meta(
        video_id,
        {
            "title": title,
            "source_kind": kind,
            "source_key": f"imdb:{imdb}:S{season:02d}E{episode:02d}",
        },
    )
    env.svc.transcripts.store_client_captions(
        video_id,
        " ".join(text for _start, _end, text in lines),
        "en",
        "manual",
        segments=list(lines),
    )


def _series_film(video_id: str, season: int, episode: int, *, imdb: str = SERIES_ID) -> dict:
    return {
        "screen": "film",
        "film": {
            "id": video_id,
            "name": "Blade Runner 2099",
            "stream_url": "https://films.example/br.mp4",
            "source_key": f"imdb:{imdb}:S{season:02d}E{episode:02d}",
            "season": season,
            "episode": episode,
        },
        "position_s": 65.0,
    }


async def test_other_episodes_are_found_by_the_imdb_prefix_of_the_source_key(env, world):  # noqa: F811
    _store_episode(env, "f0000000001", "Blade Runner 2099 S01E01", 1, 1)
    _store_episode(env, "f0000000002", "Blade Runner 2099 S01E02", 1, 2)
    _store_episode(env, "f0000000004", "Blade Runner 2099 S01E04", 1, 4)
    _store_episode(env, "f0000000009", "Another Show S01E01", 1, 1, imdb=OTHER_SERIES_ID)
    await with_tv(
        env, _series_film("f0000000003", 1, 3)
    )  # the current episode, no captions of its own
    view = await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    assert view["status"] == "done"
    prompt = world.messages_of["write"][1]["content"]
    assert OTHER_HEAD.format(code="S01E02", title="Blade Runner 2099") in prompt
    assert OTHER_HEAD.format(code="S01E01", title="Blade Runner 2099") in prompt
    assert LATER_HEAD.format(code="S01E04", title="Blade Runner 2099") in prompt
    assert prompt.index("S01E02") < prompt.index("S01E01") < prompt.index("S01E04")
    assert "Another Show" not in prompt  # the other series is not this series
    assert NO_CAPTIONS_NOTE not in prompt  # episodes alone are enough for a block


async def test_two_releases_of_one_episode_keep_the_one_with_more_lines(env, world):  # noqa: F811
    _store_episode(
        env,
        "f000000000b",
        "Blade Runner 2099 S01E02",
        1,
        2,
        lines=((10.0, 12.0, "the short release"),),
    )
    _store_episode(
        env,
        "f000000000a",
        "Blade Runner 2099 S01E02",
        1,
        2,
        lines=((10.0, 12.0, "a line"), (20.0, 22.0, "the long release"), (30.0, 32.0, "one more")),
    )
    _store_episode(
        env, "f0000000001", "Blade Runner 2099 S01E01", 1, 1
    )  # a tie: the smaller id wins
    _store_episode(
        env,
        "f0000000002",
        "Blade Runner 2099 S01E01",
        1,
        1,
        lines=((10.0, 12.0, "the other copy"),),
    )
    await with_tv(env, _series_film("f0000000003", 1, 3))
    await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    prompt = world.messages_of["write"][1]["content"]
    assert "the long release" in prompt and "the short release" not in prompt
    assert "a line of that episode" in prompt and "the other copy" not in prompt


async def test_an_episode_without_captions_is_left_out_and_the_rest_stay(env, world):  # noqa: F811
    _store_episode(env, "f0000000001", "Blade Runner 2099 S01E01", 1, 1)
    env.svc.transcripts.store_meta(
        "f0000000002",
        {
            "title": "Blade Runner 2099 S01E02",
            "source_kind": "film",
            "source_key": "imdb:tt0204993:S01E02",
        },
    )  # the row is there, no captions stored for it
    await with_tv(env, _series_film("f0000000003", 1, 3))
    await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    prompt = world.messages_of["write"][1]["content"]
    assert OTHER_HEAD.format(code="S01E01", title="Blade Runner 2099") in prompt
    assert "S01E02" not in prompt


async def test_a_cap_smaller_than_the_episodes_found_keeps_the_nearest(env, world):  # noqa: F811
    _store_episode(env, "f0000000001", "Blade Runner 2099 S01E01", 1, 1)
    _store_episode(env, "f0000000002", "Blade Runner 2099 S01E02", 1, 2)
    _store_episode(env, "f0000000004", "Blade Runner 2099 S01E04", 1, 4)
    env.svc.cfg.research.max_other_episodes = 1
    await with_tv(env, _series_film("f0000000003", 1, 3))
    await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    prompt = world.messages_of["write"][1]["content"]
    assert "S01E02" in prompt
    assert "S01E01" not in prompt and "S01E04" not in prompt


async def test_a_later_episode_reaches_the_writer_inside_the_spoiler_fence(env, world):  # noqa: F811
    _store_episode(
        env,
        "f0000000004",
        "Blade Runner 2099 S01E04",
        1,
        4,
        lines=((10.0, 12.0, TWIST),),
    )
    await with_tv(env, _series_film("f0000000003", 1, 3))
    await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    prompt = world.messages_of["write"][1]["content"]
    head = LATER_HEAD.format(code="S01E04", title="Blade Runner 2099")
    assert head in prompt
    assert prompt.count(TWIST) == 1
    assert prompt.index(head) < prompt.index("```") < prompt.index(TWIST) < prompt.rindex("```")


async def test_a_watch_along_question_never_sees_a_later_episode(env, world):  # noqa: F811
    _store_episode(env, "f0000000002", "Blade Runner 2099 S01E02", 1, 2)
    _store_episode(env, "f0000000004", "Blade Runner 2099 S01E04", 1, 4)
    await with_tv(env, _series_film("f0000000003", 1, 3))
    accepted = env.svc.research.submit("owner", ABOUT_SCREEN, "quick", None, no_future=True)
    view = await finished(env, int(accepted["id"]))
    assert view["status"] == "done"
    prompt = world.messages_of["write"][1]["content"]
    assert OTHER_HEAD.format(code="S01E02", title="Blade Runner 2099") in prompt
    assert "S01E04" not in prompt


async def test_a_movie_source_key_has_no_other_episodes(env, world):  # noqa: F811
    _store_episode(env, "f0000000001", "Some Show S01E01", 1, 1)
    await with_tv(env, _film(65.0))  # no source key at all
    await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    assert OTHER_HEAD not in world.messages_of["write"][1]["content"]
    movie = _series_film("f0000000003", 1, 3)
    movie["film"].pop("source_key")
    movie["film"]["source_key"] = f"imdb:{SERIES_ID}"  # a movie: no season, no episode
    await with_tv(env, movie)
    await finished(env, (await ask(env, "Describe this scene in detail", mode="quick"))["id"])
    assert OTHER_HEAD not in world.messages_of["write"][1]["content"]


async def test_a_row_that_is_not_a_film_release_is_left_out(env, world):  # noqa: F811
    _store_episode(env, "f0000000002", "Blade Runner 2099 S01E02", 1, 2, kind="youtube")
    await with_tv(env, _series_film("f0000000003", 1, 3))
    await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    prompt = world.messages_of["write"][1]["content"]
    assert OTHER_HEAD not in prompt
    assert NO_CAPTIONS_NOTE in prompt  # nothing else is stored for this title


def test_the_series_query_uses_the_source_key_index(env):
    plan = env.svc.db.all(
        "EXPLAIN QUERY PLAN " + SERIES_ROWS_SQL, ["imdb:tt0204993:", "imdb:tt0204993;"]
    )
    detail = " ".join(row["detail"] for row in plan)
    assert "video_meta_source_key" in detail


# ---- the twist after the position is a spoiler with or without a spoiler block (UTB-1097-5) ------

TWIST_RUN = "and he was never at the"


def _hidden(after: str = TWIST, seen: str = "") -> frozenset[str]:
    return hidden_runs(after, seen, HIDDEN_NGRAM)


def test_hidden_runs_are_the_after_runs_not_seen_before():
    seen = "the keeper is the father of the lighthouse, as every night"
    runs = _hidden(seen=seen)
    assert "the keeper is the father of" not in runs  # the viewer saw it before the pause
    assert TWIST_RUN in runs
    # one word longer than the spoiler blocks use, so a five-word phrase alone is not a secret (UTB-2514 r0.3)
    assert hidden_runs("five words in one line", seen, HIDDEN_NGRAM) == frozenset()
    assert hidden_runs("five words in one line", seen, SPOILER_NGRAM) != frozenset()


def test_a_twist_split_over_two_caption_lines_is_still_hidden():
    # the `[mm:ss]` labels are not words: a run that crosses the line break must still be one run (UTB-2514 r0.1)
    after = "[03:20] the keeper is the father\n[03:26] and he was never at the lighthouse"
    runs = hidden_runs(after, "", HIDDEN_NGRAM)
    assert "keeper is the father and he" in runs  # crosses the line break, labels dropped
    assert not any(token.isdigit() for run in runs for token in run.split())
    answer = {
        "spoken": "Careful: the keeper is the father and he was never there",
        "blocks": [{"type": "text", "markdown": "The keeper runs the light."}],
    }
    assert spoiler_leaks(answer, None, "", hidden=runs) != []


def test_a_twist_in_the_spoken_line_without_a_spoiler_block_is_a_leak():
    answer = {
        "spoken": f"Careful: {TWIST}",
        "blocks": [{"type": "text", "markdown": "The keeper runs the light."}],
    }
    assert spoiler_leaks(answer, None, "", hidden=_hidden()) != []


def test_the_same_twist_inside_a_spoiler_block_is_not_a_leak():
    answer = {
        "spoken": "The keeper runs the light.",
        "blocks": [
            {"type": "text", "markdown": "The keeper runs the light."},
            {"type": "spoiler", "warning": "The ending", "markdown": TWIST},
        ],
    }
    assert spoiler_leaks(answer, None, "", hidden=_hidden()) == []


def test_a_run_the_viewer_already_said_is_not_a_leak():
    answer = {
        "spoken": f"Yes: {TWIST}",
        "blocks": [{"type": "text", "markdown": "The keeper runs the light."}],
    }
    assert spoiler_leaks(answer, None, TWIST, hidden=_hidden()) == []


def test_a_run_also_found_before_the_position_is_not_a_leak():
    before = "the keeper is the father and he lights the lamp every night"
    runs = _hidden(seen=before)
    assert "the keeper is the father and" not in runs
    assert "keeper is the father and he" not in runs
    answer = {
        "spoken": "The keeper is the father and he lights the lamp.",
        "blocks": [{"type": "text", "markdown": "The keeper runs the light."}],
    }
    assert spoiler_leaks(answer, None, "", hidden=runs) == []


LEAKING = {
    "spoken": f"Careful: {TWIST}",
    "blocks": [
        {"type": "text", "markdown": f"The keeper runs the light. {TWIST} [1]"},
        {"type": "links", "items": [{"url": PAGE_URL}]},
    ],
    "document": GOOD["document"],
}
CLEAN = {
    "spoken": "The keeper runs the light and the lamp is lit.",
    "blocks": [
        {"type": "text", "markdown": "The keeper runs the light [1]."},
        {"type": "links", "items": [{"url": PAGE_URL}]},
    ],
    "document": GOOD["document"],
}


async def _with_twist_after_the_position(env):
    env.svc.transcripts.store_client_captions(
        FILM_ID,
        "a line and a twist",
        "en",
        "manual",
        segments=[(10.0, 12.0, "a before line"), (200.0, 202.0, TWIST)],
    )
    await with_tv(env, _film(65.0))


async def test_the_writer_that_puts_the_twist_in_normal_text_twice_gets_it_cut(env, world):  # noqa: F811
    world.replies = [json.dumps(LEAKING), json.dumps(LEAKING)]
    await _with_twist_after_the_position(env)
    view = await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    assert view["status"] == "done"
    assert world.kinds().count("write") == 2
    assert TWIST not in view["answer"]["spoken"]
    texts = [b["markdown"] for b in view["answer"]["blocks"] if b["type"] == "text"]
    assert texts and all(TWIST not in text for text in texts)


async def test_the_writer_that_puts_the_twist_in_normal_text_once_is_asked_again(env, world):  # noqa: F811
    world.replies = [json.dumps(LEAKING), json.dumps(CLEAN)]
    await _with_twist_after_the_position(env)
    view = await finished(env, (await ask(env, ABOUT_SCREEN, mode="quick"))["id"])
    assert view["status"] == "done"
    assert world.kinds().count("write") == 2
    assert "spoiler" in world.last_messages[-1]["content"]
    assert view["answer"]["spoken"].startswith(CLEAN["spoken"])


async def test_a_watch_along_question_has_no_hidden_runs(env, world):  # noqa: F811
    await _with_twist_after_the_position(env)
    stable = await env.svc.research._stable_captions(
        _film(65.0), True, env.svc.research._write_alias(True), no_future=True
    )
    assert AFTER_HEAD not in stable.text and stable.after == "" and stable.seen == ""
    assert hidden_runs(stable.after, stable.seen, SPOILER_NGRAM) == frozenset()
    # and the writer's line that repeats the twist is kept: nothing after the position was sent, so nothing of it
    # is the viewer's secret to keep
    world.replies = [json.dumps(LEAKING)]
    accepted = env.svc.research.submit("owner", ABOUT_SCREEN, "quick", None, no_future=True)
    view = await finished(env, int(accepted["id"]))
    assert view["status"] == "done"
    assert TWIST in view["answer"]["spoken"]


# ---- the check must not cost runs x text (UTB-2514 review r0 finding 2) ------------------------

CAPTION_POOL = (
    "keeper lamp harbour winter rain father lighthouse brother key door window morning cold wind sea night "
    "town boats home nothing ever quiet walk light burn fail single every"
).split()


def _caption_rows(chars: int, seed: int) -> str:
    picker = random.Random(seed)
    rows: list[str] = []
    used = 0
    i = 0
    while used < chars:
        row = f"[{i // 60:02d}:{i % 60:02d}] " + " ".join(
            picker.choice(CAPTION_POOL) for _ in range(14)
        )
        rows.append(row)
        used += len(row) + 1
        i += 4
    return "\n".join(rows)


def test_the_leak_check_stays_fast_when_the_hidden_set_is_a_whole_title():
    # the review's middle budget: a film plus its episodes, ~55k hidden runs, against a 200k character article.
    # The old check scanned every run of the set against every text (runs x text, seconds); the check now
    # generates the runs of the text and looks them up, so the cost follows the length of the text only.
    hidden = hidden_runs(_caption_rows(370_000, 3), _caption_rows(120_000, 5), HIDDEN_NGRAM)
    assert len(hidden) > 20_000
    plain = (
        "she asked him whether the train would arrive before evening and he said yes without looking up "
        "again at the clock by the market door while the gulls went over the harbour "
    )
    article = plain * (200_000 // len(plain))
    answer = {
        "spoken": "The train arrives before evening, she said.",
        "blocks": [{"type": "text", "markdown": plain * 20}],
    }
    document = {"markdown": article}
    started = time.monotonic()
    assert spoiler_leaks(answer, document, "", hidden) == []
    redact_spoiler_leaks(answer, document, "", "en", hidden)
    assert time.monotonic() - started < 2
