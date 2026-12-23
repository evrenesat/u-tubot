import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

import check  # noqa: E402
import check_plan  # noqa: E402


def step(name, group="g", argv=("tool",), cwd=".", heavy=False, gate=False, why=""):
    return check_plan.Step(name, group, cwd, tuple(argv), heavy=heavy, gate=gate, why_not_run=why)


def fake_run(codes):
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        code = codes[len(calls) - 1]
        return SimpleNamespace(returncode=code, stdout="line\n" * 60 + "last\n")

    run.calls = calls
    return run


def found(_name):
    return "/bin/tool"


class RunStepsTests(unittest.TestCase):
    def run_steps(self, steps, run, which=found, heavy=False):
        lines = []
        results = check.run_steps(".", steps, heavy, run=run, which=which, out=lines.append)
        return results, lines

    def test_pass_and_fail_and_the_group_keeps_going_after_a_failure(self):
        run = fake_run([0, 1, 0])
        results, _ = self.run_steps([step("a"), step("b"), step("c")], run)
        self.assertEqual([r["status"] for r in results], ["pass", "fail", "pass"])
        self.assertEqual(len(run.calls), 3)

    def test_a_failed_gate_stops_the_rest_of_its_group_only(self):
        calls = []

        def run(argv, **kwargs):
            calls.append(argv[0])
            return SimpleNamespace(returncode=1 if argv[0] == "install" else 0, stdout="")

        steps = [
            step("install", group="x", argv=("install",), gate=True),
            step("tests", group="x", argv=("tests",)),
            step("other", group="y", argv=("other",)),
        ]
        results, _ = self.run_steps(steps, run)
        self.assertEqual(sorted(calls), ["install", "other"])
        self.assertEqual([r["status"] for r in results], ["fail", "not-run", "pass"])
        self.assertEqual(check.verdict(results), "fail")

    def test_a_heavy_step_is_skipped_without_heavy_and_not_run(self):
        run = fake_run([])
        results, _ = self.run_steps([step("app", heavy=True, why="needs the SDK")], run)
        self.assertEqual(results[0]["status"], "skipped-heavy")
        self.assertEqual(run.calls, [])
        self.assertEqual(check.verdict(results), "pass")

    def test_a_missing_tool_fails(self):
        run = fake_run([])
        results, _ = self.run_steps([step("a")], run, which=lambda _n: None)
        self.assertEqual(results[0]["status"], "missing-tool")
        self.assertEqual(run.calls, [])
        self.assertEqual(check.verdict(results), "fail")

    def test_a_wrapper_script_that_does_not_exist_is_a_missing_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = fake_run([])
            lines = []
            results = check.run_steps(tmp, [step("a", argv=("./gradlew",), heavy=True)], True, run=run, which=found, out=lines.append)
        self.assertEqual(results[0]["status"], "missing-tool")

    def test_a_timeout_is_reported(self):
        def run(argv, **kwargs):
            raise subprocess.TimeoutExpired(argv, 1, output=b"slow\n")

        results, _ = self.run_steps([step("a")], run)
        self.assertEqual(results[0]["status"], "timeout")
        self.assertIn("slow", results[0]["tail"])

    def test_the_tail_is_cut_to_forty_lines_and_only_for_a_failure(self):
        results, _ = self.run_steps([step("a"), step("b")], fake_run([1, 0]))
        self.assertEqual(len(results[0]["tail"].splitlines()), check.OUTPUT_TAIL_LINES)
        self.assertEqual(results[1]["tail"], "")

    def test_tests_that_passed_on_a_rerun_are_named_in_the_note(self):
        def run(argv, **kwargs):
            return SimpleNamespace(returncode=0, stdout="RERUN tests/test_a.py::test_x\nRERUN tests/test_a.py::test_x\n3 passed\n")

        results, _ = self.run_steps([step("a")], run)
        self.assertEqual(results[0]["status"], "pass")
        self.assertIn("1 flaky tests", results[0]["note"])
        self.assertIn("tests/test_a.py::test_x", results[0]["note"])

    def test_verdict(self):
        def v(*statuses):
            return check.verdict([{"status": s} for s in statuses])

        self.assertEqual(v("pass", "skipped-heavy"), "pass")
        for bad in ("fail", "timeout", "missing-tool"):
            self.assertEqual(v("pass", bad), "fail")
        self.assertEqual(v(), "pass")

    def test_groups_run_side_by_side(self):
        import threading

        both = threading.Barrier(2, timeout=5)

        def run(argv, **kwargs):
            both.wait()
            return SimpleNamespace(returncode=0, stdout="")

        results, _ = self.run_steps([step("a", group="x"), step("b", group="y")], run)
        self.assertEqual([r["status"] for r in results], ["pass", "pass"])


class ChangedFilesTests(unittest.TestCase):
    def git(self, root, *args):
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        subprocess.run(["git", "-C", root, *args], check=True, capture_output=True, env=env)

    def test_committed_uncommitted_and_new_files_are_all_found(self):
        with tempfile.TemporaryDirectory() as root:
            self.git(root, "init", "-q", "-b", "base")
            Path(root, "tracked.txt").write_text("1")
            self.git(root, "add", ".")
            self.git(root, "commit", "-q", "-m", "one")
            self.git(root, "checkout", "-q", "-b", "work")
            Path(root, "scripts").mkdir()
            Path(root, "scripts", "x.py").write_text("1")
            self.git(root, "add", ".")
            self.git(root, "commit", "-q", "-m", "two")
            Path(root, "tracked.txt").write_text("2")
            Path(root, "new.txt").write_text("3")
            self.assertEqual(check.changed_files(root, "base"), ["new.txt", "scripts/x.py", "tracked.txt"])
            self.assertIsNone(check.changed_files(root, "no-such-ref"))


class MainTests(unittest.TestCase):
    def main(self, names, *args):
        with tempfile.TemporaryDirectory() as tmp:
            listing = Path(tmp, "files.txt")
            listing.write_text("".join(f"{n}\n" for n in names))
            from io import StringIO
            from contextlib import redirect_stdout

            buffer = StringIO()
            with redirect_stdout(buffer):
                code = check.main(["--files", str(listing), *args])
            return code, buffer.getvalue().splitlines()

    def test_list_prints_the_steps_and_runs_nothing(self):
        code, lines = self.main(["docs/a.md"], "--list")
        self.assertEqual(code, 0)
        self.assertEqual([line.split(":")[0] for line in lines][:3], ["backend-sync", "backend-lint", "backend-format"])

    def test_no_files_means_nothing_to_check(self):
        code, lines = self.main([])
        self.assertEqual((code, lines), (0, ["check: pass (nothing to check)"]))

    def test_the_result_file_and_the_last_line_with_only_a_heavy_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = Path(tmp, "r.json")
            code, lines = self.main(["common/A.java"], "--result", str(result))
            data = json.loads(result.read_text())
        # android-static runs for real here (a Java file that does not exist is skipped), the Gradle step is skipped
        self.assertEqual(code, 0)
        self.assertEqual(data["verdict"], "pass")
        self.assertEqual(sorted(data), ["base", "files", "heavy", "steps", "verdict"])
        self.assertEqual(data["files"], 1)
        self.assertIn("skipped-heavy", [s["status"] for s in data["steps"]])
        self.assertEqual(lines[-1], "check: pass (1 heavy steps skipped)")
        self.assertTrue(any(line.startswith("NOT RUN: app-unit-tests") for line in lines))

    def test_an_unknown_base_is_a_usage_error(self):
        from io import StringIO
        from contextlib import redirect_stdout

        buffer = StringIO()
        with redirect_stdout(buffer):
            code = check.main(["--base", "no-such-ref-anywhere"])
        self.assertEqual(code, check.EXIT_USAGE)
        self.assertIn("cannot read the changes against no-such-ref-anywhere", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
