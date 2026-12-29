"""The claim step of "challenge this video" (plan row E1 of `research-agent-tools-plan.part4.review.md`): from a
transcript, a title, a channel and an optional statement of the viewer, the list of checkable claims. No search, no
verdict, no page: `extract_claims` asks the model once and then keeps only what code can verify.

The model is never trusted with the result. A claim survives only when it is marked a fact, has text and two queries;
its quote survives only when the same words (lower-cased, whitespace collapsed) are in the transcript, and an invented
quote takes its time with it, so a claim no line of the video supports never reaches a verdict. The count is capped at
`[research] challenge_max_claims` and the claims the cap cut are counted in `left_out`, which is what the viewer is told
when he left the statement empty and u·tubot chose the claims itself.

With a statement the claims are the parts of that statement plus the video's lines that bear on it, and `video_silent`
says the video never spoke about it; without one the main checkable claims of the video are chosen."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from .config import Config
from .llm import INTERACTIVE, LLMClient

CLAIMS_SYSTEM = (
    "You pick the checkable claims of a YouTube video for a fact check. "
    "Pick only facts about the outside world that a source can prove or disprove; never an opinion, a feeling, a "
    "prediction or a joke. "
    "When the viewer gave a statement, his statement is the point to test and every claim follows the statement, not "
    "the title: the claims are the parts of the statement plus the lines of the video that bear on it, each marked "
    '"bears_on_statement": true, and "video_silent" is true when the video says nothing about the statement. '
    "Without a statement, pick the main checkable claims of the video. "
    'Every claim carries a short quote copied word for word from the transcript and the time of that line as "mm:ss" '
    '(or "h:mm:ss"), and two web queries: one neutral, one that looks for the opposite. '
    'Return ONLY JSON: {"claims":[{"text":<string>,"kind":"fact|opinion|prediction",'
    '"ts":<"mm:ss"|null>,"quote":<string|null>,"queries":[<neutral>,<opposite>],'
    '"bears_on_statement":<bool>}],"video_silent":<bool>}.'
)
FACT = "fact"
NO_STATEMENT = "none"


@dataclass(frozen=True)
class Claim:
    """One checkable claim: what to check, where the video said it, and the two ways to look for it online."""

    id: int
    text: str
    ts: float | None
    quote: str | None
    queries: tuple[str, str]
    bears_on_statement: bool


@dataclass(frozen=True)
class ClaimSet:
    """The claims of one challenge in the order the model gave them, and how many the cap left out."""

    claims: tuple[Claim, ...]
    video_silent: bool
    left_out: int


def _flat(text: Any) -> str:
    """The text for a comparison: lower-cased, every run of whitespace one space."""
    return " ".join(str(text or "").split()).lower()


def _seconds(value: Any) -> float | None:
    """`mm:ss` or `h:mm:ss` as seconds; anything else is None."""
    if not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) not in (2, 3) or not all(part.isdigit() for part in parts):
        return None
    numbers = [int(part) for part in parts]
    if any(number > 59 for number in numbers[1:]):
        return None
    hours, minutes, seconds = (0, numbers[0], numbers[1]) if len(numbers) == 2 else numbers
    return float(hours * 3600 + minutes * 60 + seconds)


def _queries(value: Any) -> tuple[str, str] | None:
    """The two queries of a claim, or None when the model gave fewer than two of them or one is empty."""
    if not isinstance(value, list | tuple) or len(value) < 2:
        return None
    first, second = (str(item).strip() for item in value[:2])
    if not first or not second:
        return None
    return first, second


def _claim(entry: Any, body: str) -> Claim | None:
    """One reply entry as a `Claim`, or None when code does not keep it: not a fact, no text, no two queries."""
    if not isinstance(entry, dict) or entry.get("kind") != FACT:
        return None
    text = str(entry.get("text") or "").strip()
    queries = _queries(entry.get("queries"))
    if not text or queries is None:
        return None
    quote = entry.get("quote")
    quote_text = quote.strip() if isinstance(quote, str) else ""
    ts = _seconds(entry.get("ts"))
    if not quote_text or _flat(quote_text) not in body:
        # an invented quote must not reach a verdict, and without it the time is not tied to a line of the video
        quote_text, ts = "", None
    return Claim(0, text, ts, quote_text or None, queries, bool(entry.get("bears_on_statement")))


async def extract_claims(
    llm: LLMClient,
    cfg: Config,
    *,
    transcript: str,
    title: str,
    channel: str,
    statement: str | None = None,
    priority: int = INTERACTIVE,
) -> ClaimSet:
    """The checkable claims of one video. `statement` is the viewer's own challenge: with it the claims follow his
    point, without it the main claims of the video are chosen and `left_out` counts the ones the cap cut."""
    said = (statement or "").strip()
    messages = [
        {"role": "system", "content": CLAIMS_SYSTEM},
        {
            "role": "user",
            "content": (
                f"Title: {title}\nChannel: {channel}\nStatement: {said or NO_STATEMENT}\n\n"
                f"Transcript:\n{transcript}"
            ),
        },
    ]
    data = await llm.chat_json(
        cfg.llm.analysis, messages, priority=priority, feature=cfg.llm.analysis.feature
    )
    if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
        raise ValueError("claims output is not valid")
    body = _flat(transcript)
    valid = [claim for claim in (_claim(entry, body) for entry in data["claims"]) if claim]
    kept = valid[: cfg.research.challenge_max_claims]
    return ClaimSet(
        claims=tuple(replace(item, id=index) for index, item in enumerate(kept, start=1)),
        video_silent=bool(said) and data.get("video_silent") is True,
        left_out=len(valid) - len(kept),
    )
