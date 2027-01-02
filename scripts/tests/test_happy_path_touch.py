"""The tablet touch drive reads the real display density and taps the on-screen keyboard (UTB-3353)."""
import os
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS / "happy_path"))
os.environ.setdefault("HP_RUN", "/tmp/hp-test")
os.environ.setdefault("HP_REPO", str(SCRIPTS.parent))
os.environ.setdefault("HP_APK", "test.apk")
os.environ.setdefault("HP_RESULTS", "/tmp/hp-test-results")
os.environ.setdefault("HP_FILMS", "18851")
os.environ.setdefault("HP_BACKEND", "18852")
os.environ.setdefault("HP_TOUCH", "1")

import droid  # noqa: E402
import run  # noqa: E402

IME = "com.google.android.inputmethod.latin"


def node(text="", desc="", rid="", cls="", pkg="dev.utubot.tv", bounds="[0,0][20,20]"):
    el = ET.Element("node", {"text": text, "content-desc": desc, "resource-id": rid, "class": cls,
                             "package": pkg, "bounds": bounds})
    return droid.Node(el)


class ScreenDensityTests(unittest.TestCase):
    def setUp(self):
        self._shell = droid.shell

    def tearDown(self):
        droid.shell = self._shell

    def test_the_override_density_is_the_profile_the_app_sees(self):
        droid.shell = lambda cmd, **kw: "Physical density: 329\nOverride density: 240\n"
        self.assertEqual(droid.screen_density(), 240)

    def test_without_an_override_the_physical_density_is_read(self):
        droid.shell = lambda cmd, **kw: "Physical density: 329\n"
        self.assertEqual(droid.screen_density(), 329)

    def test_an_unreadable_density_fails_the_step(self):
        droid.shell = lambda cmd, **kw: ""
        with self.assertRaises(droid.StepFailed):
            droid.screen_density()


class KeyboardTests(unittest.TestCase):
    def setUp(self):
        self._ime = run.IME_PKG
        run.IME_PKG = IME

    def tearDown(self):
        run.IME_PKG = self._ime

    def test_only_the_ime_nodes_are_keyboard_keys(self):
        nodes = [node("l", pkg=IME), node("l", rid="dev.utubot.tv:id/modern_search_field"), node("", pkg="com.android.systemui")]
        self.assertEqual([n.pkg for n in run.keyboard_nodes(nodes)], [IME])

    def test_a_letter_key_is_found_case_insensitively(self):
        nodes = [node("L", pkg=IME), node("o", pkg=IME)]
        self.assertIs(run.keyboard_key(nodes, "l"), nodes[0])

    def test_the_search_action_key_is_found_by_its_label(self):
        nodes = [node("l", pkg=IME), node("Search", desc="Search", pkg=IME)]
        self.assertIs(run.keyboard_search_action(nodes), nodes[1])

    def test_the_search_action_falls_back_to_the_bottom_right_key(self):
        nodes = [node("l", pkg=IME, bounds="[0,0][20,20]"), node("x", pkg=IME, bounds="[100,0][120,20]")]
        self.assertIs(run.keyboard_search_action(nodes), nodes[1])


class PlayerButtonTouchTests(unittest.TestCase):
    def setUp(self):
        self._screen_size = run.screen_size
        self._tap = run.tap
        self._top = run.droid.top_activity
        self._density = run.droid.screen_density
        self.taps = []
        run.screen_size = lambda: (1920, 1200)
        run.tap = lambda x, y, pause=0: self.taps.append((x, y))
        run.droid.top_activity = lambda: "ModernPlaybackActivity"
        run.droid.screen_density = lambda: 240

    def tearDown(self):
        run.screen_size = self._screen_size
        run.tap = self._tap
        run.droid.top_activity = self._top
        run.droid.screen_density = self._density

    def test_subtitles_is_tapped_from_the_240_dpi_layout_not_the_old_density_two_constant(self):
        run.touch_player_button("Subtitles", "the Subtitles button")
        self.assertEqual(self.taps[0], (960, 600))
        x, y = self.taps[1]
        self.assertEqual(y, 592)
        self.assertEqual(x, 1465)
        self.assertNotEqual(y, 789)
        self.assertNotEqual(x, 1920 - 606)

    def test_the_density_two_physical_value_does_not_drive_the_tap(self):
        run.droid.screen_density = lambda: 320
        run.touch_player_button("Subtitles", "the Subtitles button")
        self.assertEqual(self.taps[1], (1920 - 606, 789))


if __name__ == "__main__":
    unittest.main()
