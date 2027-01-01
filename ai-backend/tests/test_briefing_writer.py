"""The briefing writer (G3): a subject, its public pages read, one writer call on the `briefing` task, the document
checked and stored. A stubbed model and the research mode's fake web (no network). The live-model check is
`scripts/briefing_live.py`, run by the owner by hand."""

from __future__ import annotations

import copy

import pytest

from tests.conftest import anon_client
from tests.researchmode_world import World, make_cfg, services
from utubot.briefing import MODES, BriefingStore, problems
from utubot.briefing_assets import StoredAsset
from utubot.briefing_writer import (
    BadRequest,
    BriefingFailed,
    BriefingWriter,
    valid_language,
    valid_subject,
)
from utubot.config import BriefingConfig, Config
from utubot.db import Database
from utubot.llm import LLMError

PAGE_URL = "https://news.example/harbour"
WIKI_URL = "https://wiki.example/bridge"
SUBJECT = "Harbour bridge"
BODY = (
    "The harbour bridge opened in 1932 and spans 503 metres across the harbour. "
    "Its steel arch was built by teams of workers over several years. "
) * 8


def page_doc(count: int) -> list[dict]:
    pages = [
        {
            "type": "cover",
            "animation": "ken-burns",
            "title": "Harbour bridge",
            "subtitle": "A short history",
        },
        {"type": "text", "animation": "fade", "title": "Opening", "body": "It opened in 1932 [1]."},
    ]
    while len(pages) < count - 1:
        pages.append(
            {
                "type": "numbers",
                "animation": "count-up",
                "title": "Facts",
                "items": [{"value": "503", "label": "metres"}],
            }
        )
    pages.append({"type": "sources", "animation": "fade", "title": "Sources"})
    return pages[:count]


def good_reply(mode: str = "quick") -> dict:
    return {"title": "Harbour bridge", "pages": page_doc(MODES[mode])}


class ScriptedModel:
    """Answers the query plan (`summary` task) and each writer call (`briefing` task) in order; the last reply repeats."""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.plan: object = {"queries": ["harbour bridge history"]}
        self.replies: list = [good_reply()]
        self.calls: list[dict] = []

    async def chat_json(self, task, messages, **kwargs):
        self.calls.append({"task": task, "messages": messages, **kwargs})
        if task is self.cfg.llm.summary:
            return copy.deepcopy(self.plan)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, BaseException):
            raise reply
        return copy.deepcopy(reply)


class ModelAdapter:
    def __init__(self, model: ScriptedModel) -> None:
        self.model = model

    async def chat_json(self, task, messages, **kwargs):
        return await self.model.chat_json(task, messages, **kwargs)


@pytest.fixture
def web() -> World:
    world = World(
        results=[
            {"url": PAGE_URL, "title": "The story", "content": "bridge", "score": 9},
            {"url": WIKI_URL, "title": "Bridge wiki", "content": "bridge", "score": 5},
        ]
    )
    world.add_page(
        "news.example/harbour",
        f"<html><head><title>The harbour story</title></head><body><article><p>{BODY}</p></article></body></html>",
    )
    world.add_page(
        "wiki.example/bridge",
        f"<html><head><title>Bridge wiki</title></head><body><article><p>{BODY}</p></article></body></html>",
    )
    return world


def build(
    web: World, *, replies: list | None = None, pictures=None, **briefing
) -> tuple[BriefingWriter, ScriptedModel]:
    cfg = make_cfg()
    cfg.briefing = BriefingConfig(**briefing)
    _, _, clock, search, fetcher = services(web, cfg)
    store = BriefingStore(cfg.briefing, Database(":memory:"), clock=lambda: 1_800_000_000.0)
    model = ScriptedModel(cfg)
    if replies is not None:
        model.replies = replies
    writer = BriefingWriter(cfg, ModelAdapter(model), store, search, fetcher, pictures=pictures)
    return writer, model


async def test_a_subject_is_written_and_stored_with_cited_pages(web):
    writer, _ = build(web)
    doc = await writer.write("owner", SUBJECT, "en", "quick")
    assert problems(doc) == []
    assert doc["subject"] == SUBJECT
    assert doc["private"] is False
    assert len(doc["pages"]) == MODES["quick"]
    assert {s["url"] for s in doc["sources"]} == {PAGE_URL, WIKI_URL}
    assert writer.store.get("owner", doc["id"]) == doc


async def test_the_writer_gets_the_read_pages_as_numbered_sources(web):
    writer, model = build(web)
    await writer.write("owner", SUBJECT, "en", "quick")
    user = model.calls[-1]["messages"][1]["content"]
    assert "[1] The harbour story" in user
    assert "[2] Bridge wiki" in user
    assert "harbour bridge opened in 1932" in user


async def test_the_plan_uses_the_summary_task_and_the_writer_the_briefing_task(web):
    writer, model = build(web)
    await writer.write("owner", SUBJECT, "en", "quick")
    assert model.calls[0]["task"] is model.cfg.llm.summary
    assert model.calls[-1]["task"] is model.cfg.llm.briefing


async def test_the_writer_call_gets_the_configured_deadline(web):
    writer, model = build(web, write_deadline_s=123.0)
    await writer.write("owner", SUBJECT, "en", "quick")
    assert model.calls[-1]["deadline_s"] == 123.0


async def test_the_briefing_task_is_a_heavy_alias_feature(example_config):
    cfg = Config()
    assert cfg.llm.briefing.model == "heavy"
    assert cfg.llm.briefing.feature == "briefing"
    assert example_config.llm.briefing.model == "heavy"
    assert example_config.llm.briefing.feature == "briefing"
    assert "briefing" in __import__("utubot.config", fromlist=["FEATURE_KEYS"]).FEATURE_KEYS


async def test_a_mode_sets_the_page_count(web):
    writer, model = build(web, replies=[good_reply("accurate")])
    doc = await writer.write("owner", SUBJECT, "en", "accurate")
    assert len(doc["pages"]) == MODES["accurate"]


async def test_a_wrong_page_count_gets_one_repair_call_that_names_the_problem(web):
    writer, model = build(
        web, replies=[{"title": "Harbour bridge", "pages": page_doc(3)}, good_reply()]
    )
    doc = await writer.write("owner", SUBJECT, "en", "quick")
    assert len(doc["pages"]) == MODES["quick"]
    repair = model.calls[-1]["messages"]
    assert any(
        "pages: a quick briefing has 5 pages" in m["content"] for m in repair if m["role"] == "user"
    )


async def test_a_briefing_that_stays_invalid_is_refused_and_not_stored(web):
    writer, _ = build(web, replies=[{"title": "Harbour bridge", "pages": page_doc(3)}])
    with pytest.raises(BriefingFailed, match="did not pass the check"):
        await writer.write("owner", SUBJECT, "en", "quick")
    assert writer.store.list("owner") == []


async def test_a_reply_that_is_not_an_object_is_refused(web):
    writer, _ = build(web, replies=[["not", "an", "object"]])
    with pytest.raises(BriefingFailed, match="did not pass the check"):
        await writer.write("owner", SUBJECT, "en", "quick")


async def test_a_model_error_is_a_plain_refusal_without_the_upstream_text(web):
    writer, _ = build(web, replies=[LLMError("upstream secret detail")])
    with pytest.raises(BriefingFailed) as info:
        await writer.write("owner", SUBJECT, "en", "quick")
    assert str(info.value) == "the writer did not answer"


async def test_no_readable_page_is_refused_before_the_writer_runs(web):
    web.search_replies = [[]]
    writer, model = build(web)
    with pytest.raises(BriefingFailed, match="no pages could be read"):
        await writer.write("owner", SUBJECT, "en", "quick")
    assert all(call["task"] is model.cfg.llm.summary for call in model.calls)


async def test_research_mode_off_refuses_before_any_model_call(web):
    writer, model = build(web)
    model.cfg.researchmode.enabled = False
    with pytest.raises(BriefingFailed, match="researchmode"):
        await writer.write("owner", SUBJECT, "en", "quick")
    assert model.calls == []


async def test_the_briefing_id_is_made_by_the_server_not_the_model(web):
    reply = good_reply()
    reply["id"] = "model-chose-this"
    writer, _ = build(web, replies=[reply])
    doc = await writer.write("owner", SUBJECT, "en", "quick")
    assert doc["id"] != "model-chose-this"
    assert len(doc["id"]) == 16


async def test_a_long_subject_without_a_title_still_gives_a_valid_briefing(web):
    reply = good_reply()
    reply.pop("title")
    writer, _ = build(web, replies=[reply])
    doc = await writer.write("owner", "s" * 150, "en", "quick")
    assert len(doc["title"]) <= 120
    assert problems(doc) == []


async def test_a_reply_cannot_mark_the_briefing_private(web):
    reply = good_reply()
    reply["private"] = True
    writer, _ = build(web, replies=[reply])
    doc = await writer.write("owner", SUBJECT, "en", "quick")
    assert doc["private"] is False


def test_language_must_be_a_language_code():
    assert valid_language("en") == "en"
    assert valid_language("pt-BR") == "pt-BR"
    for bad in ("", "english please", "en US", None, 3):
        with pytest.raises(BadRequest):
            valid_language(bad)


def test_subject_is_trimmed_and_bounded():
    assert valid_subject("  bridges  ") == "bridges"
    for bad in ("", "   ", "x" * 201, None, 5, "<b>bridges</b>", "a <span>x</span>"):
        with pytest.raises(BadRequest):
            valid_subject(bad)


async def test_a_markup_hit_title_is_cleaned_before_storing():
    web = World(
        results=[
            {"url": PAGE_URL, "title": "<b>Harbour</b>", "content": "bridge", "score": 9},
        ]
    )
    web.add_page(
        "news.example/harbour",
        f"<html><body><article><p>{BODY}</p></article></body></html>",
    )
    writer, _ = build(web)
    doc = await writer.write("owner", SUBJECT, "en", "quick")
    assert problems(doc) == []
    assert doc["sources"][0]["title"] == "Harbour"


async def test_server_built_sources_are_bounded_and_bad_urls_skipped(web, monkeypatch):
    async def read(queries):
        long_host = "a" * 90 + ".example"
        return [
            {"number": 1, "url": PAGE_URL, "title": "  <b>Harbour</b>  ", "text": BODY},
            {"number": 2, "url": f"https://{long_host}/bridge", "title": "   ", "text": BODY},
            {
                "number": 3,
                "url": "https://news.example/" + "x" * 2100,
                "title": "Long",
                "text": BODY,
            },
        ]

    writer, _ = build(web, replies=[good_reply()])
    monkeypatch.setattr(writer, "_read", read)
    doc = await writer.write("owner", SUBJECT, "en", "quick")
    assert problems(doc) == []
    assert len(doc["sources"]) == 2
    assert doc["sources"][0]["title"] == "Harbour"
    assert doc["sources"][1]["title"] == "a" * 90 + ".example"
    assert doc["sources"][1]["site"] == "a" * 80
    assert all(len(s["url"]) <= 2000 for s in doc["sources"])


async def test_route_writes_stores_and_returns_the_id(env, monkeypatch):
    async def plan(subject, language):
        return ["harbour bridge"]

    async def read(queries):
        return [{"number": 1, "url": PAGE_URL, "title": "The story", "text": BODY}]

    async def ask(messages):
        return good_reply("accurate")

    monkeypatch.setattr(env.svc.briefing_writer, "_plan", plan)
    monkeypatch.setattr(env.svc.briefing_writer, "_read", read)
    monkeypatch.setattr(env.svc.briefing_writer, "_ask", ask)
    monkeypatch.setattr(env.svc.cfg.researchmode, "enabled", True)
    monkeypatch.setattr(env.svc.cfg.researchmode.search, "url", "http://searx.example/search")
    posted = await env.client.post("/v1/me/briefings", json={"subject": SUBJECT, "language": "en"})
    assert posted.status_code == 201, posted.text
    body = posted.json()
    assert body["mode"] == "accurate"
    assert body["page_count"] == MODES["accurate"]
    got = await env.client.get(f"/v1/me/briefings/{body['id']}")
    assert got.status_code == 200
    assert problems(got.json()) == []


async def test_route_refuses_a_body_that_is_not_json(env):
    posted = await env.client.post(
        "/v1/me/briefings", content=b"nope", headers={"content-type": "application/json"}
    )
    assert posted.status_code == 400


async def test_route_refuses_an_unknown_mode(env):
    posted = await env.client.post("/v1/me/briefings", json={"subject": SUBJECT, "mode": "epic"})
    assert posted.status_code == 400
    posted = await env.client.post("/v1/me/briefings", json={"subject": SUBJECT, "mode": ["quick"]})
    assert posted.status_code == 400
    posted = await env.client.post("/v1/me/briefings", json={"subject": SUBJECT, "mode": []})
    assert posted.status_code == 400
    posted = await env.client.post("/v1/me/briefings", json={"subject": SUBJECT, "mode": ""})
    assert posted.status_code == 400


async def test_route_refuses_a_non_string_language(env):
    posted = await env.client.post("/v1/me/briefings", json={"subject": SUBJECT, "language": []})
    assert posted.status_code == 400
    posted = await env.client.post("/v1/me/briefings", json={"subject": SUBJECT, "language": ""})
    assert posted.status_code == 400


async def test_route_refuses_a_missing_subject(env):
    posted = await env.client.post("/v1/me/briefings", json={"language": "en"})
    assert posted.status_code == 400
    posted = await env.client.post("/v1/me/briefings", json={"subject": "<b>bridges</b>"})
    assert posted.status_code == 400


async def test_route_is_refused_without_a_token(env):
    posted = await anon_client(env).post("/v1/me/briefings", json={"subject": SUBJECT})
    assert posted.status_code in (401, 403)


async def test_route_writer_failure_is_a_502_with_a_plain_reason(env, monkeypatch):
    async def fail(subject, language):
        raise BriefingFailed("no pages could be read for this subject")

    monkeypatch.setattr(env.svc.briefing_writer, "_plan", fail)
    monkeypatch.setattr(env.svc.cfg.researchmode, "enabled", True)
    monkeypatch.setattr(env.svc.cfg.researchmode.search, "url", "http://searx.example/search")
    posted = await env.client.post("/v1/me/briefings", json={"subject": SUBJECT})
    assert posted.status_code == 502
    assert "no pages could be read" in posted.text


class FakePictures:
    def __init__(self, stored: StoredAsset | None) -> None:
        self.stored = stored
        self.queries: list[tuple[str, str]] = []

    async def resolve(self, query: str, language: str = "en") -> StoredAsset | None:
        self.queries.append((query, language))
        if query == "harbour bridge photo":
            return self.stored
        return None


def media_reply(query: str = "harbour bridge photo") -> dict:
    return {
        "title": "Harbour bridge",
        "pages": [
            {"type": "cover", "animation": "fade", "title": "Harbour bridge"},
            {
                "type": "image",
                "animation": "ken-burns",
                "caption": "The bridge",
                "slots": [{"query": query, "alt": "The harbour bridge"}],
            },
            {"type": "text", "animation": "fade", "body": "It opened in 1932 [1]."},
            {
                "type": "numbers",
                "animation": "count-up",
                "title": "Facts",
                "items": [{"value": "503", "label": "metres"}],
            },
            {"type": "sources", "animation": "fade", "title": "Sources"},
        ],
    }


async def test_a_slot_query_is_resolved_and_its_asset_listed(web):
    stored = StoredAsset(
        id="asset-one",
        width=800,
        height=600,
        bytes=1234,
        origin="commons",
        credit="Jane Photographer",
        license="CC BY-SA 4.0",
        page_url="https://commons.example/wiki/File:Bridge.jpg",
    )
    pictures = FakePictures(stored)
    writer, _ = build(web, replies=[media_reply()], pictures=pictures)
    doc = await writer.write("owner", SUBJECT, "en", "quick")
    assert problems(doc) == []
    assert pictures.queries == [("harbour bridge photo", "en")]
    assert doc["assets"] == ["asset-one"]
    slot = doc["pages"][1]["slots"][0]
    assert slot["asset_id"] == "asset-one"
    assert slot["origin"] == "commons"
    assert slot["credit"] == "Jane Photographer"
    assert slot["license"] == "CC BY-SA 4.0"
    assert slot["alt"] == "The harbour bridge"


async def test_an_unresolved_slot_stays_valid_without_an_asset(web):
    writer, _ = build(web, replies=[media_reply("no picture found")], pictures=FakePictures(None))
    doc = await writer.write("owner", SUBJECT, "en", "quick")
    assert problems(doc) == []
    assert doc["assets"] == []
    slot = doc["pages"][1]["slots"][0]
    assert slot["asset_id"] is None
    assert slot["origin"] == "commons"
    assert slot["credit"] == "Wikimedia Commons"
    assert slot["license"] is None


async def test_the_writer_prompt_offers_image_and_gallery_pages_with_slot_queries(web):
    writer, model = build(web)
    await writer.write("owner", SUBJECT, "en", "quick")
    system = model.calls[-1]["messages"][0]["content"]
    assert "- image:" in system and "- gallery:" in system
    assert '"query"' in system and '"alt"' in system


async def test_the_post_route_fills_the_slots_and_lists_the_asset(env, monkeypatch):
    stored = StoredAsset(
        id="asset-one",
        width=800,
        height=600,
        bytes=1234,
        origin="commons",
        credit="Jane Photographer",
        license="CC BY-SA 4.0",
        page_url="https://commons.example/wiki/File:Bridge.jpg",
    )

    async def plan(subject, language):
        return ["harbour bridge"]

    async def read(queries):
        return [{"number": 1, "url": PAGE_URL, "title": "The story", "text": BODY}]

    async def ask(messages):
        return media_reply()

    async def resolve(query, language="en"):
        return stored

    monkeypatch.setattr(env.svc.briefing_writer, "_plan", plan)
    monkeypatch.setattr(env.svc.briefing_writer, "_read", read)
    monkeypatch.setattr(env.svc.briefing_writer, "_ask", ask)
    monkeypatch.setattr(env.svc.briefing_resolver, "resolve", resolve)
    monkeypatch.setattr(env.svc.cfg.researchmode, "enabled", True)
    monkeypatch.setattr(env.svc.cfg.researchmode.search, "url", "http://searx.example/search")
    posted = await env.client.post(
        "/v1/me/briefings", json={"subject": SUBJECT, "language": "en", "mode": "quick"}
    )
    assert posted.status_code == 201, posted.text
    got = await env.client.get(f"/v1/me/briefings/{posted.json()['id']}")
    assert got.status_code == 200
    doc = got.json()
    assert problems(doc) == []
    assert doc["assets"] == ["asset-one"]
    assert doc["pages"][1]["slots"][0]["asset_id"] == "asset-one"
