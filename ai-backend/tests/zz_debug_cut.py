import asyncio
import pytest
from tests.test_cuts_api import TestForbiddenTranscriptFallback, post_cut


@pytest.mark.asyncio
async def test_debug(cuts_env):
    f = TestForbiddenTranscriptFallback()
    cuts_env.fetcher.meta_extra = {"duration_s": 60}
    cuts_env.cfg.cuts.client_captions_wait_s = 0.2
    await f._forbidden(cuts_env)
    r = await post_cut(cuts_env, preset="cut-demo")
    rid = r.json()["request_id"]
    for _ in range(200):
        doc = (await cuts_env.client.get(f"/v1/cuts/{rid}", params={"wait_ms": 50})).json()
        job = cuts_env.svc.db.one(
            "SELECT status, attempts, error FROM jobs WHERE video_id='abcdefghijk' ORDER BY created_at DESC LIMIT 1"
        )
        print(
            "STATE", doc["state"],
            "| JOB", job["status"], job["attempts"],
            "JOBERR", (job["error"] or "")[:40],
            flush=True,
        )
        if doc["state"] in ("ready", "failed", "dismissed"):
            break
        await asyncio.sleep(0.02)
