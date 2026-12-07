"""The `frames` research tool: exact positions over a range, the count cap, partial grab failures, the spoiler and
duration clamps, one vision call with every picture (or one contact sheet), and the per-frame text returned."""

from __future__ import annotations

import io
import json
import re

import pytest
from PIL import Image

from utubot.research_tools import frame_positions, frame_window, frames, screen_grabber
from utubot.screens import FRAME_FAILED, FrameUnavailable
from utubot.youtube import YoutubeError


def jpeg(colour: tuple[int, int, int] = (10, 20, 30)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (160, 90), colour).save(out, "JPEG")
    return out.getvalue()


class FakeGrabber:
    """Records every position asked; fails the positions given, returns a distinct picture for the others."""

    def __init__(self, failing=(), errors=None):
        self.asked: list[float] = []
        self.failing = set(failing)
        self.errors = errors or {}

    async def __call__(self, at: float) -> bytes:
        self.asked.append(at)
        if at in self.errors:
            raise self.errors[at]
        if at in self.failing:
            raise FrameUnavailable(FRAME_FAILED)
        return jpeg((int(at) % 255, 0, 0))


class FakeVision:
    """Records each call's content and answers with a fixed JSON list (or the given raw reply)."""

    def __init__(self, reply=None):
        self.calls: list[list[dict]] = []
        self.reply = reply

    async def __call__(self, content: list[dict]) -> str:
        self.calls.append(content)
        if self.reply is not None:
            return self.reply
        texts = " ".join(item.get("text", "") for item in content if item["type"] == "text")
        pictures = [item for item in content if item["type"] == "image_url"]
        sheet = re.search(r"Contact sheet of (\d+) pictures", texts)
        count = int(sheet.group(1)) if sheet else len(pictures)
        return json.dumps([{"n": n, "description": f"scene {n}"} for n in range(1, count + 1)])


def images(content: list[dict]) -> int:
    return sum(1 for item in content if item["type"] == "image_url")


async def run(question="what is shown?", start=0.0, end=60.0, count=3, **kw):
    grab = kw.pop("grab", None) or FakeGrabber()
    vision = kw.pop("vision", None) or FakeVision()
    params = {"cap": 6, "multi_image": True, "frame_width": 320}
    params.update(kw)
    result = await frames(question, start, end, count, grab=grab, vision=vision, **params)
    return result, grab, vision


def test_positions_are_spread_over_the_range_in_time_order():
    window = frame_window(10, 40)
    assert frame_positions(window, 4) == [10.0, 20.0, 30.0, 40.0]
    assert frame_positions(window, 1) == [25.0]


def test_positions_without_repeats_when_the_range_is_short():
    assert frame_positions(frame_window(5.0, 5.001), 4) == [5.0, 5.001]


def test_a_range_is_clamped_to_zero_and_to_the_duration():
    window = frame_window(-4, 900, duration_s=600)
    assert (window.start, window.end, window.clamped) == (0.0, 600.0, True)


def test_no_future_clamps_the_range_to_the_pause():
    window = frame_window(10, 120, no_future_at=73.4)
    assert (window.start, window.end) == (10.0, 73.4)


@pytest.mark.parametrize("start,end", [(30, 30), (50, 10), (float("nan"), 10), (0, float("inf"))])
async def test_an_empty_or_bad_range_grabs_nothing(start, end):
    result, grab, vision = await run(start=start, end=end, count=2)
    assert result["error"]
    assert grab.asked == [] and vision.calls == []


async def test_pictures_are_taken_at_exact_positions_and_described_in_one_call():
    result, grab, vision = await run(start=10, end=40, count=4)
    assert grab.asked == [10.0, 20.0, 30.0, 40.0]
    assert len(vision.calls) == 1
    assert images(vision.calls[0]) == 4
    assert [f["time"] for f in result["frames"]] == ["0:10", "0:20", "0:30", "0:40"]
    assert [f["description"] for f in result["frames"]] == [
        "scene 1",
        "scene 2",
        "scene 3",
        "scene 4",
    ]
    assert result["count"] == 4 and result["capped"] is False and result["failed_s"] == []


async def test_the_count_is_capped_by_the_setting():
    result, grab, vision = await run(count=20, cap=6)
    assert len(grab.asked) == 6
    assert images(vision.calls[0]) == 6
    assert result["requested"] == 20 and result["count"] == 6 and result["capped"] is True


async def test_a_count_below_one_is_refused_without_a_grab():
    result, grab, vision = await run(count=0)
    assert result["error"] and grab.asked == [] and vision.calls == []


async def test_a_partial_grab_failure_is_reported_and_the_rest_described():
    grab = FakeGrabber(failing={20.0})
    result, _, vision = await run(start=10, end=40, count=4, grab=grab)
    assert result["failed_s"] == [20.0]
    assert images(vision.calls[0]) == 3
    assert [f["at_s"] for f in result["frames"]] == [10.0, 30.0, 40.0]


async def test_a_youtube_error_on_one_position_is_a_partial_failure():
    grab = FakeGrabber(errors={30.0: YoutubeError("down")})
    result, _, _ = await run(start=10, end=40, count=4, grab=grab)
    assert result["failed_s"] == [30.0]
    assert len(result["frames"]) == 3


async def test_no_picture_at_all_is_an_error_and_the_model_is_not_called():
    grab = FakeGrabber(failing={0.0, 30.0, 60.0})
    result, _, vision = await run(start=0, end=60, count=3, grab=grab)
    assert result["failed_s"] == [0.0, 30.0, 60.0]
    assert result["frames"] == [] and result["error"]
    assert vision.calls == []


async def test_a_spoiler_clamp_never_asks_a_position_after_the_pause():
    result, grab, vision = await run(start=0, end=600, count=4, no_future_at=73.4)
    assert max(grab.asked) <= 73.4
    assert result["clamped"] is True and result["range_s"] == [0.0, 73.4]
    assert images(vision.calls[0]) == 4


async def test_a_duration_clamp_keeps_positions_inside_the_video():
    result, grab, _ = await run(start=0, end=900, count=3, duration_s=600)
    assert grab.asked == [0.0, 300.0, 600.0]
    assert result["clamped"] is True


async def test_one_image_model_gets_one_contact_sheet_of_the_pictures():
    result, grab, vision = await run(count=3, multi_image=False)
    content = vision.calls[0]
    assert images(content) == 1
    assert grab.asked == [0.0, 30.0, 60.0]
    assert [f["description"] for f in result["frames"]] == ["scene 1", "scene 2", "scene 3"]


async def test_a_reply_that_is_not_json_is_returned_as_text_with_no_descriptions():
    result, _, _ = await run(count=2, vision=FakeVision(reply="A football match at night."))
    assert [f["description"] for f in result["frames"]] == [None, None]
    assert result["text"] == "A football match at night."


async def test_a_reply_missing_one_picture_leaves_that_one_empty():
    reply = json.dumps([{"n": 1, "description": "a kitchen"}, {"n": 9, "description": "ignored"}])
    result, _, _ = await run(count=2, vision=FakeVision(reply=reply))
    assert [f["description"] for f in result["frames"]] == ["a kitchen", None]


class FakeFrames:
    """Records each `frame` call: the state's position and the exact flag."""

    def __init__(self):
        self.calls: list[tuple[float, bool, str]] = []

    async def frame(self, state, *, exact=False):
        self.calls.append((state["position_s"], exact, state["screen"]))
        return jpeg()


@pytest.mark.parametrize(
    "state",
    [
        {"screen": "player", "video_id": "abcdefghijk", "position_s": 0},
        {
            "screen": "film",
            "film": {"id": "imdb:tt1", "stream_url": "https://films.example/a.mp4"},
            "position_s": 0,
        },
    ],
)
async def test_the_screen_grabber_takes_exact_positions_for_youtube_and_films(state):
    service = FakeFrames()
    grab = screen_grabber(service, state)
    result, _, _ = await run(start=12.3456, end=40, count=2, grab=grab)
    assert [at for at, exact, _ in service.calls] == [12.346, 40.0]
    assert all(exact for _, exact, _ in service.calls)
    assert {kind for _, _, kind in service.calls} == {state["screen"]}
    assert len(result["frames"]) == 2
