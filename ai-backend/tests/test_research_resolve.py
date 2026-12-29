"""Research resolve (UTB-1238): a question dictated in front of a paused film is resolved to the subject on the
screen before the search, every query names it, a give-up answer is searched again and is never cached, and the
episode fields of the kept list join the context. Offline fakes only, no network."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from tests.test_research import World, ask, finished, with_tv  # noqa: F401
from tests.test_screens import tv
from utubot import research
from utubot.research import wider_queries

SG1 = {
    "screen": "film",
    "title": "Stargate SG-1 · S05E10 · 2001",
    "film": {
        "id": "imdb:tt0204993:S5E10",
        "name": "Stargate SG-1",
        "stream_url": "https://films.example/sg1.mp4",
        "season": 5,
        "episode": 10,
        "subtitles_near": [{"t_s": 840.0, "text": "The message must not be repeated."}],
    },
    "position_s": 848.0,
    "paused": True,
}
# what a real TV sends for the same episode: the backend film id and the source key, no season or episode
SG1_BY_KEY = {
    "screen": "film",
    "title": "Stargate SG-1 · S05E10 · 2001",
    "film": {
        "id": "fa1b2c3d4e5",
        "name": "Stargate SG-1",
        "stream_url": "https://films.example/sg1.mp4",
        "source_key": "imdb:tt0204993:S5E10",
        "subtitles_near": [{"t_s": 840.0, "text": "The message must not be repeated."}],
    },
    "position_s": 848.0,
    "paused": True,
}
QUESTION = (
    "Just tell me if the message eventually will be enough from the future from repeating itself."
)
PLOT_URL = "https://wiki.example/2001"
PLOT_HTML = (
    "<html><head><title>2001 (Stargate SG-1)</title></head><body><article>"
    "<p>2001 is the tenth episode of the fifth season of Stargate SG-1. A message from the future arrives "
    "to stop the Replicators from repeating themselves.</p>"
    "<p>The story continues in the 2010 sequel film Stargate SG-1: Continuity, where the message is finally "
    "enough.</p>"
    "</article></body></html>"
)
RESOLVED = {
    "about_screen": True,
    "confidence": 0.9,
    "question": (
        "In Stargate SG-1 season 5 episode 10 (2001), will the message from the future eventually be enough"
        " to stop it from repeating itself?"
    ),
    "subject": "Stargate SG-1 S05E10 2001",
    "related": ["Stargate SG-1: Continuity (2010)"],
    "asks_future": True,
}
CAST = [
    "Christopher Judge (Teal'c)",
    "Richard Dean Anderson (Jack O'Neill)",
    "Amanda Tapping (Samantha Carter)",
    "Kid (Kid)",
]
KID_QUESTION = "In Stargate SG-1 S05E10 (2001), is Kid a spy?"
KIT_RESOLVED = {
    "about_screen": True,
    "confidence": 0.7,
    "question": KID_QUESTION,
    "subject": "Stargate SG-1 S05E10 2001",
    "related": [],
    "asks_future": False,
    "changed": [["Kit", "Kid"]],
}
SG_ANSWER = {
    "spoken": (
        "Yes. In 2001 the message from the future is enough to stop the Replicators from repeating themselves."
    ),
    "blocks": [
        {
            "type": "text",
            "markdown": "The message from the future is enough: it stops the Replicators [1].",
        },
        {
            "type": "spoiler",
            "warning": "What comes later",
            "markdown": "The story continues in the 2010 sequel Stargate SG-1: Continuity.",
        },
        {"type": "links", "items": [{"title": "2001 (Stargate SG-1)", "url": PLOT_URL}]},
    ],
    "document": {
        "title": "The message in 2001",
        "subtitle": "",
        "hero_image": "frame",
        "markdown": "The message from the future is enough [1].",
    },
}
GIVEUP_ANSWER = {
    "spoken": "I cannot tell which film this is from the sources; please name it.",
    "blocks": [
        {"type": "text", "markdown": "The sources do not tell which film this is; please name it."}
    ],
    "document": {
        "title": "Unknown",
        "subtitle": "",
        "hero_image": "frame",
        "markdown": "The sources do not tell.",
    },
}
FOLLOWUP = "I mean this episode, it continues the 2010 episode"
NO_DEICTIC_FOLLOWUP = "does the message from the future stop the replicators"


def echo_thread(messages):
    """The resolver that echoes what it was given: the earlier question of the thread under the screen title, so
    the test sees both what the merge had to work with and what the planner and the writer then get."""
    lines = messages[1]["content"].splitlines()
    earlier = next((line[3:] for line in lines if line.startswith("Q: ")), "")
    asked = lines[0].removeprefix("Question: ")
    film = next((line[6:] for line in lines if line.startswith("Film: ")), "")
    return json.dumps(
        {
            "about_screen": True,
            "confidence": 0.9,
            "question": f"{'In ' + film + ', ' if film else ''}{earlier or asked}",
            "subject": film,
            "related": ["Stargate SG-1: Continuity (2010)"],
            "asks_future": True,
        }
    )


PLAIN_ANSWER = {
    "spoken": "Its engineers built it, and the harbour had ferries long before the bridge.",
    "blocks": [{"type": "text", "markdown": "Its engineers built it."}],
    "document": {
        "title": "The harbour bridge",
        "subtitle": "",
        "hero_image": "frame",
        "markdown": "Its engineers built it.",
    },
}


class ResolveWorld(World):
    """The research World with a search that answers only the queries holding its `marker`, with the plot page of
    the episode behind them."""

    marker = "stargate"

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/search":
            host = request.headers.get("host", request.url.host)
            url = f"{request.url.scheme}://{host}{request.url.raw_path.decode()}"
            self.requests.append(url)
            self.headers[url] = request.headers
            category = request.url.params.get("categories")
            query = (request.url.params.get("q") or "").casefold()
            results = (
                []
                if category == "images" or self.marker not in query
                else [
                    {
                        "url": PLOT_URL,
                        "title": "2001 (Stargate SG-1)",
                        "content": "A message from the future stops the Replicators.",
                    }
                ]
            )
            return httpx.Response(200, json={"results": results})
        host = request.headers.get("host", request.url.host)
        if host == "wiki.example" and request.url.path == "/2001":
            return httpx.Response(
                200, text=PLOT_HTML, headers={"content-type": "text/html; charset=utf-8"}
            )
        return super().handle(request)


@pytest.fixture
def resolve_world(env, monkeypatch):
    return ResolveWorld(env, monkeypatch)


def seed_catalogue(env, cast=None):
    cast = CAST if cast is None else cast
    env.svc.db.execute(
        "INSERT OR REPLACE INTO film_episode_lists"
        "(title_id,fetched_ms,ok_ms,episode_count,error,cast_json) VALUES(?,?,?,?,'',?)",
        ["tt0204993", 1000, 1000, 0, json.dumps(cast)],
    )


def searched(world) -> list[str]:
    out = []
    for url in world.requests:
        if "/search" in url and "categories=general" in url:
            out.append(parse_qs(urlsplit(url).query).get("q", [""])[0])
    return out


async def test_the_resolved_question_is_searched_under_its_own_name(env, resolve_world):
    resolve_world.resolve_reply = json.dumps(RESOLVED)
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["2001 episode plot ending", "sequel 2010 Continuity"]
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done" and view["mode"] == "accurate"
    resolve_prompt = resolve_world.messages_of["resolve"][1]["content"]
    assert QUESTION in resolve_prompt and "Film: Stargate SG-1" in resolve_prompt
    plan_prompt = resolve_world.messages_of["plan"][1]["content"]
    assert "Film: Stargate SG-1" in plan_prompt and "Position: 14:08 (paused)" in plan_prompt
    assert "Stargate SG-1 S05E10 2001" in plan_prompt
    assert "will the message from the future eventually be enough" in plan_prompt
    assert "Question: In Stargate SG-1" in resolve_world.messages_of["write"][1]["content"]
    assert (
        env.svc.db.one("SELECT raw_question FROM research_tasks WHERE id=?", [int(view["id"])])[
            "raw_question"
        ]
        == QUESTION
    )
    queries = searched(resolve_world)
    assert queries and all("Stargate SG-1" in q for q in queries)
    assert any("2010" in q or "sequel" in q for q in queries)
    write_prompt = resolve_world.messages_of["write"][1]["content"]
    assert "Film: Stargate SG-1" in write_prompt
    assert research.ASKS_FUTURE_NOTE in write_prompt
    answer = view["answer"]
    assert not research.is_giveup(answer)
    text = next(b["markdown"] for b in answer["blocks"] if b["type"] == "text")
    assert "[1]" in text
    links = next(b["items"] for b in answer["blocks"] if b["type"] == "links")
    assert links[0]["url"].endswith("/2001")
    spoilers = [b for b in answer["blocks"] if b["type"] == "spoiler"]
    assert spoilers and "Continuity" in spoilers[0]["markdown"]
    assert "Continuity" not in answer["spoken"] + text + answer["document"]["markdown"]


async def test_no_screen_means_no_resolve_call(env, resolve_world):
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    view = await finished(env, (await ask(env, "how do I descale a kettle"))["id"])
    assert view["status"] == "done"
    assert "resolve" not in resolve_world.messages_of


async def test_a_resolver_that_answers_no_json_still_uses_a_paused_film(env, resolve_world):
    resolve_world.resolve_reply = "sorry, that is not JSON"
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    assert any(s["text"].startswith("Resolved the question:") for s in view["steps"])
    plan_prompt = resolve_world.messages_of["plan"][1]["content"]
    assert "Film: Stargate SG-1" in plan_prompt
    queries = searched(resolve_world)
    assert queries and all("Stargate SG-1" in q for q in queries)


async def test_a_give_up_answer_is_searched_again_and_never_cached(env, resolve_world):
    resolve_world.marker = "never"
    # the give-up round searches the film only for a question about it (UTB-1243 review), so the resolver
    # has to say so for this question
    resolve_world.resolve_reply = json.dumps(RESOLVED)
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(GIVEUP_ANSWER)]
    first = await finished(env, (await ask(env, QUESTION))["id"])
    assert first["status"] == "done"
    assert resolve_world.kinds().count("write") == env.cfg.research.accurate_rounds
    assert [s["text"] for s in first["steps"]].count(research.GIVEUP_STEP) == (
        env.cfg.research.accurate_rounds - 1
    )
    stored = json.loads(
        env.svc.db.one("SELECT answer FROM research_tasks WHERE id=?", [int(first["id"])])["answer"]
    )
    assert stored.get(research.GIVEUP_KEY) is True
    second = await finished(env, (await ask(env, QUESTION))["id"])
    assert second["cached"] is False
    assert resolve_world.kinds().count("write") == 2 * env.cfg.research.accurate_rounds


async def test_a_second_round_starts_when_the_first_found_nothing(env, resolve_world):
    resolve_world.marker = "episode guide"
    resolve_world.resolve_reply = json.dumps(RESOLVED)
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(GIVEUP_ANSWER), json.dumps(SG_ANSWER)]
    resolve_world.queries = ["the message from the future"]
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    assert resolve_world.kinds().count("write") == 2
    answer = view["answer"]
    assert not research.is_giveup(answer)
    links = next(b["items"] for b in answer["blocks"] if b["type"] == "links")
    assert links[0]["url"].endswith("/2001")
    wider = searched(resolve_world)[len(resolve_world.queries) :]
    assert any("wiki" in q for q in wider) and any("episode guide" in q for q in wider)


async def test_the_episode_fields_of_the_kept_list_join_the_context(env, resolve_world):
    resolve_world.resolve_reply = json.dumps(RESOLVED)
    for season, episode, name in ((5, 9, "Loss"), (5, 10, "2001"), (5, 11, "Haunts")):
        env.svc.db.execute(
            "INSERT INTO film_episodes(title_id,season,episode,name) VALUES(?,?,?,?)",
            ["tt0204993", season, episode, name],
        )
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    prompt = resolve_world.messages_of["write"][1]["content"]
    assert "Season: 5" in prompt and "Episode: 10" in prompt
    assert "Episode name: 2001" in prompt
    assert "Previous episode: S05E09 Loss" in prompt
    assert "Next episode: S05E11 Haunts" in prompt


async def test_a_real_tv_film_id_and_a_source_key_get_the_episode_lines(env, resolve_world):
    resolve_world.resolve_reply = json.dumps(RESOLVED)
    for season, episode, name in ((5, 9, "Loss"), (5, 10, "2001"), (5, 11, "Haunts")):
        env.svc.db.execute(
            "INSERT INTO film_episodes(title_id,season,episode,name) VALUES(?,?,?,?)",
            ["tt0204993", season, episode, name],
        )
    await with_tv(env, SG1_BY_KEY)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    prompt = resolve_world.messages_of["write"][1]["content"]
    assert "Season: 5" in prompt and "Episode: 10" in prompt
    assert "Episode name: 2001" in prompt
    assert "Previous episode: S05E09 Loss" in prompt
    assert "Next episode: S05E11 Haunts" in prompt


async def test_a_follow_up_carries_the_earlier_question_and_the_screen(env, resolve_world):
    resolve_world.resolve_reply = echo_thread
    resolve_world.marker = "never"
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(GIVEUP_ANSWER)]
    resolve_world.queries = ["the message from the future"]
    first = await finished(env, (await ask(env, QUESTION))["id"])
    assert first["status"] == "done" and research.is_giveup(first["answer"])
    resolve_world.marker = "stargate"
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    second = await finished(env, (await ask(env, FOLLOWUP, parent_id=int(first["id"])))["id"])
    assert second["status"] == "done"
    resolve_prompt = resolve_world.messages_of["resolve"][1]["content"]
    assert "Earlier in this conversation" in resolve_prompt
    assert QUESTION in resolve_prompt
    assert "Film: Stargate SG-1" in resolve_prompt
    resolved = f"In Stargate SG-1, {QUESTION}"
    for kind in ("plan", "write"):
        assert f"Question: {resolved}" in resolve_world.messages_of[kind][1]["content"]
    queries = searched(resolve_world)
    assert queries and all("Stargate SG-1" in q for q in queries)
    answer = second["answer"]
    assert not research.is_giveup(answer)
    links = next(b["items"] for b in answer["blocks"] if b["type"] == "links")
    assert links[0]["url"].endswith("/2001")


async def test_a_follow_up_inherits_the_screen_of_its_thread(env, resolve_world):
    resolve_world.marker = "never"
    resolve_world.queries = ["the message from the future"]
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(GIVEUP_ANSWER)]
    first = await finished(env, (await ask(env, QUESTION))["id"])
    assert first["status"] == "done" and research.is_giveup(first["answer"])
    asked = len(searched(resolve_world))
    resolve_world.marker = "stargate"
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["does the message stop the replicators"]
    second = await finished(
        env, (await ask(env, NO_DEICTIC_FOLLOWUP, parent_id=int(first["id"])))["id"]
    )
    assert second["status"] == "done"
    plan_prompt = resolve_world.messages_of["plan"][1]["content"]
    assert "Film: Stargate SG-1" in plan_prompt
    assert "Position: 14:08 (paused)" in plan_prompt
    queries = searched(resolve_world)[asked:]
    assert queries and all("Stargate SG-1" in q for q in queries)
    assert not research.is_giveup(second["answer"])


async def test_the_inherited_screen_is_found_anywhere_in_the_chain(env, resolve_world):
    """The rule is any turn of the chain, not only the parent: the parent turn had no screen of its own (the TV
    had gone away), so the screen of the turn before it is what the follow-up inherits."""
    resolve_world.marker = "never"
    resolve_world.queries = ["the message from the future"]
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(GIVEUP_ANSWER)]
    first = await finished(env, (await ask(env, QUESTION))["id"])
    assert first["status"] == "done" and research.is_giveup(first["answer"])
    _, client = await tv(env)
    await client.post("/v1/device/screen", json={"screen": "away"})
    resolve_world.replies = [json.dumps(PLAIN_ANSWER)]
    middle = await finished(
        env, (await ask(env, "who built the harbour bridge", parent_id=int(first["id"])))["id"]
    )
    assert middle["status"] == "done" and not research.is_giveup(middle["answer"])
    row = env.svc.db.one("SELECT screen FROM research_tasks WHERE id=?", [int(middle["id"])])
    assert json.loads(row["screen"]) == {}
    await with_tv(env, SG1)
    resolve_world.marker = "stargate"
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["does the message stop the replicators"]
    asked = len(searched(resolve_world))
    last = await finished(
        env, (await ask(env, NO_DEICTIC_FOLLOWUP, parent_id=int(middle["id"])))["id"]
    )
    assert last["status"] == "done"
    assert "Film: Stargate SG-1" in resolve_world.messages_of["plan"][1]["content"]
    queries = searched(resolve_world)[asked:]
    assert queries and all("Stargate SG-1" in q for q in queries)
    assert not research.is_giveup(last["answer"])


async def test_a_follow_up_with_no_screen_still_merges_the_thread(env, resolve_world):
    resolve_world.resolve_reply = echo_thread
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    first = await finished(env, (await ask(env, "who built the harbour bridge"))["id"])
    assert first["status"] == "done"
    second = await finished(env, (await ask(env, FOLLOWUP, parent_id=int(first["id"])))["id"])
    assert second["status"] == "done"
    resolve_prompt = resolve_world.messages_of["resolve"][1]["content"]
    assert "who built the harbour bridge" in resolve_prompt
    assert "Film:" not in resolve_prompt
    assert resolve_world.messages_of["plan"][1]["content"].splitlines()[0] == (
        "Question: who built the harbour bridge"
    )


async def test_a_follow_up_inherits_a_screen_a_turn_described(env, resolve_world):
    resolve_world.resolve_reply = json.dumps(RESOLVED)
    resolve_world.marker = "stargate"
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["the message from the future"]
    first = await finished(env, (await ask(env, QUESTION))["id"])
    assert first["status"] == "done" and not research.is_giveup(first["answer"])
    assert env.svc.db.one("SELECT scene FROM research_tasks WHERE id=?", [int(first["id"])])[
        "scene"
    ]
    asked = len(searched(resolve_world))
    resolve_world.resolve_reply = None
    resolve_world.queries = ["does the message stop the replicators"]
    second = await finished(
        env, (await ask(env, NO_DEICTIC_FOLLOWUP, parent_id=int(first["id"])))["id"]
    )
    assert second["status"] == "done"
    queries = searched(resolve_world)[asked:]
    assert queries and all("Stargate SG-1" in q for q in queries)


def test_the_resolver_merges_the_thread_and_the_planner_uses_the_resolved_question():
    assert "Earlier in this conversation" in research.RESOLVE_SYSTEM
    assert "the earlier unanswered question restated" in research.RESOLVE_SYSTEM
    assert "one self-contained question naming the title and the episode" in research.RESOLVE_SYSTEM
    assert "never the follow-up alone" in research.RESOLVE_SYSTEM
    assert "question's own words" not in research.PLAN_SYSTEM
    assert "from the resolved question" in research.PLAN_SYSTEM


def test_a_stored_give_up_answer_is_the_one_a_follow_up_asks_again():
    assert research.stored_giveup(json.dumps({**SG_ANSWER, research.GIVEUP_KEY: True}))
    assert not research.stored_giveup(json.dumps(SG_ANSWER))
    assert not research.stored_giveup(None)
    assert not research.stored_giveup("not json")
    assert not research.stored_giveup("[]")


def test_wider_queries_name_the_series_episode_wiki_guide_and_related():
    queries = wider_queries(SG1, "Stargate SG-1 S05E10 2001", ["Stargate SG-1: Continuity (2010)"])
    assert queries[0] == "Stargate SG-1 S05E10 2001"
    assert any(q.endswith("wiki") for q in queries)
    assert any(q.endswith("episode guide") for q in queries)
    assert any("Continuity" in q for q in queries)
    assert wider_queries({}, "", []) == []


def test_a_give_up_answer_is_the_one_that_defers_to_the_viewer():
    assert research.is_giveup(
        {
            "spoken": "The sources do not tell.",
            "blocks": [{"type": "text", "markdown": "Please name the film."}],
        }
    )
    assert not research.is_giveup(SG_ANSWER)


def test_the_prompts_never_tell_the_model_to_give_up_or_to_ask_the_viewer():
    assert "every query names it" in research.PLAN_SYSTEM
    assert "Never ask the viewer to name" in research.WRITE_SYSTEM
    assert "say so when they do not tell" not in research.WRITE_SYSTEM
    found = research.Found()
    accurate = research._write_prompt("q", "", None, found)
    quick = research._write_prompt("q", "", None, found, quick=True)
    assert "answer from the context only" not in accurate
    assert "Never ask the viewer to name the film" in accurate
    assert "answer from the context only and say so" in quick


async def test_one_accurate_round_is_the_whole_budget(env, resolve_world):
    resolve_world.marker = "never"
    env.cfg.research.accurate_rounds = 1
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(GIVEUP_ANSWER)]
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert resolve_world.kinds().count("write") == 1
    assert research.GIVEUP_STEP not in [s["text"] for s in view["steps"]]
    stored = json.loads(
        env.svc.db.one("SELECT answer FROM research_tasks WHERE id=?", [int(view["id"])])["answer"]
    )
    assert stored.get(research.GIVEUP_KEY) is True


async def test_a_resolver_that_is_down_keeps_the_old_gate(env, resolve_world, monkeypatch):
    from utubot.llm import LLMError

    real = resolve_world.chat

    async def resolve_down(task, messages, **kwargs):
        if messages[0]["content"].startswith("The viewer is watching"):
            raise LLMError("down")
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", resolve_down)
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["bridge history"]
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    assert "Film: Stargate SG-1" not in resolve_world.messages_of["plan"][1]["content"]
    assert searched(resolve_world) == ["bridge history"]


async def test_a_kit_for_kid_repair_is_kept_with_its_changed_word_and_confidence(
    env, resolve_world
):
    seed_catalogue(env)
    resolve_world.resolve_reply = json.dumps(KIT_RESOLVED)
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["Stargate SG-1 Kid spy"]
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    steps = [s["text"] for s in view["steps"]]
    assert "Heard: Is Kit a spy?" in steps
    assert f"Understood as: {KID_QUESTION[: research.SHORT_MAX_CHARS]}" in steps
    assert f"Question: {KID_QUESTION}" in resolve_world.messages_of["write"][1]["content"]
    parsed = research.parse_resolution(json.dumps(KIT_RESOLVED), SG1)
    assert parsed.changed == [["Kit", "Kid"]]
    assert parsed.confidence == 0.7


async def test_an_unusable_reply_keeps_the_question_as_heard(env, resolve_world):
    resolve_world.resolve_reply = "sorry, that is not JSON"
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["Stargate SG-1 spy"]
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    assert "Question: Is Kit a spy?" in resolve_world.messages_of["plan"][1]["content"]
    steps = [s["text"] for s in view["steps"]]
    assert not any(s.startswith("Heard:") or s.startswith("Understood as:") for s in steps)
    empty = research.parse_resolution(
        json.dumps({"about_screen": True, "question": "", "confidence": 0.2}), SG1
    )
    assert empty.question == "" and empty.changed == [] and empty.confidence == 0.2


def test_confidence_is_clamped_and_nan_is_zero():
    def parsed(confidence):
        return research.parse_resolution(
            {"question": "Is Kid a spy?", "confidence": confidence}, SG1
        )

    assert parsed(2.0).confidence == 1.0
    assert parsed(-0.5).confidence == 0.0
    assert parsed(float("nan")).confidence == 0.0
    assert parsed(float("inf")).confidence == 0.0
    assert parsed(float("-inf")).confidence == 0.0
    assert parsed(True).confidence == 0.0
    assert parsed("high").confidence == 0.0
    assert parsed(None).confidence == 0.0
    assert research.parse_resolution({"question": "Is Kid a spy?"}, SG1).confidence == 1.0


def test_a_dropped_malformed_changed_pair():
    doc = {
        "question": "Is Kid a spy?",
        "confidence": 0.7,
        "changed": [
            ["Kit", "Kid"],
            ["only"],
            ["Kit", 3],
            "bad",
            ["Kit", "Kid", "extra"],
            ["K" * 200, "Kid"],
        ],
    }
    got = research.parse_resolution(json.dumps(doc), SG1)
    assert got.changed == [["Kit", "Kid"], ["K" * research.SHORT_MAX_CHARS, "Kid"]]


async def test_the_resolver_prompt_has_the_cast(env, resolve_world):
    seed_catalogue(env)
    resolve_world.resolve_reply = json.dumps(KIT_RESOLVED)
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["Stargate SG-1 Kid spy"]
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    prompt = resolve_world.messages_of["resolve"][1]["content"]
    assert (
        "Cast and characters of this title: "
        + research.cast_line(CAST, env.cfg.research.scene_cast_max)
        in prompt
    )
    assert "misheard name" in research.RESOLVE_SYSTEM
    assert '"changed"' in research.RESOLVE_SYSTEM
    assert "Never ask the viewer to clarify" in research.RESOLVE_SYSTEM


async def test_a_real_name_the_repair_leaves_alone_is_not_announced(env, resolve_world):
    seed_catalogue(env)
    kept = "In Stargate SG-1 S05E10, is Zara a spy?"
    resolve_world.resolve_reply = json.dumps(
        {
            "about_screen": True,
            "confidence": 0.9,
            "question": kept,
            "subject": "Stargate SG-1 S05E10",
            "related": [],
            "asks_future": False,
            "changed": [],
        }
    )
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["Stargate SG-1 Zara spy"]
    view = await finished(env, (await ask(env, "Is Zara a spy?"))["id"])
    assert view["status"] == "done"
    assert "Zara" in resolve_world.messages_of["plan"][1]["content"]
    assert f"Question: {kept}" in resolve_world.messages_of["plan"][1]["content"]
    steps = [s["text"] for s in view["steps"]]
    assert not any(s.startswith("Heard:") or s.startswith("Understood as:") for s in steps)


async def test_a_failed_resolver_keeps_the_question_and_says_so(env, resolve_world, monkeypatch):
    from utubot.llm import LLMError

    real = resolve_world.chat

    async def resolve_down(task, messages, **kwargs):
        if messages[0]["content"].startswith("The viewer is watching"):
            raise LLMError("down")
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", resolve_down)
    seed_catalogue(env)
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["Stargate SG-1 spy"]
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    steps = [s["text"] for s in view["steps"]]
    assert research.INTERPRET_FAILED_STEP in steps
    assert "Question: Is Kit a spy?" in resolve_world.messages_of["plan"][1]["content"]


async def test_a_low_confidence_repair_tells_the_writer_to_say_what_it_understood_and_never_to_ask(
    env, resolve_world
):
    seed_catalogue(env)
    resolve_world.resolve_reply = json.dumps({**KIT_RESOLVED, "confidence": 0.4})
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["Stargate SG-1 Kid spy"]
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    note = research.LOW_CONFIDENCE_NOTE.format(heard="Is Kit a spy?", meant=KID_QUESTION)
    write_prompt = resolve_world.messages_of["write"][1]["content"]
    assert note in write_prompt
    assert "never ask the viewer a question back" in research.LOW_CONFIDENCE_NOTE
    assert "what you need to be sure" not in research.LOW_CONFIDENCE_NOTE
    assert note not in resolve_world.messages_of["plan"][1]["content"]


async def test_a_confident_repair_adds_no_note(env, resolve_world):
    seed_catalogue(env)
    resolve_world.resolve_reply = json.dumps(KIT_RESOLVED)
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["Stargate SG-1 Kid spy"]
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    note = research.LOW_CONFIDENCE_NOTE.format(heard="Is Kit a spy?", meant=KID_QUESTION)
    write_prompt = resolve_world.messages_of["write"][1]["content"]
    assert note not in write_prompt
    assert "which is a guess" not in write_prompt
    steps = [s["text"] for s in view["steps"]]
    assert "Heard: Is Kit a spy?" in steps


async def test_a_repaired_question_naming_a_cast_member_is_about_the_screen(env, resolve_world):
    seed_catalogue(env, cast=["Amanda Tapping (Samantha Carter)"])
    resolve_world.resolve_reply = json.dumps(
        {
            "about_screen": False,
            "confidence": 0.9,
            "question": "Is Carter a spy?",
            "subject": "",
            "related": [],
            "asks_future": False,
            "changed": [["Kit", "Carter"]],
        }
    )
    await with_tv(env, SG1)
    resolve_world.replies = [json.dumps(SG_ANSWER)]
    resolve_world.queries = ["Stargate SG-1 Carter spy"]
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    plan_prompt = resolve_world.messages_of["plan"][1]["content"]
    assert "Film: Stargate SG-1" in plan_prompt
    assert "Question: Is Carter a spy?" in plan_prompt
    assert research.names_cast_of("Is Carter a spy?", ["Amanda Tapping (Samantha Carter)"])


def test_a_title_word_in_a_cast_name_matches_only_as_a_whole_word():
    cast = ["Amanda Tapping (Samantha Carter)", "Kid (Kid)"]
    assert research.names_cast_of("Is Carter a spy?", cast)
    assert research.names_cast_of("is carter a spy?", cast)
    assert not research.names_cast_of("Is Carterman a spy?", cast)
    assert not research.names_cast_of("Is cart a spy?", cast)
    assert not research.names_cast_of("Is Kid a spy?", cast)
    assert research.MIN_CAST_NAME_CHARS == 4
