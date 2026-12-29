"""Fixed skip phrases, understood without a model (`playback/phrases.py`, UTB-762 checkpoint 4).

Pure table: normalise what was heard (casefold, fold the Turkish and Dutch accents, drop punctuation,
collapse spaces), match it against the phrase tables of the three languages and answer with the kind
("scene", "intro", ...) or the number of seconds. Anything else is None: the caller says it does not
know the phrase, and the model is called only for a kind the table names. Every number is the
`[playback]` one the caller passes: the minute unit and the cap on a spoken number.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from ..config import PlaybackConfig
from .resolver import KIND_SCENE

KIND_SECONDS = "seconds"
# the unit words that mean a minute; every other unit word is a second
MINUTE_WORDS = frozenset({"minute", "minutes", "dakika", "minuten"})

# one table per language: the kind and the phrases that name it, written folded (ASCII)
KIND_PHRASES: tuple[dict[str, tuple[str, ...]], ...] = (
    {
        KIND_SCENE: ("skip this scene", "skip the scene", "next scene"),
        "intro": ("skip the intro",),
        "recap": ("skip the recap",),
        "credits": ("skip the credits",),
        "sponsor": ("skip the sponsor",),
    },
    {
        KIND_SCENE: ("bu sahneyi atla", "sahneyi atla"),
        "intro": ("giris atla", "girisi atla"),
        "recap": ("ozeti atla",),
        "credits": ("jenerigi atla",),
        "sponsor": ("reklami atla",),
    },
    {
        KIND_SCENE: ("sla deze scene over", "sla de scene over"),
        "intro": ("sla de intro over",),
        "recap": ("sla de samenvatting over",),
        "credits": ("sla de aftiteling over",),
        "sponsor": ("sla de reclame over",),
    },
)

# a number and its unit, in any of the three languages
SECONDS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bskip (?P<n>\d+) (?P<u>seconds?|minutes?)\b"),
    re.compile(r"\b(?P<n>\d+) (?P<u>saniye|dakika) atla\b"),
    re.compile(r"\bsla (?P<n>\d+) (?P<u>seconden|minuten) over\b"),
)


@dataclass(frozen=True)
class Phrase:
    """What was heard: a kind the resolver knows, or a number of seconds. Never both."""

    kind: str | None
    seconds: float | None


def fold(text: str) -> str:
    """The heard text as the tables are written: casefolded, accents folded, punctuation gone."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch)).replace("ı", "i")
    return " ".join("".join(ch if ch.isalnum() else " " for ch in plain).split())


def _kind_pattern(words: tuple[str, ...]) -> re.Pattern[str]:
    alternatives = "|".join(re.escape(fold(word)) for word in words)
    return re.compile(rf"\b(?:{alternatives})\b")


_KINDS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (kind, _kind_pattern(words)) for table in KIND_PHRASES for kind, words in table.items()
)


def parse(text: str, pb: PlaybackConfig | None = None) -> Phrase | None:
    """The one skip the text names, or None when it names none. The minute unit and the cap are the
    `[playback]` settings the caller passes (the defaults when it passes none)."""
    pb = pb if pb is not None else PlaybackConfig()
    heard = fold(text)
    if not heard:
        return None
    for kind, pattern in _KINDS:
        if pattern.search(heard):
            return Phrase(kind=kind, seconds=None)
    for pattern in SECONDS_PATTERNS:
        found = pattern.search(heard)
        if found is not None:
            seconds = float(found["n"]) * (
                pb.seconds_per_minute if found["u"] in MINUTE_WORDS else 1.0
            )
            # 0 skips nothing, and a number over the cap is not the skip the owner meant
            if seconds <= 0 or seconds > pb.say_skip_max_s:
                return None
            return Phrase(kind=None, seconds=seconds)
    return None
