import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import deploy_check as dc  # noqa: E402


class FakeReply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def health(commit):
    def opener(url, timeout):
        if commit is None:
            raise OSError("down")
        return FakeReply(json.dumps({"ok": True, "commit": commit}).encode())

    return opener


def health_with_missing(commit, rows):
    def opener(url, timeout):
        return FakeReply(json.dumps({"ok": True, "commit": commit, "optional_missing": rows}).encode())

    return opener


class RepoCase(unittest.TestCase):
    """A real repository: app commit A (released), docs D, backend B, app C."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.shas = {}
        self.env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        for label, path in (("A", "common/A.java"), ("D", "docs/a.md"), ("B", "ai-backend/x.py"), ("C", "common/C.java")):
            file = self.repo / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(label)
            subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True, env=self.env)
            subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "-m", label], check=True, env=self.env)
            self.shas[label] = subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, ref, release, served, now=None, first_seen=None):
        url = "http://health"
        return dc.check(self.repo, self.shas.get(ref, ref), self.shas.get(release, release), url, now or time.time(), first_seen, opener=health(self.shas[served][:7] if served else None))


class ReleaseTests(RepoCase):
    def test_a_commit_inside_the_newest_release_is_ok(self):
        self.assertEqual(dc.release_check(self.repo, self.shas["A"], self.shas["C"], 0)[0], dc.OK)

    def test_docs_after_the_release_make_no_release(self):
        self.assertEqual(dc.release_check(self.repo, self.shas["D"], self.shas["A"], 0)[0], dc.OK)

    def test_an_app_change_after_the_release_waits_and_after_four_hours_is_red(self):
        verdict, _ = dc.release_check(self.repo, self.shas["C"], self.shas["A"], 60)
        self.assertEqual(verdict, dc.WAIT)
        self.assertEqual(dc.release_check(self.repo, self.shas["C"], self.shas["A"], dc.RELEASE_WAIT_MAX_S + 1)[0], dc.RED)

    def test_a_backend_only_change_needs_no_release(self):
        self.assertEqual(dc.release_check(self.repo, self.shas["B"], self.shas["A"], 0)[0], dc.OK)

    def test_an_app_change_between_the_release_and_a_later_docs_commit_still_waits(self):
        self.assertEqual(dc.release_check(self.repo, self.shas["C"], self.shas["D"], 0)[0], dc.WAIT)

    def test_no_release_known_waits(self):
        self.assertEqual(dc.release_check(self.repo, self.shas["C"], "", 0)[0], dc.WAIT)


class WaitsForItsReleaseTests(RepoCase):
    def why(self, ref, release, now=None, first_seen=None):
        return dc.waits_for_its_release(self.repo, self.shas.get(ref, ref), self.shas[release], now or time.time(), first_seen)

    def test_a_later_app_change_waits_for_its_own_release(self):
        self.assertIn("no release contains it yet", self.why("C", "A"))

    def test_the_release_that_contains_the_commit_judges_it(self):
        self.assertEqual(self.why("A", "C"), "")

    def test_a_commit_that_makes_no_release_is_judged_by_the_newest(self):
        self.assertEqual(self.why("D", "A"), "")

    def test_a_release_that_never_came_is_not_waited_for_any_more(self):
        self.assertEqual(self.why("C", "A", now=time.time() + dc.RELEASE_WAIT_MAX_S + 60), "")

    def test_a_commit_the_mirror_does_not_have_yet_waits_a_bounded_time(self):
        now = time.time()
        self.assertTrue(self.why("f" * 40, "A", now, now - 60))
        self.assertEqual(self.why("f" * 40, "A", now, now - dc.UNKNOWN_COMMIT_WAIT_MAX_S - 1), "")


class BackendTests(RepoCase):
    def backend(self, ref, served, age=0):
        return dc.backend_check(self.repo, self.shas[ref], "http://h", age, opener=health(self.shas[served][:7] if served else None))

    def test_a_backend_that_runs_the_commit_or_a_later_one_is_ok(self):
        self.assertEqual(self.backend("B", "B")[0], dc.OK)
        self.assertEqual(self.backend("B", "C")[0], dc.OK)

    def test_a_backend_change_not_served_yet_waits_then_is_red_after_three_hours(self):
        self.assertEqual(self.backend("B", "A")[0], dc.WAIT)
        self.assertEqual(self.backend("B", "A", dc.BACKEND_WAIT_MAX_S + 1)[0], dc.RED)

    def test_a_commit_with_no_backend_file_needs_no_deploy(self):
        self.assertEqual(self.backend("C", "B")[0], dc.OK)
        self.assertEqual(self.backend("D", "A")[0], dc.OK)

    def test_a_silent_backend_waits_and_is_red_only_after_three_hours_of_silence_not_by_the_age_of_the_commit(self):
        self.assertEqual(self.backend("B", None, dc.BACKEND_WAIT_MAX_S + 1)[0], dc.WAIT)
        ago = lambda hours: 1e6 - hours * 3600  # noqa: E731
        silent = lambda since: dc.backend_check(self.repo, self.shas["B"], "http://h", 0, opener=health(None), unknown_since=since, now=1e6)[0]  # noqa: E731
        self.assertEqual(silent(ago(2)), dc.WAIT)
        self.assertEqual(silent(ago(4)), dc.RED)

    def test_a_commit_the_mirror_does_not_know_is_refreshed_once_and_looked_at_again(self):
        """The flow-378 sequence: the backend runs the newest main, which the mirror has not fetched yet; the asked commit is five hours old."""
        unknown = "9" * 7
        calls = []

        def refresh():
            calls.append(1)

        old = dc.BACKEND_WAIT_MAX_S + 7200
        verdict, why = dc.backend_check(self.repo, self.shas["B"], "http://h", old, opener=health(unknown), refresh=refresh)
        self.assertEqual((verdict, len(calls)), (dc.WAIT, 1))
        self.assertIn("does not know yet", why)
        # the refresh brings the commit in: the next look finds it and judges by it
        served = self.shas["C"][:7]

        def opener(url, timeout):
            return FakeReply(json.dumps({"commit": served}).encode())

        self.assertEqual(dc.backend_check(self.repo, self.shas["B"], "http://h", old, opener=opener, refresh=refresh)[0], dc.OK)
        self.assertEqual(len(calls), 1, "a known commit needs no refresh")

    def test_a_refresh_that_makes_the_commit_known_is_used_in_the_same_look(self):
        repo = self.repo
        later = {}

        def refresh():
            later["done"] = True

        short = self.shas["C"][:7]
        real_resolve = dc.resolve
        seen = []

        def resolve_after_refresh(r, ref, run=subprocess.run):
            seen.append(ref)
            return "" if ref == short and "done" not in later else real_resolve(r, ref, run)

        dc.resolve = resolve_after_refresh
        try:
            verdict, _ = dc.backend_check(repo, self.shas["B"], "http://h", 0, opener=health(short), refresh=refresh)
        finally:
            dc.resolve = real_resolve
        self.assertEqual(verdict, dc.OK)

    def test_an_unknown_commit_for_three_hours_since_it_was_first_seen_is_red(self):
        verdict, why = dc.backend_check(self.repo, self.shas["B"], "http://h", 0, opener=health("9" * 7), unknown_since=1e6 - dc.BACKEND_WAIT_MAX_S - 5, now=1e6)
        self.assertEqual(verdict, dc.RED)
        self.assertEqual(dc.backend_check(self.repo, self.shas["B"], "http://h", 0, opener=health("9" * 7), unknown_since=1e6 - 600, now=1e6)[0], dc.WAIT)


class OptionalPartTests(RepoCase):
    """UTB-1567: a server missing an optional part its config uses is not a healthy deploy."""

    def backend_with(self, ref, served, rows, age=0):
        return dc.backend_check(
            self.repo,
            self.shas[ref],
            "http://h",
            age,
            opener=health_with_missing(self.shas[served][:7], rows),
        )

    def test_a_missing_part_in_use_is_red_naming_it(self):
        verdict, why = self.backend_with(
            "B",
            "B",
            [{"part": "research", "used": True, "effect": "no web page is read for research mode"}],
        )
        self.assertEqual(verdict, dc.RED)
        self.assertIn("research", why)

    def test_a_missing_part_not_in_use_stays_ok(self):
        verdict, _ = self.backend_with(
            "B", "B", [{"part": "asr", "used": False, "effect": "no local transcript"}]
        )
        self.assertEqual(verdict, dc.OK)

    def test_a_health_answer_without_the_field_stays_ok(self):
        verdict, _ = dc.backend_check(
            self.repo, self.shas["B"], "http://h", 0, opener=health(self.shas["B"][:7])
        )
        self.assertEqual(verdict, dc.OK)

    def test_a_used_missing_part_is_red_even_while_the_commit_waits(self):
        verdict, why = self.backend_with(
            "B", "A", [{"part": "watched", "used": True, "effect": "watched cuts cannot run"}]
        )
        self.assertEqual(verdict, dc.RED)
        self.assertIn("watched", why)


class CheckTests(RepoCase):
    def test_both_must_be_ok(self):
        self.assertEqual(self.check("C", "C", "C")[0], dc.OK)
        self.assertEqual(self.check("C", "A", "C")[0], dc.WAIT)

    def test_the_first_problem_is_reported(self):
        verdict, why = self.check("B", "A", "A")
        self.assertEqual(verdict, dc.WAIT)
        self.assertIn("backend", why)

    def test_an_unknown_commit_waits_then_is_red(self):
        unknown = "f" * 40
        self.assertEqual(dc.check(self.repo, unknown, "", "http://h", 1000.0, 990.0, opener=health("x"))[0], dc.WAIT)
        self.assertEqual(dc.check(self.repo, unknown, "", "http://h", 1e6, 1.0, opener=health("x"))[0], dc.RED)
        self.assertEqual(dc.check(self.repo, unknown, "", "http://h", 1000.0, None, opener=health("x"))[0], dc.WAIT)


if __name__ == "__main__":
    unittest.main()
