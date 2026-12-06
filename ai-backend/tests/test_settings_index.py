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
        assert entry["key"] in keys(si.search(index, first)), entry["key"]


def test_a_title_match_ranks_above_a_help_match(index):
    results = si.search(index, "summary")
    ranks = [r["rank"] for r in results]
    assert ranks == sorted(ranks, key=["title", "path", "help", "key"].index)
    assert results[0]["rank"] == "title"


def test_a_key_match_is_found_and_ranks_last(index):
    hit = next(r for r in si.search(index, "summary_panel") if r["key"] == "ai.summary_panel")
    assert hit["rank"] == "key"
    assert "summary_panel" in hit["snippet"]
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
    assert keys(si.search(crafted, "zebra")) == ["x.plain", "x.zebra_flag"]


def test_each_setting_is_found_by_its_own_key(index):
    for entry in index:
        assert entry["key"] in keys(si.search(index, entry["key"])), entry["key"]


def test_a_help_only_match_is_found_with_its_snippet(index):
    hit = next(r for r in si.search(index, "browse") if r["key"] == "ai.summary_panel")
    assert hit["rank"] == "help"
    assert "browse" in hit["snippet"].lower()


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
    assert ranks == sorted(ranks, key=["title", "path", "help", "key"].index)


async def test_route_answers_with_the_ranked_results(env):
    env.cfg.settings_sync.enabled = True
    r = await env.client.get("/v1/settings/index", params={"q": "summary panel"})
    assert r.status_code == 200
    body = r.json()
    assert body["query"] == "summary panel"
    assert body["results"][0]["key"] == "ai.summary_panel"
    assert body["results"][0]["path"]


async def test_route_is_off_when_settings_sync_is_off(env):
    env.cfg.settings_sync.enabled = False
    assert (await env.client.get("/v1/settings/index", params={"q": "panel"})).status_code == 404
