"""A question is answered from what the persona already knows: one model call, nothing fetched first."""

from __future__ import annotations

import json

from tests.test_research import GOOD, World
from tests.wa_helpers import VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.llm import INTERACTIVE


async def warm_session(env, stage, **body):
    captions(env, VIDEO, talk(0, 80, step=6, length=2))
    await stage.tv(position=0)
    await stage.start(depth="listen", **body)
    await stage.play(40)


async def ask(env, text="Who is that speaking?"):
    res = await env.client.post("/v1/me/watch/ask", json={"text": text, "source": "voice"})
    assert res.status_code == 202, res.text
    return res.json()["id"]


async def test_an_ask_makes_exactly_one_model_call_and_no_fetch(env, stage, monkeypatch):
    await warm_session(env, stage, strategy="live")
    fetched = {"captions": 0, "frames": len(stage.frames), "research": 0}
    real = env.svc.transcripts.cached

    def counting(video_id):
        fetched["captions"] += 1
        return real(video_id)

    monkeypatch.setattr(env.svc.transcripts, "cached", counting)
    monkeypatch.setattr(
        env.svc.research, "submit", lambda *a, **k: fetched.__setitem__("research", 1)
    )
    calls_before = len(stage.script.calls)
    tasks_before = env.svc.db.one("SELECT COUNT(*) AS n FROM research_tasks")["n"]
    qid = await ask(env)
    await stage.wa.settle()
    new = stage.script.calls[calls_before:]
    assert [c.purpose for c in new] == ["answer"]
    assert new[0].priority == INTERACTIVE and "Who is that speaking?" in new[0].text
    assert "line 5" in new[0].text  # the warm prefix: what was said so far, already in the prompt
    assert fetched == {"captions": 0, "frames": len(stage.frames), "research": 0}
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM research_tasks")["n"] == tasks_before
    items = (await stage.events())["items"]
    answer = next(i for i in items if i["kind"] == "answer")
    assert (
        answer["reply_to"] == qid and answer["state"] == "released" and answer["speech"] == "ready"
    )
    question = next(i for i in items if i["kind"] == "question")
    assert question["id"] == qid and question["role"] == "viewer"


async def test_an_ask_in_pre_watch_builds_its_prompt_from_the_stored_notes_with_one_call(
    env, stage
):
    await warm_session(env, stage, strategy="prewatch")
    calls_before = len(stage.script.calls)
    await ask(env)
    await stage.wa.settle()
    new = stage.script.calls[calls_before:]
    assert [c.purpose for c in new] == ["answer"]
    assert "Summary of what has happened so far" in new[0].text


async def test_an_answer_that_needs_the_web_comes_first_and_the_check_follows(
    env, stage, monkeypatch
):
    world = World(env, monkeypatch)
    world.replies = [json.dumps(GOOD)]
    await warm_session(env, stage, strategy="live")
    stage.script.replies["answer"] = json.dumps(
        {"say": "I think so, let me check.", "research": "harbour bridge opening year"}
    )
    qid = await ask(env, "When did the bridge open?")
    for _ in range(100):
        await stage.wa.settle()
        items = (await stage.events())["items"]
        if any(i["kind"] == "research" for i in items):
            break
        await __import__("asyncio").sleep(0.05)
    items = (await stage.events())["items"]
    kinds = [i["kind"] for i in items if i["role"] == "persona" and i["kind"] != "remark"]
    assert kinds[:2] == ["answer", "research"]
    follow = next(i for i in items if i["kind"] == "research")
    assert (
        follow["reply_to"] == qid and follow["research_task_id"] and follow["state"] == "released"
    )
    row = env.svc.db.one(
        "SELECT no_future, background FROM research_tasks WHERE id=?", [follow["research_task_id"]]
    )
    assert (row["no_future"], row["background"]) == (
        1,
        0,
    )  # a question's research is not a background job


async def test_ask_refusals_and_a_failing_model(env, stage):
    none = await env.client.post("/v1/me/watch/ask", json={"text": "hi", "source": "text"})
    assert none.status_code == 409
    await warm_session(env, stage, strategy="live")
    assert (
        await env.client.post("/v1/me/watch/ask", json={"text": "  ", "source": "text"})
    ).status_code == 400
    assert (
        await env.client.post("/v1/me/watch/ask", json={"text": "x" * 600, "source": "text"})
    ).status_code == 400
    assert (
        await env.client.post("/v1/me/watch/ask", json={"text": "hi", "source": "dream"})
    ).status_code == 400
    assert (await env.client.post("/v1/me/watch/ask", json={"text": 5})).status_code == 400
    from utubot.llm import LLMError

    stage.script.error = lambda call: LLMError("down") if call.purpose == "answer" else None
    await ask(env, "Who is that speaking now?")
    await stage.wa.settle()
    answers = [i for i in (await stage.events())["items"] if i["kind"] == "answer"]
    assert answers and "could not answer" in answers[-1]["text"]


async def test_too_many_unanswered_questions_are_refused(env, stage):
    await warm_session(env, stage, strategy="live")
    for i in range(3):
        env.svc.db.execute(
            "INSERT INTO utterances(user,room_session_id,at,role,kind,text,state) VALUES('owner',?,?,?,?,?,?)",
            [stage.session().id, 1.0, "viewer", "question", f"q{i}", "shown"],
        )
    res = await env.client.post("/v1/me/watch/ask", json={"text": "one more", "source": "text"})
    assert res.status_code == 429


async def test_an_answer_is_published_only_when_its_voice_is_ready(env, stage):
    import asyncio

    await warm_session(env, stage, strategy="live")
    gate = asyncio.Event()
    real = stage.voice.speak

    async def slow(text, voice, language):
        await gate.wait()
        return await real(text, voice, language)

    stage.voice.speak = slow
    await ask(env)
    await asyncio.sleep(0.05)
    assert not [i for i in (await stage.events())["items"] if i["kind"] == "answer"]
    gate.set()
    await stage.wa.settle()
    answer = next(i for i in (await stage.events())["items"] if i["kind"] == "answer")
    assert answer["speech"] == "ready" and answer["state"] == "released"
