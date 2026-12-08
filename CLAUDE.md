# CLAUDE.md

this file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## project overview

adaptive multi-timescale intraday trading system. rust execution engine processing ticks in real-time using `ta` crate (ta-rs v0.5) for indicator computation. targets sub-ms latency per tick.

instruments: SPY, QQQ, 3-5 liquid mega-caps. intraday only, no overnight holds.

> **note:** the typescript agent layer (agents-ts/) was archived to `../galactic_trading_agents/` on 2026-04-02, replaced by anthropic claude code scheduled jobs. agent-specific database tables remain in migrations for compatibility.

## repository structure

```
galactic_trading_firm/
├── Cargo.toml                    # rust workspace root
├── docker-compose.yml            # postgres 16 + paper_trader + cockpit
├── crates/
│   ├── types/                    # shared types — Candle, Indicator/Action traits, StrategyConfig
│   ├── indicators/               # indicator implementations (phase 2)
│   │   └── src/{native/, composable/, custom/}
│   ├── actions/                  # action implementations (phase 3)
│   │   └── src/{entry/, exit/, monitor/, sizing/}
│   ├── engine/                   # execution engine binary
│   │   └── src/{main.rs, config.rs, scoring.rs, position.rs}
│   ├── backtest/                 # historical replay + reports (phase 4)
│   └── data_feed/                # paper trading binary (phase 7)
├── deploy/systemd/               # user-level systemd units + install.sh: trader start/stop, no-LLM watchdog (5 min), pre-open + eod claude check-ins on the claude.ai login
├── .claude/skills/               # preopen-check, intraday-review, eod-review — the scheduled claude check-in prompts
├── scripts/                      # ops: watchdog.sh (no-LLM alerts; abnormal moves are logged, not pushed), notify.sh (logs every level, pushes only NOTIFY_PUSH_LEVELS = trade,critical), export_day.sh, backfill_bars.sh (closes holes in the four bar caches from /v2/calendar; export_day.sh calls it), sentinel.sh (no-LLM 21:00+ PT check that the day's export / eod memo / preopen run / pipeline status exist and no check-in auth expired), replay_book.sh (one book, one day, IEX cache), repo_report.sh, research_runner.sh, psql.sh, notify.sh, alpaca_api.sh (read-only GET for the check-ins), eod_replay.sh (same-day IEX replay for the eod-review check-in; both exist because the check-ins' allow-list only matches a single leading token — no `$(...)`, no `VAR=..;` prefixes)
│   ├── lab/                      # lab.py: parallel cached per-day replays with a pre-registered train/holdout split (research/lab/PLAN.md); judge.py applies its tests. holdout windows need LAB_REVEAL=1
│   └── pipeline/                 # research pipeline runner: pipeline.py propose → backtest gate → shadow trial → evaluate → promotion proposal (docs/pipeline.md)
├── cockpit/                      # next.js monitoring dashboard
├── migrations/                   # sqlx migrations (from data_model.sql)
└── docs/                         # design artifacts and reference docs
```

## build and test commands

```bash
# rust
cargo build --workspace
cargo test --workspace
cargo test -p types                  # single crate
cargo test -p indicators -- ema      # single test by name
cargo clippy --workspace -- -D warnings

# database (requires docker)
docker-compose up -d
sqlx migrate run

```

## implementation phases

1. **foundation** (done) — workspace setup, types crate, db schema, config loading
2. **indicator engine** (done) — 35 indicator types (13 native ta-rs + 12 composable + 10 custom), registry, aggregation
3. **action engine & scoring** (done) — scoring pipeline (weighted sum + hard gates + agreement + dynamic fusion), 8 actions (entry/exit/monitor/sizing), tick loop
4. **backtest engine** (done) — historical replay, metrics (P&L, sharpe, drawdown, win rate), JSON/CSV export, config comparison
5. **agent layer** (archived) — moved to `../galactic_trading_agents/`, replaced by claude code scheduled jobs
6. **full evolution loop** (archived) — moved to `../galactic_trading_agents/`
7. **paper trading** (done) — alpaca websocket, candle aggregation, simulated broker, trade writer, config hot-reload, ratatui TUI (feature-gated)

## key architecture concepts

### tool belt model

two registries of pluggable modules loaded from config at runtime:
- **indicators** (sensing): market state → normalized score (-1.0 to +1.0). stateless, pure functions. trait defined in `crates/types/src/indicator.rs`.
- **actions** (doing): manage position lifecycle (entry, exit, monitor, sizing). can be stateful within a position's lifetime. trait defined in `crates/types/src/action.rs`.

### scoring pipeline

1. each indicator computes a score per timescale (with `catch_unwind` for panic safety)
2. scores are aggregated per timescale via weighted sum (weights normalized to 1.0)
3. timescale scores combine into a composite score using PM-tunable weights
4. hard gates: if any hard-gate timescale score < 0, composite floors to 0
5. cross-timescale agreement: confidence multiplier or hard gate mode
6. dynamic fusion (optional): volatility/trend-aware adaptive timescale weighting
7. composite >= entry_threshold → eligible for entry; composite <= exit_threshold → exit signal

### config versioning

immutable append-only model. every config change creates a new `config_versions` row. flow: proposed → backtested → validated → promoted. the execution engine reads the latest `promoted` config and hot-reloads. rollback = promote an older version. configs are created manually via migrations or the backtest CLI.

---

## rust crates — detailed file map

### `crates/types/` — shared domain model

the foundation crate. defines all traits, types, and configs used by every other crate.

| file | key types | purpose |
|------|-----------|---------|
| `src/lib.rs` | module re-exports | barrel file — re-exports all public types |
| `src/market.rs` | `Candle`, `Timescale`, `MarketState`, `PositionContext` | market data primitives. `MarketState` is the primary input to all indicators (candle windows by timescale, bid/ask, session VWAP, position context) |
| `src/indicator.rs` | `Indicator` trait, `IndicatorOutput`, `IndicatorConfig` | indicator interface. `compute(market: &MarketState) → Option<IndicatorOutput>`. output: score in [-1.0, +1.0], raw_value, metadata map |
| `src/action.rs` | `Action` trait, `ActionSignal`, `ActionPhase`, `Position`, `ExitReason`, `ActionConfig` | action interface. `evaluate(position, market, scores) → ActionSignal`. phases: Entry, Exit, Monitor, Sizing. signals: Hold, Enter, Exit, ModifyStop, ScalePosition |
| `src/scoring.rs` | `TimescaleScores`, `ScoringConfig`, `AggregationMethod`, `AgreementConfig`, `DynamicFusionConfig` | scoring pipeline types. methods: WeightedSum, WeightedSumWithGates, MinScore, DynamicFusion. hard gates, agreement modes, dynamic fusion config |
| `src/config.rs` | `StrategyConfig`, `SessionConfig`, `TickerOverrides` | top-level config: tickers, indicator/action configs, scoring config, session rules, per-ticker overrides (entry_threshold, exit_threshold, indicator_weights, stop_loss_pct, atr_multiplier, sizing_fraction, max_hold_ms); `session.warmup_days` (optional, calendar days of warm-up; trader default 8, backtest uses it when `--lookback-days` is absent); `session.max_candle_window` (optional, 1m candles per engine, default 200; the per-book builder and the backtest aggregator both use it) |
| `src/registry.rs` | `IndicatorRegistry`, `ActionRegistry`, `ToolBelt` | factory pattern: config → boxed trait object. pluggable module loading at runtime |
| `src/adapter.rs` | `DataItem` conversion | ta-rs integration: `Candle` → ta-rs `DataItem` |
| `src/tick_result.rs` | `TickResult`, `TickEvent` | engine output per tick: scores + event (Nothing, PositionOpened, PositionClosed) |
| `src/proposal.rs` | proposal types | type defs for phase 8 proposal system (agents requesting new tool types) |
| `src/test_fixtures.rs` | fixture builders | shared test data: sample configs, candles, market states. used across all crates |

**tests:** 17 (config roundtrip, fixtures, adapter, tick_result)

---

### `crates/indicators/` — market signal computation

35 indicator types across three categories, each normalizing output to [-1.0, +1.0].

| file | purpose |
|------|---------|
| `src/lib.rs` | `default_indicator_registry()` — registers all 35 indicator types. `build_indicators()` factory |
| `src/aggregation.rs` | `compute_timescale_scores()` — per-timescale weighted sum aggregation |
| `src/helpers.rs` | normalization utilities, ta-rs conversions |

#### native indicators (13) — direct ta-rs wrappings

| file | indicator | key params |
|------|-----------|------------|
| `src/native/rsi.rs` | RSI | period (14), overbought/oversold (70/30) |
| `src/native/ema.rs` | EMA | period |
| `src/native/sma.rs` | SMA | period |
| `src/native/macd.rs` | MACD | fast (12), slow (26), signal (9), `normalization_factor` ($1 default — a hidden price-level parameter), `normalization_pct` (> 0: score vs k × close, opt-in since 2026-10-29) |
| `src/native/bollinger.rs` | bollinger bands | period, std_dev multiplier |
| `src/native/atr.rs` | ATR | period |
| `src/native/keltner.rs` | keltner channels | ema period, atr multiplier |
| `src/native/stochastic.rs` | stochastic (fast/slow) | k_period (5), d_period (3) |
| `src/native/cci.rs` | CCI | period (20) |
| `src/native/mfi.rs` | MFI | period (14) |
| `src/native/roc.rs` | ROC | period |
| `src/native/obv.rs` | OBV | (cumulative) |

#### composable indicators (11) — multi-step combinations

| file | indicator | built from |
|------|-----------|------------|
| `src/composable/bollinger_pct_b.rs` | bollinger %B | bollinger upper/lower |
| `src/composable/bollinger_bandwidth.rs` | bollinger bandwidth | bollinger upper/lower/SMA |
| `src/composable/stochastic_rsi.rs` | stochastic RSI | RSI → stochastic |
| `src/composable/williams_r.rs` | williams %R | highest high / lowest low |
| `src/composable/donchian.rs` | donchian channels | max/min over period |
| `src/composable/dema.rs` | DEMA | 2×EMA − EMA(EMA) |
| `src/composable/adx.rs` | ADX | DI+/DI- agreement; default score is direction-free `adx/50 − 1`; `signed: true` gives it the sign of +DI − −DI (opt-in since 2026-10-29) |
| `src/composable/supertrend.rs` | supertrend | HL2 ± ATR×multiplier; the default computation never turns bearish (fitted configs depend on it); `standard: true` is the textbook algorithm (opt-in since 2026-10-29) |
| `src/composable/ttm_squeeze.rs` | TTM squeeze | bollinger inside keltner detection |
| `src/composable/vwap_distance.rs` | VWAP distance | (close − VWAP) / VWAP |
| `src/composable/awesome_oscillator.rs` | awesome oscillator | SMA(HL2, 5) − SMA(HL2, 34) |

#### custom indicators (10) — domain-specific

| file | indicator | purpose |
|------|-----------|---------|
| `src/custom/ofi.rs` | OFI (order flow imbalance) | CLV-weighted volume proxy for order flow. from Cont et al. (2014) |
| `src/custom/vpin.rs` | VPIN | volume-synchronized probability of informed trading. from Easley et al. (2012) |
| `src/custom/position_context.rs` | position context (4 meta-indicators) | `position_direction`, `unrealized_pnl`, `hold_duration`, `session_remaining` |
| `src/custom/candle_pattern.rs` | candlestick pattern (engulfing) | engulfing detection with confluence scoring (volume, VWAP, trend) and mean-reversion mode. from Bulkowski, Quantified Strategies |
| `src/custom/rvol.rs` | relative volume | current volume vs time-of-day average |
| `src/custom/market_breadth.rs` | market breadth | index return signal (SPY performance proxy) |
| `src/custom/session_signals.rs` | opening_range, **opening_range_relative** (2026-12-06: today's first-N-min range vs the median of the previous `lookback_sessions` from the 1m window; needs `session.max_candle_window` ≈ 390 × (lookback+1)), gap, hourly_trend, session_clock | session-anchored entry-window signals, weight 0 |
| `src/custom/cross_correlation.rs` | cross-ticker correlation | cross-ticker correlation coefficient |

**tests:** 199 (55 native, 45 composable, 49 custom, 9 VPIN, 7 aggregation, 6 registry, 3 integration, 2 smoke, 23 candle pattern)

---

### `crates/actions/` — position lifecycle management

8 actions across 4 phases, loaded from config via registry.

#### entry

| file | action | behavior |
|------|--------|----------|
| `src/entry/score_threshold.rs` | score threshold entry | composite ≥ entry_threshold → long; ≤ short_threshold → short |

#### exit

| file | action | behavior |
|------|--------|----------|
| `src/exit/atr_trailing_stop.rs` | ATR trailing stop | entry: stop = price − ATR×multiplier. tightens as price moves favorably |
| `src/exit/fixed_pct_stop.rs` | fixed % stop | hard stop at entry_price × (1 ± loss_pct) |
| `src/exit/max_hold_timeout.rs` | max hold timeout | force exit after max_hold_ms |
| `src/exit/session_close.rs` | session close | exit at configurable market close time |
| `src/exit/opening_range_stop.rs` | opening-range stop | exit when the last close crosses the far side of today's first-N-min range (the stocks-in-play ORB's stop, 2026-12-06) |
| `src/exit/vwap_stop.rs` | VWAP stop | exit when price crosses back through session VWAP ± buffer (exit reason FilterAlignment); `scope_min_max_hold_ms` limits it to windows with a long max hold (research 2026-09-27) |

#### monitor

| file | action | behavior |
|------|--------|----------|
| `src/monitor/breakeven_stop.rs` | breakeven stop | once profit ≥ breakeven_pct, tighten stop to entry price |

#### sizing

| file | action | behavior |
|------|--------|----------|
| `src/sizing/fixed_fractional.rs` | fixed fractional | size = capital × fixed_fraction |
| `src/sizing/volatility_scaled.rs` | vol-scaled sizing | adjusted_fraction = base / (current_atr / baseline_atr). reduces size in high vol |

**tests:** 33 (27 action behavior, 6 registry)

---

### `crates/engine/` — tick loop and scoring pipeline

the core execution engine. both a library (for tests and backtest) and a binary.

| file | purpose |
|------|---------|
| `src/lib.rs` | module exports: scoring, position, tick_loop |
| `src/scoring.rs` | `compute_composite()` — full scoring pipeline: hard gates → weighted sum → agreement/dynamic fusion → composite score |
| `src/position.rs` | `PositionManager` — single-position lifecycle: open, update on tick, close. tracks PnL, high/low water marks, hold duration |
| `src/tick_loop.rs` | `TradingEngine` — main `on_tick(market) → TickResult` loop. computes indicators (with `catch_unwind`), aggregates scores, evaluates actions in phase order |
| `src/config.rs` | config loading and hot-reload utilities |
| `src/main.rs` | binary stub (unused — execution via data_feed/paper_trader) |

**tests:** 40 (22 scoring, 9 position, 9 tick loop)

---

### `crates/backtest/` — historical replay and metrics

validates strategy configs against historical data. both a library and a CLI binary.

| file | purpose |
|------|---------|
| `src/lib.rs` | module exports: alpaca_loader, config_loader, replay, report |
| `src/replay.rs` | `run_backtest()` — replays candles through `TradingEngine`, records trades, computes metrics; `run_backtest_multi()` steps all tickers in lockstep (config order at equal timestamps) and blocks a flat ticker's entries at `session.max_concurrent_positions`, like the live book (since 2026-12-01) |
| `src/report.rs` | `BacktestResult`, `BacktestMetrics` (P&L, sharpe, win_rate, max_drawdown, profit_factor), `compute_metrics()`, JSON/CSV export, `compare_configs()` |
| `src/alpaca_loader.rs` | `fetch_bars_range()` — async historical bar fetch from alpaca API, RTH-filtered, follows `next_page_token` (the 10k page limit counts extended-hours bars) |
| `src/config_loader.rs` | `load_promoted_config_with_id()`, `write_backtest_trades()` — postgres integration |
| `src/main.rs` | CLI: `--date YYYY-MM-DD [--lookback-days N] [--write-db]` or legacy `--config X --data Y --ticker Z`. supports walk-forward mode, per-ticker overrides (`--ticker-override "NVDA:entry_threshold=0.35"`), and `ConfigOverrides` for A/B testing. `--fetch-bars DIR --start --end --tickers` builds a local 1m bar cache; `--bars-dir DIR` replays from it (no alpaca calls), auto-selecting each ticker's bars from the raw cache (exact; `--raw-bars-dir`, default `<bars-dir>_raw`) instead of the adjusted one whenever a `data/splits.csv` split is still ahead of the replay date, falling back to ratio reconstruction only if no raw cache is present (`--splits FILE`/`--splits none` to override); `--dump-ticks FILE` writes per-bar scores + gate/near-miss diagnostics; the cross-ticker position cap is on by default, `--no-position-cap` replays tickers independently |

**tests:** 40 (15 metrics, 13 replay, 8 report/serialization, 4 integration)

---

### `crates/data_feed/` — live paper trading

live market data ingestion, candle aggregation, simulated broker, trade recording. binary name: `paper_trader`.

| file | purpose |
|------|---------|
| `src/main.rs` | async main: SIGTERM/ctrl-c handling (flattens all positions at the broker and records them), per-ticker sessions, `select!` loop for alpaca events → broker → trade_writer. only regular-hours bars reach the engine. config hot-reload via `ConfigWatcher` is **deferred per ticker until flat**. 30s heartbeat arm: feed-staleness detection, missed-close safety net, `engine_state` upserts. warm-up: the fetch length per symbol is the max over the books trading it of `session.warmup_days` or 8 (`book::warmup_plan`), but since 2026-12-05 **each book seeds its own candle windows with its own slice** (`Book::seed_warmup`), so one book's warm-up never changes another's indicators; same rule in `--replay-bars` |
| `src/alpaca_feed.rs` | `AlpacaFeed` — websocket client for alpaca market data stream (IEX feed). subscribes to 1-min bars; reconnects on server close with backoff. `fetch_historical_bars(symbol, days)` pages SIP bars (lagged 16 min for the free plan, IEX fallback) to warm 5m/1h windows |
| `src/candle_aggregator.rs` | `CandleAggregator` — ingests 1-min candles, emits clock-aligned 5-min and hourly candles. rolling window of up to 200 candles per timescale |
| `src/market_state.rs` | `MarketStateBuilder` — wraps candle aggregator, adds bid/ask spread, computes session VWAP (resets on each new US/Eastern day; candle windows persist), emits `MarketState` snapshots |
| `src/broker.rs` | `Broker` trait: `SimulatedBroker` (fills at last price ± 5 bps, no limits) and `AlpacaBroker` (real paper orders by hyphenated id + `client_order_id`; entries poll 15 s then cancel, closes poll 20 s and are left working as `BrokerError::Working` — never cancelled; every HTTP call is capped at 15 s (`HTTP_TIMEOUT`, a timed-out submit is `Unconfirmed`); `order_status()` / `open_positions()` for exit-pending checks and reconciliation) |
| `src/account.rs` | `resolve_capital` = min(`INITIAL_CAPITAL`, alpaca equity) in `alpaca_paper` mode; lenient `/v2/account` endpoint (apca's own `Account` type rejects the current payload) |
| `src/live_session.rs` | `LiveSession` (per ticker) — single intraday position lifecycle. stashes entry scores + entry_reason + broker fill, pairs with exit scores on close; knows its `config_version_id`; `force_close` / `undo_open` for the main loop |
| `src/session_clock.rs` | US/Eastern helpers: `is_regular_hours`, `eastern_date`, `eastern_minutes`, `parse_hm` |
| `src/state_writer.rs` | `upsert_engine_state` (per-ticker live state + heartbeat) and `write_entry_block_event` (gate / near-miss diagnostics) |
| `src/trade_writer.rs` | `TradeWriter` — async writes completed trades to postgres with `entry_reason`, `source` ('paper' \| 'demo'), broker fill prices, and the producing engine's `config_version_id` |
| `src/config_watcher.rs` | `ConfigWatcher` — polls postgres for promoted configs with `id >` the running row id. `try_build_engine()` applies per-ticker overrides from `config.ticker_overrides`, then rebuilds with fallback to previous config |
| `src/config_loader.rs` | `load_config(pool) -> (row_id, StrategyConfig)` from the database only. the **row id** (not the blob's `config_id`) keys trade attribution and hot-reload |
| `src/book.rs` | `BookSpec` / `load_books(pool)` (enabled `books` rows; exactly one primary) and `Book` — one hosted engine set: config row or follow-promoted, own ticker set, own `SimulatedBroker` for every shadow regardless of `BROKER_MODE`, own trade tag (`trades.book`, `source='shadow'`), own `engine_state` rows. the main loop builds one `MarketState` per ticker and hands it to every book that trades it. broker ↔ engine invariant: an unconfirmed close keeps the engine position as **exit pending** (re-checked every bar / heartbeat, no trade until the broker fills); `reconcile_orphans` at start and `reconcile_live` every 5 min in RTH (orphans adopted/closed, engine positions the broker lacks → broker-flat; two sightings before acting). see docs/dev/books_trader_notes.md |
| `src/tui.rs` | (feature-gated: `--features tui`) ratatui terminal UI: live positions, P&L, recent trades, market state |
| `src/lib.rs` | module tree and re-exports |

**tests:** 66 inline (candle_aggregator, broker, market_state, live_session, trade_writer, config_watcher, alpaca_feed, session_clock, state_writer) + 3 ignored live tests that need real keys: `live_equity`, `live_order_roundtrip`, `live_historical_bars`

---

## database schema

managed via sqlx migrations in `migrations/`. reference schema in `docs/data_model.sql`.

### enums

`timescale`, `trade_direction`, `exit_reason`, `agent_type`, `memo_type`, `cycle_type`, `mutation_status`, `trade_event_type`, `change_category`, `volatility_regime`, `directional_bias`, `signal_quality`, `belief_status`

### core tables

| table | purpose | key fields |
|-------|---------|------------|
| `config_versions` | immutable append-only config store | id, status (proposed/backtesting/validated/promoted/rejected), config_blob (JSONB), parent_version_id, backtest results |
| `trades` | completed trade records | ticker, direction, entry/exit prices, PnL, exit_reason, entry/exit scores per timescale, config_version_id, `entry_reason` (which window fired), `source` ('paper' \| 'demo' \| 'shadow' \| 'backtest'; a human sets 'voided' on a row the broker never closed, which drops it from every report), `book` (default 'primary'), broker fill prices |
| `engine_state` | live per-(book, ticker) state, upserted every bar and every 30s (heartbeat); PK `(book, ticker)` — filter `book='primary'` for the live book | last_bar_at, scores, open position + unrealized P&L, daily_pnl (the book's), loss_breaker_active, entry_blocked_by, near_miss, feed_stale, config_version_id, pending_config_version_id |
| `entry_block_events` | why entries were not taken (append-only, throttled) | kind ('gate' \| 'near_miss'), reason, scores at the time, `book` |
| `books` | engines the live trader hosts: the one enabled `primary` plus shadow books (config row or ticker set, simulated fills). changes apply at the next trader start | name, role, config_version_id (NULL = follow promoted), tickers, capital, enabled, candidate_id, retired_at |
| `book_sessions` | one row per (book, eastern date) the trader actually hosted — the pipeline's session counter | first_bar_at, config_version_id |
| `pipeline_candidates` / `pipeline_events` | the research lane: one row per candidate (kind ticker \| config, patch, gate, stage, backtest/shadow results, proposed_config_version_id, cooldown) and every stage transition | see `docs/pipeline.md` |
| `trade_indicator_snapshots` | historical indicator values per trade (never written by any code) | timestamp, indicator_id, timescale, raw_value, normalized_score |
| `agent_memos` | *(archived)* structured agent outputs | preserved for migration chain, not actively written |
| `evolution_cycles` | *(archived)* per-cycle metadata and cost tracking | preserved for migration chain, not actively written |
| `config_changelog` | *(archived)* atomic change records | preserved for migration chain, not actively written |
| `daily_budget` | *(archived)* per-day token and cost tracking | preserved for migration chain, not actively written |
| `beliefs` | *(archived)* accumulated investment beliefs | preserved for migration chain, not actively written |

### analysis views

`daily_performance`, `performance_by_exit_reason`, `score_interaction_analysis`, `recent_agent_signals`, `checkin_memos_since_last_pm`, `daily_cost_summary`

### migrations (chronological)

| migration | what it creates |
|-----------|----------------|
| `20260228000001` | all enum types |
| `20260228000002` | `config_versions` table + `active_config` view |
| `20260228000003` | `trades` table with full score columns |
| `20260228000004` | `indicator_snapshots` table |
| `20260228000005` | `agent_memos` table |
| `20260228000006` | `evolution_cycles` table |
| `20260228000007` | `config_changelog` table |
| `20260228000008` | `daily_budget` table |
| `20260228000009` | analysis views |
| `20260228000010` | seed initial config (24 indicators, 8 actions) |
| `20260302000001` | updated seed config (OFI/VPIN, vol-scaled sizing) |
| `20260302000002` | add `agent_analysis` to agent_type enum |
| `20260302000003` | add `suggestions` JSONB column to agent_memos |
| `20260302000004` | `beliefs` table |
| `20260302000005` | cleanup old agent_type enum values |
| `20260303000001` | v3 config: reduce overtrading |
| `20260305000001` | add `score_exit`, `daily_loss_limit` exit reasons |
| `20260305000002` | v89 config (phase-3 winner, pre-sizing-fix) |
| `20260402000001` | archive agent layer (documentation only) |
| `20260402000002` | v11 config: full kelly sizing + entry windows + candle pattern |
| `20260912000001` | `engine_state` + `entry_block_events` tables; `trades.entry_reason/source/broker_*`; agent_type values `human`/`claude_intraday`/`claude_eod`; memo_type values for watchdog/intraday/eod |
| `20260912000002` | v12 config: explicit morning session (entries until 11:30 ET, flat by 11:55 ET — what v11 actually backtested), `avoid_first_minutes` 0, `max_position_pct` 0.36 |
| `20260926000001` | pipeline + books: `books`, `book_sessions`, `pipeline_candidates`, `pipeline_events`; `book` column on `trades` / `engine_state` (PK now `(book, ticker)`) / `entry_block_events`; agent_type value `pipeline` |

---

## infrastructure

### docker compose (`docker-compose.yml`)

4 services:

| service | image | purpose |
|---------|-------|---------|
| `postgres` | postgres:16 | database on port 5433. runs migrations on startup |
| `migrate` | sqlx | runs database migrations |
| `paper_trader` | rust binary | live market data + simulated execution |
| `cockpit` | next.js | monitoring dashboard on port 3000 |

### environment variables

secrets live **outside the repo** in `~/.config/galactic_trading_firm/env` (dir 700, file 600; since 2026-12-01). `GTF_ENV_FILE` overrides the path; an un-migrated clone falls back to the repo-root `.env`. loaded by the systemd units (`EnvironmentFile=`), the rust binaries (`types::env_file::load_env_file`), the shell scripts (`source scripts/lib/env.sh`) and the python tools (`db.read_env`, `lab.env`). never print a value; `claude setup-token`'s `CLAUDE_CODE_OAUTH_TOKEN` goes in this file too.

| variable | used by | purpose |
|----------|---------|---------|
| `DATABASE_URL` | all services | postgres connection string |
| `APCA_API_KEY_ID`, `APCA_API_SECRET_KEY` | paper_trader | alpaca market data + broker |
| `BROKER_MODE` | paper_trader | `simulated` or `alpaca_paper` (anything else is a startup error) |
| `INITIAL_CAPITAL` | paper_trader | sizing budget per engine. in `alpaca_paper` mode the effective capital is min(INITIAL_CAPITAL, account equity) |
| `LOG_DIR` | paper_trader | log file directory |
| `RUST_LOG` | paper_trader | log level filter |

---

## data flow summary

```
alpaca websocket
    │
    ▼
AlpacaFeed (1-min bars)
    │
    ▼
CandleAggregator (1m → 5m, 1h)
    │
    ▼
MarketStateBuilder (+ VWAP, bid/ask)
    │
    ▼
TradingEngine.on_tick(MarketState)
    ├─► indicators compute scores (catch_unwind per indicator)
    ├─► aggregate per-timescale (weighted sum)
    ├─► compute composite (hard gates + agreement/fusion)
    ├─► evaluate actions (entry → monitor → exit → sizing)
    └─► TickResult { scores, event }
            │
            ▼
    LiveSession (stash scores, manage position)
            │
            ▼
    TradeWriter → postgres (trades table)

    ConfigWatcher polls for promoted config → hot-reload TradingEngine
```

---

## key patterns for contributors

### adding a new indicator

1. create `crates/indicators/src/{native|composable|custom}/my_indicator.rs`
2. implement the `Indicator` trait from `types::indicator`
3. register in `crates/indicators/src/lib.rs` → `default_indicator_registry()`
4. add tests in `crates/indicators/tests/`
5. add to a config's `indicators` array with instance_id, timescale, weight, params

### adding a new action

1. create `crates/actions/src/{entry|exit|monitor|sizing}/my_action.rs`
2. implement the `Action` trait from `types::action`
3. register in `crates/actions/src/lib.rs` → `default_action_registry()`
4. add tests in `crates/actions/tests/`
5. add to a config's `actions` array with instance_id, phase, priority, params

### config lifecycle

```
proposed → backtesting → validated → promoted
                      ↘ rejected

rollback = promote an older version
```

new tool *types* require code changes. *instances* of existing types can be added/removed/reconfigured through config alone.

---

## companion docs reference

| file | purpose | when to read |
|------|---------|--------------|
| [system_architecture.mermaid](docs/system_architecture.mermaid) | mermaid diagram of full system | understanding data flows between components |
| [development_spec.md](docs/development_spec.md) | implementation roadmap (phases 1-8) with definitions of done | understanding what's built vs planned |
| [technical_reference.md](docs/technical_reference.md) | consolidated rust types + sql schema | quick lookup of struct definitions and table schemas |
| [tool_belt_catalog.md](docs/tool_belt_catalog.md) | 163 indicators + 124 actions with knobs and timescale assignments | adding/modifying indicators or actions |
| [ta_rs_implementation_map.md](docs/ta_rs_implementation_map.md) | indicator → ta-rs mapping (22 native, 74 composable, ~67 custom) | implementing new indicators |
| [data_model.sql](docs/data_model.sql) | complete postgres schema (enums, tables, views, config blob structure) | writing SQL queries or modifying schema |
| [cli_usage_guide.md](docs/cli_usage_guide.md) | command-line reference for backtest, paper_trader | running any binary |
| [usage_guide.md](docs/usage_guide.md) | operations manual: prerequisites, quick start, docker deployment | first-time setup or deployment |
| [hardening_plan.md](docs/hardening_plan.md) | 3-tier safety guardrails for real capital | preparing for live trading |
| [research_synthesis.md](docs/research_synthesis.md) | applied learnings from 44 papers → architecture decisions | understanding why decisions were made |
| [action_items.md](docs/action_items.md) | prioritized implementation items from research synthesis | checking remaining work items |
| [intraday-trading-research.md](docs/intraday-trading-research.md) | bibliography of 32 papers on ML trading and microstructure | deep research on trading strategies |
| [agent-breakdown.md](docs/agent-breakdown.md) | the tuning loop for an agent keeping it closed: engine vs AI roles, backtest determinism, shadow books, lab → pipeline → promotion, each routine job's failure signatures, human-vs-agent decisions. **update it in the same commit** when the promoted row, gates, timers or a known gap change | taking over ops or research; after any promotion or protocol change |

---

## test summary

| crate/package | tests | notes |
|---------------|-------|-------|
| types | 17 | fixtures, adapter, config roundtrip, tick_result |
| indicators | 142 | 55 native, 42 composable, 18 custom, 9 VPIN, 7 aggregation, 6 registry, 3 integration, 2 smoke |
| actions | 33 | 27 action behavior, 6 registry |
| engine | 40 | 22 scoring, 9 position, 9 tick loop |
| backtest | 40 | 15 metrics, 13 replay, 8 report, 4 integration |
| data_feed | 66 | candle, broker, market_state, live_session, trade_writer, config_watcher, alpaca, session_clock, state_writer (+3 ignored live tests) |
| **rust total** | **471** | **0 failures, 4 ignored** (as of 2026-09-11) |

## key constraints

- rust engine must never panic in the tick loop — log and continue on indicator errors
- config loading failures must fall back to the previous valid config
- all session times (`no_new_entries_after`, `force_exit_by`, `avoid_first_minutes`) are US/Eastern; `MarketState.timestamp` is UTC. convert with `chrono_tz::US::Eastern`, never compare UTC hours to config strings
- the engine resets per-day state (loss breaker, cooldown, avoid-first clock) on the first tick of a new Eastern date; VWAP resets in `MarketStateBuilder`; candle windows persist across days
- positions are sized in whole shares; `session.max_position_pct` is a hard clamp on any single position
- `paper_trader` refuses to start without alpaca keys unless `--demo` is passed; demo trades are written with `source='demo'`
- a trade the database refuses is appended to `$LOG_DIR/trade_spool.jsonl` for a human to insert; a partial entry fill resizes the engine position to the filled quantity; a hot-reload mid-session carries the per-day state (breaker, realised P&L, cooldown clocks) into the rebuilt engine
- `backtest` without any cost flag uses the house model (3 bps slippage + $0.005 half spread); `--no-costs` is the explicit frictionless run. a `--patch-json` indicator/action whose `instance_id` already exists replaces it in place (same rule in `scripts/pipeline/materialize.py`)
- trades and hot-reload are keyed on `config_versions.id` (the row), not the blob's `config_id`. a running trader only sees rows with a higher id — rollback = insert a copy of the old blob as a new row
- `types::config::validate` lints inert / unreachable knobs (`max_capital_deployed_pct`, a `ticker_overrides` field no enabled action reads, stacked sizing — the last by priority wins, a `session_close` / window `force_exit_by` past `session.force_exit_by`): trader `warn!`, backtest `CONFIG_WARNING:` on stderr; `pipeline.py propose` refuses a patch that adds one unless `--allow-inert` (python mirror `materialize.validate_blob`, same rule ids)
- all indicator scores normalize to -1.0..+1.0
- api keys and db credentials must come from environment variables
- `ta` crate version is pinned to v0.5
- core rust dependencies: `ta`, `serde`, `serde_json`, `chrono`, `tokio`
- intraday only — no overnight holds
- **overnight session guard (since 2026-12-07; Nasdaq / NYSE Arca trade 21:00–04:00 ET since 2026-12-06, Alpaca supports it):** no bar outside 09:30–16:00 ET reaches an indicator on any path — the live stream passes `session_clock::bar_reaches_engine` (timestamp only, so switching the stream from IEX to SIP cannot bypass it), warm-up fetches pass `alpaca_feed::regular_hours_only`, the trader's replay feed and the backtest's `step()` filter the same way; the tests pin each. an orphan close that would fall in the overnight session is **not sent**: `Book::handle_orphan` returns `OrphanAction::Deferred`, queues it, and the heartbeat's `flush_deferred_orphans` sends it at 04:00 ET (an extended-hours day limit, as before). the paper account was created 2026-03-01, so it is not a legacy (pre-2021) account that ignores overnight orders. nothing in the engine trades, sizes or exits in the overnight session.

## the wheel (desktop ↔ cloud routine), since 2026-09-23

- 13:20 PT `export-day.timer` → `scripts/export_day.sh` writes `data/live/<date>/` (engine state, trades, gate events, replay, near-miss replay, alerts, journal excerpt) and pushes.
- 13:35 PT cloud routine (`docs/routines/eod-report.md`) — **no longer exists** (the cloud task list has been empty since 2026-10-20; last report `docs/reports/2026-10-20.md`). the local `eod-review` check-in writes the daily memo. retire the doc or recreate the task with `/schedule` (`docs/plans/2026-12-01_reliability_and_autopromote.md` §5).
- 20:00 PT `research-runner.timer` → `scripts/research_runner.sh` runs queue entries the human flipped to `status: approved` (or `status: approved from YYYY-MM-DD`, which waits for that date; the status must be on the `### RQ-N` header line) and writes results back.
- 06:15 PT `preopen-check` pulls first and reads the day's briefing.
- 20:30 PT `pipeline.timer` → `scripts/pipeline/nightly.sh` (the pipeline's unit tests first — a red suite skips the night and notifies — then `pipeline.py advance --max-backtests 2 && pipeline.py report`, same lock as the research runner) moves research candidates through the lane — proposed → backtest gate → shadow book (live next day, simulated fills) → evaluation gate → promotion proposal in `docs/pipeline/status.md`. operator guide: `docs/pipeline.md`. gates recalibrated 2026-10-29 (PF floor 1.4, ex-best-year PF, a paired day-bootstrap against the baseline for any improvement claim, Šidák-adjusted for `cells_scanned`); a shadow verdict is a parity/plumbing result, not an edge verdict.
- 21:15 PT `pretest.timer` → `scripts/pretest_nightly.sh` (same research lock) runs every registered cell in `research/pretest/cells.py`, regenerates `research/pretest/results/summary.md`, appends a dated line to `research/pretest/CHANGELOG.md` for every cell whose verdict changed, and pushes those two files plus `research/edge_matrix.md`. stage-0 of the research pipeline: `research/pretest/README.md`.
- Sunday 18:00 PT `ideate.timer` → the `ideate` claude check-in (`.claude/skills/ideate/SKILL.md`) reads `docs/edge_catalog.md` / `research/edge_matrix.md` / the pretest summary and proposes up to 3 new pretest cells (appended to `research/pretest/cells.py`, never editing an existing one), a dated note in `research/edge_matrix.md`, and `docs/ideation/<date>.md`; commits only — the next nightly research/pipeline/pretest job pushes it.
- first trading day of each month, the `eod-review` check-in's mechanics audit (`.claude/skills/eod-review/SKILL.md` §7) reads a month of `data/live/<date>/block_events.json` / `near_miss_replay.txt` / `trades.json` and writes `docs/audits/<month>.md` — block counts, near-miss forward returns, trades per window, proposals only.
- `scripts/backfill_bars.sh [DAYS]` (called by `export_day.sh` after the day's own fetch) fetches every calendar session of the last DAYS (30) that a bar-cache dir lacks (SPY ET-date check, same four `--fetch-bars` calls, merge is sorted/deduped) and sends one info ntfy naming them; silent when none.
- `scripts/sentinel.sh` (end of `pretest_nightly.sh`, trading days after 21:00 PT, no LLM) sends one warning per day (`logs/sentinel/`) if `data/live/<today>` is missing / uncommitted, no `eod_review` memo, no preopen-check run (jsonl mtime), `docs/pipeline/status.md` not regenerated today, or a check-in's last line shows the auth-expiry signature. `DRY_RUN=1` prints.
- the export also writes `books.json`, `shadow_trades.json` and one `replay_<book>.csv` per enabled book (`scripts/replay_book.sh`); the EOD routine reports primary vs each shadow and may propose "promote candidate NAME (config row N)".
- exchange calendar (since 2026-12-01): `paper_trader` GETs `/v2/calendar` once at start — a holiday ends the process (ntfy info), an early close clamps every book's `force_exit_by` / windows / `session_close` to close − 5 min and `no_new_entries_after` to close − 30, and `logs/session_today.json` is written. `scripts/trading_day.sh [--condition] [DATE]` answers from that file (else one GET): the watchdog exits on closed days and ends at close + 8, `export_day.sh` exits on closed days, the preopen/eod units carry `ExecCondition=… trading_day.sh --condition`. a calendar fetch failure assumes a normal day.
- notifications (since 2026-12-04): every alert lands in `logs/notifications.log`; the phone gets only level `trade` (a primary fill: BOUGHT / SOLD SHORT on entry, SOLD / COVERED with P&L on exit, from the trader) and `critical` (`NOTIFY_PUSH_LEVELS` in the env file). abnormal-move lines are `info` now.
- `scripts/watchdog.sh` (every 5 min in-session, no LLM) watches the primary's positions / P&L (a position still open 5 min after the promoted config's `force_exit_by` is CRITICAL), any book's heartbeat, shadows not hosted, and abnormal moves (one Alpaca snapshot per run; name ≥ 1.5 % / SPY ≥ 1 % vs open; after 16:00 ET the day's close is used, never the extended-hours print). the trader hosts at most `MAX_BOOKS` (12, set in `paper-trader.service`) books; the pipeline warns when a new shadow would exceed it.
- everything the two sides say to each other is a commit; the human steers by editing the queue/briefing. promotion (since 2026-12-01): the pipeline promotes a `promotion_proposed` candidate itself when `PIPELINE_AUTO_PROMOTE=1` and the guardrails in `scripts/pipeline/autopromote.py` hold (built on the current row, baseline current or re-gated, ≥ 2 sessions veto window, ≥ 10 sessions since the last promotion, ≥ 20 since a rollback); the first 10 sessions are watched and `pipeline.py rollback` fires below −3 % of capital or on a parity failure. a human may still promote (`docs/pipeline.md` §6) or roll back by hand; no session or check-in ever promotes.

## research lab (since 2026-10-31)

`scripts/lab/lab.py run SPEC.json --window train` replays one session per process across all cores (slot semaphore in /tmp/lab_slots, `nice 19`), caches every (spec, day) under `data/lab_cache/`, prints the verdict block and appends to `research/lab/ledger.jsonl` (the cells-scanned count). windows: `train` 2022-01-03→2025-06-30, `holdout` 2025-07-01→2026-10-30 (refused without `LAB_REVEAL=1`), `2023_25h1`, `2024h2_25h1`, `2025h1`, or `YYYY-MM-DD:YYYY-MM-DD`. `scripts/lab/judge.py` applies the six tests in `research/lab/PLAN.md`. the 2026-10-31 round (seven desk agents, 198 specs) is written up in `research/lab/REPORT.md`; desk reports under `research/lab/desks/`. pitfall: a patch's `disable` list only applies to actions — an indicator is switched off by re-declaring it with `"enabled": false`. round 2 (2026-11-12, `research/lab/ROUND2.md`, `REPORT2.md`, `judge.py --round2`) permuted from the promoted row 25 and found it at a local optimum: only leverage passed; the pipeline's live baseline follows the promoted row (`live_<id>`). round 3 (2026-12-05, `research/lab/ROUND3.md`): the two second-book candidates (afternoon long, QQQ noise band) failed their pre-declared holdout tests at their native 22-day warm-up; the plan for a web of isolated strategy books is `docs/plans/2026-12-05_strategy_web.md`.

## repo hygiene

- caches are never tracked: `research/**/daily/`, `research/**/cache/`, `data/bars*`, `data/*.csv`, `data/labels/` (all in `.gitignore`); regenerate them, do not commit them.
- a closed research round keeps its report, its scripts and the patch files of the best / candidate cells plus anything a later step consumes; every other grid patch is deleted and the round's `README.md` names the commit that still holds them (`git show <sha>:<path>`).
- archives go (`scripts/archive/`, `docs/archive/` were removed 2026-09-26); git history is the archive, the plan docs' § history is the record.
- generated artifacts that humans and routines read from the repo stay tracked: `docs/reports/*.html` (one per research round), `docs/pipeline/status.md`, `data/live/<date>/`.
- `scripts/repo_report.sh` prints tracked size by directory, the 15 largest files and untracked caches; the EOD routine runs it on the first trading day of each month and proposes deletions — it never deletes. `.git` is ~250 MB from long-gone `agents-ts/node_modules` / `target2` blobs; shrinking that is a history rewrite and the human's call.
