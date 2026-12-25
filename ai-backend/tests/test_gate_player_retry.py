"""A refused download is retried with the next player client, each try in its own paced slot."""

from __future__ import annotations

import asyncio

import pytest

from tests.fakes import FakeClock, settle
from utubot.config import YoutubeConfig
from utubot.youtube import (
    CLASS_CAPTIONS,
    CLASS_MEDIA,
    CLASS_METADATA,
    CURRENT_PLAYER,
    REASON_FORBIDDEN,
    REASON_FORBIDDEN_MEDIA,
    REASON_NO_AUDIO_FORMAT,
    REASON_RATE_LIMITED,
    REASON_UNAVAILABLE,
    STATE_CLOSED,
    STATE_OPEN,
    YoutubeBlocked,
    YoutubeGate,
    YoutubeVideoError,
    current_player,
    with_player_client,
)

PLAYERS = ("web", "android")


def make_gate(clock: FakeClock, **kw) -> YoutubeGate:
    cfg = YoutubeConfig(**{"min_interval_s": 0.0, "jitter_s": 0.0, **kw})
    return YoutubeGate(cfg, None, clock, lambda: 0.0)


class RecordingClock(FakeClock):
    """A FakeClock that remembers every wait the gate asked for."""

    def __init__(self, start: float | None = None) -> None:
        super().__init__(start)
        self.slept: list[float] = []

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        await super().sleep(seconds)


async def finish(task: asyncio.Task, clock: FakeClock, seconds: float):
    """Let `task` run, move the clock past `seconds` (its backoff) and hand back what it raised."""
    await settle()
    await clock.advance(seconds)
    return await task


async def test_no_players_runs_once_with_no_player():
    clock = RecordingClock()
    gate = make_gate(clock)
    seen: list[str | None] = []

    async def fn():
        seen.append(current_player())
        return "fetched"

    assert await gate.run(fn) == "fetched"
    assert seen == [None] and clock.slept == []


async def test_a_refusal_is_retried_with_the_next_player_after_the_backoff():
    clock = RecordingClock()
    gate = make_gate(clock)
    seen: list[str | None] = []

    async def fn():
        seen.append(current_player())
        if len(seen) == 1:
            raise YoutubeVideoError(REASON_FORBIDDEN_MEDIA, CLASS_MEDIA)
        return "audio"

    task = asyncio.create_task(
        gate.run(fn, classes=(CLASS_MEDIA,), players=PLAYERS, forbidden_backoff_s=3.0)
    )
    assert await finish(task, clock, 3.0) == "audio"
    assert seen == list(PLAYERS) and clock.slept == [3.0]
    assert gate.state(CLASS_MEDIA) == STATE_CLOSED and gate.healthy(CLASS_MEDIA)


async def test_every_try_is_paced():
    clock = RecordingClock()
    gate = make_gate(clock, min_interval_s=5.0)
    starts: list[float] = []

    async def fn():
        starts.append(clock.now())
        if len(starts) == 1:
            raise YoutubeVideoError(REASON_FORBIDDEN_MEDIA, CLASS_MEDIA)
        return "audio"

    task = asyncio.create_task(
        gate.run(fn, classes=(CLASS_MEDIA,), players=PLAYERS, forbidden_backoff_s=1.0)
    )
    assert await finish(task, clock, 6.0) == "audio"
    assert starts[1] - starts[0] >= 5.0


async def test_the_breaker_is_told_once():
    clock = RecordingClock()
    gate = make_gate(clock)

    async def fn():
        raise YoutubeBlocked(REASON_FORBIDDEN, 300, CLASS_METADATA)

    task = asyncio.create_task(
        gate.run(fn, classes=(CLASS_METADATA,), players=PLAYERS, forbidden_backoff_s=1.0)
    )
    with pytest.raises(YoutubeBlocked):
        await finish(task, clock, 1.0)
    assert gate.snapshot()[CLASS_METADATA]["strikes"] == 1
    assert gate.state(CLASS_METADATA) == STATE_OPEN and gate.state(CLASS_CAPTIONS) == STATE_CLOSED


async def test_a_missing_download_format_is_retried_with_the_next_player():
    """#855: a client with no usable format is not a refusal, but another client may still have one."""
    clock = RecordingClock()
    gate = make_gate(clock)
    seen: list[str | None] = []

    async def fn():
        seen.append(current_player())
        if len(seen) == 1:
            raise YoutubeVideoError(REASON_NO_AUDIO_FORMAT, CLASS_MEDIA)
        return "audio"

    task = asyncio.create_task(
        gate.run(fn, classes=(CLASS_MEDIA,), players=PLAYERS, forbidden_backoff_s=1.0)
    )
    assert await finish(task, clock, 1.0) == "audio"
    assert seen == list(PLAYERS) and clock.slept == [1.0]
    assert gate.state(CLASS_MEDIA) == STATE_CLOSED


async def test_a_rate_limit_is_not_retried():
    gate = make_gate(FakeClock())
    seen: list[str | None] = []

    async def fn():
        seen.append(current_player())
        raise YoutubeBlocked(REASON_RATE_LIMITED, 300, CLASS_METADATA)

    with pytest.raises(YoutubeBlocked):
        await gate.run(fn, classes=(CLASS_METADATA,), players=PLAYERS, forbidden_backoff_s=1.0)
    assert seen == ["web"] and gate.state(CLASS_METADATA) == STATE_OPEN


async def test_a_private_video_is_not_retried():
    gate = make_gate(FakeClock())
    seen: list[str | None] = []

    async def fn():
        seen.append(current_player())
        raise YoutubeVideoError(REASON_UNAVAILABLE, CLASS_MEDIA)

    with pytest.raises(YoutubeVideoError):
        await gate.run(fn, classes=(CLASS_MEDIA,), players=PLAYERS, forbidden_backoff_s=1.0)
    assert seen == ["web"]


async def test_the_last_error_is_raised():
    clock = RecordingClock()
    gate = make_gate(clock)

    async def fn():
        raise YoutubeVideoError(REASON_FORBIDDEN_MEDIA, CLASS_MEDIA)

    task = asyncio.create_task(
        gate.run(fn, classes=(CLASS_MEDIA,), players=PLAYERS, forbidden_backoff_s=1.0)
    )
    with pytest.raises(YoutubeVideoError) as info:
        await finish(task, clock, 1.0)
    assert info.value.reason == REASON_FORBIDDEN_MEDIA
    assert clock.slept == [1.0]


async def test_run_started_retries_only_before_the_transfer_starts():
    clock = RecordingClock()
    gate = make_gate(clock)
    seen: list[str | None] = []

    async def refused_then_ok(started):
        seen.append(current_player())
        if len(seen) == 1:
            raise YoutubeVideoError(REASON_FORBIDDEN_MEDIA, CLASS_MEDIA)
        started()
        return "audio"

    task = asyncio.create_task(
        gate.run_started(
            refused_then_ok, players=PLAYERS, forbidden_backoff_s=2.0, classes=(CLASS_MEDIA,)
        )
    )
    assert await finish(task, clock, 2.0) == "audio"
    assert seen == list(PLAYERS)

    seen.clear()

    async def fails_after_start(started):
        seen.append(current_player())
        started()
        raise YoutubeVideoError(REASON_FORBIDDEN_MEDIA, CLASS_MEDIA)

    task = asyncio.create_task(
        gate.run_started(
            fails_after_start, players=PLAYERS, forbidden_backoff_s=2.0, classes=(CLASS_MEDIA,)
        )
    )
    with pytest.raises(YoutubeVideoError):
        await finish(task, clock, 2.0)
    assert seen == ["web"] and clock.slept == [2.0]


async def test_cancel_during_the_backoff_frees_the_slot():
    clock = RecordingClock()
    gate = make_gate(clock)
    seen: list[str | None] = []

    async def fn():
        seen.append(current_player())
        raise YoutubeVideoError(REASON_FORBIDDEN_MEDIA, CLASS_MEDIA)

    task = asyncio.create_task(
        gate.run(fn, classes=(CLASS_MEDIA,), players=PLAYERS, forbidden_backoff_s=5.0)
    )
    await settle()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await settle()
    assert gate._in_use == 0 and seen == ["web"]


def test_with_player_client_merges_options():
    assert with_player_client({"quiet": True}) == {"quiet": True}
    token = CURRENT_PLAYER.set("web")
    try:
        assert with_player_client({"quiet": True}) == {
            "quiet": True,
            "extractor_args": {"youtube": {"player_client": ["web"]}},
        }
        opts = {
            "quiet": True,
            "extractor_args": {
                "youtube": {"player_client": ["ios"], "lang": ["en"]},
                "generic": {},
            },
        }
        assert with_player_client(opts) == {
            "quiet": True,
            "extractor_args": {
                "youtube": {"player_client": ["web"], "lang": ["en"]},
                "generic": {},
            },
        }
        assert opts["extractor_args"]["youtube"]["player_client"] == ["ios"]
    finally:
        CURRENT_PLAYER.reset(token)
    assert current_player() is None
