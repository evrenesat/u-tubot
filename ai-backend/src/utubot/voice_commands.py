"""The voice command grammar (UTB-1104 A1, card UTB-2400): a spoken command becomes an action, everything else stays a question.

The owner says the wake word and a short command ("play next episode", "search films for Dune",
"go back"); anything that is not on the closed list of verbs stays a question and reaches the model
as today. `parse_command` turns one transcript into a `Command` or `None` with rules only: no
model, no network, no database. The words live in `voice_phrases/<language>.toml` (English here,
Turkish and Dutch are UTB-1104-2), the rules live here.

The action names are the tool names of the live server where they exist
(`realtime/internal/intent/tools.go`). `ai/CONTRACT.md` ("Voice command grammar") lists them; no
route calls this yet, and the phone does not use the Go live server (Fable review of the plan, 0).
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

PHRASES_DIR = Path(__file__).parent / "voice_phrases"

MAX_ARG_CHARS = 200
MAX_SEEK_S = 86400
MAX_TITLE_WORDS = 8

ACTIONS = (
    "play",
    "pause",
    "resume",
    "seek",
    "restart",
    "stop",
    "next_episode",
    "previous_episode",
    "next_part",
    "previous_part",
    "search",
    "open_title",
    "back",
    "home",
    "subtitles",
    "whats_playing",
)

# The rows a search can be narrowed to, and the ones that only name a row after the term.
SEARCH_ROWS = ("youtube", "film", "films", "movie", "movies", "series", "everything")
SEARCH_ON_ROWS = ("youtube", "film", "films", "movie", "movies", "series")
# A query of one of these words alone is no query at all ("search for", with nothing behind it).
SEARCH_LINK_WORDS = frozenset({"for", "on", "the", "a", "an"})
SCOPE_OF_ROW = {
    "youtube": "youtube",
    "film": "films",
    "films": "films",
    "movie": "films",
    "movies": "films",
    "series": "films",
    "everything": "all",
}

# The verbs that lead a seek, per direction; the longest is tried first.
SEEK_FORWARD_VERBS = ("skip", "jump", "go", "fast forward", "forward")
SEEK_BACKWARD_VERBS = ("rewind", "go back", "skip back", "jump back", "back")

LANG_RE = re.compile(r"[a-z]{2,8}(?:-[a-z0-9]{2,8})*")
ADDRESS_RE = re.compile(r"://|www\.|\d+\.\d+")
PUNCT_RE = re.compile(r"[^'\w]+")


@dataclass(frozen=True)
class Command:
    """One spoken command: what to do, with what, and whether the screen must confirm first."""

    action: str
    args: dict[str, object]
    confirm: bool


@dataclass(frozen=True)
class Phrases:
    """The words and the built patterns of one language."""

    wake: tuple[tuple[str, ...], ...]
    fillers: tuple[tuple[str, ...], ...]
    question_words: frozenset[str]
    exact: dict[str, str]
    numbers: dict[str, int]
    units: dict[str, int]
    seek_forward: re.Pattern[str]
    seek_backward: re.Pattern[str]
    search_row: re.Pattern[str]
    search_on: re.Pattern[str]
    search_plain: re.Pattern[str]
    open_title: re.Pattern[str]


def normalise(text: str) -> str:
    """The form a phrase is matched on: casefolded, every other punctuation mark a space, spaces collapsed."""
    return " ".join(PUNCT_RE.sub(" ", text.casefold()).split())


def _alternation(words: tuple[str, ...] | dict[str, object]) -> str:
    """One regex group of words, the longest first so that a short word never shadows a long one."""
    names = words if isinstance(words, dict) else dict.fromkeys(words)
    return "|".join(re.escape(str(w)) for w in sorted(names, key=len, reverse=True))


@cache
def load_phrases(language: str) -> Phrases:
    """The phrase set of `language`, read from its TOML file once and cached. `ValueError` without a file."""
    if not isinstance(language, str) or not LANG_RE.fullmatch(language):
        raise ValueError(f"unknown voice phrase language: {language!r}")
    path = PHRASES_DIR / f"{language}.toml"
    if not path.is_file():
        raise ValueError(f"no voice phrase file for language {language!r}")
    data = tomllib.loads(path.read_text(encoding="utf-8"))

    question_words = frozenset(normalise(w) for w in data.get("question_words", []))
    exact: dict[str, str] = {}
    for action, lines in (data.get("phrases") or {}).items():
        if action not in ACTIONS:
            raise ValueError(f"unknown action in the phrase file: {action!r}")
        for line in lines:
            key = normalise(line)
            if not key:
                continue
            if key.split()[0] in question_words and action != "whats_playing":
                raise ValueError(f"a question-word phrase belongs to whats_playing only: {line!r}")
            exact[key] = action

    numbers = {normalise(k): int(v) for k, v in (data.get("numbers") or {}).items()}
    units = {normalise(k): int(v) for k, v in (data.get("units") or {}).items()}
    count = r"(?P<count>\d+|" + _alternation(numbers) + r")"
    unit = r"(?P<unit>" + _alternation(units) + r")"

    return Phrases(
        wake=tuple(
            tuple(normalise(w).split()) for w in sorted(data.get("wake", []), key=len, reverse=True)
        ),
        fillers=tuple(
            tuple(normalise(f).split())
            for f in sorted(data.get("fillers", []), key=len, reverse=True)
        ),
        question_words=question_words,
        exact=exact,
        numbers=numbers,
        units=units,
        seek_forward=re.compile(
            r"(?:"
            + _alternation(SEEK_FORWARD_VERBS)
            + r")\s+(?:(?:forward|ahead)\s+)?"
            + count
            + r"\s+"
            + unit
        ),
        seek_backward=re.compile(
            r"(?:" + _alternation(SEEK_BACKWARD_VERBS) + r")\s+" + count + r"\s+" + unit
        ),
        search_row=re.compile(
            r"search\s+(?P<row>" + _alternation(SEARCH_ROWS) + r")\s+for\s+(?P<query>.+)"
        ),
        search_on=re.compile(
            r"search\s+(?:for\s+)?(?P<query>.+?)\s+on\s+(?P<row>"
            + _alternation(SEARCH_ON_ROWS)
            + r")"
        ),
        search_plain=re.compile(r"search\s+(?:for\s+)?(?P<query>.+)"),
        open_title=re.compile(
            r"(?:open|play)(?:\s+the)?(?:\s+(?:series|movie|film))?\s+(?P<title>.+)"
        ),
    )


def _strip_polite(words: list[str], phrases: Phrases) -> list[str]:
    """The words without a leading wake word and the filler runs around them ("please pause" is "pause")."""
    for wake in phrases.wake:
        if len(words) >= len(wake) and tuple(words[: len(wake)]) == wake:
            words = words[len(wake) :]
            break
    stripped = True
    while stripped and words:
        stripped = False
        for filler in phrases.fillers:
            n = len(filler)
            if n <= len(words) and tuple(words[:n]) == filler:
                words, stripped = words[n:], True
                break
            if n <= len(words) and tuple(words[-n:]) == filler:
                words, stripped = words[:-n], True
                break
    return words


def _count(word: str, numbers: dict[str, int]) -> int | None:
    """A seek count: digits, or a word of the number map."""
    if word.isdigit():
        return int(word)
    return numbers.get(word)


def parse_command(text: str, language: str = "en") -> Command | None:
    """The command a spoken text asks for, or `None` when it is a question, a chat line or not ours.

    Rules only, in this order: an address or a text over `MAX_ARG_CHARS` is refused; the wake word and
    the politeness come off; a text that starts with a question word is a question; then the exact
    phrases, the seek family, the search family and the open-title family. `ValueError` for a
    language without a phrase file.
    """
    phrases = load_phrases(language)
    if not text or ADDRESS_RE.search(text):
        return None
    body = normalise(text)
    if len(body) > MAX_ARG_CHARS:
        return None
    words = _strip_polite(body.split(), phrases)
    if not words:
        return None
    body = " ".join(words)

    exact = phrases.exact.get(body)
    if exact is not None:
        return Command(action=exact, args={}, confirm=False)
    if words[0] in phrases.question_words:
        return None

    for pattern, sign in ((phrases.seek_forward, 1), (phrases.seek_backward, -1)):
        found = pattern.fullmatch(body)
        if found is None:
            continue
        count = _count(found.group("count"), phrases.numbers)
        if count is None:
            continue
        by_s = sign * count * phrases.units[found.group("unit")]
        return Command(
            action="seek", args={"by_s": max(-MAX_SEEK_S, min(MAX_SEEK_S, by_s))}, confirm=False
        )

    for pattern in (phrases.search_row, phrases.search_on, phrases.search_plain):
        found = pattern.fullmatch(body)
        if found is None:
            continue
        query = found.group("query").strip()
        if not query or query in SEARCH_LINK_WORDS:
            continue
        row = found.groupdict().get("row")
        scope = SCOPE_OF_ROW.get(row or "everything", "all")
        return Command(action="search", args={"query": query, "scope": scope}, confirm=False)

    found = phrases.open_title.fullmatch(body)
    if found is not None and len(words) <= MAX_TITLE_WORDS:
        title = found.group("title").strip()
        title_words = title.split()
        # A title is a name, not a sentence: one with a question word in it is a question about the show.
        if title_words and not any(w in phrases.question_words for w in title_words):
            named = phrases.exact.get(title)
            if named is not None:
                return Command(action=named, args={}, confirm=False)
            return Command(action="open_title", args={"title": title}, confirm=True)
    return None
