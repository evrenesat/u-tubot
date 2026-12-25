"""The happy-path player step's wait (UTB-1936): the media session's playing state is waited for, not sampled once.

The first play of a release whose subtitle is not on the TV re-opens its source once for the subtitle it fetches while it
plays (UTB-1654), so the player passes through a brief playing state, buffers again, and reaches a steady one seconds in.
A single sample at a fixed moment caught that re-open's buffering and failed the step; these pin the wait instead.
"""
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS / "happy_path"))

import droid  # noqa: E402

BUFFERING = "PlaybackState {state=BUFFERING(6), position=907, buffered position=907, speed=0.0, actions=2360191)"
BRIEF_PLAYING = "PlaybackState {state=PLAYING(3), position=624, buffered position=907, speed=1.0, actions=2360191)"
STEADY_PLAYING = "PlaybackState {state=PLAYING(3), position=4372, buffered position=9000, speed=1.0, actions=2360191)"


class FakeTime:
    """A clock the test moves: only what droid.wait_playing calls."""

    def __init__(self):
        self.now = 1000.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class WaitPlayingTests(unittest.TestCase):
    def setUp(self):
        self._time = droid.time
        self._shell = droid.shell
        self.clock = FakeTime()
        self.lines = []
        droid.time = self.clock
        droid.shell = lambda cmd, **kw: self.lines.pop(0) if self.lines else BUFFERING

    def tearDown(self):
        droid.time = self._time
        droid.shell = self._shell

    def test_waits_through_buffering_until_the_session_plays(self):
        self.lines = [BUFFERING, BUFFERING, STEADY_PLAYING, STEADY_PLAYING]
        state = droid.wait_playing("film", timeout=20)
        self.assertIn("PLAYING", state)
        self.assertIn("4372", state)

    def test_a_brief_playing_before_the_subtitle_reopen_is_not_taken(self):
        self.lines = [BRIEF_PLAYING, BUFFERING, BUFFERING, STEADY_PLAYING, STEADY_PLAYING]
        state = droid.wait_playing("film", timeout=20)
        # the steady state, not the brief one the re-open drops: the wait went past position 624
        self.assertIn("4372", state)
        self.assertNotIn("624", state)

    def test_a_player_that_never_plays_fails_the_step(self):
        self.lines = []  # every read answers BUFFERING
        with self.assertRaises(droid.StepFailed):
            droid.wait_playing("film", timeout=5)


if __name__ == "__main__":
    unittest.main()