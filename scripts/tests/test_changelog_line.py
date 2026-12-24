import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

import utubot_changelog_line  # noqa: E402


def run(args: list[str] | None = None, stdin: str = "") -> tuple[int, str, str]:
    """The checker's exit code, stdout and stderr for one run."""
    out, err = io.StringIO(), io.StringIO()
    old_stdin = sys.stdin
    sys.stdin = io.StringIO(stdin)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = utubot_changelog_line.main(args)
    finally:
        sys.stdin = old_stdin
    return code, out.getvalue(), err.getvalue()


def run_body(body: str) -> tuple[int, str, str]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "body.md"
        path.write_text(body, encoding="utf-8")
        return run(["--body-file", str(path)])


class ChangelogLineTests(unittest.TestCase):
    def test_ok_for_one_plain_line(self):
        code, out, _ = run_body(
            "Some words.\n\nChangelog: Fixed: The TV no longer loses the film position after a pause.\n"
        )
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "changelog: ok")

    def test_none_is_ok(self):
        code, out, _ = run_body("Changelog: none\n")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "changelog: none")
        code, out, _ = run([], stdin="- Changelog: NONE\n")
        self.assertEqual((code, out.strip()), (0, "changelog: none"))

    def test_missing_line_fails(self):
        code, out, _ = run_body("A body with no changelog line.\n")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("changelog: fail: "))
        self.assertIn("no 'Changelog:' line", out)
        code, out, _ = run_body("")
        self.assertEqual((code, "no 'Changelog:' line" in out), (1, True))

    def test_two_lines_fail(self):
        code, out, _ = run_body("Changelog: New: one thing\nChangelog: none\n")
        self.assertEqual(code, 1)
        self.assertIn("2 'Changelog:' lines", out)

    def test_unknown_group_fails(self):
        code, out, _ = run_body("Changelog: Improved: the settings open faster\n")
        self.assertEqual(code, 1)
        self.assertIn("no 'New:', 'Fixed:' or 'Changed:' group", out)
        code, out, _ = run_body("Changelog: the settings open faster\n")
        self.assertEqual((code, "group" in out), (1, True))

    def test_empty_text_fails(self):
        code, out, _ = run_body("Changelog: Fixed:\n")
        self.assertEqual(code, 1)
        self.assertIn("empty", out)

    def test_a_line_over_the_cap_fails_and_names_the_length(self):
        cap = utubot_changelog_line.CHANGELOG_LINE_MAX
        code, out, _ = run_body(f"Changelog: Changed: {'x' * cap}\n")
        self.assertEqual((code, out.strip()), (0, "changelog: ok"))  # exactly the cap is allowed
        code, out, _ = run_body(f"Changelog: Changed: {'x' * (cap + 1)}\n")
        self.assertEqual(code, 1)
        self.assertIn(str(cap + 1), out)
        self.assertIn(str(cap), out)

    def test_an_internal_word_fails_and_names_it(self):
        code, out, _ = run_body("Changelog: Changed: refactor the cuts service\n")
        self.assertEqual(code, 1)
        self.assertIn("refactor", out)
        code, out, _ = run_body("Changelog: New: the contract of the sync\n")
        self.assertEqual((code, "contract" in out), (1, True))

    def test_an_unreadable_body_file_exits_2(self):
        missing = Path(tempfile.gettempdir()) / "utubot-no-such-body-file.md"
        code, out, err = run(["--body-file", str(missing)])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("cannot read", err)


if __name__ == "__main__":
    unittest.main()
