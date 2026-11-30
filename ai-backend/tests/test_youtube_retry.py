"""A player-client refusal (HTTP 403) is retried with the next player client by the gate: each
attempt is its own paced slot, the wait between them is the configured backoff, and the breaker is
told only once, on the final outcome. A non-refusal (a rate limit, a removed video) is not retried.
"""

from __future__ import annotations

import asyncio

import pytest

from tests.fakes import FakeClock, settle
from utubot.config import YoutubeConfig
from utubot.db import Database
from utubot.youtube import (
    CLASS_MEDIA,
    CLASS_METADATA,
    REASON_FORBIDDEN,
    REASON_FORBIDDEN_MEDIA,
    REASON_RATE_LIMITED,
    STATE_CLOSED,
    STATE_HALF_OPEN,
    STATE_OPEN,
    YoutubeBlocked,
    YoutubeGate,
    YoutubeVideoError,
)


def make_gate(clock: FakeClock | None = None, **kw) -> YoutubeGate:
    clock = clock or FakeClock()
    cfg = YoutubeConfig(**{"min_interval_s": 0.0, "jitter_s": 0.0, **kw})
    return YoutubeGate(cfg, Database(":memory:"), clock, lambda: 0.0)


def forbidden_metadata() -> YoutubeBlocked:
    return YoutubeBlocked(REASON_FORBIDDEN, 100, CLASS_METADATA)


async def test_a_forbidden_metadata_call_is_retried_with_the_next_player():
    gate = make_gate()
    tried: list[str] = []

    async def fn(player: str | None):
        tried.append(player)
        if player == "web":
            raise forbidden_metadata()
        return "ok"

    assert await gate.run(fn, players=["web", "android"]) == "ok"
    assert tried == ["web", "android"]


async def test_a_non_forbidden_error_is_raised_without_a_retry():
    gate = make_gate()
    tried: list[str] = []

    async def fn(player: str | None):
        tried.append(player)
        raise YoutubeBlocked(REASON_RATE_LIMITED, 100, CLASS_METADATA)

    with pytest.raises(YoutubeBlocked):
        await gate.run(fn, players=["web", "android"])
    assert tried == ["web"]  # only the first player was tried


async def test_the_last_forbidden_player_fails_the_call():
    gate = make_gate()
    tried: list[str] = []

    async def fn(player: str | None):
        tried.append(player)
        raise forbidden_metadata()

    with pytest.raises(YoutubeBlocked):
        await gate.run(fn, players=["web", "android"])
    assert tried == ["web", "android"]  # every player was tried


async def test_the_backoff_is_waited_between_the_players():
    clock = FakeClock()
    gate = make_gate(clock)
    ran: list[str] = []
    first = asyncio.Event()

    async def fn(player: str | None):
        ran.append(player)
        if player == "web":
            first.set()
            raise forbidden_metadata()
        return "ok"

    task = asyncio.create_task(gate.run(fn, players=["web", "android"], forbidden_backoff_s=5.0))
    await asyncio.wait_for(first.wait(), 5)
    assert ran == ["web"]  # the second player waits out the backoff before it runs
    assert not task.done()
    await clock.advance(5.0)
    assert await asyncio.wait_for(task, 5) == "ok"
    assert ran == ["web", "android"]


async def test_each_player_attempt_is_its_own_paced_slot():
    clock = FakeClock()
    gate = make_gate(clock, min_interval_s=10.0)
    starts: list[float] = []

    async def fn(player: str | None):
        starts.append(clock.now())
        if player == "web":
            raise forbidden_metadata()
        return "ok"

    task = asyncio.create_task(gate.run(fn, players=["web", "android"], forbidden_backoff_s=0.0))
    await settle()
    assert len(starts) == 1  # the retry waits for the next paced slot, not just the backoff
    assert not task.done()

    await clock.advance(10.0)
    assert await asyncio.wait_for(task, 5) == "ok"
    assert starts[1] - starts[0] == pytest.approx(10.0)


async def test_the_breaker_is_told_once_on_the_final_outcome():
    clock = FakeClock()
    gate = make_gate(clock)

    async def fn(player: str | None):
        raise forbidden_metadata()

    with pytest.raises(YoutubeBlocked) as exc:
        await gate.run(fn, players=["web", "android"], forbidden_backoff_s=0.0)
    # told once, so the cooldown is the single retry hint, not escalated per attempt
    assert gate.cooldown_remaining(CLASS_METADATA) == pytest.approx(100)
    assert exc.value.retry_after_s == pytest.approx(100)
    assert gate.state(CLASS_METADATA) == STATE_OPEN


async def test_a_successful_retry_closes_the_class_it_answered():
    clock = FakeClock()
    gate = make_gate(clock)
    gate.report_block(REASON_RATE_LIMITED, 20, CLASS_METADATA)
    await clock.advance(21)
    assert gate.state(CLASS_METADATA) == STATE_HALF_OPEN

    async def fn(player: str | None):
        if player == "web":
            raise forbidden_metadata()
        return "ok"

    await gate.run(fn, players=["web", "android"], classes=(CLASS_METADATA,))
    assert gate.state(CLASS_METADATA) == STATE_CLOSED


async def test_a_refused_media_download_is_retried_via_run_started():
    gate = make_gate()
    tried: list[str] = []
    started: list[str] = []

    async def fn(start, player: str | None):
        tried.append(player)
        if player == "web":
            raise YoutubeVideoError(REASON_FORBIDDEN_MEDIA, CLASS_MEDIA)
        started.append(player)
        start()
        return "audio"

    assert await gate.run_started(fn, players=["web", "android"]) == "audio"
    assert tried == ["web", "android"]
    assert started == ["android"]  # only the client that began the transfer is told


async def test_a_media_forbidden_refusal_never_opens_the_breaker():
    gate = make_gate()

    async def fn(start, player: str | None):
        raise YoutubeVideoError(REASON_FORBIDDEN_MEDIA, CLASS_MEDIA)

    with pytest.raises(YoutubeVideoError):
        await gate.run_started(fn, players=["web", "android"])
    assert gate.healthy(CLASS_MEDIA)  # a per-video refusal never opens the breaker


def test_classifiers_tag_a_forbidden_metadata_call_and_a_refused_media_call():
    from utubot.youtube import classify_failure

    blocked = classify_failure(Exception("HTTP Error 403: Forbidden"), 60.0)
    assert isinstance(blocked, YoutubeBlocked) and blocked.reason == REASON_FORBIDDEN
    refused = classify_failure(
        Exception("HTTP Error 403: Forbidden"), 60.0, media=True, klass=CLASS_MEDIA
    )
    assert isinstance(refused, YoutubeVideoError) and refused.reason == REASON_FORBIDDEN_MEDIA
