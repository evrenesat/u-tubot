"""Scratch probe (deleted before commit): does a last-used Trailer spill over to another release?"""

from __future__ import annotations

import pytest

from tests import test_cuts_film
from tests.test_auto_cuts import TRAILER, TRAILER_ANSWER, details_opened
from tests.test_cuts_api import wait_ready
from tests.test_cuts_film import FID, RELEASE, film_params, post_film


@pytest.fixture
async def film_env(env):
    return await test_cuts_film.film_env.__wrapped__(env)


async def selection(env, video_id=FID, **params):
    cuts = (await env.client.get(f"/v1/videos/{video_id}/cuts", params=film_params(**params))).json()
    return cuts.get("selection")


async def test_probe_last_used_trailer_spills_over(film_env):
    film_env.llm.cut_answer = TRAILER_ANSWER
    # The viewer picks the Trailer for one release (an ordinary viewer request).
    first = await post_film(film_env, preset=TRAILER)
    doc = await wait_ready(film_env, first.json()["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    print("SEL of the release that was asked:", await selection(film_env))

    # Another release of the same title: the server builds its Trailer by itself.
    second_release = "The.Movie.1994.2160p.WEB-DL-GROUP.mkv|9000000"
    from utubot.films import film_video_id
    from tests.test_cuts_film import KEY

    second = film_video_id(KEY, second_release)
    r = await details_opened(film_env, second, release=second_release)
    assert r.status_code == 200, r.text
    doc = await wait_ready(film_env, r.json()["requested"][0]["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    print("SEL of the automatic release:", await selection(film_env, second, release=second_release))


async def test_probe_choice_for_the_same_release(film_env):
    film_env.llm.cut_answer = TRAILER_ANSWER
    r = await film_env.client.post(
        f"/v1/videos/{FID}/cuts", params=film_params(), json={"preset": TRAILER}
    )
    print("POST cut:", r.status_code, r.text[:160])
    if r.status_code == 200:
        doc = await wait_ready(film_env, r.json()["request_id"])
        print("state:", doc["state"])
        print("SEL:", await selection(film_env))