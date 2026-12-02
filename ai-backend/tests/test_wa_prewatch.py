"""Pre-watch: the transcript, the scene analysis an earlier Watched cut left, and a digest per chunk, in the background."""

from __future__ import annotations

import asyncio
import json
import re

from tests.wa_helpers import VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.llm import LLMBusyError

CHUNK = 90


def starts_of(calls) -> list[int]:
    return [int(re.search(r"This stretch \((\d+) s to", c.text).group(1)) for c in calls]


async def settle_job(env, stage, rounds=60):
    job = None
    for _ in range(rounds):
        await stage.wa.tick_all()
        await asyncio.sleep(0.02)
        view = (await env.client.get("/v1/me/watch")).json()["session"]
        job = view["prewatch"]
        if job and job["state"] == "done":
            return job
    return job


async def start_prewatch(env, stage, position=0.0, **body):
    captions(env, VIDEO, talk(0, 100, step=6, length=2))  # 600 s, seven chunks of 90 s
    env.svc.cfg.watchalong.prewatch_commit_s = 0
    env.svc.cfg.watchalong.tick_s = 0.01
    await stage.tv(position=position)
    stage.current = position
    return await stage.start(depth="listen", strategy="prewatch", **body)


async def test_the_whole_video_is_digested_in_chunks_with_progress_and_no_picture_work(env, stage):
    await start_prewatch(env, stage)
    job = await settle_job(env, stage)
    assert job["state"] == "done" and job["chunks_done"] == job["chunks_total"] == 7
    assert job["done_until_s"] == 600 and job["total_s"] == 600
    assert sorted(starts_of(stage.script.of("digest"))) == [i * CHUNK for i in range(7)]
    assert stage.script.of("frame") == [] and stage.frames == []
    assert {c.priority for c in stage.script.of("digest")} == {1}  # background
    assert (
        env.svc.db.one("SELECT COUNT(*) AS n FROM context_items WHERE kind='caption'")["n"] == 100
    )


async def test_chunks_are_taken_from_the_playhead_forward_then_what_was_passed(env, stage):
    await start_prewatch(env, stage, position=300)
    await settle_job(env, stage)
    order = starts_of(stage.script.of("digest"))
    assert order == [270, 360, 450, 540, 0, 90, 180]


async def test_a_stored_scene_analysis_is_used_and_none_is_built(env, stage):
    seg = {
        "segment_id": "S1",
        "grid_filename": "g",
        "start": 100.0,
        "end": 112.0,
        "visual_summary": "A crane lifts a girder.",
        "labels": {"kind": "other", "on_screen_text": "OPENING DAY", "same_as_previous": False},
        "analysis_provenance": {"seen": True},
    }
    unseen = {
        **seg,
        "segment_id": "S2",
        "start": 120.0,
        "end": 130.0,
        "visual_summary": "never seen",
        "analysis_provenance": {"seen": False},
    }
    env.svc.db.execute(
        "INSERT INTO scene_descriptions(cache_key,video_id,video_sha256,settings_key,model,prompt_hash,transcript_hash,json,created_at)"
        " VALUES('k',?,?,?,?,?,?,?,?)",
        [VIDEO, "sha", "sk", "m", "p", "t", json.dumps({"segments": [seg, unseen]}), 1.0],
    )
    await start_prewatch(env, stage)
    await settle_job(env, stage)
    chunk = next(c for c in stage.script.of("digest") if "This stretch (90 s" in c.text)
    assert "A crane lifts a girder" in chunk.text and 'Text on screen: "OPENING DAY"' in chunk.text
    assert "never seen" not in chunk.text
    assert stage.script.of("frame") == []


async def test_a_restart_resumes_without_repeating_a_finished_chunk(env, stage):
    env.svc.cfg.watchalong.prewatch_commit_s = 100000
    env.svc.cfg.watchalong.prewatch_lead_s = 100  # only a little ahead of the viewer at first
    captions(env, VIDEO, talk(0, 100, step=6, length=2))
    env.svc.cfg.watchalong.tick_s = 0.01
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="prewatch")
    for _ in range(30):
        await stage.wa.tick_all()
        await asyncio.sleep(0.02)
    first = starts_of(stage.script.of("digest"))
    assert sorted(first) == [0, 90]
    wa = env.svc.watchalong
    for task in list(wa.sessions["owner"]._tasks):
        task.cancel()
    wa.sessions.clear()
    wa.restore()
    await stage.play(250, step=25)
    for _ in range(30):
        await stage.wa.tick_all()
        await asyncio.sleep(0.02)
    again = starts_of(stage.script.of("digest"))
    assert len(again) == len(set(again)) and set(first) <= set(again) and max(again) > 180


async def test_a_second_viewing_makes_no_model_call(env, stage):
    await start_prewatch(env, stage)
    await settle_job(env, stage)
    await env.client.delete("/v1/me/watch")
    calls = len(stage.script.calls)
    await stage.tv(position=0)
    stage.current = 0
    await stage.start(depth="listen", strategy="prewatch")
    for _ in range(10):
        await stage.wa.tick_all()
        await asyncio.sleep(0.01)
    assert len(stage.script.calls) == calls
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["prewatch"]["state"] == "done"


async def test_a_busy_engine_pauses_the_job(env, stage):
    stage.script.error = lambda call: LLMBusyError("busy") if call.purpose == "digest" else None
    await start_prewatch(env, stage)
    for _ in range(15):
        await stage.wa.tick_all()
        await asyncio.sleep(0.02)
    assert len(stage.script.of("digest")) == 1
    view = (await env.client.get("/v1/me/watch")).json()["session"]
    assert view["prewatch"]["state"] == "waiting" and view["busy_s"] > 0
    stage.script.error = None
    stage.clock.advance(env.svc.cfg.watchalong.busy_pause_s + 1)
    job = await settle_job(env, stage)
    assert job["state"] == "done"


async def test_without_captions_the_job_waits_and_says_so(env, stage):
    env.svc.cfg.watchalong.tick_s = 0.01
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="prewatch")
    for _ in range(5):
        await stage.wa.tick_all()
        await asyncio.sleep(0.01)
    job = (await env.client.get("/v1/me/watch")).json()["session"]["prewatch"]
    assert job["state"] == "waiting" and job["error"] == "waiting for captions"
    assert (await env.client.get("/v1/me/watch")).json()["session"]["captions"] is False


async def test_unusable_digests_fail_the_job_without_spoiling_anything(env, stage):
    stage.script.replies["digest"] = "not json at all"
    await start_prewatch(env, stage)
    for _ in range(40):
        await stage.wa.tick_all()
        await asyncio.sleep(0.01)
    job = (await env.client.get("/v1/me/watch")).json()["session"]["prewatch"]
    assert job["state"] == "failed" and "no usable notes" in job["error"]
    assert env.svc.db.one("SELECT COUNT(*) AS n FROM context_items WHERE kind='digest'")["n"] == 0


async def test_key_moments_and_facts_are_stored_inside_their_chunk(env, stage):
    stage.script.replies["digest"] = lambda call: json.dumps(
        {
            "summary": "S",
            "facts": ["Fact one", "Fact two"],
            "key_moments": [
                {"at_s": 5, "kind": "joke", "why": "pun"},
                {"at_s": 5000, "kind": "bad", "why": "outside"},
            ],
        }
    )
    await start_prewatch(env, stage)
    await settle_job(env, stage)
    rows = env.svc.db.all(
        "SELECT kind,start_s,knows_until_s,text FROM context_items WHERE source='prewatch' AND start_s<90"
    )
    kinds = sorted((r["kind"], r["text"]) for r in rows)
    assert kinds == [
        ("digest", "S"),
        ("fact", "Fact one"),
        ("fact", "Fact two"),
        ("key_moment", "joke: pun"),
    ]
    assert all(r["knows_until_s"] == 90 for r in rows)


async def test_pre_watch_without_captions_stops_after_the_wait_and_says_why(env, stage):
    env.svc.cfg.watchalong.tick_s = 0.01
    env.svc.cfg.watchalong.caption_retry_s = 0.01
    env.svc.cfg.watchalong.prewatch_caption_wait_s = 3
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="prewatch")
    job = None
    for _ in range(200):
        stage.clock.advance(1)
        await stage.wa.tick_all()
        await asyncio.sleep(0.01)
        job = (await env.client.get("/v1/me/watch")).json()["session"]["prewatch"]
        if job["state"] == "failed":
            break
    assert job["state"] == "failed" and job["error"].startswith("no captions yet")
    assert job["stage"] == "captions"


async def test_pre_watch_starts_again_when_the_captions_arrive(env, stage):
    env.svc.cfg.watchalong.tick_s = 0.01
    env.svc.cfg.watchalong.caption_retry_s = 0.01
    env.svc.cfg.watchalong.prewatch_caption_wait_s = 2
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="prewatch")
    for _ in range(40):
        await stage.play(stage.current + 1, step=1)
        view = (await env.client.get("/v1/me/watch")).json()["session"]
        if view["prewatch"]["state"] == "failed":
            break
    assert view["prewatch"]["state"] == "failed"
    captions(env, VIDEO, talk(0, 100, step=6, length=2))
    await stage.play(20, step=1)
    job = await settle_job(env, stage, rounds=200)
    print("DBG", job, stage.wa.session_of("owner").segments()[:1], stage.wa.session_of("owner").alive)
    assert job["state"] == "done" and job["chunks_done"] == job["chunks_total"] == 7

