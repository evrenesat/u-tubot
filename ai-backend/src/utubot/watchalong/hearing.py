"""What the persona has heard of the video, and the words the page shows for it and for every remark not spoken.

A remark needs understanding: heard speech (captions or a transcript) that reaches the playhead. The state is derived
here from numbers and a few flags; the texts are the only words a viewer reads about it."""

from __future__ import annotations

from dataclasses import dataclass

HEARD_NONE = "none"
HEARD_WAITING = "waiting"
HEARD_PARTIAL = "partial"
HEARD_READY = "ready"
HEARD_BLOCKED = "blocked"
HEARD_STATES = (HEARD_NONE, HEARD_WAITING, HEARD_PARTIAL, HEARD_READY, HEARD_BLOCKED)

REASON_NO_TRANSCRIPT = "no_transcript"
REASON_NOT_HEARD = "not_heard"
REASON_NO_CAPTIONS = "no_captions"
REASON_BLOCKED = "blocked"
REASON_QUIET = "quiet"
REASON_COOLDOWN = "cooldown"
REASON_INTERVAL = "interval"
REASON_NOTHING_NEW = "nothing_new"
REASON_RUNNING = "decision_running"
REASON_BUDGET = "budget"
REASON_BUSY = "busy"
REASON_PAUSED = "paused"
REASON_OFF = "off"

DROP_BELOW = "below_threshold"
DROP_LATE = "late"
DROP_QUIET = "quiet"
DROP_NO_GAP_TEXT = "no_gap_text"

GATE_TEXT = {
    REASON_NO_TRANSCRIPT: "Not commenting: I have not heard this part yet",
    REASON_NOT_HEARD: "Not commenting: I have not heard this part yet",
    REASON_QUIET: "Quiet: not commenting",
    REASON_OFF: "Watching along is off",
    REASON_PAUSED: "The video is paused",
    REASON_RUNNING: "Still thinking about the last part",
    REASON_BUDGET: "Paused: this hour's model time is used",
    REASON_BUSY: "Paused: the engine is busy",
    REASON_COOLDOWN: "Waiting: the pause after the last remark",
    REASON_INTERVAL: "Waiting for the next look at the video",
    REASON_NOTHING_NEW: "Nothing new to comment on yet",
}

DROP_TEXT = {
    DROP_BELOW: "held back: below your talkativeness",
    DROP_LATE: "dropped: late",
    DROP_QUIET: "dropped: you asked for quiet",
    DROP_NO_GAP_TEXT: "shown as text: no quiet gap in the dialogue",
}


@dataclass(frozen=True)
class Heard:
    state: str
    heard_until_s: float | None
    reason: str
    text: str


def clock_short(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def heard_state(
    *,
    position_s: float,
    heard_until_s: float | None,
    tolerance_s: float,
    waiting: bool,
    blocked_until: float | None,
    now: float,
    no_captions: bool,
) -> Heard:
    """The understanding of the playhead. Ready: heard speech reaches the playhead (within `tolerance_s`). Partial:
    heard up to a point the playhead is past. Blocked: YouTube limits the server and nothing is heard. Waiting: the
    captions are being looked for. None: no transcript, and why."""
    if heard_until_s is not None:
        if position_s <= heard_until_s + tolerance_s:
            return Heard(
                HEARD_READY, heard_until_s, "", f"Heard up to {clock_short(heard_until_s)}"
            )
        return Heard(
            HEARD_PARTIAL,
            heard_until_s,
            REASON_NOT_HEARD,
            f"Heard up to {clock_short(heard_until_s)}, not yet this far",
        )
    if blocked_until is not None and blocked_until > now:
        return Heard(
            HEARD_BLOCKED,
            None,
            REASON_BLOCKED,
            "Blocked: YouTube is limiting this server, retrying at " + clock_short(blocked_until),
        )
    if no_captions:
        return Heard(HEARD_NONE, None, REASON_NO_CAPTIONS, "No captions found")
    if waiting:
        return Heard(
            HEARD_WAITING,
            None,
            REASON_NOT_HEARD,
            "Listening to the video: not yet (waiting for captions)",
        )
    return Heard(HEARD_NONE, None, REASON_NO_TRANSCRIPT, "Listening to the video: no transcript")


def gate_text(reason: str | None) -> str:
    if reason is None:
        return ""
    return GATE_TEXT.get(reason, reason)


def drop_text(drop_reason: str | None) -> str:
    return DROP_TEXT.get(drop_reason or "", "")
