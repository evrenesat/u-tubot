from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, RootModel, field_validator

from .db import MAX_CHANNEL_ID_CHARS, MAX_CHANNEL_NAME_CHARS
from .ledger import (
    KNOWN_CATEGORIES,
    LEDGER_MESSAGE_MAX_CHARS,
    LEDGER_OPERATION_MAX_CHARS,
)

MAX_SOURCE_KEY_CHARS = 64
MAX_RELEASE_KEY_CHARS = 400
MAX_FPS = 240
MAX_LANG_CHARS = 12
MAX_POSTER_CHARS = 500


class VideoMeta(BaseModel):
    """What the app knows from a card for triage. Every field but `video_id` is optional; the assess
    prompt judges clickbait from the title plus this context, so a punchy headline on a subscribed
    creator's regular show is not called clickbait. Missing fields are simply not sent."""

    video_id: str
    title: str | None = None
    channel: str | None = None
    channel_id: str | None = None
    duration_s: int | None = None
    published: str | None = None
    upload_date: str | None = None
    views: str | None = None
    likes: int | None = None
    dislikes: int | None = None
    is_subscribed: bool | None = None
    subscriber_count: int | None = None
    channel_description: str | None = None
    description: str | None = None
    channel_titles: list[str] | None = None
    is_short: bool | None = None
    is_live: bool | None = None


class Flag(BaseModel):
    kind: Literal["clickbait", "low_quality", "inflated", "topic"]
    label: str
    severity: float
    reason: str = ""


class Verdict(BaseModel):
    video_id: str
    status: Literal["ready", "pending"] = "ready"
    action: Literal["none", "mark", "hide"] = "none"
    mark_label: str | None = None
    flags: list[Flag] = Field(default_factory=list)
    title_question: str | None = None
    answer_short: str | None = None
    insight_ready: bool = False
    captions_ready: bool = False


class AssessRequest(BaseModel):
    videos: list[VideoMeta]
    section: str = "other"
    wait_ms: int | None = None


class BatchTaskRequest(BaseModel):
    """One task the TV wants preloaded for a video: `summary`, `answer` or `assess`."""

    task: Literal["summary", "answer", "assess"]


class BatchVideo(BaseModel):
    """A visible row the TV sends to the batch: its id, the tasks to preload and the card metadata
    the summary/answer tasks need (the same fields a single insight or ask request carries)."""

    video_id: str
    tasks: list[BatchTaskRequest] = Field(default_factory=list, min_length=1)
    title: str | None = None
    channel: str | None = None
    channel_id: str | None = None
    duration_s: int | None = None
    is_live: bool | None = None


class BatchRequest(BaseModel):
    """The feed snapshot: the visible rows' video ids and the tasks to preload, queued in the
    background. `wait_ms` bounds how long the POST waits for tasks to finish before returning their
    current status; they keep running afterwards."""

    videos: list[BatchVideo] = Field(min_length=1)
    wait_ms: int | None = None


class BatchTaskStatus(BaseModel):
    task: str
    status: Literal["queued", "running", "ready", "failed"]
    priority: int = 1
    result: Any = None
    error: str | None = None
    updated_at: float | None = None


class BatchResult(BaseModel):
    video_id: str
    tasks: list[BatchTaskStatus]


class SummaryAdhoc(BaseModel):
    prompt_text: str
    system: str | None = None
    wait_ms: int | None = None
    max_tokens: int | None = None


class AskRequest(BaseModel):
    question: str
    wait_ms: int | None = None


class CaptionsRequest(BaseModel):
    """A captions job. An unset `translate_to` follows the `[captions] translate_to` default
    ("en"): the goal is English captions whatever the source language; "off" keeps the source."""

    lang: str = "auto"
    translate_to: str | None = None
    force: bool = False


class OwnCutName(BaseModel):
    """The name the owner gives a described cut; empty goes back to the automatic name."""

    name: str = Field("", max_length=200)


class OwnCutsBuild(BaseModel):
    """The described cuts to queue on one video, by their keys."""

    keys: list[str] = Field(..., min_length=1, max_length=20)
    mode: str | None = None


class CutCreateRequest(BaseModel):
    """A director's cut request: a preset id, a prompt the owner typed, or an empty request
    (`await_prompt`) the phone fills later."""

    preset: str | None = Field(None, max_length=64)
    prompt: str | None = Field(None, max_length=2000)
    await_prompt: bool = False
    mode: str | None = Field(None, max_length=16)
    force: bool = False
    refetch: bool = False  # also drop the stored transcript and build it again from the audio
    rebuild: bool = False  # a film's cut: ignore the stored cut and build it again for this release
    # a film's cut: carry the ready cut of this other release of the title to this release by aligning
    # their subtitles; a bad fit builds the cut again with the model
    adjust_from: str | None = Field(None, max_length=32)
    # An alias named on purpose for this request (a cloud one, say); allowed ones are listed in
    # `[cuts] choosable_models`. Empty means the server's `[llm.cuts]` model, which is local.
    model: str | None = Field(None, max_length=80, pattern=r"^[A-Za-z0-9._:/@+-]+$")
    # Watch it on a film: the address of the release's stream, for this job only. It can carry the
    # Real-Debrid key, so it is kept in memory, never stored, logged or echoed.
    stream_url: str | None = Field(None, max_length=4096, repr=False)


class CutPromptBody(BaseModel):
    """The description a phone sends to fill a waiting cut request."""

    prompt: str = Field(max_length=2000)
    mode: str | None = Field(None, max_length=16)
    model: str | None = Field(None, max_length=80, pattern=r"^[A-Za-z0-9._:/@+-]+$")


class CutChoiceRequest(BaseModel):
    """What the viewer chose for a video: a preset, one of their requests, or no cut."""

    preset: str | None = Field(None, max_length=64)
    request: str | None = Field(None, max_length=64)
    off: bool = False


class CutChannelMode(BaseModel):
    """The owner's default cut mode for one channel; `mode: null` clears it."""

    mode: Literal["quick", "watched"] | None = None
    channel_name: str | None = Field(None, max_length=MAX_CHANNEL_NAME_CHARS)


class BuiltinPresetEdit(BaseModel):
    """The user's own instruction for a built-in cut preset."""

    instruction: str = Field(min_length=1, max_length=20000)


class AutoCutRule(BaseModel):
    """The cut presets one channel's new videos get on their own; an empty list removes the rule."""

    presets: list[str] = Field(default_factory=list, max_length=24)
    channel_name: str | None = Field(None, max_length=MAX_CHANNEL_NAME_CHARS)


class CutPresetSave(BaseModel):
    """A description the owner saves as his own cut preset (phone only in v1)."""

    label: str = Field(min_length=1, max_length=60)
    prompt: str = Field(min_length=1, max_length=2000)
    length_min: float | None = None
    length_frac: float | None = None


class PairRequest(BaseModel):
    code: str = Field(max_length=16)
    device: str = Field(default="device", max_length=200)


class PairCodeRequest(BaseModel):
    user: str


class PolicyPatch(RootModel[dict[str, Any]]):
    pass


class FeedbackRequest(BaseModel):
    video_id: str
    kind: str
    correct: bool
    note: str | None = None


class LedgerReport(BaseModel):
    """A client (TV, extension) reporting one of its own failures to the error ledger."""

    operation: str = Field(max_length=LEDGER_OPERATION_MAX_CHARS)
    message: str = Field(max_length=LEDGER_MESSAGE_MAX_CHARS)
    video_id: str | None = None
    component: str | None = None  # "client" by default; "job"/"youtube"/... for server-side
    category: str | None = None  # optional hint; the backend categorises when omitted
    detail: str | None = None

    @field_validator("category")
    @classmethod
    def _category(cls, value):
        if value is not None and value not in KNOWN_CATEGORIES:
            raise ValueError("category is not one of the known categories")
        return value


class CategorizeRequest(BaseModel):
    """The admin's triage of one flagged/unknown failure: which known category it belongs to."""

    category: str

    @field_validator("category")
    @classmethod
    def _category(cls, value):
        if value.strip() not in KNOWN_CATEGORIES:
            raise ValueError("category is not one of the known categories")
        return value.strip()


class ImportRequest(BaseModel):
    url: str


class DefaultRequest(BaseModel):
    key: str


class InboxIds(BaseModel):
    ids: list[int] = Field(default_factory=list, max_length=200)


class QueryMeta(BaseModel):
    title: str | None = None
    channel: str | None = None
    channel_id: str | None = Field(None, max_length=MAX_CHANNEL_ID_CHARS)
    duration_s: int | None = None
    is_live: bool | None = None
    # A film or an episode (source_kind "film"): the TV states which release it plays. Only these
    # facts about the stream and the TV's subtitle language are stored; the poster is a public URL.
    source_kind: Literal["youtube", "film"] | None = None
    source_key: str | None = Field(None, max_length=MAX_SOURCE_KEY_CHARS)
    release_key: str | None = Field(None, max_length=MAX_RELEASE_KEY_CHARS)
    release_duration_ms: int | None = Field(None, ge=0)
    file_name: str | None = Field(None, max_length=MAX_RELEASE_KEY_CHARS)
    stream_size: int | None = Field(None, ge=0)
    stream_fps: float | None = Field(None, ge=0, le=MAX_FPS)
    sub_lang: str | None = Field(None, max_length=MAX_LANG_CHARS)
    poster: str | None = Field(None, max_length=MAX_POSTER_CHARS)

    def as_dict(self) -> dict[str, Any]:
        out = {k: v for k, v in self.model_dump().items() if v is not None and k != "poster"}
        if self.poster and self.poster.startswith(("https://", "http://")):
            out["thumbnail"] = self.poster
        return out


class LoginRequest(BaseModel):
    username: str | None = Field(default=None, max_length=64)
    password: str | None = Field(default=None, max_length=512)
    token: str | None = Field(default=None, max_length=512)


class PasswordChange(BaseModel):
    current_password: str | None = Field(default=None, max_length=512)
    new_password: str = Field(max_length=512)


class PasswordSet(BaseModel):
    password: str = Field(max_length=512)


class NewUser(BaseModel):
    name: str = Field(max_length=64)
    admin: bool = False
    prime: bool = False
    password: str | None = Field(default=None, max_length=512)


class BootstrapRequest(BaseModel):
    """The first admin, created on an empty server before any account exists."""

    name: str = Field(max_length=64)
    password: str = Field(max_length=512)


class NewTvAccount(BaseModel):
    """A new account and its one TV made for someone else: chosen film keys shared from `source`."""

    source: str = Field(max_length=64)
    name: str = Field(max_length=64)
    keys: list[str] = Field(min_length=1, max_length=5)
    device: str = Field(default="TV", max_length=64)
    route: Literal["tunnel", "direct"] = "tunnel"
    revoke_device_id: str | None = Field(default=None, max_length=64)


class EnrollRequest(BaseModel):
    """An optional device name for the one-time enrollment link a TV will open."""

    device: str | None = Field(default=None, max_length=64)


class ProviderBody(BaseModel):
    """One user's own upstream: an OpenAI-compatible base url, the key that authenticates there and
    the name the upstream serves. Sent by a user for themselves; the key is stored on the server,
    never returned. `model` (empty: the caller's calls send the server's alias, as before) must be
    in the upstream's model list when set (checked at `PUT`)."""

    base_url: str = Field(min_length=1, max_length=512)
    api_key: str = Field(min_length=1, max_length=4096)
    model: str = Field("", max_length=200)


class UserPatch(BaseModel):
    admin: bool | None = None
    prime: bool | None = None


class ResolveRequest(BaseModel):
    text: str = Field(max_length=1024)
