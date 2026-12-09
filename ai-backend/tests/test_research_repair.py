"""Question repair (UTB-1094): a misheard word must not kill the answer. The recogniser gets the context as its prompt, an
interpret step maps a heard word to the thing on screen, the search keeps only results about the title on screen, and
the writer answers from the scene brief (with the spoiler rule). Synthetic fixtures only, no network."""

from __future__ import annotations

import json

from tests.test_research import (
    PAGE_URL,
    ask,
    finished,
    with_tv,
    world,  # noqa: F401  (the fixture)
)
from tests.test_speech import speech_cfg
from utubot.research import (
    Source,
    mentions_title,
    names_cast_of,
    parse_interpretation,
    synopsis_of,
)

CHILD_TITLE = "Stargate Synthetic SG-1"
EPISODE = {
    "screen": "film",
    "film": {
        "id": "imdb:tt9100001",
        "name": CHILD_TITLE,
        "stream_url": "https://films.example/sg.mp4",
        "season": 2,
        "episode": 20,
        "subtitles_near": [
            {"t_s": 28 * 60 + 46, "text": "Teal'c: The child is not who he seems."},
            {"t_s": 28 * 60 + 48, "text": "Daniel: Did the kid say where he came from?"},
        ],
    },
    "position_s": 28 * 60 + 48,
    "duration_s": 44 * 60 + 14,
}
CAST = ["Richard Dean Anderson", "Amanda Tapping", "Charlie Synthetic"]
CHARACTERS = {"Charlie Synthetic": "Charlie, the child"}


class Catalogue:
    """The cached episode list of the series on screen (`FilmEpisodes.list_of`), synthetic."""

    def __init__(self, cast=CAST, overview="Charlie is a child who is revealed late to be a spy."):
        self.cast = cast
        self.overview = overview

    def list_of(self, title_id):
        if title_id != "tt9100001":
            return None
        return {
            "cast": self.cast,
            "episodes": [
                {"season": 2, "episode": 20, "name": "Show and Tell", "overview": self.overview},
            ],
        }


def use_catalogue(env, monkeypatch, catalogue=None):
    monkeypatch.setattr(env.svc.research, "episodes", catalogue or Catalogue())


def interpret_reply(question, changed, confidence):
    return json.dumps({"question": question, "changed": changed, "confidence": confidence})


# ---- the interpret step ---------------------------------------------------------------------------


def test_a_kit_for_kid_repair_is_kept_with_its_changed_word_and_confidence():
    question, changed, confidence = parse_interpretation(
        interpret_reply("Is the child a spy?", [["Kit", "child"]], 0.82), "Is Kit a spy?"
    )
    assert question == "Is the child a spy?"
    assert changed == [["Kit", "child"]]
    assert confidence == 0.82


def test_an_unusable_repair_reply_keeps_the_question_as_heard_at_full_confidence():
    assert parse_interpretation("not json at all", "Is Kit a spy?") == ("Is Kit a spy?", [], 1.0)
    assert parse_interpretation({"question": "", "changed": []}, "Is Kit a spy?") == (
        "Is Kit a spy?",
        [],
        1.0,
    )


def test_a_confidence_outside_the_range_or_not_a_number_is_clamped_or_zero():
    assert parse_interpretation(interpret_reply("q", [], 7), "q")[2] == 1.0
    assert parse_interpretation(interpret_reply("q", [], "high"), "q")[2] == 0.0


async def test_the_interpret_call_sees_the_cast_and_the_subtitles_and_the_pipeline_uses_the_guess(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    use_catalogue(env, monkeypatch)
    await with_tv(env, EPISODE)
    world.interpret_reply = interpret_reply("Is the child a spy?", [["Kit", "child"]], 0.9)
    world.queries = ["Stargate Synthetic SG-1 child spy"]
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    assert "interpret" in world.kinds() and world.kinds()[0] == "interpret"
    prompt = world.messages_of["interpret"][1]["content"]
    assert "Raw question (as heard): Is Kit a spy?" in prompt
    assert "Charlie Synthetic" in prompt
    assert "Daniel: Did the kid say where he came from?" in prompt
    steps = [s["text"] for s in view["steps"]]
    assert "Heard: Is Kit a spy?" in steps
    assert "Understood as: Is the child a spy?" in steps
    assert world.messages_of["plan"][1]["content"].count("Is the child a spy?") == 1
    assert "Is Kit a spy?" not in world.messages_of["plan"][1]["content"].split("Context:")[0]


async def test_a_real_name_the_repair_leaves_alone_is_not_announced(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    use_catalogue(env, monkeypatch)
    await with_tv(env, EPISODE)
    world.interpret_reply = interpret_reply("Is Daniel a spy?", [], 0.95)
    view = await finished(env, (await ask(env, "Is Daniel a spy?"))["id"])
    steps = [s["text"] for s in view["steps"]]
    assert not any(s.startswith(("Heard:", "Understood as:")) for s in steps)


async def test_a_failed_repair_keeps_the_question_and_says_so(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    from utubot.llm import LLMError

    use_catalogue(env, monkeypatch)
    await with_tv(env, EPISODE)
    real = world.chat

    async def interpret_down(task, messages, **kwargs):
        if messages[0]["content"].startswith("You repair a viewer's spoken question"):
            raise LLMError("down")
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", interpret_down)
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    assert "The question could not be checked; using it as heard" in [
        s["text"] for s in view["steps"]
    ]


async def test_a_low_confidence_guess_tells_the_writer_to_say_what_it_understood(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    use_catalogue(env, monkeypatch)
    await with_tv(env, EPISODE)
    world.interpret_reply = interpret_reply("Is the child a spy?", [["Kit", "child"]], 0.3)
    await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    write_prompt = world.messages_of["write"][1]["content"]
    assert 'heard as "Is Kit a spy?" and is understood as "Is the child a spy?"' in write_prompt


# ---- search relevance and the title -----------------------------------------------------------------


def test_a_result_is_about_the_title_only_when_it_names_it():
    named = Source("Stargate Synthetic SG-1 episode guide", "https://a.example/x", "")
    unrelated = Source("Kit Harington", "https://b.example/y", "MI-5 actor")
    names = (CHILD_TITLE, "S02E20")
    assert mentions_title(named, names)
    assert not mentions_title(unrelated, names)


def test_a_missing_or_very_short_title_never_filters_a_result():
    assert mentions_title(Source("Anything", "https://a.example/x", ""), ("Ok", ""))
    assert mentions_title(Source("Anything", "https://a.example/x", ""), ("", ""))


async def test_irrelevant_results_are_discarded_and_the_answer_comes_from_the_scene_brief(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    use_catalogue(env, monkeypatch)
    await with_tv(env, EPISODE)
    world.interpret_reply = interpret_reply("Is the child a spy?", [["Kit", "child"]], 0.9)
    world.queries = ["Kit spy"]
    world.search_results = [
        {"url": "https://news.example/story", "title": "Kit Harington", "content": "MI-5 actor"},
    ]
    world.scene_reply = "Title: Stargate Synthetic SG-1 S02E20. Charlie Synthetic plays the child who is not what he seems."
    world.replies = [
        json.dumps(
            {
                "spoken": "Charlie is a child who is not what he seems.",
                "blocks": [{"type": "text", "markdown": "The scene shows Charlie, the child."}],
                "document": {
                    "title": "Charlie",
                    "subtitle": "The child",
                    "hero_image": "frame",
                    "markdown": "## What you're seeing\n\nCharlie, the child.",
                },
            }
        )
    ]
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    steps = [s["text"] for s in view["steps"]]
    assert "Set aside 1 results that do not mention the title" in steps
    assert "Found 0 results and 1 pictures" in steps
    write_prompt = world.messages_of["write"][1]["content"]
    assert "Kit Harington" not in write_prompt
    assert "Charlie Synthetic plays the child" in write_prompt


async def test_an_on_screen_search_query_carries_the_title(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    use_catalogue(env, monkeypatch)
    await with_tv(env, EPISODE)
    world.interpret_reply = interpret_reply("Is the child a spy?", [["Kit", "child"]], 0.9)
    world.queries = ["child spy"]
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    searching = [s["text"] for s in view["steps"] if s["text"].startswith("Searching: ")]
    assert searching and CHILD_TITLE in searching[0]


# ---- the scene brief: who is who, and the synopsis under the spoiler rule ----------------------------


async def test_the_scene_brief_has_the_cast_and_the_synopsis_for_the_writer(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    use_catalogue(env, monkeypatch)
    await with_tv(env, EPISODE)
    world.interpret_reply = interpret_reply("Is the child a spy?", [["Kit", "child"]], 0.9)
    world.scene_reply = "Title: Stargate Synthetic SG-1 S02E20. Charlie Synthetic plays the child."
    await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    scene = world.messages_of["scene"]
    assert "Charlie Synthetic" in scene[1]["content"]
    assert "Charlie is a child who is revealed late to be a spy." in scene[1]["content"]
    assert "may reveal later events" in scene[1]["content"]
    assert "Charlie Synthetic plays" in world.messages_of["write"][1]["content"]


def test_the_synopsis_is_the_episode_on_screen_and_cut_to_the_limit():
    episodes = [
        {"season": 2, "episode": 20, "overview": "x" * 900},
        {"season": 2, "episode": 21, "overview": "other"},
    ]
    assert synopsis_of(episodes, 2, 20, 600) == "x" * 600
    assert synopsis_of(episodes, 2, 99, 600) == ""


async def test_the_spoiler_question_gets_a_spoiler_block_with_the_neutral_warning(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    use_catalogue(env, monkeypatch)
    await with_tv(env, EPISODE)
    world.interpret_reply = interpret_reply("Is the child a spy?", [["Kit", "child"]], 0.9)
    world.replies = [
        json.dumps(
            {
                "spoken": "This depends on later events in the episode.",
                "blocks": [
                    {
                        "type": "spoiler",
                        "warning": "This depends on later events in the episode; tap to reveal",
                        "markdown": "Charlie is revealed to be a spy later in the episode.",
                    },
                    {
                        "type": "links",
                        "items": [
                            {"title": "Story", "url": PAGE_URL, "site": "example", "snippet": ""}
                        ],
                    },
                ],
                "document": {
                    "title": "Charlie",
                    "subtitle": "A spoiler",
                    "hero_image": "frame",
                    "markdown": "## Answer\n\nIt depends on later events.",
                },
            }
        )
    ]
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    kinds = [block["type"] for block in view["answer"]["blocks"]]
    assert "spoiler" in kinds
    spoiler = next(b for b in view["answer"]["blocks"] if b["type"] == "spoiler")
    assert spoiler["warning"] == "This depends on later events in the episode; tap to reveal"
    assert "revealed to be a spy" not in view["answer"]["spoken"]


async def test_a_scene_brief_is_never_answered_with_the_material_does_not_say(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    use_catalogue(env, monkeypatch)
    await with_tv(env, EPISODE)
    world.interpret_reply = interpret_reply("Is the child a spy?", [["Kit", "child"]], 0.9)
    world.queries = ["Stargate Synthetic SG-1 child spy"]
    world.search_results = [
        {"url": "https://news.example/story", "title": "Kit Harington", "content": "MI-5 actor"},
    ]
    world.scene_reply = "Title: Stargate Synthetic SG-1 S02E20. Charlie Synthetic plays the child."
    view = await finished(env, (await ask(env, "Is Kit a spy?"))["id"])
    assert view["status"] == "done"
    write_prompt = world.messages_of["write"][1]["content"]
    assert "Charlie Synthetic plays the child" in write_prompt
    assert "Kit Harington" not in write_prompt


# ---- the catalogue keeps the cast and the synopsis ---------------------------------------------------


async def test_the_series_list_keeps_the_cast_and_each_episode_synopsis(tmp_path):
    from tests.test_film_episodes import Clock, Meta, public
    from utubot.config import FilmsConfig
    from utubot.db import Database
    from utubot.film_episodes import FilmEpisodes

    database = Database(":memory:")
    meta = Meta(
        videos=[
            {
                "season": 1,
                "episode": 1,
                "name": "Pilot",
                "overview": "Charlie arrives.  Late reveal.",
            },
        ],
    )
    found = FilmEpisodes(
        database, FilmsConfig(meta_url="http://meta.test"), meta.transport(), public, Clock()
    )
    body = {
        "meta": {
            "id": "tt9000001",
            "cast": [{"name": "Amanda Tapping"}, "Charlie Synthetic"],
            "videos": meta.videos,
        }
    }

    async def fake_fetch(title_id):
        return body["meta"]

    found._fetch = fake_fetch
    assert await found.refresh("tt9000001") is True
    listed = found.list_of("tt9000001")
    assert listed["cast"] == ["Amanda Tapping", "Charlie Synthetic"]
    assert listed["episodes"][0]["overview"] == "Charlie arrives. Late reveal."
    database.close()


# ---- the recogniser context ---------------------------------------------------------------------------


async def test_the_recogniser_gets_the_context_as_its_prompt(env):
    speech_cfg(env)
    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"webm bytes", "audio/webm")},
        data={"context": "Stargate SG-1 S02E20. Characters: Teal'c, Daniel, Charlie."},
    )
    assert r.status_code == 200, r.text
    assert (
        env.llm.audio_calls[-1]["prompt"]
        == "Stargate SG-1 S02E20. Characters: Teal'c, Daniel, Charlie."
    )


async def test_without_context_the_recogniser_gets_no_prompt(env):
    speech_cfg(env)
    await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"webm bytes", "audio/webm")})
    assert "prompt" not in env.llm.audio_calls[-1]


async def test_the_recogniser_prompt_is_cut_to_its_limit(env):
    from utubot.speech import PROMPT_MAX_CHARS

    speech_cfg(env)
    await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"webm bytes", "audio/webm")},
        data={"context": "n" * (PROMPT_MAX_CHARS * 2)},
    )
    assert len(env.llm.audio_calls[-1]["prompt"]) == PROMPT_MAX_CHARS


async def test_the_recogniser_keeps_the_words_and_their_confidence_when_the_backend_gives_them(env):
    from utubot.speech import Heard, _words_of

    assert _words_of(
        {
            "words": [
                {"word": "Kit", "probability": 0.41},
                {"word": "spy", "confidence": 0.9},
                {"word": "", "probability": 0.5},
                "junk",
            ]
        }
    ) == (("Kit", 0.41), ("spy", 0.9))
    assert _words_of({"text": "no words"}) == ()
    assert Heard("x", None).words == ()


async def test_the_recogniser_prompt_comes_from_the_tv_screen_when_the_client_sends_none(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    speech_cfg(env)
    use_catalogue(env, monkeypatch)
    await with_tv(env, EPISODE)
    await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"webm bytes", "audio/webm")})
    prompt = env.llm.audio_calls[-1]["prompt"]
    assert CHILD_TITLE in prompt and "S02E20" in prompt
    assert "Charlie Synthetic" in prompt


def test_a_reply_without_a_confidence_is_neutral_and_a_bad_one_is_zero():
    assert parse_interpretation(
        json.dumps({"question": "Is the child a spy?", "changed": []}), "Is Kit a spy?"
    ) == (
        "Is the child a spy?",
        [],
        1.0,
    )
    assert parse_interpretation(interpret_reply("q", [], None), "q")[2] == 0.0


def test_a_result_naming_the_episode_tag_or_a_distinctive_word_is_about_the_title():
    names = (CHILD_TITLE, "S02E20")
    assert mentions_title(Source("SG-1 episode guide S02E20", "https://a.example/x", ""), names)
    assert mentions_title(Source("Stargate episode guide", "https://a.example/x", ""), names)
    assert not mentions_title(Source("Kit Harington", "https://b.example/y", "MI-5 actor"), names)


def test_the_catalogue_cast_keeps_the_character_when_the_item_names_it():
    from utubot.film_episodes import _cast_json

    raw = _cast_json(
        {
            "cast": [
                {"name": "Amanda Tapping", "character": "Samantha Carter"},
                {"name": "Charlie Synthetic"},
                "Richard Dean Anderson",
            ]
        }
    )
    assert json.loads(raw) == [
        "Amanda Tapping (Samantha Carter)",
        "Charlie Synthetic",
        "Richard Dean Anderson",
    ]


def test_a_nan_confidence_is_not_trusted_and_a_character_surname_names_the_cast():
    assert (
        parse_interpretation(
            '{"question": "q", "changed": [], "confidence": NaN}', "Is Kit a spy?"
        )[2]
        == 0.0
    )
    assert names_cast_of("Is Carter a spy?", ["Amanda Tapping (Samantha Carter)"])
    assert not names_cast_of("Is Kit a spy?", ["Amanda Tapping (Samantha Carter)"])


def test_a_title_word_matches_only_as_a_whole_word():
    assert not mentions_title(
        Source("Synthetically made", "https://a.example/x", ""), ("Synthetic", "")
    )
    assert mentions_title(Source("Synthetic film", "https://a.example/x", ""), ("Synthetic", ""))
