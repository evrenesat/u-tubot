"""UTB-1238 final review: the plot machinery is for a film or an episode only, a give-up is read from the spoken
line, a quick or watch-along question does not pay for the resolver it does not need, and a redacted spoiler leak
never survives across a sentence boundary. Offline fakes only."""

from __future__ import annotations

import json

import pytest

from tests.test_research import GOOD, World, ask, finished, with_tv  # noqa: F401
from tests.test_research_resolve import (
    SG1,
    SG_ANSWER,
    ResolveWorld,
    searched,
)
from tests.test_research_spoiler_repair import QUESTION as SG_QUESTION
from tests.test_research_spoiler_repair import SPOILER, _found
from utubot import research
from utubot.research import (
    SPOILER_SPOKEN_DEFAULT,
    ResearchConfig,
    is_giveup,
    spoiler_leaks,
    validate_answer,
)


@pytest.fixture
def rworld(env, monkeypatch):
    return ResolveWorld(env, monkeypatch)


VIDEO = {"screen": "player", "video_id": "aaaaaaaaaaa", "title": "A video", "position_s": 5}
VIDEO_SUBJECT = json.dumps(
    {
        "about_screen": True,
        "question": "Who is the man in A video?",
        "subject": "A video",
        "related": [],
    }
)


async def test_a_youtube_video_gets_no_plot_queries_and_keeps_the_planner_query(env, rworld):
    rworld.resolve_reply = VIDEO_SUBJECT
    await with_tv(env, VIDEO)
    rworld.queries = ["A video presenter name"]
    rworld.replies = [json.dumps(GOOD)]
    view = await finished(env, (await ask(env, "who is this guy", mode="quick"))["id"])
    assert view["status"] == "done"
    queries = searched(rworld)
    assert "A video presenter name" in queries
    assert not any("plot" in q for q in queries)


async def test_an_accurate_video_question_runs_no_evidence_round(env, rworld):
    rworld.resolve_reply = VIDEO_SUBJECT
    await with_tv(env, VIDEO)
    rworld.queries = ["A video presenter name"]
    rworld.replies = [json.dumps(GOOD)]
    view = await finished(env, (await ask(env, "who is this guy", mode="accurate"))["id"])
    texts = [s["text"] for s in view["steps"]]
    assert research.EVIDENCE_STEP not in texts and research.GIVEUP_STEP not in texts


async def test_a_film_keeps_one_planner_query_beside_the_plot_queries(env, rworld):
    rworld.resolve_reply = json.dumps(
        {
            "about_screen": True,
            "question": "Who plays Carter in Stargate SG-1 S05E10 2001?",
            "subject": "Stargate SG-1 S05E10 2001",
            "related": [
                "S04E16 2010",
                "S03E01 Within the Serpent's Grasp",
                "S02E01 The Serpent's Lair",
            ],
        }
    )
    await with_tv(env, SG1)
    rworld.queries = ["Stargate SG-1 Carter actress"]
    rworld.replies = [json.dumps(SG_ANSWER)]
    await finished(env, (await ask(env, "who plays her", mode="accurate"))["id"])
    queries = searched(rworld)
    first_round = queries[: env.cfg.research.accurate_queries]
    assert any(q.startswith("Stargate SG-1 Carter actress") for q in first_round)


def test_a_good_answer_that_says_a_source_cannot_tell_is_not_a_give_up():
    answer = {
        "spoken": "It was built in 1889 for the World's Fair.",
        "blocks": [
            {
                "type": "text",
                "markdown": "Historians cannot determine who drew the first sketch [1].",
            }
        ],
        "document": {"markdown": "Not enough evidence survives about the first sketch."},
    }
    assert not is_giveup(answer)
    assert is_giveup({**answer, "spoken": "The sources do not tell which film this is."})


async def test_a_general_question_with_no_screen_is_written_once(env, monkeypatch):
    world = World(env, monkeypatch)
    good = json.loads(json.dumps(GOOD))
    good["blocks"][0]["markdown"] = "Historians cannot determine who drew it first [1]."
    world.replies = [json.dumps(good)]
    view = await finished(
        env, (await ask(env, "Who designed the Eiffel Tower?", mode="accurate"))["id"]
    )
    assert view["status"] == "done"
    assert research.GIVEUP_STEP not in [s["text"] for s in view["steps"]]
    assert world.kinds().count("write") == 1


async def test_a_quick_question_the_word_gate_puts_on_the_screen_skips_the_resolver(env, rworld):
    await with_tv(env, SG1)
    rworld.replies = [json.dumps(SG_ANSWER)]
    await finished(env, (await ask(env, "who is this", mode="quick"))["id"])
    assert "resolve" not in rworld.kinds()


async def test_a_watch_along_remark_has_no_resolver_no_future_note_and_no_next_episode(env, rworld):
    await with_tv(env, SG1)
    rworld.replies = [json.dumps(SG_ANSWER)]
    accepted = env.svc.research.submit(
        "owner", "will the message be enough", "quick", None, no_future=True, background=True
    )
    await finished(env, int(accepted["id"]))
    assert "resolve" not in rworld.kinds()
    write = rworld.messages_of["write"][1]["content"]
    assert research.ASKS_FUTURE_NOTE not in write
    assert "Next episode" not in write


def test_a_leak_across_a_sentence_boundary_does_not_survive_the_repair():
    # the spoiler's first words end one public sentence and its next words start the next one
    run = "Yes, the warning is enough and the loop breaks."
    reply = {
        "spoken": "In short: yes, the warning is enough. And the loop breaks for good.",
        "blocks": [
            {"type": "text", "markdown": "The setup comes from 2010 [1]."},
            {"type": "spoiler", "warning": "The ending", "markdown": SPOILER},
            {"type": "links", "items": [{"url": _found().sources[0].url}]},
        ],
        "document": {"title": "2001", "markdown": "The setup comes from 2010 [1]."},
    }
    assert run in SPOILER
    ok, problems = validate_answer(
        reply, ResearchConfig(), _found(), SG_QUESTION, strict_document=False, repair_leaks=True
    )
    assert problems == [] and ok is not None
    assert spoiler_leaks(ok, ok["document"], SG_QUESTION) == []
    assert ok["spoken"] == SPOILER_SPOKEN_DEFAULT or "enough" not in ok["spoken"]
