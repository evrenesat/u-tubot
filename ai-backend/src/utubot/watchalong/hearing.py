"""What the persona has heard of the video, and the words the page shows for it and for every remark not spoken.

A remark needs understanding: heard speech (captions or a transcript) that reaches the playhead. The state is derived
here from numbers and a few flags; the texts are the only words a viewer reads about it."""

from __future__ import annotations

from dataclasses import dataclass

from ..captions.asr import LANGUAGE_NAMES
from ..transcripts import CAPTION_MANUAL, ORIGIN_CLIENT, SOURCE_ASR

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
    REASON_NO_TRANSCRIPT: "Not commenting: there is no transcript of this video",
    REASON_NOT_HEARD: "Not commenting: I have not heard this part yet",
    REASON_NO_CAPTIONS: "Not commenting: this video has no captions",
    REASON_BLOCKED: "Not commenting: YouTube is limiting this server",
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
    have_video: bool,
    have_segments: bool,
    waiting: bool,
    blocked_for_s: float | None,
    no_captions: bool,
) -> Heard:
    """The understanding of the playhead. Ready: heard speech reaches the playhead (within `tolerance_s`). Partial:
    heard up to a point the playhead is past. Blocked: YouTube limits the server for `blocked_for_s` more seconds and
    nothing is heard. Waiting: captions exist (or are being looked for) and no spoken line is heard yet. None: no
    transcript, and why. No video playing: no text at all."""
    if not have_video:
        return Heard(HEARD_NONE, None, "", "")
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
    if blocked_for_s is not None and blocked_for_s > 0:
        return Heard(
            HEARD_BLOCKED,
            None,
            REASON_BLOCKED,
            "Blocked: YouTube is limiting this server, retrying in " + clock_short(blocked_for_s),
        )
    if no_captions:
        return Heard(HEARD_NONE, None, REASON_NO_CAPTIONS, "No captions found")
    if have_segments:
        return Heard(
            HEARD_WAITING,
            None,
            REASON_NOT_HEARD,
            "Captions found: waiting for the first spoken line",
        )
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


HEARD_CAPTIONS = "captions"
HEARD_SPEECH = "speech"
HEARD_TV = "tv"


def heard_kind(source: str, caption_kind: str | None, origin: str | None) -> tuple[str, str]:
    """(how the transcript was made, which captions) of a cached transcript, from its stored fields."""
    if source == SOURCE_ASR:
        return HEARD_SPEECH, ""
    which = "manual" if caption_kind == CAPTION_MANUAL else "automatic"
    if origin == ORIGIN_CLIENT:
        return HEARD_TV, which
    return HEARD_CAPTIONS, which


def language_name(code: str | None) -> str:
    if not code:
        return "unknown language"
    base = code.split("-")[0].lower()
    return LANGUAGE_NAMES.get(base, base)


def heard_line(kind: str, which: str, language: str | None, until_s: float | None) -> str:
    """The status line of 2.4 for a transcript the playhead is inside: what is heard, in which language."""
    lang = language_name(language)
    if kind == HEARD_SPEECH:
        return f"Listening to the video: transcribed until {clock_short(until_s or 0)} ({lang}, speech to text)"
    if kind == HEARD_TV:
        return f"Hearing the video: captions from the TV ({lang}, {which})"
    return f"Hearing the video: captions ({lang}, {which})"


def catching_up_line(until_s: float, position_s: float) -> str:
    return (
        f"Catching up: transcribed until {clock_short(until_s)}, you are at {clock_short(position_s)}. "
        "Quiet until then."
    )


def threshold_words(threshold: float) -> str:
    return f"remarks need interest {threshold:.2f} or more"


def gap_words(cooldown_s: float) -> str:
    if cooldown_s <= 0:
        return "no pause needed between remarks"
    return f"at most one remark every {round(cooldown_s)} s of video"


TV_WAIT_LINE = "Getting the captions from the TV"


def resolver_line(state: str | None, reason: str | None) -> str:
    """The line of a transcript request that has no timed lines yet, from its state (empty when none applies)."""
    if state == "unavailable":
        return f"Cannot hear this video yet: {reason or 'no transcript'}. No remarks."
    if state == "failed":
        return f"Could not hear this video: {reason or 'the job failed'}. Remarks pause there."
    return ""
