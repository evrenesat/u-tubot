"""Research scene understanding: a scene brief before the search names the characters in the title on screen, and a
vague follow-up in the window links to the last question on the same title. Synthetic fixtures only, no network."""

from __future__ import annotations

import json

from tests.test_research import PAGE_URL, ask, finished, with_tv, world  # noqa: F401
from utubot.research import (
    CANCELLED,
    SCENE_CAST_RULE,
    SPOILER_BLOCK_NOTE,
    cast_line,
    is_vague,
    screen_names,
    synopsis_of,
    with_screen_names,
)

SERIES = {
    "screen": "film",
    "film": {
        "id": "imdb:tt9999",
        "name": "Blade Runner 2099",
        "stream_url": "https://films.example/br.mp4",
        "season": 1,
        "episode": 3,
        "subtitles_near": [
            {"t_s": 71.0, "text": "Whigham: Where were you last night?"},
            {"t_s": 73.0, "text": "Stranger: Nowhere I want to go back to."},
        ],
    },
    "position_s": 73.4,
}
SCENE = "Title: Blade Runner 2099 S01E03. Shea Whigham plays the detective."

SG1 = {
    "screen": "film",
    "title": "Stargate SG-1 · S05E10 · 2001",
    "film": {
        "id": "imdb:tt0204993:S5E10",
        "name": "Stargate SG-1",
        "stream_url": "https://films.example/sg1.mp4",
        "season": 5,
        "episode": 10,
        "subtitles_near": [{"t_s": 840.0, "text": "Kid: I am not a spy."}],
    },
    "position_s": 848.0,
    "paused": True,
}
CAST = [
    "Christopher Judge (Teal'c)",
    "Richard Dean Anderson (Jack O'Neill)",
    "Amanda Tapping (Samantha Carter)",
]
AFTER = "Kid is revealed to be a spy."
SYNOPSIS = "The team meets Kid early in the episode. Later, " + AFTER


def seed_catalogue(env, title_id="tt0204993", cast=None, episodes=None):
    cast = CAST if cast is None else cast
    episodes = [(5, 10, "2001", SYNOPSIS)] if episodes is None else episodes
    env.svc.db.execute(
        "INSERT OR REPLACE INTO film_episode_lists"
        "(title_id,fetched_ms,ok_ms,episode_count,error,cast_json) VALUES(?,?,?,?,'',?)",
        [title_id, 1000, 1000, len(episodes), json.dumps(cast)],
    )
    for season, episode, name, synopsis in episodes:
        env.svc.db.execute(
            "INSERT OR REPLACE INTO film_episodes"
            "(title_id,season,episode,name,synopsis) VALUES(?,?,?,?,?)",
            [title_id, season, episode, name, synopsis],
        )


def resolver_reply(question="Is Kid a spy in Stargate SG-1 S05E10?"):
    return json.dumps(
        {
            "about_screen": True,
            "confidence": 0.9,
            "question": question,
            "subject": "Stargate SG-1 S05E10",
            "related": [],
            "asks_future": False,
        }
    )


def spoiler_reply(text_markdown, document_markdown):
    return json.dumps(
        {
            "spoken": "Kid is a character in this episode.",
            "blocks": [
                {"type": "text", "markdown": text_markdown},
                {"type": "spoiler", "warning": "What happens later", "markdown": AFTER},
                {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
            ],
            "document": {
                "title": "Kid",
                "subtitle": "",
                "hero_image": "frame",
                "markdown": document_markdown,
            },
        }
    )


OTHER_SERIES = {
    "screen": "film",
    "film": {
        "id": "imdb:tt1111",
        "name": "Another film",
        "stream_url": "https://films.example/x.mp4",
    },
    "position_s": 10,
}


async def test_the_scene_brief_names_the_title_and_the_actor_is_searched_in_this_title(
    env,
    world,  # noqa: F811
):
    await with_tv(env, SERIES)
    world.vision_reply = "A man in a grey coat. The caption reads Shea Whigham."
    world.queries = ["Shea Whigham"]
    world.scene_reply = "Title: Blade Runner 2099 S01E03. Shea Whigham plays the detective Ray Lambert in this series."
    view = await finished(env, (await ask(env, "Who is this guy?"))["id"])
    assert view["status"] == "done"
    assert world.kinds() == ["vision", "scene", "plan", "write"]
    plan_prompt = world.messages_of["plan"][1]["content"]
    assert "Scene brief" in plan_prompt and "Ray Lambert in this series" in plan_prompt
    assert "Blade Runner 2099" in plan_prompt
    searching = [s["text"] for s in view["steps"] if s["text"].startswith("Searching: ")]
    assert searching == ["Searching: Blade Runner 2099 Shea Whigham S01E03"]
    write_prompt = world.messages_of["write"][1]["content"]
    assert "Ray Lambert in this series" in write_prompt
    assert "the title the context names, never one" in world.messages_of["write"][0]["content"]


async def test_a_failed_scene_brief_keeps_the_answer_and_says_so(env, world, monkeypatch):  # noqa: F811
    from utubot.llm import LLMError

    await with_tv(env, SERIES)
    real = world.chat

    async def scene_down(task, messages, **kwargs):
        if messages[0]["content"].startswith("You write a short scene brief"):
            raise LLMError("down")
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", scene_down)
    view = await finished(env, (await ask(env, "Who is this guy?"))["id"])
    assert view["status"] == "done"
    assert "The scene could not be described" in [s["text"] for s in view["steps"]]


async def test_a_vague_follow_up_in_the_window_resolves_to_the_last_question_on_the_title(
    env,
    world,  # noqa: F811
):
    await with_tv(env, SERIES)
    first = await finished(env, (await ask(env, "Who is the man in the grey coat?"))["id"])
    second = await ask(env, "What is the role of this guy on the series, on this story?")
    view = await finished(env, second["id"])
    assert view["parent_id"] == first["id"]
    assert view["session_id"] == second["session_id"]
    prompt = world.messages_of["write"][1]["content"]
    assert "Q: Who is the man in the grey coat?" in prompt
    assert "Scene: Title: Blade Runner 2099 S01E03" in prompt


async def test_a_vague_question_outside_the_window_or_on_another_title_stands_alone(
    env,
    world,  # noqa: F811
):
    await with_tv(env, SERIES)
    first = await finished(env, (await ask(env, "Who is the man in the grey coat?"))["id"])
    env.svc.db.execute(
        "UPDATE research_tasks SET created_at=created_at-? WHERE id=?",
        [env.cfg.research.followup_window_min * 60 + 5, int(first["id"])],
    )
    late = await finished(env, (await ask(env, "Why is this guy so calm?"))["id"])
    assert late["parent_id"] is None
    await with_tv(env, OTHER_SERIES)
    other = await finished(env, (await ask(env, "Why is this guy so calm?"))["id"])
    assert other["parent_id"] is None


async def test_a_cancelled_question_is_neither_a_parent_nor_known_words(env, world):  # noqa: F811
    await with_tv(env, SERIES)
    env.svc.research._queue = None
    first = int((await ask(env, "Who is the man in the grey coat?"))["id"])
    res = await env.client.post(f"/v1/me/research/{first}/cancel")
    assert res.status_code == 200 and res.json()["status"] == CANCELLED
    second = int((await ask(env, "Who is he?"))["id"])
    row = env.svc.db.one("SELECT parent_id FROM research_tasks WHERE id=?", [second])
    assert row["parent_id"] is None, "the cancelled question parents nothing"
    whole = env.svc.db.one("SELECT * FROM research_tasks WHERE id=?", [second])
    assert "grey coat" not in env.svc.research.known_words(whole)
    # a turn that does follow a cancelled one carries no words of it either
    env.svc.db.execute("UPDATE research_tasks SET scene=? WHERE id=?", [SCENE, first])
    child = int((await ask(env, "And the score?", parent_id=first))["id"])
    turn = env.svc.db.one("SELECT * FROM research_tasks WHERE id=?", [child])
    assert "grey coat" not in env.svc.research.known_words(turn)
    assert "grey coat" not in env.svc.research.conversation(turn)
    assert env.svc.research.thread_about_screen(turn) is False


async def test_a_cancelled_turn_in_the_middle_of_a_thread_is_skipped(env, world):  # noqa: F811
    await with_tv(env, SERIES)
    first = int(
        (await finished(env, (await ask(env, "Who is the man in the grey coat?"))["id"]))["id"]
    )
    env.svc.research._queue = None
    middle = int((await ask(env, "Why is he calm?", parent_id=first))["id"])
    res = await env.client.post(f"/v1/me/research/{middle}/cancel")
    assert res.status_code == 200 and res.json()["status"] == CANCELLED
    last = int((await ask(env, "And the score?", parent_id=middle))["id"])
    turn = env.svc.db.one("SELECT * FROM research_tasks WHERE id=?", [last])
    conversation = env.svc.research.conversation(turn)
    assert "Who is the man in the grey coat?" in conversation
    assert "Why is he calm?" not in conversation
    words = env.svc.research.known_words(turn)
    assert "grey coat" in words
    assert "calm" not in words


async def test_an_explicit_question_is_not_linked_even_inside_the_window(env, world):  # noqa: F811
    await with_tv(env, SERIES)
    first = await finished(env, (await ask(env, "Who is the man in the grey coat?"))["id"])
    explicit = await finished(
        env, (await ask(env, "Who composed the score of the original film?"))["id"]
    )
    assert explicit["parent_id"] is None and first["id"] != explicit["id"]


async def test_a_vague_question_on_watch_along_never_links_to_a_normal_task_and_the_reverse(
    env,
    world,  # noqa: F811
):
    await with_tv(env, SERIES)
    normal = await finished(env, (await ask(env, "Who is the man in the grey coat?"))["id"])
    watch = env.svc.research.submit(
        "owner", "Why is this guy so calm?", "auto", None, no_future=True
    )
    watch_view = await finished(env, int(watch["id"]))
    assert watch_view["parent_id"] is None
    back = env.svc.research.submit("owner", "Why is this guy so calm?", "auto", None)
    back_view = await finished(env, int(back["id"]))
    assert back_view["parent_id"] == normal["id"]
    watch_again = env.svc.research.submit(
        "owner", "What does he want now?", "auto", None, no_future=True
    )
    assert (await finished(env, int(watch_again["id"])))["parent_id"] is None


async def test_a_vague_question_does_not_drag_in_an_answer_from_another_scene(
    env,
    world,  # noqa: F811
):
    await with_tv(env, SERIES)
    first = await finished(env, (await ask(env, "Who is the man in the grey coat?"))["id"])
    moved = dict(SERIES, position_s=SERIES["position_s"] + 600)
    await with_tv(env, moved)
    later = await finished(env, (await ask(env, "Why is this guy so calm?"))["id"])
    assert later["parent_id"] is None and later["id"] != first["id"]


def test_vague_questions_are_the_ones_with_an_open_subject():
    for vague in ["Why is he angry?", "Who is this guy?", "and what about her", "why?"]:
        assert is_vague(vague), vague
    for explicit in ["Who composed the score of the original film?", "When did the bridge open?"]:
        assert not is_vague(explicit), explicit


def test_the_query_names_the_title_and_episode_once():
    state = SERIES
    name, tag = screen_names(state)
    assert (name, tag) == ("Blade Runner 2099", "S01E03")
    assert with_screen_names("Shea Whigham", name, tag) == "Blade Runner 2099 Shea Whigham S01E03"
    assert with_screen_names("Blade Runner 2099 cast", name, tag) == "Blade Runner 2099 cast S01E03"
    assert screen_names({"title": "A video"}) == ("A video", "")


async def test_the_scene_brief_prompt_has_the_cast_and_the_episode_synopsis(
    env,
    world,  # noqa: F811
):
    seed_catalogue(env)
    world.resolve_reply = resolver_reply()
    world.scene_reply = (
        "Title: Stargate SG-1 S05E10 2001. Christopher Judge plays Teal'c in this title."
    )
    await with_tv(env, SG1)
    view = await finished(env, (await ask(env, "Is Kid a spy?"))["id"])
    assert view["status"] == "done"
    scene = world.messages_of["scene"]
    assert SCENE_CAST_RULE in scene[0]["content"]
    prompt = scene[1]["content"]
    assert (
        "Cast and characters of this title: " + cast_line(CAST, env.cfg.research.scene_cast_max)
        in prompt
    )
    assert "Episode synopsis" in prompt and SYNOPSIS in prompt
    assert SPOILER_BLOCK_NOTE in prompt
    assert (
        "Scene: Title: Stargate SG-1 S05E10 2001. Christopher Judge plays Teal'c in this title."
        in [s["text"] for s in view["steps"]]
    )


async def test_scene_cast_max_zero_leaves_the_cast_out(env, world):  # noqa: F811
    seed_catalogue(env)
    env.cfg.research.scene_cast_max = 0
    world.resolve_reply = resolver_reply()
    await with_tv(env, SG1)
    view = await finished(env, (await ask(env, "Is Kid a spy?"))["id"])
    assert view["status"] == "done"
    prompt = world.messages_of["scene"][1]["content"]
    assert "Cast and characters of this title:" not in prompt
    assert CAST[0] not in prompt
    assert SYNOPSIS in prompt


async def test_the_cast_is_cut_to_scene_cast_max(env, world):  # noqa: F811
    seed_catalogue(env)
    env.cfg.research.scene_cast_max = 2
    world.resolve_reply = resolver_reply()
    await with_tv(env, SG1)
    view = await finished(env, (await ask(env, "Is Kid a spy?"))["id"])
    assert view["status"] == "done"
    prompt = world.messages_of["scene"][1]["content"]
    assert "Cast and characters of this title: " + cast_line(CAST, 2) in prompt
    assert CAST[2] not in prompt
    assert cast_line(CAST, 1) == CAST[0]


def test_the_synopsis_is_the_episode_on_screen_and_cut_to_the_limit():
    episodes = [
        {"season": 1, "episode": 1, "name": "Pilot", "synopsis": "The pilot episode."},
        {"season": 1, "episode": 2, "name": "Two", "synopsis": "Kid is a spy in this episode."},
    ]
    assert synopsis_of(episodes, 1, 2, 600) == "Kid is a spy in this episode."
    assert synopsis_of(episodes, 1, 2, 10) == "Kid is a s"
    assert synopsis_of(episodes, 1, 3, 600) == ""
    assert synopsis_of(episodes, 2, 1, 600) == ""
    assert synopsis_of([], 1, 2, 600) == ""


async def test_watch_along_gets_the_cast_but_no_synopsis(env, world):  # noqa: F811
    seed_catalogue(env)
    world.resolve_reply = resolver_reply()
    await with_tv(env, SG1)
    watch = env.svc.research.submit("owner", "Is Kid a spy?", "auto", None, no_future=True)
    view = await finished(env, int(watch["id"]))
    assert view["status"] == "done"
    prompt = world.messages_of["scene"][1]["content"]
    assert "Cast and characters of this title:" in prompt
    assert CAST[0] in prompt
    assert "Episode synopsis" not in prompt
    assert SYNOPSIS not in prompt


async def test_a_series_with_no_cached_list_gets_the_brief_as_before(env, world):  # noqa: F811
    world.resolve_reply = resolver_reply()
    await with_tv(env, SG1)
    view = await finished(env, (await ask(env, "Is Kid a spy?"))["id"])
    assert view["status"] == "done"
    prompt = world.messages_of["scene"][1]["content"]
    assert "Cast and characters of this title:" not in prompt
    assert "Episode synopsis" not in prompt
    assert "Question: Is Kid a spy in Stargate SG-1 S05E10?" in prompt
    assert "Screen:\n" in prompt
    assert env.svc.research._catalogue_of(SG1) is None


async def test_a_title_not_a_series_gets_no_cast(env, world):  # noqa: F811
    seed_catalogue(env, title_id="tt9999")
    seed_catalogue(env, title_id="tt0204993")
    world.resolve_reply = resolver_reply("Who is this guy in Blade Runner 2099 S01E03?")
    await with_tv(env, SERIES)
    view = await finished(env, (await ask(env, "Who is this guy?"))["id"])
    assert view["status"] == "done"
    prompt = world.messages_of["scene"][1]["content"]
    assert "Cast and characters of this title:" not in prompt
    assert "Episode synopsis" not in prompt
    assert (
        env.svc.research._catalogue_of({"screen": "player", "film": {"id": "imdb:tt0204993:S5E10"}})
        is None
    )


async def test_a_synopsis_event_after_the_position_stays_out_of_text_blocks(
    env,
    world,  # noqa: F811
):
    seed_catalogue(env)
    world.resolve_reply = resolver_reply()
    world.scene_reply = "Title: Stargate SG-1 S05E10 2001. Kid appears in this episode."
    world.replies = [
        spoiler_reply(f"{AFTER} [1]", f"{AFTER} [1]"),
        spoiler_reply(
            "Kid is a character in this episode [1].",
            "Kid is a character in this episode [1].",
        ),
    ]
    await with_tv(env, SG1)
    view = await finished(env, (await ask(env, "Is Kid a spy?"))["id"])
    assert view["status"] == "done"
    answer = view["answer"]
    texts = [b["markdown"] for b in answer["blocks"] if b["type"] == "text"]
    assert texts and all(AFTER not in text for text in texts)
    assert AFTER not in answer["spoken"]
    assert AFTER not in answer["document"]["markdown"]
    spoilers = [b["markdown"] for b in answer["blocks"] if b["type"] == "spoiler"]
    assert spoilers == [AFTER]
    assert all(AFTER not in step["text"] for step in view["steps"])
    assert world.kinds().count("write") == 2
