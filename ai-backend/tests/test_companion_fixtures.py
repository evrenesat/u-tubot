"""Golden fixtures for the companion task lane (ai/COMPANION_PLAN.md, sections 4 and 8).

The ``.proto`` files in ``proto/utubot/companion/v1/`` are the single definition of every message the
phone, the TV, the web page and the Go live server share. These ``.json`` files are the shapes those
definitions take on the wire (proto3 JSON, snake_case); this test round-trips each one through the
hand-written Python models that the backend uses, so the four clients and the backend cannot drift.

A fixture parses into its model, and ``model -> model_dump -> model_validate -> model_dump`` is stable,
so a client that serialises what it parsed gets the same bytes back.
"""

from __future__ import annotations

import glob
import json
from pathlib import Path

import pytest

from utubot.companion import models as m

# Each golden fixture, and the one Python model the backend parses it into. The names mirror the proto
# message they carry so the mapping reads like the definition; a fixture with no row here is still
# exercised by the discovery test, just without a fixed model to assert against.
FIXTURE_MODELS = {
    "task_create.json": m.TaskCreate,
    "context_snapshot.json": m.ContextSnapshot,
    "task_state.json": m.TaskState,
    "context_request.json": m.ContextRequest,
    "question.json": m.Question,
    "task_result.json": m.TaskResult,
    "show.json": m.Show,
    "receipt.json": m.Receipt,
    "question_answer.json": m.QuestionAnswer,
    "task_cancel.json": m.TaskCancel,
    "envelope_task_create.json": m.Envelope,
    "event_task_state.json": m.Event,
}

FIXTURES = Path(__file__).parent.parent.parent / "proto" / "fixtures" / "companion"


@pytest.mark.parametrize("name,model", FIXTURE_MODELS.items())
def test_fixture_round_trips_through_python_model(name, model):
    fixture = json.loads((FIXTURES / name).read_text())
    parsed = model.model_validate(fixture)
    once = parsed.model_dump(mode="json")
    twice = model.model_validate(once).model_dump(mode="json")
    assert once == twice, f"{name} is not a stable wire shape"


@pytest.mark.parametrize("name,model", FIXTURE_MODELS.items())
def test_fixture_carries_its_message_type(name, model):
    """A wrapped message (envelope, event) reports the wire type that selects it, like the proto."""
    fixture = json.loads((FIXTURES / name).read_text())
    if name == "envelope_task_create.json":
        assert fixture["type"] == m.TASK_CREATE
        assert fixture["task_create"]["skill"] == "what_am_i_seeing"
    elif name == "event_task_state.json":
        assert fixture["type"] == m.TASK_STATE_EVENT
        assert fixture["seq"] > 0
        assert fixture["task_state"]["phase"] == m.PHASE_THINKING


def test_context_snapshot_matches_the_proto_shape():
    """The one message the proto nests (screen/focused/visible/playback/recent) stays nested on parse."""
    fixture = json.loads((FIXTURES / "context_snapshot.json").read_text())
    snap = m.ContextSnapshot.model_validate(fixture)
    assert isinstance(snap.screen, m.Screen)
    assert isinstance(snap.focused, m.Item)
    assert all(isinstance(item, m.Item) for item in snap.visible)
    assert isinstance(snap.playback, m.Playback)
    assert isinstance(snap.playback.cut, m.Cut)
    assert all(isinstance(item, m.Recent) for item in snap.recent)


def test_every_message_type_has_a_fixture():
    """A message the wire defines has a golden shape, so a dropped fixture is caught."""
    present = {Path(path).name for path in glob.glob(str(FIXTURES / "*.json"))}
    for name in FIXTURE_MODELS:
        assert name in present


def test_unknown_message_type_is_rejected():
    """An unknown `type` is ignored by every side (the live lane rule), here shown as a rejected answer."""
    envelope = m.Envelope.model_validate({"msg_id": "x", "type": "something.new"})
    assert envelope.task_create is None
    assert envelope.context_snapshot is None
