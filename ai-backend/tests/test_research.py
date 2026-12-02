"""Phone research: modes, the durable queue, the pipeline with mocked search, pages, vision and models, block validation,
the image proxy and the cache. No network: SearXNG and pages are an httpx mock transport, models are fakes."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from tests.conftest import OTHER_TOKEN, anon_client
from tests.test_screens import JPEG, PLAYER, tv
from utubot import research
from utubot.config import ResearchConfig
from utubot.research import (
    Found,
    Source,
    detect_mode,
    extract_page,
    resolve_mode,
    validate_answer,
    validate_document,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
PAGE_URL = "https://news.example/story"
OTHER_URL = "https://wiki.example/page"
IMG_URL = "https://img.example/a.png"
WIKI_THUMB = "https://upload.wikimedia.org/thumb/bridge.png"
WIKI_URL = "https://en.wikipedia.org/wiki/Bridge"
PUBLIC_IP = "93.184.216.34"
PAGE_HTML = (
    "<html><head><title>The story</title><meta property='og:image' content='/og.png'></head><body>"
    "<nav>Menu junk</nav><article><p>The bridge opened in 1932.</p><p>It spans 503 m.</p></article>"
    "<script>alert(1)</script></body></html>"
)

DOC = {
    "title": "The harbour bridge",
    "subtitle": "A short history",
    "hero_image": IMG_URL,
    "markdown": "The bridge opened in 1932 [1].\n\n## Key facts\n\n| Fact | Value |\n| --- | --- |\n"
    f"| Opened | 1932 |\n\n![The bridge]({IMG_URL})\n\n## Why it matters\n\nIt links two shores [1].",
}
PLAIN_DOC = {**DOC, "hero_image": "frame", "markdown": "A lead paragraph with no citations."}
GOOD = {
    "document": DOC,
    "spoken": "It is the harbour bridge, opened in 1932.",
    "blocks": [
        {"type": "text", "markdown": "The bridge opened in **1932** [1]."},
        {"type": "image", "url": IMG_URL, "caption": "The bridge", "source_url": PAGE_URL},
        {
            "type": "card",
            "title": "Harbour Bridge",
            "subtitle": "Sydney",
            "image": IMG_URL,
            "facts": [["Opened", "1932"]],
        },
        {"type": "links", "items": [{"title": "Story", "url": PAGE_URL}]},
    ],
}


async def _resolve(host, port):
    return [PUBLIC_IP]


class World:
    """Everything outside the process: the search engine, the pages, the images and the models."""

    def __init__(self, env, monkeypatch):
        self.requests: list[str] = []
        self.calls: list[tuple[str, str]] = []
        self.replies: list = [json.dumps(GOOD)]
        self.queries = ["bridge history"]
        self.plan_reply: str | None = None
        self.images = {IMG_URL: PNG, WIKI_THUMB: PNG}
        self.headers: dict[str, httpx.Headers] = {}
        self.search_results = None
        self.no_image_search = False
        self.speech: list[dict] = []
        self.plan_prompts: list[list[dict]] = []
        self.speech_codes: list[int] = []
        env.svc.research.speech_transport = httpx.MockTransport(self.handle_speech)
        env.svc.cfg.research.tts_enabled = True
        env.svc.cfg.research.tts_url = "http://tts.example:8789/v1"
        env.svc.cfg.research.tts_retry_wait_s = 0
        env.svc.cfg.research.tts_key_file = str(env.svc.cfg.data_dir / "tts.key")
        (env.svc.cfg.data_dir / "tts.key").write_text("secret-key\n")
        env.svc.cfg.research.search_url = "http://search.example:8080/search"
        env.svc.research.transport = httpx.MockTransport(self.handle)
        env.svc.research.resolver = _resolve
        monkeypatch.setattr(env.svc.research.llm, "chat", self.chat)

        async def frame(state):
            return JPEG

        monkeypatch.setattr(env.svc.research.frames, "frame", frame)

    def handle_speech(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.speech.append(
            {**body, "auth": request.headers.get("authorization"), "path": request.url.path}
        )
        code = self.speech_codes.pop(0) if self.speech_codes else 200
        return httpx.Response(code, content=b"MP3[" + body["input"].encode() + b"]")

    def handle(self, request: httpx.Request) -> httpx.Response:
        host = request.headers.get("host", request.url.host)
        url = f"{request.url.scheme}://{host}{request.url.raw_path.decode()}"
        self.requests.append(url)
        self.headers[url] = request.headers
        if host.endswith("wikipedia.org") and not request.headers.get("user-agent", "").startswith(
            "u-tubot/"
        ):
            return httpx.Response(403)
        if host == "en.wikipedia.org" and request.url.path == "/wiki/Bridge":
            return httpx.Response(
                200, text=PAGE_HTML, headers={"content-type": "text/html; charset=utf-8"}
            )
        if host == "en.wikipedia.org" and request.url.path == "/api/rest_v1/page/summary/Bridge":
            return httpx.Response(
                200,
                json={"thumbnail": {"source": WIKI_THUMB}, "originalimage": {"source": IMG_URL}},
            )
        if request.url.path == "/search":
            category = request.url.params.get("categories")
            if category == "images":
                results = (
                    []
                    if self.no_image_search
                    else [{"img_src": IMG_URL, "title": "Bridge", "url": PAGE_URL}]
                )
            elif self.search_results is not None:
                results = self.search_results
            else:
                results = [
                    {"url": PAGE_URL, "title": "Story", "content": "About the bridge"},
                    {"url": OTHER_URL, "title": "Wiki", "content": "More"},
                ]
            return httpx.Response(200, json={"results": results})
        if host == "news.example" and request.url.path == "/story":
            return httpx.Response(
                200, text=PAGE_HTML, headers={"content-type": "text/html; charset=utf-8"}
            )
        if host == "img.example" or host == "upload.wikimedia.org":
            return httpx.Response(
                200,
                content=self.images.get(url, b"not an image"),
                headers={"content-type": "image/png"},
            )
        return httpx.Response(404)

    async def chat(self, task, messages, **kwargs):
        system = messages[0]["content"]
        if system.startswith("You decide what web search"):
            kind = "plan"
            self.plan_prompts.append(messages)
            reply = self.plan_reply or json.dumps({"queries": self.queries})
        elif system.startswith("Answer the viewer's question about this picture"):
            kind = "vision"
            reply = "A suspension bridge at dusk."
        else:
            kind = "write"
            reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        self.calls.append((kind, json.dumps(kwargs.get("model"))))
        self.last_messages = messages
        return reply

    def kinds(self):
        return [k for k, _ in self.calls]


@pytest.fixture
def world(env, monkeypatch):
    return World(env, monkeypatch)


async def finished(env, task_id, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        view = (await env.client.get(f"/v1/me/research/{task_id}")).json()
        if view["status"] in ("done", "failed"):
            return view
        await asyncio.sleep(0.03)
    raise AssertionError(view)


async def ask(env, question="Who built this bridge?", mode="auto", **extra):
    res = await env.client.post(
        "/v1/me/research", json={"question": question, "mode": mode, **extra}
    )
    assert res.status_code == 202, res.text
    return res.json()


async def with_tv(env, state=PLAYER):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=state)


# ---- modes -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "question,mode,expected",
    [
        ("Who is this?", "auto", ("accurate", "Who is this?")),
        ("be quick, who is this?", "auto", ("quick", "who is this?")),
        ("Who is this, briefly", "auto", ("quick", "Who is this")),
        ("short answer: what is this place", "auto", ("quick", "what is this place")),
        ("Give it in one line where this is", "auto", ("quick", "Give it where this is")),
        ("hızlı söyle bu kim", "auto", ("quick", "söyle bu kim")),
        ("Bu kim kısaca", "auto", ("quick", "Bu kim")),
        ("HIZLI bu ne", "auto", ("quick", "bu ne")),
        ("be quick, who is this?", "accurate", ("accurate", "be quick, who is this?")),
        ("who is this", "quick", ("quick", "who is this")),
        ("a breakfast question", "auto", ("accurate", "a breakfast question")),
        ("Is Fast and Furious real?", "auto", ("accurate", "Is Fast and Furious real?")),
        ("The Quick and the Dead", "auto", ("accurate", "The Quick and the Dead")),
        ("Fast and Furious cast", "auto", ("accurate", "Fast and Furious cast")),
        ("hızlı ve öfkeli kim oynuyor", "auto", ("accurate", "hızlı ve öfkeli kim oynuyor")),
        ("who is this, quickly", "auto", ("quick", "who is this")),
        ("kısaca anlat bu ne", "auto", ("quick", "bu ne")),
        ("quick: where is this", "auto", ("quick", "where is this")),
        ("Is Fast and Furious real? be quick", "auto", ("quick", "Is Fast and Furious real?")),
    ],
)
def test_the_mode_comes_from_the_toggle_or_a_speed_cue(question, mode, expected):
    assert detect_mode(question, mode) == expected


async def test_an_empty_question_asks_what_am_i_seeing_and_a_bad_mode_is_refused(env, world):
    accepted = await ask(env, "  ")
    view = await finished(env, accepted["id"])
    assert view["question"] == research.DEFAULT_QUESTION and accepted["mode"] == "accurate"
    bad = await env.client.post("/v1/me/research", json={"question": "q", "mode": "turbo"})
    assert bad.status_code == 400
    env.cfg.research.question_max_chars = 5
    assert (
        await env.client.post("/v1/me/research", json={"question": "far too long"})
    ).status_code == 400


# ---- the pipeline ----------------------------------------------------------------------------


async def test_a_quick_question_searches_without_reading_pages_and_skips_vision(env, world):
    await with_tv(env)
    accepted = await ask(env, "be quick, how long is it?")
    assert accepted["mode"] == "quick"
    view = await finished(env, accepted["id"])
    assert view["status"] == "done" and view["question"] == "how long is it?"
    assert world.kinds() == ["plan", "write"]
    assert not any(r.startswith(PAGE_URL) for r in world.requests)
    assert [s["kind"] for s in view["steps"]] == ["context", "resolve", "search", "search", "write"]
    assert (
        view["steps"][0]["text"] == 'Asked: "be quick, how long is it?". On screen: A video'
        and view["screen"]["video_id"] == "abcdefghijk"
    )
    assert view["answer"]["spoken"].startswith("It is the harbour bridge")
    assert view["frame_url"] is None


async def test_an_accurate_question_looks_at_the_frame_reads_pages_and_cites_sources(env, world):
    await with_tv(env)
    world.queries = ["q1", "q2", "q3", "q4", "q5"]
    view = await finished(env, (await ask(env, "Who is this?"))["id"])
    assert world.kinds() == ["vision", "plan", "write"]
    searches = [r for r in world.requests if "/search" in r and "categories=general" in r]
    assert len(searches) == env.cfg.research.accurate_queries
    assert any(r == PAGE_URL for r in world.requests)
    kinds = [s["kind"] for s in view["steps"]]
    assert kinds[0] == "context" and "read" in kinds and kinds[-1] == "write"
    assert "The bridge opened in 1932." in world.last_messages[1]["content"]
    assert (
        "Menu junk" not in world.last_messages[1]["content"]
        and "alert(1)" not in world.last_messages[1]["content"]
    )
    blocks = view["answer"]["blocks"]
    assert [b["type"] for b in blocks] == ["text", "image", "card", "links"]
    assert blocks[1]["url"].startswith("/v1/me/research/image?u=https%3A%2F%2Fimg.example")
    assert blocks[2]["image"] == blocks[1]["url"]
    assert blocks[3]["items"][0] == {
        "title": "Story",
        "url": PAGE_URL,
        "site": "news.example",
        "snippet": "About the bridge",
    }
    assert view["frame_url"] == f"/v1/me/research/{view['id']}/frame"
    assert (await env.client.get(view["frame_url"])).content == JPEG


async def test_a_visual_quick_question_still_looks_at_the_picture(env, world):
    await with_tv(env)
    await finished(env, (await ask(env, "who is this? be quick"))["id"])
    assert "vision" in world.kinds()


async def test_each_mode_uses_its_configured_model(env, world):
    await with_tv(env)
    env.cfg.research.quick_model = "fast-alias"
    env.cfg.research.accurate_model = "smart-alias"
    env.cfg.research.vision_model = "eyes"
    await finished(env, (await ask(env, "be quick who is this"))["id"])
    await finished(env, (await ask(env, "who is that man"))["id"])
    models = [(k, json.loads(m)) for k, m in world.calls if k != "plan"]
    assert (
        ("write", "fast-alias") in models
        and ("write", "smart-alias") in models
        and ("vision", "eyes") in models
    )


async def test_no_tv_report_still_answers_from_the_question(env, world):
    view = await finished(env, (await ask(env, "be quick, capital of France?"))["id"])
    assert view["status"] == "done" and view["screen"] == {}
    assert "The TV has reported nothing" in view["steps"][0]["text"]


async def test_a_search_outage_still_gives_an_answer_from_the_context(env, world):
    await with_tv(env)
    world.handle = lambda request: httpx.Response(503)
    env.svc.research.transport = httpx.MockTransport(world.handle)
    world.replies = [
        json.dumps(
            {
                "spoken": "Cannot tell.",
                "blocks": [{"type": "text", "markdown": "The screen shows a video."}],
            }
        )
    ]
    view = await finished(env, (await ask(env, "quick: what is on?"))["id"])
    assert (
        view["status"] == "done"
        and view["answer"]["blocks"][0]["markdown"] == "The screen shows a video."
    )


async def test_a_failed_model_call_is_a_safe_failure(env, world, monkeypatch):
    async def boom(task, messages, **kwargs):
        raise RuntimeError("https://secret.example/key=abc")

    monkeypatch.setattr(env.svc.research.llm, "chat", boom)
    view = await finished(env, (await ask(env))["id"])
    assert view["status"] == "failed" and view["error"] == research.FAILED_TEXT
    assert "secret.example" not in json.dumps(view)


async def test_a_film_stream_address_never_reaches_a_client(env, world):
    await with_tv(
        env,
        {
            "screen": "film",
            "film": {"id": "f1", "name": "A Film", "stream_url": "https://s.example/f.mp4"},
            "position_s": 5,
        },
    )
    view = await finished(env, (await ask(env, "quick: plot"))["id"])
    assert "stream_url" not in json.dumps(view) and view["screen"]["film"]["name"] == "A Film"


# ---- validation and repair -----------------------------------------------------------------------


async def test_an_invalid_reply_is_repaired_once(env, world):
    bad = {"spoken": "x", "blocks": [{"type": "text", "markdown": "Fact without a source [1]."}]}
    world.replies = [json.dumps(bad), json.dumps(GOOD)]
    view = await finished(env, (await ask(env, "quick: q"))["id"])
    assert world.kinds().count("write") == 2
    assert "links block" in world.last_messages[-1]["content"]
    assert [b["type"] for b in view["answer"]["blocks"]][0] == "text" and view["answer"]["blocks"][
        -1
    ]["type"] == "links"
    assert any(s["text"] == "Fixing the answer format" for s in view["steps"])


async def test_two_invalid_replies_fall_back_to_a_text_block_with_the_sources(env, world):
    world.replies = ["Plain prose with <b>html</b>, no JSON."]
    view = await finished(env, (await ask(env, "quick: q"))["id"])
    assert world.kinds().count("write") == 2
    blocks = view["answer"]["blocks"]
    assert blocks[0] == {"type": "text", "markdown": "Plain prose with html, no JSON."}
    assert blocks[1]["type"] == "links" and view["status"] == "done"


def _found():
    return Found(
        [Source("Story", PAGE_URL, "s"), Source("Wiki", OTHER_URL, "w")],
        {IMG_URL: ("cap", PAGE_URL)},
    )


def _check(blocks, found=None):
    return validate_answer(
        {"spoken": "s", "blocks": blocks, "document": {"title": "T", "markdown": "Lead."}},
        ResearchConfig(),
        found or _found(),
    )


def test_block_validation_enforces_the_schema_and_the_sources():
    ok, problems = _check(
        [
            {"type": "heading", "text": "H"},
            {"type": "text", "markdown": "A [1] and B [2]."},
            {"type": "timeline", "items": [{"t": "1:13", "label": "x"}]},
            {"type": "quote", "text": "q", "source_url": PAGE_URL},
            {"type": "table", "columns": ["a", "b"], "rows": [["1", "2"]]},
            {
                "type": "video",
                "youtube_id": "abcdefghijk",
                "start_s": 12.7,
                "title": "v",
                "evil": "dropped",
            },
            {"type": "links", "items": [{"url": PAGE_URL}, {"url": OTHER_URL + "/"}]},
        ]
    )
    assert problems == [] and ok["blocks"][5] == {
        "type": "video",
        "youtube_id": "abcdefghijk",
        "start_s": 12,
        "title": "v",
    }
    cases = {
        "unknown type": [{"type": "script", "src": "x"}],
        "invented link": [
            {"type": "text", "markdown": "a [1]"},
            {"type": "links", "items": [{"url": "https://evil.example/"}]},
        ],
        "citation without item": [
            {"type": "text", "markdown": "a [3]"},
            {"type": "links", "items": [{"url": PAGE_URL}]},
        ],
        "no citation": [
            {"type": "text", "markdown": "a"},
            {"type": "links", "items": [{"url": PAGE_URL}]},
        ],
        "no links block": [{"type": "text", "markdown": "a [1]"}],
        "unlisted image": [
            {"type": "image", "url": "https://evil.example/x.png"},
            {"type": "links", "items": [{"url": PAGE_URL}]},
        ],
        "bad video id": [{"type": "video", "youtube_id": "short"}],
        "javascript url": [{"type": "quote", "text": "q", "source_url": "javascript:alert(1)"}],
        "empty": [],
    }
    for name, blocks in cases.items():
        assert _check(blocks)[0] is None, name


def test_answers_without_sources_need_no_links_and_spoken_is_derived():
    ok, problems = validate_answer(
        {
            "blocks": [{"type": "text", "markdown": "It is **blue**. And big. And old."}],
            "document": {"title": "Blue", "markdown": "It is blue."},
        },
        ResearchConfig(),
        Found(),
    )
    assert problems == [] and ok["spoken"] == "It is blue. And big."


def test_page_text_skips_menus_scripts_and_takes_the_article():
    page = extract_page(PAGE_HTML, 1000)
    assert page["title"] == "The story" and page["image"] == "/og.png"
    assert page["text"] == "The bridge opened in 1932.\nIt spans 503 m."
    assert len(extract_page("<p>" + "word " * 500 + "</p><p>more</p>", 100)["text"]) <= 100


# ---- durable queue, long poll, cache ---------------------------------------------------------------


async def test_the_task_is_stored_before_work_and_requeued_after_a_restart(env, world, monkeypatch):
    await with_tv(env)
    svc = env.svc

    async def hold(task_id):
        return None

    monkeypatch.setattr(svc.research, "run_one", hold)
    accepted = await ask(env, "quick: q")
    row = svc.db.one("SELECT status, screen FROM research_tasks WHERE id=?", [int(accepted["id"])])
    assert row["status"] == "queued" and json.loads(row["screen"])["title"] == "A video"
    svc.db.execute("UPDATE research_tasks SET status='working' WHERE id=?", [int(accepted["id"])])
    svc.research.step(int(accepted["id"]), "context", "half done")
    assert svc.research.requeue_stale() == 1
    monkeypatch.undo()
    monkeypatch.setattr(svc.research.llm, "chat", world.chat)
    await svc.research.stop()
    svc.research.start()
    view = await finished(env, accepted["id"])
    seqs = [x["seq"] for x in view["steps"]]
    texts = [x["text"] for x in view["steps"]]
    assert view["status"] == "done" and seqs == sorted(set(seqs)) and seqs[0] == 1
    assert texts[0] == "half done" and research.RESTARTED_TEXT in texts


async def test_the_long_poll_wakes_on_a_new_step_and_on_the_answer(env, world, monkeypatch):
    gate = asyncio.Event()
    original = world.chat

    async def slow(task, messages, **kwargs):
        if messages[0]["content"].startswith("You answer a viewer"):
            await gate.wait()
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", slow)
    accepted = await ask(env, "quick: q")
    started = time.monotonic()
    first = (
        await env.client.get(
            f"/v1/me/research/{accepted['id']}", params={"after": 0, "wait_ms": 5000}
        )
    ).json()
    assert first["steps"] and time.monotonic() - started < 2
    last = first["steps"][-1]["seq"]
    seen = [x["kind"] for x in first["steps"]]
    while "write" not in seen:
        got = (
            await env.client.get(
                f"/v1/me/research/{accepted['id']}", params={"after": last, "wait_ms": 5000}
            )
        ).json()
        assert got["steps"]
        last = got["steps"][-1]["seq"]
        seen += [x["kind"] for x in got["steps"]]
    held = (
        await env.client.get(
            f"/v1/me/research/{accepted['id']}", params={"after": last, "wait_ms": 200}
        )
    ).json()
    assert held["status"] == "working" and held["answer"] is None
    asyncio.get_running_loop().call_later(0.2, gate.set)
    started = time.monotonic()
    done = (
        await env.client.get(
            f"/v1/me/research/{accepted['id']}", params={"after": last, "wait_ms": 10000}
        )
    ).json()
    assert done["status"] == "done" and done["answer"] and time.monotonic() - started < 5
    idle = time.monotonic()
    again = (
        await env.client.get(
            f"/v1/me/research/{accepted['id']}", params={"after": 99, "wait_ms": 10000}
        )
    ).json()
    assert again["status"] == "done" and time.monotonic() - idle < 1


async def test_an_identical_question_in_the_same_bucket_is_answered_from_the_cache(env, world):
    await with_tv(env)
    first = await finished(env, (await ask(env, "Quick: Who is THIS?"))["id"])
    calls = len(world.calls)
    second = await finished(env, (await ask(env, "who is this?  be quick"))["id"])
    assert len(world.calls) == calls and second["cached"] is True and first["cached"] is False
    assert second["answer"] == first["answer"]
    env.cfg.research.cache_ttl_s = 0
    third = await finished(env, (await ask(env, "who is this? be quick"))["id"])
    assert len(world.calls) > calls and third["cached"] is False


async def test_a_cached_answer_of_another_prompt_version_is_not_reused(env, world, monkeypatch):
    await with_tv(env)
    first = await finished(env, (await ask(env, "who is this? be quick"))["id"])
    monkeypatch.setattr(research, "PROMPT_VERSION", "UTB-669-r3")
    second = await finished(env, (await ask(env, "who is this? be quick"))["id"])
    assert first["cached"] is False and second["cached"] is False
    assert "write" in world.kinds()


async def test_another_position_bucket_or_mode_is_not_a_hit(env, world):
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=PLAYER)
    await finished(env, (await ask(env, "quick: q"))["id"])
    calls = len(world.calls)
    await client.post("/v1/device/screen", json={**PLAYER, "position_s": 300})
    await finished(env, (await ask(env, "quick: q"))["id"])
    assert len(world.calls) > calls


async def test_history_lists_newest_first_with_the_first_picture(env, world):
    ids = [(await ask(env, f"quick: q{n}"))["id"] for n in range(3)]
    for task_id in ids:
        await finished(env, task_id)
    items = (await env.client.get("/v1/me/research", params={"limit": 2})).json()["items"]
    assert [i["id"] for i in items] == [ids[2], ids[1]] and items[0]["image"].startswith(
        "/v1/me/research/image?u="
    )
    more = (await env.client.get("/v1/me/research", params={"before": ids[1]})).json()["items"]
    assert [i["id"] for i in more] == [ids[0]]


async def test_a_task_is_private_to_its_user_and_needs_a_login(env, world):
    task_id = (await ask(env, "quick: q"))["id"]
    other = anon_client(env)
    other.headers["Authorization"] = f"Bearer {OTHER_TOKEN}"
    assert (await other.get(f"/v1/me/research/{task_id}")).status_code == 404
    assert (await other.get(f"/v1/me/research/{task_id}/frame")).status_code == 404
    assert (await anon_client(env).get(f"/v1/me/research/{task_id}")).status_code == 401
    assert (await anon_client(env).post("/v1/me/research", json={})).status_code == 401


async def test_one_user_cannot_flood_the_queue(env, world, monkeypatch):
    async def hold(task_id):
        return None

    monkeypatch.setattr(env.svc.research, "run_one", hold)
    for _ in range(env.cfg.research.max_active):
        await ask(env, "quick: q")
    assert (await env.client.post("/v1/me/research", json={"question": "q"})).status_code == 429


# ---- the image proxy -----------------------------------------------------------------------------


async def test_the_proxy_serves_only_pictures_that_appeared_in_this_users_results(env, world):
    await finished(env, (await ask(env, "quick: q"))["id"])
    proxy = "/v1/me/research/image"
    got = await env.client.get(proxy, params={"u": IMG_URL})
    assert (
        got.status_code == 200 and got.content == PNG and got.headers["content-type"] == "image/png"
    )
    assert got.headers["cache-control"].startswith("private")
    before = len(world.requests)
    assert (await env.client.get(proxy, params={"u": IMG_URL})).content == PNG
    assert len(world.requests) == before
    for url in ("https://img.example/other.png", "http://169.254.169.254/latest"):
        assert (await env.client.get(proxy, params={"u": url})).status_code == 404, url
    for url in ("file:///etc/passwd", "ftp://x/y.png"):
        assert (await env.client.get(proxy, params={"u": url})).status_code == 400, url
    other = anon_client(env)
    other.headers["Authorization"] = f"Bearer {OTHER_TOKEN}"
    assert (await other.get(proxy, params={"u": IMG_URL})).status_code == 404
    assert (await anon_client(env).get(proxy, params={"u": IMG_URL})).status_code == 401


@pytest.mark.parametrize(
    "why", ["not an image", "svg", "too big", "private address", "server error"]
)
async def test_the_proxy_refuses_what_is_not_a_small_picture_at_a_public_address(env, world, why):
    await finished(env, (await ask(env, "quick: q"))["id"])
    proxy = "/v1/me/research/image"
    if why == "not an image":
        world.images[IMG_URL] = b"<html>no</html>"
    elif why == "svg":
        world.images[IMG_URL] = b"<svg onload=alert(1)></svg>"
    elif why == "too big":
        world.images[IMG_URL] = PNG + b"0" * env.cfg.research.image_max_bytes
    elif why == "private address":

        async def private(host, port):
            return ["10.0.0.5"]

        env.svc.research.resolver = private
    else:
        world.images = {}
        world.handle = lambda request: httpx.Response(500)
        env.svc.research.transport = httpx.MockTransport(world.handle)
    assert (await env.client.get(proxy, params={"u": IMG_URL})).status_code == 404


async def test_pages_are_read_through_the_guard_with_the_public_address_rule(env, world):
    await with_tv(env)
    seen = []

    async def private(host, port):
        seen.append(host)
        return ["192.168.1.9"] if host == "news.example" else [PUBLIC_IP]

    env.svc.research.resolver = private
    await finished(env, (await ask(env))["id"])
    assert "news.example" in seen and PAGE_URL not in world.requests
    assert "The bridge opened in 1932." not in world.last_messages[1]["content"]


# ---- the page ------------------------------------------------------------------------------------


async def test_the_phone_page_is_static_with_csp_and_every_asset_and_module_resolves(env):
    import re

    anon = anon_client(env)
    page = await anon.get("/phone/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert "unsafe-inline" not in page.headers["content-security-policy"]
    assert not re.search(r"<script(?![^>]*\bsrc=)|\sstyle=|\son\w+=", page.text)
    assert (await anon.get("/phone", follow_redirects=False)).headers["location"] == "/phone/"
    seen, todo = set(), re.findall(r'(?:src|href)="(/ui/[^"]+)"', page.text)
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        got = await anon.get(path)
        assert got.status_code == 200, path
        if path.endswith(".js"):
            base = path.rsplit("/", 1)[0]
            for rel in re.findall(r'from\s+"(\.{1,2}/[^"]+)"', got.text):
                parts = base.split("/")
                for piece in rel.split("/"):
                    if piece == "..":
                        parts.pop()
                    elif piece != ".":
                        parts.append(piece)
                todo.append("/".join(parts))
    assert (
        "/ui/js/phone/main.js" in seen
        and "/ui/js/phone/blocks.js" in seen
        and "/ui/phone.css" in seen
    )


# ---- review fixes -----------------------------------------------------------------------------------


async def test_a_model_outage_fails_the_task_and_is_never_cached(env, world, monkeypatch):
    async def down(task, messages, **kwargs):
        if messages[0]["content"].startswith("You answer a viewer"):
            raise research.LLMError("model down")
        return await World.chat(world, task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", down)
    view = await finished(env, (await ask(env, "quick: q"))["id"])
    assert view["status"] == "failed" and view["error"] == research.MODEL_DOWN_TEXT
    monkeypatch.setattr(env.svc.research.llm, "chat", world.chat)
    again = await finished(env, (await ask(env, "quick: q"))["id"])
    assert again["status"] == "done" and again["cached"] is False


async def test_a_fallback_answer_is_not_served_from_the_cache(env, world):
    world.replies = ["Plain prose, no JSON."]
    first = await finished(env, (await ask(env, "quick: q"))["id"])
    assert first["status"] == "done" and first["answer"]["blocks"][0]["type"] == "text"
    world.replies = [json.dumps(GOOD)]
    second = await finished(env, (await ask(env, "quick: q"))["id"])
    assert second["cached"] is False and second["answer"]["blocks"][-1]["type"] == "links"
    third = await finished(env, (await ask(env, "quick: q"))["id"])
    assert third["cached"] is True and third["answer"] == second["answer"]


def test_malformed_urls_are_not_web_urls_and_do_not_raise():
    for bad in ("http://[bad", "http://host:99999999/x", "https://", "http://exa mple[.com:xx"):
        assert research.is_web_url(bad) is False
        research.norm_url(bad)
    research._absolute("https://a.example/p", "http://[bad")


async def test_a_malformed_result_url_does_not_fail_the_task_and_the_image_route_answers_400(
    env, world
):
    base = world.handle

    def handle(request):
        if request.url.path == "/search" and request.url.params.get("categories") != "images":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"url": "http://[bad", "title": "x"},
                        {"url": PAGE_URL, "title": "Story", "content": "c"},
                    ]
                },
            )
        return base(request)

    env.svc.research.transport = httpx.MockTransport(handle)
    view = await finished(env, (await ask(env, "quick: q"))["id"])
    assert view["status"] == "done"
    assert (
        await env.client.get("/v1/me/research/image", params={"u": "http://[bad"})
    ).status_code == 400


async def test_wrongly_shaped_replies_are_repaired_not_crashed(env, world):
    shape = 0
    for bad in (
        {"blocks": [{"type": "links", "items": 5}]},
        {"blocks": [{"type": "card", "title": "T", "facts": 7}]},
        {"blocks": [{"type": "timeline", "items": "x"}]},
        {"blocks": "text"},
        {
            "blocks": [
                {"type": "table", "columns": ["a"], "rows": [5]},
                {"type": "text", "markdown": "a"},
            ]
        },
    ):
        world.calls.clear()
        shape += 1
        world.replies = [json.dumps(bad), json.dumps(GOOD)]
        view = await finished(env, (await ask(env, f"quick: shape number {shape}"))["id"])
        assert view["status"] == "done" and world.kinds().count("write") == 2, bad
        assert view["answer"]["blocks"][-1]["type"] == "links"


def test_list_fields_of_the_wrong_type_become_problems():
    for blocks in (
        [{"type": "links", "items": 5}],
        [{"type": "card", "title": "T", "facts": 7}],
        [{"type": "timeline", "items": {"a": 1}}],
    ):
        assert _check(blocks)[0] is None


def test_card_urls_and_image_sources_must_be_listed_sources():
    links = {"type": "links", "items": [{"url": PAGE_URL}]}
    text = {"type": "text", "markdown": "a [1]"}
    evil = "https://evil.example/x"
    assert _check([text, {"type": "card", "title": "T", "url": evil}, links])[0] is None
    assert _check([text, {"type": "image", "url": IMG_URL, "source_url": evil}, links])[0] is None
    ok, problems = _check([text, {"type": "card", "title": "T", "url": PAGE_URL}, links])
    assert problems == [] and ok["blocks"][1]["url"] == PAGE_URL


async def test_the_task_view_does_not_read_the_frame_blob_and_a_cache_error_fails_the_task(
    env, world, monkeypatch
):
    await with_tv(env)
    view = await finished(env, (await ask(env))["id"])
    assert (
        view["frame_url"] and "frame" not in env.svc.research.one("owner", int(view["id"])).keys()
    )

    def broken(row):
        raise RuntimeError("db hiccup")

    monkeypatch.setattr(env.svc.research, "_reuse", broken)
    failed = await finished(env, (await ask(env, "quick: other"))["id"])
    assert failed["status"] == "failed" and failed["error"] == research.FAILED_TEXT


BARE_CARD = {
    "document": {"title": "Bridge", "markdown": "A bridge [1]."},
    "spoken": "A bridge.",
    "blocks": [
        {"type": "card", "title": "Bridge", "subtitle": "", "facts": []},
        {"type": "links", "items": [{"title": "Wikipedia", "url": WIKI_URL}]},
    ],
}


async def test_page_reads_and_pictures_send_a_browser_agent_and_wikipedia_gets_a_descriptive_one(
    env, world
):
    world.search_results = [
        {"url": PAGE_URL, "title": "Story", "content": "x"},
        {"url": WIKI_URL, "title": "Bridge", "content": "y"},
    ]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    assert view["status"] == "done"
    page = world.headers[PAGE_URL]
    assert page["user-agent"] == research.BROWSER_USER_AGENT
    assert page["accept"] == research.PAGE_ACCEPT and page["accept-language"]
    wiki = world.headers[WIKI_URL]
    assert wiki["user-agent"] == research.WIKIMEDIA_USER_AGENT
    assert not any(s["text"].startswith("Could not read") for s in view["steps"])
    got = await env.client.get("/v1/me/research/image", params={"u": IMG_URL})
    assert got.status_code == 200
    assert world.headers[IMG_URL]["user-agent"] == research.BROWSER_USER_AGENT
    assert world.headers[IMG_URL]["accept"] == research.IMAGE_ACCEPT


async def test_a_wikipedia_lead_picture_is_offered_first_and_fills_a_bare_card(env, world):
    world.no_image_search = True
    world.search_results = [
        {"url": PAGE_URL, "title": "Story", "content": "x"},
        {"url": WIKI_URL, "title": "Bridge", "content": "y"},
    ]
    world.replies = [json.dumps(BARE_CARD)]
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    summary = "https://en.wikipedia.org/api/rest_v1/page/summary/Bridge"
    assert summary in world.requests
    assert world.headers[summary]["user-agent"] == research.WIKIMEDIA_USER_AGENT
    prompt = world.last_messages[1]["content"]
    images = prompt.split("Images you may use (copy urls exactly):\n")[1].splitlines()
    assert images[0].startswith(f"- {WIKI_THUMB}")
    card = view["answer"]["blocks"][0]
    assert card["image"] == research.proxied(WIKI_THUMB)
    got = await env.client.get("/v1/me/research/image", params={"u": WIKI_THUMB})
    assert got.status_code == 200 and got.content == PNG


async def test_the_writer_is_offered_at_most_four_pictures(env, world):
    found = Found(
        sources=[Source("T", PAGE_URL, "s")],
        images={f"https://img.example/{n}.png": ("c", PAGE_URL) for n in range(9)},
    )
    prompt = research._write_prompt("q", "ctx", None, found)
    assert prompt.count("- https://img.example/") == research.WRITE_IMAGES_MAX == 4


def test_wikipedia_summary_urls_are_built_only_for_article_addresses():
    build = research.wikipedia_summary_url
    assert (
        build("https://de.wikipedia.org/wiki/K%C3%B6ln?x=1")
        == "https://de.wikipedia.org/api/rest_v1/page/summary/K%C3%B6ln"
    )
    for url in (
        "https://en.wikipedia.org/",
        "https://en.wikipedia.org/w/index.php",
        "https://wiki.example/wiki/X",
        "http://[bad",
    ):
        assert build(url) is None


async def test_guarded_get_sends_the_headers_on_every_hop_and_keeps_the_guard():
    from utubot.urlguard import UrlRejected, guarded_get

    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append((request.headers["host"], request.headers.get("user-agent")))
        if request.headers["host"] == "a.example":
            return httpx.Response(302, headers={"location": "https://b.example/x"})
        return httpx.Response(200, text="ok")

    async with guarded_get(
        "https://a.example/",
        allow_hosts=[],
        max_redirects=3,
        timeout_s=5,
        transport=httpx.MockTransport(handle),
        resolver=_resolve,
        headers={"User-Agent": "ua", "Host": "evil.example"},
    ) as resp:
        assert resp.status_code == 200
    assert seen == [("a.example", "ua"), ("b.example", "ua")]

    async def private(host, port):
        return ["10.0.0.1"]

    with pytest.raises(UrlRejected):
        async with guarded_get(
            "https://a.example/",
            allow_hosts=[],
            max_redirects=3,
            timeout_s=5,
            transport=httpx.MockTransport(handle),
            resolver=private,
            headers={"User-Agent": "ua"},
        ):
            pass


# ---- long-form documents -------------------------------------------------------------------------


def _doc_check(document, found=None, strict=True, question="Why?"):
    return validate_answer(
        {"spoken": "s", "blocks": GOOD["blocks"], "document": document},
        ResearchConfig(),
        found or _found(),
        question,
        strict,
    )


def test_a_valid_document_is_kept_and_checked_like_the_blocks():
    ok, problems = _doc_check(DOC)
    assert problems == [] and ok["document"]["title"] == "The harbour bridge"
    assert ok["document"]["hero_image"] == IMG_URL
    for name, bad in {
        "html": {**DOC, "markdown": "Hi <script>x</script> [1]"},
        "citation": {**DOC, "markdown": "Lead [7]."},
        "foreign picture": {**DOC, "markdown": "![x](https://evil.example/a.png) [1]"},
        "hero": {**DOC, "hero_image": "https://evil.example/a.png"},
        "empty": {**DOC, "markdown": "  "},
        "no title": {**DOC, "title": ""},
        "not an object": "text",
    }.items():
        assert _doc_check(bad)[0] is None, name


def test_the_frame_is_a_valid_hero_and_a_missing_document_builds_one_from_the_blocks():
    ok, _ = _doc_check({**DOC, "hero_image": "frame"})
    assert ok["document"]["hero_image"] == "frame"
    built, problems = _doc_check(None, strict=False, question="Who built it?")
    assert problems == []
    doc = built["document"]
    assert doc["title"] == "Harbour Bridge" and doc["hero_image"] == IMG_URL
    assert "## Harbour Bridge" in doc["markdown"] and "[1]" in doc["markdown"]
    assert f"![The bridge]({IMG_URL})" in doc["markdown"] and "| Opened | 1932 |" in doc["markdown"]
    assert _doc_check(None)[0] is None


async def test_the_document_is_stored_returned_and_served_through_the_proxy(env, world):
    view = await finished(env, (await ask(env, "accurate: q"))["id"])
    doc = view["answer"]["document"]
    assert doc["title"] == DOC["title"] and doc["subtitle"] == DOC["subtitle"]
    assert doc["hero_image"] == research.proxied(IMG_URL)
    assert f"![The bridge]({research.proxied(IMG_URL)})" in doc["markdown"]
    assert IMG_URL not in doc["markdown"].replace(research.proxied(IMG_URL), "")
    assert "document" in world.last_messages[0]["content"]
    assert "at most 900 words" in world.last_messages[0]["content"]
    assert "minimum" not in world.last_messages[0]["content"].lower()
    assert "400" not in world.last_messages[0]["content"]


async def test_a_quick_document_asks_for_a_short_article_and_the_frame_hero_resolves(env, world):
    await with_tv(env)
    world.replies = [json.dumps({**GOOD, "document": {**DOC, "hero_image": "frame"}})]
    view = await finished(env, (await ask(env, "be quick, who is this?"))["id"])
    assert "at most 300 words" in world.last_messages[0]["content"]
    assert "120" not in world.last_messages[0]["content"]
    assert view["frame_url"]
    assert view["answer"]["document"]["hero_image"] == view["frame_url"]


async def test_a_bad_document_is_repaired_once_then_built_from_the_blocks(env, world):
    bad = {**GOOD, "document": {**DOC, "markdown": "<b>html</b> [1]"}}
    world.replies = [json.dumps(bad), json.dumps(GOOD)]
    view = await finished(env, (await ask(env, "quick: doc one"))["id"])
    assert world.kinds().count("write") == 2 and "document" in world.last_messages[-1]["content"]
    assert view["answer"]["document"]["title"] == DOC["title"]
    world.calls.clear()
    world.replies = [json.dumps(bad)]
    view = await finished(env, (await ask(env, "quick: doc two"))["id"])
    assert world.kinds().count("write") == 2 and view["status"] == "done"
    doc = view["answer"]["document"]
    assert "<b>" not in doc["markdown"] and "## Harbour Bridge" in doc["markdown"]
    assert not view["answer"].get("fallback")


async def test_a_plain_text_fallback_still_has_a_document(env, world):
    world.replies = ["Plain prose, no JSON."]
    view = await finished(env, (await ask(env, "quick: fb"))["id"])
    assert "Plain prose" in view["answer"]["document"]["markdown"]


def test_the_mode_reason_says_how_the_mode_was_chosen():
    assert resolve_mode("who is this", "quick") == ("quick", "who is this", "toggle")
    assert resolve_mode("who is this", "auto") == ("accurate", "who is this", "default")
    assert resolve_mode("be quick, who is this", "auto") == ("quick", "who is this", "cue:be quick")
    assert resolve_mode("who is this fast", "auto")[2] == "cue:fast"


async def test_the_mode_reason_and_the_raw_question_are_kept_and_logged(env, world):
    accepted = await ask(env, "Be Quick: Who built this?")
    assert accepted["mode_reason"] == "cue:be quick"
    view = await finished(env, accepted["id"])
    assert view["mode_reason"] == "cue:be quick" and view["question"] == "Who built this?"
    assert view["steps"][0]["text"].startswith('Asked: "Be Quick: Who built this?"')
    toggled = await finished(env, (await ask(env, "who", mode="quick"))["id"])
    assert toggled["mode_reason"] == "toggle"
    plain = await finished(env, (await ask(env, "a plain one"))["id"])
    assert plain["mode_reason"] == "default"


def test_wikipedia_titles_with_a_slash_are_encoded_for_the_summary_url():
    assert (
        research.wikipedia_summary_url("https://en.wikipedia.org/wiki/AC/DC")
        == "https://en.wikipedia.org/api/rest_v1/page/summary/AC%2FDC"
    )


async def test_guarded_get_drops_a_callers_host_header_whatever_its_case():
    from utubot.urlguard import guarded_get

    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get_list("host"))
        return httpx.Response(200, text="ok")

    async with guarded_get(
        "https://a.example/",
        allow_hosts=[],
        max_redirects=0,
        timeout_s=5,
        transport=httpx.MockTransport(handle),
        resolver=_resolve,
        headers={"host": "evil.example", "User-Agent": "ua"},
    ):
        pass
    assert seen == [["a.example"]]


# ---- the spoken answer ---------------------------------------------------------------------------


async def speech_ready(env, task_id, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        view = (await env.client.get(f"/v1/me/research/{task_id}")).json()
        if view["speech"] in ("ready", "failed"):
            return view
        await asyncio.sleep(0.03)
    raise AssertionError(view)


async def test_the_spoken_answer_is_made_on_the_server_and_served_as_mp3(env, world):
    task = (await ask(env, "quick: q"))["id"]
    view = await finished(env, task)
    assert view["status"] == "done"
    view = await speech_ready(env, task)
    assert view["speech"] == "ready"
    sent = world.speech[0]
    cfg = env.svc.cfg.research
    assert sent["path"] == "/v1/audio/speech" and sent["auth"] == "Bearer secret-key"
    assert (sent["model"], sent["voice"], sent["response_format"], sent["speed"]) == (
        cfg.tts_model,
        cfg.tts_voice,
        "mp3",
        cfg.tts_speed,
    )
    got = await env.client.get(f"/v1/me/research/{task}/speech")
    assert got.status_code == 200 and got.headers["content-type"] == "audio/mpeg"
    assert got.content.startswith(b"MP3[It is the harbour bridge")


async def test_speech_is_sentence_by_sentence_and_retries_a_busy_service(env, world):
    world.replies = [json.dumps({**GOOD, "spoken": "First one. Second one! Third?"})]
    world.speech_codes = [429]
    task = (await ask(env, "quick: speech"))["id"]
    view = await speech_ready(env, task)
    assert view["speech"] == "ready"
    assert [r["input"] for r in world.speech] == [
        "First one.",
        "First one.",
        "Second one!",
        "Third?",
    ]
    got = await env.client.get(f"/v1/me/research/{task}/speech")
    assert got.content == b"MP3[First one.]MP3[Second one!]MP3[Third?]"


async def test_a_failing_speech_service_leaves_the_answer_and_marks_the_speech_failed(env, world):
    world.speech_codes = [500]
    task = (await ask(env, "quick: broken tts"))["id"]
    view = await speech_ready(env, task)
    assert view["speech"] == "failed" and view["status"] == "done" and view["answer"]["spoken"]
    assert (await env.client.get(f"/v1/me/research/{task}/speech")).status_code == 404


async def test_speech_is_private_to_its_user_and_the_writer_is_told_how_to_sound(env, world):
    task = (await ask(env, "quick: private"))["id"]
    await speech_ready(env, task)
    assert "knowledgeable friend" in world.last_messages[0]["content"]
    other = anon_client(env)
    assert (await other.get(f"/v1/me/research/{task}/speech")).status_code in (401, 403)


# ---- sessions and follow-ups ---------------------------------------------------------------------

VIDEO_A = {"screen": "player", "video_id": "aaaaaaaaaaa", "title": "Video A", "position_s": 5}
VIDEO_B = {"screen": "player", "video_id": "bbbbbbbbbbb", "title": "Video B", "position_s": 5}
BROWSE = {"screen": "browse", "title": "Home"}


async def test_questions_about_one_video_share_a_session_and_other_subjects_get_their_own(
    env, world
):
    ids = []
    for state, q in ((VIDEO_A, "one"), (VIDEO_A, "two"), (VIDEO_B, "three"), (BROWSE, "four")):
        await with_tv(env, state)
        accepted = await ask(env, q)
        ids.append(accepted["session_id"])
    assert ids[0] == ids[1] and len({ids[0], ids[2], ids[3]}) == 3
    listing = (await env.client.get("/v1/me/research/sessions")).json()["items"]
    assert [s["id"] for s in listing] == [ids[3], ids[2], ids[0]]
    first = listing[2]
    assert first["subject_kind"] == "video" and first["subject_id"] == "aaaaaaaaaaa"
    assert first["count"] == 2 and first["last_question"] == "two" and first["title"] == "Video A"
    assert first["thumbnail"].endswith("/aaaaaaaaaaa/mqdefault.jpg")
    assert listing[0]["subject_kind"] == "other" and listing[0]["thumbnail"] is None


def test_the_other_session_is_one_per_day(env):
    store = env.svc.research.sessions
    day = 1_700_000_000.0
    a = store.join("owner", {"screen": "browse"}, day)
    b = store.join("owner", {"screen": "search"}, day + 60)
    c = store.join("owner", {"screen": "browse"}, day + 86400 * 2)
    assert a == b != c
    assert store.join("someone", {"screen": "browse"}, day) not in (a, c)


async def test_a_film_has_its_own_session(env, world):
    await with_tv(env, {"screen": "film", "film": {"id": "f1", "name": "A Film"}})
    first = await ask(env, "who directed it?")
    second = await ask(env, "and the music?")
    assert first["session_id"] == second["session_id"]
    got = (await env.client.get(f"/v1/me/research/sessions/{first['session_id']}")).json()
    assert got["subject_kind"] == "film" and got["subject_id"] == "f1" and got["title"] == "A Film"


async def test_a_follow_up_joins_the_session_of_its_parent_and_is_validated(env, world):
    await with_tv(env, VIDEO_A)
    root = await ask(env, "who is in it?")
    await finished(env, root["id"])
    await with_tv(env, VIDEO_B)
    child = await ask(env, "who else?", parent_id=int(root["id"]))
    assert child["session_id"] == root["session_id"]
    view = await finished(env, child["id"])
    assert view["parent_id"] == root["id"] and view["session_id"] == root["session_id"]
    for bad, status in (
        ({"parent_id": 99999}, 404),
        ({"parent_id": "x"}, 400),
        ({"parent_id": int(root["id"]), "session_id": 99999}, 400),
    ):
        res = await env.client.post("/v1/me/research", json={"question": "q", **bad})
        assert res.status_code == status, bad


async def test_another_users_task_cannot_be_followed(env, world):
    root = await ask(env, "mine")
    env.svc.db.execute("UPDATE research_tasks SET user='intruder' WHERE id=?", [int(root["id"])])
    res = await env.client.post(
        "/v1/me/research", json={"question": "q", "parent_id": int(root["id"])}
    )
    assert res.status_code == 404


async def test_the_writer_of_a_follow_up_gets_the_thread_so_far(env, world):
    await with_tv(env, VIDEO_A)
    root = await ask(env, "who built this bridge?")
    await finished(env, root["id"])
    child = await ask(env, "who else was involved?", parent_id=int(root["id"]))
    await finished(env, child["id"])
    prompt = world.last_messages[1]["content"]
    assert "Earlier in this conversation" in prompt
    assert "Q: who built this bridge?" in prompt and GOOD["spoken"] in prompt
    assert "Article: The bridge opened in 1932" in prompt
    grandchild = await ask(env, "and then?", parent_id=int(child["id"]))
    await finished(env, grandchild["id"])
    prompt = world.last_messages[1]["content"]
    assert "Q: who built this bridge?" in prompt and "Q: who else was involved?" in prompt


async def test_a_follow_up_is_not_answered_from_the_cache_of_the_same_words(env, world):
    await with_tv(env, VIDEO_A)
    root = await ask(env, "who is this?")
    await finished(env, root["id"])
    world.calls.clear()
    child = await ask(env, "who is this?", parent_id=int(root["id"]))
    view = await finished(env, child["id"])
    assert not view["cached"] and "write" in world.kinds()


async def test_the_session_is_a_tree_with_failed_and_working_tasks_too(env, world):
    await with_tv(env, VIDEO_A)
    root = await ask(env, "root question")
    await finished(env, root["id"])
    a = await ask(env, "branch a", parent_id=int(root["id"]))
    b = await ask(env, "branch b", parent_id=int(root["id"]))
    await finished(env, a["id"])
    await finished(env, b["id"])
    leaf = await ask(env, "leaf", parent_id=int(a["id"]))
    await finished(env, leaf["id"])
    env.svc.db.execute(
        "UPDATE research_tasks SET status='failed', error='boom' WHERE id=?", [int(b["id"])]
    )
    session = (await env.client.get(f"/v1/me/research/sessions/{root['session_id']}")).json()
    assert session["count"] == 4 and len(session["tasks"]) == 1
    top = session["tasks"][0]
    assert top["question"] == "root question" and top["parent_id"] is None
    assert top["document_title"] == DOC["title"] and top["spoken"]
    kids = {k["question"]: k for k in top["children"]}
    assert set(kids) == {"branch a", "branch b"}
    assert kids["branch a"]["children"][0]["question"] == "leaf"
    assert kids["branch b"]["status"] == "failed" and kids["branch b"]["error"] == "boom"
    assert (await env.client.get("/v1/me/research/sessions/99999")).status_code == 404
    assert len((await env.client.get("/v1/me/research")).json()["items"]) == 4


async def test_tasks_made_before_sessions_are_backfilled_by_their_screen(env, world):
    db = env.svc.db
    for question, state, created in (
        ("old one", VIDEO_A, 1_700_000_000.0),
        ("old two", VIDEO_A, 1_700_000_100.0),
        ("old three", BROWSE, 1_700_000_200.0),
        ("broken", None, 1_700_000_300.0),
    ):
        db.execute_id(
            "INSERT INTO research_tasks(user,question,mode,status,screen,cache_key,created_at,updated_at)"
            " VALUES('owner',?,?,?,?,?,?,?)",
            [
                question,
                "quick",
                "done",
                "not json" if state is None else json.dumps(state),
                "k",
                created,
                created,
            ],
        )
    db.execute_id(
        "INSERT INTO research_tasks(user,question,mode,status,screen,cache_key,created_at,updated_at)"
        " VALUES('owner','  ','quick','done','{}','k',1700000400.0,1700000400.0)"
    )
    assert env.svc.research.sessions.backfill() == 5
    assert (
        db.one("SELECT question FROM research_tasks WHERE id=5")["question"] == "What am I seeing?"
    )
    assert env.svc.research.sessions.backfill() == 0
    listing = (await env.client.get("/v1/me/research/sessions")).json()["items"]
    by_title = {s["title"]: s for s in listing}
    assert by_title["Video A"]["count"] == 2 and by_title["Video A"]["last_question"] == "old two"
    other = [s for s in listing if s["subject_kind"] == "other"]
    assert len(other) == 1 and other[0]["count"] == 3


def test_the_additive_migration_adds_the_session_columns_to_an_old_table(tmp_path):
    import sqlite3

    from utubot.db import Database

    path = tmp_path / "old.sqlite"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE research_tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, device_id TEXT,"
        " question TEXT NOT NULL, mode TEXT NOT NULL, status TEXT NOT NULL, screen TEXT NOT NULL, answer TEXT,"
        " error TEXT, frame BLOB, cache_key TEXT NOT NULL, cached INTEGER NOT NULL DEFAULT 0,"
        " created_at REAL NOT NULL, updated_at REAL NOT NULL, finished_at REAL)"
    )
    conn.commit()
    conn.close()
    db = Database(str(path))
    cols = {r["name"] for r in db.all("PRAGMA table_info(research_tasks)")}
    assert {"session_id", "parent_id", "mode_reason", "raw_question", "speech_state"} <= cols
    assert db.all("SELECT * FROM research_sessions") == []


# ---- review fixes --------------------------------------------------------------------------------


def test_no_personal_host_is_a_default_and_speech_is_off_until_configured():
    rc = ResearchConfig()
    assert (rc.tts_url, rc.tts_key_file, rc.tts_enabled) == ("", "", False)


async def test_speech_is_skipped_when_disabled_or_the_url_is_empty(env, world):
    for enabled, url in ((False, "http://tts.example/v1"), (True, "")):
        env.svc.cfg.research.tts_enabled, env.svc.cfg.research.tts_url = enabled, url
        task = (await ask(env, f"quick: off {enabled}{url}"))["id"]
        view = await finished(env, task)
        await asyncio.sleep(0.1)
        view = (await env.client.get(f"/v1/me/research/{task}")).json()
        assert view["speech"] == "none" and view["status"] == "done"
    assert world.speech == []


async def test_a_voice_interrupted_by_a_restart_is_made_again_or_marked_failed(env, world):
    done = await finished(env, (await ask(env, "quick: restart one"))["id"])
    await speech_ready(env, done["id"])
    db = env.svc.db
    db.execute("UPDATE research_tasks SET speech_state='pending' WHERE id=?", [int(done["id"])])
    other = await finished(env, (await ask(env, "quick: restart two"))["id"])
    await speech_ready(env, other["id"])
    db.execute(
        "UPDATE research_tasks SET speech_state='pending', answer=NULL WHERE id=?",
        [int(other["id"])],
    )
    world.speech.clear()
    env.svc.research.resume_speech()
    again = await speech_ready(env, done["id"])
    assert again["speech"] == "ready" and world.speech
    broken = (await env.client.get(f"/v1/me/research/{other['id']}")).json()
    assert broken["speech"] == "failed"
    env.svc.cfg.research.tts_enabled = False
    db.execute("UPDATE research_tasks SET speech_state='pending' WHERE id=?", [int(done["id"])])
    env.svc.research.resume_speech()
    assert (await env.client.get(f"/v1/me/research/{done['id']}")).json()["speech"] == "failed"


async def test_sessions_are_ordered_by_last_activity_and_paged_with_a_cursor(env, world):
    ids = []
    for state in (VIDEO_A, VIDEO_B, BROWSE):
        await with_tv(env, state)
        ids.append((await ask(env, "q"))["session_id"])
    await with_tv(env, VIDEO_A)
    await ask(env, "again")
    first = (await env.client.get("/v1/me/research/sessions", params={"limit": 2})).json()
    assert [s["id"] for s in first["items"]] == [ids[0], ids[2]] and first["next"]
    rest = (
        await env.client.get(
            "/v1/me/research/sessions", params={"limit": 2, "before": first["next"]}
        )
    ).json()
    assert [s["id"] for s in rest["items"]] == [ids[1]] and rest["next"] is None
    bad = await env.client.get("/v1/me/research/sessions", params={"before": "x"})
    assert bad.status_code == 400


def test_document_pictures_become_the_canonical_listed_address():
    found = Found([Source("S", PAGE_URL)], {"https://img.example/a.png": ("c", PAGE_URL)})
    doc = {"title": "T", "markdown": "Lead [1].\n\n![x](https://IMG.example/a.png/)"}
    ok, problems = validate_document(doc, ResearchConfig(), found, 1)
    assert problems == [] and "![x](https://img.example/a.png)" in ok["markdown"]


def test_plain_text_with_a_less_than_sign_is_not_html():
    found = Found()
    for text in ("a < b and c > d", "5 <3", "x<-y"):
        assert validate_document({"title": "T", "markdown": text}, ResearchConfig(), found, 0)[0]
    for text in ("<b>x</b>", "<script src=a>", "a <br/> b", "<!-- c -->", "<img src=x>"):
        assert (
            validate_document({"title": "T", "markdown": text}, ResearchConfig(), found, 0)[0]
            is None
        )


async def test_every_document_picture_is_in_the_proxy_allow_list(env, world):
    task = (await ask(env, "quick: pictures"))["id"]
    await finished(env, task)
    got = await env.client.get("/v1/me/research/image", params={"u": IMG_URL})
    assert got.status_code == 200


async def test_the_tts_service_gets_one_request_at_a_time_and_a_cached_voice_is_copied(env, world):
    live = peak = 0

    class Slow(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            nonlocal live, peak
            live += 1
            peak = max(peak, live)
            await asyncio.sleep(0.05)
            live -= 1
            return httpx.Response(200, content=b"MP3[x]")

    env.svc.research.speech_transport = Slow()
    tasks = [(await ask(env, f"quick: gate {n}"))["id"] for n in range(3)]
    for task in tasks:
        await speech_ready(env, task, 10)
    assert peak == 1
    env.svc.research.speech_transport = httpx.MockTransport(world.handle_speech)
    first = (await ask(env, "who built this?", mode="quick"))["id"]
    await speech_ready(env, first)
    seen = len(world.speech)
    second = (await ask(env, "who built this?", mode="quick"))["id"]
    view = await finished(env, second)
    assert view["cached"] and view["speech"] == "ready" and len(world.speech) == seen
    a = await env.client.get(f"/v1/me/research/{first}/speech")
    b = await env.client.get(f"/v1/me/research/{second}/speech")
    assert a.content == b.content


def _frame(fill=b"\x00", size=417):
    return b"\xff\xfb\x90\x64" + fill * (size - 4)


def test_mp3_pieces_are_joined_without_tags_or_info_frames():
    from utubot.research_speech import clean_mp3, join_mp3

    tag = b"ID3\x04\x00\x00\x00\x00\x00\x0a" + b"T" * 10
    info = b"\xff\xfb\x90\x64" + b"\x00" * 32 + b"Xing" + b"\x00" * (417 - 40)
    one = tag + info + _frame(b"\x01") + _frame(b"\x02")
    two = tag + _frame(b"\x03")
    three = b"\xff\xfb\x90\x64" + b"\x00" * 32 + b"Info" + b"\x00" * (417 - 40) + _frame(b"\x04")
    joined = join_mp3([one, two, three])
    assert joined == _frame(b"\x01") + _frame(b"\x02") + _frame(b"\x03") + _frame(b"\x04")
    assert b"ID3" not in joined and b"Xing" not in joined and b"Info" not in joined
    assert clean_mp3(_frame(b"\x05")) == _frame(b"\x05")
    assert clean_mp3(b"not mp3 at all") == b"not mp3 at all"


async def test_the_speech_file_has_no_tags_between_the_sentences(env, world):
    tag = b"ID3\x04\x00\x00\x00\x00\x00\x04abcd"

    def handle(request):
        return httpx.Response(200, content=tag + _frame(b"\x07"))

    env.svc.research.speech_transport = httpx.MockTransport(handle)
    world.replies = [json.dumps({**GOOD, "spoken": "One. Two."})]
    task = (await ask(env, "quick: tags"))["id"]
    await speech_ready(env, task)
    got = await env.client.get(f"/v1/me/research/{task}/speech")
    assert got.content == _frame(b"\x07") * 2


def test_the_other_session_follows_the_users_time_zone():
    from utubot.research_sessions import subject_of

    late = 1_700_000_000.0 + 3600 * 3
    assert subject_of({}, late)[2] == subject_of({}, late, 0)[2]
    assert subject_of({}, late, 14 * 60)[2] != subject_of({}, late, -14 * 60)[2]


async def test_an_offset_is_validated_and_a_session_id_alone_is_refused(env, world):
    for body in (
        {"question": "q", "session_id": 1},
        {"question": "q", "utc_offset_min": 5000},
        {"question": "q", "utc_offset_min": "x"},
    ):
        assert (await env.client.post("/v1/me/research", json=body)).status_code == 400, body
    ok = await env.client.post("/v1/me/research", json={"question": "q", "utc_offset_min": 120})
    assert ok.status_code == 202


async def test_without_a_search_address_the_answer_uses_the_screen_and_says_so(env, world):
    env.svc.cfg.research.search_url = ""
    task = (await ask(env, "quick: who is this"))["id"]
    view = await finished(env, task)
    assert view["status"] == "done"
    texts = [s["text"] for s in view["steps"]]
    assert research.NO_SEARCH_TEXT in texts and not any(t.startswith("Searching:") for t in texts)
    assert not [u for u in world.requests if "/search" in u]


def test_the_search_address_has_no_personal_default():
    assert ResearchConfig().search_url == ""


@pytest.mark.parametrize(
    "question,visual",
    [
        ("Who built this bridge?", True),
        ("who is this", True),
        ("what is he holding", True),
        ("where is this", True),
        ("what's that", True),
        ("What's he holding?", True),
        ("How old is he?", True),
        ("Where is he?", True),
        ("Where's that?", True),
        ("What is that building?", True),
        ("Which car is that?", True),
        ("Why did he do that?", True),
        ("What are they saying?", True),
        ("Is that real?", True),
        ("Who is this?", True),
        ("What is this?", True),
        ("Burası neresi?", True),
        ("Ne giyiyor?", True),
        ("Şu an ne oluyor?", True),
        ("Neden ağlıyor?", True),
        ("Burada ne yapıyor?", True),
        ("Bu kim?", True),
        ("Who wrote the Odyssey?", False),
        ("Who won the 2018 world cup?", False),
        ("Why is the sky blue?", False),
        ("Kim yazdı bu kitabı?", False),
        ("Who directed Inception?", False),
        ("What is the capital of France?", False),
        ("How tall is Mount Everest?", False),
        ("Who is the president?", False),
        ("what am I seeing", True),
        ("", True),
        ("how long is the film", False),
        ("Is Fast and Furious real?", False),
    ],
)
def test_a_question_that_refers_to_the_screen_is_visual(question, visual):
    assert research.is_visual(question) is visual


async def test_accurate_mode_does_not_look_at_the_picture_for_a_plain_question(env, world):
    await with_tv(env)
    await finished(env, (await ask(env, "What is the capital of France?"))["id"])
    assert "vision" not in world.kinds()


async def test_quick_mode_looks_at_the_picture_only_for_a_screen_question(env, world):
    await with_tv(env)
    await finished(env, (await ask(env, "be quick, what is the capital of France?"))["id"])
    assert "vision" not in world.kinds()
    world.calls.clear()
    await finished(env, (await ask(env, "be quick, who is this?"))["id"])
    assert "vision" in world.kinds()


async def test_a_screen_question_without_a_tv_state_says_so(env, world):
    view = await finished(env, (await ask(env, "who is this"))["id"])
    assert view["status"] == "done"
    texts = [s["text"] for s in view["steps"] if s["kind"] == "vision"]
    assert texts == [research.NO_STATE_TEXT]
    assert "vision" not in world.kinds()


async def test_a_screen_question_without_a_frame_names_the_transcript_only_when_there_is_one(
    env, world
):
    await with_tv(env, {"screen": "browse", "title": "Home"})
    view = await finished(env, (await ask(env, "be quick, who is this"))["id"])
    texts = [s["text"] for s in view["steps"] if s["kind"] == "vision"]
    assert texts == [research.NO_FRAME_SCREEN_TEXT]
    assert "vision" not in world.kinds()


async def test_the_vision_description_reaches_the_writer(env, world):
    await with_tv(env)
    await finished(env, (await ask(env, "what is he holding"))["id"])
    write_prompt = world.last_messages[1]["content"]
    assert "What the picture shows:\nA suspension bridge at dusk." in write_prompt


@pytest.mark.parametrize(
    "question,must",
    [
        ("What is the capital of France?", "Position: 1:13 of 10:00"),
        ("What is the capital of France?", "Title: A video"),
        ("When was the bridge opened?", "Screen: player"),
    ],
)
async def test_the_writer_gets_the_snapshot_at_speech_start_and_no_preamble(
    env, world, question, must
):
    await with_tv(env)
    await finished(env, (await ask(env, question))["id"])
    system, user = world.last_messages[0]["content"], world.last_messages[1]["content"]
    assert must in user
    assert "You are watching" not in system and "You are watching" not in user
    assert "Never open with what he is watching" in system
    assert "Answer the question he asked" in system


@pytest.mark.parametrize(
    "question,queries,searched",
    [
        ("What is he holding?", [], False),
        ("What is the capital of France?", [], False),
        ("Who built this bridge?", ["bridge builders"], True),
        ("When was the bridge opened?", ["bridge opening year"], True),
    ],
)
async def test_the_planner_searches_only_what_the_question_needs(
    env, world, question, queries, searched
):
    await with_tv(env)
    world.queries = queries
    await finished(env, (await ask(env, question))["id"])
    plan = world.plan_prompts[-1]
    assert "never search for the title or a summary of the video itself" in plan[0]["content"]
    assert ("/search" in " ".join(world.requests)) is searched
    assert not any("wikipedia" in r.lower() for r in world.requests)


# ---- review fixes (UTB-679) ---------------------------------------------------------------------------


def test_the_document_style_has_no_minimum_length():
    for style in (
        research.QUICK_DOCUMENT_STYLE,
        research.ACCURATE_DOCUMENT_STYLE,
        research.ACCURATE_STYLE,
    ):
        assert "minimum" not in style.lower() and "400" not in style and "120" not in style
    assert "at most 300 words" in research.QUICK_DOCUMENT_STYLE
    assert "at most 900 words" in research.ACCURATE_DOCUMENT_STYLE


def test_the_spoken_first_sentence_may_not_name_what_is_playing():
    names = ("Severance",)
    assert research.opening_problem("You're watching Severance, a show about work.", names)
    assert research.opening_problem("Severance is the show. It begins.", names)
    assert research.opening_problem("This is the episode about the lift.", names)
    assert research.opening_problem("This is a video about the lift.", names) is None
    assert research.opening_problem("He is a surgeon. Severance is the show.", names) is None
    assert research.opening_problem("He plays Mark, an office worker.", names) is None


def test_a_bad_opening_is_a_problem_that_triggers_the_repair():
    doc = {
        "spoken": "You are watching Severance. He is holding a cup.",
        "blocks": [{"type": "text", "markdown": "He holds a cup."}],
        "document": PLAIN_DOC,
    }
    answer, problems = validate_answer(
        doc, ResearchConfig(), Found(), "what is he holding", names=("Severance",)
    )
    assert answer is None and any("spoken must answer" in p for p in problems)
    ok, problems = validate_answer(
        {**doc, "spoken": "He is holding a cup."},
        ResearchConfig(),
        Found(),
        "what is he holding",
        names=("Severance",),
    )
    assert ok is not None and problems == []


def test_a_writer_that_cites_nothing_needs_no_links_block():
    found = _found()
    ok, problems = validate_answer(
        {
            "spoken": "s",
            "blocks": [{"type": "text", "markdown": "He holds a cup."}],
            "document": PLAIN_DOC,
        },
        ResearchConfig(),
        found,
    )
    assert ok is not None and problems == []
    cited, problems = validate_answer(
        {
            "spoken": "s",
            "blocks": [{"type": "text", "markdown": "A fact [1]."}],
            "document": PLAIN_DOC,
        },
        ResearchConfig(),
        found,
    )
    assert cited is None and any("links block" in p for p in problems)


async def test_a_screen_question_names_the_title_in_the_spoken_opening_and_is_repaired(env, world):
    await with_tv(env)
    bad = {**GOOD, "spoken": "You are watching A video, and the bridge opened in 1932."}
    world.replies = [json.dumps(bad), json.dumps(GOOD)]
    view = await finished(env, (await ask(env, "quick: what is that?"))["id"])
    assert world.kinds().count("write") == 2
    assert "spoken must answer the question first" in world.last_messages[-1]["content"]
    assert view["answer"]["spoken"] == GOOD["spoken"]


async def test_no_search_text_is_shown_when_the_planner_has_nothing_to_search(env, world):
    await with_tv(env)
    world.queries = []
    view = await finished(env, (await ask(env, "What is the capital of France?"))["id"])
    texts = [s["text"] for s in view["steps"] if s["kind"] == "search"]
    assert texts == [research.NO_SEARCH_NEEDED_TEXT]


async def test_a_planner_model_failure_on_a_screen_question_says_the_plan_failed(
    env, world, monkeypatch
):
    await with_tv(env)
    real = world.chat

    async def plan_down(task, messages, **kwargs):
        if messages[0]["content"].startswith("You decide what web search"):
            raise research.LLMError("plan down")
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", plan_down)
    view = await finished(env, (await ask(env, "who is this"))["id"])
    texts = [s["text"] for s in view["steps"] if s["kind"] == "search"]
    assert research.SEARCH_PLAN_FAILED_TEXT in texts
    assert research.NO_SEARCH_NEEDED_TEXT not in texts
    assert not [u for u in world.requests if "/search" in u]


async def test_a_planner_with_the_wrong_key_searches_the_question_as_before(env, world):
    await with_tv(env)
    world.plan_reply = json.dumps({"query": "bridge history"})
    view = await finished(env, (await ask(env, "When was the bridge opened?"))["id"])
    texts = [s["text"] for s in view["steps"] if s["kind"] == "search"]
    assert "Searching: When was the bridge opened?" in texts
    assert research.NO_SEARCH_NEEDED_TEXT not in texts


async def test_a_planner_with_malformed_json_searches_the_question(env, world, monkeypatch):
    await with_tv(env)
    real = world.chat

    async def plan_junk(task, messages, **kwargs):
        if messages[0]["content"].startswith("You decide what web search"):
            return "not json at all"
        return await real(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", plan_junk)
    view = await finished(env, (await ask(env, "When was the bridge opened?"))["id"])
    texts = [s["text"] for s in view["steps"] if s["kind"] == "search"]
    assert "Searching: When was the bridge opened?" in texts


async def test_a_quick_screen_question_with_no_queries_says_no_search_is_needed(env, world):
    await with_tv(env)
    world.queries = []
    view = await finished(env, (await ask(env, "be quick, who is this?"))["id"])
    texts = [s["text"] for s in view["steps"] if s["kind"] == "search"]
    assert texts == [research.NO_SEARCH_NEEDED_TEXT]


async def test_a_slow_quick_frame_is_given_up_after_the_timeout(env, world, monkeypatch):
    await with_tv(env)
    env.cfg.research.quick_vision_timeout_s = 0.05

    async def slow_frame(state):
        await asyncio.sleep(5)
        return JPEG

    monkeypatch.setattr(env.svc.research.frames, "frame", slow_frame)
    view = await finished(env, (await ask(env, "be quick, who is this?"))["id"])
    assert view["status"] == "done"
    texts = [s["text"] for s in view["steps"] if s["kind"] == "vision"]
    assert texts == [research.NO_FRAME_TEXT]
    assert "vision" not in world.kinds()


async def test_an_accurate_frame_is_not_cut_short_by_the_quick_timeout(env, world, monkeypatch):
    await with_tv(env)
    env.cfg.research.quick_vision_timeout_s = 0.05

    async def slow_frame(state):
        await asyncio.sleep(0.2)
        return JPEG

    monkeypatch.setattr(env.svc.research.frames, "frame", slow_frame)
    await finished(env, (await ask(env, "who is this"))["id"])
    assert "vision" in world.kinds()


# ---- the focused video pipeline (UTB-689, plan 1.4) ----------------------------------------------

CARD_VID = "ccccccccccc"
CARD_TITLE = "Some Scientists Say AI Will Never Outsmart Us"
CARD_CHANNEL = "Sabine Hossenfelder"
CARD_TEXT = "The argument is that the machine has no goals of its own. " * 40
CARD = {
    "screen": "browse",
    "title": "Home",
    "focused": {"video_id": CARD_VID, "title": CARD_TITLE, "thumbnail": IMG_URL},
    "visible": [{"video_id": CARD_VID, "title": CARD_TITLE}],
}


def seed_video(env, text=CARD_TEXT, meta=None):
    """The card's transcript and metadata are in the cache, so the question reads them without a fetch."""
    env.svc.transcripts.db.execute(
        "INSERT OR REPLACE INTO transcripts(video_id,lang,source,text,fetched_at) VALUES(?,?,?,?,?)",
        [CARD_VID, "en", "captions", text, time.time()],
    )
    env.svc.transcripts.store_meta(
        CARD_VID,
        meta
        or {
            "title": CARD_TITLE,
            "channel": CARD_CHANNEL,
            "subscriber_count": 1700000,
            "length_s": 900,
        },
    )


async def test_just_summarize_on_a_card_answers_from_its_own_transcript(env, world):
    seed_video(env)
    await with_tv(env, CARD)
    view = await finished(env, (await ask(env, "Just summarize"))["id"])
    assert view["status"] == "done"
    assert set(world.kinds()) == {"write"}
    assert not any("/search" in r for r in world.requests)
    write = world.last_messages[1]["content"]
    assert CARD_CHANNEL in write and CARD_TEXT[:40] in write
    assert "Focused card:" not in write
    row = env.svc.db.one("SELECT intent, pack FROM research_tasks WHERE id=?", [view["id"]])
    assert row["intent"] == "summarize"
    assert json.loads(row["pack"])["body"]["kind"] == "transcript"
    kinds = [s["kind"] for s in view["steps"]]
    assert kinds[:3] == ["context", "resolve", "search"]
    assert [s["text"] for s in view["steps"] if s["kind"] == "search"] == [
        research.NO_SEARCH_NEEDED_TEXT
    ]


async def test_summary_of_a_long_transcript_goes_through_the_condensed_text(env, world):
    env.cfg.research.pack_body_quick_chars = 500
    seed_video(env, text="A long point about the machine. " * 200)
    await with_tv(env, CARD)
    await finished(env, (await ask(env, "be quick, summarize"))["id"])
    write = world.last_messages[1]["content"]
    assert "Condensed transcript of the whole video" in write or "Transcript of the whole" in write


async def test_no_transcript_gives_the_plain_no_read_note_and_no_summary(env, world, fetcher):
    fetcher.text = None
    await with_tv(env, CARD)
    view = await finished(env, (await ask(env, "Just summarize"))["id"])
    assert view["status"] == "done"
    assert "vision" not in world.kinds() and "plan" not in world.kinds()
    write = world.last_messages[1]["content"]
    assert research.NO_BODY_NOTE in write
    assert "Do not summarise it from the title" in write
    resolve = [s["text"] for s in view["steps"] if s["kind"] == "resolve"]
    assert resolve and resolve[0].startswith(research.RESOLVE_GAPS_PREFIX)
    assert "I could not read" not in write and "Some Scientists" not in write.split("Context:")[0]


async def test_a_visual_question_on_the_player_still_calls_vision(env, world):
    seed_video(env)
    await with_tv(env, {**PLAYER, "video_id": CARD_VID})
    await finished(env, (await ask(env, "who is that?"))["id"])
    assert world.kinds()[0] == "vision"
    assert "What the picture shows" in world.last_messages[1]["content"]


async def test_so_far_makes_no_plan_and_no_search(env, world):
    seed_video(env)
    await with_tv(env, {**PLAYER, "video_id": CARD_VID})
    view = await finished(env, (await ask(env, "what happened so far?"))["id"])
    assert view["status"] == "done"
    assert set(world.kinds()) == {"write"}
    assert not any("/search" in r for r in world.requests)


async def test_a_fact_question_still_plans_and_searches(env, world):
    seed_video(env)
    await with_tv(env, {**PLAYER, "video_id": CARD_VID})
    world.queries = ["bridge builders"]
    await finished(env, (await ask(env, "Who built this bridge?"))["id"])
    assert world.kinds()[-2:] == ["plan", "write"]
    assert any("/search" in r for r in world.requests)


def test_the_cache_key_differs_by_intent_and_by_pack_version():
    state = {"screen": "browse", "focused": {"video_id": CARD_VID}}
    base = research.cache_key("Just summarize", state, "quick", 30, "summarize")
    assert base != research.cache_key("Just summarize", state, "quick", 30, "fact")
    assert base == research.cache_key("Just summarize", state, "quick", 30, "summarize")


# ---- prompts and style rules (UTB-690, plan 1.5) ---------------------------------------------------

STYLE_NAMES = ("Some Scientists Say AI Will Never Outsmart Us",)


@pytest.mark.parametrize(
    "spoken,expected",
    [
        ("Sabine argues the machine has no goals of its own.", None),
        ("You are watching a video about machines.", "opening"),
        ("This is a video about machines.", None),
        ("The card on screen shows machines.", "can see"),
        ("The thumbnail shows a man with a cup.", "can see"),
        ("It is titled Some Scientists Say AI Will Never Outsmart Us.", "title"),
        ("Sabine says " + " ".join(["word"] * 61), "at most 60 words"),
    ],
)
def test_style_problems_name_each_rule_the_writer_broke(spoken, expected):
    problems = research.style_problems(spoken, STYLE_NAMES, 60)
    if expected is None:
        assert problems == []
    elif expected == "opening":
        assert any("answer the question first" in p for p in problems)
    elif expected == "can see":
        assert any("can see" in p for p in problems)
    elif expected == "title":
        assert any("title" in p for p in problems)
    else:
        assert any(expected in p for p in problems)


def test_mend_speech_drops_the_forbidden_sentence_and_keeps_the_answer():
    spoken = "The thumbnail shows a man. Sabine argues the machine has no goals of its own."
    mended = research.mend_spoken(spoken, STYLE_NAMES, 60)
    assert mended == "Sabine argues the machine has no goals of its own."


def test_mend_speech_cuts_at_a_sentence_inside_the_word_limit():
    spoken = " ".join(["Alpha beta gamma delta."] * 8)
    mended = research.mend_spoken(spoken, STYLE_NAMES, 10)
    assert mended == "Alpha beta gamma delta. Alpha beta gamma delta."
    assert len(mended.split()) <= 10


def test_the_prompts_carry_the_style_rules_and_the_vision_limit():
    assert "you are watching" in research.SPEECH_STYLE.lower()
    assert "never summarise it from the title" in research.SPEECH_STYLE
    assert "at most 3 sentences" in research.VISION_SYSTEM
    assert "the picture does not tell" in research.VISION_SYSTEM
    assert "Do not describe clothing" in research.VISION_SYSTEM
    assert "never a summary of this video" in research.WRITE_SYSTEM
    assert '{"intent":"...","queries":[...]}' in research.PLAN_SYSTEM
    assert "Use only the context" not in research.WRITE_SYSTEM


SEEN_SPOKEN = "The thumbnail shows a man. Sabine argues the machine has no goals."
CLEAN_SPOKEN = "Sabine argues the machine has no goals."
TEXT_ONLY = {"document": PLAIN_DOC, "blocks": [{"type": "text", "markdown": CLEAN_SPOKEN}]}


async def test_a_spoken_answer_that_names_the_video_as_seen_is_repaired_once(env, world):
    seed_video(env)
    await with_tv(env, CARD)
    bad = {**TEXT_ONLY, "spoken": SEEN_SPOKEN}
    world.replies = [json.dumps(bad), json.dumps({**TEXT_ONLY, "spoken": CLEAN_SPOKEN})]
    view = await finished(env, (await ask(env, "Just summarize"))["id"])
    assert world.kinds().count("write") == 2
    assert "spoken must not say what the viewer can see" in world.last_messages[-1]["content"]
    assert view["answer"]["spoken"] == CLEAN_SPOKEN


async def test_a_second_bad_spoken_answer_is_mended_not_failed(env, world):
    seed_video(env)
    await with_tv(env, CARD)
    bad = {**TEXT_ONLY, "spoken": SEEN_SPOKEN}
    world.replies = [json.dumps(bad), json.dumps(bad)]
    view = await finished(env, (await ask(env, "Just summarize"))["id"])
    assert view["status"] == "done"
    assert view["answer"]["spoken"] == CLEAN_SPOKEN


async def test_the_planner_gets_the_subject_without_the_transcript(env, world):
    seed_video(env)
    await with_tv(env, CARD)
    world.queries = ["machines goals"]
    await finished(env, (await ask(env, "Who built this machine?"))["id"])
    plan_user = world.plan_prompts[-1][1]["content"]
    assert CARD_CHANNEL in plan_user
    assert CARD_TEXT[:40] not in plan_user


async def test_a_long_identity_does_not_cut_the_transcript_out_of_the_writer(env, world):
    env.cfg.research.context_max_chars = 500
    env.cfg.research.pack_identity_max_chars = 1200
    seed_video(env, meta={"title": CARD_TITLE, "channel": CARD_CHANNEL, "description": "d" * 600})
    await with_tv(env, CARD)
    await finished(env, (await ask(env, "Just summarize"))["id"])
    write = world.last_messages[1]["content"]
    assert CARD_CHANNEL in write and CARD_TEXT[:40] in write
