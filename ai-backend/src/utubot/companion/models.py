"""The companion task lane wire messages (ai/COMPANION_PLAN.md, section 4).

These are pydantic models so the backend validates and serialises them the same way every client
does. The wire encoding is proto3 JSON (snake_case field names); the ``.proto`` files in
``proto/utubot/companion/v1/`` are the single definition and the golden fixtures in
``proto/fixtures/companion/`` keep the four clients in line with them.

Two directions live here:

* :class:`Envelope` is device to server (a batch of creates, snapshots, answers, receipts, cancels).
* the ``Event`` family is server to device (task state, a context request, a question, a result, a show).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# ---- envelope: device to server -------------------------------------------------------------

TASK_CREATE = "task.create"
CONTEXT_SNAPSHOT = "context.snapshot"
QUESTION_ANSWER = "question.answer"
RECEIPT = "receipt"
TASK_CANCEL = "task.cancel"


class EventName:
    """The internal event names the task state machine understands (ai/COMPANION_PLAN.md, section 6.2).

    Kept separate from the wire ``type`` values above so the two cannot drift: the store maps each
    ``EventName`` to the ``companion_events.type`` row it writes.
    """

    CREATED = "created"
    CONTEXT_RECEIVED = "context_received"
    STEP_DONE = "step_done"
    STEP_FAILED = "step_failed"
    DEVICE_TIMEOUT = "device_timeout"
    DEADLINE = "deadline"
    QUESTION_CREATED = "question_created"
    QUESTION_ANSWERED = "question_answered"
    QUESTION_DEFAULTED = "question_defaulted"
    CANCEL = "cancel"

# ---- events: server to device ---------------------------------------------------------------

TASK_STATE_EVENT = "task.state"
CONTEXT_REQUEST_EVENT = "context.request"
TASK_QUESTION_EVENT = "task.question"
TASK_RESULT_EVENT = "task.result"
SHOW_EVENT = "show"
RESET_EVENT = "reset"

AUDIENCE_ALL = "all"
AUDIENCE_SCREEN = "role:screen"
AUDIENCE_CONTROLLER = "role:controller"

# task.state phases
PHASE_QUEUED = "queued"
PHASE_LOOKING = "looking"
PHASE_THINKING = "thinking"
PHASE_NEEDS_ANSWER = "needs_answer"
PHASE_DONE = "done"
PHASE_FAILED = "failed"
PHASE_CANCELLED = "cancelled"

# receipt states
RECEIVE_SHOWN = "shown"
RECEIVE_DISMISSED = "dismissed"
RECEIVE_EXPIRED = "expired"
RECEIVE_FAILED = "failed"
RECEIVE_EXPANDED = "expanded"
RECEIVE_TIMED_OUT = "timed_out"

STATUS_OPEN = "open"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"

# next kinds the runner looks at
NEXT_RUN = "run"
NEXT_WAITING_DEVICE = "waiting_device"
NEXT_WAITING_OWNER = "waiting_owner"
NEXT_WAITING_JOB = "waiting_job"
NEXT_SCHEDULED = "scheduled"

# failure classes
CLASS_ENGINE_BUSY = "engine_busy"
CLASS_ENGINE_ERROR = "engine_error"
CLASS_DEVICE_OFFLINE = "device_offline"
CLASS_CONSENT_OFF = "consent_off"
CLASS_NO_CONTEXT = "no_context"
CLASS_BAD_INPUT = "bad_input"
CLASS_TIMEOUT = "timeout"
CLASS_INTERNAL = "internal"

TRANSIENT_CLASSES = frozenset({CLASS_ENGINE_BUSY, CLASS_ENGINE_ERROR})


# result types
class ResultType:
    TEXT = "text"
    TEXT_WITH_SOURCES = "text_with_sources"
    VIDEO_LIST = "video_list"
    STARTED = "started"
    NONE = "none"


# whether a skill asks before running
class Cost:
    INSTANT = "instant"
    CONFIRM = "confirm"


class TaskCreate(BaseModel):
    skill: str = Field(..., max_length=64)
    input: str = Field("", max_length=4000)
    target: str | None = None  # device id to show the result on
    presentation: str | None = None  # override style for this one request


class Screen(BaseModel):
    kind: str = Field("", max_length=32)
    section: str = Field("", max_length=120)


class Item(BaseModel):
    kind: str = Field("", max_length=32)
    id: str = Field("", max_length=120)
    title: str = Field("", max_length=500)
    channel_or_year: str = Field("", max_length=200)
    row_title: str = Field("", max_length=200)
    index: int = 0


class Search(BaseModel):
    text: str = Field("", max_length=300)
    mode: str = Field("", max_length=24)
    chips: list[str] = Field(default_factory=list)
    result_count: int = 0


class Cut(BaseModel):
    active: bool = False
    label: str = Field("", max_length=200)
    part: int = 0
    parts: list[str] = Field(default_factory=list)


class Playback(BaseModel):
    source: str = Field("", max_length=24)
    id: str = Field("", max_length=120)
    title: str = Field("", max_length=500)
    channel: str = Field("", max_length=200)
    duration_s: int = 0
    position_s: int = 0
    playing: bool = False
    rate: float = 1.0
    cut: Cut = Field(default_factory=Cut)
    captions_track: str = Field("", max_length=64)
    audio_track: str = Field("", max_length=64)


class Recent(BaseModel):
    id: str = Field("", max_length=120)
    kind: str = Field("", max_length=32)
    title: str = Field("", max_length=500)
    at_ms: float = 0.0
    position_s: int = 0
    finished: bool = False


class ContextSnapshot(BaseModel):
    device_id: str = Field("", max_length=64)
    taken_at_ms: float = 0.0
    app_version: str = Field("", max_length=32)
    screen: Screen = Field(default_factory=Screen)
    focused: Item = Field(default_factory=Item)
    visible: list[Item] = Field(default_factory=list)
    search: Search = Field(default_factory=Search)
    playback: Playback = Field(default_factory=Playback)
    recent: list[Recent] = Field(default_factory=list)
    recent_searches: list[str] = Field(default_factory=list)
    omitted: list[str] = Field(default_factory=list)


class QuestionAnswer(BaseModel):
    option: str


class Receipt(BaseModel):
    state: Literal["shown", "dismissed", "expired", "failed", "expanded", "timed_out"]


class TaskCancel(BaseModel):
    reason: str = ""


class Envelope(BaseModel):
    msg_id: str
    type: str
    task_id: str = ""
    sent_at_ms: float = 0.0
    task_create: TaskCreate | None = None
    context_snapshot: ContextSnapshot | None = None
    question_answer: QuestionAnswer | None = None
    receipt: Receipt | None = None
    task_cancel: TaskCancel | None = None


class TaskState(BaseModel):
    phase: str
    message: str = ""
    error_class: str = ""
    error_text: str = ""


class ContextRequest(BaseModel):
    request_id: str
    parts: list[str] = Field(default_factory=list)
    ttl_s: float = 15.0


class Question(BaseModel):
    question_id: str
    text: str
    options: list[str] = Field(default_factory=list)
    default_option: str | None = None
    expires_ms: float = 0.0


class TaskResult(BaseModel):
    title: str = ""
    summary: str = ""
    markdown: str = ""
    style: str = "inbox_only"
    phone: str = "off"


class Show(BaseModel):
    presentation: str = "banner"
    banner_seconds: int = 20
    pause_playback: bool = False


class Event(BaseModel):
    seq: int
    type: str
    task_id: str = ""
    audience: str = AUDIENCE_ALL
    created_at_ms: float = 0.0
    expires_at_ms: float = 0.0
    needs_receipt: bool = False
    task_state: TaskState | None = None
    context_request: ContextRequest | None = None
    question: Question | None = None
    task_result: TaskResult | None = None
    show: Show | None = None
