from __future__ import annotations

import pytest

from tests.conftest import OTHER_TOKEN
from tests.test_cuts_api import VID, set_transcript, wait_ready
from utubot.config import LLMTask
from utubot.cuts import CutService


@pytest.fixture
async def cuts_env(env):
    env.cfg.llm.cuts = LLMTask(model="cutmodel")
    env.cfg.cuts.poll_s = 0.02
    env.cfg.cuts.transcript_wait_s = 60.0
    env.cfg.cuts.wait_ms_cap = 3000
    env.cfg.cuts.default_wait_ms = 0
    env.cfg.captions.job_poll_s = 0.02
    return env


SECOND_VID = "bcdefghijkl"
FIRST_PROMPT = "Keep only the funny scenes with the dog, drop the long dialogue"
SECOND_PROMPT = "Only the final chase"


async def describe(env, prompt: str, video_id: str = VID) -> dict:
    r = await env.client.post(f"/v1/videos/{video_id}/cuts", json={"prompt": prompt})
    assert r.status_code == 200, r.text
    return await wait_ready(env, r.json()["request_id"])


def build_answer(env) -> None:
    env.llm.cut_answer = {
        "parts": [{"from": 2, "to": 4, "label": "The demo"}],
        "summary": "The demo part.",
        "kept_s": 15,
    }


class TestNames:
    def test_auto_name_is_the_first_words(self):
        assert CutService.auto_cut_name(FIRST_PROMPT) == "Keep only the funny scenes..."
        assert CutService.auto_cut_name("Short one.") == "Short one"

    def test_same_words_one_key(self):
        assert CutService.prompt_key("Only  the FINAL chase") == CutService.prompt_key(
            SECOND_PROMPT
        )


class TestOwnCuts:
    async def test_two_described_cuts_are_listed_side_by_side(self, cuts_env):
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        first = await describe(cuts_env, FIRST_PROMPT)
        second = await describe(cuts_env, SECOND_PROMPT)
        assert first["state"] == second["state"] == "ready"
        assert first["id"] != second["id"]

        r = await cuts_env.client.get("/v1/own-cuts", params={"video_id": VID})
        assert r.status_code == 200, r.text
        cuts = r.json()["cuts"]
        assert {c["prompt"] for c in cuts} == {FIRST_PROMPT, SECOND_PROMPT}
        by_prompt = {c["prompt"]: c for c in cuts}
        entry = by_prompt[FIRST_PROMPT]
        assert entry["state"] == "ready"
        assert entry["name"] == "Keep only the funny scenes..."
        assert entry["parts"] == 1
        assert entry["cut"]["parts"][0]["label"] == "The demo"
        assert entry["kept_s"] > 0
        assert entry["request_id"] == first["id"]

    async def test_rename_sticks_and_empty_name_resets(self, cuts_env):
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        await describe(cuts_env, SECOND_PROMPT)
        key = CutService.prompt_key(SECOND_PROMPT)
        r = await cuts_env.client.put(f"/v1/own-cuts/{key}", json={"name": "  Chase  "})
        assert r.json()["name"] == "Chase"
        cuts = (await cuts_env.client.get("/v1/own-cuts")).json()["cuts"]
        assert cuts[0]["name"] == "Chase"
        await cuts_env.client.put(f"/v1/own-cuts/{key}", json={"name": ""})
        cuts = (await cuts_env.client.get("/v1/own-cuts")).json()["cuts"]
        assert cuts[0]["name"] == "Only the final chase"

    async def test_other_title_description_is_offered_and_builds_without_overwrite(self, cuts_env):
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        await describe(cuts_env, FIRST_PROMPT)
        key = CutService.prompt_key(FIRST_PROMPT)

        r = await cuts_env.client.get("/v1/own-cuts", params={"video_id": SECOND_VID})
        body = r.json()
        assert body["cuts"] == []
        assert [e["key"] for e in body["elsewhere"]] == [key]
        assert body["elsewhere"][0]["state"] == "none"

        r = await cuts_env.client.post(
            f"/v1/videos/{SECOND_VID}/own-cuts", json={"keys": [key, "nosuchkey"]}
        )
        assert r.status_code == 200, r.text
        results = r.json()["results"]
        assert results[0]["key"] == key and results[0]["request_id"]
        assert results[1]["error"]

        mine = (await cuts_env.client.get("/v1/own-cuts", params={"video_id": VID})).json()
        assert mine["cuts"][0]["state"] == "ready"  # the first title's cut is untouched
        there = (await cuts_env.client.get("/v1/own-cuts", params={"video_id": SECOND_VID})).json()
        assert [c["key"] for c in there["cuts"]] == [key]
        assert there["elsewhere"] == []

    async def test_build_selected_queues_several_at_once(self, cuts_env):
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        await describe(cuts_env, FIRST_PROMPT)
        await describe(cuts_env, SECOND_PROMPT)
        keys = [CutService.prompt_key(p) for p in (FIRST_PROMPT, SECOND_PROMPT)]
        r = await cuts_env.client.post(f"/v1/videos/{SECOND_VID}/own-cuts", json={"keys": keys})
        results = r.json()["results"]
        assert len(results) == 2
        assert len({x["request_id"] for x in results}) == 2

    async def test_other_users_cuts_are_not_listed(self, cuts_env):
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        await describe(cuts_env, FIRST_PROMPT)
        r = await cuts_env.client.get(
            "/v1/own-cuts", headers={"Authorization": f"Bearer {OTHER_TOKEN}"}
        )
        assert r.json()["cuts"] == []
