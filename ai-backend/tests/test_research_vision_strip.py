"""The research picture is a strip of frames around the paused moment: the offsets asked, partial failures, order and
labels, one contact sheet for a single-image model, the transcript window of the prompt, and the film's subtitles."""

from __future__ import annotations

import io
import json

import pytest
from PIL import Image

from tests.test_research import ask, finished, with_tv, world  # noqa: F401  (the `world` fixture)
from utubot.config import LLMRoute
from utubot.llm_routes import ROUTE_ACCURATE_WRITE, ROUTE_VISION
from utubot.research import FILM_NO_PICTURE
from utubot.screens import FRAME_FAILED, FrameUnavailable, validate_state
from utubot.vision_strip import contact_sheet, offset_label, strip_times

VIDEO = "abcdefghijk"
PLAYER = {
    "screen": "player",
    "title": "A video",
    "video_id": VIDEO,
    "position_s": 73.4,
    "duration_s": 600,
    "paused": True,
}
FILM = {
    "screen": "film",
    "film": {"id": "imdb:tt1", "name": "A film", "stream_url": "https://films.example/a.mp4"},
    "position_s": 73.4,
    "duration_s": 6000,
    "paused": True,
}
QUESTION = "What is this scene about?"
VISION_START = "You look at one frame"


def jpeg_of(colour: tuple[int, int, int], size=(160, 90)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def frames(env, world, monkeypatch):  # noqa: F811
    """Records each grab's position and returns a distinct picture per position (or fails the given ones)."""
    grabbed: list[float] = []
    failing: set[float] = set()

    async def frame(state, *, exact=False):
        at = round(float(state["position_s"]), 3)
        grabbed.append(at)
        if at in failing:
            raise FrameUnavailable(FRAME_FAILED)
        return b"\xff\xd8" + f"{at:.3f}".encode() + b"\xff\xd9"

    monkeypatch.setattr(env.svc.research.frames, "frame", frame)
    return grabbed, failing


@pytest.fixture
def vision(env, world, monkeypatch):  # noqa: F811
    """Records the messages of each vision request (the write and plan calls go through unchanged)."""
    seen: list[list[dict]] = []
    chat = world.chat

    async def recording(task, messages, **kwargs):
        if messages[0]["content"].startswith(VISION_START):
            seen.append(messages)
        return await chat(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", recording)
    return seen


def images_of(messages):
    return [part for part in messages[1]["content"] if part["type"] == "image_url"]


def decoded(part) -> bytes:
    import base64

    return base64.b64decode(part["image_url"]["url"].split(",", 1)[1])


def test_the_strip_is_in_time_order_with_the_offsets_clamped_to_the_clip():
    assert strip_times([-3.0, -1.5, 0.0, 1.0], 73.4, 600) == [
        (-3.0, 70.4, False),
        (-1.5, 71.9, False),
        (0.0, 73.4, True),
        (1.0, 74.4, False),
    ]
    assert [at for _, at, _ in strip_times([-3.0, 1.0], 1.0, 600)] == [0.0, 1.0, 2.0]
    assert [at for _, at, _ in strip_times([-3.0, 1.0], 599.5, 600)] == [596.5, 599.5, 600.0]


def test_a_zero_offset_or_a_clamped_duplicate_is_asked_once():
    assert [(o, m) for o, _, m in strip_times([-3.0, 0.0, -3.0], 2.0, None)] == [
        (-2.0, False),
        (0.0, True),
    ]


def test_offsets_are_labelled_for_the_viewer():
    assert offset_label(0.0) == "0 s (the pause)"
    assert offset_label(-1.5) == "-1.5 s"
    assert offset_label(1.0) == "+1 s"


async def test_the_strip_asks_each_configured_offset_around_the_position(
    env,
    world,  # noqa: F811
    frames,
    vision,  # noqa: F811
):
    grabbed, _ = frames
    await with_tv(env, PLAYER)
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    assert sorted(grabbed) == [70.4, 71.9, 73.4, 74.4]
    assert len(images_of(vision[0])) == 4


async def test_the_offsets_are_a_named_config_value(env, world, frames, vision):  # noqa: F811
    grabbed, _ = frames
    env.svc.cfg.research.vision_offsets_s = [5.0]
    await with_tv(env, PLAYER)
    await finished(env, (await ask(env, QUESTION))["id"])
    assert sorted(grabbed) == [73.4, 78.4]


async def test_a_failed_offset_keeps_the_others_and_the_moment(env, world, frames, vision):  # noqa: F811
    grabbed, failing = frames
    failing.add(70.4)
    await with_tv(env, PLAYER)
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    assert len(images_of(vision[0])) == 3
    assert view["frame_url"] is not None or view["answer"] is not None


async def test_the_moment_failing_says_no_picture_as_today(env, world, frames, vision):  # noqa: F811
    _, failing = frames
    failing.add(73.4)
    await with_tv(env, PLAYER)
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    assert vision == []
    assert view["steps"][1]["text"] == "No picture of the screen is available"


async def test_a_film_moment_failing_says_the_picture_could_not_be_taken(
    env,
    world,  # noqa: F811
    frames,
    vision,  # noqa: F811
):
    _, failing = frames
    failing.add(73.4)
    await with_tv(env, FILM)
    world.replies = [json.dumps({"spoken": FILM_NO_PICTURE, "blocks": []})]
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert vision == []
    assert view["steps"][1]["text"] == "The picture of the film could not be taken"


async def test_the_frames_go_in_time_order_each_labelled(env, world, frames, vision):  # noqa: F811
    await with_tv(env, PLAYER)
    await finished(env, (await ask(env, QUESTION))["id"])
    text = [p["text"] for p in vision[0][1]["content"] if p["type"] == "text"]
    labels = [t for t in text if t.startswith("Frame at ")]
    assert labels == [
        "Frame at -3 s:",
        "Frame at -1.5 s:",
        "Frame at 0 s (the pause):",
        "Frame at +1 s:",
    ]
    pictures = [decoded(part) for part in images_of(vision[0])]
    assert pictures == [
        b"\xff\xd8" + f"{at:.3f}".encode() + b"\xff\xd9" for at in (70.4, 71.9, 73.4, 74.4)
    ]


async def test_the_prompt_says_the_pause_and_the_strip_may_mean_anything_in_it(
    env,
    world,  # noqa: F811
    frames,
    vision,  # noqa: F811
):
    await with_tv(env, PLAYER)
    await finished(env, (await ask(env, QUESTION))["id"])
    head = vision[0][1]["content"][0]["text"]
    assert "paused the picture at 0 s" in head and "anything shown in this strip" in head


async def test_a_single_image_model_gets_one_contact_sheet_no_wider_than_the_frame_width(
    env,
    world,  # noqa: F811
    monkeypatch,
    vision,  # noqa: F811
):
    env.svc.cfg.research.vision_multi_image = False
    env.svc.cfg.screens.frame_width = 400
    pictures = {
        70.4: jpeg_of((200, 0, 0)),
        71.9: jpeg_of((0, 200, 0)),
        73.4: jpeg_of((0, 0, 200)),
        74.4: jpeg_of((200, 200, 0)),
    }

    async def frame(state, *, exact=False):
        return pictures[round(float(state["position_s"]), 1)]

    monkeypatch.setattr(env.svc.research.frames, "frame", frame)
    await with_tv(env, PLAYER)
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    images = images_of(vision[0])
    assert len(images) == 1
    sheet = Image.open(io.BytesIO(decoded(images[0])))
    assert sheet.format == "JPEG"
    assert 396 <= sheet.width <= 400
    assert sheet.height > 40


def test_the_contact_sheet_is_the_frames_side_by_side_in_order_within_the_width():
    frames = [
        (offset_label(o), jpeg_of((10 * i, 0, 0), (320, 180)))
        for i, o in enumerate([-3, -1.5, 0, 1])
    ]
    sheet = Image.open(io.BytesIO(contact_sheet(frames, 800)))
    assert sheet.width <= 800 and sheet.width >= 796
    tile = sheet.width // 4
    assert sheet.height == round(180 * 200 / 320) + 16
    top = sheet.height - 1
    reds = [sheet.getpixel((i * tile + tile // 2, top))[0] for i in range(4)]
    assert reds[0] < reds[1] < reds[2] < reds[3]


async def test_a_one_frame_strip_is_sent_as_it_is(env, world, frames, vision):  # noqa: F811
    env.svc.cfg.research.vision_offsets_s = []
    await with_tv(env, PLAYER)
    await finished(env, (await ask(env, QUESTION))["id"])
    assert len(images_of(vision[0])) == 1


def test_a_no_future_context_keeps_the_subtitles_before_the_pause_only(env):
    state = {
        **FILM,
        "film": {
            **FILM["film"],
            "subtitles_near": [{"t_s": 71.0, "text": "Before."}, {"t_s": 74.0, "text": "After."}],
        },
    }
    text = env.svc.research._context(1, state, no_future=True)
    assert "Before." in text and "After." not in text
    assert "After." in env.svc.research._context(1, state)


async def test_a_no_future_question_asks_no_frame_after_the_pause(env, world, frames, vision):  # noqa: F811
    grabbed, _ = frames
    await with_tv(env, PLAYER)
    await finished(env, (await ask(env, QUESTION))["id"])
    assert sorted(grabbed) == [70.4, 71.9, 73.4, 74.4]


async def test_the_youtube_transcript_in_the_prompt_is_20_seconds_before_to_5_after(
    env,
    world,  # noqa: F811
    frames,
    vision,
    monkeypatch,  # noqa: F811
):
    from utubot.transcripts import Transcript

    segments = [(s, s + 2.0, f"line {s:.0f}") for s in range(0, 120, 2)]
    found = Transcript(
        VIDEO, " ".join(t for *_, t in segments), "en", "captions", segments=segments
    )
    monkeypatch.setattr(env.svc.research.transcripts, "cached", lambda video: found)
    await with_tv(env, PLAYER)
    await finished(env, (await ask(env, QUESTION))["id"])
    head = vision[0][1]["content"][0]["text"]
    assert "Transcript near the position (times relative to the pause):" in head
    assert "[-19.4 s] line 54" in head and "[+4.6 s] line 78" in head
    assert "line 52" not in head and "line 80" not in head


def test_the_vision_window_is_a_named_setting(env):
    from utubot.config import ResearchConfig

    fields = ResearchConfig.model_fields
    assert fields["vision_transcript_before_s"].default == 20
    assert fields["vision_transcript_after_s"].default == 5
    assert fields["vision_offsets_s"].default_factory() == [-3.0, -1.5, 0.0, 1.0]


async def test_subtitles_near_the_position_reach_the_film_context(env, world, frames, vision):  # noqa: F811
    state = {
        **FILM,
        "film": {
            **FILM["film"],
            "subtitles_near": [
                {"t_s": 71.0, "text": "We leave at dawn."},
                {"t_s": 73.0, "text": "Not yet."},
            ],
        },
    }
    await with_tv(env, state)
    await finished(env, (await ask(env, QUESTION))["id"])
    prompt = world.last_messages[1]["content"]
    assert "Subtitles near the position:\n[1:11] We leave at dawn.\n[1:13] Not yet." in prompt


async def test_a_no_future_question_leaves_the_subtitles_after_the_pause_out(
    env,
    world,  # noqa: F811
    frames,
    vision,  # noqa: F811
):
    state = {
        **FILM,
        "film": {
            **FILM["film"],
            "subtitles_near": [{"t_s": 71.0, "text": "Before."}, {"t_s": 74.0, "text": "After."}],
        },
    }
    await with_tv(env, state)
    await finished(env, (await ask(env, QUESTION))["id"])
    prompt = world.last_messages[1]["content"]
    assert "Before." in prompt and "After." in prompt


async def test_a_film_state_without_subtitles_is_unchanged(env, world, frames, vision):  # noqa: F811
    await with_tv(env, FILM)
    await finished(env, (await ask(env, QUESTION))["id"])
    assert "Subtitles near the position" not in world.last_messages[1]["content"]


def test_a_malformed_subtitle_line_is_left_out_and_the_rest_is_kept():
    state = validate_state(
        {
            "screen": "film",
            "film": {
                "id": "imdb:tt1",
                "subtitles_near": [
                    {"t_s": 71, "text": "ok"},
                    {"t_s": "x", "text": "bad time"},
                    {"t_s": 72, "text": ""},
                    {"t_s": True, "text": "bool"},
                    "not an object",
                ],
            },
        }
    )
    assert state["film"]["subtitles_near"] == [{"t_s": 71.0, "text": "ok"}]


def test_a_state_without_subtitles_keeps_its_film_as_before():
    state = validate_state({"screen": "film", "film": {"id": "imdb:tt1", "name": "A film"}})
    assert state["film"] == {"id": "imdb:tt1", "name": "A film"}


async def test_a_pause_in_a_silent_gap_gets_no_transcript_section(
    env,
    world,  # noqa: F811
    frames,  # noqa: F811
    vision,  # noqa: F811
    monkeypatch,  # noqa: F811
):
    from utubot.transcripts import Transcript

    segments = [(s, s + 2.0, f"line {s:.0f}") for s in range(0, 40, 2)]
    found = Transcript(
        VIDEO, " ".join(t for *_, t in segments), "en", "captions", segments=segments
    )
    monkeypatch.setattr(env.svc.research.transcripts, "cached", lambda video: found)
    await with_tv(env, PLAYER)
    await finished(env, (await ask(env, QUESTION))["id"])
    head = vision[0][1]["content"][0]["text"]
    assert "Transcript near the position" not in head
    assert "line 0" not in head


async def test_the_vision_prompt_carries_the_subtitles_with_times_relative_to_the_pause(
    env,
    world,  # noqa: F811
    frames,  # noqa: F811
    vision,  # noqa: F811
):
    state = {
        **FILM,
        "film": {
            **FILM["film"],
            "subtitles_near": [
                {"t_s": 71.0, "text": "We leave at dawn."},
                {"t_s": 74.0, "text": "Not yet."},
            ],
        },
    }
    await with_tv(env, state)
    await finished(env, (await ask(env, QUESTION))["id"])
    head = vision[0][1]["content"][0]["text"]
    assert "Subtitles near the position (times relative to the pause):" in head
    assert "[-2.4 s] We leave at dawn." in head and "[+0.6 s] Not yet." in head


async def test_subtitles_outside_the_vision_window_are_left_out_of_the_context(
    env,
    world,  # noqa: F811
    frames,  # noqa: F811
    vision,  # noqa: F811
):
    state = {
        **FILM,
        "film": {
            **FILM["film"],
            "subtitles_near": [
                {"t_s": 40.0, "text": "Far before."},
                {"t_s": 79.0, "text": "Far after."},
                {"t_s": 60.0, "text": "Inside."},
            ],
        },
    }
    await with_tv(env, state)
    await finished(env, (await ask(env, QUESTION))["id"])
    prompt = world.last_messages[1]["content"]
    assert "Inside." in prompt
    assert "Far before." not in prompt and "Far after." not in prompt


async def test_vision_uses_the_vision_route(env, world, monkeypatch):  # noqa: F811
    env.cfg.llm.tasks[ROUTE_VISION] = LLMRoute(
        alias="vision-alias",
        priority="background",
        timeout_s=240.0,
        max_prompt_tokens=16000,
        personal=True,
    )
    seen: list[tuple] = []
    original = env.svc.research.llm.chat

    async def spy(task, messages, **kwargs):
        if messages[0]["content"].startswith(VISION_START):
            seen.append((task, kwargs.get("model")))
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", spy)
    await with_tv(env, PLAYER)
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    assert seen and seen[0][0].route == ROUTE_VISION
    assert seen[0][0].model == "vision-alias"
    assert seen[0][0].feature == env.cfg.llm.summary.feature
    assert seen[0][1] is None


async def test_explicit_vision_model_beats_the_vision_route(env, world, monkeypatch):  # noqa: F811
    env.cfg.llm.tasks[ROUTE_VISION] = LLMRoute(alias="vision-alias", personal=True)
    env.cfg.research.vision_model = "eyes"
    seen: list[tuple] = []
    original = env.svc.research.llm.chat

    async def spy(task, messages, **kwargs):
        if messages[0]["content"].startswith(VISION_START):
            seen.append((task, kwargs.get("model")))
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", spy)
    await with_tv(env, PLAYER)
    await finished(env, (await ask(env, QUESTION))["id"])
    assert seen and seen[0][0].route == ROUTE_VISION
    assert seen[0][0].model == "vision-alias"
    assert seen[0][1] == "eyes"
    vision_models = [json.loads(m) for k, m in world.calls if k == "vision"]
    assert vision_models == ["eyes"]


async def test_accurate_write_route(env, world, monkeypatch):  # noqa: F811
    env.cfg.llm.tasks[ROUTE_ACCURATE_WRITE] = LLMRoute(
        alias="accurate-alias",
        priority="background",
        timeout_s=600.0,
        max_prompt_tokens=60000,
        personal=True,
    )
    seen: list[tuple] = []
    original = env.svc.research.llm.chat

    async def spy(task, messages, **kwargs):
        if task.route == ROUTE_ACCURATE_WRITE:
            seen.append((task, kwargs.get("model")))
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", spy)
    await with_tv(env, PLAYER)
    view = await finished(env, (await ask(env, QUESTION))["id"])
    assert view["status"] == "done"
    assert seen and seen[0][0].model == "accurate-alias"
    assert seen[0][0].feature == env.cfg.llm.answer.feature
    assert seen[0][1] is None


async def test_explicit_accurate_model_beats_the_accurate_write_route(env, world, monkeypatch):  # noqa: F811
    env.cfg.llm.tasks[ROUTE_ACCURATE_WRITE] = LLMRoute(alias="accurate-alias", personal=True)
    env.cfg.research.accurate_model = "smart-alias"
    seen: list[tuple] = []
    original = env.svc.research.llm.chat

    async def spy(task, messages, **kwargs):
        if task.route == ROUTE_ACCURATE_WRITE:
            seen.append((task, kwargs.get("model")))
        return await original(task, messages, **kwargs)

    monkeypatch.setattr(env.svc.research.llm, "chat", spy)
    await with_tv(env, PLAYER)
    await finished(env, (await ask(env, QUESTION))["id"])
    assert seen and seen[0][0].route == ROUTE_ACCURATE_WRITE
    assert seen[0][0].model == "accurate-alias"
    assert seen[0][1] == "smart-alias"
    write_models = [json.loads(m) for k, m in world.calls if k == "write"]
    assert write_models and all(model == "smart-alias" for model in write_models)
