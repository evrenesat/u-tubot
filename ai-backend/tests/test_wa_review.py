"""Review fixes of watch along: engine vetting, quiet in flight, ending sessions, probe back-off, watched parts,
pruning, budget answers, call deadline, the late gap check and the server-side confirmation."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from tests.test_wa_stream import TASK, client
from tests.wa_helpers import HIGH, LOW, MARKER, VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.llm import LLMBusyError, LLMError
from utubot.research import CANCELLED
from utubot.userproviders import UserBudgetError
from utubot.watchalong.watched import Watched


async def running(env, stage, **body):
    captions(env, VIDEO, talk(0, 120, step=6, length=2))
    await stage.tv(position=0)
    return await stage.start(depth="listen", strategy="live", **body)


# 1. cloud and unknown engines never run ------------------------------------------------------------------------------


async def test_a_persona_cannot_name_a_cloud_or_unlisted_engine_through_any_route(env, stage):
    pid = (await env.client.get("/v1/me/personas/mira")).json()["id"]
    engine = env.svc.watchalong.deps.engine
    real = engine.class_of

    async def classes(alias):
        return "unknown" if "mystery" in alias else await real(alias)

    engine.class_of = classes
    res = await env.client.put(f"/v1/me/personas/{pid}", json={"roles": {"talker": "big-cloud"}})
    assert res.status_code == 403 and "local engines only" in res.json()["error"]
    res = await env.client.put(f"/v1/me/personas/{pid}", json={"roles": {"talker": "mystery"}})
    assert res.status_code == 400 and "does not list" in res.json()["error"]
    made = await env.client.post(
        "/v1/me/personas",
        json={"name": "X", "system_prompt": "x", "roles": {"watcher": "x-cloud"}},
    )
    assert made.status_code == 403
    ok = await env.client.put(f"/v1/me/personas/{pid}", json={"roles": {"talker": "fine-local"}})
    assert ok.status_code == 200
    env.svc.db.execute(
        "INSERT INTO persona_versions(persona_id,version,body_json,created_at) VALUES(?,?,?,?)",
        [pid, 99, json.dumps({"roles": {"talker": "old-cloud"}}), 1.0],
    )
    assert (await env.client.post(f"/v1/me/personas/{pid}/versions/99/restore")).status_code == 403


async def test_the_engine_refuses_a_cloud_alias_whatever_put_it_there(env, stage):
    await running(env, stage)
    env.svc.watchalong.deps.personas.update("owner", "mira", {"roles": {"talker": "evil-cloud"}})
    await stage.play(30)
    assert stage.script.of("decision") == [] and stage.script.calls == []
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM role_calls")["n"] == 0
    await env.client.post("/v1/me/watch/ask", json={"text": "hello?", "source": "text"})
    await stage.wa.settle()
    assert stage.script.calls == []
    answers = [i for i in (await stage.events())["items"] if i["kind"] == "answer"]
    assert answers and "could not answer" in answers[-1]["text"]


async def test_a_session_or_persona_alias_the_gateway_does_not_list_is_refused_but_the_default_is_trusted(
    env, stage
):
    engine = env.svc.watchalong.deps.engine

    async def nothing_is_listed(alias):
        return "unknown"

    engine.class_of = nothing_is_listed
    roles = env.svc.watchalong.deps.roles
    from utubot.watchalong.engine import EngineRefused

    await engine.vet(roles.resolve("talker"))
    with pytest.raises(EngineRefused):
        await engine.vet(roles.resolve("talker", {"talker": "mine"}, {}))
    with pytest.raises(EngineRefused):
        await engine.vet(roles.resolve("talker", {}, {"talker": "mine"}))


# 2. quiet holds in flight ----------------------------------------------------------------------------------------------


async def test_quiet_drops_what_was_waiting_and_schedules_nothing_new(env, stage):
    stage.script.replies["decision"] = [HIGH]
    await running(env, stage)
    await stage.play(6)
    row = env.svc.db.one("SELECT id FROM utterances WHERE state='scheduled'")
    assert row is not None
    await env.client.put("/v1/me/watch", json={"state": "quiet"})
    await stage.play(30)
    got = env.svc.db.one("SELECT state, drop_reason FROM utterances WHERE id=?", [row["id"]])
    assert (got["state"], got["drop_reason"]) == ("dropped", "quiet")
    before = env.svc.db.one("SELECT COUNT(*) AS n FROM utterances")["n"]
    sess = stage.session()
    sess._handle_decision(json.loads(HIGH), 31.0)  # a decision that was already in flight
    sess._start_research("a web question", 31.0, reply_to=None, background=True)
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM utterances")["n"] == before
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM research_tasks")["n"] == 0


async def test_a_cancelled_research_task_ends_the_persona_wait_at_once(env, stage):
    await running(env, stage)
    sess = stage.session()
    task = env.svc.research.submit("owner", "who", "quick", None, no_future=True, background=True)
    assert env.svc.research.cancel("owner", int(task["id"]))["status"] == CANCELLED
    await asyncio.wait_for(sess._await_research(int(task["id"]), "who", 5.0, None), timeout=2)
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM utterances WHERE kind='research'")["n"] == 0


async def test_an_answer_still_comes_while_quiet(env, stage):
    await running(env, stage)
    await env.client.put("/v1/me/watch", json={"state": "quiet"})
    await env.client.post("/v1/me/watch/ask", json={"text": "What was that?", "source": "text"})
    await stage.wa.settle()
    assert [i for i in (await stage.events())["items"] if i["kind"] == "answer"]


# 3. sessions end -------------------------------------------------------------------------------------------------------


async def test_a_state_older_than_three_reports_is_no_tv_unless_paused(env, stage):
    await running(env, stage)
    await stage.wa.tick_all()
    assert stage.session().have_tv
    stage.clock.advance(env.svc.cfg.watchalong.tv_stale_s + 1)
    await stage.wa.tick_all()
    assert not stage.session().have_tv
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["tv"] is False
    await stage.tv(position=40, paused=True)
    stage.clock.advance(1000)
    await stage.wa.tick_all()
    assert stage.session().have_tv  # a paused TV sends nothing until it plays again


async def test_a_session_nobody_polls_ends_and_polling_keeps_it(env, stage):
    env.svc.cfg.watchalong.poll_idle_end_s = 100
    await running(env, stage)
    stage.clock.advance(60)
    await stage.tv(position=5)
    await env.client.get("/v1/me/watch/events", params={"after": 0})
    stage.clock.advance(60)
    await stage.tv(position=10)
    await stage.wa.tick_all()
    assert stage.session() is not None
    stage.clock.advance(101)
    await stage.tv(position=15)
    await stage.wa.tick_all()
    assert stage.session() is None
    assert env.svc.db.one("SELECT ended_at FROM room_sessions")["ended_at"] is not None


# 4. the probe backs off ------------------------------------------------------------------------------------------------


async def test_a_failing_probe_is_retried_with_growing_pauses(env, stage):
    stage.script.error = lambda call: LLMError("down") if call.purpose == "probe" else None
    captions(env, VIDEO, talk(0, 120, step=6, length=2))
    await stage.tv(position=0)
    await stage.start(depth="listen")
    for _ in range(8):
        await stage.wa.tick_all()
        await stage.wa.settle()
    assert len(stage.script.of("probe")) == 1
    wa = env.svc.cfg.watchalong
    stage.clock.advance(wa.probe_retry_s + 1)
    await stage.tv(position=10)
    await stage.wa.tick_all()
    await stage.wa.settle()
    assert len(stage.script.of("probe")) == 2
    stage.clock.advance(wa.probe_retry_s + 1)  # the pause doubled: too soon
    await stage.tv(position=15)
    await stage.wa.tick_all()
    await stage.wa.settle()
    assert len(stage.script.of("probe")) == 2
    stage.clock.advance(wa.probe_retry_s + 1)
    await stage.tv(position=20)
    await stage.wa.tick_all()
    await stage.wa.settle()
    assert len(stage.script.of("probe")) == 3


# 5. watched parts ------------------------------------------------------------------------------------------------------


def test_watched_parts_merge_and_the_gaps_are_the_skipped_ones():
    w = Watched([[0, 30]])
    w.add(300, 305)
    assert w.end == 305 and w.skipped() == [[30, 300]]
    w.add(30, 200)
    assert w.skipped() == [[200, 300]]
    w.add(200, 300)
    assert (
        w.skipped() == []
        and w.spans == [[0, 305]]
        and w.contains(100, 120)
        and not w.contains(305, 310)
    )
    w.add(5, 5)
    assert w.to_json() == [[0, 305]]


async def test_a_peek_ahead_hides_the_part_in_between_until_it_is_watched(env, stage):
    lines = [
        (s, e, t + (f" {MARKER}" if abs(s - 150) < 1 else ""))
        for s, e, t in talk(0, 120, step=6, length=2)
    ]
    captions(env, VIDEO, lines)
    await stage.tv(position=0)
    await stage.start(depth="glance", strategy="live")
    await stage.play(30)
    stage.clock.advance(5)
    await stage.tv(position=300)  # a peek ahead
    stage.current = 300
    await stage.wa.tick_all()
    await stage.play(310)
    assert stage.session().skipped and stage.session().skipped[0][0] <= 31
    assert not any(MARKER in i.text for i in stage.session().visible())
    stage.clock.advance(5)
    await stage.tv(position=30)  # and back to watch it for real
    stage.current = 30
    await stage.wa.tick_all()
    await stage.play(300)
    assert stage.session().skipped == []
    assert any(MARKER in i.text for i in stage.session().visible())
    assert MARKER in stage.session().prefix.prefix_text()
    assert any(
        40 < f < 290 for f in stage.frames
    )  # pictures follow the playhead, not the highest point


# 6. pruning ------------------------------------------------------------------------------------------------------------


async def test_old_rows_are_pruned_and_a_stale_prewatch_job_goes_with_its_notes(env, stage):
    await running(env, stage)
    await stage.play(30)
    wa = env.svc.watchalong
    db = env.svc.db
    db.execute("UPDATE room_sessions SET ended_at=? WHERE 1", [stage.clock() - 1])
    wa.prune()  # nothing is old yet
    assert db.one("SELECT COUNT(*) AS n FROM room_sessions")["n"] == 1
    db.execute(
        "INSERT INTO prewatch_jobs(subject_key,depth,state,updated_at) VALUES('video:abcdefghijk','glance','done',?)",
        [stage.clock()],
    )
    assert (
        db.one("SELECT COUNT(*) AS n FROM context_items")["n"] > 0
        and db.one("SELECT COUNT(*) AS n FROM role_calls")["n"] > 0
    )
    stage.clock.advance(env.svc.cfg.watchalong.keep_days * 86400 + 4000)
    wa.prune()
    for table in ("context_items", "role_calls", "room_sessions", "prewatch_jobs", "utterances"):
        assert db.one(f"SELECT COUNT(*) AS n FROM {table}")["n"] == 0, table


# 7. smaller fixes ------------------------------------------------------------------------------------------------------


async def test_a_used_up_user_budget_is_answered_in_words(env, stage):
    await running(env, stage)
    stage.script.error = lambda call: (
        UserBudgetError("owner reached their daily budget") if call.purpose == "answer" else None
    )
    await env.client.post("/v1/me/watch/ask", json={"text": "hello?", "source": "text"})
    await stage.wa.settle()
    answer = next(i for i in (await stage.events())["items"] if i["kind"] == "answer")
    assert "budget" in answer["text"]


async def test_a_model_switch_needs_the_confirm_field_on_the_server(env, stage):
    await running(env, stage)
    for body in (
        {"alias": "fast-small", "scope": "session"},
        {"alias": "fast-small", "scope": "session", "confirm": False},
        {"alias": "fast-small", "scope": "session", "confirm": "yes"},
    ):
        res = await env.client.put("/v1/me/watch/roles/talker", json=body)
        assert res.status_code == 400 and "confirm" in res.json()["error"]
    assert stage.session().roles == {}
    ok = await env.client.put(
        "/v1/me/watch/roles/talker",
        json={"alias": "fast-small", "scope": "session", "confirm": True},
    )
    assert ok.status_code == 200 and stage.session().roles == {"talker": "fast-small"}


async def test_the_whole_streamed_call_has_a_deadline_not_only_each_read(tmp_path):
    async def slow():
        for _ in range(40):
            await asyncio.sleep(0.02)
            yield b'data: {"choices":[{"delta":{"content":"x"}}]}\n\n'

    llm = client(tmp_path, lambda request: httpx.Response(200, stream=_Stream(slow())))
    with pytest.raises(LLMBusyError):
        await llm.stream_complete(
            TASK, [{"role": "user", "content": "hi"}], model="watch-talk", deadline_s=0.15
        )


class _Stream(httpx.AsyncByteStream):
    def __init__(self, gen):
        self.gen = gen

    async def __aiter__(self):
        async for chunk in self.gen:
            yield chunk


async def test_a_remark_that_waited_for_its_voice_looks_at_the_dialogue_again(env, stage):
    env.svc.cfg.watchalong.speech_wait_s = 1000
    gate = asyncio.Event()
    real = stage.voice.speak

    async def slow(text, voice, language):
        await gate.wait()
        return await real(text, voice, language)

    stage.voice.speak = slow
    stage.script.replies["decision"] = [HIGH]
    await running(env, stage)

    async def at(position):
        stage.clock.advance(1)
        await stage.tv(position=position)
        await stage.wa.tick_all()

    for position in (2, 4, 6):
        await at(position)
    await asyncio.sleep(0.05)
    row = env.svc.db.one("SELECT id, speak_at_position FROM utterances WHERE state='scheduled'")
    planned = row["speak_at_position"]
    await at(11)  # past the planned gap, the voice still not there
    assert (
        env.svc.db.one("SELECT state FROM utterances WHERE id=?", [row["id"]])["state"]
        == "scheduled"
    )
    gate.set()
    await asyncio.sleep(0.05)
    await at(11.5)
    got = env.svc.db.one("SELECT state, speak_at_position FROM utterances WHERE id=?", [row["id"]])
    assert (
        got["state"] == "scheduled" and got["speak_at_position"] > planned
    )  # the old gap is gone: a new one
    await at(20)
    assert (
        env.svc.db.one("SELECT state FROM utterances WHERE id=?", [row["id"]])["state"]
        == "released"
    )
