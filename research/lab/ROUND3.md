# lab round 3 — second-book holdout reveal (pre-declared 2026-12-05, before any holdout run)

plan: `docs/plans/2026-12-05_strategy_web.md` option A. two existing second-book candidates, both at their native
22-day warm-up (the trader now warms each book with its own slice, commit 81bd422), get **one** holdout look each.
nothing is tuned; the specs are frozen as they were written on 2026-11-01 (sha1 prefixes below). the row-25 base is
re-read on the same window for the correlation and pooled columns — it was revealed in round 2, this is not a new look.

| cell | spec (frozen) | train record (2026-11-01, lookback 22) | expectation written before the reveal |
|---|---|---|---|
| A afternoon long, four names | `long-2026/r3_q1_vpin.json` + patch (sha1 aa60697cc6,926455b2a6) | +1,360 / 159 / PF 1.66, dd −287, 22 +426 · 23 +173 · 24 +101 · 25h1 +660; daily corr with v18 0.00 | ~3 trades/month → ≈ 45 trades on the 16-month holdout. honest prior PF 1.0–1.3: round 1's record leaned on 2022 and 2025h1 (April 2025 carried the 8-day version). a PF ≥ 1.3 on ≥ 40 trades with corr ≤ 0.3 would be real news; a loss would close it. |
| B QQQ afternoon noise-band long (row 23) | `meta/qqq_noise_pm_dm07.json` (sha1 3f5945609d) | +982 / 229 / PF 1.51, ex-best-year PF 1.42 | ~6 trades/month → ≈ 90 trades. prior PF 1.1–1.4; live shadow since 10-23 is +30 on 12 trades at the 30-day warm-up. |

## tests (the plan's second-book gate, applied to the holdout window 2025-07-01 → 2026-10-30; house costs 3 bps + $0.005)

1. PF after costs ≥ 1.3 on the holdout (the whole window is post-2023, so this is the "from 2023" test on fresh data);
2. survives 2× costs: PF ≥ 1.0 after subtracting another 3 bps × notional × 2 sides + $0.005 × shares × 2 per trade
   (computed from the trade rows — costs change P&L, not decisions);
3. per-year: 2025h2 and 2026 both positive; no half-year below −3 % of the 10k book (−300);
4. power floor: ≥ 40 trades (A) / ≥ 60 (B) on the window — below it the verdict is "undecided", not "pass";
5. portfolio: daily corr with `base/row25` on the same sessions ≤ 0.5 (reported; > 0.5 = not a new strategy); pooled
   (row 25 + candidate, each on its 10k) daily Sharpe not lower than row 25 alone and max drawdown not worse than
   row 25's − 10 %;
6. not a split: ≤ 10 % of the candidate's trades open within 5 minutes and in the same direction as a row-25 trade on
   the same symbol (A shares the four names; B is on QQQ, so 0 by construction).

a cell that passes 1–6 is proposed to the pipeline as a `standalone-strategy` candidate with `--cells-scanned 2`
(this round) and hosted as a shadow at its own warm-up; a fail closes it (no re-parameterisation after this look).
