import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import train as t  # noqa: E402


def rel(version, prerelease=False):
    return t.Release(version, prerelease)


def tv(name="tv", installed="", reachable=True, in_use=False, failures=0):
    return t.Device(name, t.TV, reachable, in_use, installed, failures)


def facts(releases=(), passes=(), runs=None, lease_free=True, gate_running=False, devices=()):
    return t.Facts(tuple(releases), frozenset(passes), runs or {}, lease_free, gate_running, tuple(devices))


FAIL4 = t.GateRun(t.FAIL, "4")
FAIL5 = t.GateRun(t.FAIL, "5")
UNSURE = t.GateRun(t.INCONCLUSIVE, "exit 75")


class VersionTests(unittest.TestCase):
    def test_versions_sort_as_numbers_not_text(self):
        newest = t.published((rel("0.3.9"), rel("0.3.100"), rel("0.3.20")))[0]
        self.assertEqual(newest.version, "0.3.100")


class ClassifyGateTests(unittest.TestCase):
    def test_a_clean_exit_with_a_pass_file_passes(self):
        self.assertEqual(t.classify_gate(0, True, ""), t.GateRun(t.PASS))

    def test_a_clean_exit_without_a_pass_file_is_not_a_pass(self):
        self.assertEqual(t.classify_gate(0, False, "").outcome, t.INCONCLUSIVE)

    def test_host_exits_are_inconclusive_not_failures(self):
        for code in t.INFRA_EXITS:
            self.assertEqual(t.classify_gate(code, False, "3").outcome, t.INCONCLUSIVE, code)

    def test_a_failed_step_is_a_failure_named_by_step(self):
        self.assertEqual(t.classify_gate(1, False, "4"), t.GateRun(t.FAIL, "4"))

    def test_a_failed_build_is_a_failure(self):
        self.assertEqual(t.classify_gate(6, False, ""), t.GateRun(t.FAIL, t.BUILD_STEP))

    def test_exit_1_with_no_result_file_means_nothing_was_judged(self):
        self.assertEqual(t.classify_gate(1, False, "").outcome, t.INCONCLUSIVE)


class GateVerdictTests(unittest.TestCase):
    def verdict(self, *runs):
        return t.gate_verdict(tuple(runs))[0]

    def test_no_runs_is_open(self):
        self.assertEqual(self.verdict(), "open")

    def test_one_failure_is_open_for_a_second_try(self):
        self.assertEqual(self.verdict(FAIL4), "open")

    def test_the_same_step_twice_is_red(self):
        self.assertEqual(self.verdict(FAIL4, FAIL4), "red")

    def test_two_different_steps_are_still_open_but_three_failures_are_red(self):
        self.assertEqual(self.verdict(FAIL4, FAIL5), "open")
        self.assertEqual(self.verdict(FAIL4, FAIL5, FAIL4), "red")

    def test_inconclusive_runs_between_failures_do_not_count_as_a_failure(self):
        self.assertEqual(self.verdict(FAIL4, UNSURE, FAIL4), "red")
        self.assertEqual(self.verdict(UNSURE, UNSURE), "open")

    def test_three_inconclusive_runs_in_a_row_are_stuck(self):
        self.assertEqual(self.verdict(UNSURE, UNSURE, UNSURE), "stuck")
        self.assertEqual(self.verdict(UNSURE, UNSURE, FAIL4, UNSURE), "open")

    def test_a_pass_wins(self):
        self.assertEqual(self.verdict(FAIL4, FAIL4, t.GateRun(t.PASS)), "passed")


class NextActionTests(unittest.TestCase):
    def test_a_new_release_without_a_pass_starts_the_gate(self):
        action = t.next_action(facts([rel("0.3.171", True)]))
        self.assertEqual((action.kind, action.version), (t.GATE, "0.3.171"))

    def test_drafts_are_dropped_before_this_function_so_the_newest_published_one_is_gated(self):
        action = t.next_action(facts([rel("0.3.170"), rel("0.3.171", True)], passes=["0.3.170"]))
        self.assertEqual((action.kind, action.version), (t.GATE, "0.3.171"))

    def test_the_gate_waits_for_the_lease_and_for_a_running_suite(self):
        self.assertEqual(t.next_action(facts([rel("0.3.171", True)], lease_free=False)).kind, t.IDLE)
        self.assertEqual(t.next_action(facts([rel("0.3.171", True)], gate_running=True)).kind, t.IDLE)

    def test_a_red_release_is_not_gated_again(self):
        runs = {"0.3.171": (FAIL4, FAIL4)}
        self.assertEqual(t.next_action(facts([rel("0.3.171", True)], runs=runs)).kind, t.IDLE)

    def test_a_stuck_release_is_not_gated_again(self):
        runs = {"0.3.171": (UNSURE, UNSURE, UNSURE)}
        self.assertEqual(t.next_action(facts([rel("0.3.171", True)], runs=runs)).kind, t.IDLE)

    def test_a_pass_promotes_the_prerelease_before_any_install(self):
        action = t.next_action(facts([rel("0.3.171", True)], passes=["0.3.171"], devices=[tv()]))
        self.assertEqual((action.kind, action.version), (t.PROMOTE, "0.3.171"))

    def test_a_promoted_pass_installs_on_the_first_device_that_is_behind(self):
        devices = [tv("a", installed="0.3.171"), tv("b", installed="0.3.170"), tv("c", installed="0.3.169")]
        action = t.next_action(facts([rel("0.3.171")], passes=["0.3.171"], devices=devices))
        self.assertEqual((action.kind, action.device, action.version), (t.INSTALL, "b", "0.3.171"))

    def test_a_device_that_is_off_or_in_use_is_skipped_not_waited_on(self):
        devices = [tv("off", reachable=False), tv("busy", in_use=True), tv("ready")]
        action = t.next_action(facts([rel("0.3.171")], passes=["0.3.171"], devices=devices))
        self.assertEqual(action.device, "ready")

    def test_a_device_whose_installs_keep_failing_is_left_alone(self):
        devices = [tv("broken", failures=t.MAX_INSTALL_FAILURES), tv("ready")]
        action = t.next_action(facts([rel("0.3.171")], passes=["0.3.171"], devices=devices))
        self.assertEqual(action.device, "ready")

    def test_an_older_pass_is_installed_while_the_newest_release_waits_for_its_gate(self):
        action = t.next_action(facts([rel("0.3.170"), rel("0.3.171", True)], passes=["0.3.170"], lease_free=False, devices=[tv()]))
        self.assertEqual((action.kind, action.version), (t.INSTALL, "0.3.170"))

    def test_nothing_signed_off_means_nothing_installed(self):
        self.assertEqual(t.next_action(facts([rel("0.3.171", True)], lease_free=False, devices=[tv()])).kind, t.IDLE)

    def test_a_phone_follows_its_own_build_not_the_tv_release(self):
        phone = t.Device("phone", t.PHONE, installed="old.apk", wanted="new.apk")
        action = t.next_action(facts([], devices=[phone]))
        self.assertEqual((action.kind, action.device, action.version), (t.INSTALL, "phone", "new.apk"))

    def test_nothing_to_do_is_idle(self):
        action = t.next_action(facts([rel("0.3.171")], passes=["0.3.171"], devices=[tv(installed="0.3.171")]))
        self.assertEqual(action.kind, t.IDLE)

    def test_no_release_at_all_is_idle(self):
        self.assertEqual(t.next_action(facts()).kind, t.IDLE)


class SummarizeTests(unittest.TestCase):
    def state(self, **kwargs):
        return t.summarize(facts(**kwargs))[0]

    def test_live_when_the_newest_release_passed_and_every_device_has_it(self):
        self.assertEqual(self.state(releases=[rel("1.0.1")], passes=["1.0.1"], devices=[tv("a", installed="1.0.1")]), t.LIVE)

    def test_one_installed_device_per_kind_is_live_and_an_off_device_is_listed_not_waited_on(self):
        state, line = t.summarize(facts([rel("1.0.1")], ["1.0.1"], devices=[tv("a", installed="1.0.1"), tv("b", reachable=False)]))
        self.assertEqual(state, t.LIVE)
        self.assertIn("installed on a", line)
        self.assertIn("waiting for: b", line)

    def test_a_kind_with_a_reachable_device_that_lacks_the_build_blocks(self):
        phone = t.Device("phone", t.PHONE, installed="old", wanted="new")
        state, line = t.summarize(facts([rel("1.0.1")], ["1.0.1"], devices=[tv("a", installed="1.0.1"), phone]))
        self.assertEqual(state, t.WAIT)
        self.assertIn("no phone has it yet", line)

    def test_a_kind_whose_devices_are_all_off_does_not_block(self):
        phones = [t.Device(f"phone{n}", t.PHONE, reachable=False, installed="old", wanted="new") for n in (1, 2)]
        state, line = t.summarize(facts([rel("1.0.1")], ["1.0.1"], devices=[tv("a", installed="1.0.1"), *phones]))
        self.assertEqual(state, t.LIVE)
        self.assertIn("waiting for: phone1, phone2", line)

    def test_a_device_off_for_a_day_is_not_mentioned(self):
        stale = t.Device("tv-old", t.TV, reachable=False, installed="0.9", stale=True)
        state, line = t.summarize(facts([rel("1.0.1")], ["1.0.1"], devices=[tv("a", installed="1.0.1"), stale]))
        self.assertEqual(state, t.LIVE)
        self.assertNotIn("tv-old", line)

    def test_nothing_installed_and_everything_off_waits_for_a_day_and_then_stops_waiting(self):
        fresh = [t.Device("tv", t.TV, reachable=False, installed="0.9")]
        self.assertEqual(t.summarize(facts([rel("1.0.1")], ["1.0.1"], devices=fresh))[0], t.WAIT)
        old = [t.Device("tv", t.TV, reachable=False, installed="0.9", stale=True)]
        state, line = t.summarize(facts([rel("1.0.1")], ["1.0.1"], devices=old))
        self.assertEqual(state, t.LIVE)
        self.assertIn("none is waited for", line)

    def test_a_second_device_that_is_behind_does_not_block_a_kind_that_has_it(self):
        state, line = t.summarize(facts([rel("1.0.1")], ["1.0.1"], devices=[tv("a", installed="1.0.1"), tv("b", installed="0.9")]))
        self.assertEqual(state, t.LIVE)
        self.assertIn("waiting for: b", line)

    def test_wait_while_the_suite_has_not_run(self):
        self.assertEqual(self.state(releases=[rel("1.0.1", True)]), t.WAIT)

    def test_wait_for_the_promotion(self):
        self.assertEqual(self.state(releases=[rel("1.0.1", True)], passes=["1.0.1"], devices=[tv()]), t.WAIT)

    def test_red_when_the_suite_fails_twice_at_one_step(self):
        state, line = t.summarize(facts([rel("1.0.1", True)], runs={"1.0.1": (FAIL4, FAIL4)}))
        self.assertEqual(state, t.RED)
        self.assertIn("step 4 failed twice", line)

    def test_red_when_the_suite_cannot_run_three_times(self):
        self.assertEqual(self.state(releases=[rel("1.0.1", True)], runs={"1.0.1": (UNSURE,) * 3}), t.RED)

    def test_red_when_every_reachable_device_of_a_kind_keeps_failing(self):
        self.assertEqual(self.state(releases=[rel("1.0.1")], passes=["1.0.1"], devices=[tv(failures=3)]), t.RED)
        self.assertEqual(self.state(releases=[rel("1.0.1")], passes=["1.0.1"], devices=[tv("a", failures=3), tv("b")]), t.WAIT)

    def test_an_off_device_never_makes_it_red(self):
        self.assertEqual(self.state(releases=[rel("1.0.1")], passes=["1.0.1"], devices=[tv(reachable=False, failures=0)]), t.WAIT)
        self.assertEqual(self.state(releases=[rel("1.0.1")], passes=["1.0.1"], devices=[tv(reachable=False, failures=5)]), t.WAIT)

    def test_a_newer_unvetted_release_is_not_live_even_if_devices_have_the_older_pass(self):
        self.assertEqual(self.state(releases=[rel("1.0.1"), rel("1.0.2", True)], passes=["1.0.1"], devices=[tv(installed="1.0.1")]), t.WAIT)

    def test_no_release_is_a_wait(self):
        self.assertEqual(self.state(), t.WAIT)


if __name__ == "__main__":
    unittest.main()
