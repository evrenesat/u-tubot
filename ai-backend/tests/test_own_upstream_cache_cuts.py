"""A cut built on a user's own upstream is that user's alone: nobody else's cut menu shows it.

Issue 281: a user can point their upstream at anything, so what their cut picked must not decide
what another user reads. The row carries the user, the cache key carries their scope, and the four
readers that choose a stored cut by video, version and model only read the server's (`user IS NULL`).
"""

from __future__ import annotations

import hashlib
import sqlite3

import pytest

from tests.conftest import OTHER_TOKEN
from tests.test_cuts_adjust import (
    DURATION_A,
    ID_A,
    ID_B,
    PRESET,
    RELEASE_A,
    SCALE,
    dialogue,
    params_b,
    srt,
)
from tests.test_cuts_api import (
    cuts_env,  # noqa: F401  (the fixture)
    httpx_client,
    post_cut,
    set_transcript,
    wait_ready,
)
from tests.test_cuts_film import ANSWER, Addon, film_params, post_film
from tests.test_films import public
from utubot.config import LLMTask
from utubot.cuts import CutService
from utubot.db import Database
from utubot.films import FilmSubtitles
from utubot.userproviders import UserProvider, bind_call, unbind_call

VID = "abcdefghijk"
PRESET_ID = "cut-answer"
OWN = "https://models.example.com/v1"


def answer(label: str) -> dict:
    return {"parts": [{"from": 1, "to": 2, "label": label}], "summary": "s", "kept_s": 10}


def use_own_upstream(env, user: str = "owner") -> None:
    env.svc.user_providers.set(user, OWN, "pk-" + user)


def cut_owners(env, video_id: str = VID) -> list[str | None]:
    """The `user` of every stored cut of one video, oldest first (None: the server made it)."""
    rows = env.svc.db.all("SELECT user FROM cuts WHERE video_id=? ORDER BY created_at", [video_id])
    return [row["user"] for row in rows]


async def wait_ready_with(client, request_id: str, *, wait_ms: int = 5000) -> dict:
    r = await client.get(f"/v1/cuts/{request_id}", params={"wait_ms": wait_ms})
    return r.json()


async def post_cut_as(client, video_id: str, params: dict | None, **body):
    return await client.post(f"/v1/videos/{video_id}/cuts", params=params, json=body)


async def preset_state(
    client, video_id: str, params: dict | None = None, *, preset_id: str = PRESET_ID
) -> dict:
    listed = await client.get(f"/v1/videos/{video_id}/cuts", params=params)
    assert listed.status_code == 200, listed.text
    return next(p for p in listed.json()["presets"] if p["id"] == preset_id)


async def test_an_own_upstream_cut_is_delivered_to_its_owner_only(cuts_env):  # noqa: F811
    set_transcript(cuts_env.fetcher)
    cuts_env.llm.cut_answers = [answer("OWN")]
    cuts_env.llm.cut_answer = answer("SERVER")
    use_own_upstream(cuts_env)

    made = await post_cut(cuts_env, preset=PRESET_ID)
    assert made.status_code == 200, made.text
    doc = await wait_ready(cuts_env, made.json()["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    assert doc["cut"]["parts"][0]["label"] == "OWN"
    assert cut_owners(cuts_env) == ["owner"]

    partner = httpx_client(cuts_env, OTHER_TOKEN)
    try:
        shown = await preset_state(partner, VID)
        assert shown["state"] == "none" and "cut" not in shown
        calls = len(cuts_env.llm.cut_calls)
        made = await partner.post(f"/v1/videos/{VID}/cuts", json={"preset": PRESET_ID})
        assert made.status_code == 200, made.text
        theirs = await wait_ready_with(partner, made.json()["request_id"])
        assert theirs["state"] == "ready", theirs.get("error")
        assert theirs["cut"]["parts"][0]["label"] == "SERVER"
        assert len(cuts_env.llm.cut_calls) == calls + 1
    finally:
        await partner.aclose()
    assert cut_owners(cuts_env) == ["owner", None]


async def test_an_own_upstream_caller_is_not_served_a_server_cut(cuts_env):  # noqa: F811
    set_transcript(cuts_env.fetcher)
    cuts_env.llm.cut_answer = answer("SERVER")
    partner = httpx_client(cuts_env, OTHER_TOKEN)
    try:
        made = await partner.post(f"/v1/videos/{VID}/cuts", json={"preset": PRESET_ID})
        assert made.status_code == 200, made.text
        theirs = await wait_ready_with(partner, made.json()["request_id"])
        assert theirs["state"] == "ready", theirs.get("error")
    finally:
        await partner.aclose()
    assert cut_owners(cuts_env) == [None]

    use_own_upstream(cuts_env)
    made = await post_cut(cuts_env, preset=PRESET_ID)
    assert made.status_code == 200, made.text
    doc = await wait_ready(cuts_env, made.json()["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    assert doc["cut"]["parts"][0]["label"] == "SERVER"
    assert cuts_env.llm.requests[-1]["auth"] == "Bearer pk-owner"
    assert len(cuts_env.llm.cut_calls) == 2
    assert cut_owners(cuts_env) == [None, "owner"]


async def film_adjust_env(env, *, own_upstream: bool):
    """The `adjust_env` of tests/test_cuts_adjust.py: release A of one film is built by the owner,
    on their own upstream when `own_upstream`, so the cut of A is theirs or the server's."""
    env.cfg.llm.cuts = LLMTask(model="cutmodel")
    env.cfg.cuts.poll_s = 0.02
    env.cfg.cuts.wait_ms_cap = 3000
    env.cfg.cuts.default_wait_ms = 0
    env.addon = Addon()
    env.addon.items = [
        {
            "id": "a",
            "url": "http://subs.test/a.srt",
            "lang": "eng",
            "subtitleFileName": "The.Movie.1994.25fps.srt",
        },
        {
            "id": "b",
            "url": "http://subs.test/b.srt",
            "lang": "eng",
            "subtitleFileName": "The.Movie.1994.23976fps.srt",
        },
    ]
    env.addon.files = {"/a.srt": srt(dialogue()), "/b.srt": srt(dialogue(SCALE, 2.0))}
    env.svc.cuts.films = FilmSubtitles(env.cfg.films, env.addon.transport(), public)
    env.cfg.films.subtitles_url = "http://addon.test"
    env.llm.cut_answer = ANSWER
    if own_upstream:
        use_own_upstream(env)
    first = await post_film(
        env,
        video_id=ID_A,
        params=film_params(release=RELEASE_A, duration_ms=DURATION_A),
        preset=PRESET,
    )
    doc = await wait_ready(env, first.json()["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    env.calls_after_a = len(env.llm.cut_calls)
    return env


@pytest.fixture
async def own_adjust_env(env):
    return await film_adjust_env(env, own_upstream=True)


@pytest.fixture
async def shared_adjust_env(env):
    return await film_adjust_env(env, own_upstream=False)


async def test_an_own_upstream_cut_of_another_release_is_not_offered_or_reused(own_adjust_env):
    env = own_adjust_env
    assert cut_owners(env, ID_A) == ["owner"]
    partner = httpx_client(env, OTHER_TOKEN)
    try:
        shown = await preset_state(partner, ID_B, params_b(), preset_id=PRESET)
        assert shown["state"] == "none" and "adjust_from" not in shown

        refused = await post_cut_as(partner, ID_B, params_b(), preset=PRESET, adjust_from=ID_A)
        assert refused.status_code == 400, refused.text

        made = await post_cut_as(partner, ID_B, params_b(), preset=PRESET)
        assert made.status_code == 200, made.text
        doc = await wait_ready_with(partner, made.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        assert "adjusted_from" not in doc["cut"]
        assert len(env.llm.cut_calls) == env.calls_after_a + 1
    finally:
        await partner.aclose()
    assert cut_owners(env, ID_A) == ["owner"] and cut_owners(env, ID_B) == [None]


async def test_the_server_cut_of_another_release_is_still_offered_and_moved(shared_adjust_env):
    env = shared_adjust_env
    assert cut_owners(env, ID_A) == [None]
    partner = httpx_client(env, OTHER_TOKEN)
    try:
        shown = await preset_state(partner, ID_B, params_b(), preset_id=PRESET)
        assert shown["state"] == "none"
        assert shown["adjust_from"] == {"video_id": ID_A, "release": "The.Movie.1994.25fps.mkv"}

        made = await post_cut_as(partner, ID_B, params_b(), preset=PRESET, adjust_from=ID_A)
        assert made.status_code == 200, made.text
        doc = await wait_ready_with(partner, made.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        assert doc["cut"]["adjusted_from"]["video_id"] == ID_A
        assert len(env.llm.cut_calls) == env.calls_after_a
    finally:
        await partner.aclose()
    assert cut_owners(env, ID_A) == [None] and cut_owners(env, ID_B) == [None]


def test_the_cuts_column_is_added_to_an_old_database(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE cuts(cache_key TEXT PRIMARY KEY, video_id TEXT NOT NULL, version TEXT NOT NULL,"
        " model TEXT NOT NULL, transcript_hash TEXT NOT NULL, json TEXT NOT NULL,"
        " created_at REAL NOT NULL)"
    )
    conn.execute(
        "INSERT INTO cuts(cache_key,video_id,version,model,transcript_hash,json,created_at)"
        " VALUES('k','v','cut:1','m','t','{}',0)"
    )
    conn.commit()
    conn.close()
    database = Database(str(path))
    assert database.one("SELECT user FROM cuts WHERE cache_key='k'")["user"] is None
    database.close()


def test_the_server_cut_key_does_not_change():
    server = hashlib.sha256(f"{VID}|v|m|t".encode()).hexdigest()
    assert CutService._cache_key(VID, "v", "m", "t") == server
    tokens = bind_call("owner", UserProvider(OWN, "pk-owner"))
    try:
        assert CutService._cache_key(VID, "v", "m", "t") != server
    finally:
        unbind_call(tokens)
    assert CutService._cache_key(VID, "v", "m", "t") == server
