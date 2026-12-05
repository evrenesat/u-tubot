"""The later shelf: a user's slow-pipeline videos grouped waiting, processing and ready."""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from tests.conftest import OTHER_TOKEN

VID1 = "abcdefghijk"
VID2 = "bcdefghijkl"
VID3 = "cdefghijklm"
VID4 = "defghijklmn"


@pytest.fixture(autouse=True)
async def idle_jobs(env):
    """The caption worker polls every 50 ms in tests and would claim the queued rows a test sets."""
    await env.svc.jobs.stop()


def add_job(
    env,
    video_id: str,
    *,
    user: str = "owner",
    kind: str = "captions",
    status: str = "queued",
    progress: float = 0.0,
    updated_at: float | None = None,
    title: str | None = None,
) -> None:
    now = updated_at if updated_at is not None else time.time()
    env.svc.db.execute(
        "INSERT INTO jobs(id,user,video_id,lang,translate_to,status,progress,created_at,"
        "updated_at,kind,title,priority) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            f"job{video_id[:4]}{kind}{int(now)}",
            user,
            video_id,
            "en",
            "en",
            status,
            progress,
            now - 60,
            now,
            kind,
            title,
            1,
        ],
    )


def add_cut(
    env,
    video_id: str,
    *,
    user: str = "owner",
    state: str = "waiting",
    progress: float | None = 0.0,
    updated_at: float | None = None,
) -> None:
    now = updated_at if updated_at is not None else time.time()
    env.svc.db.execute(
        "INSERT INTO cut_requests(id,user,video_id,source,preset_id,prompt,state,error,"
        "created_at,updated_at,mode,progress) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            f"cut{video_id[:4]}{int(now)}",
            user,
            video_id,
            "API token",
            "cut-demo",
            None,
            state,
            None,
            now - 60,
            now,
            "quick",
            progress,
        ],
    )


def add_inbox(
    env,
    video_id: str,
    kind: str,
    *,
    user: str = "owner",
    title: str | None = None,
    created_at: float | None = None,
    dismissed: bool = False,
) -> None:
    now = created_at if created_at is not None else time.time()
    env.svc.db.execute(
        "INSERT INTO inbox(user,video_id,kind,result_id,title,thumbnail,created_at,dismissed)"
        " VALUES(?,?,?,?,?,?,?,?)",
        [
            user,
            video_id,
            kind,
            "en",
            title,
            f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
            now,
            1 if dismissed else 0,
        ],
    )


def groups(body):
    return {group["state"]: group["videos"] for group in body["groups"]}


def partner_client(env):
    return httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )


async def test_no_pipeline_videos_has_the_three_empty_groups(env):
    r = await env.client.get("/v1/shelf")
    assert r.status_code == 200, r.text
    assert r.json() == {
        "groups": [
            {"state": "waiting", "videos": []},
            {"state": "processing", "videos": []},
            {"state": "ready", "videos": []},
        ]
    }


async def test_jobs_cuts_and_results_land_in_their_groups(env):
    base = time.time()
    env.svc.transcripts.store_meta(
        VID1,
        {
            "title": "Waiting one",
            "thumbnail_url": "https://i.ytimg.com/vi/waiting.jpg",
            "duration_s": 633.0,
        },
    )
    add_job(env, VID1, status="queued", updated_at=base - 30)
    add_job(env, VID2, kind="transcript", status="running", progress=0.4, updated_at=base - 20)
    add_cut(env, VID3, state="building", progress=0.7, updated_at=base - 10)
    add_job(env, VID4, status="ready", updated_at=base)
    add_inbox(env, VID4, "summary", title="A title from the inbox", created_at=base - 5)

    by_state = groups((await env.client.get("/v1/shelf")).json())

    assert [v["video_id"] for v in by_state["waiting"]] == [VID1]
    assert [v["video_id"] for v in by_state["processing"]] == [VID3, VID2]
    assert [v["video_id"] for v in by_state["ready"]] == [VID4]

    waiting = by_state["waiting"][0]
    assert waiting["state"] == "waiting"
    assert waiting["title"] == "Waiting one"
    assert waiting["thumbnail"] == "https://i.ytimg.com/vi/waiting.jpg"
    assert waiting["duration_s"] == 633.0
    assert waiting["summary"] is False and waiting["captions"] is False

    cut, transcript = by_state["processing"]
    assert transcript["progress"] == 0.4
    assert cut["progress"] == 0.7

    ready = by_state["ready"][0]
    assert ready["summary"] is True
    assert ready["captions"] is True
    assert ready["title"] == "A title from the inbox"
    assert ready["thumbnail"] == f"https://i.ytimg.com/vi/{VID4}/mqdefault.jpg"


async def test_processing_wins_over_waiting_for_the_same_video(env):
    base = time.time()
    add_job(env, VID1, status="queued", updated_at=base - 10)
    add_cut(env, VID1, state="building", progress=0.5, updated_at=base)

    by_state = groups((await env.client.get("/v1/shelf")).json())

    assert by_state["waiting"] == []
    assert [v["video_id"] for v in by_state["processing"]] == [VID1]
    assert by_state["processing"][0]["progress"] == 0.5


async def test_a_ready_video_with_a_new_request_waits_again(env):
    base = time.time()
    add_job(env, VID1, status="ready", updated_at=base - 20)
    add_job(env, VID1, status="queued", updated_at=base - 10)

    by_state = groups((await env.client.get("/v1/shelf")).json())

    assert by_state["processing"] == []
    assert [v["video_id"] for v in by_state["waiting"]] == [VID1]
    assert by_state["waiting"][0]["captions"] is True


async def test_failed_and_cancelled_work_is_not_in_the_shelf(env):
    add_job(env, VID1, status="failed")
    add_job(env, VID2, status="cancelled")
    add_cut(env, VID3, state="failed")
    add_cut(env, VID4, state="cancelled")

    body = (await env.client.get("/v1/shelf")).json()

    assert groups(body) == {"waiting": [], "processing": [], "ready": []}


async def test_every_group_is_newest_change_first(env):
    base = time.time()
    for index, video_id in enumerate((VID1, VID2, VID3)):
        add_job(env, video_id, status="queued", updated_at=base - 10 * index)

    waiting = groups((await env.client.get("/v1/shelf")).json())["waiting"]

    assert [v["video_id"] for v in waiting] == [VID1, VID2, VID3]


async def test_ready_results_carry_what_they_are(env):
    base = time.time()
    add_inbox(env, VID1, "captions", created_at=base - 30)
    add_inbox(env, VID2, "cut", created_at=base - 20)
    add_inbox(env, VID3, "research", created_at=base - 10)
    add_inbox(env, VID4, "summary", created_at=base)

    ready = groups((await env.client.get("/v1/shelf")).json())["ready"]
    flags = {v["video_id"]: (v["captions"], v["cuts"], v["research"], v["summary"]) for v in ready}

    assert flags == {
        VID1: (True, False, False, False),
        VID2: (False, True, False, False),
        VID3: (False, False, True, False),
        VID4: (False, False, False, True),
    }
    assert [v["video_id"] for v in ready] == [VID4, VID3, VID2, VID1]


async def test_dismissed_results_stay_out(env):
    add_inbox(env, VID1, "summary", dismissed=True)

    body = (await env.client.get("/v1/shelf")).json()

    assert groups(body) == {"waiting": [], "processing": [], "ready": []}


async def test_another_users_pipeline_is_not_visible(env):
    base = time.time()
    add_job(env, VID1, updated_at=base - 10)
    add_job(env, VID2, user="partner", updated_at=base)
    add_cut(env, VID3, user="partner", updated_at=base + 1)
    add_inbox(env, VID4, "summary", user="partner", created_at=base + 2)

    owner = groups((await env.client.get("/v1/shelf")).json())
    assert [v["video_id"] for v in owner["waiting"]] == [VID1]

    partner = partner_client(env)
    try:
        theirs = groups((await partner.get("/v1/shelf")).json())
    finally:
        await partner.aclose()

    assert [v["video_id"] for v in theirs["waiting"]] == [VID3, VID2]
    assert [v["video_id"] for v in theirs["ready"]] == [VID4]


async def test_limit_caps_the_videos_across_the_groups(env):
    base = time.time()
    add_job(env, VID1, status="queued", updated_at=base - 30)
    add_job(env, VID2, status="running", updated_at=base - 20)
    add_job(env, VID3, status="ready", updated_at=base - 10)
    add_job(env, VID4, status="ready", updated_at=base)

    body = (await env.client.get("/v1/shelf", params={"limit": 2})).json()

    assert [group["state"] for group in body["groups"]] == ["waiting", "processing", "ready"]
    assert [v["video_id"] for v in groups(body)["waiting"]] == [VID1]
    assert [v["video_id"] for v in groups(body)["processing"]] == [VID2]
    assert groups(body)["ready"] == []


async def test_limit_outside_the_range_is_refused(env):
    for limit in (0, 201):
        r = await env.client.get("/v1/shelf", params={"limit": limit})
        assert r.status_code == 400, r.text
        assert r.json()["error"]


async def test_queued_rows_stay_queued_while_the_shelf_is_read(env):
    base = time.time()
    add_job(env, VID1, status="queued", updated_at=base)
    await asyncio.sleep(0.2)
    assert [row["status"] for row in env.svc.db.all("SELECT status FROM jobs")] == ["queued"]
    body = (await env.client.get("/v1/shelf")).json()
    assert [v["video_id"] for v in groups(body)["waiting"]] == [VID1]
