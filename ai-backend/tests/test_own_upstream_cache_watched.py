"""A watched cut and the scene descriptions of its video stay the own-upstream user's alone.

Issue 281: a user can point their upstream at anything, so what their build produced must not
decide what another user reads. The scene descriptions are read by video alone (the watch-along
assistant, the cut studio), so an own-upstream build stores none and describes the video again for
every build; the cut itself carries `cuts.user` and a cache key with the caller's scope.
"""

from __future__ import annotations

import hashlib
import time

import pytest

from tests.conftest import OTHER_TOKEN
from tests.synth_video import ffmpeg_available
from tests.test_cuts_api import httpx_client
from tests.test_cuts_watched import (
    FINAL_STATES,
    WAIT_DEADLINE_S,
    WAIT_POLL_MS,
    post_watched,
    set_transcript,
    store_video,
    wait_ready,
    watched_env,  # noqa: F401  (the fixture)
)
from utubot.userproviders import UserProvider, bind_call, unbind_call
from utubot.watch import watched_deps_installed
from utubot.watch.service import WatchedBuilder

VID = "abcdefghijk"
OWN = "https://models.example.com/v1"
pytestmark = pytest.mark.skipif(
    not watched_deps_installed() or not ffmpeg_available(), reason="ffmpeg and Pillow are required"
)


def use_own_upstream(env, user: str = "owner") -> None:
    env.svc.user_providers.set(user, OWN, "pk-" + user)


def cut_answer(label: str) -> dict:
    return {"parts": [{"from": 1, "to": 4, "label": label}], "summary": "s", "kept_s": 20}


def cut_owners(env, video_id: str = VID) -> list[str | None]:
    """The `user` of every stored cut of one video, oldest first (None: the server made it)."""
    rows = env.svc.db.all("SELECT user FROM cuts WHERE video_id=? ORDER BY created_at", [video_id])
    return [row["user"] for row in rows]


async def wait_ready_with(client, request_id: str) -> dict:
    """Like `wait_ready`, for another client: one poll can time out on a loaded runner."""
    deadline = time.monotonic() + WAIT_DEADLINE_S
    while True:
        r = await client.get(f"/v1/cuts/{request_id}", params={"wait_ms": WAIT_POLL_MS})
        doc = r.json()
        if doc.get("state") in FINAL_STATES or time.monotonic() > deadline:
            return doc


async def post_watched_as(client, preset: str = "cut-demo"):
    return await client.post(f"/v1/videos/{VID}/cuts", json={"preset": preset, "mode": "watched"})


async def test_an_own_upstream_watched_cut_and_descriptions_are_not_shared(
    watched_env,  # noqa: F811
    tmp_path,
):
    await store_video(watched_env, tmp_path)
    set_transcript(watched_env.fetcher)
    watched_env.llm.cut_answers = [cut_answer("OWN")]
    watched_env.llm.cut_answer = cut_answer("SERVER")
    use_own_upstream(watched_env)

    made = await post_watched(watched_env)
    assert made.status_code == 200, made.text
    doc = await wait_ready(watched_env, made.json()["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    assert doc["cut"]["mode"] == "watched"
    assert doc["cut"]["parts"][0]["label"] == "OWN"
    db = watched_env.svc.db
    assert db.one("SELECT 1 AS n FROM scene_descriptions WHERE video_id=?", [VID]) is None
    assert db.one("SELECT 1 AS n FROM scene_labels WHERE source_key=?", [f"youtube:{VID}"]) is None
    assert cut_owners(watched_env) == ["owner"]

    partner = httpx_client(watched_env, OTHER_TOKEN)
    try:
        described = len(watched_env.llm.describe_calls)
        made = await post_watched_as(partner)
        assert made.status_code == 200, made.text
        theirs = await wait_ready_with(partner, made.json()["request_id"])
        assert theirs["state"] == "ready", theirs.get("error")
        assert theirs["cut"]["parts"][0]["label"] == "SERVER"
        # the partner describes the video itself: nothing of the owner's run is stored to reuse
        assert len(watched_env.llm.describe_calls) > described
    finally:
        await partner.aclose()
    assert cut_owners(watched_env) == ["owner", None]


async def test_an_own_upstream_caller_does_not_read_the_shared_descriptions(
    watched_env,  # noqa: F811
    tmp_path,
):
    await store_video(watched_env, tmp_path)
    set_transcript(watched_env.fetcher)
    watched_env.llm.cut_answer = cut_answer("SERVER")

    partner = httpx_client(watched_env, OTHER_TOKEN)
    try:
        made = await post_watched_as(partner)
        assert made.status_code == 200, made.text
        theirs = await wait_ready_with(partner, made.json()["request_id"])
        assert theirs["state"] == "ready", theirs.get("error")
    finally:
        await partner.aclose()
    assert cut_owners(watched_env) == [None]
    assert watched_env.svc.db.one("SELECT 1 AS n FROM scene_descriptions WHERE video_id=?", [VID])

    use_own_upstream(watched_env)
    described = len(watched_env.llm.describe_calls)
    made = await post_watched(watched_env, preset="cut-highlights-5")
    assert made.status_code == 200, made.text
    doc = await wait_ready(watched_env, made.json()["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    # the owner's second preset describes the video again instead of reusing the server's rows
    assert len(watched_env.llm.describe_calls) > described
    assert watched_env.llm.requests[-1]["auth"] == "Bearer pk-owner"
    assert cut_owners(watched_env) == [None, "owner"]


def test_the_watched_cut_key_carries_the_caller_scope():
    server = hashlib.sha256(f"{VID}|v|m|t|watched|d".encode()).hexdigest()
    assert WatchedBuilder.cut_cache_key(VID, "v", "m", "t", "d") == server
    tokens = bind_call("owner", UserProvider(OWN, "pk-owner"))
    try:
        assert WatchedBuilder.cut_cache_key(VID, "v", "m", "t", "d") != server
    finally:
        unbind_call(tokens)
    assert WatchedBuilder.cut_cache_key(VID, "v", "m", "t", "d") == server
