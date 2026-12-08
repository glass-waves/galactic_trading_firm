use engine::candle_aggregator::CandleAggregator;
use std::collections::HashMap;
use std::io::Read;

use chrono::{DateTime, Utc};
use chrono::Timelike;

use engine::TradingEngine;
use types::action::{ActionConfig, ExitReason, Position, TradeDirection};
use types::indicator::IndicatorConfig;
use types::market::{Candle, CrossContext, MarketState, Timescale};
use types::scoring::{ScoringConfig, TimescaleScores};
use types::tick_result::TickEvent;

use actions::{build_actions, default_action_registry};
use indicators::{build_indicators, default_indicator_registry};

use crate::report::{compute_metrics, BacktestResult};

/// cost model for realistic backtest fills.
#[derive(Debug, Clone)]
pub struct BacktestCostConfig {
    /// slippage in basis points applied to each fill.
    pub slippage_bps: f64,
    /// half the bid-ask spread in dollars (added to buys, subtracted from sells).
    pub half_spread: f64,
    /// commission per share (0.0 for commission-free brokers like alpaca).
    pub commission_per_share: f64,
    /// SEC fee per million dollars of sell-side proceeds.
    pub sec_fee_per_million: f64,
    /// FINRA TAF per share on sell-side.
    pub finra_taf_per_share: f64,
}

impl Default for BacktestCostConfig {
    fn default() -> Self {
        Self {
            slippage_bps: 0.0,
            half_spread: 0.0,
            commission_per_share: 0.0,
            sec_fee_per_million: 0.0,
            finra_taf_per_share: 0.0,
        }
    }
}

impl BacktestCostConfig {
    /// apply cost model to an entry fill. a long BUYS (pays up), a short SELLS
    /// (receives less). before 2026-09-12 this was direction-blind, which credited
    /// every short with favourable slippage on both legs (~$4.5/trade at 36 % sizing).
    pub fn adjust_entry_price(&self, raw_price: f64, direction: TradeDirection) -> f64 {
        let cost = raw_price * self.slippage_bps / 10_000.0 + self.half_spread;
        match direction {
            TradeDirection::Long => raw_price + cost,
            TradeDirection::Short => raw_price - cost,
        }
    }

    /// apply cost model to an exit fill. a long SELLS (receives less), a short
    /// BUYS back (pays up).
    pub fn adjust_exit_price(&self, raw_price: f64, direction: TradeDirection) -> f64 {
        let cost = raw_price * self.slippage_bps / 10_000.0 + self.half_spread;
        match direction {
            TradeDirection::Long => raw_price - cost,
            TradeDirection::Short => raw_price + cost,
        }
    }

    /// compute sell-side regulatory fees for a trade.
    pub fn sell_side_fees(&self, exit_price: f64, shares: f64) -> f64 {
        let proceeds = exit_price * shares;
        let sec = proceeds / 1_000_000.0 * self.sec_fee_per_million;
        let taf = shares * self.finra_taf_per_share;
        let commission = shares * self.commission_per_share;
        sec + taf + commission
    }
}

/// configuration for a backtest run.
#[derive(Debug, Clone)]
pub struct BacktestConfig {
    pub ticker: String,
    pub initial_capital: f64,
    pub indicator_configs: Vec<IndicatorConfig>,
    pub action_configs: Vec<ActionConfig>,
    pub scoring_config: ScoringConfig,
    /// optional cost model. defaults to zero costs if None.
    pub cost_config: Option<BacktestCostConfig>,
    /// optional session config for enforcing time/position constraints.
    pub session_config: Option<types::config::SessionConfig>,
    /// per-window exit overrides (window name → exit params).
    pub window_exit_overrides: HashMap<String, engine::WindowExitOverrides>,
    /// when true, `BacktestResult.ticks` carries one `TickRow` per primary bar
    /// (scores, position state, gate / near-miss diagnostics) for offline analysis.
    pub record_ticks: bool,
}

/// one row of the per-tick diagnostic dump (`--dump-ticks`).
#[derive(Debug, Clone)]
pub struct TickRow {
    pub timestamp: DateTime<Utc>,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub volume: f64,
    pub session_vwap: f64,
    pub composite: f64,
    pub one_minute: Option<f64>,
    pub five_minute: Option<f64>,
    pub one_hour: Option<f64>,
    /// "long" / "short" / "" — position held *before* this tick's signals are applied
    pub position: &'static str,
    pub unrealized_pct: Option<f64>,
    pub hold_min: Option<i64>,
    /// "open" / "close" / ""
    pub event: &'static str,
    pub entry_reason: String,
    pub entry_blocked_by: String,
    pub near_miss: String,
    /// per-indicator scores and `{id}.{meta}` values, as the entry windows see them.
    pub indicator_scores: HashMap<String, Option<f64>>,
}

/// historical candle data for replay, keyed by timescale.
#[derive(Debug, Clone)]
pub struct BacktestData {
    pub candles: HashMap<Timescale, Vec<Candle>>,
    /// which timescale drives the tick loop. each candle in this
    /// timescale produces one tick.
    pub primary_timescale: Timescale,
    /// optional cross-ticker context keyed by bar timestamp (see `--cross-index`).
    pub cross_by_ts: Option<HashMap<DateTime<Utc>, CrossContext>>,
}

/// rolling candle window per timescale, matching the live `MarketStateBuilder::new(200)`.
pub const LIVE_CANDLE_WINDOW: usize = 200;

/// parse "HH:MM" to minutes since midnight.
fn parse_hm_to_minutes(s: &str) -> Option<u32> {
    let parts: Vec<&str> = s.split(':').collect();
    if parts.len() == 2 {
        let h: u32 = parts[0].parse().ok()?;
        let m: u32 = parts[1].parse().ok()?;
        Some(h * 60 + m)
    } else {
        None
    }
}

/// check if a timestamp (in UTC) is within the session constraint window.
/// session config times are in US Eastern; convert UTC timestamp before comparing.
/// returns true if entry is allowed at this time.
fn entry_allowed(
    timestamp: &DateTime<chrono::Utc>,
    session: &types::config::SessionConfig,
    first_candle_ts: &DateTime<chrono::Utc>,
) -> bool {
    // avoid_first_minutes: skip entries in the first N minutes of the session
    let elapsed_minutes = (*timestamp - *first_candle_ts).num_minutes();
    if elapsed_minutes < session.avoid_first_minutes as i64 {
        return false;
    }

    // no_new_entries_after: convert UTC to Eastern, then compare
    if let Some(cutoff_minutes) = parse_hm_to_minutes(&session.no_new_entries_after) {
        let eastern = chrono_tz::US::Eastern;
        let local = timestamp.with_timezone(&eastern);
        let current_minutes = local.hour() * 60 + local.minute();
        if current_minutes >= cutoff_minutes {
            return false;
        }
    }

    true
}

/// a point on the tick-level equity curve, used for intra-trade drawdown tracking.
#[derive(Debug, Clone)]
pub struct TickEquityPoint {
    pub timestamp: DateTime<chrono::Utc>,
    pub equity: f64,
}

/// run a backtest: replay historical data through a trading engine and collect results.
///
/// one ticker, no cross-ticker position cap. `run_backtest_multi` drives several of
/// these in lockstep and enforces `session.max_concurrent_positions` like the live book.
pub fn run_backtest(config: &BacktestConfig, data: &BacktestData) -> Result<BacktestResult, String> {
    let mut replay = TickerReplay::new(config, data)?;
    while !replay.done() {
        replay.step(false);
    }
    Ok(replay.finish())
}

/// run several tickers' backtests in lockstep and enforce a cross-ticker position cap,
/// mirroring the live book (`data_feed::book::Book::on_bar`): before a ticker's bar, if it
/// holds no position and the other tickers hold `>= cap` positions, its entries are
/// blocked (`MarketState.entries_blocked`); exits always run.
///
/// candle streams are merged by timestamp. at equal timestamps tickers are ticked in
/// the order of `runs` (the config's ticker order) — live order is bar arrival order,
/// which is nondeterministic; the replay must be deterministic.
///
/// a ticker "holds" a position from its entry signal (the fill is deferred to the next
/// bar's open) until its exit signal — what the live engine's `has_position` reports.
///
/// `cap = None` runs every ticker independently (identical to `run_backtest` per ticker).
/// results come back in the order of `runs`.
pub fn run_backtest_multi(
    runs: &[(BacktestConfig, BacktestData)],
    cap: Option<usize>,
) -> Vec<Result<BacktestResult, String>> {
    let mut replays: Vec<Result<TickerReplay<'_>, String>> =
        runs.iter().map(|(c, d)| TickerReplay::new(c, d)).collect();

    loop {
        // earliest pending bar across all tickers
        let next_ts = replays
            .iter()
            .filter_map(|r| r.as_ref().ok().and_then(|r| r.next_timestamp()))
            .min();
        let Some(ts) = next_ts else { break };

        for idx in 0..replays.len() {
            let due = matches!(&replays[idx], Ok(r) if r.next_timestamp() == Some(ts));
            if !due {
                continue;
            }
            let block_if_flat = match cap {
                Some(cap) => {
                    let others = replays
                        .iter()
                        .enumerate()
                        .filter(|(j, r)| *j != idx && matches!(r, Ok(r) if r.holds_position()))
                        .count();
                    others >= cap
                }
                None => false,
            };
            if let Ok(r) = replays[idx].as_mut() {
                r.step(block_if_flat);
            }
        }
    }

    replays.into_iter().map(|r| r.map(TickerReplay::finish)).collect()
}

// deferred fill state for next-bar execution.
// when the engine signals an entry/exit, we undo it and re-execute on the next bar.
struct DeferredEntry {
    position: Position,
    scores: TimescaleScores,
    entry_reason: String,
}
struct DeferredExit {
    exit_reason: ExitReason,
    scores: TimescaleScores,
}

/// one ticker's replay state, stepped one primary bar at a time.
struct TickerReplay<'a> {
    config: &'a BacktestConfig,
    data: &'a BacktestData,
    primary_candles: &'a [Candle],
    engine: TradingEngine,
    cost: BacktestCostConfig,
    start_time: DateTime<Utc>,
    end_time: DateTime<Utc>,
    aggregator: Option<CandleAggregator>,
    /// 1-based index of the next primary bar to replay
    next: usize,
    // track entry scores per position so we can pair them with exit scores
    pending_entry_scores: Option<TimescaleScores>,
    trade_scores: Vec<(TimescaleScores, TimescaleScores)>,
    // track entry reasons per trade (e.g. "window:candle_reversal")
    pending_entry_reason: Option<String>,
    trade_entry_reasons: Vec<String>,
    deferred_entry: Option<DeferredEntry>,
    deferred_exit: Option<DeferredExit>,
    // cumulative VWAP tracking
    cum_tp_vol: f64, // sum(typical_price * volume)
    cum_vol: f64,    // sum(volume)
    vwap_day: Option<chrono::NaiveDate>,
    // tick-level equity tracking for drawdown
    tick_equity_curve: Vec<TickEquityPoint>,
    realized_pnl: f64,
    ticks: Vec<TickRow>,
    // score diagnostics for no-trade day analysis
    max_composite: f64,
    max_composite_time: Option<DateTime<Utc>>,
    positive_score_ticks: usize,
    total_ticks: usize,
}

impl<'a> TickerReplay<'a> {
    fn new(config: &'a BacktestConfig, data: &'a BacktestData) -> Result<Self, String> {
        let ind_reg = default_indicator_registry();
        let indicators = build_indicators(&config.indicator_configs, &ind_reg)?;

        let act_reg = default_action_registry();
        let actions = build_actions(&config.action_configs, &act_reg)?;

        let mut engine = TradingEngine::new(
            indicators,
            config.indicator_configs.clone(),
            config.scoring_config.clone(),
            actions.entry,
            actions.monitor,
            actions.exit,
            actions.sizing,
            config.ticker.clone(),
            config.initial_capital,
            config.session_config.clone(),
        );

        // extract max_hold_ms from action configs for position context meta-indicators
        let max_hold_ms = config
            .action_configs
            .iter()
            .find(|a| a.action_type == "max_hold_timeout")
            .and_then(|a| a.params.get("max_hold_ms"))
            .and_then(|v| v.as_i64())
            .unwrap_or(2_700_000);
        engine.set_max_hold_ms(max_hold_ms);

        // apply per-window exit overrides
        let mut window_overrides = engine::window_exit_overrides_from_configs(&config.action_configs);
        window_overrides.extend(config.window_exit_overrides.clone());
        if !window_overrides.is_empty() {
            engine.set_window_exit_overrides(window_overrides);
        }

        let cost = config.cost_config.clone().unwrap_or_default();

        let primary_candles = data
            .candles
            .get(&data.primary_timescale)
            .ok_or_else(|| format!("no candles for primary timescale {:?}", data.primary_timescale))?;

        if primary_candles.is_empty() {
            return Err("no candle data provided".to_string());
        }

        let start_time = primary_candles.first().unwrap().timestamp;
        let end_time = primary_candles.last().unwrap().timestamp;

        // same rolling-window size as the live trader's per-book builder: session.max_candle_window or 200
        let window = config.session_config.as_ref().and_then(|s| s.max_candle_window).unwrap_or(LIVE_CANDLE_WINDOW);
        let aggregator = if data.primary_timescale == Timescale::OneMinute {
            Some(CandleAggregator::new(window))
        } else {
            None
        };

        Ok(Self {
            config,
            data,
            primary_candles: primary_candles.as_slice(),
            engine,
            cost,
            start_time,
            end_time,
            aggregator,
            next: 1,
            pending_entry_scores: None,
            trade_scores: Vec::new(),
            pending_entry_reason: None,
            trade_entry_reasons: Vec::new(),
            deferred_entry: None,
            deferred_exit: None,
            cum_tp_vol: 0.0,
            cum_vol: 0.0,
            vwap_day: None,
            tick_equity_curve: Vec::new(),
            realized_pnl: 0.0,
            ticks: Vec::new(),
            max_composite: f64::NEG_INFINITY,
            max_composite_time: None,
            positive_score_ticks: 0,
            total_ticks: 0,
        })
    }

    fn done(&self) -> bool {
        self.next > self.primary_candles.len()
    }

    fn next_timestamp(&self) -> Option<DateTime<Utc>> {
        self.primary_candles.get(self.next - 1).map(|c| c.timestamp)
    }

    /// whether this ticker counts against the cross-ticker cap right now: an entry
    /// signalled (fill pending) or a position held whose exit has not been signalled.
    fn holds_position(&self) -> bool {
        self.deferred_entry.is_some()
            || (self.engine.has_position() && self.deferred_exit.is_none())
    }

    /// replay the next primary bar. `block_if_flat`: the cross-ticker cap is reached,
    /// so if this ticker holds no position after this bar's deferred fills, entries
    /// are blocked for this tick (exits still run).
    fn step(&mut self, block_if_flat: bool) {
        let i = self.next;
        self.next += 1;
        let primary_candles = self.primary_candles;
        let config = self.config;
        let last_candle = &primary_candles[i - 1];

        // the backtest's bar gate, the twin of the live trader's (`session_clock::bar_reaches_engine`):
        // a bar outside 09:30–16:00 ET — pre-market, after-hours or the exchanges' overnight session
        // (21:00–04:00 ET, since 2026-12-06) — never reaches the aggregator, an indicator or a fill,
        // whatever cache or csv it came from. the bar caches are regular-hours only, so this changes
        // no replay; it is the guarantee.
        if !crate::alpaca_loader::is_regular_hours(last_candle.timestamp) {
            return;
        }

        // session VWAP resets on each new eastern date, exactly like the live
        // MarketStateBuilder (before 2026-09-26 it accumulated over the whole lookback,
        // which made vwap_distance disagree with the live trader)
        let bar_day = last_candle.timestamp.with_timezone(&chrono_tz::US::Eastern).date_naive();
        if self.vwap_day != Some(bar_day) {
            self.vwap_day = Some(bar_day);
            self.cum_tp_vol = 0.0;
            self.cum_vol = 0.0;
        }
        // update cumulative VWAP
        let typical_price = (last_candle.high + last_candle.low + last_candle.close) / 3.0;
        self.cum_tp_vol += typical_price * last_candle.volume;
        self.cum_vol += last_candle.volume;
        let session_vwap = if self.cum_vol > 0.0 { self.cum_tp_vol / self.cum_vol } else { last_candle.close };

        // execute deferred fills from previous bar's signals at this bar's open
        if let Some(entry) = self.deferred_entry.take() {
            let adjusted_fill = self.cost.adjust_entry_price(last_candle.open, entry.position.direction);
            let _ = self.engine.force_open_position(
                entry.position.ticker,
                entry.position.direction,
                adjusted_fill,
                entry.position.size,
                last_candle.timestamp,
            );
            self.pending_entry_scores = Some(entry.scores);
            self.pending_entry_reason = Some(entry.entry_reason);
        }

        if let Some(exit) = self.deferred_exit.take() {
            let exit_direction = self.engine.current_position().map(|p| p.direction).unwrap_or(TradeDirection::Long);
            let adjusted_fill = self.cost.adjust_exit_price(last_candle.open, exit_direction);
            if let Some(trade) = self.engine.force_close_position(
                adjusted_fill,
                last_candle.timestamp,
                exit.exit_reason,
            ) {
                self.realized_pnl += trade.pnl;
                let entry_scores = self.pending_entry_scores.take().unwrap_or_default();
                self.trade_scores.push((entry_scores, exit.scores));
                self.trade_entry_reasons.push(self.pending_entry_reason.take().unwrap_or_default());
            }
        }

        // build the per-timescale windows exactly as the live engine does: feed the
        // 1-minute bar through the same CandleAggregator, which yields completed
        // 5m/1h candles plus the IN-PROGRESS candle built only from bars seen so far.
        //
        // (the previous implementation pre-aggregated the whole series and included
        // any candle whose bucket had *started* — so at 09:31 the engine saw the
        // completed 09:30–09:34 five-minute candle and the 09:30–10:29 hourly
        // candle, closes included. every backtest result before 2026-09-11 has
        // that look-ahead in it.)
        let candle_map: HashMap<Timescale, Vec<Candle>> = if let Some(agg) = self.aggregator.as_mut() {
            agg.on_candle(last_candle.clone());
            agg.candle_windows()
        } else {
            // non-1-minute primary (legacy csv mode): only the primary series is
            // available, growing window, no higher timescales.
            let mut m = HashMap::new();
            m.insert(self.data.primary_timescale, primary_candles[..i].to_vec());
            m
        };

        // cross-ticker capacity (live book.rs): a flat ticker may not enter while the
        // other tickers already hold the cap. a ticker with a position still ticks normally.
        let entries_blocked = block_if_flat && !self.engine.has_position();

        let mut market = MarketState {
            last_price: last_candle.close,
            bid: last_candle.close - 0.01,
            ask: last_candle.close + 0.01,
            timestamp: last_candle.timestamp,
            candles: candle_map,
            spread: 0.02,
            session_vwap,
            session_volume: self.cum_vol,
            position_context: None,
            session_progress: None,
            entries_blocked,
            total_deployed_capital: None,
            total_initial_capital: None,
            index_return: None,
            cross_ticker_correlation: None,
            cross: self.data.cross_by_ts.as_ref().and_then(|m| m.get(&last_candle.timestamp).copied()),
        };

        // position state as the engine sees it going into this tick
        let (pos_str, pos_unreal, pos_hold) = match self.engine.current_position() {
            Some(p) => (
                match p.direction {
                    TradeDirection::Long => "long",
                    TradeDirection::Short => "short",
                },
                Some(p.unrealized_pnl_pct),
                Some((last_candle.timestamp - p.entry_time).num_minutes()),
            ),
            None => ("", None, None),
        };

        let result = self.engine.on_tick(&mut market);

        if config.record_ticks {
            self.ticks.push(TickRow {
                timestamp: last_candle.timestamp,
                open: last_candle.open,
                high: last_candle.high,
                low: last_candle.low,
                close: last_candle.close,
                volume: last_candle.volume,
                session_vwap,
                composite: result.scores.composite,
                one_minute: result.scores.one_minute,
                five_minute: result.scores.five_minute,
                one_hour: result.scores.one_hour,
                position: pos_str,
                unrealized_pct: pos_unreal,
                hold_min: pos_hold,
                event: match result.event {
                    TickEvent::PositionOpened => "open",
                    TickEvent::PositionClosed => "close",
                    TickEvent::Nothing => "",
                },
                entry_reason: result.entry_reason.clone(),
                entry_blocked_by: result.entry_blocked_by.clone().unwrap_or_default(),
                near_miss: result.near_miss.clone().unwrap_or_default(),
                indicator_scores: result.scores.indicator_scores.clone().unwrap_or_default(),
            });
        }

        // track score diagnostics
        self.total_ticks += 1;
        if result.scores.composite > self.max_composite {
            self.max_composite = result.scores.composite;
            self.max_composite_time = Some(last_candle.timestamp);
        }
        if result.scores.composite > 0.0 {
            self.positive_score_ticks += 1;
        }

        match &result.event {
            TickEvent::PositionOpened => {
                if i < primary_candles.len() {
                    // undo the position and defer to next bar
                    let entry_blocked = config.session_config.as_ref().is_some_and(|sc| {
                        !entry_allowed(&last_candle.timestamp, sc, &self.start_time)
                    });

                    if let Some(pos) = self.engine.undo_last_open() {
                        if !entry_blocked {
                            self.deferred_entry = Some(DeferredEntry {
                                position: pos,
                                scores: result.scores.clone(),
                                entry_reason: result.entry_reason.clone(),
                            });
                        }
                        // if blocked, the undo already removed it — signal dropped
                    }
                }
                // if last bar, signal is dropped (no next bar to fill).
                // undo the position since we can't defer.
                else {
                    self.engine.undo_last_open();
                }
            }
            TickEvent::PositionClosed => {
                if i < primary_candles.len() {
                    // undo the close and defer to next bar
                    if let Some(trade) = self.engine.undo_last_close() {
                        self.deferred_exit = Some(DeferredExit {
                            exit_reason: trade.exit_reason.clone(),
                            scores: result.scores.clone(),
                        });
                    }
                } else {
                    // last bar — exit stays at close (can't defer)
                    let entry_scores = self.pending_entry_scores.take().unwrap_or_default();
                    self.trade_scores.push((entry_scores, result.scores.clone()));
                    self.trade_entry_reasons.push(self.pending_entry_reason.take().unwrap_or_default());
                    if let Some(trade) = self.engine.completed_trades().last() {
                        self.realized_pnl += trade.pnl;
                    }
                }
            }
            TickEvent::Nothing => {}
        }

        // track tick-level equity (realized + unrealized)
        let unrealized = self
            .engine
            .current_position()
            .map(|p| p.unrealized_pnl)
            .unwrap_or(0.0);
        self.tick_equity_curve.push(TickEquityPoint {
            timestamp: last_candle.timestamp,
            equity: config.initial_capital + self.realized_pnl + unrealized,
        });
    }

    fn finish(self) -> BacktestResult {
        // any deferred signals that never got filled (data ended) are dropped
        let trades = self.engine.completed_trades().to_vec();
        let (metrics, equity_curve) = compute_metrics(
            &trades,
            self.config.initial_capital,
            self.start_time,
            self.end_time,
            &self.tick_equity_curve,
        );

        // normalize max_composite if no ticks processed
        let max_composite = if self.max_composite == f64::NEG_INFINITY { 0.0 } else { self.max_composite };

        BacktestResult {
            config_id: "backtest".to_string(),
            ticker: self.config.ticker.clone(),
            start_time: self.start_time,
            end_time: self.end_time,
            initial_capital: self.config.initial_capital,
            trades,
            trade_scores: self.trade_scores,
            trade_entry_reasons: self.trade_entry_reasons,
            equity_curve,
            metrics,
            max_composite,
            max_composite_time: self.max_composite_time,
            positive_score_ticks: self.positive_score_ticks,
            total_ticks: self.total_ticks,
            ticks: self.ticks,
        }
    }
}

/// parse candle data from CSV format: timestamp_epoch,open,high,low,close,volume
pub fn load_candles_from_csv<R: Read>(reader: R) -> Result<Vec<Candle>, String> {
    let mut rdr = csv::ReaderBuilder::new()
        .has_headers(true)
        .from_reader(reader);

    let mut candles = Vec::new();
    for result in rdr.records() {
        let record = result.map_err(|e| format!("csv parse error: {}", e))?;
        if record.len() < 6 {
            return Err(format!("expected 6 fields, got {}", record.len()));
        }

        let ts_epoch: i64 = record[0]
            .parse()
            .map_err(|e| format!("bad timestamp: {}", e))?;
        let timestamp = DateTime::from_timestamp(ts_epoch, 0)
            .ok_or_else(|| format!("invalid timestamp: {}", ts_epoch))?;

        let open: f64 = record[1].parse().map_err(|e| format!("bad open: {}", e))?;
        let high: f64 = record[2].parse().map_err(|e| format!("bad high: {}", e))?;
        let low: f64 = record[3].parse().map_err(|e| format!("bad low: {}", e))?;
        let close: f64 = record[4].parse().map_err(|e| format!("bad close: {}", e))?;
        let volume: f64 = record[5]
            .parse()
            .map_err(|e| format!("bad volume: {}", e))?;

        candles.push(Candle {
            timestamp,
            open,
            high,
            low,
            close,
            volume,
        });
    }

    Ok(candles)
}
