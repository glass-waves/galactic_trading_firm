//! stop at the far side of the session's opening range (round 5, 2026-12-06): the stocks-in-play
//! opening-range breakout's own stop. a long opened on a break above the range exits when the last
//! close falls below the range low; a short mirrors it. the range is re-read from today's 1-minute
//! session bars on every bar, so the book's `session.max_candle_window` must keep the opening bars in
//! the window for the whole hold (390 or more for a hold to the close). `None` range → hold.

use chrono::{DateTime, NaiveDate, Timelike, Utc};
use chrono_tz::US::Eastern;
use types::action::{Action, ActionConfig, ActionPhase, ActionSignal, ExitReason, Position, TradeDirection};
use types::market::{Candle, MarketState, Timescale};
use types::scoring::TimescaleScores;

const SESSION_OPEN_MIN: u32 = 9 * 60 + 30;

pub struct OpeningRangeStop {
    range_minutes: usize,
    instance_id: String,
}

impl OpeningRangeStop {
    pub fn new(range_minutes: usize, instance_id: String) -> Self {
        Self { range_minutes: range_minutes.max(2), instance_id }
    }

    pub fn instance_id(&self) -> &str {
        &self.instance_id
    }

    fn et_date(ts: DateTime<Utc>) -> NaiveDate {
        ts.with_timezone(&Eastern).date_naive()
    }

    fn et_minutes(ts: DateTime<Utc>) -> u32 {
        let l = ts.with_timezone(&Eastern);
        l.hour() * 60 + l.minute()
    }

    /// (range high, range low) of today's first `range_minutes` regular-hours bars, if complete.
    pub fn opening_range(&self, candles: &[Candle]) -> Option<(f64, f64)> {
        let last = candles.last()?;
        let today = Self::et_date(last.timestamp);
        let start = candles.iter().rposition(|c| Self::et_date(c.timestamp) != today).map(|i| i + 1).unwrap_or(0);
        let bars: Vec<&Candle> = candles[start..].iter().filter(|c| Self::et_minutes(c.timestamp) >= SESSION_OPEN_MIN).collect();
        if bars.len() < self.range_minutes {
            return None;
        }
        let range = &bars[..self.range_minutes];
        let hi = range.iter().map(|c| c.high).fold(f64::MIN, f64::max);
        let lo = range.iter().map(|c| c.low).fold(f64::MAX, f64::min);
        (hi > lo && lo.is_finite()).then_some((hi, lo))
    }
}

impl Action for OpeningRangeStop {
    fn name(&self) -> &str {
        "opening_range_stop"
    }

    fn phase(&self) -> ActionPhase {
        ActionPhase::Exit
    }

    fn evaluate(&self, position: Option<&Position>, market: &MarketState, _scores: &TimescaleScores) -> ActionSignal {
        let Some(pos) = position else { return ActionSignal::Hold };
        let Some(candles) = market.candles.get(&Timescale::OneMinute) else { return ActionSignal::Hold };
        let Some((hi, lo)) = self.opening_range(candles) else { return ActionSignal::Hold };
        let hit = match pos.direction {
            TradeDirection::Long => pos.current_price < lo,
            TradeDirection::Short => pos.current_price > hi,
        };
        if hit { ActionSignal::Exit { reason: ExitReason::HardStop } } else { ActionSignal::Hold }
    }
}

pub fn opening_range_stop_factory(config: &ActionConfig) -> Box<dyn Action> {
    let range_minutes = config.params.get("range_minutes").and_then(|v| v.as_u64()).unwrap_or(5) as usize;
    Box::new(OpeningRangeStop::new(range_minutes, config.instance_id.clone()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::TimeZone;
    use std::collections::HashMap;

    fn bar(d: u32, h: u32, mi: u32, hi: f64, lo: f64, c: f64) -> Candle {
        Candle { timestamp: Utc.with_ymd_and_hms(2024, 6, d, h, mi, 0).unwrap(), open: c, high: hi, low: lo, close: c, volume: 1.0 }
    }

    fn market(candles: Vec<Candle>, price: f64) -> MarketState {
        let last = candles.last().unwrap().clone();
        let mut m = HashMap::new();
        m.insert(Timescale::OneMinute, candles);
        MarketState {
            last_price: price, bid: price, ask: price, timestamp: last.timestamp, candles: m, spread: 0.0, session_vwap: price,
            session_volume: 0.0, position_context: None, session_progress: None, entries_blocked: false, total_deployed_capital: None,
            total_initial_capital: None, index_return: None, cross_ticker_correlation: None, cross: None,
        }
    }

    fn pos(direction: TradeDirection, price: f64) -> Position {
        Position { ticker: "X".into(), direction, entry_price: 101.5, current_price: price, size: 10.0, entry_time: Utc::now(),
                   unrealized_pnl: 0.0, unrealized_pnl_pct: 0.0, high_water_mark: price, low_water_mark: price, hold_duration_ms: 0 }
    }

    #[test]
    fn long_exits_below_the_range_low_short_above_the_high_inside_holds() {
        // 2024-06-03 13:30 UTC = 09:30 EDT; yesterday's last bar first. range = [99, 101] over the first 3 bars.
        let mut c = vec![bar(31 - 28, 19, 59, 100.5, 99.5, 100.0)];
        c.extend([bar(3, 13, 30, 101.0, 99.5, 100.0), bar(3, 13, 31, 100.8, 99.0, 100.5), bar(3, 13, 32, 100.9, 99.2, 100.7)]);
        let stop = OpeningRangeStop::new(3, "orb_stop".into());
        let scores = TimescaleScores::default();
        c.push(bar(3, 13, 40, 102.0, 101.6, 101.8));
        assert!(matches!(stop.evaluate(Some(&pos(TradeDirection::Long, 101.8)), &market(c.clone(), 101.8), &scores), ActionSignal::Hold));
        c.push(bar(3, 14, 0, 99.5, 98.5, 98.9));
        assert!(matches!(stop.evaluate(Some(&pos(TradeDirection::Long, 98.9)), &market(c.clone(), 98.9), &scores), ActionSignal::Exit { reason: ExitReason::HardStop }));
        assert!(matches!(stop.evaluate(Some(&pos(TradeDirection::Short, 98.9)), &market(c.clone(), 98.9), &scores), ActionSignal::Hold));
        c.push(bar(3, 14, 5, 101.5, 101.1, 101.3));
        assert!(matches!(stop.evaluate(Some(&pos(TradeDirection::Short, 101.3)), &market(c.clone(), 101.3), &scores), ActionSignal::Exit { .. }));
        assert!(matches!(stop.evaluate(None, &market(c, 101.3), &scores), ActionSignal::Hold));
    }

    #[test]
    fn incomplete_range_holds() {
        let c = vec![bar(3, 13, 30, 101.0, 99.5, 100.0), bar(3, 13, 31, 100.8, 99.0, 100.5)];
        let stop = OpeningRangeStop::new(5, "orb_stop".into());
        assert!(matches!(stop.evaluate(Some(&pos(TradeDirection::Long, 90.0)), &market(c, 90.0), &TimescaleScores::default()), ActionSignal::Hold));
    }
}
