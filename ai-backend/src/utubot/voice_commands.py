"""The voice command grammar (UTB-1104 A1, card UTB-2400; the languages UTB-1104-2).

A spoken command becomes an action, everything else stays a question.
The owner says the wake word and a short command ("play next episode", "search films for Dune",
"go back"); anything that is not on the closed list of verbs stays a question and reaches the model
as today. `parse_command` turns one transcript into a `Command` or `None` with rules only: no
model, no network, no database. The words live in `voice_phrases/<language>.toml` (English,
Turkish and Dutch, UTB-1104-2), the rules live here.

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

# The words of the seek, search and open-title families live in the phrase file of each language
# (`[seek]`, `[search]`, `[open_title]`); the rules that build them from those words live here.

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
    search: tuple[re.Pattern[str], ...]
    search_rows: dict[str, str]
    link_words: frozenset[str]
    open_title: re.Pattern[str]


def normalise(text: str, language: str = "en") -> str:
    """The form a phrase is matched on: casefolded, every other punctuation mark a space, spaces collapsed.

    Turkish has two i's: "İ" casefolds to "i" plus a combining dot and "I" to "i", so for `tr` both
    are put in place first ("İleri" and "İLERİ" both become "ileri").
    """
    if language == "tr":
        text = text.replace("İ", "i").replace("I", "ı")
    return " ".join(PUNCT_RE.sub(" ", text.casefold()).split())


def _alternation(words: tuple[str, ...] | dict[str, object]) -> str:
    """One regex group of words, the longest first so that a short word never shadows a long one."""
    names = words if isinstance(words, dict) else dict.fromkeys(words)
    return "|".join(re.escape(str(w)) for w in sorted(names, key=len, reverse=True))


def _group(words: tuple[str, ...] | list[str]) -> str:
    """`(?:\\s+(?:W1|W2))?` when the list has words, nothing when it is empty."""
    return r"(?:\s+(?:" + _alternation(tuple(words)) + r"))?" if words else ""


def _seek_pattern(
    verbs: tuple[str, ...], ahead: tuple[str, ...], count: str, unit: str
) -> re.Pattern[str]:
    """A seek of one direction. The verbs lead ("skip 30 seconds", "go forward 2 minutes") or the
    count leads and a verb closes it ("10 saniye ileri", "30 seconden terug"); a bare "30 seconds"
    with neither is no seek, which the guard enforces."""
    v = r"(?:" + _alternation(verbs) + r")"
    guard = r"(?=(?:" + v + r"\b)|.*\b(?:" + v + r")$)"
    body = r"(?:" + v + _group(ahead) + r"\s+)?" + count + r"\s+" + unit + r"(?:\s+" + v + r")?"
    return re.compile(guard + body)


@cache
def load_phrases(language: str) -> Phrases:
    """The phrase set of `language`, read from its TOML file once and cached. `ValueError` without a file."""
    if not isinstance(language, str) or not LANG_RE.fullmatch(language):
        raise ValueError(f"unknown voice phrase language: {language!r}")
    path = PHRASES_DIR / f"{language}.toml"
    if not path.is_file():
        raise ValueError(f"no voice phrase file for language {language!r}")
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    for table in ("seek", "search", "open_title"):
        if not isinstance(data.get(table), dict):
            raise ValueError(f"the phrase file of {language!r} has no [{table}] table")

    def norm(word: str) -> str:
        return normalise(word, language)

    question_words = frozenset(norm(w) for w in data.get("question_words", []))
    exact: dict[str, str] = {}
    for action, lines in (data.get("phrases") or {}).items():
        if action not in ACTIONS:
            raise ValueError(f"unknown action in the phrase file: {action!r}")
        for line in lines:
            key = norm(line)
            if not key:
                continue
            if key.split()[0] in question_words and action != "whats_playing":
                raise ValueError(f"a question-word phrase belongs to whats_playing only: {line!r}")
            exact[key] = action

    numbers = {norm(k): int(v) for k, v in (data.get("numbers") or {}).items()}
    units = {norm(k): int(v) for k, v in (data.get("units") or {}).items()}
    count = r"(?P<count>\d+|" + _alternation(numbers) + r")"
    unit = r"(?P<unit>" + _alternation(units) + r")"

    seek = data["seek"]
    search = data["search"]
    open_title = data["open_title"]
    search_rows = {norm(k): str(v) for k, v in (search.get("rows") or {}).items()}
    on_rows = tuple(w for w, scope in search_rows.items() if scope != "all")
    verbs = tuple(norm(v) for v in search.get("verbs", []))
    for_words = _group(tuple(norm(w) for w in search.get("for_words", [])))
    on_words_raw = tuple(norm(w) for w in search.get("on_words", []))
    on_words = r"(?:" + _alternation(on_words_raw) + r")?" if on_words_raw else ""
    search_patterns: list[re.Pattern[str]] = []
    if verbs:
        verb = r"(?:" + _alternation(verbs) + r")"
        if search_rows:
            search_patterns.append(
                re.compile(
                    verb
                    + r"\s+(?P<row>"
                    + _alternation(search_rows)
                    + r")"
                    + for_words
                    + r"\s+(?P<query>.+)"
                )
            )
        if on_words and on_rows:
            search_patterns.append(
                re.compile(
                    verb
                    + for_words
                    + r"\s+(?P<query>.+?)\s+"
                    + on_words
                    + r"\s+(?P<row>"
                    + _alternation(on_rows)
                    + r")"
                )
            )
        search_patterns.append(re.compile(verb + for_words + r"\s+(?P<query>.+)"))

    return Phrases(
        wake=tuple(
            tuple(norm(w).split()) for w in sorted(data.get("wake", []), key=len, reverse=True)
        ),
        fillers=tuple(
            tuple(norm(f).split()) for f in sorted(data.get("fillers", []), key=len, reverse=True)
        ),
        question_words=question_words,
        exact=exact,
        numbers=numbers,
        units=units,
        seek_forward=_seek_pattern(
            tuple(norm(v) for v in seek.get("forward", [])),
            tuple(norm(v) for v in seek.get("ahead", [])),
            count,
            unit,
        ),
        seek_backward=_seek_pattern(
            tuple(norm(v) for v in seek.get("backward", [])), (), count, unit
        ),
        search=tuple(search_patterns),
        search_rows=search_rows,
        link_words=frozenset(norm(w) for w in search.get("link_words", [])),
        open_title=re.compile(
            r"(?:"
            + _alternation(tuple(norm(v) for v in open_title.get("verbs", [])))
            + r")"
            + _group(tuple(norm(v) for v in open_title.get("the_words", [])))
            + _group(tuple(norm(v) for v in open_title.get("kinds", [])))
            + r"\s+(?P<title>.+)"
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

    for pattern in phrases.search:
        found = pattern.fullmatch(body)
        if found is None:
            continue
        query = found.group("query").strip()
        if not query or query in phrases.link_words:
            continue
        row = found.groupdict().get("row")
        scope = phrases.search_rows.get(row or "", "all")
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
