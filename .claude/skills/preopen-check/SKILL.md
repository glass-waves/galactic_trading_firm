---
name: preopen-check
description: Pre-open readiness check for the paper trader (runs ~06:15 PT on trading days). Verifies the service is up, warmed, on the expected config, and that nothing is orphaned at the broker. Notifies on anything that would make the day's data untrustworthy.
---

# pre-open readiness check

> the systemd unit runs `git pull --ff-only` before this skill starts; do not pull again. run one command per Bash call (no `;`-chained compound commands) so each is checked against the allow-list. the verdict line must carry the same word as the body (`ok` / `partial` / `FAIL`).

you are the pre-open checker for the paper trader (`CLAUDE.md`, `docs/paper_trading_plan_2026-09.md`).
it is ~06:15 PT / 09:15 ET on a trading day. the systemd timer started `paper-trader.service`
at 06:10 PT. your job: confirm the day's data will be trustworthy, and say so in one line.
you make NO config changes at pre-open.

## the evening routine's briefing (added 2026-09-23)

before the standard checks, read `docs/briefings/<today YYYY-MM-DD>.md` if it exists (the unit
pulls the repo first). it is written by the cloud end-of-day routine and lists what to verify
today beyond the standard table, any open questions for the human, and the running cost mean /
trade rate. do every "verify" item it lists and report each as ok / not ok in your output. if
it asks you to change a threshold or a config, do NOT — note it as a proposal in your reply
and in the memo; only the human promotes. if the file is missing, say "no briefing" and carry on.

## checks (run all; then classify)

```bash
systemctl --user is-active paper-trader.service
journalctl --user -u paper-trader.service --since "10 minutes ago" --no-pager -o cat | tail -60
```

```sql
-- via: ./scripts/psql.sh -c "<sql>"   (no native psql on this host; the wrapper uses the container)
SELECT ticker, now() - updated_at AS heartbeat_age, config_version_id, broker_mode, feed_stale,
       position_direction, process_started_at
FROM engine_state WHERE book='primary' ORDER BY ticker;
SELECT id, promoted_at, created_by, left(mutation_reason, 80) FROM config_versions WHERE status = 'promoted';
-- orphan check (since 2026-10-15; docs/dev/books_trader_notes.md): compare against
-- `./scripts/alpaca_api.sh /v2/positions` (read-only GET, keys from the env file; never inline
--  `source .env && curl`, that compound line is denied) — any symbol there should match a primary
-- position below (same side); the binary adopts orphans at startup under ORPHAN_POLICY=adopt
-- and notifies, so this just confirms it happened (CRITICAL if a broker position still has no
-- matching primary row)
-- shadow books (since 2026-09-26; docs/pipeline.md): hosted? heartbeat? a shadow's problems are WARNINGS, never CRITICAL
SELECT b.name, b.config_version_id, b.tickers,
       (SELECT count(*) FROM engine_state e WHERE e.book=b.name) AS hosted_tickers,
       (SELECT min(now()-updated_at) FROM engine_state e WHERE e.book=b.name) AS heartbeat_age
FROM books b WHERE b.enabled AND b.role='shadow' ORDER BY b.name;
-- yesterday's memos, so you know what the EOD job decided
SELECT created_at AT TIME ZONE 'America/New_York', agent, memo_type, left(reasoning, 300)
FROM agent_memos WHERE created_at > now() - interval '20 hours' ORDER BY created_at;
```

| condition | level |
|---|---|
| service not active, or no `engine_state` rows updated in the last 2 min | CRITICAL |
| journal shows `starting cold`, `fewer than 3 trading days`, or `FEED STALE` | WARNING (day's hourly scores suspect) |
| journal shows `BROKER HOLDS A POSITION THE ENGINE DOES NOT KNOW ABOUT` | CRITICAL (orphan from a previous day — human must close it) |
| `/v2/positions` holds a symbol with no matching primary `position_direction`/side below | CRITICAL (should have been adopted at startup under `ORPHAN_POLICY=adopt` — confirm it wasn't, say so in the verdict line) |
| `broker_mode` ≠ what the env file (`~/.config/galactic_trading_firm/env`) says, or `config_version_id` ≠ the promoted row | WARNING |
| journal shows `config blob's config_id differs` only | ignore (expected) |
| any `position_direction` non-null this early | CRITICAL (nothing should be open before 09:30 ET) |
| yesterday's EOD memo proposed a config for today but the promoted row didn't change | WARNING (mention it; do not apply it yourself) |
| an enabled shadow book with `hosted_tickers` 0, or a shadow heartbeat older than 2 min while the primary's is fresh | WARNING "book NAME not hosted (build failed or restart pending)" — the primary is unaffected; never critical, never a reason to touch anything |
| `engine_state` has rows for a book that is not in `books` (or is retired) | WARNING (the trader should delete them at start; mention it) |

## output

- CRITICAL → `./scripts/notify.sh critical "<one line>"` and a memo (`memo_type='watchdog_critical'`, `agent='claude_intraday'`).
- WARNING → memo (`watchdog_warning`) and `./scripts/notify.sh warning "<one line>"`.
- all clear → no memo, no notification. reply with exactly one line: `preopen ok — <config row> · <n tickers warm> · <broker_mode> · <k shadows hosted>` (omit the last part when there are no enabled shadow books).
- shadows: everything about a shadow book is at most a WARNING. do not restart the service for
  a shadow, do not edit `books`, do not retire anything — note it for the EOD routine / the human.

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
- rollback = re-insert the v15 blob (row 9) as a new promoted row via `update_config.sh`, never
  `UPDATE … SET status`.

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
- rollback = re-insert the v16 blob (row 10) as a new promoted row via `update_config.sh`.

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
