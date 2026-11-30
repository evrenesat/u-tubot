"""Cuts the server asks for by itself (UTB-521).

- A film's Trailer: the TV says a film's details opened (`POST /v1/videos/{id}/auto-cuts` with the
  release's facts); a per-user switch (`cuts.auto_trailer`, default on) decides, a film (never a
  series episode) gets one Trailer request per release.
- Channel rules: per channel, a list of cut presets (built-in or the viewer's own). A video of that
  channel seen in a feed answer (`POST /v1/assess`) or opened gets those cuts.

The backend keeps no list of a channel's uploads (it never polls YouTube), so a new video is found
when a device first shows it: the feed answer or the opened video. The age of a card is read from the
TV's "3 days ago" text when it is English; a card whose age cannot be read counts as new only when the
backend has never seen the video before.

Every request is a background cut: it waits behind every cut a viewer asked for (`CutService`), so a
viewer's own request is never stuck behind them. `auto_cut_log` keeps one row per (user, video,
preset), so a cut the viewer dismissed is not asked for again.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from .cuts import CUT_TRAILER_PRESET_ID, FILM_ONLY_PRESET_IDS, CutRefused
from .db import MAX_CHANNEL_ID_CHARS, MAX_CHANNEL_NAME_CHARS

log = logging.getLogger("utubot.autocuts")

REASON_TRAILER = "trailer"
REASON_CHANNEL = "channel"
SOURCE = "auto"
MAX_RULE_PRESETS = 12
KNOWN_CHANNELS_LIMIT = 300
SECONDS_PER_UNIT = {
    "second": 1,
    "minute": 60,
    "hour": 3600,
    "day": 86400,
    "week": 7 * 86400,
    "month": 30 * 86400,
    "year": 365 * 86400,
}
AGO_RE = re.compile(r"(\d+)\s+(second|minute|hour|day|week|month|year)s?\s+ago", re.IGNORECASE)
UPLOAD_DATE_RE = re.compile(r"^\d{8}$")
SECONDS_PER_HOUR = 3600
STORED_FACTS = ("title", "channel", "channel_id", "duration_s", "is_live")


def age_seconds(published: str | None, upload_date: str | None, now: float) -> float | None:
    """How old a card says its video is, None when it does not say in words this reads."""
    if upload_date and UPLOAD_DATE_RE.match(upload_date):
        try:
            stamp = time.mktime(time.strptime(upload_date, "%Y%m%d"))
        except (ValueError, OverflowError):
            stamp = None
        if stamp is not None:
            return max(0.0, now - stamp)
    found = AGO_RE.search(published or "")
    if found:
        return int(found.group(1)) * SECONDS_PER_UNIT[found.group(2).lower()]
    return None


class AutoCuts:
    def __init__(self, svc: Any):
        self.svc = svc

    @property
    def cfg(self):
        return self.svc.cfg.cuts.auto

    @property
    def cuts(self):
        return self.svc.cuts

    @property
    def db(self):
        return self.svc.db

    # ---- the switch -----------------------------------------------------------------------------

    def trailer_enabled(self, user: str) -> bool:
        """The viewer's `cuts.auto_trailer` setting (default on)."""
        try:
            layer = self.svc.device_settings.user_layer(user)
            return bool(layer["cuts.auto_trailer"]["v"])
        except Exception:
            log.warning("auto trailer switch unreadable; using the default", exc_info=True)
            return True

    # ---- channel rules --------------------------------------------------------------------------

    def rules(self, user: str) -> list[dict[str, Any]]:
        rows = self.db.all(
            "SELECT channel_id, channel_name, presets, updated_at FROM auto_cut_channels"
            " WHERE user=?",
            [user],
        )
        out = [
            {
                "channel_id": r["channel_id"],
                "channel_name": r["channel_name"],
                "presets": json.loads(r["presets"]),
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]
        return sorted(out, key=lambda r: ((r["channel_name"] or "").lower(), r["channel_id"]))

    def rule_presets(self, user: str, channel_id: str | None) -> list[str]:
        if not channel_id:
            return []
        row = self.db.one(
            "SELECT presets FROM auto_cut_channels WHERE user=? AND channel_id=?",
            [user, channel_id],
        )
        return json.loads(row["presets"]) if row else []

    def note_channel(self, user: str, channel_id: str | None, channel_name: str | None) -> None:
        """A device showed a video of this channel: the web page can offer it for a rule."""
        channel_id = (channel_id or "").strip()
        if not channel_id or len(channel_id) > MAX_CHANNEL_ID_CHARS:
            return
        name = " ".join((channel_name or "").split())[:MAX_CHANNEL_NAME_CHARS] or None
        self.db.execute(
            "INSERT INTO auto_cut_seen_channels(user,channel_id,channel_name,seen_at) VALUES(?,?,?,?)"
            " ON CONFLICT(user,channel_id) DO UPDATE SET"
            " channel_name=COALESCE(excluded.channel_name, channel_name), seen_at=excluded.seen_at",
            [user, channel_id, name, time.time()],
        )

    def known_channels(self, user: str) -> list[dict[str, Any]]:
        """Channels this viewer's devices showed or cut, newest first, that have no rule yet: what
        the web page offers when a rule is added."""
        ruled = {r["channel_id"] for r in self.rules(user)}
        rows = self.db.all(
            "SELECT channel_id, channel_name FROM auto_cut_seen_channels WHERE user=?"
            " ORDER BY seen_at DESC LIMIT ?",
            [user, KNOWN_CHANNELS_LIMIT],
        )
        out = {
            r["channel_id"]: {"channel_id": r["channel_id"], "channel_name": r["channel_name"]}
            for r in rows
        }
        for row in self.cuts.channel_modes(user):
            out.setdefault(
                row["channel_id"],
                {"channel_id": row["channel_id"], "channel_name": row["channel_name"]},
            )
        return [c for cid, c in out.items() if cid not in ruled]

    def available_presets(self, user: str) -> list[dict[str, str]]:
        """The presets a channel rule may name: the built-in YouTube ones and the viewer's own."""
        return [
            {"id": p.id, "label": p.label}
            for p in self.cuts.presets(user)
            if p.id not in FILM_ONLY_PRESET_IDS
        ]

    def set_rule(
        self, user: str, channel_id: str, presets: list[str], channel_name: str | None = None
    ) -> dict[str, Any]:
        channel_id = (channel_id or "").strip()
        if not channel_id or len(channel_id) > MAX_CHANNEL_ID_CHARS:
            raise CutRefused("A channel id is required.", status=400)
        known = {p["id"] for p in self.available_presets(user)}
        clean: list[str] = []
        for preset in presets:
            if preset not in known:
                raise CutRefused(f"Unknown cut preset {preset}.", status=400)
            if preset not in clean:
                clean.append(preset)
        if len(clean) > MAX_RULE_PRESETS:
            raise CutRefused(
                f"A channel rule names at most {MAX_RULE_PRESETS} presets.", status=400
            )
        if not clean:
            self.clear_rule(user, channel_id)
            return {"channel_id": channel_id, "channel_name": channel_name, "presets": []}
        name = " ".join((channel_name or "").split())[:MAX_CHANNEL_NAME_CHARS] or None
        if name is None:
            row = self.db.one(
                "SELECT channel_name FROM auto_cut_channels WHERE user=? AND channel_id=?",
                [user, channel_id],
            )
            name = row["channel_name"] if row else None
        now = time.time()
        self.db.execute(
            "INSERT INTO auto_cut_channels(user,channel_id,channel_name,presets,updated_at)"
            " VALUES(?,?,?,?,?) ON CONFLICT(user,channel_id) DO UPDATE SET"
            " channel_name=excluded.channel_name, presets=excluded.presets,"
            " updated_at=excluded.updated_at",
            [user, channel_id, name, json.dumps(clean), now],
        )
        return {
            "channel_id": channel_id,
            "channel_name": name,
            "presets": clean,
            "updated_at": now,
        }

    def clear_rule(self, user: str, channel_id: str) -> bool:
        return (
            self.db.execute_rc(
                "DELETE FROM auto_cut_channels WHERE user=? AND channel_id=?", [user, channel_id]
            )
            > 0
        )

    # ---- asking ---------------------------------------------------------------------------------

    def _claim(self, user: str, video_id: str, preset_id: str, reason: str) -> bool:
        """True once per (user, video, preset): the row is the record that it was asked for."""
        return (
            self.db.execute_rc(
                "INSERT OR IGNORE INTO auto_cut_log(user,video_id,preset_id,reason,created_at)"
                " VALUES(?,?,?,?,?)",
                [user, video_id, preset_id, reason, time.time()],
            )
            > 0
        )

    def _release_claim(self, user: str, video_id: str, preset_id: str) -> None:
        self.db.execute(
            "DELETE FROM auto_cut_log WHERE user=? AND video_id=? AND preset_id=?",
            [user, video_id, preset_id],
        )

    def _exists(self, user: str, video_id: str, preset_id: str) -> bool:
        """The viewer already has this cut asked for, building or ready."""
        row = self.db.one(
            "SELECT 1 FROM cut_requests WHERE user=? AND video_id=? AND preset_id=?"
            " AND state IN ('building','needs_transcript','ready') LIMIT 1",
            [user, video_id, preset_id],
        )
        return row is not None

    def _ask(self, user: str, video_id: str, preset_id: str, reason: str) -> dict[str, Any] | None:
        if not self.cuts.configured or not self.cfg.enabled:
            return None
        if self.cuts.background_count(user) >= self.cfg.max_pending_per_user:
            return None
        if self._exists(user, video_id, preset_id):
            self._claim(user, video_id, preset_id, reason)
            return None
        if not self._claim(user, video_id, preset_id, reason):
            return None
        try:
            row = self.cuts.create(
                user,
                video_id,
                source=SOURCE,
                preset=preset_id,
                mode="quick",
                background=True,
            )
        except CutRefused as exc:
            log.info("auto cut %s of %s not queued: %s", preset_id, video_id, exc.message)
            self._release_claim(user, video_id, preset_id)
            return None
        self.db.execute(
            "UPDATE auto_cut_log SET request_id=? WHERE user=? AND video_id=? AND preset_id=?",
            [row["id"], user, video_id, preset_id],
        )
        return {"preset": preset_id, "request_id": row["id"], "state": row["state"]}

    def for_film(self, user: str, video_id: str) -> dict[str, Any]:
        """A film's details opened: its Trailer, once per release. Series are left alone."""
        film = self.cuts.film(video_id)
        if film is None:
            return {"requested": [], "reason": "not a film"}
        if film.season is not None or film.episode is not None:
            return {"requested": [], "reason": "series"}
        if not self.trailer_enabled(user):
            return {"requested": [], "reason": "off"}
        asked = self._ask(user, video_id, CUT_TRAILER_PRESET_ID, REASON_TRAILER)
        return {"requested": [asked] if asked else [], "reason": "ok"}

    def for_video(
        self,
        user: str,
        video_id: str,
        meta: dict[str, Any],
        *,
        seen_before: bool,
        budget: int | None = None,
    ) -> list[dict[str, Any]]:
        """A YouTube video a device showed or opened: the cuts its channel's rule names."""
        self.note_channel(user, meta.get("channel_id"), meta.get("channel"))
        presets = self.rule_presets(user, meta.get("channel_id"))
        if not presets:
            return []
        if meta.get("is_short") or meta.get("is_live"):
            return []
        duration = meta.get("duration_s")
        if duration and duration > self.cfg.max_duration_s:
            return []
        age = age_seconds(meta.get("published"), meta.get("upload_date"), time.time())
        if age is None:
            if seen_before:
                return []
        elif age > self.cfg.max_age_h * SECONDS_PER_HOUR:
            return []
        known = {p["id"] for p in self.available_presets(user)}
        facts = {k: meta[k] for k in STORED_FACTS if meta.get(k) is not None}
        if facts:
            self.svc.transcripts.store_meta(video_id, facts)
        asked = []
        for preset_id in presets:
            if preset_id not in known:
                continue
            if budget is not None and len(asked) >= budget:
                break
            got = self._ask(user, video_id, preset_id, REASON_CHANNEL)
            if got:
                asked.append(got)
        return asked

    def seen(self, video_id: str) -> bool:
        return self.svc.transcripts.cached_meta(video_id) is not None

    def for_feed(self, user: str, videos: list[Any]) -> list[dict[str, Any]]:
        """The videos of a feed answer: new ones of a channel with a rule get its cuts."""
        for video in videos:
            self.note_channel(user, video.channel_id, video.channel)
        if not self.cfg.enabled or not self.rules(user):
            return []
        asked: list[dict[str, Any]] = []
        for video in videos:
            left = self.cfg.max_per_request - len(asked)
            if left <= 0:
                break
            meta = video.model_dump(exclude_none=True)
            got = self.for_video(
                user, video.video_id, meta, seen_before=self.seen(video.video_id), budget=left
            )
            for item in got:
                asked.append({"video_id": video.video_id, **item})
        return asked
