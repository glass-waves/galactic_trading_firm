# research round 4 — report (2026-12-05)

brief: `BRIEF.md`. four desks, **96 cells scanned** (idx-intraday 33, overnight-events 26, overnight-calendar 37,
data-feeds 0 — no backtests), all on the train window with the gated record from 2023-01-01 to 2025-06-30, house costs
and 2× costs, a ledger line per cell (`ledger.jsonl`), controls on every calendar and event cell. the holdout was not
read. nothing is live; nothing was bought. desk reports: `idx-intraday.md`, `overnight-events.md`,
`overnight-calendar.md`, `data-feeds.md`.

## the one line that matters

**no cell passes the second-book gate.** one cell has a real record and misses on two checks, one of which is a rule
that no overnight book can pass as written: **PEAD, long after an earnings open-gap > +3 %, hold 10 sessions** on the
58-name daily universe — PF 2.66 on 108 trades from 2023, PF 2.57 at 2× costs, every year positive, daily corr with row 25
−0.09, pooled Sharpe 2.00 vs row 25's 1.11. everything intraday on index / ETF instruments is dead at costs, every
calendar overnight book is dead or too rare to judge, and no data feed is worth buying at a 10k book.

## ranked candidates

| # | candidate (desk) | extra trades / month | evidence | build cost | corr with row 25 | PF / PF 2× (2023 →) | gate | verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | **PEAD gap > +3 % hold-10**, long only, 58 names, $1k slots, ≤ 10 open (overnight-events) | **3.6** (108 trades / 30 months; 100-trade floor met in backtest, ~28 months live) | Ball–Brown / Bernard–Thomas; what survives in large caps is the price reaction over 1–2 weeks (Brandt et al. 2008; Martineau 2021 says classic SUE drift is gone). our record: 98th percentile of random-date entries; LOYO PF 1.75–3.97; PF 1.87 without TSLA/NVDA/SBUX. **caveat:** the same gap rule on non-earnings days earns PF 1.90 — a good part is generic gap continuation in a bull-market train window | **7–10 engine days**: positions that survive the daily stop and the flatten (the risky part, 2–3 d), a daily-signal book type (buy open, sell close of session N, 2 d), a multi-session backtest driver (2 d) or adopting the daily sim as reference, gap-risk rule (1 d), gate variant + carried-position reporting (1–3 d). **alternative: a 2–3 day script** that paper-trades it on the Alpaca account with tagged orders, no engine change | **−0.09**, 0 % overlap | **2.66 / 2.57**; 2022 +660 (reported), 2023 +185 / 1.30, 2024 +1,347 / 5.59, 2025h1 +533 / 2.57 | fails 2 of 11: own-P&L lower bound −258 (P(≤0) 0.66 % vs the 0.40 % Šidák level for 26 cells — **at the round's 96 cells the level is 0.11 %, a clear fail**); pooled drawdown −444 vs floor −262 (**structural**, see below). passes PF, 2× costs, years, worst year, trades, corr, pooled Sharpe, overlap | **the only candidate**; see "how to take it through the gate" |
| 2 | sector-ETF gap vs SPY's gap, fade ≥ 1 %, 09:31 → 11:00 (idx-intraday) | 8.2 | catalog #16 practitioner lore, now measured on XLK/XLF/XLE/SMH | small (gap-vs-SPY indicator, morning window on new tickers) | −0.01 | 1.14 / 0.94; ex-best-year 0.96 | fails PF, 2× costs, bootstrap (P 0.26) | dead at costs |
| 3 | pre-holiday SPY close → close (overnight-calendar) | 0.9 (~9 years to 100 trades) | Ariel 1990, Lakonishok–Smidt 1988; reported decayed since the 1990s | 1-night hold, MOC orders, holiday calendar | −0.01 | 1.76 / 1.27; +9 / +10 / +1 by year | fails trades, bootstrap (random 1-session p 0.28) | watch, do not build |
| 4 | free GEX gate (SqueezeMetrics daily CSV, 2011 →) for last-30-min momentum after GEX < 0 (data-feeds) | ~1.1 signal days/month from 2023 (33 negative-GEX days) | Baltussen et al. 2021 hedging-demand momentum; our ungated last-30-min test (c08) is dead −6.8 bps | ~1 week (nightly pull, stored daily value, indicator, backtest file) | n/a | not tested this round | n/a | a **stage-0 pretest as a gate on an existing window**, never a book (7.5 years to 100 trades) |
| 5 | VWAP fade SPY/QQQ/IWM with a VPIN-style gate (idx-intraday) | 5.5 | catalog #22 folklore + Easley et al. 2012 for the gate; never measured on ETFs in print | medium | +0.01 | 0.92 / 0.52; IWM-only PF 1.30 on 58 trades, 0.69 at 2× | fails PF, 2×, years | dead: best gross +5.8 bps vs a 6–9 bps round trip; reversed side loses 12 bps, so the direction is informative and the edge smaller than costs |
| 6 | turn-of-month close-to-close [−1,+3] SPY/QQQ/IWM (overnight-calendar) | 1.0 | McConnell–Xu 2008 | 3–4-night hold | −0.07 | 1.13 / 1.18 / 0.67 | random 4-session p 0.48–0.79; mid-month shift earns as much | dead (the [−1,+2] neighbour at PF 1.45 is noise around a dead primary) |
| 7 | overnight-only drift SPY/QQQ/IWM, all variants (overnight-calendar) | 21 | Lou–Polk–Skouras 2019; the "night effect" | 1-night hold every night | — | gross 3–6 bps a night vs 6.2 bps round trip; net 0.84–1.05, 2× 0.62–0.86 | fails | dead: no night effect 2022–25h1 (SPY's intraday leg earned more than its overnight leg) |
| 8 | sector relative strength 10:30 → 15:55 (idx-intraday) | 20 | no intraday paper (Moskowitz–Grinblatt is monthly) | medium (engine cannot rank across tickers) | +0.15 | 0.98 / 0.81 | fails | dead: signal has the right sign (reversed −15 bps, random sector −8.8), two legs cannot pay two round trips |
| 9 | closing-auction imbalance → last-10-min book (data-feeds) | 15–20 | Bogousslavsky–Muravyev 2023, NY Fed: price pressure that *reverses*, on stocks/futures | 2–3 weeks: feed client, MOC order type, 15:50–16:00 session, backtest file | n/a | estimate **−3 bps net** (−5…+2), −9 at 2× | — | not pursued at any book size: the edge, not the price, is the problem. history ≈ free (Databento credit), live ≈ $1/month/venue via IBKR; a real live feed ≥ $33k/yr |
| 10 | options OI by strike for 0DTE pinning (data-feeds) | ~20 | practitioner-only; our days-to-expiry proxy is dead | 3–4 weeks | n/a | not testable without history (~$40 once, ThetaData) | — | cost further only if the free GEX pretest shows gross > 7 bps. Alpaca already returns open interest per contract for free — a $0 nightly archive would build clean point-in-time data for a 2027 test |
| — | also dead this round | | FOMC close → next close (random p 0.15 from 2023, 0.77 with 2022), month-end day (random p 0.26), SPY-hedged residual reversal (PF 0.47, both sides lose), earnings mirror shorts (PF 0.59–0.77), PEAD holds of 3 / 5 (≈ random), the 5 % gap-aware stop (lowers every PF), the four-name PEAD book (11 trades) | | | | | |

## where the gate and the risk rules have to change for an overnight book

- **pooled drawdown.** the gate requires pooled max drawdown ≥ 1.10 × row 25's. row 25's train drawdown is −238 on 10k
  because it is flat every night; any book that holds overnight on its own 10k will have a deeper drawdown than that,
  so the check is unpassable by construction, not by evidence. restate it as a **floor on combined capital** (e.g. pooled
  max drawdown ≥ −8 % of the combined capital) and keep the "no deeper than live × 1.10" form for intraday books.
  **this is a gate change and needs the owner's yes.**
- **mark-to-market.** the gate's daily series must be close-to-close for a carried book (the realised-at-exit series
  flatters a 10-session hold; the desk swapped it in and said so). the Sharpe / drawdown definitions stay.
- **the 100-trade floor** is right for a 3.6-trade/month book (28 months live; met on the backtest). a 1-trade/month
  calendar book needs ~9 years — such books are not candidates at our size; a pooled basket of calendar events would be
  a new, pre-declared cell.
- **risk rules the engine lacks:** positions that survive the 13:10 PT stop and the `force_exit_by` flatten; an overnight
  stop = next open (worst overnight move against a PEAD position −12.3 %, worst book day −$298); position and book caps
  (10 slots × $1k = 100 % gross on the book's capital); the daily-loss breaker and `book_sessions` aware of carried
  positions; MOO/MOC orders; a holiday calendar (now exists). borrow is not modelled (long-only candidate, irrelevant).
- **the holdout is not clean for PEAD.** the 2026-09-26 swing study measured this exact rule family through 2026-09
  (open-gap trigger PF by year 1.40 / 2.07 / 3.47 / 1.60 / 1.23 for 2022–2026). a holdout reveal would re-measure
  known numbers, as it would have for turn-of-month. the honest out-of-sample for this book is **forward**.

## how to take candidate 1 through the gate — recommendation

1. **gate change (owner's yes):** restate pooled drawdown as a capital floor for carried books; keep everything else.
   with that, the PEAD cell fails exactly one check: the Šidák-adjusted own-P&L bound. at 26 desk cells it is a near
   miss (P 0.66 % vs 0.40 %); at the round's 96 cells it is a clear miss. we do not loosen the bar. the backtest cannot
   pass it; only new data can.
2. **forward evidence, cheaply:** a **daily-signal paper-trading script** (2–3 days, no engine change) that reads EDGAR
   8-K 2.02 filings (free; `research/swing/fetch_earnings_edgar.py` exists) and the prior close/open, buys at the open
   after an open gap > +3 %, sells at the close of session 10, $1k slots, ≤ 10 open, tagged orders on the Alpaca paper
   account, trades written to `trades` with `book='paper:pead'` and `source='shadow'` so the pipeline's parity and the
   sentinel see it. that gives ~3.6 fills a month from a clean period (post 2026-09) with zero engine risk. judge after
   50 trades (~14 months) by the same gate on the forward series; build the engine's multi-day support only if it holds.
   this is a decision for the owner: a new paper book, not a live one, but it does place paper orders.
3. **buy nothing.** run the free GEX CSV as a stage-0 gate pretest (c-cell in `research/pretest/`), truncated at
   2025-06-30; start the $0 nightly Alpaca open-interest archive if the owner wants an OI test in 2027.
4. **mark the matrix:** #16 sector ETFs dead, #22 IDX dead, intraday sector RS dead, #8 overnight drift dead (2022–25h1),
   #17 overnight ToM dead, pre-holiday "watch", #14 PEAD "pass-train, holdout contaminated, forward only".

## what this round says about the web

the catalogue of cheap, documented intraday anomalies on liquid US instruments is exhausted at our cost model: every
index/ETF intraday idea grossed +6 to +12 bps against a 6–9 bps round trip. the overnight space has one real
candidate and it is an event book at 3–4 trades a month with meaningful gap risk. the web will be row 25 plus, at best,
one slow event book for a long time; the next edge, if any, is in data we do not have (and cannot justify buying at
10k) or in instruments outside US equities. that is worth knowing before another round is funded.
