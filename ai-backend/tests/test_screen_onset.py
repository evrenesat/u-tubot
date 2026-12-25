"""F1a: the screen at the moment the owner started to speak (`ScreenStore.state_at`, onset asks, history bounds)."""

from __future__ import annotations

import pytest

from tests.test_research import ask, finished, world  # noqa: F401  (the `world` fixture)
from tests.test_screens import PLAYER, grabs, tv  # noqa: F401  (the `grabs` fixture)
from utubot.config import SCREEN_AGO_MAX_MS, SCREEN_STALE_S
from utubot.screens import ScreenRefused, ScreenStore, digest, validate_state

START = 1_000_000.0


class Box:
    def __init__(self, t=START):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def store(env):
    box = Box()
    st = ScreenStore(env.cfg, env.svc.db, clock=box)
    st.box = box
    return st


def send(store, state, *, changed_ago_ms=None, sampled_ago_ms=None, device="dev1", user="u"):
    doc = dict(state)
    if changed_ago_ms is not None:
        doc["changed_ago_ms"] = changed_ago_ms
    if sampled_ago_ms is not None:
        doc["sampled_ago_ms"] = sampled_ago_ms
    return store.save(user, device, validate_state(doc))


def video(position, **extra):
    return {**PLAYER, "position_s": position, "duration_s": 600, "paused": False, **extra}


def test_a_playing_video_moves_on_with_the_clock(store):
    send(store, video(100), changed_ago_ms=0, sampled_ago_ms=0)
    store.box.t += 10
    res = store.state_at("u", "dev1", START + 5)
    assert res.kind == "exact"
    assert res.state["position_s"] == pytest.approx(105)
    assert res.extrapolated_s == pytest.approx(5)


def test_the_sample_age_shifts_the_position(store):
    send(store, video(100), changed_ago_ms=0, sampled_ago_ms=2000)
    res = store.state_at("u", "dev1", START)
    assert res.state["position_s"] == pytest.approx(102)


def test_a_paused_video_stays_put(store):
    send(store, video(100, paused=True), changed_ago_ms=0, sampled_ago_ms=0)
    store.box.t += 20
    res = store.state_at("u", "dev1", START + 20)
    assert res.state["position_s"] == 100 and res.extrapolated_s == 0


def test_speed_scales_the_extrapolation(store):
    send(store, video(100, speed=1.5), changed_ago_ms=0, sampled_ago_ms=0)
    store.box.t += 10
    res = store.state_at("u", "dev1", START + 10)
    assert res.state["position_s"] == pytest.approx(115)


def test_position_is_clamped_to_the_duration(store):
    send(store, video(595), changed_ago_ms=0, sampled_ago_ms=0)
    store.box.t += 30
    assert store.state_at("u", "dev1", START + 30).state["position_s"] == 600


def test_a_seek_after_the_onset_does_not_leak_back(store):
    send(store, video(100), changed_ago_ms=0, sampled_ago_ms=0)
    store.box.t += 10
    send(store, video(400), changed_ago_ms=0, sampled_ago_ms=0)  # seek at START + 10
    before = store.state_at("u", "dev1", START + 8)
    after = store.state_at("u", "dev1", START + 11)
    assert before.state["position_s"] == pytest.approx(108)
    assert after.state["position_s"] == pytest.approx(401)


def test_a_screen_change_just_before_counts_and_just_after_does_not(store):
    send(store, {"screen": "browse"}, changed_ago_ms=0)
    store.box.t += 20
    send(store, video(5), changed_ago_ms=0, sampled_ago_ms=0)  # changed at START + 20
    slack = store.cfg.screens.resolve_slack_s
    assert store.state_at("u", "dev1", START + 20 - slack - 0.1).state["screen"] == "browse"
    assert store.state_at("u", "dev1", START + 20 - slack + 0.1).state["screen"] == "player"


def test_a_row_older_than_the_stale_limit_is_marked_stale(store):
    send(store, video(10), changed_ago_ms=0, sampled_ago_ms=0)
    store.box.t += SCREEN_STALE_S + 60
    res = store.state_at("u", "dev1", store.box.t)
    assert res.kind == "stale" and res.age_s > SCREEN_STALE_S


def test_a_heartbeat_keeps_the_state_exact(store):
    send(store, {"screen": "browse"}, changed_ago_ms=0)
    for _ in range(4):
        store.box.t += 60
        send(store, {"screen": "browse"}, changed_ago_ms=store.box.t - START)
    assert store.state_at("u", "dev1", store.box.t).kind == "exact"


def test_an_away_row_is_stale(store):
    send(store, {"screen": "away"}, changed_ago_ms=0)
    res = store.state_at("u", "dev1", START)
    assert res.kind == "stale" and res.state["screen"] == "away"


def test_nothing_before_the_moment_falls_back_to_the_latest(store):
    store.box.t = START + 100
    send(store, {"screen": "browse"}, changed_ago_ms=0)
    res = store.state_at("u", "dev1", START)
    assert res.kind == "latest" and res.state["screen"] == "browse"


def test_no_report_at_all_is_none(store):
    res = store.state_at("u", None, START)
    assert res.kind == "none" and res.state == {}
    assert store.onset_state("u", None, 1000, "tap") is None


def test_rows_from_the_future_are_ignored(store):
    send(store, {"screen": "browse"}, changed_ago_ms=0)
    store.box.t -= 3600  # the server clock stepped back
    res = store.state_at("u", "dev1", START - 3600)
    assert res.kind == "latest"


def test_an_old_tv_without_timing_is_assumed_one_second_old(store):
    send(store, video(50))
    row = store.db.one("SELECT changed_at FROM screen_history")
    assert row["changed_at"] == pytest.approx(START - 1.0)


def test_history_is_pruned_by_age(store):
    for n in range(6):
        send(store, {"screen": "browse", "query": str(n)}, changed_ago_ms=0)
        store.box.t += 1800
    # the last row arrived at START + 9000; the row at START is older than two hours then
    queries = [r["body"] for r in store.db.all("SELECT body FROM screen_history ORDER BY id")]
    assert len(queries) == 5 and '"query":"0"' not in "".join(queries)


def test_history_is_pruned_by_bytes_and_keeps_the_newest(store):
    store.cfg.screens.history_keep_bytes = 1024
    for n in range(40):
        send(store, {"screen": "browse", "query": f"{n:03d}" + "x" * 97}, changed_ago_ms=0)
        store.box.t += 1
    rows = store.db.all("SELECT body FROM screen_history ORDER BY id DESC")
    assert 0 < len(rows) < 12
    assert "039" in rows[0]["body"]
    total = sum(len(r["body"].encode()) for r in rows)
    assert total <= 1024


def test_history_keeps_full_rows_not_a_count(store):
    for n in range(60):
        send(store, {"screen": "browse", "query": str(n)}, changed_ago_ms=0)
        store.box.t += 1
    assert store.db.one("SELECT COUNT(*) n FROM screen_history")["n"] == 60


def test_validation_of_the_new_fields():
    assert validate_state({"screen": "away"})["screen"] == "away"
    assert validate_state({"screen": "player", "speed": 1.5})["speed"] == 1.5
    for bad in (
        {"speed": 0},
        {"speed": 9},
        {"speed": "x"},
        {"changed_ago_ms": -1},
        {"sampled_ago_ms": "x"},
    ):
        with pytest.raises(ScreenRefused):
            validate_state({"screen": "player", **bad})


def test_the_digest_says_what_was_shown_and_nothing_when_unknown():
    assert digest({}) == ""
    assert digest(video(723)) == 'Video "A video" at 12:03'
    assert digest(video(723, paused=True)).endswith("(paused)")
    film = {"screen": "film", "film": {"name": "Heat"}, "position_s": 4360}
    assert digest(film) == 'Film "Heat" at 1:12:40'
    browse = {"screen": "browse", "focused": {"title": "T"}, "visible": [{}, {}]}
    assert digest(browse) == "Browse - focused: T (2 cards visible)"


# ---- the asks --------------------------------------------------------------------------------


async def test_a_research_ask_uses_the_screen_at_onset(env, world):  # noqa: F811
    box = Box(env.clock.t)
    env.svc.screens.clock = box
    _, client = await tv(env)
    first = video(100, title="First")
    await client.post("/v1/device/screen", json={**first, "changed_ago_ms": 0, "sampled_ago_ms": 0})
    box.t += 10
    await client.post(
        "/v1/device/screen",
        json={
            **video(7, title="Second", video_id="bbbbbbbbbbb"),
            "changed_ago_ms": 0,
            "sampled_ago_ms": 0,
        },
    )
    box.t += 1
    # spoke 5 s ago: the first video was up, at about 100 + 6 s
    accepted = await ask(env, "Who is this?", mode="quick", onset_ago_ms=5000, onset_source="tap")
    view = await finished(env, accepted["id"])
    assert view["screen"]["title"] == "First"
    assert view["screen"]["position_s"] == pytest.approx(105.95, abs=0.01)
    onset = view["screen"]["_onset"]
    assert onset["source"] == "tap" and onset["kind"] == "exact"
    assert view["about"]["text"].startswith('Video "First" at 1:45')
    row = env.svc.db.one(
        "SELECT onset_at, onset_source FROM research_tasks WHERE id=?", [accepted["id"]]
    )
    assert row["onset_source"] == "tap" and row["onset_at"] == pytest.approx(onset["onset_at"])


async def test_without_an_onset_the_latest_state_is_used(env, world):  # noqa: F811
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=video(100, title="Only"))
    view = await finished(env, (await ask(env, "Who?", mode="quick"))["id"])
    assert view["screen"]["title"] == "Only" and "_onset" not in view["screen"]
    assert view["about"]["kind"] is None


async def test_a_bad_onset_is_ignored(env, world):  # noqa: F811
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=video(100, title="Only"))
    for bad in (-5, 10**9, "soon", True):
        view = await finished(env, (await ask(env, "Who?", mode="quick", onset_ago_ms=bad))["id"])
        assert "_onset" not in view["screen"]


async def test_the_screen_ask_stores_the_resolved_state(env, grabs):  # noqa: F811
    box = Box(env.clock.t)
    env.svc.screens.clock = box
    _, client = await tv(env)
    await client.post(
        "/v1/device/screen", json={**video(50, title="A"), "changed_ago_ms": 0, "sampled_ago_ms": 0}
    )
    box.t += 10
    await client.post("/v1/device/screen", json={"screen": "browse", "changed_ago_ms": 0})
    box.t += 1
    resp = await env.client.post(
        "/v1/me/screen/ask", json={"question": "what", "onset_ago_ms": 6000}
    )
    assert resp.status_code == 202, resp.text
    row = env.svc.db.one("SELECT screen FROM screen_asks ORDER BY id DESC LIMIT 1")
    assert '"title":"A"' in row["screen"] and "_onset" in row["screen"]


# ---- review fixes ----------------------------------------------------------------------------


def test_a_heartbeat_long_after_the_last_change_is_clamped_not_refused(store):
    assert (
        validate_state({"screen": "player", "changed_ago_ms": 10**9})["changed_ago_ms"]
        == SCREEN_AGO_MAX_MS
    )
    send(store, video(0, duration_s=7200), changed_ago_ms=0, sampled_ago_ms=0)
    store.box.t += 630
    send(store, video(630, duration_s=7200), changed_ago_ms=630_000, sampled_ago_ms=5)
    row = store.db.one("SELECT changed_at FROM screen_history ORDER BY id DESC LIMIT 1")
    assert row["changed_at"] == pytest.approx(store.box.t - 600)


async def test_the_route_accepts_a_long_idle_heartbeat(env):
    _, client = await tv(env)
    resp = await client.post(
        "/v1/device/screen", json={"screen": "browse", "changed_ago_ms": 700_000}
    )
    assert resp.status_code == 204


def test_the_sample_closest_to_the_moment_wins_among_heartbeats(store):
    jitter = [0, 40, 5, 12, 3, 8, 2, 9, 1, 6]
    for i in range(10):  # a heartbeat every 30 s of one unchanged stretch
        send(
            store,
            video(30 * i, duration_s=7200),
            changed_ago_ms=30_000 * i - jitter[i] if i else 0,
            sampled_ago_ms=5,
        )
        store.box.t += 30
    for t, expect in ((270, 270), (265, 265), (100, 100), (0.5, 0.5)):
        res = store.state_at("u", "dev1", START + t)
        assert res.kind == "exact"
        assert res.state["position_s"] == pytest.approx(expect, abs=0.2), t


def test_a_stale_state_is_not_moved_on_past_the_last_report_plus_a_heartbeat(store):
    send(store, video(100), changed_ago_ms=0, sampled_ago_ms=0)
    store.box.t += 400
    res = store.state_at("u", "dev1", START + 390)
    assert res.kind == "stale"
    assert res.state["position_s"] == pytest.approx(100 + store.cfg.screens.heartbeat_s)


def test_a_moment_in_the_future_or_before_the_first_report_or_of_another_user(store):
    send(store, video(100), changed_ago_ms=0, sampled_ago_ms=0)
    assert store.state_at("u", "dev1", START + 1000).kind in ("exact", "stale")
    assert store.state_at("u", "dev1", START - 500).kind == "latest"
    assert store.state_at("other", "dev1", START).kind == "none"


def test_old_rows_go_without_a_new_insert(store):
    send(store, {"screen": "browse"}, changed_ago_ms=0)
    store.box.t += store.cfg.screens.history_keep_s + 10
    store.prune_old()
    assert store.db.one("SELECT COUNT(*) n FROM screen_history")["n"] == 0


async def test_a_retry_copies_the_screen_of_the_failed_task(env, world):  # noqa: F811
    box = Box(env.clock.t)
    env.svc.screens.clock = box
    _, client = await tv(env)
    await client.post(
        "/v1/device/screen",
        json={**video(100, title="First"), "changed_ago_ms": 0, "sampled_ago_ms": 0},
    )
    box.t += 10
    first = await ask(env, "Who?", mode="quick", onset_ago_ms=5000, onset_source="tap")
    await finished(env, first["id"])
    await client.post("/v1/device/screen", json={"screen": "browse", "changed_ago_ms": 0})
    box.t += 5
    retry = await ask(env, "Who?", mode="quick", snapshot_of=first["id"])
    view = await finished(env, retry["id"])
    assert view["screen"]["title"] == "First" and view["screen"]["_onset"]["source"] == "tap"
    other = await env.client.post("/v1/me/research", json={"question": "x", "snapshot_of": "99999"})
    assert other.status_code == 404
