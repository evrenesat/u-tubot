"""`GET /v1/me/screen/tvs`: the user's TVs that reported a screen, newest first, with what each shows and how fresh it is."""

from __future__ import annotations

import pytest

from tests.conftest import OTHER_TOKEN, TOKEN, anon_client
from tests.test_screens import PLAYER, tv
from tests.test_voice_api import as_device, pair_device
from utubot.screens import ACTIVE_HEARTBEATS, TV_TITLE_MAX, tv_title

START = 2_000_000.0


class Box:
    def __init__(self, t=START):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def box(env):
    clock = Box()
    env.svc.screens.clock = clock
    return clock


async def tvs(env, token=TOKEN):
    headers = {"Authorization": f"Bearer {token}"}
    reply = await env.client.get("/v1/me/screen/tvs", headers=headers)
    assert reply.status_code == 200
    return reply.json()["tvs"]


async def test_only_tvs_that_reported_are_listed_newest_first(env, box):
    await pair_device(env, "Silent TV")
    den_id, den = await tv(env, "Den TV")
    bedroom_id, bedroom = await tv(env, "Bedroom TV")
    await den.post("/v1/device/screen", json=PLAYER)
    box.t += 30
    await bedroom.post("/v1/device/screen", json={"screen": "settings"})
    box.t += 10
    listed = await tvs(env)
    assert [t["name"] for t in listed] == ["Bedroom TV", "Den TV"]
    assert listed[0] == {
        "device": bedroom_id,
        "name": "Bedroom TV",
        "age_s": 10.0,
        "active": True,
        "screen": "settings",
        "title": "Settings",
    }
    assert listed[1]["device"] == den_id
    assert listed[1]["age_s"] == 40.0
    assert listed[1]["screen"] == "player" and listed[1]["title"] == "A video"
    assert set(listed[0]) == {"device", "name", "age_s", "active", "screen", "title"}


async def test_nothing_is_listed_before_any_tv_reports(env, box):
    await pair_device(env, "Silent TV")
    assert await tvs(env) == []


async def test_a_tv_is_active_for_two_heartbeats_after_its_last_report(env, box):
    _, den = await tv(env)
    await den.post("/v1/device/screen", json=PLAYER)
    window = ACTIVE_HEARTBEATS * env.cfg.screens.heartbeat_s
    box.t += window
    assert (await tvs(env))[0]["active"] is True
    box.t += 0.5
    quiet = (await tvs(env))[0]
    assert quiet["active"] is False and quiet["age_s"] == window + 0.5
    await den.post("/v1/device/screen", json=PLAYER)
    assert (await tvs(env))[0]["active"] is True


async def test_the_window_follows_the_configured_heartbeat(env, box):
    env.cfg.screens.heartbeat_s = 10
    _, den = await tv(env)
    await den.post("/v1/device/screen", json=PLAYER)
    box.t += 20
    assert (await tvs(env))[0]["active"] is True
    box.t += 1
    assert (await tvs(env))[0]["active"] is False


async def test_another_users_tv_never_appears_and_a_revoked_tv_goes(env, box):
    mine_id, mine = await tv(env, "Den TV")
    their_id, their_token = await pair_device(env, "Partner TV", OTHER_TOKEN)
    theirs = as_device(env, their_token)
    await mine.post("/v1/device/screen", json=PLAYER)
    await theirs.post("/v1/device/screen", json={"screen": "browse"})
    assert [t["device"] for t in await tvs(env)] == [mine_id]
    assert [t["device"] for t in await tvs(env, OTHER_TOKEN)] == [their_id]
    gone = await env.client.delete(f"/v1/me/devices/{mine_id}")
    assert gone.status_code == 200
    assert await tvs(env) == []


async def test_the_list_needs_a_signed_in_user(env):
    assert (await anon_client(env).get("/v1/me/screen/tvs")).status_code == 401


async def test_the_chosen_tv_is_read_and_auto_follows_the_newest(env, box):
    den_id, den = await tv(env, "Den TV")
    bedroom_id, bedroom = await tv(env, "Bedroom TV")
    await den.post("/v1/device/screen", json=PLAYER)
    box.t += 5
    await bedroom.post("/v1/device/screen", json={"screen": "browse"})
    auto = (await env.client.get("/v1/me/screen")).json()
    assert auto["device"] == bedroom_id
    chosen = (await env.client.get("/v1/me/screen", params={"device": den_id})).json()
    assert chosen["device"] == den_id and chosen["state"]["title"] == "A video"


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"screen": "player", "title": "A video"}, "A video"),
        ({"screen": "player"}, "Video"),
        ({"screen": "film", "film": {"name": "Some Film"}}, "Some Film"),
        ({"screen": "film", "title": "Film title"}, "Film title"),
        ({"screen": "film"}, "Film"),
        ({"screen": "browse"}, "Menu"),
        ({"screen": "settings"}, "Settings"),
        ({"screen": "search", "query": "cats"}, "Search: cats"),
        ({"screen": "search"}, "Search"),
        ({"screen": "channel", "title": "A channel"}, "A channel"),
        ({"screen": "channel"}, "Channel"),
        ({"screen": "other"}, "In the app"),
        ({"screen": "away"}, "Not in the app"),
        ({"screen": "player", "title": "  two\nlines  "}, "two lines"),
    ],
)
def test_the_title_says_what_the_screen_shows(state, expected):
    assert tv_title(state) == expected


def test_a_long_title_is_cut_to_one_short_line():
    cut = tv_title({"screen": "player", "title": "word " * 100})
    assert len(cut) == TV_TITLE_MAX and cut.endswith("…")
