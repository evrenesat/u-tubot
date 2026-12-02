"""Phone research: a question about what the TV shows, answered from the screen, the web and a vision model.

A question is a durable task (`research_tasks`): stored before any work, queued again at start. The worker runs a
fixed pipeline (context, vision, plan, search, read, write); every stage appends a `research_steps` row the phone
page shows live. The answer is a list of typed blocks the model writes as JSON; it is validated against the block
schema, repaired once, and falls back to one text block. Every outside fetch (search, pages, images) goes through
`guarded_get` with a byte cap and a timeout. See `ai/CONTRACT.md` ("Phone research").
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import re
import shutil
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from .config import Config, ResearchConfig, UserConfig
from .content import ContentService
from .contextfetch import ContextFetcher, Resolution
from .contextpack import (
    AUDIENCE_PLANNER,
    AUDIENCE_WRITER,
    INTENT_FACT,
    INTENT_SO_FAR,
    INTENT_SUMMARIZE,
    INTENT_VISUAL,
    PACK_VERSION,
    Pack,
    build,
    intent_of,
    render,
    render_body,
    subject_of,
)
from .db import Database
from .llm import BACKGROUND, INTERACTIVE, LLMError, extract_json
from .research_sessions import SessionStore
from .research_speech import SpeechFailed, read_key, synthesize
from .screens import (
    ONSET_KEY,
    FrameCache,
    FrameUnavailable,
    ScreenFrames,
    ScreenStore,
    about_of,
    bucket_of,
    clock_text,
    digest,
)
from .secretstore import SecretsUnavailable
from .urlguard import RequestTooLarge, UrlRejected, guarded_get, system_resolver
from .userproviders import UserProvider, bind_call, unbind_call
from .videoref import VIDEO_ID_RE
from .youtube import YoutubeError

log = logging.getLogger("utubot.research")

QUICK, ACCURATE, AUTO = "quick", "accurate", "auto"
MODES = (AUTO, QUICK, ACCURATE)
QUEUED, WORKING, DONE, FAILED = "queued", "working", "done", "failed"
STEP_CONTEXT, STEP_RESOLVE, STEP_VISION, STEP_SEARCH, STEP_READ, STEP_WRITE = (
    "context",
    "resolve",
    "vision",
    "search",
    "read",
    "write",
)
BLOCK_TYPES = ("text", "heading", "image", "card", "links", "video", "timeline", "quote", "table")
DEFAULT_QUESTION = "What am I seeing?"
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
WIKIMEDIA_USER_AGENT = "u-tubot/1.0 (personal research assistant)"
WIKIMEDIA_DOMAINS = ("wikipedia.org", "wikimedia.org")
PAGE_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
IMAGE_ACCEPT = "image/avif,image/webp,image/png,image/jpeg,image/*;q=0.8,*/*;q=0.5"
JSON_ACCEPT = "application/json"
ACCEPT_LANGUAGE = "en-US,en;q=0.9"
WIKI_PATH_PREFIX = "/wiki/"
WIKI_SUMMARY_URL = "https://{host}/api/rest_v1/page/summary/{title}"
WRITE_IMAGES_MAX = 4
IMAGE_ROUTE = "/v1/me/research/image?u="
FRAME_ROUTE = "/v1/me/research/{id}/frame"
SECONDS_PER_DAY = 86400
HTTP_OK = 200
READ_CHUNK_BYTES = 64 * 1024
SNIPPET_MAX_CHARS = 300
TITLE_MAX_CHARS = 200
SHORT_MAX_CHARS = 120
CAPTION_MAX_CHARS = 240
FACT_MAX_CHARS = 200
TABLE_COLUMNS_MAX = 8
URL_MAX_CHARS = 2000
SPEECH_FALLBACK_SENTENCES = 2
LOG_INDENT = 2
TEXT_TYPES = ("text/html", "application/xhtml", "text/plain")
IMAGE_MAGIC = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)
MAX_ACTIVE_ERROR = "too many research questions are running; wait for one to finish"
FAILED_TEXT = "the research could not be completed"
TOO_LONG_TEXT = "the research took too long"
MODEL_DOWN_TEXT = "the answer model did not respond"
FALLBACK_KEY = "fallback"
MAX_UTC_OFFSET_MIN = 14 * 60
# the class of a task's model calls: a question of the viewer runs interactive; a remark of watch along runs in the background
CALL_PRIORITY: ContextVar[int] = ContextVar("research_call_priority", default=INTERACTIVE)
NO_FUTURE_KEY_SUFFIX = ":wa"
SPEECH_DIR = "research-speech"
SPEECH_PENDING = "pending"
SPEECH_READY = "ready"
SPEECH_FAILED = "failed"
SUMMARY_CHARS = 500
DOCUMENT_KEY = "document"
HERO_FRAME = "frame"
HTML_RE = re.compile(r"</?[A-Za-z][^<>]*>|<!--|<![A-Za-z]|<\?")
MD_IMAGE_RE = re.compile(r"!\[([^\]\n]*)\]\(([^)\s]*)\)")
HEADING_RE = re.compile(r"^#{1,6}\s")
SECTION_HEADING = "## "
CACHE_LOOKBACK = 5
NO_SEARCH_TEXT = (
    "Web search is not set up on this server, so this answer uses only what is on screen"
)
RESTARTED_TEXT = "Restarted after a server restart"
FALLBACK_NOTE = "The answer could not be structured, so this is the plain text of it."
NO_FRAME_TEXT = "No picture of the screen is available, so the answer uses the transcript and the screen details"
NO_FRAME_SCREEN_TEXT = (
    "No picture of the screen is available, so the answer uses the screen details"
)
NO_STATE_TEXT = "No picture and no screen state were available"
NO_SEARCH_NEEDED_TEXT = "No web search is needed for this question"
SEARCH_PLAN_FAILED_TEXT = "The search plan failed, so no web search"
PROMPT_VERSION = "UTB-690-r1"
NO_SEARCH_INTENTS = frozenset({INTENT_SUMMARIZE, INTENT_SO_FAR})
SUMMARY_QUESTION = "Summarize this video."
INTENT_NOTES = {
    INTENT_SUMMARIZE: "The viewer asked for a summary of the video: say what the video itself says, from its transcript,"
    " and name its creator when the context names one.",
    INTENT_SO_FAR: "The viewer asked what happened so far: tell only what the transcript up to the position says.",
}
NO_BODY_NOTE = (
    "The video could not be read. Say in one plain sentence that you could not read this video, give the reason in a few"
    " words and offer to transcribe it. Do not summarise it from the title, the channel or the description."
)
NO_BODY_INTENTS = frozenset({INTENT_SUMMARIZE, INTENT_SO_FAR})
RESOLVE_GAPS_PREFIX = "Could not read the video: "

# Cues of several words count anywhere. A bare word ("quick", "fast", ...) counts only at the start or end of the
# question or set off by punctuation, and not before a conjunction at the start, so titles such as "Fast and Furious"
# or "The Quick and the Dead" are left alone.
MULTI_CUE_RE = re.compile(
    r"(?<!\w)(?:be\s+quick|short\s+answer|in\s+one\s+line|k[ıiIİ]saca\s+anlat)(?!\w)[\s,.;:!?-]*",
    re.IGNORECASE,
)
SINGLE_CUE_RE = re.compile(
    r"(?<!\w)(?:quickly|quick|fast|briefly|h[ıiIİ]zl[ıiIİ]|k[ıiIİ]saca)(?!\w)[\s,.;:!?-]*",
    re.IGNORECASE,
)
REASON_TOGGLE = "toggle"
REASON_DEFAULT = "default"
REASON_CUE = "cue:"
CUE_STRIP = " ,;:!?.-"
CUE_BEFORE = ",;:!?.-("
CUE_AFTER = ",;:!?.-)"
TITLE_JOINERS = frozenset({"and", "ve", "the", "&", "or", "of", "a", "an", "ile"})
VISUAL_RE = re.compile(
    r"\b(?:this|these|those|that|he|she|they|identify|what\s+am\s+i\s+seeing|what\s+is\s+happening"
    r"|what\s+is\s+going\s+on)\b"
    r"|\bbura\w*|\bneres\w*|\b\u015fu\b|\bo\b|\bbu\s+kim\b|\b(?:ne|neden)\s+\w*yor\b",
    re.IGNORECASE,
)
NO_SUBJECT_WORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "be",
        "do",
        "does",
        "did",
        "you",
        "i",
        "me",
        "my",
        "can",
        "could",
        "would",
        "tell",
        "say",
        "know",
        "what",
        "which",
        "how",
        "when",
        "why",
        "about",
        "of",
        "to",
        "for",
        "on",
        "in",
        "at",
        "and",
        "or",
        "so",
        "please",
        "just",
        "it",
        "this",
        "that",
        "mi",
        "ve",
        "bir",
        "şey",
        "bana",
        "söyle",
        "anlat",
        "nedir",
        "ne",
        "bu",
        "kim",
        "nerede",
        "mı",
        "mu",
        "mü",
    }
)
CITATION_RE = re.compile(r"\[(\d{1,3})\]")
WORD_RE = re.compile(r"\w+", re.UNICODE)

PLAN_SYSTEM = (
    "You decide what web search a viewer's question needs. The context is the subject the question is about: the video"
    " or film on the TV, its creator and what the screen showed. Write queries only for facts the answer needs from"
    " outside the video (a person's career, a place's history, a product's price). Name the creator and the real subject"
    " in each query when the context names them; never search for the title or a summary of the video itself. Do not"
    " search for what a picture shows (what someone wears or holds, where the camera is). Each query is self-contained:"
    ' name the subject from the context, never "this" or "it". Reply with JSON only: {"queries":["..."]} with at most'
    " {count} queries; an empty list is valid and means no web search is needed. You may add the intent as"
    ' {"intent":"...","queries":[...]}.'
)
VISION_SYSTEM = (
    "Answer the viewer's question about this picture in at most 3 sentences. Name who or what it is when the picture"
    " shows it (readable text, logos, a face you can tie to the context). Do not describe clothing, colours, poses or"
    " the layout unless the question asks for them. Say 'the picture does not tell' when it does not."
)
WRITE_SYSTEM = (
    "You answer a viewer's question about what is on their TV, for a phone screen, the way a knowledgeable friend sitting"
    " beside him would. The context is the moment he started speaking: what the TV showed, its position and the"
    " context is the subject the question is about: the video's facts and its transcript (the whole video, or up to the"
    " position) are the truth about it. The picture description, when there is one, shows that same moment. The numbered"
    " sources are about the wider topic only, never a summary of this video. Say so when the context does not tell."
    " Reply with JSON only, no prose:\n"
    '{"spoken":"...","blocks":[...],"document":{...}}\n'
    "Answer the question he asked, about that moment, in the first sentence. Never open with what he is watching and never"
    " restate the title, season, episode or position unless the question asks for them. Do not summarise the episode or"
    " add an encyclopedia entry unless the question asks for that. Cite sources only when the answer depends on facts from"
    " outside the screen.\n"
    "spoken is only the answer, said out loud to a friend: 1 to 3 natural sentences, the first one answering, warm and"
    " lively, in the language of the question. No lists, no markdown, no citation markers, no URLs, no spelled-out"
    " symbols; write numbers and years the way they are spoken.\n"
    "Block types, in the order they should be shown (all optional):\n"
    '{"type":"text","markdown":"short paragraphs; **bold**, lists and [1] citations allowed"}\n'
    '{"type":"heading","text":"..."}\n'
    '{"type":"image","url":"<one of the listed image urls>","caption":"...","source_url":"<page url>"}\n'
    '{"type":"card","title":"...","subtitle":"...","image":"<listed image url>","url":"<source url>",'
    '"facts":[["label","value"]]}  (a person, place, film or product)\n'
    '{"type":"links","items":[{"title":"...","url":"<a source url>","site":"...","snippet":"..."}]}  (the sources you used,'
    " numbered in order; only these urls)\n"
    '{"type":"video","youtube_id":"<11 chars>","start_s":0,"title":"..."}\n'
    '{"type":"timeline","items":[{"t":"1:13","label":"..."}]}\n'
    '{"type":"quote","text":"...","source_url":"<source url>"}\n'
    '{"type":"table","columns":["..."],"rows":[["..."]]}\n'
    'document: {"title":"...","subtitle":"one line","hero_image":"<one of the listed image urls, or the word frame>",'
    '"markdown":"..."} is the long-form article the viewer reads on a page, and it answers the same question first. '
    "{document_style} Markdown only: a short lead paragraph with the answer, then ## sections only where the question"
    " needs them (for example Key facts as a table or list, People or places involved); no episode summary and no"
    " background unless asked. [n] citations, pictures only as ![caption](<listed image url>), never HTML.\n"
    "Speech: {speech}\n"
    "Rules: every fact from outside the screen context cites its source in the text as [n], where n is the position of"
    " the source in your links block, and there is one links block with the sources you cited. Use only urls from the"
    " list below, copied exactly. Never put HTML in any field. Answer in the language of the question. {style}"
)
SPEECH_STYLE = (
    "The first sentence of spoken answers the question. Never say what the viewer can see: no 'you are watching', no"
    " 'on your screen', no 'the thumbnail' or 'the card', no 'titled', and do not restate the title. Do not describe"
    " people, clothes, colours or layout unless he asks. Speak about the content: what is argued, shown, claimed or"
    " concluded. Name the creator only from a Creator line in the context; say the channel name and nothing about who"
    " they are unless the context gives a fact about them. Say 'a channel you follow' only when the context says he is"
    " subscribed. When the video could not be read, say so once in one short clause and offer to transcribe it; never"
    " summarise it from the title, the channel or the description. spoken is at most {spoken_words} words."
)
QUICK_STYLE = "Be brief: one short text block, at most one card or image."
ACCURATE_STYLE = "Be compact: lead with the answer, then only the detail that helps it; never pad to reach a length."
QUICK_DOCUMENT_STYLE = "As short as the answer allows, at most 300 words."
ACCURATE_DOCUMENT_STYLE = "As short as the answer allows, at most 900 words."
STYLE_TITLE_MIN_CHARS = 12
STYLE_BANNED_RE = re.compile(
    r"\byou(?:'|\u2019)?re\s+watching\b|\byou\s+are\s+(?:watching|looking\s+at)\b|\bon\s+your\s+screen\b"
    r"|\bthe\s+(?:thumbnail|card)\b|\btitled\b|\bizliyorsun\b|\bizlediğin\b|\bekranında\b|\bekranda\s+gördüğün\b",
    re.IGNORECASE,
)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
REPAIR_NOTE = "Your reply broke the schema. Problems:\n{problems}\nReply again with the corrected JSON only, same content."


class ResearchFailed(RuntimeError):
    """A failure whose message is safe to show to the viewer."""


class ResearchRefused(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _single_cue_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    for found in SINGLE_CUE_RE.finditer(text):
        word_end = found.start() + len(found.group().rstrip(CUE_AFTER + " "))
        before = text[: found.start()].rstrip()
        after = text[word_end:].lstrip()
        first_after = after.split(" ", 1)[0].lower().strip(CUE_AFTER) if after else ""
        set_off = before.endswith(tuple(CUE_BEFORE)) or after.startswith(tuple(CUE_AFTER))
        at_end = not after.strip(" .!?")
        at_start = not before and first_after not in TITLE_JOINERS
        if set_off or at_end or at_start:
            spans.append((found.start(), found.end()))
    return spans


def detect_mode(question: str, mode: str) -> tuple[str, str]:
    """The mode and the question to research. `auto` is quick when the question asks for speed (the cue is
    removed from the text), else accurate; a named mode is kept as asked."""
    resolved, text, _reason = resolve_mode(question, mode)
    return resolved, text


def resolve_mode(question: str, mode: str) -> tuple[str, str, str]:
    """`(mode, question, reason)`; the reason is `toggle` (the mode was named), `cue:<words>` (a speed cue in
    the question) or `default`."""
    text = " ".join(question.split())
    if mode != AUTO:
        return mode, text, REASON_TOGGLE
    spans = [(m.start(), m.end()) for m in MULTI_CUE_RE.finditer(text)]
    spans += [
        single
        for single in _single_cue_spans(text)
        if not any(single[0] < end and start < single[1] for start, end in spans)
    ]
    if not spans:
        return ACCURATE, text, REASON_DEFAULT
    cues = [text[start:end].strip(CUE_STRIP).lower() for start, end in sorted(set(spans))]
    for start, end in sorted(set(spans), reverse=True):
        text = text[:start] + " " + text[end:]
    return QUICK, " ".join(text.split()).strip(" ,.;:-"), REASON_CUE + ", ".join(cues)


def is_visual(question: str) -> bool:
    """A question that refers to the screen: a pointing word or a pronoun for a person, or no subject of its own.
    The contraction 's is read as "is" first, so "what's that" is a pointing question."""
    text = re.sub(r"['\u2019]s\b", " is", question.casefold())
    if VISUAL_RE.search(text):
        return True
    subjects = [w for w in WORD_RE.findall(text) if w not in NO_SUBJECT_WORDS]
    return not subjects


def normal_question(question: str) -> str:
    return " ".join(WORD_RE.findall(question.casefold()))


def screen_key(state: dict[str, Any], bucket_s: int) -> str:
    """What the TV showed, as far as the answer depends on it: the video or film and the position bucket."""
    if not state:
        return "none"
    position = bucket_of(float(state.get("position_s") or 0.0), bucket_s)
    film = state.get("film") or {}
    if state.get("screen") == "player" and state.get("video_id"):
        return f"yt:{state['video_id']}@{position}"
    if state.get("screen") == "film" and (film.get("id") or film.get("name")):
        return f"film:{film.get('id') or film.get('name')}@{position}"
    focused = (state.get("focused") or {}).get("video_id") or ""
    return f"{state.get('screen')}:{state.get('title') or ''}:{state.get('query') or ''}:{focused}"


def cache_key(question: str, state: dict[str, Any], mode: str, bucket_s: int, intent: str) -> str:
    raw = json.dumps(
        [
            normal_question(question),
            screen_key(state, bucket_s),
            mode,
            intent,
            PROMPT_VERSION,
            PACK_VERSION,
        ]
    )
    return hashlib.sha256(raw.encode()).hexdigest()


STALE_NOTE = "The TV had not reported for a while at that moment, so this may be out of date."
LATEST_NOTE = "The TV had reported nothing before that moment, so this is its latest state."


def public_state(state: dict[str, Any]) -> dict[str, Any]:
    """The screen snapshot a client may see: a film's stream address never leaves the server."""
    out = dict(state)
    film = out.get("film")
    if isinstance(film, dict):
        out["film"] = {k: v for k, v in film.items() if k != "stream_url"}
    return out


def norm_url(url: str) -> str:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip().lower()
    path = parts.path.rstrip("/")
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}{path}" + (
        f"?{parts.query}" if parts.query else ""
    )


def is_web_url(value: Any) -> bool:
    if not isinstance(value, str) or not value or len(value) > URL_MAX_CHARS:
        return False
    try:
        parts = urlsplit(value)
        parts.port  # noqa: B018 - a bad port raises ValueError
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


def is_wikimedia(host: str) -> bool:
    host = host.lower()
    return any(host == d or host.endswith("." + d) for d in WIKIMEDIA_DOMAINS)


def browse_headers(url: str, accept: str) -> dict[str, str]:
    """The request headers for a page or picture on the open web: a descriptive agent for Wikimedia, a browser's elsewhere."""
    agent = WIKIMEDIA_USER_AGENT if is_wikimedia(httpx.URL(url).host) else BROWSER_USER_AGENT
    return {"User-Agent": agent, "Accept": accept, "Accept-Language": ACCEPT_LANGUAGE}


def wikipedia_summary_url(url: str) -> str | None:
    """The REST summary address of a Wikipedia article url, or None for any other address."""
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        return None
    host = parsed.host.lower()
    path = parsed.raw_path.decode().split("?", 1)[0]
    if not (host == "wikipedia.org" or host.endswith(".wikipedia.org")):
        return None
    if not path.startswith(WIKI_PATH_PREFIX) or len(path) == len(WIKI_PATH_PREFIX):
        return None
    return WIKI_SUMMARY_URL.format(
        host=host, title=path[len(WIKI_PATH_PREFIX) :].replace("/", "%2F")
    )


def site_of(url: str) -> str:
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        host = ""
    return host.removeprefix("www.")


def sniff_image(data: bytes) -> str | None:
    for magic, kind in IMAGE_MAGIC:
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


# ---- page text ---------------------------------------------------------------------------------


class _PageText(HTMLParser):
    """The readable text of a page: paragraphs, list items and headings, without scripts, menus and forms."""

    SKIP = frozenset(
        {
            "script",
            "style",
            "noscript",
            "nav",
            "header",
            "footer",
            "aside",
            "form",
            "svg",
            "template",
            "iframe",
        }
    )
    BLOCK = frozenset(
        {"p", "li", "h1", "h2", "h3", "h4", "blockquote", "td", "th", "figcaption", "dd"}
    )
    MAIN = frozenset({"article", "main"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.main_depth = 0
        self.title = ""
        self.image: str | None = None
        self._in_title = False
        self._current: list[str] = []
        self.all_lines: list[str] = []
        self.main_lines: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.SKIP:
            self.skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.MAIN:
            self.main_depth += 1
        elif tag == "meta":
            mapping = dict(attrs)
            if mapping.get("property") in ("og:image", "twitter:image") and not self.image:
                self.image = mapping.get("content")
        if tag in self.BLOCK:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in self.MAIN and self.main_depth:
            self.main_depth -= 1
        if tag in self.BLOCK:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self.skip_depth:
            self._current.append(data)

    def _flush(self) -> None:
        line = " ".join("".join(self._current).split())
        self._current = []
        if len(line) < 2:
            return
        self.all_lines.append(line)
        if self.main_depth:
            self.main_lines.append(line)

    def close(self) -> None:
        super().close()
        self._flush()


def extract_page(html: str, limit: int) -> dict[str, Any]:
    """`{"title","text","image"}` of a page: the article or main element when there is one, else every paragraph."""
    parser = _PageText()
    try:
        parser.feed(html)
        parser.close()
    except (AssertionError, ValueError, RecursionError):
        pass
    lines = parser.main_lines or parser.all_lines
    seen: set[str] = set()
    kept: list[str] = []
    total = 0
    for line in lines:
        if line in seen:
            continue
        seen.add(line)
        kept.append(line)
        total += len(line) + 1
        if total >= limit:
            break
    return {
        "title": " ".join(parser.title.split())[:TITLE_MAX_CHARS],
        "text": "\n".join(kept)[:limit],
        "image": parser.image,
    }


# ---- sources and block validation -----------------------------------------------------------------


@dataclass
class Source:
    title: str
    url: str
    snippet: str = ""
    text: str = ""

    @property
    def site(self) -> str:
        return site_of(self.url)


@dataclass
class Found:
    """What the search and the pages gave the writer: numbered sources and the images it may use."""

    sources: list[Source] = field(default_factory=list)
    images: dict[str, tuple[str, str]] = field(default_factory=dict)

    def link_urls(self) -> dict[str, Source]:
        return {norm_url(s.url): s for s in self.sources}

    def image_urls(self) -> set[str]:
        return {norm_url(url) for url in self.images}


def _text(value: Any, limit: int) -> str | None:
    if isinstance(value, str) and value.strip():
        return (
            " ".join(value.split())[:limit] if limit <= CAPTION_MAX_CHARS else value.strip()[:limit]
        )
    return None


OPENING_RE = re.compile(
    r"^(?:you(?:['\u2019]|\s+a)re\s+watching|this\s+is\s+(?:the\s+)?(?:episode|video|film))",
    re.IGNORECASE,
)
MIN_NAME_CHARS = 3


def opening_problem(spoken: str, names: tuple[str, ...]) -> str | None:
    """A spoken answer whose first sentence names what is playing, or opens with a stock "you are watching"."""
    first = re.split(r"(?<=[.!?])\s", spoken.strip(), maxsplit=1)[0].casefold()
    if OPENING_RE.match(spoken.strip()) or any(
        len(name) >= MIN_NAME_CHARS and name.casefold() in first for name in names
    ):
        return "spoken must answer the question first and not name what is playing; drop the title and 'you are watching'"
    return None


def style_problems(spoken: str, names: tuple[str, ...], words_max: int) -> list[str]:
    """Speech rules the writer must follow: the opening, the title quoted, what the viewer can see, the word limit."""
    problems: list[str] = []
    if opening := opening_problem(spoken, names):
        problems.append(opening)
    elif any(
        len(name) >= STYLE_TITLE_MIN_CHARS and name.casefold() in spoken.casefold()
        for name in names
    ):
        problems.append("spoken must not quote the title; say what the video is about instead")
    if STYLE_BANNED_RE.search(spoken):
        problems.append(
            "spoken must not say what the viewer can see ('you are watching', 'on your screen', the thumbnail, the card)"
        )
    if len(spoken.split()) > words_max:
        problems.append(f"spoken must be at most {words_max} words")
    return problems


def mend_spoken(spoken: str, names: tuple[str, ...], words_max: int) -> str:
    """The second reply's speech without a repair: the sentences that break the style rules are dropped, then the text
    is cut at the last whole sentence within the word limit (or at the word limit when no sentence fits)."""
    sentences = [s for s in SENTENCE_SPLIT_RE.split(spoken.strip()) if s]
    kept = [s for s in sentences if not style_problems(s, names, words_max)]
    text = " ".join(kept) or spoken.strip()
    words = text.split()
    if len(words) <= words_max:
        return text
    taken: list[str] = []
    for sentence in SENTENCE_SPLIT_RE.split(text):
        count = len(sentence.split())
        if sum(len(t.split()) for t in taken) + count > words_max:
            break
        taken.append(sentence)
    return " ".join(taken) if taken else " ".join(words[:words_max])


def validate_answer(
    doc: Any,
    cfg: ResearchConfig,
    found: Found,
    question: str = "",
    strict_document: bool = True,
    names: tuple[str, ...] = (),
    strict_style: bool = True,
) -> tuple[dict[str, Any] | None, list[str]]:
    """`(answer, [])` for a valid reply, else `(None, problems)`. Only known keys are kept; urls must come from
    the sources and images the writer was given; citations must point at a links item. A reply whose speech breaks
    the style rules is a problem (repaired once); without `strict_style` the speech is mended instead."""
    problems: list[str] = []
    if not isinstance(doc, dict):
        return None, ["the reply must be a JSON object with spoken and blocks"]
    raw_blocks = doc.get("blocks")
    if not isinstance(raw_blocks, list) or not raw_blocks:
        return None, ["blocks must be a non-empty list"]
    if len(raw_blocks) > cfg.blocks_max:
        problems.append(f"at most {cfg.blocks_max} blocks")
        raw_blocks = raw_blocks[: cfg.blocks_max]
    allowed_links = found.link_urls()
    allowed_images = found.image_urls()
    blocks: list[dict[str, Any]] = []
    link_count = 0
    cited: set[int] = set()
    for index, raw in enumerate(raw_blocks):
        where = f"block {index + 1}"
        block = _validate_block(raw, where, cfg, allowed_links, allowed_images, problems)
        if block is None:
            continue
        if block["type"] == "links":
            if link_count:
                problems.append(f"{where}: only one links block")
                continue
            link_count = len(block["items"])
        if block["type"] == "text":
            cited.update(int(n) for n in CITATION_RE.findall(block["markdown"]))
        blocks.append(block)
    if link_count:
        for number in sorted(cited):
            if not 1 <= number <= link_count:
                problems.append(f"citation [{number}] has no links item")
        if not cited and any(b["type"] == "text" for b in blocks):
            problems.append("cite the sources in the text as [n]")
    elif found.sources and (cited or _cites(doc.get(DOCUMENT_KEY))):
        problems.append("add a links block with the sources you used and cite them as [n]")
    spoken = _text(doc.get("spoken"), cfg.spoken_max_chars)
    if spoken is None:
        first = next((b["markdown"] for b in blocks if b["type"] == "text"), "")
        spoken = speakable(first, cfg.spoken_max_chars)
    words_max = cfg.spoken_words_normal
    if strict_style:
        problems.extend(style_problems(spoken, names, words_max))
    else:
        spoken = mend_spoken(spoken, names, words_max)
    if problems:
        return None, problems
    answer = {"spoken": spoken[: cfg.spoken_max_chars], "blocks": blocks}
    document, doc_problems = validate_document(doc.get(DOCUMENT_KEY), cfg, found, link_count)
    if document is None:
        if strict_document:
            return None, doc_problems
        document = document_from_blocks(answer, found, question)
    answer[DOCUMENT_KEY] = document
    return answer, []


def _cites(raw: Any) -> bool:
    markdown = raw.get("markdown") if isinstance(raw, dict) else None
    return isinstance(markdown, str) and bool(CITATION_RE.search(markdown))


def validate_document(
    raw: Any, cfg: ResearchConfig, found: Found, link_count: int
) -> tuple[dict[str, Any] | None, list[str]]:
    """`(document, [])` for a valid article, else `(None, problems)`: no raw HTML, citations that have a links
    item, pictures only from the task's images, a hero picture from the same set or the frame."""
    if not isinstance(raw, dict):
        return None, ["document must be an object with title, subtitle, hero_image and markdown"]
    problems: list[str] = []
    markdown = raw.get("markdown")
    if not isinstance(markdown, str) or not markdown.strip():
        return None, ["document.markdown must be a non-empty string"]
    markdown = markdown.strip()
    if len(markdown) > cfg.document_max_chars:
        problems.append(f"document.markdown must be at most {cfg.document_max_chars} characters")
    if HTML_RE.search(markdown):
        problems.append("document.markdown must not contain HTML")
    for number in sorted({int(n) for n in CITATION_RE.findall(MD_IMAGE_RE.sub("", markdown))}):
        if not 1 <= number <= link_count:
            problems.append(f"document citation [{number}] has no links item")
    canonical = {norm_url(u): u for u in found.images}
    for _caption, url in MD_IMAGE_RE.findall(markdown):
        if norm_url(url) not in canonical:
            problems.append("document pictures must be one of the listed image urls")
            break
    else:
        markdown = MD_IMAGE_RE.sub(
            lambda m: f"![{m.group(1)}]({canonical[norm_url(m.group(2))]})", markdown
        )
    title = _text(raw.get("title"), TITLE_MAX_CHARS)
    if title is None:
        problems.append("document.title must be a non-empty string")
    subtitle = _text(raw.get("subtitle"), cfg.document_subtitle_max_chars) or ""
    hero = raw.get("hero_image")
    if isinstance(hero, str) and hero.strip() and hero.strip() != HERO_FRAME:
        hero = hero.strip()
        match = next((u for u in found.images if norm_url(u) == norm_url(hero)), None)
        if match is None:
            problems.append("document.hero_image must be a listed image url or the word frame")
        hero = match
    elif hero in (None, "", HERO_FRAME):
        hero = hero or None
    else:
        problems.append("document.hero_image must be a listed image url or the word frame")
        hero = None
    if problems:
        return None, problems
    return {
        "title": title,
        "subtitle": subtitle,
        "hero_image": hero,
        "markdown": markdown,
    }, []


def _table_markdown(columns: list[str], rows: list[list[str]]) -> str:
    cell = lambda v: str(v).replace("|", "/").replace("\n", " ")  # noqa: E731
    lines = ["| " + " | ".join(cell(c) for c in columns) + " |", "|" + " --- |" * len(columns)]
    lines += ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def document_from_blocks(answer: dict[str, Any], found: Found, question: str) -> dict[str, Any]:
    """An article assembled from validated blocks (the sources stay in the links block)."""
    parts: list[str] = []
    title = question
    for block in answer["blocks"]:
        kind = block["type"]
        if kind == "text":
            parts.append(block["markdown"])
        elif kind == "heading":
            parts.append(SECTION_HEADING + block["text"])
        elif kind == "card":
            title = block["title"] if title == question and block.get("title") else title
            lines = [SECTION_HEADING + block["title"]]
            if block.get("subtitle"):
                lines.append(block["subtitle"])
            if block.get("facts"):
                lines.append(_table_markdown(["Fact", "Value"], [list(f) for f in block["facts"]]))
            parts.append("\n\n".join(lines))
        elif kind == "image":
            parts.append(f"![{block.get('caption') or ''}]({block['url']})")
        elif kind == "table":
            parts.append(_table_markdown(block["columns"], block["rows"]))
        elif kind == "timeline":
            parts.append("\n".join(f"- **{i['t']}** {i['label']}" for i in block["items"]))
        elif kind == "quote":
            parts.append("> " + block["text"].replace("\n", "\n> "))
    markdown = "\n\n".join(parts)
    hero = first_image(answer) or (HERO_FRAME if not found.images else next(iter(found.images)))
    return {
        "title": (title or DEFAULT_QUESTION)[:TITLE_MAX_CHARS],
        "subtitle": "",
        "hero_image": hero,
        "markdown": markdown,
    }


def speakable(markdown: str, limit: int) -> str:
    """Plain words from some Markdown: citations, links and emphasis marks removed, the first sentences kept."""
    text = CITATION_RE.sub("", markdown)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_`#>]+", "", text)
    text = " ".join(text.split())
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(sentences[:SPEECH_FALLBACK_SENTENCES])[:limit]


def _validate_block(
    raw: Any,
    where: str,
    cfg: ResearchConfig,
    links: dict[str, Source],
    images: set[str],
    problems: list[str],
) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or raw.get("type") not in BLOCK_TYPES:
        problems.append(f"{where}: type must be one of {', '.join(BLOCK_TYPES)}")
        return None
    kind = raw["type"]

    def listed_items(field_name: str, limit: int) -> list[Any]:
        value = raw.get(field_name)
        if value in (None, ""):
            return []
        if not isinstance(value, list):
            problems.append(f"{where}: {field_name} must be a list")
            return []
        return value[:limit]

    def need(field_name: str, limit: int) -> str | None:
        value = _text(raw.get(field_name), limit)
        if value is None:
            problems.append(f"{where}: {kind} needs {field_name}")
        return value

    def image_ok(value: Any, field_name: str) -> str | None:
        if value in (None, ""):
            return None
        if not is_web_url(value) or norm_url(value) not in images:
            problems.append(f"{where}: {field_name} must be one of the listed image urls")
            return None
        return value

    def web_ok(value: Any, field_name: str, *, listed: bool = False) -> str | None:
        if value in (None, ""):
            return None
        if not is_web_url(value) or (listed and norm_url(value) not in links):
            problems.append(f"{where}: {field_name} must be one of the listed source urls")
            return None
        return value

    if kind == "text":
        markdown = need("markdown", cfg.text_max_chars)
        return {"type": kind, "markdown": markdown} if markdown else None
    if kind == "heading":
        text = need("text", SHORT_MAX_CHARS)
        return {"type": kind, "text": text} if text else None
    if kind == "image":
        url = image_ok(raw.get("url"), "url")
        if url is None:
            problems.append(f"{where}: image needs a listed image url")
            return None
        return {
            "type": kind,
            "url": url,
            "caption": _text(raw.get("caption"), CAPTION_MAX_CHARS) or "",
            "source_url": web_ok(raw.get("source_url"), "source_url", listed=True) or "",
        }
    if kind == "card":
        title = need("title", SHORT_MAX_CHARS)
        facts = []
        for pair in listed_items("facts", cfg.items_max):
            if isinstance(pair, list | tuple) and len(pair) == 2:
                label, value = _text(pair[0], SHORT_MAX_CHARS), _text(str(pair[1]), FACT_MAX_CHARS)
                if label and value:
                    facts.append([label, value])
        if title is None:
            return None
        return {
            "type": kind,
            "title": title,
            "subtitle": _text(raw.get("subtitle"), TITLE_MAX_CHARS) or "",
            "image": image_ok(raw.get("image"), "image") or "",
            "url": web_ok(raw.get("url"), "url", listed=True) or "",
            "facts": facts,
        }
    if kind == "links":
        items = []
        for item in listed_items("items", cfg.items_max):
            url = item.get("url") if isinstance(item, dict) else None
            if not is_web_url(url) or norm_url(url) not in links:
                problems.append(f"{where}: a links item url is not one of the listed source urls")
                continue
            source = links[norm_url(url)]
            items.append(
                {
                    "title": _text(item.get("title"), TITLE_MAX_CHARS) or source.title,
                    "url": source.url,
                    "site": source.site,
                    "snippet": _text(item.get("snippet"), SNIPPET_MAX_CHARS)
                    or source.snippet[:SNIPPET_MAX_CHARS],
                }
            )
        if not items:
            problems.append(f"{where}: links needs at least one listed source")
            return None
        return {"type": kind, "items": items}
    if kind == "video":
        video = raw.get("youtube_id")
        if not isinstance(video, str) or not VIDEO_ID_RE.match(video):
            problems.append(f"{where}: video needs an 11 character youtube_id")
            return None
        start = raw.get("start_s")
        start = (
            int(start)
            if isinstance(start, int | float) and not isinstance(start, bool) and start >= 0
            else 0
        )
        return {
            "type": kind,
            "youtube_id": video,
            "start_s": start,
            "title": _text(raw.get("title"), TITLE_MAX_CHARS) or "",
        }
    if kind == "timeline":
        items = []
        for item in listed_items("items", cfg.items_max * 2):
            if isinstance(item, dict):
                label, stamp = (
                    _text(item.get("label"), FACT_MAX_CHARS),
                    _text(str(item.get("t", "")), SHORT_MAX_CHARS),
                )
                if label and stamp:
                    items.append({"t": stamp, "label": label})
        if not items:
            problems.append(f"{where}: timeline needs items with t and label")
            return None
        return {"type": kind, "items": items}
    if kind == "quote":
        text = need("text", cfg.text_max_chars)
        if text is None:
            return None
        return {
            "type": kind,
            "text": text,
            "source_url": web_ok(raw.get("source_url"), "source_url", listed=True) or "",
        }
    columns = raw.get("columns")
    rows = raw.get("rows")
    if not isinstance(columns, list) or not isinstance(rows, list) or not columns:
        problems.append(f"{where}: table needs columns and rows")
        return None
    cols = [_text(str(c), SHORT_MAX_CHARS) or "" for c in columns[:TABLE_COLUMNS_MAX]]
    rows = [row for row in rows if isinstance(row, list)]
    body = [
        [(_text(str(cell), FACT_MAX_CHARS) or "") for cell in row[: len(cols)]]
        for row in rows[: cfg.table_rows_max]
        if isinstance(row, list)
    ]
    return {"type": "table", "columns": cols, "rows": body}


def fallback_answer(
    raw: str | None, found: Found, cfg: ResearchConfig, question: str = ""
) -> dict[str, Any]:
    """One text block from whatever the model wrote, with the sources that were read listed under it."""
    text = (raw or "").strip()
    try:
        doc = extract_json(text)
    except ValueError:
        doc = None
    if isinstance(doc, dict):
        blocks = doc.get("blocks")
        pieces = (
            [b.get("markdown") or b.get("text") for b in blocks if isinstance(b, dict)]
            if isinstance(blocks, list)
            else []
        )
        text = "\n\n".join(p for p in pieces if isinstance(p, str)) or str(doc.get("spoken") or "")
    text = re.sub(r"<[^>]+>", "", text).strip() or FALLBACK_NOTE
    blocks: list[dict[str, Any]] = [{"type": "text", "markdown": text[: cfg.text_max_chars]}]
    if found.sources:
        blocks.append(
            {
                "type": "links",
                "items": [
                    {
                        "title": s.title,
                        "url": s.url,
                        "site": s.site,
                        "snippet": s.snippet[:SNIPPET_MAX_CHARS],
                    }
                    for s in found.sources[: cfg.items_max]
                ],
            }
        )
    answer = {"spoken": speakable(text, cfg.spoken_max_chars), "blocks": blocks}
    answer[DOCUMENT_KEY] = document_from_blocks(answer, found, question)
    answer[FALLBACK_KEY] = True
    return answer


def first_image(answer: dict[str, Any] | None) -> str | None:
    for block in (answer or {}).get("blocks", []):
        if block["type"] == "image":
            return block["url"]
        if block["type"] == "card" and block.get("image"):
            return block["image"]
    return None


def fill_card_images(answer: dict[str, Any], found: Found) -> None:
    """Give every card without a picture the first picture the research found."""
    if not found.images:
        return
    lead = next(iter(found.images))
    for block in answer["blocks"]:
        if block["type"] == "card" and not block.get("image"):
            block["image"] = lead


def proxied(url: str | None) -> str:
    return IMAGE_ROUTE + quote(url, safe="") if url else ""


def client_document(document: dict[str, Any], frame_url: str | None) -> dict[str, Any]:
    """The document as clients get it: the hero and every picture in the Markdown go through the proxy route."""
    hero = document.get("hero_image")
    hero_url = (frame_url if hero == HERO_FRAME else proxied(hero)) if hero else None
    markdown = MD_IMAGE_RE.sub(
        lambda m: f"![{m.group(1)}]({proxied(m.group(2))})", document["markdown"]
    )
    return {**document, "hero_image": hero_url or None, "markdown": markdown}


def client_answer(
    answer: dict[str, Any] | None, frame_url: str | None = None
) -> dict[str, Any] | None:
    """The answer as clients get it: every image address is the backend's own proxy route."""
    if answer is None:
        return None
    blocks = []
    for block in answer["blocks"]:
        block = dict(block)
        if block["type"] == "image":
            block["url"] = proxied(block["url"])
        elif block["type"] == "card":
            block["image"] = proxied(block.get("image"))
        blocks.append(block)
    out: dict[str, Any] = {"spoken": answer["spoken"], "blocks": blocks}
    if answer.get(DOCUMENT_KEY):
        out[DOCUMENT_KEY] = client_document(answer[DOCUMENT_KEY], frame_url)
    return out


# ---- the service ---------------------------------------------------------------------------------------


def _in_window(start: float, end: float, position: float, window: float, no_future: bool) -> bool:
    """A transcript line near the position; with `no_future` only lines that ended before it."""
    if no_future:
        return position - window <= start and end <= position
    return abs(start - position) <= window


class ResearchService:
    def __init__(
        self,
        cfg: Config,
        db: Database,
        auth,
        user_providers,
        llm,
        screens: ScreenStore,
        frames: ScreenFrames,
        transcripts,
        content: ContentService,
        clock=time.time,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver=system_resolver,
    ):
        self.cfg, self.db, self.auth = cfg, db, auth
        self.user_providers, self.llm = user_providers, llm
        self.screens, self.frames, self.transcripts = screens, frames, transcripts
        self.context = ContextFetcher(cfg, transcripts, content, clock=clock)
        self.clock, self.transport, self.resolver = clock, transport, resolver
        self.speech_transport: httpx.AsyncBaseTransport | None = None
        self.images = FrameCache(cfg.research.image_cache_mb * 1024 * 1024)
        self.sessions = SessionStore(db, clock)
        self._tasks: list[asyncio.Task] = []
        self._speech_jobs: set[asyncio.Task] = set()
        self._tts_gate = asyncio.Semaphore(1)
        self._queue: asyncio.Queue[int] | None = None
        self._changed = asyncio.Event()

    # -- tasks

    def submit(
        self,
        user: str,
        question: str,
        mode: str,
        device: str | None,
        parent_id: int | None = None,
        session_id: int | None = None,
        utc_offset_min: int = 0,
        *,
        no_future: bool = False,
        background: bool = False,
        onset_ago_ms: float | None = None,
        onset_source: str | None = None,
        snapshot_of: int | None = None,
    ) -> dict[str, str]:
        """`no_future` marks research for watch along: it reads no transcript after the position and never shares
        an answer with other tasks. `background` also runs its model calls in the background class."""
        rc = self.cfg.research
        parent = None
        if session_id is not None and parent_id is None:
            raise ResearchRefused(400, "session_id needs the parent_id of the task it follows")
        if abs(utc_offset_min) > MAX_UTC_OFFSET_MIN:
            raise ResearchRefused(400, "utc_offset_min must be a time zone offset in minutes")
        if parent_id is not None:
            parent = self.db.one(
                "SELECT id, session_id FROM research_tasks WHERE id=? AND user=?", [parent_id, user]
            )
            if parent is None or parent["session_id"] is None:
                raise ResearchRefused(404, "no such research to follow up")
            if session_id is not None and session_id != int(parent["session_id"]):
                raise ResearchRefused(400, "the follow-up belongs to another session")
        if mode not in MODES:
            raise ResearchRefused(400, "mode must be auto, quick or accurate")
        if len(question) > rc.question_max_chars:
            raise ResearchRefused(400, "the question is too long")
        active = self.db.one(
            "SELECT COUNT(*) AS n FROM research_tasks WHERE user=? AND status IN (?,?)",
            [user, QUEUED, WORKING],
        )
        if active and int(active["n"]) >= rc.max_active:
            raise ResearchRefused(429, MAX_ACTIVE_ERROR)
        resolved, text, reason = resolve_mode(question, mode)
        asked = text
        text = text or DEFAULT_QUESTION
        latest = self.screens.latest(user, device)
        state = (latest or {}).get("state") or {}
        task_device = (latest or {}).get("device")
        onset_at = None
        found = self.screens.onset_state(user, device, onset_ago_ms, onset_source or "page")
        if found is not None:
            resolved_at, onset_at = found
            state, task_device = resolved_at.state, resolved_at.device
        if snapshot_of is not None:
            # a retry asks about the screen of the failed task, not of now
            old = self.db.one(
                "SELECT device_id,screen,onset_at,onset_source FROM research_tasks WHERE id=? AND user=?",
                [snapshot_of, user],
            )
            if old is None:
                raise ResearchRefused(404, "no such research to copy the screen from")
            state, task_device = json.loads(old["screen"]), old["device_id"]
            onset_at, onset_source = old["onset_at"], old["onset_source"]
        now = self.clock()
        session = (
            int(parent["session_id"])
            if parent
            else self.sessions.join(user, state, now, utc_offset_min)
        )
        intent = intent_of(asked, subject_of(state))
        key = cache_key(text, state, resolved, rc.position_bucket_s, intent)
        task_id = self.db.execute_id(
            "INSERT INTO research_tasks(user,device_id,question,mode,status,screen,cache_key,created_at,updated_at,"
            "mode_reason,raw_question,session_id,parent_id,no_future,background,onset_at,onset_source,intent)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                user,
                task_device,
                text,
                resolved,
                QUEUED,
                json.dumps(state, separators=(",", ":"), ensure_ascii=False),
                key
                + (f":p{parent_id}" if parent_id is not None else "")
                + (NO_FUTURE_KEY_SUFFIX if no_future else ""),
                now,
                now,
                reason,
                question[: rc.question_max_chars],
                session,
                parent_id,
                int(no_future),
                int(background),
                onset_at,
                (onset_source or "page") if onset_at is not None else None,
                intent,
            ],
        )
        self.sessions.touch(session, now)
        if self._queue is not None:
            self._queue.put_nowait(task_id)
        self._notify()
        return {
            "id": str(task_id),
            "mode": resolved,
            "status": QUEUED,
            "mode_reason": reason,
            "session_id": str(session),
        }

    def _notify(self) -> None:
        event, self._changed = self._changed, asyncio.Event()
        event.set()

    def _set(self, task_id: int, status: str, **fields: Any) -> None:
        cols = {"status": status, "updated_at": self.clock(), **fields}
        assign = ", ".join(f"{k}=?" for k in cols)
        self.db.execute(f"UPDATE research_tasks SET {assign} WHERE id=?", [*cols.values(), task_id])
        self._notify()

    def step(self, task_id: int, kind: str, text: str) -> None:
        self.db.execute(
            "INSERT INTO research_steps(task_id,seq,kind,text,at) VALUES(?,"
            " (SELECT COALESCE(MAX(seq),0)+1 FROM research_steps WHERE task_id=?),?,?,?)",
            [task_id, task_id, kind, text, self.clock()],
        )
        self._notify()

    def requeue_stale(self) -> int:
        rows = self.db.all("SELECT id FROM research_tasks WHERE status=?", [WORKING])
        for row in rows:
            task_id = int(row["id"])
            self.step(task_id, STEP_CONTEXT, RESTARTED_TEXT)
            self._set(task_id, QUEUED, error=None, answer=None)
        return len(rows)

    def prune(self) -> None:
        cutoff = self.clock() - self.cfg.research.keep_days * SECONDS_PER_DAY
        old = [
            int(r["id"])
            for r in self.db.all(
                "SELECT id FROM research_tasks WHERE updated_at<? AND status IN (?,?)",
                [cutoff, DONE, FAILED],
            )
        ]
        for task_id in old:
            for table in ("research_steps", "research_urls"):
                self.db.execute(f"DELETE FROM {table} WHERE task_id=?", [task_id])
            self.db.execute("DELETE FROM research_tasks WHERE id=?", [task_id])
            self._speech_path(task_id).unlink(missing_ok=True)
        self.db.execute(
            "DELETE FROM research_sessions WHERE id NOT IN"
            " (SELECT session_id FROM research_tasks WHERE session_id IS NOT NULL)"
        )

    def start(self) -> None:
        if self._queue is not None:
            return
        self.prune()
        self.sessions.backfill()
        self.requeue_stale()
        self._queue = asyncio.Queue()
        for row in self.db.all(
            "SELECT id FROM research_tasks WHERE status=? ORDER BY id", [QUEUED]
        ):
            self._queue.put_nowait(int(row["id"]))
        self._tasks = [
            asyncio.create_task(self._worker()) for _ in range(self.cfg.research.workers)
        ]
        self.resume_speech()

    def resume_speech(self) -> None:
        """A voice that was being made when the server stopped is made again, so no player waits for ever."""
        for row in self.db.all(
            "SELECT id, answer FROM research_tasks WHERE speech_state=? AND status=?",
            [SPEECH_PENDING, DONE],
        ):
            task_id = int(row["id"])
            try:
                spoken = json.loads(row["answer"])["spoken"] if row["answer"] else ""
            except (ValueError, KeyError, TypeError):
                spoken = ""
            if not spoken or not self._speech_on():
                self._set(task_id, DONE, speech_state=SPEECH_FAILED)
            else:
                self._start_speech(task_id, spoken)
        self.db.execute(
            "UPDATE research_tasks SET speech_state=? WHERE speech_state=? AND status<>?",
            [SPEECH_FAILED, SPEECH_PENDING, DONE],
        )

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        jobs = list(self._speech_jobs)
        for job in jobs:
            job.cancel()
        await asyncio.gather(*self._tasks, *jobs, return_exceptions=True)
        self._tasks.clear()
        self._queue = None

    async def _worker(self) -> None:
        assert self._queue is not None
        while True:
            task_id = await self._queue.get()
            try:
                await self.run_one(task_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("a research task could not be recorded")

    async def run_one(self, task_id: int) -> None:
        row = self.db.one("SELECT * FROM research_tasks WHERE id=?", [task_id])
        if row is None or row["status"] != QUEUED:
            return
        self._set(task_id, WORKING)
        try:
            if self._reuse(row):
                return
        except Exception as exc:
            log.warning("a research cache lookup failed: %s", type(exc).__name__)
            self._set(task_id, FAILED, error=FAILED_TEXT, finished_at=self.clock())
            return
        user = self.auth.user_config(row["user"])
        if user is None:
            self._set(task_id, FAILED, error=FAILED_TEXT, finished_at=self.clock())
            return
        tokens = self._bind(user)
        try:
            answer = await asyncio.wait_for(
                self._pipeline(user, task_id, row), timeout=self.cfg.research.timeout_s
            )
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            self._set(task_id, FAILED, error=TOO_LONG_TEXT, finished_at=self.clock())
            return
        except Exception as exc:
            log.warning("a research task failed: %s", type(exc).__name__)
            public = str(exc) if isinstance(exc, ResearchFailed) else FAILED_TEXT
            self._set(task_id, FAILED, error=public, finished_at=self.clock())
            return
        finally:
            unbind_call(tokens)
        self._set(
            task_id,
            DONE,
            answer=json.dumps(answer, ensure_ascii=False),
            finished_at=self.clock(),
        )
        self._start_speech(task_id, answer["spoken"])

    def _bind(self, user: UserConfig):
        try:
            live = self.user_providers.get_live(user.name)
        except SecretsUnavailable:
            live = None
        return bind_call(user.name, UserProvider(*live) if live else None)

    def _reuse(self, row) -> bool:
        """Answer from a finished task with the same question, screen bucket and mode, when it is fresh enough."""
        ttl = self.cfg.research.cache_ttl_s
        earlier = None
        for candidate in self.db.all(
            "SELECT id, answer, frame, speech_state FROM research_tasks WHERE user=? AND cache_key=? AND status=? AND id<?"
            " AND finished_at>=? ORDER BY id DESC LIMIT ?",
            [row["user"], row["cache_key"], DONE, row["id"], self.clock() - ttl, CACHE_LOOKBACK],
        ):
            if candidate["answer"] and not json.loads(candidate["answer"]).get(FALLBACK_KEY):
                earlier = candidate
                break
        if earlier is None:
            return False
        task_id = int(row["id"])
        self.step(task_id, STEP_CONTEXT, "Answered from a recent identical question")
        self.db.execute(
            "INSERT OR REPLACE INTO research_urls(user,url,task_id) SELECT user,url,? FROM research_urls WHERE task_id=?",
            [task_id, earlier["id"]],
        )
        self._set(
            task_id,
            DONE,
            answer=earlier["answer"],
            frame=earlier["frame"],
            cached=1,
            finished_at=self.clock(),
        )
        if not self._copy_speech(int(earlier["id"]), earlier["speech_state"], task_id):
            self._start_speech(task_id, json.loads(earlier["answer"])["spoken"])
        return True

    # -- the spoken answer

    def _speech_path(self, task_id: int):
        return self.cfg.data_dir / SPEECH_DIR / f"{task_id}.mp3"

    def _copy_speech(self, source: int, state: str | None, target: int) -> bool:
        """A cached answer has the same words: its voice file is copied, not made again."""
        if state != SPEECH_READY or not self._speech_path(source).is_file():
            return False
        try:
            self._speech_path(target).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self._speech_path(source), self._speech_path(target))
        except OSError:
            return False
        self._set(target, DONE, speech_state=SPEECH_READY)
        return True

    def _speech_on(self) -> bool:
        rc = self.cfg.research
        return rc.tts_enabled and bool(rc.tts_url.strip())

    def _start_speech(self, task_id: int, spoken: str) -> None:
        """Make the audio of the answer in the background; the answer is already readable."""
        rc = self.cfg.research
        if not self._speech_on() or not spoken.strip() or self._queue is None:
            return
        self._set(task_id, DONE, speech_state=SPEECH_PENDING)
        job = asyncio.create_task(self._speak(task_id, spoken[: rc.tts_max_chars]))
        self._speech_jobs.add(job)
        job.add_done_callback(self._speech_jobs.discard)

    async def _speak(self, task_id: int, spoken: str) -> None:
        try:
            async with self._tts_gate:
                audio = await self._synthesize(spoken)
            path = self._speech_path(task_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(audio)
            self._set(task_id, DONE, speech_state=SPEECH_READY)
        except asyncio.CancelledError:
            raise
        except SpeechFailed as exc:
            log.warning("the spoken answer could not be made: %s", exc)
            self._set(task_id, DONE, speech_state=SPEECH_FAILED)
        except Exception as exc:
            log.warning("the spoken answer could not be stored: %s", type(exc).__name__)
            self._set(task_id, DONE, speech_state=SPEECH_FAILED)

    async def _synthesize(self, spoken: str) -> bytes:
        rc = self.cfg.research
        return await synthesize(
            spoken,
            url=rc.tts_url,
            model=rc.tts_model,
            voice=rc.tts_voice,
            speed=rc.tts_speed,
            key=read_key(rc.tts_key_file),
            timeout_s=rc.tts_timeout_s,
            sentence_max=rc.tts_sentence_max_chars,
            retry_wait_s=rc.tts_retry_wait_s,
            transport=self.speech_transport,
        )

    @property
    def tts_gate(self) -> asyncio.Semaphore:
        """The one-at-a-time lock of the speech service, shared with watch along."""
        return self._tts_gate

    def speech_of(self, user: str, task_id: int) -> bytes | None:
        row = self.db.one(
            "SELECT speech_state FROM research_tasks WHERE id=? AND user=?", [task_id, user]
        )
        if row is None or row["speech_state"] != SPEECH_READY:
            return None
        try:
            return self._speech_path(task_id).read_bytes()
        except OSError:
            return None

    # -- conversation

    def conversation(self, row) -> str:
        """The questions and answers this one follows (oldest first), for the writer and the planner."""
        rc = self.cfg.research
        chain: list[str] = []
        parent, seen = row["parent_id"], set()
        while parent is not None and parent not in seen and len(chain) < rc.followup_depth:
            seen.add(parent)
            earlier = self.db.one(
                "SELECT id,parent_id,question,answer FROM research_tasks WHERE id=? AND user=?",
                [parent, row["user"]],
            )
            if earlier is None:
                break
            answer = json.loads(earlier["answer"]) if earlier["answer"] else {}
            document = (answer.get("document") or {}).get("markdown") or ""
            chain.append(
                f"Q: {earlier['question']}\nA: {answer.get('spoken') or '(no answer)'}"
                + (f"\nArticle: {' '.join(document.split())[:SUMMARY_CHARS]}" if document else "")
            )
            parent = earlier["parent_id"]
        if not chain:
            return ""
        text = "\n\n".join(reversed(chain))
        return "Earlier in this conversation:\n" + text[-rc.followup_context_chars :]

    # -- the pipeline

    async def _pipeline(self, user: UserConfig, task_id: int, row) -> dict[str, Any]:
        """Subject and intent, the resolve step (the video's own text), the picture only for a visual question,
        the planner and the web search only when the intent needs them, then the writer."""
        rc = self.cfg.research
        state = json.loads(row["screen"])
        question, quick = row["question"], row["mode"] == QUICK
        no_future = bool(row["no_future"])
        CALL_PRIORITY.set(BACKGROUND if row["background"] else INTERACTIVE)
        subject = subject_of(state)
        intent = row["intent"] or intent_of(row["raw_question"] or "", subject)
        self.step(task_id, STEP_CONTEXT, _context_step(state, row["raw_question"]))
        pack = None
        if no_future:
            context = self._context(state, no_future=True)
        else:
            resolution = await self.context.resolve(subject, intent, row["mode"])
            pack = build(
                self.db,
                user.name,
                state,
                intent,
                identity_max_chars=rc.pack_identity_max_chars,
                others_max_chars=rc.pack_others_max_chars,
                gaps=resolution.gaps,
            )
            pack.body = resolution.body
            self.db.execute(
                "UPDATE research_tasks SET pack=? WHERE id=?", [pack.to_json(), task_id]
            )
            self._resolve_step(task_id, resolution)
            context = self._context(state, pack=pack)
        earlier = self.conversation(row)
        if earlier:
            context = f"{context}\n\n{earlier}"
        if question == DEFAULT_QUESTION and intent == INTENT_SUMMARIZE:
            question = SUMMARY_QUESTION
        description = None
        if intent == INTENT_VISUAL or (intent == INTENT_FACT and is_visual(question)):
            if _has_picture(state):
                description = await self._vision_bounded(task_id, state, question, quick, no_future)
            else:
                self.step(task_id, STEP_VISION, self._no_frame_text(state, no_future))
        if intent in NO_SEARCH_INTENTS:
            self.step(task_id, STEP_SEARCH, NO_SEARCH_NEEDED_TEXT)
            queries: list[str] = []
        elif rc.search_url:
            planner = (
                self._context(state, pack=pack, audience=AUDIENCE_PLANNER) if pack else context
            )
            queries = await self._plan(task_id, user, question, planner, description, quick)
        else:
            queries = []
        found = await self._search(task_id, queries)
        if not quick and rc.read_pages:
            await self._read(task_id, found)
        answer = await self._write(
            task_id, user, question, context, description, found, quick, _screen_names(state)
        )
        fill_card_images(answer, found)
        self._remember_urls(user.name, task_id, found, answer)
        return answer

    def _resolve_step(self, task_id: int, resolution: Resolution) -> None:
        if resolution.step:
            self.step(task_id, STEP_RESOLVE, resolution.step)
        elif resolution.gaps:
            reasons = "; ".join(gap["reason"] for gap in resolution.gaps)
            self.step(task_id, STEP_RESOLVE, RESOLVE_GAPS_PREFIX + reasons)

    def _context(
        self,
        state: dict[str, Any],
        *,
        no_future: bool = False,
        pack: Pack | None = None,
        audience: str = AUDIENCE_WRITER,
    ) -> str:
        rc = self.cfg.research
        lines: list[str] = []
        if state:
            onset = state.get(ONSET_KEY)
            if onset:
                lines.append(f"At the moment you started speaking: {digest(state)}")
                if onset.get("kind") == "stale":
                    lines.append(STALE_NOTE)
                elif onset.get("kind") == "latest":
                    lines.append(LATEST_NOTE)
            lines.append(f"Screen: {state.get('screen')}")
            for key, label in (("title", "Title"), ("query", "Search on screen")):
                if state.get(key):
                    lines.append(f"{label}: {state[key]}")
            film = state.get("film") or {}
            if film.get("name"):
                lines.append(f"Film: {film['name']}")
            if state.get("position_s") is not None:
                total = state.get("duration_s")
                lines.append(
                    f"Position: {clock_text(state['position_s'])}"
                    + (f" of {clock_text(total)}" if total else "")
                    + (" (paused)" if state.get("paused") else "")
                )
            if pack is None:
                focused = state.get("focused") or {}
                if focused.get("title"):
                    lines.append(f"Focused card: {focused['title']}")
                titles = [c.get("title") for c in state.get("visible") or [] if c.get("title")]
                if titles:
                    lines.append("Visible cards: " + "; ".join(titles))
                around = self._transcript_near(state, no_future=no_future)
                if around:
                    lines.append("Transcript near the position:\n" + around)
        if pack is not None:
            lines.append(render(pack, audience, body=False))
            if pack.intent in INTENT_NOTES:
                lines.append(INTENT_NOTES[pack.intent])
            if pack.body is None and pack.intent in NO_BODY_INTENTS:
                lines.append(NO_BODY_NOTE)
        text = "\n".join(lines)[: rc.context_max_chars] or "The TV has reported nothing."
        if pack is not None and pack.body and audience == AUDIENCE_WRITER:
            text = f"{text}\n{render_body(pack)}"
        return text

    def _transcript_near(self, state: dict[str, Any], *, no_future: bool = False) -> str:
        rc = self.cfg.research
        video = state.get("video_id") if state.get("screen") == "player" else None
        found = self.transcripts.cached(video) if video else None
        if found is None:
            return ""
        position = float(state.get("position_s") or 0.0)
        if found.segments:
            window = rc.transcript_window_s
            near = [
                f"[{clock_text(start)}] {text}"
                for start, end, text in found.segments
                if _in_window(start, end, position, window, no_future)
            ]
            if near:
                return "\n".join(near)[: rc.transcript_max_chars]
        return "" if no_future else found.text[: rc.transcript_max_chars]

    def _no_frame_text(self, state: dict[str, Any], no_future: bool) -> str:
        """The vision step's line without a picture: the transcript is named only when there is one."""
        if not state:
            return NO_STATE_TEXT
        if self._transcript_near(state, no_future=bool(no_future)):
            return NO_FRAME_TEXT
        return NO_FRAME_SCREEN_TEXT

    async def _vision_bounded(
        self, task_id: int, state: dict[str, Any], question: str, quick: bool, no_future: bool
    ) -> str | None:
        """Quick mode waits for the picture at most `quick_vision_timeout_s`; accurate mode waits as long as the task."""
        if not quick:
            return await self._vision(task_id, state, question, no_future)
        try:
            async with asyncio.timeout(self.cfg.research.quick_vision_timeout_s):
                return await self._vision(task_id, state, question, no_future)
        except TimeoutError:
            self.step(task_id, STEP_VISION, self._no_frame_text(state, bool(no_future)))
            return None

    async def _vision(
        self, task_id: int, state: dict[str, Any], question: str, no_future: bool = False
    ) -> str | None:
        rc = self.cfg.research
        try:
            jpeg = await self.frames.frame(state)
        except (FrameUnavailable, YoutubeError):
            self.step(task_id, STEP_VISION, self._no_frame_text(state, no_future))
            return None
        self.db.execute("UPDATE research_tasks SET frame=? WHERE id=?", [jpeg, task_id])
        self.step(task_id, STEP_VISION, "Looking at the picture")
        task = self.cfg.llm.cuts_vision or self.cfg.llm.summary
        image = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
        messages = [
            {"role": "system", "content": VISION_SYSTEM},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Question: {question}"},
                    {"type": "image_url", "image_url": {"url": image}},
                ],
            },
        ]
        try:
            return await self.llm.chat(
                task,
                messages,
                model=rc.vision_model or None,
                max_tokens=rc.vision_max_tokens,
                priority=CALL_PRIORITY.get(),
                feature=task.feature,
            )
        except LLMError:
            self.step(task_id, STEP_VISION, "The picture could not be described")
            return None

    async def _plan(self, task_id, user, question, context, description, quick) -> list[str]:
        rc = self.cfg.research
        count = rc.quick_queries if quick else rc.accurate_queries
        parts = [f"Question: {question}", f"Context:\n{context}"]
        if description:
            parts.append(f"What the picture shows:\n{description}")
        messages = [
            {"role": "system", "content": PLAN_SYSTEM.replace("{count}", str(count))},
            {"role": "user", "content": "\n\n".join(parts)},
        ]
        try:
            raw = await self.llm.chat(
                self.cfg.llm.summary,
                messages,
                model=rc.plan_model or None,
                max_tokens=rc.plan_max_tokens,
                priority=CALL_PRIORITY.get(),
                feature=self.cfg.llm.summary.feature,
            )
            doc = extract_json(raw)
            listed = doc.get("queries") if isinstance(doc, dict) else None
            queries = (
                [q.strip() for q in listed if isinstance(q, str) and q.strip()]
                if isinstance(listed, list)
                else [question]
            )
        except LLMError:
            if is_visual(question):
                self.step(task_id, STEP_SEARCH, SEARCH_PLAN_FAILED_TEXT)
                return []
            queries = [question]
        except ValueError:
            queries = [question]
        queries = queries[:count]
        if queries:
            self.step(task_id, STEP_SEARCH, "Searching: " + "; ".join(queries))
        else:
            self.step(task_id, STEP_SEARCH, NO_SEARCH_NEEDED_TEXT)
        return queries

    async def _search(self, task_id: int, queries: list[str]) -> Found:
        rc = self.cfg.research
        found = Found()
        if not rc.search_url:
            self.step(task_id, STEP_SEARCH, NO_SEARCH_TEXT)
            return found
        if not queries:
            return found
        seen: set[str] = set()
        calls = [self._searx(q, category) for q in queries for category in _categories(rc)]
        for batch in await asyncio.gather(*calls, return_exceptions=True):
            if isinstance(batch, BaseException):
                continue
            category, results = batch
            for item in results:
                if category == "images":
                    image = item.get("img_src")
                    if (
                        is_web_url(image)
                        and image not in found.images
                        and len(found.images) < rc.search_images * 2
                    ):
                        found.images[image] = (
                            _text(item.get("title"), CAPTION_MAX_CHARS) or "",
                            item.get("url") if is_web_url(item.get("url")) else "",
                        )
                    continue
                url = item.get("url")
                if not is_web_url(url) or norm_url(url) in seen:
                    continue
                seen.add(norm_url(url))
                found.sources.append(
                    Source(
                        _text(item.get("title"), TITLE_MAX_CHARS) or site_of(url),
                        url,
                        _text(item.get("content"), SNIPPET_MAX_CHARS) or "",
                    )
                )
        found.sources = found.sources[
            : rc.search_results * (len(queries) if len(queries) < 3 else 3)
        ]
        self.step(
            task_id,
            STEP_SEARCH,
            f"Found {len(found.sources)} results and {len(found.images)} pictures",
        )
        return found

    async def _searx(self, query: str, category: str) -> tuple[str, list[dict[str, Any]]]:
        rc = self.cfg.research
        host = urlsplit(rc.search_url).hostname or ""
        url = httpx.URL(rc.search_url).copy_merge_params(
            {"q": query, "format": "json", "categories": category}
        )
        body = await self._get(
            str(url), allow_hosts=[host], limit=rc.search_max_bytes, timeout=rc.search_timeout_s
        )
        if body is None:
            return category, []
        try:
            doc = json.loads(body[0])
        except ValueError:
            return category, []
        results = (
            [r for r in doc.get("results") or [] if isinstance(r, dict)]
            if isinstance(doc, dict)
            else []
        )
        limit = rc.search_images if category == "images" else rc.search_results
        return category, results[:limit]

    async def _get(
        self,
        url: str,
        *,
        allow_hosts: list[str],
        limit: int,
        timeout: float,
        accept: str | None = None,
    ) -> tuple[bytes, str] | None:
        """`(body, content type)` of a 200 answer, read under `limit`; None for anything else. Never raises on the network."""
        rc = self.cfg.research
        try:
            async with guarded_get(
                url,
                allow_hosts=allow_hosts,
                max_redirects=rc.page_max_redirects,
                timeout_s=timeout,
                transport=self.transport,
                resolver=self.resolver,
                headers=browse_headers(url, accept) if accept else None,
            ) as resp:
                if resp.status_code != HTTP_OK:
                    return None
                declared = resp.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > limit:
                    return None
                body = bytearray()
                async for chunk in resp.aiter_bytes(READ_CHUNK_BYTES):
                    body.extend(chunk)
                    if len(body) > limit:
                        raise RequestTooLarge("too large")
                return bytes(body), resp.headers.get("content-type", "").lower()
        except (UrlRejected, RequestTooLarge, httpx.HTTPError, httpx.InvalidURL, OSError):
            return None

    async def _read(self, task_id: int, found: Found) -> None:
        rc = self.cfg.research
        gate = asyncio.Semaphore(rc.read_concurrency)
        targets = found.sources[: rc.read_pages]
        leads: dict[str, tuple[str, tuple[str, str]]] = {}

        async def one(source: Source) -> None:
            async with gate:
                got = await self._get(
                    source.url,
                    allow_hosts=[],
                    limit=rc.page_max_bytes,
                    timeout=rc.page_timeout_s,
                    accept=PAGE_ACCEPT,
                )
                lead = await self._wikipedia_lead(source.url)
            if lead:
                leads[source.url] = (lead, (source.title, source.url))
            if got is None or not any(kind in got[1] for kind in TEXT_TYPES):
                self.step(task_id, STEP_READ, f"Could not read {source.site}")
                return
            page = extract_page(got[0].decode("utf-8", errors="replace"), rc.page_max_chars)
            source.text = page["text"]
            image = page["image"]
            if image:
                image = _absolute(source.url, image)
                if is_web_url(image):
                    found.images.setdefault(image, (source.title, source.url))
            self.step(task_id, STEP_READ, f"Read {source.site}")

        await asyncio.gather(*(one(s) for s in targets))
        first = dict(leads[s.url] for s in targets if s.url in leads)
        found.images = {**first, **{u: m for u, m in found.images.items() if u not in first}}

    async def _wikipedia_lead(self, url: str) -> str | None:
        """The lead picture of a Wikipedia article from its REST summary, or None."""
        rc = self.cfg.research
        endpoint = wikipedia_summary_url(url)
        if endpoint is None:
            return None
        got = await self._get(
            endpoint,
            allow_hosts=[],
            limit=rc.page_max_bytes,
            timeout=rc.page_timeout_s,
            accept=JSON_ACCEPT,
        )
        if got is None:
            return None
        try:
            doc = json.loads(got[0])
        except ValueError:
            return None
        if not isinstance(doc, dict):
            return None
        for key in ("thumbnail", "originalimage"):
            entry = doc.get(key)
            image = entry.get("source") if isinstance(entry, dict) else None
            if is_web_url(image):
                return image
        return None

    async def _write(
        self,
        task_id,
        user,
        question,
        context,
        description,
        found: Found,
        quick: bool,
        names: tuple[str, ...] = (),
    ):
        rc = self.cfg.research
        task = (self.cfg.llm.summary if quick else self.cfg.llm.answer).model_copy(
            update={"max_tokens": rc.write_max_tokens}
        )
        model = (rc.quick_model if quick else rc.accurate_model) or None
        self.step(task_id, STEP_WRITE, "Writing the answer")
        system = (
            WRITE_SYSTEM.replace("{style}", QUICK_STYLE if quick else ACCURATE_STYLE)
            .replace("{document_style}", QUICK_DOCUMENT_STYLE if quick else ACCURATE_DOCUMENT_STYLE)
            .replace(
                "{speech}", SPEECH_STYLE.replace("{spoken_words}", str(rc.spoken_words_normal))
            )
        )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": _write_prompt(question, context, description, found)},
        ]

        async def ask(convo: list[dict[str, Any]]) -> str:
            return await self.llm.chat(
                task, convo, model=model, priority=CALL_PRIORITY.get(), feature=task.feature
            )

        raw: str | None = None
        for attempt in range(2):
            try:
                raw = await ask(messages)
            except LLMError:
                if raw is None:
                    raise ResearchFailed(MODEL_DOWN_TEXT) from None
                break
            try:
                answer, problems = validate_answer(
                    extract_json(raw),
                    rc,
                    found,
                    question,
                    strict_document=attempt == 0,
                    names=names,
                    strict_style=attempt == 0,
                )
            except ValueError:
                answer, problems = None, ["the reply was not valid JSON"]
            except (TypeError, AttributeError, KeyError):
                answer, problems = None, ["the reply had the wrong shape"]
            if answer is not None:
                return answer
            if attempt == 0:
                self.step(task_id, STEP_WRITE, "Fixing the answer format")
                messages = [
                    *messages,
                    {"role": "assistant", "content": raw},
                    {
                        "role": "user",
                        "content": REPAIR_NOTE.format(
                            problems="\n".join(f"- {p}" for p in problems)
                        ),
                    },
                ]
        return fallback_answer(raw, found, rc, question)

    def _remember_urls(self, user: str, task_id: int, found: Found, answer: dict[str, Any]) -> None:
        """The image addresses the proxy may fetch for this user: those the writer saw, and those in the answer."""
        urls = set(found.images)
        for block in answer["blocks"]:
            if block["type"] == "image":
                urls.add(block["url"])
            elif block["type"] == "card" and block.get("image"):
                urls.add(block["image"])
        document = answer.get(DOCUMENT_KEY) or {}
        urls.update(url for _caption, url in MD_IMAGE_RE.findall(document.get("markdown") or ""))
        if document.get("hero_image") and document["hero_image"] != HERO_FRAME:
            urls.add(document["hero_image"])
        for url in urls:
            self.db.execute(
                "INSERT OR REPLACE INTO research_urls(user,url,task_id) VALUES(?,?,?)",
                [user, url, task_id],
            )

    # -- reading

    def view(self, row, after: int = 0) -> dict[str, Any]:
        steps = self.db.all(
            "SELECT seq,kind,text,at FROM research_steps WHERE task_id=? AND seq>? ORDER BY seq",
            [row["id"], after],
        )
        answer = json.loads(row["answer"]) if row["answer"] else None
        end = row["finished_at"] or self.clock()
        return {
            "id": str(row["id"]),
            "question": row["question"],
            "mode": row["mode"],
            "status": row["status"],
            "error": row["error"],
            "steps": [
                {"seq": s["seq"], "kind": s["kind"], "text": s["text"], "at": float(s["at"])}
                for s in steps
            ],
            "answer": client_answer(
                answer, FRAME_ROUTE.format(id=row["id"]) if row["has_frame"] else None
            ),
            "mode_reason": row["mode_reason"] or REASON_DEFAULT,
            "session_id": str(row["session_id"]) if row["session_id"] is not None else None,
            "parent_id": str(row["parent_id"]) if row["parent_id"] is not None else None,
            "speech": row["speech_state"] or "none",
            "screen": public_state(json.loads(row["screen"])),
            "about": about_of(json.loads(row["screen"])),
            "frame_url": FRAME_ROUTE.format(id=row["id"]) if row["has_frame"] else None,
            "created_at": float(row["created_at"]),
            "seconds": round(max(0.0, float(end) - float(row["created_at"])), 1),
            "cached": bool(row["cached"]),
        }

    def one(self, user: str, task_id: int):
        return self.db.one(
            "SELECT id,user,question,mode,mode_reason,session_id,parent_id,speech_state,status,screen,answer,error,cached,"
            "created_at,finished_at,"
            "frame IS NOT NULL AS has_frame FROM research_tasks WHERE id=? AND user=?",
            [task_id, user],
        )

    def history(self, user: str, limit: int, before: int | None) -> list[dict[str, Any]]:
        rows = self.db.all(
            "SELECT id,question,mode,status,answer,created_at,session_id FROM research_tasks"
            " WHERE user=? AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT ?",
            [user, before, before or 0, limit],
        )
        out = []
        for row in rows:
            answer = json.loads(row["answer"]) if row["answer"] else None
            out.append(
                {
                    "id": str(row["id"]),
                    "question": row["question"],
                    "mode": row["mode"],
                    "status": row["status"],
                    "session_id": str(row["session_id"]) if row["session_id"] is not None else None,
                    "image": proxied(first_image(answer)) or None,
                    "spoken": (answer or {}).get("spoken"),
                    "created_at": float(row["created_at"]),
                }
            )
        return out

    async def wait(
        self, user: str, task_id: int, after: int, wait_s: float, disconnected
    ) -> dict[str, Any] | None:
        """The task, held until it has a step after `after`, finishes, or `wait_s` has passed."""
        deadline = time.monotonic() + wait_s
        while True:
            event = self._changed
            row = self.one(user, task_id)
            if row is None:
                return None
            fresh = self.db.one(
                "SELECT 1 AS x FROM research_steps WHERE task_id=? AND seq>? LIMIT 1",
                [task_id, after],
            )
            remaining = deadline - time.monotonic()
            if fresh or row["status"] in (DONE, FAILED) or remaining <= 0 or await disconnected():
                return self.view(row, after)
            try:
                await asyncio.wait_for(event.wait(), timeout=remaining)
            except TimeoutError:
                pass

    def frame_of(self, user: str, task_id: int) -> bytes | None:
        row = self.db.one("SELECT frame FROM research_tasks WHERE id=? AND user=?", [task_id, user])
        return bytes(row["frame"]) if row and row["frame"] is not None else None

    async def image(self, user: str, url: str) -> tuple[bytes, str] | None:
        """The picture at `url` if it appeared in this user's research results, fetched once and cached."""
        rc = self.cfg.research
        if not is_web_url(url) or not self.db.one(
            "SELECT 1 AS x FROM research_urls WHERE user=? AND url=?", [user, url]
        ):
            return None
        key = hashlib.sha256(url.encode()).hexdigest()
        data = self.images.get(key)
        if data is None:
            got = await self._get(
                url,
                allow_hosts=[],
                limit=rc.image_max_bytes,
                timeout=rc.image_timeout_s,
                accept=IMAGE_ACCEPT,
            )
            if got is None:
                return None
            data = got[0]
            if sniff_image(data) is None:
                return None
            self.images.put(key, data)
        kind = sniff_image(data)
        return (data, kind) if kind else None


def _absolute(page: str, image: str) -> str:
    if is_web_url(image):
        return image
    try:
        joined = str(httpx.URL(page).join(image))
    except (httpx.InvalidURL, ValueError):
        return ""
    return joined if is_web_url(joined) else ""


def _categories(rc: ResearchConfig) -> tuple[str, ...]:
    return ("general", "images") if rc.search_images else ("general",)


def _has_picture(state: dict[str, Any]) -> bool:
    return bool(
        state.get("video_id")
        or (state.get("film") or {}).get("stream_url")
        or (state.get("focused") or {}).get("video_id")
    )


def _context_step(state: dict[str, Any], raw: str | None = None) -> str:
    asked = f'Asked: "{raw[: SHORT_MAX_CHARS * 2]}". ' if raw else ""
    if not state:
        return asked + "The TV has reported nothing; answering from the question alone"
    title = state.get("title") or (state.get("film") or {}).get("name") or state.get("screen")
    return f"{asked}On screen: {title}"


def _screen_names(state: dict[str, Any]) -> tuple[str, ...]:
    """The title and film name on the snapshot: the spoken first sentence must not name them."""
    names = [state.get("title"), (state.get("film") or {}).get("name")]
    return tuple(n.strip() for n in names if isinstance(n, str) and n.strip())


def _write_prompt(question: str, context: str, description: str | None, found: Found) -> str:
    parts = [f"Question: {question}", f"Context:\n{context}"]
    if description:
        parts.append(f"What the picture shows:\n{description}")
    if found.sources:
        lines = []
        for number, source in enumerate(found.sources, start=1):
            lines.append(f"[{number}] {source.title} - {source.url}\n{source.snippet}")
            if source.text:
                lines.append("Page text: " + source.text)
        parts.append("Sources (numbered; copy urls exactly):\n" + "\n".join(lines))
    else:
        parts.append(
            "Sources: none; answer from the context and the picture description, and do not cite."
        )
    if found.images:
        parts.append(
            "Images you may use (copy urls exactly):\n"
            + "\n".join(
                f"- {url} ({caption})"
                for url, (caption, _page) in list(found.images.items())[:WRITE_IMAGES_MAX]
            )
        )
    return "\n\n".join(parts)
