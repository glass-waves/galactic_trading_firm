pub mod atr_trailing_stop;
pub mod fixed_pct_stop;
pub mod opening_range_stop;
pub mod max_hold_timeout;
pub mod profit_trailing_stop;
pub mod session_close;
pub mod vwap_stop;

pub use atr_trailing_stop::{atr_trailing_stop_factory, AtrTrailingStop};
pub use fixed_pct_stop::{fixed_pct_stop_factory, FixedPctStop};
pub use max_hold_timeout::{max_hold_timeout_factory, MaxHoldTimeout};
pub use profit_trailing_stop::{profit_trailing_stop_factory, ProfitTrailingStop};
pub use session_close::{session_close_factory, SessionCloseExit};
pub use vwap_stop::{vwap_stop_factory, VwapStop};
