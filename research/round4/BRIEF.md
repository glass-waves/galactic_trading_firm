# research round 4 — second books beyond intraday-on-four-names (2026-12-05)

owner's scope: (1) intraday ideas on index / ETF instruments; (2) overnight holds of 1–10 days (PEAD hold-10, a
close-to-close turn-of-month book, …); (3) new data feeds (closing-auction imbalance, options open interest) —
costed and ranked even if they need a subscription. nothing goes live; no subscription is bought; this round only
ranks. every candidate is reported with: expected extra trades a month, the evidence behind the mechanism, build cost,
correlation with row 25, and what would have to change in the gate or the risk rules for an overnight book.

## rules every desk follows (the plan's guardrails: `docs/plans/2026-12-05_strategy_web.md` §4–5)

- **windows.** decisions on `train` = 2022-01-03 → 2025-06-30 only. **never read data after 2025-06-30** for any
  decision (truncate every series; the daily cache runs to 2026-10 and the 1m caches to today — cut them). the holdout
  (2025-07-01 → 2026-10-30) is single-use and belongs to the lab's pre-declared reveal, not to this round.
- **the gated number is 2023-01-01 → 2025-06-30** ("from 2023"); 2022 is reported in its own column, never gated.
- **costs.** house: 3 bps of notional + $0.005 per share, **per side**. report PF at house costs and at **2× costs**
  (6 bps + $0.01 per side, same trades re-priced). an overnight book also reports gap risk (worst overnight move hit)
  and, for shorts, notes borrow is not modelled.
- **the bar** (`scripts/pipeline/gates.py second_book`, applied to train here): own PF ≥ 1.3 from 2023; PF ≥ 1.0 at 2×
  costs; ≥ 2 of the 3 years 2023 / 2024 / 2025h1 positive, no year below −3 % of a 10k book (−300 at 10k); ≥ 100 trades
  from 2023 (or state the trades/month and how many years to reach 100 — a floor, never a target); the day bootstrap of
  the book's own daily P&L from 2023 > 0 at the one-sided 90 % level **Šidák-adjusted for the cells your desk scanned**;
  |daily corr with row 25| ≤ 0.5; pooled (row 25 + book, each on 10k) daily Sharpe ≥ row 25 alone and pooled max
  drawdown ≥ 1.10 × row 25's; ≤ 10 % of trades open within 5 min of a row-25 trade in the same symbol and direction.
  reuse the code: `scripts/pipeline/metrics.py second_book_from_rows(rows, base_rows, session_list)` takes trade rows
  (dicts with date, ticker, direction, entry_time ISO, entry_price, size, pnl) and `gates.second_book(m, baseline, cells_scanned)`
  prints the verdict. row 25's train trades: `research/lab/runs/base__row25.train.trades.csv` (row_type=trade rows).
  session list: the SPY dates in `data/bars_iex/SPY.csv` for the window.
- **cell counting.** every parameter set, instrument, hold length, filter you evaluate is a cell. keep a ledger line
  per cell in `research/round4/ledger.jsonl`: `{"desk","cell","instrument","window","n","pnl","pf","pf_2x","years":{},
  "corr_row25","trades_per_month","note"}`. the desk's Šidák n = its ledger count. subsets read from one simulation
  count as cells. a control (shifted calendar, random sessions, reverse side) is also a cell.
- **sizing.** one position = 10 % of a 10k book unless the mechanism needs otherwise (say so); whole shares; next-bar /
  next-session open fills; no look-ahead (a close-to-close rule enters at the close after the signal is known, or the
  next open — say which and why).
- **honesty.** random-session / shifted-calendar controls for every calendar or event cell; LOYO where the sample
  allows; name the paper or source for each mechanism and whether it was measured on this instrument class.
- **prior work — do not re-run what is dead** (`research/edge_matrix.md`, `docs/edge_catalog.md`, `research/pretest/results/summary.md`,
  `research/index_momentum/`, `research/swing/`, `research/lab/REPORT*.md`, `research/lab/ROUND3.md`): QQQ ORB, Gao
  first/last half-hour, hedging-demand last-30-min momentum, LETF close momentum (c13), gap fade on IDX/MEGA, FOMC
  drift, earnings-gap fade/continuation intraday, HKS periodicity, overnight-decile intraday lean, intraday turn-of-month
  day +2 (round 3), afternoon noise-band long (round 3), short-term reversal 1–5 d on the names, 20-day breakout.
  what prior work left open: PEAD hold-10 on the 59-name universe (`research/swing/2026-09-26_multiday_long_research.md`
  §a: PF 1.55 / 321 trades, 2022 flat, "parked, needs multi-day position support"); close-to-close turn-of-month
  (McConnell–Xu d−1 → d+3) never tested as an overnight book; the overnight-only drift (catalog #8, disputed);
  ETF VWAP reversion (#22 'plausible' on IDX); sector relative strength intraday (new).
- **engine reality for overnight books** (state it in your report): the trader flattens every book at `force_exit_by`
  and stops at 13:10 PT; the backtest replays one session at a time; `book_sessions`, the daily-loss breaker and the
  parity replay assume intraday. a multi-day book needs position persistence across the daily restart (the broker
  reconcile already adopts orphans), a multi-session backtest driver, gap-risk rules (overnight stop = next open),
  and a gate variant whose Sharpe / drawdown are close-to-close and whose 100-trade floor is restated for 5 trades a
  month. list which of these your candidate needs.
- **output.** `research/round4/<desk>.md` (≤ 2 pages: method, cells table, controls, the ranked candidates with the
  five required numbers, what the gate/risk rules would have to change, data needs + cost). code under
  `research/round4/<desk>/`. no commits, no pushes, no engine changes, no `scripts/lab` holdout runs, no DB writes.
