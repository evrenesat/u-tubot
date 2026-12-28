"""The taste profile: what the user has been watching, precomputed on the server for the agents.

Inputs are the server's own records per user: film progress (positions, finished, removals, devices), film states
(watched, liked, disliked, want to watch), and the Stremio library import (``films_library``, source ``stremio``, used
only for a title the server has no record of: the server's own data wins). Counting and recency weighting only: a
title's weight halves every ``half_life_days``.

The result is a JSON document (``profile``) and a short plain-text brief (``brief``, at most ``brief_max_chars``).
Both are stored in ``taste_profiles`` by ``TasteService.recompute``, never on a request path. A request only reads the
stored brief, and only for a question where taste matters (``wants_taste``) and only when the writer is a local model
(``TasteService.brief_for``). Exclusions (titles, channels) and the switch are the user's, via ``/v1/me/taste``.

The profile is personal data: it is logged only as counts, never in full.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from .config import Config, TasteConfig
from .db import Database
from .film_progress import STREMIO_DEVICE, WATCHED_SHARE
from .film_states import DISLIKED, LIKED, WATCHED
from .llm import LLMError
from .userproviders import USER_PROVIDER

TASTE_VERSION = 1
MS_PER_S = 1000
DAY_MS = 24 * 3600 * MS_PER_S
PART_NIGHT, PART_MORNING, PART_AFTERNOON, PART_EVENING = "night", "morning", "afternoon", "evening"
HOUR_PARTS = (
    (0, 6, PART_NIGHT),
    (6, 12, PART_MORNING),
    (12, 18, PART_AFTERNOON),
    (18, 24, PART_EVENING),
)
DEVICE_TV, DEVICE_PHONE, DEVICE_STREMIO = "tv", "phone", "stremio"
PHONE_HINTS = ("phone", "web", "browser", "mobile", "tablet")
MOVIE, SERIES = "movie", "series"
# Classes from the planner that say whether a question is about taste (the rule checks cue words first).
TASTE_CLASSES = frozenset({"recommendation", "taste", "choice"})
SCENE_CLASSES = frozenset({"scene", "factual", "visual"})
EXCLUDE_TITLE, EXCLUDE_CHANNEL = "title", "channel"
EXCLUDE_KINDS = (EXCLUDE_TITLE, EXCLUDE_CHANNEL)


@dataclass
class Inputs:
    """What the compute reads, as plain records, so the rules are testable without a database."""

    progress: list[dict[str, Any]] = field(default_factory=list)
    states: list[dict[str, Any]] = field(default_factory=list)
    titles: dict[str, dict[str, Any]] = field(default_factory=dict)
    genres: dict[str, list[str]] = field(default_factory=dict)
    languages: dict[str, list[str]] = field(default_factory=dict)
    stremio: list[dict[str, Any]] = field(default_factory=list)
    excluded_titles: set[str] = field(default_factory=set)


def weight_of(age_ms: int, half_life_days: float) -> float:
    return 0.5 ** (max(age_ms, 0) / (half_life_days * DAY_MS))


def device_of(device: str) -> str:
    text = (device or "").casefold()
    if text == STREMIO_DEVICE.casefold():
        return DEVICE_STREMIO
    if any(hint in text for hint in PHONE_HINTS):
        return DEVICE_PHONE
    return DEVICE_TV


def part_of(ms: int, offset_min: int) -> str:
    hour = int((ms // MS_PER_S + offset_min * 60) // 3600) % 24
    for low, high, name in HOUR_PARTS:
        if low <= hour < high:
            return name
    return PART_NIGHT


def _name(titles: dict[str, dict[str, Any]], title_id: str) -> str:
    return str((titles.get(title_id) or {}).get("name") or title_id)


def _top(counter: Counter, limit: int) -> list[dict[str, Any]]:
    total = sum(counter.values()) or 1
    return [
        {"name": name, "share": round(count / total, 2)}
        for name, count in counter.most_common(limit)
    ]


def _events(
    inputs: Inputs, cfg: TasteConfig, now_ms: int, titles: dict[str, dict[str, Any]]
) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """One record per title: the last time it was touched, whether it was finished, and the episodes finished."""
    per: dict[str, dict[str, Any]] = {}
    counts = {"progress": 0, "states": 0, "stremio": 0}

    def slot(title_id: str, kind: str) -> dict[str, Any]:
        entry = per.setdefault(
            title_id,
            {
                "title_id": title_id,
                "kind": kind,
                "last_ms": 0,
                "finished": False,
                "episodes": 0,
                "progress": None,
                "liked": None,
                "disliked": None,
                "devices": Counter(),
                "hours": [],
            },
        )
        if kind == SERIES:
            entry["kind"] = SERIES
        return entry

    progress_ids: set[str] = set()
    state_ids: set[str] = {row["title_id"] for row in inputs.states}
    watched_states: set[str] = set()
    for row in inputs.progress:
        if row.get("removed"):
            continue
        title_id = row["title_id"]
        progress_ids.add(title_id)
        counts["progress"] += 1
        kind = SERIES if row.get("type") == SERIES else MOVIE
        entry = slot(title_id, kind)
        updated = int(row.get("updated_ms") or 0)
        entry["last_ms"] = max(entry["last_ms"], updated)
        entry["devices"][device_of(row.get("device", ""))] += 1
        if updated:
            entry["hours"].append(updated)
        duration = int(row.get("duration_ms") or 0)
        position = int(row.get("position_ms") or 0)
        done = duration > 0 and position >= duration * WATCHED_SHARE
        if kind == MOVIE and done:
            entry["finished"] = True
            entry["finished_ms"] = max(entry.get("finished_ms", 0), updated)
        current = entry["progress"]
        if current is None or updated >= current["updated_ms"]:
            entry["progress"] = {
                "season": row.get("season"),
                "episode": row.get("episode"),
                "position_ms": position,
                "duration_ms": duration,
                "updated_ms": updated,
                "done": done,
            }
        if row.get("name"):
            titles.setdefault(title_id, {"name": row["name"], "type": kind})

    for row in inputs.states:
        title_id = row["title_id"]
        state, on = row["state"], bool(row.get("value"))
        changed = int(row.get("changed_ms") or 0)
        if state == WATCHED:
            watched_states.add(title_id)
        if state == WATCHED and on:
            counts["states"] += 1
            kind = SERIES if row.get("video_id") else MOVIE
            entry = slot(title_id, kind)
            entry["last_ms"] = max(entry["last_ms"], changed)
            if row.get("video_id"):
                entry["episodes"] += 1
                entry["finished_ms"] = max(entry.get("finished_ms", 0), changed)
            else:
                entry["finished"] = True
                entry["finished_ms"] = max(entry.get("finished_ms", 0), changed)
        elif state in (LIKED, DISLIKED) and on:
            counts["states"] += 1
            kind = SERIES if (titles.get(title_id) or {}).get("type") == SERIES else MOVIE
            entry = slot(title_id, kind)
            entry[state] = changed
            entry["last_ms"] = max(entry["last_ms"], changed)

    for item in inputs.stremio:
        title_id = item.get("title_id") or item.get("id")
        if not title_id or title_id in progress_ids or title_id in state_ids:
            continue
        counts["stremio"] += 1
        kind = SERIES if item.get("type") == SERIES else MOVIE
        entry = slot(title_id, kind)
        at = int(item.get("last_watched_ms") or 0)
        entry["last_ms"] = max(entry["last_ms"], at)
        entry["devices"][DEVICE_STREMIO] += 1
        if item.get("watched") and kind == MOVIE and title_id not in watched_states:
            entry["finished"] = True
            entry["finished_ms"] = at
        if item.get("name"):
            titles.setdefault(title_id, {"name": item["name"], "type": kind})
    return per, counts


def compute(inputs: Inputs, cfg: TasteConfig, now_ms: int, offset_min: int = 0) -> dict[str, Any]:
    """The profile document. Pure: the same inputs and clock give the same answer."""
    titles = dict(inputs.titles)
    per, counts = _events(inputs, cfg, now_ms, titles)
    window_ms = int(cfg.window_days * DAY_MS)
    trend_ms = int(cfg.trend_days * DAY_MS)
    abandon_ms = int(cfg.abandon_days * DAY_MS)
    excluded = inputs.excluded_titles
    live = {
        tid: e
        for tid, e in per.items()
        if tid not in excluded and e["last_ms"] >= now_ms - window_ms
    }

    genres: Counter = Counter()
    kinds: Counter = Counter()
    languages: Counter = Counter()
    for tid, entry in live.items():
        weight = weight_of(now_ms - entry["last_ms"], cfg.half_life_days)
        kinds[entry["kind"]] += weight
        for genre in inputs.genres.get(tid, []):
            genres[genre] += weight
        for lang in inputs.languages.get(tid, []):
            languages[lang] += weight

    in_progress = []
    abandoned = []
    for tid, entry in live.items():
        progress = entry["progress"]
        if entry["kind"] == SERIES and progress and not progress["done"]:
            pct = (
                progress["position_ms"] / progress["duration_ms"]
                if progress["duration_ms"]
                else 0.0
            )
            in_progress.append(
                {
                    "title_id": tid,
                    "name": _name(titles, tid),
                    "season": progress["season"],
                    "episode": progress["episode"],
                    "share": round(min(pct, 1.0), 2),
                    "updated_ms": progress["updated_ms"],
                }
            )
        listed = entry["kind"] == SERIES and progress and not progress["done"]
        stopped = not listed and _stopped_early(entry, now_ms, abandon_ms, cfg)
        if stopped:
            abandoned.append({"title_id": tid, "name": _name(titles, tid), "kind": entry["kind"]})
    in_progress.sort(key=lambda row: -row["updated_ms"])

    finished = [
        tid
        for tid, entry in per.items()
        if tid not in excluded
        and entry.get("finished")
        and entry.get("finished_ms", 0) >= now_ms - trend_ms
    ]
    finished_names = [{"title_id": tid, "name": _name(titles, tid)} for tid in finished]

    liked = [tid for tid, e in per.items() if tid not in excluded and e.get("liked")]
    disliked = [tid for tid, e in per.items() if tid not in excluded and e.get("disliked")]
    shared = Counter(per[tid]["kind"] for tid in liked)
    shared_genres = Counter(g for tid in liked for g in inputs.genres.get(tid, []))
    shared_languages = Counter(lang for tid in liked for lang in inputs.languages.get(tid, []))
    disliked_kinds = Counter(per[tid]["kind"] for tid in disliked)
    disliked_genres = Counter(g for tid in disliked for g in inputs.genres.get(tid, []))
    hours: Counter = Counter()
    devices: Counter = Counter()
    for entry in live.values():
        for ms in entry["hours"]:
            if now_ms - ms <= window_ms:
                hours[part_of(ms, offset_min)] += 1
        devices.update(entry["devices"])
    trend = _trends(per, inputs.genres, excluded, now_ms, trend_ms, cfg)

    profile = {
        "version": TASTE_VERSION,
        "computed_ms": now_ms,
        "half_life_days": cfg.half_life_days,
        "kinds": _top(kinds, 2),
        "genres": _top(genres, cfg.top_n),
        "languages": _top(languages, cfg.top_n),
        "series_in_progress": in_progress[: cfg.list_n * 2],
        "finished_recent": finished_names[: cfg.list_n * 2],
        "finished_recent_count": len(finished_names),
        "abandoned": abandoned[: cfg.list_n * 2],
        "abandoned_count": len(abandoned),
        "liked": [_title_ref(titles, tid) for tid in liked][: cfg.list_n * 2],
        "disliked": [_title_ref(titles, tid) for tid in disliked][: cfg.list_n * 2],
        "liked_shares": {
            "kind": [k for k, n in shared.most_common(1) if n >= cfg.share_min],
            "genre": [g for g, n in shared_genres.most_common(1) if n >= cfg.share_min],
            "language": [g for g, n in shared_languages.most_common(1) if n >= cfg.share_min],
        },
        "disliked_shares": {
            "kind": [k for k, n in disliked_kinds.most_common(1) if n >= cfg.share_min],
            "genre": [g for g, n in disliked_genres.most_common(1) if n >= cfg.share_min],
        },
        "viewing": {
            "part": _top(hours, 1)[0]["name"] if hours else None,
            "device": _top(devices, 1)[0]["name"] if devices else None,
        },
        "trends": trend,
        "source_counts": {
            "progress": counts["progress"],
            "states": counts["states"],
            "stremio": counts["stremio"],
            "youtube": 0,
            "titles": len(live),
        },
    }
    return profile


def _title_ref(titles: dict[str, dict[str, Any]], title_id: str) -> dict[str, str]:
    return {"title_id": title_id, "name": _name(titles, title_id)}


def _stopped_early(entry: dict[str, Any], now_ms: int, abandon_ms: int, cfg: TasteConfig) -> bool:
    if entry["kind"] == MOVIE:
        progress = entry.get("progress")
        if entry.get("finished") or progress is None:
            return False
        duration = progress["duration_ms"]
        frac = progress["position_ms"] / duration if duration else 0.0
        return (
            cfg.abandon_min_frac <= frac < WATCHED_SHARE and now_ms - entry["last_ms"] >= abandon_ms
        )
    progress = entry.get("progress")
    if progress is None or progress["done"]:
        return False
    duration = progress["duration_ms"]
    frac = progress["position_ms"] / duration if duration else 0.0
    return cfg.abandon_min_frac <= frac < WATCHED_SHARE and now_ms - entry["last_ms"] >= abandon_ms


def _trends(
    per: dict[str, dict[str, Any]],
    genres: dict[str, list[str]],
    excluded: set[str],
    now_ms: int,
    trend_ms: int,
    cfg: TasteConfig,
) -> dict[str, list[dict[str, Any]]]:
    now_counts: Counter = Counter()
    before: Counter = Counter()
    for tid, entry in per.items():
        if tid in excluded:
            continue
        age = now_ms - entry["last_ms"]
        if age < 0:
            continue
        bucket = now_counts if age < trend_ms else before if age < 2 * trend_ms else None
        if bucket is None:
            continue
        bucket[entry["kind"]] += 1
        for genre in genres.get(tid, []):
            bucket[genre] += 1
    rose, fell = [], []
    for key in set(now_counts) | set(before):
        delta = now_counts[key] - before[key]
        if delta >= 1:
            rose.append({"name": key, "change": delta})
        elif delta <= -1:
            fell.append({"name": key, "change": delta})
    rose.sort(key=lambda row: (-row["change"], row["name"]))
    fell.sort(key=lambda row: (row["change"], row["name"]))
    return {"rose": rose[: cfg.list_n], "fell": fell[: cfg.list_n]}


def brief(profile: dict[str, Any], cfg: TasteConfig) -> str:
    """A short plain-text brief for the model, at most ``brief_max_chars``, cut on a sentence boundary."""
    sentences: list[str] = []
    kinds = [row["name"] for row in profile.get("kinds") or []]
    genres = [row["name"] for row in profile.get("genres") or []][:3]
    languages = [row["name"] for row in profile.get("languages") or []][:3]
    if kinds or genres:
        head = "Mostly " + " and ".join(kinds) if kinds else "Watches"
        if genres:
            head += ", genres " + ", ".join(genres)
        if languages:
            head += ", languages " + ", ".join(languages)
        sentences.append(head + ".")
    viewing = profile.get("viewing") or {}
    if viewing.get("part") or viewing.get("device"):
        bits = []
        if viewing.get("part"):
            bits.append(f"usually in the {viewing['part']}")
        if viewing.get("device"):
            bits.append(f"mostly on the {viewing['device']}")
        sentences.append("Watches " + " and ".join(bits) + ".")
    progress = [
        f"{row['name']} ({round(row['share'] * 100)}%)"
        for row in profile.get("series_in_progress") or []
    ]
    if progress:
        sentences.append("In progress: " + ", ".join(progress[: cfg.list_n]) + ".")
    if profile.get("finished_recent_count"):
        names = [row["name"] for row in profile.get("finished_recent") or []]
        sentences.append(
            f"Finished {profile['finished_recent_count']} recently: "
            + ", ".join(names[: cfg.list_n])
            + "."
        )
    if profile.get("abandoned_count"):
        names = [row["name"] for row in profile.get("abandoned") or []]
        sentences.append("Stopped early and not resumed: " + ", ".join(names[: cfg.list_n]) + ".")
    if profile.get("liked"):
        sentences.append(
            "Liked: " + ", ".join(row["name"] for row in profile["liked"][: cfg.list_n]) + "."
        )
    if profile.get("disliked"):
        sentences.append(
            "Disliked: " + ", ".join(row["name"] for row in profile["disliked"][: cfg.list_n]) + "."
        )
    trends = profile.get("trends") or {}
    if trends.get("rose"):
        sentences.append("Rising lately: " + ", ".join(row["name"] for row in trends["rose"]) + ".")
    if trends.get("fell"):
        sentences.append("Falling off: " + ", ".join(row["name"] for row in trends["fell"]) + ".")
    text = ""
    for sentence in sentences:
        candidate = (text + " " + sentence).strip()
        if len(candidate) > cfg.brief_max_chars:
            break
        text = candidate
    return text


def _has_cue(text: str, cues: list[str]) -> bool:
    """A cue as whole words: `wann` does not match inside `wanna`."""
    return any(
        re.search(r"(?<!\w)" + re.escape(cue.casefold()) + r"(?!\w)", text)
        for cue in cues
        if cue.strip()
    )


def wants_taste(
    question: str, cfg: TasteConfig, question_class: str | None = None, preset: bool = False
) -> bool:
    """True when the answer should use the user's taste: a recommendation, a 'will I like it', a choice between titles.

    A scene or factual class never gets it. Recommendation cues (any language, whole words) win over factual cues,
    so "recommend me a film, who is the lead?" is taste; with no cue the planner's class and the preset flag decide.
    """
    if not cfg.enabled:
        return False
    if question_class in SCENE_CLASSES:
        return False
    text = " ".join((question or "").casefold().split())
    if _has_cue(text, cfg.cue_words):
        return True
    if _has_cue(text, cfg.factual_cues):
        return False
    return preset or question_class in TASTE_CLASSES


class TasteService:
    """Stores the profiles, schedules their recompute (daily and debounced) and answers the brief to the writer."""

    def __init__(
        self, cfg: Config, db: Database, llm: Any, clock=time.time, meta: Any | None = None
    ) -> None:
        self.cfg = cfg
        self.db = db
        self.llm = llm
        self.clock = clock
        self.meta = meta
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pending: dict[str, asyncio.Task] = {}
        self._dirty: set[str] = set()
        self._waiting: set[str] = set()  # users whose recompute only waits for its debounce
        self._lock = threading.Lock()
        self._compute_locks: dict[str, threading.Lock] = {}
        self._classes: dict[str, dict[str, str]] = {}

    @property
    def tcfg(self) -> TasteConfig:
        return self.cfg.taste

    def _now_ms(self) -> int:
        return int(self.clock() * MS_PER_S)

    # -- reading

    def inputs(self, user: str) -> Inputs:
        progress = [
            dict(row)
            for row in self.db.all(
                "SELECT id, title_id, type, name, season, episode, position_ms, duration_ms, updated_ms, device, removed"
                " FROM film_progress WHERE user=?",
                [user],
            )
        ]
        states = [
            dict(row)
            for row in self.db.all(
                "SELECT title_id, video_id, state, value, changed_ms FROM film_states WHERE user=?",
                [user],
            )
        ]
        titles = {
            row["title_id"]: {"name": row["name"], "type": row["type"]}
            for row in self.db.all(
                "SELECT title_id, type, name FROM film_titles WHERE user=?", [user]
            )
        }
        library = self.db.one("SELECT json FROM films_library WHERE user=?", [user])
        stremio: list[dict[str, Any]] = []
        if library is not None:
            stremio = list(json.loads(library["json"]).get("items") or [])
        genres: dict[str, list[str]] = {}
        languages: dict[str, list[str]] = {}
        for row in self.db.all("SELECT title_id, genres, languages FROM taste_title_meta"):
            genres[row["title_id"]] = json.loads(row["genres"])
            languages[row["title_id"]] = json.loads(row["languages"])
        excluded = {
            row["key"]
            for row in self.db.all(
                "SELECT key FROM taste_exclusions WHERE user=? AND kind=?", [user, EXCLUDE_TITLE]
            )
        }
        return Inputs(progress, states, titles, genres, languages, stremio, excluded)

    def stored(self, user: str) -> dict[str, Any] | None:
        row = self.db.one(
            "SELECT computed_at, version, source_counts, profile, brief FROM taste_profiles WHERE user=?",
            [user],
        )
        if row is None:
            return None
        return {
            "computed_at": row["computed_at"],
            "version": row["version"],
            "source_counts": json.loads(row["source_counts"]),
            "profile": json.loads(row["profile"]),
            "brief": row["brief"],
        }

    def enabled(self, user: str) -> bool:
        row = self.db.one("SELECT enabled FROM taste_prefs WHERE user=?", [user])
        return True if row is None else bool(row["enabled"]) and self.tcfg.enabled

    def exclusions(self, user: str) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {EXCLUDE_TITLE: [], EXCLUDE_CHANNEL: []}
        for row in self.db.all(
            "SELECT kind, key FROM taste_exclusions WHERE user=? ORDER BY key", [user]
        ):
            out.setdefault(row["kind"], []).append(row["key"])
        return out

    def brief_for(
        self,
        user: str,
        question: str,
        *,
        targets: list[tuple[str, str]],
        question_class: str | None = None,
    ) -> str:
        """The stored brief for a writer whose every routed target is a local engine; never a cloud one.

        `targets` is the provider and model list the writer call goes through (`LLMService.chain`), fallbacks
        included. Reads only: the engine classes come from `refresh_classes` (daily pass), never from a request.
        """
        if not self.enabled(user) or not wants_taste(question, self.tcfg, question_class):
            return ""
        if not targets or not all(self.is_local(provider, name) for provider, name in targets):
            return ""
        row = self.db.one("SELECT brief FROM taste_profiles WHERE user=?", [user])
        return row["brief"] if row is not None else ""

    def is_local(self, provider: str, name: str) -> bool:
        """Whether the cached gateway list names this model on this provider as a local engine.

        A user's own upstream is never local (it is not in the gateway list). An unknown or stale-unknown model is not local.
        """
        if provider == USER_PROVIDER:
            return False
        return self._classes.get(provider, {}).get(name) == "local"

    async def refresh_classes(self) -> None:
        """Read the gateway's engine classes for every configured provider. A failed read keeps the last good map."""
        if self.llm is None:
            return
        for provider in self.cfg.llm.providers:
            try:
                found = await self.llm.list_model_classes(provider, self.cfg.models.timeout_s)
            except LLMError:
                continue
            self._classes[provider] = found

    # -- writing

    def recompute(self, user: str) -> dict[str, Any]:
        """The profile compute for one user, serialized per user: the daily pass and a debounced recompute
        can meet for the same user, and only one of them may run at a time."""
        with self._compute_lock(user):
            return self._recompute(user)

    def _compute_lock(self, user: str) -> threading.Lock:
        with self._lock:
            lock = self._compute_locks.get(user)
            if lock is None:
                lock = threading.Lock()
                self._compute_locks[user] = lock
            return lock

    def _recompute(self, user: str) -> dict[str, Any]:
        now = self._now_ms()
        inputs = self.inputs(user)
        profile = compute(inputs, self.tcfg, now, self.tcfg.utc_offset_min)
        text = brief(profile, self.tcfg)
        counts = json.dumps(profile["source_counts"], sort_keys=True)
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO taste_profiles(user,computed_at,version,source_counts,profile,brief)"
                " VALUES(?,?,?,?,?,?) ON CONFLICT(user) DO UPDATE SET computed_at=excluded.computed_at,"
                " version=excluded.version, source_counts=excluded.source_counts, profile=excluded.profile,"
                " brief=excluded.brief",
                [
                    user,
                    now / MS_PER_S,
                    TASTE_VERSION,
                    counts,
                    json.dumps(profile, sort_keys=True),
                    text,
                ],
            )
        log.info("taste profile recomputed: %s", profile["source_counts"])
        return self.stored(user) or {}

    def clear(self, user: str) -> None:
        self.db.execute("DELETE FROM taste_profiles WHERE user=?", [user])

    def set_enabled(self, user: str, on: bool) -> None:
        self.db.execute(
            "INSERT INTO taste_prefs(user,enabled) VALUES(?,?) ON CONFLICT(user) DO UPDATE SET enabled=excluded.enabled",
            [user, int(on)],
        )

    def set_exclusions(self, user: str, kind: str, keys: list[str]) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM taste_exclusions WHERE user=? AND kind=?", [user, kind])
            conn.executemany(
                "INSERT INTO taste_exclusions(user,kind,key) VALUES(?,?,?)",
                [(user, kind, key) for key in dict.fromkeys(keys)],
            )

    def users(self) -> list[str]:
        rows = self.db.all(
            "SELECT user FROM film_progress UNION SELECT user FROM film_states"
            " UNION SELECT user FROM films_library UNION SELECT user FROM film_titles"
        )
        return sorted(row["user"] for row in rows)

    def due(self, user: str, now: float | None = None) -> bool:
        row = self.db.one("SELECT computed_at FROM taste_profiles WHERE user=?", [user])
        now = self.clock() if now is None else now
        return row is None or now - row["computed_at"] >= self.tcfg.max_age_s

    async def daily(self, now: float | None = None) -> int:
        """The daily pass: refresh the engine classes, fill the title facts, then recompute every user whose
        profile is due.

        Returns how many profiles were recomputed. The facts fill is a background step; a failed one keeps the old facts.
        """
        await self.refresh_classes()
        for user in self.users():
            await self.fill_meta(user)
        return await asyncio.to_thread(self.recompute_due, now)

    async def fill_meta(self, user: str) -> int:
        """Fetch the title facts of this user's touched titles (capped per run). Returns how many were stored."""
        if self.meta is None:
            return 0
        try:
            return await self.meta.fill(user)
        except Exception:  # noqa: BLE001 - a failed facts pass must not stop the taste pass
            log.exception("taste title facts pass failed")
            return 0

    def recompute_due(self, now: float | None = None) -> int:
        """Recompute every user whose profile is missing or older than ``max_age_s``. Returns how many."""
        done = 0
        for user in self.users():
            if self.due(user, now):
                try:
                    self.recompute(user)
                    done += 1
                except Exception:  # noqa: BLE001 - one user's failure must not stop the others
                    log.exception("taste profile recompute failed for %s", user)
        return done

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        """The server's event loop, where the debounced recomputes run. Called once the loop is running."""
        self._loop = loop

    def mark(self, user: str) -> bool:
        """A significant event: recompute this user's profile after the debounce, off the request path.

        Safe from any thread. An event while a recompute is already waiting or running marks the user dirty, so the
        recompute runs again after it (the events are never lost). True when a recompute was scheduled or is already due.
        """
        if not self.tcfg.enabled:
            return False
        loop = self._loop
        if loop is None or loop.is_closed():
            return False
        with self._lock:
            task = self._pending.get(user)
            if task is not None:
                if not task.done():
                    self._dirty.add(user)
                    return True
                self._pending.pop(user, None)
            elif user in self._pending:
                # The placeholder: a _start is already queued via call_soon_threadsafe, so this mark
                # needs no second run.
                return True
            self._pending[user] = None
        try:
            loop.call_soon_threadsafe(self._start, user)
        except RuntimeError:
            with self._lock:
                self._pending.pop(user, None)
            return False
        return True

    def _start(self, user: str) -> None:
        with self._lock:
            self._pending[user] = asyncio.get_running_loop().create_task(self._after_debounce(user))

    async def _after_debounce(self, user: str) -> None:
        while True:
            with self._lock:
                self._dirty.discard(user)
            with self._lock:
                self._waiting.add(user)
            try:
                await asyncio.sleep(self.tcfg.debounce_s)
            finally:
                with self._lock:
                    self._waiting.discard(user)
            try:
                await self.fill_meta(user)
                await asyncio.to_thread(self.recompute, user)
            except Exception:  # noqa: BLE001 - a failed compute must not stop the server; the next pass retries
                log.exception("taste profile recompute failed")
            with self._lock:
                if user not in self._dirty:
                    self._pending.pop(user, None)
                    return

    async def close(self) -> None:
        """The server stops: a recompute that only waits for its debounce is dropped (the daily pass makes it up),
        one that already runs is finished."""
        self._loop = None  # no new recompute from here on
        await self._started()
        with self._lock:
            idle = [
                task
                for user, task in self._pending.items()
                if task is not None and user in self._waiting
            ]
        for task in idle:
            task.cancel()
        await self.drain()

    async def _started(self) -> None:
        """Wait until every recompute that was asked for has its task (``mark`` only queues the start)."""
        await asyncio.sleep(0)
        while None in self._pending.values():
            await asyncio.sleep(0)

    async def drain(self) -> None:
        while True:
            await self._started()
            with self._lock:
                pending = [
                    task for task in self._pending.values() if task is not None and not task.done()
                ]
            if not pending:
                return
            await asyncio.gather(*pending, return_exceptions=True)


log = logging.getLogger(__name__)
