"""The conflict rule of a progress write, one condition flipped at a time (ai/CONTRACT.md, Films progress conflicts)."""

from __future__ import annotations

import pytest

from utubot.film_progress import Decision, Position, ProgressError, classify_write

MIN = 60_000
DURATION = 100 * MIN
BASE = 1_000_000
LATER = BASE + 1
SIDE = 20 * MIN


def stored(**kw):
    values = {"position_ms": SIDE, "duration_ms": DURATION, "updated_ms": LATER}
    values.update(kw)
    return Position(**values)


def incoming(**kw):
    values = {"position_ms": 50 * MIN, "duration_ms": DURATION, "updated_ms": LATER + 5}
    values.update(kw)
    return Position(**values)


def decide(stored_row=None, incoming_row=None, base=BASE, mode="ask"):
    return classify_write(stored_row or stored(), incoming_row or incoming(), base, mode)


def test_a_full_conflict_parks_in_ask_mode():
    assert decide() is Decision.PARK


def test_a_full_conflict_takes_the_larger_in_furthest_mode():
    assert decide(mode="furthest") is Decision.FURTHEST


def test_newest_mode_never_conflicts():
    assert decide(mode="newest") is Decision.OLD_RULE


def test_an_unknown_mode_is_refused():
    with pytest.raises(ProgressError):
        decide(mode="park")


@pytest.mark.parametrize(
    "case",
    [
        pytest.param({"base": 0}, id="no-base-known"),
        pytest.param({"base": None}, id="base-missing"),
        pytest.param({"base": -5}, id="negative-base"),
        pytest.param({"stored_row": stored(updated_ms=BASE)}, id="stored-not-changed-since-base"),
        pytest.param({"stored_row": stored(updated_ms=BASE - 1)}, id="stored-older-than-base"),
        pytest.param({"stored_row": stored(position_ms=29_999)}, id="stored-under-30s"),
        pytest.param({"incoming_row": incoming(position_ms=29_999)}, id="incoming-under-30s"),
        pytest.param({"stored_row": stored(position_ms=0)}, id="stored-zero"),
        pytest.param({"incoming_row": incoming(position_ms=SIDE + 59_999)}, id="gap-under-60s"),
        pytest.param({"incoming_row": incoming(position_ms=SIDE)}, id="same-position"),
        pytest.param({"stored_row": stored(removed=True)}, id="stored-is-removal"),
        pytest.param({"incoming_row": incoming(removed=True)}, id="incoming-is-removal"),
        pytest.param(
            {
                "stored_row": stored(position_ms=95 * MIN),
                "incoming_row": incoming(position_ms=99 * MIN),
            },
            id="both-watched",
        ),
    ],
)
def test_each_missing_condition_falls_back_to_the_old_rule(case):
    kwargs = {"mode": "ask"}
    kwargs.update(case)
    assert decide(**kwargs) is Decision.OLD_RULE


@pytest.mark.parametrize(
    "case",
    [
        pytest.param({"stored_row": stored(position_ms=30_000)}, id="stored-exactly-30s"),
        pytest.param({"incoming_row": incoming(position_ms=30_000)}, id="incoming-exactly-30s"),
        pytest.param({"incoming_row": incoming(position_ms=SIDE + 60_000)}, id="gap-exactly-60s"),
        pytest.param(
            {
                "stored_row": stored(position_ms=95 * MIN),
                "incoming_row": incoming(position_ms=30 * MIN),
            },
            id="one-watched-one-not",
        ),
        pytest.param({"stored_row": stored(updated_ms=BASE + 1)}, id="stored-one-ms-after-base"),
    ],
)
def test_each_boundary_that_is_inside_the_rule_still_conflicts(case):
    kwargs = {"mode": "ask"}
    kwargs.update(case)
    assert decide(**kwargs) is Decision.PARK


def test_a_watched_stored_row_against_an_unwatched_incoming_still_conflicts():
    assert decide(stored_row=stored(position_ms=95 * MIN)) is Decision.PARK


def test_the_fallback_is_the_same_in_furthest_mode():
    assert decide(base=0, mode="furthest") is Decision.OLD_RULE
    assert decide(stored_row=stored(updated_ms=BASE), mode="furthest") is Decision.OLD_RULE
