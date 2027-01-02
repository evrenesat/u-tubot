"""Phone research: a question about what the TV shows, answered from the screen, the web and a vision model.

A question is a durable task (`research_tasks`): stored before any work, queued again at start. The worker runs a
fixed pipeline (context, resolve, vision, plan, search, read, write); every stage appends a `research_steps` row the phone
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
import math
import re
import shutil
import time
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlsplit

import httpx

from . import page_outcome, speed
from .browser_headers import ACCEPT_LANGUAGE, browser_headers
from .captions.asr import normalize_language
from .config import Config, ResearchConfig, UserConfig
from .content import tokens_of
from .db import Database
from .films import SOURCE_KIND_FILM, parse_source_key
from .ledger import CATEGORY_BUG
from .llm import (
    BACKGROUND,
    CUT_MARK,
    INTERACTIVE,
    TRUNCATION_RETRY_FACTOR,
    LLMError,
    extract_json,
)
from .llm_routes import (
    ROUTE_ACCURATE_WRITE,
    ROUTE_PLAN,
    ROUTE_QUICK_WRITE,
    ROUTE_RESOLVE,
    ROUTE_SCENE,
    ROUTE_VISION,
)
from .processed import EPISODE_SUFFIX_RE
from .research_context import (
    BUDGET_NOTE,
    NO_CAPTIONS_NOTE,
    CaptionLine,
    Episode,
    StableCaptions,
    budget_chars,
    hidden_runs,
    stable_captions,
)
from .research_lang import (
    OTHER,
    drop_other_sentences,
    other_language,
    question_language,
)
from .research_reply import (
    clean_text,
    extract_text,
    looks_like_json,
    parse_reply,
    raw_for_log,
    sanitise_spoken,
)
from .research_sessions import KIND_OTHER, SessionStore, subject_of
from .research_speech import (
    FIRST_SEGMENT_MAX_CHARS,
    SpeechFailed,
    read_key,
    split_sentences,
    synthesize_sentences,
)
from .research_spoken import (
    DEFAULT_LEVEL,
    attach_levels,
    cut_short,
    level_of,
    spoken_cue,
    spoken_for,
)
from .researchmode.fetch import REFUSED
from .researchmode.urls import canonical_url, host_matches
from .screens import (
    AWAY,
    FILM_SOURCE_KEY,
    ONSET_KEY,
    SCREENS,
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
from .transcripts import NoCaptions
from .urlguard import RequestTooLarge, UrlRejected, guarded_get, system_resolver
from .userproviders import UserProvider, bind_call, unbind_call
from .videoref import VIDEO_ID_RE
from .vision_strip import contact_sheet, offset_label, strip_times
from .youtube import YoutubeError

if TYPE_CHECKING:
    from .web_reader import BrowserDriver

log = logging.getLogger("utubot.research")

QUICK, ACCURATE, AUTO, ARTICLE = "quick", "accurate", "auto", "article"
# Only `quick` changes the pipeline; article runs as Accurate until its own lane lands (UTB-1034).
MODES = (AUTO, QUICK, ACCURATE, ARTICLE)
QUEUED, WORKING, DONE, FAILED = "queued", "working", "done", "failed"
CANCELLED = "cancelled"
STEP_CONTEXT, STEP_VISION, STEP_SEARCH, STEP_READ, STEP_WRITE = (
    "context",
    "vision",
    "search",
    "read",
    "write",
)
BLOCK_TYPES = (
    "text",
    "heading",
    "image",
    "card",
    "links",
    "video",
    "timeline",
    "quote",
    "table",
    "spoiler",
)
SPOILER_TYPE = "spoiler"
DEFAULT_QUESTION = "What am I seeing?"
WIKIMEDIA_USER_AGENT = "u-tubot/1.0 (personal research assistant)"
WIKIMEDIA_DOMAINS = ("wikipedia.org", "wikimedia.org")
PAGE_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
IMAGE_ACCEPT = "image/avif,image/webp,image/png,image/jpeg,image/*;q=0.8,*/*;q=0.5"
JSON_ACCEPT = "application/json"
WIKI_PATH_PREFIX = "/wiki/"
WIKI_SUMMARY_URL = "https://{host}/api/rest_v1/page/summary/{title}"
WRITE_IMAGES_MAX = 4
IMAGE_ROUTE = "/v1/me/research/image?u="
FRAME_ROUTE = "/v1/me/research/{id}/frame"
SECONDS_PER_DAY = 86400
SECONDS_PER_MINUTE = 60
HTTP_OK = 200
# a plain page read that ended on one of these was refused by the site and may need the owner's sign-in (UTB-1027-1)
SIGN_IN_STATUSES = frozenset({401, 403, 429})
NOTICE_KEY = "notice"
NOTICE_MESSAGE = "Some pages needed a sign-in"
READING_SITE_OK = "ok"
READING_SITE_SIGN_IN = "sign_in_required"
READING_SITE_UNKNOWN = "unknown"
READING_SITE_COLUMNS = "url, site_name, visit_count, last_read_at, sign_in_status"
READ_CHUNK_BYTES = 64 * 1024
SNIPPET_MAX_CHARS = 300
TITLE_MAX_CHARS = 200
MIN_CAST_NAME_CHARS = 4
SHORT_MAX_CHARS = 120
CAPTION_MAX_CHARS = 240
FACT_MAX_CHARS = 200
TABLE_COLUMNS_MAX = 8
URL_MAX_CHARS = 2000
# A film release names its series and its episode in its source key (`imdb:tt0204993:S5E10`); the keys of one
# series run from `imdb:<tt>:` up to the character after it, so the index on `source_key` answers the query.
SOURCE_KEY_PREFIX = "imdb:"
SOURCE_KEY_SERIES_END = ";"  # chr(ord(":") + 1): the exclusive upper bound of one series
FILM_SOURCE_KIND = SOURCE_KIND_FILM
# the releases of one series, by the index on `source_key` (`video_meta_source_key`): the range of the keys of the
# series, never a LIKE (a pattern would read the whole table)
SERIES_ROWS_SQL = (
    "SELECT video_id, json FROM video_meta"
    " WHERE json_extract(json,'$.source_key') >= ?"
    " AND json_extract(json,'$.source_key') < ?"
)
SPEECH_FALLBACK_SENTENCES = 2  # only for the short line built when the writer gave none
SPOILER_NGRAM = 5
# The hidden set is every run of the whole remainder of the title, so a run of ordinary dialogue that happens to be
# exclusive to it is more likely there than in a spoiler block the writer made; one word longer than SPOILER_NGRAM
# keeps a false cut rare (UTB-2514, review r0 finding 3) and still catches the review's own six-word example.
HIDDEN_NGRAM = SPOILER_NGRAM + 1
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
CANCELLED_TEXT = "the research was cancelled"
TOO_LONG_TEXT = "the research took too long"
MODEL_DOWN_TEXT = "the answer model did not respond"
FALLBACK_KEY = "fallback"
TASTE_KEY = "taste"
QUALITY_KEY = "answer_quality"
QUALITY_FALLBACK = "fallback"
SCREEN_FALLBACK_TEXT = "On screen: {screen}."
GIVEUP_KEY = "giveup"
GIVEUP_STEP = "The answer says the sources do not tell; searching again with wider queries"
# what the answer says about a site the research browser met a sign-in wall on: the viewer has to sign in there
# (one line per answer language, English when the language has none — the same shape as CHATTER_ANSWERS)
SIGN_IN_NOTICE = "You need to sign in to {site} to read that page."
SIGN_IN_NOTICES = {
    "en": SIGN_IN_NOTICE,
    "tr": "Bu sayfayı okumak için {site} adresinde oturum açmanız gerekiyor.",
    "de": "Sie müssen sich bei {site} anmelden, um diese Seite zu lesen.",
    "fr": "Vous devez vous connecter à {site} pour lire cette page.",
    "es": "Necesitas iniciar sesión en {site} para leer esa página.",
    "it": "Devi accedere a {site} per leggere quella pagina.",
    "pt": "Você precisa iniciar sessão em {site} para ler essa página.",
    "nl": "Je moet inloggen bij {site} om die pagina te lezen.",
}
# the three ends of a page read through the research browser: the text is on the source, the page is behind a
# sign-in wall, or the read failed for another reason (a busy or down browser, a refused URL, a captcha page)
BROWSER_READ = "read"
BROWSER_SIGN_IN = "sign_in"
BROWSER_FAILED = "failed"
WIDE_QUERY_FORMS = ("wiki", "episode guide")
WIDE_RELATED_MAX = 2
# the canonical plot query shapes (UTB-1238): a short plain keyword query, never a stuffed or quoted one
PLOT_EPISODE_FORM = "{series} {name} episode plot"
PLOT_FILM_FORM = "{series} {year} film plot"
PLOT_RELATED_FORM = "{series} {name} plot"
SEASON_EPISODE_RE = re.compile(r"\bS\d{1,2}E\d{1,2}\b", re.IGNORECASE)
# the resolver's subject can spell the position out ("Season 5, Episode 10") and quote the episode name
# ('Stargate SG-1, Season 5, Episode 10, "2001"'); neither belongs in the name the plot queries and the
# subject terms are built from (UTB-1243 review)
SEASON_WORDS_RE = re.compile(r"\bseason\s+\d+\b", re.IGNORECASE)
EPISODE_WORDS_RE = re.compile(r"\bepisode\s+\d+\b", re.IGNORECASE)
EPISODE_QUOTE_RE = re.compile(r"[\"“”]")
YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
# an answer that points at its own hidden content ("behind a spoiler", "the spoiler is below", "hidden behind",
# Turkish "spoiler'ın arkasında") must carry that spoiler block; a bare "see below" is left to the text blocks and
# does not trip this. The Turkish half carries the postpositions, which Turkish writes as suffixes, and the shapes
# that point into or below the block ("spoiler içinde", "spoiler olarak aşağıda", "spoiler bölümünde").
BELOW_SPOILER_RE = re.compile(
    r"(?:behind|under|below)\s+(?:the|a|an|this|that|my|your|its)?\s*(?:spoiler|spoilers|hidden)"
    r"|(?:spoiler|spoilers|hidden)\s+(?:block\s+)?(?:is|are|sits|lies|waits|remains)?\s*(?:below|behind|under|hidden)"
    r"|hidden\s+(?:behind|below|under)"
    r"|(?:spoiler|gizli|gizil|sakl[ıi]|kapal[ıi])[\w’'`]*\s*"
    r"(?:olarak\s*)?"
    r"(?:(?:k[ıi]sm[ıi]|b[öo]l[üu]m)[\w’'`]*\s*)?"
    r"(?:arkas[ıi]nd|alt[ıi]nd|ard[ıi]nd|gerisind|sonras[ıi]nd|a[şs]a[ğg][ıi]d|i[çc]inde"
    r"|(?:k[ıi]sm[ıi]|b[öo]l[üu]m)[\w’'`]*)",
    re.IGNORECASE,
)
EVIDENCE_STEP = "No read page names the episode; searching the plot pages again"
# the lines a repair puts where a leaked sentence was: one per answer language, English when the language has none
# (the same shape as CHATTER_ANSWERS)
SPOILER_WARNING_DEFAULT = "What happens later in the story"
SPOILER_SPOKEN_DEFAULT = (
    "The answer is in the spoiler below, because it happens after where you are."
)
SPOILER_WARNING_DEFAULTS = {
    "en": SPOILER_WARNING_DEFAULT,
    "tr": "Hikâyede sonra olanlar",
    "de": "Was später in der Geschichte passiert",
    "fr": "Ce qui se passe plus loin dans l'histoire",
    "es": "Lo que pasa más adelante en la historia",
    "it": "Quello che succede più avanti nella storia",
    "pt": "O que acontece mais adiante na história",
    "nl": "Wat later in het verhaal gebeurt",
}
SPOILER_SPOKEN_DEFAULTS = {
    "en": SPOILER_SPOKEN_DEFAULT,
    "tr": "Cevap aşağıdaki spoiler'ın içinde; çünkü olay senin durduğun yerden sonra.",
    "de": "Die Antwort steht im Spoiler unten, denn sie passiert nach deiner Stelle.",
    "fr": "La réponse est dans le spoiler ci-dessous, car elle se passe après votre position.",
    "es": "La respuesta está en el spoiler de abajo, porque pasa después de donde estás.",
    "it": "La risposta è nello spoiler qui sotto, perché succede dopo il punto in cui sei.",
    "pt": "A resposta está no spoiler abaixo, porque acontece depois de onde você está.",
    "nl": "Het antwoord staat in de spoiler hieronder, omdat het gebeurt na jouw plek.",
}


def spoiler_warning_default(lang: str) -> str:
    """The one-line warning of a spoiler block whose warning is empty, in the answer's language."""
    return SPOILER_WARNING_DEFAULTS.get(lang, SPOILER_WARNING_DEFAULT)


def spoiler_spoken_default(lang: str) -> str:
    """The spoken line a repair puts where a leak was, in the answer's language."""
    return SPOILER_SPOKEN_DEFAULTS.get(lang, SPOILER_SPOKEN_DEFAULT)


SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
CONSISTENCY_SPOILER_PROBLEM = "the answer says the answer is below or behind a spoiler but carries no spoiler or text block with it"
CONSISTENCY_HEDGE_PROBLEM = (
    "the answer says the sources do not cover the episode, but a page that was read names it; answer from"
    " that page"
)
CONSISTENCY_NOTE = (
    "Your answer does not match the sources you were given. Problems:\n{problems}\nReply again with the"
    " corrected JSON only, same content."
)
MAX_UTC_OFFSET_MIN = 14 * 60
# the class of a task's model calls: a question of the viewer runs interactive; a remark of watch along runs in the background
CALL_PRIORITY: ContextVar[int] = ContextVar("research_call_priority", default=INTERACTIVE)
NO_FUTURE_KEY_SUFFIX = ":wa"
SPEECH_DIR = "research-speech"
SPEECH_PENDING = "pending"
SPEECH_READY = "ready"
SPEECH_FAILED = "failed"
SPEECH_NONE = "none"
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
NO_SEARCH_NEEDED_TEXT = "No web search is needed for this question"
PICK_STEP = "The resolver did not answer; the question asks for a pick, so the screen list is used"
QUICK_BUDGET_TEXT = "Quick answer time is up, answering from what is ready"
FALLBACK_NOTE = "The answer could not be structured, so this is the plain text of it."
REPAIR_FAILED = "the reply was not valid JSON"
TRUNCATED_NOTE = "the reply was cut off before its end"
SHORTER_NOTE = (
    "Your reply was cut off before its end. Reply again with the complete JSON object only, shorter:"
    " fewer and shorter blocks, the same fields."
)
REPLY_FAILED_LEDGER = "research reply could not be read as the answer JSON"
BROWSE_LIST_MAX_CHARS = 1500
BROWSE_TITLES_MAX = 6
BROWSE_ROWS_SHOWN_MAX = 8
PICK_QUERY_TITLES = 3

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
    r"\b(?:who(?:'s|\s+is|\s+are)?\s+(?:this|that|he|she|they|the)|what(?:'s|\s+is|\s+are)\s+(?:this|that|these|those|it)"
    r"|where(?:'s|\s+is|\s+was)\s+(?:this|that|it)|which\s+(?:one|film|movie|show|place|car|brand)"
    r"|identify|what\s+am\s+i\s+seeing|what\s+is\s+happening|what's\s+happening|kim\s+bu|bu\s+kim|bu\s+ne|nerede)\b",
    re.IGNORECASE,
)
CITATION_RE = re.compile(r"\[(\d{1,3})\]")
WORD_RE = re.compile(r"\w+", re.UNICODE)
# words that point at the screen: a question with one of them may use the screen subject (title, episode, channel)
DEICTIC_RE = re.compile(
    r"(?<!\w)(?:this|that|these|those|he|she|they|them|him|her|it|its|here|now|scene|episode|film|movie|show|video"
    r"|character|actor|actress|song|ending|watching|seeing|screen|bu|şu|bunu|bunun|bunlar|şunu|onu|onun|dizi|bölüm"
    r"|sahne|karakter|oyuncu|şarkı|izliyorum|izlediğim)(?!\w)",
    re.IGNORECASE,
)
# a question that asks for a pick: "what should I watch", "recommend", "suggest", the Turkish "ne izlesem", "öner..."
RECOMMEND_RE = re.compile(
    r"(?<!\w)(?:what\s+(?:should|shall|can|could)\s+i\s+(?:watch|see)|what\s+to\s+(?:watch|see)"
    r"|should\s+i\s+(?:watch|see)|recommend\w*|suggest\w*|worth\s+(?:watching|seeing)|best"
    r"|ne\s+izlesem|ne\s+izleyeyim|[öo]ner\w*|tavsiye\w*)(?!\w)",
    re.IGNORECASE,
)
# a question that asks how good something is or what it is about: "is X good", "worth it", "reviews"
JUDGE_RE = re.compile(
    r"(?<!\w)(?:is\s+.+?\s+(?:good|bad|boring|worth|great|overrated|scary|funny|slow|fun)"
    r"|worth\s+(?:it|a\s+watch)|reviews?|what\s+is\s+(?:this|it|that)\s+about"
    r"|s[ıi]k[ıi]c[ıi]\s+m[ıi]|iyi\s+mi)(?!\w)",
    re.IGNORECASE,
)
# words that leave the subject of a question open (a pronoun or 'why'): such a question follows the last one in its window
VAGUE_RE = re.compile(
    r"(?<!\w)(?:he|she|they|him|her|his|them|their|it|its|this|that|these|those|why|guy|man|woman"
    r"|bu|şu|neden|niye|adam|kadın)(?!\w)",
    re.IGNORECASE,
)
# an answer that gives up: the sources "do not tell", or the viewer is asked to name the film or episode. The Turkish
# half mirrors the English shapes (a give-up in the answer language), so a Turkish give-up is searched again and is
# not cached like a good answer; the other answer languages keep the English shapes until a card names them. The
# Turkish "bilinmiyor/bilmiyorum/bilemiyorum/söylemiyor" count only with a source or subject word near them (a bare
# one is a fact of a good answer), the verbs the viewer is asked to act with reject their infinitive ("filmi
# söylemek gerekirse" is no give-up), and "netle(?:ş|ştir)" is two shapes, not a character class.
GIVEUP_RE = re.compile(
    r"(?:do(?:es)?n['’]?t\s+(?:really\s+)?tell|do(?:es)?\s+not\s+(?:really\s+)?tell"
    r"|can\s*not\s+(?:really\s+)?(?:tell|determine|identify|know)|cannot\s+(?:really\s+)?(?:tell|determine|identify|know)"
    r"|unable\s+to\s+(?:tell|determine|identify|know)"
    r"|(?:name|tell)\s+(?:me\s+)?(?:the|which)\s+(?:film|movie|episode|series|show)"
    r"|which\s+(?:film|movie|episode|series|show)\s+(?:you|it|we)\s+(?:are|is)\s+(?:referring|meant)"
    r"|not\s+enough\s+(?:information|evidence|sources|details)"
    r"|bilgi\s+ver(?:miyor|miyorum|emiyor|emiyorum|ilemiyor|ilmemekte)"
    r"|\bbilgi\b\s+(?:yok|eksik|olmaz|bulunmuyor|bulunmamakta|bulamad[ıi][mk])"
    r"|s[öo]yleyemiyorum|s[öo]yleyemiyor|belirleyemiyorum|belirlenemiyor"
    r"|tan[ıi]mlayam[ıi]yorum|tan[ıi]mlanam[ıi]yor"
    r"|(?:kaynak|bilgi|delil|kan[ıi]t|film|b[öo]l[üu]m|dizi|yap[ıi]m|ad[ıi]|konu)\w*(?:\s+\S+){0,3}\s+(?:bilinmiyor|bilmiyorum|bilemiyorum|s[öo]ylemiyor)"
    r"|(?:kaynak|bu|şu|konu|film|b[öo]l[üu]m|dizi|yap[ıi]m)\w*(?:\s+\S+){0,2}\s+bahsetmi(?:yorum|yor)"
    r"|(?:film|b[öo]l[üu]m|dizi|yap[ıi]m)[\w]{0,2}?n\s+ad[ıi]n[ıi]\s+(?:s[öo]yle(?!(?:mek|mak))|belirt(?!mek)|adland[ıi]r(?!mek))"
    r"|(?:film|b[öo]l[üu]m|dizi|yap[ıi]m)y?[ıiuü]\s+(?:belirt(?!mek)|adland[ıi]r(?!mek)|s[öo]yle(?!(?:mek|mak))|netle(?:ştir(?!mek|mak)|ş(?!(?:tir)?(?:mek|mak))))"
    r"|hangi\s+(?:film|b[öo]l[üu]m|dizi)\w*\s+(?:kastetti|belirtmi|ad[ıi]n[ıi])"
    r"|yeterli\s+(?:bilgi|kan[ıi]t|kaynak|delil|detay)\w*\s+(?:yok|olmaz|eksik|bulunmamakta|bulunmuyor))",
    re.IGNORECASE,
)
SHORT_QUESTION_WORDS = 3
FILLER_RE = re.compile(r"^(?:(?:um+|uh+|erm?|okay\s+so)(?:[\s,.!?-]+|$))+", re.IGNORECASE)
TRAILING_ELLIPSIS_RE = re.compile(r"(?:\.{2,}|…)\s*$")
LOOP_MIN_WORDS, LOOP_MAX_WORDS, LOOP_MIN_COPIES = 2, 8, 3
CHATTER_ANSWER = "I hear you. Ask me anything."
SCREEN_BACKGROUND_RULE = (
    "Answer exactly what the user said, in their language. The screen context is background: use it only if the"
    " question refers to it or cannot be understood without it. Never describe the screen unless asked."
)
SPOILER_RULE = (
    "When the viewer watches a film or series (the context names a film, a series, a season, an episode or a"
    " position), the present is the position they are at. Anything after it (later in this episode, later episodes or"
    " seasons, endings, deaths, reveals) is a spoiler. Leave spoilers out unless the question clearly asks about the"
    ' future. If the answer needs one, put it ONLY in a block {"type":"spoiler","warning":"one short line, no spoiler'
    ' words","markdown":"..."} and never in text, document markdown, card, quote or spoken. When the subject of the'
    " question is ambiguous (for example 'that device'), take the thing visible on screen or named in the captions near"
    " the position, and say in one short line which one you mean."
)
CHATTER_RULE = (
    "When the user's text is not a question or request (a test, a greeting, a remark such as \"I'm just testing\" or"
    ' "can you hear me"), the answer is one short sentence that acknowledges it, for example: '
    + CHATTER_ANSWER
    + " It has no search, no screen description, no cards, no links, and spoken equals that sentence."
)
SPOKEN_RULE = (
    "spoken is the answer itself, said out loud to a friend who asked: one or two natural sentences, and the first"
    " sentence contains the answer (a name, a place, a year, a number, a yes or no). Never open with what the viewer"
    " is watching or doing, and never describe the screen unless the question asks what is on it. When you really do"
    " not know, say so plainly in the first sentence. No lists, no markdown, no citation markers, no URLs, no"
    " spelled-out symbols; write numbers and years the way they are spoken."
)
# a recommendation question on a browse screen is never answered with a refusal (UTB-1085-9): the writer is told to
# pick from the titles on screen when the search finds nothing, and a refusal that gets through is replaced by a
# short pick list that is not cached
NO_WEB_SOURCES = (
    "Sources: no web results. Answer from the screen context; when it lists titles and the question asks for a"
    " pick, recommend from that list."
)
RECOMMEND_RULE = (
    "When the context lists titles on the screen and the question asks for a recommendation, an opinion or how good"
    " a title is, never say you cannot answer. Recommend 2 to 4 titles from the list, one line each, and say what"
    " you based the picks on (the screen list and the sources, when there are some)."
)
# the shapes of a refusal that a pick question must not end with, English and Turkish
NO_ANSWER_RE = re.compile(
    r"(?<!\w)(?:can(?:'|\u2019)?t\s+(?:answer|tell)|cannot\s+(?:answer|tell)|can\s+not\s+(?:answer|tell)"
    r"|no\s+sources?\s+(?:were\s+|was\s+)?found"
    r"|no\s+web\s+results"
    r"|cevaplayam[ıi]yorum"
    r"|kaynak\s+bulunamad[ıi])(?!\w)",
    re.IGNORECASE,
)
# the share of the answer's text the matched words must make for it to count as a refusal: a good answer that
# mentions one of them in passing is below the share and is kept
NO_ANSWER_SHARE = 0.6
BEST_PICKS = 4
# the one-line head of a pick list, per answer language, English when the language has none (the same shape as
# CHATTER_ANSWERS)
PICKS_HEAD = {
    "en": "Here are picks from what is on screen:",
    "tr": "İşte ekranda olanlardan öneriler:",
    "de": "Hier sind Empfehlungen aus dem, was auf dem Bildschirm ist:",
    "fr": "Voici des choix parmi ce qui est à l'écran :",
    "es": "Estas son recomendaciones de lo que hay en pantalla:",
    "it": "Ecco dei consigli da ciò che è sullo schermo:",
    "pt": "Aqui estão sugestões do que está no ecrã:",
    "nl": "Hier zijn suggesties uit wat op het scherm staat:",
}


def picks_head(lang: str) -> str:
    """The pick list head in the answer's language, English when the language has none."""
    return PICKS_HEAD.get(lang, PICKS_HEAD["en"])


# the opening of the spoken line (UTB-669-2): a small model opens with what is playing although SPOKEN_RULE forbids
# it, so the first attempt is checked and asked once more. The two pattern sources are parts of the prompt version,
# so a changed rule is a changed cache key and an answer of the old rules is never served.
OPENING_RE_SOURCE = (
    r"^(?:you(?:\s+are|['’]re)\s+watching|this\s+is\s+(?:the|an)\s+(?:episode|video|film))"
)
OPENING_RE = re.compile(OPENING_RE_SOURCE, re.IGNORECASE)
OPENING_PROBLEM = (
    "spoken must answer the question first and not name what is playing;"
    " drop the title and 'you are watching'"
)
IDENTITY_RE_SOURCE = r"\b(?:title|called|name|named|identity)\b"
IDENTITY_RE = re.compile(IDENTITY_RE_SOURCE, re.IGNORECASE)
MIN_NAME_CHARS = 3
OPENING_KEPT_LOG = "research opening kept: %s"

PLAN_SYSTEM = (
    "You write web search queries that answer a viewer's question. Build each query from the resolved question: the"
    " question as the resolve step restated it, with the screen subject it names; when nothing was resolved, from the"
    " question you are given. When the question refers to the screen (this, he, the episode, what am I watching) the"
    " context says what is on the screen: then name that title, person or episode in the query, each query"
    ' self-contained (never "this" or "it"). When a subject is given, every query names it: the title, its season and'
    " episode and the episode name; one query asks for the plot or the ending, one for the related episodes. Write"
    " each query as a short plain keyword search of 3 to 7 words: no quotes, no question words and no abstract"
    " phrasing (outcome, warning message, what happens); an S05E10-style season and episode code only when it stands"
    ' alone in one query, never packed with the rest. One query is the plain plot query "<series> <episode name> episode'
    ' plot" (a film: "<title> <year> film plot"), short and exact. When the context names a person shown on screen,'
    " the query names him with the show or film and its episode, for his role in that title (never another show or"
    " film). When no web search is needed, reply with no queries. Reply with"
    ' JSON only: {"queries":["..."]} with at most {count} queries.'
)
RESOLVE_SYSTEM = (
    "The viewer is watching what the context shows and dictated the question by speech; the words may be wrong."
    " Assume the question is about what is on screen unless it clearly names another subject. Rewrite it as the"
    " question they most likely meant: self-contained, naming the title, the season and the episode and any earlier"
    ' episode it continues, in the question\'s own language. When the context has "Earlier in this conversation" the'
    " question follows those turns and the thread is one question: a follow-up that only adds context or corrects the"
    ' subject ("I mean this episode", "it continues the 2010 episode") is the earlier unanswered question restated'
    " with that context, and a follow-up after an answer that gave up is that earlier question asked again. The"
    " repaired question is then the whole thread in one self-contained question naming the title and the episode, never"
    " the follow-up alone. A word that is not in the context but sounds like a name in the cast (Kit for Kid or Kitt,"
    " Daniel for Danielle) is a misheard name: repair it to that name. A real name that is in the context is kept."
    " Never ask the viewer to clarify. Reply with JSON only:"
    ' {"about_screen":true or false,"confidence":0 to 1,"question":"the repaired question","subject":"the title,'
    ' season, episode and episode name the question is about","related":["related episodes"],"asks_future":true or'
    ' false,"changed":[["heard word","meant word"]]} confidence is how sure you are of the meaning, and changed is an'
    " empty list when nothing changed."
)
RESOLVED_STEP = "Resolved the question: {question}"
INTERPRET_HEARD_STEP = "Heard: {raw}"
INTERPRET_STEP = "Understood as: {question}"
INTERPRET_FAILED_STEP = "The question could not be checked; using it as heard"
LOW_CONFIDENCE_NOTE = (
    'The question was heard as "{heard}" and is understood as "{meant}", which is a guess. Say in one short line'
    " what you understood (for example \"I took 'Kit' to mean 'Kid'\"), then answer from the best reading with"
    " the scene brief; never ask the viewer a question back."
)
ASKS_FUTURE_NOTE = (
    "The question asks about what comes after the position; the future is what was asked for."
)
SCENE_SYSTEM = (
    "You write a short scene brief about what is on a viewer's TV, for the question they asked. From the title and"
    " episode on screen, the subtitles and transcript near the position (who speaks to whom, names said) and the"
    " picture description, write at most 5 short lines in plain text: the title and episode; the characters present,"
    " each by the name the captions or title give; a person recognised from the picture is named with the character"
    " he plays in THIS title (never a role from another show or film); who the question most likely means; what is"
    " happening. Say unknown for what the context does not show."
)
SCENE_CAST_RULE = (
    " The cast list names the actors and the characters they play in this title: use those names for who is who, and"
    " never name a character from another title. The episode synopsis may reveal what happens after the position: use"
    " it to know who is who and what the episode is about, and write nothing from it that happens after the position"
    " unless the question asks about the future."
)
SPOILER_BLOCK_NOTE = (
    "The episode synopsis below may describe events after the viewer's position. Anything after the position goes only"
    " into a spoiler block with a neutral warning, never in text."
)
SCENE_HEAD = "Scene brief (from the screen title, the captions and the picture):\n"
SCENE_FAILED_STEP = "The scene could not be described"
SCENE_STEP = "Scene: {brief}"
STRIP_NOTE = (
    "The viewer paused the picture at 0 s. The frames below run in time order, each labelled with its offset in"
    " seconds from the pause; the viewer may mean anything shown in this strip."
)
VISION_SYSTEM = (
    "You look at one frame of what a viewer sees on a TV and describe what matters for their question: who or what is"
    " shown, readable text, the setting, anything that names it. Be factual and short (at most 6 sentences). Say"
    " 'unknown' for what the picture does not show."
)
NO_PICTURE_SAID = "i could not get the picture from the film"
FILM_NO_PICTURE_STEP = "The picture of the film could not be taken"
FILM_HOST_REFUSED_STEP = " (the film host refused the request)"
FILM_NO_PICTURE = (
    "The picture of the film at the moment the viewer spoke could not be taken. Do not describe, name or guess who is"
    " shown. The spoken answer must say in one plain sentence: I could not get the picture from the film."
)
WRITE_SYSTEM = (
    "You answer a viewer's question for a phone screen, as a research assistant. The screen context is optional: it"
    " is given only when the question is about what the TV shows; otherwise answer from the question and the numbered"
    " sources. Use only the context, the frame description and the numbered sources. Never ask the viewer to name"
    " the film or the episode when the context names one; when the evidence is thin, give the most likely answer and"
    " say what is uncertain. Reply with JSON only, no prose:\n"
    '{"spoken":"...","blocks":[...],"document":{...}}\n' + SPOKEN_RULE + "\n"
    "Answer the question he asked, about the moment he started speaking, in the first"
    " sentence; never open with what he is watching; never restate the title, season,"
    " episode or position unless the question asks for them; no episode summary and no"
    " encyclopedia entry unless the question asks for it.\n"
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
    '{"type":"spoiler","warning":"one short line, no spoiler words","markdown":"..."}  (only what is after the position, see the rules)\n'
    'document: {"title":"...","subtitle":"one line","hero_image":"<one of the listed image urls, or the word frame>",'
    '"markdown":"..."} is the long-form article the viewer reads on a page. {document_style} Markdown only: a short lead'
    " paragraph that holds the answer, then ## sections only where the question needs them (for example Key facts as"
    " a table or list, People or places involved), [n] citations,"
    " pictures only as ![caption](<listed image url>), never HTML. Answer only what was asked: no suggestions of what"
    " to watch, read or do next, and no recommendation sections, unless the question asks for them.\n"
    "Rules: when the context names a person shown on screen, give his role in the title the context names, never one"
    " from another title. Every fact from outside the screen context cites its source in the text as [n], where n is the position of"
    " the source in your links block, and there is one links block with the sources you cited. Use only urls from the"
    " list below, copied exactly. Never put HTML in any field. {language_rule} "
    + SCREEN_BACKGROUND_RULE
    + " "
    + SPOILER_RULE
    + " The document title and subtitle come from the question or its answer, never from the screen context unless the"
    " question asks about the screen. " + CHATTER_RULE + " {style}"
)
QUICK_STYLE = "Be brief: one short text block, at most one card or image."
ACCURATE_STYLE = "Be compact: lead with the answer, then only the detail that helps it; never pad to reach a length."
QUICK_DOCUMENT_WORDS_MAX = 300
ACCURATE_DOCUMENT_WORDS_MAX = 900
QUICK_DOCUMENT_STYLE = f"As short as the answer allows, at most {QUICK_DOCUMENT_WORDS_MAX} words."
ACCURATE_DOCUMENT_STYLE = (
    f"As short as the answer allows, at most {ACCURATE_DOCUMENT_WORDS_MAX} words."
)
REPAIR_NOTE = "Your reply broke the schema. Problems:\n{problems}\nReply again with the corrected JSON only, same content."
PROMPT_PARTS = (
    "WRITE_SYSTEM",
    "QUICK_STYLE",
    "ACCURATE_STYLE",
    "QUICK_DOCUMENT_STYLE",
    "ACCURATE_DOCUMENT_STYLE",
    "REPAIR_NOTE",
    "OPENING_RE_SOURCE",
    "OPENING_PROBLEM",
    "MIN_NAME_CHARS",
    "IDENTITY_RE_SOURCE",
)


def prompt_version() -> str:
    raw = json.dumps([globals()[name] for name in PROMPT_PARTS])
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


PROMPT_VERSION = prompt_version()
LANGUAGE_NAMES = {
    "en": "English",
    "tr": "Turkish",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "it": "Italian",
    "pt": "Portuguese",
    "nl": "Dutch",
}
LANGUAGE_RULE = (
    "Write every field (spoken, blocks, document) in {language}. Screen text, captions and transcripts may be in other"
    " languages: translate what you use; quote original words only inside quotation marks."
)
LANGUAGE_PROBLEM = "{field} must be written in {language}"
LANGUAGE_FIELD_SPOKEN = "spoken"
LANGUAGE_FIELD_TEXT = "a text block"
LANGUAGE_FIELD_DOCUMENT = "document.markdown"
LANGUAGE_FAILED = "The answer could not be written in {language}."
LANGUAGE_SOURCE_ASKED = "asked"
LANGUAGE_SOURCE_TYPED = "typed"
LANGUAGE_SOURCE_LAST = "last"
LANGUAGE_SOURCE_DEFAULT = "default"
STEP_LANGUAGE_FIX = "Fixing the answer language"
TASTE_HEAD = "The user's taste (their own watching, for this answer only):"
TASTE_STEP = "Using your viewing history"
SPEECH_NO_VOICE = "no voice for {language}"
SPEECH_OFF_REASON = "off"
SPOKEN_OFF = "off"
SPOKEN_DETAILS = ("off", "short", "medium", "full")
DEFAULT_SPOKEN_DETAIL = "medium"
SPEECH_DROPPED_LOG = "a spoken sentence in another language was left out (%s)"
CHATTER_ANSWERS = {
    "en": CHATTER_ANSWER,
    "tr": "Sizi duyuyorum. Bana istediğinizi sorabilirsiniz.",
    "de": "Ich höre Sie. Fragen Sie mich alles.",
    "fr": "Je vous entends. Demandez-moi ce que vous voulez.",
    "es": "Te oigo. Pregúntame lo que quieras.",
    "it": "Ti sento. Chiedimi qualsiasi cosa.",
    "pt": "Estou ouvindo você. Pergunte-me o que quiser.",
    "nl": "Ik hoor je. Vraag me alles.",
}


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
    return bool(VISUAL_RE.search(question))


def normal_question(question: str) -> str:
    return " ".join(WORD_RE.findall(question.casefold()))


def refers_to_screen(question: str) -> bool:
    """True when the question points at the screen (this, he, the episode, what am I watching, ...)."""
    return bool(DEICTIC_RE.search(question))


def is_recommendation(question: str) -> bool:
    return bool(RECOMMEND_RE.search(question))


def is_judgement(question: str) -> bool:
    """A recommendation or a question about how good something is or what it is about: it needs the screen titles."""
    return is_recommendation(question) or bool(JUDGE_RE.search(question))


def screen_titles(state: dict[str, Any], limit: int = BROWSE_TITLES_MAX) -> list[str]:
    """The titles on screen, in order: the focused card, then the row cards, then the visible cards; no repeats."""
    names: list[str] = []
    for card in [
        (state.get("focused") or {}),
        *(c for r in state.get("rows") or [] for c in r.get("cards") or []),
    ]:
        if isinstance(card, dict) and card.get("title") and card["title"] not in names:
            names.append(card["title"])
    for card in state.get("visible") or []:
        if isinstance(card, dict) and card.get("title") and card["title"] not in names:
            names.append(card["title"])
    return names[:limit]


def fallback_query(question: str, titles: list[str]) -> str:
    """The one search a pick question gets when the planner returns no query: the first titles on screen."""
    names = "; ".join(titles[:PICK_QUERY_TITLES])
    if is_recommendation(question):
        return (f"best {names}" if names else question)[:TITLE_MAX_CHARS]
    return f"{question} {names}".strip()[:TITLE_MAX_CHARS]


@dataclass
class Resolved:
    """What the resolver made of the spoken question: the repaired question, the screen subject and its relations."""

    about_screen: bool = False
    question: str = ""
    subject: str = ""
    related: list[str] = field(default_factory=list)
    asks_future: bool = False
    changed: list[list[str]] = field(default_factory=list)
    confidence: float = 1.0


def _film_or_video(state: dict[str, Any]) -> bool:
    """True when a film or a video is on the screen (a paused film weighs to the screen: the viewer watched it)."""
    film = state.get("film") or {}
    return bool(state.get("video_id") or film.get("id") or film.get("name"))


def is_film_screen(state: dict[str, Any]) -> bool:
    """True when a film or an episode (not a YouTube video) is on the screen: the plot machinery (canonical plot
    queries, the evidence round, the subject-first order) is for these only (UTB-1238 final review)."""
    film = state.get("film") or {}
    return not state.get("video_id") and bool(film.get("id") or film.get("name"))


def resolve_fallback(state: dict[str, Any]) -> Resolved:
    """The resolver's answer when its JSON is unusable: the question is about the screen when a film is paused on it
    (a YouTube video keeps the old word gate, as when the resolver is down)."""
    return Resolved(about_screen=is_film_screen(state))


def parse_resolution(raw: Any, state: dict[str, Any]) -> Resolved:
    """The resolver's JSON as `Resolved`: a missing confidence is 1.0, one outside 0 to 1 is clamped, a non-number
    or a boolean is 0.0 and NaN or infinity is 0.0; a changed entry that is not a pair of strings is dropped and its
    words are cut to `SHORT_MAX_CHARS`. An unusable reply keeps `resolve_fallback(state)` (UTB-1094-4)."""
    doc = raw if isinstance(raw, dict) else None
    if doc is None:
        try:
            doc = extract_json(raw) if isinstance(raw, str) else None
        except ValueError:
            doc = None
    if not isinstance(doc, dict):
        return resolve_fallback(state)
    question_text = doc.get("question")
    question = (
        " ".join(question_text.split())[:TITLE_MAX_CHARS] if isinstance(question_text, str) else ""
    )
    subject_text = doc.get("subject")
    changed: list[list[str]] = []
    entries = doc.get("changed") if isinstance(doc.get("changed"), list) else []
    for pair in entries:
        if (
            isinstance(pair, (list, tuple))
            and len(pair) == 2
            and all(isinstance(word, str) for word in pair)
        ):
            changed.append([word[:SHORT_MAX_CHARS] for word in pair])
    confidence = doc.get("confidence", 1.0)
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        confidence = 0.0
    elif not math.isfinite(float(confidence)):
        confidence = 0.0
    else:
        confidence = min(max(float(confidence), 0.0), 1.0)
    return Resolved(
        about_screen=doc.get("about_screen") is True,
        question=question,
        subject=" ".join(str(subject_text).split()) if isinstance(subject_text, str) else "",
        related=[
            entry.strip()
            for entry in doc.get("related") or []
            if isinstance(entry, str) and entry.strip()
        ],
        asks_future=doc.get("asks_future") is True,
        changed=changed,
        confidence=confidence,
    )


def names_cast_of(question: str, cast: list[str]) -> bool:
    """True when the question names a person of the cast on screen (a character's or an actor's name, whole word,
    at least `MIN_CAST_NAME_CHARS` letters, case-insensitive)."""
    lowered = question.casefold()
    for name in cast:
        for part in re.findall(r"\w+", name):
            if len(part) >= MIN_CAST_NAME_CHARS and re.search(
                rf"(?<!\w){re.escape(part.casefold())}(?!\w)", lowered
            ):
                return True
    return False


def is_giveup(answer: dict[str, Any]) -> bool:
    """True when the answer gives up: its spoken line says the sources do not tell, or asks the viewer to name the
    film or episode. Only the spoken line counts: the text and the article legitimately say what a source does not
    tell ("historians cannot determine...") inside a good answer (UTB-1238 final review)."""
    return bool(GIVEUP_RE.search(answer.get("spoken") or ""))


def refused(answer: dict[str, Any]) -> bool:
    """A refusal is an answer whose wording is mostly refusal ("can't answer", "no sources found") or a give-up:
    a good answer that mentions one of them in passing is below the share and is kept."""
    if is_giveup(answer):
        return True
    texts = [str(answer.get("spoken") or "").strip()]
    texts += [
        str(b.get("markdown") or "").strip()
        for b in answer.get("blocks") or []
        if isinstance(b, dict)
    ]
    total = sum(len(t) for t in texts)
    matched = sum(len(m.group(0)) for t in texts for m in NO_ANSWER_RE.finditer(t))
    return matched > 0 and matched >= NO_ANSWER_SHARE * total


def stored_giveup(answer: str | None) -> bool:
    """True when the stored answer of a task is the give-up one: it is never cached, and its follow-up asks it
    again."""
    try:
        doc = json.loads(answer) if answer else {}
    except (TypeError, ValueError):
        return False
    return isinstance(doc, dict) and doc.get(GIVEUP_KEY) is True


def wider_queries(state: dict[str, Any], subject: str, related: list[str]) -> list[str]:
    """The broader queries of one more accurate round: the subject as the resolver named it, the canonical plot
    queries (the episode and the related episodes), its wiki page and its episode guide. Short and plain (UTB-1238).
    A YouTube video has no plot page, wiki page or episode guide: only the subject itself is searched wider
    (UTB-1243 review)."""
    name, tag = screen_names(state)
    base = subject.strip() or " ".join(part for part in (name, tag) if part)
    if not base:
        return []
    if state.get("video_id"):
        return [" ".join(base.split())]
    label = (
        " ".join(part for part in (series_name(state), episode_name(state, subject)) if part)
        or base
    )
    queries = [base] + plot_queries(state, subject, related)
    queries += [f"{label} {form}" for form in WIDE_QUERY_FORMS]
    out: list[str] = []
    for query in queries:
        query = " ".join(query.split())
        if query and query not in out:
            out.append(query)
    return out


def series_name(state: dict[str, Any]) -> str:
    """The series or film title on the screen, without its season, episode and episode name (UTB-1238)."""
    film = state.get("film") or {}
    name = str(film.get("name") or "").strip()
    if name:
        return name
    title = SEASON_EPISODE_RE.sub(" ", str(state.get("title") or ""))
    return " ".join(re.split(r"[·|]", title)[0].split()).strip()


def episode_name(state: dict[str, Any], subject: str) -> str:
    """The episode name of the subject, from the resolver's subject or the screen title, without the series name,
    the SxxExx code, a spelled-out "Season N, Episode N" and the quotes around the name (UTB-1238, UTB-1243
    review). Empty when neither names one."""
    series = series_name(state)
    low = series.lower()
    words = r"\s+".join(re.escape(part) for part in low.split()) if low else ""
    for text in (subject, state.get("title")):
        text = str(text or "").strip()
        if not text:
            continue
        rest = SEASON_EPISODE_RE.sub(" ", text)
        rest = SEASON_WORDS_RE.sub(" ", rest)
        rest = EPISODE_WORDS_RE.sub(" ", rest)
        if words:
            rest = re.sub(words, " ", rest, flags=re.IGNORECASE)
        rest = EPISODE_QUOTE_RE.sub("", rest)
        rest = re.sub(r"[·|]+", " ", rest)
        rest = " ".join(rest.split()).strip(" -–—:,.·|")
        if rest:
            return rest
    return ""


def plot_queries(state: dict[str, Any], subject: str, related: list[str]) -> list[str]:
    """The canonical plot queries built from the structured fields alone, never from the planner (UTB-1238): the
    subject episode's plot page, the film's plot page, and one per related episode. Short and plain."""
    series = series_name(state)
    if not series:
        return []
    film = state.get("film") or {}
    season, episode = film.get("season"), film.get("episode")
    queries: list[str] = []
    if isinstance(season, int) and isinstance(episode, int):
        name = episode_name(state, subject)
        if name:
            queries.append(PLOT_EPISODE_FORM.format(series=series, name=name))
    else:
        year = YEAR_RE.search(" ".join(str(part) for part in (subject, state.get("title")) if part))
        queries.append(PLOT_FILM_FORM.format(series=series, year=year.group() if year else ""))
    for entry in related[:WIDE_RELATED_MAX]:
        entry = " ".join(str(entry).split())
        if not entry:
            continue
        label = entry
        if series and label.lower().startswith(series.lower()):
            label = label[len(series) :].lstrip(" :-–—").strip()
        if label:
            queries.append(PLOT_RELATED_FORM.format(series=series, name=label))
    return [" ".join(query.split()) for query in queries]


def _host_matches(host: str, suffixes: list[str]) -> bool:
    """Suffix match on host labels: `www.example.com` matches `example.com`, never `noteexample.com`."""
    host = (host or "").lower().rstrip(".")
    return any(
        host == suffix or host.endswith("." + suffix)
        for suffix in (entry.strip().lower() for entry in suffixes)
    )


def _source_quality(source: Source, rc: ResearchConfig) -> int:
    """0 for a plot or reference page, 1 for an ordinary page, 2 for a social, podcast or download page (UTB-1238)."""
    host = site_of(source.url)
    if _host_matches(host, rc.preferred_source_hosts):
        return 0
    if _host_matches(host, rc.low_quality_source_hosts):
        return 2
    return 1


def rank_sources(sources: list[Source], rc: ResearchConfig) -> list[Source]:
    """The sources with the plot and reference pages first and the social, podcast and download pages last, each
    group keeping its search rank (UTB-1238)."""
    return sorted(sources, key=lambda source: _source_quality(source, rc))


def subject_terms(state: dict[str, Any], subject: str) -> list[str]:
    """The words a page must carry to be about the subject: the series title and the episode name (UTB-1238)."""
    terms = []
    series = series_name(state)
    if series:
        terms.append(series.casefold())
    name = episode_name(state, subject)
    if name:
        terms.append(name.casefold())
    return terms


def mentions_subject(source: Source, terms: list[str]) -> bool:
    """True when a read page's text carries every subject term, the series and the episode name (UTB-1238)."""
    if not terms or not source.text:
        return False
    text = source.text.casefold()
    return all(term in text for term in terms)


def any_mentions_subject(found: Found, terms: list[str]) -> bool:
    return any(mentions_subject(source, terms) for source in found.sources)


def merge_found(first: Found, more: Found) -> Found:
    """The sources of two search rounds, the earlier round first and no address twice, and both rounds' images: a
    wider round adds to what the first found, it never throws it away (UTB-1238 final review)."""
    seen = set(first.link_urls())
    sources = list(first.sources)
    for source in more.sources:
        if norm_url(source.url) not in seen:
            seen.add(norm_url(source.url))
            sources.append(source)
    return Found(sources, {**first.images, **more.images})


def subject_first(found: Found, terms: list[str]) -> None:
    """Put the read pages that name the subject first, each group keeping its rank, so the writer cites them (UTB-1238)."""
    found.sources.sort(key=lambda source: 0 if mentions_subject(source, terms) else 1)


def consistency_problems(answer: dict[str, Any], found: Found, terms: list[str]) -> list[str]:
    """The content problems an answer must not carry (UTB-1238): it points at a spoiler block it does not have, or it
    says the sources do not cover the episode while a read page names it."""
    problems: list[str] = []
    texts = [answer.get("spoken") or ""]
    texts += [b["markdown"] for b in answer.get("blocks", []) if b["type"] == "text"]
    points = any(BELOW_SPOILER_RE.search(text) for text in texts)
    spoiler = any(
        b["type"] == SPOILER_TYPE and (b.get("markdown") or "").strip()
        for b in answer.get("blocks", [])
    )
    if points and not spoiler:
        problems.append(CONSISTENCY_SPOILER_PROBLEM)
    if GIVEUP_RE.search(answer.get("spoken") or "") and any_mentions_subject(found, terms):
        problems.append(CONSISTENCY_HEDGE_PROBLEM)
    return problems


def _whole_word(word: str, text: str, *, exact_case: bool = False) -> bool:
    """True when `word` stands as a whole word in `text`: a name with an apostrophe or a dot matches, "her" does not
    match inside "here"."""
    flags = 0 if exact_case else re.IGNORECASE
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, flags) is not None


def opening_problem(spoken: str, names: tuple[str, ...]) -> str | None:
    """`OPENING_PROBLEM` when the spoken line opens with a stock "you are watching" or with the title of what is
    playing, else None (UTB-669). Only the first sentence is read: the title later in the answer is the answer. A
    name counts as a whole word and keeps its capitals, so a film called "Her" does not reject the pronoun "her"."""
    line = spoken.strip()
    first = re.split(SENTENCE_SPLIT_RE, line, maxsplit=1)[0]
    if OPENING_RE.match(line) or any(
        len(name) >= MIN_NAME_CHARS and _whole_word(name, first, exact_case=True) for name in names
    ):
        return OPENING_PROBLEM
    return None


def _names_for(state: dict[str, Any], raw_question: str) -> tuple[str, ...]:
    """The names of what is playing that a spoken opening may not name (UTB-669-2): the title of a player screen, the
    name of a film screen. No other screen carries one (a browse screen's title is its own, "Home"), and nothing is
    guarded when the question asks for the title or already names it."""
    if state.get("screen") == "player":
        names = [state.get("title")]
    elif state.get("screen") == "film":
        film = state.get("film") or {}
        names = [film.get("name"), state.get("title")]
    else:
        return ()
    asked = normal_question(raw_question or "")
    if IDENTITY_RE.search(asked):
        return ()
    out: list[str] = []
    for name in names:
        if not isinstance(name, str) or not name.strip() or name.strip() in out:
            continue
        if not _whole_word(normal_question(name), asked):
            out.append(name.strip())
    return tuple(out)


def _opening_of(
    answer: dict[str, Any] | None, names: tuple[str, ...], description: str | None
) -> str | None:
    """The opening problem of an answer, or None: a give-up and the fixed wording of a film with no picture are
    never asked again for their opening, and a chatter line never reaches the writer (UTB-669-2)."""
    if not names or answer is None or is_giveup(answer) or description == FILM_NO_PICTURE:
        return None
    return opening_problem(str(answer.get("spoken") or ""), names)


def _word(text: str) -> str:
    return re.sub(r"[^\w']", "", text.replace("\u2019", "'").casefold())


def _keys(text: str) -> list[str]:
    return [key for key in (_word(token) for token in text.split()) if key]


def _partial(keys: list[str], phrase: list[str], pos: int, words: list[str]) -> int:
    """Words of a cut-off copy of `phrase` at `pos`: every word whole but the last, which is a prefix of its phrase word."""
    rest = keys[pos : pos + len(phrase)]
    if not rest or len(rest) > len(phrase) or rest == phrase[: len(rest)]:
        return 0
    head, last = rest[:-1], rest[-1]
    if head == phrase[: len(head)] and phrase[len(rest) - 1].startswith(last) and last:
        return len(rest)
    return 0


def _loop_at(keys: list[str], start: int, size: int) -> tuple[int, int] | None:
    """`(copies, partial)` when the phrase of `size` words at `start` repeats three times or more, a cut-off last
    copy counting as one; `partial` is its number of words (0 when the copies are whole). None otherwise."""
    phrase = keys[start : start + size]
    if len(phrase) < size:
        return None
    copies, pos = 0, start
    while keys[pos : pos + size] == phrase:
        copies += 1
        pos += size
    partial = _partial(keys, phrase, pos, phrase)
    if copies + (1 if partial else 0) < LOOP_MIN_COPIES:
        return None
    return copies, partial


def _loop_span(keys: list[str], start: int) -> tuple[int, int, int] | None:
    """`(size, copies, partial)` of the shortest phrase that repeats from `start`."""
    for size in range(LOOP_MIN_WORDS, LOOP_MAX_WORDS + 1):
        found = _loop_at(keys, start, size)
        if found is not None:
            return (size, *found)
    return None


def _prepared(text: str) -> str:
    text = " ".join(text.split())
    text = FILLER_RE.sub("", text)
    return TRAILING_ELLIPSIS_RE.sub("", text).strip()


def is_asr_loop(text: str) -> bool:
    """True when the whole transcript is one phrase repeated (a speech recogniser stuck on its last words)."""
    keys = [_word(token) for token in _prepared(text).split()]
    span = _loop_span(keys, 0)
    if span is None:
        return False
    size, copies, partial = span
    return copies * size + partial == len(keys)


def clean_question(text: str) -> str:
    """The question as the user meant it: leading filler, a trailing "...", repeated phrases (one copy kept) and a
    cut-off last word that repeats an earlier longer word are removed. The raw text is kept elsewhere."""
    tokens = _prepared(text).split()
    keys = [_word(token) for token in tokens]
    out: list[str] = []
    pos = 0
    while pos < len(tokens):
        span = _loop_span(keys, pos)
        if span is None:
            out.append(tokens[pos])
            pos += 1
            continue
        size, copies, partial = span
        out.extend(tokens[pos : pos + size])
        pos += copies * size + partial
    if len(out) > 1:
        last = _word(out[-1])
        earlier = [_word(token) for token in out[:-1]]
        if (
            len(last) >= 2
            and last not in earlier
            and any(len(w) > len(last) and w.startswith(last) for w in earlier)
        ):
            out.pop()
    return " ".join(out).strip(" ,;:-")


def is_chatter(text: str, phrases: list[str]) -> bool:
    """True when the cleaned text is made only of the chatter phrases (greetings, tests, "can you hear me")."""
    keys = _keys(clean_question(text))
    if not keys:
        return False
    options = [tuple(_keys(phrase)) for phrase in phrases]
    options = [option for option in options if option]
    reach = [False] * (len(keys) + 1)
    reach[0] = True
    for index in range(len(keys)):
        if not reach[index]:
            continue
        for option in options:
            if tuple(keys[index : index + len(option)]) == option:
                reach[index + len(option)] = True
    return reach[-1]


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
    base = f"{state.get('screen')}:{state.get('title') or ''}:{state.get('query') or ''}:{focused}"
    if state.get("rows") or state.get("section"):
        browse_hash = hashlib.sha256(
            json.dumps([state.get("section"), state.get("rows") or []], sort_keys=True).encode()
        ).hexdigest()[:12]
        base += f":{browse_hash}"
    return base


def cache_key(question: str, state: dict[str, Any], mode: str, bucket_s: int) -> str:
    """The screen is in the key whenever a screen exists: the resolver decides what the answer uses, and a question
    asked at another position may be about another part of what the TV shows."""
    raw = json.dumps([normal_question(question), screen_key(state, bucket_s), mode, PROMPT_VERSION])
    return hashlib.sha256(raw.encode()).hexdigest()


def browse_text(state: dict[str, Any]) -> str:
    """The browse screen as text: section, filter, film page detail, focused row, and the rows with their cards."""
    lines: list[str] = []
    if state.get("section"):
        lines.append(f"Section: {state['section']}")
    if state.get("filter"):
        lines.append(f"Search filter: {state['filter']}")
    detail = state.get("detail") or {}
    if detail.get("title"):
        parts = [detail["title"]]
        if detail.get("year"):
            parts.append(f"({detail['year']})")
        if detail.get("season") and detail.get("episode"):
            parts.append(f"season {detail['season']} episode {detail['episode']}")
        lines.append("Film page: " + " ".join(parts))
    if state.get("row"):
        lines.append(f"Focused row: {state['row']}")
    rows = state.get("rows") or []
    for row in rows[:BROWSE_ROWS_SHOWN_MAX]:
        cards = [c for c in row.get("cards") or [] if isinstance(c, dict) and c.get("title")]
        if not cards:
            continue
        focused_card = next((c for c in cards if c.get("focused")), None)
        ordered = ([focused_card] if focused_card else []) + [
            c for c in cards if c is not focused_card
        ][:BROWSE_TITLES_MAX]
        card_texts: list[str] = []
        for card in ordered[:BROWSE_TITLES_MAX]:
            text = card["title"]
            facts: list[str] = []
            if card.get("kind"):
                facts.append(card["kind"])
            if card.get("year"):
                facts.append(str(card["year"]))
            if card.get("rating") is not None:
                facts.append(f"rated {card['rating']}/100")
            if card.get("progress") is not None:
                facts.append(f"{card['progress']}% watched")
            if facts:
                text += " (" + ", ".join(facts) + ")"
            if card.get("focused"):
                text += " (focused)"
            card_texts.append(text)
        if card_texts:
            row_title = row.get("title") or "untitled"
            lines.append(f'Row "{row_title}": ' + "; ".join(card_texts))
    return "\n".join(lines)[:BROWSE_LIST_MAX_CHARS]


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
    if is_wikimedia(httpx.URL(url).host):
        return {
            "User-Agent": WIKIMEDIA_USER_AGENT,
            "Accept": accept,
            "Accept-Language": ACCEPT_LANGUAGE,
        }
    return browser_headers(accept)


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


def reading_site_row(row) -> dict[str, Any]:
    return {
        "url": row["url"],
        "site_name": row["site_name"],
        "visit_count": int(row["visit_count"]),
        "last_read_at": row["last_read_at"],
        "sign_in_status": row["sign_in_status"],
    }


def reading_sites(db: Database) -> list[dict[str, Any]]:
    rows = db.all(
        f"SELECT {READING_SITE_COLUMNS} FROM reading_sites ORDER BY last_read_at DESC, url ASC"
    )
    return [reading_site_row(row) for row in rows]


def reading_site(db: Database, url: str) -> dict[str, Any] | None:
    row = db.one(f"SELECT {READING_SITE_COLUMNS} FROM reading_sites WHERE url=?", [url])
    return reading_site_row(row) if row else None


def record_reading_site(
    db: Database,
    url: str,
    site_name: str,
    *,
    clock: float,
    read: bool,
    sign_in_status: str | None = None,
) -> None:
    if read:
        db.execute(
            "INSERT INTO reading_sites(url,site_name,visit_count,last_read_at,sign_in_status)"
            " VALUES(?,?,?,?,?)"
            " ON CONFLICT(url) DO UPDATE SET site_name=excluded.site_name,"
            " visit_count=visit_count+1, last_read_at=excluded.last_read_at,"
            " sign_in_status=excluded.sign_in_status",
            [url, site_name, 1, clock, READING_SITE_OK],
        )
    elif sign_in_status == READING_SITE_SIGN_IN:
        db.execute(
            "INSERT INTO reading_sites(url,site_name,visit_count,last_read_at,sign_in_status)"
            " VALUES(?,?,?,?,?)"
            " ON CONFLICT(url) DO UPDATE SET site_name=excluded.site_name,"
            " sign_in_status=excluded.sign_in_status",
            [url, site_name, 0, None, READING_SITE_SIGN_IN],
        )


def mark_reading_site(db: Database, url: str, *, clock: float) -> dict[str, Any]:
    db.execute(
        "INSERT INTO reading_sites(url,site_name,visit_count,last_read_at,sign_in_status)"
        " VALUES(?,?,?,?,?)"
        " ON CONFLICT(url) DO UPDATE SET visit_count=visit_count+1, last_read_at=excluded.last_read_at",
        [url, site_of(url) or url, 1, clock, READING_SITE_UNKNOWN],
    )
    return reading_site(db, url)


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


def validate_answer(
    doc: Any,
    cfg: ResearchConfig,
    found: Found,
    question: str = "",
    strict_document: bool = True,
    repair_leaks: bool = False,
    known: str = "",
    lang: str = "en",
    hidden: frozenset[str] = frozenset(),
) -> tuple[dict[str, Any] | None, list[str]]:
    """`(answer, [])` for a valid reply, else `(None, problems)`. Only known keys are kept; urls must come from
    the sources and images the writer was given; citations must point at a links item. `known` is the viewer's own
    words, the runs a spoiler may repeat outside its block; it defaults to `question`, the resolved one. `lang` is
    the answer language, for the line a repair puts where a leak was. `hidden` are the runs of the captions after
    the position (`research_context.hidden_runs`): they are a spoiler whether or not the writer made a block of
    them, so they count like the words of its spoiler blocks."""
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
        if block["type"] in ("text", SPOILER_TYPE):
            cited.update(int(n) for n in CITATION_RE.findall(block["markdown"]))
        blocks.append(block)
    if link_count:
        for number in sorted(cited):
            if not 1 <= number <= link_count:
                problems.append(f"citation [{number}] has no links item")
        if not cited and any(b["type"] == "text" for b in blocks):
            problems.append("cite the sources in the text as [n]")
    elif found.sources:
        problems.append("add a links block with the sources you used and cite them as [n]")
    if problems:
        return None, problems
    raw_spoken = doc.get("spoken")
    if isinstance(raw_spoken, str) and raw_spoken.strip() and not looks_like_json(raw_spoken):
        spoken = cut_short(" ".join(raw_spoken.split()), cfg.spoken_max_chars)
    else:
        first = next((b["markdown"] for b in blocks if b["type"] == "text"), "")
        spoken = speakable(first, cfg.spoken_max_chars)
    answer = {"spoken": spoken, "blocks": blocks}
    document, doc_problems = validate_document(doc.get(DOCUMENT_KEY), cfg, found, link_count)
    if document is None and not strict_document:
        document = document_from_blocks(answer, found, question)
    if document is None:
        problems.extend(doc_problems)
    if problems:
        return None, problems
    secret_known = known or question
    secret = _secret_phrases(answer, secret_known, hidden)
    leaks = _leaves(secret, answer, document)
    if leaks:
        if not repair_leaks:
            return None, leaks
        answer, document = _redact(secret, answer, document, lang)
    answer[DOCUMENT_KEY] = document
    return answer, []


def _spoiler_phrases(text: str) -> list[str]:
    """Word runs of a spoiler that must not show elsewhere: 5-word runs for a long text; for a shorter one the whole
    text and its 3-word runs (3 to 4 words), or the whole text (1 to 2 words)."""
    words = re.findall(r"\w+", text.casefold())
    n = len(words)
    sizes = {SPOILER_NGRAM} if n >= SPOILER_NGRAM else {min(3, n), n}
    return [" ".join(words[i : i + size]) for size in sizes if size for i in range(n - size + 1)]


def _by_length(phrases: Iterable[str]) -> dict[int, set[str]]:
    """The runs grouped by their word count, so a text can be tested by generating its own runs and looking them up."""
    by_size: dict[int, set[str]] = {}
    for phrase in phrases:
        if phrase:
            by_size.setdefault(phrase.count(" ") + 1, set()).add(phrase)
    return by_size


def _runs(phrases: Iterable[str]) -> dict[int, frozenset[str]]:
    """`phrases` grouped by their word count and frozen: the shape `_shows` reads."""
    return {size: frozenset(group) for size, group in _by_length(phrases).items() if group}


def _shows(runs: dict[int, frozenset[str]], text: str) -> bool:
    """True when one of the runs shows in `text`, as whole words. The runs of the text are generated and looked up, so
    the cost follows the length of the text and not the size of the set: `hidden` holds every run of the captions after
    the position, which for a whole title is 100k+, and a text is tested against them once per sentence."""
    words = re.findall(r"\w+", text.casefold())
    for size, phrases in runs.items():
        for start in range(len(words) - size + 1):
            if " ".join(words[start : start + size]) in phrases:
                return True
    return False


def _known_runs(known: str, sizes: Iterable[int]) -> set[str]:
    """The runs of `known` (the question, the viewer's own words) at the lengths the secret uses."""
    words = re.findall(r"\w+", known.casefold())
    return {
        " ".join(words[start : start + size])
        for size in sizes
        for start in range(len(words) - size + 1)
    }


def _secret_phrases(
    answer: dict[str, Any], known: str = "", hidden: frozenset[str] = frozenset()
) -> dict[int, frozenset[str]]:
    """The word runs that must not show outside a spoiler block, by their length: those of the answer's own spoiler
    blocks, and `hidden`, the runs of the captions after the position, less those the viewer already said (the question
    names the title, the episode and what they ask about, so repeating it outside the spoiler gives nothing away)."""
    by_size = _by_length(
        phrase
        for b in answer["blocks"]
        if b["type"] == SPOILER_TYPE
        for phrase in _spoiler_phrases(b["markdown"])
    )
    for phrase in hidden:
        if phrase:
            by_size.setdefault(phrase.count(" ") + 1, set()).add(phrase)
    if known:
        held = _known_runs(known, by_size)
        by_size = {
            size: {phrase for phrase in group if phrase not in held}
            for size, group in by_size.items()
        }
    return {size: frozenset(group) for size, group in by_size.items() if group}


def spoiler_leaks(
    answer: dict[str, Any],
    document: dict[str, Any] | None,
    known: str = "",
    hidden: frozenset[str] = frozenset(),
) -> list[str]:
    """Problems when words of a spoiler block, or of the captions after the position (`hidden`), show outside a
    spoiler block: in the spoken line, any other block, the article or a spoiler warning. A long spoiler counts by
    its `SPOILER_NGRAM`-word runs, so a short common phrase does not trip it; a short spoiler counts whole. Runs that
    `known` (the question) already holds do not count."""
    return _leaves(_secret_phrases(answer, known, hidden), answer, document)


def _leaves(
    secret: dict[int, frozenset[str]], answer: dict[str, Any], document: dict[str, Any] | None
) -> list[str]:
    """The one problem `spoiler_leaks` reports, for a secret already built: nothing public may show it."""
    if not secret:
        return []
    public = [answer["spoken"], (document or {}).get("markdown") or ""]
    for block in answer["blocks"]:
        if block["type"] == SPOILER_TYPE:
            public.append(block["warning"])
        elif block["type"] != "links":
            public.append(" ".join(str(v) for v in block.values()))
    if any(_shows(secret, text) for text in public):
        return [
            "the words of the captions after the viewer's position, and of a spoiler block, must stay only inside a"
            " spoiler block: not in spoken, text, document, card, quote, or the warning"
        ]
    return []


def _without_leaks(text: str, secret: dict[int, frozenset[str]]) -> str:
    """The text without the sentences (or, for markdown, the lines' sentences) that show a spoiler run."""
    kept = [part for part in SENTENCE_SPLIT_RE.split(text) if not _shows(secret, part)]
    return " ".join(part.strip() for part in kept if part.strip())


def redact_spoiler_leaks(
    answer: dict[str, Any],
    document: dict[str, Any] | None,
    known: str = "",
    lang: str = "en",
    hidden: frozenset[str] = frozenset(),
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Keep a good answer whose public parts repeat words of its spoiler, or of the captions after the position
    (`hidden`): the leaking sentences go, the spoiler block stays, and a block, warning or spoken line left empty is
    replaced (UTB-1238: rejecting such an answer twice threw the spoiler, the actual answer, away). The replacements
    are in `lang`, the answer's language."""
    return _redact(_secret_phrases(answer, known, hidden), answer, document, lang)


def _redact(
    secret: dict[int, frozenset[str]],
    answer: dict[str, Any],
    document: dict[str, Any] | None,
    lang: str,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """`redact_spoiler_leaks` for a secret already built, so one build serves the check and the repair."""
    blocks: list[dict[str, Any]] = []
    for block in answer["blocks"]:
        kind = block["type"]
        if kind == SPOILER_TYPE:
            if _shows(secret, block["warning"]):
                block = {**block, "warning": spoiler_warning_default(lang)}
        elif kind == "text":
            markdown = "\n\n".join(
                cleaned
                for paragraph in block["markdown"].split("\n\n")
                if (cleaned := _without_leaks(paragraph, secret))
            )
            if not markdown:
                continue
            block = {**block, "markdown": markdown}
        elif kind != "links" and _shows(secret, " ".join(str(v) for v in block.values())):
            continue
        blocks.append(block)
    spoken = _without_leaks(answer["spoken"], secret) or spoiler_spoken_default(lang)
    fixed = {**answer, "spoken": spoken, "blocks": blocks}
    if document is not None and _shows(secret, document.get("markdown") or ""):
        document = {**document, "markdown": document_from_blocks(fixed, Found(), "")["markdown"]}
    if _leaves(secret, fixed, document):
        # a run that crosses a sentence or paragraph boundary survives the per-sentence cut: then nothing public
        # that still shows it stays
        if _shows(secret, fixed["spoken"]):
            fixed["spoken"] = spoiler_spoken_default(lang)
        fixed["blocks"] = [
            b
            for b in fixed["blocks"]
            if b["type"] in (SPOILER_TYPE, "links")
            or not _shows(secret, " ".join(str(v) for v in b.values()))
        ]
        if document is not None:
            document = {
                **document,
                "markdown": document_from_blocks(fixed, Found(), "")["markdown"],
            }
    return fixed, document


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
        if kind == SPOILER_TYPE:
            continue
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
    """Plain words from some Markdown: citations, links and emphasis marks removed, the first sentences kept. It only
    builds the short line when the writer gave none, cut at a sentence end."""
    text = CITATION_RE.sub("", markdown)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_`#>]+", "", text)
    text = " ".join(text.split())
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return cut_short(" ".join(sentences[:SPEECH_FALLBACK_SENTENCES]), limit)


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
    if kind == SPOILER_TYPE:
        warning = need("warning", SHORT_MAX_CHARS)
        markdown = need("markdown", cfg.text_max_chars)
        if warning is None or markdown is None:
            return None
        return {"type": kind, "warning": warning, "markdown": markdown}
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


def _kept_spoilers(
    doc: dict[str, Any] | None, cfg: ResearchConfig, lang: str = "en"
) -> list[dict[str, Any]]:
    """The well-formed spoiler blocks of a reply that failed other checks: they hold the answer to a question about
    what comes later, so the fallback keeps them hidden instead of dropping them."""
    blocks = (doc or {}).get("blocks")
    kept = []
    for b in blocks if isinstance(blocks, list) else []:
        if not (isinstance(b, dict) and b.get("type") == SPOILER_TYPE):
            continue
        warning, markdown = b.get("warning"), b.get("markdown")
        if isinstance(warning, str) and isinstance(markdown, str) and markdown.strip():
            kept.append(
                {
                    "type": SPOILER_TYPE,
                    "warning": re.sub(r"<[^>]+>", "", warning).strip()[:SHORT_MAX_CHARS]
                    or spoiler_warning_default(lang),
                    "markdown": re.sub(r"<[^>]+>", "", markdown).strip()[: cfg.text_max_chars],
                }
            )
    return kept


def fallback_answer(
    raw: str | None,
    found: Found,
    cfg: ResearchConfig,
    question: str = "",
    screen: str = "",
    lang: str = "en",
) -> dict[str, Any]:
    """One text block from whatever the model wrote, with the sources that were read listed under it. A reply that is
    still JSON is never shown: its words are taken out of it, or the screen context stands in."""
    parsed = parse_reply(raw)
    text = ""
    spoken_text = None
    if isinstance(parsed.doc, dict):
        blocks = parsed.doc.get("blocks") if isinstance(parsed.doc.get("blocks"), list) else []
        hidden = _runs(
            phrase
            for b in blocks
            if isinstance(b, dict)
            and b.get("type") == SPOILER_TYPE
            and isinstance(b.get("markdown"), str)
            for phrase in _spoiler_phrases(b["markdown"])
        )
        pieces = [
            b.get("markdown") or b.get("text")
            for b in blocks
            if isinstance(b, dict) and b.get("type") != SPOILER_TYPE
        ]
        safe = [p for p in pieces if isinstance(p, str) and not _shows(hidden, p)]
        if isinstance(parsed.doc.get("spoken"), str) and not _shows(hidden, parsed.doc["spoken"]):
            spoken_text = parsed.doc["spoken"]
        if not safe and spoken_text:
            safe = [spoken_text]
        text = "\n\n".join(safe)
    elif looks_like_json(raw or ""):
        spoken_loose, markdown_loose = extract_text(raw)
        text = markdown_loose or spoken_loose or ""
        spoken_text = spoken_loose
    if not text and not parsed.doc and not looks_like_json(raw or ""):
        text = (raw or "").strip()
    text = re.sub(r"<[^>]+>", "", text).strip()
    if looks_like_json(text) or not parsed.doc:
        text = clean_text(text, cfg.text_max_chars)
    if not text or looks_like_json(text):
        text = screen_fallback(screen) or FALLBACK_NOTE
    blocks: list[dict[str, Any]] = [{"type": "text", "markdown": text[: cfg.text_max_chars]}]
    blocks.extend(_kept_spoilers(parsed.doc if isinstance(parsed.doc, dict) else None, cfg, lang))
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
    spoken = sanitise_spoken(
        spoken_text or speakable(text, cfg.spoken_max_chars), cfg.spoken_max_chars
    )
    answer = {
        "spoken": spoken or sanitise_spoken(FALLBACK_NOTE, cfg.spoken_max_chars),
        "blocks": blocks,
    }
    answer[DOCUMENT_KEY] = document_from_blocks(answer, found, question)
    answer[FALLBACK_KEY] = True
    answer[QUALITY_KEY] = QUALITY_FALLBACK
    return answer


def screen_fallback(screen: str) -> str:
    """The screen context as plain text, the last words the page can show when the reply cannot be read."""
    line = " ".join(screen.split())[:CAPTION_MAX_CHARS]
    return SCREEN_FALLBACK_TEXT.format(screen=line) if line else ""


def _pick_line(card: dict[str, Any]) -> str:
    facts = [str(card[k]) for k in ("kind", "year") if card.get(k)]
    if card.get("rating") is not None:
        facts.append(f"{card['rating']:g}/100")
    head = f"{card['title']} ({', '.join(facts)})" if facts else str(card["title"])
    return f"- {head}"


def best_effort_answer(
    question: str,
    titles: list[str],
    found: Found,
    cfg: ResearchConfig,
    state: dict[str, Any],
    lang: str = "en",
) -> dict[str, Any]:
    """The pick list a refused recommendation falls back to: up to BEST_PICKS of the titles on screen, the focused
    one first, each a line with only the facts the card has and no prose. Built with fallback_answer, so it lists
    the sources that were read and is never cached."""
    focus = (state.get("focused") or {}).get("title")
    rich: dict[str, dict[str, Any]] = {}
    for card in [
        *(c for r in state.get("rows") or [] for c in r.get("cards") or []),
        *(state.get("visible") or []),
    ]:
        if isinstance(card, dict) and card.get("title"):
            rich.setdefault(card["title"], card)
    picks: list[tuple[bool, str]] = []
    for title in titles[:BEST_PICKS]:
        is_focus = title == focus
        picks.append((is_focus, _pick_line(dict(rich.get(title, {"title": title})))))
    picks.sort(key=lambda pick: not pick[0])
    text = picks_head(lang) + "\n" + "\n".join(line for _, line in picks)
    # the JSON wrapper keeps fallback_answer from running clean_text on the lines, which would flatten them
    raw = json.dumps({"blocks": [{"type": "text", "markdown": text}]})
    return fallback_answer(raw, found, cfg, question, lang=lang)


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
    answer: dict[str, Any] | None,
    frame_url: str | None = None,
    detail: str = DEFAULT_LEVEL,
) -> dict[str, Any] | None:
    """The answer as clients get it: every image address is the backend's own proxy route. `spoken` is the text of
    the level the task was asked with; the stored levels are never sent."""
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
    out: dict[str, Any] = {
        "spoken": spoken_for(answer, level_of(detail)),
        "blocks": blocks,
        "notice": answer.get(NOTICE_KEY),
    }
    if answer.get(QUALITY_KEY):
        out[QUALITY_KEY] = answer[QUALITY_KEY]
    if answer.get(DOCUMENT_KEY):
        out[DOCUMENT_KEY] = client_document(answer[DOCUMENT_KEY], frame_url)
    return out


def sign_in_blocks(sites: list[str], lang: str = "en") -> list[dict[str, Any]]:
    """One text block per site the research browser met a sign-in wall on, in the answer's language: a site two
    pages of are named once, in the order the pages were read."""
    notice = SIGN_IN_NOTICES.get(lang, SIGN_IN_NOTICE)
    return [{"type": "text", "markdown": notice.format(site=site)} for site in dict.fromkeys(sites)]


def sign_in_notice(sites: list[str]) -> dict[str, Any] | None:
    """The structured notice of a task whose page reads were refused (UTB-1027-4): null when no page was refused,
    else the hostnames once each in read order and the banner message."""
    unique = list(dict.fromkeys(sites))
    if not unique:
        return None
    return {"sites": unique, "message": NOTICE_MESSAGE}


# ---- the service ---------------------------------------------------------------------------------------


def _reader_of(cfg: Config) -> BrowserDriver | None:
    """The research browser of this server, or None when it is not configured: pages are read with plain HTTP."""
    from .web_reader import ReaderError, WebReader

    try:
        return WebReader.from_config(cfg)
    except ReaderError:
        return None


def _label(t: float, position: float, relative: bool) -> str:
    return f"{t - position:+.1f} s" if relative else clock_text(t)


def _in_window(
    start: float, end: float, position: float, before: float, after: float, no_future: bool
) -> bool:
    """A transcript line near the position; with `no_future` only lines that ended before it."""
    if no_future:
        return position - before <= start and end <= position
    return position - before <= start <= position + after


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
        clock=time.time,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver=system_resolver,
        browser: BrowserDriver | None = None,
        episodes=None,
        content=None,
        asr=None,
        gate=None,
    ):
        self.cfg, self.db, self.auth = cfg, db, auth
        self.user_providers, self.llm = user_providers, llm
        self.screens, self.frames, self.transcripts = screens, frames, transcripts
        self.episodes = episodes
        self.content, self.asr, self.gate = content, asr, gate
        self.clock, self.transport, self.resolver = clock, transport, resolver
        self.browser = browser if browser is not None else _reader_of(cfg)
        self.speech_transport: httpx.AsyncBaseTransport | None = None
        self.images = FrameCache(cfg.research.image_cache_mb * 1024 * 1024)
        self.sessions = SessionStore(db, clock)
        self._tasks: list[asyncio.Task] = []
        self._speech_jobs: set[asyncio.Task] = set()
        self._tts_gate = asyncio.Semaphore(1)
        self._running: dict[int, asyncio.Task] = {}
        self._speaking: dict[int, asyncio.Task] = {}
        self._queue: asyncio.Queue[int] | None = None
        self._changed = asyncio.Event()
        self.ledger = None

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
        asked_language: str | None = None,
        spoken_detail: str = DEFAULT_SPOKEN_DETAIL,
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
            raise ResearchRefused(400, "mode must be auto, quick, accurate or article")
        if spoken_detail not in SPOKEN_DETAILS:
            raise ResearchRefused(400, "spoken_detail must be off, short, medium or full")
        if len(question) > rc.question_max_chars:
            raise ResearchRefused(400, "the question is too long")
        active = self.db.one(
            "SELECT COUNT(*) AS n FROM research_tasks WHERE user=? AND status IN (?,?)",
            [user, QUEUED, WORKING],
        )
        if active and int(active["n"]) >= rc.max_active:
            raise ResearchRefused(429, MAX_ACTIVE_ERROR)
        cleaned = clean_question(question)
        looped = is_asr_loop(question)
        resolved, text, reason = resolve_mode(cleaned, mode)
        cue = spoken_cue(cleaned, rc)
        if cue is not None:
            again = spoken_cue(text, rc)
            if again is not None:
                text = again[1]
            if spoken_detail != SPOKEN_OFF:
                spoken_detail = cue[0]
        text = text or DEFAULT_QUESTION
        latest = self.screens.latest(user, device)
        state = self._fresh_screen((latest or {}).get("state"), (latest or {}).get("age_s"))
        task_device = (latest or {}).get("device")
        onset_at = None
        found = self.screens.onset_state(user, device, onset_ago_ms, onset_source or "page")
        if found is not None:
            resolved_at, onset_at = found
            state = self._fresh_screen(resolved_at.state, resolved_at.age_s)
            task_device = resolved_at.device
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
        if parent is None and not no_future and not background and is_vague(question):
            linked = self._followed_task(user, state, now, utc_offset_min)
            if linked is not None:
                parent, parent_id = linked, int(linked["id"])
        session = (
            int(parent["session_id"])
            if parent
            else self.sessions.join(user, state, now, utc_offset_min)
        )
        answer_lang, lang_source = self.answer_language(user, question, asked_language, parent)
        key = cache_key(text, state, resolved, rc.position_bucket_s) + f":{answer_lang}"
        task_id = self.db.execute_id(
            "INSERT INTO research_tasks(user,device_id,question,mode,status,screen,cache_key,created_at,updated_at,"
            "mode_reason,raw_question,session_id,parent_id,no_future,background,onset_at,onset_source,asr_loop,"
            "answer_lang,lang_source,spoken_detail)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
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
                int(looped),
                answer_lang,
                lang_source,
                spoken_detail,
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

    def asr_context(self, user: str, device: str | None = None) -> str:
        """The recogniser's prompt for a voice question: the title, the episode and the cast on the TV's screen
        (the words a viewer is likely to say), or "" when the TV reports no usable screen."""
        latest = self.screens.latest(user, device)
        state = self._fresh_screen((latest or {}).get("state"), (latest or {}).get("age_s"))
        if not state:
            return ""
        name, tag = screen_names(state)
        parts = [part for part in (name, tag) if part]
        cast = self._cast_of(state)
        if cast:
            line = cast_line(cast, self.cfg.research.scene_cast_max)
            if line:
                parts.append(line)
        return ". ".join(parts)

    def _fresh_screen(self, state: dict[str, Any] | None, age_s: float | None) -> dict[str, Any]:
        """The TV's screen when it is usable for a question: reported within `screen_max_age_s` and the app in front.
        Anything else (no report, an old report, `away`) is no screen at all."""
        if not state or state.get("screen") not in SCREENS or state.get("screen") == AWAY:
            return {}
        if age_s is None or float(age_s) > self.cfg.research.screen_max_age_s:
            return {}
        return state

    def _followed_task(self, user: str, state: dict[str, Any], now: float, utc_offset_min: int):
        """The user's last question on the same title (video or film) in its session, when it was asked within
        `followup_window_min` minutes: a vague question then follows it. Without a screen, the question of the same
        day's conversation (`other` session) is followed, and the playback position is not compared. A cancelled
        question is no parent: the viewer took it back, so its words are not the thread's."""
        kind, _subject, key = subject_of(state, now, utc_offset_min)
        if kind == KIND_OTHER and state:
            return None
        session = self.db.one(
            "SELECT id FROM research_sessions WHERE user=? AND subject_key=?", [user, key]
        )
        if session is None:
            return None
        since = now - self.cfg.research.followup_window_min * SECONDS_PER_MINUTE
        last = self.db.one(
            "SELECT id, session_id, screen FROM research_tasks WHERE user=? AND session_id=? AND created_at>=?"
            " AND no_future=0 AND background=0 AND status<>? ORDER BY id DESC LIMIT 1",
            [user, int(session["id"]), since, CANCELLED],
        )
        if last is None:
            return None
        if state:
            position = float(state.get("position_s") or 0.0)
            asked_at = float((json.loads(last["screen"] or "{}")).get("position_s") or 0.0)
            if abs(position - asked_at) > self.cfg.research.followup_position_s:
                return None
        return last

    def answer_language(
        self, user: str, question: str, asked: str | None, parent: Any
    ) -> tuple[str, str]:
        """The language the answer is written in, and where it came from: the language the speech recogniser heard
        (`asked`), else the language of the typed question, else the language of the user's last answer, else the
        configured default. A short or ambiguous question takes the last answer's language."""
        rc = self.cfg.research
        languages = tuple(rc.answer_languages)
        asked_code = normalize_language(asked)
        if asked_code and asked_code in languages:
            return asked_code, LANGUAGE_SOURCE_ASKED
        found = question_language(question, languages)
        if found is not None and found != OTHER:
            return found, LANGUAGE_SOURCE_TYPED
        last = self.db.one(
            "SELECT answer_lang FROM research_tasks WHERE user=? AND answer_lang IS NOT NULL"
            " ORDER BY id DESC LIMIT 1",
            [user],
        )
        if last is not None and last["answer_lang"] in languages:
            return str(last["answer_lang"]), LANGUAGE_SOURCE_LAST
        return rc.answer_default_lang, LANGUAGE_SOURCE_DEFAULT

    def _notify(self) -> None:
        event, self._changed = self._changed, asyncio.Event()
        event.set()

    def _set(self, task_id: int, status: str, **fields: Any) -> None:
        cols = {"status": status, "updated_at": self.clock(), **fields}
        assign = ", ".join(f"{k}=?" for k in cols)
        guard = "" if status == CANCELLED else " AND status<>?"
        params = [*cols.values(), task_id] + ([] if status == CANCELLED else [CANCELLED])
        self.db.execute(f"UPDATE research_tasks SET {assign} WHERE id=?{guard}", params)
        self._notify()

    def cancel(self, user: str, task_id: int) -> dict[str, Any] | None:
        row = self.one(user, task_id)
        if row is None:
            return None
        if row["status"] in (QUEUED, WORKING):
            self._set(task_id, CANCELLED, error=CANCELLED_TEXT, finished_at=self.clock())
            running = self._running.get(task_id)
            if running is not None:
                running.cancel()
            row = self.one(user, task_id)
        speaking = self._speaking.pop(task_id, None)
        if speaking is not None:
            speaking.cancel()
        states = [SPEECH_PENDING, SPEECH_READY] if row["status"] == CANCELLED else [SPEECH_PENDING]
        if row["speech_state"] in states:
            self.db.execute(
                "UPDATE research_tasks SET speech_state=?, speech_reason=NULL WHERE id=?",
                [SPEECH_NONE, task_id],
            )
            self._drop_speech(task_id)
            row = self.one(user, task_id)
        return self.view(row)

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
                "SELECT id FROM research_tasks WHERE updated_at<? AND status IN (?,?,?)",
                [cutoff, DONE, FAILED, CANCELLED],
            )
        ]
        for task_id in old:
            for table in ("research_steps", "research_urls"):
                self.db.execute(f"DELETE FROM {table} WHERE task_id=?", [task_id])
            self.db.execute("DELETE FROM research_tasks WHERE id=?", [task_id])
            self._drop_speech(task_id)
        self.db.execute(
            "DELETE FROM research_sessions WHERE id NOT IN"
            " (SELECT session_id FROM research_tasks WHERE session_id IS NOT NULL)"
        )

    def prune_frames(self) -> int:
        """Clears the stored picture of tasks older than `[research] frame_keep_days`; the answer stays. Returns the rows cleared."""
        cutoff = self.clock() - self.cfg.research.frame_keep_days * SECONDS_PER_DAY
        rows = self.db.all(
            "SELECT id FROM research_tasks WHERE created_at<? AND frame IS NOT NULL", [cutoff]
        )
        if rows:
            self.db.execute(
                "UPDATE research_tasks SET frame=NULL WHERE created_at<? AND frame IS NOT NULL",
                [cutoff],
            )
        return len(rows)

    async def prune_frames_loop(self) -> None:
        while True:
            try:
                self.prune_frames()
            except Exception:
                log.exception("the research frames could not be pruned")
            await asyncio.sleep(SECONDS_PER_DAY)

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
            "SELECT id, answer, answer_lang, spoken_detail FROM research_tasks WHERE speech_state=? AND status=?",
            [SPEECH_PENDING, DONE],
        ):
            task_id = int(row["id"])
            self._drop_segments(task_id)
            try:
                answer = json.loads(row["answer"]) if row["answer"] else {}
                spoken = spoken_for(answer, row["spoken_detail"])
            except (ValueError, KeyError, TypeError):
                spoken = ""
            if not spoken or not self._speech_on():
                self._set(task_id, DONE, speech_state=SPEECH_FAILED)
            else:
                self._start_speech(task_id, spoken, row["answer_lang"], row["spoken_detail"])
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
        current = self.one(row["user"], task_id)
        if current is None or current["status"] != WORKING:
            return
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
        pipe = asyncio.create_task(self._pipeline(user, task_id, row))
        self._running[task_id] = pipe
        try:
            await asyncio.wait({pipe}, timeout=self.cfg.research.timeout_s)
            if not pipe.done():
                pipe.cancel()
                await asyncio.gather(pipe, return_exceptions=True)
                self._set(task_id, FAILED, error=TOO_LONG_TEXT, finished_at=self.clock())
                return
            if pipe.cancelled():
                return
            answer = pipe.result()
            current = self.one(row["user"], task_id)
            if current is None or current["status"] == CANCELLED:
                return
        except asyncio.CancelledError:
            pipe.cancel()
            raise
        except Exception as exc:
            log.warning("a research task failed: %s", type(exc).__name__)
            public = str(exc) if isinstance(exc, ResearchFailed) else FAILED_TEXT
            self._set(task_id, FAILED, error=public, finished_at=self.clock())
            return
        finally:
            self._running.pop(task_id, None)
            unbind_call(tokens)
        rc = self.cfg.research
        try:
            attach_levels(answer, rc, rc.tts_max_chars)
        except Exception as exc:
            log.warning("research %s: no spoken levels: %s", task_id, type(exc).__name__)
        self._set(
            task_id,
            DONE,
            answer=json.dumps(answer, ensure_ascii=False),
            finished_at=self.clock(),
        )
        self._start_speech(
            task_id,
            spoken_for(answer, row["spoken_detail"]),
            row["answer_lang"],
            row["spoken_detail"],
        )

    def _bind(self, user: UserConfig):
        try:
            live = self.user_providers.get_live(user.name)
        except SecretsUnavailable:
            live = None
        return bind_call(user.name, UserProvider(*live) if live else None)

    def _reuse(self, row) -> bool:
        """Answer from a finished task with the same question, screen bucket and mode, when it is fresh enough.
        A fallback or a give-up answer is never reused: the question is answered again."""
        ttl = self.cfg.research.cache_ttl_s
        earlier = None
        for candidate in self.db.all(
            "SELECT id, answer, frame, speech_state, spoken_detail FROM research_tasks WHERE user=? AND cache_key=? AND status=? AND id<?"
            " AND finished_at>=? ORDER BY id DESC LIMIT ?",
            [row["user"], row["cache_key"], DONE, row["id"], self.clock() - ttl, CACHE_LOOKBACK],
        ):
            if not candidate["answer"]:
                continue
            stored = json.loads(candidate["answer"])
            if not (stored.get(FALLBACK_KEY) or stored.get(GIVEUP_KEY) or stored.get(TASTE_KEY)):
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
        if row["spoken_detail"] == SPOKEN_OFF:
            self._start_speech(task_id, "", row["answer_lang"], SPOKEN_OFF)
        else:
            stored = json.loads(earlier["answer"])
            new_text = spoken_for(stored, row["spoken_detail"])
            old_text = spoken_for(stored, earlier["spoken_detail"])
            if new_text == old_text and self._copy_speech(
                int(earlier["id"]), earlier["speech_state"], task_id
            ):
                pass
            else:
                self._start_speech(task_id, new_text, row["answer_lang"], row["spoken_detail"])
        return True

    # -- the spoken answer

    def _speech_path(self, task_id: int):
        return self.cfg.data_dir / SPEECH_DIR / f"{task_id}.mp3"

    def _segment_path(self, task_id: int, index: int):
        return self.cfg.data_dir / SPEECH_DIR / f"{task_id}-{index}.mp3"

    def _drop_segments(self, task_id: int) -> None:
        """The sentence files of one task, whatever the run left behind."""
        for path in (self.cfg.data_dir / SPEECH_DIR).glob(f"{task_id}-*.mp3"):
            path.unlink(missing_ok=True)

    def _drop_speech(self, task_id: int) -> None:
        self._speech_path(task_id).unlink(missing_ok=True)
        self._drop_segments(task_id)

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

    def voice_of(self, lang: str | None) -> str | None:
        """The configured voice of a language, None when the service has none for it."""
        rc = self.cfg.research
        code = lang or rc.answer_default_lang
        if code in rc.tts_voices:
            return rc.tts_voices[code]
        return rc.tts_voice if code == rc.answer_default_lang else None

    def _start_speech(
        self,
        task_id: int,
        spoken: str,
        lang: str | None = None,
        detail: str = DEFAULT_SPOKEN_DETAIL,
    ) -> None:
        """Make the audio of the answer in the background; the answer is already readable. A language with no voice
        gets no audio and the reason, never a voice that reads another language. Spoken answer off: no audio at all."""
        rc = self.cfg.research
        if detail == SPOKEN_OFF:
            self._set(task_id, DONE, speech_state=SPEECH_NONE, speech_reason=SPEECH_OFF_REASON)
            return
        if not self._speech_on() or not spoken.strip() or self._queue is None:
            return
        lang = lang or rc.answer_default_lang
        voice = self.voice_of(lang)
        if voice is None:
            self._set(
                task_id,
                DONE,
                speech_state=SPEECH_NONE,
                speech_reason=SPEECH_NO_VOICE.format(language=language_name(lang)),
            )
            return
        self._set(task_id, DONE, speech_state=SPEECH_PENDING, speech_reason=None, speech_count=None)
        job = asyncio.create_task(self._speak(task_id, spoken[: rc.tts_max_chars], lang, voice))
        self._speech_jobs.add(job)
        self._speaking[task_id] = job
        job.add_done_callback(self._speech_jobs.discard)
        job.add_done_callback(
            lambda done, tid=task_id: (
                self._speaking.pop(tid, None) if self._speaking.get(tid) is done else None
            )
        )

    async def _speak(self, task_id: int, spoken: str, lang: str, voice: str) -> None:
        rc = self.cfg.research
        languages = tuple(rc.answer_languages)
        spoken, dropped = drop_other_sentences(spoken, lang, languages, rc.tts_sentence_max_chars)
        if dropped:
            log.info("research speech: %s sentence(s) left out of task %s", dropped, task_id)
        try:
            if not spoken.strip():
                self._set(task_id, DONE, speech_state=SPEECH_FAILED)
                return
            sentences = split_sentences(spoken, rc.tts_sentence_max_chars, FIRST_SEGMENT_MAX_CHARS)
            self._set(task_id, DONE, speech_count=len(sentences))

            async def segment(index: int, piece: bytes) -> None:
                path = self._segment_path(task_id, index)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(piece)

            async with self._tts_gate:
                audio = await self._synthesize(sentences, voice, segment)
            path = self._speech_path(task_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(audio)
            self._set(task_id, DONE, speech_state=SPEECH_READY)
        except asyncio.CancelledError:
            raise
        except SpeechFailed as exc:
            log.warning("the spoken answer could not be made: %s", exc)
            self._drop_segments(task_id)
            self._set(task_id, DONE, speech_state=SPEECH_FAILED)
        except Exception as exc:
            log.warning("the spoken answer could not be stored: %s", type(exc).__name__)
            self._drop_segments(task_id)
            self._set(task_id, DONE, speech_state=SPEECH_FAILED)

    async def _synthesize(self, sentences: list[str], voice: str, on_segment=None) -> bytes:
        rc = self.cfg.research
        return await synthesize_sentences(
            sentences,
            url=rc.tts_url,
            model=rc.tts_model,
            voice=voice,
            speed=rc.tts_speed,
            key=read_key(rc.tts_key_file),
            timeout_s=rc.tts_timeout_s,
            retry_wait_s=rc.tts_retry_wait_s,
            on_segment=on_segment,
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

    def segments_of(self, user: str, task_id: int) -> dict[str, Any] | None:
        """The sentences of the spoken answer as they are made: `count` (null until the sentences are split),
        `ready` (the indexes whose MP3 exists, in order), `done` (the voice is over: ready or failed) and `state`.
        A voice with no segment files (copied from the cache, or made before the segments) is the joined file
        alone: count 1 and ready [0], so a page has one code path."""
        row = self.db.one(
            "SELECT speech_state, speech_count FROM research_tasks WHERE id=? AND user=?",
            [task_id, user],
        )
        if row is None:
            return None
        state = row["speech_state"] or SPEECH_NONE
        count = row["speech_count"]
        ready = [i for i in range(count or 0) if self._segment_path(task_id, i).is_file()]
        if state == SPEECH_READY and not ready:
            count, ready = 1, [0]
        return {
            "count": count,
            "ready": ready,
            "done": state in (SPEECH_READY, SPEECH_FAILED),
            "state": state,
        }

    def segment_of(self, user: str, task_id: int, index: int) -> bytes | None:
        """One sentence's MP3; 404 until it is stored. Segment 0 of a voice with no segments is the joined file."""
        row = self.db.one(
            "SELECT speech_state FROM research_tasks WHERE id=? AND user=?", [task_id, user]
        )
        if row is None:
            return None
        if (
            index == 0
            and row["speech_state"] == SPEECH_READY
            and not self._segment_path(task_id, 0).is_file()
        ):
            return self.speech_of(user, task_id)
        try:
            return self._segment_path(task_id, index).read_bytes()
        except OSError:
            return None

    # -- conversation

    def conversation(self, row) -> str:
        """The questions and answers this one follows (oldest first), for the writer and the planner. A cancelled
        turn is skipped: the viewer took the question back, so its words are not part of the conversation."""
        rc = self.cfg.research
        chain: list[str] = []
        parent, seen = row["parent_id"], set()
        while parent is not None and parent not in seen and len(chain) < rc.followup_depth:
            seen.add(parent)
            earlier = self.db.one(
                "SELECT id,parent_id,question,answer,scene,status FROM research_tasks WHERE id=? AND user=?",
                [parent, row["user"]],
            )
            if earlier is None:
                break
            parent = earlier["parent_id"]
            if earlier["status"] == CANCELLED:
                continue
            answer = json.loads(earlier["answer"]) if earlier["answer"] else {}
            document = (answer.get("document") or {}).get("markdown") or ""
            chain.append(
                f"Q: {earlier['question']}\n"
                + (f"Scene: {earlier['scene']}\n" if earlier["scene"] else "")
                + f"A: {answer.get('spoken') or '(no answer)'}"
                + (f"\nArticle: {' '.join(document.split())[:SUMMARY_CHARS]}" if document else "")
            )
        if not chain:
            return ""
        text = "\n\n".join(reversed(chain))
        return "Earlier in this conversation:\n" + text[-rc.followup_context_chars :]

    def known_words(self, row) -> str:
        """The viewer's own words of the whole thread, this turn first: the raw question of this turn and of the
        earlier turns it follows, so a spoiler run the viewer already said is not a leak in any turn of the thread
        (UTB-1243 review). A cancelled turn contributes no words."""
        rc = self.cfg.research
        parts = [row["raw_question"] or row["question"]]
        parent, seen, turns = row["parent_id"], set(), 0
        while parent is not None and parent not in seen and turns < rc.followup_depth:
            seen.add(parent)
            earlier = self.db.one(
                "SELECT parent_id,question,raw_question,status FROM research_tasks WHERE id=? AND user=?",
                [parent, row["user"]],
            )
            if earlier is None:
                break
            parent = earlier["parent_id"]
            if earlier["status"] == CANCELLED:
                continue
            parts.append(earlier["raw_question"] or earlier["question"])
            turns += 1
        return " ".join(part for part in parts if part)

    def thread_about_screen(self, row) -> bool:
        """True when a turn of the chain this one follows was about the screen: it described the scene, or its
        answer gave up on it. A follow-up inherits the screen of its thread (UTB-1238: the earlier question was
        lost, the screen was not). A cancelled turn says nothing about the screen."""
        rc = self.cfg.research
        parent, seen = row["parent_id"], set()
        while parent is not None and parent not in seen and len(seen) < rc.followup_depth:
            seen.add(parent)
            turn = self.db.one(
                "SELECT parent_id,scene,answer,status FROM research_tasks WHERE id=? AND user=?",
                [parent, row["user"]],
            )
            if turn is None:
                return False
            parent = turn["parent_id"]
            if turn["status"] == CANCELLED:
                continue
            if turn["scene"] or stored_giveup(turn["answer"]):
                return True
        return False

    # -- the pipeline

    async def _pipeline(self, user: UserConfig, task_id: int, row) -> dict[str, Any]:
        rc = self.cfg.research
        state = json.loads(row["screen"])
        question, quick = row["question"], row["mode"] == QUICK
        # the viewer's own words: a spoiler run they already said in this turn or an earlier one is not a leak, a
        # run only the resolver's rewrite added is (UTB-1243 final review follow-up)
        known = self.known_words(row)
        # the titles a spoken opening may not name, from the viewer's own words: the resolver's question may carry
        # the title the viewer never said (UTB-669-2)
        opening_names = _names_for(state, row["raw_question"] or question)
        CALL_PRIORITY.set(BACKGROUND if row["background"] else INTERACTIVE)
        if is_chatter(question, rc.chatter_phrases):
            self.step(
                task_id,
                STEP_CONTEXT,
                f'Asked: "{row["raw_question"] or question}". Only a remark, no search',
            )
            return chatter_answer(row["answer_lang"] or self.cfg.research.answer_default_lang)
        screen = self._context(
            task_id, state, row["raw_question"], no_future=bool(row["no_future"])
        )
        earlier = self.conversation(row)
        fast = refers_to_screen(question) or is_visual(question)
        about_screen = fast or (bool(state) and self.thread_about_screen(row))
        resolved_question, subject, related, asks_future = question, "", [], False
        changed: list[list[str]] = []
        confidence = 1.0
        raw = row["raw_question"] or question
        # watch-along remarks run in the background and stay on the old gate; a quick question the word gate already
        # puts on the screen with no thread to merge skips the extra serial call (UTB-1238 final review)
        skip_resolve = bool(row["background"]) or (quick and fast and not earlier)
        resolve_tried = bool(state or earlier) and not skip_resolve
        resolved = None
        if resolve_tried:
            before = about_screen
            work = self._resolve(question, row["raw_question"], screen, earlier, state)
            resolved = (
                await self._within_budget(task_id, STEP_CONTEXT, work, None)
                if quick
                else await work
            )
            if resolved is not None:
                about_screen = about_screen or resolved.about_screen
                if resolved.question:
                    resolved_question = resolved.question
                if names_cast_of(resolved_question, self._cast_of(state)):
                    about_screen = True
                subject, related, asks_future = (
                    resolved.subject,
                    resolved.related,
                    resolved.asks_future,
                )
                changed, confidence = resolved.changed, resolved.confidence
                if changed:
                    self.step(task_id, STEP_CONTEXT, INTERPRET_HEARD_STEP.format(raw=raw))
                    self.step(
                        task_id,
                        STEP_CONTEXT,
                        INTERPRET_STEP.format(question=resolved_question[:SHORT_MAX_CHARS]),
                    )
                if resolved_question != question or subject or about_screen != before:
                    self.step(
                        task_id,
                        STEP_CONTEXT,
                        RESOLVED_STEP.format(question=resolved_question[:SHORT_MAX_CHARS]),
                    )
            else:
                self.step(task_id, STEP_CONTEXT, INTERPRET_FAILED_STEP)
        # a pick question on a screen that lists titles is about that screen even when the resolver did not answer;
        # a resolver answer of False stands, and a watch-along remark keeps the old gate (UTB-1085-8)
        titles = screen_titles(state)
        judging = is_judgement(question) or is_judgement(resolved_question)
        if resolve_tried and resolved is None and not row["background"]:
            if bool(titles) and judging:
                about_screen = True
                self.step(task_id, STEP_CONTEXT, PICK_STEP)
        pick_titles: list[str] = titles if about_screen and judging else []
        if not about_screen:
            subject, related = "", []
        if row["no_future"]:
            asks_future = False
        screen_text = screen if about_screen else ""
        names = screen_names(state) if about_screen else None
        film_subject = subject if is_film_screen(state) else ""
        terms = subject_terms(state, film_subject) if film_subject else []
        looks = _has_picture(state) and about_screen and (not quick or is_visual(resolved_question))
        sign_in: list[str] = []
        refused_reads: list[str] = []
        if rc.agent:
            agent_context = "\n\n".join(part for part in (screen_text, earlier) if part)
            if asks_future:
                agent_context = "\n\n".join(
                    part for part in (agent_context, ASKS_FUTURE_NOTE) if part
                )
            if changed and confidence < rc.interpret_min_confidence:
                agent_context = "\n\n".join(
                    part
                    for part in (
                        agent_context,
                        LOW_CONFIDENCE_NOTE.format(heard=raw, meant=resolved_question),
                    )
                    if part
                )
            stable = (
                await self._stable_captions(
                    state, quick, self._write_alias(quick), no_future=bool(row["no_future"])
                )
                if about_screen
                else StableCaptions()
            )
            return await self._agent_pipeline(
                task_id,
                user,
                state,
                resolved_question,
                agent_context,
                row,
                quick,
                pick_titles,
                known=known,
                stable=stable,
            )
        if quick:
            description, (scene, found) = await asyncio.gather(
                self._within_budget(
                    task_id,
                    STEP_VISION,
                    self._vision(
                        task_id,
                        state,
                        resolved_question,
                        local_only=bool(row["no_future"]),
                        speed_name=speed.clean(user.policy.analysis_speed),
                    ),
                    None,
                )
                if looks
                else _nothing(),
                self._within_budget(
                    task_id,
                    STEP_SEARCH,
                    self._scene_plan_search(
                        task_id,
                        user,
                        resolved_question,
                        screen_text,
                        earlier,
                        None,
                        True,
                        names,
                        subject,
                        related,
                        state,
                        pick_titles,
                        no_future=bool(row["no_future"]),
                    ),
                    (None, Found()),
                ),
            )
        else:
            description = None
            if looks:
                description = await self._vision(
                    task_id,
                    state,
                    resolved_question,
                    local_only=bool(row["no_future"]),
                    speed_name=speed.clean(user.policy.analysis_speed),
                )
            scene, found = await self._scene_plan_search(
                task_id,
                user,
                resolved_question,
                screen_text,
                earlier,
                description,
                False,
                names,
                subject,
                related,
                state,
                pick_titles,
                no_future=bool(row["no_future"]),
            )
            if rc.read_pages:
                walls, refusals = await self._read(task_id, found, user)
                sign_in.extend(walls)
                refused_reads.extend(refusals)
                wider = wider_queries(state, film_subject, related) if terms else []
                if wider and not any_mentions_subject(found, terms):
                    self.step(task_id, STEP_SEARCH, EVIDENCE_STEP)
                    more = await self._search(task_id, wider)
                    walls, refusals = await self._read(task_id, more, user)
                    sign_in.extend(walls)
                    refused_reads.extend(refusals)
                    found = merge_found(found, more)
            if terms:
                subject_first(found, terms)
        scene_part = SCENE_HEAD + scene if scene else ""
        context = "\n\n".join(part for part in (screen_text, scene_part, earlier) if part)
        if asks_future:
            context = "\n\n".join(part for part in (context, ASKS_FUTURE_NOTE) if part)
        if changed and confidence < rc.interpret_min_confidence:
            context = "\n\n".join(
                part
                for part in (
                    context,
                    LOW_CONFIDENCE_NOTE.format(heard=raw, meant=resolved_question),
                )
                if part
            )
        stable = (
            await self._stable_captions(
                state, quick, self._write_alias(quick), no_future=bool(row["no_future"])
            )
            if about_screen
            else StableCaptions()
        )
        answer = await self._write(
            task_id,
            user,
            resolved_question,
            context,
            description,
            found,
            quick,
            row["answer_lang"],
            terms,
            known,
            names=opening_names,
            stable=stable,
            titles=pick_titles,
            taste_question=question,
        )
        if not quick:
            # a give-up in front of a paused film and a question about it searches the film again even when the
            # question did not name it; a question not about the screen has nothing wider to search. Each round
            # searches queries no earlier round searched and stops when none are left (UTB-1243 review).
            wider = wider_queries(state, subject, related) if about_screen else []
            rounds = min(rc.accurate_rounds - 1, len(wider))
            pieces = [
                wider[i * len(wider) // rounds : (i + 1) * len(wider) // rounds]
                for i in range(rounds)
            ]
            for piece in pieces:
                if not piece or not is_giveup(answer):
                    break
                self.step(task_id, STEP_SEARCH, GIVEUP_STEP)
                more = await self._search(task_id, piece)
                if rc.read_pages:
                    walls, refusals = await self._read(task_id, more, user)
                    sign_in.extend(walls)
                    refused_reads.extend(refusals)
                found = merge_found(found, more)
                answer = await self._write(
                    task_id,
                    user,
                    resolved_question,
                    context,
                    description,
                    found,
                    quick,
                    row["answer_lang"],
                    terms,
                    known,
                    names=opening_names,
                    stable=stable,
                    titles=pick_titles,
                    taste_question=question,
                )
        if pick_titles and refused(answer):
            # a refusal of a pick question with titles on screen is never the answer: the pick list stands in for
            # it, built as a fallback so it is not cached (UTB-1085-9)
            answer = best_effort_answer(
                resolved_question,
                pick_titles,
                found,
                rc,
                state,
                row["answer_lang"] or rc.answer_default_lang,
            )
        if sign_in:
            # a site the research browser met a sign-in wall on is never silent: the answer says so, in its language
            answer["blocks"].extend(
                sign_in_blocks(sign_in, row["answer_lang"] or rc.answer_default_lang)
            )
        notice = sign_in_notice(refused_reads)
        if notice is not None:
            answer[NOTICE_KEY] = notice
        if is_giveup(answer):
            answer[GIVEUP_KEY] = True
        fill_card_images(answer, found)
        self._remember_urls(user.name, task_id, found, answer)
        return answer

    async def _resolve(
        self,
        question: str,
        raw: str | None,
        screen: str,
        earlier: str,
        state: dict[str, Any],
    ) -> Resolved | None:
        """The spoken question read against the screen and the thread it follows (UTB-1238): the repaired question,
        its subject and its related episodes. A follow-up is merged with the earlier unanswered question, so the
        planner never sees it alone. None when the model fails; the regex gate then decides as before, and unusable
        JSON takes the question to the screen when a film or video is on it."""
        rc = self.cfg.research
        parts = [f"Question: {question}"]
        if raw and raw != question:
            parts.append(f"Spoken: {raw}")
        if screen:
            parts.append(f"Screen:\n{screen}")
        cast = self._cast_of(state)
        if cast:
            line = cast_line(cast, rc.scene_cast_max)
            if line:
                parts.append("Cast and characters of this title: " + line)
        if earlier:
            parts.append(earlier)
        messages = [
            {"role": "system", "content": RESOLVE_SYSTEM},
            {"role": "user", "content": "\n\n".join(parts)},
        ]
        try:
            reply = await self.llm.chat(
                self.cfg.llm.route_task(ROUTE_RESOLVE, self.cfg.llm.summary),
                messages,
                model=rc.resolve_model or None,
                max_tokens=rc.resolve_max_tokens,
                priority=CALL_PRIORITY.get(),
                feature=self.cfg.llm.summary.feature,
            )
        except LLMError:
            return None
        return parse_resolution(reply, state)

    async def _scene_plan_search(
        self,
        task_id: int,
        user: UserConfig,
        question: str,
        screen_text: str,
        earlier: str,
        description: str | None,
        quick: bool,
        names: tuple[str, str] | None,
        subject: str = "",
        related: list[str] | None = None,
        state: dict[str, Any] | None = None,
        pick_titles: list[str] | None = None,
        *,
        no_future: bool = False,
    ) -> tuple[str | None, Found]:
        scene = None
        if names is not None and (screen_text or description):
            scene = await self._scene(
                task_id, question, screen_text, description, state or {}, no_future=no_future
            )
        scene_part = SCENE_HEAD + scene if scene else ""
        context = "\n\n".join(part for part in (screen_text, scene_part, earlier) if part)
        found = await self._plan_and_search(
            task_id,
            user,
            question,
            context if names is not None else "",
            description,
            quick,
            names,
            subject,
            related,
            state,
            pick_titles,
        )
        return scene, found

    async def _plan_and_search(
        self,
        task_id: int,
        user: UserConfig,
        question: str,
        context: str,
        description: str | None,
        quick: bool,
        names: tuple[str, str] | None = None,
        subject: str = "",
        related: list[str] | None = None,
        state: dict[str, Any] | None = None,
        pick_titles: list[str] | None = None,
    ) -> Found:
        rc = self.cfg.research
        if not rc.search_url:
            return await self._search(task_id, [])
        queries = await self._plan(
            task_id, user, question, context, description, quick, names, subject, related
        )
        # the canonical plot queries are built from the structured fields and always join the planner's (UTB-1238)
        state = state or {}
        canonical = (
            plot_queries(state, subject, related or []) if subject and is_film_screen(state) else []
        )
        count = rc.quick_queries if quick else rc.accurate_queries
        planned = [" ".join(q.split()) for q in queries if q.strip()]
        # the canonical plot queries come first, but the planner always keeps at least one slot
        canonical = canonical[: count - 1] if planned else canonical[:count]
        merged: list[str] = []
        for query in [*canonical, *planned]:
            query = " ".join(query.split())
            if query and query not in merged:
                merged.append(query)
        queries = merged[:count]
        if not queries and pick_titles:
            # a pick question with no planner query still gets one search on the titles it is looking at (UTB-1085-8)
            queries = [fallback_query(question, pick_titles)]
        if not queries:
            self.step(task_id, STEP_SEARCH, NO_SEARCH_NEEDED_TEXT)
            return Found()
        self.step(task_id, STEP_SEARCH, "Searching: " + "; ".join(queries))
        return await self._search(task_id, queries)

    async def _within_budget(self, task_id: int, kind: str, work, fallback):
        try:
            return await asyncio.wait_for(work, timeout=self.cfg.research.quick_budget_s)
        except TimeoutError:
            self.step(task_id, kind, QUICK_BUDGET_TEXT)
            return fallback

    async def _scene(
        self,
        task_id: int,
        question: str,
        screen_text: str,
        description: str | None,
        state: dict[str, Any] | None = None,
        *,
        no_future: bool = False,
    ) -> str | None:
        rc = self.cfg.research
        task = self.cfg.llm.route_task(ROUTE_SCENE, self.cfg.llm.summary)
        state = state or {}
        parts = [f"Question: {question}"]
        if screen_text:
            parts.append(f"Screen:\n{screen_text}")
        if description:
            parts.append(f"What the picture shows:\n{description}")
        cast = self._cast_of(state)
        if cast:
            line = cast_line(cast, rc.scene_cast_max)
            if line:
                parts.append("Cast and characters of this title: " + line)
        listed = self._catalogue_of(state)
        if listed and not no_future:
            synopsis = synopsis_of(
                listed.get("episodes") or [],
                (state.get("film") or {}).get("season"),
                (state.get("film") or {}).get("episode"),
                rc.scene_synopsis_max_chars,
            )
            if synopsis:
                parts.append(
                    "Episode synopsis (may reveal later events; "
                    + SPOILER_BLOCK_NOTE
                    + "):\n"
                    + synopsis
                )
        messages = [
            {"role": "system", "content": SCENE_SYSTEM + SCENE_CAST_RULE},
            {"role": "user", "content": "\n\n".join(parts)},
        ]
        try:
            raw = await self.llm.chat(
                task,
                messages,
                model=rc.scene_model or None,
                max_tokens=rc.scene_max_tokens,
                priority=CALL_PRIORITY.get(),
                feature=task.feature,
            )
        except LLMError:
            self.step(task_id, STEP_CONTEXT, SCENE_FAILED_STEP)
            return None
        brief = " ".join(str(raw or "").split())[: rc.scene_max_chars]
        if not brief:
            self.step(task_id, STEP_CONTEXT, SCENE_FAILED_STEP)
            return None
        self.db.execute("UPDATE research_tasks SET scene=? WHERE id=?", [brief, task_id])
        self.step(task_id, STEP_CONTEXT, SCENE_STEP.format(brief=brief[:SHORT_MAX_CHARS]))
        return brief

    def _catalogue_of(self, state: dict[str, Any]) -> dict[str, Any] | None:
        """The cached episode list (cast, synopsis) of the series on screen; None when it is not cached."""
        film = state.get("film") or {}
        title_id = _title_id(film.get(FILM_SOURCE_KEY) or film.get("id"))
        if state.get("screen") != "film" or title_id is None or self.episodes is None:
            return None
        return self.episodes.list_of(title_id)

    def _cast_of(self, state: dict[str, Any]) -> list[str]:
        listed = self._catalogue_of(state)
        return list(listed.get("cast") or []) if listed else []

    def _context(
        self,
        task_id: int,
        state: dict[str, Any],
        raw: str | None = None,
        *,
        no_future: bool = False,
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
            season, episode = film.get("season"), film.get("episode")
            if isinstance(season, int) and isinstance(episode, int):
                lines.append(f"Season: {season}")
                lines.append(f"Episode: {episode}")
                lines += self._episode_lines(
                    film.get(FILM_SOURCE_KEY) or film.get("id"),
                    season,
                    episode,
                    no_future=no_future,
                )
            if state.get("position_s") is not None:
                total = state.get("duration_s")
                lines.append(
                    f"Position: {clock_text(state['position_s'])}"
                    + (f" of {clock_text(total)}" if total else "")
                    + (" (paused)" if state.get("paused") else "")
                )
            focused = state.get("focused") or {}
            if focused.get("title"):
                lines.append(f"Focused card: {focused['title']}")
            titles = [c.get("title") for c in state.get("visible") or [] if c.get("title")]
            if titles:
                lines.append("Visible cards: " + "; ".join(titles))
            browse = browse_text(state)
            if browse:
                lines.append(browse)
            around = self._transcript_near(state, no_future=no_future)
            if around:
                lines.append("Transcript near the position:\n" + around)
            subtitles = self._subtitles_near(film, float(state.get("position_s") or 0.0), no_future)
            if subtitles:
                lines.append("Subtitles near the position:\n" + subtitles)
        text = "\n".join(lines)[: rc.context_max_chars]
        self.step(task_id, STEP_CONTEXT, _context_step(state, raw))
        return text

    def _episode_lines(
        self, film_id: Any, season: int, episode: int, *, no_future: bool = False
    ) -> list[str]:
        """The episode's own name and its neighbours from the kept episode list (`film_episodes.py`), when known.
        Watch-along (`no_future`) leaves the next episode out: it names what comes later."""
        title_id = _title_id(film_id)
        if title_id is None:
            return []
        rows = self.db.all(
            "SELECT season, episode, name FROM film_episodes WHERE title_id=? ORDER BY season, episode",
            [title_id],
        )
        keys = [(int(row["season"]), int(row["episode"])) for row in rows]
        if (season, episode) not in keys:
            return []
        index = keys.index((season, episode))
        lines: list[str] = []
        name = str(rows[index]["name"] or "").strip()
        if name:
            lines.append(f"Episode name: {name}")
        neighbours = (
            ((-1, "Previous episode"),)
            if no_future
            else ((-1, "Previous episode"), (1, "Next episode"))
        )
        for offset, label in neighbours:
            neighbour = index + offset
            if 0 <= neighbour < len(rows):
                row = rows[neighbour]
                tag = f"S{int(row['season']):02d}E{int(row['episode']):02d}"
                around = str(row["name"] or "").strip()
                lines.append(f"{label}: {tag}" + (f" {around}" if around else ""))
        return lines

    def _transcript_near(
        self,
        state: dict[str, Any],
        *,
        no_future: bool = False,
        before: int | None = None,
        after: int | None = None,
        relative: bool = False,
    ) -> str:
        rc = self.cfg.research
        found = self._transcript_of(state)
        if found is None:
            return ""
        position = float(state.get("position_s") or 0.0)
        if found.segments:
            window = rc.transcript_window_s
            near = self._segment_lines(
                found,
                position,
                window if before is None else before,
                window if after is None else after,
                no_future,
                relative=relative,
            )
            if near:
                return near
        if before is not None or after is not None:
            return ""
        return "" if no_future else found.text[: rc.transcript_max_chars]

    def _subtitles_near(
        self,
        film: dict[str, Any],
        position: float,
        no_future: bool,
        *,
        relative: bool = False,
    ) -> str:
        """The subtitle lines the TV reported near a film's position (`film.subtitles_near`: `{t_s, text}`),
        within the vision window (`vision_transcript_before_s` before, `vision_transcript_after_s` after)."""
        rc = self.cfg.research
        high = 0.0 if no_future else float(rc.vision_transcript_after_s)
        low = position - rc.vision_transcript_before_s
        near = [
            f"[{_label(line['t_s'], position, relative)}] {line['text']}"
            for line in film.get("subtitles_near") or []
            if isinstance(line, dict)
            and isinstance(line.get("t_s"), int | float)
            and isinstance(line.get("text"), str)
            and low <= line["t_s"] <= position + high
        ]
        return "\n".join(near)[: rc.transcript_max_chars]

    def _transcript_of(self, state: dict[str, Any]):
        video = state.get("video_id") if state.get("screen") == "player" else None
        return self.transcripts.cached(video) if video else None

    def _write_alias(self, quick: bool) -> str:
        """The alias the writer call runs on: the research model of the mode, else the task's own model."""
        rc = self.cfg.research
        if quick:
            return rc.quick_model or self.cfg.llm.summary.model
        return rc.accurate_model or self.cfg.llm.answer.model

    def _log_prompt(self, task_id: int, messages: list[dict[str, Any]], stable: str) -> None:
        """One line per writer call: the prompt's size and whether the stable prefix is set, never its text."""
        text = "".join(str(m.get("content") or "") for m in messages)
        tokens = tokens_of(text, self.cfg.summary.chars_per_token)
        log.info(
            "research prompt: task=%s estimated_tokens=%s stable_prefix_chars=%s stable_prefix_set=%s",
            task_id,
            tokens,
            len(stable),
            bool(stable),
        )

    async def _stable_captions(
        self, state: dict[str, Any], quick: bool, alias: str, *, no_future: bool
    ) -> StableCaptions:
        """The whole captions of the playing title, within the answering alias's share of its context window, as
        `StableCaptions`: the text for the writer and the two halves of it the spoiler rule reads. The text
        depends only on the title and the position bucket, so every question in one bucket shares its prefix and the
        provider's prompt cache can reuse it. `no_future` (watch-along) never carries a line after the pause."""
        rc = self.cfg.research
        if (state.get("screen") or "") not in ("player", "film"):
            return StableCaptions()
        video = (
            state.get("video_id")
            if state.get("screen") == "player"
            else (state.get("film") or {}).get("id")
        )
        if not video:
            return StableCaptions()
        window = rc.context_windows.get(alias, rc.context_window_default)
        share = rc.quick_context_share if quick else rc.context_share
        budget = budget_chars(
            window, share, rc.answer_reserve_tokens, float(self.cfg.summary.chars_per_token)
        )
        split = bucket_of(float(state.get("position_s") or 0.0), rc.position_bucket_s)
        before, after = await self._title_lines(
            str(video),
            fetch=(state.get("screen") == "player" and not quick),
            split=split,
            no_future=no_future,
        )
        episodes = await self._series_episodes(state, no_future=no_future)
        if not before and not after and not episodes:
            return StableCaptions(NO_CAPTIONS_NOTE)
        block = stable_captions(before, after, episodes, budget, rc.max_other_episodes)
        return block if block.text else StableCaptions(BUDGET_NOTE)

    async def _series_episodes(
        self, state: dict[str, Any], *, no_future: bool = False
    ) -> list[Episode]:
        """The other episodes of the series this one belongs to, whose captions the server already holds: the earlier
        ones first (nearest first), then the later ones (nearest first, a spoiler). Nothing is fetched and no episode
        is asked of YouTube: one the cache lacks is left out, as one the viewer never opened. `no_future`
        (watch-along) never carries a later episode."""
        film = state.get("film") or {}
        try:
            imdb, season, episode = parse_source_key(str(film.get(FILM_SOURCE_KEY) or ""))
        except ValueError:
            return []
        if season is None or episode is None:  # a movie has no other episodes
            return []
        current = (season, episode)
        rows = self.db.all(
            SERIES_ROWS_SQL,
            [f"{SOURCE_KEY_PREFIX}{imdb}:", f"{SOURCE_KEY_PREFIX}{imdb}{SOURCE_KEY_SERIES_END}"],
        )
        found: dict[tuple[int, int], tuple[int, str, Episode]] = {}
        for row in rows:
            meta = json.loads(row["json"] or "{}")
            if meta.get("source_kind") != FILM_SOURCE_KIND:
                continue
            try:
                other_imdb, other_season, other_episode = parse_source_key(
                    str(meta.get("source_key") or "")
                )
            except ValueError:
                continue
            if other_imdb != imdb or other_season is None or other_episode is None:
                continue
            code = (other_season, other_episode)
            if code == current:
                continue
            lines_before, lines_after = await self._title_lines(str(row["video_id"]))
            lines = [*lines_before, *lines_after]
            if not lines:
                continue
            title = EPISODE_SUFFIX_RE.sub("", str(meta.get("title") or "")).strip()
            other = Episode(f"S{code[0]:02d}E{code[1]:02d}", title, lines, later=code > current)
            held = found.get(code)
            if (
                held is None
                or len(lines) > len(held[2].lines)
                or (len(lines) == len(held[2].lines) and str(row["video_id"]) < held[1])
            ):
                found[code] = (len(lines), str(row["video_id"]), other)
        earlier = [
            found[code][2] for code in sorted((c for c in found if c < current), reverse=True)
        ]
        if no_future:
            return earlier
        later = [found[code][2] for code in sorted(c for c in found if c > current)]
        return [*earlier, *later]

    async def _title_lines(
        self,
        video: str,
        *,
        fetch: bool = False,
        split: float = 0.0,
        no_future: bool = False,
    ) -> tuple[list[CaptionLine], list[CaptionLine]]:
        """The title's caption lines split at the position bucket into `(before, after)`: one `CaptionLine` per
        non-empty segment (whitespace collapsed), a line before when its segment ended at or before `split`. A
        transcript with text but no segments has no times, so it counts as after the position and a watch-along
        (`no_future`) drops it. `fetch` (accurate mode, a playing video) asks YouTube once for a transcript the cache
        lacks; a failure is no lines, never a retry in this question. A film is never fetched."""
        found = self.transcripts.cached(video)
        if found is None and fetch:
            try:
                found = await self.transcripts.get(video, CALL_PRIORITY.get())
            except (NoCaptions, YoutubeError):
                return [], []
        if found is None:
            return [], []
        if found.segments:
            before = [
                CaptionLine(float(start), " ".join(text.split()))
                for start, end, text in found.segments
                if text.strip() and float(end) <= split
            ]
            after = (
                []
                if no_future
                else [
                    CaptionLine(float(start), " ".join(text.split()))
                    for start, end, text in found.segments
                    if text.strip() and float(end) > split
                ]
            )
            return before, after
        text = " ".join((found.text or "").split())
        if not text or no_future:
            return [], []
        return [], [CaptionLine(split, text)]

    def _segment_lines(
        self,
        found,
        position: float,
        before: float,
        after: float,
        no_future: bool,
        *,
        relative: bool = False,
    ) -> str:
        near = [
            f"[{_label(start, position, relative)}] {text}"
            for start, end, text in found.segments
            if _in_window(start, end, position, before, after, no_future)
        ]
        return "\n".join(near)[: self.cfg.research.transcript_max_chars]

    async def _vision(
        self,
        task_id: int,
        state: dict[str, Any],
        question: str,
        *,
        local_only: bool = False,
        speed_name: str = speed.DEFAULT,
    ) -> str | None:
        rc = self.cfg.research
        if local_only and (state.get("screen") or "") == "film":
            self.step(task_id, STEP_VISION, FILM_NO_PICTURE_STEP)
            return FILM_NO_PICTURE
        position = float(state.get("position_s") or 0.0)
        offsets = [o for o in rc.vision_offsets_s if not (local_only and o > 0)]
        times = strip_times(offsets, position, state.get("duration_s"))
        results = await asyncio.gather(
            *(self._frame_at(state, at) for _, at, _ in times), return_exceptions=True
        )
        strip: list[tuple[float, bytes]] = []
        moment: bytes | None = None
        for (offset, _, is_moment), result in zip(times, results, strict=True):
            if isinstance(result, bytes):
                if is_moment:
                    moment = result
                if is_moment or all(result != jpeg for _, jpeg in strip):
                    strip.append((offset, result))
            elif is_moment:
                return self._vision_failed(task_id, state, result)
            elif not isinstance(result, FrameUnavailable | YoutubeError):
                raise result
        self.db.execute("UPDATE research_tasks SET frame=? WHERE id=?", [moment, task_id])
        self.step(task_id, STEP_VISION, "Looking at the picture")
        task = self.cfg.llm.route_task(
            ROUTE_VISION, self.cfg.llm.cuts_vision or self.cfg.llm.summary
        )
        words = f"Question: {question}\n{STRIP_NOTE}"
        position = float(state.get("position_s") or 0.0)
        around = self._transcript_near(
            state,
            no_future=local_only,
            before=rc.vision_transcript_before_s,
            after=rc.vision_transcript_after_s,
            relative=True,
        )
        if around:
            words += "\nTranscript near the position (times relative to the pause):\n" + around
        subtitles = self._subtitles_near(
            state.get("film") or {}, position, local_only, relative=True
        )
        if subtitles:
            words += "\nSubtitles near the position (times relative to the pause):\n" + subtitles
        content: list[dict[str, Any]] = [{"type": "text", "text": words}]
        if rc.vision_multi_image or len(strip) == 1:
            for offset, jpeg in strip:
                content.append({"type": "text", "text": f"Frame at {offset_label(offset)}:"})
                content.append({"type": "image_url", "image_url": {"url": _data_url(jpeg)}})
        else:
            sheet = await asyncio.to_thread(
                contact_sheet,
                [(offset_label(offset), jpeg) for offset, jpeg in strip],
                self.cfg.screens.frame_width,
            )
            content.append({"type": "image_url", "image_url": {"url": _data_url(sheet)}})
        messages = [
            {"role": "system", "content": VISION_SYSTEM},
            {"role": "user", "content": content},
        ]
        try:
            return await self.llm.chat(
                task,
                messages,
                model=speed.vision_model(
                    speed_name, rc.vision_model, rc.vision_fast_model, rc.vision_accurate_model
                )
                or None,
                max_tokens=rc.vision_max_tokens,
                priority=CALL_PRIORITY.get(),
                feature=task.feature,
            )
        except LLMError:
            self.step(task_id, STEP_VISION, "The picture could not be described")
            return None

    async def _frame_at(self, state: dict[str, Any], at: float) -> bytes:
        return await self.frames.frame({**state, "position_s": at}, exact=True)

    def _vision_failed(self, task_id: int, state: dict[str, Any], exc: BaseException) -> str | None:
        if not isinstance(exc, FrameUnavailable | YoutubeError):
            raise exc
        if (state.get("screen") or "") == "film" and (state.get("film") or {}).get("stream_url"):
            reason = getattr(exc, "reason", None)
            text = FILM_NO_PICTURE_STEP
            if reason:
                text += FILM_HOST_REFUSED_STEP
            self.step(task_id, STEP_VISION, text)
            return FILM_NO_PICTURE
        self.step(task_id, STEP_VISION, "No picture of the screen is available")
        return None

    async def _plan(
        self,
        task_id,
        user,
        question,
        context,
        description,
        quick,
        names: tuple[str, str] | None = None,
        subject: str = "",
        related: list[str] | None = None,
    ) -> list[str]:
        rc = self.cfg.research
        count = rc.quick_queries if quick else rc.accurate_queries
        parts = [f"Question: {question}"]
        if subject:
            parts.append(f"Subject (the screen): {subject}")
        if related:
            parts.append("Related episodes: " + "; ".join(related))
        if context:
            parts.append(f"Context:\n{context}")
        if description:
            parts.append(f"What the picture shows:\n{description}")
        messages = [
            {"role": "system", "content": PLAN_SYSTEM.replace("{count}", str(count))},
            {"role": "user", "content": "\n\n".join(parts)},
        ]
        queries: list[str] = []
        try:
            raw = await self.llm.chat(
                self.cfg.llm.route_task(ROUTE_PLAN, self.cfg.llm.summary),
                messages,
                model=rc.plan_model or None,
                max_tokens=rc.plan_max_tokens,
                priority=CALL_PRIORITY.get(),
                feature=self.cfg.llm.summary.feature,
            )
            doc = extract_json(raw)
            listed = doc.get("queries") if isinstance(doc, dict) else None
            queries = [q.strip() for q in listed or [] if isinstance(q, str) and q.strip()]
        except (LLMError, ValueError):
            queries = [question]
        queries = queries[:count]
        if names is not None:
            queries = [with_screen_names(q, *names, related) for q in queries]
        return queries

    async def _search(self, task_id: int, queries: list[str]) -> Found:
        rc = self.cfg.research
        found = Found()
        if not rc.search_url:
            self.step(task_id, STEP_SEARCH, NO_SEARCH_TEXT)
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
        refused: list[int] | None = None,
    ) -> tuple[bytes, str] | None:
        """`(body, content type)` of a 200 answer, read under `limit`; None for anything else. Never raises on the network.
        When `refused` is given, a refusal status in `SIGN_IN_STATUSES` is appended to it."""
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
                    if refused is not None and resp.status_code in SIGN_IN_STATUSES:
                        refused.append(resp.status_code)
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

    async def _read(
        self, task_id: int, found: Found, user: UserConfig
    ) -> tuple[list[str], list[str]]:
        """The top pages, read with plain HTTP; a page of a host in `[research] browser_read_hosts` is read through
        the research browser instead (the sites that need the owner's session). Returns `(walls, refusals)`: the sites
        the browser met a sign-in wall on (for the answer's text blocks) and every site whose page read was refused
        (for the structured notice); every other read failure only leaves the step."""
        rc = self.cfg.research
        gate = asyncio.Semaphore(rc.read_concurrency)
        found.sources = rank_sources(found.sources, rc)
        targets = found.sources[: rc.read_pages]
        leads: dict[str, tuple[str, tuple[str, str]]] = {}
        signed: list[str] = []
        refused_sites: list[str] = []

        async def one(source: Source) -> None:
            async with gate:
                if self._browser_reads(source.url, user):
                    read = await self._browser_page(task_id, source, user)
                    if read == BROWSER_READ:
                        record_reading_site(
                            self.db,
                            source.url,
                            source.site,
                            clock=self.clock(),
                            read=True,
                        )
                    else:
                        self.step(task_id, STEP_READ, f"Could not read {source.site}")
                        if read == BROWSER_SIGN_IN:
                            record_reading_site(
                                self.db,
                                source.url,
                                source.site,
                                clock=self.clock(),
                                read=False,
                                sign_in_status=READING_SITE_SIGN_IN,
                            )
                            signed.append(source.site)
                            refused_sites.append(source.site)
                    return
                refused: list[int] = []
                got = await self._get(
                    source.url,
                    allow_hosts=[],
                    limit=rc.page_max_bytes,
                    timeout=rc.page_timeout_s,
                    accept=PAGE_ACCEPT,
                    refused=refused,
                )
                lead = await self._wikipedia_lead(source.url)
            if lead:
                leads[source.url] = (lead, (source.title, source.url))
            if got is None or not any(kind in got[1] for kind in TEXT_TYPES):
                if got is None and refused:
                    if self._browser_fallback(user):
                        read = await self._browser_page(task_id, source, user, fallback=True)
                        if read == BROWSER_READ:
                            record_reading_site(
                                self.db,
                                source.url,
                                source.site,
                                clock=self.clock(),
                                read=True,
                            )
                        else:
                            self.step(task_id, STEP_READ, f"Could not read {source.site}")
                            if read == BROWSER_SIGN_IN:
                                record_reading_site(
                                    self.db,
                                    source.url,
                                    source.site,
                                    clock=self.clock(),
                                    read=False,
                                    sign_in_status=READING_SITE_SIGN_IN,
                                )
                                signed.append(source.site)
                                refused_sites.append(source.site)
                        return
                    record_reading_site(
                        self.db,
                        source.url,
                        source.site,
                        clock=self.clock(),
                        read=False,
                        sign_in_status=READING_SITE_SIGN_IN,
                    )
                    self.step(
                        task_id,
                        STEP_READ,
                        f"{source.site} did not let me read it (it may need you signed in)",
                    )
                    refused_sites.append(source.site)
                else:
                    self.step(task_id, STEP_READ, f"Could not read {source.site}")
                return
            page = extract_page(got[0].decode("utf-8", errors="replace"), rc.page_max_chars)
            source.text = page["text"]
            image = page["image"]
            if image:
                image = _absolute(source.url, image)
                if is_web_url(image):
                    found.images.setdefault(image, (source.title, source.url))
            record_reading_site(self.db, source.url, source.site, clock=self.clock(), read=True)
            self.step(task_id, STEP_READ, f"Read {source.site}")

        await asyncio.gather(*(one(s) for s in targets))
        first = dict(leads[s.url] for s in targets if s.url in leads)
        found.images = {**first, **{u: m for u, m in found.images.items() if u not in first}}
        return signed, refused_sites

    def _browser_reads(self, url: str, user: UserConfig) -> bool:
        """True when this page goes to the research browser: its host is in `[research] browser_read_hosts`, the
        browser is configured and the viewer may use it (their signed-in sessions)."""
        from .web_reader import browser_allowed

        return bool(
            self.browser is not None
            and browser_allowed(user)
            and host_matches(site_of(url), self.cfg.research.browser_read_hosts)
        )

    def _browser_fallback(self, user: UserConfig) -> bool:
        """True when a plain page read refused with a sign-in status may go to the research browser: the server
        has a browser, the viewer may use it and the accurate writer's whole routed chain is a local model."""
        from .web_reader import browser_allowed

        return bool(
            self.browser is not None and browser_allowed(user) and self._local_answer_model()
        )

    def _local_answer_model(self) -> bool:
        """Whether every target of the accurate writer's routed chain (fallbacks included) is a local engine:
        text read with the viewer's sign-in goes only to a local model."""
        taste = getattr(self, "taste", None)
        if taste is None:
            return False
        rc = self.cfg.research
        task = self.cfg.llm.answer.model_copy(update={"max_tokens": rc.write_max_tokens})
        task = self.cfg.llm.route_task(ROUTE_ACCURATE_WRITE, task)
        chain = self.llm.chain(task, rc.accurate_model or None, task.feature)
        return bool(chain) and all(taste.is_local(provider, name) for provider, name in chain)

    async def _browser_page(
        self, task_id: int, source: Source, user: UserConfig, *, fallback: bool = False
    ) -> str:
        """One page through the research browser: `BROWSER_READ` when its text is on the source, `BROWSER_SIGN_IN`
        when the page is behind a sign-in wall (the browser stayed on another site, or the snapshot is a login
        form), `BROWSER_FAILED` for every other end (a busy or down browser, a refused URL, a captcha page). Only
        the sign-in wall is worth telling the viewer about. A `fallback` read (after a plain refusal) says it read
        the page via the viewer's browser."""
        from .web_reader import read_page as browser_read

        result = await browser_read(
            source.url, user=user, driver=self.browser, resolver=self.resolver
        )
        if result.outcome == "login_required":
            return BROWSER_SIGN_IN
        if result.outcome != "ok":
            return BROWSER_FAILED
        outcome = page_outcome.classify(source.url, result.page_url, None, result.text)
        if outcome.kind == page_outcome.LOGIN_REQUIRED:
            return BROWSER_SIGN_IN
        if outcome.kind != page_outcome.OK:
            return BROWSER_FAILED
        source.text = " ".join(result.text.split())[: self.cfg.research.page_max_chars]
        wording = "via your browser" if fallback else "through the browser"
        self.step(task_id, STEP_READ, f"Read {source.site} {wording}")
        return BROWSER_READ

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

    def _taste_part(self, user: UserConfig, question: str, chain: list[tuple[str, str]]) -> str:
        """The user's stored taste brief for the writer, when the question is about taste and every model in the
        writer's own routed chain is local. `chain` is what `_write` calls, so the gate and the call cannot differ."""
        taste = getattr(self, "taste", None)
        if taste is None:
            return ""
        brief = taste.brief_for(user.name, question, targets=chain)
        return f"{TASTE_HEAD}\n{brief}" if brief else ""

    async def _write(
        self,
        task_id,
        user,
        question,
        context,
        description,
        found: Found,
        quick: bool,
        lang: str | None = None,
        terms: list[str] | None = None,
        known: str = "",
        names: tuple[str, ...] = (),
        *,
        stable: StableCaptions = StableCaptions(),
        titles: list[str] | None = None,
        taste_question: str | None = None,
    ):
        rc = self.cfg.research
        lang = lang or rc.answer_default_lang
        terms = terms or []
        # the runs of the captions after the position the viewer has not seen: a spoiler with or without a block
        # (the question and the screen are what the viewer already knows, so a run in them is not one)
        hidden = hidden_runs(stable.after, f"{stable.seen}\n{context}\n{question}", HIDDEN_NGRAM)
        languages = tuple(rc.answer_languages)
        task = (self.cfg.llm.summary if quick else self.cfg.llm.answer).model_copy(
            update={"max_tokens": rc.write_max_tokens}
        )
        if quick:
            task = self.cfg.llm.route_task(ROUTE_QUICK_WRITE, task)
        else:
            task = self.cfg.llm.route_task(ROUTE_ACCURATE_WRITE, task)
        model = (rc.quick_model if quick else rc.accurate_model) or None
        chain = self.llm.chain(task, model, task.feature)
        taste_part = self._taste_part(user, taste_question, chain) if taste_question else ""
        if taste_part:
            context = "\n\n".join(part for part in (context, taste_part) if part)
            self.step(task_id, STEP_CONTEXT, TASTE_STEP)
        self.step(task_id, STEP_WRITE, "Writing the answer")
        system = (
            WRITE_SYSTEM.replace("{style}", QUICK_STYLE if quick else ACCURATE_STYLE)
            .replace("{document_style}", QUICK_DOCUMENT_STYLE if quick else ACCURATE_DOCUMENT_STYLE)
            .replace("{language_rule}", LANGUAGE_RULE.format(language=language_name(lang)))
        )
        if titles:
            system = system + " " + RECOMMEND_RULE
        messages = [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": _write_prompt(
                    question, context, description, found, quick, stable=stable.text, titles=titles
                ),
            },
        ]
        self._log_prompt(task_id, messages, stable.text)

        raw: str | None = None
        answer: dict[str, Any] | None = None
        parsed_ok = False
        shorter = False
        opening_retry = False
        for attempt in range(2):
            try:
                raw, truncated = await self._ask(task, model, messages, shorter)
            except LLMError:
                if raw is None:
                    raise ResearchFailed(MODEL_DOWN_TEXT) from None
                break
            parsed = parse_reply(raw, truncated=truncated)
            parsed_ok = parsed.doc is not None
            if parsed.doc is None:
                answer, problems = None, [REPAIR_FAILED]
            else:
                try:
                    answer, problems = validate_answer(
                        parsed.doc,
                        rc,
                        found,
                        question,
                        strict_document=attempt == 0,
                        repair_leaks=attempt == 1,
                        known=known,
                        lang=lang,
                        hidden=hidden,
                    )
                except (TypeError, AttributeError, KeyError):
                    answer, problems = None, ["the reply had the wrong shape"]
                if taste_part and answer is not None:
                    answer[TASTE_KEY] = True
            if parsed.truncated and answer is None:
                shorter = True
                problems = [TRUNCATED_NOTE]
            elif answer is None:
                shorter = False
            if answer is not None and description == FILM_NO_PICTURE:
                if NO_PICTURE_SAID not in str(answer.get("spoken", "")).casefold():
                    answer, problems = None, ["say: I could not get the picture from the film"]
            note = REPAIR_NOTE
            opening = _opening_of(answer, names, description) if attempt == 0 else None
            if opening is not None:
                # one repeat only, and the second answer is always kept: a wrong opening is better than no answer
                opening_retry = True
                problems = [opening]
                self.step(task_id, STEP_WRITE, "Rewriting the answer")
            elif answer is not None:
                if opening_retry and _opening_of(answer, names, description):
                    log.info(OPENING_KEPT_LOG, task_id)
                language_issues = language_problems(answer, lang, languages)
                if not language_issues:
                    consistency = consistency_problems(answer, found, terms)
                    if not consistency:
                        return answer
                    if attempt == 1:
                        return answer
                    problems = consistency
                    note = CONSISTENCY_NOTE
                    self.step(task_id, STEP_WRITE, "Rewriting the answer")
                elif attempt == 1:
                    self.step(
                        task_id,
                        STEP_LANGUAGE_FIX,
                        "Keeping only the parts in " + language_name(lang),
                    )
                    return conform_language(answer, lang, languages, rc, found, question)
                else:
                    problems = language_issues
                    self.step(task_id, STEP_LANGUAGE_FIX, "Asking again in " + language_name(lang))
            elif attempt == 1:
                break
            else:
                self.step(task_id, STEP_WRITE, "Fixing the answer format")
            note = note.format(problems="\n".join(f"- {p}" for p in problems))
            messages = [
                *messages,
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"{SHORTER_NOTE}\n{note}" if shorter else note},
            ]
        if raw is not None and not parsed_ok:
            self._log_reply_failure(task_id, raw)
        fallback = fallback_answer(raw, found, rc, question, screen=context, lang=lang)
        if language_problems(fallback, lang, languages):
            return conform_language(fallback, lang, languages, rc, found, question)
        return fallback

    async def _agent_pipeline(
        self,
        task_id: int,
        user: UserConfig,
        state: dict[str, Any],
        question: str,
        context: str,
        row,
        quick: bool,
        pick_titles: list[str],
        *,
        known: str = "",
        stable: StableCaptions = StableCaptions(),
    ) -> dict[str, Any]:
        """The research agent path when `[research] agent` is on: build one `ToolSession` for the question, run the
        bounded conversation in `research_agent.py`, and turn its partial answer into the answer contract."""
        from . import research_agent
        from .research_tools import ToolSession
        from .research_transcribe import TranscribeDeps
        from .researchmode.fetch import PageFetcher
        from .researchmode.search import SearchService
        from .researchmode.store import ResearchStore
        from .youtube import Clock

        rc = self.cfg.research
        lang = row["answer_lang"] or rc.answer_default_lang
        hidden = hidden_runs(stable.after, f"{stable.seen}\n{context}\n{question}", HIDDEN_NGRAM)
        store = ResearchStore(self.db)
        clock = Clock()
        search = SearchService(
            self.cfg, store, clock, transport=self.transport, resolver=self.resolver
        )
        fetcher = PageFetcher(
            self.cfg, store, clock, transport=self.transport, resolver=self.resolver
        )
        session = ToolSession(
            cfg=self.cfg,
            state=state,
            user=user.name,
            user_cfg=user,
            transcripts=self.transcripts,
            content=self.content,
            search=search,
            fetcher=fetcher,
            store=self.screens,
            transcribe_deps=TranscribeDeps(self.cfg, self.asr, gate=self.gate),
            frames_service=self.frames,
            vision=self._agent_vision,
            driver=self.browser if self._local_answer_model() else None,
            question=question,
            no_future=bool(row["no_future"]),
        )
        task = (self.cfg.llm.summary if quick else self.cfg.llm.answer).model_copy(
            update={"max_tokens": rc.write_max_tokens}
        )
        if quick:
            task = self.cfg.llm.route_task(ROUTE_QUICK_WRITE, task)
        else:
            task = self.cfg.llm.route_task(ROUTE_ACCURATE_WRITE, task)
        model = (rc.quick_model if quick else rc.accurate_model) or None
        messages = [
            {"role": "system", "content": research_agent.AGENT_SYSTEM},
            {
                "role": "user",
                "content": "\n\n".join(
                    part
                    for part in (
                        f"Question: {question}",
                        f"Context:\n{context}" if context else "",
                        f"Answer in {language_name(lang)}.",
                    )
                    if part
                ),
            },
        ]
        self.step(task_id, STEP_SEARCH, "Researching with the agent")
        try:
            run = await research_agent.run_agent(
                session,
                self.llm,
                task,
                messages,
                max_iterations=rc.agent_iterations,
                model=model,
                max_tokens=rc.write_max_tokens,
                priority=CALL_PRIORITY.get(),
                feature=task.feature,
            )
        except LLMError:
            raise ResearchFailed(MODEL_DOWN_TEXT) from None
        results = run.get("results") or []
        found = await self._agent_found(results, rc)
        signed, refused_reads = self._agent_read_sites(results)
        answer = self._agent_answer(
            run, found, question, context, lang, rc, known=known, hidden=hidden
        )
        if pick_titles and refused(answer):
            answer = best_effort_answer(question, pick_titles, found, rc, state, lang)
        if signed:
            answer["blocks"].extend(sign_in_blocks(signed, lang))
        notice = sign_in_notice(refused_reads)
        if notice is not None:
            answer[NOTICE_KEY] = notice
        if is_giveup(answer):
            answer[GIVEUP_KEY] = True
        fill_card_images(answer, found)
        self._remember_urls(user.name, task_id, found, answer)
        return answer

    def _agent_read_sites(self, results: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
        """Record the agent's page reads in `reading_sites` and return `(signed, refused)`: the sites the browser
        met a sign-in wall on (the answer's sign-in text blocks) and every site whose read was refused for a sign-in
        status (the structured notice), as the old pipeline collects them."""
        signed: list[str] = []
        refused_sites: list[str] = []
        recorded_ok: set[str] = set()
        recorded_refused: set[str] = set()
        clock = self.clock()
        for entry in results:
            if entry.get("name") != "read_page":
                continue
            out = entry.get("result")
            if not isinstance(out, dict):
                continue
            args = entry.get("arguments")
            asked = (
                args.get("url")
                if isinstance(args, dict) and isinstance(args.get("url"), str)
                else ""
            )
            url = out.get("url") if out.get("ok") and isinstance(out.get("url"), str) else ""
            canonical = canonical_url(asked or url) or (asked or url)
            site = site_of(canonical)
            if out.get("ok"):
                if canonical and canonical not in recorded_ok:
                    recorded_ok.add(canonical)
                    record_reading_site(self.db, canonical, site, clock=clock, read=True)
                continue
            reason = out.get("reason")
            sign_in = reason == "login_required" or (
                out.get("state") == REFUSED and out.get("status") in SIGN_IN_STATUSES
            )
            if sign_in and canonical and canonical not in recorded_refused:
                recorded_refused.add(canonical)
                record_reading_site(
                    self.db,
                    canonical,
                    site,
                    clock=clock,
                    read=False,
                    sign_in_status=READING_SITE_SIGN_IN,
                )
                signed.append(site)
                refused_sites.append(site)
        return signed, refused_sites

    async def _agent_vision(self, content: list[dict[str, Any]]) -> str:
        """The vision callback of `ToolSession.frames`: one model call describing the pictures, "" when it fails."""
        from .research_tools import FRAMES_SYSTEM

        rc = self.cfg.research
        task = self.cfg.llm.route_task(
            ROUTE_VISION, self.cfg.llm.cuts_vision or self.cfg.llm.summary
        )
        messages = [
            {"role": "system", "content": FRAMES_SYSTEM},
            {"role": "user", "content": content},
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
            return ""

    async def _agent_found(self, results: list[dict[str, Any]], rc: ResearchConfig) -> Found:
        """The sources and pictures the agent's search and page tools found, for the answer's links and cards."""
        found = Found()
        seen: set[str] = set()
        read_urls: list[str] = []
        for entry in results:
            name, out = entry.get("name"), entry.get("result")
            if not isinstance(out, dict) or not out.get("ok"):
                continue
            if name == "search_web":
                hits = out.get("results") if isinstance(out.get("results"), list) else []
                for item in hits:
                    if not isinstance(item, dict):
                        continue
                    url = item.get("url")
                    if not is_web_url(url):
                        continue
                    key = norm_url(url)
                    if key in seen:
                        continue
                    seen.add(key)
                    found.sources.append(
                        Source(
                            _text(item.get("title"), TITLE_MAX_CHARS) or site_of(url),
                            url,
                            _text(item.get("snippet"), SNIPPET_MAX_CHARS) or "",
                        )
                    )
            elif name == "read_page":
                url = out.get("url")
                if not is_web_url(url):
                    continue
                key = norm_url(url)
                text = out.get("text") if isinstance(out.get("text"), str) else ""
                image = out.get("image")
                if is_web_url(image):
                    found.images.setdefault(image, (site_of(url), url))
                if url not in read_urls:
                    read_urls.append(url)
                if key in seen:
                    for source in found.sources:
                        if norm_url(source.url) == key:
                            source.text = text[: rc.page_max_chars] if text else source.text
                            break
                    continue
                seen.add(key)
                found.sources.append(
                    Source(
                        site_of(url),
                        url,
                        text[:SNIPPET_MAX_CHARS],
                        text[: rc.page_max_chars],
                    )
                )
        found.sources = found.sources[: rc.search_results * 3]
        leads: dict[str, tuple[str, tuple[str, str]]] = {}
        for url in read_urls:
            lead = await self._wikipedia_lead(url)
            if lead:
                leads[url] = (lead, (site_of(url), url))
        found.images = {**leads, **{u: m for u, m in found.images.items() if u not in leads}}
        return found

    def _agent_answer(
        self,
        run: dict[str, Any],
        found: Found,
        question: str,
        context: str,
        lang: str,
        rc: ResearchConfig,
        *,
        known: str = "",
        hidden: frozenset[str] = frozenset(),
    ) -> dict[str, Any]:
        """The answer dict for an agent run: a valid JSON reply is validated (a spoiler leak is repaired); a supplied
        answer shape is validated; otherwise the assembled text becomes the fallback answer with the sources the
        tools found."""
        text = run.get("text") if isinstance(run.get("text"), str) else ""
        parsed = parse_reply(text)
        if isinstance(parsed.doc, dict):
            try:
                answer, _problems = validate_answer(
                    parsed.doc,
                    rc,
                    found,
                    question,
                    strict_document=False,
                    repair_leaks=True,
                    known=known,
                    lang=lang,
                    hidden=hidden,
                )
            except (TypeError, AttributeError, KeyError):
                answer = None
            if answer is not None:
                return answer
        blocks = run.get("blocks")
        spoken = run.get("spoken")
        if isinstance(blocks, list) and blocks and isinstance(spoken, str):
            default_blocks = [{"type": "text", "markdown": text}]
            default_spoken = cut_short(" ".join(text.split()), rc.spoken_max_chars)
            if blocks != default_blocks or spoken != default_spoken:
                try:
                    answer, _problems = validate_answer(
                        {"spoken": spoken, "blocks": blocks},
                        rc,
                        found,
                        question,
                        strict_document=False,
                        repair_leaks=True,
                        known=known,
                        lang=lang,
                        hidden=hidden,
                    )
                except (TypeError, AttributeError, KeyError):
                    answer = None
                if answer is not None:
                    return answer
        return fallback_answer(text, found, rc, question, screen=context, lang=lang)

    async def _ask(self, task, model, messages, shorter: bool) -> tuple[str, bool]:
        """One model call; after a reply cut short the call has the answer limit doubled. `(text, truncated)`:
        `chat` marks a cut reply with CUT_MARK at its end."""
        budget = task.max_tokens * TRUNCATION_RETRY_FACTOR if shorter else task.max_tokens
        text = await self.llm.chat(
            task,
            messages,
            model=model,
            max_tokens=budget,
            priority=CALL_PRIORITY.get(),
            feature=task.feature,
        )
        if text.endswith(CUT_MARK):
            return text[: -len(CUT_MARK)], True
        return text, False

    def _log_reply_failure(self, task_id: int, raw: str | None) -> None:
        log.warning("research reply not parsed (task %s)", task_id)
        if self.ledger is None:
            return
        try:
            self.ledger.record(
                "research",
                "answer",
                message=REPLY_FAILED_LEDGER,
                category=CATEGORY_BUG,
                detail=raw_for_log(raw),
            )
        except Exception:
            log.warning("could not record a research failure in the ledger", exc_info=True)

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
                answer,
                FRAME_ROUTE.format(id=row["id"]) if row["has_frame"] else None,
                row["spoken_detail"],
            ),
            "mode_reason": row["mode_reason"] or REASON_DEFAULT,
            "session_id": str(row["session_id"]) if row["session_id"] is not None else None,
            "parent_id": str(row["parent_id"]) if row["parent_id"] is not None else None,
            "speech": row["speech_state"] or "none",
            "speech_reason": row["speech_reason"],
            "answer_lang": row["answer_lang"],
            "screen": public_state(json.loads(row["screen"])),
            "about": about_of(json.loads(row["screen"])),
            "frame_url": FRAME_ROUTE.format(id=row["id"]) if row["has_frame"] else None,
            "created_at": float(row["created_at"]),
            "seconds": round(max(0.0, float(end) - float(row["created_at"])), 1),
            "cached": bool(row["cached"]),
        }

    def one(self, user: str, task_id: int):
        return self.db.one(
            "SELECT id,user,question,mode,mode_reason,session_id,parent_id,speech_state,speech_reason,answer_lang,status,screen,answer,error,cached,"
            "created_at,finished_at,spoken_detail,"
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
            if (
                fresh
                or row["status"] in (DONE, FAILED, CANCELLED)
                or remaining <= 0
                or await disconnected()
            ):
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


def _data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")


async def _nothing() -> None:
    return None


def screen_names(state: dict[str, Any]) -> tuple[str, str]:
    """The title (the film or series name, else the screen title) and the episode tag (`S01E03`) of a screen."""
    film = state.get("film") or {}
    name = str(film.get("name") or state.get("title") or "").strip()
    season, episode = film.get("season"), film.get("episode")
    tag = (
        f"S{season:02d}E{episode:02d}"
        if isinstance(season, int) and isinstance(episode, int)
        else ""
    )
    return name, tag


def _title_id(film_id: Any) -> str | None:
    """The IMDb id of a film source key (`imdb:tt0204993:S5E10`), when it is one."""
    try:
        return parse_source_key(str(film_id or ""))[0]
    except ValueError:
        return None


def cast_line(cast: list[str], limit: int) -> str:
    return ", ".join(cast[:limit])


def synopsis_of(episodes: list[dict[str, Any]], season: Any, episode: Any, limit: int) -> str:
    """The synopsis of the episode on screen (`S<season>E<episode>`), cut to `limit` characters."""
    for item in episodes:
        if item.get("season") == season and item.get("episode") == episode:
            return str(item.get("synopsis") or "")[:limit]
    return ""


def with_screen_names(query: str, name: str, tag: str, related: list[str] | None = None) -> str:
    """The query with the screen title and the current episode code, unless it already carries one of them or
    names another episode (UTB-1243 review: the code of the episode on screen must not join a query that names a
    related one)."""
    text = query
    if name and name.casefold() not in text.casefold():
        text = f"{name} {text}"
    if (
        tag
        and tag.casefold() not in text.casefold()
        and not _names_another_episode(text, name, related)
    ):
        text = f"{text} {tag}"
    return text


def _names_another_episode(text: str, name: str, related: list[str] | None) -> bool:
    """True when the query already names an episode that is not the one on screen: an SxxExx code, or the name of
    a related episode (its entry without the series name and its code)."""
    if SEASON_EPISODE_RE.search(text):
        return True
    low = text.casefold()
    for entry in related or []:
        rest = SEASON_EPISODE_RE.sub(" ", str(entry))
        if name:
            rest = re.sub(re.escape(name), " ", rest, flags=re.IGNORECASE)
        for word in WORD_RE.findall(rest.casefold()):
            if len(word) > 2 and re.search(rf"(?<!\w){re.escape(word)}(?!\w)", low):
                return True
    return False


def is_vague(question: str) -> bool:
    """True when the question leaves its subject open: a pronoun or 'why', or only a few words."""
    return bool(VAGUE_RE.search(question)) or len(WORD_RE.findall(question)) <= SHORT_QUESTION_WORDS


def _has_picture(state: dict[str, Any]) -> bool:
    return bool(
        state.get("video_id")
        or (state.get("film") or {}).get("stream_url")
        or (state.get("focused") or {}).get("video_id")
    )


def _context_step(state: dict[str, Any], raw: str | None = None) -> str:
    asked = f'Asked: "{raw[: SHORT_MAX_CHARS * 2]}". ' if raw else ""
    if not state:
        return asked + "No screen is in use; answering from the question alone"
    title = state.get("title") or (state.get("film") or {}).get("name") or state.get("screen")
    rows = state.get("rows") or []
    if rows:
        title = f"{title}, {len(rows)} rows"
    return f"{asked}On screen: {title}"


def chatter_answer(lang: str = "en") -> dict[str, Any]:
    """The acknowledgement of a remark that is not a question: one sentence, no document, no sources."""
    text = CHATTER_ANSWERS.get(lang, CHATTER_ANSWER)
    return {"spoken": text, "blocks": [{"type": "text", "markdown": text}]}


def language_name(lang: str) -> str:
    return LANGUAGE_NAMES.get(lang, lang)


def language_problems(answer: dict[str, Any], lang: str, languages: tuple[str, ...]) -> list[str]:
    """The fields of an answer not written in `lang`, as problems for the repair note (empty when all are)."""
    name = language_name(lang)
    problems: list[str] = []
    if other_language(answer.get("spoken") or "", lang, languages) is not None:
        problems.append(LANGUAGE_PROBLEM.format(field=LANGUAGE_FIELD_SPOKEN, language=name))
    if any(
        b["type"] == "text" and other_language(b["markdown"], lang, languages) is not None
        for b in answer["blocks"]
    ):
        problems.append(LANGUAGE_PROBLEM.format(field=LANGUAGE_FIELD_TEXT, language=name))
    document = answer.get(DOCUMENT_KEY) or {}
    if document and other_language(document.get("markdown") or "", lang, languages) is not None:
        problems.append(LANGUAGE_PROBLEM.format(field=LANGUAGE_FIELD_DOCUMENT, language=name))
    return problems


def conform_language(
    answer: dict[str, Any],
    lang: str,
    languages: tuple[str, ...],
    cfg: ResearchConfig,
    found: Found,
    question: str,
) -> dict[str, Any]:
    """The answer with only its parts in `lang`: foreign text blocks and sentences are dropped and the document is
    built again from what is left. Never a mixed answer; with nothing left, one line says so in `lang`."""
    blocks = [
        b
        for b in answer["blocks"]
        if not (b["type"] == "text" and other_language(b["markdown"], lang, languages) is not None)
    ]
    if not blocks:
        blocks = [
            {"type": "text", "markdown": LANGUAGE_FAILED.format(language=language_name(lang))}
        ]
    spoken, _dropped = drop_other_sentences(
        answer.get("spoken") or "", lang, languages, cfg.spoken_max_chars
    )
    if not spoken:
        spoken = speakable(
            next((b["markdown"] for b in blocks if b["type"] == "text"), ""), cfg.spoken_max_chars
        )
    out: dict[str, Any] = {"spoken": spoken, "blocks": blocks}
    out[DOCUMENT_KEY] = document_from_blocks(out, found, question)
    if answer.get(FALLBACK_KEY):
        out[FALLBACK_KEY] = True
    if answer.get(TASTE_KEY):
        out[TASTE_KEY] = True
    if answer.get(QUALITY_KEY):
        out[QUALITY_KEY] = answer[QUALITY_KEY]
    return out


def _write_prompt(
    question: str,
    context: str,
    description: str | None,
    found: Found,
    quick: bool = False,
    *,
    stable: str = "",
    titles: list[str] | None = None,
) -> str:
    parts = [stable] if stable else []
    parts.append(f"Question: {question}")
    if context:
        parts.append(f"Context:\n{context}")
    if description:
        parts.append(f"What the picture shows:\n{description}")
    if found.sources:
        lines = []
        for number, source in enumerate(found.sources, start=1):
            lines.append(f"[{number}] {source.title} - {source.url}\n{source.snippet}")
            if source.text:
                lines.append("Page text: " + source.text)
        parts.append("Sources (numbered; copy urls exactly):\n" + "\n".join(lines))
    elif titles:
        parts.append(NO_WEB_SOURCES)
        parts.append("Titles on screen: " + "; ".join(titles))
    elif quick:
        parts.append("Sources: none were found; answer from the context only and say so.")
    else:
        parts.append(
            "Sources: none were found; give the most likely answer from the context and the question, and say"
            " what is uncertain. Never ask the viewer to name the film or the episode."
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
