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

    def test_a_heavy_step_runs_under_the_android_build_lease(self):
        run = fake_run([0])
        which = lambda name: f"/usr/local/bin/{name}"
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "gradlew").write_text("")
            with unittest.mock.patch.dict(os.environ, {check.LEASE_WAIT_ENV: "42"}):
                results = check.run_steps(tmp, [step("app", argv=("./gradlew", "test"), heavy=True)], True, run=run, which=which, out=lambda _t: None)
        self.assertEqual(results[0]["status"], "pass")
        self.assertEqual(run.calls[0], ["conduktor-lease", "--wait", "42", "android-build", "--", "./gradlew", "test"])

    def test_a_light_step_never_takes_the_lease(self):
        run = fake_run([0])
        self.run_steps([step("a", argv=("tool",))], run, which=lambda name: f"/usr/local/bin/{name}", heavy=True)
        self.assertEqual(run.calls[0], ["tool"])

    def test_without_a_lease_program_a_heavy_step_runs_directly(self):
        self.assertEqual(check.leased_argv(("./gradlew", "x"), which=lambda _n: None), ["./gradlew", "x"])

    def test_exit_75_from_the_lease_is_no_verdict_not_a_product_failure(self):
        run = fake_run([check.EXIT_LEASE_BUSY])
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "gradlew").write_text("")
            results = check.run_steps(tmp, [step("app", argv=("./gradlew",), heavy=True)], True, run=run, which=lambda n: "/bin/" + n, out=lambda _t: None)
        self.assertEqual(results[0]["status"], "lease-busy")
        self.assertEqual(check.verdict(results), "fail")

    def test_exit_75_of_a_step_that_holds_no_lease_is_a_plain_failure(self):
        results, _ = self.run_steps([step("a")], fake_run([check.EXIT_LEASE_BUSY]))
        self.assertEqual(results[0]["status"], "fail")

    def test_verdict(self):
        def v(*statuses):
            return check.verdict([{"status": s} for s in statuses])

        self.assertEqual(v("pass", "skipped-heavy"), "pass")
        for bad in ("fail", "timeout", "missing-tool", "lease-busy"):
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
        self.assertEqual(lines[-1], "check: pass (2 heavy steps skipped)")
        self.assertTrue(any(line.startswith("NOT RUN: app-unit-tests") for line in lines))

    def test_heavy_with_no_app_change_passes_at_once_and_runs_nothing(self):
        for names in (["docs/a.md"], ["ai-backend/ai/x.py"], ["extension/src/a.js"], []):
            code, lines = self.main(names, "--heavy")
            self.assertEqual((code, lines), (0, ["check: pass (no heavy step needed)"]), names)

    @unittest.mock.patch.object(check, "missing_siblings", return_value=["SharedModules"])
    def test_heavy_lists_only_the_gradle_steps_the_change_needs(self, _missing):
        code, lines = self.main(["phone/src/A.kt"], "--heavy", "--list")
        self.assertEqual(code, 0)
        self.assertEqual([line.split(":")[0] for line in lines], ["phone-unit-tests"])
        code, lines = self.main(["common/A.java", "phone/src/A.kt"], "--heavy", "--list")
        self.assertEqual([line.split(":")[0] for line in lines], ["app-unit-tests", "app-preview-manifest", "phone-unit-tests"])

    def test_heavy_without_the_sibling_repositories_says_so_and_builds_nothing(self):
        with unittest.mock.patch.object(check, "missing_siblings", return_value=["SharedModules"]):
            code, lines = self.main(["phone/src/A.kt"], "--heavy")
        self.assertEqual(code, check.EXIT_SETUP)
        self.assertEqual(len(lines), 1)
        self.assertIn("settings.gradle needs SharedModules", lines[0])

    def test_heavy_runs_the_steps_in_one_row_and_ends_with_the_verdict(self):
        order = []

        def fake_run_steps(root, steps, heavy, **kwargs):
            order.append([(s.name, s.group, s.gate) for s in steps])
            return [{"name": s.name, "group": s.group, "status": "pass", "seconds": 0.0, "tail": "", "note": ""} for s in steps]

        with unittest.mock.patch.object(check, "missing_siblings", return_value=[]), unittest.mock.patch.object(check, "run_steps", fake_run_steps):
            code, lines = self.main(["common/A.java", "phone/src/A.kt"], "--heavy")
        self.assertEqual(code, 0)
        self.assertEqual(
            order,
            [
                [
                    ("app-unit-tests", "android-gate", True),
                    ("app-preview-manifest", "android-gate", True),
                    ("phone-unit-tests", "android-gate", True),
                ]
            ],
        )
        self.assertEqual(lines[-1], "check: pass")

    def test_a_busy_lease_ends_with_exit_75_and_says_to_run_again(self):
        def fake_run_steps(root, steps, heavy, **kwargs):
            return [{"name": s.name, "group": s.group, "status": "lease-busy", "seconds": 0.0, "tail": "", "note": ""} for s in steps]

        with unittest.mock.patch.object(check, "missing_siblings", return_value=[]), unittest.mock.patch.object(check, "run_steps", fake_run_steps):
            code, lines = self.main(["phone/src/A.kt"], "--heavy")
        self.assertEqual(code, check.EXIT_LEASE_BUSY)
        self.assertIn("no verdict", lines[-1])

    def test_missing_siblings_looks_next_to_the_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp, "repo")
            repo.mkdir()
            self.assertEqual(check.missing_siblings(str(repo)), ["SharedModules", "MediaServiceCore"])
            Path(tmp, "SharedModules").mkdir()
            self.assertEqual(check.missing_siblings(str(repo)), ["MediaServiceCore"])

    def test_an_unknown_base_is_a_usage_error(self):
        from io import StringIO
        from contextlib import redirect_stdout

        buffer = StringIO()
        with redirect_stdout(buffer):
            code = check.main(["--base", "no-such-ref-anywhere"])
        self.assertEqual(code, check.EXIT_USAGE)
        self.assertIn("cannot read the changes against no-such-ref-anywhere", buffer.getvalue())


class GateModeTests(unittest.TestCase):
    """`--gate`: the light steps and the Gradle steps in one call (the pull request gate)."""

    def main(self, names, *args):
        return MainTests.main(self, names, *args)

    def result(self, status, name="x", tail=""):
        return {"name": name, "group": "g", "status": status, "seconds": 0.0, "tail": tail, "note": ""}

    def test_outcome_a_failure_beats_a_busy_lease_and_a_busy_lease_alone_is_no_verdict(self):
        self.assertEqual(check.outcome([self.result("pass"), self.result("lease-busy")]), "no-verdict")
        self.assertEqual(check.outcome([self.result("fail"), self.result("lease-busy")]), "fail")
        self.assertEqual(check.outcome([self.result("timeout"), self.result("not-run")]), "fail")
        self.assertEqual(check.outcome([self.result("pass"), self.result("skipped-heavy")]), "pass")

    def test_the_failed_steps_come_last_with_their_output(self):
        lines = check.failure_summary([self.result("pass", "a"), self.result("fail", "b", "boom\nat line 3")])
        self.assertEqual(lines, ["FAILED: b (fail)", "  | boom", "  | at line 3"])
        self.assertEqual(check.failure_summary([self.result("lease-busy")]), [])

    def test_a_failed_light_step_stops_the_gradle_steps_that_have_not_started(self):
        import threading

        gradle_started = threading.Event()
        light_failed = threading.Event()

        def run(argv, **kwargs):
            if argv[0] == "light":
                gradle_started.wait(5)
                light_failed.set()
                return SimpleNamespace(returncode=1, stdout="bad\n")
            gradle_started.set()
            light_failed.wait(5)
            return SimpleNamespace(returncode=0, stdout="")

        steps = [
            step("light", group="a", argv=("light",)),
            step("gradle1", group=check_plan.GATE_GROUP, argv=("gradle",), heavy=True, gate=True),
            step("gradle2", group=check_plan.GATE_GROUP, argv=("gradle",), heavy=True, gate=True),
        ]
        results = check.run_steps(".", steps, True, run=run, which=found, out=lambda _t: None, fail_fast_heavy=True)
        self.assertEqual([r["status"] for r in results], ["fail", "pass", "not-run"])
        self.assertIn("another step failed first", results[2]["tail"])

    def test_the_list_has_the_light_steps_and_the_gradle_steps_with_bounded_processes(self):
        code, lines = self.main(["ai-backend/ai/x.py", "common/A.java"], "--gate", "--list")
        self.assertEqual(code, 0)
        names = [line.split(":")[0] for line in lines]
        self.assertIn("backend-tests", names)
        self.assertIn("app-unit-tests", names)
        self.assertTrue(any(line.startswith("app-unit-tests:") and "--max-workers=2" in line for line in lines))

    def test_the_gate_runs_niced_light_areas_apart_and_gradle_in_one_row(self):
        seen = {}

        def fake_run_steps(root, steps, heavy, **kwargs):
            seen["steps"] = [(s.name, s.group, s.heavy) for s in steps]
            seen["heavy"] = heavy
            seen["fail_fast_heavy"] = kwargs.get("fail_fast_heavy")
            return [self.result("pass", s.name) for s in steps]

        with unittest.mock.patch.object(check, "missing_siblings", return_value=[]), unittest.mock.patch.object(
            check, "run_steps", fake_run_steps
        ), unittest.mock.patch.object(check, "lower_priority") as niced:
            code, lines = self.main(["scripts/check.py", "common/A.java", "phone/src/A.kt"], "--gate")
        self.assertEqual(code, 0)
        niced.assert_called_once()
        self.assertTrue(seen["heavy"] and seen["fail_fast_heavy"])
        groups = {name: group for name, group, _ in seen["steps"]}
        self.assertEqual(groups["scripts"], "scripts")
        self.assertEqual(groups["app-unit-tests"], check_plan.GATE_GROUP)
        self.assertEqual(groups["phone-unit-tests"], check_plan.GATE_GROUP)
        self.assertEqual(lines[-1], "check: pass")

    def test_a_failure_and_a_busy_lease_is_exit_1_with_the_failure_last(self):
        def fake_run_steps(root, steps, heavy, **kwargs):
            return [self.result("fail", "backend-tests", "1 failed"), self.result("lease-busy", "app-unit-tests")]

        with unittest.mock.patch.object(check, "missing_siblings", return_value=[]), unittest.mock.patch.object(
            check, "run_steps", fake_run_steps
        ), unittest.mock.patch.object(check, "lower_priority"):
            code, lines = self.main(["ai-backend/ai/x.py", "common/A.java"], "--gate")
        self.assertEqual(code, check.EXIT_FAIL)
        self.assertEqual(lines[-1], "check: fail")
        self.assertIn("FAILED: backend-tests (fail)", lines)

    def test_a_busy_lease_with_nothing_failed_is_exit_75(self):
        def fake_run_steps(root, steps, heavy, **kwargs):
            return [self.result("pass", "backend-tests"), self.result("lease-busy", "app-unit-tests")]

        with unittest.mock.patch.object(check, "missing_siblings", return_value=[]), unittest.mock.patch.object(
            check, "run_steps", fake_run_steps
        ), unittest.mock.patch.object(check, "lower_priority"):
            code, lines = self.main(["ai-backend/ai/x.py", "common/A.java"], "--gate")
        self.assertEqual(code, check.EXIT_LEASE_BUSY)
        self.assertIn("no verdict", lines[-1])

    def test_a_change_without_gradle_needs_no_siblings_or_lease(self):
        with unittest.mock.patch.object(check, "missing_siblings", side_effect=AssertionError("looked")), unittest.mock.patch.object(
            check, "lower_priority"
        ), unittest.mock.patch.object(check, "run_steps", lambda *a, **k: []):
            code, _ = self.main(["docs/a.md"], "--gate")
        self.assertEqual(code, 0)

    def test_root_checks_another_checkout_with_this_script(self):
        with tempfile.TemporaryDirectory() as other:
            seen = {}

            def fake_steps_for(root, files, budget=None):
                seen["root"] = str(root)
                return []

            with unittest.mock.patch.object(check_plan, "steps_for", fake_steps_for), unittest.mock.patch.object(check, "lower_priority"):
                code, _ = self.main(["docs/a.md"], "--gate", "--root", other)
        self.assertEqual(code, 0)
        self.assertEqual(seen["root"], str(Path(other).resolve()))

    def test_gate_and_heavy_together_are_refused(self):
        code, lines = self.main(["docs/a.md"], "--gate", "--heavy")
        self.assertEqual(code, check.EXIT_USAGE)

    def test_the_priority_is_lowered_by_ten_and_a_refusal_is_ignored(self):
        seen = []
        check.lower_priority(nice=seen.append)
        self.assertEqual(seen, [10])

        def refuse(_n):
            raise OSError("no")

        check.lower_priority(nice=refuse)


if __name__ == "__main__":
    unittest.main()
