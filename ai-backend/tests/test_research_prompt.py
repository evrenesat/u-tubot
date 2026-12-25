"""Phone research: the writer prompt answers the question about the moment the viewer spoke, and never pads; the
prompt version is a hash of the prompt parts, so the answer cache never serves an answer written by an older
prompt. No network: the writer is the fake of tests/test_research.py."""

from __future__ import annotations

import hashlib
import json

from tests.test_research import ask, finished, with_tv, world  # noqa: F401  (the `world` fixture)
from utubot import research

QUESTION = "quick: who built the harbour bridge?"
PLAYER_STATE = {"screen": "player", "video_id": "abc123", "position_s": 10.0}


def test_the_writer_is_told_to_answer_about_the_moment():
    assert "about the moment he started speaking" in research.WRITE_SYSTEM
    assert "never open with what he is watching" in research.WRITE_SYSTEM


def test_the_writer_is_told_not_to_restate_the_episode():
    for word in ("title", "season", "episode", "position"):
        assert word in research.WRITE_SYSTEM
    assert "unless the question asks" in research.WRITE_SYSTEM


def test_the_document_hint_has_no_stock_sections():
    for phrase in ("What you're seeing", "Background", "Why it matters"):
        assert phrase not in research.WRITE_SYSTEM


def test_the_document_styles_do_not_ask_for_a_length_to_reach():
    for style in (research.QUICK_DOCUMENT_STYLE, research.ACCURATE_DOCUMENT_STYLE):
        assert "Write " not in style
        assert "As short as the answer allows" in style
    assert str(research.QUICK_DOCUMENT_WORDS_MAX) in research.QUICK_DOCUMENT_STYLE
    assert str(research.ACCURATE_DOCUMENT_WORDS_MAX) in research.ACCURATE_DOCUMENT_STYLE


def test_the_other_pinned_rules_are_still_in_the_prompt():
    for rule in (research.SCREEN_BACKGROUND_RULE, research.CHATTER_RULE, research.SPOILER_RULE):
        assert rule in research.WRITE_SYSTEM


def test_the_prompt_version_is_the_hash_of_the_prompt_parts():
    raw = json.dumps([getattr(research, name) for name in research.PROMPT_PARTS])
    assert research.PROMPT_VERSION == hashlib.sha256(raw.encode()).hexdigest()[:12]
    assert len(research.PROMPT_VERSION) == 12


def test_the_prompt_version_moves_when_a_part_moves(monkeypatch):
    before = research.PROMPT_VERSION
    monkeypatch.setattr(research, "QUICK_STYLE", "a different style")
    assert research.prompt_version() != before


def test_the_cache_key_moves_with_the_prompt_version(monkeypatch):
    base = research.cache_key(QUESTION, PLAYER_STATE, "quick", 30)
    assert base == research.cache_key(QUESTION, PLAYER_STATE, "quick", 30)
    monkeypatch.setattr(research, "PROMPT_VERSION", "0" * 12)
    assert research.cache_key(QUESTION, PLAYER_STATE, "quick", 30) != base


async def test_a_prompt_change_starts_a_new_run(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    await finished(env, (await ask(env, QUESTION))["id"])
    assert world.kinds().count("write") == 1
    monkeypatch.setattr(research, "PROMPT_VERSION", "f" * 12)
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["cached"] is False
    assert world.kinds().count("write") == 2
