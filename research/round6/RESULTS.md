# round 6 — results, expectations next to actuals (2026-12-06 night; R6-1 pending)

owner: "Run it, sizing rule too" (relayed). research only; nothing live; no book enabled; the carried-book drawdown rule and the
paper lane stay his. programme count after this round's cells: **135** (c29 adds 1; R6-1 is a replication at its own alpha).

## R6-0 — PEAD fresh-50 replication: **skipped**, `SEC_USER_AGENT` is not in the env file (checked 2026-12-06 19:50 PT). the spec,
universe and bars are ready (`research/round5/r5_1/`); it runs the day the line exists.

## standing sizing rule — implemented (gate change, owner-approved)
`metrics.second_book_from_rows` now reports `vol_matched_fraction = 0.36 × (live daily sd ÷ candidate daily sd)`, capped at 0.36,
from the window's own series, and `gates.second_book` runs the pooled Sharpe / drawdown checks on the candidate scaled to that
size (the 36 % line stays in the check text). trades, PF, bps, years, correlation and overlap are untouched by construction (test
`VolMatchedSizing`). 233 pipeline tests green.

## R6-4 — the R5 ORB book re-scored at the matched size (existing runs; no new look)

| window | matched fraction | pooled Sharpe (matched) vs live | pooled dd (matched) vs floor | other fails |
|---|---|---|---|---|
| train | **0.157** (candidate sd 63.3 vs row 25's 27.7) | 1.67 vs 1.68 — **misses by 0.02** (at 36 %: 1.33) | −302 vs −262 — fails (at 36 %: −648) | PF 1.24 < 1.3; Šidák bound |
| holdout (spent) | 0.171 (46.0 vs 21.9) | **1.97 vs 1.94 — passes** (at 36 %: 1.64) | −393 vs −146 — fails (at 36 %: −690) | PF 1.276 < 1.3; Šidák bound |

reading: at the matched size the book is Sharpe-neutral to slightly positive for the portfolio, as the informational
number predicted, and the drawdown rule still bites because row 25's own drawdown is tiny (−133 to −238 on 10k). the
book's status does not change: real, thin, not strong by the bar.

## R6-2 — the close-based stop, quantified from the two existing runs (0 cells)

| | engine (train, 413 trades) | pretest cap-3 (379) |
|---|---|---|
| stopped trades | 114, −8,648 (mean −75.9) | 87, −6,624 (mean −76.1) |
| held to the close | 299, +11,237 | 292, +11,238 approx. (uncapped 315, +11,638) |
| slip past the range level on stopped trades | median **−13.1 bps**, mean −17.3 (105 matched in consistent price units) | 0 by construction (fills at the level) |
| counterfactual: engine stops filled at the level | **+620 on the stopped trades → PF 1.24 → 1.32, +2,589 → +3,209** | — |

so the close-based stop explains **most of the gap** to the pretest's PF 1.36: about three quarters of it is the 13-bps slip
past the level on 105 stops, the rest is the engine's slightly larger trade count. a resting **stop order at the broker**
would recover roughly +600 over 3.5 years on this book (≈ 25 % of its P&L), minus the few bps a real stop fill slips — a
live-path feature (`AlpacaBroker` has no stop orders; limit at the signal only) of 2–3 days plus a stop-fill model in the
backtest and a reconcile case. pushback stands: not a research cell; a cost item that becomes worth paying only if the book
enters the paper lane. the pretest's intrabar fill at the exact level is itself optimistic.

## R6-3 — range-gated ORB on SPY / QQQ / IWM (pretest c29): **dead**, as expected

| instrument | n | trades/mo | net bps | PF | years |
|---|---|---|---|---|---|
| SPY | 41 | 1.0 | −3.4 | 0.89 | 1 of 4 |
| QQQ | 37 | 0.9 | +29.6 | 1.66 | 3 of 4 (ex-top-3 −275) |
| IWM | 42 | 1.0 | +11.2 | 1.24 | 3 of 4 |

an ETF's opening range is rarely twice its own median (one signal a month), and the QQQ number is three trades.

## R6-1 — ORB on 15 fresh liquid names: in flight (bars fetched for 2022-01 → 2025-06-30 only; lab on train). result appended below when done.
