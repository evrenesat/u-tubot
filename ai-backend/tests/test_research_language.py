"""Phone research: one language end to end. The answer's language is decided before the writer runs (the speech
recogniser's language, else the typed question's, else the user's last answer's, else the default); the writer is told
to write every field in it; a reply in another language gets one repair round; what is still foreign is dropped, never
published mixed; the spoken answer uses the voice of that language or none. No network: the writer is a fake."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys

import pytest

from tests.test_research import (  # noqa: F401  (the `world` fixture)
    DOC,
    GOOD,
    IMG_URL,
    PAGE_URL,
    ask,
    finished,
    speech_ready,
    with_tv,
    world,  # noqa: F401
)
from utubot.research import LANGUAGE_RULE, REPAIR_NOTE, WRITE_SYSTEM, language_problems
from utubot.research_lang import (
    detect_language,
    drop_other_sentences,
    other_language,
    prose,
    question_language,
)

LANGS = ("en", "tr", "de", "fr", "es", "it", "pt", "nl")
ENGLISH = "Who built this bridge?"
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
ENGLISH_ANSWER = {
    "document": DOC,
    "spoken": "It is the harbour bridge, opened in 1932. It links two shores.",
    "blocks": [
        {"type": "text", "markdown": "The bridge opened in **1932** [1]. It links two shores."},
        {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
    ],
}
TURKISH_VIDEO = "tr1234567ab"
TURKISH_CONTEXT_SCREEN = {
    "screen": "player",
    "video_id": TURKISH_VIDEO,
    "title": "Aile Neden Bitti?",
    "position_s": 452,
    "paused": True,
    "duration_s": 1320,
}
TURKISH_LINES = [
    (450.0, 455.0, "Babası evi terk etti ve anne çocuklarla kaldı."),
    (455.0, 460.0, "Bu aile neden dağıldı, bunu merak ediyorum."),
]


async def _finish(env, question, *, asked=None):
    extra = {"question_language": asked} if asked is not None else {}
    task = (await ask(env, question, **extra))["id"]
    return await speech_ready(env, task), task


# ---- detection -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Who directed this film?", "en"),
        ("Bu filmi kim yönetti?", "tr"),
        ("Aile neden bitti? Babası evi terk etti ve anne çocuklarla kaldı.", "tr"),
        ("Die Familie hat sich getrennt, weil der Vater das Haus verlassen hat.", "de"),
        ("Who is the man in the picture?", "en"),
    ],
)
def test_the_typed_question_is_detected_offline(text, expected):
    assert detect_language(prose(text), LANGS) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Wie is die acteur in deze film?", "nl"),
        ("Oyuncu kim?", "tr"),
        ("Who is the actor in this film?", "en"),
        ("Wer ist der Schauspieler in diesem Film?", "de"),
        ("Kim bu filmde oynuyor?", "tr"),
        ("Wer spielt in diesem Film mit?", "de"),
        ("Quién actúa en esta película?", "es"),
        ("Who directed this film?", "en"),
    ],
)
def test_the_typed_question_is_detected_by_the_library(text, expected):
    assert question_language(text, LANGS) == expected


@pytest.mark.parametrize("text", ["okay", "Wat is dat?", "Was ist das?", "Qui est-ce?"])
def test_a_short_question_the_library_is_not_sure_of_is_left_to_the_fallback(text):
    assert question_language(text, LANGS) is None


def test_the_question_detector_only_answers_in_the_listed_languages():
    assert question_language("Oyuncu kim?", ("en", "de")) is None
    assert question_language("Oyuncu kim?", ("en",)) is None
    assert question_language("完全に中国語です", LANGS) == "other"


def test_the_app_starts_and_the_question_is_left_to_the_fallback_without_the_research_extra():
    script = (
        "import sys\n"
        "sys.modules['lingua'] = None\n"
        "sys.modules['trafilatura'] = None\n"
        "import utubot.app\n"
        "from utubot.research_lang import question_language\n"
        "assert question_language('Who directed this film?', ('en', 'de')) is None\n"
        "assert question_language('Oyuncu kim?', ('en', 'tr')) is None\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_a_short_or_unclear_question_is_not_detected():
    assert detect_language(prose("okay"), LANGS) is None
    assert detect_language(prose("bridge"), LANGS) is None


def test_a_script_outside_the_list_is_other_not_a_guess():
    assert detect_language("完全に中国語です", LANGS) == "other"


def test_an_english_reply_with_a_quoted_turkish_word_is_still_english():
    text = 'The word "köprü" means bridge, and the bridge opened in 1932 [1].'
    assert other_language(text, "en", LANGS) is None


def test_a_turkish_sentence_is_dropped_from_an_english_text_and_the_rest_kept():
    text = "The family broke up. Babası evi terk etti ve anne çocuklarla kaldı. The mother stayed."
    kept, dropped = drop_other_sentences(text, "en", LANGS, 400)
    assert dropped == 1 and "Babası" not in kept and "The mother stayed." in kept


# ---- the owner's case: English question, Turkish screen, English reply ---------------------------


def _turkish_transcript(env):
    env.svc.transcripts.store_client_captions(
        TURKISH_VIDEO,
        " ".join(text for _s, _e, text in TURKISH_LINES),
        "tr",
        "auto",
        segments=TURKISH_LINES,
    )


async def test_the_owners_case_the_writer_is_told_english_and_the_answer_is_english(env, world):  # noqa: F811
    _turkish_transcript(env)
    await with_tv(env, TURKISH_CONTEXT_SCREEN)
    world.replies = [json.dumps(ENGLISH_ANSWER)]
    view, task = await _finish(env, "What is the story of this video?")
    row = env.svc.db.one(
        "SELECT answer_lang, lang_source FROM research_tasks WHERE id=?", [int(task)]
    )
    assert row["answer_lang"] == "en" and row["lang_source"] == "typed"
    system = world.last_messages[0]["content"]
    user = world.last_messages[1]["content"]
    assert "Babası evi terk etti" in user and "Aile Neden Bitti?" in user
    assert LANGUAGE_RULE.format(language="English") in system
    assert "Write every field (spoken, blocks, document) in English." in system
    assert view["answer"]["spoken"].startswith("It is the harbour bridge")


async def test_a_turkish_reply_to_an_english_question_gets_one_repair_naming_the_language(
    env,
    world,  # noqa: F811
):
    await with_tv(env, TURKISH_CONTEXT_SCREEN)
    world.replies = [json.dumps(TURKISH_ANSWER), json.dumps(ENGLISH_ANSWER)]
    view, _task = await _finish(env, "What is the story of this video?")
    assert world.kinds().count("write") == 2
    repair = world.last_messages[-1]["content"]
    assert "must be written in English" in repair
    assert repair.startswith(REPAIR_NOTE.split("\n")[0].split(".")[0])
    assert view["answer"]["spoken"].startswith("It is the harbour bridge")
    assert all(
        b.get("markdown", "") == "" or "köprü" not in b["markdown"]
        for b in view["answer"]["blocks"]
    )


async def test_a_reply_still_mixed_after_the_repair_is_published_only_in_english(env, world):  # noqa: F811
    await with_tv(env, TURKISH_CONTEXT_SCREEN)
    mixed = {
        "document": DOC,
        "spoken": "It is the harbour bridge, opened in 1932. Bu köprü çok eskidir ve şehrin simgesidir.",
        "blocks": [
            {"type": "text", "markdown": "The bridge opened in **1932** [1]. It links two shores."},
            {
                "type": "text",
                "markdown": "Bu köprü 1932 yılında açıldı ve iki yakayı birbirine bağlar [1].",
            },
            {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
        ],
    }
    world.replies = [json.dumps(mixed), json.dumps(mixed)]
    view, _task = await _finish(env, "What is the story of this video?")
    texts = " ".join(b.get("markdown", "") for b in view["answer"]["blocks"])
    assert "Bu köprü" not in texts and "Bu köprü" not in view["answer"]["spoken"]
    assert "The bridge opened in" in texts
    assert "Bu köprü" not in view["answer"]["document"]["markdown"]
    assert any(s["text"] == "Keeping only the parts in English" for s in view["steps"])


async def test_the_spoken_answer_uses_the_english_voice_and_never_the_turkish_text(env, world):  # noqa: F811
    await with_tv(env, TURKISH_CONTEXT_SCREEN)
    world.replies = [json.dumps(ENGLISH_ANSWER)]
    view, _task = await _finish(env, "What is the story of this video?")
    assert view["speech"] == "ready"
    voices = {r["voice"] for r in world.speech}
    assert voices == {env.svc.cfg.research.tts_voices["en"]}
    assert all("köprü" not in r["input"] for r in world.speech)


# ---- a Turkish question: Turkish voice or no voice, never English ----------------------------------


async def test_a_turkish_question_with_no_turkish_voice_gets_no_voice_and_the_reason(env, world):  # noqa: F811
    env.svc.cfg.research.tts_voices = {"en": "Jasper"}  # the owner's map, without Turkish
    world.replies = [json.dumps(TURKISH_ANSWER)]
    task = (await ask(env, "Bu köprü neden önemli?"))["id"]
    view = await finished(env, task)
    for _ in range(40):
        view = (await env.client.get(f"/v1/me/research/{task}")).json()
        if view["speech"] != "pending":
            break
        await asyncio.sleep(0.03)
    assert view["answer_lang"] == "tr"
    assert view["speech"] == "none" and view["speech_reason"] == "no voice for Turkish"
    assert world.speech == []
    assert (await env.client.get(f"/v1/me/research/{task}/speech")).status_code == 404


async def test_the_tts_voice_is_the_default_language_voice_when_tts_voices_has_none(env, world):  # noqa: F811
    env.svc.cfg.research.tts_voices = {}
    env.svc.cfg.research.tts_voice = "Bella"
    world.replies = [json.dumps(ENGLISH_ANSWER)]
    view, _task = await _finish(env, "Who built this bridge?")
    assert view["speech"] == "ready"
    assert {r["voice"] for r in world.speech} == {"Bella"}


async def test_a_language_without_a_voice_is_not_read_with_the_tts_voice(env, world):  # noqa: F811
    env.svc.cfg.research.tts_voices = {}
    env.svc.cfg.research.tts_voice = "Bella"
    world.replies = [json.dumps(TURKISH_ANSWER)]
    view = await finished(env, (await ask(env, "Bu köprü neden önemli?"))["id"])
    assert view["answer_lang"] == "tr"
    assert env.svc.research.voice_of("tr") is None


async def test_a_turkish_question_with_a_turkish_voice_is_spoken_with_that_voice(env, world):  # noqa: F811
    env.svc.cfg.research.tts_voices = {"en": "Jasper", "tr": "Bella"}
    world.replies = [json.dumps(TURKISH_ANSWER)]
    task = (await ask(env, "Bu köprü neden önemli?"))["id"]
    view = await speech_ready(env, task)
    assert view["speech"] == "ready" and view["speech_reason"] is None
    assert {r["voice"] for r in world.speech} == {"Bella"}


async def test_a_turkish_question_is_answered_in_turkish_not_repaired_to_english(env, world):  # noqa: F811
    world.replies = [json.dumps(TURKISH_ANSWER)]
    view = await finished(env, (await ask(env, "Bu köprü neden önemli?"))["id"])
    assert view["answer_lang"] == "tr" and world.kinds().count("write") == 1
    assert "must be written in" not in json.dumps(world.last_messages, ensure_ascii=False)
    assert view["answer"]["spoken"].startswith("Bu köprü")


# ---- language decision order ---------------------------------------------------------------------


async def test_the_speech_recogniser_language_wins_over_the_typed_question(env, world):  # noqa: F811
    world.replies = [json.dumps(ENGLISH_ANSWER)]
    task = (await ask(env, "Bu köprü neden önemli?", question_language="en"))["id"]
    row = env.svc.db.one(
        "SELECT answer_lang, lang_source FROM research_tasks WHERE id=?", [int(task)]
    )
    assert (row["answer_lang"], row["lang_source"]) == ("en", "asked")


@pytest.mark.parametrize(
    "question,expected",
    [
        ("Wie is die acteur in deze film?", "nl"),
        ("Oyuncu kim?", "tr"),
        ("Who is the actor in this film?", "en"),
        ("Wer ist der Schauspieler in diesem Film?", "de"),
    ],
)
async def test_the_short_typed_question_sets_the_answer_language(env, world, question, expected):  # noqa: F811
    env.svc.cfg.research.answer_languages = ["en", "tr", "de", "nl"]
    world.replies = [json.dumps(ENGLISH_ANSWER)]
    task = (await ask(env, question))["id"]
    row = env.svc.db.one(
        "SELECT answer_lang, lang_source FROM research_tasks WHERE id=?", [int(task)]
    )
    assert (row["answer_lang"], row["lang_source"]) == (expected, "typed")


async def test_a_short_question_takes_the_language_of_the_last_answer(env, world):  # noqa: F811
    world.replies = [json.dumps(TURKISH_ANSWER)]
    await finished(env, (await ask(env, "Bu köprü neden önemli?"))["id"])
    world.replies = [json.dumps(TURKISH_ANSWER)]
    task = (await ask(env, "why?"))["id"]
    row = env.svc.db.one(
        "SELECT answer_lang, lang_source FROM research_tasks WHERE id=?", [int(task)]
    )
    assert (row["answer_lang"], row["lang_source"]) == ("tr", "last")


async def test_with_no_history_a_short_question_takes_the_configured_default(env, world):  # noqa: F811
    env.svc.cfg.research.answer_default_lang = "en"
    task = (await ask(env, "why?"))["id"]
    row = env.svc.db.one(
        "SELECT answer_lang, lang_source FROM research_tasks WHERE id=?", [int(task)]
    )
    assert (row["answer_lang"], row["lang_source"]) == ("en", "default")


def test_the_asr_language_is_normalised_to_a_code_on_the_route():
    from utubot.captions.asr import normalize_language

    assert normalize_language("Turkish") == "tr" and normalize_language("en-US") == "en"


# ---- the checks themselves ------------------------------------------------------------------------


def test_the_check_names_each_foreign_field_and_ignores_quotes_and_citations():
    answer = {
        "spoken": "It opened in 1932.",
        "blocks": [
            {
                "type": "text",
                "markdown": 'The Turkish word is "Bu köprü neden önemli" and it opened [1].',
            },
            {"type": "links", "items": [{"title": "S", "url": PAGE_URL}]},
        ],
        "document": {
            "markdown": "The bridge opened in 1932 [1]. It links two shores of the harbour."
        },
    }
    assert language_problems(answer, "en", LANGS) == []
    answer["spoken"] = "Bu köprü 1932 yılında açıldı ve şehrin simgesidir."
    assert language_problems(answer, "en", LANGS) == ["spoken must be written in English"]


def test_the_writer_prompt_carries_the_placeholder_wording_not_the_vague_one():
    assert "in the language of the question" not in WRITE_SYSTEM
    assert "{language_rule}" in WRITE_SYSTEM


def test_the_language_rule_names_the_language_and_the_quotation_exception():
    text = LANGUAGE_RULE.format(language="Turkish")
    assert text.startswith("Write every field (spoken, blocks, document) in Turkish.")
    assert "quote original words only inside quotation marks" in text


# ---- the mixed reply is never published ------------------------------------------------------------


def test_the_conformed_answer_is_only_english_when_the_reply_was_mixed():
    from utubot.config import ResearchConfig
    from utubot.research import Found, conform_language, validate_answer

    mixed = {
        "spoken": "It opened in 1932. Bu köprü çok eskidir ve şehrin simgesidir.",
        "blocks": [
            {"type": "text", "markdown": "The bridge opened in 1932 [1]."},
            {
                "type": "text",
                "markdown": "Bu köprü 1932 yılında açıldı ve iki yakayı birbirine bağlar [1].",
            },
            {"type": "links", "items": [{"title": "S", "url": PAGE_URL}]},
        ],
        "document": DOC,
    }
    cfg = ResearchConfig()
    answer, _problems = validate_answer(
        {**mixed}, cfg, Found([], {IMG_URL: ("cap", PAGE_URL)}), strict_document=False
    )
    out = conform_language(answer or mixed, "en", LANGS, cfg, Found([], {}), "Q")
    rendered = json.dumps(out, ensure_ascii=False)
    assert "Bu köprü" not in rendered and "Babası" not in rendered
    assert "The bridge opened in 1932" in rendered
    assert "Bu köprü çok" not in out["spoken"]


def test_a_reply_with_nothing_in_the_language_says_so_in_that_language():
    from utubot.config import ResearchConfig
    from utubot.research import Found, conform_language

    turkish_only = {
        "spoken": "Bu köprü 1932 yılında açıldı ve şehrin simgesidir.",
        "blocks": [
            {
                "type": "text",
                "markdown": "Bu köprü 1932 yılında açıldı ve iki yakayı birbirine bağlar.",
            }
        ],
    }
    out = conform_language(turkish_only, "en", LANGS, ResearchConfig(), Found([], {}), "Q")
    assert out["blocks"] == [
        {"type": "text", "markdown": "The answer could not be written in English."}
    ]
    assert "Bu köprü" not in json.dumps(out, ensure_ascii=False)
