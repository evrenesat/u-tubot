"""The hourly engine budget, the busy back-off, and the rule that questions always pass."""

from __future__ import annotations

from tests.wa_helpers import HIGH, LOW, VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.llm import LLMBusyError
from utubot.watchalong.budget import Budget
from utubot.watchalong.engine import BudgetExceeded, EngineBusy


async def playing(env, stage, **body):
    captions(env, VIDEO, talk(0, 120, step=6, length=2))
    await stage.tv(position=0)
    return await stage.start(strategy="live", **body)


async def test_the_talker_share_is_a_hard_stop_for_remarks_but_questions_still_pass(env, stage):
    stage.script.replies["decision"] = [LOW]
    stage.script.total_ms = 1000
    env.svc.cfg.watchalong.engine_s_per_hour = 10  # the talker's share is 4 s: four decisions
    await playing(env, stage, depth="listen")
    await stage.play(200)
    decisions = len(stage.script.of("decision"))
    assert decisions == 4
    state = (await env.client.get("/v1/me/watch")).json()
    assert state["budget"]["remarks"] is False and state["session"]["gate"] == "budget"
    await env.client.post("/v1/me/watch/ask", json={"text": "Still there?", "source": "text"})
    await stage.wa.settle()
    assert (
        len(stage.script.of("answer")) == 1
    )  # the question was answered although the hour is used
    assert len(stage.script.of("decision")) == decisions


async def test_the_picture_share_drops_the_depth_and_the_session_says_so(env, stage):
    env.svc.cfg.watchalong.engine_s_per_hour = 10  # the watcher's share is 3.5 s
    stage.script.total_ms = 2000
    await playing(env, stage, depth="glance")
    await stage.play(200)
    frames = len(stage.script.of("frame"))
    assert frames == 2
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["depth"]["setting"] == "glance" and view["depth"]["effective"] == "listen"
    assert "picture time is used" in view["depth"]["note"]
    assert view["budget"]["pictures"] is False


def test_pre_watch_stops_first_then_pictures_then_remarks(env):
    wa = env.svc.cfg.watchalong
    wa.engine_s_per_hour = 100
    budget = Budget(env.svc.cfg, env.svc.db, env.svc.watchalong.deps.settings)

    def use(seconds: float) -> None:
        env.svc.db.execute("DELETE FROM role_calls")
        env.svc.db.execute(
            "INSERT INTO role_calls(user,role,alias,at,total_ms) VALUES('owner','researcher','x',?,?)",
            [budget.clock(), int(seconds * 1000)],
        )

    use(60)
    assert budget.state("owner").prewatch_ok and budget.state("owner").pictures_ok
    use(71)
    state = budget.state("owner")
    assert (state.prewatch_ok, state.pictures_ok, state.remarks_ok) == (False, True, True)
    use(86)
    state = budget.state("owner")
    assert (state.prewatch_ok, state.pictures_ok, state.remarks_ok) == (False, False, True)
    use(101)
    assert budget.state("owner").remarks_ok is False
    env.svc.db.execute("UPDATE role_calls SET at=at-4000")
    assert budget.state("owner").remarks_ok  # an hour later it is free again


async def test_a_busy_engine_pauses_work_and_never_goes_to_another_engine(env, stage):
    stage.script.error = lambda call: LLMBusyError("busy") if call.purpose == "decision" else None
    await playing(env, stage, depth="glance")
    await stage.play(30)
    tried = len(stage.script.of("decision"))
    assert (
        tried == 1
    )  # the first decision was refused with a busy answer; no retry, no second engine
    assert {c.model for c in stage.script.calls} <= {"watch-talk", "watch-vision"}
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["gate"] == "busy" and view["busy_s"] > 0
    assert view["depth"]["effective"] == "listen" and "busy" in view["depth"]["note"]
    frames_when_busy = len(stage.script.of("frame"))
    await stage.play(60)
    assert (
        len(stage.script.of("decision")) == tried
        and len(stage.script.of("frame")) == frames_when_busy
    )
    stage.script.error = None
    stage.clock.advance(env.svc.cfg.watchalong.busy_pause_s + 1)
    await stage.play(80)
    assert len(stage.script.of("decision")) > tried
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM role_calls WHERE ok=0")["n"] == 1


async def test_a_long_queue_wait_backs_off_like_a_busy_answer(env, stage):
    stage.script.queue_ms = env.svc.cfg.watchalong.busy_queue_ms + 1
    stage.script.replies["decision"] = [LOW]
    await playing(env, stage, depth="listen")
    await stage.play(30)
    assert len(stage.script.of("decision")) == 1
    assert env.svc.watchalong.deps.engine.busy("owner")


async def test_engine_calls_are_background_and_a_question_is_the_only_interactive_one(env, stage):
    stage.script.replies["decision"] = [HIGH]
    await playing(env, stage, depth="glance")
    await stage.play(100)
    await env.client.post("/v1/me/watch/ask", json={"text": "Hello?", "source": "text"})
    await stage.wa.settle()
    from utubot.llm import BACKGROUND, INTERACTIVE

    by_purpose = {c.purpose: c.priority for c in stage.script.calls}
    assert by_purpose["answer"] == INTERACTIVE
    assert {p for k, p in by_purpose.items() if k != "answer"} == {BACKGROUND}


async def test_the_engine_refuses_background_work_when_the_budget_or_the_engine_says_so(env):
    engine = env.svc.watchalong.deps.engine
    env.svc.cfg.watchalong.engine_s_per_hour = 0
    resolved = env.svc.watchalong.deps.roles.resolve("talker")
    import pytest

    with pytest.raises(BudgetExceeded):
        await engine.call(
            resolved,
            [{"role": "user", "content": "x"}],
            user="owner",
            purpose="decision",
            max_tokens=5,
        )
    env.svc.cfg.watchalong.engine_s_per_hour = 100
    engine.note_busy("owner")
    with pytest.raises(EngineBusy):
        await engine.call(
            resolved,
            [{"role": "user", "content": "x"}],
            user="owner",
            purpose="decision",
            max_tokens=5,
        )


async def test_settings_change_the_hourly_budget_and_are_checked(env):
    got = (await env.client.get("/v1/me/watch/settings")).json()
    assert got == {"depth": "glance", "strategy": "auto", "frame_s": 30, "engine_s_per_hour": 600}
    put = await env.client.put(
        "/v1/me/watch/settings", json={"engine_s_per_hour": 120, "depth": "listen", "frame_s": 60}
    )
    assert put.json()["engine_s_per_hour"] == 120 and put.json()["depth"] == "listen"
    assert (
        await env.client.put("/v1/me/watch/settings", json={"engine_s_per_hour": -1})
    ).status_code == 400
    assert (
        await env.client.put("/v1/me/watch/settings", json={"engine_s_per_hour": 99999})
    ).status_code == 400
    assert (
        await env.client.put("/v1/me/watch/settings", json={"depth": "next_to_me"})
    ).status_code == 400
    assert (await env.client.put("/v1/me/watch/settings", json={"frame_s": 1})).status_code == 400
    assert (await env.client.put("/v1/me/watch/settings", json={"cloud": True})).status_code == 400
    assert env.svc.watchalong.deps.budget.state("owner").limit_s == 120
