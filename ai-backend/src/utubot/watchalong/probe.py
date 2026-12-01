"""The prompt-cache probe: does a model alias remember the earlier part of a prompt, and how fast is it then?

The same prefix is sent twice, then once with a short extension, each with a one-token answer. An alias is
`cache_capable` when the second call reports cached tokens or its time to first token is under `cache_ttft_ratio`
of the first. The automatic strategy choice reads the stored result (`ai/CONTRACT.md`, "Watch along")."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..config import Config
from ..db import Database
from ..llm import Measured
from .engine import Engine
from .roles import Resolved

FILLER = "The harbour lights came on one by one while the ferry crossed, and nobody on deck said a word about the weather. "
PROBE_QUESTION = "Reply with the single word: ok"
PURPOSE = "probe"


@dataclass(frozen=True)
class ProbeResult:
    alias: str
    cache_capable: bool
    ttft_cold_ms: int | None
    ttft_warm_ms: int | None
    ttft_extended_ms: int | None
    cached_tokens: int
    probed_at: float

    def view(self) -> dict[str, Any]:
        return {
            "alias": self.alias,
            "cache_capable": self.cache_capable,
            "ttft_cold_ms": self.ttft_cold_ms,
            "ttft_warm_ms": self.ttft_warm_ms,
            "ttft_extended_ms": self.ttft_extended_ms,
            "cached_tokens": self.cached_tokens,
            "probed_at": self.probed_at,
        }


def filler_text(tokens: int, chars_per_token: float) -> str:
    chars = int(tokens * chars_per_token)
    return (FILLER * (chars // len(FILLER) + 1))[:chars]


def judge(first: Measured, second: Measured, ratio: float) -> bool:
    if second.cached_tokens > 0:
        return True
    if first.ttft_ms and second.ttft_ms is not None:
        return second.ttft_ms < ratio * first.ttft_ms
    return False


class Prober:
    def __init__(self, cfg: Config, db: Database, engine: Engine, clock):
        self.cfg, self.db, self.engine, self.clock = cfg, db, engine, clock

    def stored(self, alias: str) -> ProbeResult | None:
        row = self.db.one("SELECT * FROM alias_probes WHERE alias=?", [alias])
        if row is None:
            return None
        return ProbeResult(
            alias,
            bool(row["cache_capable"]),
            row["ttft_cold_ms"],
            row["ttft_warm_ms"],
            row["ttft_extended_ms"],
            int(row["cached_tokens"]),
            float(row["probed_at"]),
        )

    def fresh(self, alias: str) -> ProbeResult | None:
        found = self.stored(alias)
        if found and self.clock() - found.probed_at < self.cfg.watchalong.probe_max_age_s:
            return found
        return None

    async def run(self, resolved: Resolved, user: str, room_session_id: str = "") -> ProbeResult:
        wa = self.cfg.watchalong
        base = filler_text(wa.probe_tokens, wa.chars_per_token)
        extra = filler_text(wa.probe_extra_tokens, wa.chars_per_token).replace("harbour", "river")

        async def once(body: str) -> Measured:
            return await self.engine.call(
                resolved,
                [
                    {"role": "system", "content": "You are a test."},
                    {"role": "user", "content": body + "\n\n" + PROBE_QUESTION},
                ],
                user=user,
                room_session_id=room_session_id,
                purpose=PURPOSE,
                max_tokens=1,
            )

        cold = await once(base)
        warm = await once(base)
        extended = await once(base + "\n" + extra)
        result = ProbeResult(
            resolved.alias,
            judge(cold, warm, wa.cache_ttft_ratio),
            cold.ttft_ms,
            warm.ttft_ms,
            extended.ttft_ms,
            warm.cached_tokens,
            self.clock(),
        )
        self.db.execute(
            "INSERT INTO alias_probes(alias,cache_capable,ttft_cold_ms,ttft_warm_ms,ttft_extended_ms,cached_tokens,"
            "probed_at) VALUES(?,?,?,?,?,?,?) ON CONFLICT(alias) DO UPDATE SET cache_capable=excluded.cache_capable,"
            " ttft_cold_ms=excluded.ttft_cold_ms, ttft_warm_ms=excluded.ttft_warm_ms,"
            " ttft_extended_ms=excluded.ttft_extended_ms, cached_tokens=excluded.cached_tokens,"
            " probed_at=excluded.probed_at",
            [
                result.alias,
                int(result.cache_capable),
                result.ttft_cold_ms,
                result.ttft_warm_ms,
                result.ttft_extended_ms,
                result.cached_tokens,
                result.probed_at,
            ],
        )
        return result


def choose_strategy(result: ProbeResult | None, live_ttft_ms: int) -> tuple[str, str]:
    """`(strategy, why)` for `auto`: live when the alias caches prompts and answers fast on a warm prefix."""
    if result is None:
        return "live", "not measured yet: live until the probe finishes"
    warm = result.ttft_extended_ms if result.ttft_extended_ms is not None else result.ttft_warm_ms
    if result.cache_capable and warm is None:
        return "live", "the talker model reports cached prompt tokens"
    if result.cache_capable and warm is not None and warm < live_ttft_ms:
        return (
            "live",
            f"the talker model remembers prompts (first token {warm} ms on a warm prefix)",
        )
    if not result.cache_capable:
        return "prewatch", "the talker model does not remember prompts, so pre-watch"
    return (
        "prewatch",
        f"first token on a warm prefix takes {warm} ms (limit {live_ttft_ms} ms), so pre-watch",
    )
