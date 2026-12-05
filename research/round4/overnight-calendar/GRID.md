# overnight-calendar desk — registered grid (written 2026-12-05 before any cell was run)

window: train 2022-01-03 → 2025-06-30 (every series truncated; a trade whose exit needs a later bar is dropped).
gated: 2023-01-01 → 2025-06-30. sizing: 10 % of a 10k book ($1,000 notional, whole shares). costs: house 3 bps +
$0.005/share per side; 2x = 6 bps + $0.01. dividends NOT credited (bars are split-adjusted only; see report).
fills: entries/exits at the session's official close (MOC) or official open (MOO). calendar rules are known in
advance, so entering at the close of the session before the window is not look-ahead; the "after a down day"
filter is known at the close it trades (entry at that close, MOC with the 15:59 print as the decision — see report).

window labelling = return-day labelling (McConnell–Xu / Lakonishok–Smidt): [a, b] = hold the returns of days a..b,
i.e. buy the close of the session before day a, sell the close of day b. day −1 = last session of the month,
+1 = first session of the new month (no day 0).

| # | cell | instruments | cells |
|---|---|---|---|
| A1 | ToM [−1,+3] close-to-close (4 sessions) — PRIMARY | SPY QQQ IWM | 3 |
| A2 | ToM [−1,+1] (2 sessions) | SPY QQQ IWM | 3 |
| A3 | ToM [−1,+2] (3 sessions) | SPY QQQ IWM | 3 |
| A4 | ToM [−4,+3] Ariel-style (7 sessions) | SPY QQQ IWM | 3 |
| A5 | control: mid-month shift, sessions 10..13 of the month (4 sessions) | SPY QQQ IWM | 3 |
| A6 | control: random 4-session holds, 5,000 draws of the same trade count, p of the A1 mean | SPY QQQ IWM | 3 |
| A7 | control: A1 SPY P&L by month of year, PF ex-best month | SPY | 1 |
| B1 | overnight close→next open, every session | SPY QQQ IWM | 3 |
| B2 | B1 only after a down day (close < prior close) | SPY QQQ IWM | 3 |
| B3 | B1 only Mon–Thu entries | SPY QQQ IWM | 3 |
| B4 | control: the intraday leg open→close every session | SPY | 1 |
| C1 | month-end day: close(d−2) → close(d−1) | SPY QQQ IWM | 3 |
| C2 | quarter-end day only | SPY | 1 |
| C3 | last 30 min of the month-end session 15:30→16:00 (intraday — outside this desk's scope, reported only) | SPY | 1 |
| D1 | pre-holiday: close before → close of the session before an exchange holiday | SPY | 1 |
| D2 | FOMC: close of FOMC day → next close | SPY | 1 |
| D3 | control: random 1-session close-to-close holds, 5,000 draws, p for C1-SPY / C2 / D1 / D2 | SPY | 1 |

total registered: 37 cells. Šidák n for the gate = the ledger count of this desk (37).
