from __future__ import annotations

import asyncio

from utubot.llm import BACKGROUND, INTERACTIVE


def vid(i, title, **kw):
    return {"video_id": f"vid{i:08d}", "title": title, "channel": "Chan", **kw}


def snapshot(body):
    return {"videos": body, "wait_ms": 0}


async def test_batch_queues_summary_answer_assess(env):
    body = [
        {
            "video_id": "vid00000001",
            "title": "Why does this happen",
            "tasks": [{"task": "summary"}, {"task": "answer"}, {"task": "assess"}],
        }
    ]
    r = await env.client.post("/v1/batch", json=snapshot(body))
    assert r.status_code == 200
    tasks = {t["task"]: t for t in r.json()["tasks"][0]["tasks"]}
    assert set(tasks) == {"summary", "answer", "assess"}
    # Every task is queued at background priority the moment the snapshot is accepted, so a feed
    # snapshot never displaces a viewer's interactive work.
    assert all(t["status"] in ("queued", "running") for t in tasks.values())
    assert all(t["priority"] == BACKGROUND for t in tasks.values())


async def test_batch_tasks_run_at_background_priority_never_interactive(env):
    body = [
        {
            "video_id": "vid00000002",
            "title": "A plain title",
            "tasks": [{"task": "summary"}, {"task": "assess"}],
        }
    ]
    await env.client.post("/v1/batch", json=snapshot(body))
    progress = await env.client.get("/v1/batch")
    tasks = {t["task"]: t for t in progress.json()["tasks"][0]["tasks"]}
    assert all(t["priority"] == BACKGROUND for t in tasks.values())
    assert BACKGROUND != INTERACTIVE


async def test_batch_progress_reports_results_as_they_land(env):
    body = [
        {
            "video_id": "vid00000003",
            "title": "How do they do that",
            "tasks": [{"task": "summary"}, {"task": "assess"}],
        }
    ]
    await env.client.post("/v1/batch", json=snapshot(body))
    for _ in range(50):
        progress = await env.client.get("/v1/batch")
        tasks = {t["task"]: t for t in progress.json()["tasks"][0]["tasks"]}
        if all(t["status"] == "ready" for t in tasks.values()):
            break
        await asyncio.sleep(0.05)
    tasks = {t["task"]: t for t in progress.json()["tasks"][0]["tasks"]}
    assert tasks["assess"]["status"] == "ready"
    assert tasks["assess"]["result"]["video_id"] == "vid00000003"
    assert tasks["summary"]["status"] == "ready"
    assert tasks["summary"]["result"]["text"]


async def test_batch_progress_is_per_user(env):
    body = [
        {
            "video_id": "vid00000004",
            "title": "A question?",
            "tasks": [{"task": "assess"}],
        }
    ]
    await env.client.post("/v1/batch", json=snapshot(body))
    partner = await env.client.get("/v1/batch", headers={"Authorization": "Bearer utb_othertoken"})
    assert partner.json()["tasks"] == []
    owner = await env.client.get("/v1/batch")
    assert [t["video_id"] for t in owner.json()["tasks"]] == ["vid00000004"]


async def test_batch_dedupes_a_resubmitted_snapshot(env):
    body = [
        {
            "video_id": "vid00000005",
            "title": "Another question?",
            "tasks": [{"task": "assess"}, {"task": "summary"}],
        }
    ]
    first = await env.client.post("/v1/batch", json=snapshot(body))
    rows_before = len(first.json()["tasks"][0]["tasks"])
    second = await env.client.post("/v1/batch", json=snapshot(body))
    # A re-submitted feed snapshot does not re-queue the tasks it already has queued or running.
    rows_after = len(second.json()["tasks"][0]["tasks"])
    assert rows_after == rows_before == 2
    assert {t["task"] for t in second.json()["tasks"][0]["tasks"]} == {"assess", "summary"}


async def test_batch_answer_without_question_fails_only_that_task(env):
    body = [
        {
            "video_id": "vid00000006",
            "title": "A plain statement, nothing asked",
            "tasks": [{"task": "summary"}, {"task": "answer"}, {"task": "assess"}],
        }
    ]
    await env.client.post("/v1/batch", json=snapshot(body))
    for _ in range(50):
        progress = await env.client.get("/v1/batch")
        tasks = {t["task"]: t for t in progress.json()["tasks"][0]["tasks"]}
        if all(t["status"] in ("ready", "failed") for t in tasks.values()):
            break
        await asyncio.sleep(0.05)
    tasks = {t["task"]: t for t in progress.json()["tasks"][0]["tasks"]}
    assert tasks["answer"]["status"] == "failed"
    assert "question" in (tasks["answer"]["error"] or "").lower()
    assert tasks["summary"]["status"] == "ready"
    assert tasks["assess"]["status"] == "ready"


async def test_batch_rejects_an_unknown_task(env):
    body = [{"video_id": "vid00000007", "title": "x", "tasks": [{"task": "glance"}]}]
    r = await env.client.post("/v1/batch", json=snapshot(body))
    assert r.status_code == 400


async def test_batch_rejects_too_many_videos(env):
    body = [vid(i, f"Title {i}") for i in range(51)]
    r = await env.client.post("/v1/batch", json=snapshot(body))
    assert r.status_code == 400
