from __future__ import annotations

import asyncio

import httpx
import pytest

from tests import test_cuts_api
from tests.test_cuts_api import post_cut, set_transcript, wait_ready
from utubot.llm import RETRYABLE_STATUS


@pytest.fixture
async def cut_env(env):
    return await test_cuts_api.cuts_env.__wrapped__(env)


PRESETS = ("cut-demo", "cut-no-filler", "cut-answer")
ANSWER = {"parts": [{"from": 1, "to": 3, "label": "Start"}], "summary": "s", "kept_s": 15}


async def ask_in_order(env) -> list[str]:
    ids = []
    for preset in PRESETS:
        ids.append((await post_cut(env, preset=preset)).json()["request_id"])
        await asyncio.sleep(0.05)
    return ids


class TestModelQueue:
    async def test_three_cuts_on_one_slot_finish_in_order(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        cut_env.llm.slots = asyncio.Semaphore(1)
        cut_env.llm.delay_s = 0.6
        cut_env.cfg.cuts.max_active_per_user = 3
        ids = await ask_in_order(cut_env)
        seen: set[tuple[str, int]] = set()
        for _ in range(60):
            for rid in ids:
                card = (await cut_env.client.get(f"/v1/cuts/{rid}")).json()
                if card.get("ahead") is not None:
                    seen.add((card["stage"], card["ahead"]))
            await asyncio.sleep(0.02)
        assert ("queued", 1) in seen
        docs = [await wait_ready(cut_env, rid, wait_ms=10000) for rid in ids]
        assert [d["state"] for d in docs] == ["ready"] * 3, [d.get("error") for d in docs]
        assert cut_env.llm.max_active == 1
        done = [cut_env.svc.cuts._row(rid)["finished_at"] for rid in ids]
        assert done == sorted(done)

    async def test_a_long_wait_in_the_model_service_is_not_a_failure(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        cut_env.llm.slots = asyncio.Semaphore(0)
        seen: list[float | None] = []
        post = cut_env.svc.llm._http.post

        async def spy(*args, **kwargs):
            seen.append(kwargs.get("timeout"))
            return await post(*args, **kwargs)

        cut_env.svc.llm._http.post = spy
        rid = (await post_cut(cut_env, preset="cut-demo")).json()["request_id"]
        await asyncio.sleep(0.3)
        cut_env.llm.slots.release()
        doc = await wait_ready(cut_env, rid, wait_ms=10000)
        assert doc["state"] == "ready", doc.get("error")
        assert seen and min(t for t in seen if t) > cut_env.cfg.llm.deadline_interactive_s


class TestTransientFailures:
    async def test_a_timeout_is_retried(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        cut_env.cfg.llm.retry_base_s = 0.01
        post = cut_env.svc.llm._http.post
        left = {"n": 1}

        async def flaky(*args, **kwargs):
            if left["n"] > 0:
                left["n"] -= 1
                raise httpx.ReadTimeout("slow")
            return await post(*args, **kwargs)

        cut_env.svc.llm._http.post = flaky
        rid = (await post_cut(cut_env, preset="cut-demo")).json()["request_id"]
        doc = await wait_ready(cut_env, rid, wait_ms=10000)
        assert doc["state"] == "ready", doc.get("error")
        assert left["n"] == 0

    async def test_busy_answers_are_retried_with_backoff(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        cut_env.cfg.llm.retry_base_s = 0.01
        cut_env.cfg.llm.retry_max_attempts = 2
        cut_env.cfg.cuts.model_busy_backoff_s = 0.01
        assert 503 in RETRYABLE_STATUS
        cut_env.llm.busy_first = 4
        rid = (await post_cut(cut_env, preset="cut-demo")).json()["request_id"]
        doc = await wait_ready(cut_env, rid, wait_ms=10000)
        assert doc["state"] == "ready", doc.get("error")

    async def test_a_hard_failure_still_surfaces_with_its_reason(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.fail_status = 500
        cut_env.cfg.cuts.model_busy_backoff_s = 0.01
        rid = (await post_cut(cut_env, preset="cut-demo")).json()["request_id"]
        doc = await wait_ready(cut_env, rid, wait_ms=10000)
        assert doc["state"] == "failed"
        assert doc["error"]

    async def test_a_busy_model_that_never_answers_fails_after_the_retries(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.busy_first = 1000
        cut_env.cfg.llm.retry_base_s = 0.01
        cut_env.cfg.cuts.model_busy_retries = 1
        cut_env.cfg.cuts.model_busy_backoff_s = 0.01
        rid = (await post_cut(cut_env, preset="cut-demo")).json()["request_id"]
        doc = await wait_ready(cut_env, rid, wait_ms=10000)
        assert doc["state"] == "failed" and "busy" in doc["error"].lower()
