"""Voice command grammar and parser for checkpoint A1 (UTB-1105).

Parses a text transcript into {action, args} or None (when it's a question).
Deterministic matching first: normalised text, verb-first, wake-word residue stripped,
filler words removed. No model call in this checkpoint.

Action names reuse the tool names from realtime/internal/intent/tools.go plus:
search, open_title, back, home, next_episode, previous_episode, next_video,
previous_video, subtitles, whats_playing, play, pause, resume, seek, restart,
stop, volume.

Returns a confidence (0.0-1.0) and whether confirmation is needed (open_title unless exact).
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path


@dataclass(frozen=True)
class CommandResult:
    action: str | None
    args: dict[str, object] | None
    confidence: float
    needs_confirmation: bool
    question: bool


@dataclass(frozen=True)
class PhraseSet:
    language: str
    wake: list[str]
    fillers: list[str]
    question_words: list[str]
    exact_phrases: dict[str, tuple[str, dict[str, object]]]
    seek_numbers: dict[str, int]
    seek_units: dict[str, str]
    seek_directions: dict[str, str]


PHRASES_DIR = Path(__file__).parent / "voice_phrases"
SUPPORTED_LANGUAGES = ("en", "tr", "nl")


@cache
def load_phrase_set(language: str) -> PhraseSet:
    """Load and cache a phrase set from TOML file."""
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError(f"Unsupported language: {language}")

    path = PHRASES_DIR / f"{language}.toml"
    with path.open("rb") as f:
        data = tomllib.load(f)

    wake = data.get("wake", [])
    fillers = data.get("fillers", [])
    question_words = data.get("question_words", [])

    exact_phrases: dict[str, tuple[str, dict[str, object]]] = {}

    for section in [
        "seek_examples",
        "search_examples",
        "open_title_examples",
        "subtitles_examples",
        "volume_examples",
    ]:
        if section in data:
            for phrase_text, result in data[section].items():
                if isinstance(result, dict):
                    action = result.get("action")
                    args = result.get("args", {})
                    if action:
                        exact_phrases[phrase_text.lower().strip()] = (
                            action,
                            args,
                        )

    for action in [
        "play",
        "pause",
        "resume",
        "stop",
        "restart",
        "back",
        "home",
        "next_episode",
        "previous_episode",
        "next_video",
        "previous_video",
        "whats_playing",
    ]:
        if action in data and "phrases" in data[action]:
            for phrase in data[action]["phrases"]:
                exact_phrases[phrase.lower().strip()] = (action, {})

    seek_data = data.get("seek", {})
    seek_numbers = seek_data.get("numbers", {})
    seek_units = seek_data.get("units", {})
    seek_directions = seek_data.get("directions", {})

    return PhraseSet(
        language=language,
        wake=[w.lower() for w in wake],
        fillers=[f.lower() for f in fillers],
        question_words=[q.lower() for q in question_words],
        exact_phrases=exact_phrases,
        seek_numbers=seek_numbers,
        seek_units=seek_units,
        seek_directions=seek_directions,
    )


def normalize_text(text: str, phrase_set: PhraseSet) -> str:
    """Normalize text: lowercase, remove punctuation, collapse whitespace."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text


def strip_wake_words(text: str, phrase_set: PhraseSet) -> str:
    """Remove wake word prefix if present."""
    words = text.split()
    for wake in phrase_set.wake:
        wake_words = wake.split()
        if len(words) >= len(wake_words):
            if " ".join(words[: len(wake_words)]) == wake:
                return " ".join(words[len(wake_words) :])
    return text


def strip_fillers(text: str, phrase_set: PhraseSet) -> str:
    """Remove filler words from the beginning and end of text."""
    words = text.split()
    while words and words[0] in phrase_set.fillers:
        words = words[1:]
    while words and words[-1] in phrase_set.fillers:
        words = words[:-1]
    return " ".join(words)


def is_question(text: str, phrase_set: PhraseSet) -> bool:
    """Check if text starts with a question word."""
    words = text.split()
    if not words:
        return False
    first_word = words[0]
    return first_word in phrase_set.question_words


def parse_seek_number(number_str: str, phrase_set: PhraseSet) -> int | None:
    """Parse a number from words or digits."""
    if number_str.isdigit():
        return int(number_str)
    return phrase_set.seek_numbers.get(number_str.lower())


def parse_seek(text: str, phrase_set: PhraseSet) -> tuple[int | None, str | None]:
    """Parse seek command: extract seconds and direction."""
    words = text.split()
    seconds: int | None = None
    direction: str | None = None

    for i, word in enumerate(words):
        if word in phrase_set.seek_units:
            num_str = words[i - 1] if i > 0 else None
            if num_str:
                seconds = parse_seek_number(num_str, phrase_set)
                if seconds is not None:
                    unit = phrase_set.seek_units[word]
                    if unit == "minute":
                        seconds *= 60
                    elif unit == "hour":
                        seconds *= 3600
        elif word in phrase_set.seek_directions:
            direction = phrase_set.seek_directions[word]

    return seconds, direction


def parse_command(text: str, language: str = "en") -> CommandResult:
    """Parse a voice command text into action and args.

    Returns CommandResult with:
    - action: the action name (or None if question)
    - args: dictionary of arguments (or None if question)
    - confidence: 0.0 to 1.0
    - needs_confirmation: True for open_title unless exact match
    - question: True if this is a question, not a command
    """
    phrase_set = load_phrase_set(language)

    normalized = normalize_text(text, phrase_set)
    stripped = strip_wake_words(normalized, phrase_set)
    stripped = strip_fillers(stripped, phrase_set)

    if not stripped:
        return CommandResult(
            action=None, args=None, confidence=0.0, needs_confirmation=False, question=True
        )

    if stripped in phrase_set.exact_phrases:
        action, args = phrase_set.exact_phrases[stripped]
        needs_confirm = action == "open_title"
        return CommandResult(
            action=action,
            args=args,
            confidence=1.0,
            needs_confirmation=needs_confirm,
            question=False,
        )

    if is_question(stripped, phrase_set):
        return CommandResult(
            action=None, args=None, confidence=0.0, needs_confirmation=False, question=True
        )

    if stripped.startswith(("seek ", "skip ", "go to ", "jump to ", "move to ")):
        seconds, direction = parse_seek(stripped, phrase_set)
        if seconds is not None:
            if direction is None:
                direction = "forward"
            return CommandResult(
                action="seek",
                args={"seconds": seconds, "direction": direction},
                confidence=0.9,
                needs_confirmation=False,
                question=False,
            )

    if stripped.startswith(("search", "look up", "look for", "find")):
        parts = stripped.split(None, 1)
        if len(parts) > 1:
            query = parts[1]
            scope = "all"

            if "youtube" in query or "on youtube" in query:
                scope = "youtube"
                query = query.replace("on youtube", "").replace("youtube", "").strip()
            elif "film" in query or "movies" in query:
                scope = "films"
                query = query.replace("film", "").replace("films", "").strip()
            elif "series" in query or "tv show" in query:
                scope = "series"
                query = query.replace("series", "").replace("tv show", "").strip()

            query = re.sub(r"^(for|to)\s+", "", query).strip()

            if query:
                return CommandResult(
                    action="search",
                    args={"query": query, "scope": scope},
                    confidence=0.85,
                    needs_confirmation=False,
                    question=False,
                )

    if stripped.startswith(("open", "watch", "show me", "play title", "start title")):
        parts = stripped.split(None, 1)
        if len(parts) > 1:
            name = parts[1]
            return CommandResult(
                action="open_title",
                args={"name": name},
                confidence=0.8,
                needs_confirmation=True,
                question=False,
            )

    if "subtitle" in stripped or "caption" in stripped:
        if "on" in stripped or "aan" in stripped or "aç" in stripped or "aç" in stripped:
            state = "on"
        elif "off" in stripped or "uit" in stripped or "kapat" in stripped:
            state = "off"
        else:
            state = "toggle"

        return CommandResult(
            action="subtitles",
            args={"state": state},
            confidence=0.85,
            needs_confirmation=False,
            question=False,
        )

    if "volume" in stripped:
        if "up" in stripped or "omhoog" in stripped or "artır" in stripped or "yükcelt" in stripped:
            state = "up"
        elif "down" in stripped or "omlaag" in stripped or "azalt" in stripped or "kıs" in stripped:
            state = "down"
        elif "mute" in stripped or "dempen" in stripped or "sessize" in stripped:
            state = "mute"
        elif "unmute" in stripped or "demping uit" in stripped or "sessizi aç" in stripped:
            state = "unmute"
        else:
            state = "toggle"

        return CommandResult(
            action="volume",
            args={"state": state},
            confidence=0.8,
            needs_confirmation=False,
            question=False,
        )

    return CommandResult(
        action=None,
        args=None,
        confidence=0.0,
        needs_confirmation=False,
        question=True,
    )


def parse_commands_batch(texts: list[str], language: str = "en") -> list[CommandResult]:
    """Parse multiple command texts in batch."""
    return [parse_command(text, language) for text in texts]
