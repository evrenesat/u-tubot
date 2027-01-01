from __future__ import annotations

import pytest

from tests.test_cuts_api import VID, set_transcript, wait_ready
from tests.test_cuts_longvideo import LongVideoModel
from utubot.config import LLMTask
from utubot.cut_brief import CHECK_SYSTEM
from utubot.cuts import CutService
from utubot.llm import LLMBusyError
from utubot.prompts import CUT_PRESET_INSTRUCTIONS


@pytest.fixture
async def cuts_env(env):
    env.cfg.llm.cuts = LLMTask(model="cutmodel")
    env.cfg.llm.cuts_director = LLMTask(model="directormodel", feature="cuts_director")
    env.cfg.cuts.poll_s = 0.02
    env.cfg.cuts.transcript_wait_s = 60.0
    env.cfg.cuts.wait_ms_cap = 3000
    env.cfg.cuts.default_wait_ms = 0
    env.cfg.captions.job_poll_s = 0.02
    return env


FIRST_PROMPT = "Keep only the funny scenes with the dog, drop the long dialogue"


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


class TestDirectorBrief:
    async def test_a_described_request_asks_one_brief_and_the_cut_holds_its_keep_line(
        self, cuts_env
    ):
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        cuts_env.llm.brief_answer = {
            "reading": "Keep the funny scenes with the dog and drop the long dialogue.",
            "keep": ["funny scenes with the dog"],
            "drop": ["long dialogue"],
            "target_s": None,
            "needs_picture": False,
        }
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "ready", doc
        assert len(cuts_env.llm.brief_calls) == 1
        assert FIRST_PROMPT in cuts_env.llm.brief_calls[0]
        assert "Keep: funny scenes with the dog" in cuts_env.llm.cut_calls[0]
        assert doc["cut"]["brief"] == {
            "reading": "Keep the funny scenes with the dog and drop the long dialogue.",
            "keep": ["funny scenes with the dog"],
            "drop": ["long dialogue"],
            "target_s": None,
            "needs_picture": False,
        }

    async def test_without_the_table_no_brief_is_asked(self, cuts_env):
        cuts_env.cfg.llm.cuts_director = None
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "ready", doc
        assert cuts_env.llm.brief_calls == []
        assert "brief" not in doc["cut"]

    async def test_a_busy_director_leaves_the_cut_ready_without_a_brief(self, cuts_env):
        cuts_env.llm.busy_models = {"directormodel"}
        cuts_env.cfg.llm.retry_max_attempts = 1
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "ready", doc
        assert doc["cut"].get("brief") is None
        assert len(cuts_env.llm.cut_calls) == 1
        log = cuts_env.svc.jobs.events.list(doc["job_id"])
        assert any(e["stage"] == "model" and e["status"] == "warn" for e in log)

    async def test_a_preset_gets_no_brief_call(self, cuts_env):
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        r = await cuts_env.client.post(f"/v1/videos/{VID}/cuts", json={"preset": "cut-demo"})
        assert r.status_code == 200, r.text
        doc = await wait_ready(cuts_env, r.json()["request_id"])
        assert doc["state"] == "ready", doc
        assert cuts_env.llm.brief_calls == []


class TestDirectorKeepGuard:
    KEEP_BRIEF = {
        "reading": "Keep only the conclusion and the explanation.",
        "keep": ["the conclusion", "the explanation"],
        "drop": [],
        "target_s": None,
        "needs_picture": False,
    }
    DROP_BRIEF = {
        "reading": "Drop the long dialogue.",
        "keep": [],
        "drop": ["the long dialogue"],
        "target_s": None,
        "needs_picture": False,
    }
    SMALL_ANSWER = {
        "parts": [{"from": 1, "to": 2, "label": "The conclusion"}],
        "summary": "Only the conclusion.",
        "kept_s": 10,
    }

    async def test_a_brief_naming_what_to_keep_may_keep_a_small_part(self, cuts_env):
        set_transcript(cuts_env.fetcher, n=40)
        cuts_env.llm.brief_answer = self.KEEP_BRIEF
        cuts_env.llm.cut_answer = self.SMALL_ANSWER
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "ready", doc.get("error")

    async def test_a_brief_with_only_drop_entries_still_refuses_a_small_part(self, cuts_env):
        set_transcript(cuts_env.fetcher, n=40)
        cuts_env.llm.brief_answer = self.DROP_BRIEF
        cuts_env.llm.cut_answer = self.SMALL_ANSWER
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "failed"
        assert "remove almost everything" in doc["error"]

    async def test_without_the_director_a_small_part_is_still_refused(self, cuts_env):
        cuts_env.cfg.llm.cuts_director = None
        set_transcript(cuts_env.fetcher, n=40)
        cuts_env.llm.cut_answer = self.SMALL_ANSWER
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "failed"
        assert "remove almost everything" in doc["error"]

    async def test_a_brief_that_keeps_everything_is_still_nothing_to_cut(self, cuts_env):
        set_transcript(cuts_env.fetcher, n=40)
        cuts_env.llm.brief_answer = self.KEEP_BRIEF
        cuts_env.llm.cut_answer = {
            "parts": [{"from": 1, "to": 40, "label": "Everything"}],
            "summary": "All of it.",
            "kept_s": 200,
        }
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "failed"
        assert "Nothing to cut" in doc["error"]


class TestDirectorIdentity:
    def version_for(self, env, preset_id, instruction, mode):
        service = env.svc.cuts
        director = service._director(preset_id, mode)
        return service._version(
            preset_id,
            instruction,
            None,
            director=director.model if director else None,
        )

    async def test_preset_and_watched_described_versions_ignore_the_table(self, cuts_env):
        template = CUT_PRESET_INSTRUCTIONS["demo"]
        cuts_env.cfg.llm.cuts_director = None
        preset_without = self.version_for(cuts_env, "cut-demo", template, "quick")
        watched_without = self.version_for(cuts_env, None, FIRST_PROMPT, "watched")
        cuts_env.cfg.llm.cuts_director = LLMTask(model="directormodel", feature="cuts_director")
        assert self.version_for(cuts_env, "cut-demo", template, "quick") == preset_without
        assert self.version_for(cuts_env, None, FIRST_PROMPT, "watched") == watched_without
        quick_with = self.version_for(cuts_env, None, FIRST_PROMPT, "quick")
        assert quick_with != CutService._version(
            cuts_env.svc.cuts, None, FIRST_PROMPT, None, director=None
        )

    async def test_a_described_cut_stored_before_the_table_is_not_ready_after(self, cuts_env):
        cuts_env.cfg.llm.cuts_director = None
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "ready", doc
        assert cuts_env.svc.cuts._ready_cut(VID, FIRST_PROMPT) is not None
        cuts_env.cfg.llm.cuts_director = LLMTask(model="directormodel", feature="cuts_director")
        assert cuts_env.svc.cuts._ready_cut(VID, FIRST_PROMPT) is None


class TestDirectorCheck:
    async def test_a_problem_rebuilds_the_cut_once_with_the_problem(self, cuts_env):
        set_transcript(cuts_env.fetcher)
        cuts_env.llm.cut_answers = [
            {
                "parts": [{"from": 2, "to": 4, "label": "First"}],
                "summary": "First cut.",
                "kept_s": 15,
            },
            {
                "parts": [{"from": 2, "to": 6, "label": "Second"}],
                "summary": "Second cut.",
                "kept_s": 25,
            },
        ]
        cuts_env.llm.check_answers = [{"ok": False, "problem": "The long dialogue is still kept."}]
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "ready", doc
        assert len(cuts_env.llm.check_calls) == 1
        assert len(cuts_env.llm.cut_calls) == 2
        assert (
            "A check of the first cut found: The long dialogue is still kept."
            in cuts_env.llm.cut_calls[1]
        )
        assert doc["cut"]["parts"][0]["label"] == "Second"
        check_user = cuts_env.llm.check_calls[0]
        kept, dropped = check_user.split("Lines left out of the cut:")
        assert "#2 [" in kept and "#4 [" in kept
        assert "#1 [" in dropped and "#5 [" in dropped

    async def test_a_check_that_is_ok_leaves_one_cut_call(self, cuts_env):
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        cuts_env.llm.check_answers = [{"ok": True, "problem": ""}]
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "ready", doc
        assert len(cuts_env.llm.check_calls) == 1
        assert len(cuts_env.llm.cut_calls) == 1

    async def test_a_refused_rebuild_leaves_the_first_cut_ready(self, cuts_env):
        set_transcript(cuts_env.fetcher)
        bad = {"parts": [{"from": 40, "to": 99}]}
        cuts_env.llm.cut_answers = [
            {
                "parts": [{"from": 2, "to": 4, "label": "First"}],
                "summary": "First cut.",
                "kept_s": 15,
            },
            bad,
            bad,
        ]
        cuts_env.llm.check_answers = [{"ok": False, "problem": "The long dialogue is still kept."}]
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "ready", doc
        assert doc["cut"]["parts"][0]["label"] == "First"
        assert len(cuts_env.llm.check_calls) == 1
        log = cuts_env.svc.jobs.events.list(doc["job_id"])
        assert any(e["stage"] == "model" and e["status"] == "warn" for e in log)

    async def test_a_busy_check_leaves_the_first_cut_ready(self, cuts_env, monkeypatch):
        set_transcript(cuts_env.fetcher)
        build_answer(cuts_env)
        llm = cuts_env.svc.cuts.llm
        original = llm.chat_json

        async def busy_check(task, messages, **kwargs):
            if messages[0]["content"].startswith(CHECK_SYSTEM):
                raise LLMBusyError("The model is busy.")
            return await original(task, messages, **kwargs)

        monkeypatch.setattr(llm, "chat_json", busy_check)
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "ready", doc
        assert doc["cut"]["parts"][0]["label"] == "The demo"
        assert len(cuts_env.llm.cut_calls) == 1
        log = cuts_env.svc.jobs.events.list(doc["job_id"])
        assert any(e["stage"] == "model" and e["status"] == "warn" for e in log)

    async def test_a_transcript_that_does_not_fit_one_pass_gets_no_check_call(self, cuts_env):
        set_transcript(cuts_env.fetcher, n=120, seconds_each=5.0)
        cuts_env.cfg.cuts.max_input_tokens = 1500
        cuts_env.cfg.cuts.map_chunk_tokens = 1500
        cuts_env.llm.cut_answer = LongVideoModel()
        doc = await describe(cuts_env, FIRST_PROMPT)
        assert doc["state"] == "ready", doc
        assert len(cuts_env.llm.brief_calls) == 1
        assert cuts_env.llm.check_calls == []
