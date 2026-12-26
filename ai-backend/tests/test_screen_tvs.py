"""`GET /v1/me/screen/tvs`: the user's TVs that reported a screen, newest first, with what each shows and how fresh it is."""

from __future__ import annotations

import time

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
        "changed_age_s": 11.0,
        "active": True,
        "screen": "settings",
        "title": "Settings",
    }
    assert listed[1]["device"] == den_id
    assert listed[1]["age_s"] == 40.0
    assert listed[1]["changed_age_s"] == 41.0
    assert listed[1]["screen"] == "player" and listed[1]["title"] == "A video"
    assert set(listed[0]) == {
        "device",
        "name",
        "age_s",
        "changed_age_s",
        "active",
        "screen",
        "title",
    }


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


async def test_a_chosen_tv_is_read_whatever_auto_would_follow(env, box):
    den_id, den = await tv(env, "Den TV")
    bedroom_id, bedroom = await tv(env, "Bedroom TV")
    await den.post("/v1/device/screen", json=PLAYER)
    box.t += 5
    await bedroom.post("/v1/device/screen", json={"screen": "browse"})
    auto = (await env.client.get("/v1/me/screen")).json()
    assert auto["device"] == den_id and auto["state"]["title"] == "A video"
    chosen = (await env.client.get("/v1/me/screen", params={"device": bedroom_id})).json()
    assert chosen["device"] == bedroom_id and chosen["state"]["screen"] == "browse"


async def test_a_tv_that_left_the_app_is_not_active(env, box):
    _, den = await tv(env)
    await den.post("/v1/device/screen", json={"screen": "away"})
    box.t += 5
    away = (await tvs(env))[0]
    assert away["screen"] == "away" and away["age_s"] == 5.0 and away["active"] is False


# ---- Auto: which TV the server follows without a device ------------------------------------------


async def auto_device(env):
    return (await env.client.get("/v1/me/screen")).json()["device"]


def report(state, box, changed_at):
    """A POST body shaped like `UtubotScreenReporter` builds one: a moving wall-clock `at` on every report and a
    `changed_ago_ms` that puts the server's `changed_at` back at `changed_at` (the TV's last real change), however
    long ago that was. This is the production path: the server recovers the change time from the age, not from `at`."""
    return {**state, "at": box.t, "changed_ago_ms": round((box.t - changed_at) * 1000)}


async def test_auto_does_not_flip_between_tvs_on_every_heartbeat(env, box):
    """One TV plays (heartbeat every 30 s), the other idles on the menu (every 60 s, offset): the playing one stays the pick."""
    den_id, den = await tv(env, "Den TV")
    bed_id, bed = await tv(env, "Bedroom TV")
    seen = []
    for step in range(0, 250, 10):
        box.t = START + step
        if step % 30 == 0:
            await den.post("/v1/device/screen", json={**PLAYER, "changed_ago_ms": step * 1000})
        if step % 60 == 10:
            await bed.post("/v1/device/screen", json={"screen": "browse", "changed_ago_ms": 0})
        seen.append(await auto_device(env))
    assert set(seen) == {den_id} and bed_id not in seen


async def test_two_tvs_playing_do_not_take_turns(env, box):
    """Both TVs play and heartbeat (every 30 s, 15 s apart), each stamping a moving `at` and a `changed_ago_ms`
    the way the real reporter does: Auto stays on the one whose screen changed last."""
    den_id, den = await tv(env, "Den TV")
    bed_id, bed = await tv(env, "Bedroom TV")
    den_change = START
    await den.post("/v1/device/screen", json=report(PLAYER, box, den_change))
    box.t += 5
    bed_change = box.t
    await bed.post("/v1/device/screen", json=report({**PLAYER, "position_s": 3}, box, bed_change))
    picks = []
    for step in range(30, 250, 5):
        box.t = START + step
        if step % 30 == 0:
            await den.post(
                "/v1/device/screen",
                json=report({**PLAYER, "position_s": 40 + step}, box, den_change),
            )
        if step % 30 == 15:
            await bed.post(
                "/v1/device/screen",
                json=report({**PLAYER, "position_s": 90 + step}, box, bed_change),
            )
        picks.append(await auto_device(env))
    assert set(picks) == {bed_id} and den_id not in picks


async def test_two_tvs_on_the_menu_do_not_take_turns(env, box):
    """Both TVs sit on the menu and heartbeat with a moving `at` and `changed_ago_ms`: Auto stays on the one whose
    screen changed last."""
    den_id, den = await tv(env, "Den TV")
    bed_id, bed = await tv(env, "Bedroom TV")
    den_change = START
    await den.post("/v1/device/screen", json=report({"screen": "browse"}, box, den_change))
    box.t += 5
    bed_change = box.t
    await bed.post("/v1/device/screen", json=report({"screen": "browse"}, box, bed_change))
    picks = []
    for step in range(30, 250, 5):
        box.t = START + step
        if step % 30 == 0:
            await den.post("/v1/device/screen", json=report({"screen": "browse"}, box, den_change))
        if step % 30 == 15:
            await bed.post("/v1/device/screen", json=report({"screen": "browse"}, box, bed_change))
        picks.append(await auto_device(env))
    assert set(picks) == {bed_id} and den_id not in picks


async def test_a_real_change_moves_auto_and_a_heartbeat_does_not(env, box):
    """Both play with a moving `at` and `changed_ago_ms`; a different title on one TV is a real change and moves
    Auto, a position heartbeat is not."""
    den_id, den = await tv(env, "Den TV")
    bed_id, bed = await tv(env, "Bedroom TV")
    bed_change = START
    await bed.post("/v1/device/screen", json=report(PLAYER, box, bed_change))
    box.t += 5
    den_change = box.t
    await den.post("/v1/device/screen", json=report(PLAYER, box, den_change))
    assert await auto_device(env) == den_id
    box.t += 5
    bed_change = box.t
    await bed.post(
        "/v1/device/screen", json=report({**PLAYER, "title": "B video"}, box, bed_change)
    )
    assert await auto_device(env) == bed_id
    box.t += 5
    await den.post("/v1/device/screen", json=report({**PLAYER, "position_s": 200}, box, den_change))
    box.t += 5
    await bed.post(
        "/v1/device/screen",
        json=report({**PLAYER, "title": "B video", "position_s": 300}, box, bed_change),
    )
    assert await auto_device(env) == bed_id
    box.t += 5
    await den.post("/v1/device/screen", json=report({**PLAYER, "position_s": 260}, box, den_change))
    assert await auto_device(env) == bed_id


async def test_an_old_tv_heartbeat_with_a_moving_at_does_not_take_turns(env, box):
    """A TV that sends no `changed_ago_ms` still stamps a fresh `at` on every report. The screen identity ignores
    `at`, so an unchanged screen holds its change time and Auto does not flip between two such TVs (a position-only
    heartbeat is not a change). Without the identity fix the moving `at` would make them take turns."""
    den_id, den = await tv(env, "Den TV")
    bed_id, bed = await tv(env, "Bedroom TV")
    await den.post("/v1/device/screen", json={**PLAYER, "at": START})
    box.t += 5
    await bed.post("/v1/device/screen", json={**PLAYER, "position_s": 3, "at": box.t})
    picks = []
    for step in range(30, 250, 5):
        box.t = START + step
        if step % 30 == 0:
            await den.post(
                "/v1/device/screen", json={**PLAYER, "position_s": 40 + step, "at": box.t}
            )
        if step % 30 == 15:
            await bed.post(
                "/v1/device/screen", json={**PLAYER, "position_s": 90 + step, "at": box.t}
            )
        picks.append(await auto_device(env))
    assert set(picks) == {bed_id} and den_id not in picks


async def test_on_a_full_tie_the_tv_the_client_follows_wins(env, box):
    """Identical state and change time on both: the TV the poll already follows breaks the tie."""
    den_id, den = await tv(env, "Den TV")
    bed_id, bed = await tv(env, "Bedroom TV")
    same = {"screen": "browse", "changed_ago_ms": 0}
    await den.post("/v1/device/screen", json=same)
    await bed.post("/v1/device/screen", json=same)
    bed_row = (
        await env.client.get(
            "/v1/me/screen", params={"have": 1, "have_device": bed_id, "wait_ms": 0}
        )
    ).json()
    assert bed_row["device"] == bed_id
    den_row = (
        await env.client.get(
            "/v1/me/screen", params={"have": 1, "have_device": den_id, "wait_ms": 0}
        )
    ).json()
    assert den_row["device"] == den_id


async def test_auto_ranks_active_and_in_the_app_then_playing_then_newest(env, box):
    den_id, den = await tv(env, "Den TV")
    bed_id, bed = await tv(env, "Bedroom TV")
    window = 2 * env.cfg.screens.heartbeat_s

    await den.post("/v1/device/screen", json=PLAYER)
    box.t += 5
    await bed.post("/v1/device/screen", json={"screen": "browse"})
    assert await auto_device(env) == den_id  # playing beats a newer menu

    await den.post("/v1/device/screen", json={**PLAYER, "paused": True})
    box.t += 5
    await bed.post("/v1/device/screen", json={"screen": "settings"})
    assert (
        await auto_device(env) == bed_id
    )  # a paused video does not count as playing: the newest real change wins

    await den.post("/v1/device/screen", json=PLAYER)
    box.t += 1
    await den.post("/v1/device/screen", json={"screen": "away"})
    assert await auto_device(env) == bed_id  # a TV that left the app is not the pick, however new

    box.t += window + 1
    await bed.post("/v1/device/screen", json={"screen": "browse"})
    assert await auto_device(env) == bed_id  # den went quiet: only bed is within the window

    box.t += window + 1
    assert await auto_device(env) == bed_id  # nobody is active: the newest report stands in
    await den.post("/v1/device/screen", json=PLAYER)
    box.t += window + 1
    assert await auto_device(env) == den_id


async def test_auto_and_the_list_never_use_a_revoked_tv(env, box):
    den_id, den = await tv(env, "Den TV")
    bed_id, bed = await tv(env, "Bedroom TV")
    await den.post("/v1/device/screen", json=PLAYER)
    box.t += 5
    await bed.post("/v1/device/screen", json={"screen": "browse"})
    assert await auto_device(env) == den_id
    await den.post("/v1/device/screen", json={"screen": "settings"})
    box.t += 5
    await bed.post("/v1/device/screen", json={"screen": "settings"})
    assert await auto_device(env) == bed_id

    assert env.svc.auth.revoke(bed_id)
    assert await auto_device(env) == den_id
    assert [t["device"] for t in await tvs(env)] == [den_id]
    pinned = await env.client.get("/v1/me/screen", params={"device": bed_id})
    assert pinned.status_code == 404
    assert (
        env.svc.db.one("SELECT COUNT(*) n FROM screen_state WHERE device_id=?", [bed_id])["n"] == 0
    )


async def test_auto_skips_a_state_row_left_behind_by_a_revoked_tv(env, box):
    """Rows written before revoking removed them: the device is gone, so its row must not be followed."""
    den_id, den = await tv(env, "Den TV")
    bed_id, bed = await tv(env, "Bedroom TV")
    await den.post("/v1/device/screen", json={"screen": "browse"})
    box.t += 5
    await bed.post("/v1/device/screen", json=PLAYER)
    assert await auto_device(env) == bed_id
    env.svc.db.execute("DELETE FROM device_tokens WHERE id=?", [bed_id])
    assert await auto_device(env) == den_id


async def test_nothing_is_followed_when_the_only_tv_was_revoked(env, box):
    den_id, den = await tv(env, "Den TV")
    await den.post("/v1/device/screen", json=PLAYER)
    env.svc.auth.revoke(den_id)
    assert (await env.client.get("/v1/me/screen")).json() == {"state": None}


async def test_the_poll_ends_at_once_when_auto_moves_to_another_tv_with_the_same_rev(env, box):
    """`rev` counts per device: a poll that holds den's rev must not wait on bed's equal number."""
    den_id, den = await tv(env, "Den TV")
    bed_id, bed = await tv(env, "Bedroom TV")
    await den.post("/v1/device/screen", json={"screen": "browse"})
    box.t += 5
    await bed.post("/v1/device/screen", json={"screen": "browse"})
    first = (await env.client.get("/v1/me/screen")).json()
    assert first["device"] == bed_id and first["rev"] == 1
    params = {"have": 1, "have_device": den_id, "wait_ms": 5000}
    started = time.monotonic()
    moved = (await env.client.get("/v1/me/screen", params=params)).json()
    assert moved["device"] == bed_id and moved["rev"] == 1
    assert time.monotonic() - started < 1.0


async def test_the_poll_still_waits_when_the_device_and_rev_are_the_same(env, box):
    den_id, den = await tv(env, "Den TV")
    await den.post("/v1/device/screen", json={"screen": "browse"})
    params = {"have": 1, "have_device": den_id, "wait_ms": 300}
    started = time.monotonic()
    held = (await env.client.get("/v1/me/screen", params=params)).json()
    assert held["device"] == den_id and time.monotonic() - started >= 0.25
    # a client that does not send have_device keeps the old rule
    started = time.monotonic()
    await env.client.get("/v1/me/screen", params={"have": 1, "wait_ms": 300})
    assert time.monotonic() - started >= 0.25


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
