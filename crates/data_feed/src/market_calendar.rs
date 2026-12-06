//! exchange calendar: is today a session, and when does it close?
//!
//! the trader asks alpaca's `/v2/calendar` once at start. a closed day (holiday, weekend) ends the
//! process before any feed is opened; an early close (13:00 on the day after thanksgiving, christmas
//! eve, …) clamps every book's session times so the engines flatten before the real close instead
//! of at 15:55. the answer is also written to `<LOG_DIR>/session_today.json` for the no-LLM scripts
//! (`scripts/trading_day.sh`, watchdog, export). a calendar fetch failure never stops trading: the
//! day is assumed to be a normal 09:30–16:00 session and a warning is logged.

use chrono::NaiveDate;
use serde::{Deserialize, Serialize};
use std::time::Duration;
use tracing::{info, warn};
use types::config::StrategyConfig;

use crate::session_clock::{parse_hm, RTH_CLOSE_MINUTES, RTH_OPEN_MINUTES};

/// minutes before the close at which every book must be flat (force_exit_by clamp).
pub const FLAT_BEFORE_CLOSE_MINUTES: u32 = 5;
/// minutes before the close after which no book opens a new position (no_new_entries_after clamp).
pub const NO_ENTRIES_BEFORE_CLOSE_MINUTES: u32 = 30;
/// how long the calendar request may take before the normal day is assumed.
pub const FETCH_TIMEOUT: Duration = Duration::from_secs(15);

/// one exchange session in ET minutes since midnight.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SessionDay {
    pub open_minutes: u32,
    pub close_minutes: u32,
}

impl SessionDay {
    pub fn normal() -> Self {
        Self { open_minutes: RTH_OPEN_MINUTES, close_minutes: RTH_CLOSE_MINUTES }
    }

    pub fn is_early_close(&self) -> bool {
        self.close_minutes < RTH_CLOSE_MINUTES
    }
}

/// what the calendar says about one date.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CalendarDay {
    /// the exchange is closed (weekend or holiday).
    Closed,
    /// a session with these hours.
    Session(SessionDay),
}

/// one entry of alpaca's `/v2/calendar` response (the fields we read).
#[derive(Debug, Clone, Deserialize)]
pub struct CalendarEntry {
    pub date: String,
    pub open: String,
    pub close: String,
}

/// interpret a `/v2/calendar?start=D&end=D` body for `date`.
pub fn parse_calendar(body: &[u8], date: NaiveDate) -> Result<CalendarDay, String> {
    let entries: Vec<CalendarEntry> =
        serde_json::from_slice(body).map_err(|e| format!("calendar body not parseable: {e}"))?;
    let want = date.format("%Y-%m-%d").to_string();
    match entries.iter().find(|e| e.date == want) {
        None => Ok(CalendarDay::Closed),
        Some(e) => {
            let open = parse_hm(&e.open).ok_or_else(|| format!("calendar open not HH:MM: {}", e.open))?;
            let close = parse_hm(&e.close).ok_or_else(|| format!("calendar close not HH:MM: {}", e.close))?;
            if close <= open {
                return Err(format!("calendar close {} not after open {}", e.close, e.open));
            }
            Ok(CalendarDay::Session(SessionDay { open_minutes: open, close_minutes: close }))
        }
    }
}

struct CalendarQuery {
    date: NaiveDate,
}

http_endpoint::EndpointDef! {
    /// GET /v2/calendar for one date.
    CalendarGet(CalendarQuery),
    Ok => Vec<CalendarEntry>, [
        /// the calendar was retrieved successfully.
        OK,
    ],
    Err => CalendarGetError, [
        /// invalid credentials.
        UNAUTHORIZED => Unauthorized,
        /// not permitted.
        FORBIDDEN => NotPermitted,
        /// rate limited.
        TOO_MANY_REQUESTS => RateLimitExceeded,
    ],
    ConversionErr => serde_json::Error,
    ApiErr => apca::ApiError,

    fn path(_input: &Self::Input) -> std::borrow::Cow<'static, str> {
        "/v2/calendar".into()
    }

    fn query(input: &Self::Input) -> Result<Option<std::borrow::Cow<'static, str>>, Self::ConversionError> {
        let d = input.date.format("%Y-%m-%d");
        Ok(Some(format!("start={d}&end={d}").into()))
    }

    fn parse(body: &[u8]) -> Result<Self::Output, Self::ConversionError> {
        serde_json::from_slice::<Self::Output>(body)
    }

    fn parse_err(body: &[u8]) -> Result<Self::ApiError, Vec<u8>> {
        serde_json::from_slice::<Self::ApiError>(body).map_err(|_| body.to_vec())
    }
}

/// ask alpaca whether `date` is a session and when it closes. errors (network, auth, timeout,
/// shape) come back as `Err` so the caller can fall back to the normal day explicitly.
pub async fn fetch_day(api_key: &str, api_secret: &str, date: NaiveDate) -> Result<CalendarDay, String> {
    use apca::{ApiInfo, Client};
    let api_info = ApiInfo::from_parts("https://paper-api.alpaca.markets", api_key, api_secret)
        .map_err(|e| format!("calendar: api info: {e}"))?;
    let client = Client::new(api_info);
    let entries = tokio::time::timeout(FETCH_TIMEOUT, client.issue::<CalendarGet>(&CalendarQuery { date }))
        .await
        .map_err(|_| format!("calendar: request timed out after {}s", FETCH_TIMEOUT.as_secs()))?
        .map_err(|e| format!("calendar: {e:?}"))?;
    // re-use the byte-level interpretation so the fetch and the tests share one code path
    let body = serde_json::to_vec(
        &entries
            .iter()
            .map(|e| serde_json::json!({"date": e.date, "open": e.open, "close": e.close}))
            .collect::<Vec<_>>(),
    )
    .map_err(|e| format!("calendar: {e}"))?;
    parse_calendar(&body, date)
}

/// resolve today's session with the documented fallback: a fetch error is a normal day + warning.
/// the second value names the source ("calendar" | "assumed") for the session file.
pub async fn resolve_day(api_key: &str, api_secret: &str, date: NaiveDate) -> (CalendarDay, &'static str) {
    match fetch_day(api_key, api_secret, date).await {
        Ok(day) => {
            match day {
                CalendarDay::Closed => info!(%date, "exchange calendar: closed"),
                CalendarDay::Session(s) if s.is_early_close() => {
                    warn!(%date, close = %fmt_hm(s.close_minutes), "exchange calendar: EARLY CLOSE — session times will be clamped")
                }
                CalendarDay::Session(s) => info!(%date, open = %fmt_hm(s.open_minutes), close = %fmt_hm(s.close_minutes), "exchange calendar: normal session"),
            }
            (day, "calendar")
        }
        Err(e) => {
            warn!(%date, error = %e, "exchange calendar unavailable — assuming a normal 09:30–16:00 session");
            (CalendarDay::Session(SessionDay::normal()), "assumed")
        }
    }
}

/// "HH:MM" from ET minutes since midnight.
pub fn fmt_hm(minutes: u32) -> String {
    format!("{:02}:{:02}", minutes / 60, minutes % 60)
}

fn clamp_hm(field: &mut String, limit: u32, what: &str, changes: &mut Vec<String>) {
    if let Some(m) = parse_hm(field) {
        if m > limit {
            let new = fmt_hm(limit);
            changes.push(format!("{what} {field} → {new}"));
            *field = new;
        }
    }
}

fn clamp_json_hm(v: &mut serde_json::Value, limit: u32, what: &str, changes: &mut Vec<String>) {
    if let Some(s) = v.as_str() {
        if let Some(m) = parse_hm(s) {
            if m > limit {
                let new = fmt_hm(limit);
                changes.push(format!("{what} {s} → {new}"));
                *v = serde_json::Value::String(new);
            }
        }
    }
}

/// on an early close, pull every session time in `config` forward so the engines behave on the
/// short day exactly as they do before 16:00 on a normal one: `force_exit_by` (session, every
/// `session_close` action, every entry window's `exit_overrides`) → at most close − 5 min;
/// `no_new_entries_after` → at most close − 30 min. a normal day changes nothing. returns the list
/// of changes made (for the log).
pub fn clamp_to_close(config: &mut StrategyConfig, close_minutes: u32) -> Vec<String> {
    let mut changes = Vec::new();
    if close_minutes >= RTH_CLOSE_MINUTES {
        return changes;
    }
    let flat_by = close_minutes.saturating_sub(FLAT_BEFORE_CLOSE_MINUTES);
    let entries_by = close_minutes.saturating_sub(NO_ENTRIES_BEFORE_CLOSE_MINUTES);
    clamp_hm(&mut config.session.force_exit_by, flat_by, "session.force_exit_by", &mut changes);
    clamp_hm(&mut config.session.no_new_entries_after, entries_by, "session.no_new_entries_after", &mut changes);
    for a in config.actions.iter_mut().filter(|a| a.enabled) {
        if a.action_type == "session_close" {
            if let Some(v) = a.params.get_mut("force_exit_by") {
                clamp_json_hm(v, flat_by, &format!("{}.force_exit_by", a.instance_id), &mut changes);
            }
        } else if a.action_type == "entry_window" {
            if let Some(v) = a.params.get_mut("exit_overrides").and_then(|o| o.get_mut("force_exit_by")) {
                clamp_json_hm(v, flat_by, &format!("{}.exit_overrides.force_exit_by", a.instance_id), &mut changes);
            }
        }
    }
    changes
}

/// what the trader writes to `<LOG_DIR>/session_today.json` for the scripts.
#[derive(Debug, Serialize)]
struct SessionFile<'a> {
    date: String,
    closed: bool,
    open: &'a str,
    close: &'a str,
    early_close: bool,
    source: &'static str,
}

/// write `<log_dir>/session_today.json`. `source` names where the answer came from
/// ("calendar" or "assumed" after a fetch failure).
pub fn write_session_file(log_dir: &str, date: NaiveDate, day: CalendarDay, source: &'static str) -> std::io::Result<()> {
    let (closed, open, close, early) = match day {
        CalendarDay::Closed => (true, String::new(), String::new(), false),
        CalendarDay::Session(s) => (false, fmt_hm(s.open_minutes), fmt_hm(s.close_minutes), s.is_early_close()),
    };
    let f = SessionFile { date: date.format("%Y-%m-%d").to_string(), closed, open: &open, close: &close, early_close: early, source };
    let path = std::path::Path::new(log_dir).join("session_today.json");
    let tmp = path.with_extension("json.tmp");
    std::fs::write(&tmp, serde_json::to_vec_pretty(&f).map_err(std::io::Error::other)?)?;
    std::fs::rename(tmp, path)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;
    use types::action::{ActionConfig, ActionPhase};
    use types::config::SessionConfig;
    use types::scoring::{AggregationMethod, ScoringConfig};

    fn action(id: &str, ty: &str, params: serde_json::Value) -> ActionConfig {
        let params: HashMap<String, serde_json::Value> = serde_json::from_value(params).unwrap();
        ActionConfig {
            action_type: ty.to_string(),
            instance_id: id.to_string(),
            phase: if ty == "entry_window" { ActionPhase::Entry } else { ActionPhase::Exit },
            enabled: true,
            priority: 0,
            params,
            last_modified_by: None,
            last_modified_at: None,
            modification_reason: None,
        }
    }

    fn row25_like() -> StrategyConfig {
        StrategyConfig {
            schema_version: "1.0".into(),
            config_id: 25,
            created_at: chrono::Utc::now(),
            created_by: "test".into(),
            parent_config_id: None,
            tickers: vec!["AMZN".into()],
            indicators: vec![],
            actions: vec![
                action("window_am", "entry_window", serde_json::json!({"name": "am", "exit_overrides": {"force_exit_by": "11:55", "max_hold_ms": 1}})),
                action("window_pm", "entry_window", serde_json::json!({"name": "pm", "exit_overrides": {"force_exit_by": "15:55"}})),
                action("window_stress", "entry_window", serde_json::json!({"name": "stress"})),
                action("exit_session", "session_close", serde_json::json!({"force_exit_by": "15:55"})),
                action("hard_stop", "fixed_pct_stop", serde_json::json!({"loss_pct": 0.025})),
            ],
            scoring: ScoringConfig {
                timescale_weights: HashMap::new(),
                entry_threshold: 0.5,
                exit_threshold: -0.3,
                aggregation: AggregationMethod::WeightedSum,
                hard_gate_timescales: vec![],
                agreement: None,
                dynamic_fusion: None,
                hard_gate_indicators: HashMap::new(),
                hourly_exit_override: None,
            },
            session: SessionConfig {
                no_new_entries_after: "15:30".into(),
                force_exit_by: "15:55".into(),
                avoid_first_minutes: 0,
                max_concurrent_positions: 3,
                max_capital_deployed_pct: 0.95,
                entry_cooldown_ms: 30000,
                max_daily_loss_pct: Some(0.1),
                max_position_pct: Some(0.4),
                warmup_days: None,
                max_candle_window: None,
            },
            ticker_overrides: HashMap::new(),
        }
    }

    #[test]
    fn normal_day_changes_nothing() {
        let mut c = row25_like();
        let before = serde_json::to_string(&c).unwrap();
        assert!(clamp_to_close(&mut c, RTH_CLOSE_MINUTES).is_empty());
        assert_eq!(serde_json::to_string(&c).unwrap(), before);
    }

    #[test]
    fn half_day_clamps_session_windows_and_session_close() {
        let mut c = row25_like();
        let changes = clamp_to_close(&mut c, 13 * 60);
        assert_eq!(c.session.force_exit_by, "12:55");
        assert_eq!(c.session.no_new_entries_after, "12:30");
        let pm = c.actions.iter().find(|a| a.instance_id == "window_pm").unwrap();
        assert_eq!(pm.params["exit_overrides"]["force_exit_by"], "12:55");
        let am = c.actions.iter().find(|a| a.instance_id == "window_am").unwrap();
        assert_eq!(am.params["exit_overrides"]["force_exit_by"], "11:55", "a window already flat before the close is untouched");
        assert_eq!(am.params["exit_overrides"]["max_hold_ms"], 1, "other overrides survive");
        let sc = c.actions.iter().find(|a| a.instance_id == "exit_session").unwrap();
        assert_eq!(sc.params["force_exit_by"], "12:55");
        assert_eq!(changes.len(), 4, "{changes:?}");
    }

    #[test]
    fn parse_calendar_distinguishes_closed_normal_and_early() {
        let body = br#"[{"close":"13:00","date":"2026-11-27","open":"09:30","session_close":"1700","session_open":"0400","settlement_date":"2026-11-30"}]"#;
        let d = NaiveDate::from_ymd_opt(2026, 11, 27).unwrap();
        assert_eq!(parse_calendar(body, d), Ok(CalendarDay::Session(SessionDay { open_minutes: 570, close_minutes: 780 })));
        assert_eq!(parse_calendar(b"[]", d), Ok(CalendarDay::Closed));
        let other = br#"[{"close":"16:00","date":"2026-11-30","open":"09:30"}]"#;
        assert_eq!(parse_calendar(other, d), Ok(CalendarDay::Closed), "a different date in the body is not today's session");
        assert!(parse_calendar(b"not json", d).is_err());
    }

    /// needs real keys: `source scripts/lib/env.sh; cargo test -p data_feed live_calendar -- --ignored`
    #[tokio::test]
    #[ignore]
    async fn live_calendar() {
        let key = std::env::var("APCA_API_KEY_ID").unwrap_or_default();
        let secret = std::env::var("APCA_API_SECRET_KEY").unwrap_or_default();
        assert!(!key.is_empty() && !secret.is_empty(), "APCA keys not in the environment");
        let half = fetch_day(&key, &secret, NaiveDate::from_ymd_opt(2026, 11, 27).unwrap()).await.unwrap();
        assert_eq!(half, CalendarDay::Session(SessionDay { open_minutes: 570, close_minutes: 780 }));
        let holiday = fetch_day(&key, &secret, NaiveDate::from_ymd_opt(2026, 11, 26).unwrap()).await.unwrap();
        assert_eq!(holiday, CalendarDay::Closed);
        let normal = fetch_day(&key, &secret, NaiveDate::from_ymd_opt(2026, 12, 1).unwrap()).await.unwrap();
        assert_eq!(normal, CalendarDay::Session(SessionDay::normal()));
    }

    #[test]
    fn session_file_round_trip() {
        let dir = std::env::temp_dir().join(format!("gtf_cal_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let d = NaiveDate::from_ymd_opt(2026, 11, 27).unwrap();
        write_session_file(dir.to_str().unwrap(), d, CalendarDay::Session(SessionDay { open_minutes: 570, close_minutes: 780 }), "calendar").unwrap();
        let v: serde_json::Value = serde_json::from_slice(&std::fs::read(dir.join("session_today.json")).unwrap()).unwrap();
        assert_eq!(v["date"], "2026-11-27");
        assert_eq!(v["closed"], false);
        assert_eq!(v["close"], "13:00");
        assert_eq!(v["early_close"], true);
        write_session_file(dir.to_str().unwrap(), d, CalendarDay::Closed, "calendar").unwrap();
        let v: serde_json::Value = serde_json::from_slice(&std::fs::read(dir.join("session_today.json")).unwrap()).unwrap();
        assert_eq!(v["closed"], true);
        let _ = std::fs::remove_dir_all(dir);
    }
}
