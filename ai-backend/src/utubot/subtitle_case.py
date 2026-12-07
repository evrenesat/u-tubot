"""Subtitles written in capitals, put into sentence case: the server's side of the TV's rule (UtubotSubtitleCase.java).

A track is all caps when more than half of its cues with at least `MIN_LETTERS` letters have at least `CAPS_RATIO` of their letters
upper case. Only such a track is converted, the others come back unchanged. Converted: the first word of each sentence and line, the
pronoun I and its contractions (English), the built-in proper nouns and the names learned from the track's mixed-case cues; every
other word is lower case. A word with a lower case letter is kept, and so are sound tags such as [MUSIC], acronyms with periods
(U.S.) and lines that are only interjections. Turkish follows its dotted and dotless i; Dutch IJ stays a digraph.

`ai/subtitle_case_vectors.json` pins both implementations; `tests/test_subtitle_case.py` reads it.
"""

from __future__ import annotations

import re
from functools import lru_cache

MIN_LETTERS = 6
CAPS_RATIO = 0.8

_WORD = re.compile(r"(?:\w)+(?:['\u2019](?:\w)+)*")
_TOKEN = re.compile(r"\[[^\]\n]*\]|\([^)\n]*\)|(?:[A-Z]\.){2,4}|" + _WORD.pattern)
_ACRONYM = re.compile(r"(?:[A-Z]\.){2,4}")
_SENTENCE_GAP = re.compile(r".*[.!?\u2026].*", re.DOTALL)
_JOINER_GAP = re.compile(r"[\s\-\u2013\u2014\"'\u201c\u201d\u201e\u00bb\u00ab(\[]*")
_INTERJECTIONS = frozenset(
    "ah aah aaah oh ooh uh um hm hmm ha haha hah hey wow whoa ow ouch eh shh psst ok okay yeah yes no ugh huh yo".split()
)
_BUILT_IN_PROPER = (
    "Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April June July August September October "
    "November December England Scotland Wales Ireland France Germany Spain Italy Portugal Greece Russia China Japan India Canada "
    "Mexico Brazil Argentina Australia Egypt Israel Iran Iraq Korea Turkey Netherlands Belgium Poland Sweden Norway Denmark Finland "
    "America Europe Africa Asia English Turkish Dutch French German Spanish Italian Russian Japanese Chinese Arabic Greek Portuguese "
    "Latin London Paris Berlin Rome Amsterdam USA UK TV DVD FBI CIA NASA OK Mr Mrs Dr"
).split()


def _letters(text: str) -> int:
    return sum(1 for ch in text if ch.isalpha())


def is_all_caps(text: str | None) -> bool:
    """At least `MIN_LETTERS` letters and at least `CAPS_RATIO` of them upper case."""
    if not text:
        return False
    letters = [ch for ch in text if ch.isalpha()]
    if len(letters) < MIN_LETTERS:
        return False
    upper = sum(1 for ch in letters if ch.isupper())
    return upper >= -(-len(letters) * 4 // 5)


def language_of(lang: str | None) -> str:
    """The case rules of a track's language: 'tr', 'nl', or '' for the root rules."""
    code = (lang or "").strip().lower()
    if code in ("tr", "tur", "turkish"):
        return "tr"
    if code in ("nl", "nld", "dut", "dutch"):
        return "nl"
    return ""


def is_english(lang: str | None) -> bool:
    code = (lang or "").strip().lower()
    return code in ("", "en", "eng", "english")


def fold(word: str) -> str:
    """The key of a word: lower case, Turkish dotless and dotted i folded to i."""
    return word.lower().replace("\u0131", "i").replace("i\u0307", "i").replace("\u0130", "i")


def _capitalise(lower: str, lang: str) -> str:
    if not lower:
        return lower
    if lang == "nl" and lower.startswith("ij"):
        return "IJ" + lower[2:]
    if lang == "tr" and lower[0] == "i":
        return "\u0130" + lower[1:]
    return lower[0].upper() + lower[1:]


def _dutch_digraph(lower: str, lang: str) -> str:
    if lang == "nl" and lower.startswith("ij"):
        return "IJ" + lower[2:]
    return lower


def _lower(word: str, lang: str) -> str:
    if lang == "tr":
        return word.replace("I", "\u0131").replace("\u0130", "i").lower().replace("i\u0307", "i")
    return word.lower()


def _at_sentence_start(text: str, at: int) -> bool:
    for i in range(at - 1, -1, -1):
        ch = text[i]
        if ch in "\n.!?\u2026":
            return True
        if not ch.isspace() and ch not in "-\"'\u201c\u201e\u00bb([":
            return False
    return True


def learn_names(texts: list[str]) -> dict[str, str]:
    """Mixed-case words that stand mid-sentence with a capital: the title's names, by folded key."""
    names: dict[str, str] = {}
    for text in texts:
        if not text or is_all_caps(text):
            continue
        for m in _WORD.finditer(text):
            word = m.group()
            if len(word) > 1 and word[0].isupper() and not _at_sentence_start(text, m.start()):
                names[fold(word)] = word
    return names


def _is_interjections_only(text: str) -> bool:
    any_word = False
    for m in _TOKEN.finditer(text):
        token = m.group()
        if token.startswith("[") or token.startswith("("):
            continue
        any_word = True
        if token.lower() not in _INTERJECTIONS:
            return False
    return any_word


_TURKISH_PROPER = ("\u0130stanbul", "\u0130zmir", "Ankara", "Atat\u00fcrk", "T\u00fcrkiye")


@lru_cache(maxsize=4096)
def _builtin() -> dict[str, str]:
    table = {fold(name): name for name in _BUILT_IN_PROPER}
    table.update({fold(name): name for name in _TURKISH_PROPER})
    return table


def _word(token: str, lang: str, english: bool, names: dict[str, str], start: bool) -> str:
    if any(ch.islower() for ch in token):
        return token
    lower = _lower(token, lang)
    key = fold(token)
    if english and (key == "i" or key.startswith("i'") or key.startswith("i\u2019")):
        return "I" + lower[1:]
    name = names.get(key) or _builtin().get(key)
    if name is not None:
        return name
    return _capitalise(lower, lang) if start else _dutch_digraph(lower, lang)


def _convert_line(line: str, lang: str, english: bool, names: dict[str, str]) -> str:
    out: list[str] = []
    at = 0
    start = True
    for m in _TOKEN.finditer(line):
        gap = line[at : m.start()]
        if _SENTENCE_GAP.fullmatch(gap):
            start = True
        elif _JOINER_GAP.fullmatch(gap):
            start = start
        else:
            start = False
        out.append(gap)
        at = m.end()
        token = m.group()
        if token.startswith("[") or token.startswith("("):
            out.append(token)
            continue
        if _ACRONYM.fullmatch(token):
            out.append(token)
            start = False
            continue
        out.append(_word(token, lang, english, names, start))
        start = False
    out.append(line[at:])
    return "".join(out)


def _convert(text: str, lang: str, english: bool, names: dict[str, str]) -> str:
    if _is_interjections_only(text):
        return text
    return "\n".join(_convert_line(line, lang, english, names) for line in text.split("\n"))


def normalize_all(
    texts: list[str], lang: str | None, title_names: dict[str, str] | None = None
) -> list[str]:
    """The cues of one whole track: all caps by majority over the cues with enough letters, else unchanged."""
    eligible = [t for t in texts if _letters(t) >= MIN_LETTERS]
    caps = sum(1 for t in eligible if is_all_caps(t))
    if not eligible or caps * 2 <= len(eligible):
        return list(texts)
    names = dict(title_names or {})
    names.update(learn_names(texts))
    code = language_of(lang)
    english = is_english(lang)
    return [_convert(t, code, english, names) if t else t for t in texts]
