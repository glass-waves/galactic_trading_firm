//! exchange-clock helpers. all session logic in this crate uses US/Eastern.

use chrono::{DateTime, Datelike, NaiveDate, Timelike, Utc, Weekday};
use chrono_tz::US::Eastern;
use std::sync::atomic::{AtomicU32, Ordering};

/// regular trading hours: 09:30 (inclusive) to 16:00 (exclusive), monday–friday, US/Eastern.
pub const RTH_OPEN_MINUTES: u32 = 9 * 60 + 30;
pub const RTH_CLOSE_MINUTES: u32 = 16 * 60;

/// today's close in ET minutes. 16:00 unless the trader learned an early close from the exchange
/// calendar at start (`market_calendar`); set once per process, read by every clock check.
static SESSION_CLOSE_MINUTES: AtomicU32 = AtomicU32::new(RTH_CLOSE_MINUTES);

/// record today's close (ET minutes since midnight), e.g. 13:00 → 780 on a half day.
pub fn set_session_close_minutes(close: u32) {
    SESSION_CLOSE_MINUTES.store(close, Ordering::Relaxed);
}

/// today's close in ET minutes (16:00 = 960 unless an early close was set).
pub fn session_close_minutes() -> u32 {
    SESSION_CLOSE_MINUTES.load(Ordering::Relaxed)
}

/// minutes since midnight, US/Eastern.
pub fn eastern_minutes(ts: DateTime<Utc>) -> u32 {
    let local = ts.with_timezone(&Eastern);
    local.hour() * 60 + local.minute()
}

/// calendar date in US/Eastern.
pub fn eastern_date(ts: DateTime<Utc>) -> NaiveDate {
    ts.with_timezone(&Eastern).date_naive()
}

/// true when `ts` falls inside regular trading hours on a weekday, ending at today's close
/// (16:00, or the early close learned from the exchange calendar). holidays are handled at
/// start-up: the trader exits on a closed day, so no clock check runs on one.
pub fn is_regular_hours(ts: DateTime<Utc>) -> bool {
    is_regular_hours_with_close(ts, session_close_minutes())
}

/// `is_regular_hours` against an explicit close (ET minutes since midnight).
pub fn is_regular_hours_with_close(ts: DateTime<Utc>, close_minutes: u32) -> bool {
    let local = ts.with_timezone(&Eastern);
    let wd = local.weekday();
    if wd == Weekday::Sat || wd == Weekday::Sun {
        return false;
    }
    let m = local.hour() * 60 + local.minute();
    (RTH_OPEN_MINUTES..close_minutes).contains(&m)
}

/// the exchanges' overnight session (Nasdaq / NYSE Arca since 2026-12-06): 21:00 (inclusive) to
/// 04:00 (exclusive) US/Eastern. the engine never trades it and never sees its bars; an orphan
/// close that would fall inside it is queued until it ends (`Book::flush_deferred_orphans`).
pub const OVERNIGHT_OPEN_MINUTES: u32 = 21 * 60;
pub const OVERNIGHT_CLOSE_MINUTES: u32 = 4 * 60;

/// true when `ts` falls inside the overnight session (21:00 ≤ t < 04:00 ET), any day.
pub fn is_overnight_session(ts: DateTime<Utc>) -> bool {
    let m = eastern_minutes(ts);
    !(OVERNIGHT_CLOSE_MINUTES..OVERNIGHT_OPEN_MINUTES).contains(&m)
}

/// the next 04:00 ET at or after `ts` (where a close queued during the overnight session goes out).
pub fn overnight_session_end(ts: DateTime<Utc>) -> DateTime<Utc> {
    let local = ts.with_timezone(&Eastern);
    let date = if eastern_minutes(ts) >= OVERNIGHT_CLOSE_MINUTES { local.date_naive().succ_opt().unwrap_or(local.date_naive()) } else { local.date_naive() };
    let end = date.and_hms_opt(4, 0, 0).unwrap();
    use chrono::TimeZone;
    Eastern.from_local_datetime(&end).single().map(|d| d.with_timezone(&Utc)).unwrap_or(ts)
}

/// THE gate every live bar passes before an indicator can see it (`main.rs` bar arm): only
/// regular-hours bars, whatever venue produced them (IEX or SIP stream, any warm-up feed) —
/// the gate reads the bar's timestamp, not its source. demo bars are exempt (synthetic clock).
pub fn bar_reaches_engine(ts: DateTime<Utc>, demo_mode: bool) -> bool {
    demo_mode || is_regular_hours(ts)
}

/// "HH:MM" → minutes since midnight.
pub fn parse_hm(s: &str) -> Option<u32> {
    let (h, m) = s.split_once(':')?;
    Some(h.trim().parse::<u32>().ok()? * 60 + m.trim().parse::<u32>().ok()?)
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::TimeZone;

    #[test]
    fn rth_boundaries_in_winter_and_summer() {
        // 2024-01-16 (tue): 14:30 UTC = 09:30 EST → open; 14:29 → closed; 21:00 UTC = 16:00 → closed
        assert!(is_regular_hours(Utc.with_ymd_and_hms(2024, 1, 16, 14, 30, 0).unwrap()));
        assert!(!is_regular_hours(Utc.with_ymd_and_hms(2024, 1, 16, 14, 29, 0).unwrap()));
        assert!(is_regular_hours(Utc.with_ymd_and_hms(2024, 1, 16, 20, 59, 0).unwrap()));
        assert!(!is_regular_hours(Utc.with_ymd_and_hms(2024, 1, 16, 21, 0, 0).unwrap()));
        // 2024-07-16 (tue): 13:30 UTC = 09:30 EDT
        assert!(is_regular_hours(Utc.with_ymd_and_hms(2024, 7, 16, 13, 30, 0).unwrap()));
        assert!(!is_regular_hours(Utc.with_ymd_and_hms(2024, 7, 16, 13, 29, 0).unwrap()));
    }

    #[test]
    fn no_bar_outside_regular_hours_reaches_the_engine_overnight_session_included() {
        // 2026-12-08 (tue, EST = UTC-5). the overnight session 21:00–04:00 ET, pre-market, after-hours, weekend: all refused
        let et = |d: u32, h: u32, m: u32| Utc.with_ymd_and_hms(2026, 12, d, (h + 5) % 24 + if h + 5 >= 24 { 0 } else { 0 }, m, 0).unwrap();
        // explicit UTC instants to avoid arithmetic mistakes: 02:00 ET tue = 07:00Z tue; 21:00 ET mon = 02:00Z tue; 23:30 ET mon = 04:30Z tue
        let overnight = [
            Utc.with_ymd_and_hms(2026, 12, 8, 2, 0, 0).unwrap(),  // 21:00 ET mon (session open)
            Utc.with_ymd_and_hms(2026, 12, 8, 4, 30, 0).unwrap(), // 23:30 ET mon
            Utc.with_ymd_and_hms(2026, 12, 8, 7, 0, 0).unwrap(),  // 02:00 ET tue
            Utc.with_ymd_and_hms(2026, 12, 8, 8, 59, 0).unwrap(), // 03:59 ET tue (last overnight minute)
        ];
        for ts in overnight {
            assert!(is_overnight_session(ts), "{ts} is in the overnight session");
            assert!(!is_regular_hours(ts));
            assert!(!bar_reaches_engine(ts, false), "{ts} must not reach an indicator");
        }
        let extended = [
            Utc.with_ymd_and_hms(2026, 12, 8, 9, 0, 0).unwrap(),  // 04:00 ET pre-market open (overnight over, still not RTH)
            Utc.with_ymd_and_hms(2026, 12, 8, 13, 0, 0).unwrap(), // 08:00 ET pre-market
            Utc.with_ymd_and_hms(2026, 12, 8, 14, 29, 0).unwrap(),// 09:29 ET
            Utc.with_ymd_and_hms(2026, 12, 8, 21, 0, 0).unwrap(), // 16:00 ET close
            Utc.with_ymd_and_hms(2026, 12, 8, 23, 59, 0).unwrap(),// 18:59 ET after-hours
            Utc.with_ymd_and_hms(2026, 12, 12, 15, 0, 0).unwrap(),// sat 10:00 ET
        ];
        for ts in extended {
            assert!(!bar_reaches_engine(ts, false), "{ts} must not reach an indicator");
        }
        assert!(!is_overnight_session(Utc.with_ymd_and_hms(2026, 12, 8, 9, 0, 0).unwrap()), "04:00 ET ends the overnight session");
        assert!(!is_overnight_session(Utc.with_ymd_and_hms(2026, 12, 8, 1, 59, 0).unwrap()), "20:59 ET is not yet overnight");
        // regular hours pass; demo mode is the only exemption
        assert!(bar_reaches_engine(Utc.with_ymd_and_hms(2026, 12, 8, 14, 30, 0).unwrap(), false));
        assert!(bar_reaches_engine(Utc.with_ymd_and_hms(2026, 12, 8, 20, 59, 0).unwrap(), false));
        assert!(bar_reaches_engine(overnight[2], true));
        let _ = et;
        // the queue time: anything in the overnight session resolves to the coming 04:00 ET
        let four_am = Utc.with_ymd_and_hms(2026, 12, 8, 9, 0, 0).unwrap();
        assert_eq!(overnight_session_end(overnight[0]), four_am);
        assert_eq!(overnight_session_end(overnight[3]), four_am);
    }

    #[test]
    fn early_close_ends_regular_hours_at_the_calendar_close() {
        // 2026-11-27 (fri, half day): 17:59 UTC = 12:59 EST → open; 18:00 UTC = 13:00 → closed
        let close = 13 * 60;
        assert!(is_regular_hours_with_close(Utc.with_ymd_and_hms(2026, 11, 27, 17, 59, 0).unwrap(), close));
        assert!(!is_regular_hours_with_close(Utc.with_ymd_and_hms(2026, 11, 27, 18, 0, 0).unwrap(), close));
        assert!(!is_regular_hours_with_close(Utc.with_ymd_and_hms(2026, 11, 27, 20, 0, 0).unwrap(), close));
        // the same instant is open on a normal day
        assert!(is_regular_hours_with_close(Utc.with_ymd_and_hms(2026, 11, 27, 20, 0, 0).unwrap(), RTH_CLOSE_MINUTES));
    }

    #[test]
    fn weekends_are_closed() {
        assert!(!is_regular_hours(Utc.with_ymd_and_hms(2024, 7, 13, 15, 0, 0).unwrap())); // sat
        assert!(!is_regular_hours(Utc.with_ymd_and_hms(2024, 7, 14, 15, 0, 0).unwrap())); // sun
    }

    #[test]
    fn eastern_date_rolls_at_midnight_eastern_not_utc() {
        // 03:30 UTC on jul 17 is 23:30 EDT on jul 16
        let d = eastern_date(Utc.with_ymd_and_hms(2024, 7, 17, 3, 30, 0).unwrap());
        assert_eq!(d, NaiveDate::from_ymd_opt(2024, 7, 16).unwrap());
    }

    #[test]
    fn parse_hm_works() {
        assert_eq!(parse_hm("11:55"), Some(715));
        assert_eq!(parse_hm(""), None);
        assert_eq!(parse_hm("x"), None);
    }
}
