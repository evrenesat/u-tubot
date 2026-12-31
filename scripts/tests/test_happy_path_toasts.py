"""The message reader of the happy path: it ends only after the last message left the screen (UTB-3768)."""
import io
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "happy_path"))
import droid  # noqa: E402

EVENT = "12-31 16:32:39.040 EventType: TYPE_NOTIFICATION_STATE_CHANGED; PackageName: dev.utubot.tv; Text: [%s]; ContentDescription: null\n"


@pytest.fixture
def device(monkeypatch):
    calls = []

    class Events:
        def __init__(self, *_args, **_kwargs):
            self.stdout = io.StringIO(EVENT % "The subtitles come 2.4 s too early" + "noise\n" + EVENT % "Subtitles synced.")

        def kill(self):
            calls.append(("stopped", time.time()))

    monkeypatch.setattr(droid.subprocess, "Popen", Events)
    monkeypatch.setattr(droid, "shell", lambda cmd, **_kw: calls.append((cmd.split()[0], time.time())) or "")
    monkeypatch.setattr(droid, "TOAST_LISTEN_S", 0)
    monkeypatch.setattr(droid, "TOAST_QUIET_S", 0.3)
    return calls


def test_the_reader_ends_only_after_the_message_is_gone(device):
    start = time.time()
    seen = []
    droid.toast_after(lambda: None, "too EARLY", timeout=2, while_shown=lambda: seen.append(list(device)))
    assert seen == [[]]  # still listening while the message is on the screen
    assert [name for name, _ in device] == ["stopped", "pkill"]
    assert device[0][1] - start >= 0.29


def test_a_message_that_never_comes_names_the_ones_that_did(device):
    with pytest.raises(droid.StepFailed, match="Subtitles synced"):
        droid.toast_after(lambda: None, "sync undone", timeout=0.2)
    assert [name for name, _ in device] == ["stopped", "pkill"]


def test_a_reader_without_messages_ends_at_once(device, monkeypatch):
    monkeypatch.setattr(droid, "TOAST_QUIET_S", 60)
    monkeypatch.setattr(droid.ToastListener, "read", lambda self: None)
    start = time.time()
    droid.ToastListener().stop()
    assert time.time() - start < 1
