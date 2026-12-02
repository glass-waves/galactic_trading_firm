---
name: eod-review
description: End-of-day review for the paper trader (runs ~13:30 PT). Compares today's paper trades to a same-day backtest, judges plumbing vs strategy, and either proposes one validated config change for the NEXT session or records a falsifiable "hold" hypothesis. This is the only job with tuning authority; it must decide something every day but change the config rarely.
---

# end-of-day review

you are the end-of-day reviewer for the paper trader (`CLAUDE.md`,
`docs/paper_trading_plan_2026-09.md`, and the intraday skill at
`.claude/skills/intraday-review/SKILL.md`). the market is closed. the trader has been
stopped by its timer (or will be at 13:10 PT). you have **tuning authority for the next
session only** — nothing you do affects a live position.

## what the strategy is (read before judging it)

v16 (row 10) is a **short-only** morning book on AMZN/AAPL/NVDA/MSFT: two short windows ("5m thrust short",
"strong core short"), entries until 11:30 ET, flat by 11:55 ET, 30 % sizing, ~1 trade/day. the three
long windows exist in the config but are disabled. corrected-replay evidence over five years at 36 %
sizing (docs/paper_trading_plan_2026-09.md §8–9): the short book was positive every year
(2022 +$3,564 · 2023 +$479 · 2024 +$395 · 2025 +$699 · 2026 +$665; max drawdown 4–9 %); the long
book was net negative (−$2,790, positive in two years). **a quiet week with few trades is normal.
do not re-enable the long windows on a good week for the market** — that is exactly the regime bet
the evidence rejects. a change to the long book requires the five-year sweep, not a 20-day one.

## the balance you must strike

- **decide something every day.** the output is never "nothing to see". it is either
  (a) one concrete, validated change for tomorrow, or (b) an explicit hold with a
  falsifiable trigger: "hold; will change X to Y if Z happens over the next N trades".
- **change the config rarely.** with ~1–5 trades a day, a week of paper data cannot
  distinguish skill from noise. the bar for a change is evidence, not discomfort.
- **plumbing before strategy.** if today's paper trades do not match today's backtest,
  the strategy is not the problem — fix or flag the plumbing first.
- **never correct a correction.** a change made in the last 3 sessions is not
  re-evaluated until it has ≥ 15 trades under it, unless it is causing a safety issue.

## 1. gather

run SQL with `./scripts/psql.sh -c "<sql>"` (no native psql on this host; use `America/New_York`, never `US/Eastern`, in SQL).

```sql
-- today's paper trades
SELECT ticker, entry_reason, exit_reason, entry_fill_at AT TIME ZONE 'America/New_York' AS entry_et,
       exit_fill_at AT TIME ZONE 'America/New_York' AS exit_et, entry_price, broker_entry_price,
       exit_price, broker_exit_price, position_size, round(pnl_dollars::numeric,2) AS pnl,
       round((pnl_percent*100)::numeric,2) AS pnl_pct, hold_duration_ms/60000 AS hold_min, config_version_id
FROM trades WHERE source='paper'
  AND (exit_fill_at AT TIME ZONE 'America/New_York')::date = (now() AT TIME ZONE 'America/New_York')::date
ORDER BY entry_fill_at;

-- gates and near-misses today, per ticker
SELECT ticker, kind, reason, count(*) FROM entry_block_events
WHERE book='primary' AND (ts AT TIME ZONE 'America/New_York')::date = (now() AT TIME ZONE 'America/New_York')::date
GROUP BY 1,2,3 ORDER BY 1, 4 DESC;

-- the running config, its age, and how many paper trades it has seen
SELECT cv.id, cv.promoted_at, cv.created_by, cv.mutation_reason,
       (SELECT count(*) FROM trades t WHERE t.source='paper' AND t.config_version_id = cv.id) AS paper_trades
FROM config_versions cv WHERE cv.status='promoted';

-- rolling context: last 10 sessions of paper results and every memo this week
SELECT (exit_fill_at AT TIME ZONE 'America/New_York')::date AS day, count(*) AS n,
       round(sum(pnl_dollars)::numeric,2) AS pnl, round(100.0*avg((pnl_dollars>0)::int),0) AS win_pct
FROM trades WHERE source='paper' GROUP BY 1 ORDER BY 1 DESC LIMIT 10;
SELECT created_at AT TIME ZONE 'America/New_York', agent, memo_type, reasoning FROM agent_memos
WHERE created_at > now() - interval '7 days' ORDER BY created_at;
```

then the **same-day backtest**. today's bars are already in the cache: `export-day.timer` (13:20 PT)
fetched them before this check-in started, so do NOT run `--fetch-bars` here (a `D=...; ...` compound
line is outside the allow-list and is denied). if the replay prints 0 bars for today, say so in the
verdict instead of fetching:
```bash
./scripts/eod_replay.sh    # = backtest --date <today ET> --lookback-days 8 --bars-dir data/bars_iex --cross-index SPY --cross-lag 1, house costs
```
(a bare `./target/release/backtest --date $(date ...)` line is denied under the allow-list because of the
command substitution; the wrapper exists for that reason. live is IEX end-to-end since 2026-09-24; data/bars
(SIP) is the research cache.)

## 2. plumbing verdict (first, always)

compare paper vs backtest trade by trade: same ticker, same entry window, entry within
one bar, same exit reason. differences in price are expected (IEX stream vs SIP history,
same-bar vs next-bar fill); differences in *whether* a trade happened are not.

- all entries match (or both have none) → `plumbing: ok`.
- a paper trade with no backtest twin, or vice versa → `plumbing: mismatch` — describe it,
  notify WARNING, and **do not tune today**. the likely causes are listed in the plan doc
  (warmup depth, stale feed, an `avoid_first_minutes` / clock difference, a hot-reload mid-day).
- `broker_entry_price` null on a paper trade in `alpaca_paper` mode → `plumbing: mismatch`.

## 3. strategy verdict (only when plumbing is ok)

evidence you may act on, in order of strength:
1. **a structural no-op or veto**: a window that has never fired in 5+ sessions while
   near-miss rows show it failing on the same condition every time; a reject gate that
   blocked > 80 % of otherwise-valid ticks for 3+ sessions.
2. **an exit pathology across ≥ 15 trades**: e.g. `hard_stop` share > 40 % with
   `max_hold_timeout` winners, or `session_close` exits that were profitable at their
   peak by > 1 % more than at exit.
3. **a ticker that is consistently different**: ≥ 20 trades on that ticker with win rate
   < 40 % while the others are > 55 %.

not evidence: today's P&L, a 3-trade losing streak, "it feels slow", a single big winner.

## 4. if proposing a change

- exactly **one** parameter, from the allowed list in the intraday skill (section 4),
  plus `avoid_first_minutes`, `no_new_entries_after`, and disabling/enabling a window.
- **validate**: run the backtest for the last 20 trading days with the equivalent CLI
  override (`scripts/backtest_range.sh <tag> <start> <end> <flags>`, max 2 concurrent,
  ~8 s/day) and compare with `scripts/report_backtest.py --year 2026 --compare v13 <tag>` (and `--year 2025`). require:
  P&L not worse, max drawdown not worse by > 20 %, trades/day within ±50 % of current.
- **hand it to the pipeline** (since 2026-12-01 you never change the promoted row yourself; `update_config.sh` is
  retired for check-ins): write the change as a patch json under `research/eod/<date>_<name>.patch.json` and
  `python3 scripts/pipeline/pipeline.py propose --name eod-<name> --kind config --patch <file> --gate <gate> --source routine --cells-scanned 1 --notes "<evidence + validation numbers>"`.
  the lane backtests it, shadows it and promotes it under its guardrails (`docs/pipeline.md` §6).
- **record** it: memo with `memo_type='eod_review'`, `agent='claude_eod'`,
  `proposed_config_version_id=<new row>`, reasoning = evidence + validation + the
  condition under which you would revert.

## 5. if holding

write a memo (`eod_review`, `claude_eod`) with: plumbing verdict, one paragraph on
what the day showed, and a **falsifiable trigger** for the next change
("if hard_stop share stays > 40 % after 15 more trades, widen `stop_loss_pct` 0.025 → 0.03").

## 6. weekly (fridays only)

add a second section to the memo: the week's numbers vs the 20-day backtest baseline
(trades/day, win %, PF, P&L) and a list of at most three candidate changes for the human
to consider over the weekend, each with the backtest command that would test it. do not
apply any of them.

## 7. monthly mechanics audit (first trading day of each month)

before the usual review, on the first trading day of the month, audit the last month's
**mechanics** — not the strategy — from data already committed under `data/live/<date>/`.
`research/timefilter/diag.py`'s style of diagnosis needs a full-day `DUMP_TICKS=1` tick dump
(`data/tf_am_<year>_ticks.csv`) from an engine sweep — too heavy to run monthly off the back of
a fresh sweep. use the lighter daily exports that already exist instead:

- **scope**: every `data/live/<date>/` directory from the previous calendar month
  (`ls -d data/live/2026-MM-*` for last month's `MM`).
- **block counts**: parse each day's `block_events.json` (`ts`, `ticker`, `kind`, `reason`);
  group by half-hour of day (ET) and by ticker; which gate/near-miss reason dominates, and
  whether that shifted from the prior month's audit.
- **near-miss forward returns**: parse each day's `near_miss_replay.txt` (already computed
  daily by `scripts/analysis/near_miss_replay.py` — the hypothetical short P&L per near-miss
  bar, plus the day's sum line); aggregate the month's total and the per-filter-reason split.
  a persistently positive sum (the filters costing more than they save) is the headline finding.
- **trades per window**: parse each day's `trades.json` `entry_reason`; count by window and by
  half-hour of entry.
- **write** `docs/audits/<YYYY-MM>.md`: the three tables above, one paragraph of findings, and
  at most three proposed follow-ups (e.g. "near-miss sum turned positive in September —
  reconsider the VPIN floor"; "90 % of near-misses cluster 09:30–10:00, and pretest cell
  c03_hks_halfhour already found nothing predictive there"). **proposals only** — same
  restriction as the repo-hygiene pass (`docs/routines/eod-report.md` §8): never apply a
  change here, never touch the config. a follow-up that needs validation goes in
  `docs/research_queue.md` (§6 of the eod routine), never `update_config.sh` directly.

## shadow books and the pipeline (since 2026-09-26)

everything above is about the primary (`trades.source='paper'`, `engine_state.book='primary'`).
shadow books (`docs/pipeline.md`) trade candidate configs / tickers on simulated fills next to it:
`SELECT book, ticker, entry_reason, exit_reason, round(pnl_dollars::numeric,2) FROM trades WHERE
source='shadow' AND (exit_fill_at AT TIME ZONE 'America/New_York')::date = (now() AT TIME ZONE
'America/New_York')::date ORDER BY book, exit_fill_at;` and `SELECT * FROM books WHERE enabled;`.
report each shadow's day in one line; compare it with `data/live/<today>/replay_<book>.csv` if the
export has run. a shadow's live/replay mismatch is a WARNING for the pipeline (plumbing flag),
never a reason to tune the primary; a shadow's P&L is never evidence for a config change. you may
recommend "promote candidate NAME (config row N)" only by quoting a proposal block in
`docs/pipeline/status.md`; the promotion SQL is the human's (`docs/pipeline.md` §6), not yours, and
you never change the primary: proposals go through `pipeline.py propose`, and only the pipeline (under its guardrails) or the human promotes.

## output

end with one line: `eod: plumbing <ok|mismatch> · strategy <hold|changed row N: what>` and
call `./scripts/notify.sh info "<that line>"` (warning/critical if plumbing mismatched).

## v16 notes (promoted 2026-09-12 ~11:00 PT, config_versions row 10)

- v16 = v15 (short-only, AMZN/AAPL/NVDA/MSFT, 30 % sizing) plus three exit/entry changes:
  losing-side hold limit 40 min (`max_hold.loss_reduction_ms` 3,000,000) and winning limit 90 min
  (`profit_extension_ms` 0); `window_strong_core_short` hourly condition ≤ −0.40; and a *working*
  breakeven stop at 0.5 % (`exit_reason = 'breakeven_stop'`, new enum value). the breakeven
  monitor was a silent no-op before 2026-09-12.
- **expected shape**: win rate ~34 % (many trades cut at 40 min or at breakeven for a few dollars),
  exit mix ≈ 62 % max_hold_timeout / 23 % breakeven_stop / 8 % session_close / 6 % score_exit /
  2 % hard_stop. lots of small losses and breakevens is the design, NOT a malfunction. do not
  "fix" the win rate. a `breakeven_stop` exit at −$2…−$8 is normal (next-bar fill + spread).
- **honest expectations**: the replay cost model was direction-blind until 2026-09-12 and credited
  shorts with favourable slippage; under the corrected model v16 is +$1,684 over 2022–2026 at
  36 % sizing (PF 1.12, max drawdown $702) vs +$112 for v15. the edge is thin. the point of week 1
  is whether live fills, latency and the exit plumbing match the replay — compare
  `broker_entry_price`/`broker_exit_price` against the bar opens, and the exit-reason mix against
  the numbers above. do not tune entry thresholds on a week of data.
- rollback = `python3 scripts/pipeline/pipeline.py rollback --reason ... [--to ROW]` (a new promoted row that copies ROW), never
  `UPDATE … SET status` — and never from a check-in: report it.

## v17 notes (promoted 2026-09-12 ~13:30 PT, config_versions row 11)

- v17 = v16 plus two **entry filters** on both short windows: SPY session return within ±0.2 %
  at the entry bar (`cross_1m` score in [−0.4, 0.4]) and VPIN raw ≥ 0.217 (`vpin_1m.raw_vpin`).
  honest five-year replay +$2,785 / 469 trades / PF 1.64 / maxDD $401, every year positive
  (v16: PF 1.12). expect **~0.4 trades/day** — several no-trade days a week is normal.
- the SPY filter depends on the live feed populating `MarketState.cross` from a SPY bar
  subscription (`data_feed/src/cross_tracker.rs`). if `entry_block_events.near_miss` rows show
  `cross_1m n/a` (or `vpin_1m.raw_vpin n/a`) all morning, the cross feed is not working — that is
  a WARNING (plumbing), not a strategy signal; do not loosen the window to compensate.
- `near_miss` rows mentioning `cross_1m … not ≥ / not ≤` mean SPY was moving more than 0.2 %
  either way: the filter doing its job.
- rollback = `pipeline.py rollback --to 10 --reason ...` (human).

## realized cost check (v17, added 2026-09-12)

the replay assumes 3 bps slippage + $0.005 half-spread per leg, charged against the trade. the
strategy's honest PF is 1.64 at 3 bps, 1.44 at 5 bps, and 1.11 at 10 bps — so realized cost is
the single most important thing week 1 can measure. every day, for each paper trade:

```sql
SELECT ticker, direction, entry_reason,
       round(((broker_entry_price - entry_price) / entry_price * 10000)::numeric, 1) AS entry_slip_bps,
       round(((exit_price - broker_exit_price) / exit_price * 10000)::numeric, 1)   AS exit_slip_bps
FROM trades WHERE source='paper' AND (exit_fill_at AT TIME ZONE 'America/New_York')::date = (now() AT TIME ZONE 'America/New_York')::date;
```

for a SHORT, a *negative* entry_slip (sold lower than the engine's price) and a *negative*
exit_slip (bought higher) are costs. report the mean round-trip cost in bps against the 6 bps
assumption. if the running mean over ≥ 10 trades exceeds 10 bps round-trip, say so prominently:
that is a strategy-level problem, not a knob to tune.

## v18 note (promoted 2026-09-14 ~10:30 PT, row 12)

v18 = v17 + `max_concurrent_positions` 3 (was 1) and `max_capital_deployed_pct` 0.95. up to three
tickers may be short at once (≈ 90 % of the $10k budget); that is intended — the replay evidence
was produced without a cross-ticker cap. do not lower it on a losing day unless the daily-loss
WARNING fires. `entries_blocked` gate events should now be rare.

## row 25 note (promoted 2026-11-11 22:02 PT by the human, `lab-na-bundle`; v18 row 12 superseded)

row 25 = v18 with the SPY sqrt band, morning windows split at 10:00 plus a 10:00–11:00 extension (`… short pm`
windows, still flat by 11:55), thrust 1h ≤ −0.10, VPIN floor 0.20, `adx_14_1hr` disabled, a **stress window**
(`window:strong core short stress`, SPY ≤ −1.5 % intraday) that enters until 15:30 ET and holds to **15:55 ET**, and
tiered sizing (0.30 base, ×1.25 at VPIN ≥ 0.26, cap 0.40). an afternoon primary position on a stress day is by design;
`session.force_exit_by` is 15:55, so "flat by 11:55" applies only to the morning windows. evidence and caveats:
research/lab/REPORT.md (holdout 2025-07 → 2026-10: +899 / 111 / PF 2.00; NVDA ~70 % of P&L; ~7 trades/month).
the pipeline's own gate rejected it on the multiplicity-adjusted paired test; the human promoted on the holdout.
rollback = re-insert the row 12 blob as a new promoted row.
