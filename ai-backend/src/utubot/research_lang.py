"""Which language a text is in, offline. A typed question is judged by the `lingua-language-detector` library (Apache-2.0,
restricted to `[research] answer_languages`; None when unsure). The writer's reply is judged by stop words and letters
that only one language uses, for the same languages. No network at runtime: `research.py` decides the answer's language,
enforces it in the prompt, checks the reply and the voice with these functions. A language without a stop-word list here
cannot be judged, so nothing is flagged for it."""

from __future__ import annotations

import re
from functools import cache

from lingua import IsoCode639_1

from .research_speech import split_sentences

LIBRARY_CODES = frozenset(name.lower() for name in vars(IsoCode639_1) if name.isupper())
COMPETITORS = (
    "en",
    "tr",
    "de",
    "fr",
    "es",
    "it",
    "pt",
    "nl",
    "pl",
    "sv",
    "da",
    "fi",
    "ru",
    "ro",
    "hu",
    "cs",
    "el",
)

OTHER = "other"
WORD_RE = re.compile(r"[^\W\d_]+")
LATIN_END = 0x250
NON_LATIN_SHARE = 0.5
MIN_SCORE = 2
QUESTION_MIN_WORDS = 2
QUESTION_MIN_CONFIDENCE = 0.25
QUESTION_MIN_MARGIN = 0.1
JUDGE_MIN_WORDS = 6
SENTENCE_MIN_WORDS = 2
QUOTE_RE = re.compile(r'"[^"\n]*"|“[^”\n]*”|„[^“\n]*“|«[^»\n]*»')
CITATION_RE = re.compile(r"\[\d{1,3}\]")
LINK_RE = re.compile(r"!?\[([^\]\n]*)\]\([^)\s]*\)")
URL_RE = re.compile(r"https?://\S+")
MARKUP_RE = re.compile(r"[*_`#>|~^]+")

STOPWORDS = {
    "en": "the and is are of to in it that this what who with for was on be you he she they have not do did how why "
    "where when about from by at its",
    "tr": "ve bu bir için ile çok da de ne mi mı mu mü o olarak ama gibi daha kadar şu ben sen biz var yok nasıl neden "
    "kim nerede değil",
    "de": "der die das und ist nicht ein eine ich sie er es mit zu auf von dem den im sind auch wie was wer",
    "fr": "le la les et est une un des du je il elle pas que qui dans pour avec sur ce cette vous nous",
    "es": "el los las y es una que por para con no se lo del al como pero muy",
    "it": "il di che è per con non sono della delle anche come ma questo gli",
    "pt": "os as e é um uma que do da em para com não por se mais como eu você",
    "nl": "het een van dat niet ik op met voor zijn ook maar hoe wat die",
}
MARKS = {
    "tr": "ğışĞŞİı",
    "de": "ß",
    "es": "ñ¿¡",
    "pt": "ãõ",
    "fr": "œ",
}


def _unique_words() -> dict[str, frozenset[str]]:
    words = {code: frozenset(text.split()) for code, text in STOPWORDS.items()}
    return {
        code: own - frozenset().union(*(other for c, other in words.items() if c != code))
        for code, own in words.items()
    }


UNIQUE = _unique_words()


def detect_language(text: str, languages: tuple[str, ...] | list[str]) -> str | None:
    """The one language of `languages` the text is in; `OTHER` for a text in another script; None when unsure."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return None
    if sum(1 for c in letters if ord(c) >= LATIN_END) > NON_LATIN_SHARE * len(letters):
        return OTHER
    lowered = text.lower()
    words = WORD_RE.findall(lowered)
    scores: dict[str, int] = {}
    for code in languages:
        if code not in UNIQUE:
            continue
        scores[code] = sum(1 for w in words if w in UNIQUE[code]) + sum(
            text.count(mark) for mark in MARKS.get(code, "")
        )
    if not scores:
        return None
    best = max(scores.values())
    if best < MIN_SCORE or list(scores.values()).count(best) > 1:
        return None
    return next(code for code, score in scores.items() if score == best)


def prose(text: str) -> str:
    """The words the writer wrote as its own: quotations, citations, link targets and Markdown marks removed."""
    text = QUOTE_RE.sub(" ", text)
    text = CITATION_RE.sub(" ", text)
    text = LINK_RE.sub(r"\1", text)
    text = URL_RE.sub(" ", text)
    return " ".join(MARKUP_RE.sub(" ", text).split())


def language_of(text: str, languages: tuple[str, ...], min_words: int) -> str | None:
    """The language of a text's prose, None when it has too few words to judge."""
    body = prose(text)
    if len(WORD_RE.findall(body.lower())) < min_words:
        return None
    return detect_language(body, languages)


def other_language(
    text: str, language: str, languages: tuple[str, ...], min_words: int = JUDGE_MIN_WORDS
) -> str | None:
    """The language the text is judged to be in when that is not `language`, else None. A language without a
    stop-word list is never judged, and a text too short to judge is not flagged."""
    if language not in UNIQUE:
        return None
    found = language_of(text, languages, min_words)
    return found if found is not None and found != language else None


def drop_other_sentences(
    text: str, language: str, languages: tuple[str, ...], limit: int
) -> tuple[str, int]:
    """The sentences of `text` in `language`, and how many sentences were dropped. A sentence too short to judge stays."""
    kept: list[str] = []
    dropped = 0
    for sentence in split_sentences(text, limit):
        if other_language(sentence, language, languages, SENTENCE_MIN_WORDS) is not None:
            dropped += 1
            continue
        kept.append(sentence)
    return " ".join(kept), dropped


@cache
def _detector():
    from lingua import Language, LanguageDetectorBuilder

    codes = dict.fromkeys(COMPETITORS)
    languages = [
        Language.from_iso_code_639_1(getattr(IsoCode639_1, code.upper())) for code in codes
    ]
    return LanguageDetectorBuilder.from_languages(*languages).build()


def question_language(text: str, languages: tuple[str, ...] | list[str]) -> str | None:
    """The language of a typed question when it is one of `languages`, judged by the library over a few common
    languages; `OTHER` for a script outside Latin; None when the question is too short, the library is not sure, or the
    language is not one of `languages` (the caller keeps its own fallback, never a forced listed language)."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return None
    if sum(1 for c in letters if ord(c) >= LATIN_END) > NON_LATIN_SHARE * len(letters):
        return OTHER
    if len(WORD_RE.findall(text.lower())) < QUESTION_MIN_WORDS:
        return None
    ranked = _detector().compute_language_confidence_values(text)
    top, second = ranked[0], ranked[1]
    if top.value < QUESTION_MIN_CONFIDENCE or top.value - second.value < QUESTION_MIN_MARGIN:
        return None
    code = top.language.iso_code_639_1.name.lower()
    return code if code in languages else None
