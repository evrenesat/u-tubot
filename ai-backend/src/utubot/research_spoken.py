"""What is read aloud for a phone research answer, by level: `short`, `medium` and `full`.

Pure functions, no I/O. `short` is the writer's `spoken` line (the direct answer). `medium` adds the key facts of the
first text block and the card captions. `full` adds every text block, heading, card caption, quote, table row and timeline item in page order.
Each level is cut at a sentence boundary; a cut `full` ends with "There is more on the page."."""

from __future__ import annotations

import re
from typing import Any

from .config import ResearchConfig

LEVEL_SHORT = "short"
LEVEL_MEDIUM = "medium"
LEVEL_FULL = "full"
LEVELS = (LEVEL_SHORT, LEVEL_MEDIUM, LEVEL_FULL)
SPOKEN_OFF = "off"
DEFAULT_LEVEL = LEVEL_MEDIUM
LEVELS_KEY = "spoken_levels"
MORE_ON_PAGE = "There is more on the page."
NEXT_HEADING = "Next: {text}."
CARD_CAPTION = "{title}, {subtitle}."
CARD_TITLE = "{title}."
TABLE_CELL = "{column}: {value}"
TIMELINE_ITEM = "At {when}, {label}"
LINE_BREAK_RE = re.compile(r"\n+")
HEADING_LINE_RE = re.compile(r"\s*#{1,6}\s")
SENTENCE_BREAK_RE = re.compile(r"(?<=[.!?])\s+")
CUT_TRAILING_RE = re.compile(r"[,;:\-\s]+$")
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


def spoken_cue(text: str, rc: ResearchConfig) -> tuple[str, str] | None:
    """`(level, rest)` when the text starts or ends with a spoken cue ("briefly", "in detail"): the level the question
    asks for (`short` or `full`) and the text without the cue. The longest cue of both lists wins; a cue in the middle
    of the question is no cue. Without one, None."""
    found = _cue_in(" ".join(text.split()), [*rc.spoken_short_cues, *rc.spoken_full_cues])
    if found is None:
        return None
    phrase, rest = found
    folded = " ".join(phrase.split()).casefold()
    full = {" ".join(p.split()).casefold() for p in rc.spoken_full_cues}
    return (LEVEL_FULL if folded in full else LEVEL_SHORT), " ".join(rest.split()).strip(" ,.;:!?-")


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


def cut_short(text: str, limit: int) -> str:
    """The short spoken line: `text` itself when it fits in `limit`; else the longest run of whole sentences (from
    the first, so the answer stays first) that fits; else the words that fit, cut at the last space so no word is
    split, with a trailing `, ; : -` removed. Never empty for a non-empty text."""
    text = " ".join(text.split())
    if not text:
        return ""
    if len(text) <= limit:
        return text
    kept = ""
    for sentence in SENTENCE_BREAK_RE.split(text):
        candidate = f"{kept} {sentence}" if kept else sentence
        if len(candidate) > limit:
            break
        kept = candidate
    if kept:
        return kept
    words = text.split(" ")
    taken: list[str] = []
    for word in words:
        if len(" ".join([*taken, word])) > limit:
            break
        taken.append(word)
    if not taken:
        taken = [words[0]]
    return CUT_TRAILING_RE.sub("", " ".join(taken))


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


def _table_sentences(block: dict[str, Any]) -> list[str]:
    """One sentence per row: "label: value, label: value"; the columns name the values."""
    columns = [clean(str(c)) for c in block.get("columns") or []]
    out = []
    for row in block.get("rows") or []:
        if not isinstance(row, list):
            continue
        pairs = [
            TABLE_CELL.format(column=columns[i], value=clean(str(cell)))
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
        line = TIMELINE_ITEM.format(when=when, label=label) if when else label
        out.append(line if ENDS_SENTENCE_RE.search(line) else line + ".")
    return out


def speech_text(answer: dict[str, Any], level: str, rc: ResearchConfig) -> str:
    """The speech of one level. `short` is `spoken`; the longer levels start with it and add what is on the page."""
    short = clean(str(answer.get("spoken") or ""))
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
    text, _cut = _fill(short, parts, rc.spoken_full_max_chars - len(MORE_ON_PAGE) - 1)
    return f"{text} {MORE_ON_PAGE}"


def build_levels(
    answer: dict[str, Any], rc: ResearchConfig, cap: int | None = None
) -> dict[str, str]:
    """Build the three spoken levels for an answer. Returns {} when the short line is empty."""
    short = clean(str(answer.get("spoken") or ""))
    if not short:
        return {}

    full_limit = rc.spoken_full_max_chars
    if cap is not None:
        full_limit = min(full_limit, cap)

    levels = {}
    for level in LEVELS:
        if level == LEVEL_SHORT:
            levels[level] = short
        elif level == LEVEL_MEDIUM:
            said = {_key(part) for part in sentences(short)}
            blocks = [b for b in answer.get("blocks", []) if isinstance(b, dict)]
            first = next((b for b in blocks if b.get("type") == "text"), None)
            parts = _fresh(sentences(first["markdown"]) if first else [], said)
            captions = [_caption(b) for b in blocks if b.get("type") == "card"]
            parts += _fresh([c for c in captions if c], said)
            text, _cut = _fill(short, parts, rc.spoken_medium_max_chars)
            levels[level] = text
        else:
            said = {_key(part) for part in sentences(short)}
            blocks = [b for b in answer.get("blocks", []) if isinstance(b, dict)]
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
            text, cut = _fill(short, parts, full_limit)
            if not cut:
                levels[level] = text
            else:
                text, _cut = _fill(short, parts, full_limit - len(MORE_ON_PAGE) - 1)
                levels[level] = f"{text} {MORE_ON_PAGE}"

    return levels


def attach_levels(
    answer: dict[str, Any], rc: ResearchConfig, cap: int | None = None
) -> dict[str, Any]:
    """Store the three spoken levels with the answer; an answer with no short line is stored without levels."""
    levels = build_levels(answer, rc, cap)
    if levels:
        answer[LEVELS_KEY] = levels
    return answer


def spoken_for(answer: dict[str, Any], detail: str) -> str:
    """The text of a requested detail; falls back to the `spoken` line when no levels exist."""
    if detail == SPOKEN_OFF:
        return ""
    level = level_of(detail)
    levels = answer.get(LEVELS_KEY, {})
    if isinstance(levels, dict) and level in levels:
        return levels[level]
    return str(answer.get("spoken") or "")
