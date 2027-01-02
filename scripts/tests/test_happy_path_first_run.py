"""The happy-path step 1 first-run menu wait: a cleared install offers only the setup menu (Import setup, Not now,
Don't ask again), never Import setup and Pair with code side by side (UTB-4011 fix round 2)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS / "happy_path"))

_run_dir = tempfile.mkdtemp()
os.environ.setdefault("HP_RUN", _run_dir)
os.environ.setdefault("HP_REPO", str(SCRIPTS.parent))
os.environ.setdefault("HP_APK", "test.apk")
os.environ.setdefault("HP_RESULTS", _run_dir)
os.environ.setdefault("HP_FILMS", "0")
os.environ.setdefault("HP_BACKEND", "0")
os.environ["HP_SHOTS"] = os.path.join(os.environ["HP_RUN"], "shots")

import run  # noqa: E402


class TextNode:
    def __init__(self, text):
        self.text = text

    def label(self):
        return self.text


class FirstRunMenuTests(unittest.TestCase):
    def test_the_setup_menu_with_not_now_is_waited_for(self):
        nodes = [TextNode("Import setup"), TextNode("Not now"), TextNode("Don't ask again")]
        self.assertTrue(run.first_run_setup_menu(nodes))

    def test_the_pairing_menu_is_not_the_setup_menu(self):
        nodes = [TextNode("Pair with code"), TextNode("Not now"), TextNode("Don't ask again")]
        self.assertIsNone(run.first_run_setup_menu(nodes))

    def test_the_setup_menu_rejects_a_pair_row(self):
        nodes = [TextNode("Import setup"), TextNode("Not now"), TextNode("Don't ask again"), TextNode("Pair with code")]
        self.assertIsNone(run.first_run_setup_menu(nodes))

    def test_the_setup_menu_requires_dont_ask_again(self):
        nodes = [TextNode("Import setup"), TextNode("Not now")]
        self.assertIsNone(run.first_run_setup_menu(nodes))


if __name__ == "__main__":
    unittest.main()
