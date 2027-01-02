"""`GET /v1/films/continue`: the server's Continue watching list (design section E3). Synthetic titles only."""

from __future__ import annotations

import time

import httpx

from tests.conftest import OTHER_TOKEN, anon_client
from tests.test_films import public
from utubot.config import FilmsConfig
from utubot.film_episodes import FilmEpisodes
from utubot.film_states import WATCHED, FilmStates

SHOW = "tt9100001"
FILM = "tt9100002"
OTHER_SHOW = "tt9100003"
META_PATH = f"/meta/series/{SHOW}.json"
MIN = 60_000
NOW = int(time.time() * 1000)
T0 = 1_800_000_000.0
VIDEOS = [
    {"id": f"{SHOW}:2:12", "season": 2, "episode": 12, "name": "Synthetic Twelve"},
    {
        "id": f"{SHOW}:2:13",
        "season": 2,
        "episode": 13,
        "name": "Synthetic Thirteen",
        "released": "2001-01-01T00:00:00.000Z",
    },
    {
        "id": f"{SHOW}:1:1",
        "season": 1,
        "episode": 1,
        "name": "Synthetic One",
        "released": "2001-01-01T00:00:00.000Z",
    },
    {
        "id": f"{SHOW}:1:2",
        "season": 1,
        "episode": 2,
        "name": "Synthetic Two",
        "released": "2001-01-01T00:00:00.000Z",
    },
    {
        "id": f"{SHOW}:6:17",
        "season": 6,
        "episode": 17,
        "name": "Synthetic Seventeen",
        "released": "2001-01-01T00:00:00.000Z",
    },
    {
        "id": f"{SHOW}:6:18",
        "season": 6,
        "episode": 18,
        "name": "Synthetic Eighteen",
        "released": "2001-01-01T00:00:00.000Z",
    },
]


class Meta:
    def __init__(self):
        self.requests: list[str] = []

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if not request.url.path.startswith("/meta/series/"):
                return httpx.Response(404)
            self.requests.append(request.url.path)
            return httpx.Response(200, json={"meta": {"id": SHOW, "videos": VIDEOS}})

        return httpx.MockTransport(handler)


class Clock:
    def __call__(self):
        return T0


def use_meta(env, meta: Meta) -> None:
    env.svc.film_episodes = FilmEpisodes(
        env.svc.db, FilmsConfig(meta_url="http://meta.test"), meta.transport(), public, Clock()
    )


def insert(env, user: str, **row) -> None:
    base = {
        "id": f"{SHOW}:2:12",
        "title_id": SHOW,
        "type": "series",
        "name": "Synthetic Show",
        "poster": "",
        "season": 2,
        "episode": 12,
        "position_ms": 2_700_000,
        "duration_ms": 2_700_000,
        "updated_ms": NOW - MIN,
        "device": "tv-a",
        "removed": 0,
    }
    base.update(row)
    seq = env.svc.db.one(
        "SELECT COALESCE(MAX(seq),0)+1 AS s FROM film_progress WHERE user=?", [user]
    )["s"]
    env.svc.db.execute(
        "INSERT INTO film_progress(user,id,title_id,type,name,poster,season,episode,position_ms,duration_ms,"
        "updated_ms,device,removed,seq) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            user,
            base["id"],
            base["title_id"],
            base["type"],
            base["name"],
            base["poster"],
            base["season"],
            base["episode"],
            base["position_ms"],
            base["duration_ms"],
            base["updated_ms"],
            base["device"],
            base["removed"],
            seq,
        ],
    )


def film(env, user: str = "owner", title: str = FILM, updated: int | None = None) -> None:
    insert(
        env,
        user,
        id=title,
        title_id=title,
        type="movie",
        name="Synthetic Film",
        season=None,
        episode=None,
        position_ms=600_000,
        duration_ms=6_000_000,
        updated_ms=updated or NOW - MIN,
    )


async def test_the_answer_has_the_cards_hidden_list_and_seq(env):
    film(env)
    got = await env.client.get("/v1/films/continue")

    assert got.status_code == 200, got.text
    body = got.json()
    assert set(body) >= {"seq", "generated_ms", "more", "items", "hidden"}
    assert body["seq"] == 1 and body["more"] is False and body["hidden"] == []
    card = body["items"][0]
    assert (
        card["kind"] == "resume" and card["title_id"] == FILM and card["name"] == "Synthetic Film"
    )
    assert card["season"] is None and card["episode"] is None
    assert card["position_ms"] == 600_000 and card["duration_ms"] == 6_000_000
    assert card["updated_ms"] == NOW - MIN and card["device"] == "tv-a"
    assert {"poster", "reason", "episode_title", "type", "id"} <= set(card)


async def test_the_route_needs_a_signed_in_user(env):
    denied = await anon_client(env).get("/v1/films/continue")
    assert denied.status_code == 401


async def test_the_etag_lets_an_unchanged_list_answer_304(env):
    film(env)
    first = await env.client.get("/v1/films/continue")
    etag = first.headers["etag"]

    again = await env.client.get("/v1/films/continue", headers={"If-None-Match": etag})
    assert again.status_code == 304 and again.headers["etag"] == etag

    film(env, title="tt9100009")
    changed = await env.client.get("/v1/films/continue", headers={"If-None-Match": etag})
    assert changed.status_code == 200 and changed.headers["etag"] != etag
    assert changed.json()["seq"] == 2 and len(changed.json()["items"]) == 2


async def test_each_user_sees_only_their_own_rows(env):
    film(env, user="owner", title=FILM)
    film(env, user="partner", title="tt9100008")

    owner = [
        card["title_id"] for card in (await env.client.get("/v1/films/continue")).json()["items"]
    ]
    partner = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    theirs = [
        card["title_id"] for card in (await partner.get("/v1/films/continue")).json()["items"]
    ]

    assert owner == [FILM]
    assert theirs == ["tt9100008"]


async def test_a_series_without_a_list_is_finished_unknown_and_starts_one_fetch(env):
    meta = Meta()
    use_meta(env, meta)
    insert(env, "owner")

    got = await env.client.get("/v1/films/continue")
    assert got.status_code == 200, got.text
    card = got.json()["items"][0]
    assert card["title_id"] == SHOW and card["kind"] == "finished_unknown"
    assert card["reason"] == "episodes_unknown"

    await env.svc.film_episodes.drain()
    await env.client.get("/v1/films/continue")
    await env.svc.film_episodes.drain()
    assert meta.requests == [META_PATH]


async def test_a_stored_list_answers_next_after_the_finished_episode(env):
    meta = Meta()
    use_meta(env, meta)
    insert(env, "owner")
    await env.svc.film_episodes.refresh(SHOW)

    got = await env.client.get("/v1/films/continue")
    card = got.json()["items"][0]
    assert card["kind"] == "next"
    assert (card["season"], card["episode"]) == (2, 13)
    assert card["episode_title"] == "Synthetic Thirteen"
    assert card["id"] == f"{SHOW}:2:13"


async def test_the_answer_carries_the_episode_lists_of_series_with_a_stored_list(env):
    meta = Meta()
    use_meta(env, meta)
    insert(env, "owner")
    await env.svc.film_episodes.refresh(SHOW)

    body = (await env.client.get("/v1/films/continue")).json()
    episodes = body["episodes"][SHOW]
    assert [(entry["season"], entry["episode"]) for entry in episodes] == [
        (1, 1),
        (1, 2),
        (2, 12),
        (2, 13),
        (6, 17),
        (6, 18),
    ]
    assert episodes[0] == {
        "season": 1,
        "episode": 1,
        "name": "Synthetic One",
        "released_ms": 978307200000,
    }
    assert episodes[2]["released_ms"] is None
    assert all(set(entry) == {"season", "episode", "name", "released_ms"} for entry in episodes)


async def test_the_answer_has_no_episodes_for_a_series_without_a_list(env):
    meta = Meta()
    use_meta(env, meta)
    insert(env, "owner")

    body = (await env.client.get("/v1/films/continue")).json()
    assert body["episodes"] == {}


async def test_a_new_episode_list_changes_the_etag(env):
    meta = Meta()
    use_meta(env, meta)
    insert(env, "owner")
    first = await env.client.get("/v1/films/continue")
    etag = first.headers["etag"]
    assert SHOW not in first.json()["episodes"]

    await env.svc.film_episodes.refresh(SHOW)
    changed = await env.client.get("/v1/films/continue", headers={"If-None-Match": etag})
    assert changed.status_code == 200 and changed.headers["etag"] != etag
    assert SHOW in changed.json()["episodes"]


async def test_a_series_episode_in_progress_answers_a_resume_card_with_its_episode(env):
    """The series the owner watched an hour ago and left mid-episode: the card names the episode and the position, so
    the TV can draw the row from the answer alone (UTB-1661)."""
    meta = Meta()
    use_meta(env, meta)
    insert(env, "owner", position_ms=900_000, duration_ms=2_700_000)
    await env.svc.film_episodes.refresh(SHOW)

    got = await env.client.get("/v1/films/continue")
    assert got.status_code == 200, got.text
    card = got.json()["items"][0]
    assert card["type"] == "series" and card["kind"] == "resume"
    assert card["title_id"] == SHOW and card["name"] == "Synthetic Show"
    assert (card["season"], card["episode"]) == (2, 12)
    assert card["id"] == f"{SHOW}:2:12"
    assert card["episode_title"] == "Synthetic Twelve"
    assert card["position_ms"] == 900_000 and card["duration_ms"] == 2_700_000
    assert card["reason"] is None


async def test_a_removed_title_is_hidden_with_its_reason(env):
    insert(env, "owner", updated_ms=NOW - 2 * MIN)
    insert(
        env,
        "owner",
        id=SHOW,
        title_id=SHOW,
        type="series",
        name="Synthetic Show",
        season=None,
        episode=None,
        position_ms=0,
        duration_ms=0,
        updated_ms=NOW - MIN,
        removed=1,
    )

    body = (await env.client.get("/v1/films/continue")).json()
    assert body["items"] == []
    assert body["hidden"] == [{"title_id": SHOW, "name": "Synthetic Show", "reason": "dismissed"}]


async def test_the_answer_carries_the_authoritative_watched_ids(env):
    film(env)
    insert(env, "owner", position_ms=900_000, duration_ms=2_700_000)

    first = await env.client.get("/v1/films/continue")
    assert first.json()["watched_ids"] == []
    etag = first.headers["etag"]

    await env.client.put(
        "/v1/films/states",
        json={
            "title_id": FILM,
            "state": WATCHED,
            "on": True,
            "type": "movie",
            "name": "Synthetic Film",
        },
    )
    await env.client.put(
        "/v1/films/states",
        json={
            "title_id": SHOW,
            "state": WATCHED,
            "on": True,
            "video_id": f"{SHOW}:2:12",
            "type": "series",
            "name": "Synthetic Show",
        },
    )

    changed = await env.client.get("/v1/films/continue", headers={"If-None-Match": etag})
    assert changed.status_code == 200 and changed.headers["etag"] != etag
    assert changed.json()["watched_ids"] == sorted([FILM, f"{SHOW}:2:12"])
    assert FILM not in [card["title_id"] for card in changed.json()["items"]]
    assert changed.json()["hidden"] == [
        {"title_id": FILM, "name": "Synthetic Film", "reason": "film_finished"}
    ]


async def test_the_newest_100_cards_are_shown_and_more_is_set(env):
    for index in range(101):
        film(env, title=f"tt9200{index:03d}", updated=NOW - (index + 1) * 1000)

    body = (await env.client.get("/v1/films/continue")).json()
    assert len(body["items"]) == 100 and body["more"] is True
    assert body["items"][0]["title_id"] == "tt9200000"
    assert "tt9200100" not in [card["title_id"] for card in body["items"]]


async def test_the_route_answers_without_the_list_when_the_meta_service_is_down(env):
    insert(env, "owner")
    got = await env.client.get("/v1/films/continue")
    assert got.status_code == 200 and got.json()["items"][0]["kind"] == "finished_unknown"


async def test_a_stremio_error_clip_shorter_than_two_minutes_never_makes_a_card(env):
    insert(
        env,
        "owner",
        id=f"{SHOW}:4:20",
        season=4,
        episode=20,
        position_ms=5_500,
        duration_ms=30_000,
        device="Stremio",
    )
    body = (await env.client.get("/v1/films/continue")).json()
    assert body["items"] == []
    assert body["hidden"] == [{"title_id": SHOW, "name": "Synthetic Show", "reason": "below_floor"}]


async def test_a_stremio_error_clip_with_a_watched_state_never_makes_a_card(env):
    insert(
        env,
        "owner",
        id=f"{SHOW}:4:20",
        season=4,
        episode=20,
        position_ms=5_500,
        duration_ms=30_000,
        device="Stremio",
    )
    FilmStates(env.svc.db).set(
        "owner",
        SHOW,
        WATCHED,
        True,
        video_id=f"{SHOW}:4:20",
        type="series",
        name="Synthetic Show",
        at_ms=NOW - MIN,
        now_ms=NOW,
    )
    body = (await env.client.get("/v1/films/continue")).json()
    assert body["items"] == []
    assert body["hidden"] == [{"title_id": SHOW, "name": "Synthetic Show", "reason": "below_floor"}]


async def test_an_accidental_old_episode_keeps_the_next_card(env):
    meta = Meta()
    use_meta(env, meta)
    insert(
        env,
        "owner",
        id=f"{SHOW}:6:17",
        season=6,
        episode=17,
        position_ms=2_700_000,
        duration_ms=2_700_000,
        updated_ms=NOW - 2 * MIN,
    )
    insert(
        env,
        "owner",
        id=f"{SHOW}:1:1",
        season=1,
        episode=1,
        position_ms=44_000,
        duration_ms=2_700_000,
        updated_ms=NOW - MIN,
    )
    await env.svc.film_episodes.refresh(SHOW)

    card = (await env.client.get("/v1/films/continue")).json()["items"][0]
    assert card["kind"] == "next"
    assert (card["season"], card["episode"]) == (6, 18)


async def test_an_accidental_old_episode_in_watched_states_keeps_the_next_card(env):
    meta = Meta()
    use_meta(env, meta)
    insert(
        env,
        "owner",
        id=f"{SHOW}:6:17",
        season=6,
        episode=17,
        position_ms=2_700_000,
        duration_ms=2_700_000,
        updated_ms=NOW - 2 * MIN,
    )
    insert(
        env,
        "owner",
        id=f"{SHOW}:1:1",
        season=1,
        episode=1,
        position_ms=44_000,
        duration_ms=2_700_000,
        updated_ms=NOW - MIN,
    )
    env.svc.db.execute(
        "INSERT INTO film_states(user,title_id,video_id,state,value,changed_ms,origin,seq)"
        " VALUES('owner',?,?,'watched',1,?,'tv',1)",
        [SHOW, f"{SHOW}:1:1", NOW - 3 * MIN],
    )
    await env.svc.film_episodes.refresh(SHOW)

    card = (await env.client.get("/v1/films/continue")).json()["items"][0]
    assert card["kind"] == "next"
    assert (card["season"], card["episode"]) == (6, 18)
    assert card["updated_ms"] == NOW - 2 * MIN


async def test_a_rewatched_old_episode_takes_the_card_after_six_minutes(env):
    meta = Meta()
    use_meta(env, meta)
    insert(
        env,
        "owner",
        id=f"{SHOW}:6:17",
        season=6,
        episode=17,
        position_ms=2_700_000,
        duration_ms=2_700_000,
        updated_ms=NOW - 2 * MIN,
    )
    insert(
        env,
        "owner",
        id=f"{SHOW}:1:1",
        season=1,
        episode=1,
        position_ms=360_000,
        duration_ms=2_700_000,
        updated_ms=NOW - MIN,
    )
    await env.svc.film_episodes.refresh(SHOW)

    card = (await env.client.get("/v1/films/continue")).json()["items"][0]
    assert card["kind"] == "resume"
    assert (card["season"], card["episode"]) == (1, 1)
    assert card["position_ms"] == 360_000


async def test_removing_an_episode_dismisses_the_title_and_keeps_its_position(env):
    meta = Meta()
    use_meta(env, meta)
    now = int(time.time() * 1000)
    insert(
        env,
        "owner",
        id=f"{SHOW}:6:17",
        season=6,
        episode=17,
        position_ms=2_700_000,
        duration_ms=2_700_000,
        updated_ms=now - 3 * MIN,
    )
    insert(
        env,
        "owner",
        id=f"{SHOW}:6:18",
        season=6,
        episode=18,
        position_ms=900_000,
        duration_ms=2_700_000,
        updated_ms=now - 2 * MIN,
    )
    await env.svc.film_episodes.refresh(SHOW)

    deleted = await env.client.delete(
        f"/v1/films/progress/{SHOW}:6:18", params={"at_ms": now, "sent_ms": now}
    )
    assert deleted.status_code == 200, deleted.text
    body = (await env.client.get("/v1/films/continue")).json()
    assert body["items"] == []
    assert body["hidden"] == [{"title_id": SHOW, "name": "Synthetic Show", "reason": "dismissed"}]

    snapshot = (await env.client.get("/v1/films/progress")).json()["items"]
    episode = next(item for item in snapshot if item["id"] == f"{SHOW}:6:18")
    assert episode["position_ms"] == 900_000 and episode["removed"] is False

    newer = await env.client.put(
        "/v1/films/progress",
        json={
            "items": [
                {
                    "id": f"{SHOW}:6:18",
                    "title_id": SHOW,
                    "type": "series",
                    "name": "Synthetic Show",
                    "poster": "",
                    "season": 6,
                    "episode": 18,
                    "position_ms": 1_200_000,
                    "duration_ms": 2_700_000,
                    "updated_ms": now + 60_000,
                    "device": "tv-a",
                }
            ]
        },
    )
    assert newer.status_code == 200 and newer.json()["stored"] == 1
    card = (await env.client.get("/v1/films/continue")).json()["items"][0]
    assert card["kind"] == "resume"
    assert (card["season"], card["episode"]) == (6, 18)
    assert card["position_ms"] == 1_200_000


async def test_an_accidental_old_episode_does_not_resurrect_a_removed_title(env):
    meta = Meta()
    use_meta(env, meta)
    insert(
        env,
        "owner",
        id=f"{SHOW}:6:17",
        season=6,
        episode=17,
        position_ms=2_700_000,
        duration_ms=2_700_000,
        updated_ms=NOW - 3 * MIN,
    )
    insert(
        env,
        "owner",
        id=SHOW,
        title_id=SHOW,
        type="series",
        name="Synthetic Show",
        season=None,
        episode=None,
        position_ms=0,
        duration_ms=0,
        updated_ms=NOW - 2 * MIN,
        removed=1,
    )
    insert(
        env,
        "owner",
        id=f"{SHOW}:1:1",
        season=1,
        episode=1,
        position_ms=44_000,
        duration_ms=2_700_000,
        updated_ms=NOW - MIN,
    )
    await env.svc.film_episodes.refresh(SHOW)

    body = (await env.client.get("/v1/films/continue")).json()
    assert body["items"] == []
    assert body["hidden"] == [{"title_id": SHOW, "name": "Synthetic Show", "reason": "dismissed"}]
