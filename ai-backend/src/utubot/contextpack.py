"""The context pack: what a question is about, what it asks for, and the facts the answer may rest on.

Pure builders (no network, no model call). `subject_of` reads the screen snapshot, `intent_of` matches the question
against closed patterns (English and Turkish), `build` joins the snapshot with the stored metadata row and the user's
subscription flag, and `render` gives the text for one reader (planner, writer, vision, watch-along).
Plan: `ai/RESEARCH_CONTEXT_PLAN.md` sections 2.1 to 2.3, item 1.2.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from .db import Database

PACK_VERSION = 1

SUBJECT_VIDEO = "video"
SUBJECT_CARD = "card"
SUBJECT_FILM = "film"
SUBJECT_MENU = "menu"
SUBJECT_NONE = "none"
CONTENT_SUBJECTS = (SUBJECT_VIDEO, SUBJECT_CARD, SUBJECT_FILM)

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

AUDIENCE_PLANNER = "planner"
AUDIENCE_WRITER = "writer"
AUDIENCE_VISION = "vision"
AUDIENCE_WATCHALONG = "watchalong"
AUDIENCES = (AUDIENCE_PLANNER, AUDIENCE_WRITER, AUDIENCE_VISION, AUDIENCE_WATCHALONG)
# audiences that may see the viewer's own facts (subscription); a web query and a picture prompt never do
PRIVATE_AUDIENCES = (AUDIENCE_WRITER, AUDIENCE_WATCHALONG)
# audiences that get the transcript or description text; the picture prompt gets the picture only
TEXT_AUDIENCES = (AUDIENCE_PLANNER, AUDIENCE_WRITER, AUDIENCE_WATCHALONG)

CARD_SCREENS = ("browse", "channel", "search")
MENU_SCREENS = ("settings", "other")
CORE_RANK = 2
DESCRIPTION_MAX_CHARS = 600
CHAPTERS_MAX = 12
OTHERS_MAX = 40

SUMMARIZE_RE = re.compile(
    r"\b(?:summar\w*|sum\s+(?:it\s+|this\s+)?up|tl;?dr|overview|gist|what\s+(?:is|'s)\s+(?:this|it|the\s+video)\s+about"
    r"|what\s+is\s+this\s+about|[öo]zet\w*|ne\s+anlat\w*|neyle\s+ilgili|ne\s+hakk[ıi]nda|bu\s+ne\s+hakk)\b",
    re.IGNORECASE,
)
SO_FAR_RE = re.compile(
    r"\b(?:so\s+far|catch\s+me\s+up|up\s+to\s+now|until\s+now|what\s+happened|[şs]imdiye\s+(?:kadar|dek)"
    r"|[şs]u\s+ana\s+(?:kadar|dek)|ne\s+oldu)\b",
    re.IGNORECASE,
)
CREATOR_RE = re.compile(
    r"\b(?:who\s+(?:makes|made|runs|owns|created|uploads|posts)|who(?:'s|\s+is)\s+(?:the\s+)?(?:creator|channel|host|uploader|behind)"
    r"|who\s+(?:is|'s)\s+(?:this|that)|kanal(?:[ıi]n|[ıi])?\s+(?:sahib\w*|kim\w*)|kim\s+(?:yap[ıi]yor|yapt[ıi]|bu\s+kanal)"
    r"|kim\s+bu\s+kanal|kanal\s+kim)\b",
    re.IGNORECASE,
)
VISUAL_RE = re.compile(
    r"\b(?:who(?:'s|\s+is|\s+are)?\s+(?:this|that|he|she|they|the)|what(?:'s|\s+is|\s+are)\s+(?:this|that|these|those|it)"
    r"|where(?:'s|\s+is|\s+was)\s+(?:this|that|it)|which\s+(?:one|film|movie|show|place|car|brand)"
    r"|identify|what\s+am\s+i\s+seeing|what\s+is\s+happening|what's\s+happening|kim\s+bu|bu\s+kim|bu\s+ne|nerede)\b",
    re.IGNORECASE,
)
PICK_RE = re.compile(
    r"\b(?:which\s+(?:of|one\s+is|is\s+(?:the\s+)?(?:best|better))|worth\s+(?:watching|it)|should\s+i\s+watch"
    r"|hangisi\w*|izlemeye\s+de[gğ]er\w*|de[gğ]er\s+mi|izlenir\s+mi)\b",
    re.IGNORECASE,
)

HEADINGS = {
    "transcript": "Transcript of the whole video ({lang}):",
    "transcript_window": "Transcript up to the position ({lang}):",
    "condensed": "Condensed transcript of the whole video ({lang}):",
    "chapters_description": "Chapters and description (the video itself could not be read):",
    "description": "Only the description is available (the video itself could not be read):",
}


@dataclass(frozen=True)
class Subject:
    kind: str
    role: str = ""
    id: str | None = None
    title: str | None = None
    position_s: float | None = None


@dataclass(frozen=True)
class Fact:
    key: str
    text: str
    source: str
    rank: int
    private: bool = False


@dataclass
class Pack:
    subject: Subject
    intent: str
    facts: list[Fact] = field(default_factory=list)
    body: dict[str, Any] | None = None
    others: list[dict[str, Any]] = field(default_factory=list)
    gaps: list[dict[str, str]] = field(default_factory=list)
    version: int = PACK_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True)


def subject_of(state: dict[str, Any] | None) -> Subject:
    """What the question is about, from the screen snapshot at speech start (plan 2.1)."""
    state = state or {}
    screen = state.get("screen")
    focused = state.get("focused") or {}
    film = state.get("film") or {}
    if screen == "player" and state.get("video_id"):
        return Subject(
            SUBJECT_VIDEO, "playing", state["video_id"], state.get("title"), state.get("position_s")
        )
    if screen == "film" and (film.get("id") or film.get("name")):
        return Subject(
            SUBJECT_FILM, "playing", film.get("id"), film.get("name"), state.get("position_s")
        )
    if screen in CARD_SCREENS and focused.get("video_id"):
        return Subject(SUBJECT_CARD, "focused", focused["video_id"], focused.get("title"))
    if screen in MENU_SCREENS:
        return Subject(SUBJECT_MENU, "focused", None, state.get("title"))
    return Subject(SUBJECT_NONE)


def intent_of(question: str | None, subject: Subject) -> str:
    """The closed intent of a question, by patterns only. An empty question asks for the subject's content."""
    if subject.kind == SUBJECT_MENU:
        return INTENT_MENU
    text = " ".join((question or "").split())
    if not text:
        return INTENT_SUMMARIZE if subject.kind in CONTENT_SUBJECTS else INTENT_FACT
    if SUMMARIZE_RE.search(text):
        return INTENT_SUMMARIZE
    if SO_FAR_RE.search(text):
        return INTENT_SO_FAR
    if subject.kind == SUBJECT_CARD and CREATOR_RE.search(text):
        return INTENT_CREATOR
    if VISUAL_RE.search(text):
        return INTENT_VISUAL
    if PICK_RE.search(text):
        return INTENT_PICK
    return INTENT_FACT


def subscribed_of(db: Database, user: str, video_id: str) -> bool | None:
    """The user's stored subscription flag for a video; None when unknown (never 'not subscribed')."""
    row = db.one(
        "SELECT subscribed FROM user_subscriptions WHERE user=? AND video_id=?", [user, video_id]
    )
    return None if row is None else bool(row["subscribed"])


def build(
    db: Database,
    user: str,
    state: dict[str, Any] | None,
    intent: str,
    *,
    identity_max_chars: int,
    others_max_chars: int,
    gaps: list[dict[str, str]] | None = None,
) -> Pack:
    """The pack for one question: the snapshot, the stored `video_meta` row and the user's subscription flag."""
    if intent not in INTENTS:
        raise ValueError(f"unknown intent: {intent}")
    state = state or {}
    subject = subject_of(state)
    meta = (db.get_json("video_meta", "video_id=?", [subject.id]) if subject.id else None) or {}
    subscribed = subscribed_of(db, user, subject.id) if subject.id else None
    facts = _facts(state, subject, meta, subscribed)
    return Pack(
        subject=subject,
        intent=intent,
        facts=_fit(facts, identity_max_chars),
        others=_others(state, intent, others_max_chars),
        gaps=list(gaps or []),
    )


def render(pack: Pack, audience: str) -> str:
    """The text block one reader gets. Viewer-private facts never reach the planner or the picture prompt."""
    if audience not in AUDIENCES:
        raise ValueError(f"unknown audience: {audience}")
    lines = [_subject_line(pack.subject)]
    for fact in sorted(pack.facts, key=lambda f: f.rank):
        if fact.private and audience not in PRIVATE_AUDIENCES:
            continue
        lines.append(f"{fact.text} [{fact.source}]")
    if pack.others:
        lines.append("Other visible videos: " + "; ".join(_other_text(o) for o in pack.others))
    for gap in pack.gaps:
        lines.append(f"Not available: {gap.get('what', '')} ({gap.get('reason', '')})")
    if pack.body and audience in TEXT_AUDIENCES:
        heading = HEADINGS.get(pack.body.get("kind"), "Text of the video:").format(
            lang=pack.body.get("lang") or "unknown"
        )
        lines.append(heading)
        lines.append(str(pack.body.get("text") or ""))
    return "\n".join(lines)


def _subject_line(subject: Subject) -> str:
    if subject.kind == SUBJECT_VIDEO:
        return "Subject: the video playing on the TV"
    if subject.kind == SUBJECT_FILM:
        return "Subject: the film or episode playing on the TV"
    if subject.kind == SUBJECT_CARD:
        return "Subject: the video the viewer has focused on the TV"
    if subject.kind == SUBJECT_MENU:
        return f"Subject: a TV menu{': ' + subject.title if subject.title else ''}"
    return "Subject: none"


def _other_text(other: dict[str, Any]) -> str:
    return str(other.get("title") or "")


def _facts(
    state: dict[str, Any], subject: Subject, meta: dict[str, Any], subscribed: bool | None
) -> list[Fact]:
    if subject.kind == SUBJECT_MENU:
        return [Fact("title", f"Screen: {subject.title}", "screen", 1)] if subject.title else []
    if subject.kind == SUBJECT_FILM:
        facts = [Fact("title", f"Film: {subject.title}", "screen", 1)] if subject.title else []
        return facts + _progress(state, 9)
    if subject.kind not in (SUBJECT_VIDEO, SUBJECT_CARD):
        return []
    focused = state.get("focused") or {}
    facts: list[Fact] = []
    tv_title = focused.get("title") if subject.kind == SUBJECT_CARD else state.get("title")
    if tv_title:
        facts.append(Fact("title", f"Title: {tv_title}", "tv_card", 1))
    elif meta.get("title"):
        facts.append(Fact("title", f"Title: {meta['title']}", "youtube", 1))
    channel = meta.get("channel")
    if channel:
        facts.append(Fact("creator_name", f"Creator: {channel}", "youtube", 2))
    elif focused.get("channel") or state.get("channel"):
        facts.append(
            Fact(
                "creator_name",
                f"Creator: {focused.get('channel') or state.get('channel')}",
                "tv_card",
                2,
            )
        )
    if subscribed is True:
        facts.append(
            Fact("relation", "You are subscribed to this channel", "subscription", 3, private=True)
        )
    if meta.get("subscriber_count") is not None:
        facts.append(
            Fact("creator_reach", f"Reach: {_reach_text(meta['subscriber_count'])}", "youtube", 4)
        )
    if state.get("screen") == "search" and state.get("query"):
        facts.append(Fact("search_query", f"Search on screen: {state['query']}", "screen", 6))
    if meta.get("duration_s"):
        facts.append(Fact("length", f"Length: {_length_text(meta['duration_s'])}", "youtube", 6))
    published = meta.get("published") or _upload_text(meta.get("upload_date"))
    if published:
        facts.append(Fact("age", f"Uploaded: {published}", "youtube", 7))
    if meta.get("view_count") is not None:
        facts.append(Fact("views", f"Views: {_views_text(meta['view_count'])}", "youtube", 8))
    elif meta.get("views"):
        facts.append(Fact("views", f"Views: {meta['views']}", "youtube", 8))
    facts += _progress(state, 9)
    chapters = _chapters_text(meta.get("chapters"))
    if chapters:
        facts.append(Fact("chapters", f"Chapters: {chapters}", "youtube", 10))
    description = " ".join(str(meta.get("description") or "").split())[:DESCRIPTION_MAX_CHARS]
    if description:
        facts.append(Fact("description", f"Description: {description}", "youtube", 11))
    return facts


def _progress(state: dict[str, Any], rank: int) -> list[Fact]:
    if state.get("position_s") is None:
        return []
    total = state.get("duration_s")
    text = f"Position: {_clock(state['position_s'])}" + (f" of {_clock(total)}" if total else "")
    if state.get("paused"):
        text += " (paused)"
    return [Fact("progress", text, "screen", rank)]


def _fit(facts: list[Fact], limit: int) -> list[Fact]:
    """Keeps the most important facts within the character budget; title and creator are never dropped."""
    kept = sorted(facts, key=lambda f: f.rank)
    while sum(len(f.text) for f in kept) > limit:
        cut = next((i for i in range(len(kept) - 1, -1, -1) if kept[i].rank > CORE_RANK), None)
        if cut is None:
            break
        del kept[cut]
    return kept


def _others(state: dict[str, Any], intent: str, limit: int) -> list[dict[str, Any]]:
    if intent != INTENT_PICK:
        return []
    out: list[dict[str, Any]] = []
    used = 0
    for card in (state.get("visible") or [])[:OTHERS_MAX]:
        title = card.get("title")
        if not title or used + len(title) > limit:
            continue
        used += len(title)
        out.append({"video_id": card.get("video_id"), "title": title})
    return out


def _reach_text(count: Any) -> str:
    n = int(count)
    if n >= 1_000_000:
        return f"about {_trim(n / 1_000_000)} million subscribers"
    if n >= 1_000:
        return f"about {_trim(n / 1_000)} thousand subscribers"
    return f"{n} subscribers"


def _views_text(count: Any) -> str:
    n = int(count)
    if n >= 1_000_000:
        return f"about {_trim(n / 1_000_000)} million views"
    if n >= 1_000:
        return f"about {_trim(n / 1_000)} thousand views"
    return f"{n} views"


def _trim(value: float) -> str:
    return f"{value:.1f}".removesuffix(".0")


def _length_text(seconds: Any) -> str:
    minutes = max(1, round(int(seconds) / 60))
    if minutes >= 60:
        hours, rest = divmod(minutes, 60)
        return f"about {hours} hour{'s' if hours != 1 else ''}" + (
            f" {rest} minutes" if rest else ""
        )
    return f"about {minutes} minute{'s' if minutes != 1 else ''}"


def _clock(seconds: Any) -> str:
    total = int(seconds or 0)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _upload_text(value: Any) -> str | None:
    if not isinstance(value, str) or not re.fullmatch(r"\d{8}", value):
        return None
    try:
        return datetime.strptime(value, "%Y%m%d").date().isoformat()
    except ValueError:
        return None


def _chapters_text(chapters: Any) -> str:
    if not isinstance(chapters, list):
        return ""
    parts = []
    for chapter in chapters[:CHAPTERS_MAX]:
        if not isinstance(chapter, dict) or not chapter.get("title"):
            continue
        start = chapter.get("start_s")
        if isinstance(start, bool) or not isinstance(start, int | float):
            continue
        parts.append(f"{_clock(start)} {chapter['title']}")
    return "; ".join(parts)
