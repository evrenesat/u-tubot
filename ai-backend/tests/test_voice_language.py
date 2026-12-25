"""The phone voice path and the language of the answer (UTB-1663, `ai/CONTRACT.md` "Voice prompts" and "Phone research").

A question spoken into the phone reaches the server twice: as audio to `POST /v1/speech`, which answers the text and the
language the recogniser heard, and as a question to `POST /v1/me/research` with that language as `question_language`
(`source: "voice"`). The server then answers in that language instead of guessing from the words it transcribed, and the
spoken answer is read with the voice of that language. No network: the writer and the speech service are the fakes of
`tests/test_research.py` (`world`)."""

from __future__ import annotations

import asyncio
import json

import pytest

from tests.test_research import (  # noqa: F401  (the `world` fixture)
    DOC,
    PAGE_URL,
    ask,
    finished,
    speech_ready,
    world,  # noqa: F401
)
from utubot.config import ResearchConfig
from utubot.research import LANGUAGE_RULE

TURKISH_ANSWER = {
    "document": {
        **DOC,
        "markdown": "Bu köprü 1932 yılında açıldı [1]. Şehrin en eski köprülerinden biridir.",
    },
    "spoken": "Bu köprü 1932 yılında açıldı. Şehrin en eski köprülerinden biridir.",
    "blocks": [
        {
            "type": "text",
            "markdown": "Bu köprü 1932 yılında açıldı ve iki yakayı birbirine bağlar [1].",
        },
        {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
    ],
}
DUTCH_ANSWER = {
    "document": {
        **DOC,
        "markdown": "De brug opende in 1932 [1]. Hij verbindt twee oevers van de haven.",
    },
    "spoken": "De brug opende in 1932. Hij verbindt twee oevers van de haven.",
    "blocks": [
        {
            "type": "text",
            "markdown": "De brug opende in **1932** [1]. Hij verbindt twee oevers van de haven.",
        },
        {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
    ],
}
ENGLISH_ANSWER = {
    "document": DOC,
    "spoken": "It is the harbour bridge, opened in 1932. It links two shores.",
    "blocks": [
        {"type": "text", "markdown": "The bridge opened in **1932** [1]. It links two shores."},
        {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
    ],
}
# A voice question is gated by the intent rules (`source: "voice"`); these are clear ones, never held.
TURKISH_QUESTION = "Bu köprü neden önemli?"
DUTCH_QUESTION = "Wie is de acteur in deze film?"
ENGLISH_QUESTION = "Why is this bridge important?"


@pytest.fixture
def speech_route(env):
    """`POST /v1/speech` configured, so a test can read the language the recogniser answers."""
    env.cfg.speech.alias = "stt"
    return env


# ---- the language the recogniser heard, not the words --------------------------------------------


async def test_a_voice_question_is_answered_in_the_language_the_recogniser_heard(env, world):  # noqa: F811
    """The words are English; the recogniser heard Turkish, so the answer is Turkish and not a guess from the text."""
    world.replies = [json.dumps(TURKISH_ANSWER)]
    task = (await ask(env, ENGLISH_QUESTION, source="voice", question_language="tr"))["id"]
    row = env.svc.db.one(
        "SELECT answer_lang, lang_source FROM research_tasks WHERE id=?", [int(task)]
    )
    assert (row["answer_lang"], row["lang_source"]) == ("tr", "asked")
    view = await finished(env, task)
    assert view["answer"]["spoken"].startswith("Bu köprü")
    assert LANGUAGE_RULE.format(language="Turkish") in world.last_messages[0]["content"]


async def test_a_turkish_voice_question_is_answered_in_turkish(env, world):  # noqa: F811
    world.replies = [json.dumps(TURKISH_ANSWER)]
    task = (await ask(env, TURKISH_QUESTION, source="voice", question_language="tr"))["id"]
    view = await finished(env, task)
    assert view["answer_lang"] == "tr"
    assert view["answer"]["spoken"].startswith("Bu köprü")
    assert world.kinds().count("write") == 1


async def test_a_dutch_voice_question_is_answered_in_dutch(env, world):  # noqa: F811
    world.replies = [json.dumps(DUTCH_ANSWER)]
    task = (await ask(env, DUTCH_QUESTION, source="voice", question_language="nl"))["id"]
    view = await finished(env, task)
    assert view["answer_lang"] == "nl"
    assert view["answer"]["spoken"].startswith("De brug opende in 1932")
    assert LANGUAGE_RULE.format(language="Dutch") in world.last_messages[0]["content"]


async def test_a_region_code_from_the_recogniser_is_used_as_its_language(env, world):  # noqa: F811
    world.replies = [json.dumps(TURKISH_ANSWER)]
    task = (await ask(env, TURKISH_QUESTION, source="voice", question_language="tr-TR"))["id"]
    row = env.svc.db.one(
        "SELECT answer_lang, lang_source FROM research_tasks WHERE id=?", [int(task)]
    )
    assert (row["answer_lang"], row["lang_source"]) == ("tr", "asked")


async def test_a_question_language_outside_the_answer_languages_is_no_instruction(env, world):  # noqa: F811
    """A code the server does not answer in is not forced: the question itself decides, as it always did."""
    env.svc.cfg.research.answer_languages = ["en", "de"]
    world.replies = [json.dumps(ENGLISH_ANSWER)]
    task = (await ask(env, ENGLISH_QUESTION, source="voice", question_language="tr"))["id"]
    row = env.svc.db.one(
        "SELECT answer_lang, lang_source FROM research_tasks WHERE id=?", [int(task)]
    )
    assert (row["answer_lang"], row["lang_source"]) == ("en", "typed")


# ---- the spoken answer follows the language ------------------------------------------------------


async def test_a_turkish_voice_question_is_read_with_the_turkish_voice(env, world):  # noqa: F811
    world.replies = [json.dumps(TURKISH_ANSWER)]
    task = (await ask(env, TURKISH_QUESTION, source="voice", question_language="tr"))["id"]
    view = await speech_ready(env, task)
    voices = {record["voice"] for record in world.speech}
    assert view["speech"] == "ready" and view["speech_reason"] is None
    assert voices == {env.svc.cfg.research.tts_voices["tr"]}
    assert voices != {env.svc.cfg.research.tts_voices["en"]}


async def test_a_dutch_voice_question_is_read_with_the_dutch_voice(env, world):  # noqa: F811
    world.replies = [json.dumps(DUTCH_ANSWER)]
    task = (await ask(env, DUTCH_QUESTION, source="voice", question_language="nl"))["id"]
    view = await speech_ready(env, task)
    assert view["speech"] == "ready"
    assert {record["voice"] for record in world.speech} == {env.svc.cfg.research.tts_voices["nl"]}


async def test_an_english_voice_question_is_read_with_the_english_voice(env, world):  # noqa: F811
    world.replies = [json.dumps(ENGLISH_ANSWER)]
    task = (await ask(env, ENGLISH_QUESTION, source="voice", question_language="en"))["id"]
    view = await speech_ready(env, task)
    assert view["speech"] == "ready"
    assert {record["voice"] for record in world.speech} == {env.svc.cfg.research.tts_voices["en"]}


def test_every_answer_language_has_a_voice_by_default():
    """A language the server answers in is read with a voice of its own, never with the English default."""
    rc = ResearchConfig()
    assert set(rc.answer_languages) <= set(rc.tts_voices)
    assert rc.tts_voices[rc.answer_default_lang] == rc.tts_voice
    assert len(set(rc.tts_voices.values())) == len(rc.tts_voices)


async def test_a_language_with_no_voice_gets_no_audio_and_the_reason(env, world):  # noqa: F811
    env.svc.cfg.research.tts_voices = {"en": "Jasper"}
    world.replies = [json.dumps(TURKISH_ANSWER)]
    task = (await ask(env, TURKISH_QUESTION, source="voice", question_language="tr"))["id"]
    view = await finished(env, task)
    for _ in range(40):
        view = (await env.client.get(f"/v1/me/research/{task}")).json()
        if view["speech"] != "pending":
            break
        await asyncio.sleep(0.03)
    assert view["answer_lang"] == "tr"
    assert view["speech"] == "none" and view["speech_reason"] == "no voice for Turkish"
    assert world.speech == []


async def test_the_default_language_voice_is_the_fallback_when_no_voice_is_configured(env, world):  # noqa: F811
    """`tts_voice` is the documented fallback, and only for `answer_default_lang`."""
    env.svc.cfg.research.tts_voices = {}
    env.svc.cfg.research.tts_voice = "Bella"
    world.replies = [json.dumps(ENGLISH_ANSWER)]
    task = (await ask(env, ENGLISH_QUESTION, source="voice", question_language="en"))["id"]
    view = await speech_ready(env, task)
    assert view["speech"] == "ready"
    assert {record["voice"] for record in world.speech} == {"Bella"}
    assert env.svc.research.voice_of("tr") is None


# ---- the two routes are one wire ------------------------------------------------------------------


async def test_the_speech_route_language_is_the_research_question_language(
    env,
    world,  # noqa: F811
    speech_route,
):
    heard_response = await env.client.post(
        "/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")}
    )
    assert heard_response.status_code == 200, heard_response.text
    language = heard_response.json()["language"]
    assert language == "en"
    world.replies = [json.dumps(ENGLISH_ANSWER)]
    task = (await ask(env, ENGLISH_QUESTION, source="voice", question_language=language))["id"]
    row = env.svc.db.one(
        "SELECT answer_lang, lang_source FROM research_tasks WHERE id=?", [int(task)]
    )
    assert (row["answer_lang"], row["lang_source"]) == ("en", "asked")


@pytest.mark.parametrize("language", ["", "not a language", "xx"])
async def test_a_question_language_that_names_no_language_is_no_instruction(env, world, language):  # noqa: F811
    world.replies = [json.dumps(ENGLISH_ANSWER)]
    task = (await ask(env, ENGLISH_QUESTION, source="voice", question_language=language))["id"]
    row = env.svc.db.one(
        "SELECT answer_lang, lang_source FROM research_tasks WHERE id=?", [int(task)]
    )
    assert (row["answer_lang"], row["lang_source"]) == ("en", "typed")
