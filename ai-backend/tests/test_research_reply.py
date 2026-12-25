"""Phone research: the writer's reply is read tolerantly (fences, prose, truncation, trailing commas, single quotes),
the raw JSON never reaches a block or the spoken line, a cut reply is asked again with a bigger budget, and plain
words that are JSON keys survive the cleanup. The models are the fakes of `test_research.World`; no network."""

from __future__ import annotations

import json
import sys

import pytest

from tests.test_research import GOOD, World, ask, finished, speech_ready
from utubot import research
from utubot.llm import CUT_MARK
from utubot.research import Found, ResearchConfig, Source, fallback_answer
from utubot.research_reply import (
    REPAIR_FAILED,
    clean_text,
    extract_text,
    is_json_text,
    looks_like_json,
    parse_reply,
    sanitise_spoken,
)

PAGE_URL = "https://news.example/story"
OWNER_SPOKEN = "Honestly, the sources here say the Marnukh scene is at the start of the episode."
OWNER_REPLY = (
    '{"spoken":"' + OWNER_SPOKEN + '","blocks":[{"type":"text","markdown":"The sources here [1] say'
    ' the Marnukh scene."},{"type":"links","items":[{"title":"Story","url":"' + PAGE_URL + '"}]}]}'
)

BROKEN = {
    "truncated_mid_string": OWNER_REPLY[: OWNER_REPLY.index("Marnukh scene.")],
    "truncated_in_links": OWNER_REPLY[: OWNER_REPLY.index('"Story"') + 12],
    "fenced": "```json\n" + OWNER_REPLY + "\n```",
    "trailing_commas": OWNER_REPLY.replace('"}]}]', '"},]}]').replace('"}]}', '"}],}'),
    "single_quotes": OWNER_REPLY.replace('"', "'"),
    "extra_prose": "Sure, here is the answer you asked for:\n" + OWNER_REPLY + "\nHope this helps!",
    "nested_blocks_cut_off": OWNER_REPLY[: OWNER_REPLY.index('"items"') + 30],
    "prose_then_object": "Answer follows. " + OWNER_REPLY,
    "unclosed_fence": "```json\n" + OWNER_REPLY,
    "object_with_comment_line": "// reply\n" + OWNER_REPLY,
}


@pytest.fixture
def world(env, monkeypatch):
    return World(env, monkeypatch)


def _found() -> Found:
    return Found([Source("Story", PAGE_URL, "s")], {})


def test_the_owners_reply_shape_gives_the_spoken_line_and_the_text_not_the_json():
    spoken, markdown = extract_text(OWNER_REPLY)
    assert spoken == OWNER_SPOKEN and markdown == "The sources here [1] say the Marnukh scene."
    parsed = parse_reply(OWNER_REPLY)
    assert parsed.doc["spoken"] == OWNER_SPOKEN and parsed.problem is None


def test_a_cut_reply_is_parsed_but_marked_truncated():
    parsed = parse_reply(BROKEN["truncated_mid_string"])
    assert parsed.truncated is True
    assert parsed.doc["spoken"].startswith("Honestly")


def test_the_spoken_line_is_sanitised():
    text = 'Sure: {"type": "text", "markdown": "Go to https://x.example/a now [2]." } ok'
    spoken = sanitise_spoken(text, 400)
    for bad in ("{", "}", "type", "markdown", "http", "[2]"):
        assert bad not in spoken
    assert "now" in spoken
    assert len(sanitise_spoken("word " * 200, 50)) <= 50


def test_looks_like_json_catches_the_owners_screenshot_text():
    assert looks_like_json(OWNER_REPLY)
    assert looks_like_json('  "spoken": "x"')
    assert not looks_like_json("The bridge opened in 1932.")


@pytest.mark.parametrize("name", sorted(BROKEN))
def test_every_broken_reply_reads_as_words_or_as_nothing(name):
    raw = BROKEN[name]
    cleaned = clean_text(raw, 400)
    spoken = sanitise_spoken(extract_text(raw)[0] or "", 400)
    for text in (cleaned, spoken):
        for bad in ("{", "}", '"spoken"', '"blocks"', '"markdown"'):
            assert bad not in text, (name, text)


def test_plain_words_that_are_json_keys_survive_the_spoken_cleanup():
    text = (
        "The type of bridge is an arch. The blocks are stone. "
        "The spoken word is clear. Markdown is a format."
    )
    assert sanitise_spoken(text, 400) == text


def test_plain_words_that_are_json_keys_survive_the_display_cleanup():
    text = (
        "The type of bridge is an arch. The blocks are stone. "
        "The spoken word is clear. Markdown is a format."
    )
    assert clean_text(text, 400) == text
    assert clean_text("Blood type: O. See the blocks: A and B.", 400).count("type: O") == 1
    assert "blocks: A" in clean_text("Blood type: O. See the blocks: A and B.", 400)


def test_json_shaped_keys_are_removed_from_the_spoken_line():
    assert (
        sanitise_spoken('{"spoken": "The type is arch.", "type": "text"}', 400)
        == "The type is arch."
    )


def test_json_shaped_keys_are_removed_from_display_text():
    cleaned = clean_text("{'spoken': 'Hello there', 'blocks': []}", 400)
    assert "Hello there" in cleaned and "spoken" not in cleaned


def test_a_missing_repair_library_reads_as_no_object(monkeypatch):
    monkeypatch.setitem(sys.modules, "json_repair", None)
    parsed = parse_reply(BROKEN["single_quotes"])
    assert parsed.doc is None and parsed.problem == REPAIR_FAILED


def test_an_empty_or_missing_reply_has_a_problem():
    for raw in (None, "  "):
        parsed = parse_reply(raw)
        assert parsed.doc is None and parsed.problem is not None


def test_the_owners_json_is_still_valid_python_and_reads_back():
    assert (
        json.loads(OWNER_REPLY)["blocks"][0]["markdown"]
        == "The sources here [1] say the Marnukh scene."
    )


# ---- the answer the page shows -----------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(BROKEN))
def test_a_broken_reply_becomes_a_clean_answer_or_a_clean_fallback(name):
    raw = BROKEN[name]
    cfg = ResearchConfig()
    answer = fallback_answer(raw, _found(), cfg, "q", screen="Rings of Power S03E01")
    for needle in ('"spoken"', '"blocks"', '"markdown"', '{"type"', "{", "}"):
        assert needle not in answer["spoken"], (name, answer["spoken"])
        assert needle not in answer["blocks"][0]["markdown"], (name, answer["blocks"][0])
    assert "[1]" not in answer["spoken"]
    assert answer["blocks"][0]["type"] == "text" and answer["blocks"][0]["markdown"].strip()
    assert answer["answer_quality"] == "fallback" and answer["fallback"] is True


def test_the_fallback_with_no_readable_text_shows_the_screen_not_the_reply():
    raw = '{"spoken": "{", "blocks": [{"type": "text", "markdown": "{'
    answer = fallback_answer(raw, _found(), ResearchConfig(), "q", screen="Rings of Power S03E01")
    assert answer["blocks"][0]["markdown"] == "On screen: Rings of Power S03E01."
    assert "{" not in answer["spoken"] and answer["answer_quality"] == "fallback"


def test_a_reply_with_no_json_and_no_screen_gives_the_note_not_the_reply():
    answer = fallback_answer('{"blocks": [', _found(), ResearchConfig(), "q", screen="")
    assert "{" not in answer["blocks"][0]["markdown"]
    assert answer["blocks"][0]["markdown"] == research.FALLBACK_NOTE


def test_plain_prose_is_still_shown_as_prose():
    answer = fallback_answer(
        "Plain prose with <b>html</b>, no JSON.", _found(), ResearchConfig(), "q"
    )
    assert answer["blocks"][0]["markdown"] == "Plain prose with html, no JSON."
    assert answer["answer_quality"] == "fallback"


def test_plain_words_in_an_unparsed_reply_are_kept(monkeypatch):
    # UTB-1336: "type" and "blocks" are ordinary words in an answer about a bridge, not JSON to delete
    monkeypatch.setitem(sys.modules, "json_repair", None)
    raw = (
        '{"spoken": "The type of bridge is an arch.", "blocks": [{"type": "text",'
        ' "markdown": "The type of bridge is an arch."'
    )
    answer = fallback_answer(raw, _found(), ResearchConfig(), "q", screen="")
    assert "type of bridge" in answer["blocks"][0]["markdown"]
    assert answer["answer_quality"] == "fallback"


def test_a_fallback_keeps_its_quality_after_the_language_fix():
    cfg = ResearchConfig()
    found = _found()
    answer = fallback_answer("The bridge opened in 1932.", found, cfg, "q")
    out = research.conform_language(answer, "en", ("en",), cfg, found, "q")
    assert out["answer_quality"] == "fallback" and out["fallback"] is True


# ---- a reply that parses, but whose words are the JSON of the reply ----------------------------------------------

WORDS = "The sources here [1] say the Marnukh scene is at the start of the episode."
OBJECT = '{"type": "text", "markdown": "The sources here say the Marnukh scene."}'


def _reply(**changes):
    doc = {
        "spoken": WORDS,
        "blocks": [
            {"type": "text", "markdown": WORDS},
            {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
        ],
        "document": {
            "title": "The Marnukh scene",
            "subtitle": "",
            "hero_image": None,
            "markdown": WORDS,
        },
    }
    doc.update(changes)
    return doc


def test_is_json_text_reads_the_object_and_neither_a_link_nor_a_citation():
    assert is_json_text(OBJECT)
    assert is_json_text('[{"type": "text"}]')
    assert is_json_text('{"type": "text", "markdown": "the reply was cut off he')
    for prose in (
        "[See the story](" + PAGE_URL + ")",
        "[1] The sources here say the Marnukh scene.",
        WORDS,
        "Blood type: O. See the blocks: A and B.",
        "1932",
        None,
        "   ",
    ):
        assert not is_json_text(prose), prose


def test_a_spoken_line_that_is_json_reads_as_the_words_of_the_text_block():
    answer, problems = research.validate_answer(
        _reply(spoken=OBJECT), ResearchConfig(), _found(), "q"
    )
    assert problems == []
    assert "{" not in answer["spoken"] and "markdown" not in answer["spoken"]
    assert (
        answer["spoken"] == "The sources here say the Marnukh scene is at the start of the episode."
    )


def test_a_block_whose_words_are_json_is_a_problem_and_no_block_of_it_is_published():
    doc = _reply()
    doc["blocks"][0]["markdown"] = OBJECT
    answer, problems = research.validate_answer(doc, ResearchConfig(), _found(), "q")
    assert answer is None
    assert problems == ["block 1: markdown must be the words of the answer, not JSON"]


def test_a_reply_of_nothing_but_json_blocks_is_a_problem():
    doc = _reply()
    doc["blocks"] = [{"type": "text", "markdown": OBJECT}, {"type": "heading", "text": OBJECT}]
    answer, problems = research.validate_answer(doc, ResearchConfig(), _found(), "q")
    assert answer is None
    assert "the reply had no block that could be read" in problems


def test_a_document_whose_words_are_json_is_a_problem():
    cfg, found = ResearchConfig(), _found()
    document, problems = research.validate_document(
        _reply()["document"] | {"markdown": OBJECT}, cfg, found, 1
    )
    assert document is None
    assert "document.markdown must be the words of the answer, not JSON" in problems
    document, problems = research.validate_document(
        _reply()["document"] | {"title": OBJECT}, cfg, found, 1
    )
    assert document is None
    assert "document.title must be the words of the answer, not JSON" in problems


async def test_a_reply_that_answers_with_its_own_json_is_asked_again_and_never_publishes_it(
    env, world
):
    world.replies = [
        json.dumps(
            _reply(
                blocks=[
                    {"type": "text", "markdown": OBJECT},
                    {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
                ]
            )
        )
    ]
    view = await finished(env, (await ask(env, "quick: q"))["id"])
    assert view["status"] == "done" and view["answer"]["answer_quality"] == "fallback"
    shown = (
        view["answer"]["spoken"]
        + " "
        + " ".join(b.get("markdown", "") for b in view["answer"]["blocks"])
    )
    assert view["answer"]["spoken"] and "{" not in shown and '"markdown"' not in shown
    assert "Marnukh scene" in shown


async def test_a_document_of_json_is_replaced_by_the_article_of_the_blocks(env, world):
    document = _reply()["document"] | {"markdown": OBJECT}
    world.replies = [json.dumps(_reply(document=document))]
    view = await finished(env, (await ask(env, "quick: q"))["id"])
    answer = view["answer"]
    assert view["status"] == "done" and research.QUALITY_KEY not in answer
    assert (
        "{" not in answer["document"]["markdown"]
        and "Marnukh scene" in answer["document"]["markdown"]
    )


# ---- the writer's calls ------------------------------------------------------------------------------------


async def test_a_reply_cut_short_is_asked_again_once_with_a_bigger_budget_and_a_shorter_note(
    env, world, monkeypatch
):
    calls = []
    cut = OWNER_REPLY[: OWNER_REPLY.index("Marnukh scene.")]

    async def chat(task, messages, **kwargs):
        if messages[0]["content"].startswith("You answer a viewer"):
            calls.append((kwargs.get("max_tokens"), messages[-1]["content"]))
            if len(calls) == 1:
                return cut + CUT_MARK
            return json.dumps(GOOD)
        return await World.chat(world, task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", chat)
    view = await finished(env, (await ask(env, "quick: q"))["id"])
    assert view["status"] == "done" and view["answer"]["blocks"][0]["type"] == "text"
    assert len(calls) == 2
    first, second = calls
    assert second[0] == first[0] * research.TRUNCATION_RETRY_FACTOR
    assert "cut off" in second[1] and "shorter" in second[1]


async def test_the_quick_writer_output_limit_fits_the_answer_schema(env, world, monkeypatch):
    seen = []

    async def chat(task, messages, **kwargs):
        if messages[0]["content"].startswith("You answer a viewer"):
            seen.append(kwargs.get("max_tokens"))
            return json.dumps(GOOD)
        return await World.chat(world, task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", chat)
    await finished(env, (await ask(env, "quick: q"))["id"])
    assert seen and seen[0] == env.svc.cfg.research.write_max_tokens
    assert env.svc.cfg.research.write_max_tokens >= 2000


async def test_a_broken_reply_twice_publishes_the_fallback_never_the_raw_json_and_logs_it(
    env, world
):
    logged = []

    class Ledger:
        def record(self, component, operation, *, message, category=None, detail=None, **_):
            logged.append((component, operation, message, category, detail))

    env.svc.research.ledger = Ledger()
    world.replies = ["Sorry, I cannot answer that.", "```json\n```"]
    view = await finished(env, (await ask(env, "quick: q"))["id"])
    assert view["status"] == "done" and view["answer"]["answer_quality"] == "fallback"
    prose = (
        view["answer"]["spoken"]
        + " "
        + " ".join(b.get("markdown", "") for b in view["answer"]["blocks"])
    )
    assert "{" not in prose and '"markdown"' not in prose and '"type"' not in prose
    assert view["answer"]["spoken"] and "{" not in view["answer"]["spoken"]
    component, operation, message, category, detail = logged[-1]
    assert component == "research" and category == "bug"
    assert detail == "```json\n```" and len(detail) <= 4000


async def test_the_raw_reply_is_logged_at_most_4000_characters(env, world):
    logged = []

    class Ledger:
        def record(self, component, operation, *, message, category=None, detail=None, **_):
            logged.append(detail)

    env.svc.research.ledger = Ledger()
    world.replies = ["x" * 9000]
    await finished(env, (await ask(env, "quick: q"))["id"])
    assert logged and len(logged[-1]) == 4000


async def test_a_ledger_that_fails_does_not_fail_the_answer(env, world):
    class Broken:
        def record(self, *args, **kwargs):
            raise RuntimeError("the ledger is down")

    env.svc.research.ledger = Broken()
    world.replies = ["Sorry, I cannot answer that."]
    view = await finished(env, (await ask(env, "quick: q"))["id"])
    assert view["status"] == "done" and view["answer"]["answer_quality"] == "fallback"


# ---- spoken answer off ----------------------------------------------------------------------------


async def test_spoken_off_makes_no_speech_job_and_no_synthesis_call(env, world):
    task = (await ask(env, "quick: off", spoken_detail="off"))["id"]
    view = await finished(env, task)
    assert view["status"] == "done" and view["answer"]["spoken"]
    assert view["speech"] == "none" and view["speech_reason"] == "off"
    assert world.speech == []
    got = await env.client.get(f"/v1/me/research/{task}/speech")
    assert got.status_code == 404


async def test_spoken_on_still_makes_the_voice(env, world):
    task = (await ask(env, "quick: on", spoken_detail="medium"))["id"]
    view = await speech_ready(env, task)
    assert view["speech"] == "ready" and world.speech


async def test_an_unknown_spoken_level_is_refused(env, world):
    res = await env.client.post(
        "/v1/me/research", json={"question": "quick: q", "mode": "auto", "spoken_detail": "loud"}
    )
    assert res.status_code == 400 and world.speech == []


async def test_a_cached_answer_asked_with_spoken_off_makes_no_voice(env, world):
    first = (await ask(env, "quick: the same words", spoken_detail="medium"))["id"]
    await speech_ready(env, first)
    before = len(world.speech)
    second = (await ask(env, "quick: the same words", spoken_detail="off"))["id"]
    view = await finished(env, second)
    assert view["cached"] and view["speech"] == "none" and view["speech_reason"] == "off"
    assert len(world.speech) == before
    got = await env.client.get(f"/v1/me/research/{second}/speech")
    assert got.status_code == 404


async def test_a_voice_question_does_not_override_the_setting(env, world):
    task = (await ask(env, "quick: is the bridge in the film about the war?", spoken_detail="off"))[
        "id"
    ]
    view = await finished(env, task)
    assert view["speech"] == "none" and world.speech == []


async def test_a_body_without_the_level_still_speaks(env, world):
    task = (await ask(env, "quick: q"))["id"]
    view = await speech_ready(env, task)
    assert view["speech"] == "ready" and world.speech


async def test_a_restart_does_not_start_the_voice_of_an_off_task(env, world):
    task = (await ask(env, "quick: off", spoken_detail="off"))["id"]
    await finished(env, task)
    env.svc.research.resume_speech()
    assert world.speech == []
