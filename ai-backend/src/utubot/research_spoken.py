"""What is read aloud for a phone research answer, by level: `short`, `medium` and `full`.

Pure functions, no I/O. `short` is the writer's `spoken_short` (the direct answer). `medium` adds the key facts of the
first text block and the card captions. `full` adds every text block, heading, card caption, quote, table row and timeline item in page order.
Each level is cut at a sentence boundary; a cut `full` ends with "There is more on the page."."""

from __future__ import annotations

import re
from typing import Any

from .config import ResearchConfig

LEVEL_SHORT, LEVEL_MEDIUM, LEVEL_FULL = "short", "medium", "full"
LEVELS = (LEVEL_SHORT, LEVEL_MEDIUM, LEVEL_FULL)
SPOKEN_OFF = "off"
AUTO = "auto"
DETAILS = (SPOKEN_OFF, *LEVELS)
DEFAULT_LEVEL = LEVEL_MEDIUM
SHORT_KEY = "spoken_short"
LEVELS_KEY = "spoken_levels"
NEXT_HEADING = "Next: {text}."
CARD_CAPTION = "{title}, {subtitle}."
CARD_TITLE = "{title}."
TAIL = "There is more on the page."
LINE_BREAK_RE = re.compile(r"\n+")
HEADING_LINE_RE = re.compile(r"\s*#{1,6}\s")
SENTENCE_BREAK_RE = re.compile(r"(?<=[.!?])\s+")
ENDS_SENTENCE_RE = re.compile(r"[.!?:;]$")
CITATION_RE = re.compile(r"\[\d{1,3}\]")
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
URL_RE = re.compile(r"(?:https?://|www\.)\S+")
BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+", re.MULTILINE)
MARKUP_RE = re.compile(r"[*_`#>|~]+")
SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([.,;:!?])")
WORD_RE = re.compile(r"\w+")
SYMBOLS = (("&", " and "), ("%", " percent"), ("+", " plus "), ("@", " at "))
CUE_EDGE = r"[\s,.;:!?-]*"


def level_of(detail: str | None) -> str:
    """The level a stored or requested value stands for; an unknown value is the default level."""
    return detail if detail in LEVELS else DEFAULT_LEVEL


def clean(markdown: str) -> str:
    """Plain words for the voice: images, links, citations, URLs, list marks and markup removed, symbols spelled."""
    text = IMAGE_RE.sub("", markdown)
    text = LINK_RE.sub(r"\1", text)
    text = CITATION_RE.sub("", text)
    text = URL_RE.sub("", text)
    text = BULLET_RE.sub("", text)
    text = MARKUP_RE.sub("", text)
    for symbol, spoken in SYMBOLS:
        text = text.replace(symbol, spoken)
    return SPACE_BEFORE_PUNCT_RE.sub(r"\1", " ".join(text.split()))


def sentences(markdown: str) -> list[str]:
    """The sentences of a block; a list item or a line without an end mark is a sentence of its own."""
    out: list[str] = []
    for line in LINE_BREAK_RE.split(markdown):
        if HEADING_LINE_RE.match(line):
            continue
        plain = clean(line)
        if not plain:
            continue
        for part in SENTENCE_BREAK_RE.split(plain):
            if part:
                out.append(part if ENDS_SENTENCE_RE.search(part) else part + ".")
    return out


def _key(sentence: str) -> str:
    return " ".join(WORD_RE.findall(sentence.casefold()))


def _fresh(parts: list[str], said: set[str]) -> list[str]:
    """The sentences not said yet. Each one counts as said from now on."""
    fresh = []
    for part in parts:
        key = _key(part)
        if key and key not in said:
            said.add(key)
            fresh.append(part)
    return fresh


def _fill(start: str, parts: list[str], limit: int) -> tuple[str, bool]:
    """`start` and as many whole sentences of `parts` as fit in `limit`; `(text, cut)` where `cut` says some were left."""
    text = start
    for part in parts:
        candidate = f"{text} {part}" if text else part
        if len(candidate) > limit:
            return text, True
        text = candidate
    return text, False


def _caption(block: dict[str, Any]) -> str:
    title = clean(str(block.get("title") or ""))
    subtitle = clean(str(block.get("subtitle") or ""))
    if not title:
        return ""
    if subtitle:
        return CARD_CAPTION.format(title=title, subtitle=subtitle)
    return CARD_TITLE.format(title=title)


def _short_text(answer: dict[str, Any]) -> str:
    short = clean(str(answer.get(SHORT_KEY) or ""))
    if short:
        return short
    first = next((b["markdown"] for b in answer.get("blocks", []) if b.get("type") == "text"), "")
    return " ".join(sentences(first)[:2])


def _table_sentences(block: dict[str, Any]) -> list[str]:
    """One sentence per row: "label: value, label: value"; the columns name the values."""
    columns = [clean(str(c)) for c in block.get("columns") or []]
    out = []
    for row in block.get("rows") or []:
        if not isinstance(row, list):
            continue
        pairs = [
            f"{columns[i]}: {clean(str(cell))}"
            if i < len(columns) and columns[i]
            else clean(str(cell))
            for i, cell in enumerate(row)
        ]
        line = ", ".join(p for p in pairs if p.split(": ", 1)[-1])
        if line:
            out.append(line if ENDS_SENTENCE_RE.search(line) else line + ".")
    return out


def _timeline_sentences(block: dict[str, Any]) -> list[str]:
    """One sentence per item, in order: "At 1:13, label."."""
    out = []
    for item in block.get("items") or []:
        if not isinstance(item, dict):
            continue
        label = clean(str(item.get("label") or ""))
        when = clean(str(item.get("t") or ""))
        if not label:
            continue
        line = f"At {when}, {label}" if when else label
        out.append(line if ENDS_SENTENCE_RE.search(line) else line + ".")
    return out


def speech_text(answer: dict[str, Any], level: str, rc: ResearchConfig) -> str:
    """The speech of one level. `short` is `spoken_short`; the longer levels start with it and add what is on the page."""
    short = _short_text(answer)
    level = level_of(level)
    if level == LEVEL_SHORT or not short:
        return short
    said = {_key(part) for part in sentences(short)}
    blocks = [b for b in answer.get("blocks", []) if isinstance(b, dict)]
    if level == LEVEL_MEDIUM:
        first = next((b for b in blocks if b.get("type") == "text"), None)
        parts = _fresh(sentences(first["markdown"]) if first else [], said)
        captions = [_caption(b) for b in blocks if b.get("type") == "card"]
        parts += _fresh([c for c in captions if c], said)
        text, _cut = _fill(short, parts, rc.spoken_medium_max_chars)
        return text
    parts = []
    for block in blocks:
        kind = block.get("type")
        if kind == "text":
            parts += _fresh(sentences(str(block.get("markdown") or "")), said)
        elif kind == "heading":
            heading = clean(str(block.get("text") or ""))
            parts += _fresh([NEXT_HEADING.format(text=heading)] if heading else [], said)
        elif kind == "card":
            parts += _fresh([c for c in [_caption(block)] if c], said)
        elif kind == "quote":
            parts += _fresh(sentences(str(block.get("text") or "")), said)
        elif kind == "table":
            parts += _fresh(_table_sentences(block), said)
        elif kind == "timeline":
            parts += _fresh(_timeline_sentences(block), said)
    text, cut = _fill(short, parts, rc.spoken_full_max_chars)
    if not cut:
        return text
    text, _cut = _fill(short, parts, rc.spoken_full_max_chars - len(TAIL) - 1)
    return f"{text} {TAIL}"


def build_levels(answer: dict[str, Any], rc: ResearchConfig) -> dict[str, str]:
    return {level: speech_text(answer, level, rc) for level in LEVELS}


def spoken_for(levels: dict[str, str], detail: str) -> str:
    """The text of a requested detail; `off` has none (the page still shows the answer, the short level stands in)."""
    if detail == SPOKEN_OFF:
        return ""
    return levels.get(level_of(detail), "")


def next_level(level: str) -> str | None:
    """The level "Hear more" speaks after `level`; the full level has none."""
    return {LEVEL_SHORT: LEVEL_MEDIUM, LEVEL_MEDIUM: LEVEL_FULL}.get(level)


def framing_problems(short: str, question: str, rc: ResearchConfig) -> list[str]:
    """Why a `spoken_short` must be written again: too long, or it opens with framing the question did not ask for."""
    problems = []
    if len(short) > rc.spoken_short_max_chars:
        problems.append(
            f"spoken_short is longer than {rc.spoken_short_max_chars} characters: one or two sentences"
        )
    folded = short.replace("\u2019", "'").casefold().lstrip()
    if not folded:
        problems.append("spoken_short is empty: say the answer in one or two sentences")
        return problems
    asked = any(phrase in question.casefold() for phrase in rc.spoken_framing_asks)
    honest = any(phrase in folded for phrase in rc.spoken_not_found_phrases)
    if (
        not asked
        and not honest
        and folded.startswith(tuple(o.casefold() for o in rc.spoken_framing_openers))
    ):
        problems.append(
            "spoken_short starts with framing: its first sentence must contain the answer itself"
        )
    return problems


def cut_short(short: str, limit: int) -> str:
    """The short line within `limit` characters: whole sentences while they fit, else the first words that fit."""
    if len(short) <= limit:
        return short
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", short) if m.end() <= limit]
    if ends:
        return short[: ends[-1]]
    cut = short[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-") or short[:limit]


def _cue_in(text: str, phrases: list[str]) -> tuple[str, str] | None:
    """`(phrase, rest)` when the text starts or ends with one of the phrases; the longest phrase wins."""
    for phrase in sorted(phrases, key=len, reverse=True):
        body = r"\s+".join(re.escape(word) for word in phrase.split())
        head = re.match(rf"{body}(?!\w){CUE_EDGE}", text, re.IGNORECASE)
        if head:
            return phrase, text[head.end() :]
        tail = re.search(rf"{CUE_EDGE}(?<!\w){body}[\s.!?]*$", text, re.IGNORECASE)
        if tail:
            return phrase, text[: tail.start()]
    return None


def spoken_cues(rc: ResearchConfig) -> dict[str, list[str]]:
    """The voice cues of the spoken level, the one table the server and the phone page both read: `short` and `full`,
    as the configuration lists them (lower case)."""
    return {
        LEVEL_SHORT: [" ".join(p.split()).casefold() for p in rc.spoken_short_cues],
        LEVEL_FULL: [" ".join(p.split()).casefold() for p in rc.spoken_full_cues],
    }


def resolve_spoken(question: str, detail: str, rc: ResearchConfig) -> tuple[str, str, str]:
    """`(level, question, cue)`: a voice cue at the start or the end of the question sets the level for this question only
    and is taken out of the text ("briefly", "in short" -> short; "in detail", "read it all" -> full). Without one the
    setting stands. `cue` is the phrase said, or empty."""
    text = " ".join(question.split())
    found = _cue_in(text, [*rc.spoken_short_cues, *rc.spoken_full_cues])
    if found is None:
        return detail if detail in DETAILS else DEFAULT_LEVEL, text, ""
    phrase, rest = found
    cleaned = " ".join(rest.split()).strip(" ,.;:!?-")
    folded = " ".join(phrase.split()).casefold()
    full = {" ".join(p.split()).casefold() for p in rc.spoken_full_cues}
    return (LEVEL_FULL if folded in full else LEVEL_SHORT), cleaned, folded
