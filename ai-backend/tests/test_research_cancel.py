from __future__ import annotations

import asyncio

from tests.conftest import OTHER_TOKEN, PASSWORD, anon_client
from tests.test_research import ask, finished, with_tv, world  # noqa: F401
from utubot.research import CANCELLED, DONE, QUEUED, WORKING


async def _held_forever(*_args, **_kwargs):
    await asyncio.Event().wait()


def _status(env, task_id):
    return env.svc.db.one(
        "SELECT status, answer, speech_state FROM research_tasks WHERE id=?", [task_id]
    )


async def _ready_audio(*_args, **_kwargs):
    return b"mp3"


async def test_cancelling_a_running_task_stops_it_and_stores_no_answer(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    monkeypatch.setattr(env.svc.research, "_pipeline", _held_forever)
    task_id = int((await ask(env, "quick: q"))["id"])
    for _ in range(100):
        if _status(env, task_id)["status"] == WORKING:
            break
        await asyncio.sleep(0.01)
    res = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    assert res.status_code == 200, res.text
    assert res.json()["status"] == CANCELLED
    row = _status(env, task_id)
    assert row["status"] == CANCELLED and row["answer"] is None
    await asyncio.sleep(0.05)
    assert _status(env, task_id)["status"] == CANCELLED
    view = (await env.client.get(f"/v1/me/research/{task_id}", params={"wait_ms": 0})).json()
    assert view["status"] == CANCELLED


async def test_cancelling_a_queued_task_means_it_never_runs(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    env.svc.research._queue = None
    ran = []

    async def recording_pipeline(*args, **kwargs):
        ran.append(args)
        return await world.chat(*args, **kwargs)

    monkeypatch.setattr(env.svc.research, "_pipeline", recording_pipeline)
    task_id = int((await ask(env, "quick: q"))["id"])
    assert _status(env, task_id)["status"] == QUEUED
    res = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    assert res.status_code == 200 and res.json()["status"] == CANCELLED
    await env.svc.research.run_one(task_id)
    assert ran == []
    assert _status(env, task_id)["status"] == CANCELLED


async def test_cancelled_as_it_starts_runs_no_pipeline_or_model_call(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    calls = []

    async def counting_chat(*args, **kwargs):
        calls.append(args)
        return await world.chat(*args, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", counting_chat)
    env.svc.research._queue = None
    task_id = int((await ask(env, "quick: q"))["id"])
    research = env.svc.research
    original_set = research._set
    pipelined = []

    def cancel_as_it_starts(tid, status, **fields):
        if status == WORKING and tid == task_id:
            env.svc.research.cancel("owner", task_id)
        original_set(tid, status, **fields)

    async def counting_pipeline(*args, **kwargs):
        pipelined.append(args)
        return await world.chat(*args, **kwargs)

    monkeypatch.setattr(research, "_set", cancel_as_it_starts)
    monkeypatch.setattr(research, "_pipeline", counting_pipeline)
    await research.run_one(task_id)
    assert pipelined == []
    assert calls == []
    assert _status(env, task_id)["status"] == CANCELLED


async def test_cancel_is_idempotent_and_keeps_a_finished_answer(env, world):  # noqa: F811
    await with_tv(env)
    task_id = int((await ask(env, "quick: q"))["id"])
    done = await finished(env, task_id)
    assert done["status"] == DONE
    first = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    second = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["status"] == DONE and second.json()["status"] == DONE
    assert _status(env, task_id)["status"] == DONE


async def test_cancel_twice_while_running_is_a_no_op_the_second_time(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    monkeypatch.setattr(env.svc.research, "_pipeline", _held_forever)
    task_id = int((await ask(env, "quick: q"))["id"])
    await asyncio.sleep(0.02)
    one = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    two = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    assert one.json()["status"] == CANCELLED and two.json()["status"] == CANCELLED
    assert _status(env, task_id)["status"] == CANCELLED


async def test_only_the_owner_can_cancel_and_another_user_gets_404(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    monkeypatch.setattr(env.svc.research, "_pipeline", _held_forever)
    task_id = int((await ask(env, "quick: q"))["id"])
    await asyncio.sleep(0.02)
    other = anon_client(env)
    other.headers["Authorization"] = f"Bearer {OTHER_TOKEN}"
    assert (await other.post(f"/v1/me/research/{task_id}/cancel")).status_code == 404
    assert _status(env, task_id)["status"] in (QUEUED, WORKING)
    assert (await anon_client(env).post(f"/v1/me/research/{task_id}/cancel")).status_code == 401
    assert (await env.client.post("/v1/me/research/999999/cancel")).status_code == 404
    res = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    assert res.status_code == 200


async def test_a_cancelled_task_is_not_answered_from_the_cache_or_listed_as_done(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    await with_tv(env)
    monkeypatch.setattr(env.svc.research, "_pipeline", _held_forever)
    task_id = int((await ask(env, "quick: q"))["id"])
    await asyncio.sleep(0.02)
    await env.client.post(f"/v1/me/research/{task_id}/cancel")
    history = (await env.client.get("/v1/me/research")).json()["items"]
    assert [x["status"] for x in history if x["id"] == str(task_id)] == [CANCELLED]
    monkeypatch.undo()
    monkeypatch.setattr(env.svc.research.llm, "chat", world.chat)
    again = await ask(env, "quick: q")
    assert again["id"] != str(task_id)
    assert (await finished(env, again["id"]))["status"] == DONE


async def test_a_browser_session_cancel_needs_the_csrf_header(env, world):  # noqa: F811
    await with_tv(env)
    task_id = int((await ask(env, "quick: q"))["id"])
    await finished(env, task_id)
    env.svc.webauth.set_password("owner", PASSWORD)
    client = anon_client(env)
    login = await client.post("/v1/auth/login", json={"username": "owner", "password": PASSWORD})
    missing = await client.post(f"/v1/me/research/{task_id}/cancel")
    assert missing.status_code == 403
    ok = await client.post(
        f"/v1/me/research/{task_id}/cancel", headers={"X-CSRF-Token": login.json()["csrf"]}
    )
    assert ok.status_code == 200


async def test_prune_deletes_an_old_cancelled_task(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    monkeypatch.setattr(env.svc.research, "_pipeline", _held_forever)
    task_id = int((await ask(env, "quick: q"))["id"])
    for _ in range(100):
        if _status(env, task_id)["status"] == WORKING:
            break
        await asyncio.sleep(0.01)
    res = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    assert res.status_code == 200 and res.json()["status"] == CANCELLED
    env.svc.db.execute(
        "UPDATE research_tasks SET updated_at=? WHERE id=?",
        [env.svc.research.clock() - (env.svc.cfg.research.keep_days + 1) * 86400, task_id],
    )
    env.svc.research.prune()
    assert env.svc.db.one("SELECT id FROM research_tasks WHERE id=?", [task_id]) is None


async def test_cancel_stops_the_speech_of_the_answer(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    gate = asyncio.Event()

    async def slow_synthesize(self, sentences, voice, on_segment=None):
        await gate.wait()
        return b"mp3"

    monkeypatch.setattr(type(env.svc.research), "_synthesize", slow_synthesize)
    task_id = int((await ask(env, "quick: q"))["id"])
    await finished(env, task_id)
    for _ in range(100):
        if _status(env, task_id)["speech_state"] == "pending":
            break
        await asyncio.sleep(0.01)
    res = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    assert res.status_code == 200
    assert _status(env, task_id)["speech_state"] == "none"
    assert env.svc.research._speaking == {}
    assert (await env.client.get(f"/v1/me/research/{task_id}/speech")).status_code == 404


async def test_cancel_clears_ready_speech_so_the_audio_is_not_fetchable(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    monkeypatch.setattr(type(env.svc.research), "_synthesize", _ready_audio)
    task_id = int((await ask(env, "quick: q"))["id"])
    await finished(env, task_id)
    for _ in range(100):
        if _status(env, task_id)["speech_state"] == "ready":
            break
        await asyncio.sleep(0.01)
    env.svc.research.db.execute("UPDATE research_tasks SET status=? WHERE id=?", [WORKING, task_id])
    assert (await env.client.get(f"/v1/me/research/{task_id}/speech")).status_code == 200
    res = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    assert res.json()["status"] == CANCELLED
    assert _status(env, task_id)["speech_state"] == "none"
    assert (await env.client.get(f"/v1/me/research/{task_id}/speech")).status_code == 404


async def test_cancel_of_a_done_answer_keeps_its_ready_speech(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    monkeypatch.setattr(type(env.svc.research), "_synthesize", _ready_audio)
    task_id = int((await ask(env, "quick: q"))["id"])
    await finished(env, task_id)
    for _ in range(100):
        if _status(env, task_id)["speech_state"] == "ready":
            break
        await asyncio.sleep(0.01)
    res = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    assert res.status_code == 200
    assert res.json()["status"] == DONE
    assert _status(env, task_id)["speech_state"] == "ready"
    assert (await env.client.get(f"/v1/me/research/{task_id}/speech")).status_code == 200


async def test_cancel_releases_the_speech_lock(env, world, monkeypatch):  # noqa: F811
    await with_tv(env)
    gate = asyncio.Event()

    async def slow_synthesize(self, sentences, voice, on_segment=None):
        await gate.wait()
        return b"mp3"

    monkeypatch.setattr(type(env.svc.research), "_synthesize", slow_synthesize)
    task_id = int((await ask(env, "quick: q"))["id"])
    await finished(env, task_id)
    for _ in range(100):
        if _status(env, task_id)["speech_state"] == "pending":
            break
        await asyncio.sleep(0.01)
    res = await env.client.post(f"/v1/me/research/{task_id}/cancel")
    assert res.status_code == 200
    await asyncio.sleep(0.05)
    assert not env.svc.research.tts_gate.locked()
