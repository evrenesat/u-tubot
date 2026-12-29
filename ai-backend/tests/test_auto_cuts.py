"""Cuts the server asks for by itself (UTB-521): a film's Trailer and the rules of a channel."""

from __future__ import annotations

import asyncio
import time

import pytest

from tests import test_cuts_api, test_cuts_film
from tests.test_cuts_api import VID, set_transcript, wait_ready
from tests.test_cuts_film import FID, KEY, RELEASE, film_params, post_film
from utubot.autocuts import age_seconds
from utubot.films import film_video_id

TRAILER = "cut-trailer"
CHANNEL = "UCchannelchannelchannel01"
ANSWER = {"parts": [{"from": 1, "to": 3, "label": "Start"}], "summary": "s", "kept_s": 15}
TRAILER_ANSWER = {
    "parts": [{"from": 1, "to": 18, "label": "The set-up"}],
    "summary": "t",
    "kept_s": 180,
}
SECOND_RELEASE = "The.Movie.1994.2160p.WEB-DL-GROUP.mkv|9000000"
SECOND_FID = film_video_id(KEY, SECOND_RELEASE)
OTHER_KEY = "imdb:tt0000999"  # another title: where the viewer picked the Trailer once
OTHER_FID = film_video_id(OTHER_KEY, RELEASE)
EPISODE_KEY = "imdb:tt0944947:S1E2"
EPISODE_FID = film_video_id(EPISODE_KEY, RELEASE)


@pytest.fixture
async def cut_env(env):
    return await test_cuts_api.cuts_env.__wrapped__(env)


@pytest.fixture
async def film_env(env):
    return await test_cuts_film.film_env.__wrapped__(env)


async def details_opened(env, video_id=FID, **params):
    return await env.client.post(f"/v1/videos/{video_id}/auto-cuts", params=film_params(**params))


async def set_switch(env, on: bool):
    env.cfg.settings_sync.enabled = True
    version = (await env.client.get("/v1/me")).json()["settings_version"]
    r = await env.client.put(
        "/v1/me/settings", json={"version": version, "settings": {"cuts.auto_trailer": on}}
    )
    assert r.status_code == 200, r.text


def requests_of(env, preset: str | None = None):
    sql = "SELECT * FROM cut_requests"
    args: list = []
    if preset:
        sql += " WHERE preset_id=?"
        args = [preset]
    return env.svc.db.all(sql, args)


class TestTrailerPreset:
    async def test_the_trailer_is_a_built_in_film_preset(self, film_env):
        r = await film_env.client.get(f"/v1/videos/{FID}/cuts", params=film_params())
        ids = [p["id"] for p in r.json()["presets"]]
        assert TRAILER in ids
        label = next(p["label"] for p in r.json()["presets"] if p["id"] == TRAILER)
        assert label == "Trailer"

    async def test_a_youtube_video_is_not_offered_the_trailer(self, cut_env):
        r = await cut_env.client.get(f"/v1/videos/{VID}/cuts")
        assert TRAILER not in [p["id"] for p in r.json()["presets"]]
        r = await test_cuts_api.post_cut(cut_env, preset=TRAILER)
        assert r.status_code == 409

    async def test_the_trailer_is_picked_from_the_first_part_of_the_film_only(self, film_env):
        film_env.llm.cut_answer = TRAILER_ANSWER
        r = await post_film(film_env, preset=TRAILER)
        doc = await wait_ready(film_env, r.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        asked = [c for c in film_env.llm.calls if "Line 10" in str(c["messages"])]
        assert asked
        text = str(asked[-1]["messages"])
        assert "Line 40" in text and "Line 45" not in text and "Line 57" not in text
        assert 150_000 <= doc["cut"]["kept_ms"] <= 220_000


class TestFilmTrailer:
    async def test_opening_the_details_asks_for_one_trailer_in_the_background(self, film_env):
        film_env.llm.cut_answer = TRAILER_ANSWER
        r = await details_opened(film_env)
        assert r.status_code == 200, r.text
        body = r.json()
        assert [x["preset"] for x in body["requested"]] == [TRAILER]
        row = requests_of(film_env, TRAILER)[0]
        assert row["background"] == 1 and row["source"] == "auto" and row["mode"] == "quick"
        doc = await wait_ready(film_env, body["requested"][0]["request_id"])
        assert doc["state"] == "ready", doc.get("error")

        again = await details_opened(film_env)
        assert again.json()["requested"] == []
        assert len(requests_of(film_env, TRAILER)) == 1

    async def test_a_trailer_that_is_building_or_ready_is_not_asked_again(self, film_env):
        film_env.llm.cut_answer = TRAILER_ANSWER
        r = await post_film(film_env, preset=TRAILER)
        assert r.status_code == 200
        again = await details_opened(film_env)
        assert again.json()["requested"] == []
        await wait_ready(film_env, r.json()["request_id"])
        again = await details_opened(film_env)
        assert again.json()["requested"] == []
        assert len(requests_of(film_env, TRAILER)) == 1

    async def test_a_dismissed_trailer_is_not_asked_for_again(self, film_env):
        film_env.llm.cut_answer = TRAILER_ANSWER
        first = (await details_opened(film_env)).json()["requested"][0]["request_id"]
        await wait_ready(film_env, first)
        assert (await film_env.client.delete(f"/v1/cut-requests/{first}")).status_code == 200
        assert (await details_opened(film_env)).json()["requested"] == []

    async def test_every_release_has_its_own_trailer(self, film_env):
        film_env.llm.cut_answer = TRAILER_ANSWER
        await details_opened(film_env)
        r = await details_opened(film_env, SECOND_FID, release=SECOND_RELEASE)
        assert r.status_code == 200, r.text
        assert len(r.json()["requested"]) == 1
        assert len(requests_of(film_env, TRAILER)) == 2

    async def test_a_series_episode_gets_no_trailer(self, film_env):
        r = await film_env.client.post(
            f"/v1/videos/{EPISODE_FID}/auto-cuts",
            params=film_params(key=EPISODE_KEY),
        )
        assert r.status_code == 200, r.text
        assert r.json() == {"requested": [], "reason": "series"}
        assert requests_of(film_env) == []

    async def test_the_switch_off_asks_for_nothing(self, film_env):
        await set_switch(film_env, False)
        r = await details_opened(film_env)
        assert r.json() == {"requested": [], "reason": "off"}
        assert requests_of(film_env) == []
        await set_switch(film_env, True)
        assert len((await details_opened(film_env)).json()["requested"]) == 1

    async def test_the_switch_is_on_by_default_and_in_the_settings(self, film_env):
        assert film_env.svc.autocuts.trailer_enabled("owner") is True
        film_env.cfg.settings_sync.enabled = True
        doc = (await film_env.client.get("/v1/me/settings")).json()
        assert doc["values"]["cuts.auto_trailer"]["v"] is True

    async def test_a_youtube_video_is_refused(self, cut_env):
        r = await cut_env.client.post(f"/v1/videos/{VID}/auto-cuts")
        assert r.status_code == 400

    async def test_a_wrong_release_id_is_refused(self, film_env):
        r = await details_opened(film_env, "fffffffffff")
        assert r.status_code == 400


class TestTheTrailerIsGeneratedButNotApplied:
    """UTB-1251: a cut the server built by itself is offered, never what the film opens with."""

    async def cuts_of(self, env, video_id=FID, **params):
        return (
            await env.client.get(f"/v1/videos/{video_id}/cuts", params=film_params(**params))
        ).json()

    async def picked_once_elsewhere(self, env):
        """The viewer's own state that starts the bug: the Trailer is the preset used last."""
        env.llm.cut_answer = TRAILER_ANSWER
        first = await post_film(
            env, video_id=OTHER_FID, params=film_params(key=OTHER_KEY), preset=TRAILER
        )
        doc = await wait_ready(env, first.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        assert env.svc.cuts._last_preset("owner") == TRAILER

    async def test_a_film_with_a_generated_trailer_cut_starts_uncut(self, film_env):
        """The owner's case: with the Trailer picked once, a film the server builds one for opens uncut."""
        await self.picked_once_elsewhere(film_env)

        r = await details_opened(film_env)
        doc = await wait_ready(film_env, r.json()["requested"][0]["request_id"])
        assert doc["state"] == "ready", doc.get("error")

        state = await self.cuts_of(film_env)

        assert state["selection"] is None  # nothing is applied on its own: the film opens uncut
        trailer = next(p for p in state["presets"] if p["id"] == TRAILER)
        assert trailer["state"] == "ready" and trailer["cut"]  # and it is there to be picked

    async def test_a_trailer_the_viewer_asked_for_still_opens_with_the_cut(self, film_env):
        film_env.llm.cut_answer = TRAILER_ANSWER
        r = await post_film(film_env, preset=TRAILER)
        doc = await wait_ready(film_env, r.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")

        state = await self.cuts_of(film_env)

        assert state["selection"]["source"] == "chosen"
        assert state["selection"]["preset_id"] == TRAILER

    async def test_the_trailer_used_last_is_not_applied_to_another_release(self, film_env):
        """The viewer picked the Trailer on one release: another release's generated one is an offer."""
        film_env.llm.cut_answer = TRAILER_ANSWER
        first = await post_film(film_env, preset=TRAILER)
        doc = await wait_ready(film_env, first.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        assert film_env.svc.cuts._last_preset("owner") == TRAILER

        again = await details_opened(film_env, SECOND_FID, release=SECOND_RELEASE)
        generated = await wait_ready(film_env, again.json()["requested"][0]["request_id"])
        assert generated["state"] == "ready", generated.get("error")

        state = await self.cuts_of(film_env, SECOND_FID, release=SECOND_RELEASE)

        assert state["selection"] is None
        trailer = next(p for p in state["presets"] if p["id"] == TRAILER)
        assert trailer["state"] == "ready" and trailer["cut"]
        # the release the viewer asked for is still theirs: their choice is untouched
        mine = await self.cuts_of(film_env)
        assert mine["selection"]["source"] == "chosen"
        assert mine["selection"]["preset_id"] == TRAILER

    async def test_a_generated_cut_remembers_nothing_for_the_viewer(self, film_env):
        """A background request is the server's: no choice for the video, no preset used last."""
        film_env.llm.cut_answer = TRAILER_ANSWER
        r = await details_opened(film_env)
        doc = await wait_ready(film_env, r.json()["requested"][0]["request_id"])
        assert doc["state"] == "ready", doc.get("error")

        assert film_env.svc.cuts._choice("owner", FID) is None
        assert film_env.svc.cuts._last_preset("owner") is None
        assert (await self.cuts_of(film_env))["selection"] is None

    async def test_a_generated_cut_is_offered_whatever_mode_its_request_carries(self, film_env):
        """The request row is the record of who asked, not the mode on the cut document (review)."""
        film_env.llm.cut_answer = TRAILER_ANSWER
        r = await details_opened(film_env)
        doc = await wait_ready(film_env, r.json()["requested"][0]["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        film_env.svc.cuts._remember_preset("owner", TRAILER)
        # a mode name the cut document does not carry: the document of this build says "quick"
        film_env.svc.db.execute("UPDATE cut_requests SET mode=? WHERE id=?", ["watched", doc["id"]])

        state = await self.cuts_of(film_env)

        assert state["selection"] is None
        assert next(p for p in state["presets"] if p["id"] == TRAILER)["state"] == "ready"

    async def test_another_viewer_generated_cut_is_not_applied_on_last(self, film_env):
        """A ready cut is shared: the last preset alone never applies a cut another viewer had built."""
        from tests.conftest import OTHER_TOKEN
        from tests.test_cuts_api import httpx_client

        film_env.svc.cuts._remember_preset("owner", TRAILER)
        assert film_env.svc.cuts._choice("owner", FID) is None

        partner = httpx_client(film_env, OTHER_TOKEN)
        r = await partner.post(f"/v1/videos/{FID}/auto-cuts", params=film_params())
        assert r.status_code == 200, r.text
        rid = r.json()["requested"][0]["request_id"]
        row = film_env.svc.cuts._row(rid)
        assert row["user"] == "partner" and row["background"] == 1
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            row = film_env.svc.cuts._row(rid)
            if row["state"] in ("ready", "failed"):
                break
            await asyncio.sleep(0.02)
        assert row["state"] == "ready", row["error"]
        await partner.aclose()

        state = await self.cuts_of(film_env)

        assert state["selection"] is None
        assert film_env.svc.cuts._last_preset("owner") == TRAILER
        trailer = next(p for p in state["presets"] if p["id"] == TRAILER)
        assert trailer["state"] == "ready" and trailer["cut"]

    async def test_the_viewers_own_ready_interactive_request_still_applies_on_last(self, film_env):
        """The viewer's own ready request is theirs: with no stored choice, "last" still applies it."""
        film_env.llm.cut_answer = TRAILER_ANSWER
        r = await post_film(film_env, preset=TRAILER)
        doc = await wait_ready(film_env, r.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        film_env.svc.cuts.db.execute(
            "DELETE FROM cut_choices WHERE user='owner' AND video_id=?", [FID]
        )
        film_env.svc.cuts._remember_preset("owner", TRAILER)
        assert film_env.svc.cuts._choice("owner", FID) is None

        state = await self.cuts_of(film_env)

        assert state["selection"]["source"] == "last"
        assert state["selection"]["preset_id"] == TRAILER
        assert state["selection"]["state"] == "ready"
        assert state["selection"]["cut"]

    async def test_a_viewer_who_takes_over_an_automatic_cut_still_gets_it(self, film_env):
        """Asking for the cut an automatic request is building promotes it: it becomes theirs."""
        film_env.llm.cut_answer = TRAILER_ANSWER
        film_env.llm.slots = asyncio.Semaphore(0)
        auto = await details_opened(film_env)
        rid = auto.json()["requested"][0]["request_id"]
        assert film_env.svc.cuts._row(rid)["background"] == 1

        r = await post_film(film_env, preset=TRAILER)
        assert r.status_code == 200, r.text
        assert r.json()["request_id"] == rid
        assert film_env.svc.cuts._row(rid)["background"] == 0
        film_env.llm.slots.release()
        doc = await wait_ready(film_env, rid, wait_ms=10000)
        assert doc["state"] == "ready", doc.get("error")

        state = await self.cuts_of(film_env)

        assert state["selection"] is not None
        assert state["selection"]["preset_id"] == TRAILER
        assert state["selection"]["cut"]

    async def test_a_choice_still_wins_over_last(self, film_env):
        """A stored choice opens the video whatever the last-used preset (and a shared ready cut) says."""
        from tests.conftest import OTHER_TOKEN
        from tests.test_cuts_api import httpx_client

        first = await post_film(film_env, preset="cut-highlights-5")
        doc = await wait_ready(film_env, first.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        r = await film_env.client.put(f"/v1/videos/{FID}/cut-choice", json={"request": doc["id"]})
        assert r.status_code == 200, r.text

        partner = httpx_client(film_env, OTHER_TOKEN)
        film_env.llm.cut_answer = TRAILER_ANSWER
        r = await partner.post(f"/v1/videos/{FID}/auto-cuts", params=film_params())
        assert r.status_code == 200, r.text
        rid = r.json()["requested"][0]["request_id"]
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            row = film_env.svc.cuts._row(rid)
            if row["state"] in ("ready", "failed"):
                break
            await asyncio.sleep(0.02)
        assert row["state"] == "ready", row["error"]
        await partner.aclose()
        film_env.svc.cuts._remember_preset("owner", TRAILER)

        state = await self.cuts_of(film_env)

        assert state["selection"]["source"] == "chosen"
        assert state["selection"]["preset_id"] == "cut-highlights-5"
        assert state["selection"]["cut"]

    async def test_a_queued_or_failed_own_request_does_not_open_a_cut(self, film_env):
        """Only a `ready` request of the viewer's own opens the cut on "last"; queued and failed never do."""
        film_env.llm.cut_answer = TRAILER_ANSWER
        film_env.llm.slots = asyncio.Semaphore(0)
        r = await post_film(film_env, preset=TRAILER)
        assert r.status_code == 200, r.text
        rid = r.json()["request_id"]
        film_env.svc.cuts.db.execute(
            "DELETE FROM cut_choices WHERE user='owner' AND video_id=?", [FID]
        )
        film_env.svc.cuts._remember_preset("owner", TRAILER)
        assert film_env.svc.cuts._row(rid)["state"] in ("queued", "building")

        state = await self.cuts_of(film_env)
        assert state["selection"] is None

        film_env.svc.cuts._set_state(rid, "failed", error="boom", finished=True)
        state = await self.cuts_of(film_env)
        assert state["selection"] is None
        film_env.llm.slots.release()

    async def test_a_channel_rule_cut_is_not_applied_on_its_own(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        await cut_env.client.put(
            f"/v1/auto-cuts/channels/{CHANNEL}", json={"presets": ["cut-demo"]}
        )
        await cut_env.client.post(
            "/v1/assess",
            json={
                "videos": [
                    {
                        "video_id": VID,
                        "title": "A new video",
                        "channel": "The Channel",
                        "channel_id": CHANNEL,
                        "duration_s": 600,
                        "published": "3 hours ago",
                    }
                ],
                "wait_ms": 0,
            },
        )
        row = requests_of(cut_env)[0]
        doc = await wait_ready(cut_env, row["id"], wait_ms=10000)
        assert doc["state"] == "ready", doc.get("error")
        # The preset used last, from another video: this one has no choice of its own.
        r = await cut_env.client.put(
            "/v1/videos/lmnopqrstuv/cut-choice", json={"preset": "cut-demo"}
        )
        assert r.status_code == 200, r.text

        state = (await cut_env.client.get(f"/v1/videos/{VID}/cuts")).json()

        assert state["selection"] is None
        assert next(p for p in state["presets"] if p["id"] == "cut-demo")["state"] == "ready"


class TestChannelRules:
    async def put_rule(self, env, presets, channel=CHANNEL, name="The Channel"):
        return await env.client.put(
            f"/v1/auto-cuts/channels/{channel}",
            json={"presets": presets, "channel_name": name},
        )

    async def feed(self, env, *videos):
        return await env.client.post("/v1/assess", json={"videos": list(videos), "wait_ms": 0})

    def card(self, video_id=VID, **extra):
        return {
            "video_id": video_id,
            "title": "A new video",
            "channel": "The Channel",
            "channel_id": CHANNEL,
            "duration_s": 600,
            "published": "3 hours ago",
            **extra,
        }

    async def test_a_rule_is_stored_listed_and_removed(self, cut_env):
        r = await self.put_rule(cut_env, ["cut-no-filler", "cut-demo", "cut-demo"])
        assert r.status_code == 200, r.text
        assert r.json()["presets"] == ["cut-no-filler", "cut-demo"]
        listed = (await cut_env.client.get("/v1/auto-cuts/channels")).json()
        assert listed["trailer"] is True
        assert listed["channels"][0]["channel_id"] == CHANNEL
        assert listed["channels"][0]["presets"] == ["cut-no-filler", "cut-demo"]
        assert "cut-no-filler" in [p["id"] for p in listed["presets"]]
        assert TRAILER not in [p["id"] for p in listed["presets"]]
        assert (await self.put_rule(cut_env, [])).status_code == 200
        assert (await cut_env.client.get("/v1/auto-cuts/channels")).json()["channels"] == []

    async def test_an_unknown_preset_or_the_film_trailer_is_refused(self, cut_env):
        assert (await self.put_rule(cut_env, ["cut-nope"])).status_code == 400
        assert (await self.put_rule(cut_env, [TRAILER])).status_code == 400

    async def test_a_new_video_of_the_channel_gets_the_cuts_of_its_rule(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        await self.put_rule(cut_env, ["cut-demo", "cut-no-filler"])
        r = await self.feed(cut_env, self.card())
        assert r.status_code == 200, r.text
        rows = requests_of(cut_env)
        assert sorted(x["preset_id"] for x in rows) == ["cut-demo", "cut-no-filler"]
        assert all(x["background"] == 1 and x["channel_id"] == CHANNEL for x in rows)
        for row in rows:
            doc = await wait_ready(cut_env, row["id"], wait_ms=10000)
            assert doc["state"] == "ready", doc.get("error")
        await self.feed(cut_env, self.card())
        assert len(requests_of(cut_env)) == 2

    async def test_a_channel_without_a_rule_gets_nothing(self, cut_env):
        await self.put_rule(cut_env, ["cut-demo"], channel="UCotherotherotherother01")
        await self.feed(cut_env, self.card())
        assert requests_of(cut_env) == []

    async def test_an_old_short_or_live_video_is_left_alone(self, cut_env):
        await self.put_rule(cut_env, ["cut-demo"])
        await self.feed(
            cut_env,
            self.card("aaaaaaaaaa1", published="5 days ago"),
            self.card("aaaaaaaaaa2", is_short=True),
            self.card("aaaaaaaaaa3", is_live=True),
            self.card("aaaaaaaaaa4", duration_s=10 * 3600),
        )
        assert requests_of(cut_env) == []

    async def test_a_card_with_no_readable_age_counts_when_the_video_is_new_to_the_server(
        self, cut_env
    ):
        await self.put_rule(cut_env, ["cut-demo"])
        cut_env.svc.transcripts.store_meta("aaaaaaaaaa5", {"title": "seen"})
        await self.feed(
            cut_env,
            self.card("aaaaaaaaaa5", published="vor 3 Stunden"),
            self.card("aaaaaaaaaa6", published="vor 3 Stunden"),
        )
        assert [x["video_id"] for x in requests_of(cut_env)] == ["aaaaaaaaaa6"]

    async def test_one_feed_answer_starts_a_bounded_number_of_cuts(self, cut_env):
        cut_env.cfg.cuts.auto.max_per_request = 2
        await self.put_rule(cut_env, ["cut-demo"])
        await self.feed(cut_env, *[self.card(f"bbbbbbbbbb{i}") for i in range(5)])
        assert len(requests_of(cut_env)) == 2

    async def test_the_pending_cap_stops_new_automatic_cuts(self, cut_env):
        cut_env.cfg.cuts.auto.max_pending_per_user = 1
        cut_env.llm.slots = asyncio.Semaphore(0)
        set_transcript(cut_env.fetcher)
        await self.put_rule(cut_env, ["cut-demo"])
        await self.feed(cut_env, self.card("cccccccccc1"), self.card("cccccccccc2"))
        assert len(requests_of(cut_env)) == 1
        cut_env.llm.slots.release()

    async def test_opening_a_video_also_asks(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        await self.put_rule(cut_env, ["cut-demo"])
        r = await cut_env.client.get(
            f"/v1/videos/{VID}/cuts", params={"channel_id": CHANNEL, "title": "Opened"}
        )
        assert r.status_code == 200
        rows = requests_of(cut_env)
        assert [x["preset_id"] for x in rows] == ["cut-demo"] and rows[0]["background"] == 1

    async def test_channels_a_device_showed_are_offered_for_a_rule(self, cut_env):
        await self.feed(cut_env, self.card("dddddddddd1"))
        listed = (await cut_env.client.get("/v1/auto-cuts/channels")).json()
        assert [c["channel_id"] for c in listed["known"]] == [CHANNEL]
        assert listed["known"][0]["channel_name"] == "The Channel"
        await self.put_rule(cut_env, ["cut-demo"])
        listed = (await cut_env.client.get("/v1/auto-cuts/channels")).json()
        assert listed["known"] == [] and len(listed["channels"]) == 1

    async def test_a_server_switch_turns_every_automatic_cut_off(self, cut_env):
        cut_env.cfg.cuts.auto.enabled = False
        await self.put_rule(cut_env, ["cut-demo"])
        await self.feed(cut_env, self.card())
        assert requests_of(cut_env) == []


class TestAge:
    def test_english_relative_ages(self):
        now = time.time()
        assert age_seconds("3 hours ago", None, now) == 3 * 3600
        assert age_seconds("Streamed 2 days ago", None, now) == 2 * 86400
        assert age_seconds("1 month ago", None, now) == 30 * 86400
        assert age_seconds("vor 3 Stunden", None, now) is None
        assert age_seconds(None, None, now) is None

    def test_an_upload_date_is_read(self):
        now = time.time()
        today = time.strftime("%Y%m%d", time.localtime(now))
        assert age_seconds(None, today, now) < 86400 + 1
        assert age_seconds(None, "20000101", now) > 365 * 86400
        assert age_seconds(None, "garbage", now) is None


class TestBackgroundPriority:
    async def wait_state(self, env, rid, states, timeout=8.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            row = env.svc.cuts._row(rid)
            if row["state"] in states:
                return row
            await asyncio.sleep(0.02)
        raise AssertionError(f"{rid} stayed {env.svc.cuts._row(rid)['state']}")

    async def test_a_viewers_cut_is_served_before_waiting_automatic_cuts(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        cut_env.llm.slots = asyncio.Semaphore(1)
        cut_env.llm.delay_s = 0.4
        cuts = cut_env.svc.cuts
        busy = cuts.create("owner", VID, preset="cut-no-filler", background=True)
        await asyncio.sleep(0.25)
        waiting = [
            cuts.create("owner", VID, preset="cut-demo", background=True),
            cuts.create("owner", VID, preset="cut-answer", background=True),
        ]
        await asyncio.sleep(0.1)
        own = (await test_cuts_api.post_cut(cut_env, preset="cut-highlights-5")).json()
        assert own["request_id"]
        ids = [busy["id"], *[w["id"] for w in waiting], own["request_id"]]
        for rid in ids:
            row = await self.wait_state(cut_env, rid, ("ready", "failed"), timeout=20)
            assert row["state"] == "ready", row["error"]
        done = {rid: cuts._row(rid)["finished_at"] for rid in ids}
        assert done[own["request_id"]] < done[waiting[0]["id"]]
        assert done[own["request_id"]] < done[waiting[1]["id"]]
        assert cut_env.llm.max_active == 1

    async def test_the_line_shows_a_viewers_cut_ahead_of_automatic_ones(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        cut_env.llm.slots = asyncio.Semaphore(0)
        cuts = cut_env.svc.cuts
        auto = [
            cuts.create("owner", VID, preset=p, background=True) for p in ("cut-demo", "cut-answer")
        ]
        await asyncio.sleep(0.3)
        own = (await test_cuts_api.post_cut(cut_env, preset="cut-no-filler")).json()["request_id"]
        await asyncio.sleep(0.3)
        assert cuts.queue_ahead(auto[0]["id"]) is None  # it holds the slot
        assert cuts.queue_ahead(own) == 1
        assert cuts.queue_ahead(auto[1]["id"]) == 2
        cut_env.llm.slots.release()
        cut_env.llm.slots.release()
        cut_env.llm.slots.release()

    async def test_an_automatic_build_gives_way_between_its_model_calls(self, cut_env):
        """A long automatic cut (several model calls) hands the slot over when a viewer waits."""
        set_transcript(cut_env.fetcher, n=130)
        cut_env.llm.cut_answer = {
            "parts": [{"from": 1, "to": 60, "label": "Five minutes"}],
            "summary": "s",
            "kept_s": 300,
        }
        cut_env.llm.slots = asyncio.Semaphore(1)
        cut_env.llm.delay_s = 0.3
        cuts = cut_env.svc.cuts
        service = cuts
        waited: list[bool] = []
        original = service._yield_model

        async def spy(request_id, trace, lock):
            waited.append(service._viewer_waiting())
            return await original(request_id, trace, lock)

        service._yield_model = spy
        # An answer outside the length band makes the engine ask a second time.
        cut_env.llm.cut_answers = [
            {"parts": [{"from": 1, "to": 2, "label": "a"}], "summary": "s", "kept_s": 5}
        ]
        busy = cuts.create("owner", VID, preset="cut-highlights-5", background=True)
        await asyncio.sleep(0.15)
        own = (await test_cuts_api.post_cut(cut_env, preset="cut-demo")).json()["request_id"]
        for rid in (busy["id"], own):
            row = await self.wait_state(cut_env, rid, ("ready", "failed"), timeout=20)
            assert row["state"] == "ready", row["error"]
        assert waited and any(waited)
        assert cuts._row(own)["finished_at"] <= cuts._row(busy["id"])["finished_at"]

    async def test_a_viewer_asking_for_the_same_cut_takes_the_automatic_one_over(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        cut_env.llm.slots = asyncio.Semaphore(0)
        cuts = cut_env.svc.cuts
        auto = cuts.create("owner", VID, preset="cut-demo", background=True)
        assert auto["background"] == 1
        own = (await test_cuts_api.post_cut(cut_env, preset="cut-demo")).json()["request_id"]
        assert own == auto["id"]
        assert cuts._row(own)["background"] == 0
        cut_env.llm.slots.release()
        doc = await wait_ready(cut_env, own, wait_ms=10000)
        assert doc["state"] == "ready", doc.get("error")

    async def test_automatic_cuts_do_not_use_the_viewers_seats_or_cap(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        cut_env.llm.slots = asyncio.Semaphore(0)
        cut_env.cfg.cuts.max_active_per_user = 1
        cut_env.cfg.cuts.max_queued_per_user = 1
        cuts = cut_env.svc.cuts
        for preset in ("cut-demo", "cut-answer", "cut-no-filler"):
            cuts.create("owner", VID, preset=preset, background=True)
        await asyncio.sleep(0.3)
        assert cuts.building_count("owner") == 0 and cuts.background_count("owner") == 3
        assert cuts._user_running.get("owner", 0) == 0
        r = await test_cuts_api.post_cut(cut_env, preset="cut-highlights-5")
        assert r.status_code == 200, r.text
        cut_env.llm.slots.release()
        cut_env.llm.slots.release()
        cut_env.llm.slots.release()
        cut_env.llm.slots.release()

    async def test_a_ready_automatic_cut_adds_nothing_to_the_inbox(self, cut_env):
        set_transcript(cut_env.fetcher)
        cut_env.llm.cut_answer = ANSWER
        row = cut_env.svc.cuts.create("owner", VID, preset="cut-demo", background=True)
        doc = await wait_ready(cut_env, row["id"], wait_ms=10000)
        assert doc["state"] == "ready", doc.get("error")
        inbox = (await cut_env.client.get("/v1/inbox")).json()
        assert not [i for i in inbox.get("items", []) if i.get("kind") == "cut"]
