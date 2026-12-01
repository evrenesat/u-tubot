"""The automatic choice between pre-watch and live from the prompt-cache probe."""

from __future__ import annotations

from tests.wa_helpers import VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.llm import Measured
from utubot.watchalong.probe import ProbeResult, choose_strategy, filler_text, judge


def measured(ttft, cached=0):
    return Measured("ok", "a", ttft, 100, 1, 2000, cached, 1)


def result(capable, warm=300, extended=300):
    return ProbeResult("a", capable, 1000, warm, extended, 0, 0.0)


def test_the_judge_reads_cached_tokens_first_then_the_first_token_ratio():
    assert judge(measured(1000), measured(900, cached=1500), 0.5)
    assert judge(measured(1000), measured(400), 0.5)
    assert not judge(measured(1000), measured(900), 0.5)
    assert not judge(measured(None), measured(100), 0.5)


def test_auto_chooses_live_for_a_fast_caching_alias_and_pre_watch_otherwise():
    assert choose_strategy(result(True, extended=500), 4000)[0] == "live"
    assert choose_strategy(result(True, extended=9000), 4000)[0] == "prewatch"
    assert choose_strategy(result(False), 4000)[0] == "prewatch"
    live, why = choose_strategy(None, 4000)
    assert live == "live" and "not measured" in why
    assert choose_strategy(ProbeResult("a", True, None, None, None, 5, 0.0), 4000)[0] == "live"


def test_the_probe_prefix_has_the_asked_size():
    assert len(filler_text(2000, 4.0)) == 8000


async def probed_session(env, stage, *, cold, warm, extended, cached=0, setting=None):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    stage.script.ttft_seq["watch-talk"] = [cold, warm, extended]
    stage.script.cached["watch-talk"] = cached
    await stage.tv(position=0)
    body = {"depth": "listen"}
    if setting:
        body["strategy"] = setting
    await stage.start(**body)
    await stage.play(10)
    await stage.wa.settle()
    await stage.play(15)
    return (await env.client.get("/v1/me/watch")).json()["session"]


async def test_a_session_measures_its_talker_once_and_picks_a_side(env, stage):
    view = await probed_session(env, stage, cold=1200, warm=300, extended=350)
    assert view["strategy"]["used"] == "live" and "remembers prompts" in view["strategy"]["why"]
    assert len(stage.script.of("probe")) == 3
    stored = env.svc.db.one("SELECT * FROM alias_probes WHERE alias='watch-talk'")
    assert stored["cache_capable"] == 1 and stored["ttft_cold_ms"] == 1200
    await stage.play(30)
    assert len(stage.script.of("probe")) == 3  # fresh for a day: not measured again


async def test_an_alias_that_forgets_its_prompt_makes_the_session_use_pre_watch(env, stage):
    view = await probed_session(env, stage, cold=1000, warm=950, extended=1000)
    assert view["strategy"]["used"] == "prewatch" and "does not remember" in view["strategy"]["why"]
    assert view["prewatch"] is not None


async def test_a_slow_warm_alias_uses_pre_watch_and_a_forced_choice_skips_the_probe(env, stage):
    view = await probed_session(env, stage, cold=9000, warm=100, extended=9000, cached=100)
    assert view["strategy"]["used"] == "prewatch" and "limit" in view["strategy"]["why"]


async def test_a_forced_strategy_wins_and_nothing_is_probed(env, stage):
    view = await probed_session(env, stage, cold=1000, warm=950, extended=1000, setting="live")
    assert view["strategy"] == {"setting": "live", "used": "live", "why": "chosen by you"}
    assert stage.script.of("probe") == []


async def test_the_strategy_can_change_in_the_middle_of_a_video(env, stage):
    view = await probed_session(env, stage, cold=1000, warm=950, extended=1000)
    assert view["strategy"]["used"] == "prewatch"
    res = await env.client.put("/v1/me/watch", json={"strategy": "live"})
    assert res.json()["strategy"]["setting"] == "live"
    await stage.play(40)
    after = (await env.client.get("/v1/me/watch")).json()["session"]
    assert after["strategy"]["used"] == "live"
    assert env.svc.db.one("SELECT state FROM prewatch_jobs")["state"] in (
        "stopped",
        "waiting",
        "running",
        "done",
    )


async def test_the_probe_can_be_run_on_demand(env, stage):
    await probed_session(env, stage, cold=1000, warm=200, extended=210, cached=50)
    before = len(stage.script.of("probe"))
    res = await env.client.post("/v1/me/watch/probe")
    assert res.status_code == 202 and res.json()["alias"] == "watch-talk"
    await stage.wa.settle()
    assert len(stage.script.of("probe")) == before + 3
