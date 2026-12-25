"""The context pack: what a question is about, what it asks for, and the facts the answer may use.

Pure builders only, with the standard library: `subject_of` reads a screen snapshot, `intent_of` matches a question
against closed patterns (English and Turkish), `build` joins the subject with the stored metadata row, the viewer's
subscription flag and a transcript, and `render` gives the text block one reader receives. Nothing here imports the
research service, the database or the config; the pipeline switches over in a later slice. The picture-question shapes
follow `research.VISUAL_RE` and the default question is `research.DEFAULT_QUESTION`; both are copied, not imported, so
this module stays pure. Plan: `ai/RESEARCH_CONTEXT_PLAN.md` sections 2.1 to 2.3 and 2.6 (phase 1.2).

Sources say where a fact came from: `tv_card` and `screen` for what the snapshot carries, `youtube` for the stored
metadata row (`video_meta`, filled from a yt-dlp answer), `subscription` for the viewer's own flag, `transcript` for
the body. Facts about the viewer are `private`: they are rendered for the writer and listed by `Pack.private_texts`,
so a later step can keep them out of a web query or a page fetch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

PACK_VERSION = 1

# The question the client sends when the viewer said nothing: it asks what the video says, never for a picture.
DEFAULT_QUESTION = "What am I seeing?"

SUBJECT_VIDEO = "video"
SUBJECT_CARD = "card"
SUBJECT_FILM = "film"
SUBJECT_MENU = "menu"
SUBJECT_NONE = "none"
ROLE_PLAYING = "playing"
ROLE_FOCUSED = "focused"
# the subjects whose question is about what the video says, so an empty question asks for a summary
CONTENT_SUBJECTS = (SUBJECT_VIDEO, SUBJECT_CARD, SUBJECT_FILM)
SCREEN_PLAYER = "player"
SCREEN_FILM = "film"
SCREEN_AWAY = "away"
CARD_SCREENS = ("browse", "channel", "search")
MENU_SCREENS = ("settings", "menu", "other")

INTENT_SUMMARIZE = "summarize"
INTENT_SO_FAR = "so_far"
INTENT_CREATOR = "creator"
INTENT_VISUAL = "visual"
INTENT_PICK = "pick"
INTENT_FACT = "fact"
INTENT_MENU = "menu"
INTENTS = (
    INTENT_SUMMARIZE,
    INTENT_SO_FAR,
    INTENT_CREATOR,
    INTENT_VISUAL,
    INTENT_PICK,
    INTENT_FACT,
    INTENT_MENU,
)
# the intents whose answer is about what the video says, so they need its transcript
TRANSCRIPT_INTENTS = (INTENT_SUMMARIZE, INTENT_SO_FAR, INTENT_CREATOR, INTENT_FACT)

BODY_TRANSCRIPT = "transcript"
BODY_NONE = "none"

SOURCE_TV_CARD = "tv_card"
SOURCE_SCREEN = "screen"
SOURCE_YOUTUBE = "youtube"
SOURCE_SUBSCRIPTION = "subscription"
SOURCE_TRANSCRIPT = "transcript"

# the plan's rank order (section 2.3); a lower rank survives a short budget
RANK_TITLE = 1
RANK_CREATOR_NAME = 2
RANK_RELATION = 3
RANK_CREATOR_REACH = 4
RANK_LENGTH = 6
RANK_AGE = 7
RANK_VIEWS = 8
RANK_CHAPTERS = 10
RANK_DESCRIPTION = 11
FACT_LABELS = {
    "title": "Title",
    "creator_name": "Creator",
    "relation": "You",
    "creator_reach": "Reach",
    "length": "Length",
    "age": "Published",
    "views": "Views",
    "chapters": "Chapters",
    "description": "Description",
}

CHAPTERS_MAX = 10
DESCRIPTION_MAX_CHARS = 600
OTHERS_MAX = 10
SECONDS_PER_MINUTE = 60
MINUTES_PER_HOUR = 60
SECONDS_PER_HOUR = 3600
THOUSAND = 1_000
MILLION = 1_000_000
UPLOAD_DATE_RE = re.compile(r"(?P<year>\d{4})(?P<month>\d{2})(?P<day>\d{2})")

RELATION_SUBSCRIBED = "subscribed to this channel"
GAP_NOT_AVAILABLE = "not available"
GAP_TRANSCRIPT = {"what": "transcript", "reason": GAP_NOT_AVAILABLE}
TRANSCRIPT_HEADING = "Transcript of the whole video:"
NOT_READ_LINE = "The video itself could not be read ({reason})."
OTHERS_HEADING = "Other visible videos:"

SUMMARIZE_RE = re.compile(
    r"\b(?:summar\w*|what\s+(?:is|'s)\s+this\s+about|[öo]zetle)\b",
    re.IGNORECASE,
)
SO_FAR_RE = re.compile(
    r"\b(?:so\s+far|catch\s+me\s+up|[şs]imdiye\s+kadar)\b",
    re.IGNORECASE,
)
CREATOR_RE = re.compile(
    r"\b(?:who\s+(?:is|'s)\s+this|who\s+(?:makes|made)|kim)\b",
    re.IGNORECASE,
)
VISUAL_RE = re.compile(
    r"\b(?:who(?:'s|\s+is|\s+are)?\s+(?:this|that|he|she|they|the)"
    r"|what(?:'s|\s+is|\s+are)\s+(?:this|that|these|those|it)"
    r"|where(?:'s|\s+is|\s+was)\s+(?:this|that|it)|which\s+(?:one|film|movie|show|place|car|brand)"
    r"|identify|what\s+am\s+i\s+seeing|what\s+is\s+happening|what's\s+happening"
    r"|kim\s+bu|bu\s+kim|bu\s+ne|nerede)\b",
    re.IGNORECASE,
)
PICK_RE = re.compile(
    r"\b(?:which\s+of\s+these|worth\s+watching)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Subject:
    """What the question is about: a playing video, a focused card, a film, a menu, or nothing."""

    kind: str
    role: str = ""
    id: str | None = None
    title: str | None = None
    position_s: float | None = None


@dataclass(frozen=True)
class Fact:
    """One sentence the writer may say about the subject, with where it came from."""

    key: str
    text: str
    source: str
    private: bool
    rank: int


@dataclass(frozen=True)
class Body:
    """The text of the video itself: the whole transcript, or nothing when it could not be read."""

    kind: str
    text: str = ""
    covers_s: tuple[float, float] | None = None
    lang: str | None = None
    source: str = SOURCE_TRANSCRIPT


BODY_EMPTY = Body(BODY_NONE)


@dataclass(frozen=True)
class Pack:
    """Everything one reader gets for one question: the subject, the intent, the ranked facts and the body."""

    version: int
    subject: Subject
    intent: str
    facts: tuple[Fact, ...] = ()
    body: Body = BODY_EMPTY
    others: tuple[dict[str, Any], ...] = ()
    gaps: tuple[dict[str, str], ...] = ()

    def private_texts(self) -> tuple[str, ...]:
        """The texts that are about the viewer, so a later step can keep them out of a query or a fetch."""
        return tuple(fact.text for fact in self.facts if fact.private)


def subject_of(state: dict[str, Any] | None) -> Subject:
    """What the question is about, from the screen snapshot at speech start (plan 2.1).

    A screen that carries nothing usable, an empty state and `away` all give no subject.
    """
    state = state or {}
    screen = state.get("screen")
    if not screen or screen == SCREEN_AWAY:
        return Subject(SUBJECT_NONE)
    if screen == SCREEN_PLAYER:
        video_id = _text(state.get("video_id"))
        if not video_id:
            return Subject(SUBJECT_NONE)
        return Subject(
            SUBJECT_VIDEO,
            ROLE_PLAYING,
            video_id,
            _text(state.get("title")) or None,
            _seconds(state.get("position_s")),
        )
    if screen == SCREEN_FILM:
        film = state.get("film") or {}
        film_id = _text(film.get("id"))
        if not film_id:
            return Subject(SUBJECT_NONE)
        return Subject(
            SUBJECT_FILM,
            ROLE_PLAYING,
            film_id,
            _text(film.get("name")) or _text(state.get("title")) or None,
            _seconds(state.get("position_s")),
        )
    if screen in CARD_SCREENS:
        focused = state.get("focused") or {}
        video_id = _text(focused.get("video_id"))
        if not video_id:
            return Subject(SUBJECT_NONE)
        return Subject(SUBJECT_CARD, ROLE_FOCUSED, video_id, _text(focused.get("title")) or None)
    if screen in MENU_SCREENS:
        return Subject(SUBJECT_MENU, "", None, _text(state.get("title")) or None)
    return Subject(SUBJECT_NONE)


def intent_of(question: str | None, subject: Subject) -> str:
    """The closed intent of a question, by patterns only (plan 2.2).

    A menu subject is always `menu`; an empty question and the default one ask for the subject's content, which is a
    summary for a video, a card or a film. The picture question counts only while something is playing.
    """
    if subject.kind == SUBJECT_MENU:
        return INTENT_MENU
    text = " ".join((question or "").split())
    if not text or text.casefold() == DEFAULT_QUESTION.casefold():
        return INTENT_SUMMARIZE if subject.kind in CONTENT_SUBJECTS else INTENT_FACT
    if SUMMARIZE_RE.search(text):
        return INTENT_SUMMARIZE
    if SO_FAR_RE.search(text):
        return INTENT_SO_FAR
    if subject.role == ROLE_PLAYING and VISUAL_RE.search(text):
        return INTENT_VISUAL
    if CREATOR_RE.search(text):
        return INTENT_CREATOR
    if PICK_RE.search(text):
        return INTENT_PICK
    return INTENT_FACT


def build(
    subject: Subject,
    intent: str,
    *,
    meta: dict[str, Any] | None = None,
    subscribed: bool | None = None,
    transcript: str | None = None,
    visible: Any = (),
) -> Pack:
    """The pack for one question: the subject, its ranked facts, the body and what could not be read.

    `meta` is the stored metadata row (`transcripts.extract_meta`), `subscribed` the viewer's own flag for this video
    (`None` when unknown, never "not subscribed") and `transcript` the text of the video when it was read.
    """
    meta = meta or {}
    facts = _facts(subject, meta, subscribed)
    needs = intent in TRANSCRIPT_INTENTS
    text = transcript if isinstance(transcript, str) else ""
    read = bool(text.strip())
    if needs and read:
        body = Body(
            BODY_TRANSCRIPT,
            text,
            None,
            _text(meta.get("language")) or None,
            SOURCE_TRANSCRIPT,
        )
    else:
        body = BODY_EMPTY
    gaps = [dict(GAP_TRANSCRIPT)] if needs and not read else []
    return Pack(
        version=PACK_VERSION,
        subject=subject,
        intent=intent,
        facts=tuple(sorted(facts, key=lambda fact: fact.rank)),
        body=body,
        others=_others(intent, visible),
        gaps=tuple(gaps),
    )


def render(pack: Pack) -> str:
    """The text block one reader receives: the facts in rank order, then the body, then what is visible."""
    lines = [_fact_line(fact) for fact in sorted(pack.facts, key=lambda fact: fact.rank)]
    if pack.body.kind == BODY_TRANSCRIPT:
        lines.append(TRANSCRIPT_HEADING)
        lines.append(pack.body.text)
    elif pack.gaps:
        lines.append(NOT_READ_LINE.format(reason=pack.gaps[0].get("reason") or GAP_NOT_AVAILABLE))
    if pack.others:
        lines.append(OTHERS_HEADING)
        lines.extend(f"- {other.get('title', '')}" for other in pack.others)
    return "\n".join(lines)


def _fact_line(fact: Fact) -> str:
    label = FACT_LABELS.get(fact.key) or fact.key.replace("_", " ").title()
    return f"{label}: {fact.text} [{fact.source}]"


def _facts(subject: Subject, meta: dict[str, Any], subscribed: bool | None) -> list[Fact]:
    facts: list[Fact] = []
    shown = _text(subject.title)
    if subject.kind == SUBJECT_MENU:
        _fact(facts, "title", shown, SOURCE_SCREEN, RANK_TITLE)
        return facts
    _fact(
        facts,
        "title",
        shown or _text(meta.get("title")),
        SOURCE_TV_CARD if shown else SOURCE_YOUTUBE,
        RANK_TITLE,
    )
    _fact(facts, "creator_name", _text(meta.get("channel")), SOURCE_YOUTUBE, RANK_CREATOR_NAME)
    if subscribed is True:
        _fact(
            facts,
            "relation",
            RELATION_SUBSCRIBED,
            SOURCE_SUBSCRIPTION,
            RANK_RELATION,
            private=True,
        )
    _fact(
        facts,
        "creator_reach",
        _reach(meta.get("subscriber_count")),
        SOURCE_YOUTUBE,
        RANK_CREATOR_REACH,
    )
    _fact(facts, "length", _length(meta.get("duration_s")), SOURCE_YOUTUBE, RANK_LENGTH)
    _fact(facts, "age", _published(meta.get("upload_date")), SOURCE_YOUTUBE, RANK_AGE)
    views = meta.get("view_count")
    _fact(
        facts,
        "views",
        _views(views if views is not None else meta.get("views")),
        SOURCE_YOUTUBE,
        RANK_VIEWS,
    )
    _fact(facts, "chapters", _chapters(meta.get("chapters")), SOURCE_YOUTUBE, RANK_CHAPTERS)
    _fact(
        facts,
        "description",
        _description(meta.get("description")),
        SOURCE_YOUTUBE,
        RANK_DESCRIPTION,
    )
    return facts


def _fact(
    facts: list[Fact], key: str, text: str, source: str, rank: int, private: bool = False
) -> None:
    """One fact, appended only when its value exists; the caller passes them in rank order."""
    if text.strip():
        facts.append(Fact(key, text, source, private, rank))


def _others(intent: str, visible: Any) -> tuple[dict[str, Any], ...]:
    """The titles on the screen, for a question that asks the viewer to choose between them (plan 2.2)."""
    if intent != INTENT_PICK or not isinstance(visible, list):
        return ()
    others: list[dict[str, Any]] = []
    for card in visible:
        if len(others) == OTHERS_MAX:
            break
        title = _text(card.get("title")) if isinstance(card, dict) else ""
        if title:
            others.append({"title": title})
    return tuple(others)


def _text(value: Any) -> str:
    """A clean string for a fact, empty when the value is missing."""
    if value is None or isinstance(value, bool):
        return ""
    return " ".join(str(value).split())


def _seconds(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _count(value: Any) -> int | None:
    """A whole count from the metadata row, or None when it is missing or not a number."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _reach(value: Any) -> str:
    """The channel's size, rounded for speech (plan section 4): no adjective is ever derived from a number."""
    count = _count(value)
    if not count:
        return ""
    # check which unit the rounded value belongs to so 999,999 becomes "1 million" not "1000 thousand"
    if count >= THOUSAND:
        scaled_thousand = _scaled(count, THOUSAND)
        if float(scaled_thousand) < 1000:
            return f"{scaled_thousand} thousand subscribers"
    if count >= MILLION or (count >= THOUSAND and float(_scaled(count, MILLION)) >= 1):
        return f"{_scaled(count, MILLION)} million subscribers"
    return "1 subscriber" if count == 1 else f"{count} subscribers"


def _scaled(count: int, unit: int) -> str:
    return f"{count / unit:.1f}".removesuffix(".0")


def _length(value: Any) -> str:
    seconds = _count(value)
    if not seconds:
        return ""
    minutes = max(1, round(seconds / SECONDS_PER_MINUTE))
    hours, rest = divmod(minutes, MINUTES_PER_HOUR)
    if not hours:
        return _plural(minutes, "minute")
    text = _plural(hours, "hour")
    return f"{text} {_plural(rest, 'minute')}" if rest else text


def _plural(count: int, unit: str) -> str:
    return f"{count} {unit}" if count == 1 else f"{count} {unit}s"


def _published(value: Any) -> str:
    """The upload date as an ISO date; a date YouTube did not give stays out of the pack."""
    match = UPLOAD_DATE_RE.fullmatch(_text(value))
    if not match:
        return ""
    try:
        return date(int(match["year"]), int(match["month"]), int(match["day"])).isoformat()
    except ValueError:
        return ""


def _views(value: Any) -> str:
    count = _count(value)
    return "" if count is None else f"{count:,}"


def _chapters(value: Any) -> str:
    """The first chapters with their start, as a clock and a title; the rest of a long list stays out."""
    if not isinstance(value, list):
        return ""
    parts: list[str] = []
    for chapter in value[:CHAPTERS_MAX]:
        if not isinstance(chapter, dict):
            continue
        title = _text(chapter.get("title"))
        start = _count(chapter.get("start_s"))
        if not title or start is None:
            continue
        parts.append(f"{_clock(start)} {title}")
    return "; ".join(parts)


def _clock(seconds: int) -> str:
    hours, rest = divmod(seconds, SECONDS_PER_HOUR)
    minutes, secs = divmod(rest, SECONDS_PER_MINUTE)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _description(value: Any) -> str:
    return _text(value)[:DESCRIPTION_MAX_CHARS]
