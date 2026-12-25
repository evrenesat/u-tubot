"""Phone research spoken levels: the stored answer keeps its short `spoken` line and carries `short`, `medium` and
`full` next to it; the task view shows the level the task was asked with; history, the cache and old answers keep
reading the short line. No network: the same fake world as `tests.test_research`."""

from __future__ import annotations

import json
import logging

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
