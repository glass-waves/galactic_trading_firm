import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import autopromote as ap  # noqa: E402


class Decide(unittest.TestCase):
    """the guardrail order of autopromote.decide (docs/pipeline.md §6, plan 2026-12-01 §6)."""

    def ok(self, **kw):
        base = dict(switch=True, built_on_current=True, baseline_current=True, sessions_since_proposal=5,
                    sessions_since_last_promotion=None, sessions_since_rollback=None)
        base.update(kw)
        return ap.decide(**base)

    def test_everything_holds_promotes(self):
        self.assertEqual(self.ok().action, "promote")

    def test_switch_off_skips_before_anything_else(self):
        d = self.ok(switch=False, built_on_current=False, baseline_current=False, sessions_since_proposal=0)
        self.assertEqual(d.action, "skip")
        self.assertIn("PIPELINE_AUTO_PROMOTE", d.reason)

    def test_stale_lineage_is_a_human_decision(self):
        self.assertEqual(self.ok(built_on_current=False).action, "skip")

    def test_stale_baseline_regates_before_the_clocks(self):
        d = self.ok(baseline_current=False, sessions_since_proposal=0, sessions_since_last_promotion=0)
        self.assertEqual(d.action, "regate")

    def test_rollback_lockout_beats_rate_limit_and_veto(self):
        d = self.ok(sessions_since_rollback=ap.ROLLBACK_LOCKOUT_SESSIONS - 1, sessions_since_last_promotion=0, sessions_since_proposal=0)
        self.assertEqual(d.action, "wait")
        self.assertIn("lockout", d.reason)
        self.assertEqual(self.ok(sessions_since_rollback=ap.ROLLBACK_LOCKOUT_SESSIONS).action, "promote")

    def test_rate_limit(self):
        self.assertEqual(self.ok(sessions_since_last_promotion=ap.RATE_LIMIT_SESSIONS - 1).action, "wait")
        self.assertEqual(self.ok(sessions_since_last_promotion=ap.RATE_LIMIT_SESSIONS).action, "promote")

    def test_veto_window(self):
        d = self.ok(sessions_since_proposal=ap.VETO_SESSIONS - 1)
        self.assertEqual(d.action, "wait")
        self.assertIn("veto", d.reason)
        self.assertEqual(self.ok(sessions_since_proposal=ap.VETO_SESSIONS).action, "promote")

    def test_numbers_are_the_approved_ones(self):
        # the owner approved these on 2026-12-01; change them here and in docs/pipeline.md together
        self.assertEqual((ap.VETO_SESSIONS, ap.RATE_LIMIT_SESSIONS, ap.ROLLBACK_LOCKOUT_SESSIONS, ap.WATCH_SESSIONS, ap.ROLLBACK_PNL_PCT, ap.ROLLBACK_COOLDOWN_DAYS),
                         (2, 10, 20, 10, 0.03, 90))


class RollbackNeeded(unittest.TestCase):
    def test_outside_the_window_never_rolls_back(self):
        self.assertFalse(ap.rollback_needed(pnl_since=-9999, capital=10000, sessions_since=0, parity=None)[0])
        self.assertFalse(ap.rollback_needed(pnl_since=-9999, capital=10000, sessions_since=ap.WATCH_SESSIONS + 1, parity=None)[0])

    def test_pnl_floor(self):
        self.assertFalse(ap.rollback_needed(pnl_since=-300, capital=10000, sessions_since=3, parity=None)[0], "exactly the floor is not below it")
        need, why = ap.rollback_needed(pnl_since=-300.01, capital=10000, sessions_since=3, parity=None)
        self.assertTrue(need)
        self.assertIn("-300", why)

    def test_parity_only_after_min_sessions_and_only_on_count(self):
        bad = {"count_ok": False, "count_detail": "shadow 2 vs replay 9 (78 % apart)", "bps_ok": True}
        self.assertFalse(ap.rollback_needed(pnl_since=0, capital=10000, sessions_since=ap.PARITY_MIN_SESSIONS - 1, parity=bad)[0])
        self.assertTrue(ap.rollback_needed(pnl_since=0, capital=10000, sessions_since=ap.PARITY_MIN_SESSIONS, parity=bad)[0])
        bps_only = {"count_ok": True, "bps_ok": False, "count_detail": "shadow 9 vs replay 9 (0 % apart)"}
        self.assertFalse(ap.rollback_needed(pnl_since=0, capital=10000, sessions_since=8, parity=bps_only)[0], "real fills differ in bps from the replay; only the count decides")


if __name__ == "__main__":
    unittest.main()
