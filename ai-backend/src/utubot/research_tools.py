"""Research tools a research answer can call: `captions` (a YouTube transcript or a film's subtitle lines near the
pause), `search_web`, `read_page`, `screen`, `transcribe` (`research_transcribe.py`) and `frames`. Each tool takes its
sources as arguments so it is pure and tested without the server. `TOOLS` lists every tool with its JSON schema for the
agent loop, and `ToolSession` runs them for one question (its own reach and transcription budget). Every result is a
small JSON-able dict under a size cap.

The URL rule: `read_page` opens only a URL the task has seen in a search result, in the question, or in the text of a
page it already read (`TaskReach`). A browser read goes only to a site the task has not read through the browser
yet (a signed-in read is never followed by another site), and its text is marked `local_only` (the owner's rule: text
of signed-in pages goes to local models only)."""

from __future__ import annotations

import base64
import json
import math
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from .config import Config, UserConfig
from .content import ContentService
from .llm import INTERACTIVE, extract_json
from .research import is_web_url, public_state
from .research_transcribe import TranscribeBudget, TranscribeDeps, transcribe
from .researchmode.fetch import REFUSED, PageFetcher
from .researchmode.search import SearchService
from .researchmode.urls import canonical_url
from .screens import FrameUnavailable, ScreenStore, clock_text
from .transcripts import NoCaptions, Transcript, TranscriptService, fmt_ts
from .videoref import VIDEO_ID_RE
from .vision_strip import contact_sheet, pillow_available
from .web_reader import BrowserDriver, browser_allowed, registrable_domain, same_site
from .web_reader import read_page as browser_read
from .youtube import YoutubeError

URL_IN_TEXT = re.compile(r"https?://[^\s<>\"'\])]+")
SCREEN_CORE_KEYS = ("screen", "title", "video_id", "position_s", "duration_s", "paused", "film")
MAX_LINK_CHARS = 2048


@dataclass
class TaskReach:
    """What one research task may open. `allowed` holds the canonical URLs the task has seen; `signed_site` is the
    registrable domain of the last browser read, after which no other site is read in the same task."""

    allowed: set[str] = field(default_factory=set)
    signed_site: str = ""

    def allow(self, urls: list[str]) -> None:
        for url in urls:
            canonical = canonical_url(url)
            if canonical:
                self.allowed.add(canonical)

    def allow_question(self, question: str) -> None:
        self.allow([m.rstrip(".,;:!?") for m in URL_IN_TEXT.findall(question or "")])

    def learn_page(self, text: str) -> None:
        self.allow([m[:MAX_LINK_CHARS].rstrip(".,;:!?") for m in URL_IN_TEXT.findall(text or "")])


def _fit(items: list[dict[str, Any]], cap: int) -> list[dict[str, Any]]:
    """The leading items whose JSON fits `cap` characters."""
    kept: list[dict[str, Any]] = []
    size = 2
    for item in items:
        size += len(json.dumps(item, ensure_ascii=False)) + 1
        if size > cap:
            break
        kept.append(item)
    return kept


def _refuse(reason: str, **extra: Any) -> dict[str, Any]:
    return {"ok": False, "reason": reason, **extra}


def _seconds(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value)


def _window(
    start_s: Any, end_s: Any, position_s: Any, no_future: bool
) -> tuple[float, float | None, float | None] | dict[str, Any]:
    start = _seconds(start_s)
    end = _seconds(end_s) if end_s is not None else None
    if start is None or start < 0 or (end_s is not None and end is None):
        return _refuse("bad_range")
    position = None
    if no_future:
        position = _seconds(position_s)
        if position is None:
            return _refuse("position_unknown")
    return start, end, position


async def captions(
    cfg: Config,
    transcripts: TranscriptService,
    content: ContentService,
    video_id: str,
    start_s: float = 0.0,
    end_s: float | None = None,
    *,
    position_s: float | None = None,
    no_future: bool = False,
    priority: int = INTERACTIVE,
) -> dict[str, Any]:
    """The transcript of `[start_s, end_s]` of a YouTube video as `[mm:ss] text` lines. A missing transcript is
    fetched; a range over the token budget comes back as condensed notes. With `no_future` the range ends at
    `position_s` and only lines that ended before it are read."""
    if not isinstance(video_id, str) or not VIDEO_ID_RE.match(video_id):
        return _refuse("bad_video_id")
    window = _window(start_s, end_s, position_s, no_future)
    if isinstance(window, dict):
        return window
    try:
        transcript = await transcripts.get(video_id, priority)
    except NoCaptions:
        return _refuse("no_captions")
    except YoutubeError:
        return _refuse("unavailable")
    return await _answer(cfg, content, transcript, window, no_future, priority, persist=True)


def _film_cues(film: Any, cue_s: float) -> list[tuple[float, float, str]]:
    """The TV's subtitle lines near a film's pause as timed cues: a line runs to the next one or `cue_s`, whichever is
    first (the TV sends only the start of each line)."""
    if not isinstance(film, dict) or not isinstance(film.get("subtitles_near"), list):
        return []
    lines = []
    for line in film["subtitles_near"]:
        if not isinstance(line, dict):
            continue
        at, text = _seconds(line.get("t_s")), line.get("text")
        if at is not None and at >= 0 and isinstance(text, str) and text.strip():
            lines.append((at, text))
    lines.sort(key=lambda line: line[0])
    cues = []
    for index, (at, text) in enumerate(lines):
        upcoming = lines[index + 1][0] if index + 1 < len(lines) else at + cue_s
        end = min(upcoming, at + cue_s) if upcoming > at else at + cue_s
        cues.append((at, end, text))
    return cues


async def film_captions(
    cfg: Config,
    content: ContentService,
    state: dict[str, Any],
    start_s: float = 0.0,
    end_s: float | None = None,
    *,
    position_s: float | None = None,
    no_future: bool = False,
    priority: int = INTERACTIVE,
) -> dict[str, Any]:
    """The same answer as `captions` for the film the TV is playing: its subtitle lines near the pause (`film.subtitles_near`),
    the only text a film has here. Nothing is stored: the lines change with every pause."""
    film = state.get("film") if isinstance(state, dict) else None
    cues = _film_cues(film, cfg.research.tool_film_cue_s)
    if not cues:
        return _refuse("no_captions")
    window = _window(start_s, end_s, position_s, no_future)
    if isinstance(window, dict):
        return window
    key = film.get("id") if isinstance(film.get("id"), str) and film.get("id") else "film"
    transcript = Transcript(
        video_id=key,
        text="\n".join(text for _s, _e, text in cues),
        lang=None,
        source="film_subtitles",
        meta={"duration_s": _seconds(state.get("duration_s"))},
        segments=cues,
    )
    return await _answer(cfg, content, transcript, window, no_future, priority, persist=False)


async def _answer(
    cfg: Config,
    content: ContentService,
    transcript: Transcript,
    window: tuple[float, float | None, float | None],
    no_future: bool,
    priority: int,
    *,
    persist: bool,
) -> dict[str, Any]:
    start, requested_end, position = window
    duration = _seconds(transcript.meta.get("duration_s"))
    end = requested_end if requested_end is not None else duration
    if end is None:
        end = _last_end(transcript)
    if duration is not None:
        end = min(end, duration)
    if no_future:
        end = min(end, position)
    if end <= start:
        return _refuse("empty_range", start_s=round(start, 1), end_s=round(end, 1))
    budget = cfg.research.tool_captions_max_chars
    if not transcript.segments:
        if no_future or start > 0:
            return _refuse("no_timing", start_s=round(start, 1), end_s=round(end, 1))
        text, lines, timed, span = transcript.text, 0, False, f"0.000-{end:.3f}"
    else:
        picked = [
            (s, e, " ".join(t.split()))
            for s, e, t in transcript.segments
            if e > start and s < end and (not no_future or e <= position) and t.strip()
        ]
        lines = len(picked)
        text = "\n".join(f"[{fmt_ts(s)}] {t}" for s, _e, t in picked)
        span = f"{picked[0][0]:.3f}-{picked[-1][1]:.3f}" if picked else ""
        timed = True
    condensed = False
    if len(text) > budget:
        scoped = Transcript(
            video_id=transcript.video_id,
            text=text,
            lang=transcript.lang,
            source=transcript.source,
            meta=transcript.meta,
        )
        text = await content.condensed(
            scoped, priority, budget_chars=budget, span=span, store=persist
        )
        condensed = True
    text = text[:budget]
    return {
        "ok": True,
        "video_id": transcript.video_id,
        "start_s": round(start, 1),
        "end_s": round(end, 1),
        "timed": timed,
        "condensed": condensed,
        "lines": lines,
        "text": text,
    }


def _last_end(transcript: Transcript) -> float:
    return max((e for _s, e, _t in transcript.segments or []), default=0.0)


async def search_web(
    cfg: Config, search: SearchService, reach: TaskReach, query: str
) -> dict[str, Any]:
    """The top results of one search: title, canonical URL and snippet. Their URLs join the task's reach."""
    outcome = await search.search(query)
    if outcome.disabled:
        return _refuse("disabled")
    if outcome.failed:
        return _refuse("search_failed", query=outcome.query)
    hits = outcome.hits[: cfg.researchmode.results_per_query]
    reach.allow([hit.url for hit in hits])
    results = [{"title": h.title, "url": h.url, "snippet": h.snippet} for h in hits]
    cap = cfg.research.tool_result_max_chars
    fitted = _fit(results, cap)
    return {
        "ok": True,
        "query": outcome.query,
        "results": fitted,
        "dropped": len(results) - len(fitted),
    }


async def read_page(
    cfg: Config,
    fetcher: PageFetcher,
    reach: TaskReach,
    url: str,
    *,
    user: UserConfig | None,
    driver: BrowserDriver | None = None,
) -> dict[str, Any]:
    """The text of one page the task may open: the plain fetch first; the research browser only for a page the
    plain fetch refused, for a user allowed to use it, and within the browser query-length limit."""
    canonical = canonical_url(url or "")
    if canonical is None:
        return _refuse("not_a_web_url")
    if canonical not in reach.allowed:
        return _refuse("url_not_seen")
    host = urlsplit(canonical).hostname or ""
    if reach.signed_site and not same_site(host, reach.signed_site):
        return _refuse("other_site_after_signed_read")
    cap = cfg.research.tool_result_max_chars
    outcome = await fetcher.fetch(canonical)
    if outcome.read:
        reach.learn_page(outcome.text)
        return _page(
            "plain", outcome.final_url or canonical, outcome.text, cap, image=outcome.image
        )
    if outcome.state != REFUSED or driver is None or not browser_allowed(user):
        return _refuse(outcome.reason or outcome.state, state=outcome.state, status=outcome.status)
    if len(_query_of(canonical)) > cfg.research.tool_url_query_max_chars:
        return _refuse("query_too_long")
    result = await browser_read(canonical, user=user, driver=driver, resolver=fetcher.resolver)
    if result.outcome != "ok":
        return _refuse(result.outcome, via="browser", message=result.reason)
    reach.signed_site = registrable_domain(host)
    reach.learn_page(result.text)
    return _page("browser", result.page_url or canonical, result.text, cap, local_only=True)


def _query_of(url: str) -> str:
    return url.split("?", 1)[1] if "?" in url else ""


def _page(
    via: str,
    url: str,
    text: str,
    cap: int,
    *,
    local_only: bool = False,
    image: str | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {"ok": True, "via": via, "url": url, "text": text[:cap]}
    if local_only:
        out["local_only"] = True
    if isinstance(image, str) and is_web_url(image):
        out["image"] = image
    return out


def screen(store: ScreenStore, cfg: Config, user: str, device: str | None = None) -> dict[str, Any]:
    """The TV's latest state for the user (or the named device): the screen, the position and the title. A film's
    stream address never leaves the server. Over the size cap only the core keys stay."""
    row = store.latest(user, device)
    if row is None:
        return _refuse("no_tv_state")
    state = public_state(row["state"])
    state.pop("visible", None)
    cap = cfg.research.tool_result_max_chars
    out = {"ok": True, "device": row["device"], "age_s": row["age_s"], "state": state}
    if len(json.dumps(out, ensure_ascii=False)) > cap:
        out["state"] = {k: state[k] for k in SCREEN_CORE_KEYS if k in state}
        out["truncated"] = True
    return out


FRAMES_SYSTEM = (
    "You look at pictures of what a viewer sees on a TV. Each picture is labelled with its time in the video. Describe"
    " each one factually in at most 3 sentences: who or what is shown, readable text, the setting. Say 'unknown' for"
    ' what the picture does not show. Answer only with a JSON list of objects with keys "n" (the picture\'s number,'
    ' from 1) and "description".'
)
FRAMES_NOTE = "The pictures below run in time order; picture n is at the time given in its label."
ERR_RANGE = "the range is empty or not a number"
ERR_COUNT = "count must be a whole number of at least 1"
ERR_NO_PICTURE = "no picture of the range could be taken"
ERR_NO_CONTACT_SHEET = "the picture library is not installed for one contact sheet"

Grab = Callable[[float], Awaitable[bytes]]
Describe = Callable[[list[dict[str, Any]]], Awaitable[str]]


@dataclass(frozen=True)
class FrameWindow:
    """The span the pictures are spread over, after the duration and the spoiler clamp."""

    start: float
    end: float
    clamped: bool


def frame_window(
    start_s: float,
    end_s: float,
    *,
    duration_s: float | None = None,
    no_future_at: float | None = None,
) -> FrameWindow:
    """`[start_s, end_s]` clamped to 0, to the duration when known and to the pause when `no_future_at` is set (a
    watch-along question reads nothing after the position). Raises ValueError for a range that is empty after that."""
    if not (math.isfinite(start_s) and math.isfinite(end_s)):
        raise ValueError(ERR_RANGE)
    lo, hi = max(0.0, start_s), end_s
    if duration_s and duration_s > 0:
        hi = min(hi, duration_s)
    if no_future_at is not None:
        hi = min(hi, no_future_at)
    if hi <= lo:
        raise ValueError(ERR_RANGE)
    clamped = (lo, hi) != (start_s, end_s)
    return FrameWindow(lo, hi, clamped)


def frame_positions(window: FrameWindow, count: int) -> list[float]:
    """`count` positions spread evenly over the window, first and last included (the middle when count is 1), exact to
    the millisecond and in time order; positions that repeat are dropped."""
    if count == 1:
        raw = [(window.start + window.end) / 2]
    else:
        step = (window.end - window.start) / (count - 1)
        raw = [window.start + index * step for index in range(count)]
    out: list[float] = []
    for at in raw:
        at = round(at, 3)
        if at not in out:
            out.append(at)
    return out


@dataclass(frozen=True)
class GrabbedFrame:
    at_s: float
    jpeg: bytes


async def grab_frames(
    grab: Grab, positions: Sequence[float]
) -> tuple[list[GrabbedFrame], list[float]]:
    """The frames that could be grabbed, in position order, and the positions that failed (a missing picture is not an
    error for the others: each position stands alone)."""
    got: list[GrabbedFrame] = []
    failed: list[float] = []
    for at in positions:
        try:
            got.append(GrabbedFrame(at, await grab(at)))
        except (FrameUnavailable, YoutubeError):
            failed.append(at)
    return got, failed


def vision_content(
    question: str, frames: Sequence[GrabbedFrame], *, multi_image: bool, sheet: bytes | None = None
) -> list[dict[str, Any]]:
    """The user content of the one vision call: the question, then the pictures (one per image, or the one contact
    sheet of them when the model takes one image)."""
    words = f"Question: {question}\n{FRAMES_NOTE}"
    content: list[dict[str, Any]] = [{"type": "text", "text": words}]
    if multi_image:
        for number, frame in enumerate(frames, 1):
            content.append(
                {"type": "text", "text": f"Picture {number} at {clock_text(frame.at_s)}:"}
            )
            content.append({"type": "image_url", "image_url": {"url": _data_url(frame.jpeg)}})
    elif sheet is not None:
        content.append(
            {
                "type": "text",
                "text": f"Contact sheet of {len(frames)} pictures, left to right, numbered 1 to {len(frames)}, each labelled"
                " with its time.",
            }
        )
        content.append({"type": "image_url", "image_url": {"url": _data_url(sheet)}})
    return content


def contact_sheet_of(frames: Sequence[GrabbedFrame], width: int) -> bytes:
    """One JPEG of the frames side by side, each labelled with its time (needs Pillow; the caller checks)."""
    return contact_sheet([(clock_text(frame.at_s), frame.jpeg) for frame in frames], width)


def parse_descriptions(reply: str, count: int) -> list[str | None]:
    """One description per picture (None where the reply has none): the model's JSON list keyed by picture number."""
    try:
        data = extract_json(reply)
    except ValueError:
        return [None] * count
    out: list[str | None] = [None] * count
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            number, text = item.get("n"), item.get("description")
            if isinstance(number, int) and 1 <= number <= count and isinstance(text, str):
                out[number - 1] = " ".join(text.split())[:600]
    return out


async def frames(
    question: str,
    start_s: float,
    end_s: float,
    count: int,
    *,
    grab: Grab,
    vision: Describe,
    cap: int,
    multi_image: bool,
    frame_width: int,
    duration_s: float | None = None,
    no_future_at: float | None = None,
) -> dict[str, Any]:
    """Pictures of `[start_s, end_s]` at `count` exact positions (at most `cap`), described by ONE vision call.

    `grab(at)` returns the JPEG at `at` seconds (the screen frame service at exact positions) and raises
    FrameUnavailable or YoutubeError for a missing picture; `vision(content)` makes the one model call and returns its
    text. Partial grab failures are reported per position and do not stop the others. With no picture at all the
    model is not called. A bad range or count returns `error` and grabs nothing.
    """
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        return {"error": ERR_COUNT}
    try:
        window = frame_window(
            float(start_s), float(end_s), duration_s=duration_s, no_future_at=no_future_at
        )
    except (TypeError, ValueError):
        return {"error": ERR_RANGE}
    asked = min(count, cap)
    positions = frame_positions(window, asked)
    got, failed = await grab_frames(grab, positions)
    result: dict[str, Any] = {
        "range_s": [window.start, window.end],
        "requested": count,
        "count": asked,
        "capped": asked < count,
        "clamped": window.clamped,
        "failed_s": failed,
        "frames": [],
    }
    if not got:
        result["error"] = ERR_NO_PICTURE
        return result
    sheet = None
    if not multi_image:
        if not pillow_available():
            result["error"] = ERR_NO_CONTACT_SHEET
            return result
        sheet = contact_sheet_of(got, frame_width)
    reply = await vision(vision_content(question, got, multi_image=multi_image, sheet=sheet))
    descriptions = parse_descriptions(reply, len(got))
    result["frames"] = [
        {"at_s": frame.at_s, "time": clock_text(frame.at_s), "description": text}
        for frame, text in zip(got, descriptions, strict=True)
    ]
    if all(text is None for text in descriptions):
        result["text"] = reply.strip()
    return result


def screen_grabber(frames_service: Any, state: dict[str, Any]) -> Grab:
    """`grab` over the screen's frame service: the exact picture of `state` at each position (films and YouTube alike,
    as the question's strip takes them)."""

    async def grab(at: float) -> bytes:
        return await frames_service.frame({**state, "position_s": at}, exact=True)

    return grab


def _data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")


TOOLS: tuple[dict[str, Any], ...] = (
    {
        "name": "captions",
        "description": "The transcript of a YouTube video (or the film's subtitle lines near the pause) as [mm:ss] lines"
        " for a range; a long range comes back as condensed notes.",
        "parameters": {
            "type": "object",
            "properties": {
                "video_id": {
                    "type": "string",
                    "description": "The YouTube video id (11 characters).",
                },
                "start_s": {"type": "number", "minimum": 0},
                "end_s": {"type": "number", "minimum": 0},
            },
            "required": ["video_id"],
        },
    },
    {
        "name": "search_web",
        "description": "The top web results for a query: title, URL and snippet. Their URLs may then be read.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "minLength": 1}},
            "required": ["query"],
        },
    },
    {
        "name": "read_page",
        "description": "The text of a web page the task has seen (in the question, a search result or a page it read).",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string", "minLength": 1}},
            "required": ["url"],
        },
    },
    {
        "name": "screen",
        "description": "What the TV shows now: the screen, title, position, duration and whether it is paused.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "transcribe",
        "description": "Speech to text of [start_s, end_s] of the title on the TV, for audio captions do not cover.",
        "parameters": {
            "type": "object",
            "properties": {
                "start_s": {"type": "number", "minimum": 0},
                "end_s": {"type": "number", "minimum": 0},
                "language": {"type": "string"},
            },
            "required": ["start_s", "end_s"],
        },
    },
    {
        "name": "frames",
        "description": "Pictures of [start_s, end_s] of the title on the TV at exact positions, described in one call.",
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "minLength": 1},
                "start_s": {"type": "number", "minimum": 0},
                "end_s": {"type": "number", "minimum": 0},
                "count": {"type": "integer", "minimum": 1},
            },
            "required": ["question", "start_s", "end_s", "count"],
        },
    },
)
TOOL_NAMES = frozenset(spec["name"] for spec in TOOLS)
ERR_UNKNOWN_TOOL = "unknown_tool"
ERR_ARGS = "bad_arguments"


@dataclass
class ToolSession:
    """The tools one research question may call: its TV state, its own `TaskReach` (the pages it may open) and its
    own transcription budget (`transcribe_total_s`, one budget per question). Build one per question."""

    cfg: Config
    state: dict[str, Any]
    user: str
    user_cfg: UserConfig | None
    transcripts: TranscriptService
    content: ContentService
    search: SearchService
    fetcher: PageFetcher
    store: ScreenStore
    transcribe_deps: TranscribeDeps
    frames_service: Any
    vision: Callable[[list[dict[str, Any]]], Awaitable[str]]
    driver: BrowserDriver | None = None
    question: str = ""
    no_future: bool = True
    reach: TaskReach = field(default_factory=TaskReach)
    budget: TranscribeBudget | None = None
    read_urls: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        if self.budget is None:
            self.budget = TranscribeBudget(self.cfg.research.transcribe_total_s)
        self.reach.allow_question(self.question)

    async def call(self, name: str, args: Any) -> dict[str, Any]:
        """Run one tool by its registry name with its JSON arguments. Never raises: a bad call is a refusal."""
        if name not in TOOL_NAMES:
            return _refuse(ERR_UNKNOWN_TOOL)
        if not isinstance(args, dict):
            return _refuse(ERR_ARGS)
        try:
            return await getattr(self, f"_{name}")(args)
        except (TypeError, ValueError, KeyError):
            return _refuse(ERR_ARGS)

    async def _captions(self, args: dict[str, Any]) -> dict[str, Any]:
        position = _seconds(self.state.get("position_s"))
        film = self.state.get("film") if self.state.get("screen") == "film" else None
        if film is not None:
            return await film_captions(
                self.cfg,
                self.content,
                self.state,
                args.get("start_s", 0.0),
                args.get("end_s"),
                position_s=position,
                no_future=self.no_future,
            )
        return await captions(
            self.cfg,
            self.transcripts,
            self.content,
            args.get("video_id"),
            args.get("start_s", 0.0),
            args.get("end_s"),
            position_s=position,
            no_future=self.no_future,
        )

    async def _search_web(self, args: dict[str, Any]) -> dict[str, Any]:
        return await search_web(self.cfg, self.search, self.reach, args["query"])

    async def _read_page(self, args: dict[str, Any]) -> dict[str, Any]:
        url = args["url"]
        canonical = canonical_url(url or "")
        if canonical is not None and canonical in self.reach.allowed:
            if canonical not in self.read_urls:
                if len(self.read_urls) >= self.cfg.research.read_pages:
                    return _refuse("read_pages_limit")
                self.read_urls.add(canonical)
        return await read_page(
            self.cfg,
            self.fetcher,
            self.reach,
            url,
            user=self.user_cfg,
            driver=self.driver,
        )

    async def _screen(self, args: dict[str, Any]) -> dict[str, Any]:
        return screen(self.store, self.cfg, self.user)

    async def _transcribe(self, args: dict[str, Any]) -> dict[str, Any]:
        return await transcribe(
            self.transcribe_deps,
            self.state,
            args["start_s"],
            args["end_s"],
            budget=self.budget,
            no_future=self.no_future,
            language=args.get("language"),
        )

    async def _frames(self, args: dict[str, Any]) -> dict[str, Any]:
        rc = self.cfg.research
        position = _seconds(self.state.get("position_s"))
        return await frames(
            str(args["question"]),
            args["start_s"],
            args["end_s"],
            args["count"],
            grab=screen_grabber(self.frames_service, self.state),
            vision=self.vision,
            cap=rc.frames_max_count,
            multi_image=rc.vision_multi_image,
            frame_width=self.cfg.screens.frame_width,
            duration_s=_seconds(self.state.get("duration_s")),
            no_future_at=position if self.no_future else None,
        )
