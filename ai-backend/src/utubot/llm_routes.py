"""Measurement of the per-task LLM routes (`[llm.tasks.<name>]`): one row per routed call, and the last-day table the
admin page shows (calls, p50/p90 latency, tokens, the alias that answered, and how often a fallback answered).

A row records the alias that actually answered, whether it was a fallback, the prompt and completion tokens, the time to
the first token, the total time and the time the call queued for a slot. Only numbers are stored, never the prompt or
the answer."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .db import Database
from .feature import median_p90

WINDOW_S = 86400
PRIORITIES = ("interactive", "background")


class RouteUsage:
    def __init__(self, db: Database | None):
        self._db = db

    def record(
        self,
        route: str,
        alias: str,
        *,
        fallback_used: bool,
        ok: bool,
        priority: str,
        prompt_tokens: int,
        completion_tokens: int,
        ttft_ms: int | None,
        total_ms: int,
        queue_ms: int,
    ) -> None:
        if self._db is None:
            return
        self._db.execute(
            "INSERT INTO llm_route_calls(route,ts,alias,fallback_used,ok,priority,prompt_tokens,"
            "completion_tokens,ttft_ms,total_ms,queue_ms) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            [
                route,
                datetime.now(UTC).timestamp(),
                alias,
                int(fallback_used),
                int(ok),
                priority,
                int(prompt_tokens),
                int(completion_tokens),
                ttft_ms,
                int(total_ms),
                int(queue_ms),
            ],
        )

    def table(self, routes: list[str], now: float | None = None) -> dict[str, Any]:
        """One row per configured route for the last 24 hours (a route with no calls still appears, with zeros)."""
        now = datetime.now(UTC).timestamp() if now is None else now
        cutoff = now - WINDOW_S
        rows: list[dict[str, Any]] = []
        for name in routes:
            rows.append(self._route_row(name, cutoff))
        return {"window_hours": WINDOW_S // 3600, "routes": rows}

    def _route_row(self, name: str, cutoff: float) -> dict[str, Any]:
        empty = {
            "route": name,
            "calls": 0,
            "errors": 0,
            "fallbacks": 0,
            "p50_ms": None,
            "p90_ms": None,
            "ttft_p50_ms": None,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "aliases": {},
        }
        if self._db is None:
            return empty
        rows = self._db.all(
            "SELECT alias, fallback_used, ok, prompt_tokens, completion_tokens, ttft_ms, total_ms "
            "FROM llm_route_calls WHERE route=? AND ts>=?",
            [name, cutoff],
        )
        if not rows:
            return empty
        totals = [float(r["total_ms"]) for r in rows if r["ok"]]
        ttfts = [float(r["ttft_ms"]) for r in rows if r["ttft_ms"] is not None]
        aliases: dict[str, int] = {}
        for r in rows:
            if r["ok"]:
                aliases[r["alias"]] = aliases.get(r["alias"], 0) + 1
        p50, p90 = median_p90(totals)
        ttft_p50, _ = median_p90(ttfts)
        return {
            "route": name,
            "calls": len(rows),
            "errors": sum(1 for r in rows if not r["ok"]),
            "fallbacks": sum(1 for r in rows if r["fallback_used"]),
            "p50_ms": round(p50, 1) if p50 is not None else None,
            "p90_ms": round(p90, 1) if p90 is not None else None,
            "ttft_p50_ms": round(ttft_p50, 1) if ttft_p50 is not None else None,
            "prompt_tokens": sum(int(r["prompt_tokens"]) for r in rows),
            "completion_tokens": sum(int(r["completion_tokens"]) for r in rows),
            "aliases": aliases,
        }
