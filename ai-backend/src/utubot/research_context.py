"""The whole captions of the playing title, sized to the answering alias's window (`ai/CONTRACT.md`, "Phone research").

The stable part of the context is filled in order and stops at the budget: every caption line before the position (the
oldest are dropped first when they do not fit), then the rest of the title after the position inside a spoiler fence,
then the other episodes of the series in the order the caller lists them (previous episodes first, each group nearest
first), a later episode inside a spoiler fence like the rest of the title. The stable part depends only on the title, so it is
byte-identical across questions on one title and the provider's prompt cache can reuse it. The scene window, the
question and the screen come after it. Sizes are estimated with the project's `chars_per_token`, as `content.py` does.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .transcripts import fmt_ts

BEFORE_HEAD = (
    "Captions of this title before the viewer's position (the whole track, [mm:ss] times):"
)
AFTER_HEAD = (
    "AFTER THE VIEWER'S POSITION (spoiler zone): never state or hint at anything from here in normal text; "
    "if the question needs it, put it only in the hidden spoiler block"
)
OTHER_HEAD = "Other episode of this series, {code} {title} (captions the server holds):"
LATER_HEAD = (
    "LATER EPISODE OF THIS SERIES, {code} {title} (spoiler zone, captions the server holds): never state or hint at"
    " anything from here in normal text; if the question needs it, put it only in the hidden spoiler block"
)
NO_CAPTIONS_NOTE = "No captions are stored for this title: answer from the screen and the sources only, and say so."
BUDGET_NOTE = "The captions of this title do not fit the context budget: answer from the screen and the sources only."
CUT_NOTE = "(the oldest captions before the position are left out: the budget ends there)"
FENCE = "```"
JOIN = "\n\n"


@dataclass(frozen=True)
class CaptionLine:
    start: float
    text: str


@dataclass(frozen=True)
class Episode:
    code: str
    title: str
    lines: list[CaptionLine] = field(default_factory=list)
    later: bool = False


def budget_chars(window: int, share: float, reserve_tokens: int, chars_per_token: float) -> int:
    """The characters the context may take: window x share, minus the answer reserve, in characters."""
    tokens = max(0, int(window * share) - reserve_tokens)
    return int(tokens * chars_per_token)


def row(line: CaptionLine) -> str:
    return f"[{fmt_ts(line.start)}] {line.text}"


def _newest_rows(rows: list[str], budget: int, used: int) -> list[str]:
    kept: list[str] = []
    for text in reversed(rows):
        if used + len(text) + 1 > budget:
            break
        kept.append(text)
        used += len(text) + 1
    kept.reverse()
    return kept


def before_block(lines: list[CaptionLine], budget: int) -> str:
    """The lines before the position, newest kept: the oldest go first when the budget is short. The cut note takes
    its room only when lines are actually left out."""
    rows = [row(line) for line in lines]
    base = len(BEFORE_HEAD) + 1
    kept = _newest_rows(rows, budget, base)
    if len(kept) < len(rows):
        kept = _newest_rows(rows, budget, base + len(CUT_NOTE) + 1)
        if not kept:
            return ""
        kept = [CUT_NOTE, *kept]
    if not kept:
        return ""
    return f"{BEFORE_HEAD}\n" + "\n".join(kept)


def after_block(lines: list[CaptionLine], budget: int) -> str:
    """The lines after the position, in the spoiler fence, earliest kept (the fence is part of the budget)."""
    used = len(AFTER_HEAD) + 1 + len(FENCE) + 1 + len(FENCE) + 1
    kept: list[str] = []
    for line in lines:
        text = row(line)
        if used + len(text) + 1 > budget:
            break
        kept.append(text)
        used += len(text) + 1
    if not kept:
        return ""
    return f"{AFTER_HEAD}\n{FENCE}\n" + "\n".join(kept) + f"\n{FENCE}"


def episode_block(episode: Episode, budget: int) -> str:
    """One other episode: its heading and as many of its lines (earliest first) as the budget allows. A later episode
    is a spoiler: its lines sit inside a fence, the fence counted in the budget as in `after_block`."""
    head = (LATER_HEAD if episode.later else OTHER_HEAD).format(
        code=episode.code, title=episode.title
    )
    used = len(head) + 1 + (len(FENCE) + 1 + len(FENCE) + 1 if episode.later else 0)
    kept: list[str] = []
    for line in episode.lines:
        text = row(line)
        if used + len(text) + 1 > budget:
            break
        kept.append(text)
        used += len(text) + 1
    if not kept:
        return ""
    if episode.later:
        return f"{head}\n{FENCE}\n" + "\n".join(kept) + f"\n{FENCE}"
    return f"{head}\n" + "\n".join(kept)


def stable_context(
    before: list[CaptionLine],
    after: list[CaptionLine],
    episodes: list[Episode],
    budget: int,
    max_other: int,
) -> str:
    """The title's captions and the other episodes within `budget` characters, in fill order. Deterministic for the
    same inputs, so the text is the same on every question about the same title."""
    parts: list[str] = []
    left = budget
    head = before_block(before, left)
    if head:
        parts.append(head)
        left -= len(head) + len(JOIN)
    tail = after_block(after, left)
    if tail:
        parts.append(tail)
        left -= len(tail) + len(JOIN)
    for episode in episodes[:max_other]:
        if left <= 0:
            break
        block = episode_block(episode, left)
        if block:
            parts.append(block)
            left -= len(block) + len(JOIN)
    return JOIN.join(parts)
