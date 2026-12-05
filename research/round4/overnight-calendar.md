# round 4 — overnight-calendar desk (2026-12-05)

**Verdict: no candidate. 37 cells scanned, 0 pass the second-book gate.** Every calendar cell fails on the 100-trade
floor and the Šidák day-bootstrap bound. The primary turn-of-month cell is no better than random 4-session holds. The
overnight-only drift is negative after costs on all three ETFs. Two cells look clean but cannot be separated from luck
at about 9 trades a year: pre-holiday and FOMC close→next close. They are named below as "watch, do not build".

## method
- Grid registered before any run: `research/round4/overnight-calendar/GRID.md`. Code: `.../run.py`. Output: `.../results.json`
  and `out.txt`. 37 ledger lines in `research/round4/ledger.jsonl` (controls included), so the desk's Šidák n is 37.
- Window: train only. Every series is cut at 2025-06-30, and a trade that would need a later bar is dropped. The gated
  numbers start 2023-01-01; 2022 is reported separately.
- Data:
  - SPY: official open/close from `research/swing/daily/SPY.csv`.
  - QQQ: the 09:30 open / 15:59 close of the SIP 1m bars in `data/bars/`.
  - IWM: the same, from the IEX 1m bars in `data/bars_iex/`.
  - Check of the close proxy: SPY's official close sits a mean 1.0 bp (p95 2.5 bp) from the 15:59 1m close.
- Sessions: NYSE sessions are the dates in the SPY daily file. Exchange holidays are the weekdays missing from it
  (this includes 2025-01-09).
- Sizing: $1,000 per trade (10 % of 10k), whole shares.
- Costs: house costs are 3 bps + $0.005/share per side; 2× doubles both.
- **Dividends are not credited** (bars are split-only). This biases the cells that hold over an ex-date against the
  book, by at most about 1.3 %/yr of notional on SPY (≈ $13/yr at this size). It changes no verdict.
- Fills: MOC/MOO. Calendar rules are known in advance, so entering at the close before the window is not look-ahead.
  The B2 "down day" filter decides on the official close it trades at (≈ 1 min of look-ahead, which favours the cell).
- Window labels follow return days (McConnell–Xu 2008; Lakonishok–Smidt 1988). [−1,+3] = buy the close before day −1,
  sell the close of day +3: 4 sessions. Day −1 is the month's last session; there is no day 0.
- Daily series for the gate are close-to-close mark-to-market. An overnight close→open trade is booked on its exit
  session. They are compared with row 25's train trades.
  - Row 25 from 2023: Sharpe 1.11, max drawdown −238.

## cells (gated 2023 → 2025h1 unless marked; PF / PF at 2× costs; years = P&L/n/PF)

| cell | inst | n | P&L | PF | 2× | 2022 · 2023 · 2024 · 2025h1 | control / note |
|---|---|---:|---:|---:|---:|---|---|
| A1 ToM [−1,+3] (primary) | SPY | 29 | +18 | 1.13 | 1.04 | −22 · +36 · −10 · −8 | random-4 p 0.48 |
| A1 | QQQ | 29 | +36 | 1.18 | 1.10 | −22 · +50 · −11 · −3 | random-4 p 0.50 |
| A1 | IWM | 29 | −122 | 0.67 | 0.63 | +3 · +45 · −133 · −34 | random-4 p 0.79 |
| A2 ToM [−1,+1] | SPY/QQQ/IWM | 29 | +34/+23/−44 | 1.49/1.19/0.76 | 1.28/1.07/0.69 | 2024 negative on all three | — |
| A3 ToM [−1,+2] | SPY/QQQ/IWM | 29 | +47/+67/−51 | 1.45/1.42/0.82 | 1.31/1.31/0.77 | 2024 −13/−38/−122 | neighbourhood pick |
| A4 Ariel [−4,+3] | SPY/QQQ/IWM | 29 | +73/+139/−24 | 1.47/1.56/0.93 | 1.38/1.48/0.88 | all of it is 2023 (QQQ +199, then −24/−36) | ex-best-yr PF 0.75/0.72 |
| A5 mid-month 10..13 (ctrl) | SPY/QQQ/IWM | 30 | +6/+36/+48 | 1.04/1.18/1.18 | — | — | ≈ A1: no turn-of-month premium |
| A7 month-of-year (ctrl) | SPY | — | — | — | — | — | A1 ex-best month (Feb) PF 0.83 |
| B1 overnight every night | SPY/QQQ/IWM | 623 | −137/−28/−153 | 0.85/0.98/0.92 | 0.62/0.78/0.74 | only 2024 positive | gross PF 1.16/1.23/1.13, +3.3/+5.8/+3.9 bp per night vs ≈ 6.2 bp cost |
| B2 overnight after down day | SPY/QQQ/IWM | ≈270 | −22/+30/−144 | 0.95/1.05/0.84 | 0.73/0.86/0.68 | — | — |
| B3 overnight Mon–Thu | SPY/QQQ/IWM | 496 | −85/+42/−118 | 0.88/1.04/0.92 | 0.64/0.83/0.75 | — | — |
| B4 intraday leg (ctrl) | SPY | 624 | +29 | 1.02 | 0.82 | — | gross +4.9 bp > overnight's +3.3: no "night effect" in 2022–25h1 |
| C1 month-end day | SPY/QQQ/IWM | 30 | +23/+22/−11 | 1.37/1.24/0.91 | 1.15/1.07/0.78 | SPY 2024 −18 | random-1 p 0.26 (SPY) |
| C2 quarter-end day | SPY | 10 | +17 | 2.51 | 1.95 | −36 · +15 · −4 · +6 | random-1 p 0.23 (n=10) |
| C3 month-end 15:30→close | SPY | 30 | +4 | 1.15 | 0.76 | — | intraday: outside desk scope, dead at 2× |
| D1 pre-holiday | SPY | 26 | +20 | 1.76 | 1.27 | +4 · +9 · +10 · +1 | random-1 p 0.28; 4/4 years positive |
| D2 FOMC close→next close | SPY | 20 | +36 | 1.85 | 1.60 | −77 · +14 · +21 · +1 | random-1 p 0.15 gated, 0.77 with 2022 |

Daily correlation with row 25 is −0.12 … +0.01 for every cell, and there is no entry-time overlap (overlap share 0).
That is the one thing an overnight calendar book offers.

## ranked candidates (none passes; ranked by how much the evidence would have to improve)
Gate line for all three: fail on `trades_from_2023`, fail on `own_pnl_lower_bound`; corr, Sharpe, drawdown and overlap
checks pass.

1. **D1 pre-holiday SPY (watch, do not build).**
   - About 0.9 trades/month (≈ 9/yr), so it needs ≈ 9 years to reach 100 trades.
   - Evidence: Ariel 1990 and Lakonishok–Smidt 1988, measured on US indices. Vergin–McGinnis 1999 and later work report
     it largely gone after the 1990s.
   - Build: overnight hold of one night (MOC entry, MOC exit next session); holiday calendar.
   - Corr −0.01.
   - PF 1.76, 2× 1.27; 2022 +4, 2023 +9, 2024 +10, 2025h1 +1. Worst trade −1.25 %.
   - Gate: bootstrap lower bound −30 at the Šidák level; random 1-session p = 0.28.
2. **D2 FOMC close→next close SPY (dead in my view).**
   - 0.7 trades/month.
   - Evidence: the Lucca–Moench pre-FOMC drift is dead intraday here (round 1b); this post-announcement overnight version
     has no paper behind it.
   - Build: same as D1.
   - Corr 0.00.
   - PF 1.85, 2× 1.60; but 2022 −77 on 8 trades.
   - Gate: lower bound −52; train-wide random p = 0.77.
3. **A3 ToM [−1,+2] SPY / QQQ (dead).**
   - About 1 trade/month.
   - Evidence: McConnell–Xu 2008 (US + 34 countries, 1926–2005); decay reported post-2000 in some samples.
   - Build: 3-night hold.
   - Corr −0.07 / −0.08.
   - PF 1.45 / 1.42, 2× 1.31; 2024 negative on both.
   - Gap risk: worst hold −3.6 % / −5.5 % (2022-10-28).
   - It is a neighbour of a primary that loses to random holds (A1 p ≈ 0.5), and the mid-month control earns about as
     much. Treat it as noise.

**What died:**
- Turn-of-month close-to-close on all three ETFs. The primary is no better than random 4-session holds, the mid-month
  shift matches it, IWM is negative, and month-of-year shows no single-month concentration rescuing it. This confirms
  pretest #17 with proper controls.
- Overnight drift in every variant. Gross is +3–6 bp a night, below the round-trip cost. 2024 is the only good year.
  The intraday leg out-earned the overnight leg on SPY.
- Month-end day on IWM.
- The quarter-end day, whose n = 10 is uninterpretable.
- The last-30-min month-end cell (intraday, dead at 2× costs).

## what an overnight calendar book would need (if a later round revives D1)

Engine:
- positions that persist across the 13:10 PT stop and the `force_exit_by` flatten (the broker reconcile already adopts
  orphans);
- MOC/MOO order types, or an exit on the first bar;
- a multi-session backtest driver;
- `book_sessions` / the daily-loss breaker counting a held position;
- an overnight stop rule (stop = next open; the worst move hit here is −4 % on SPY overnight, −8.7 % on a 7-session
  QQQ hold);
- a holiday calendar.

Gate:
- the Sharpe and drawdown already use close-to-close mark-to-market here;
- the 100-trade floor is unreachable for a ≈ 1-trade/month calendar book (8–10 years). A pooled basket of SPY calendar
  events would be ≈ 2–3 trades/month, but that is a new, post-hoc cell and was not tested;
- the bootstrap at Šidák(37) needs an effect several times larger than these. No change to the bar is recommended on
  this evidence.

Data / cost: none needed beyond what we have. Dividend crediting would need an ex-date feed (free from Alpaca corporate
actions) and is immaterial at this size.
