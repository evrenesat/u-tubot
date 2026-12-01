"""Building a screen/context snapshot for a task (ai/COMPANION_PLAN.md, section 7).

The TV app owns the screen; it hands this module small, already-collected pieces (what is on screen,
the focused item, the visible items, the search, the playback state, the recent history) and this
caps them to the configured limits and records what it left out. It is a pure function of those pieces
so it can be unit-tested without a phone or a TV. Nothing here reads the screen or a microphone.
"""

from __future__ import annotations

from typing import Any

from . import models as m
from .models import ContextSnapshot, Cut, Item, Playback, Recent, Screen, Search


def build_snapshot(
    *,
    device_id: str,
    app_version: str,
    taken_at_ms: float,
    screen: str,
    section: str = "",
    focused: dict[str, Any] | None = None,
    visible: list[dict[str, Any]] | None = None,
    search: dict[str, Any] | None = None,
    playback: dict[str, Any] | None = None,
    recent: list[dict[str, Any]] | None = None,
    recent_searches: list[str] | None = None,
    allow_frame: bool = False,
    allow_history: bool = False,
    max_visible: int = 24,
    max_recent: int = 12,
    max_recent_searches: int = 12,
) -> ContextSnapshot:
    omitted: list[str] = []

    vis = (visible or [])[:max_visible]
    if visible and len(visible) > max_visible:
        omitted.append(f"visible:truncated_to_{max_visible}")

    rec = (recent or [])[:max_recent]
    if recent and len(recent) > max_recent:
        omitted.append(f"recent:truncated_to_{max_recent}")

    searches = (list(dict.fromkeys(recent_searches or [])))[:max_recent_searches]

    def item(row: dict[str, Any]) -> Item:
        return Item(
            kind=(row.get("kind") or "")[:32],
            id=(row.get("id") or "")[:120],
            title=(row.get("title") or "")[:500],
            channel_or_year=(row.get("channel") or row.get("year") or "")[:200],
            row_title=(row.get("row") or "")[:200],
            index=int((row.get("index") or 0) or 0),
        )

    cut = (playback or {}).get("cut") or {}
    snap = ContextSnapshot(
        device_id=device_id[:64],
        taken_at_ms=taken_at_ms,
        app_version=app_version[:32],
        screen=Screen(kind=screen[:32], section=section[:120]),
        focused=item(focused or {}),
        visible=[item(r) for r in vis],
        search=Search(
            text=((search or {}).get("text") or "")[:300],
            mode=((search or {}).get("mode") or "")[:24],
            result_count=int((search or {}).get("result_count", 0) or 0),
        ),
        playback=Playback(
            source=((playback or {}).get("source") or "")[:24],
            id=((playback or {}).get("id") or "")[:120],
            title=((playback or {}).get("title") or "")[:500],
            channel=((playback or {}).get("channel") or "")[:200],
            duration_s=int((playback or {}).get("duration_s", 0) or 0),
            position_s=int((playback or {}).get("position_s", 0) or 0),
            playing=bool((playback or {}).get("playing", False)),
            rate=float((playback or {}).get("rate", 1.0) or 1.0),
            cut=Cut(
                active=bool(cut.get("active", False)),
                label=(cut.get("label") or "")[:200],
                part=int(cut.get("part", 0) or 0),
                parts=list(cut.get("parts", [])),
            ),
            captions_track=((playback or {}).get("captions_track") or "")[:64],
        ),
        recent=[
            Recent(
                id=(r.get("id") or "")[:120],
                kind=(r.get("kind") or "")[:32],
                title=(r.get("title") or "")[:500],
                position_s=int(r.get("position_s", 0) or 0),
                finished=bool(r.get("finished", False)),
            )
            for r in rec
        ],
        recent_searches=searches,
        omitted=omitted,
    )
    if not allow_frame:
        omitted.append("frame:not_allowed")
    if not allow_history:
        omitted.append("history:consent_off")
    return snap


def snapshot_bytes(snap: ContextSnapshot) -> int:
    import json

    return len(json.dumps(snap.model_dump(), ensure_ascii=False).encode("utf-8"))
