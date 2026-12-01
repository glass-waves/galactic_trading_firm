//! cross-ticker `max_concurrent_positions` in the replay (`run_backtest_multi`),
//! mirroring the live book: a flat ticker may not enter while the others hold the cap.

use std::collections::HashMap;

use serde_json::json;
use engine::TradeRecord;
use types::action::{ActionConfig, ActionPhase};
use types::market::{Candle, Timescale};
use types::scoring::{AggregationMethod, ScoringConfig};
use types::test_fixtures::*;

use backtest::{run_backtest, run_backtest_multi, BacktestConfig, BacktestData, BacktestResult};

fn action(action_type: &str, id: &str, phase: ActionPhase, params: Vec<(&str, serde_json::Value)>) -> ActionConfig {
    ActionConfig {
        action_type: action_type.to_string(),
        instance_id: id.to_string(),
        phase,
        enabled: true,
        priority: 0,
        params: params.into_iter().map(|(k, v)| (k.to_string(), v)).collect(),
        last_modified_by: None,
        last_modified_at: None,
        modification_reason: None,
    }
}

fn config(ticker: &str) -> BacktestConfig {
    BacktestConfig {
        ticker: ticker.to_string(),
        initial_capital: 10_000.0,
        indicator_configs: vec![
            make_indicator_config("rsi", "rsi_5m", Timescale::FiveMinute, 1.0, vec![("period", json!(14))]),
            make_indicator_config("ema", "ema_5m", Timescale::FiveMinute, 0.5, vec![("period", json!(10))]),
        ],
        action_configs: vec![
            action("score_threshold_entry", "e1", ActionPhase::Entry,
                vec![("entry_threshold", json!(0.5)), ("short_threshold", json!(-0.5))]),
            action("atr_trailing_stop", "ts1", ActionPhase::Exit,
                vec![("atr_period", json!(14)), ("multiplier", json!(2.0))]),
        ],
        scoring_config: ScoringConfig {
            timescale_weights: vec![(Timescale::FiveMinute, 1.0)].into_iter().collect(),
            entry_threshold: 0.5,
            exit_threshold: -0.3,
            aggregation: AggregationMethod::WeightedSum,
            hard_gate_timescales: vec![],
            agreement: None,
            dynamic_fusion: None,
            hard_gate_indicators: HashMap::new(),
            hourly_exit_override: None,
        },
        cost_config: None,
        session_config: None,
        window_exit_overrides: HashMap::new(),
        record_ticks: true,
    }
}

/// up / down legs repeated, so the engine opens and closes several positions.
fn swings(base: f64, legs: usize, offset_bars: usize) -> BacktestData {
    let mut ohlcv = Vec::new();
    let mut level = base;
    for leg in 0..legs {
        let part = if leg % 2 == 0 {
            trending_up_ohlcv(30, level, 1.0)
        } else {
            trending_down_ohlcv(30, level, 1.0)
        };
        level = part.last().unwrap().3;
        ohlcv.extend(part);
    }
    let ts = sequential_timestamps(ohlcv.len() + offset_bars);
    let candles: Vec<Candle> = ohlcv
        .iter()
        .zip(ts[offset_bars..].iter())
        .map(|(&(o, h, l, c, v), &timestamp)| Candle { timestamp, open: o, high: h, low: l, close: c, volume: v })
        .collect();
    let mut m = HashMap::new();
    m.insert(Timescale::FiveMinute, candles);
    BacktestData { candles: m, primary_timescale: Timescale::FiveMinute, cross_by_ts: None }
}

/// every field the reports read, including the per-tick dump.
fn fingerprint(r: &BacktestResult) -> String {
    let ticks: Vec<String> = r
        .ticks
        .iter()
        .map(|t| format!("{}|{}|{}|{}|{}|{}", t.timestamp, t.composite, t.position, t.event, t.entry_blocked_by, t.near_miss))
        .collect();
    format!("{}\n{}", serde_json::to_string(r).unwrap(), ticks.join("\n"))
}

fn overlaps(a: &TradeRecord, b: &TradeRecord) -> bool {
    a.entry_time < b.exit_time && b.entry_time < a.exit_time
}

#[test]
fn single_ticker_is_bit_identical_to_run_backtest() {
    let run = (config("SPY"), swings(100.0, 6, 0));
    let solo = run_backtest(&run.0, &run.1).unwrap();
    assert!(!solo.trades.is_empty(), "fixture must trade");
    for cap in [None, Some(1), Some(3)] {
        let multi = run_backtest_multi(std::slice::from_ref(&run), cap);
        assert_eq!(multi.len(), 1);
        assert_eq!(fingerprint(multi[0].as_ref().unwrap()), fingerprint(&solo), "cap {cap:?}");
    }
}

#[test]
fn cap_one_blocks_the_overlapping_second_entry() {
    // identical price paths: both tickers signal on the same bars, so every entry overlaps
    let runs = vec![(config("SPY"), swings(100.0, 6, 0)), (config("QQQ"), swings(100.0, 6, 0))];
    let free: Vec<BacktestResult> = run_backtest_multi(&runs, None).into_iter().map(Result::unwrap).collect();
    let capped: Vec<BacktestResult> = run_backtest_multi(&runs, Some(1)).into_iter().map(Result::unwrap).collect();

    let free_n: usize = free.iter().map(|r| r.trades.len()).sum();
    let capped_n: usize = capped.iter().map(|r| r.trades.len()).sum();
    assert!(free[0].trades.iter().any(|a| free[1].trades.iter().any(|b| overlaps(a, b))), "fixture must overlap uncapped");
    assert!(capped_n < free_n, "cap 1 must drop trades ({capped_n} vs {free_n})");

    // the first ticker in config order is ticked first at equal timestamps: it is unaffected
    assert_eq!(fingerprint(&capped[0]), fingerprint(&free[0]));
    // never two positions at once
    for a in &capped[0].trades {
        for b in &capped[1].trades {
            assert!(!overlaps(a, b), "overlap under cap 1: {a:?} / {b:?}");
        }
    }
    // the second ticker's dump shows the cross-ticker gate
    assert!(capped[1].ticks.iter().any(|t| t.entry_blocked_by == "entries_blocked"));
}

#[test]
fn cap_never_hit_is_identical_to_independent_replays() {
    let runs = vec![
        (config("SPY"), swings(100.0, 6, 0)),
        (config("QQQ"), swings(300.0, 5, 7)),
    ];
    let solo: Vec<BacktestResult> = runs.iter().map(|(c, d)| run_backtest(c, d).unwrap()).collect();
    for cap in [None, Some(2), Some(5)] {
        let multi = run_backtest_multi(&runs, cap);
        for (m, s) in multi.iter().zip(&solo) {
            assert_eq!(fingerprint(m.as_ref().unwrap()), fingerprint(s), "cap {cap:?}");
        }
    }
}

#[test]
fn a_failing_ticker_does_not_stop_the_others() {
    let mut bad = config("QQQ");
    bad.indicator_configs.push(make_indicator_config("nonexistent_indicator", "x", Timescale::FiveMinute, 1.0, vec![]));
    let runs = vec![(config("SPY"), swings(100.0, 4, 0)), (bad, swings(100.0, 4, 0))];
    let out = run_backtest_multi(&runs, Some(1));
    assert!(out[0].is_ok());
    assert!(out[1].is_err());
}
