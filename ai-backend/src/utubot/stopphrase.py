"""The spoken stop phrase of a transcript (UTB-739-1; `ai/VOICE_CONTROL_PLAN.md`): the phrase is
found in the server's transcript, with no second acoustic model.

The phone never ends a capture on silence: it ends on a tap or on a spoken phrase. When a
segment of a capture is transcribed, `strip_stop_phrase` looks for the phrase at the *end* of
the text and returns the text without it, so the question the owner asked reaches the model
clean. The name word (the last word of the phrase, `jarvis`) may be a close match: the
transcriber hears `jarvus`, `jervis`, ... A phrase anywhere else is left alone.
"""

from __future__ import annotations

import re

WORD_RE = re.compile(r"[^\W_]+(?:'[^\W_]+)*")
TRAIL_RE = re.compile(r"[\s,]+$")

NAME_MIN_LEN = 5
NAME_MAX_DIST = 2


def _norm(word: str) -> str:
    """One word, lower cased like `intentgate.words_of` does (`İ` handled)."""
    return word.replace("İ", "i").lower()


def _words_of(text: str) -> list[str]:
    return [_norm(m.group()) for m in WORD_RE.finditer(text)]


def _distance(a: str, b: str) -> int:
    """Levenshtein distance, small enough for the two or three words a phrase holds."""
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _tail_matches(words: list[str], phrase: list[str]) -> bool:
    """True when the phrase is the last words of `words`; the name word may be a close match."""
    tail = words[len(words) - len(phrase) :]
    for i, (word, want) in enumerate(zip(tail, phrase, strict=True)):
        if word == want:
            continue
        last = i == len(phrase) - 1
        if last and len(want) >= NAME_MIN_LEN and _distance(word, want) <= NAME_MAX_DIST:
            continue
        return False
    return True


def strip_stop_phrase(text: str, phrases: list[str]) -> tuple[str, bool]:
    """`text` without a trailing stop phrase, and whether one was found.

    The longest phrase is tried first and only the first match is removed; the rest of the text
    keeps its own spelling and punctuation (trailing spaces and commas are trimmed).
    """
    words = _words_of(text)
    candidates = []
    for phrase in phrases:
        pw = _words_of(phrase)
        if pw:
            candidates.append(pw)
    if not words:
        return text, False
    for pw in sorted(candidates, key=len, reverse=True):
        if len(words) < len(pw) or not _tail_matches(words, pw):
            continue
        start = list(WORD_RE.finditer(text))[len(words) - len(pw)].start()
        return TRAIL_RE.sub("", text[:start]), True
    return text, False
