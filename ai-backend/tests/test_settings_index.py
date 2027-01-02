"""Settings search index (`GET /v1/settings/index`): completeness, ranking, help-text and key match, accents."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from utubot import settingsindex as si

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "ai" / "settings" / "schema.json"


@pytest.fixture
def schema():
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def index(schema):
    return si.build(schema)


def keys(results):
    return [r["key"] for r in results]


def test_every_schema_setting_is_in_the_index(schema, index):
    assert [e["key"] for e in index] == [s["key"] for s in schema["settings"]]
    for entry in index:
        assert entry["title"] and entry["help"] and entry["path"]


def test_each_setting_is_found_by_its_own_title(index):
    for entry in index:
        assert entry["key"] in keys(si.search(index, entry["title"])), entry["key"]


def test_each_setting_is_found_by_a_word_of_its_own_help_text(index):
    for entry in index:
        first = si.words_of(entry["help"])[0]
        hits = si.search(index, first, limit=len(index))
        assert entry["key"] in keys(hits), entry["key"]


def test_a_title_match_ranks_above_a_help_match(index):
    results = si.search(index, "summary")
    ranks = [r["rank"] for r in results]
    assert ranks == sorted(ranks, key=["title", "path", "help"].index)
    assert results[0]["rank"] == "title"


def test_the_key_is_not_a_search_field(index):
    crafted = [
        {
            "key": "x.zebra_flag",
            "title": "Other",
            "path": "Other",
            "help": "Other",
            "group": "g",
            "type": "bool",
        },
        {
            "key": "x.plain",
            "title": "Zebra",
            "path": "Other",
            "help": "Other",
            "group": "g",
            "type": "bool",
        },
    ]
    assert keys(si.search(crafted, "zebra")) == ["x.plain"]
    assert "ai.summary_panel" not in keys(si.search(index, "summary_panel"))


def test_a_broad_query_returns_every_match_without_a_cap(index):
    def expected(query):
        ws = si.words_of(query)
        return [
            e["key"]
            for e in index
            if all(
                any(word in si.fold(e[field]) for field in ("title", "path", "help")) for word in ws
            )
        ]

    for query in ("a", "e"):
        results = si.search(index, query)
        assert len(results) == len(expected(query)), query
        assert len(results) > 50, query


def test_a_help_only_match_is_found_with_its_snippet(index):
    hit = next(r for r in si.search(index, "browse") if r["key"] == "ai.summary_panel")
    assert hit["rank"] == "help"
    assert "browse" in hit["snippet"].lower()


def test_the_schema_help_field_is_searched_too(index):
    for query, key in (
        ("unwant", "ai.assess"),
        ("marks", "ai.assess"),
        ("focused", "ai.summary_panel"),
        ("short", "ai.summary_panel"),
    ):
        hits = si.search(index, query)
        hit = next((r for r in hits if r["key"] == key), None)
        assert hit is not None, query
        assert hit["rank"] == "help"
        assert query in hit["snippet"].lower()


def test_the_index_entry_carries_the_description_and_the_schema_help(schema, index):
    by_key = {e["key"]: e for e in index}
    for setting in schema["settings"]:
        if setting.get("help"):
            assert setting["description"] in by_key[setting["key"]]["help"]
            assert setting["help"] in by_key[setting["key"]]["help"]


def test_the_phone_settings_are_in_the_index_and_found_by_path_and_title(index):
    keys = {e["key"] for e in index}
    for key in (
        "phone.server",
        "phone.unpair",
        "phone.app_updates",
        "phone.stand_on_charger",
        "phone.wake_word_enabled",
        "phone.listen_scope",
        "phone.release_mic_for_other_apps",
        "phone.sleep_after_min",
        "phone.sleep_awake_charging",
        "phone.pause_listening",
        "phone.sensitivity",
        "phone.input_gain",
        "phone.mic_source",
        "phone.max_record_s",
        "phone.spoken_detail",
        "phone.send_after_s",
        "phone.prompt_timeout_s",
        "phone.theme_mode",
    ):
        assert key in keys, key
    voice = si.search(index, "Voice")
    assert any(r["key"] == "phone.wake_word_enabled" and r["rank"] == "path" for r in voice)
    theme = si.search(index, "Theme")
    assert theme and theme[0]["key"] == "phone.theme_mode"
    assert theme[0]["rank"] == "title"
    assert all(r["key"] != "phone.theme_mode" for r in si.search(index, "theme_mode"))
    assert all(r["key"] != "phone.stand_on_charger" for r in si.search(index, "stand_on_charger"))


def test_the_phone_help_phrases_are_found_online_as_offline(index):
    for query, key in (
        ("quiet voices", "phone.input_gain"),
        ("copes", "phone.input_gain"),
        ("diagnostics line in Settings", "phone.input_gain"),
        ("steady level", "phone.mic_source"),
        ("best choice", "phone.mic_source"),
        ("raw sound", "phone.mic_source"),
        ("noisy", "phone.mic_source"),
        ("not on every phone", "phone.mic_source"),
        ("general source", "phone.mic_source"),
        ("many phones", "phone.mic_source"),
        ("level changes", "phone.mic_source"),
        ("test builds", "phone.mic_source"),
        ("plays a file", "phone.mic_source"),
        ("running", "phone.wake_word_enabled"),
        ("on screen", "phone.wake_word_enabled"),
    ):
        hits = si.search(index, query, limit=len(index))
        hit = next((r for r in hits if r["key"] == key), None)
        assert hit is not None, query
        assert hit["rank"] in ("title", "help"), query
        folded = si.fold(hit["help"])
        assert all(word in folded for word in si.words_of(query)), query


def test_search_is_accent_and_case_insensitive():
    index = [
        {
            "key": "k",
            "title": "Café mode",
            "path": "Cuts",
            "help": "Naïve text",
            "group": "cuts",
            "type": "bool",
        }
    ]
    assert keys(si.search(index, "CAFE")) == ["k"]
    assert keys(si.search(index, "naive")) == ["k"]
    assert keys(si.search(index, "café")) == ["k"]


def test_every_word_must_match(index):
    assert si.search(index, "summary panel")
    assert si.search(index, "summary zzzqq") == []


def test_empty_query_returns_nothing(index):
    assert si.search(index, "   ") == []


def test_a_path_match_is_ranked_below_a_title_match(index):
    results = si.search(index, "cuts")
    ranks = [r["rank"] for r in results]
    assert "path" in ranks and "title" in ranks
    assert ranks == sorted(ranks, key=["title", "path", "help"].index)


async def test_route_answers_with_the_ranked_results(env):
    env.cfg.settings_sync.enabled = True
    r = await env.client.get("/v1/settings/index", params={"q": "summary panel"})
    assert r.status_code == 200
    body = r.json()
    assert body["query"] == "summary panel"
    assert body["results"][0]["key"] == "ai.summary_panel"
    assert body["results"][0]["path"]


async def test_route_returns_every_match_for_a_broad_query(env):
    env.cfg.settings_sync.enabled = True
    r = await env.client.get("/v1/settings/index", params={"q": "a"})
    assert r.status_code == 200
    assert len(r.json()["results"]) > 50


async def test_route_is_off_when_settings_sync_is_off(env):
    env.cfg.settings_sync.enabled = False
    assert (await env.client.get("/v1/settings/index", params={"q": "panel"})).status_code == 404
