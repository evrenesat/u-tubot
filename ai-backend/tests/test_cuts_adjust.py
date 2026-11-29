"""A film cut carried from one release to another by subtitle alignment, without the model."""

from __future__ import annotations

import pytest

from tests.test_cuts_api import wait_ready
from tests.test_cuts_film import ANSWER, KEY, Addon, film_params, post_film
from tests.test_films import public
from utubot.config import LLMTask
from utubot.films import FilmSubtitles, film_video_id

RELEASE_A = "The.Movie.1994.25fps.mkv|4000000"
RELEASE_B = "The.Movie.1994.23976fps.mkv|4100000"
ID_A = film_video_id(KEY, RELEASE_A)
ID_B = film_video_id(KEY, RELEASE_B)
DURATION_A = 600_000
SCALE = 25 / 23.976
DURATION_B = int(DURATION_A * SCALE)
PRESET = "cut-highlights-5"


def srt(items) -> bytes:
    def clock(seconds: float) -> str:
        ms = round(seconds * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    return "\n\n".join(
        f"{i + 1}\n{clock(s)} --> {clock(e)}\n{t}" for i, (s, e, t) in enumerate(items)
    ).encode()


def dialogue(scale=1.0, offset=0.0, count=58, every=10.0):
    return [
        (
            (4 + i * every) * scale + offset,
            (4 + i * every + 4) * scale + offset,
            f"This is the dialogue of scene number {i} of the film.",
        )
        for i in range(count)
    ]


@pytest.fixture
async def adjust_env(env):
    env.cfg.llm.cuts = LLMTask(model="cutmodel")
    env.cfg.cuts.poll_s = 0.02
    env.cfg.cuts.wait_ms_cap = 3000
    env.cfg.cuts.default_wait_ms = 0
    env.addon = Addon()
    env.addon.items = [
        {
            "id": "a",
            "url": "http://subs.test/a.srt",
            "lang": "eng",
            "subtitleFileName": "The.Movie.1994.25fps.srt",
        },
        {
            "id": "b",
            "url": "http://subs.test/b.srt",
            "lang": "eng",
            "subtitleFileName": "The.Movie.1994.23976fps.srt",
        },
    ]
    env.addon.files = {"/a.srt": srt(dialogue()), "/b.srt": srt(dialogue(SCALE, 2.0))}
    env.svc.cuts.films = FilmSubtitles(env.cfg.films, env.addon.transport(), public)
    env.cfg.films.subtitles_url = "http://addon.test"
    env.llm.cut_answer = ANSWER
    first = await post_film(
        env,
        video_id=ID_A,
        params=film_params(release=RELEASE_A, duration_ms=DURATION_A),
        preset=PRESET,
    )
    doc = await wait_ready(env, first.json()["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    env.built_a = doc["cut"]
    env.calls_after_a = len(env.llm.cut_calls)
    return env


def params_b():
    return film_params(release=RELEASE_B, duration_ms=DURATION_B)


class TestAdjust:
    async def test_the_picker_offers_the_cut_of_the_other_release(self, adjust_env):
        listed = await adjust_env.client.get(f"/v1/videos/{ID_B}/cuts", params=params_b())
        preset = next(p for p in listed.json()["presets"] if p["id"] == PRESET)
        assert preset["state"] == "none"
        assert preset["adjust_from"] == {"video_id": ID_A, "release": "The.Movie.1994.25fps.mkv"}

    async def test_the_cut_is_moved_to_the_new_clock_without_the_model(self, adjust_env):
        r = await post_film(
            adjust_env, video_id=ID_B, params=params_b(), preset=PRESET, adjust_from=ID_A
        )
        assert r.status_code == 200, r.text
        doc = await wait_ready(adjust_env, r.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        cut = doc["cut"]
        assert len(adjust_env.llm.cut_calls) == adjust_env.calls_after_a
        assert cut["video_id"] == ID_B and cut["duration_ms"] == DURATION_B
        assert cut["adjusted_from"]["video_id"] == ID_A
        assert cut["adjusted_from"]["scale"] == pytest.approx(SCALE, abs=1e-4)
        for old, new in zip(adjust_env.built_a["parts"], cut["parts"], strict=True):
            assert new["start_ms"] == pytest.approx(old["start_ms"] * SCALE + 2000, abs=60)
            assert new["end_ms"] == pytest.approx(old["end_ms"] * SCALE + 2000, abs=60)
        assert cut["skip_ranges_ms"][-1][1] == DURATION_B
        # the old cut stays with its own release
        listed = await adjust_env.client.get(
            f"/v1/videos/{ID_A}/cuts", params=film_params(release=RELEASE_A, duration_ms=DURATION_A)
        )
        shown = next(p for p in listed.json()["presets"] if p["id"] == PRESET)
        assert shown["cut"]["duration_ms"] == DURATION_A

    async def test_a_bad_fit_builds_the_cut_with_the_model_instead(self, adjust_env):
        wrong = dialogue(SCALE, 2.0)
        wrong = [(s + (150 if 15 <= i < 45 else 0), e, t) for i, (s, e, t) in enumerate(wrong)]
        adjust_env.addon.files["/b.srt"] = srt(wrong)
        r = await post_film(
            adjust_env, video_id=ID_B, params=params_b(), preset=PRESET, adjust_from=ID_A
        )
        doc = await wait_ready(adjust_env, r.json()["request_id"])
        assert doc["state"] == "ready", doc.get("error")
        assert "adjusted_from" not in doc["cut"]
        assert len(adjust_env.llm.cut_calls) == adjust_env.calls_after_a + 1

    async def test_a_release_with_no_cut_to_carry_is_refused(self, adjust_env):
        r = await post_film(
            adjust_env, video_id=ID_B, params=params_b(), preset="cut-skim-film", adjust_from=ID_A
        )
        assert r.status_code == 400

    async def test_another_title_cannot_be_the_source(self, adjust_env):
        other = film_video_id("imdb:tt0000999", RELEASE_A)
        r = await post_film(
            adjust_env, video_id=ID_B, params=params_b(), preset=PRESET, adjust_from=other
        )
        assert r.status_code == 400
