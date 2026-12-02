"""Where a video's timed lines come from: the resolver watch along calls when a session meets a video.

`TranscriptSources.ensure` walks the sources in order and stops at the first one that gives timed lines:
1. the cache (any source that stored timed lines),
2. the TV's own upload: while a TV plays the video the resolver waits `[watchalong] client_captions_wait_s` for it,
   and YouTube is not asked for captions meanwhile,
3. YouTube's captions: one request per video, and only while the metadata class is healthy and the captions class
   is neither open nor probing,
4. speech to text of the audio, queued in the background (trigger kind `watchalong`); the job reads the
   media archive when the audio is kept there and downloads it otherwise.
Every step is kept in the `transcript_requests` row, so the page can say what is going on and a refused
or failed step is not repeated before its retry time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .captions.jobs import ACTIVE
from .llm import BACKGROUND
from .transcribe import TranscribeRefused, Transcription
from .transcripts import NoCaptions, TranscriptService
from .youtube import FETCH_CLASSES, YoutubeError, YoutubeVideoError

STATE_READY = "ready"
STATE_TRANSCRIBING = "transcribing"
STATE_FAILED = "failed"
STATE_UNAVAILABLE = "unavailable"
SOURCE_CACHE = "cache"
SOURCE_CAPTIONS = "captions"
SOURCE_ARCHIVE = "archive"
SOURCE_DOWNLOAD = "download"
SOURCE_NONE = ""
JOB_FAILED = "failed"
TRIGGER = {"kind": "watchalong"}
ATTEMPTS_FACTOR = 6


@dataclass(frozen=True)
class Resolution:
    state: str
    source: str
    reason: str = ""


class TranscriptSources:
    def __init__(self, cfg, db, transcripts: TranscriptService, transcription: Transcription, now):
        self.cfg, self.db = cfg, db
        self.transcripts = transcripts
        self.transcription = transcription
        self.now = now

    def row(self, video_id: str) -> dict[str, Any]:
        found = self.db.one("SELECT * FROM transcript_requests WHERE video_id=?", [video_id])
        return dict(found) if found else {}

    def _record(self, video_id: str, user: str, **changes: Any) -> dict[str, Any]:
        row = {
            "captions_next_at": 0.0,
            "next_at": 0.0,
            "attempts": 0,
            "source": "",
            "state": "",
            "reason": "",
        }
        row.update(self.row(video_id))
        row.update(changes, user=user)
        self.db.execute(
            "INSERT OR REPLACE INTO transcript_requests"
            "(video_id,user,source,state,reason,updated_at,captions_next_at,next_at,attempts)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            [
                video_id,
                row["user"],
                row["source"],
                row["state"],
                row["reason"],
                self.now(),
                row["captions_next_at"],
                row["next_at"],
                row["attempts"],
            ],
        )
        return row

    async def ensure(self, video_id: str, user: str, tv_playing: bool = False) -> Resolution:
        if self._timed(video_id):
            self._record(video_id, user, source=SOURCE_CACHE, state=STATE_READY, reason="")
            return Resolution(STATE_READY, SOURCE_CACHE)
        if self._job_active(video_id):
            return Resolution(STATE_TRANSCRIBING, SOURCE_DOWNLOAD)
        row = self.row(video_id)
        if row.get("state") == STATE_TRANSCRIBING and self._job_failed(video_id):
            return self._failed(video_id, user, "the speech to text job failed")
        if row.get("state") in (STATE_FAILED, STATE_UNAVAILABLE) and self.now() < row.get(
            "next_at", 0.0
        ):
            return Resolution(row["state"], row.get("source") or SOURCE_NONE, row.get("reason", ""))
        if tv_playing and await self._client_captions(video_id):
            return Resolution(STATE_READY, SOURCE_CAPTIONS)
        if await self._captions(video_id, user):
            return Resolution(STATE_READY, SOURCE_CAPTIONS)
        return self._speech(video_id, user)

    def _timed(self, video_id: str) -> bool:
        found = self.transcripts.cached(video_id)
        return bool(found and found.segments)

    def _job_active(self, video_id: str) -> bool:
        job = self.transcription.jobs.transcript_job(video_id)
        return bool(job and job["status"] in ACTIVE)

    def _job_failed(self, video_id: str) -> bool:
        job = self.transcription.jobs.transcript_job(video_id)
        return bool(job and job["status"] == JOB_FAILED)

    def _failed(self, video_id: str, user: str, reason: str) -> Resolution:
        """A failed job is retried after `transcript_retry_s`; after `transcript_attempts_max` failures the
        video is unavailable for `ATTEMPTS_FACTOR` times that, so a permanently failing video does not
        restart a media download every time."""
        wa = self.cfg.watchalong
        attempts = self.row(video_id).get("attempts", 0) + 1
        if attempts >= wa.transcript_attempts_max:
            state, wait = STATE_UNAVAILABLE, ATTEMPTS_FACTOR * wa.transcript_retry_s
        else:
            state, wait = STATE_FAILED, wa.transcript_retry_s
        self._record(
            video_id,
            user,
            source=SOURCE_DOWNLOAD,
            state=state,
            reason=reason,
            next_at=self.now() + wait,
            attempts=attempts,
        )
        return Resolution(state, SOURCE_DOWNLOAD, reason)

    async def _client_captions(self, video_id: str) -> bool:
        """The TV's own upload of this video's captions, waited for while the TV plays it."""
        return await self.transcripts.wait_for_client_captions(
            video_id, self.cfg.watchalong.client_captions_wait_s
        )

    async def _captions(self, video_id: str, user: str) -> bool:
        """YouTube's captions, asked for once per video and only while the gate allows it."""
        row = self.row(video_id)
        now = self.now()
        if row.get("captions_next_at", 0.0) > now:
            return False
        if not self.transcripts.gate.interactive_ok(*FETCH_CLASSES):
            return False
        try:
            found = await self.transcripts.get(video_id, BACKGROUND)
        except NoCaptions:
            self._record(
                video_id,
                user,
                captions_next_at=now + self.cfg.transcripts.no_captions_ttl_s,
                reason="no captions",
            )
            return False
        except YoutubeVideoError as exc:
            self._record(
                video_id,
                user,
                captions_next_at=now + self.cfg.transcripts.video_failure_ttl_s,
                reason=exc.reason,
            )
            return False
        except YoutubeError:
            self._record(
                video_id,
                user,
                captions_next_at=now + self.cfg.watchalong.transcript_retry_s,
                reason="captions delayed",
            )
            return False
        if not found.segments:
            self._record(
                video_id,
                user,
                captions_next_at=now + self.cfg.transcripts.no_captions_ttl_s,
                reason="captions without timings",
            )
            return False
        self._record(
            video_id,
            user,
            source=SOURCE_CAPTIONS,
            state=STATE_READY,
            reason="",
            captions_next_at=now + self.cfg.transcripts.no_captions_ttl_s,
        )
        return True

    def _speech(self, video_id: str, user: str) -> Resolution:
        """Speech to text, queued in the background; it starts without any user step."""
        retry_s = self.cfg.watchalong.transcript_retry_s
        source = self._audio_source(video_id)
        # `force` only over captions without timings (the captions were asked for above, so the job goes
        # straight to the audio): captions never replace a timed transcript, nor speech to text
        force = self.transcripts.cached(video_id) is not None
        try:
            self.transcription.request(
                user, video_id, priority=BACKGROUND, trigger=TRIGGER, force=force
            )
        except TranscribeRefused as exc:
            self._record(
                video_id,
                user,
                source=source,
                state=STATE_UNAVAILABLE,
                reason=exc.message,
                next_at=self.now() + retry_s,
            )
            return Resolution(STATE_UNAVAILABLE, source, exc.message)
        self._record(
            video_id, user, source=source, state=STATE_TRANSCRIBING, reason="", next_at=0.0
        )
        return Resolution(STATE_TRANSCRIBING, source)

    def _audio_source(self, video_id: str) -> str:
        archive = self.transcription.jobs.pipeline.archive
        return SOURCE_ARCHIVE if archive.lookup(video_id) is not None else SOURCE_DOWNLOAD
