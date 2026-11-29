# ruff: noqa: F401, F811
"""The film id is derived the same way on the TV and here: shared vectors, and the refusal names the id."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.test_cuts_api import wait_ready
from tests.test_cuts_film import FID, KEY, RELEASE, film_env, film_params
from utubot.films import film_source, film_video_id, legacy_film_video_ids, normalize_release_key

VECTORS = json.loads(
    (Path(__file__).resolve().parents[2] / "ai" / "film_id_vectors.json").read_text("utf-8")
)["vectors"]


@pytest.mark.parametrize("case", VECTORS, ids=[v["name"] for v in VECTORS])
def test_shared_vectors(case):
    assert normalize_release_key(case["release_key"]) == case["normalized"]
    assert film_video_id(case["source_key"], case["release_key"]) == case["video_id"]
    assert film_source(case["source_key"], case["release_key"]).video_id == case["video_id"]


def test_decorated_title_derives_one_id_whatever_the_spacing():
    lines = "[RD+] Torrentio\n1080p 💾 1.88 GB"
    flat = "[RD+] Torrentio 1080p 💾 1.88 GB"
    assert film_video_id(KEY, lines) == film_video_id(KEY, f"  {flat}  ")


def test_legacy_ids_cover_the_stripped_and_the_raw_key():
    release = " Name\n Two|5 "
    assert len(legacy_film_video_ids(KEY, release)) == 2
    assert legacy_film_video_ids(KEY, "Name Two|5") == [film_video_id(KEY, "Name Two|5")]


async def test_mismatched_id_answers_the_expected_one(film_env):
    wrong = "fd15c868b60"
    r = await film_env.client.get(f"/v1/videos/{wrong}/cuts", params=film_params())
    assert r.status_code == 400
    assert f"expected {FID}" in r.json()["error"]
    assert wrong in r.json()["error"]


async def test_any_spelling_of_the_key_reaches_the_same_release(film_env):
    messy = film_params(release=f"  {RELEASE}\r\n")
    r = await film_env.client.get(f"/v1/videos/{FID}/cuts", params=messy)
    assert r.status_code == 200, r.text


async def test_a_cut_stored_under_an_old_id_stays_reachable(film_env):
    spaced = "The Movie 1994\n1080p|4000000"
    old_id = legacy_film_video_ids(KEY, spaced)[0]
    new_id = film_video_id(KEY, spaced)
    assert old_id != new_id
    params = film_params(release=spaced)
    first = await film_env.client.post(
        f"/v1/videos/{old_id}/cuts", params=params, json={"preset": "cut-highlights-5"}
    )
    assert first.status_code == 200, first.text
    await wait_ready(film_env, first.json()["request_id"])
    again = await film_env.client.post(
        f"/v1/videos/{new_id}/cuts", params=params, json={"preset": "cut-skim-film"}
    )
    assert again.status_code == 200, again.text
    row = film_env.svc.db.one(
        "SELECT video_id FROM cut_requests WHERE id=?", [again.json()["request_id"]]
    )
    assert row["video_id"] == old_id
