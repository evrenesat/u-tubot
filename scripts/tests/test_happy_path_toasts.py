"""The message reader of the happy path: it ends only after the last message left the screen (UTB-3768)."""
import io
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "happy_path"))
import droid  # noqa: E402

EVENT = "12-31 16:32:39.040 EventType: TYPE_NOTIFICATION_STATE_CHANGED; PackageName: dev.utubot.tv; Text: [%s]; ContentDescription: null\n"
QUIET_S = 0.3


class ToastReaderTest(unittest.TestCase):
    def setUp(self):
        self.calls = calls = []

        class Events:
            def __init__(self, *_args, **_kwargs):
                self.stdout = io.StringIO(EVENT % "The subtitles come 2.4 s too early" + "noise\n" + EVENT % "Subtitles synced.")

            def kill(self):
                calls.append("stopped")

        for target, name, value in ((droid.subprocess, "Popen", Events), (droid, "TOAST_LISTEN_S", 0), (droid, "TOAST_QUIET_S", QUIET_S),
                                    (droid, "shell", lambda cmd, **_kw: calls.append(cmd.split()[0]) or "")):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_reader_ends_only_after_the_message_is_gone(self):
        start, seen = time.time(), []
        droid.toast_after(lambda: None, "too EARLY", timeout=2, while_shown=lambda: seen.append(list(self.calls)))
        self.assertEqual(seen, [[]])  # still listening while the message is on the screen
        self.assertEqual(self.calls, ["stopped", "pkill"])
        self.assertGreaterEqual(time.time() - start, QUIET_S)

    def test_a_message_that_never_comes_names_the_ones_that_did(self):
        with self.assertRaisesRegex(droid.StepFailed, "Subtitles synced"):
            droid.toast_after(lambda: None, "sync undone", timeout=0.2)
        self.assertEqual(self.calls, ["stopped", "pkill"])

    def test_a_reader_without_messages_ends_at_once(self):
        start = time.time()
        with mock.patch.object(droid, "TOAST_QUIET_S", 60), mock.patch.object(droid.ToastListener, "read", lambda _self: None):
            droid.ToastListener().stop()
        self.assertLess(time.time() - start, 1)


if __name__ == "__main__":
    unittest.main()
