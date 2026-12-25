"""Phone research spoken levels: the stored answer keeps its short `spoken` line and carries `short`, `medium` and
`full` next to it; the task view shows the level the task was asked with; history, the cache and old answers keep
reading the short line. No network: the same fake world as `tests.test_research`."""

from __future__ import annotations

import asyncio
import json
import logging
import time

import pytest

from tests.test_research import GOOD, PAGE_URL, World, ask, finished
from utubot import research
from utubot.research_spoken import LEVELS, LEVELS_KEY, MORE_ON_PAGE

SHORT = "It is the harbour bridge, opened in 1932."
MEDIUM = (
    "It is the harbour bridge, opened in 1932. The bridge opened in 1932. Harbour Bridge, Sydney."
)
SECRET = "the keeper is revealed to be the father in the last scene"
SPOILER_BLOCK = {"type": "spoiler", "warning": "Spoiler about the ending", "markdown": SECRET}


@pytest.fixture
def world(env, monkeypatch):
    return World(env, monkeypatch)


def _stored(env, view):
    row = env.svc.db.one("SELECT answer FROM research_tasks WHERE id=?", [int(view["id"])])
    return json.loads(row["answer"])


async def test_the_stored_answer_has_the_short_line_and_all_three_levels(env, world):
    view = await finished(env, (await ask(env))["id"])
    stored = _stored(env, view)
    assert stored["spoken"] == GOOD["spoken"]
    assert set(stored[LEVELS_KEY]) == set(LEVELS)
    assert stored[LEVELS_KEY]["short"] == GOOD["spoken"]


async def test_the_view_shows_the_level_the_task_was_asked_with(env, world):
    medium = await finished(env, (await ask(env, "Who built the harbour bridge?"))["id"])
    assert medium["answer"]["spoken"] == MEDIUM
    assert "spoken_levels" not in medium["answer"]
    short = await finished(
        env, (await ask(env, "Who built this bridge?", spoken_detail="short"))["id"]
    )
    assert short["answer"]["spoken"] == SHORT
    assert "spoken_levels" not in short["answer"]


async def test_off_shows_the_medium_text(env, world):
    view = await finished(env, (await ask(env, spoken_detail="off"))["id"])
    assert view["answer"]["spoken"] == MEDIUM


async def test_history_keeps_the_short_line(env, world):
    await finished(env, (await ask(env))["id"])
    items = (await env.client.get("/v1/me/research")).json()["items"]
    assert items[0]["spoken"] == GOOD["spoken"]


async def test_an_answer_stored_before_the_levels_read_as_the_short_line(env, world):
    view = await finished(env, (await ask(env))["id"])
    old = {k: v for k, v in _stored(env, view).items() if k != LEVELS_KEY}
    env.svc.db.execute(
        "UPDATE research_tasks SET answer=? WHERE id=?", [json.dumps(old), int(view["id"])]
    )
    again = (await env.client.get(f"/v1/me/research/{view['id']}")).json()
    assert again["answer"]["spoken"] == GOOD["spoken"]


async def test_a_cached_answer_serves_the_level_it_was_asked_with(env, world):
    await finished(
        env, (await ask(env, "Quick: Who built the harbour bridge?", spoken_detail="short"))["id"]
    )
    second = await finished(
        env, (await ask(env, "Quick: Who built the harbour bridge?", spoken_detail="full"))["id"]
    )
    assert second["cached"] is True
    assert second["answer"]["spoken"] == MEDIUM
    assert "The bridge opened in 1932." in second["answer"]["spoken"]


async def test_full_is_cut_at_the_voice_limit_and_says_there_is_more(env, world):
    env.cfg.research.tts_max_chars = 200
    long_blocks = [
        {"type": "text", "markdown": " ".join(f"Sentence {n} of the story." for n in range(60))},
        {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
    ]
    world.replies = [json.dumps({**GOOD, "blocks": long_blocks})]
    view = await finished(env, (await ask(env, spoken_detail="full"))["id"])
    spoken = view["answer"]["spoken"]
    assert spoken.endswith(MORE_ON_PAGE)
    assert "Sentence 59 of the story." not in spoken
    stored = _stored(env, view)
    assert stored["spoken"] == GOOD["spoken"]


async def test_a_spoiler_block_is_in_no_level_of_a_task(env, world):
    blocks = [
        {"type": "text", "markdown": "The bridge opened in 1932 [1]."},
        {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
        SPOILER_BLOCK,
    ]
    world.replies = [json.dumps({**GOOD, "blocks": blocks})]
    view = await finished(env, (await ask(env, spoken_detail="full"))["id"])
    stored = _stored(env, view)
    assert all(SECRET not in level for level in stored[LEVELS_KEY].values())
    assert SECRET not in view["answer"]["spoken"]


async def test_a_failure_while_making_levels_leaves_the_answer_and_logs_one_line(
    env, world, monkeypatch, caplog
):
    def boom(*args, **kwargs):
        raise ValueError("bad")

    monkeypatch.setattr(research, "attach_levels", boom)
    with caplog.at_level(logging.WARNING, logger="utubot.research"):
        view = await finished(env, (await ask(env))["id"])
    assert view["answer"]["spoken"] == GOOD["spoken"]
    assert LEVELS_KEY not in _stored(env, view)
    lines = [r for r in caplog.records if r.name == "utubot.research"]
    assert len(lines) == 1
    assert str(view["id"]) in lines[0].getMessage()
    assert "ValueError" in lines[0].getMessage()


# ---- voice tests for UTB-2073 ---------------------------------------------------------------------------


async def speech_ready(env, task_id, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        view = (await env.client.get(f"/v1/me/research/{task_id}")).json()
        if view["speech"] in ("ready", "failed"):
            return view
        await asyncio.sleep(0.03)
    raise AssertionError(view)


async def test_short_makes_the_voice_say_only_the_short_line(env, world):
    task = (await ask(env, "quick: short voice", spoken_detail="short"))["id"]
    view = await finished(env, task)
    stored = _stored(env, view)
    assert stored[LEVELS_KEY]["short"] == GOOD["spoken"]
    view = await speech_ready(env, task)
    assert view["speech"] == "ready"
    inputs = [r["input"] for r in world.speech]
    joined = " ".join(inputs)
    assert joined == stored[LEVELS_KEY]["short"]


async def test_the_default_level_makes_the_voice_say_the_medium_text(env, world):
    task = (await ask(env, "quick: default voice"))["id"]
    view = await finished(env, task)
    stored = _stored(env, view)
    assert stored[LEVELS_KEY]["medium"] != stored[LEVELS_KEY]["short"]
    view = await speech_ready(env, task)
    assert view["speech"] == "ready"
    inputs = [r["input"] for r in world.speech]
    joined = " ".join(inputs)
    assert joined == stored[LEVELS_KEY]["medium"]


async def test_full_makes_the_voice_say_every_sentence_of_the_full_text(env, world):
    task = (await ask(env, "quick: full voice", spoken_detail="full"))["id"]
    view = await finished(env, task)
    stored = _stored(env, view)
    assert stored[LEVELS_KEY]["full"]
    view = await speech_ready(env, task)
    assert view["speech"] == "ready"
    inputs = [r["input"] for r in world.speech]
    joined = " ".join(inputs)
    assert joined == stored[LEVELS_KEY]["full"]


async def test_a_text_longer_than_two_thousand_characters_is_spoken_to_its_last_sentence(
    env, world
):
    long_blocks = [
        {"type": "text", "markdown": " ".join(f"Sentence {n} of the story." for n in range(200))},
        {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
    ]
    world.replies = [json.dumps({**GOOD, "blocks": long_blocks})]
    task = (await ask(env, "quick: long full voice", spoken_detail="full"))["id"]
    view = await finished(env, task)
    stored = _stored(env, view)
    full_text = stored[LEVELS_KEY]["full"]
    assert len(full_text) > 2000
    view = await speech_ready(env, task)
    assert view["speech"] == "ready"
    inputs = [r["input"] for r in world.speech]
    last_input = inputs[-1] if inputs else ""
    sentences = full_text.split(". ")
    expected_last = sentences[-1].rstrip(".") if sentences else ""
    assert expected_last.rstrip(".") in last_input


async def test_a_cached_answer_with_the_same_level_copies_the_voice(env, world):
    await finished(
        env, (await ask(env, "Quick: Who built the harbour bridge?", spoken_detail="short"))["id"]
    )
    second = await finished(
        env, (await ask(env, "Quick: Who built the harbour bridge?", spoken_detail="short"))["id"]
    )
    assert second["cached"] is True
    view = await speech_ready(env, second["id"])
    assert view["speech"] == "ready"
    assert len(world.speech) == 1


async def test_a_cached_answer_with_another_level_makes_a_new_voice(env, world):
    await finished(
        env, (await ask(env, "Quick: Who built the harbour bridge?", spoken_detail="short"))["id"]
    )
    second = await finished(
        env, (await ask(env, "Quick: Who built the harbour bridge?", spoken_detail="full"))["id"]
    )
    assert second["cached"] is True
    view = await speech_ready(env, second["id"])
    assert view["speech"] == "ready"
    assert len(world.speech) >= 2


async def test_a_restart_makes_the_voice_again_from_the_asked_level(env, world):
    task = (await ask(env, "quick: restart voice", spoken_detail="full"))["id"]
    view = await finished(env, task)
    stored = _stored(env, view)
    env.svc.db.execute("UPDATE research_tasks SET speech_state=? WHERE id=?", ["pending", task])
    world.speech.clear()
    env.svc.research.resume_speech()
    view = await speech_ready(env, task)
    assert view["speech"] == "ready"
    inputs = [r["input"] for r in world.speech]
    joined = " ".join(inputs)
    assert joined == stored[LEVELS_KEY]["full"]


async def test_a_failing_voice_service_marks_the_speech_failed_and_the_view_keeps_the_full_text(
    env, world
):
    world.speech_codes = [500]
    task = (await ask(env, "quick: broken tts full", spoken_detail="full"))["id"]
    view = await finished(env, task)
    stored = _stored(env, view)
    assert stored[LEVELS_KEY]["full"]
    view = await speech_ready(env, task)
    assert view["speech"] == "failed"
    assert view["status"] == "done"
    assert view["answer"]["spoken"]


def test_tts_max_chars_is_not_below_spoken_full_max_chars():
    from utubot.config import ResearchConfig

    rc = ResearchConfig()
    assert rc.tts_max_chars >= rc.spoken_full_max_chars


# ---- spoken cues in the question (UTB-682-5): a cue sets how much is read back for that question only --


async def test_a_full_cue_makes_the_view_read_the_full_text_and_leaves_the_setting_alone(
    env, world
):
    task = (await ask(env, "tell me about this film in detail"))["id"]
    view = await finished(env, task)
    stored = env.svc.db.one(
        "SELECT spoken_detail FROM research_tasks WHERE id=?", [int(view["id"])]
    )
    assert stored["spoken_detail"] == "full"
    assert view["answer"]["spoken"] == _stored(env, view)[LEVELS_KEY]["full"]
    again = await finished(env, (await ask(env, "who built this bridge"))["id"])
    back = env.svc.db.one("SELECT spoken_detail FROM research_tasks WHERE id=?", [int(again["id"])])
    assert back["spoken_detail"] == "medium"


async def test_a_short_cue_still_chooses_quick_mode_and_the_short_text(env, world):
    task = (await ask(env, "who built this bridge briefly"))["id"]
    view = await finished(env, task)
    assert view["mode"] == "quick"
    assert view["mode_reason"].startswith("cue:")
    stored = _stored(env, view)
    assert view["answer"]["spoken"] == stored[LEVELS_KEY]["short"]


async def test_off_is_never_overridden_by_a_cue(env, world):
    task = (await ask(env, "who built this bridge in detail", spoken_detail="off"))["id"]
    view = await finished(env, task)
    stored = env.svc.db.one(
        "SELECT spoken_detail FROM research_tasks WHERE id=?", [int(view["id"])]
    )
    assert stored["spoken_detail"] == "off"
    assert world.speech == []
    assert view["speech_reason"] == "off"


async def test_a_cue_only_question_keeps_the_default_question(env, world):
    task = (await ask(env, "briefly"))["id"]
    view = await finished(env, task)
    assert view["question"] == research.DEFAULT_QUESTION
    stored = env.svc.db.one(
        "SELECT spoken_detail FROM research_tasks WHERE id=?", [int(view["id"])]
    )
    assert stored["spoken_detail"] == "short"


async def test_the_stored_raw_question_keeps_the_cue_words(env, world):
    task = (await ask(env, "who built this bridge, in detail"))["id"]
    view = await finished(env, task)
    row = env.svc.db.one("SELECT raw_question FROM research_tasks WHERE id=?", [int(view["id"])])
    assert row["raw_question"] == "who built this bridge, in detail"
