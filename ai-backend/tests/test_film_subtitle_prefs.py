"""The remembered subtitle choice of the films (the account default and one choice per title), and the TV's "Request subtitles"."""

from __future__ import annotations

import pytest

from tests.test_film_subtitle_picker import PARAMS
from tests.test_film_subtitle_picker import picker_env as picker_env  # noqa: PLC0414
from tests.test_voice_api import anon_client
from utubot.film_subtitle_prefs import SubtitlePrefs, SubtitlePrefsError, validate

TITLE = "tt0118480:1:22"

SAVED = {
    "default": {
        "on": True,
        "lang": "tr",
        "last": {"kind": "addon", "lang": "tr", "release": "GROUP"},
    },
    "titles": {TITLE: {"on": False, "lang": "", "last": None}},
}


async def test_the_prefs_round_trip_and_a_new_user_is_on_with_no_language_of_their_own(picker_env):
    before = await picker_env.client.get("/v1/films/prefs/subtitles")

    assert before.status_code == 200
    assert before.json() == {"default": {"on": True, "lang": "", "last": None}, "titles": {}}

    put = await picker_env.client.put("/v1/films/prefs/subtitles", json=SAVED)
    after = await picker_env.client.get("/v1/films/prefs/subtitles")

    assert put.status_code == 200, put.text
    assert after.json() == SAVED

    unchosen = await picker_env.client.put(
        "/v1/films/prefs/subtitles",
        json={"default": {"on": True, "lang": "", "last": None}, "titles": {}},
    )

    assert unchosen.status_code == 200, unchosen.text
    assert (await picker_env.client.get("/v1/films/prefs/subtitles")).json() == {
        "default": {"on": True, "lang": "", "last": None},
        "titles": {},
    }


async def test_a_series_choice_does_not_change_the_default(picker_env):
    await picker_env.client.put("/v1/films/prefs/subtitles", json=SAVED)
    await picker_env.client.put(
        "/v1/films/prefs/subtitles",
        json={**SAVED, "titles": {TITLE: {"on": True, "lang": "de", "last": None}}},
    )

    got = (await picker_env.client.get("/v1/films/prefs/subtitles")).json()

    assert got["default"] == SAVED["default"]
    assert got["titles"][TITLE] == {"on": True, "lang": "de", "last": None}


async def test_the_prefs_refuse_a_bad_value_and_keep_the_last_good_one(picker_env):
    await picker_env.client.put("/v1/films/prefs/subtitles", json=SAVED)

    bad = await picker_env.client.put("/v1/films/prefs/subtitles", json={"default": {"on": "yes"}})
    kept = await picker_env.client.get("/v1/films/prefs/subtitles")

    assert bad.status_code == 400 and "error" in bad.json()
    assert kept.json() == SAVED


def test_validation_limits_codes_kinds_and_sizes():
    with pytest.raises(SubtitlePrefsError):
        validate({"default": {"lang": "https://x"}})
    with pytest.raises(SubtitlePrefsError):
        validate({"default": {"last": {"kind": "url", "lang": "en", "release": ""}}})
    with pytest.raises(SubtitlePrefsError):
        validate({"titles": {"x" * 65: {}}})
    with pytest.raises(SubtitlePrefsError):
        validate({"titles": {f"t{i}": {} for i in range(501)}})
    with pytest.raises(SubtitlePrefsError):
        validate([])
    assert validate({}) == {"default": {"on": True, "lang": "", "last": None}, "titles": {}}


def test_a_stored_document_that_is_not_valid_reads_as_the_default(picker_env):
    picker_env.svc.db.execute(
        "INSERT INTO film_prefs(user, subtitle_json) VALUES(?,?)", ["someone", "{not json"]
    )

    assert SubtitlePrefs(picker_env.svc.db).get("someone") == {
        "default": {"on": True, "lang": "", "last": None},
        "titles": {},
    }


async def test_request_subtitles_asks_the_addon_again_and_the_cache_is_used_otherwise(picker_env):
    await picker_env.client.get("/v1/films/subtitles", params=PARAMS)
    await picker_env.client.get("/v1/films/subtitles", params=PARAMS)
    cached = len([u for u in picker_env.addon.requests if "/subtitles/" in u])

    await picker_env.client.get("/v1/films/subtitles", params={**PARAMS, "fresh": "true"})
    fresh = len([u for u in picker_env.addon.requests if "/subtitles/" in u])

    assert cached == 1
    assert fresh == 2


async def test_the_prefs_need_a_signed_in_user(picker_env):
    anon = anon_client(picker_env)

    assert (await anon.get("/v1/films/prefs/subtitles")).status_code == 401
    assert (await anon.put("/v1/films/prefs/subtitles", json=SAVED)).status_code == 401
