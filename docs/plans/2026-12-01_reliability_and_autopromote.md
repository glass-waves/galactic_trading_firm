# plan 2026-12-01 — silent-failure fixes + agent-driven promotion

owner's words (2026-11-30 PT, via the engine session): "let's get that all cued up with the coding agent. I also want to empower the
agents to promote winning changes. I didn't realize there was still a human gate." items 1–5 are approved and in progress;
item 6 is a **design for the owner to approve** before anything is implemented. each item lands as its own commit and
updates `docs/agent-breakdown.md` in the same commit where it changes a timer, a gate, a known gap or who decides.

## facts that shaped the plan (checked 2026-12-01)

- `/v2/calendar` from Alpaca returns `date, open, close` per session (11-27 shows `close 13:00`); `scripts/alpaca_api.sh` already
  GETs it. nothing in the trader, watchdog, export or check-in units reads it. `paper-trader.timer` fires Mon–Fri 06:10 PT,
  `paper-trader-stop.timer` 13:10 PT, watchdog only gates on weekday + 09:25–16:08 ET.
- the backtest replays tickers **sequentially and independently** (`crates/backtest/src/main.rs` ticker loop → `run_backtest` per
  ticker); the live book blocks entries when `open_position_count() >= max_concurrent_positions` (`book.rs` ~1220). on the row-25
  baseline sweep (`live_25`, 418 trades, +3,591) the peak simultaneous count is 4 and exactly **2 entries (2024, +49.8) were taken
  with 3 already open**. the fidelity gap exists but is small for row 25; it matters more for pool/basket candidates.
- `session.max_capital_deployed_pct` is read in `tick_loop.rs` only behind `market.total_deployed_capital`, which **nothing ever sets**
  (grep: no assignment anywhere) → dead. `ticker_overrides` are applied in `config_watcher::try_build_engine` by cloning the config;
  `indicator_tiered` sizing ignores the per-ticker fraction (round-2 finding).
- bar-cache hole: `data/bars_iex/SPY.csv` lacks 2026-11-05, 06, 09, 10, 11 (the machine was off). the export fetches only `--start D --end D`.
- memos: only `eod_review` memos exist in the last 21 days (10, last 2026-11-30 13:30 PT); preopen/ideate write to `logs/checkins/*.jsonl`.
  the cloud scheduled-task list is **empty** — the cloud EOD routine no longer exists; `docs/reports/` ends 2026-10-20, `docs/briefings/` 2026-11-12.
- check-in units load `.env` (`EnvironmentFile`) and unset `ANTHROPIC_API_KEY`; a `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token` in `.env`
  would be picked up with no unit change.

## 1. market calendar (live path — engine session itself)

- new `crates/data_feed/src/market_calendar.rs`: at start, GET `/v2/calendar?start=today&end=today` (paper-api, same keys/timeout as
  `account.rs`). result: `Closed` (holiday/weekend) or `Session { open, close }` in ET minutes. failure → assume the normal 09:30–16:00 day
  and log a warning (never refuse to trade on a calendar fetch error).
- `Closed`: log + ntfy info "not a trading day", write the session file, exit 0 (the stop timer then stops nothing).
- early close: every book's config is **clamped before the engine is built** (`book.rs`, also on hot-reload): `session.force_exit_by` →
  min(config, close−5 min); `session.no_new_entries_after` → min(config, close−30 min); every entry window's `exit_overrides.force_exit_by`
  and every `session_close` action's time → min(config, close−5). `session_clock::is_regular_hours` takes the day's close so the
  heartbeat's "market open" and the missed-close safety net follow the real day.
- the trader writes `logs/session_today.json` `{date, open, close, early_close}`; `scripts/watchdog.sh` reads it (fallback: one
  `alpaca_api.sh /v2/calendar` call): exits on a closed day, ends its window at close+8 min, and the late-position check uses the clamped
  force_exit_by. `scripts/export_day.sh` skips the fetch/replay on a closed day (still commits nothing).
- `scripts/trading_day.sh` (exit 0 on a session day) for the check-in units' `ExecCondition=` — **unit edit + `install.sh` is the owner's step.**
- tests: clamp function (normal day unchanged, 13:00 close → 12:55/12:30, windows), `is_regular_hours` with a 13:00 close, calendar parse.

## 2. backtest enforces `max_concurrent_positions` (subagent, Opus)

- a multi-ticker driver in `crates/backtest`: merge every ticker's candle stream by timestamp, tick each ticker's engine in **config ticker
  order** at equal timestamps, and mirror `book.rs`: when open positions ≥ cap, set `entries_blocked` for tickers without a position;
  exits always run. identical per-ticker results when the cap is never hit (regression test: a 1-ticker replay is bit-identical).
- default **on**. `--no-position-cap` reproduces the old independent replay for comparisons. `--dump-ticks` keeps working.
- consequences, written into `docs/pipeline.md` and `docs/agent-breakdown.md`: the lab cache key includes the binary, so every lab cell
  recomputes on next use (expected); pipeline sweep tags are reused by name, so after the release build the `live_25` baseline tag (and any
  candidate tags that will be compared with it) must be re-swept once (`rm data/live_25_*`; `ensure_sweep` rebuilds it). expected row-25
  baseline: ≈ 416 trades / ≈ +3,540 (two 2024 entries removed; later entries may shift).

## 3. inert config fields fail loudly (subagent, Opus)

- `types::config::validate(&StrategyConfig) -> Vec<ConfigWarning>` (rule id + message), rules: (a) `max_capital_deployed_pct` set (≠ 1.0)
  → inert, nothing reads it; (b) `ticker_overrides.*.sizing_fraction` while the enabled sizing action is `indicator_tiered` (or none reads
  it) → inert; (c) `ticker_overrides.*.entry_threshold` while no enabled `score_threshold` entry action exists (window-only config) → inert;
  (d) more than one enabled sizing action → stacked sizing, state exactly how the engine composes them after reading `tick_loop.rs`;
  (e) a `session_close` time later than `force_exit_by`.
- call sites: trader at load and hot-reload (`warn!` per rule, one ntfy warning per start listing them), backtest CLI (stderr), and the
  python side: `scripts/pipeline/materialize.py` gets `validate_blob(blob)` with the same rule ids; `pipeline.py propose` **refuses** a
  candidate whose materialized blob warns unless `--allow-inert`; `materialize.validate_patch` additionally rejects a `disable` id that
  matches no action and an indicator/action id that collides with a different type.
- tests for every rule; row 25's blob must produce exactly the warnings we expect (a) — document them.

## 4. gaps and silent failures (subagent, Sonnet)

- `scripts/backfill_bars.sh [DAYS=30]`: sessions from `/v2/calendar` (via `alpaca_api.sh`) over the last DAYS vs the sessions present in
  each cache dir (`data/bars`, `data/bars_iex`, `data/bars_raw`, `data/bars_iex_raw`; a session is present when SPY has bars that day);
  fetches each missing session with the same four `--fetch-bars` calls the export uses; one ntfy info listing what it backfilled.
  `export_day.sh` calls it before the replay. **run it once now for 11-05 → 11-11.**
- `scripts/sentinel.sh` (no LLM), appended to `scripts/pretest_nightly.sh` so it runs 21:15 PT on every weekday without a new unit: on a
  session day expects today's `data/live/<D>/` commit, an `eod_review` memo dated today, a `preopen-check.jsonl` line dated today, the
  pipeline's status.md regenerated today, and no "login reached its time limit" / "Failed to authenticate" line in today's check-in
  output; sends ONE ntfy warning naming what is missing. idempotent per day (state file like the watchdog's).

## 5. small

- cloud EOD routine: it no longer exists (the task list is empty; reports stopped 2026-10-20). the local `eod-review` check-in covers the
  memo and the one-parameter tuning path. proposal: retire `docs/routines/eod-report.md` → move its still-useful parts (report format)
  into the eod-review skill or delete, and drop the 13:35 line from CLAUDE.md "the wheel". the owner may instead recreate it with
  `/schedule`; nothing here depends on it.
- long-lived check-in login: **owner runs `claude setup-token`** and puts `CLAUDE_CODE_OAUTH_TOKEN=<token>` in `~/.config/galactic_trading_firm/env` (loaded by every
  check-in unit). no unit change needed. the sentinel (item 4) alerts on the expiry signature from then on.

## 6. agent-driven promotion — APPROVED 2026-12-01 ("yes to autopromote"; numbers: fast enough for more than one change a month, slow enough to evaluate) — implemented in `scripts/pipeline/autopromote.py`

final numbers: veto 2 hosted sessions; rate limit **10** sessions (= the rollback watch window, so a promotion never lands while the last one is still watched — about two a month at most); rollback lockout 20 sessions; rollback below −3 % of capital within 10 sessions or on a trade-count parity failure from 5 sessions; rolled-back candidates get a 90 d cooldown (not 180: a noise rollback must not bury a good change for half a year). the eod-review `update_config.sh` path is retired (skill §4 now proposes through the lane). the design as proposed:

today: the lane ends at `promotion_proposed`; a human runs two UPDATEs. one other path exists: the eod-review check-in may run
`scripts/update_config.sh` under its §4 guardrails (never used). the proposal is to let the **pipeline** promote, remove the eod-review
path, and add a mechanical rollback — one automated path with one set of rules.

**who promotes:** `pipeline.py advance` (nightly 20:30 PT, trader stopped; the new row loads at 06:10) — never a session, never ad hoc.
**what qualifies (all of):**
1. stage `promotion_proposed` (backtest gate passed with Šidák over `cells_scanned`; shadow trial due; parity and fill-quality passed);
2. **baseline currency**: the candidate's backtest baseline tag equals `live_<current promoted row>`; otherwise `advance` re-gates it
   against the current row first (stale proposals, like the four withdrawn today, never promote);
3. **veto window**: ≥ 2 trading days since the proposal (ntfy at proposal time says "auto-promotes on <date> unless withdrawn");
4. **rate limit**: no promotion (auto or human) in the last 20 hosted sessions, and no rollback in the last 60;
5. **kill switch** `PIPELINE_AUTO_PROMOTE=1` in `pipeline.service` (unit edit = owner's step); absent → today's behaviour.
**how:** one transaction: supersede, promote, `pipeline_events` `{"event":"promoted","actor":"pipeline"}`, candidate stage `promoted`, the
shadow book retired, proposal block rewritten as a promotion record in status.md, ntfy **critical** "AUTO-PROMOTED row N (candidate X); rollback: …".
**rollback (mechanical, no LLM):** `pipeline.py rollback [--to ROW]` inserts a copy of the previous promoted blob as a new promoted row
(the watcher only sees higher ids) and puts the candidate in `rolled_back` with the 180-day cooldown. triggered automatically by
`advance` when, within the first 10 hosted sessions after an auto-promotion, either (a) primary realised P&L since promotion
< −3 % of capital (−$300 at 10k), or (b) primary-vs-replay parity fails (count > 30 % apart over ≥ 5 sessions). ntfy critical either way.
**what the human keeps:** `withdraw` during the veto window, `rollback` any time, the kill switch, the gate thresholds.
**trade-offs to weigh:**
- the edge claim rests on the backtest gate alone (a shadow verdict is plumbing). since the 10-29 recalibration that gate has passed
  only sizing/leverage-type changes against the live baseline, and it rejected row 25 itself (promoted by hand over the fail). expect
  few auto-promotions, and expect them to be sizing/leverage. loosening the gate to get more is a separate decision.
- a 20-session rate limit means at most ~1 change a month; shorter makes live P&L attribution impossible.
- rollback thresholds are heuristics on tiny samples; they bound damage, they do not judge edge.
**questions:** veto window 2 trading days? rate limit 20 sessions? rollback −3 % / 10 sessions? remove the eod-review `update_config.sh`
authority at the same time (recommended)? the design is implemented on "yes" (with any changed numbers); CLAUDE.md "promotion stays
human", `docs/pipeline.md` §6/§9.6 and `docs/agent-breakdown.md` change in that commit.

## owner's steps collected here
- `claude setup-token` → `CLAUDE_CODE_OAUTH_TOKEN=…` in `~/.config/galactic_trading_firm/env` (the units read that file since the 2026-12-01 move).
- after item 1 lands and is built: `deploy/systemd/install.sh` for the `ExecCondition` lines (and later `PIPELINE_AUTO_PROMOTE=1`).
- `cargo build --release` + restart `paper-trader.service` outside market hours (the engine session may not restart the live service).
- item 6: yes/no and the four numbers.
