"""Progress conflicts: the per-user rule (ask, furthest, newest) and its API."""

from __future__ import annotations

import pytest

from utubot.db import Database
from utubot.film_progress import DEFAULT_CONFLICT_MODE, ProgressError, ProgressPrefs

NOW = 1_800_000_000_000


@pytest.fixture
def prefs():
    database = Database(":memory:")
    yield ProgressPrefs(database)
    database.close()


def test_the_default_is_ask(prefs):
    assert DEFAULT_CONFLICT_MODE == "ask"
    assert prefs.conflict_mode("u") == "ask"


@pytest.mark.parametrize("mode", ["ask", "furthest", "newest"])
def test_each_mode_can_be_set_and_is_kept(prefs, mode):
    assert prefs.set_conflict_mode("u", mode) == mode
    assert prefs.conflict_mode("u") == mode
    assert prefs.conflict_mode("other") == "ask"


def test_the_setting_keeps_the_stremio_switch(prefs):
    prefs.db.execute("INSERT INTO film_prefs(user, stremio_sync) VALUES(?,?)", ["u", 1])
    prefs.set_conflict_mode("u", "furthest")
    row = prefs.db.one("SELECT stremio_sync, progress_conflict FROM film_prefs WHERE user='u'")
    assert (row["stremio_sync"], row["progress_conflict"]) == (1, "furthest")


@pytest.mark.parametrize("bad", ["", "Ask", "park", None, 1, ["furthest"]])
def test_an_invalid_mode_is_refused_and_nothing_changes(prefs, bad):
    prefs.set_conflict_mode("u", "furthest")
    with pytest.raises(ProgressError, match="progress_conflict"):
        prefs.set_conflict_mode("u", bad)
    assert prefs.conflict_mode("u") == "furthest"


async def test_the_api_gets_puts_and_refuses_the_mode(env):
    c = env.client
    assert (await c.get("/v1/films/prefs/progress")).json() == {"progress_conflict": "ask"}
    r = await c.put("/v1/films/prefs/progress", json={"progress_conflict": "furthest"})
    assert r.status_code == 200 and r.json() == {"progress_conflict": "furthest"}
    assert (await c.get("/v1/films/prefs/progress")).json() == {"progress_conflict": "furthest"}
    bad = await c.put("/v1/films/prefs/progress", json={"progress_conflict": "park"})
    assert bad.status_code == 400 and "progress_conflict" in bad.json()["error"]
    assert (await c.get("/v1/films/prefs/progress")).json() == {"progress_conflict": "furthest"}


async def test_the_api_needs_a_signed_in_user(env):
    import httpx

    anon = httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")
    assert (await anon.get("/v1/films/prefs/progress")).status_code in (401, 403)
    assert (await anon.put("/v1/films/prefs/progress", json={})).status_code in (401, 403)
