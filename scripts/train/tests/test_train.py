import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import train as t  # noqa: E402


def rel(version, prerelease=False):
    return t.Release(version, prerelease)


def tv(name="tv", installed="", reachable=True, in_use=False, failures=0):
    return t.Device(name, t.TV, reachable, in_use, installed, failures)


def facts(releases=(), passes=(), runs=None, lease_free=True, gate_running=False, devices=(), busy_minutes=0, holder="", host=None, phase=""):
    return t.Facts(tuple(releases), frozenset(passes), runs or {}, lease_free, gate_running, tuple(devices), busy_minutes, holder, "", phase, host)


FAIL4 = t.GateRun(t.FAIL, "4")
FAIL5 = t.GateRun(t.FAIL, "5")
UNSURE = t.GateRun(t.INCONCLUSIVE, "exit 75")
OVERLOADED = t.GateRun(t.INCONCLUSIVE, t.OVERLOAD_STEP)
FREE = t.HostLoad(1.0, 8192)
BUSY = t.HostLoad(27.1, 400)


class HostTests(unittest.TestCase):
    def test_a_reading_under_the_memory_limit_is_busy_and_says_so_in_plain_words(self):
        self.assertTrue(BUSY.busy())
        self.assertEqual(BUSY.over(), ["0.4 GB free of 2 GB"])
        self.assertEqual(BUSY.text(), "load 27.1, 0.4 GB free")

    def test_a_reading_at_either_limit_is_free_enough(self):
        self.assertFalse(t.HostLoad(27.1, t.MIN_FREE_MB).busy())
        self.assertEqual(t.HostLoad(27.1, t.MIN_FREE_MB).over(), [])

    def test_each_limit_on_its_own(self):
        self.assertEqual(t.HostLoad(1.0, 512).over(), ["0.5 GB free of 2 GB"])

    def test_a_watch_is_busy_when_the_machine_was_over_the_limits_when_the_run_ended(self):
        self.assertTrue(t.HostWatch(FREE, BUSY).busy())
        self.assertFalse(t.HostWatch(BUSY, FREE).busy())
        self.assertFalse(t.HostWatch(FREE, FREE, t.MAX_CPU_STALL).busy())
        self.assertTrue(t.HostWatch(FREE, FREE, t.MAX_CPU_STALL + 0.01).busy())
        self.assertFalse(t.HostWatch().busy(), "no reading is no proof, so a failure stands")

    def test_a_run_keeps_the_machine_it_ran_under(self):
        self.assertEqual(t.GateRun.judged(t.FAIL, "4", t.HostWatch(FREE, BUSY)),
                         t.GateRun(t.FAIL, "4", 27.1, 400, 1.0, 8192))
        self.assertEqual(t.GateRun.judged(t.PASS), t.GateRun(t.PASS))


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

    def test_a_run_that_ended_on_an_overloaded_machine_could_not_run_whatever_the_suite_said(self):
        watch = t.HostWatch(FREE, BUSY)
        self.assertEqual(t.classify_gate(1, False, "4", watch), t.GateRun(t.INCONCLUSIVE, t.OVERLOAD_STEP, 27.1, 400, 1.0, 8192))
        self.assertEqual(t.classify_gate(6, False, "", watch).outcome, t.INCONCLUSIVE)
        self.assertEqual(t.classify_gate(1, False, "", watch).outcome, t.INCONCLUSIVE)

    def test_a_pass_and_a_lock_exit_are_judged_as_before_on_an_overloaded_machine(self):
        watch = t.HostWatch(FREE, BUSY)
        self.assertEqual(t.classify_gate(0, True, "", watch), t.GateRun(t.PASS, "", 27.1, 400, 1.0, 8192))
        self.assertEqual(t.classify_gate(75, False, "4", watch).step, "exit 75")

    def test_a_failure_on_a_machine_under_the_limits_is_still_a_failure_of_the_version(self):
        self.assertEqual(t.classify_gate(1, False, "4", t.HostWatch(FREE, FREE)), t.GateRun(t.FAIL, "4", 1.0, 8192, 1.0, 8192))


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

    def test_three_runs_that_could_not_run_because_of_the_machine_are_stuck_and_say_so(self):
        state, why = t.gate_verdict((OVERLOADED, OVERLOADED, OVERLOADED))
        self.assertEqual((state, why), ("stuck", f"3 runs in a row could not judge: {t.OVERLOAD_STEP}"))
        self.assertEqual(self.verdict(OVERLOADED, OVERLOADED), "open", "it runs again while the machine is free")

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


class NextActionsTests(unittest.TestCase):
    def kinds(self, **kwargs):
        return [(a.kind, a.version, a.device, a.priority) for a in t.next_actions(facts(**kwargs))]

    def test_the_install_never_waits_for_the_suite(self):
        got = self.kinds(releases=[rel("0.3.189"), rel("0.3.190", True)], passes=["0.3.189"], lease_free=False, devices=[tv("tcl", installed="0.3.188"), tv("onn", installed="0.3.188")])
        self.assertEqual(got, [(t.INSTALL, "0.3.189", "tcl", False), (t.INSTALL, "0.3.189", "onn", False)])

    def test_every_device_that_is_behind_is_in_the_same_list(self):
        devices = [tv("a", installed="0.3.171"), tv("b", installed="0.3.170"), tv("c", reachable=False), tv("d", in_use=True), tv("e")]
        got = self.kinds(releases=[rel("0.3.171")], passes=["0.3.171"], devices=devices)
        self.assertEqual([item[2] for item in got], ["b", "e"])

    def test_the_suite_starts_beside_an_install_when_the_host_is_free(self):
        got = self.kinds(releases=[rel("0.3.189"), rel("0.3.190", True)], passes=["0.3.189"], devices=[tv("tcl", installed="0.3.188")])
        self.assertEqual(got, [(t.GATE, "0.3.190", "", False), (t.INSTALL, "0.3.189", "tcl", False)])

    def test_a_busy_host_holds_the_suite_back_for_thirty_minutes_and_then_it_asks_for_priority(self):
        base = dict(releases=[rel("0.3.190", True)], lease_free=False)
        self.assertEqual(self.kinds(**base, busy_minutes=t.PRIORITY_AFTER_MIN - 1), [])
        self.assertEqual(self.kinds(**base, busy_minutes=t.PRIORITY_AFTER_MIN), [(t.GATE, "0.3.190", "", True)])

    def test_only_the_newest_release_is_gated_so_the_ones_in_between_are_skipped(self):
        got = self.kinds(releases=[rel("0.3.188", True), rel("0.3.189", True), rel("0.3.190", True)])
        self.assertEqual(got, [(t.GATE, "0.3.190", "", False)])

    def test_a_suite_that_is_waiting_or_running_is_not_started_again(self):
        self.assertEqual(self.kinds(releases=[rel("0.3.190", True)], gate_running=True), [])
        self.assertEqual(self.kinds(releases=[rel("0.3.190", True)], lease_free=False, gate_running=True, busy_minutes=99), [])

    def test_a_pass_promotes_and_installs_together(self):
        got = self.kinds(releases=[rel("0.3.190", True)], passes=["0.3.190"], devices=[tv("tcl", installed="0.3.188")])
        self.assertEqual(got, [(t.PROMOTE, "0.3.190", "", False), (t.INSTALL, "0.3.190", "tcl", False)])


class ReasonTests(unittest.TestCase):
    def assess(self, **kwargs):
        return t.assess(facts(**kwargs))

    def test_a_device_that_is_off_is_a_reason_and_the_state_is_still_live(self):
        state, line, reasons = self.assess(releases=[rel("0.3.189")], passes=["0.3.189"], devices=[tv("tv-onn", installed="0.3.189"), tv("tv-tcl", reachable=False)])
        self.assertEqual(state, t.LIVE)
        self.assertEqual(reasons, [t.Reason(t.DEVICE_OFF, "tv-tcl")])
        self.assertEqual(t.reason_suffix(reasons), " | device_off: tv-tcl")

    def test_a_device_in_use_is_its_own_reason(self):
        reasons = self.assess(releases=[rel("0.3.189")], passes=["0.3.189"], devices=[tv("a", installed="0.3.189"), tv("b", in_use=True)])[2]
        self.assertEqual(reasons, [t.Reason(t.DEVICE_IN_USE, "b")])

    def test_no_device_has_it_yet_never_reads_as_installed(self):
        state, line, reasons = self.assess(releases=[rel("0.3.189")], passes=["0.3.189"], devices=[tv("tv-tcl", reachable=False), tv("tv-onn", reachable=False)])
        self.assertEqual(state, t.LIVE)
        self.assertNotIn("is installed on", line)
        self.assertEqual([r.token() for r in reasons], ["device_off: tv-tcl", "device_off: tv-onn"])

    def test_a_pending_install_waits_and_says_so(self):
        state, line, reasons = self.assess(releases=[rel("0.3.189")], passes=["0.3.189"], devices=[tv("tv-tcl", installed="0.3.188")])
        self.assertEqual(state, t.WAIT)
        self.assertEqual(reasons, [t.Reason(t.INSTALL_PENDING, "tv-tcl")])

    def test_a_failing_install_is_a_reason_and_red_when_nothing_else_has_it(self):
        state, line, reasons = self.assess(releases=[rel("0.3.189")], passes=["0.3.189"], devices=[tv("tv-tcl", failures=3)])
        self.assertEqual((state, reasons), (t.RED, [t.Reason(t.INSTALL_FAILING, "tv-tcl")]))

    def test_the_wait_for_the_host_has_minutes_and_the_holder(self):
        state, line, reasons = self.assess(releases=[rel("0.3.190", True)], lease_free=False, busy_minutes=42, holder="./gradlew test")
        self.assertEqual(state, t.WAIT)
        self.assertEqual(reasons[0].as_dict(), {"code": "gate_waiting_host", "subject": "0.3.190", "minutes": 42, "holder": "./gradlew test"})
        self.assertIn("host busy for 42 min", line)

    def test_a_worker_that_waits_for_the_lease_and_one_that_runs_the_suite(self):
        waiting = t.Facts((rel("0.3.190", True),), frozenset(), {}, False, True, (), 35, "gradlew", "0.3.190", "waiting")
        self.assertEqual(t.assess(waiting)[2][0].code, t.GATE_WAITING_HOST)
        running = t.Facts((rel("0.3.190", True),), frozenset(), {}, False, True, (), 0, "", "0.3.190", "running")
        self.assertEqual(t.assess(running)[2][0], t.Reason(t.GATE_RUNNING, "0.3.190"))

    def test_a_worker_waiting_for_a_free_machine_says_what_the_machine_looks_like(self):
        state, line, reasons = self.assess(releases=[rel("0.3.252", True)], gate_running=True, phase=t.MACHINE_PHASE, host=BUSY)
        self.assertEqual((state, reasons), (t.WAIT, [t.Reason(t.GATE_WAITING_MACHINE, "0.3.252")]))
        self.assertEqual(line, "0.3.252 waits for the happy-path suite (waiting for a free machine: load 27.1, 0.4 GB free)")

    def test_a_worker_waiting_for_a_machine_no_one_read_says_only_that_it_waits(self):
        state, line, _ = self.assess(releases=[rel("0.3.252", True)], gate_running=True, phase=t.MACHINE_PHASE)
        self.assertEqual((state, line), (t.WAIT, "0.3.252 waits for the happy-path suite (waiting for a free machine)"))

    def test_a_worker_waiting_for_the_lease_still_says_the_host_is_busy(self):
        state, line, reasons = self.assess(releases=[rel("0.3.252", True)], lease_free=False, gate_running=True, phase=t.LEASE_PHASE, busy_minutes=12)
        self.assertEqual((state, reasons[0].code), (t.WAIT, t.GATE_WAITING_HOST))
        self.assertIn("host busy for 12 min", line)

    def test_a_run_that_could_not_run_is_said_in_plain_words_while_the_release_waits(self):
        state, line, reasons = self.assess(releases=[rel("0.3.252", True)], runs={"0.3.252": (OVERLOADED,)})
        self.assertEqual((state, reasons), (t.WAIT, []))
        self.assertEqual(line, "0.3.252 waits for the happy-path suite (the last run could not run: the machine was too busy)")

    def test_a_run_that_failed_is_not_said_as_a_machine_problem(self):
        _, line, _ = self.assess(releases=[rel("0.3.252", True)], runs={"0.3.252": (FAIL4,)})
        self.assertEqual(line, "0.3.252 waits for the happy-path suite")

    def test_a_passed_prerelease_is_not_promoted_yet(self):
        reasons = self.assess(releases=[rel("0.3.190", True)], passes=["0.3.190"])[2]
        self.assertEqual(reasons[0], t.Reason(t.NOT_PROMOTED, "0.3.190"))

    def test_a_device_that_has_been_off_for_a_day_is_not_named(self):
        old = t.Device("tv-old", t.TV, reachable=False, installed="0.9", stale=True)
        reasons = self.assess(releases=[rel("0.3.189")], passes=["0.3.189"], devices=[tv("a", installed="0.3.189"), old])[2]
        self.assertEqual(reasons, [])
        self.assertEqual(t.reason_suffix(reasons), "")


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

    def test_nothing_installed_and_everything_off_is_live_and_names_the_device_until_it_is_a_day_old(self):
        fresh = [t.Device("tv", t.TV, reachable=False, installed="0.9")]
        state, line, reasons = t.assess(facts([rel("1.0.1")], ["1.0.1"], devices=fresh))
        self.assertEqual(state, t.LIVE)
        self.assertFalse(line.startswith("1.0.1 is installed on"))
        self.assertIn("no device has it yet", line)
        self.assertEqual(reasons, [t.Reason(t.DEVICE_OFF, "tv")])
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
        self.assertEqual(self.state(releases=[rel("1.0.1")], passes=["1.0.1"], devices=[tv(reachable=False, failures=0)]), t.LIVE)
        self.assertEqual(self.state(releases=[rel("1.0.1")], passes=["1.0.1"], devices=[tv(reachable=False, failures=5)]), t.LIVE)

    def test_a_newer_unvetted_release_is_not_live_even_if_devices_have_the_older_pass(self):
        self.assertEqual(self.state(releases=[rel("1.0.1"), rel("1.0.2", True)], passes=["1.0.1"], devices=[tv(installed="1.0.1")]), t.WAIT)

    def test_no_release_is_a_wait(self):
        self.assertEqual(self.state(), t.WAIT)


if __name__ == "__main__":
    unittest.main()
