"""End-to-end acceptance of step 1 (ai/COMPANION_PLAN.md, section 8): the whole lane over HTTP.

A unit test drives the store and the runner in one process. This test drives the real backend (the
shared `env` fixture) with its single in-process runner loop running, and two devices talking to it over
the routes: a scripted "phone" that posts a ``task.create(what_am_i_seeing)`` and a scripted "TV" that
reads the ``context.request`` that task earns, answers it with a screen snapshot, and watches the task
run to completion. It pins the pieces the plan asks for fitting together on the wire: the bus (messages
and events), the state machine moving through need_context, gather, answer and report, the model prompt
carrying the search text and the focused title, both devices receiving ``task.result``, a receipt, one
Inbox row, and a task that ends `done`.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

import httpx

from tests.conftest import TOKEN
from utubot.companion.models import (
    CONTEXT_SNAPSHOT,
    RECEIPT,
    TASK_CREATE,
    TASK_RESULT_EVENT,
    ContextSnapshot,
    Item,
    Playback,
    Receipt,
    Search,
    TaskCreate,
)

SKILL = "what_am_i_seeing"
SEARCH_TEXT = "neat organe"
FOCUSED_TITLE = "The Longest Recommendation of My Life"
CHANNEL = "The Big Channel"
HINT = "which of these is the one about the organe?"
TIMEOUT = 20.0


def _client(env) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {TOKEN}"},
    )


def _snapshot_env(task_id: str, *, at_ms: float) -> dict:
    """The screen snapshot as the JSON the bus accepts."""
    return {
        "type": CONTEXT_SNAPSHOT,
        "task_id": task_id,
        "context_snapshot": ContextSnapshot(
            device_id="tv1",
            taken_at_ms=at_ms,
            app_version="9.9",
            screen={"kind": "player", "section": "watch"},
            playback=Playback(
                source="yt",
                id="vid_neat",
                title=FOCUSED_TITLE,
                channel=CHANNEL,
                duration_s=1043,
                position_s=312,
                playing=True,
            ),
            focused=Item(
                id="item_neat", title=FOCUSED_TITLE, channel_or_year=CHANNEL, kind="video", index=3
            ),
            search=Search(text=SEARCH_TEXT, mode="library", result_count=4),
            recent_searches=["brass band", SEARCH_TEXT],
        ).model_dump(),
    }


async def _wait_until(predicate: Callable[[], bool], timeout: float = TIMEOUT) -> None:
    deadline = time.monotonic() + timeout
    while True:
        if predicate():
            return
        if time.monotonic() > deadline:
            raise AssertionError("condition not met within timeout")
        await asyncio.sleep(0.05)


async def _poll_events(client: httpx.AsyncClient, after: int, roles: str, event_type: str):
    """Poll the events feed once and return (first matching event, next cursor) or (None, next cursor)."""
    r = await client.get(
        "/v1/companion/events", params={"after": after, "roles": roles, "wait_ms": 300}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    for event in body["events"]:
        if event["type"] == event_type:
            return event, body["next"]
    return None, body["next"]


async def _wait_event(
    client: httpx.AsyncClient, roles: str, event_type: str, timeout: float = TIMEOUT
):
    """Poll until `event_type` appears on the `roles` feed, tracking the cursor; return (event, cursor)."""
    deadline = time.monotonic() + timeout
    after = 0
    while time.monotonic() < deadline:
        event, after = await _poll_events(client, after, roles, event_type)
        if event is not None:
            return event, after
        await asyncio.sleep(0.05)
    return None, None


async def _post(client: httpx.AsyncClient, msg_id: str, body: dict) -> dict:
    r = await client.post(
        "/v1/companion/messages", json={"messages": [dict(msg_id=msg_id, **body)]}
    )
    assert r.status_code == 200, r.text
    return r.json()["results"][0]


async def test_the_whole_lane_from_task_create_to_done(env):
    # Companion is off by default; turn it on and make the runner loop bite quickly.
    env.cfg.companion.enabled = True
    env.cfg.companion.poll_interval_s = 0.02
    store = env.svc.companion.store
    phone = _client(env)
    tv = _client(env)
    try:
        # 1. The phone asks what it is seeing. The task is accepted and waits for the screen.
        result = await _post(
            phone,
            "phone-create",
            {"type": TASK_CREATE, "task_create": TaskCreate(skill=SKILL, input=HINT).model_dump()},
        )
        assert result["status"] == "accepted"
        task_id = result["task_id"]

        # 2. The TV reads the context.request the task earned; the controller (phone) does not.
        req_event, req_cursor = await _wait_event(tv, "screen", "context.request")
        assert req_event is not None and req_event["task_id"] == task_id
        phone_no_request, _ = await _poll_events(phone, 0, "controller", "context.request")
        assert phone_no_request is None

        # 3. The TV answers the request with a screen snapshot; the task moves to gather.
        snap = await _post(tv, "tv-snapshot", _snapshot_env(task_id, at_ms=1.0))
        assert snap["status"] == "accepted"

        # 4. The model prompt the runner built carries the search text and the focused title.
        def saw_prompt() -> bool:
            for call in env.llm.calls:
                for message in call["messages"]:
                    if message.get("role") != "user":
                        continue
                    content = message["content"]
                    if isinstance(content, list):
                        user_text = "".join(
                            str(p.get("text", "")) for p in content if isinstance(p, dict)
                        )
                    else:
                        user_text = str(content)
                    if SEARCH_TEXT in user_text and FOCUSED_TITLE in user_text:
                        return True
            return False

        await _wait_until(saw_prompt)

        # 5. Both devices receive task.result; the TV also receives the show that followed it.
        phone_result, _ = await _wait_event(phone, "controller", TASK_RESULT_EVENT)
        tv_result, _ = await _wait_event(tv, "screen", TASK_RESULT_EVENT)
        assert phone_result is not None and tv_result is not None
        assert phone_result["task_id"] == task_id and tv_result["task_id"] == task_id
        show_event, _ = await _poll_events(tv, req_cursor, "screen", "show")
        assert show_event is not None and show_event["task_id"] == task_id

        # The result is titled from what was in focus, and its body is the model's answer.
        result = phone_result["body"]
        assert result["title"] == FOCUSED_TITLE
        assert result["markdown"]

        # 6. The TV confirms the card left the screen; a second receipt is a harmless duplicate.
        first = await _post(
            tv,
            "tv-receipt",
            {"type": RECEIPT, "task_id": task_id, "receipt": Receipt(state="shown").model_dump()},
        )
        second = await _post(
            tv,
            "tv-receipt",
            {"type": RECEIPT, "task_id": task_id, "receipt": Receipt(state="shown").model_dump()},
        )
        assert first["status"] == "accepted"
        assert second["status"] == "accepted"

        # 7. The task is done and the answer is one Inbox row for this user.
        await _wait_until(lambda: store.get_task("owner", task_id)["status"] == "done")
        task = store.get_task("owner", task_id)
        assert task["status"] == "done"
        assert task["result"]

        inbox_rows = env.svc.db.all(
            "SELECT 1 FROM inbox WHERE user='owner' AND kind='answer' AND result_id=? AND dismissed=0",
            [task_id],
        )
        assert len(inbox_rows) == 1
        assert (
            env.svc.db.one("SELECT title FROM inbox WHERE user='owner' AND result_id=?", [task_id])[
                "title"
            ]
            == FOCUSED_TITLE
        )
    finally:
        await phone.aclose()
        await tv.aclose()
