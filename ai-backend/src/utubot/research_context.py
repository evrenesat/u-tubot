"""The whole captions of the playing title, sized to the answering alias's window (`ai/CONTRACT.md`, "Phone research").

The stable part of the context is filled in order and stops at the budget: every caption line before the position (the
oldest are dropped first when they do not fit), then the rest of the title after the position inside a spoiler fence,
then the other episodes of the series in the order the caller lists them (previous episodes first, each group nearest
first), a later episode inside a spoiler fence like the rest of the title. The stable part depends only on the title, so it is
byte-identical across questions on one title and the provider's prompt cache can reuse it. The scene window, the
question and the screen come after it. Sizes are estimated with the project's `chars_per_token`, as `content.py` does.
"""

from __future__ import annotations

import re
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
# the `[mm:ss]` / `[h:mm:ss]` label a row carries: not a word of the title, so never part of a run
TS_LABEL_RE = re.compile(r"^\s*\[\d+:\d{2}(?::\d{2})?\]\s*", re.M)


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


@dataclass(frozen=True)
class StableCaptions:
    """The stable block of the context and the two halves of it the spoiler rule needs: `text` is what the writer
    sees, `after` the caption lines of the spoiler zones (after the position, and the later episodes), `seen` the
    lines the viewer has already seen (before the position, and the earlier episodes). Both halves are empty when
    the block carries no spoiler zone."""

    text: str = ""
    after: str = ""
    seen: str = ""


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


def episode_head(episode: Episode) -> str:
    """The heading of an episode block. The one source of it: `episode_block` writes it and `stable_captions` slices
    the zone under it, so the two can never drift apart."""
    return (LATER_HEAD if episode.later else OTHER_HEAD).format(
        code=episode.code, title=episode.title
    )


def episode_block(episode: Episode, budget: int) -> str:
    """One other episode: its heading and as many of its lines (earliest first) as the budget allows. A later episode
    is a spoiler: its lines sit inside a fence, the fence counted in the budget as in `after_block`."""
    head = episode_head(episode)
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


def _zone(block: str, head: str, fenced: bool) -> str:
    """The caption lines of one block of the stable context, without its heading and its fence."""
    body = block[len(head) + 1 :]
    if fenced:
        body = body.removeprefix(f"{FENCE}\n").removesuffix(f"\n{FENCE}")
    return body


def stable_captions(
    before: list[CaptionLine],
    after: list[CaptionLine],
    episodes: list[Episode],
    budget: int,
    max_other: int,
) -> StableCaptions:
    """The title's captions and the other episodes within `budget` characters, in fill order, as `StableCaptions`.
    Deterministic for the same inputs, so the text is the same on every question about the same title."""
    parts: list[str] = []
    hidden: list[str] = []
    seen: list[str] = []
    left = budget
    head = before_block(before, left)
    if head:
        parts.append(head)
        seen.append(_zone(head, BEFORE_HEAD, False))
        left -= len(head) + len(JOIN)
    tail = after_block(after, left)
    if tail:
        parts.append(tail)
        hidden.append(_zone(tail, AFTER_HEAD, True))
        left -= len(tail) + len(JOIN)
    for episode in episodes[:max_other]:
        if left <= 0:
            break
        block = episode_block(episode, left)
        if block:
            parts.append(block)
            (hidden if episode.later else seen).append(
                _zone(block, episode_head(episode), episode.later)
            )
            left -= len(block) + len(JOIN)
    text = JOIN.join(parts)
    if not hidden:  # nothing after the position was sent: nothing of it can be hidden
        return StableCaptions(text)
    return StableCaptions(text, JOIN.join(hidden), JOIN.join(seen))


def hidden_runs(after_text: str, seen_text: str, size: int) -> frozenset[str]:
    """The `size`-word runs of `after_text` (casefolded, `\\w+` words, `[mm:ss]` labels dropped) that `seen_text` does
    not hold: the words the writer got from the spoiler zones and the viewer has not seen before. A run in `seen_text`
    (the lines before the position, the earlier episodes, the question, the screen) gives nothing away and is not one.
    `after_text` shorter than `size` words gives the empty set."""
    if size < 1:
        return frozenset()
    runs = _word_runs(after_text, size)
    if not runs:
        return frozenset()
    known = set(_word_runs(seen_text, size))
    return frozenset(run for run in runs if run not in known)


def _word_runs(text: str, size: int) -> list[str]:
    """The `size`-word runs of `text`, without the `[mm:ss]` labels of the caption rows: the times are not words of the
    title, and left in they would split a run that crosses two caption lines and never match the answer."""
    words = re.findall(r"\w+", TS_LABEL_RE.sub("", text).casefold())
    return [" ".join(words[i : i + size]) for i in range(max(0, len(words) - size + 1))]
