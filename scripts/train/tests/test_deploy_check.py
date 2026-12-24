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


def raw_health(body):
    """An opener that answers with `body` verbatim; None raises, as a refused connection does."""
    def opener(url, timeout):
        if body is None:
            raise OSError("down")
        return FakeReply(json.dumps(body).encode())

    return opener


class ReadHealthTests(unittest.TestCase):
    def test_a_commit_is_read_and_a_silent_backend_is_none(self):
        self.assertEqual(dc.read_health("http://h", opener=health("abc1234")), "abc1234")
        self.assertIsNone(dc.read_health("http://h", opener=health(None)))

    def test_an_answer_with_no_commit_is_not_a_silent_backend(self):
        self.assertEqual(dc.read_health("http://h", opener=raw_health({"ok": True})), "")
        self.assertEqual(dc.read_health("http://h", opener=raw_health({"commit": None})), "")

    def test_a_body_that_is_not_an_object_is_no_commit_and_not_a_crash(self):
        self.assertEqual(dc.read_health("http://h", opener=raw_health([1, 2])), "")
        self.assertEqual(dc.read_health("http://h", opener=raw_health("plain")), "")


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

    def test_a_silent_backend_waits_then_is_red(self):
        self.assertEqual(self.backend("B", None)[0], dc.WAIT)
        self.assertEqual(self.backend("B", None, dc.BACKEND_WAIT_MAX_S + 1)[0], dc.RED)

    def test_the_reason_names_what_the_health_endpoint_did(self):
        over = dc.BACKEND_WAIT_MAX_S + 1
        silent = dc.backend_check(self.repo, self.shas["B"], "http://h", over, opener=health(None))
        self.assertEqual(silent[0], dc.RED)
        self.assertIn("is not answering", silent[1])
        empty = dc.backend_check(self.repo, self.shas["B"], "http://h", over, opener=raw_health({"ok": True}))
        self.assertEqual(empty[0], dc.RED)
        self.assertIn("answers with no commit", empty[1])
        unknown = dc.backend_check(self.repo, self.shas["B"], "http://h", over, opener=raw_health({"commit": "f" * 7}))
        self.assertEqual(unknown[0], dc.RED)
        self.assertIn("reports fffffff, which this mirror does not know", unknown[1])


class WaitBudgetTests(RepoCase):
    """The budget runs from when the train first saw the ref, not from the age of the commit: an install step that
    starts hours after the merge still gets the wait, instead of being red on its first call."""

    LATE = time.time() + dc.BACKEND_WAIT_MAX_S + 3600  # a commit that is already older than every budget

    def test_a_late_backend_wait_waits_instead_of_going_red_at_once(self):
        verdict, why = self.check("B", "A", "A", now=self.LATE, first_seen=self.LATE - 60)
        self.assertEqual(verdict, dc.WAIT)
        self.assertIn("backend", why)

    def test_the_same_call_is_red_once_the_ref_has_been_seen_for_three_hours(self):
        verdict, _ = self.check("B", "A", "A", now=self.LATE, first_seen=self.LATE - dc.BACKEND_WAIT_MAX_S - 60)
        self.assertEqual(verdict, dc.RED)

    def test_the_app_track_uses_the_same_wait(self):
        self.assertEqual(self.check("C", "A", "C", now=self.LATE, first_seen=self.LATE - 60)[0], dc.WAIT)
        self.assertEqual(self.check("C", "A", "C", now=self.LATE, first_seen=self.LATE - dc.RELEASE_WAIT_MAX_S - 60)[0], dc.RED)

    def test_without_a_first_seen_the_age_of_the_commit_is_the_wait(self):
        self.assertEqual(self.check("B", "A", "A", now=self.LATE)[0], dc.RED)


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
