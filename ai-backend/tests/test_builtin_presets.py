from __future__ import annotations

import pytest

from tests.conftest import OTHER_TOKEN
from tests.test_cuts_api import VID, httpx_client, post_cut, set_transcript, wait_ready
from utubot.config import LLMTask
from utubot.cuts import CUT_JSON_RULES, CUT_SYSTEM
from utubot.prompts import CUT_PRESET_INSTRUCTIONS

BASE = "/v1/cut-presets/builtin"
MINE = "Keep only the part about desserts, nothing else."
ANSWER = {
    "parts": [{"from": 2, "to": 4, "label": "Part"}],
    "summary": "s",
    "kept_s": 15,
}


@pytest.fixture
async def cuts_env(env):
    env.cfg.llm.cuts = LLMTask(model="cutmodel")
    env.cfg.cuts.poll_s = 0.02
    env.cfg.cuts.transcript_wait_s = 60.0
    env.cfg.cuts.wait_ms_cap = 3000
    env.cfg.cuts.default_wait_ms = 0
    env.cfg.captions.job_poll_s = 0.02
    return env


async def built_version(env, preset: str) -> str:
    set_transcript(env.fetcher)
    env.llm.cut_answer = ANSWER
    rid = (await post_cut(env, preset=preset)).json()["request_id"]
    assert (await wait_ready(env, rid))["state"] == "ready"
    return rid


class TestBuiltinPresetApi:
    async def test_list_shows_every_prompt_and_the_read_only_rules(self, cuts_env):
        doc = (await cuts_env.client.get(BASE)).json()
        by_id = {p["id"]: p for p in doc["presets"]}
        assert set(by_id) == {f"cut-{n}" for n in CUT_PRESET_INSTRUCTIONS}
        demo = by_id["cut-demo"]
        assert demo["instruction"] == CUT_PRESET_INSTRUCTIONS["demo"]
        assert demo["default_instruction"] == demo["instruction"] and demo["edited"] is False
        assert demo["editor_rules"] == {"system": CUT_SYSTEM, "reminder": CUT_JSON_RULES}
        shown = (await cuts_env.client.get(f"{BASE}/cut-demo")).json()
        assert shown == demo
        assert (await cuts_env.client.get(f"{BASE}/cut-nope")).status_code == 404

    async def test_edit_marks_it_edited_and_reset_restores_the_default(self, cuts_env):
        put = await cuts_env.client.put(f"{BASE}/cut-demo", json={"instruction": MINE})
        assert put.status_code == 200, put.text
        assert put.json()["instruction"] == MINE and put.json()["edited"] is True
        assert put.json()["default_instruction"] == CUT_PRESET_INSTRUCTIONS["demo"]
        again = (await cuts_env.client.get(f"{BASE}/cut-demo")).json()
        assert again["edited"] is True
        reset = (await cuts_env.client.delete(f"{BASE}/cut-demo")).json()
        assert reset["edited"] is False and reset["instruction"] == CUT_PRESET_INSTRUCTIONS["demo"]

    async def test_the_default_text_is_no_override_and_empty_is_refused(self, cuts_env):
        same = CUT_PRESET_INSTRUCTIONS["demo"]
        put = await cuts_env.client.put(f"{BASE}/cut-demo", json={"instruction": same})
        assert put.json()["edited"] is False
        blank = await cuts_env.client.put(f"{BASE}/cut-demo", json={"instruction": "   "})
        assert blank.status_code == 400

    async def test_overrides_are_per_user_and_not_saved_presets(self, cuts_env):
        await cuts_env.client.put(f"{BASE}/cut-demo", json={"instruction": MINE})
        partner = httpx_client(cuts_env, OTHER_TOKEN)
        try:
            theirs = (await partner.get(f"{BASE}/cut-demo")).json()
            assert theirs["edited"] is False and theirs["instruction"] != MINE
        finally:
            await partner.aclose()
        assert (await cuts_env.client.get("/v1/cut-presets")).json()["presets"] == []
        # A saved preset keeps working next to the override, and deleting it keeps the override.
        saved = (
            await cuts_env.client.post("/v1/cut-presets", json={"label": "A", "prompt": "Keep a."})
        ).json()["preset"]
        assert (await cuts_env.client.delete(f"/v1/cut-presets/{saved['id']}")).status_code == 200
        assert (await cuts_env.client.get(f"{BASE}/cut-demo")).json()["edited"] is True
        assert (await cuts_env.client.delete("/v1/cut-presets/cut-demo")).status_code == 404

    async def test_routes_need_a_login(self, cuts_env):
        import httpx

        anon = httpx.AsyncClient(transport=cuts_env.client._transport, base_url="http://utubot")
        try:
            assert (await anon.get(BASE)).status_code in (401, 403)
            assert (await anon.put(f"{BASE}/cut-demo", json={"instruction": MINE})).status_code in (
                401,
                403,
            )
        finally:
            await anon.aclose()


class TestCutsUseTheOverride:
    async def test_the_model_is_asked_with_the_edited_instruction(self, cuts_env):
        await cuts_env.client.put(f"{BASE}/cut-demo", json={"instruction": MINE})
        await built_version(cuts_env, "cut-demo")
        assert any(MINE in call for call in cuts_env.llm.cut_calls)
        assert not any(CUT_PRESET_INSTRUCTIONS["demo"] in c for c in cuts_env.llm.cut_calls)

    async def test_cut_identity_follows_the_prompt(self, cuts_env):
        svc = cuts_env.app.state.svc
        default_version = svc.cuts._version("cut-demo", CUT_PRESET_INSTRUCTIONS["demo"], None)
        await cuts_env.client.put(f"{BASE}/cut-demo", json={"instruction": MINE})
        edited_version = svc.cuts._version("cut-demo", MINE, None)
        assert edited_version != default_version
        shown = (await cuts_env.client.get(f"{BASE}/cut-demo")).json()
        assert shown["prompt_version"] == edited_version.split(":", 1)[1]

    async def test_edited_and_default_cuts_do_not_answer_for_each_other(self, cuts_env):
        db = cuts_env.app.state.svc.db
        await built_version(cuts_env, "cut-demo")
        before = len(cuts_env.llm.cut_calls)
        await built_version(cuts_env, "cut-demo")  # cached default: no new model call
        assert len(cuts_env.llm.cut_calls) == before
        await cuts_env.client.put(f"{BASE}/cut-demo", json={"instruction": MINE})
        ready = (await cuts_env.client.get(f"/v1/videos/{VID}/cuts")).json()
        demo = next(p for p in ready["presets"] if p["id"] == "cut-demo")
        assert demo.get("state") != "ready"
        await built_version(cuts_env, "cut-demo")
        assert len(cuts_env.llm.cut_calls) > before
        versions = {
            r["version"] for r in db.all("SELECT version FROM cuts WHERE preset_id='cut-demo'")
        }
        assert len(versions) == 2
        # Back to the default: the first cut answers again, with no new model call.
        await cuts_env.client.delete(f"{BASE}/cut-demo")
        calls = len(cuts_env.llm.cut_calls)
        await built_version(cuts_env, "cut-demo")
        assert len(cuts_env.llm.cut_calls) == calls

    async def test_the_default_identity_is_the_one_existing_cuts_have(self, cuts_env):
        await built_version(cuts_env, "cut-demo")
        svc = cuts_env.app.state.svc
        stored = svc.db.one("SELECT version FROM cuts WHERE preset_id='cut-demo'")["version"]
        import hashlib

        expected = (
            "cut:" + hashlib.sha256(CUT_PRESET_INSTRUCTIONS["demo"].encode()).hexdigest()[:16]
        )
        assert stored == expected


def test_cutbench_keeps_the_shipped_defaults():
    from utubot.cutbench import preset_instruction

    assert preset_instruction("cut-demo") == CUT_PRESET_INSTRUCTIONS["demo"]
