import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

import check_plan  # noqa: E402

ROOT = SCRIPTS.parent


def names(files):
    return [step.name for step in check_plan.steps_for(ROOT, files)]


class StepsForTests(unittest.TestCase):
    def test_nothing_changed_needs_no_step(self):
        self.assertEqual(names([]), [])

    def test_docs_count_as_backend_as_in_ci(self):
        got = names(["docs/server.md"])
        self.assertEqual(got[:3], ["backend-sync", "backend-lint", "backend-format"])
        self.assertIn("backend-js-tests", got)

    def test_extension_files_need_the_extension_steps(self):
        self.assertEqual(
            names(["extension/src/a.js"]),
            ["extension-install", "extension-lint", "extension-tests", "extension-build"],
        )

    def test_realtime(self):
        self.assertEqual(names(["realtime/main.go"]), ["realtime-tests"])

    def test_scripts_run_the_script_tests_and_nothing_else_for_a_plain_script(self):
        self.assertEqual(names(["scripts/check_plan.py"]), ["scripts"])

    def test_happy_path_scripts_run_the_shell_tests(self):
        self.assertEqual(
            names(["scripts/happy_path/run.py"]),
            ["scripts", "happy-path-emulator", "happy-path-backend", "happy-path-gate"],
        )

    def test_watchdog_scripts_run_their_tests_in_the_backend_group(self):
        got = check_plan.steps_for(ROOT, ["scripts/watchdog/probe.py"])
        self.assertEqual(got[0].name, "scripts")
        self.assertEqual(got[-1].name, "watchdog")
        self.assertEqual(got[-1].group, "backend")

    def test_app_code_is_syntax_checked_and_has_a_heavy_step(self):
        steps = check_plan.steps_for(ROOT, ["common/src/main/java/A.java"])
        self.assertEqual([s.name for s in steps], ["android-static", "app-unit-tests"])
        self.assertEqual([s.heavy for s in steps], [False, True])
        self.assertIn("common/src/main/java/A.java", steps[0].argv)

    def test_phone_code(self):
        steps = check_plan.steps_for(ROOT, ["phone/app/build.gradle"])
        self.assertIn("phone-unit-tests", [s.name for s in steps])
        self.assertTrue(next(s for s in steps if s.name == "phone-unit-tests").heavy)

    def test_the_release_train_has_its_own_tests(self):
        self.assertEqual(names(["scripts/train/driver.py"]), ["scripts", "train"])

    def test_a_pipeline_change_needs_everything(self):
        got = names([".github/workflows/utubot-ci.yml"])
        for wanted in ("backend-tests", "extension-tests", "realtime-tests", "app-unit-tests", "phone-unit-tests"):
            self.assertIn(wanted, got)

    def test_none_gives_every_step_and_the_full_backend_suite(self):
        steps = check_plan.steps_for(ROOT, None)
        got = [s.name for s in steps]
        self.assertEqual(len(got), len(set(got)))
        for wanted in ("scripts", "train", "happy-path-gate", "watchdog", "backend-tests", "extension-build", "realtime-tests", "android-static", "phone-unit-tests"):
            self.assertIn(wanted, got)
        tests = next(s for s in steps if s.name == "backend-tests")
        self.assertNotIn("tests/test_", " ".join(tests.argv))
        self.assertIn("--all", next(s for s in steps if s.name == "android-static").argv)

    def test_describe_marks_heavy_steps_and_shortens_long_lists(self):
        lines = check_plan.describe(check_plan.steps_for(ROOT, ["docs/server.md", "common/src/main/java/A.java"]))
        self.assertTrue(any(line.startswith("app-unit-tests:") and "heavy" in line for line in lines))
        self.assertTrue(any("more)" in line for line in lines) or all(len(line) < 400 for line in lines))

    def test_backend_pytest_runs_in_parallel(self):
        step = next(s for s in check_plan.steps_for(ROOT, None) if s.name == "backend-tests")
        self.assertIn("-n", step.argv)


if __name__ == "__main__":
    unittest.main()
