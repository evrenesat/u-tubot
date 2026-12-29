"""One `analysis_speed` setting for transcription and picture analysis (fast / balanced / accurate)."""

from __future__ import annotations

import contextlib
from types import SimpleNamespace

import pytest

from tests.test_asr_engines import (
    WORDS_PER_S,
    Clock,
    FakeEngine,
    engine_cfg,
    make_wav,
    run,
    run_traced,
    transcript_words,
)
from utubot import speed
from utubot.captions import events
from utubot.captions.engines import AsrRouter
from utubot.config import AsrEngineConfig, CaptionsConfig, UserPolicy
from utubot.db import Database
from utubot.settings import SECTION_FIELDS
from utubot.watchalong.session import WatchSession
from utubot.watchalong.settings import WatchSettings


def chain_router(engines: list[AsrEngineConfig], fakes: dict[str, FakeEngine]) -> AsrRouter:
    cfg = CaptionsConfig(asr_engines=engines, sample_rate=10)
    return AsrRouter(cfg, engine_factory=lambda e: fakes[e.name], clock=Clock())


@contextlib.contextmanager
def at_speed(name: str):
    """Bind `name` as the owner's speed for the body of the test, and undo it after."""
    token = speed.CURRENT.set(name)
    try:
        yield
    finally:
        speed.CURRENT.reset(token)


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


def test_the_policy_rejects_a_speed_that_is_not_named():
    with pytest.raises(ValueError):
        UserPolicy(analysis_speed="slow")


def test_fast_picks_the_quickest_healthy_engine_first():
    slow = engine_cfg("slow", priority=5, speed_factor=2.0)
    quick = engine_cfg("quick", priority=20, speed_factor=40.0)
    r = chain_router([slow, quick], {"slow": FakeEngine("slow"), "quick": FakeEngine("quick")})
    assert [e.name for e in r.candidates(None)] == ["slow", "quick"]
    with at_speed("fast"):
        assert [e.name for e in r.candidates(None)] == ["quick", "slow"]
    with at_speed("accurate"):
        assert [e.name for e in r.candidates(None)] == ["slow", "quick"]
    r._penalize(quick)
    with at_speed("fast"):
        assert [e.name for e in r.candidates(None)] == ["slow", "quick"]


async def test_balanced_transcribes_in_the_configured_chunks(tmp_path):
    wav = make_wav(tmp_path / "a.wav", 1300)
    fake = FakeEngine("box")
    r = chain_router([engine_cfg("box", max_chunk_s=600)], {"box": fake})
    result, _ = await run(r, wav)
    assert [c[0] for c in sorted(fake.chunks)] == [0.0, 598.0, 1196.0]
    assert transcript_words(result) == [f"w{k}" for k in range(1300 * WORDS_PER_S)]


async def test_fast_transcribes_in_larger_chunks(tmp_path):
    wav = make_wav(tmp_path / "a.wav", 1300)
    fake = FakeEngine("box")
    r = chain_router([engine_cfg("box", max_chunk_s=600)], {"box": fake})
    with at_speed("fast"):
        result, progress = await run(r, wav)
    assert [c[0] for c in sorted(fake.chunks)] == [0.0, 898.0]
    assert transcript_words(result) == [f"w{k}" for k in range(1300 * WORDS_PER_S)]
    assert progress[-1] == 1.0


async def test_accurate_transcribes_in_smaller_chunks(tmp_path):
    wav = make_wav(tmp_path / "a.wav", 1300)
    fake = FakeEngine("box")
    r = chain_router([engine_cfg("box", max_chunk_s=600)], {"box": fake})
    with at_speed("accurate"):
        result, _ = await run(r, wav)
    assert [c[0] for c in sorted(fake.chunks)] == [0.0, 298.0, 596.0, 894.0, 1192.0]
    assert transcript_words(result) == [f"w{k}" for k in range(1300 * WORDS_PER_S)]


async def test_fast_never_relistens_and_the_other_speeds_keep_the_review(tmp_path, monkeypatch):
    wav = make_wav(tmp_path / "a.wav", 1300)
    fake = FakeEngine("box")
    r = chain_router([engine_cfg("box", max_chunk_s=600)], {"box": fake})
    calls: list[str] = []

    async def review(chain, spans, results, job, expected_language):
        calls.append("review")
        return results

    monkeypatch.setattr(r, "_review", review)
    with at_speed("fast"):
        await run(r, wav)
    assert calls == []
    with at_speed("accurate"):
        await run(r, wav)
    assert calls == ["review"]
    await run(r, wav)
    assert calls == ["review", "review"]


@pytest.mark.parametrize("value", speed.SPEEDS)
async def test_zero_chunk_limit_still_means_no_cutting(tmp_path, value):
    wav = make_wav(tmp_path / "a.wav", 300)
    fake = FakeEngine("box")
    r = chain_router([engine_cfg("box", max_chunk_s=0)], {"box": fake})
    with at_speed(value):
        result, _ = await run(r, wav)
    assert [c[0] for c in fake.chunks] == [0.0]
    assert transcript_words(result) == [f"w{k}" for k in range(300 * WORDS_PER_S)]


async def test_the_chunking_event_names_the_limit_that_was_used(tmp_path):
    wav = make_wav(tmp_path / "a.wav", 1300)
    r = chain_router([engine_cfg("box", max_chunk_s=600)], {"box": FakeEngine("box")})
    _, rows = await run_traced(r, wav)
    assert [d for stage, d in rows if stage == events.CHUNKING][0]["chunk_limit_s"] == 600
    with at_speed("accurate"):
        _, rows = await run_traced(r, wav)
    assert [d for stage, d in rows if stage == events.CHUNKING][0]["chunk_limit_s"] == 300


def test_the_watch_settings_report_the_owner_speed_and_the_default_without_a_lookup(tmp_path, cfg):
    settings = WatchSettings(cfg, Database(tmp_path / "t.db"))
    assert settings.analysis_speed("owner") == "balanced"
    settings.speed_of = lambda name: "fast"
    assert settings.analysis_speed("owner") == "fast"
    settings.speed_of = lambda name: "nonsense"
    assert settings.analysis_speed("owner") == "balanced"


def test_a_picture_interval_follows_the_speed_unless_the_viewer_set_one(tmp_path, cfg):
    settings = WatchSettings(cfg, Database(tmp_path / "t.db"))
    settings.speed_of = lambda name: "fast"
    session = WatchSession.__new__(WatchSession)
    session.d = SimpleNamespace(cfg=cfg, settings=settings)
    session.user, session.frame_s = "owner", 0
    session.persona = {"frame_s": 0}
    wa = cfg.watchalong
    base = wa.glance_frame_s
    assert session.frame_interval_s() == min(wa.glance_frame_max_s, base * speed.FAST_FRAME_FACTOR)
    settings.speed_of = lambda name: "accurate"
    assert session.frame_interval_s() == max(
        wa.glance_frame_min_s, round(base * speed.ACCURATE_FRAME_FACTOR)
    )
    session.frame_s = 45
    assert session.frame_interval_s() == 45


def test_the_scaled_interval_stays_inside_the_configured_range(tmp_path, cfg):
    settings = WatchSettings(cfg, Database(tmp_path / "t.db"))
    settings.speed_of = lambda name: "fast"
    session = WatchSession.__new__(WatchSession)
    session.d = SimpleNamespace(cfg=cfg, settings=settings)
    session.user, session.frame_s = "owner", 0
    session.persona = {"frame_s": 0}
    wa = cfg.watchalong
    wa.glance_frame_s = 400
    assert session.frame_interval_s() == wa.glance_frame_max_s
    wa.glance_frame_s = 12
    settings.speed_of = lambda name: "accurate"
    assert session.frame_interval_s() == wa.glance_frame_min_s
    session.persona = {"frame_s": 25}
    assert session.frame_interval_s() == 25
