"""Research on a film: the picture is the exact onset frame, a missing picture is said plainly, and old pictures are pruned."""

from __future__ import annotations

import json

import pytest

from tests.test_research import ask, finished, with_tv, world  # noqa: F401  (the `world` fixture)
from utubot.research import FILM_NO_PICTURE, NO_PICTURE_SAID, SECONDS_PER_DAY
from utubot.screens import FRAME_FAILED, FrameUnavailable

FILM = {
    "screen": "film",
    "film": {"id": "imdb:tt1", "name": "A film", "stream_url": "https://films.example/a.mp4"},
    "position_s": 73.4,
}


class Now:
    """A settable clock for the research service: `now()` and `move(seconds)`."""

    def __init__(self, t: float = 1_800_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def move(self, seconds: float) -> None:
        self.t += seconds


def answer_saying(spoken: str) -> dict:
    return {
        "spoken": spoken,
        "blocks": [{"type": "text", "markdown": spoken}],
    }


async def test_a_film_question_takes_the_exact_frame_at_the_onset(env, world, monkeypatch):  # noqa: F811
    await with_tv(env, FILM)
    seen = []

    async def frame(state, *, exact=False):
        seen.append(exact)
        return b"\xff\xd8exact\xff\xd9"

    monkeypatch.setattr(env.svc.research.frames, "frame", frame)
    view = await finished(env, (await ask(env))["id"])
    assert seen == [True] * 4
    assert view["status"] == "done"


async def test_a_film_without_a_picture_stores_no_frame_and_says_so_plainly(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    await with_tv(env, FILM)

    async def frame(state, *, exact=False):
        raise FrameUnavailable(FRAME_FAILED)

    monkeypatch.setattr(env.svc.research.frames, "frame", frame)
    world.replies = [json.dumps(answer_saying("I could not get the picture from the film."))]
    view = await finished(env, (await ask(env))["id"])
    assert view["frame_url"] is None
    assert _frame_of(env, int(view["id"])) is None
    assert view["status"] == "done"
    assert view["steps"][1]["text"] == "The picture of the film could not be taken"
    assert NO_PICTURE_SAID in view["answer"]["spoken"].casefold()


async def test_a_film_host_that_refuses_says_so_in_the_step(env, world, monkeypatch):  # noqa: F811
    await with_tv(env, FILM)

    async def frame(state, *, exact=False):
        raise FrameUnavailable(FRAME_FAILED, reason="origin_403")

    monkeypatch.setattr(env.svc.research.frames, "frame", frame)
    world.replies = [json.dumps(answer_saying("I could not get the picture from the film."))]
    view = await finished(env, (await ask(env))["id"])
    assert view["steps"][1]["text"] == (
        "The picture of the film could not be taken (the film host refused the request)"
    )
    assert "films.example" not in json.dumps(view["steps"])


async def test_the_writer_is_told_the_picture_is_missing_and_must_not_name_anyone(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    await with_tv(env, FILM)

    async def frame(state, *, exact=False):
        raise FrameUnavailable(FRAME_FAILED)

    monkeypatch.setattr(env.svc.research.frames, "frame", frame)
    world.replies = [json.dumps(answer_saying("I could not get the picture from the film."))]
    await finished(env, (await ask(env))["id"])
    prompt = world.last_messages[1]["content"]
    assert "What the picture shows:\n" + FILM_NO_PICTURE in prompt


async def test_a_missing_picture_answer_without_the_sentence_is_repaired(env, world, monkeypatch):  # noqa: F811
    await with_tv(env, FILM)

    async def frame(state, *, exact=False):
        raise FrameUnavailable(FRAME_FAILED)

    monkeypatch.setattr(env.svc.research.frames, "frame", frame)
    world.replies = [
        json.dumps(answer_saying("It is probably the lead actor from the cast list.")),
        json.dumps(
            answer_saying("I could not get the picture from the film. The credits name the cast.")
        ),
    ]
    view = await finished(env, (await ask(env))["id"])
    assert world.kinds().count("write") == 2
    assert NO_PICTURE_SAID in view["answer"]["spoken"].casefold()
    assert "probably" not in view["answer"]["spoken"]


async def test_a_missing_picture_answer_that_still_skips_the_sentence_is_kept_as_the_fallback(
    env,
    world,  # noqa: F811
    monkeypatch,
):
    await with_tv(env, FILM)

    async def frame(state, *, exact=False):
        raise FrameUnavailable(FRAME_FAILED)

    monkeypatch.setattr(env.svc.research.frames, "frame", frame)
    world.replies = [json.dumps(answer_saying("It looks like the lead actor."))]
    view = await finished(env, (await ask(env))["id"])
    assert view["status"] == "done"
    assert view["answer"] is not None


def _insert_task(env, *, created_at: float, frame: bytes | None, updated_at: float | None = None):
    return env.svc.db.execute_id(
        "INSERT INTO research_tasks(user,question,mode,status,screen,answer,frame,cache_key,created_at,updated_at)"
        " VALUES('owner','q','quick','done','{}','{}',?,'k',?,?)",
        [frame, created_at, created_at if updated_at is None else updated_at],
    )


def _frame_of(env, task_id):
    return env.svc.db.one("SELECT frame FROM research_tasks WHERE id=?", [task_id])["frame"]


@pytest.fixture
def now(env):
    clock = Now()
    env.svc.research.clock = clock
    return clock


def test_a_frame_older_than_frame_keep_days_is_cleared_and_the_answer_stays(env, now):
    research = env.svc.research
    keep = env.cfg.research.frame_keep_days
    old = _insert_task(env, created_at=now() - (keep + 1) * SECONDS_PER_DAY, frame=b"\xff\xd8old")
    fresh = _insert_task(env, created_at=now() - (keep - 1) * SECONDS_PER_DAY, frame=b"\xff\xd8new")
    assert research.prune_frames() == 1
    assert _frame_of(env, old) is None
    assert _frame_of(env, fresh) == b"\xff\xd8new"
    assert env.svc.db.one("SELECT answer FROM research_tasks WHERE id=?", [old])["answer"] == "{}"


def test_the_frame_prune_runs_on_a_fake_clock_as_time_passes(env, now):
    research = env.svc.research
    keep = env.cfg.research.frame_keep_days
    task = _insert_task(env, created_at=now(), frame=b"\xff\xd8kept")
    assert research.prune_frames() == 0
    now.move((keep * SECONDS_PER_DAY) + 1)
    assert research.prune_frames() == 1
    assert _frame_of(env, task) is None
    assert research.prune_frames() == 0


def test_the_frame_prune_keeps_a_frame_exactly_at_the_limit(env, now):
    research = env.svc.research
    keep = env.cfg.research.frame_keep_days
    edge = _insert_task(env, created_at=now() - keep * SECONDS_PER_DAY, frame=b"\xff\xd8edge")
    assert research.prune_frames() == 0
    assert _frame_of(env, edge) == b"\xff\xd8edge"


def test_the_frame_prune_does_not_touch_rows_without_a_frame(env, now):
    research = env.svc.research
    _insert_task(env, created_at=now() - 100 * SECONDS_PER_DAY, frame=None)
    assert research.prune_frames() == 0


async def test_the_frame_prune_loop_runs_the_prune_each_day(env, monkeypatch):
    import asyncio

    research = env.svc.research
    calls = []

    def fake_prune():
        calls.append(1)
        if len(calls) == 2:
            raise asyncio.CancelledError
        return 0

    monkeypatch.setattr(research, "prune_frames", fake_prune)
    slept = []

    async def fake_sleep(seconds):
        slept.append(seconds)

    monkeypatch.setattr("utubot.research.asyncio.sleep", fake_sleep)
    with pytest.raises(asyncio.CancelledError):
        await research.prune_frames_loop()
    assert calls == [1, 1]
    assert slept == [SECONDS_PER_DAY]


def test_frame_keep_days_is_a_setting_with_a_default_of_seven():
    from utubot.config import ResearchConfig

    assert ResearchConfig().frame_keep_days == 7
    with pytest.raises(ValueError):
        ResearchConfig(frame_keep_days=0)


async def test_a_watch_along_film_question_never_takes_or_sends_a_picture(env, world, monkeypatch):  # noqa: F811
    await with_tv(env, FILM)
    taken = []

    async def frame(state, *, exact=False):
        taken.append(state)
        return b"\xff\xd8film\xff\xd9"

    monkeypatch.setattr(env.svc.research.frames, "frame", frame)
    world.replies = [json.dumps(answer_saying("I could not get the picture from the film."))]
    accepted = env.svc.research.submit(
        "owner", "What is happening in this scene?", "quick", None, no_future=True
    )
    view = await finished(env, int(accepted["id"]))
    assert taken == []
    assert view["frame_url"] is None
    assert _frame_of(env, int(view["id"])) is None
    assert view["steps"][1]["text"] == "The picture of the film could not be taken"
    assert NO_PICTURE_SAID in view["answer"]["spoken"].casefold()


async def test_a_live_server_setting_reaches_the_research_prune(env, now):
    research = env.svc.research
    keep = env.cfg.research.frame_keep_days
    task = _insert_task(env, created_at=now() - (keep + 1) * SECONDS_PER_DAY, frame=b"\xff\xd8live")
    r = await env.client.put(
        "/v1/admin/server-settings",
        json={"settings": {"research.frame_keep_days": keep + 2}},
        headers={"Authorization": "Bearer utb_testtoken"},
    )
    assert r.status_code == 200
    assert research.cfg is env.cfg
    assert research.prune_frames() == 0
    assert _frame_of(env, task) == b"\xff\xd8live"
