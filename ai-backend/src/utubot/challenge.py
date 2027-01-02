"""The claim step of "challenge this video" (plan row E1 of `research-agent-tools-plan.part4.review.md`): from a
transcript, a title, a channel and an optional statement of the viewer, the list of checkable claims. No search, no
verdict, no page: `extract_claims` asks the model once and then keeps only what code can verify.

The model is never trusted with the result. A claim survives only when it is marked a fact, has text and two queries;
its quote survives only when the same words (lower-cased, whitespace collapsed) are in the transcript, and an invented
quote takes its time with it, so a claim no line of the video supports never reaches a verdict. The count is capped at
`[research] challenge_max_claims` and the claims the cap cut are counted in `left_out`, which is what the viewer is told
when he left the statement empty and u·tubot chose the claims itself.

With a statement the claims are the parts of that statement plus the video's lines that bear on it, and `video_silent`
says the video never spoke about it; without one the main checkable claims of the video are chosen.

Row E3 weighs the evidence of each claim without a model: `rule_verdict` compares the snippets of the neutral and the
opposite search with the claim's words and returns confirmed, refuted, mixed or insufficient with a confidence.

Row E4 renders the TV-first verdict article from the metadata and the verdicts: `render_article` is pure and
deterministic, with a title heading, an overall summary, one section per claim carrying its text, label, confidence
percentage and both sides' evidence snippets, and a closing list of the claims that could not be checked.

Row E5 exposes the whole pipeline over HTTP: `POST /challenge` accepts the video metadata, transcript and optional
statement, starts the pipeline in a background task and returns its task id; `GET /challenge/{task_id}` reports its
pending/running/done/error state and, once done, the article and verdicts. Results live in memory only.

Row E6 guards the route and the rendered output: `validate_input` rejects oversized transcripts and statements and empty
titles (`422` before any task starts), `sanitize_article` strips raw HTML tags from the article before it is stored or
returned, and a per-user per-video cooldown refuses a duplicate challenge within the window with `429`."""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request

from .config import Config, UserConfig
from .db import Database
from .errors import public_error
from .llm import INTERACTIVE, LLMClient
from .research_tools import TaskReach, read_page, search_web
from .researchmode.fetch import PageFetcher
from .researchmode.search import SearchService
from .researchmode.store import ResearchStore
from .videoref import VIDEO_ID_RE

log = logging.getLogger("utubot.challenge")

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

HTML_TAG_RE = re.compile(r"</?[A-Za-z][^<>]*>|<![A-Za-z][^<>]*>|<\?.*?\?>|<!--.*?-->", re.DOTALL)


def validate_input(
    cfg: Config | None = None,
    transcript: str = "",
    title: str = "",
    channel: str = "",
    statement: str | None = None,
) -> None:
    """Reject an input the challenge pipeline must not run with: a transcript over the configured maximum, a
    statement over its maximum, or an empty title. Raises `ValueError` with the reason."""
    cfg = cfg if cfg is not None else Config()
    if not title.strip():
        raise ValueError("title must not be empty")
    if len(transcript) > cfg.research.challenge_transcript_max_chars:
        raise ValueError(
            f"transcript must be at most {cfg.research.challenge_transcript_max_chars} characters"
        )
    if statement is not None and len(statement) > cfg.research.challenge_statement_max_chars:
        raise ValueError(
            f"statement must be at most {cfg.research.challenge_statement_max_chars} characters"
        )


def sanitize_article(article: str) -> str:
    """Strip every raw HTML tag from the rendered markdown article."""
    return HTML_TAG_RE.sub("", article)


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


@dataclass(frozen=True)
class EvidenceResult:
    """One search hit (or the failure of one query): its query, status, URL and snippet."""

    query: str
    ok: bool
    url: str = ""
    snippet: str = ""
    title: str = ""
    reason: str = ""

    @property
    def failed(self) -> bool:
        return not self.ok


@dataclass(frozen=True)
class QueryEvidence:
    """The evidence of one query: its status, the top hit's URL and snippet, every hit kept and, when the
    page of the top hit was read, its text."""

    query: str
    ok: bool
    url: str = ""
    snippet: str = ""
    results: tuple[EvidenceResult, ...] = ()
    page_text: str = ""
    reason: str = ""

    @property
    def failed(self) -> bool:
        return not self.ok


@dataclass(frozen=True)
class ClaimResults:
    """The neutral and opposite evidence of one claim."""

    claim_id: int
    neutral: QueryEvidence
    opposite: QueryEvidence


class ClaimEvidence(Mapping[int, ClaimResults]):
    """The evidence of every claim of one challenge, keyed by claim id."""

    def __init__(self, by_claim: Mapping[int, ClaimResults]) -> None:
        self.by_claim = dict(by_claim)

    @property
    def claims(self) -> dict[int, ClaimResults]:
        return self.by_claim

    def __getitem__(self, claim_id: int) -> ClaimResults:
        return self.by_claim[claim_id]

    def __iter__(self) -> Iterator[int]:
        return iter(self.by_claim)

    def __len__(self) -> int:
        return len(self.by_claim)


def _failed(query: str, reason: str) -> QueryEvidence:
    failed = EvidenceResult(query=query, ok=False, reason=reason)
    return QueryEvidence(query=query, ok=False, results=(failed,), reason=reason)


async def _query(
    cfg: Config,
    search: SearchService,
    fetcher: PageFetcher,
    reach: TaskReach,
    query: str,
) -> QueryEvidence:
    """Run one query through the research search tool, keep every hit, and read the top hit's page."""
    try:
        result = await search_web(cfg, search, reach, query)
    except Exception as exc:
        log.warning("challenge evidence search failed (%s)", type(exc).__name__)
        return _failed(query, "search_failed")
    if not result.get("ok"):
        return _failed(query, str(result.get("reason") or "search_failed"))
    hits = result.get("results")
    rows = hits if isinstance(hits, list) else []
    query_text = str(result.get("query") or query)
    evidence = tuple(
        EvidenceResult(
            query=query_text,
            ok=True,
            url=str(hit.get("url") or ""),
            snippet=str(hit.get("snippet") or ""),
            title=str(hit.get("title") or ""),
        )
        for hit in rows
        if isinstance(hit, dict)
    )
    top = evidence[0] if evidence else EvidenceResult(query=query_text, ok=True)
    page_text = ""
    if top.url:
        try:
            page = await read_page(cfg, fetcher, reach, top.url, user=None)
        except Exception as exc:
            log.warning("challenge evidence page failed (%s)", type(exc).__name__)
            page = {"ok": False}
        if page.get("ok"):
            page_text = str(page.get("text") or "")[: cfg.research.tool_result_max_chars]
    return QueryEvidence(
        query=query_text,
        ok=True,
        url=top.url,
        snippet=top.snippet,
        results=evidence,
        page_text=page_text,
    )


async def search_evidence(
    llm: LLMClient,
    cfg: Config,
    claims: ClaimSet,
    *,
    search: SearchService | None = None,
    fetcher: PageFetcher | None = None,
    store: ResearchStore | None = None,
    clock: Any | None = None,
    transport: Any | None = None,
    resolver: Any | None = None,
) -> ClaimEvidence:
    """Run each claim's neutral and opposite queries through the research search and fetch tools and keep
    structured evidence per claim. A failed query is recorded as failed and never blocks the other query or
    another claim. The model is not called in this step: the claims already carry their queries."""
    if store is None:
        if search is not None and getattr(search, "store", None) is not None:
            store = search.store
        elif fetcher is not None and getattr(fetcher, "store", None) is not None:
            store = fetcher.store
        elif search is None or fetcher is None:
            store = ResearchStore(Database(":memory:"))
    injected: dict[str, Any] = {}
    if clock is not None:
        injected["clock"] = clock
    if transport is not None:
        injected["transport"] = transport
    if resolver is not None:
        injected["resolver"] = resolver
    if search is None:
        shared = dict(injected)
        if fetcher is not None:
            for key in ("clock", "transport", "resolver"):
                value = getattr(fetcher, key, None)
                if key not in shared and value is not None:
                    shared[key] = value
        search = SearchService(cfg, store, **shared)
    if fetcher is None:
        shared = dict(injected)
        for key in ("clock", "transport", "resolver"):
            value = getattr(search, key, None)
            if key not in shared and value is not None:
                shared[key] = value
        fetcher = PageFetcher(cfg, store, **shared)
    reach = TaskReach()
    by_claim: dict[int, ClaimResults] = {}
    for claim in claims.claims:
        neutral = await _query(cfg, search, fetcher, reach, claim.queries[0])
        opposite = await _query(cfg, search, fetcher, reach, claim.queries[1])
        by_claim[claim.id] = ClaimResults(claim.id, neutral, opposite)
    return ClaimEvidence(by_claim)


CONFIRMED = "confirmed"
REFUTED = "refuted"
MIXED = "mixed"
INSUFFICIENT = "insufficient"

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "with",
    }
)


@dataclass(frozen=True)
class Verdict:
    """What code decided about one claim from its evidence, with a confidence and a short summary, plus the claim's
    text and the usable snippets of both searches for the article."""

    claim_id: int
    verdict: str
    confidence: float
    summary: str
    claim_text: str = ""
    neutral_snippets: tuple[str, ...] = ()
    opposite_snippets: tuple[str, ...] = ()


def _claim_terms(text: str) -> tuple[str, ...]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return tuple(dict.fromkeys(word for word in words if word not in _STOPWORDS))


def _usable_snippets(query: QueryEvidence) -> tuple[str, ...]:
    if query.failed:
        return ()
    snippets = tuple(hit.snippet.strip() for hit in query.results if hit.ok and hit.snippet.strip())
    if snippets:
        return snippets
    if query.ok and query.snippet.strip():
        return (query.snippet.strip(),)
    return ()


def _strong_snippets(terms: tuple[str, ...], snippets: tuple[str, ...]) -> int:
    if not terms:
        return 0
    count = 0
    for snippet in snippets:
        words = set(re.findall(r"[a-z0-9]+", snippet.lower()))
        matched = sum(1 for term in terms if term in words)
        if matched / len(terms) >= 0.5:
            count += 1
    return count


def rule_verdict(claim: Claim, evidence: ClaimResults) -> Verdict:
    """Weigh one claim's neutral and opposite snippets without a model. A snippet is strong evidence when at least
    half of the claim's words appear in it; both sides strong is mixed, only the opposite side strong is refuted,
    only the neutral side strong is confirmed, and no usable or relevant snippet is insufficient."""
    terms = _claim_terms(claim.text)
    neutral_snippets = _usable_snippets(evidence.neutral)
    opposite_snippets = _usable_snippets(evidence.opposite)
    neutral_strong = _strong_snippets(terms, neutral_snippets)
    opposite_strong = _strong_snippets(terms, opposite_snippets)

    def verdict(kind: str, confidence: float, summary: str) -> Verdict:
        return Verdict(
            claim.id,
            kind,
            confidence,
            summary,
            claim.text,
            neutral_snippets,
            opposite_snippets,
        )

    if not neutral_snippets and not opposite_snippets:
        return verdict(INSUFFICIENT, 0.0, "Both searches failed or returned no usable snippets.")

    if neutral_strong and opposite_strong:
        confidence = min(0.6, 0.4 + 0.05 * (neutral_strong + opposite_strong - 2))
        summary = (
            f"{neutral_strong} neutral and {opposite_strong} opposite results both bear on the claim; "
            "the evidence is mixed."
        )
        return verdict(MIXED, round(confidence, 2), summary)

    if opposite_strong:
        confidence = min(0.95, 0.55 + 0.1 * (opposite_strong - 1))
        confidence = max(0.35, confidence - 0.05 * min(len(neutral_snippets), 2))
        summary = (
            f"{opposite_strong} opposite results contradict the claim; "
            f"{neutral_strong} neutral results support it."
        )
        return verdict(REFUTED, round(confidence, 2), summary)

    if neutral_strong:
        confidence = min(0.95, 0.55 + 0.1 * (neutral_strong - 1))
        confidence = max(0.35, confidence - 0.05 * min(len(opposite_snippets), 2))
        summary = (
            f"{neutral_strong} neutral results support the claim; "
            f"{opposite_strong} opposite results contradict it."
        )
        return verdict(CONFIRMED, round(confidence, 2), summary)

    return verdict(INSUFFICIENT, 0.1, "Usable snippets exist but none bears on the claim.")


def render_article(
    title: str,
    channel: str,
    statement: str | None,
    verdicts: Sequence[Verdict],
) -> str:
    """Render the TV-first verdict article from the video metadata and the verdicts. Pure and deterministic: it reads
    only its arguments and never calls a model or the network. Every claim gets a section with its text, label,
    confidence percentage and the usable snippets of both searches; the claims that could not be checked are listed
    again in a closing section."""
    items = list(verdicts)
    total = len(items)
    counts = {kind: 0 for kind in (CONFIRMED, REFUTED, MIXED, INSUFFICIENT)}
    for item in items:
        counts[item.verdict] = counts.get(item.verdict, 0) + 1

    lines = [f"# {title}", f"Channel: {channel}"]
    said = (statement or "").strip()
    if said:
        lines.append(f"Statement: {said}")
    lines.append("")
    lines.append(f"{counts[CONFIRMED]} of {total} claims confirmed")
    lines.append(
        f"Refuted: {counts[REFUTED]}, mixed: {counts[MIXED]}, not checked: {counts[INSUFFICIENT]}"
    )

    for item in items:
        lines.append("")
        lines.append(f"## Claim {item.claim_id}")
        claim_text = item.claim_text or f"Claim {item.claim_id}"
        lines.append(f"**Claim:** {claim_text}")
        lines.append(f"**Verdict:** {item.verdict.title()}")
        lines.append(f"**Confidence:** {round(item.confidence * 100)}%")
        if item.summary:
            lines.append(f"**Summary:** {item.summary}")
        lines.append("")
        lines.append("**Neutral evidence:**")
        if item.neutral_snippets:
            lines.extend(f"- {snippet}" for snippet in item.neutral_snippets)
        else:
            lines.append("- No usable snippets.")
        lines.append("")
        lines.append("**Opposite evidence:**")
        if item.opposite_snippets:
            lines.extend(f"- {snippet}" for snippet in item.opposite_snippets)
        else:
            lines.append("- No usable snippets.")

    lines.append("")
    lines.append("## Claims that could not be checked")
    unchecked = [item for item in items if item.verdict == INSUFFICIENT]
    if unchecked:
        for item in unchecked:
            text = item.claim_text or f"Claim {item.claim_id}"
            lines.append(f"- {text}")
    else:
        lines.append("All claims were checked.")
    return sanitize_article("\n".join(lines))


PENDING = "pending"
RUNNING = "running"
DONE = "done"
ERROR = "error"


def _verdict_view(verdict: Verdict) -> dict[str, Any]:
    """One verdict as JSON: the label, confidence and summary plus the claim text and both sides' snippets."""
    return {
        "claim_id": verdict.claim_id,
        "verdict": verdict.verdict,
        "confidence": verdict.confidence,
        "summary": verdict.summary,
        "claim_text": verdict.claim_text,
        "neutral_snippets": list(verdict.neutral_snippets),
        "opposite_snippets": list(verdict.opposite_snippets),
    }


async def run_challenge(
    llm: LLMClient,
    cfg: Config,
    *,
    transcript: str,
    title: str,
    channel: str,
    statement: str | None = None,
    search: SearchService | None = None,
    fetcher: PageFetcher | None = None,
) -> tuple[str, list[Verdict]]:
    """Run the whole challenge pipeline in order: extract claims, search evidence, weigh each verdict, render."""
    claims = await extract_claims(
        llm, cfg, transcript=transcript, title=title, channel=channel, statement=statement
    )
    evidence = await search_evidence(llm, cfg, claims, search=search, fetcher=fetcher)
    verdicts = [rule_verdict(claim, evidence[claim.id]) for claim in claims.claims]
    article = sanitize_article(render_article(title, channel, statement, verdicts))
    return article, verdicts


class ChallengeTasks:
    """In-memory challenge tasks keyed by task id, with their status and finished article and verdicts."""

    def __init__(self, *, clock: Callable[[], float] | None = None) -> None:
        self.tasks: dict[str, dict[str, Any]] = {}
        self._runners: set[asyncio.Task[Any]] = set()
        self._clock = clock
        self._last_challenges: dict[tuple[str, str], float] = {}

    def _now(self) -> float:
        return self._clock() if self._clock is not None else time.monotonic()

    def cooldown_remaining(self, user: str, video_id: str, cooldown_s: float) -> float:
        if cooldown_s <= 0:
            return 0.0
        last = self._last_challenges.get((user, video_id))
        if last is None:
            return 0.0
        return max(0.0, last + cooldown_s - self._now())

    def record_challenge(self, user: str, video_id: str) -> None:
        self._last_challenges[(user, video_id)] = self._now()

    def create(self, user: str) -> str:
        task_id = uuid.uuid4().hex
        self.tasks[task_id] = {"task_id": task_id, "status": PENDING, "user": user}
        return task_id

    def view(self, user: str, task_id: str) -> dict[str, Any] | None:
        record = self.tasks.get(task_id)
        if record is None or record.get("user") != user:
            return None
        return {key: value for key, value in record.items() if key != "user"}

    def start(self, coro: Any) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro)
        self._runners.add(task)
        task.add_done_callback(self._runners.discard)
        return task

    async def _run(
        self,
        task_id: str,
        llm: LLMClient,
        cfg: Config,
        *,
        transcript: str,
        title: str,
        channel: str,
        statement: str | None,
        search: SearchService | None,
        fetcher: PageFetcher | None,
    ) -> None:
        record = self.tasks[task_id]
        record["status"] = RUNNING
        try:
            article, verdicts = await run_challenge(
                llm,
                cfg,
                transcript=transcript,
                title=title,
                channel=channel,
                statement=statement,
                search=search,
                fetcher=fetcher,
            )
        except Exception as exc:
            record["status"] = ERROR
            record["message"] = public_error(exc, "challenge task")
            return
        record["status"] = DONE
        record["article"] = sanitize_article(article)
        record["verdicts"] = [_verdict_view(verdict) for verdict in verdicts]

    def schedule(
        self,
        task_id: str,
        llm: LLMClient,
        cfg: Config,
        *,
        transcript: str,
        title: str,
        channel: str,
        statement: str | None,
        search: SearchService | None,
        fetcher: PageFetcher | None,
    ) -> asyncio.Task[Any]:
        return self.start(
            self._run(
                task_id,
                llm,
                cfg,
                transcript=transcript,
                title=title,
                channel=channel,
                statement=statement,
                search=search,
                fetcher=fetcher,
            )
        )


def _fields(body: dict[str, Any]) -> tuple[str, str, str, str, str | None]:
    """The required video metadata and transcript plus the optional statement, checked as strings."""
    values = []
    for name in ("video_id", "title", "channel", "transcript"):
        value = body.get(name)
        if not isinstance(value, str):
            raise HTTPException(400, f"{name} must be a string")
        values.append(value)
    statement = body.get("statement")
    if statement is not None and not isinstance(statement, str):
        raise HTTPException(400, "statement must be a string")
    video_id, title, channel, transcript = values
    if not VIDEO_ID_RE.match(video_id):
        raise HTTPException(400, "invalid video id")
    return video_id, title, channel, transcript, statement


def install_challenge_routes(
    app: FastAPI,
    d: Any,
    *,
    tasks: ChallengeTasks | None = None,
    search: SearchService | None = None,
    fetcher: PageFetcher | None = None,
) -> None:
    svc = d.svc
    cfg = svc.cfg
    current_user = d.current_user
    tasks = tasks if tasks is not None else ChallengeTasks()
    if search is None:
        search = SearchService(cfg, ResearchStore(svc.db))
    if fetcher is None:
        fetcher = PageFetcher(cfg, ResearchStore(svc.db))

    @app.post("/challenge", status_code=202)
    async def challenge_post(request: Request, user: UserConfig = Depends(current_user)):
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "body must be JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(400, "body must be JSON")
        video_id, title, channel, transcript, statement = _fields(body)
        try:
            validate_input(
                cfg, transcript=transcript, title=title, channel=channel, statement=statement
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        remaining = tasks.cooldown_remaining(user.name, video_id, cfg.research.challenge_cooldown_s)
        if remaining > 0:
            raise HTTPException(
                429,
                f"challenge for this video is cooling down; try again in {round(remaining)} s",
            )
        tasks.record_challenge(user.name, video_id)
        task_id = tasks.create(user.name)
        tasks.schedule(
            task_id,
            svc.llm,
            cfg,
            transcript=transcript,
            title=title,
            channel=channel,
            statement=statement,
            search=search,
            fetcher=fetcher,
        )
        return {"task_id": task_id}

    @app.get("/challenge/{task_id}")
    async def challenge_get(task_id: str, user: UserConfig = Depends(current_user)):
        record = tasks.view(user.name, task_id)
        if record is None:
            raise HTTPException(404, "no such challenge")
        return record
