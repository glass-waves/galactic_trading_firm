# round 4 — overnight-events desk: earnings-reaction continuation (PEAD) as a 1–10 session book

code `research/round4/overnight-events/sim.py` (grid pre-registered in `GRID.md`, output `results.json`); 26 ledger
lines in `research/round4/ledger.jsonl`. train only: every daily series cut at 2025-06-30; gated = entries
2023-01-01 → 2025-06-30, 2022 reported. no commits, no DB writes.

## method
- **universe** the 59 names of `research/swing` minus XOM (no 8-K 2.02 filings; the prior study's largest-gap proxy
  is look-ahead) = 58. caveat: the list is today's mega-caps (survivorship), split-adjusted prices (only the $/share
  cost is affected, and conservatively).
- **event, leak-free.** the 2026-09 study took "filing day or next, whichever gaps more" — that picks the day by its
  gap. here: f = first session on/after the 8-K 2.02 filing date; reaction session R = f if volume(f) ≥ 1.8 × the
  20-session median (pre-market report), else f+1 (after-close report). uses nothing past the close of R. 982 events,
  55 % classified R = f; the four names (all after-close reporters) all land on f+1.
- **trade.** trigger c2c(R) or open gap(R) beyond ±3 %; enter at the **open of R+1** (signal known at R's close);
  exit at the close of session N (N = 3/5/10). $1,000 (10 % of a 10k book) per position, whole shares, one per
  name, **cap 10 concurrent** (100 % gross), first-come. costs house 3 bps + $0.005/sh per side; 2× re-priced.
  stop variant: 5 %, gap-aware (open beyond the stop fills at the open). shorts: borrow not modelled.
- **gate.** `metrics.second_book_from_rows` + `gates.second_book(cells_scanned=26)`. the pipeline's daily series is
  realised-at-exit; for an overnight book I replaced the four series-based fields (own bootstrap, corr, pooled
  Sharpe, pooled dd) with the book's **close-to-close mark-to-market** P&L. both views are in `results.json`.

## cells (gated 2023→2025h1 unless noted; P&L $ on 10k; years = P&L/n/PF)

| cell | n | P&L | PF | PF 2× | bps | 2022 | 2023 | 2024 | 2025h1 | t/mo | corr r25 | max conc |
|---|---:|---:|---:|---:|---:|---|---|---|---|---:|---:|---:|
| **L gap>3 % h10** | 108 | +2,065 | **2.66** | 2.57 | 222 | +660/44/1.75 | +185/38/1.30 | +1,347/42/5.59 | +533/28/2.57 | 3.6 | −0.09 | 10 |
| L gap h10 stop5 | 108 | +1,225 | 1.76 | 1.70 | 137 | +602 | −67 | +691 | +601 | 3.6 | −0.08 | 10 |
| L c2c>3 % h10 | 133 | +1,455 | 1.72 | 1.66 | 128 | −574/57/0.69 | +376/57/1.40 | +568/47/1.73 | +510/29/2.61 | 4.5 | −0.05 | 10 (12 uncapped) |
| L c2c h10 cap5 | 105 | +1,209 | 1.74 | 1.69 | 133 | −419 | +305 | +393 | +511 | 3.5 | −0.05 | 5 (49 dropped) |
| L c2c h10 stop5 | 133 | +427 | 1.17 | 1.13 | 44 | −267 | −337 | +294 | +470 | 4.5 | −0.03 | 10 |
| L gap h3 / h5 | 108 | +590 / +670 | 1.56 / 1.57 | 1.48 / 1.50 | 64 / 72 | +43 / +370 | −82 / −184 | +352 / +478 | +320 / +376 | 3.6 | −0.01/−0.03 | 7 |
| L c2c h3 / h5 | 133 | +364 / +345 | 1.23 / 1.19 | 1.17 / 1.14 | 34 / 35 | −630 / −596 | −79 / −220 | +204 / +219 | +239 / +346 | 4.5 | −0.02 | 8 |
| L c2c h10, four names | 11 | +356 | 3.88 | 3.78 | 361 | −341/9 | −15/6 | +285/3 | +86/2 | 0.4 | 0.00 | 3 |
| S c2c<−3 % h3/h5/h10 | 127/127/123 | −655/−1,076/−819 | 0.66/0.59/0.73 | 0.63/0.57/0.71 | −49…−86 | −711…−1,055 | −625…−661 | −384…−723 | +309…+461 | 4.2 | +0.07…+0.12 | 10 |
| S gap<−3 % h3/h5/h10 | 103/103/102 | −522/−746/−541 | 0.67/0.62/0.77 | 0.64/0.60/0.75 | −50…−76 | −766…−1,140 | −470…−580 | −358…−515 | +300…+554 | 3.5 | +0.09 | 10 |
| S c2c h10 stop5 | 124 | −638 | 0.77 | 0.74 | −55 | −674 | −541 | −510 | +412 | 4.2 | +0.10 | 10 |

**controls** (all are ledger cells). random-session entries (same name, same year, same hold, 200 draws, per-trade
PF from 2023): c2c h3 real 1.23 vs random median 1.26 (46th pct) · h5 1.19 vs 1.32 (36th) · h10 1.72 vs 1.46
(77th, p90 1.89) · **gap h10 2.66 vs 1.54 (98th pct, p90 2.13; +222 vs +100 bps random)**. the same rule on
non-earnings sessions (> 10 sessions from any event, cap 10): c2c h3/h5/h10 PF 1.20/1.31/1.53 (665/566/406 trades),
**gap>3 % h10 PF 1.90 (137 trades)**. so: hold 3/5 is beta; c2c h10 is not distinguishable from beta (77th pct)
and the rule works about as well on any big up-day; gap h10 beats random, and beats the non-earnings gap rule
(2.66 vs 1.90) but a large part of it is generic gap continuation in a bull tape. the mirror short loses by
roughly the inverse of beta (PF ≈ 1 / random long PF) — the sign of the reaction carries little.
**LOYO** gap h10: PF 3.97 / 1.75 / 2.69 dropping 2023 / 2024 / 2025; top-3 names TSLA, NVDA, SBUX; ex-top-3 PF 1.87;
25 of 46 names positive. c2c h10: ex-top-3 (TSLA, NVDA, LLY) PF 1.08, 29/51 names positive — it is three names.
**gap risk.** worst overnight move against a long −12.3 % (−$120 on a $1k slot); worst book MTM day −$298 (gap
h10) / −$328 (c2c h10); MTM max drawdown from 2023 −$444 (gap h10). the stop hurts every long cell (it sells the
volatility the drift needs) and caps nothing overnight (8 of 71 stops in c2c h10 filled at a gapped open).
sizing: mean 2.8–3.4 open when active, p95 8, max 10–12; 10 slots never bind for gap h10 (0 dropped).

## ranked candidates (the five numbers)

1. **PEAD gap > +3 %, hold 10, long, 10 × $1k slots** — **+3.6 trades/month** (108 from 2023, so the 100 floor is met
   in-sample; live it takes ~28 months); evidence: Bernard–Thomas 1989 / Brandt et al. 2008 EAR, measured on US
   large caps; here PF 2.66 / 2× 2.57, 3/3 gated years +, 2022 +660, random-session 98th pct, but the non-earnings
   gap rule makes PF 1.90 so the event-specific part is modest; **build cost** ~7–10 d in-engine or ~2–3 d as a
   tagged-order script (below); **corr with row 25** −0.09 MTM (−0.02 realised), overlap 0 %; **gate/risk changes**
   see below. **gate (MTM, 26 cells): FAIL** — `own_pnl_lower_bound` −258 at the 0.25 % quantile (Šidák level 0.40 %;
   MTM P(≤0) = 0.66 %, a near miss; the realised-at-exit series would pass at P = 0.02 %), `pooled_max_dd` −444 vs
   floor −262. passes PF, PF 2×, years, worst year (+185), n, corr, pooled Sharpe (2.00 vs 1.11), overlap.
2. PEAD c2c > +3 %, hold 10 — **FAIL** (bootstrap −991, pooled dd −471); 2022 −574; ≈ random (77th pct); 3 names. dead
   as an edge, kept only as the reason the gap trigger is preferred.

**died:** every short (PF 0.59–0.77, 1 of 3 gated years +), hold 3 and 5 on either trigger (≈ random), the 5 % stop
(lowers PF on every long cell), the four-name book (11 trades in 3.5 years), cap 5 (drops 49 signals, same PF).

## what the gate / risk rules would have to change
- **series.** Sharpe, drawdown and the own-P&L bootstrap on the close-to-close MTM series (the realised-at-exit
  series flatters a 10-session hold: P(≤0) 0.02 % vs 0.66 % MTM).
- **pooled drawdown ≥ 1.10 × row 25's** is unpassable for any overnight book at 100 % gross: row 25's train dd is
  −$238 on 10k, one bad week of ten $1k longs is more. restate as a capital floor (e.g. pooled dd ≥ −5 % of the
  pooled capital) or require the book's own MTM dd ≤ k × its annual P&L.
- **100-trade floor** is met in backtest but a live verdict at 3.6/month needs ~28 months; state a live floor of
  ~40 trades (one earnings season ≈ 10 months at this rate) with a looser bar, as the 2026-09 study proposed.
- **risk.** per-position cap $1k (10 %), book gross ≤ 100 %, no stop (the overnight stop is the next open anyway),
  no entry if the name's next 2.02 falls inside the hold (not binding at 10 sessions), daily-loss breaker on MTM.

## engine-change list (rough size)
1. **position persistence across the 13:10 PT stop** — persist the book's open positions, re-adopt them at start
   instead of orphan-closing; exempt them from `force_exit_by` / `flatten_all`, the SIGTERM flatten and the
   watchdog's "open after force_exit_by" CRITICAL; reconcile by `client_order_id` tag. **2–3 d**, touches the
   safety net — the risky part.
2. **daily-signal book type** — no 1m indicators: an evening job lists R+1 entries; MOO-style market order at
   09:30 ET, exit MOC on session N (fits before the 16:10 ET stop). **~2 d** (or **~1 d** as a standalone script on the
   paper account with tagged orders the intraday reconcile ignores — the cheapest way to paper-trade it first).
3. **multi-session backtest driver** — the Rust replay is one session; either carry positions across sessions
   (**~2 d**) or adopt this daily-bar sim as the reference plus a fill-parity check (**~0.5 d**).
4. **gap-risk rule** — overnight stop = next open, per-name and book gross caps, earnings-inside-hold guard. **~1 d**.
5. **gate variant** — MTM series, restated pooled-dd and live-trade floor, `book_sessions` / breaker semantics for
   multi-day. **~0.5–1 d**. plus trade writer / export / cockpit for carried positions **~1–2 d**.
   total **~7–10 d** in-engine; **~2–3 d** for the script-run paper book (2 + 4 + a slice of 5).

## data need
earnings events going forward: **EDGAR 8-K item 2.02, free** (`research/swing/fetch_earnings_edgar.py` does the batch;
a nightly refresh is 58 submissions requests, seconds, SEC 10 req/s limit, declared User-Agent required). the rule
is reactive — it needs the filing by the next open, not a forward calendar. the submissions JSON's
`acceptanceDateTime` (same free source) gives the exact release time and would replace the volume heuristic for
R = f vs f+1. daily bars: Alpaca (already used). no subscription needed; a paid calendar (Wall Street Horizon,
Zacks) adds nothing for this rule.
