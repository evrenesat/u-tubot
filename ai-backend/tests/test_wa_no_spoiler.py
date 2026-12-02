"""The spoiler rule: nothing after the playhead reaches a prompt or a remark. One reader, two marker tests."""

from __future__ import annotations

import json
from pathlib import Path

from tests.test_research import World
from tests.wa_helpers import HIGH, MARKER, VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.watchalong.context import KIND_SCENE

SRC = Path(__file__).resolve().parents[1] / "src" / "utubot"
ALLOWED_READERS = {SRC / "watchalong" / "context.py", SRC / "watchalong" / "schema.py"}


def lines_with_marker_at(marker_at: float):
    lines = talk(0, 100, step=6, length=2)
    return [(s, e, f"{t} {MARKER}" if abs(s - marker_at) < 1 else t) for s, e, t in lines]


def all_prompt_text(stage) -> str:
    return "\n".join(c.text for c in stage.script.calls)


async def test_a_marker_word_after_the_playhead_never_reaches_a_prompt(env, stage):
    captions(env, VIDEO, lines_with_marker_at(300))
    stage.script.replies["decision"] = [HIGH]
    await stage.tv(position=0)
    await stage.start(strategy="live")
    await stage.play(120)
    ask = await env.client.post(
        "/v1/me/watch/ask", json={"text": "What happens next?", "source": "text"}
    )
    assert ask.status_code == 202
    await stage.wa.settle()
    assert stage.script.of("decision") and stage.script.of("answer") and stage.script.of("frame")
    assert MARKER not in all_prompt_text(stage)
    items = (await stage.events())["items"]
    assert not any(MARKER in i["text"] for i in items)
    assert MARKER not in stage.session().prefix.prefix_text()
    await stage.play(310)
    await env.client.post("/v1/me/watch/ask", json={"text": "And now?", "source": "text"})
    await stage.wa.settle()
    assert MARKER in stage.script.of("answer")[-1].text  # it reaches a prompt once it has been seen


async def test_a_forward_seek_leaves_the_skipped_part_out(env, stage):
    captions(env, VIDEO, lines_with_marker_at(306))
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(30)
    stage.clock.advance(5)
    await stage.tv(position=400)  # the viewer jumps ahead
    stage.current = 400
    await stage.wa.tick_all()
    await stage.play(430)
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["skipped"] and view["skipped"][0][1] >= 400
    assert (
        MARKER not in all_prompt_text(stage) and MARKER not in stage.session().prefix.prefix_text()
    )
    seen = stage.session().visible()
    assert not any(MARKER in i.text for i in seen)
    assert all(i.end_s <= 30.5 or i.start_s >= 399 for i in seen)


async def test_a_rewind_does_not_lower_what_is_known_and_adds_nothing(env, stage):
    captions(env, VIDEO, talk(0, 100, step=6, length=2))
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    await stage.play(60)
    seen = stage.session().seen_until_s
    stage.clock.advance(5)
    await stage.tv(position=10)
    stage.current = 10
    await stage.wa.tick_all()
    assert stage.session().seen_until_s == seen
    assert stage.session().skipped == []


async def test_pre_watch_digests_stay_hidden_until_their_chunk_has_been_passed(env, stage):
    captions(env, VIDEO, lines_with_marker_at(486))
    env.svc.cfg.watchalong.prewatch_commit_s = 0
    stage.script.replies["digest"] = lambda call: json.dumps(
        {
            "summary": "Chunk notes " + (MARKER if MARKER in call.text else "plain"),
            "facts": [],
            "key_moments": [],
        }
    )
    await stage.tv(position=0)
    await stage.start(strategy="prewatch")
    await stage.play(120)
    for _ in range(40):
        await stage.wa.tick_all()
        job = (await env.client.get("/v1/me/watch")).json()["session"]["prewatch"]
        if job and job["state"] == "done":
            break
        await __import__("asyncio").sleep(0.02)
    assert job["state"] == "done"
    assert any(MARKER in c.text for c in stage.script.of("digest"))  # the planner saw that chunk
    await env.client.post(
        "/v1/me/watch/ask", json={"text": "Tell me about minute eight", "source": "text"}
    )
    await stage.wa.settle()
    answer = stage.script.of("answer")[-1]
    assert "Chunk notes plain" in answer.text and MARKER not in answer.text
    for call in stage.script.of("decision"):
        assert MARKER not in call.text


async def test_research_for_a_remark_reads_no_transcript_after_the_position(
    env, stage, monkeypatch
):
    world = World(env, monkeypatch)
    captions(env, VIDEO, lines_with_marker_at(42))
    await stage.tv(position=30)
    stage.current = 30
    state = {"screen": "player", "video_id": VIDEO, "position_s": 30.0}
    plain = env.svc.research._transcript_near(state)
    safe = env.svc.research._transcript_near(state, no_future=True)
    assert MARKER in plain and MARKER not in safe
    assert "line 4 " in safe and "line 6 " not in safe  # lines that ended before 30 s only
    task = env.svc.research.submit("owner", "who", "quick", None, no_future=True, background=True)
    row = env.svc.db.one(
        "SELECT no_future, background, cache_key FROM research_tasks WHERE id=?", [task["id"]]
    )
    assert (row["no_future"], row["background"]) == (1, 1) and row["cache_key"].endswith(":wa")
    assert world is not None


def test_only_the_context_module_reads_the_context_table():
    hits = [
        p
        for p in SRC.rglob("*.py")
        if "context_items" in p.read_text() and p not in ALLOWED_READERS
    ]
    assert hits == []
    assert KIND_SCENE  # the kinds are importable for the page logic
