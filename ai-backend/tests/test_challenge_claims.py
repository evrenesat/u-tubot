"""The claim step of "challenge this video" (row E1): the model is scripted, so what is checked here is what code keeps
of its answer — opinions and predictions out, an invented quote and its time cleared, the cap held and counted, the
viewer's statement driving the prompt, and a reply that is not a claim list refused. No model, no YouTube."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from tests.researchmode_world import DEFAULT_RESULTS, World, make_cfg, services
from utubot import challenge
from utubot.challenge import (
    ChallengeTasks,
    Claim,
    ClaimEvidence,
    ClaimResults,
    ClaimSet,
    EvidenceResult,
    QueryEvidence,
    Verdict,
    extract_claims,
    install_challenge_routes,
    render_article,
    rule_verdict,
    sanitize_article,
    search_evidence,
    validate_input,
)
from utubot.config import Config
from utubot.db import Database
from utubot.researchmode.fetch import PageFetcher
from utubot.researchmode.search import SearchService

TRANSCRIPT = "\n".join(
    [
        "[00:04] the lighthouse was built in 1882 by the harbour board",
        "[01:12] the tower stands 62 metres above the water",
        "[02:30] I think the paint will last another decade",
    ]
)
TITLE = "The old lighthouse"
CHANNEL = "Harbour Stories"


class FakeLLM:
    """The model: one scripted answer, and the messages it was asked with."""

    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.messages: list[dict[str, Any]] = []
        self.calls = 0

    async def chat_json(self, task, messages, **kw) -> Any:
        self.calls += 1
        self.messages = list(messages)
        return self.reply


def fact(text: str, *, ts: str = "00:04", quote: str | None = None, **kw: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "text": text,
        "kind": "fact",
        "ts": ts,
        "quote": quote if quote is not None else "the lighthouse was built in 1882",
        "queries": [f"who built {text}", f"{text} is false"],
        "bears_on_statement": False,
    }
    entry.update(kw)
    return entry


def reply(*claims: dict[str, Any], video_silent: bool = False) -> dict[str, Any]:
    return {"claims": list(claims), "video_silent": video_silent}


async def claims_for(llm: FakeLLM, **kw: Any):
    asked = {"transcript": TRANSCRIPT, "title": TITLE, "channel": CHANNEL}
    asked.update(kw)
    return await extract_claims(llm, Config(), **asked)


async def test_opinions_and_predictions_are_dropped():
    llm = FakeLLM(
        reply(
            fact("the lighthouse was built in 1882"),
            fact("the paint is the best colour", kind="opinion"),
            fact("the tower will stand for a century", kind="prediction"),
        )
    )
    result = await claims_for(llm)
    assert [claim.text for claim in result.claims] == ["the lighthouse was built in 1882"]
    assert result.left_out == 0


async def test_an_invented_quote_is_cleared_with_its_time():
    llm = FakeLLM(
        reply(
            fact("the lighthouse was built in 1882", ts="00:04", quote="the keeper rowed out daily")
        )
    )
    result = await claims_for(llm)
    assert len(result.claims) == 1
    assert result.claims[0].quote is None and result.claims[0].ts is None


async def test_the_cap_is_held_and_left_out_is_counted():
    llm = FakeLLM(reply(*(fact(f"the tower fact {i}") for i in range(9))))
    cfg = Config()
    cfg.research.challenge_max_claims = 3
    result = await extract_claims(llm, cfg, transcript=TRANSCRIPT, title=TITLE, channel=CHANNEL)
    assert [claim.id for claim in result.claims] == [1, 2, 3]
    assert [claim.text for claim in result.claims] == [
        "the tower fact 0",
        "the tower fact 1",
        "the tower fact 2",
    ]
    assert result.left_out == 6


async def test_a_statement_that_differs_from_the_title_drives_the_prompt():
    statement = "the moon is made of cheese"
    llm = FakeLLM(
        reply(
            fact(
                statement,
                ts="01:12",
                quote="the tower stands 62 metres above the water",
                bears_on_statement=True,
            )
        )
    )
    result = await claims_for(llm, statement=statement, title="Cheese facts")
    system, user = llm.messages[0]["content"], llm.messages[1]["content"]
    assert statement in user and "Cheese facts" in user
    assert "follows the statement" in system
    assert [claim.text for claim in result.claims] == [statement]
    assert result.claims[0].bears_on_statement is True
    assert result.claims[0].ts == 72.0


async def test_a_statement_the_video_never_mentions_is_silent():
    scripted = reply(video_silent=True)
    said = await claims_for(FakeLLM(scripted), statement="the moon is made of cheese")
    assert said.video_silent is True and said.claims == ()
    quiet = await claims_for(FakeLLM(scripted))
    assert quiet.video_silent is False


async def test_a_bad_reply_raises():
    for bad in ([], {"claims": "none"}, {"video_silent": True}, None):
        with pytest.raises(ValueError, match="claims output is not valid"):
            await claims_for(FakeLLM(bad))


def claim_set(*claims: Claim) -> ClaimSet:
    return ClaimSet(claims=tuple(claims), video_silent=False, left_out=0)


def claim(claim_id: int, neutral: str, opposite: str) -> Claim:
    return Claim(
        claim_id,
        f"fact {claim_id}",
        4.0,
        "the lighthouse was built in 1882",
        (neutral, opposite),
        False,
    )


async def test_search_evidence_maps_each_claim_to_neutral_and_opposite_results():
    world = World()
    cfg, _store, _clock, search, fetcher = services(world)
    claims = claim_set(claim(1, "who built the lighthouse", "the lighthouse was not built"))
    evidence = await search_evidence(FakeLLM(reply()), cfg, claims, search=search, fetcher=fetcher)
    assert isinstance(evidence, ClaimEvidence)
    assert list(evidence) == [1] and len(evidence) == 1
    neutral = evidence[1].neutral
    opposite = evidence[1].opposite
    assert neutral.query == "who built the lighthouse" and neutral.ok and not neutral.failed
    assert neutral.url == "https://news.example/story?a=1"
    assert neutral.snippet == "About the bridge"
    assert neutral.results[0].query == neutral.query and neutral.results[0].ok
    assert opposite.query == "the lighthouse was not built" and opposite.ok
    assert opposite.url and opposite.snippet
    assert world.queries == [neutral.query, opposite.query]


async def test_a_failed_query_does_not_block_the_other_or_other_claims():
    world = World()
    world.search_replies = [b"not json", DEFAULT_RESULTS, b"not json", DEFAULT_RESULTS]
    cfg, _store, _clock, search, fetcher = services(world)
    claims = claim_set(
        claim(1, "query one neutral", "query one opposite"),
        claim(2, "query two neutral", "query two opposite"),
    )
    evidence = await search_evidence(FakeLLM(reply()), cfg, claims, search=search, fetcher=fetcher)
    assert list(evidence) == [1, 2]
    first, second = evidence[1], evidence[2]
    assert (
        first.neutral.ok is False
        and first.neutral.failed
        and first.neutral.reason == "search_failed"
    )
    assert (
        first.neutral.results[0].ok is False
        and first.neutral.results[0].query == first.neutral.query
    )
    assert first.opposite.ok is True and first.opposite.url and first.opposite.snippet
    assert second.neutral.ok is False and second.neutral.failed
    assert second.opposite.ok is True and second.opposite.url and second.opposite.snippet
    assert world.queries == [
        "query one neutral",
        "query one opposite",
        "query two neutral",
        "query two opposite",
    ]


async def test_a_failed_search_records_the_claim_query_not_the_folded_tool_query():
    world = World()
    cfg, _store, _clock, search, fetcher = services(world)
    cfg.researchmode.query_max_chars = 10
    world.search_replies = [b"not json", b"not json"]
    claims = claim_set(claim(1, "Who   built the bridge today?", "It was not built"))
    evidence = await search_evidence(FakeLLM(reply()), cfg, claims, search=search, fetcher=fetcher)
    assert evidence[1].neutral.query == "Who   built the bridge today?"
    assert evidence[1].neutral.results[0].query == "Who   built the bridge today?"
    assert evidence[1].opposite.query == "It was not built"
    assert evidence[1].opposite.results[0].query == "It was not built"


async def test_injecting_only_the_fetcher_gives_the_default_search_its_transport_resolver_and_clock(
    monkeypatch,
):
    world = World()
    cfg, _store, clock, _search, fetcher = services(world)
    made = []
    real = challenge.SearchService

    def factory(cfg_arg, store_arg, **kw):
        service = real(cfg_arg, store_arg, **kw)
        made.append(service)
        return service

    monkeypatch.setattr(challenge, "SearchService", factory)
    claims = claim_set(claim(1, "who built the lighthouse", "the lighthouse was not built"))
    evidence = await search_evidence(FakeLLM(reply()), cfg, claims, fetcher=fetcher)
    assert made and made[0].clock is clock
    assert made[0].transport is world.transport
    assert made[0].resolver == world.resolver
    assert evidence[1].neutral.ok and evidence[1].opposite.ok
    assert world.queries == ["who built the lighthouse", "the lighthouse was not built"]


async def test_the_three_argument_call_uses_the_research_services_and_no_model(monkeypatch):
    world = World()
    cfg = make_cfg()
    monkeypatch.setattr(
        challenge,
        "SearchService",
        lambda cfg, store, **kw: SearchService(
            cfg, store, transport=world.transport, resolver=world.resolver
        ),
    )
    monkeypatch.setattr(
        challenge,
        "PageFetcher",
        lambda cfg, store, **kw: PageFetcher(
            cfg, store, transport=world.transport, resolver=world.resolver
        ),
    )
    llm = FakeLLM(reply())
    claims = claim_set(claim(1, "who built it", "it was not built"))
    evidence = await search_evidence(llm, cfg, claims)
    assert evidence[1].neutral.ok and evidence[1].opposite.ok
    assert llm.calls == 0


async def test_the_top_hit_page_is_read_through_the_fetch_tool():
    world = World()
    world.add_page(
        "news.example/story",
        "the lighthouse was built in 1882 by the harbour board " * 12,
        content_type="text/plain",
    )
    cfg, _store, _clock, search, fetcher = services(world)
    claims = claim_set(claim(1, "who built the lighthouse", "the lighthouse was not built"))
    evidence = await search_evidence(FakeLLM(reply()), cfg, claims, search=search, fetcher=fetcher)
    assert evidence[1].neutral.ok and evidence[1].neutral.page_text.startswith("the lighthouse")
    assert evidence[1].opposite.ok and evidence[1].opposite.page_text.startswith("the lighthouse")


def verdict_claim(claim_id: int = 1) -> Claim:
    return Claim(
        claim_id,
        "the lighthouse was built in 1882",
        4.0,
        None,
        ("who built the lighthouse", "the lighthouse was not built"),
        False,
    )


def hit(query: str, snippet: str) -> EvidenceResult:
    return EvidenceResult(query=query, ok=True, url="https://example.test/hit", snippet=snippet)


def query_evidence(query: str, snippets: tuple[str, ...] = (), *, ok: bool = True) -> QueryEvidence:
    if not ok:
        failed = EvidenceResult(query=query, ok=False, reason="search_failed")
        return QueryEvidence(query=query, ok=False, results=(failed,), reason="search_failed")
    results = tuple(hit(query, snippet) for snippet in snippets)
    top = results[0] if results else EvidenceResult(query=query, ok=True)
    return QueryEvidence(query=query, ok=True, url=top.url, snippet=top.snippet, results=results)


def evidence_for(claim_id: int, neutral: QueryEvidence, opposite: QueryEvidence) -> ClaimResults:
    return ClaimResults(claim_id, neutral, opposite)


def test_confirmed_when_neutral_supports_and_opposite_fails_to_refute():
    claim = verdict_claim()
    evidence = evidence_for(
        1,
        query_evidence(
            claim.queries[0],
            (
                "The lighthouse was built in 1882 by the harbour board.",
                "Harbour records say the lighthouse was built in 1882.",
            ),
        ),
        query_evidence(claim.queries[1], ("A bridge spans the river nearby.",)),
    )
    verdict = rule_verdict(claim, evidence)
    assert verdict.claim_id == 1
    assert verdict.verdict == "confirmed"
    assert 0.0 <= verdict.confidence <= 1.0 and verdict.confidence > 0.5
    assert verdict.summary


def test_refuted_when_opposite_results_clearly_contradict():
    claim = verdict_claim()
    evidence = evidence_for(
        1,
        query_evidence(claim.queries[0], (), ok=False),
        query_evidence(
            claim.queries[1],
            (
                "No lighthouse was built in 1882; the harbour board built a pier.",
                "Records show the lighthouse was built in 1882 was false.",
            ),
        ),
    )
    verdict = rule_verdict(claim, evidence)
    assert verdict.verdict == "refuted"
    assert verdict.confidence > 0.5 and verdict.confidence <= 1.0
    assert verdict.summary


def test_mixed_when_both_sides_have_strong_supporting_results():
    claim = verdict_claim()
    evidence = evidence_for(
        1,
        query_evidence(
            claim.queries[0], ("The lighthouse was built in 1882 by the harbour board.",)
        ),
        query_evidence(
            claim.queries[1], ("The lighthouse was built in 1882 is disputed by records.",)
        ),
    )
    verdict = rule_verdict(claim, evidence)
    assert verdict.verdict == "mixed"
    assert 0.0 <= verdict.confidence < 0.6
    assert verdict.summary


def test_insufficient_when_all_searches_fail_or_return_no_snippets():
    claim = verdict_claim()
    failed = evidence_for(
        1,
        query_evidence(claim.queries[0], ok=False),
        query_evidence(claim.queries[1], ok=False),
    )
    assert rule_verdict(claim, failed).verdict == "insufficient"
    assert rule_verdict(claim, failed).confidence == 0.0

    empty = evidence_for(
        1,
        query_evidence(claim.queries[0], ("",)),
        query_evidence(claim.queries[1]),
    )
    verdict = rule_verdict(claim, empty)
    assert verdict.verdict == "insufficient"
    assert 0.0 <= verdict.confidence <= 1.0


def test_confidence_is_higher_when_more_results_agree_and_lower_when_sparse_or_contradictory():
    claim = verdict_claim()
    one = evidence_for(
        1,
        query_evidence(claim.queries[0], ("The lighthouse was built in 1882.",)),
        query_evidence(claim.queries[1], ("A bridge spans the river.",)),
    )
    three = evidence_for(
        1,
        query_evidence(
            claim.queries[0],
            (
                "The lighthouse was built in 1882.",
                "Harbour records say the lighthouse was built in 1882.",
                "The lighthouse was built in 1882 by the board.",
            ),
        ),
        query_evidence(claim.queries[1], ("A bridge spans the river.",)),
    )
    sparse = rule_verdict(claim, one)
    rich = rule_verdict(claim, three)
    assert rich.confidence > sparse.confidence

    mixed = evidence_for(
        1,
        query_evidence(claim.queries[0], ("The lighthouse was built in 1882.",)),
        query_evidence(claim.queries[1], ("The lighthouse was built in 1882 is disputed.",)),
    )
    assert rule_verdict(claim, mixed).confidence < sparse.confidence


def test_rule_verdict_carries_the_claim_text_and_both_sides_snippets():
    claim = verdict_claim()
    evidence = evidence_for(
        1,
        query_evidence(
            claim.queries[0], ("The lighthouse was built in 1882 by the harbour board.",)
        ),
        query_evidence(claim.queries[1], ("A bridge spans the river nearby.",)),
    )
    verdict = rule_verdict(claim, evidence)
    assert verdict.claim_text == claim.text
    assert verdict.neutral_snippets == ("The lighthouse was built in 1882 by the harbour board.",)
    assert verdict.opposite_snippets == ("A bridge spans the river nearby.",)


def test_the_article_has_a_title_heading_and_an_overall_summary():
    verdicts = [
        Verdict(1, "confirmed", 0.65, "supported", "the lighthouse was built in 1882"),
        Verdict(2, "confirmed", 0.55, "supported", "the tower stands 62 metres"),
        Verdict(3, "confirmed", 0.55, "supported", "the harbour board built it"),
        Verdict(4, "refuted", 0.55, "contradicted", "the lighthouse is older than 1882"),
        Verdict(5, "insufficient", 0.1, "no matching snippets", "the paint lasts a decade"),
    ]
    article = render_article(TITLE, CHANNEL, None, verdicts)
    assert article.startswith(f"# {TITLE}")
    assert f"Channel: {CHANNEL}" in article
    assert "3 of 5 claims confirmed" in article


def test_each_claim_section_shows_text_label_confidence_and_both_sides_snippets():
    verdicts = [
        Verdict(
            1,
            "confirmed",
            0.55,
            "one neutral result supports it",
            "the lighthouse was built in 1882",
            ("The lighthouse was built in 1882 by the harbour board.",),
            ("A bridge spans the river nearby.",),
        ),
        Verdict(
            2,
            "refuted",
            0.55,
            "one opposite result contradicts it",
            "the tower is 40 metres tall",
            ("A page about lighthouses.",),
            ("The tower is 40 metres tall is false.",),
        ),
    ]
    article = render_article(TITLE, CHANNEL, "the lighthouse was built in 1882", verdicts)
    assert "Statement: the lighthouse was built in 1882" in article
    for verdict in verdicts:
        assert verdict.claim_text in article
        assert f"**Verdict:** {verdict.verdict.title()}" in article
        assert f"**Confidence:** {round(verdict.confidence * 100)}%" in article
        for snippet in verdict.neutral_snippets + verdict.opposite_snippets:
            assert snippet in article


def test_a_claim_section_carries_its_text_even_when_the_verdict_has_none():
    article = render_article(
        TITLE,
        CHANNEL,
        None,
        [Verdict(1, "insufficient", 0.0, "no matching snippets")],
    )
    section = article.split("## Claims that could not be checked", 1)[0]
    assert "**Claim:** Claim 1" in section
    assert "**Claim:** " not in section.replace("**Claim:** Claim 1", "")


def test_the_verdict_label_is_title_cased():
    verdicts = [
        Verdict(1, "confirmed", 0.55, "supported"),
        Verdict(2, "refuted", 0.55, "contradicted"),
        Verdict(3, "mixed", 0.4, "both sides bear on it"),
        Verdict(4, "insufficient", 0.1, "no matching snippets"),
    ]
    article = render_article(TITLE, CHANNEL, None, verdicts)
    for kind in ("confirmed", "refuted", "mixed", "insufficient"):
        assert f"**Verdict:** {kind.title()}" in article
        assert f"**Verdict:** {kind}\n" not in article


def test_unchecked_claims_are_listed_in_a_closing_section():
    verdicts = [
        Verdict(1, "confirmed", 0.55, "supported", "the lighthouse was built in 1882"),
        Verdict(2, "insufficient", 0.0, "both searches failed", "the tower stands 62 metres"),
        Verdict(3, "mixed", 0.4, "both sides bear on it", "the paint lasts a decade"),
    ]
    article = render_article(TITLE, CHANNEL, None, verdicts)
    closing = article.split("## Claims that could not be checked", 1)[1]
    assert "the tower stands 62 metres" in closing
    assert "the lighthouse was built in 1882" not in closing
    assert "the paint lasts a decade" not in closing


def test_the_article_is_deterministic_and_calls_no_model_or_network():
    verdicts = [
        Verdict(
            1,
            "confirmed",
            0.65,
            "supported",
            "the lighthouse was built in 1882",
            ("The lighthouse was built in 1882.",),
            ("A bridge spans the river.",),
        ),
    ]
    first = render_article(TITLE, CHANNEL, None, verdicts)
    second = render_article(TITLE, CHANNEL, None, verdicts)
    assert first == second
    assert (
        render_article(TITLE, CHANNEL, None, [])
        == "# The old lighthouse\nChannel: Harbour Stories\n\n0 of 0 claims confirmed\nRefuted: 0, mixed: 0, not checked: 0\n\n## Claims that could not be checked\nAll claims were checked."
    )


def challenge_app(monkeypatch, tasks: ChallengeTasks | None = None):
    """A FastAPI app with the challenge routes and fake dependencies: no network, no model."""
    cfg = make_cfg()
    svc = SimpleNamespace(
        cfg=cfg,
        llm=FakeLLM(reply()),
        db=Database(":memory:"),
    )

    async def current_user():
        return SimpleNamespace(name="owner")

    deps = SimpleNamespace(svc=svc, current_user=current_user)
    app = FastAPI()
    store = tasks if tasks is not None else ChallengeTasks()
    install_challenge_routes(app, deps, tasks=store, search=object(), fetcher=object())
    return app, store


async def poll_status(client: httpx.AsyncClient, task_id: str, wanted: str) -> dict[str, Any]:
    for _ in range(100):
        res = await client.get(f"/challenge/{task_id}")
        assert res.status_code == 200
        body = res.json()
        if body["status"] == wanted:
            return body
        await asyncio.sleep(0)
    raise AssertionError(f"task {task_id} never reached {wanted}")


async def test_post_challenge_runs_the_pipeline_in_order_and_get_returns_the_article(monkeypatch):
    order: list[str] = []
    claims = claim_set(claim(1, "q1", "q2"))
    gate = asyncio.Event()

    async def fake_extract(llm, cfg, *, transcript, title, channel, statement=None):
        assert (transcript, title, channel, statement) == (
            TRANSCRIPT,
            TITLE,
            CHANNEL,
            "the moon is made of cheese",
        )
        order.append("extract_claims")
        await gate.wait()
        return claims

    async def fake_search(llm, cfg, claims_arg, *, search=None, fetcher=None):
        assert claims_arg is claims
        order.append("search_evidence")
        return ClaimEvidence(
            {
                1: ClaimResults(
                    1,
                    query_evidence("q1", ("The lighthouse was built in 1882.",)),
                    query_evidence("q2", ("A bridge spans the river.",)),
                )
            }
        )

    def fake_rule(c, ev):
        order.append("rule_verdict")
        assert ev.claim_id == c.id
        return Verdict(
            1,
            "confirmed",
            0.55,
            "supported",
            c.text,
            ("The lighthouse was built in 1882.",),
            ("A bridge spans the river.",),
        )

    def fake_render(title, channel, statement, verdicts):
        order.append("render_article")
        assert statement == "the moon is made of cheese"
        assert len(verdicts) == 1 and verdicts[0].verdict == "confirmed"
        return f"# {title}\nChannel: {channel}\n{verdicts[0].claim_text}"

    monkeypatch.setattr(challenge, "extract_claims", fake_extract)
    monkeypatch.setattr(challenge, "search_evidence", fake_search)
    monkeypatch.setattr(challenge, "rule_verdict", fake_rule)
    monkeypatch.setattr(challenge, "render_article", fake_render)

    app, _tasks = challenge_app(monkeypatch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://utubot"
    ) as client:
        res = await client.post(
            "/challenge",
            json={
                "video_id": "abc123def45",
                "title": TITLE,
                "channel": CHANNEL,
                "transcript": TRANSCRIPT,
                "statement": "the moon is made of cheese",
            },
        )
        assert res.status_code == 202
        task_id = res.json()["task_id"]
        running = await poll_status(client, task_id, "running")
        assert running == {"task_id": task_id, "status": "running"}
        gate.set()
        done = await poll_status(client, task_id, "done")
        assert done["task_id"] == task_id and done["status"] == "done"
        assert done["article"] == f"# {TITLE}\nChannel: {CHANNEL}\nfact 1"
        assert done["verdicts"] == [
            {
                "claim_id": 1,
                "verdict": "confirmed",
                "confidence": 0.55,
                "summary": "supported",
                "claim_text": "fact 1",
                "neutral_snippets": ["The lighthouse was built in 1882."],
                "opposite_snippets": ["A bridge spans the river."],
            }
        ]
        assert order == [
            "extract_claims",
            "search_evidence",
            "rule_verdict",
            "render_article",
        ]


def stage_fakes(stage: str):
    claims = claim_set(claim(1, "q1", "q2"))

    async def extract(llm, cfg, *, transcript, title, channel, statement=None):
        if stage == "extract_claims":
            raise RuntimeError("stage failed")
        return claims

    async def search(llm, cfg, claims_arg, *, search=None, fetcher=None):
        if stage == "search_evidence":
            raise RuntimeError("stage failed")
        return ClaimEvidence(
            {
                1: ClaimResults(
                    1,
                    query_evidence("q1", ("The lighthouse was built in 1882.",)),
                    query_evidence("q2", ("A bridge spans the river.",)),
                )
            }
        )

    def rule(c, ev):
        if stage == "rule_verdict":
            raise RuntimeError("stage failed")
        return Verdict(
            1,
            "confirmed",
            0.55,
            "supported",
            c.text,
            ("The lighthouse was built in 1882.",),
            ("A bridge spans the river.",),
        )

    def render(title, channel, statement, verdicts):
        if stage == "render_article":
            raise RuntimeError("stage failed")
        return f"# {title}\nChannel: {channel}"

    return extract, search, rule, render


@pytest.mark.parametrize(
    "stage", ["extract_claims", "search_evidence", "rule_verdict", "render_article"]
)
async def test_a_stage_failure_sets_error_with_a_message(monkeypatch, stage):
    extract, search, rule, render = stage_fakes(stage)
    monkeypatch.setattr(challenge, "extract_claims", extract)
    monkeypatch.setattr(challenge, "search_evidence", search)
    monkeypatch.setattr(challenge, "rule_verdict", rule)
    monkeypatch.setattr(challenge, "render_article", render)

    app, _tasks = challenge_app(monkeypatch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://utubot"
    ) as client:
        res = await client.post(
            "/challenge",
            json={
                "video_id": "abc123def45",
                "title": TITLE,
                "channel": CHANNEL,
                "transcript": TRANSCRIPT,
            },
        )
        assert res.status_code == 202
        body = await poll_status(client, res.json()["task_id"], "error")
        assert isinstance(body["message"], str) and body["message"]
        assert "article" not in body and "verdicts" not in body


async def test_get_challenge_reports_pending_and_refuses_other_users_or_unknown_tasks(
    monkeypatch,
):
    app, tasks = challenge_app(monkeypatch)
    pending = tasks.create("owner")
    foreign = tasks.create("partner")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://utubot"
    ) as client:
        res = await client.get(f"/challenge/{pending}")
        assert res.status_code == 200
        assert res.json() == {"task_id": pending, "status": "pending"}
        assert (await client.get(f"/challenge/{foreign}")).status_code == 404
        assert (await client.get("/challenge/missing")).status_code == 404


async def test_post_challenge_refuses_bad_bodies(monkeypatch):
    app, _tasks = challenge_app(monkeypatch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://utubot"
    ) as client:
        for body in (
            {},
            {"video_id": "abc123def45", "title": TITLE, "channel": CHANNEL},
            {"video_id": "short", "title": TITLE, "channel": CHANNEL, "transcript": TRANSCRIPT},
            {
                "video_id": "abc123def45",
                "title": TITLE,
                "channel": CHANNEL,
                "transcript": TRANSCRIPT,
                "statement": 4,
            },
        ):
            res = await client.post("/challenge", json=body)
            assert res.status_code == 400


def test_validate_input_rejects_long_transcript_statement_and_empty_title():
    cfg = Config()
    validate_input(
        cfg,
        transcript="a" * 50_000,
        title=TITLE,
        channel=CHANNEL,
        statement="s" * 2_000,
    )
    with pytest.raises(ValueError, match="transcript"):
        validate_input(cfg, transcript="a" * 50_001, title=TITLE, channel=CHANNEL)
    with pytest.raises(ValueError, match="statement"):
        validate_input(
            cfg, transcript=TRANSCRIPT, title=TITLE, channel=CHANNEL, statement="s" * 2_001
        )
    with pytest.raises(ValueError, match="title"):
        validate_input(cfg, transcript=TRANSCRIPT, title="   ", channel=CHANNEL)


def test_validate_input_maximums_are_configurable():
    cfg = Config()
    cfg.research.challenge_transcript_max_chars = 10
    cfg.research.challenge_statement_max_chars = 5
    validate_input(cfg, transcript="a" * 10, title=TITLE, channel=CHANNEL, statement="s" * 5)
    with pytest.raises(ValueError, match="transcript"):
        validate_input(cfg, transcript="a" * 11, title=TITLE, channel=CHANNEL)
    with pytest.raises(ValueError, match="statement"):
        validate_input(cfg, transcript="t", title=TITLE, channel=CHANNEL, statement="s" * 6)


def test_sanitize_article_strips_raw_html_tags():
    raw = (
        "# Title\n<b>bold</b> <script>alert(1)</script>\n"
        '<img src="x" onerror="evil()">\n<!-- hidden -->\nplain'
    )
    clean = sanitize_article(raw)
    assert "<" not in clean and ">" not in clean
    assert "bold" in clean and "alert(1)" in clean and "plain" in clean
    assert "hidden" not in clean


def test_render_article_strips_raw_html_tags():
    verdicts = [
        Verdict(
            1,
            "confirmed",
            0.55,
            "supported",
            "<b>the lighthouse was built in 1882</b>",
            ("<script>evil()</script> snippet",),
            (),
        )
    ]
    article = render_article("<i>Title</i>", CHANNEL, "<script>said()</script>", verdicts)
    assert "<" not in article and ">" not in article
    assert "Title" in article and "the lighthouse was built in 1882" in article


async def test_post_challenge_rejects_invalid_input_with_422_and_starts_no_task(monkeypatch):
    app, tasks = challenge_app(monkeypatch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://utubot"
    ) as client:
        for body, detail in (
            (
                {
                    "video_id": "abc123def45",
                    "title": TITLE,
                    "channel": CHANNEL,
                    "transcript": "a" * 50_001,
                },
                "transcript",
            ),
            (
                {
                    "video_id": "abc123def45",
                    "title": TITLE,
                    "channel": CHANNEL,
                    "transcript": TRANSCRIPT,
                    "statement": "s" * 2_001,
                },
                "statement",
            ),
            (
                {
                    "video_id": "abc123def45",
                    "title": "   ",
                    "channel": CHANNEL,
                    "transcript": TRANSCRIPT,
                },
                "title",
            ),
        ):
            res = await client.post("/challenge", json=body)
            assert res.status_code == 422
            assert detail in res.json()["detail"]
        assert tasks.tasks == {} and not tasks._runners


async def test_post_challenge_rate_limits_the_same_video_until_the_cooldown_expires(monkeypatch):
    now = [0.0]
    tasks = ChallengeTasks(clock=lambda: now[0])
    app, tasks = challenge_app(monkeypatch, tasks=tasks)
    body = {
        "video_id": "abc123def45",
        "title": TITLE,
        "channel": CHANNEL,
        "transcript": TRANSCRIPT,
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://utubot"
    ) as client:
        first = await client.post("/challenge", json=body)
        assert first.status_code == 202
        await poll_status(client, first.json()["task_id"], "done")
        now[0] = 30.0
        second = await client.post("/challenge", json=body)
        assert second.status_code == 429
        assert second.json()["detail"]
        assert len(tasks.tasks) == 1
        other = dict(body, video_id="xyz987uvw65")
        assert (await client.post("/challenge", json=other)).status_code == 202
        now[0] = 61.0
        assert (await client.post("/challenge", json=body)).status_code == 202


async def test_post_challenge_sanitizes_the_article_before_it_is_stored(monkeypatch):
    def fake_render(title, channel, statement, verdicts):
        return f"# {title}\n<img src=x onerror=evil()>\n<script>alert(1)</script>"

    monkeypatch.setattr(challenge, "render_article", fake_render)
    app, _tasks = challenge_app(monkeypatch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://utubot"
    ) as client:
        res = await client.post(
            "/challenge",
            json={
                "video_id": "abc123def45",
                "title": "<b>Title</b>",
                "channel": CHANNEL,
                "transcript": TRANSCRIPT,
            },
        )
        assert res.status_code == 202
        done = await poll_status(client, res.json()["task_id"], "done")
        assert "<" not in done["article"] and ">" not in done["article"]
        assert "Title" in done["article"] and "alert(1)" in done["article"]
