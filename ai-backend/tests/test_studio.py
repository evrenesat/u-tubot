"""The cut studio: what a build keeps (frames, model calls), how long, and how it is searched."""

from __future__ import annotations

import time

import pytest

from tests.conftest import OTHER_TOKEN
from tests.synth_video import ffmpeg_available
from tests.test_cuts_api import httpx_client
from tests.test_cuts_watched import (
    VID,
    post_watched,
    set_transcript,
    store_video,
    wait_ready,
    watched_env,  # noqa: F401  (fixture)
)
from utubot.config import StudioConfig
from utubot.studio import (
    ELIDED,
    IMAGE_NOTE,
    compact_messages,
    task_line,
)
from utubot.watch import watched_deps_installed

needs_video = pytest.mark.skipif(
    not watched_deps_installed() or not ffmpeg_available(), reason="ffmpeg and Pillow are required"
)

DAY_S = 86400


class TestCompactMessages:
    def test_a_picture_becomes_a_note_and_a_long_user_message_keeps_its_ends(self):
        conf = StudioConfig(message_head_chars=300, message_tail_chars=200)
        long = "Task: remove the intro\n" + "x" * 5000 + "\nAnswer with the JSON object."
        out = compact_messages(
            [
                {"role": "system", "content": "s" * 2000},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "describe"},
                        {
                            "type": "image_url",
                            "image_url": {"url": "data:image/jpeg;base64," + "A" * 4000},
                        },
                    ],
                },
                {"role": "user", "content": long},
            ],
            conf,
        )
        assert out[0]["content"] == "s" * 2000, "the system message stays whole"
        assert "base64" not in out[1]["content"]
        assert IMAGE_NOTE.format(kb=2) in out[1]["content"]
        assert out[2]["content"].startswith("Task: remove the intro")
        assert out[2]["content"].endswith("Answer with the JSON object.")
        assert ELIDED.format(n=len(long) - 500).strip() in out[2]["content"]
        assert len(out[2]["content"]) < 800
        assert task_line(out) == "remove the intro"


@pytest.fixture
def studio_env(watched_env):  # noqa: F811
    return watched_env


async def build_watched(env, tmp_path, preset="cut-demo"):
    await store_video(env, tmp_path)
    set_transcript(env.fetcher)
    env.llm.cut_answer = {
        "parts": [{"from": 1, "to": 4, "label": "The demo"}],
        "summary": "The demo.",
        "kept_s": 20,
    }
    r = await post_watched(env, preset=preset)
    doc = await wait_ready(env, r.json()["request_id"])
    assert doc["state"] == "ready", doc["error"]
    return doc


@needs_video
class TestWatchedBuildArtifacts:
    async def test_frames_descriptions_and_every_model_call_are_kept(self, studio_env, tmp_path):
        env = studio_env
        env.llm.reasoning = "The viewer wants the demo, so keep units 1 to 4."
        doc = await build_watched(env, tmp_path)
        rid = doc["id"]
        detail = (await env.client.get(f"/v1/studio/requests/{rid}")).json()
        grids = doc["cut"]["watched"]["grids"]
        # one describing call per grid, then the editor call
        assert len(detail["calls"]) == grids + 1
        assert [c["step"] for c in detail["calls"]][-1] == "Choose the parts (watched)"
        assert detail["calls"][0]["step"].startswith("Describe ")
        assert detail["calls"][0]["alias"] == "visionmodel"
        assert detail["calls"][-1]["alias"] == "cutmodel"
        assert all(c["has_reasoning"] for c in detail["calls"])
        # the scenes carry their frames and the description of the scene
        assert len(detail["frames"]) == grids
        scene = detail["frames"][0]
        assert scene["description"].startswith("A desk with a terminal")
        assert scene["on_screen_text"] == "error: linker failed"
        assert scene["frames"] and all(f["thumb"] for f in scene["frames"])
        first = scene["frames"][0]
        img = await env.client.get(f"/v1/studio/frames/{VID}/{detail['sha']}/{first['t_ms']}.jpg")
        assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
        assert img.content[:2] == b"\xff\xd8"
        # a call in full: the picture is a note, not data; reasoning, raw answer and parsed JSON
        full = (await env.client.get(f"/v1/studio/calls/{detail['calls'][0]['id']}")).json()
        user = full["messages"][1]["content"]
        assert "base64" not in user and "picture" in user and "Scene timing" in user
        assert full["reasoning"].startswith("The viewer wants")
        assert full["parsed"]["kind"] == "screen"
        editor = (await env.client.get(f"/v1/studio/calls/{detail['calls'][-1]['id']}")).json()
        assert editor["messages"][0]["role"] == "system"
        assert editor["parsed"]["summary"] == "The demo."
        assert detail["cut"]["instruction"] and detail["cut"]["mode"] == "watched"
        assert detail["cut"]["vision_model"] == "visionmodel"

    async def test_a_second_cut_reuses_the_frames_and_has_its_own_calls(self, studio_env, tmp_path):
        env = studio_env
        first = await build_watched(env, tmp_path, "cut-no-filler")
        r = await post_watched(env, preset="cut-highlights-5")
        second = await wait_ready(env, r.json()["request_id"])
        assert second["state"] == "ready"
        a = (await env.client.get(f"/v1/studio/requests/{first['id']}")).json()
        b = (await env.client.get(f"/v1/studio/requests/{second['id']}")).json()
        assert len(a["calls"]) > 1 and len(b["calls"]) == 1, (
            "the second build only asked the editor"
        )
        assert [s["description"] for s in b["frames"]] == [s["description"] for s in a["frames"]]
        listing = (await env.client.get(f"/v1/studio/videos/{VID}")).json()
        assert {c["request_id"] for c in listing["cuts"]} == {first["id"], second["id"]}
        assert all(c["parts"] and c["duration_ms"] for c in listing["cuts"])

    async def test_the_size_of_one_build_is_small(self, studio_env, tmp_path):
        env = studio_env
        doc = await build_watched(env, tmp_path)
        sizes = env.svc.cuts.studio.disk_bytes(doc["id"])
        grids = doc["cut"]["watched"]["grids"]
        assert sizes["frames"] >= grids
        per_frame = sizes["frames_bytes"] / sizes["frames"]
        assert per_frame < 20_000, f"a thumbnail should stay small, got {per_frame:.0f} bytes"

    async def test_nothing_is_kept_when_the_studio_is_off(self, studio_env, tmp_path):
        env = studio_env
        env.svc.cuts.studio.conf.enabled = False
        doc = await build_watched(env, tmp_path)
        assert env.svc.db.one("SELECT COUNT(*) AS n FROM studio_calls")["n"] == 0
        assert env.svc.db.one("SELECT COUNT(*) AS n FROM studio_frames")["n"] == 0
        detail = (await env.client.get(f"/v1/studio/requests/{doc['id']}")).json()
        assert detail["calls"] == [] and detail["cut"]["state"] == "ready"


@needs_video
class TestRetention:
    async def test_old_calls_frames_and_files_are_deleted_and_the_cut_stays(
        self, studio_env, tmp_path
    ):
        env = studio_env
        doc = await build_watched(env, tmp_path)
        studio = env.svc.cuts.studio
        files = list((studio.dir / "frames").rglob("*.jpg"))
        assert files and studio.db.one("SELECT COUNT(*) AS n FROM studio_calls")["n"] > 0
        assert studio.prune() == {"calls": 0, "frames": 0, "runs": 0}, "fresh rows stay"
        old = time.time() - (studio.conf.retention_days + 1) * DAY_S
        studio.db.execute("UPDATE studio_calls SET created_at=?", [old])
        studio.db.execute("UPDATE studio_frames SET created_at=?", [old])
        removed = studio.prune()
        assert removed["calls"] > 0 and removed["frames"] >= len(files)
        assert not list((studio.dir / "frames").rglob("*.jpg"))
        assert not (studio.dir / "frames").exists() or not any((studio.dir / "frames").iterdir())
        ready = (await env.client.get(f"/v1/cuts/{doc['id']}")).json()
        assert ready["state"] == "ready" and ready["cut"]["parts"]
        detail = (await env.client.get(f"/v1/studio/requests/{doc['id']}")).json()
        assert detail["calls"] == []
        assert all(not f["thumb"] for s in detail["frames"] for f in s["frames"])
        assert detail["frames"], "the descriptions live in the scene cache and stay"

    async def test_the_retention_is_a_setting(self, studio_env):
        studio = studio_env.svc.cuts.studio
        assert studio.conf.retention_days == 30
        studio.conf.retention_days = 2
        studio.db.execute(
            "INSERT INTO studio_calls(request_id,seq,created_at) VALUES('r',1,?)",
            [time.time() - 3 * DAY_S],
        )
        studio.db.execute(
            "INSERT INTO studio_calls(request_id,seq,created_at) VALUES('r',2,?)",
            [time.time() - 1 * DAY_S],
        )
        assert studio.prune()["calls"] == 1


@needs_video
class TestSearch:
    async def test_one_box_over_titles_prompts_descriptions_and_answers(self, studio_env, tmp_path):
        env = studio_env
        env.fetcher.meta_extra = {"title": "Rebuilding a home server"}
        env.llm.reasoning = "Keep the hardware chapter, drop the sponsor."
        await store_video(env, tmp_path)
        set_transcript(env.fetcher)
        env.fetcher.meta_extra = {**env.fetcher.meta_extra, "title": "Rebuilding a home server"}
        env.llm.describe_answer = {
            "visual_summary": "A rack of servers with blinking green lights.",
            "kind": "demo",
            "on_screen_text": "",
            "same_as_previous": False,
        }
        env.llm.cut_answer = {
            "parts": [{"from": 1, "to": 4, "label": "Hardware"}],
            "summary": "The hardware build without the sponsor read.",
            "kept_s": 20,
        }
        r = await env.client.post(
            f"/v1/videos/{VID}/cuts",
            json={"prompt": "Only the hardware build, no sponsor reads", "mode": "watched"},
        )
        assert (await wait_ready(env, r.json()["request_id"]))["state"] == "ready"

        async def hits(q):
            res = await env.client.get("/v1/studio/search", params={"q": q})
            assert res.status_code == 200
            return res.json()["hits"]

        kinds = lambda hs: {h["kind"] for h in hs}  # noqa: E731
        assert "video" in kinds(await hits("rebuilding home"))
        assert "cut" in kinds(await hits("hardware build"))
        frame_hits = await hits("blinking green")
        frame = next(h for h in frame_hits if h["kind"] == "frame")
        assert frame["request_id"] and frame["at"]
        assert "\ue000blinking\ue001" in frame["snippet"]
        call_hits = await hits("sponsor")
        assert "call" in kinds(call_hits)
        call = next(h for h in call_hits if h["kind"] == "call")
        assert call["request_id"] and call["call_id"]
        assert await hits("nothingmatchesthis") == []
        assert await hits("   ") == []
        # an odd query never breaks the match syntax
        assert await hits('hardware" OR (') is not None

    async def test_a_viewer_finds_only_their_own_videos_and_calls(self, studio_env, tmp_path):
        env = studio_env
        await build_watched(env, tmp_path)
        other = httpx_client(env, OTHER_TOKEN)
        try:
            res = await other.get("/v1/studio/search", params={"q": "terminal"})
            assert res.json()["hits"] == []
            assert (await other.get("/v1/studio/videos")).json()["videos"] == []
            assert (await other.get(f"/v1/studio/videos/{VID}")).status_code == 404
            mine = (await env.client.get(f"/v1/studio/videos/{VID}")).json()["cuts"][0]
            assert (await other.get(f"/v1/studio/requests/{mine['request_id']}")).status_code == 404
            calls = (await env.client.get(f"/v1/studio/requests/{mine['request_id']}")).json()[
                "calls"
            ]
            assert (await other.get(f"/v1/studio/calls/{calls[0]['id']}")).status_code == 404
            frame = (await env.client.get(f"/v1/studio/requests/{mine['request_id']}")).json()
            t = frame["frames"][0]["frames"][0]["t_ms"]
            assert (
                await other.get(f"/v1/studio/frames/{VID}/{frame['sha']}/{t}.jpg")
            ).status_code == 404
        finally:
            await other.aclose()

    async def test_the_studio_needs_a_signed_in_user(self, studio_env):
        import httpx

        anon = httpx.AsyncClient(transport=studio_env.client._transport, base_url="http://utubot")
        try:
            for path in ("/v1/studio/videos", "/v1/studio/search?q=a", "/v1/studio/calls/1"):
                assert (await anon.get(path)).status_code == 401
        finally:
            await anon.aclose()


class TestQuickBuild:
    async def test_a_quick_cut_records_its_model_call_with_the_task(self, studio_env):
        env = studio_env
        from tests.test_cuts_api import post_cut
        from tests.test_cuts_api import set_transcript as quick_transcript

        quick_transcript(env.fetcher)
        env.llm.cut_answer = {
            "parts": [{"from": 1, "to": 3, "label": "Start"}],
            "summary": "s",
            "kept_s": 15,
        }
        env.llm.reasoning = "thinking about it"
        r = await post_cut(env, prompt="Cut it to the point of the fragments")
        rid = r.json()["request_id"]
        doc = await wait_ready(env, rid)
        assert doc["state"] == "ready", doc["error"]
        detail = (await env.client.get(f"/v1/studio/requests/{rid}")).json()
        assert detail["frames"] == [] and len(detail["calls"]) == 1
        call = (await env.client.get(f"/v1/studio/calls/{detail['calls'][0]['id']}")).json()
        assert call["step"] == "Choose the parts" and call["alias"] == "cutmodel"
        assert call["reasoning"] == "thinking about it"
        assert "Task: Cut it to the point of the fragments" in call["messages"][1]["content"]
        assert detail["cut"]["instruction"] == "Cut it to the point of the fragments"
        assert detail["cut"]["editable"] is None
        hits = (await env.client.get("/v1/studio/search", params={"q": "point fragments"})).json()[
            "hits"
        ]
        assert any(h["kind"] == "call" and h["request_id"] == rid for h in hits)
