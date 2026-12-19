# ruff: noqa: F811  (the `world` fixture is imported by name, as in test_screen_onset.py)
"""Who is that on a film or episode: the who question, the cast lookup under its hard rules, the cast_compare card and the
name check of the writer. The cast lookup is stubbed; the research harness is the one in test_research.py."""

from __future__ import annotations

import json

import pytest

from tests.test_research import (
    PAGE_URL,
    ask,
    finished,
    with_tv,
    world,  # noqa: F401  (the `world` fixture)
)
from tests.test_screens import PLAYER
from utubot import research
from utubot.castlist import CastList, CastPerson
from utubot.research import (
    CAST_BLOCK,
    CAST_SENTENCE_MATCH,
    CAST_SENTENCE_UNSURE,
    HERO_FRAME,
    Found,
    answer_texts,
    is_who,
    unlisted_names,
    without_names,
)

FILM_NAME = "Stargate SG-1 — S01E19"
PHOTO = "https://image.tmdb.example/t/p/w185/jb.jpg"
FILM = {
    "screen": "film",
    "film": {"id": "tmdb:1", "name": FILM_NAME, "stream_url": "http://127.0.0.1/a.mp4"},
    "position_s": 120,
    "duration_s": 2700,
}
WHO_PHRASINGS = [
    "who is that actor",
    "Who is that actor?",
    "who plays him",
    "who plays him in this scene",
    "who is that",
    "who is this man",
    "who was the guest star here",
    "guest star",
    "Who is the guest star in this episode?",
    "who is he",
    "which actor is that",
    "who is the actor in this scene",
]
DOC_OK = {
    "document": {
        "title": "Guest",
        "subtitle": "",
        "hero_image": None,
        "markdown": "Jay Brazeau plays Harlan.",
    }
}
NOT_WHO = [
    "how long is it",
    "what is this place",
    "when did this air",
    "tell me about the plot",
    "where is this",
]


def cast(people=None, scope="episode", source="tmdb") -> CastList:
    return CastList(
        title=FILM_NAME,
        source=source,
        scope=scope,
        people=people
        or [
            CastPerson("Jay Brazeau", "Harlan", "guest", PHOTO, "Images: TMDB"),
            CastPerson(
                "Richard Dean Anderson",
                "Jack O'Neill",
                "main",
                "https://img.example/rda.jpg",
                "Gage, CC BY-SA",
            ),
            CastPerson("Tom Example", "Ross", "guest", None, None),
        ],
    )


class StubLookup:
    def __init__(self, result):
        self.result = result
        self.titles = []

    async def resolve(self, info):
        self.titles.append(info)
        return self.result

    def prune(self):
        return None


@pytest.fixture
def stub(env, monkeypatch):
    lookup = StubLookup(cast())
    monkeypatch.setattr(env.svc.research, "cast_lookup", lookup)
    return lookup


# ---- the who intent -------------------------------------------------------------------------------


@pytest.mark.parametrize("question", WHO_PHRASINGS)
def test_a_who_question_about_a_person_on_screen_is_recognised(question):
    assert is_who(question)


@pytest.mark.parametrize("question", NOT_WHO)
def test_other_questions_are_not_who_questions(question):
    assert not is_who(question)


def test_there_are_twelve_who_phrasings_in_the_list():
    assert len(WHO_PHRASINGS) == 12


# ---- the hard rules: where the lookup runs --------------------------------------------------------


async def test_the_lookup_runs_for_a_film_episode_with_a_parsed_title(env, world, stub):
    env.svc.cfg.research.search_url = ""
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    await finished(env, accepted["id"])
    assert [t.name for t in stub.titles] == ["Stargate SG-1"]
    assert stub.titles[0].episode == 19


async def test_the_lookup_never_runs_for_a_youtube_player(env, world, stub):
    await with_tv(env, PLAYER)
    accepted = await ask(env, "who is that actor?")
    await finished(env, accepted["id"])
    assert stub.titles == []


async def test_the_lookup_never_runs_for_an_unknown_screen(env, world, stub):
    await with_tv(env, {"screen": "browse", "visible": []})
    accepted = await ask(env, "who is that actor?")
    await finished(env, accepted["id"])
    assert stub.titles == []


async def test_the_lookup_never_runs_for_a_film_title_that_does_not_parse(env, world, stub):
    await with_tv(env, {**FILM, "film": {**FILM["film"], "name": "S00E00"}})
    accepted = await ask(env, "who is that actor?")
    await finished(env, accepted["id"])
    assert stub.titles == []


async def test_the_lookup_does_not_run_for_a_question_that_is_not_about_a_person(env, world, stub):
    await with_tv(env, FILM)
    accepted = await ask(env, "how long is it?")
    await finished(env, accepted["id"])
    assert stub.titles == []


# ---- the answer ----------------------------------------------------------------------------------


async def test_an_unresolved_episode_keeps_today_s_text_answer(env, world, stub):
    stub.result = None
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    view = await finished(env, accepted["id"])
    assert view["status"] == "done"
    assert not any(b["type"] == CAST_BLOCK for b in view["answer"]["blocks"])
    assert view["answer"]["spoken"].startswith("It is the harbour bridge")


async def test_a_resolved_cast_adds_the_cast_card_with_up_to_eight_photos(env, world, stub):
    stub.result = cast(
        [
            CastPerson(f"Actor {i}", f"Role {i}", "guest", f"{PHOTO}{i}", "Images: TMDB")
            for i in range(12)
        ]
    )
    world.replies = [
        json.dumps({"spoken": "A guest.", "blocks": [{"type": "text", "markdown": "Plain."}]})
    ]
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    view = await finished(env, accepted["id"])
    card = next(b for b in view["answer"]["blocks"] if b["type"] == CAST_BLOCK)
    assert card["title"] == FILM_NAME
    assert len(card["people"]) == 8
    assert card["people"][0] == {
        "name": "Actor 0",
        "character": "Role 0",
        "kind": "guest",
        "image": card["people"][0]["image"],
        "credit": "Images: TMDB",
    }


async def test_the_card_carries_the_frame_only_when_a_frame_exists(env, world, stub):
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    view = await finished(env, accepted["id"])
    card = next(b for b in view["answer"]["blocks"] if b["type"] == CAST_BLOCK)
    assert card["frame"] == view["frame_url"] and card["frame"] is not None


async def test_the_frame_is_null_on_the_card_when_no_picture_was_grabbed(
    env, world, stub, monkeypatch
):
    async def no_frame(state, *, exact=False):
        raise research.FrameUnavailable("no picture")

    monkeypatch.setattr(env.svc.research.frames, "frame", no_frame)
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    view = await finished(env, accepted["id"])
    card = next(b for b in view["answer"]["blocks"] if b["type"] == CAST_BLOCK)
    assert card["frame"] is None and view["frame_url"] is None


async def test_the_card_photos_go_through_the_image_proxy(env, world, stub):
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    view = await finished(env, accepted["id"])
    card = next(b for b in view["answer"]["blocks"] if b["type"] == CAST_BLOCK)
    assert all(p["image"].startswith(research.IMAGE_ROUTE) for p in card["people"] if p["image"])


async def test_a_photo_url_of_the_cast_is_fetchable_as_a_listed_image(env, world, stub):
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    await finished(env, accepted["id"])
    rows = env.svc.db.all("SELECT url FROM research_urls WHERE url=?", [PHOTO])
    assert rows


def test_the_spoken_sentence_names_nobody_unless_one_character_clearly_matches():
    assert (
        research._single_character_match(
            "A man in a grey coat, the character Harlan speaks", cast()
        ).name
        == "Jay Brazeau"
    )
    assert research._single_character_match("A man with a hat and a suit.", cast()) is None
    assert research._single_character_match("Harlan and Ross talk.", cast()) is None
    assert CAST_SENTENCE_UNSURE == "I can't tell from the picture; here is the credited cast."
    assert CAST_SENTENCE_MATCH.format(name="Jay Brazeau") == (
        "Here is the picture next to the credited cast; it looks like Jay Brazeau."
    )


async def test_the_spoken_text_says_unsure_when_the_picture_has_no_clear_match(
    env, world, stub, monkeypatch
):
    async def vision(task_id, state, question, *, local_only=False):
        return "A man in a grey coat with a hat."

    monkeypatch.setattr(env.svc.research, "_vision", vision)
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    view = await finished(env, accepted["id"])
    assert view["answer"]["spoken"].startswith(CAST_SENTENCE_UNSURE)


async def test_a_description_that_names_one_character_gives_the_match_sentence(
    env, world, stub, monkeypatch
):
    async def vision(task_id, state, question, *, local_only=False):
        env.svc.db.execute("UPDATE research_tasks SET frame=? WHERE id=?", [b"jpeg", task_id])
        return "A man in a grey coat. The character Harlan is on screen."

    monkeypatch.setattr(env.svc.research, "_vision", vision)
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    view = await finished(env, accepted["id"])
    assert view["answer"]["spoken"].startswith(
        "Here is the picture next to the credited cast; it looks like Jay Brazeau."
    )


async def test_the_writer_is_told_the_cast_and_the_rule_not_to_name_from_faces(env, world, stub):
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    await finished(env, accepted["id"])
    system = world.last_messages[0]["content"]
    assert "never name anyone from the picture or from a face" in system
    context = world.last_messages[1]["content"]
    assert "Credited cast of Stargate SG-1 — S01E19" in context and "Harlan" in context


# ---- the name check ------------------------------------------------------------------------------


async def test_a_name_outside_the_cast_is_removed_after_one_repair(env, world, stub):
    bad = {
        "spoken": "It is Morgan Freeman, the guest star.",
        "blocks": [{"type": "text", "markdown": "Morgan Freeman plays him."}],
    }
    world.replies = [json.dumps(bad), json.dumps(bad)]
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    view = await finished(env, accepted["id"])
    assert "Morgan Freeman" not in json.dumps(view["answer"])
    assert world.kinds().count("write") == 2


async def test_a_repair_that_names_only_the_cast_is_kept_as_written(env, world, stub):
    bad = {
        "spoken": "It is Morgan Freeman.",
        "blocks": [{"type": "text", "markdown": "Morgan Freeman plays him."}],
    }
    good = {
        **DOC_OK,
        "spoken": "Jay Brazeau plays Harlan.",
        "blocks": [{"type": "text", "markdown": "Jay Brazeau plays Harlan."}],
    }
    world.replies = [json.dumps(bad), json.dumps(good)]
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    view = await finished(env, accepted["id"])
    assert world.kinds().count("write") == 2
    assert view["answer"]["spoken"].endswith("Jay Brazeau plays Harlan.")
    assert "Morgan Freeman" not in json.dumps(view["answer"])


async def test_a_name_on_the_list_passes_without_a_repair(env, world, stub):
    good = {
        **DOC_OK,
        "spoken": "Jay Brazeau plays Harlan.",
        "blocks": [
            {"type": "text", "markdown": "Jay Brazeau plays Harlan [1]."},
            {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
        ],
    }
    world.replies = [json.dumps(good)]
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    await finished(env, accepted["id"])
    assert world.kinds().count("write") == 1


def test_the_unlisted_name_check_knows_the_list_the_context_and_the_question():
    found_cast = cast()
    assert unlisted_names(["Jay Brazeau plays Harlan."], found_cast, set()) == []
    assert unlisted_names(["Morgan Freeman plays him."], found_cast, set()) == ["Morgan Freeman"]
    assert (
        unlisted_names(["Stargate Atlantis is next."], found_cast, {"stargate", "atlantis"}) == []
    )
    assert unlisted_names(["Jack O'Neill is here."], found_cast, set()) == []


def test_without_names_drops_only_the_sentences_that_name_an_outsider():
    answer = {
        "spoken": "Morgan Freeman is in it. Jay Brazeau plays Harlan.",
        "blocks": [
            {"type": "text", "markdown": "Morgan Freeman is in it. Jay Brazeau plays Harlan."}
        ],
    }
    cleaned = without_names(answer, ["Morgan Freeman"])
    assert "Morgan" not in cleaned["spoken"] and "Jay Brazeau" in cleaned["spoken"]
    assert "Morgan" not in cleaned["blocks"][0]["markdown"]


def test_answer_texts_include_the_article_but_not_links():
    answer = {
        "spoken": "Hi.",
        "blocks": [
            {"type": "links", "items": [{"title": "Morgan Freeman", "url": "https://x.example"}]}
        ],
        "document": {"title": "T", "markdown": "Body text."},
    }
    texts = answer_texts(answer)
    assert "Body text." in texts and "Morgan Freeman" not in " ".join(texts)


def test_the_cast_block_is_added_by_the_server_and_not_a_type_the_writer_may_write():
    assert CAST_BLOCK not in research.BLOCK_TYPES
    assert HERO_FRAME == "frame"
    assert Found().sources == []


async def test_a_quick_who_question_still_looks_at_the_picture(env, world, stub):
    await with_tv(env, FILM)
    accepted = await ask(env, "be quick, who plays him?")
    await finished(env, accepted["id"])
    assert "vision" in world.kinds()


async def test_an_old_frame_is_cleared_after_frame_keep_days_and_the_answer_stays(env, world, stub):
    env.svc.cfg.research.frame_keep_days = 3
    await with_tv(env, FILM)
    accepted = await ask(env, "who is that actor?")
    view = await finished(env, accepted["id"])
    assert view["frame_url"] is not None
    cfg = env.svc.cfg.research
    assert cfg.frame_keep_days < cfg.keep_days
    old = env.svc.research.clock() - (cfg.frame_keep_days + 1) * 86400
    env.svc.db.execute(
        "UPDATE research_tasks SET updated_at=? WHERE id=?", [old, int(accepted["id"])]
    )
    env.svc.research.prune()
    row = env.svc.db.one(
        "SELECT frame, answer FROM research_tasks WHERE id=?", [int(accepted["id"])]
    )
    assert row["frame"] is None and row["answer"] is not None
