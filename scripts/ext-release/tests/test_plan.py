import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import plan  # noqa: E402

NOW = 1_000_000.0


def facts(**changes):
    base = dict(now=NOW, main_sha="a" * 40, main_version="0.0.11", gate="success", served_version="0.0.10")
    base.update(changes)
    return plan.Facts(**base)


class NextActionTests(unittest.TestCase):
    def test_a_higher_version_that_passed_the_gate_runs(self):
        decision = plan.next_action(facts())
        self.assertEqual(decision.kind, plan.Kind.RUN)
        self.assertIn("0.0.11", decision.line)

    def test_the_same_or_a_lower_version_is_idle(self):
        self.assertEqual(plan.next_action(facts(main_version="0.0.10")).kind, plan.Kind.IDLE)
        self.assertEqual(plan.next_action(facts(main_version="0.0.9")).kind, plan.Kind.IDLE)

    def test_a_published_version_with_a_missing_or_stale_tag_is_moved(self):
        decision = plan.next_action(facts(main_version="0.0.11", served_version="0.0.11", signed_version="0.0.11"))
        self.assertEqual(decision.kind, plan.Kind.RUN)
        self.assertIn("tag", decision.line)
        self.assertEqual(
            plan.next_action(facts(main_version="0.0.11", served_version="0.0.11", signed_version="0.0.11", tagged_version="0.0.11")).kind,
            plan.Kind.IDLE,
        )
        self.assertEqual(
            plan.next_action(facts(main_version="0.0.11", served_version="0.0.11")).kind,
            plan.Kind.IDLE,
        )

    def test_versions_compare_as_numbers(self):
        self.assertEqual(plan.next_action(facts(main_version="0.0.10", served_version="0.0.9")).kind, plan.Kind.RUN)
        self.assertEqual(plan.next_action(facts(main_version="0.0.9", served_version="0.0.10")).kind, plan.Kind.IDLE)

    def test_a_gate_that_has_not_passed_waits(self):
        for gate in (None, "pending", "failure"):
            decision = plan.next_action(facts(gate=gate))
            self.assertEqual(decision.kind, plan.Kind.WAIT)
            self.assertIn("conduktor/gate", decision.line)

    def test_unreadable_facts_wait(self):
        self.assertEqual(plan.next_action(facts(main_sha=None, main_version=None)).kind, plan.Kind.WAIT)
        self.assertEqual(plan.next_action(facts(served_version=None)).kind, plan.Kind.WAIT)

    def test_a_blocked_signing_is_refused_not_retried(self):
        decision = plan.next_action(facts(sign_blocked=True))
        self.assertEqual(decision.kind, plan.Kind.REFUSE)
        self.assertIn("allow-resign", decision.line)

    def test_a_kept_package_beats_a_block(self):
        self.assertEqual(plan.next_action(facts(sign_blocked=True, signed_version="0.0.11")).kind, plan.Kind.RUN)

    def test_zero_one_zero_in_any_spelling_is_refused(self):
        for text in ("0.1.0", "0.01.0", "00.1.0", "0.1.0\n"):
            self.assertEqual(plan.next_action(facts(main_version=text)).kind, plan.Kind.REFUSE, text)

    def test_the_hold_file_waits(self):
        self.assertEqual(plan.next_action(facts(hold=True)).kind, plan.Kind.WAIT)

    def test_zero_one_zero_and_odd_versions_are_refused(self):
        self.assertEqual(plan.next_action(facts(main_version="0.1.0")).kind, plan.Kind.REFUSE)
        self.assertEqual(plan.next_action(facts(main_version="0.1.1-rc1")).kind, plan.Kind.REFUSE)

    def test_a_failure_waits_for_the_retry_time(self):
        recent = facts(last_failure_at=NOW - 60, last_failure_version="0.0.11")
        self.assertEqual(plan.next_action(recent).kind, plan.Kind.WAIT)
        old = facts(last_failure_at=NOW - plan.RETRY_AFTER_S - 1, last_failure_version="0.0.11")
        self.assertEqual(plan.next_action(old).kind, plan.Kind.RUN)

    def test_a_failure_of_another_version_does_not_hold_this_one(self):
        self.assertEqual(plan.next_action(facts(last_failure_at=NOW - 60, last_failure_version="0.0.10")).kind, plan.Kind.RUN)

    def test_three_signing_tries_in_a_day_stop_signing(self):
        tries = (NOW - 3600, NOW - 7200, NOW - 10800)
        self.assertEqual(plan.next_action(facts(sign_tries=tries)).kind, plan.Kind.WAIT)
        self.assertEqual(plan.next_action(facts(sign_tries=(NOW - plan.DAY_S - 1,) * 3)).kind, plan.Kind.RUN)

    def test_a_signed_version_goes_on_without_new_tries(self):
        tries = (NOW - 3600, NOW - 7200, NOW - 10800)
        decision = plan.next_action(facts(sign_tries=tries, signed_version="0.0.11"))
        self.assertEqual(decision.kind, plan.Kind.RUN)
        self.assertIn("signed", decision.line)


class SmallRuleTests(unittest.TestCase):
    def test_a_step_is_reported_once_and_again_after_hours(self):
        self.assertTrue(plan.should_report("sign", None, None, NOW))
        self.assertTrue(plan.should_report("publish", "sign", NOW - 10, NOW))
        self.assertFalse(plan.should_report("sign", "sign", NOW - 60, NOW))
        self.assertTrue(plan.should_report("sign", "sign", NOW - plan.REPORT_AGAIN_AFTER_S, NOW))

    def test_the_video_is_the_wanted_one_or_the_best_cached(self):
        rows = [("aaaaaaaaaaa", 1), ("bbbbbbbbbbb", 3)]
        self.assertEqual(plan.pick_video(rows, "aaaaaaaaaaa"), "aaaaaaaaaaa")
        self.assertEqual(plan.pick_video(rows, "ccccccccccc"), "bbbbbbbbbbb")
        self.assertIsNone(plan.pick_video([], "aaaaaaaaaaa"))


if __name__ == "__main__":
    unittest.main()
