# carried (multi-day) books — design, before any code (2026-12-05 evening)

owner's words (relayed): "a strat with a PF of 2.66 on 100 trades seems like it should at least be tested on paper"; "we need to
remove barriers to multi day trading … figure out a clever solution." the relay asked for a design on four questions. this is
this session's answer; nothing here is built, nothing goes live, no gate change lands until the owner has seen it.

## the clever part: do not make the intraday engine multi-day

every "barrier" in `research/round4/REPORT.md` (positions that survive the 13:10 PT stop and the `force_exit_by` flatten, a
multi-session backtest driver, the daily-loss breaker and `book_sessions` assuming intraday, the orphan reconcile that
**closes** any broker position the primary does not know) is a property of the tick engine, and PEAD does not need the tick
engine. its signal is a daily event (an 8-K acceptance timestamp + yesterday's close and today's open), its orders are two
auction orders ten sessions apart, and its reference backtest already exists as a daily simulator (`research/swing/sim_daily.py`,
re-done by the round-4 desk in `research/round4/overnight-events/sim.py`). so:

1. **a carried book is a daily executor, not an engine book.** a small python job (stdlib + the Alpaca REST API) runs at
   ~09:00 ET: reads the signals (EDGAR acceptance timestamps, prior close / open from Alpaca daily bars), places **market-on-open
   (`opg`)** orders for new entries and **market-on-close (`cls`)** orders for positions reaching session 10, enforces the risk
   rules below, and writes fills to `trades` with `book='carried:pead'` and `source='paper'`. ~250 lines. it is backtested by the
   daily simulator with the same fill rule (open / close ± costs), so parity is "did the auction print match the bar's open/close".
2. **its own Alpaca paper account.** Alpaca lets one login hold up to three paper accounts ("Open New Paper Account" in the
   dashboard; the three-account limit is from Alpaca staff on the forum, confirm in the dashboard). a second account gives the
   carried book its own keys (`APCA_CARRIED_KEY_ID/SECRET` in the env file), its own equity and buying power, and — the point —
   **no shared positions**: the intraday trader's start-up reconcile never sees them, so its `ORPHAN_POLICY=adopt` (adopt traded
   tickers, **close** the rest) cannot liquidate a carried position, and the carried book cannot collide with row 25 on a symbol.
   capital isolation comes free: the carried account is funded with exactly the book's capital (reset to $10k), so "capital slice
   beside row 25" is two account balances, not an allocation rule in code. the trader's `MAX_LIVE_CAPITAL` idea (plan I4) is not
   needed for this book.
   fallback if the owner prefers one account: a `carried_positions` table the trader's reconcile consults (a broker position that
   matches a carried row is not an orphan), a symbol-disjointness check against the primary's names, and the SIGTERM flatten made
   book-aware. ~3 days of Rust in the live path — the thing we are avoiding.
3. **mark-to-market nightly.** a job after the close writes `book_daily(book, date, realised, unrealised, equity)` from the
   account's positions and closes; the gate's daily series for a carried book is that equity change, close-to-close, not the
   realised-at-exit series (a 10-session hold flatters realised).
4. **the same plumbing watches it.** `watchdog.sh` gets a carried-book section (a position older than its hold + 1, an unfilled
   `opg`/`cls`, the account's equity move > X % in a day), `sentinel.sh` expects the executor's daily run, the export writes the
   book's day, the EOD review reports it next to the primary. the pipeline's `books` row for it has `role='carried'`,
   `config_version_id NULL`, and a `spec` json (universe, rule, hold, slots, capital) instead of a config blob.

## 1. the gate for carried books

the problem: `pooled_max_dd ≥ 1.10 × live dd` fails any book that holds overnight next to a book that is flat every night
(row 25's train drawdown is −238 on 10k because it is never exposed overnight). three candidate replacements:

| option | rule | what it buys | what it costs |
|---|---|---|---|
| **A. capital floor** | pooled max drawdown ≥ −8 % of combined capital (and the book's own max dd ≥ −10 % of its own capital) | the number the account owner actually feels; binds every book the same way; row 25 alone is at −2.4 %, PEAD alone −4.4 %, pooled on 20k ≈ −2.5 % | a fixed number, not relative to the live book; picked by us (8 %) |
| B. exposure-normalised | compare drawdown per unit of gross exposure-days (dd ÷ Σ |position| × days held) between the live book and the pooled book | "fair" in a textbook sense | opaque; an overnight book has far more exposure-days by construction, so the ratio flatters it — this is the loosening we must not do |
| C. own-risk budget only | drop the pooled drawdown check; keep pooled Sharpe ≥ live; add the book's own close-to-close max dd ≥ −10 % of its capital and worst overnight gap ≥ −5 % | simple; the book is judged on its own risk | loses the one portfolio-level drawdown statement the plan wanted |

**pick A**, with the caveats stated: it is a *different* rule for carried books, not a loosened one — for intraday books the
relative rule (live × 1.10) stays, because it is stricter there and that is the point; the 8 % is a declared risk budget on
the paper account, revisited only by the owner. the Sharpe check stays as is (pooled daily Sharpe ≥ live alone, close-to-close
series for the carried book). the 100-trade floor stays for *capital*; see §2 for paper.

## 2. paper vs capital — two lanes

agree with the relay, and it matches the owner's instinct: **paper is the forward-evidence lane, capital is the gated lane.**

- **paper lane** (a carried book on its own paper account, or an intraday shadow book as today): entry bar = the stage-0 /
  train bar it already clears — own PF ≥ 1.3 from 2023 at house costs, PF ≥ 1.0 at 2× costs, ≥ 60 trades from 2023, random-session
  controls, |corr with row 25| ≤ 0.5, a written risk budget (slots, per-position size, overnight stop, book capital). **no Šidák
  requirement to start paper**: paper trading is how a multiply-tested hypothesis earns clean data, it is not a claim of edge.
  paper books never count toward live capital and are never promoted by the pipeline's auto-promotion.
- **capital lane**: the full `second-book` gate — with the carried-book drawdown rule from §1 — applied to the **forward paper
  series** once it reaches the trade floor (100 trades; for PEAD at 3.6 a month that is ~28 months, so the owner may set an
  interim review at 50 trades), with `cells_scanned = 1`: a pre-registered forward series of one hypothesis is one test. this
  is the honest way out of the Šidák trap — not a smaller count on the backtest, but data the backtest never saw.
- **the backtest's role shrinks to admission.** the 116-cell programme count stays on every backtest claim; it just stops being the
  thing that decides whether a strategy gets paper.

pushback on one point the relay did not raise: "whatever the second-book gate says" must not become "whatever the paper P&L
says". a paper book that is up after 30 trades is not promoted on that; the forward series goes through the same gate at 100.

## 3. engine fit and effort (the executor route)

| piece | what | effort | who |
|---|---|---|---|
| second paper account | dashboard "Open New Paper Account", fund at $10k, two keys into the env file as `APCA_CARRIED_*` | 15 min | **owner** |
| EDGAR acceptance timestamps | extend the earnings fetcher to record the 8-K acceptance datetime (the pool's files hold dates only); nightly for the universe | 0.5 d | agent |
| daily executor `scripts/carried/pead.py` | signals → `opg` entries (submitted before 09:28 ET) / `cls` exits on session 10 (before 15:50), slot and size rules, state in `carried_positions`, fills → `trades` (`book='carried:pead'`), one ntfy `trade` line per fill (the owner's rule) | 2 d | agent |
| risk rules | ≤ 10 slots × $1k; no adds; overnight stop: a position whose open gaps ≥ 5 % against it is exited at that open (`opg` placed at 09:00 from the pre-market print, or at the first regular print); book stop: equity −8 % → flatten at the close and halt; the holiday calendar already exists | 0.5 d | agent |
| mark-to-market + reporting | `book_daily` nightly from the account; export/EOD lines; watchdog + sentinel checks | 1 d | agent |
| reference backtest / parity | the daily simulator as reference (same fills); a parity check = auction print vs bar open/close per fill | 0.5 d | agent |
| gate variant | `gates.second_book` carried-book branch (§1 rule A), MTM series, `cells_scanned=1` for forward series | 0.5 d | agent |
| systemd | one timer (08:55 ET / 05:55 PT) + a unit that reads the env file; `install.sh` | owner installs | owner |

≈ 5 agent-days, **zero changes to the Rust engine or the primary's path**. the engine route (persistence, book-aware flatten,
multi-session driver, reconcile changes) was 7–10 days in the live path and is not needed for this book or for any
daily-signal book; it would only be needed for a multi-day book that *also* wants intraday entries and exits.

## 4. where R5-1 (the fresh-50 PEAD replication) fits

run it **first and in parallel**: it is a day of work on free data, it does not touch the holdout, and it answers the question
the paper book cannot answer for two years — whether the 58-name record is three names and a bull market, or a rule.
- R5-1 passes its replication test → the paper book starts on **58 + 50 names** (more signals: ~6 a month instead of 3.6, so the
  100-trade floor arrives in ~16 months), and the "three names" worry is retired.
- R5-1 fails → the paper book still starts (the owner's call: PF 2.66 earns a paper test), but on the 58 names only and with the
  caveat written on the book's `books.purpose`; the replication result is the first thing the gate sees when the forward
  series is judged.
either way the universe for the paper book is fixed in the spec file before the executor's first order.

## order of work (if the owner agrees)

1. owner: second paper account + keys; decide the carried-book drawdown rule (A) and the paper-lane bar (§2).
2. agent: R5-1 (spec and universe committed first; EDGAR timestamps; replication alpha + pooled gate) — one day.
3. agent: the executor + risk rules + MTM + watchdog/sentinel lines + gate variant — about five days, each piece its own commit,
   `docs/agent-breakdown.md` updated as it lands (new book type, new timer, new gate rule).
4. owner: install the timer; the book starts on the next earnings season.
5. R5-2 / R5-3 (re-prices, ORB on SIP) run alongside for the record; they do not block anything.

## what I would want the relay to agree to

- the executor + separate-paper-account design over the engine route (if it sees a hole in the account isolation, say where);
- gate option A for carried books, intraday books unchanged;
- the two-lane rule in §2, including "paper P&L never promotes by itself";
- R5-1 first, in parallel, with the two outcomes above pre-agreed.
