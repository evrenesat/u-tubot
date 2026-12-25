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
            ["extension-install", "extension-lint", "extension-tests", "extension-build", "no-secrets"],
        )

    def test_realtime(self):
        self.assertEqual(names(["realtime/main.go"]), ["realtime-tests", "no-secrets"])

    def test_scripts_run_the_script_tests_and_nothing_else_for_a_plain_script(self):
        self.assertEqual(names(["scripts/check_plan.py"]), ["scripts", "no-secrets"])

    def test_happy_path_scripts_run_the_shell_tests(self):
        self.assertEqual(
            names(["scripts/happy_path/run.py"]),
            ["scripts", "happy-path-emulator", "happy-path-backend", "happy-path-gate", "no-secrets"],
        )

    def test_watchdog_scripts_run_their_tests_in_the_backend_group(self):
        got = check_plan.steps_for(ROOT, ["scripts/watchdog/probe.py"])
        self.assertEqual(got[0].name, "scripts")
        watchdog = next(s for s in got if s.name == "watchdog")
        self.assertEqual(watchdog.group, "backend")

    def test_app_code_is_syntax_checked_and_has_a_heavy_step(self):
        steps = check_plan.steps_for(ROOT, ["common/src/main/java/A.java"])
        self.assertEqual([s.name for s in steps], ["android-static", "app-unit-tests", "app-preview-manifest", "no-secrets"])
        self.assertEqual([s.heavy for s in steps], [False, True, True, False])
        self.assertIn("common/src/main/java/A.java", steps[0].argv)

    def test_phone_code(self):
        steps = check_plan.steps_for(ROOT, ["phone/app/build.gradle"])
        self.assertIn("phone-unit-tests", [s.name for s in steps])
        phone = next(s for s in steps if s.name == "phone-unit-tests")
        self.assertTrue(phone.heavy)
        self.assertIn("testDebugUnitTest", phone.argv)
        self.assertIn("validateDebugScreenshotTest", phone.argv)

    def test_the_release_train_has_its_own_tests(self):
        self.assertEqual(names(["scripts/train/driver.py"]), ["scripts", "train", "no-secrets"])

    def test_the_extension_release_has_its_own_tests(self):
        self.assertEqual(names(["scripts/ext-release/driver.py"]), ["scripts", "ext-release", "no-secrets"])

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

    def test_no_secrets_scans_the_changed_files_and_counts_for_the_gate(self):
        step = next(s for s in check_plan.steps_for(ROOT, ["docs/a.md"]) if s.name == "no-secrets")
        self.assertIn("docs/a.md", step.argv)
        self.assertTrue(step.gate)
        self.assertFalse(step.heavy)

    def test_describe_marks_heavy_steps_and_shortens_long_lists(self):
        lines = check_plan.describe(check_plan.steps_for(ROOT, ["docs/server.md", "common/src/main/java/A.java"]))
        self.assertTrue(any(line.startswith("app-unit-tests:") and "heavy" in line for line in lines))
        self.assertTrue(any("more)" in line for line in lines) or all(len(line) < 400 for line in lines))

    def test_backend_pytest_runs_in_parallel(self):
        step = next(s for s in check_plan.steps_for(ROOT, None) if s.name == "backend-tests")
        self.assertIn("-n", step.argv)

    def test_the_gate_budget_is_shared_by_the_backend_tests_and_the_gradle_workers(self):
        steps = {s.name: s for s in check_plan.steps_for(ROOT, ["ai-backend/ai/x.py", "common/A.java", "phone/A.kt"], 4)}
        self.assertEqual(steps["backend-tests"].argv[steps["backend-tests"].argv.index("-n") + 1], "2")
        self.assertIn("--max-workers=2", steps["app-unit-tests"].argv)
        self.assertIn("--max-workers=2", steps["phone-unit-tests"].argv)

    def test_without_a_gradle_step_the_backend_tests_get_the_whole_budget(self):
        steps = {s.name: s for s in check_plan.steps_for(ROOT, ["ai-backend/ai/x.py"], 4)}
        self.assertEqual(steps["backend-tests"].argv[steps["backend-tests"].argv.index("-n") + 1], "4")

    def test_split_budget_never_gives_less_than_one(self):
        self.assertEqual(check_plan.split_budget(4, True), (2, 2))
        self.assertEqual(check_plan.split_budget(1, True), (1, 1))
        self.assertEqual(check_plan.split_budget(3, False), (3, 0))

    def test_the_go_tests_run_that_many_packages_at_once(self):
        steps = {s.name: s for s in check_plan.steps_for(ROOT, ["realtime/a.go"], 4)}
        self.assertEqual(steps["realtime-tests"].argv[-3:], ("-p", "4", "./..."))

    def test_the_budget_comes_from_the_environment_and_defaults_to_four(self):
        import unittest.mock

        self.assertEqual(check_plan.process_budget(), 4)
        with unittest.mock.patch.dict("os.environ", {"CHECK_PROCESS_BUDGET": "2"}):
            self.assertEqual(check_plan.process_budget(), 2)
        with unittest.mock.patch.dict("os.environ", {"CHECK_PROCESS_BUDGET": "0"}):
            self.assertEqual(check_plan.process_budget(), 4)

    def test_pr_gate_steps_put_only_the_gradle_steps_in_one_row(self):
        steps = check_plan.pr_gate_steps(check_plan.steps_for(ROOT, ["ai-backend/ai/x.py", "common/A.java", "phone/A.kt"]))
        groups = {s.name: s.group for s in steps}
        self.assertEqual(groups["backend-tests"], "backend")
        self.assertEqual({groups["app-unit-tests"], groups["phone-unit-tests"]}, {check_plan.GATE_GROUP})


if __name__ == "__main__":
    unittest.main()
