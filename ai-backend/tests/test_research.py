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
from utubot.research import Found, Source, detect_mode, extract_page, validate_answer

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

GOOD = {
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
        self.images = {IMG_URL: PNG, WIKI_THUMB: PNG}
        self.headers: dict[str, httpx.Headers] = {}
        self.search_results = None
        self.no_image_search = False
        env.svc.research.transport = httpx.MockTransport(self.handle)
        env.svc.research.resolver = _resolve
        monkeypatch.setattr(env.svc.research.llm, "chat", self.chat)

        async def frame(state):
            return JPEG

        monkeypatch.setattr(env.svc.research.frames, "frame", frame)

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
        if system.startswith("You write web search queries"):
            kind = "plan"
            reply = json.dumps({"queries": self.queries})
        elif system.startswith("You look at one frame"):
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
    assert [s["kind"] for s in view["steps"]] == ["context", "search", "search", "write"]
    assert (
        view["steps"][0]["text"] == "On screen: A video"
        and view["screen"]["video_id"] == "abcdefghijk"
    )
    assert view["answer"]["spoken"].startswith("It is the harbour bridge")
    assert view["frame_url"] is None


async def test_an_accurate_question_looks_at_the_frame_reads_pages_and_cites_sources(env, world):
    await with_tv(env)
    world.queries = ["q1", "q2", "q3", "q4", "q5"]
    view = await finished(env, (await ask(env))["id"])
    assert world.kinds() == ["plan", "vision", "write"] or world.kinds() == [
        "vision",
        "plan",
        "write",
    ]
    searches = [r for r in world.requests if "/search" in r and "categories=general" in r]
    assert len(searches) == env.cfg.research.accurate_queries
    assert any(r == PAGE_URL for r in world.requests)
    kinds = [s["kind"] for s in view["steps"]]
    assert kinds[0] == "context" and "vision" in kinds and "read" in kinds and kinds[-1] == "write"
    assert "A suspension bridge at dusk." in world.last_messages[1]["content"]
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
    await finished(env, (await ask(env, "be quick x"))["id"])
    await finished(env, (await ask(env, "y z"))["id"])
    models = [(k, json.loads(m)) for k, m in world.calls if k != "plan"]
    assert (
        ("write", "fast-alias") in models
        and ("write", "smart-alias") in models
        and ("vision", "eyes") in models
    )


async def test_no_tv_report_still_answers_from_the_question(env, world):
    view = await finished(env, (await ask(env, "be quick, capital of France?"))["id"])
    assert view["status"] == "done" and view["screen"] == {}
    assert view["steps"][0]["text"].startswith("The TV has reported nothing")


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
    bad = {"spoken": "x", "blocks": [{"type": "text", "markdown": "Fact without a source."}]}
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
    return validate_answer({"spoken": "s", "blocks": blocks}, ResearchConfig(), found or _found())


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
        {"blocks": [{"type": "text", "markdown": "It is **blue**. And big. And old."}]},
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
