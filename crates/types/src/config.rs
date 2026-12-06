use std::collections::HashMap;

use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};

use crate::action::ActionConfig;
use crate::indicator::IndicatorConfig;
use crate::scoring::ScoringConfig;

/// complete strategy configuration. this is what gets serialized to
/// the database as the config blob. the execution engine deserializes
/// this on startup and on hot-reload.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct StrategyConfig {
    /// schema version for forward compatibility.
    pub schema_version: String,

    /// config metadata
    pub config_id: i64,
    pub created_at: DateTime<Utc>,
    pub created_by: String,
    pub parent_config_id: Option<i64>,

    /// instruments this config applies to.
    pub tickers: Vec<String>,

    /// all indicator instances (the sensing tool belt).
    pub indicators: Vec<IndicatorConfig>,

    /// all action instances (the doing tool belt).
    pub actions: Vec<ActionConfig>,

    /// scoring pipeline configuration.
    pub scoring: ScoringConfig,

    /// session-level rules.
    pub session: SessionConfig,

    /// per-ticker parameter overrides. each ticker inherits the base config
    /// and can override specific knobs. missing tickers use the base config as-is.
    #[serde(default)]
    pub ticker_overrides: HashMap<String, TickerOverrides>,
}

/// per-ticker parameter overrides. all fields are optional — `None` means
/// inherit from the base config. applied via `apply()` before engine construction.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct TickerOverrides {
    /// override the entry threshold (both scoring config and action param).
    #[serde(default)]
    pub entry_threshold: Option<f64>,

    /// override the exit threshold.
    #[serde(default)]
    pub exit_threshold: Option<f64>,

    /// override specific indicator weights by instance_id.
    #[serde(default)]
    pub indicator_weights: HashMap<String, f64>,

    /// override max hold time in ms.
    #[serde(default)]
    pub max_hold_ms: Option<i64>,

    /// override fixed_pct_stop stop_loss_pct.
    #[serde(default)]
    pub stop_loss_pct: Option<f64>,

    /// override atr_trailing_stop multiplier.
    #[serde(default)]
    pub atr_multiplier: Option<f64>,

    /// override sizing fraction (fixed_fractional or volatility_scaled base).
    #[serde(default)]
    pub sizing_fraction: Option<f64>,
}

impl TickerOverrides {
    /// apply overrides to a mutable strategy config.
    pub fn apply(&self, config: &mut StrategyConfig) {
        if let Some(thresh) = self.entry_threshold {
            config.scoring.entry_threshold = thresh;
            for action in &mut config.actions {
                if action.action_type == "score_threshold_entry" {
                    action.params.insert("entry_threshold".to_string(), serde_json::json!(thresh));
                }
            }
        }
        if let Some(thresh) = self.exit_threshold {
            config.scoring.exit_threshold = thresh;
        }
        for (instance_id, &weight) in &self.indicator_weights {
            for indicator in &mut config.indicators {
                if indicator.instance_id == *instance_id {
                    indicator.weight = weight;
                }
            }
        }
        if let Some(ms) = self.max_hold_ms {
            for action in &mut config.actions {
                if action.action_type == "max_hold_timeout" {
                    action.params.insert("max_hold_ms".to_string(), serde_json::json!(ms));
                }
            }
        }
        if let Some(pct) = self.stop_loss_pct {
            for action in &mut config.actions {
                if action.action_type == "fixed_pct_stop" {
                    action.params.insert("stop_loss_pct".to_string(), serde_json::json!(pct));
                }
            }
        }
        if let Some(mult) = self.atr_multiplier {
            for action in &mut config.actions {
                if action.action_type == "atr_trailing_stop" {
                    action.params.insert("multiplier".to_string(), serde_json::json!(mult));
                }
            }
        }
        if let Some(frac) = self.sizing_fraction {
            for action in &mut config.actions {
                if action.action_type == "fixed_fractional" {
                    action.params.insert("fraction".to_string(), serde_json::json!(frac));
                }
                if action.action_type == "volatility_scaled" {
                    action.params.insert("base_fraction".to_string(), serde_json::json!(frac));
                }
            }
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SessionConfig {
    /// don't open new positions after this time (HH:MM, exchange local).
    pub no_new_entries_after: String,

    /// force close all positions by this time.
    #[serde(default)]
    pub force_exit_by: String,

    /// skip the first N minutes of the session (opening volatility).
    pub avoid_first_minutes: u32,

    /// maximum concurrent positions.
    pub max_concurrent_positions: u32,

    /// maximum capital deployed as fraction of total.
    pub max_capital_deployed_pct: f64,

    /// minimum milliseconds between closing a position and opening a new one.
    #[serde(default)]
    pub entry_cooldown_ms: i64,

    /// if cumulative realized losses exceed this fraction of initial capital,
    /// block new entries for the rest of the session.
    #[serde(default)]
    pub max_daily_loss_pct: Option<f64>,

    /// hard cap on a single position as a fraction of available capital.
    /// applied after sizing actions; `None` means clamp to 1.0 (never exceed
    /// available capital). this is a safety clamp, not a sizing knob.
    #[serde(default)]
    pub max_position_pct: Option<f64>,

    /// calendar days of 1-minute history this config needs to warm its candle windows
    /// (e.g. an hourly indicator that reads ~14 sessions needs ≥ 22). `None` = the
    /// trader's default (8). the live trader warms each symbol with the max over the
    /// books trading it; the backtest uses it when `--lookback-days` is absent.
    /// absent from (and not written into) blobs that do not set it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub warmup_days: Option<u32>,

    /// 1-minute candles each engine keeps per ticker (`None` = 200, about 3.3 hours). a book whose
    /// indicators read several sessions of 1-minute bars (`opening_range_relative`: 20 sessions ≈ 8,000)
    /// sets it; the trader's per-book builder and the backtest's aggregator both use it, so live and
    /// replay see the same window. absent from (and not written into) blobs that do not set it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub max_candle_window: Option<usize>,
}

impl SessionConfig {
    /// parse "HH:MM" string to minutes since midnight.
    pub fn parse_hm_to_minutes(s: &str) -> Option<u32> {
        let parts: Vec<&str> = s.split(':').collect();
        if parts.len() == 2 {
            let h: u32 = parts[0].parse().ok()?;
            let m: u32 = parts[1].parse().ok()?;
            Some(h * 60 + m)
        } else {
            None
        }
    }

    /// parse no_new_entries_after to minutes since midnight.
    pub fn no_new_entries_after_minutes(&self) -> Option<u32> {
        Self::parse_hm_to_minutes(&self.no_new_entries_after)
    }

    /// parse force_exit_by to minutes since midnight.
    pub fn force_exit_by_minutes(&self) -> Option<u32> {
        Self::parse_hm_to_minutes(&self.force_exit_by)
    }
}

/// a config knob that the engine does not act on (or cannot reach). produced by
/// [`validate`]; the trader logs each at load / hot-reload, the backtest prints them and
/// `scripts/pipeline/materialize.py::validate_blob` mirrors the same rule ids.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ConfigWarning {
    /// stable id, shared with the python mirror (e.g. "inert_max_capital_deployed_pct").
    pub rule: &'static str,
    pub message: String,
}

/// action types whose params `TickerOverrides::apply` rewrites with `sizing_fraction`.
const SIZING_FRACTION_READERS: [&str; 2] = ["fixed_fractional", "volatility_scaled"];

/// the live trader's missed-close net flattens every book at `force_exit_by` + this many
/// minutes (data_feed main.rs heartbeat arm).
const LIVE_CLOCK_NET_GRACE_MIN: u32 = 2;

/// lint a strategy config for knobs that do nothing. every rule was checked against the
/// engine / action code (see docs/plans/2026-12-01_reliability_and_autopromote.md §3); a
/// warning never blocks a load — it is reported so tuning does not chase inert fields.
pub fn validate(config: &StrategyConfig) -> Vec<ConfigWarning> {
    let mut out = Vec::new();
    let warn = |out: &mut Vec<ConfigWarning>, rule: &'static str, message: String| {
        out.push(ConfigWarning { rule, message })
    };
    let enabled = |t: &str| config.actions.iter().any(|a| a.enabled && a.action_type == t);

    // (a) the exposure cap in tick_loop only runs when MarketState.total_deployed_capital
    // is Some, and nothing (trader, backtest) ever sets it.
    if (config.session.max_capital_deployed_pct - 1.0).abs() > 1e-9 {
        warn(&mut out, "inert_max_capital_deployed_pct", format!(
            "session.max_capital_deployed_pct = {} does nothing: the engine reads it only when \
             MarketState.total_deployed_capital is set, and nothing sets it",
            config.session.max_capital_deployed_pct
        ));
    }

    // sizing: build_actions sorts enabled Sizing-phase actions by priority (stable, so ties
    // keep config order); tick_loop evaluates each and every sizing action returns Enter at
    // entry time, so each overwrites the previous fraction — the last one alone sizes.
    let mut sizing: Vec<&crate::action::ActionConfig> = config
        .actions
        .iter()
        .filter(|a| a.enabled && a.phase == crate::action::ActionPhase::Sizing)
        .collect();
    sizing.sort_by_key(|a| a.priority);
    let winner = sizing.last().copied();
    if sizing.len() > 1 {
        let order: Vec<String> = sizing.iter().map(|a| format!("{}({})", a.instance_id, a.action_type)).collect();
        warn(&mut out, "stacked_sizing", format!(
            "{} enabled sizing actions [{}]: the engine evaluates them in priority order (ties: config \
             order) and each overwrites the previous fraction, so only the last ({}) sizes positions",
            sizing.len(),
            order.join(", "),
            winner.map(|a| a.instance_id.as_str()).unwrap_or("")
        ));
    }

    // ticker overrides — TickerOverrides::apply only rewrites the params of specific actions.
    let mut tickers: Vec<&String> = config.ticker_overrides.keys().collect();
    tickers.sort();
    for t in tickers {
        let ov = &config.ticker_overrides[t];
        if !config.tickers.iter().any(|x| x == t) {
            warn(&mut out, "inert_ticker_override", format!(
                "ticker_overrides.{t}: {t} is not in the config's tickers, so the override is never applied"
            ));
        }
        if let Some(f) = ov.sizing_fraction {
            let live = winner.is_some_and(|w| SIZING_FRACTION_READERS.contains(&w.action_type.as_str()));
            if !live {
                warn(&mut out, "inert_sizing_fraction_override", format!(
                    "ticker_overrides.{t}.sizing_fraction = {f} does nothing: only fixed_fractional / \
                     volatility_scaled read it, and the sizing action that sizes positions is {}",
                    winner.map(|w| format!("{} ({})", w.instance_id, w.action_type)).unwrap_or_else(|| "none".into())
                ));
            }
        }
        if let Some(e) = ov.entry_threshold {
            if !enabled("score_threshold_entry") {
                warn(&mut out, "inert_entry_threshold_override", format!(
                    "ticker_overrides.{t}.entry_threshold = {e} does nothing: it reaches only \
                     score_threshold_entry (none enabled); scoring.entry_threshold is read by nothing \
                     in the engine and entry_window conditions carry their own thresholds"
                ));
            }
        }
        for (field, set, target) in [
            ("max_hold_ms", ov.max_hold_ms.is_some(), "max_hold_timeout"),
            ("stop_loss_pct", ov.stop_loss_pct.is_some(), "fixed_pct_stop"),
            ("atr_multiplier", ov.atr_multiplier.is_some(), "atr_trailing_stop"),
        ] {
            if set && !enabled(target) {
                warn(&mut out, "inert_ticker_override", format!(
                    "ticker_overrides.{t}.{field} does nothing: it only rewrites {target} params and no {target} is enabled"
                ));
            }
        }
        let mut ids: Vec<&String> = ov.indicator_weights.keys().collect();
        ids.sort();
        for id in ids {
            if !config.indicators.iter().any(|i| i.instance_id == *id) {
                warn(&mut out, "inert_ticker_override", format!(
                    "ticker_overrides.{t}.indicator_weights.{id} matches no indicator"
                ));
            }
        }
    }

    // force-exit reachability. tick_loop's safety net closes at the active window's
    // exit_overrides.force_exit_by, else session.force_exit_by, before any exit action
    // runs; the live trader also flattens every book at session.force_exit_by + 2 min.
    let session_force = config.session.force_exit_by_minutes();
    let closes: Vec<(&str, u32)> = config
        .actions
        .iter()
        .filter(|a| a.enabled && a.action_type == "session_close")
        .map(|a| {
            // same default as session_close_factory
            let t = a.params.get("force_exit_by").and_then(|v| v.as_str()).unwrap_or("15:55");
            (a.instance_id.as_str(), SessionConfig::parse_hm_to_minutes(t))
        })
        .filter_map(|(id, m)| m.map(|m| (id, m)))
        .collect();
    if let Some(s) = session_force {
        for (id, m) in &closes {
            if *m > s {
                warn(&mut out, "unreachable_session_close", format!(
                    "session_close {id} at {} is later than session.force_exit_by {}: the engine's \
                     safety net closes at force_exit_by first (live, the trader's clock flattens every \
                     book at force_exit_by + {LIVE_CLOCK_NET_GRACE_MIN} min)",
                    hm(*m), config.session.force_exit_by
                ));
            }
        }
    }
    for a in config.actions.iter().filter(|a| a.enabled && a.action_type == "entry_window") {
        let Some(w) = a
            .params
            .get("exit_overrides")
            .and_then(|o| o.get("force_exit_by"))
            .and_then(|v| v.as_str())
            .and_then(SessionConfig::parse_hm_to_minutes)
        else {
            continue;
        };
        if let Some((cid, c)) = closes.iter().filter(|(_, c)| *c < w).min_by_key(|(_, c)| *c) {
            warn(&mut out, "unreachable_window_force_exit", format!(
                "entry_window {} exit_overrides.force_exit_by {} is later than session_close {cid} at {}, \
                 which closes the position first",
                a.instance_id, hm(w), hm(*c)
            ));
        } else if let Some(s) = session_force {
            if w > s + LIVE_CLOCK_NET_GRACE_MIN {
                warn(&mut out, "unreachable_window_force_exit", format!(
                    "entry_window {} exit_overrides.force_exit_by {} is past session.force_exit_by {} + \
                     {LIVE_CLOCK_NET_GRACE_MIN} min: the backtest honours it but the live trader's clock \
                     flattens every book then, so live and replay diverge",
                    a.instance_id, hm(w), config.session.force_exit_by
                ));
            }
        }
    }
    out
}

fn hm(m: u32) -> String {
    format!("{:02}:{:02}", m / 60, m % 60)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::action::ActionPhase;
    use crate::market::Timescale;
    use crate::scoring::AggregationMethod;
    use std::collections::HashMap;

    #[test]
    fn test_strategy_config_roundtrip() {
        let config = StrategyConfig {
            schema_version: "0.1".to_string(),
            config_id: 1,
            created_at: Utc::now(),
            created_by: "test".to_string(),
            parent_config_id: None,
            tickers: vec!["SPY".to_string(), "QQQ".to_string()],
            indicators: vec![IndicatorConfig {
                indicator_type: "rsi".to_string(),
                instance_id: "rsi_14".to_string(),
                timescale: Timescale::FiveMinute,
                enabled: true,
                weight: 1.0,
                params: {
                    let mut m = HashMap::new();
                    m.insert("period".to_string(), serde_json::json!(14));
                    m
                },
                last_modified_by: None,
                last_modified_at: None,
                modification_reason: None,
            }],
            actions: vec![ActionConfig {
                action_type: "score_threshold_entry".to_string(),
                instance_id: "entry_1".to_string(),
                phase: ActionPhase::Entry,
                enabled: true,
                priority: 0,
                params: HashMap::new(),
                last_modified_by: None,
                last_modified_at: None,
                modification_reason: None,
            }],
            scoring: ScoringConfig {
                timescale_weights: {
                    let mut m = HashMap::new();
                    m.insert(Timescale::FiveMinute, 1.0);
                    m
                },
                entry_threshold: 0.65,
                exit_threshold: -0.30,
                aggregation: AggregationMethod::WeightedSum,
                hard_gate_timescales: vec![Timescale::OneMinute], agreement: None, dynamic_fusion: None,
                hard_gate_indicators: HashMap::new(),
                hourly_exit_override: None,
            },
            session: SessionConfig {
                no_new_entries_after: "15:30".to_string(),
                force_exit_by: "15:55".to_string(),
                avoid_first_minutes: 5,
                max_concurrent_positions: 3,
                max_capital_deployed_pct: 0.15,
                entry_cooldown_ms: 0,
                max_daily_loss_pct: None,
                max_position_pct: None,
                warmup_days: None,
                max_candle_window: None,
            },
            ticker_overrides: HashMap::new(),
        };

        let json = serde_json::to_string(&config).expect("serialize");
        assert!(!json.contains("warmup_days"), "an unset warm-up is not written into the blob");
        let deserialized: StrategyConfig = serde_json::from_str(&json).expect("deserialize");
        assert_eq!(config, deserialized);

        let mut with_warmup = config.clone();
        with_warmup.session.warmup_days = Some(22);
        let json = serde_json::to_string(&with_warmup).expect("serialize");
        let back: StrategyConfig = serde_json::from_str(&json).expect("deserialize");
        assert_eq!(back.session.warmup_days, Some(22));
        assert_eq!(with_warmup, back);
    }

    /// blobs written before `warmup_days` existed parse with `None`.
    #[test]
    fn test_session_warmup_days_defaults_to_none() {
        let config: StrategyConfig = serde_json::from_str(V2_CONFIG_JSON).expect("parse v2 config");
        assert_eq!(config.session.warmup_days, None);
        let s: SessionConfig = serde_json::from_str(
            r#"{"no_new_entries_after":"11:30","avoid_first_minutes":0,"max_concurrent_positions":1,"max_capital_deployed_pct":0.3,"warmup_days":30}"#,
        )
        .expect("parse session");
        assert_eq!(s.warmup_days, Some(30));
    }

    #[test]
    fn test_parse_hm_to_minutes() {
        assert_eq!(SessionConfig::parse_hm_to_minutes("15:30"), Some(930));
        assert_eq!(SessionConfig::parse_hm_to_minutes("09:30"), Some(570));
        assert_eq!(SessionConfig::parse_hm_to_minutes("bad"), None);
    }

    /// load the v2 seed config JSON and verify differentiated 1-min params.
    #[test]
    fn test_v2_config_rsi_7_1min() {
        let config: StrategyConfig = serde_json::from_str(V2_CONFIG_JSON).expect("parse v2 config");
        let rsi = config
            .indicators
            .iter()
            .find(|i| i.instance_id == "rsi_7_1min")
            .expect("rsi_7_1min not found");
        assert_eq!(rsi.params["period"].as_u64().unwrap(), 7);
        assert_eq!(rsi.timescale, Timescale::OneMinute);
    }

    #[test]
    fn test_v2_config_macd_fast_1min() {
        let config: StrategyConfig = serde_json::from_str(V2_CONFIG_JSON).expect("parse v2 config");
        let macd = config
            .indicators
            .iter()
            .find(|i| i.instance_id == "macd_fast_1min")
            .expect("macd_fast_1min not found");
        assert_eq!(macd.params["fast_period"].as_u64().unwrap(), 6);
        assert_eq!(macd.params["slow_period"].as_u64().unwrap(), 13);
        assert_eq!(macd.params["signal_period"].as_u64().unwrap(), 5);
    }

    #[test]
    fn test_v2_config_hourly_has_adx() {
        let config: StrategyConfig = serde_json::from_str(V2_CONFIG_JSON).expect("parse v2 config");
        let hourly: Vec<_> = config
            .indicators
            .iter()
            .filter(|i| i.timescale == Timescale::OneHour)
            .collect();
        assert_eq!(hourly.len(), 5, "hourly should have 5 indicators including ADX");
        assert!(
            hourly.iter().any(|i| i.instance_id == "adx_14_1hr"),
            "adx_14_1hr not found in hourly"
        );
    }

    #[test]
    fn test_v2_config_timescale_weights_sum() {
        let config: StrategyConfig = serde_json::from_str(V2_CONFIG_JSON).expect("parse v2 config");

        // check weights sum to ~1.0 per timescale
        for ts in &[Timescale::OneMinute, Timescale::FiveMinute, Timescale::OneHour] {
            let sum: f64 = config
                .indicators
                .iter()
                .filter(|i| i.timescale == *ts && i.enabled)
                .map(|i| i.weight)
                .sum();
            assert!(
                (sum - 1.0).abs() < 0.01,
                "weights for {:?} sum to {sum}, expected ~1.0",
                ts
            );
        }
    }

    const V2_CONFIG_JSON: &str = r#"{
        "schema_version": "0.2",
        "config_id": 2,
        "created_at": "2026-03-02T00:00:00Z",
        "created_by": "human",
        "parent_config_id": 1,
        "tickers": ["SPY", "QQQ", "AAPL", "NVDA", "MSFT"],
        "indicators": [
            {"indicator_type":"rsi","instance_id":"rsi_7_1min","timescale":"OneMinute","enabled":true,"weight":0.30,"params":{"period":7,"overbought":70,"oversold":30},"last_modified_by":"human","last_modified_at":"2026-03-02T00:00:00Z","modification_reason":"faster RSI"},
            {"indicator_type":"stochastic_fast","instance_id":"stoch_fast_14_1min","timescale":"OneMinute","enabled":true,"weight":0.25,"params":{"period":14},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"indicator_type":"roc","instance_id":"roc_12_1min","timescale":"OneMinute","enabled":true,"weight":0.20,"params":{"period":12},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"indicator_type":"macd","instance_id":"macd_fast_1min","timescale":"OneMinute","enabled":true,"weight":0.25,"params":{"fast_period":6,"slow_period":13,"signal_period":5,"normalization_factor":1.0},"last_modified_by":"human","last_modified_at":"2026-03-02T00:00:00Z","modification_reason":"faster MACD"},
            {"indicator_type":"rsi","instance_id":"rsi_14_5min","timescale":"FiveMinute","enabled":true,"weight":0.25,"params":{"period":14,"overbought":70,"oversold":30},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"indicator_type":"ema","instance_id":"ema_20_5min","timescale":"FiveMinute","enabled":true,"weight":0.15,"params":{"period":20},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"indicator_type":"bollinger","instance_id":"bb_20_5min","timescale":"FiveMinute","enabled":true,"weight":0.15,"params":{"period":20,"std_dev":2.0},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"indicator_type":"macd","instance_id":"macd_5min","timescale":"FiveMinute","enabled":true,"weight":0.25,"params":{"fast_period":12,"slow_period":26,"signal_period":9,"normalization_factor":1.0},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"indicator_type":"stochastic_rsi","instance_id":"stoch_rsi_5min","timescale":"FiveMinute","enabled":true,"weight":0.20,"params":{"rsi_period":14,"stoch_period":14},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"indicator_type":"vwap_distance","instance_id":"vwap_dist_1hr","timescale":"OneHour","enabled":true,"weight":0.25,"params":{},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"indicator_type":"supertrend","instance_id":"supertrend_1hr","timescale":"OneHour","enabled":true,"weight":0.25,"params":{"period":10,"multiplier":3.0},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"indicator_type":"ema","instance_id":"ema_20_1hr","timescale":"OneHour","enabled":true,"weight":0.20,"params":{"period":20},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"indicator_type":"bollinger_bandwidth","instance_id":"bb_bw_20_1hr","timescale":"OneHour","enabled":true,"weight":0.15,"params":{"period":20,"std_dev":2.0},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"indicator_type":"adx","instance_id":"adx_14_1hr","timescale":"OneHour","enabled":true,"weight":0.15,"params":{"period":14},"last_modified_by":"human","last_modified_at":"2026-03-02T00:00:00Z","modification_reason":"new ADX"}
        ],
        "actions": [
            {"action_type":"score_threshold_entry","instance_id":"entry_score","phase":"Entry","enabled":true,"priority":0,"params":{"entry_threshold":0.45,"short_threshold":-0.45},"last_modified_by":null,"last_modified_at":null,"modification_reason":null},
            {"action_type":"fixed_fractional","instance_id":"sizing_fixed","phase":"Sizing","enabled":true,"priority":0,"params":{"fraction":0.01},"last_modified_by":null,"last_modified_at":null,"modification_reason":null}
        ],
        "scoring": {
            "timescale_weights": {"OneMinute":0.20,"FiveMinute":0.50,"OneHour":0.30},
            "entry_threshold": 0.45,
            "exit_threshold": -0.15,
            "aggregation": "WeightedSumWithGates",
            "hard_gate_timescales": ["OneHour"]
        },
        "session": {
            "no_new_entries_after": "15:30",
            "force_exit_by": "15:55",
            "avoid_first_minutes": 5,
            "max_concurrent_positions": 2,
            "max_capital_deployed_pct": 0.10
        }
    }"#;
}

#[cfg(test)]
mod validate_tests {
    use super::*;
    use serde_json::json;

    /// config row 25 (lab-na-bundle, promoted 2026-11-11) verbatim from config_versions.
    const ROW25: &str = include_str!("fixtures/row25_config.json");

    fn row25() -> StrategyConfig {
        serde_json::from_str(ROW25).expect("row 25 blob parses")
    }

    fn rules(c: &StrategyConfig) -> Vec<&'static str> {
        validate(c).into_iter().map(|w| w.rule).collect()
    }

    fn action<'a>(c: &'a mut StrategyConfig, id: &str) -> &'a mut ActionConfig {
        c.actions.iter_mut().find(|a| a.instance_id == id).expect(id)
    }

    /// a clean row-25 variant: exposure knob at its no-op value 1.0.
    fn clean() -> StrategyConfig {
        let mut c = row25();
        c.session.max_capital_deployed_pct = 1.0;
        c
    }

    /// row 25 warns on exactly one rule: max_capital_deployed_pct = 0.95 (dead knob). it has
    /// one enabled sizing action (indicator_tiered), no ticker_overrides, and its session_close
    /// (15:55) and window force_exit_by (11:55 / 15:55) are all ≤ session.force_exit_by 15:55.
    #[test]
    fn row25_warns_only_on_max_capital_deployed_pct() {
        assert_eq!(rules(&row25()), vec!["inert_max_capital_deployed_pct"]);
        assert!(rules(&clean()).is_empty());
    }

    #[test]
    fn sizing_fraction_override_inert_under_indicator_tiered() {
        let mut c = clean();
        c.ticker_overrides.insert("NVDA".into(), TickerOverrides { sizing_fraction: Some(0.2), ..Default::default() });
        assert_eq!(rules(&c), vec!["inert_sizing_fraction_override"]);
        // fixed_fractional as the only sizing action reads it
        action(&mut c, "sizing_tiered_vpin").enabled = false;
        action(&mut c, "sizing_fixed").enabled = true;
        assert!(rules(&c).is_empty());
        // no sizing action at all: inert again
        action(&mut c, "sizing_fixed").enabled = false;
        assert_eq!(rules(&c), vec!["inert_sizing_fraction_override"]);
    }

    #[test]
    fn stacked_sizing_names_the_last_by_priority() {
        let mut c = clean();
        action(&mut c, "sizing_fixed").enabled = true;
        action(&mut c, "sizing_fixed").priority = 5; // evaluated after the tiered (priority 0)
        let w = validate(&c);
        assert_eq!(w.iter().map(|w| w.rule).collect::<Vec<_>>(), vec!["stacked_sizing"]);
        assert!(w[0].message.contains("only the last (sizing_fixed)"), "{}", w[0].message);
        // fixed_fractional wins, so a sizing_fraction override is live
        c.ticker_overrides.insert("NVDA".into(), TickerOverrides { sizing_fraction: Some(0.2), ..Default::default() });
        assert_eq!(rules(&c), vec!["stacked_sizing"]);
        // equal priority: config order decides (sizing_tiered_vpin is later in the array)
        action(&mut c, "sizing_fixed").priority = 0;
        assert_eq!(rules(&c), vec!["stacked_sizing", "inert_sizing_fraction_override"]);
    }

    #[test]
    fn entry_threshold_override_inert_without_score_threshold_entry() {
        let mut c = clean();
        c.ticker_overrides.insert("AAPL".into(), TickerOverrides { entry_threshold: Some(0.4), exit_threshold: Some(-0.2), ..Default::default() });
        // exit_threshold is live (tick_loop's score exit), only entry_threshold warns
        assert_eq!(rules(&c), vec!["inert_entry_threshold_override"]);
        c.actions.push(ActionConfig {
            action_type: "score_threshold_entry".into(),
            instance_id: "entry_score".into(),
            phase: crate::action::ActionPhase::Entry,
            enabled: true,
            priority: 0,
            params: HashMap::new(),
            last_modified_by: None,
            last_modified_at: None,
            modification_reason: None,
        });
        assert!(rules(&c).is_empty());
    }

    #[test]
    fn other_ticker_overrides_need_their_target() {
        let mut c = clean();
        let mut w = HashMap::new();
        w.insert("no_such_indicator".to_string(), 0.5);
        c.ticker_overrides.insert("MSFT".into(), TickerOverrides { max_hold_ms: Some(1), stop_loss_pct: Some(0.01), atr_multiplier: Some(3.0), indicator_weights: w, ..Default::default() });
        c.ticker_overrides.insert("TSLA".into(), TickerOverrides::default());
        // targets enabled in row 25 → only the unknown indicator and the untraded ticker warn
        assert_eq!(rules(&c), vec!["inert_ticker_override", "inert_ticker_override"]);
        action(&mut c, "max_hold").enabled = false;
        action(&mut c, "hard_stop").enabled = false;
        action(&mut c, "trailing_stop_atr").enabled = false;
        assert_eq!(validate(&c).len(), 5);
    }

    #[test]
    fn session_close_later_than_force_exit_by_is_unreachable() {
        let mut c = clean();
        action(&mut c, "exit_session").params.insert("force_exit_by".into(), json!("15:58"));
        // also later than the stress window's 15:55 — that is fine (the window closes first)
        assert_eq!(rules(&c), vec!["unreachable_session_close"]);
        // equal is reachable
        action(&mut c, "exit_session").params.insert("force_exit_by".into(), json!("15:55"));
        assert!(rules(&c).is_empty());
        // a disabled session_close is not checked
        action(&mut c, "exit_session").params.insert("force_exit_by".into(), json!("15:58"));
        action(&mut c, "exit_session").enabled = false;
        assert!(rules(&c).is_empty());
    }

    #[test]
    fn window_force_exit_later_than_session_close_or_live_clock() {
        let mut c = clean();
        // later than the session_close action (15:55): the action closes first
        action(&mut c, "window_strong_core_stress").params.insert("exit_overrides".into(), json!({"force_exit_by": "15:57"}));
        let w = validate(&c);
        assert_eq!(w.iter().map(|w| w.rule).collect::<Vec<_>>(), vec!["unreachable_window_force_exit"]);
        assert!(w[0].message.contains("session_close exit_session"), "{}", w[0].message);
        // no session_close action: within force_exit_by + 2 is reachable, past it the live clock cuts it
        action(&mut c, "exit_session").enabled = false;
        assert!(rules(&c).is_empty());
        action(&mut c, "window_strong_core_stress").params.insert("exit_overrides".into(), json!({"force_exit_by": "15:58"}));
        assert_eq!(rules(&c), vec!["unreachable_window_force_exit"]);
    }
}
