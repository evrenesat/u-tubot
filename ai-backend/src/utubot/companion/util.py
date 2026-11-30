"""Small helpers for the companion task lane: ULID ids and a few pure helpers.

Nothing here touches the database or the network, so the unit tests can call it directly.
"""

from __future__ import annotations

import os
import time

# IETF ULID base32 alphabet, without the ambiguous 0/O/1/I characters.
_ULID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_ULID_MASK = 0x1F
_TIMESTAMP_BITS = 48
_TIMESTAMP_CHARS = _TIMESTAMP_BITS // 5 + 1  # 10, top two bits of the first char stay zero
_RANDOM_CHARS = 16  # 80 bits of randomness


def _encode(value: int, chars: int) -> str:
    parts: list[str] = []
    for i in range(chars):
        shift = (chars - 1 - i) * 5
        parts.append(_ULID_ALPHABET[(value >> shift) & _ULID_MASK])
    return "".join(parts)


def ulid(now_ms: float | None = None) -> str:
    """A time-orderable 26-character id (ULID). Made by the sender, used as the idempotency key."""
    ms = int(now_ms * 1000) if now_ms is not None else int(time.time() * 1000)
    timestamp = _encode(ms & ((1 << _TIMESTAMP_BITS) - 1), _TIMESTAMP_CHARS)
    randomness = int.from_bytes(os.urandom(10), "big")
    return timestamp + _encode(randomness, _RANDOM_CHARS)


def _now_ms() -> float:
    return time.time() * 1000.0


now_ms = _now_ms


def backoff_s(attempt: int, *, base: float = 1.0, cap: float = 30.0) -> float:
    """A growing, capped delay before a transient retry (attempt is 1-based)."""
    return min(cap, base * (2 ** (attempt - 1)))


def truncate(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"
