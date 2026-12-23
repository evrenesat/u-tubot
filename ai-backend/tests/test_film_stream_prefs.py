"""The per-series stream preference: the store, the additive table and the API round trip."""

from __future__ import annotations

import sqlite3

import pytest

from utubot.db import Database
from utubot.film_stream_prefs import FilmStreamPrefs, StreamPrefError

SERIES = "tt0118480"
SIGNATURE = {
    "addon": "torrentio",
    "provider": "RD+",
    "resolution": 1080,
    "codec": "x264",
    "group": "NTb",
    "pattern": "Stargate.SG-1.S01E##.1080p.WEB.x264-NTb",
    "pack": False,
}


@pytest.fixture
def prefs():
    database = Database(":memory:")
    yield FilmStreamPrefs(database)
    database.close()


def test_a_signature_is_stored_replaced_and_forgotten_per_user(prefs):
    assert prefs.get("u", SERIES) is None
    prefs.set("u", SERIES, SIGNATURE, 10)
    assert prefs.get("u", SERIES) == {"signature": SIGNATURE, "updated_ms": 10}
    assert prefs.get("other", SERIES) is None
    prefs.set("u", SERIES, {"codec": "x265"}, 20)
    assert prefs.get("u", SERIES) == {"signature": {"codec": "x265"}, "updated_ms": 20}
    assert prefs.forget("u", SERIES) is True
    assert prefs.forget("u", SERIES) is False
    assert prefs.get("u", SERIES) is None


@pytest.mark.parametrize(
    "signature",
    [
        None,
        [],
        {},
        {"unknown": "x"},
        {"pack": "yes"},
        {"resolution": True},
        {"resolution": 99999},
        {"group": "x" * 201},
        {"group": 5},
        {"pattern": "x" * 1500, "addon": "y" * 600},
    ],
)
def test_a_bad_signature_is_refused(prefs, signature):
    with pytest.raises(StreamPrefError):
        prefs.set("u", SERIES, signature, 1)


def test_a_manual_signature_is_stored_as_sent_by_the_tv(prefs):
    manual = {**SIGNATURE, "manual": True}
    prefs.set("u", SERIES, manual, 5)
    assert prefs.get("u", SERIES) == {"signature": manual, "updated_ms": 5}


@pytest.mark.parametrize("signature", [{"manual": "yes"}, {"manual": 1}])
def test_a_non_boolean_manual_is_refused(prefs, signature):
    with pytest.raises(StreamPrefError):
        prefs.set("u", SERIES, signature, 1)


def test_the_series_must_be_an_imdb_id(prefs):
    with pytest.raises(StreamPrefError):
        FilmStreamPrefs.check_series("../etc")


def test_the_table_is_added_to_an_existing_database_without_touching_others(tmp_path):
    path = str(tmp_path / "old.db")
    raw = sqlite3.connect(path)
    raw.executescript(
        "CREATE TABLE other_t(user TEXT, title_id TEXT); INSERT INTO other_t VALUES('u','tt1');"
    )
    raw.commit()
    raw.close()

    database = Database(path)
    FilmStreamPrefs(database).set("u", SERIES, SIGNATURE, 5)
    assert FilmStreamPrefs(database).get("u", SERIES)["signature"] == SIGNATURE
    assert database.all("SELECT title_id FROM other_t")[0]["title_id"] == "tt1"
    database.close()

    reopened = Database(path)
    assert FilmStreamPrefs(reopened).get("u", SERIES)["updated_ms"] == 5
    reopened.close()


async def test_the_api_round_trip(env):
    c = env.client
    assert (await c.get(f"/v1/films/stream-prefs/{SERIES}")).json() == {
        "signature": None,
        "updated_ms": 0,
    }

    r = await c.put(f"/v1/films/stream-prefs/{SERIES}", json={"signature": SIGNATURE})
    assert r.status_code == 200, r.text
    assert r.json()["signature"] == SIGNATURE

    got = (await c.get(f"/v1/films/stream-prefs/{SERIES}")).json()
    assert got["signature"] == SIGNATURE and got["updated_ms"] > 0

    assert (await c.delete(f"/v1/films/stream-prefs/{SERIES}")).json() == {
        "ok": True,
        "forgotten": True,
    }
    assert (await c.get(f"/v1/films/stream-prefs/{SERIES}")).json()["signature"] is None


async def test_the_api_refuses_bad_input(env):
    c = env.client
    assert (
        await c.put("/v1/films/stream-prefs/nope", json={"signature": SIGNATURE})
    ).status_code == 400
    assert (
        await c.put(f"/v1/films/stream-prefs/{SERIES}", json={"signature": {"x": 1}})
    ).status_code == 400
    assert (await c.put(f"/v1/films/stream-prefs/{SERIES}", json={})).status_code == 400
    assert (await c.get("/v1/films/stream-prefs/nope")).status_code == 400
