# R5 engine study — stocks-in-play ORB on the nine mega caps (pre-registered 2026-12-06, before the lab run)

owner's go (relayed, with the question quoted): add the relative-range indicator, run the pre-registered lab study on
the train window, then exactly one holdout look. nothing live; no book enabled; the gate-rule and PEAD paper items stay his.

## what was built (commit follows this file)
- `opening_range_relative` indicator (`crates/indicators/src/custom/session_signals.rs`): today's first-5-minute range as
  a fraction of the open vs the median of the previous 20 sessions' (≥ 15) read from the 1-minute window; score 1.0 at
  ratio ≥ 2 (`scale` 2).
- `opening_range_stop` exit action: long exits when the last close is below today's opening-range low, short above the high.
- `session.max_candle_window`: the 1-minute window each engine keeps (default 200), honoured by the trader's per-book
  builder and the backtest's aggregator, so a 20-session lookback is visible to both. the pretest's intrabar stop
  (low ≤ stop) becomes a close-based stop here; entries are the open of the bar after the first close beyond the range
  (the pretest did the same); fills are next-bar-open + 3 bps + $0.005 as in every lab cell.

## the book, fixed before the run (the relay's pushback: universe and sizing stated up front, judged only on that)
- **universe:** AAPL AMD AMZN AVGO META MSFT NFLX NVDA TSLA — the nine IEX mega caps of pretest c27 (GOOGL has no IEX
  cache). the 42-name pool failed (PF 1.11) and is not the book.
- **sizing:** 36 % of a 10k book per position, **3 concurrent positions** (the replay enforces the cap since 2026-12-01);
  this is the "cap 3" row of RESULTS.md, not tuned to the drawdown.
- **rule:** `research/lab/patches/r5/orb_inplay_mega9.json` on row 12 with every row-12 window, stop and gate disabled:
  long when the 1-minute close is above the 5-minute opening range and the range is ≥ 2× the trailing-20 median; short
  mirrored; entries 09:35–10:30; stop at the range's far side; flat 15:55. warm-up 32 calendar days, 1m window 8,200.
- **spec:** `research/lab/specs/r5/orb_inplay_mega9.json`, lookback 32, `--sizing-fraction 0.36 --max-position-pct 0.36`.

## expectations, written before the run
- **train (2022-01-03 → 2025-06-30):** 250–330 trades (6–8 a month), PF 1.25–1.40 at house costs, every calendar year
  positive with 2025h1 the weakest; about 10–20 % fewer trades than the pretest's cap-3 row (379) because the engine's
  entry needs a 1-minute *close* beyond the range inside the window and the stop is close-based.
- **second-book gate** against `base/row25` on train, `cells_scanned` **134** (133 + this cell): expected to pass PF, 2×
  costs, years, trades, correlation (≈ 0.05), overlap (≈ 2 %), pooled Sharpe; expected to **fail** the Šidák own-P&L bound
  and the pooled-drawdown rule, exactly as the pretest did — those two checks are the owner's held decisions.
- **holdout (2025-07-01 → 2026-10-30), one look, after the train result is written down:** PF ≥ 1.2 and positive P&L on
  ≥ 100 trades is what "the edge is still there" looks like; PF < 1.0 closes it. the holdout has never been read for an
  ORB cell (c04 and c22–c28 all ran on train only), so this look is clean.

## what a pass changes
nothing live. it makes the ORB-in-play book the second candidate (with PEAD) for the paper lane the owner is deciding on,
and the first intraday one — it needs no engine change beyond this commit, runs on the IEX feed the trader already has,
and would be a `books` row with `warmup_days 32`, `max_candle_window 8200`, its own nine tickers and 3 slots.
