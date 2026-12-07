import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gates  # noqa: E402
import metrics  # noqa: E402


def t(date, ticker, direction, hhmm, pnl, price=100.0, size=10.0):
    return {"row_type": "trade", "date": date, "year": date[:4], "ticker": ticker, "direction": direction,
            "entry_time": f"{date}T{hhmm}:00+00:00", "exit_time": f"{date}T20:55:00+00:00",
            "entry_price": price, "size": size, "pnl": float(pnl)}


def sessions(years=("2022", "2023", "2024", "2025", "2026"), per_year=12):
    # one "session" per month keeps the fixtures small
    return [f"{y}-{m:02d}-15" for y in years for m in range(1, per_year + 1)]


class SecondBookFromRows(unittest.TestCase):
    def setUp(self):
        self.days = sessions()
        # live book: +30 on the first of every month-session, every year
        self.base = [t(d, "NVDA", "short", "14:35", 30.0) for d in self.days]

    def test_2022_is_excluded_from_the_gated_record(self):
        rows = [t(d, "QQQ", "long", "18:00", 500.0) for d in self.days if d.startswith("2022")] + \
               [t(d, "QQQ", "long", "18:00", -5.0) for d in self.days if not d.startswith("2022")]
        sb = metrics.second_book_from_rows(rows, self.base, self.days)
        self.assertEqual(sb["own"]["n"], 48)
        self.assertLess(sb["own"]["pnl"], 0)
        self.assertEqual(sb["full_record"]["n"], 60)
        self.assertEqual(sorted(sb["years"]), ["2023", "2024", "2025", "2026"])

    def test_double_costs_reprice_the_same_trades(self):
        rows = [t("2024-01-15", "QQQ", "long", "18:00", 10.0, price=400.0, size=10.0)]
        pnl2 = metrics.pnl_at_double_costs(rows)[0]
        # 2 sides × 3 bps × 4000 notional = 2.40, plus 2 sides × 0.005 × 10 shares = 0.10
        self.assertAlmostEqual(pnl2, 10.0 - 2.40 - 0.10, places=6)

    def test_overlap_is_same_symbol_direction_within_five_minutes(self):
        rows = [t("2024-01-15", "NVDA", "short", "14:37", 1.0),   # 2 min after the live short → overlap
                t("2024-01-15", "NVDA", "long", "14:37", 1.0),    # opposite direction → not
                t("2024-01-15", "AAPL", "short", "14:37", 1.0),   # other symbol → not
                t("2024-02-15", "NVDA", "short", "14:41", 1.0)]   # 6 min → not
        ov = metrics.overlap_share(rows, self.base)
        self.assertEqual((ov["overlapping"], ov["n"], ov["share"]), (1, 4, 0.25))

    def test_uncorrelated_book_raises_pooled_sharpe_and_is_flagged_correlated_when_it_mirrors(self):
        alt = [t(d, "QQQ", "long", "18:00", 30.0 if i % 2 else -10.0) for i, d in enumerate(self.days)]
        sb = metrics.second_book_from_rows(alt, self.base, self.days)
        self.assertAlmostEqual(sb["daily_corr"], 0.0, places=6, msg="live book is constant → corr undefined → 0")
        mirror = [t(d, "QQQ", "long", "18:00", 30.0) for d in self.days]
        base_var = [t(d, "NVDA", "short", "14:35", 30.0 if i % 2 else -10.0) for i, d in enumerate(self.days)]
        mirror_var = [t(d, "QQQ", "long", "18:00", 30.0 if i % 2 else -10.0) for i, d in enumerate(self.days)]
        sb2 = metrics.second_book_from_rows(mirror_var, base_var, self.days)
        self.assertGreater(sb2["daily_corr"], 0.99)
        self.assertAlmostEqual(sb2["pooled_sharpe"], sb2["live_sharpe"], places=3, msg="a perfect mirror leaves Sharpe unchanged")
        self.assertEqual(metrics.overlap_share(mirror, self.base)["overlapping"], 0)

    def test_own_bootstrap_lower_bound_is_positive_only_for_a_consistent_edge(self):
        steady = {d: 5.0 for d in self.days}
        ob = metrics.own_pnl_bootstrap(steady, n=500)
        self.assertGreater(min(v for _, v in ob["quantiles"]), 0)
        self.assertEqual(ob["p_le_0"], 0.0)
        noisy = {d: (200.0 if i == 0 else -2.0) for i, d in enumerate(self.days)}
        ob2 = metrics.own_pnl_bootstrap(noisy, n=500)
        self.assertLess(dict((p, v) for p, v in ob2["quantiles"])[0.05], 0, "one big day does not survive the bootstrap")


def sb_metrics(**kw):
    base = {"start_year": "2023", "n_sessions": 1000, "capital": 10000.0,
            "own": {"pnl": 900.0, "n": 120, "pf": 1.45, "dd": -200.0},
            "years": {}, "years_positive": 3, "n_years": 4, "min_year_pnl": -50.0, "trades_per_month": 2.5,
            "pf_2x_costs": 1.15, "pnl_2x_costs": 400.0,
            "own_bootstrap": {"n_days": 1000, "pnl": 900.0, "p_le_0": 0.01,
                              "quantiles": [[q, (120.0 if q < 0.5 else 1500.0)] for q in metrics.PAIRED_QUANTILES]},
            "daily_corr": 0.05, "live_sharpe": 1.9, "pooled_sharpe": 2.0, "live_dd": -300.0, "pooled_dd": -310.0,
            "live_daily_sd": 30.0, "cand_daily_sd": 30.0, "vol_scale": 1.0, "vol_matched_fraction": 0.36,
            "pooled_sharpe_matched": 2.0, "pooled_dd_matched": -310.0,
            "overlap": {"overlapping": 2, "n": 120, "share": 0.0167}, "ex_best_year": None, "baseline_tag": "live_25"}
    base.update(kw)
    return {"pf": 1.5, "n": 150, "years": {"2022": {"pnl": 100.0}}, "second_book": base}


class VolMatchedSizing(unittest.TestCase):
    """standing rule 2026-12-06: the pooled checks size the candidate to the live book's daily sd (cap 0.36)."""

    def test_high_vol_uncorrelated_book_is_scaled_down_and_trades_are_untouched(self):
        days = [f"2024-{m:02d}-15" for m in range(1, 13)] + [f"2025-{m:02d}-15" for m in range(1, 7)]
        live = [t(d, "NVDA", "short", "14:35", 20.0 if i % 2 else -10.0) for i, d in enumerate(days)]
        big = [t(d, "QQQ", "long", "18:00", 120.0 if i % 3 else -90.0) for i, d in enumerate(days)]   # 6x the live book's swings
        sb = metrics.second_book_from_rows(big, live, days)
        self.assertLess(sb["vol_scale"], 0.5)
        self.assertAlmostEqual(sb["vol_matched_fraction"], 0.36 * sb["vol_scale"], places=3)
        self.assertEqual(sb["own"]["n"], len(big), "sizing never changes the trade record")
        self.assertGreaterEqual(sb["pooled_dd_matched"], sb["pooled_dd"], "matched size cannot deepen the pooled drawdown")
        quiet = [t(d, "QQQ", "long", "18:00", 2.0 if i % 3 else -1.0) for i, d in enumerate(days)]
        sb2 = metrics.second_book_from_rows(quiet, live, days)
        self.assertEqual(sb2["vol_scale"], 1.0, "a calmer book is never scaled up past 36 %")

    def test_gate_uses_the_matched_line(self):
        m = sb_metrics(pooled_sharpe=1.5, pooled_sharpe_matched=2.1, pooled_dd=-500.0, pooled_dd_matched=-305.0, vol_matched_fraction=0.15)
        r = gates.second_book(m, baseline={"pf": 1.8}, cells_scanned=1)
        self.assertTrue(r["pass"], gates.failed_names(r))


class SecondBookGate(unittest.TestCase):
    def test_passes_when_every_check_holds(self):
        r = gates.second_book(sb_metrics(), baseline={"pf": 1.8}, cells_scanned=4)
        self.assertTrue(r["pass"], gates.failed_names(r))

    def test_each_check_fails_on_its_own(self):
        cases = {
            "own_pf_from_2023": dict(own={"pnl": 300.0, "n": 120, "pf": 1.29, "dd": -200.0}),
            "own_pf_2x_costs": dict(pf_2x_costs=0.99),
            "years_positive_from_2023": dict(years_positive=2),
            "worst_year_from_2023": dict(min_year_pnl=-301.0),
            "trades_from_2023": dict(own={"pnl": 900.0, "n": 99, "pf": 1.45, "dd": -200.0}),
            "daily_corr_with_live": dict(daily_corr=0.51),
            "pooled_sharpe_not_lower": dict(pooled_sharpe=1.89, pooled_sharpe_matched=1.89),
            "pooled_max_dd": dict(pooled_dd=-331.0, pooled_dd_matched=-331.0),
            "overlap_with_live": dict(overlap={"overlapping": 13, "n": 120, "share": 0.1083}),
        }
        for name, kw in cases.items():
            r = gates.second_book(sb_metrics(**kw), baseline={"pf": 1.8}, cells_scanned=1)
            self.assertEqual(gates.failed_names(r), [name], name)

    def test_sidak_moves_the_edge_bound_with_cells_scanned(self):
        # lower quantiles: 0.001..0.02 negative, 0.05 and up positive → passes at 1 cell (10 %), fails at many cells
        qs = [[q, (-5.0 if q < 0.05 else 50.0)] for q in metrics.PAIRED_QUANTILES]
        ok = gates.second_book(sb_metrics(own_bootstrap={"n_days": 1000, "pnl": 900.0, "p_le_0": 0.03, "quantiles": qs}), {"pf": 1.8}, cells_scanned=1)
        bad = gates.second_book(sb_metrics(own_bootstrap={"n_days": 1000, "pnl": 900.0, "p_le_0": 0.03, "quantiles": qs}), {"pf": 1.8}, cells_scanned=20)
        self.assertTrue(ok["pass"], gates.failed_names(ok))
        self.assertEqual(gates.failed_names(bad), ["own_pnl_lower_bound"])

    def test_needs_baseline_and_metrics(self):
        self.assertFalse(gates.second_book(sb_metrics(), baseline=None)["pass"])
        self.assertFalse(gates.second_book({"pf": 1.5}, baseline={"pf": 1.8})["pass"])
        self.assertEqual(gates.resolve("second-book", "config"), "second-book")
        self.assertIn("second-book", gates.NEEDS_BASELINE)


if __name__ == "__main__":
    unittest.main()
