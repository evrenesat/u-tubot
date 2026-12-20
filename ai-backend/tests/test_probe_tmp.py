"""Scratch probe (deleted before commit): what the cuts answer says after an automatic Trailer."""

from __future__ import annotations

import pytest

from tests import test_cuts_film
from tests.test_auto_cuts import TRAILER, TRAILER_ANSWER, details_opened
from tests.test_cuts_api import wait_ready
from tests.test_cuts_film import FID, film_params


@pytest.fixture
async def film_env(env):
    return await test_cuts_film.film_env.__wrapped__(env)


async def test_probe_selection_after_auto_trailer(film_env):
    film_env.llm.cut_answer = TRAILER_ANSWER
    r = await details_opened(film_env)
    assert r.status_code == 200, r.text
    doc = await wait_ready(film_env, r.json()["requested"][0]["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    cuts = (await film_env.client.get(f"/v1/videos/{FID}/cuts", params=film_params())).json()
    print("SELECTION:", cuts.get("selection"))
    print("PRESETS:", [(p["id"], p["state"], p.get("suggested")) for p in cuts["presets"]])
    print("TRAILER PRESET:", [p for p in cuts["presets"] if p["id"] == TRAILER])


async def test_probe_selection_after_a_viewer_picked_trailer_elsewhere(film_env):
    """The viewer chose the Trailer for another release: does this one open with it?"""
    film_env.llm.cut_answer = TRAILER_ANSWER
    from tests.test_cuts_film import post_film

    other = post_film  # noqa: F841  (kept for clarity: the choice below is made through the API)
    r = await film_env.client.post(
        f"/v1/videos/{FID}/cuts/choose", params=film_params(), json={"preset": TRAILER}
    )
    print("CHOOSE:", r.status_code, r.text[:200])
    auto = await details_opened(film_env)
    doc = await wait_ready(film_env, auto.json()["requested"][0]["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    cuts = (await film_env.client.get(f"/v1/videos/{FID}/cuts", params=film_params())).json()
    print("SELECTION2:", cuts.get("selection"))