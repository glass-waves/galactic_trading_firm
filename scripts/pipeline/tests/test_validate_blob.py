"""inert-config lint: materialize.validate_blob (python mirror of types::config::validate),
validate_patch's base-aware checks, and pipeline.py propose's refusal."""
import argparse
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import materialize  # noqa: E402
import pipeline  # noqa: E402

# the same fixture the rust tests read (config row 25 verbatim)
ROW25 = json.loads((Path(__file__).resolve().parents[3] / "crates/types/src/fixtures/row25_config.json").read_text())


def rules(blob):
    return [w["rule"] for w in materialize.validate_blob(blob)]


def act(blob, iid):
    return next(a for a in blob["actions"] if a["instance_id"] == iid)


def clean():
    b = copy.deepcopy(ROW25)
    b["session"]["max_capital_deployed_pct"] = 1.0
    return b


class ValidateBlob(unittest.TestCase):
    def test_row25_warns_only_on_max_capital_deployed_pct(self):
        self.assertEqual(rules(ROW25), ["inert_max_capital_deployed_pct"])
        self.assertEqual(rules(clean()), [])

    def test_sizing_fraction_override(self):
        b = clean()
        b["ticker_overrides"] = {"NVDA": {"sizing_fraction": 0.2}}
        self.assertEqual(rules(b), ["inert_sizing_fraction_override"])
        act(b, "sizing_tiered_vpin")["enabled"] = False
        act(b, "sizing_fixed")["enabled"] = True
        self.assertEqual(rules(b), [])
        act(b, "sizing_fixed")["enabled"] = False
        self.assertEqual(rules(b), ["inert_sizing_fraction_override"])

    def test_stacked_sizing_last_by_priority_then_config_order(self):
        b = clean()
        act(b, "sizing_fixed")["enabled"] = True
        act(b, "sizing_fixed")["priority"] = 5
        w = materialize.validate_blob(b)
        self.assertEqual([x["rule"] for x in w], ["stacked_sizing"])
        self.assertIn("only the last (sizing_fixed)", w[0]["message"])
        b["ticker_overrides"] = {"NVDA": {"sizing_fraction": 0.2}}
        self.assertEqual(rules(b), ["stacked_sizing"])
        act(b, "sizing_fixed")["priority"] = 0
        self.assertEqual(rules(b), ["stacked_sizing", "inert_sizing_fraction_override"])

    def test_entry_threshold_override(self):
        b = clean()
        b["ticker_overrides"] = {"AAPL": {"entry_threshold": 0.4, "exit_threshold": -0.2}}
        self.assertEqual(rules(b), ["inert_entry_threshold_override"])
        b["actions"].append({"action_type": "score_threshold_entry", "instance_id": "entry_score", "phase": "Entry",
                             "enabled": True, "priority": 0, "params": {}})
        self.assertEqual(rules(b), [])

    def test_other_ticker_overrides(self):
        b = clean()
        b["ticker_overrides"] = {"MSFT": {"max_hold_ms": 1, "stop_loss_pct": 0.01, "atr_multiplier": 3.0,
                                          "indicator_weights": {"no_such_indicator": 0.5}}, "TSLA": {}}
        self.assertEqual(rules(b), ["inert_ticker_override", "inert_ticker_override"])
        for iid in ("max_hold", "hard_stop", "trailing_stop_atr"):
            act(b, iid)["enabled"] = False
        self.assertEqual(len(rules(b)), 5)

    def test_session_close_after_force_exit_by(self):
        b = clean()
        act(b, "exit_session")["params"]["force_exit_by"] = "15:58"
        self.assertEqual(rules(b), ["unreachable_session_close"])
        act(b, "exit_session")["params"]["force_exit_by"] = "15:55"
        self.assertEqual(rules(b), [])
        act(b, "exit_session")["params"]["force_exit_by"] = "15:58"
        act(b, "exit_session")["enabled"] = False
        self.assertEqual(rules(b), [])

    def test_window_force_exit(self):
        b = clean()
        act(b, "window_strong_core_stress")["params"]["exit_overrides"] = {"force_exit_by": "15:57"}
        w = materialize.validate_blob(b)
        self.assertEqual([x["rule"] for x in w], ["unreachable_window_force_exit"])
        self.assertIn("session_close exit_session", w[0]["message"])
        act(b, "exit_session")["enabled"] = False
        self.assertEqual(rules(b), [])
        act(b, "window_strong_core_stress")["params"]["exit_overrides"] = {"force_exit_by": "15:58"}
        self.assertEqual(rules(b), ["unreachable_window_force_exit"])


class ValidatePatchAgainstBase(unittest.TestCase):
    def test_disable_must_match_an_action(self):
        self.assertEqual(materialize.validate_patch({"disable": ["sizing_fixed"]}, ROW25), [])
        p = materialize.validate_patch({"disable": ["nope"]}, ROW25)
        self.assertEqual(len(p), 1)
        self.assertIn("'nope' matches no action", p[0])
        ind = ROW25["indicators"][0]["instance_id"]
        p = materialize.validate_patch({"disable": [ind]}, ROW25)
        self.assertIn("it is an indicator", p[0])

    def test_type_collision(self):
        same = copy.deepcopy(act(ROW25, "hard_stop"))
        same["params"] = {"stop_loss_pct": 0.01}
        self.assertEqual(materialize.validate_patch({"actions": [same]}, ROW25), [])
        other = dict(same, action_type="atr_trailing_stop")
        p = materialize.validate_patch({"actions": [other]}, ROW25)
        self.assertEqual(len(p), 1)
        self.assertIn("is a fixed_pct_stop in the base", p[0])
        ind = copy.deepcopy(ROW25["indicators"][0])
        ind["indicator_type"] = "some_other_type"
        self.assertEqual(len(materialize.validate_patch({"indicators": [ind]}, ROW25)), 1)

    def test_without_base_unchanged(self):
        self.assertEqual(materialize.validate_patch({"disable": ["nope"]}), [])


class ProposeRefusesInert(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.enterContext(mock.patch.object(pipeline, "promoted_row", return_value={"id": 25, "config_blob": copy.deepcopy(ROW25)}))
        self.enterContext(mock.patch.object(pipeline, "actor_for", return_value="test"))
        self.q = self.enterContext(mock.patch.object(pipeline.db, "query", return_value=[]))
        self.enterContext(mock.patch.object(pipeline.db, "query_one", return_value=None))
        self.ex = self.enterContext(mock.patch.object(pipeline.db, "execute", return_value="77\n"))

    def args(self, patch, **kw):
        f = self.tmp / "p.json"
        f.write_text(json.dumps(patch))
        ns = dict(name="t", kind="config", ticker=None, patch=[str(f)], tickers=None, gate="volume-config", base=None,
                  notes=None, source="human", force=False, allow_inert=False, cells_scanned=None, study=None, loyo=None)
        ns.update(kw)
        return argparse.Namespace(**ns)

    def test_inert_patch_refused_exit_2(self):
        a = self.args({"actions": [dict(act(ROW25, "sizing_fixed"), enabled=True)]})
        self.assertEqual(self._run(a), 2)
        self.ex.assert_not_called()

    def test_inert_patch_allowed_with_flag(self):
        a = self.args({"actions": [dict(act(ROW25, "sizing_fixed"), enabled=True)]}, allow_inert=True)
        self.assertEqual(self._run(a), 0)
        self.ex.assert_called_once()

    def test_inherited_warning_does_not_refuse(self):
        # row 25's own max_capital_deployed_pct warning is not the patch's doing
        a = self.args({"session": {"entry_cooldown_ms": 60000}})
        self.assertEqual(self._run(a), 0)

    def test_unmatched_disable_refused(self):
        self.assertEqual(self._run(self.args({"disable": ["no_such_action"]})), 2)
        self.ex.assert_not_called()

    def _run(self, a):
        try:
            return pipeline.cmd_propose(a)
        except (pipeline.PipelineError, materialize.PatchError):
            return 2


if __name__ == "__main__":
    unittest.main()
