"""Subtitle auto-sync, text anchors (checkpoint 1 of the plan, method T).

The ASR words of a few windows of the film are matched to the cues of an internet subtitle by their
words. A cue whose words are found in the film's speech gives an anchor: the cue's start on the
subtitle clock and the film time at which the speech of that cue begins. The delta
`cue start - film time` is how far the subtitle runs ahead of the film; a line that repeats across the
file ("Yes, sir") is kept out by its unique 3-grams, and anchors far from the most common delta of the
window are dropped.

Pure Python, no fitting here (checkpoint 2 turns anchors into an offset and a verdict).
"""

from __future__ import annotations

import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher

from .captions.types import Cue, Word
from .cutalign import MIN_TEXT_CHARS
from .films import MARKUP_RE

GRAM_TOKENS = 3  # words per index gram
MAX_GRAM_CUES = 2  # a gram seen in more cues of the file is too common to point at one of them
MIN_CUE_TOKENS = 3
CONFIRM_RATIO = 0.7  # difflib ratio of the cue tokens against the film's tokens at the match
DELTA_BIN_S = 0.25  # histogram bin of cue start minus film time
DELTA_KEEP_S = 0.6  # anchors further than this from the window's most common delta are dropped
DEFAULT_WORD_S = 0.3  # median word length when the window has no timed words

TOKEN_RE = re.compile(r"[^\W_]+")
SDH_BRACKET_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)")
MUSIC_NOTE_RE = re.compile(r"[\u266a\u266b\u266c\u2669]+")
LEADING_DASH_RE = re.compile(r"^\s*-+\s*")
SPEAKER_RE = re.compile(r"(?:^|(?<=\s))(?:-+\s*)?([^\W_][\w #.']*?)\s*:\s*")


@dataclass(frozen=True)
class TextAnchor:
    cue: int  # index into the cues list
    sub_s: float  # the cue's start on the subtitle clock
    film_s: float  # the film time at which the cue's speech starts
    ratio: float  # difflib ratio of the confirmed match

    @property
    def delta(self) -> float:
        return self.sub_s - self.film_s


def _is_speaker(name: str) -> bool:
    return len(name) >= 2 and any(ch.isalpha() for ch in name) and name.isupper()


def _drop_speaker(match: re.Match[str]) -> str:
    return "" if _is_speaker(match.group(1)) else match.group(0)


def strip_sdh(text: str) -> str:
    """Cue text without markup, sound captions, speaker names, music notes and leading dashes."""
    whole = SDH_BRACKET_RE.sub(" ", MARKUP_RE.sub("", text))
    kept: list[str] = []
    for line in MUSIC_NOTE_RE.sub(" ", whole).splitlines():
        line = LEADING_DASH_RE.sub("", line)
        line = SPEAKER_RE.sub(_drop_speaker, line).strip()
        if line:
            kept.append(line)
    return " ".join(kept)


def normalize(text: str) -> list[str]:
    """Lower-case word tokens without diacritics or punctuation."""
    folded = unicodedata.normalize("NFKD", text.lower())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return TOKEN_RE.findall(folded)


def cue_tokens(cue: Cue) -> list[str]:
    return normalize(strip_sdh("\n".join(cue.lines)))


def gram_index(per_cue: list[list[str]]) -> dict[tuple[str, ...], list[tuple[int, int]]]:
    """Grams that occur in at most `MAX_GRAM_CUES` cues, as (cue, position in cue) pairs."""
    cues_with: dict[tuple[str, ...], set[int]] = defaultdict(set)
    positions: dict[tuple[str, ...], list[tuple[int, int]]] = defaultdict(list)
    for number, tokens in enumerate(per_cue):
        for j in range(len(tokens) - GRAM_TOKENS + 1):
            gram = tuple(tokens[j : j + GRAM_TOKENS])
            cues_with[gram].add(number)
            positions[gram].append((number, j))
    return {gram: positions[gram] for gram, seen in cues_with.items() if len(seen) <= MAX_GRAM_CUES}


def _film_tokens(words: list[Word]) -> tuple[list[str], list[float], float]:
    tokens: list[str] = []
    starts: list[float] = []
    for word in words:
        for token in normalize(word.text):
            tokens.append(token)
            starts.append(word.start)
    lengths = [w.end - w.start for w in words if w.end > w.start]
    word_s = statistics.median(lengths) if lengths else DEFAULT_WORD_S
    return tokens, starts, word_s


def _confirm(cue: list[str], film: list[str], start: int) -> tuple[float, int, int] | None:
    """Best (ratio, cue index, film index) of the first matching block at a film start, if confirmed."""
    window = film[start : start + len(cue)]
    matcher = SequenceMatcher(None, cue, window, autojunk=False)
    ratio = matcher.ratio()
    if ratio < CONFIRM_RATIO:
        return None
    for block in matcher.get_matching_blocks():
        if block.size:
            return ratio, block.a, start + block.b
    return None


def _cue_anchors(
    cues: list[Cue], per_cue: list[list[str]], film: list[str], starts: list[float], word_s: float
) -> list[TextAnchor]:
    index = gram_index(per_cue)
    candidates: dict[int, set[int]] = defaultdict(set)
    for i in range(len(film) - GRAM_TOKENS + 1):
        for number, j in index.get(tuple(film[i : i + GRAM_TOKENS]), ()):
            if i - j >= 0:
                candidates[number].add(i - j)
    anchors: list[TextAnchor] = []
    for number in sorted(candidates):
        tokens = per_cue[number]
        if len(tokens) < MIN_CUE_TOKENS or len(" ".join(tokens)) < MIN_TEXT_CHARS:
            continue
        best: tuple[float, int, int] | None = None
        for start in sorted(candidates[number]):
            found = _confirm(tokens, film, start)
            if found and (best is None or found[0] > best[0]):
                best = found
        if best is None:
            continue
        ratio, cue_at, film_at = best
        film_s = starts[film_at] - cue_at * word_s
        anchors.append(TextAnchor(number, cues[number].start, film_s, ratio))
    return anchors


def _common_delta(anchors: list[TextAnchor]) -> list[TextAnchor]:
    """Anchors within `DELTA_KEEP_S` of the window's most common delta (its histogram mode)."""
    if not anchors:
        return anchors
    bins = Counter(int(a.delta // DELTA_BIN_S) for a in anchors)
    best_bin = max(sorted(bins), key=lambda b: bins[b])
    centre = (best_bin + 0.5) * DELTA_BIN_S
    return [a for a in anchors if abs(a.delta - centre) <= DELTA_KEEP_S]


def text_anchors(words: list[Word], cues: list[Cue]) -> list[TextAnchor]:
    """Anchors of one window of ASR words against the whole subtitle file."""
    per_cue = [cue_tokens(cue) for cue in cues]
    film, starts, word_s = _film_tokens(words)
    if not film:
        return []
    return _common_delta(_cue_anchors(cues, per_cue, film, starts, word_s))
