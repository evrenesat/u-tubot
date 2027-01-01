"""The per-user inbox of AI results: one item per ready result, newest first, with an
unread/read state, per user, and read/dismiss controls. See ai/CONTRACT.md "The inbox"."""

from __future__ import annotations

import json
import time

import httpx

from tests.conftest import OTHER_TOKEN, TOKEN
from utubot.inbox import KIND_SUMMARY

VID1 = "abcdefghijk"
VID2 = "bcdefghijkl"
VID3 = "cdefghijklm"


def add_inbox(
    env,
    video_id: str,
    *,
    kind: str,
    result_id: str,
    user: str = "owner",
    created: float | None = None,
    read: bool = False,
    title: str | None = "A title",
    length_s: int | None = 900,
    label: str | None = None,
    prompt_key: str | None = None,
) -> None:
    now = created if created is not None else time.time()
    env.svc.db.execute(
        "INSERT INTO inbox(user,video_id,kind,result_id,prompt_key,title,length_s,label,"
        "created_at,read_at,dismissed) VALUES(?,?,?,?,?,?,?,?,?,?,0)",
        [
            user,
            video_id,
            kind,
            result_id,
            prompt_key,
            title,
            length_s,
            label,
            now,
            now if read else None,
        ],
    )


async def test_empty_inbox(env):
    r = await env.client.get("/v1/inbox")
    assert r.status_code == 200, r.text
    assert r.json() == {"items": [], "unread": 0}


async def test_items_are_newest_first_with_an_unread_count(env):
    base = time.time()
    add_inbox(env, VID1, kind="summary", result_id="builtin/tldr", created=base - 30)
    add_inbox(env, VID2, kind="cut", result_id="cut-1", created=base - 10)
    add_inbox(env, VID3, kind="captions", result_id="en", created=base - 5, read=True)

    body = (await env.client.get("/v1/inbox")).json()
    items = body["items"]
    assert [i["video_id"] for i in items] == [VID3, VID2, VID1]
    assert body["unread"] == 2
    assert items[0]["read"] is True
    assert items[1]["read"] is False
    assert items[1]["kind"] == "cut"
    assert items[1]["result_id"] == "cut-1"
    assert items[1]["length_s"] == 900


async def test_a_result_is_one_item_even_when_added_twice(env):
    env.svc.inbox.add("owner", VID1, KIND_SUMMARY, "builtin/tldr", title="A", length_s=900)
    env.svc.inbox.add("owner", VID1, KIND_SUMMARY, "builtin/tldr", title="A", length_s=900)

    items = (await env.client.get("/v1/inbox")).json()["items"]
    assert len(items) == 1


async def test_different_results_of_the_same_video_are_separate_items(env):
    base = time.time()
    add_inbox(env, VID1, kind="summary", result_id="builtin/tldr", created=base - 20)
    add_inbox(env, VID1, kind="summary", result_id="builtin/glance", created=base - 10)
    add_inbox(env, VID1, kind="research", result_id="en", created=base - 5)

    items = (await env.client.get("/v1/inbox")).json()["items"]
    assert len(items) == 3
    assert [i["result_id"] for i in items] == ["en", "builtin/glance", "builtin/tldr"]


async def test_mark_read_clears_the_unread_count(env):
    base = time.time()
    add_inbox(env, VID1, kind="summary", result_id="a", created=base - 20)
    add_inbox(env, VID2, kind="cut", result_id="b", created=base - 10)

    ids = [i["id"] for i in (await env.client.get("/v1/inbox")).json()["items"]]
    r = await env.client.post("/v1/inbox/read", json={"ids": [ids[0]]})
    assert r.status_code == 200 and r.json() == {"ok": True}

    items = (await env.client.get("/v1/inbox")).json()["items"]
    by_id = {i["id"]: i for i in items}
    assert by_id[ids[0]]["read"] is True
    assert by_id[ids[1]]["read"] is False
    assert (await env.client.get("/v1/inbox")).json()["unread"] == 1


async def test_read_all_marks_everything(env):
    add_inbox(env, VID1, kind="summary", result_id="a")
    add_inbox(env, VID2, kind="cut", result_id="b")

    r = await env.client.post("/v1/inbox/read-all")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert (await env.client.get("/v1/inbox")).json()["unread"] == 0


async def test_dismiss_removes_items(env):
    base = time.time()
    add_inbox(env, VID1, kind="summary", result_id="a", created=base - 20)
    add_inbox(env, VID2, kind="cut", result_id="b", created=base - 10)

    ids = [i["id"] for i in (await env.client.get("/v1/inbox")).json()["items"]]
    r = await env.client.post("/v1/inbox/dismiss", json={"ids": [ids[1]]})
    assert r.status_code == 200 and r.json() == {"ok": True}

    items = (await env.client.get("/v1/inbox")).json()["items"]
    assert [i["id"] for i in items] == [ids[0]]


async def test_a_dismissed_result_can_be_added_again(env):
    now = time.time()
    add_inbox(env, VID1, kind="summary", result_id="a", created=now - 40)
    ids = [i["id"] for i in (await env.client.get("/v1/inbox")).json()["items"]]
    await env.client.post("/v1/inbox/dismiss", json={"ids": ids})
    assert (await env.client.get("/v1/inbox")).json()["items"] == []

    # Dismiss is a read-only flag (CONTRACT.md), so a dismissed row does not block a re-add: the
    # result reported ready again comes back as one fresh item, deduped by its identity.
    env.svc.inbox.add("owner", VID1, KIND_SUMMARY, "a", title="A", length_s=900)

    items = (await env.client.get("/v1/inbox")).json()["items"]
    assert len(items) == 1
    assert items[0]["result_id"] == "a"


async def test_the_inbox_is_per_user_and_shared_across_clients(env):
    base = time.time()
    add_inbox(env, VID1, kind="summary", result_id="a", user="owner", created=base - 20)
    add_inbox(env, VID2, kind="cut", result_id="b", user="owner", created=base - 10)
    add_inbox(env, VID3, kind="captions", result_id="en", user="partner", created=base - 5)

    # A second client for the same user (the phone) sees the same items as the TV, and marks its
    # inbox read; the TV then sees the same items read: the state is on the server, per user, so
    # the phone and the extension share it.
    phone = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
    try:
        phone_items = (await phone.get("/v1/inbox")).json()["items"]
        read = await phone.post("/v1/inbox/read-all")
    finally:
        await phone.aclose()

    assert [i["video_id"] for i in phone_items] == [VID2, VID1]
    assert read.status_code == 200 and read.json() == {"ok": True}

    tv = await env.client.get("/v1/inbox")
    assert all(i["read"] for i in tv.json()["items"])
    assert tv.json()["unread"] == 0

    # A different user sees only their own item, still unread.
    partner = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    try:
        partner_body = (await partner.get("/v1/inbox")).json()
    finally:
        await partner.aclose()
    assert [i["video_id"] for i in partner_body["items"]] == [VID3]
    assert partner_body["unread"] == 1


async def test_the_route_requires_auth(env):
    client = httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")
    try:
        r = await client.get("/v1/inbox")
        assert r.status_code == 401
    finally:
        await client.aclose()


async def test_limit_outside_the_range_is_refused(env):
    for limit in (0, 201):
        r = await env.client.get("/v1/inbox", params={"limit": limit})
        assert r.status_code == 400, r.text
        assert r.json()["error"]


async def test_done_captions_become_an_inbox_item(env):
    env.svc.db.execute(
        "INSERT INTO captions(video_id,lang,label,speakers,vtt,created_at) VALUES(?,?,?,?,?,?)",
        [VID1, "en", "English (u·tubot)", 1, "[00:00] hi", time.time()],
    )

    r = await env.client.get(f"/v1/videos/{VID1}/captions")
    assert r.json()["status"] == "ready"

    items = (await env.client.get("/v1/inbox")).json()["items"]
    assert len(items) == 1
    assert items[0]["kind"] == "captions"
    assert items[0]["result_id"] == "en"
    assert items[0]["label"] == "English (u·tubot)"


async def test_a_caption_added_twice_is_one_inbox_item(env):
    env.svc.db.execute(
        "INSERT INTO captions(video_id,lang,label,speakers,vtt,created_at) VALUES(?,?,?,?,?,?)",
        [VID1, "en", "English", 1, "[00:00] hi", time.time()],
    )
    await env.client.get(f"/v1/videos/{VID1}/captions")
    await env.client.get(f"/v1/videos/{VID1}/captions")

    items = (await env.client.get("/v1/inbox")).json()["items"]
    assert len(items) == 1


async def test_a_requested_summary_becomes_an_inbox_item(env):
    r = await env.client.get(
        f"/v1/videos/{VID1}/summary",
        params={"wait_ms": 5000, "duration_s": 900, "title": "A summary"},
    )
    assert r.json()["status"] == "ready"

    items = (await env.client.get("/v1/inbox")).json()["items"]
    assert len(items) == 1
    assert items[0]["kind"] == "summary"
    assert items[0]["result_id"] == "builtin/tldr"
    assert items[0]["prompt_key"] == "builtin/tldr"  # the summary's prompt key (CONTRACT.md)
    assert items[0]["title"] == "A summary"
    assert items[0]["length_s"] == 900


async def test_a_requested_insight_becomes_an_inbox_item(env):
    r = await env.client.get(f"/v1/videos/{VID1}/insight", params={"wait_ms": 5000})
    assert r.json()["status"] == "ready"

    items = (await env.client.get("/v1/inbox")).json()["items"]
    assert len(items) == 1
    assert items[0]["kind"] == "research"
    assert items[0]["result_id"] == "en"  # research's result id is the language


def add_meta(env, video_id: str, meta: dict) -> None:
    env.svc.db.execute(
        "INSERT OR REPLACE INTO video_meta(video_id,json,fetched_at) VALUES(?,?,?)",
        [video_id, json.dumps(meta), time.time()],
    )


async def test_grouped_inbox_folds_five_results_of_one_video_into_one_tile(env):
    base = time.time()
    add_inbox(
        env,
        VID1,
        kind="cut",
        result_id="cut-1",
        created=base - 50,
        label="Only the demo",
        length_s=720,
    )
    add_inbox(env, VID1, kind="summary", result_id="builtin/tldr", created=base - 40, label="TL;DR")
    add_inbox(
        env,
        VID1,
        kind="summary",
        result_id="builtin/takeaways",
        created=base - 30,
        label="Key takeaways",
    )
    add_inbox(env, VID1, kind="research", result_id="en", created=base - 20)
    add_inbox(env, VID1, kind="captions", result_id="de", created=base - 10, label="German")
    add_inbox(env, VID2, kind="summary", result_id="builtin/tldr", created=base - 5, label="TL;DR")

    body = (await env.client.get("/v1/inbox/videos")).json()
    assert len(body["videos"]) == 1
    tile = body["videos"][0]
    assert tile["video_id"] == VID1
    assert tile["created_at"] == base - 10  # newest result dates it
    assert len(tile["results"]) == 5
    # Deliberate results first, newest first, quick summaries below
    assert [r["kind"] for r in tile["results"]] == [
        "captions",
        "research",
        "cut",
        "summary",
        "summary",
    ]
    assert tile["unread"] is True
    assert body["unread"] == 1

    # The summary-only video sits below as the quieter "also looked at" part and does not raise unread
    assert len(body["also_looked_at"]) == 1
    assert body["also_looked_at"][0]["video_id"] == VID2
    assert body["also_looked_at"][0]["unread"] is True


async def test_summaries_only_never_raise_the_unread_count(env):
    add_inbox(env, VID1, kind="summary", result_id="a", read=False)
    add_inbox(env, VID1, kind="summary", result_id="b", read=False)
    add_inbox(env, VID2, kind="cut", result_id="c", read=False)

    body = (await env.client.get("/v1/inbox/videos")).json()
    assert body["unread"] == 1
    assert body["videos"][0]["video_id"] == VID2
    assert body["also_looked_at"][0]["video_id"] == VID1


async def test_a_summary_tile_with_a_pending_user_cut_is_deliberate(env):
    base = time.time()
    add_inbox(env, VID1, kind="summary", result_id="s1", created=base - 10, label="TL;DR")
    env.svc.db.execute(
        "INSERT INTO cut_requests(id,user,video_id,prompt,state,progress,created_at,updated_at,"
        "background) VALUES(?,?,?,?,?,?,?,?,?)",
        ["r1", "owner", VID1, "Only the demo", "building", 0.7, base - 20, base - 5, 0],
    )
    add_inbox(env, VID2, kind="cut", result_id="c1", created=base - 20, read=True)

    body = (await env.client.get("/v1/inbox/videos", params={"limit": 1})).json()
    assert [t["video_id"] for t in body["videos"]] == [VID1]
    assert body["also_looked_at"] == []
    tile = body["videos"][0]
    assert tile["pending"][0]["kind"] == "cut" and tile["pending"][0]["label"] == "Only the demo"
    assert "background" not in tile["pending"][0] and "_deliberate" not in tile["pending"][0]
    # The summary never raises the unread number, even when the tile is deliberate for its pending cut
    assert body["unread"] == 0


async def test_a_background_cut_does_not_make_a_summary_tile_deliberate(env):
    base = time.time()
    add_inbox(env, VID1, kind="summary", result_id="s1", created=base - 10)
    env.svc.db.execute(
        "INSERT INTO cut_requests(id,user,video_id,preset_id,state,progress,created_at,updated_at,"
        "background) VALUES(?,?,?,?,?,?,?,?,?)",
        ["r1", "owner", VID1, "cut-demo", "building", 0.7, base - 20, base - 5, 1],
    )

    body = (await env.client.get("/v1/inbox/videos")).json()
    assert body["videos"] == []
    assert [t["video_id"] for t in body["also_looked_at"]] == [VID1]
    assert body["also_looked_at"][0]["pending"][0]["kind"] == "cut"


async def test_deliberate_pending_jobs_make_a_summary_tile_deliberate(env):
    base = time.time()
    add_inbox(env, VID1, kind="summary", result_id="s1", created=base - 10)
    add_inbox(env, VID2, kind="summary", result_id="s2", created=base - 20)
    add_inbox(env, VID3, kind="summary", result_id="s3", created=base - 30)
    # A captions job is a viewer's request; an interactive transcript is a viewer waiting
    env.svc.db.execute(
        "INSERT INTO jobs(id,user,video_id,lang,status,progress,created_at,updated_at,kind,priority)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        ["j1", "owner", VID1, "en", "queued", 0.0, base, base, "captions", 1],
    )
    env.svc.db.execute(
        "INSERT INTO jobs(id,user,video_id,lang,status,progress,created_at,updated_at,kind,priority)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        ["j2", "owner", VID2, "auto", "queued", 0.0, base, base, "transcript", 0],
    )
    # A passive auto transcript stays in the quiet part
    env.svc.db.execute(
        "INSERT INTO jobs(id,user,video_id,lang,status,progress,created_at,updated_at,kind,priority)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        ["j3", "owner", VID3, "auto", "queued", 0.0, base, base, "transcript", 1],
    )

    body = (await env.client.get("/v1/inbox/videos")).json()
    assert {t["video_id"] for t in body["videos"]} == {VID1, VID2}
    assert [t["video_id"] for t in body["also_looked_at"]] == [VID3]


async def test_a_background_regen_captions_job_does_not_make_a_summary_tile_deliberate(env):
    base = time.time()
    add_inbox(env, VID1, kind="summary", result_id="s1", created=base - 10)
    add_inbox(env, VID2, kind="cut", result_id="c1", created=base - 20)
    env.svc.db.execute(
        "INSERT INTO jobs(id,user,video_id,lang,status,progress,created_at,updated_at,kind,priority)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        ["j1", "owner", VID1, "en", "queued", 0.0, base, base, "captions", 1],
    )
    env.svc.db.execute(
        "INSERT INTO job_events(job_id,ts,stage,status,detail) VALUES(?,?,?,?,?)",
        ["j1", base, "queued", "ok", json.dumps({"trigger": {"via": "regen"}})],
    )

    body = (await env.client.get("/v1/inbox/videos", params={"limit": 1})).json()
    assert [t["video_id"] for t in body["videos"]] == [VID2]
    assert body["also_looked_at"] == []

    body = (await env.client.get("/v1/inbox/videos")).json()
    assert [t["video_id"] for t in body["videos"]] == [VID2]
    assert [t["video_id"] for t in body["also_looked_at"]] == [VID1]
    tile = body["also_looked_at"][0]
    assert tile["pending"][0]["kind"] == "captions"
    assert body["unread"] == 1


async def test_deleting_the_tile_dismisses_all_its_results_and_a_new_result_comes_back(env):
    base = time.time()
    add_inbox(env, VID1, kind="cut", result_id="cut-1", created=base - 20)
    add_inbox(env, VID1, kind="summary", result_id="s1", created=base - 10)
    body = (await env.client.get("/v1/inbox/videos")).json()
    tile = body["videos"][0]
    ids = [r["id"] for r in tile["results"]]

    r = await env.client.post("/v1/inbox/dismiss", json={"ids": ids})
    assert r.status_code == 200 and r.json() == {"ok": True}
    body = (await env.client.get("/v1/inbox/videos")).json()
    assert body["videos"] == [] and body["also_looked_at"] == [] and body["unread"] == 0

    # A later new result for the video brings the tile back, unread
    add_inbox(env, VID1, kind="research", result_id="tr", created=base + 1)
    body = (await env.client.get("/v1/inbox/videos")).json()
    assert len(body["videos"]) == 1
    tile = body["videos"][0]
    assert tile["video_id"] == VID1
    assert [r["result_id"] for r in tile["results"]] == ["tr"]
    assert tile["unread"] is True and body["unread"] == 1


async def test_the_tile_carries_channel_length_and_pending_progress(env):
    base = time.time()
    add_inbox(env, VID1, kind="cut", result_id="cut-1", created=base - 20, length_s=720)
    add_meta(
        env,
        VID1,
        {
            "title": "The real title",
            "channel": "The channel",
            "duration_s": 754.0,
            "thumbnail": "https://i.ytimg.com/vi/abcdefghijk/hq.jpg",
        },
    )
    env.svc.db.execute(
        "INSERT INTO jobs(id,user,video_id,lang,status,progress,created_at,updated_at,kind)"
        " VALUES(?,?,?,?,?,?,?,?,?)",
        ["j1", "owner", VID1, "en", "running", 0.4, base, base, "captions"],
    )
    env.svc.db.execute(
        "INSERT INTO cut_requests(id,user,video_id,preset_id,prompt,state,progress,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?)",
        ["r1", "owner", VID1, "cut-demo", None, "building", 0.7, base, base],
    )

    tile = (await env.client.get("/v1/inbox/videos")).json()["videos"][0]
    assert tile["title"] == "The real title"
    assert tile["channel"] == "The channel"
    assert tile["length_s"] == 754
    assert tile["thumbnail"] == "https://i.ytimg.com/vi/abcdefghijk/hq.jpg"
    pending = {p["kind"]: p for p in tile["pending"]}
    assert pending["cut"]["state"] == "processing" and pending["cut"]["progress"] == 0.7
    assert pending["cut"]["label"] == "cut-demo"
    assert pending["captions"]["state"] == "processing" and pending["captions"]["progress"] == 0.4


async def test_the_tile_takes_the_cached_channel_over_an_older_row_channel(env):
    env.svc.inbox.add(
        "owner",
        VID1,
        "cut",
        "cut-1",
        title="A title",
        length_s=720,
        channel="The old channel",
    )
    add_meta(env, VID1, {"title": "The real title", "channel": "The new channel"})

    tile = (await env.client.get("/v1/inbox/videos")).json()["videos"][0]
    assert tile["title"] == "The real title"
    assert tile["channel"] == "The new channel"


async def test_the_tile_falls_back_to_the_newest_row_channel_without_cached_metadata(env):
    env.svc.inbox.add("owner", VID1, "cut", "cut-1", title="A title", channel="The row channel")

    tile = (await env.client.get("/v1/inbox/videos")).json()["videos"][0]
    assert tile["channel"] == "The row channel"


async def test_the_grouped_limit_caps_videos_taking_deliberate_first(env):
    base = time.time()
    add_inbox(env, VID1, kind="summary", result_id="s1", created=base - 1)
    add_inbox(env, VID2, kind="cut", result_id="c1", created=base - 20)
    add_inbox(env, VID3, kind="research", result_id="en", created=base - 10)

    body = (await env.client.get("/v1/inbox/videos", params={"limit": 2})).json()
    assert [t["video_id"] for t in body["videos"]] == [VID3, VID2]
    assert body["also_looked_at"] == []

    for limit in (0, 201):
        r = await env.client.get("/v1/inbox/videos", params={"limit": limit})
        assert r.status_code == 400 and r.json()["error"]


async def test_the_grouped_route_requires_auth(env):
    client = httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")
    try:
        r = await client.get("/v1/inbox/videos")
        assert r.status_code == 401
    finally:
        await client.aclose()


async def test_a_hovering_glance_never_enters_the_inbox(env):
    # The panel's own request (prompt=panel, the glance) is passive: it never writes an inbox result
    r = await env.client.get(
        f"/v1/videos/{VID1}/summary", params={"prompt": "panel", "wait_ms": 5000}
    )
    assert r.json()["status"] == "ready"
    assert r.json()["prompt"] == "builtin/glance"

    body = (await env.client.get("/v1/inbox")).json()
    assert body["items"] == [] and body["unread"] == 0
    grouped = (await env.client.get("/v1/inbox/videos")).json()
    assert grouped["videos"] == [] and grouped["also_looked_at"] == [] and grouped["unread"] == 0
