"""The voice command grammar (UTB-1104 A1, step A1b of card UTB-2803): a spoken command becomes an action, everything else stays a question.

The owner says the wake word and a short command ("play next episode", "search films for Dune",
"go back"); anything that is not on the closed list of verbs stays a question and reaches the model
as today. `parse_command` turns one transcript into a `Command` or `None` with rules only: no
model, no network, no database.

Every word lives in `voice_phrases/<language>.toml` (English, Turkish and Dutch here) and every rule
below reads nothing else, so a language is words and no code. A language whose verb stands last
(`verb_last`, Turkish) is read from the end of the sentence; a family whose words may stand in any
order (the seek direction and its count) is read as a set. The action names are the tool names of
the live server where they exist (`realtime/internal/intent/tools.go`); `ai/CONTRACT.md` ("Voice
command grammar") lists them. No route calls this yet, and the phone does not use the Go live server
(Fable review of the plan, 0).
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

# The scopes a search row can narrow a query to; the phrase files name the rows, the code the scopes.
SCOPES = ("youtube", "films", "all")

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
    """The words of one language, read once and cached."""

    wake: tuple[tuple[str, ...], ...]
    fillers: tuple[tuple[str, ...], ...]
    question_words: frozenset[str]
    question_anywhere: frozenset[str]
    exact: dict[str, str]
    numbers: dict[str, int]
    units: dict[str, int]
    verb_last: bool
    # Every word that leads a seek with its direction, the longest entry first; a sign of 0 is a gap word.
    seek: tuple[tuple[tuple[str, ...], int], ...]
    search_verbs: tuple[tuple[str, ...], ...]
    search_rows: dict[str, str]
    search_on: frozenset[str]
    # The prepositions that carry a query to its row, and the words that alone are no query at all.
    search_link: frozenset[str]
    search_empty: frozenset[str]
    open_verbs: tuple[tuple[str, ...], ...]
    # The article or preposition, and the kind word, that may stand between the verb and the title.
    open_lead: frozenset[str]
    open_kinds: frozenset[str]


def normalise(text: str, language: str = "en") -> str:
    """The form a phrase is matched on: casefolded, every other punctuation mark a space, spaces collapsed.

    Turkish has two i's: "İ" casefolds to "i" plus a combining dot above and "I" to "i", so for `tr`
    both are put in place first ("İstanbul" and "İLERİ" keep one word each). English and Dutch keep
    the plain casefold.
    """
    if language == "tr":
        text = text.replace("İ", "i").replace("I", "ı")
    return " ".join(PUNCT_RE.sub(" ", text.casefold()).split())


def _entries(words: object, what: str, language: str = "en") -> tuple[tuple[str, ...], ...]:
    """One language list as normalised word tuples, the longest first, empty entries dropped."""
    if isinstance(words, str) or not isinstance(words, (list, tuple)):
        raise ValueError(f"{what} must be a list of words")
    entries = {tuple(normalise(str(w), language).split()) for w in words}
    return tuple(sorted((e for e in entries if e), key=lambda e: (-len(e), e)))


def _section(data: dict, name: str) -> dict:
    table = data.get(name)
    if table is None:
        return {}
    if not isinstance(table, dict):
        raise ValueError(f"[{name}] must be a table")
    return table


def _words(data: dict, section: str, key: str) -> tuple[str, ...]:
    """One list of the `[section]` table, empty when the language does not need it."""
    return tuple(str(w) for w in (_section(data, section).get(key) or ()))


def _set(data: dict, section: str, key: str, language: str = "en") -> frozenset[str]:
    return frozenset(
        w for w in (normalise(str(x), language) for x in _words(data, section, key)) if w
    )


def _rows(data: dict, language: str = "en") -> dict[str, str]:
    """The search rows of a language and the scope each one names."""
    values = _section(data, "search").get("rows") or {}
    if not isinstance(values, dict):
        raise ValueError("[search] rows must be a table of row = scope")
    rows = {normalise(str(row), language): str(scope) for row, scope in values.items()}
    for row, scope in rows.items():
        if scope not in SCOPES:
            raise ValueError(f"the search row {row!r} names no scope of {SCOPES}")
    return rows


def _required(data: dict, section: str, key: str) -> object:
    if key not in _section(data, section):
        raise ValueError(f"the phrase file has no [{section}] {key}")
    return _section(data, section)[key]


@cache
def load_phrases(language: str) -> Phrases:
    """The phrase set of `language`, read from its TOML file once and cached. `ValueError` without a file."""
    if not isinstance(language, str) or not LANG_RE.fullmatch(language):
        raise ValueError(f"unknown voice phrase language: {language!r}")
    path = PHRASES_DIR / f"{language}.toml"
    if not path.is_file():
        raise ValueError(f"no voice phrase file for language {language!r}")
    data = tomllib.loads(path.read_text(encoding="utf-8"))

    question_words = frozenset(normalise(w, language) for w in data.get("question_words", []))
    exact: dict[str, str] = {}
    if not _section(data, "phrases"):
        raise ValueError("the phrase file has no [phrases]")
    for action, lines in (_section(data, "phrases")).items():
        if action not in ACTIONS:
            raise ValueError(f"unknown action in the phrase file: {action!r}")
        for line in lines:
            key = normalise(line, language)
            if not key:
                continue
            if key.split()[0] in question_words and action != "whats_playing":
                raise ValueError(f"a question-word phrase belongs to whats_playing only: {line!r}")
            exact[key] = action

    seek: list[tuple[tuple[str, ...], int]] = []
    for key, sign in (("forward", 1), ("backward", -1), ("gap", 0)):
        seek.extend(
            (entry, sign)
            for entry in _entries(_words(data, "seek", key), f"[seek] {key}", language)
        )
    seek.sort(key=lambda item: (-len(item[0]), item[0]))

    return Phrases(
        wake=tuple(
            tuple(normalise(w, language).split())
            for w in sorted(data.get("wake", []), key=len, reverse=True)
        ),
        fillers=tuple(
            tuple(normalise(f, language).split())
            for f in sorted(data.get("fillers", []), key=len, reverse=True)
        ),
        question_words=question_words,
        question_anywhere=_set(data, "question", "anywhere", language),
        exact=exact,
        numbers={normalise(k, language): int(v) for k, v in (_section(data, "numbers")).items()},
        units={normalise(k, language): int(v) for k, v in (_section(data, "units")).items()},
        verb_last=bool(data.get("verb_last", False)),
        seek=tuple(seek),
        search_verbs=_entries(_required(data, "search", "verbs"), "[search] verbs", language),
        search_rows=_rows(data, language),
        search_on=_set(data, "search", "on", language),
        search_link=_set(data, "search", "link", language),
        search_empty=_set(data, "search", "empty", language),
        open_verbs=_entries(_required(data, "open_title", "verbs"), "[open_title] verbs", language),
        open_lead=_set(data, "open_title", "lead", language),
        open_kinds=_set(data, "open_title", "kinds", language),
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


def _take(
    entries: tuple[tuple[str, ...], ...], words: list[str], i: int
) -> tuple[int, tuple[str, ...]] | None:
    """The longest entry at `words[i:]` as `(length, entry)`, or `None`."""
    for entry in entries:
        n = len(entry)
        if n and tuple(words[i : i + n]) == entry:
            return n, entry
    return None


def _take_sign(
    seek: tuple[tuple[tuple[str, ...], int], ...], words: list[str], i: int
) -> tuple[int, int] | None:
    """The longest seek entry at `words[i:]` as `(length, direction)`, or `None`."""
    for entry, sign in seek:
        n = len(entry)
        if n and tuple(words[i : i + n]) == entry:
            return n, sign
    return None


def _links(words: list[str], i: int, links: frozenset[str]) -> int:
    """The index after the run of link words ("for", "naar", "için") that starts at `words[i:]`."""
    while i < len(words) and words[i] in links:
        i += 1
    return i


def _tail(entries: tuple[tuple[str, ...], ...], words: list[str]) -> list[str] | None:
    """The words before the entry the body ends with, or `None` when it ends with none of them."""
    for entry in entries:
        n = len(entry)
        if n <= len(words) and tuple(words[-n:]) == entry:
            return words[:-n]
    return None


def _seek_s(words: list[str], phrases: Phrases) -> int:
    """The signed seconds a body asks for, 0 when it is no seek: one count and its unit, and direction words only."""
    for i in range(len(words) - 1):
        count = _count(words[i], phrases.numbers)
        unit = phrases.units.get(words[i + 1]) if count is not None else None
        if unit is None:
            continue
        sign = 0
        j = 0
        while j < len(words):
            if j in (i, i + 1):
                j += 1
                continue
            found = _take_sign(phrases.seek, words, j)
            if found is None:
                sign = 0
                break
            n, entry_sign = found
            if entry_sign and sign and entry_sign != sign:
                sign = 0
                break
            sign = entry_sign or sign
            j += n
        if sign:
            by_s = sign * count * unit
            return max(-MAX_SEEK_S, min(MAX_SEEK_S, by_s))
    return 0


def _search(words: list[str], phrases: Phrases) -> tuple[str, str] | None:
    """The `(query, scope)` of a search body, or `None` when it is no search."""
    row: str | None = None
    if phrases.verb_last:
        rest = _tail(phrases.search_verbs, words)
        if rest is None:
            return None
        while rest and rest[-1] in phrases.search_link:
            rest = rest[:-1]
        if rest and rest[0] in phrases.search_rows:
            row = phrases.search_rows[rest[0]]
            rest = rest[_links(rest, 1, phrases.search_link) :]
    else:
        found = _take(phrases.search_verbs, words, 0)
        if found is None:
            return None
        i = _links(words, found[0], phrases.search_link)
        if i < len(words) and words[i] in phrases.search_rows:
            row = phrases.search_rows[words[i]]
            i = _links(words, i + 1, phrases.search_link)
        rest = words[i:]
        if len(rest) >= 2 and rest[-2] in phrases.search_on and rest[-1] in phrases.search_rows:
            row = phrases.search_rows[rest[-1]]
            rest = rest[:-2]
    query = " ".join(rest)
    if not query or query in phrases.search_empty:
        return None
    return query, row or "all"


def _title(words: list[str], phrases: Phrases) -> str | None:
    """The title an open body names, or `None` when it is no open."""
    if phrases.verb_last:
        rest = _tail(phrases.open_verbs, words)
        if rest is None:
            return None
    else:
        found = _take(phrases.open_verbs, words, 0)
        if found is None:
            return None
        rest = words[found[0] :]
        if rest and rest[0] in phrases.open_lead:
            rest = rest[1:]
        if rest and rest[0] in phrases.open_kinds:
            rest = rest[1:]
    return " ".join(rest) if rest else None


def parse_command(text: str, language: str = "en") -> Command | None:
    """The command a spoken text asks for, or `None` when it is a question, a chat line or not ours.

    Rules only, in this order: an address or a text over `MAX_ARG_CHARS` is refused; the wake word and
    the politeness come off; a text that starts with a question word, or that holds a question
    particle anywhere in it, is a question; then the exact phrases, the seek family, the search
    family and the open-title family. `ValueError` for a language without a phrase file.
    """
    phrases = load_phrases(language)
    if not text or ADDRESS_RE.search(text):
        return None
    body = normalise(text, language)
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
    if any(word in phrases.question_anywhere for word in words):
        return None

    by_s = _seek_s(words, phrases)
    if by_s:
        return Command(action="seek", args={"by_s": by_s}, confirm=False)

    found = _search(words, phrases)
    if found is not None:
        query, scope = found
        return Command(action="search", args={"query": query, "scope": scope}, confirm=False)

    title = _title(words, phrases)
    if title is not None and len(words) <= MAX_TITLE_WORDS:
        title_words = title.split()
        # A title is a name, not a sentence: one with a question word in it is a question about the show.
        if title_words and not any(w in phrases.question_words for w in title_words):
            if not any(w in phrases.question_anywhere for w in title_words):
                named = phrases.exact.get(title)
                if named is not None:
                    return Command(action=named, args={}, confirm=False)
                return Command(action="open_title", args={"title": title}, confirm=True)
    return None
