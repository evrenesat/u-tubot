"""One `analysis_speed` setting for transcription and picture analysis (fast / balanced / accurate)."""

from __future__ import annotations

import pytest

from utubot import speed
from utubot.captions.engines import AsrRouter
from utubot.config import AsrEngineConfig, CaptionsConfig, UserPolicy
from utubot.db import Database
from utubot.settings import SECTION_FIELDS
from utubot.watchalong.session import WatchSession
from utubot.watchalong.settings import WatchSettings

from .test_asr_engines import Clock, FakeEngine, engine_cfg, make_wav, run, transcript_words


def chain_router(engines: list[AsrEngineConfig], fakes, *, recheck: bool = True) -> AsrRouter:
    cfg = CaptionsConfig(asr_engines=engines, sample_rate=10, asr_recheck=recheck)
    return AsrRouter(
        cfg,
        engine_factory=lambda e: fakes[e.name],
        clock=Clock(),
        enabled=lambda e: True,
    )


def test_speed_values_and_the_default_are_the_three_named_ones():
    assert speed.SPEEDS == ("fast", "balanced", "accurate")
    assert speed.DEFAULT == "balanced"
    assert UserPolicy().analysis_speed == "balanced"
    assert SECTION_FIELDS["analysis"] == ("analysis_speed",)


@pytest.mark.parametrize("value", [None, "", "slow", "FAST"])
def test_an_unknown_value_falls_back_to_balanced(value):
    assert speed.clean(value) == "balanced"


def test_balanced_keeps_every_limit_as_it_is():
    assert speed.chunk_limit("balanced", 600) == 600
    assert speed.relisten("balanced", True) is True
    assert speed.frame_interval("balanced", 30, 10, 600) == 30


def test_fast_takes_larger_chunks_and_never_relistens():
    assert speed.chunk_limit("fast", 600) == 900
    assert speed.chunk_limit("fast", 0) == 0
    assert speed.relisten("fast", True) is False


def test_accurate_takes_smaller_chunks_with_a_floor_and_keeps_the_relisten():
    assert speed.chunk_limit("accurate", 600) == 300
    assert speed.chunk_limit("accurate", 90) == 60
    assert speed.chunk_limit("accurate", 0) == 0
    assert speed.relisten("accurate", True) is True
    assert speed.relisten("accurate", False) is False


def test_frame_interval_follows_the_speed_within_the_allowed_range():
    assert speed.frame_interval("fast", 30, 10, 600) == 60
    assert speed.frame_interval("accurate", 30, 10, 600) == 15
    assert speed.frame_interval("accurate", 12, 10, 600) == 10
    assert speed.frame_interval("fast", 400, 10, 600) == 600


def test_vision_alias_is_the_speed_one_and_falls_back_to_balanced():
    assert speed.vision_model("fast", "big", "small", "huge") == "small"
    assert speed.vision_model("accurate", "big", "small", "huge") == "huge"
    assert speed.vision_model("balanced", "big", "small", "huge") == "big"
    assert speed.vision_model("fast", "big", "", "huge") == "big"
    assert speed.vision_model("accurate", "big", "small", "") == "big"


async def test_fast_picks_the_quickest_healthy_engine_first(tmp_path):
    slow = engine_cfg("slow", priority=5, speed_factor=2.0)
    quick = engine_cfg("quick", priority=20, speed_factor=40.0)
    fakes = {"slow": FakeEngine("slow"), "quick": FakeEngine("quick")}
    r = chain_router([slow, quick], fakes)
    assert [e.name for e in r.candidates(None)] == ["slow", "quick"]
    token = speed.CURRENT.set("fast")
    try:
        assert [e.name for e in r.candidates(None)] == ["quick", "slow"]
    finally:
        speed.CURRENT.reset(token)


async def test_fast_transcribes_in_larger_chunks_without_relisten(tmp_path):
    wav = make_wav(tmp_path / "a.wav", 1300)
    fake = FakeEngine("box")
    r = chain_router([engine_cfg("box", max_chunk_s=600)], {"box": fake})
    token = speed.CURRENT.set("fast")
    try:
        result, progress = await run(r, wav)
    finally:
        speed.CURRENT.reset(token)
    assert [c[0] for c in sorted(fake.chunks)] == [0.0, 898.0]
    assert transcript_words(result) == [f"w{k}" for k in range(1300 * 3)]
    assert progress[-1] == 1.0


async def test_accurate_transcribes_in_smaller_chunks(tmp_path):
    wav = make_wav(tmp_path / "a.wav", 1300)
    fake = FakeEngine("box")
    r = chain_router([engine_cfg("box", max_chunk_s=600)], {"box": fake})
    token = speed.CURRENT.set("accurate")
    try:
        result, _ = await run(r, wav)
    finally:
        speed.CURRENT.reset(token)
    assert len(fake.chunks) == 5
    assert transcript_words(result) == [f"w{k}" for k in range(1300 * 3)]


async def test_balanced_is_today_behaviour(tmp_path):
    wav = make_wav(tmp_path / "a.wav", 1300)
    fake = FakeEngine("box")
    r = chain_router([engine_cfg("box", max_chunk_s=600)], {"box": fake})
    result, _ = await run(r, wav)
    assert [c[0] for c in sorted(fake.chunks)] == [0.0, 598.0, 1196.0]
    assert transcript_words(result) == [f"w{k}" for k in range(1300 * 3)]


async def test_fast_skips_the_relisten_review_of_a_bad_chunk(tmp_path, monkeypatch):
    wav = make_wav(tmp_path / "a.wav", 1300)
    fake = FakeEngine("box")
    r = chain_router([engine_cfg("box", max_chunk_s=600)], {"box": fake})
    calls: list[str] = []

    async def review(chain, spans, results, job, expected):
        calls.append("review")
        return results

    monkeypatch.setattr(r, "_review", review)
    token = speed.CURRENT.set("fast")
    try:
        await run(r, wav)
    finally:
        speed.CURRENT.reset(token)
    assert calls == []
    await run(r, wav)
    assert calls == ["review"]


def test_watch_settings_report_the_owner_speed_and_the_default_without_a_lookup(tmp_path, cfg):
    settings = WatchSettings(cfg, Database(tmp_path / "t.db"))
    assert settings.analysis_speed("owner") == "balanced"
    settings.speed_of = lambda name: "fast"
    assert settings.analysis_speed("owner") == "fast"


def test_a_session_picture_interval_follows_the_speed_unless_set(tmp_path, cfg):
    settings = WatchSettings(cfg, Database(tmp_path / "t.db"))
    settings.speed_of = lambda name: {"owner": "fast"}.get(name, "balanced")
    deps = type("D", (), {})()
    deps.settings = settings
    deps.cfg = cfg
    session = WatchSession.__new__(WatchSession)
    session.d = deps
    session.user = "owner"
    session.frame_s = 0
    session.persona = {"frame_s": 0}
    base = cfg.watchalong.glance_frame_s
    assert session.frame_interval_s() == min(
        cfg.watchalong.glance_frame_max_s, base * speed.FAST_FRAME_FACTOR
    )
    session.frame_s = 45
    assert session.frame_interval_s() == 45


def test_the_policy_rejects_a_speed_that_is_not_named():
    with pytest.raises(ValueError):
        UserPolicy(analysis_speed="slow")
