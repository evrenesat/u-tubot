"""What the TV is playing, as one subject: a YouTube video, a film or series episode, or any other player with a title.

`subject_of` reads a stored screen state (see `screens.validate_state`) and nothing else. Watch along keys its notes by
`context_key`, so a YouTube video keeps the `video:<id>` rows it always had.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

KIND_VIDEO = "video"
KIND_FILM = "film"
KIND_OTHER = "other"
SCREEN_PLAYER = "player"
SCREEN_FILM = "film"
SCREEN_AWAY = "away"
OTHER_KEY_CHARS = 16


@dataclass(frozen=True)
class PlaybackSubject:
    kind: str
    key: str
    title: str
    position_s: float
    duration_s: float | None
    paused: bool
    speed: float
    media_id: str | None = None

    @property
    def context_key(self) -> str:
        return f"{self.kind}:{self.key}"


def _other_key(title: str) -> str:
    return hashlib.sha256(title.encode("utf-8")).hexdigest()[:OTHER_KEY_CHARS]


def subject_of(state: dict[str, Any]) -> PlaybackSubject | None:
    """The subject a screen state shows, or None when it shows no playback (a menu, the app left, no position)."""
    screen = state.get("screen")
    if screen == SCREEN_AWAY:
        return None
    position = state.get("position_s")
    if not isinstance(position, int | float) or isinstance(position, bool):
        return None
    film = state.get("film") or {}
    media_id: str | None = None
    if screen == SCREEN_FILM and film.get("id"):
        kind, media_id = KIND_FILM, str(film["id"])
        key = _episode_key(film) or media_id
        title = str(film.get("name") or media_id)
    elif screen == SCREEN_PLAYER and state.get("video_id"):
        kind = KIND_VIDEO
        key = media_id = str(state["video_id"])
        title = str(state.get("title") or "")
    else:
        title = str(state.get("title") or "").strip()
        if not title or not isinstance(state.get("duration_s"), int | float):
            return None
        kind, key = KIND_OTHER, _other_key(title)
    duration = state.get("duration_s")
    speed = state.get("speed")
    return PlaybackSubject(
        kind=kind,
        key=key,
        title=title,
        position_s=float(position),
        duration_s=float(duration) if isinstance(duration, int | float) else None,
        paused=bool(state.get("paused")),
        speed=float(speed) if isinstance(speed, int | float) else 1.0,
        media_id=media_id,
    )


def _episode_key(film: dict[str, Any]) -> str | None:
    imdb, season, episode = film.get("imdb"), film.get("season"), film.get("episode")
    if not imdb or season is None or episode is None:
        return None
    return f"imdb:{imdb}:{season}:{episode}"
