# research/tom — turn-of-month session-2 long (RQ-11)

**what** long SPY/QQQ/IWM on the 2nd NYSE session of each month, enter on the first bar (09:30–10:30 window), hold to 15:55 ET. pretest c11_tom_day_of_cycle k=2: SPY PF 1.77 5/5, QQQ PF 1.73 4/5 (open→close, no stops).
**how** `tom_long.patch.json` on row 12: `event_calendar` indicator `tom_day2` (weight 0; −1 on a listed date) gates a new `entry_window` (`indicator_max tom_day2 ≤ 0`) with `exit_overrides` force_exit_by 15:55, max_hold_ms 6.5 h, score_exit_threshold −2 (never). disabled: both short windows, both 1m-noise reject gates, `breakeven`, and `trailing_stop_atr` (it stopped all three 2026-10-02 trades out by 14:12, which is not the tested rule). kept: `hard_stop` 2.5 % as the disaster stop. session no_new_entries_after 10:30, force_exit_by 15:55.
**dates** `python3 research/tom/dates.py --write-patch` regenerates the 60 dates (2022-01..2026-12) from data/bars/SPY.csv sessions (calendar fallback after the cache's last day; holiday list only through 2026).
**run (one day)** `./target/release/backtest --date 2026-10-02 --lookback-days 8 --capital 10000 --slippage-bps 3.0 --half-spread 0.005 --sizing-fraction 0.36 --max-position-pct 0.36 --bars-dir data/bars_iex --cross-index SPY --cross-lag 1 --output-trades-csv --patch-json research/tom/tom_long.patch.json`
**5y** propose as a config candidate with gate `standalone-strategy` (own tickers, different edge); ~180 trades/5y clears its ≥150 floor only barely. IWM's IEX cache ends 2026-10-13 (covers every 2022-01..2026-10 date; top it up before a sweep reaches later dates).

## status 2026-11-29 — closed negative in-engine; forward test optional

- the lab's **tom-event desk already ran this rule in the engine on 2026-11-01** (`research/lab/desks/tom-event.md`; REPORT.md "closes RQ-11 negative in-engine"). the pretest reproduces (SPY +18.5 bps / 42 train days / PF 1.74), but session 2 is the **best of 25 session-of-month slots** (z +1.92 where the expected maximum of 25 noise draws is 1.97), the neighbours k=1 and k=3 are negative, and the shifted-calendar control k=5 is +24.5 bps / PF 1.44 — not the flat twin the pretest protocol requires. the queue entry stayed at "proposed" by mistake until 2026-11-29.
- 2026-11-29 re-check on the human's request, SPY alone, train only (`research/lab/specs/tom-event/b_spy_k2.json`, `b_spy_k2_quarter.json`, event-days runner, ledger lines):

| cell | P&L / trades / PF | sign-flip p | PF ci90 | years 22 / 23 / 24 / 25h1 |
|---|---|---|---|---|
| SPY, session 2, every month | +259 / 42 / 1.72 | 0.094 | [0.91, 4.12] | 1.70 / 0.92 / 1.76 / 7.67 (6 trades) |
| SPY, session 2, Jan/Apr/Jul/Oct (pretest c16) | +156 / 14 / 2.84 | 0.074 | [0.84, 15.1] | 10.6 / 0.13 / 2.69 / 99 (2 trades) |

  both intervals include PF 1. RQ-11's accept rule (PF > 1.3 and ≥ 4/5 years) is 3 of 4 on train and the fifth year is holdout.
- **holdout not revealed, deliberately:** the pretest cells that selected k=2 (c11, c15, c16, c19) were computed on 2022-01 → 2026-10, so the holdout months already informed the rule; a reveal would re-measure the selection, and the desk wrote before any reveal that a PF 1.2–1.8 print there would not be evidence.
- **the only clean test left is forward.** one observation per month on the second NYSE session (next: **2026-12-02**; 11-30 is the last session of November and does not fire). hosting it as a human shadow book costs one of 12 slots and nothing else. the human creates it (two statements; `materialize.py` inserts the config row from the lab's exact patch on row 12 — row 12's own sizing applies: `sizing_fixed` 0.30, `max_position_pct` 0.30; the book's ticker set limits it to SPY):

```
python3 scripts/pipeline/materialize.py --base 12 --patch research/lab/patches/tom-event/b_spy_k2.json   # prints the new config_versions id
./scripts/psql.sh -c "INSERT INTO books (name, role, config_version_id, tickers, capital, enabled, purpose, candidate_id, created_by) VALUES ('shadow:tom-spy', 'shadow', <new id>, ARRAY['SPY'], NULL, true, 'human shadow 2026-11-29: turn-of-month session-2 long on SPY, forward observation of RQ-11 (research/tom/README.md)', NULL, 'human');"
```

  the trader hosts it at the next 06:10 start. judge it after ≥ 12 months (12 observations) or not at all; nothing shorter can move the verdict. the calendar list ends 2026-12 — run `python3 research/tom/dates.py --write-patch` and re-materialize before January if the book stays.
