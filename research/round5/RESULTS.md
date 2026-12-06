# round 5 — results, expectations next to actuals (2026-12-06)

agreed list: `PROPOSAL.md` (owner confirmed 2026-12-06). research only; nothing live; the held items untouched. cells added
this round: R5-2 four re-prices + R5-3 three grid points = 7 → programme count **123** (R5-1 is a replication at its own
alpha and does not join the count; its pooled gate run uses 123).

## R5-0 — live vs replay reconciliation (done 2026-12-05; `PROPOSAL.md` §R5-0)

| | expectation | actual |
|---|---|---|
| matched trades | most | **24 of 26**, same exit reason on all 24; replay enters one bar later by design |
| the gap | unknown sign | live **+190** vs replay +124 on the matched set (+$2.8 a trade); the earlier −$8.7/trade was **two orphan adoptions** (−$292), logged as a plumbing item in `docs/dev/books_trader_notes.md` |
| fills | ≈ model | live entry fills beat the replay's modelled fills by a median 3.0 bps; round trip 2.2 bps vs 6.3 modelled |

reading: the fill model is conservative by ~3 bps a side for $3–4k market orders in mega caps; nothing built on it is optimistic.

## R5-1 — PEAD fresh-50 replication: **spec committed, bars fetched, blocked on the EDGAR contact string**

- `r5_1/SPEC.md` (universe rule, 50 names, tests and expectations) committed at c05293f *before* any bar was pulled.
- daily bars for all 50 names fetched through **2025-06-30 only** (`r5_1/daily/`, untracked cache); GEV has bars from its
  2024-04 listing, the other 49 from 2021-06.
- the 8-K item 2.02 acceptance timestamps need `fetch_8k.py`, which refuses to run without `SEC_USER_AGENT` in the env
  file (the SEC requires a requester name + contact address in the User-Agent; the script never embeds one — the privacy
  guard in this session will not let an agent write the owner's address into a command or file). **owner's step:** one
  line in `~/.config/galactic_trading_firm/env`: `SEC_USER_AGENT="galactic_trading_firm <contact address>"`. then:
  `python3 research/round5/r5_1/fetch_8k.py <the 50> AAPL … <the 58 pool names>` and the replication runs (~1 h incl. the
  pool re-timed on acceptance timestamps). expectations stay as written in the spec.

## R5-2 — re-pricing the near misses (no new trades; same decisions, three cost lines)

house = 3 bps + $0.005 per side (the bar); measured = 1.5 bps + $0.005 (what row 25 pays); gross = no costs. train window,
numbers from 2022; "from 2023" in brackets.

| cell | expectation (PROPOSAL) | house | measured | gross | verdict |
|---|---|---|---|---|---|
| ETF VWAP fade k=3, gated, SPY+QQQ+IWM (219) | PF ≈ 1.10 at measured | PF 0.79, −2.7 bps | **PF 1.03, +0.3 bps** (from 2023 +28) | PF 1.39, +3.7 bps | dead on every line — the gross edge is 3.7 bps |
| sector-gap fade ≥ 1 % → 11:00, XLK/XLF/XLE/SMH (420) | PF ≈ 1.25–1.30 | PF 1.10, +4.4 | **PF 1.18, +7.4** (2025h1 −15) | PF 1.31, +12.1 | dead; even gross does not clear 1.3 after 2023 (2024 +73, 2025h1 +8) |
| ORB rvol ≥ 3 on the 42, IEX bars (2,084) | PF ≈ 1.08 | PF 1.03, +2.5 (from 2023 −101) | **PF 1.07, +5.5** | PF 1.13, +9.6 | dead on IEX — superseded by R5-3 |
| 5-day reversal, uptrend regime, 58 names, uncapped (930) | PF 1.3–1.4 uncapped at measured | PF 1.17, +23 bps | **PF 1.19, +26 bps** | PF 1.22, +30 bps | dead: the study's 10-bps model was not the kill (1.14 → 1.19); 2022 −5,177 on every line; the relay agreed to drop it on a fail |

the expectations were right in direction and too generous for the reversal. none of the four moves from "near miss" to
"book"; the measured line is now in the record for each.

## R5-3 — stocks-in-play ORB, corrected configuration (SIP bars, SIP relative volume; cell `c25_orb_in_play_sip`)

expectation written before the run: "gross +8–12 bps, net sub-bar on both cost lines". **the expectation was wrong.**

| point | n (from 2023) | trades/mo | net bps | gross | 2× costs | PF (from 2023) | years 22 / 23 / 24 / 25h1 | random control p |
|---|---|---|---|---|---|---|---|---|
| SIP, rvol ≥ 2 (primary) | 699 (541) | 16.6 | +16.0 | +23.0 | +8.9 | 1.23 (1.16) | +1,962 / +634 / +1,884 / **−551** | 0.007 |
| **SIP, rvol ≥ 3** (neighbour) | 329 (255) | 7.8 | **+22.5** | +29.6 | +15.4 | **1.34 (1.42)** | +352 / +1,222 / +876 / +155 | **0.012** |
| IEX, same names, rvol ≥ 2 | 1,014 | 24 | +3.9 | +11.0 | — | 1.05 | — | — |
| IEX, same names, rvol ≥ 3 | 426 | 10 | +9.1 | +16.2 | — | 1.11 | — | — |

the venue sample was the configuration error: the same rule on the same ten names goes from +9 to +22.5 bps when relative
volume is measured on consolidated prints. cell verdict by the pre-registration: **dead on the primary point** (rvol ≥ 2 fails
PF 1.3 and 2025h1 is negative) and a **fragile pass on the pre-registered neighbour** (rvol ≥ 3 clears PF, bps, 2× costs,
years, the 100-trade floor and the random-session control; LOYO +2,318 with 3 of the 4 traded years positive, one short of
the harness's 4-year LOYO bar). we do not promote the neighbour to "pass"; we report it exactly like this.

what the rvol ≥ 3 point looks like as a book (10k, $3.6k per position as the pretest sizes, first-come slots):

| slots | n | trades/mo | P&L | PF | max dd | worst day | 22 / 23 / 24 / 25h1 |
|---|---|---|---|---|---|---|---|
| uncapped (≤ 10) | 329 | 7.8 | +2,604 | 1.34 | −980 | −253 | +352 / +1,222 / +876 / +155 |
| **3** | 263 | 6.3 | +2,323 | 1.36 | −966 | −232 | +72 / +1,424 / +904 / **−77** |
| 2 | 238 | 5.7 | +1,727 | 1.28 | −944 | −232 | −30 / +1,384 / +726 / −352 |

second-book gate on the rvol ≥ 3 point against row 25's train record (programme count 123): own PF from 2023 1.42 ✓, 2× costs
1.29 ✓, 3 of 3 gated years ✓, 255 trades ✓, **daily corr with row 25 +0.03 ✓**, pooled Sharpe 1.62 vs 1.11 ✓, overlap with
row 25 trades (same name, same side, ±5 min) **8 of 329 = 2.4 % ✓**; **fails** the Šidák-adjusted own-P&L bound (−1,253 at the
0.09 % quantile for 123 cells) and the pooled drawdown (−541 vs the −262 floor; the book is sized at 36 % per position with
3 concurrent, so it carries three times row 25's gross). by name: AMZN +701, AMD +644, NVDA +577, AVGO +497 carry it; META −408;
long breakouts +2,355 / 171, short breakouts +249 / 158.

**the catch that matters more than the gate:** the live trader runs on Alpaca's **IEX websocket** (the free plan). a live
book would compute relative volume on IEX prints — the exact configuration that gave +9 bps and PF 1.11. the SIP edge is
only tradable with real-time consolidated data (Alpaca's paid market-data plan, ~$99/month at last check — to be confirmed
if the owner wants it costed properly) **or** with a proxy for "in play" that does not use volume (e.g. the overnight gap or
the first-5-minute range relative to the 20-session median — both testable on IEX bars, both new cells). the engine already
has an `opening_range` indicator and an `rvol` indicator, so an engine/lab study of the rule needs no new indicator type;
what it needs is the data question answered first.

## what the round found

1. the cost model and the venue sample were real configuration choices, and correcting them revived exactly one idea: the
   in-play opening-range breakout on mega caps, at PF 1.34–1.42 on 255–329 trades with corr 0.03 to row 25 — a fragile pass
   on a pre-registered neighbour, failing the Šidák bound and the pooled-drawdown rule, and **not tradable on the free feed**.
2. every other near miss stayed dead at the measured line. the stand-behind list stands.
3. PEAD's replication is one env-file line away from running.

## proposed next (owner's and the relay's call; nothing started)

- **R5-1**: add `SEC_USER_AGENT` to the env file; the replication runs the same day.
- **ORB in play**: (a) two pre-registered IEX-tradable gate variants (gap-based and range-based "in play", rvol-free), one
  cell each, so we know whether the edge needs SIP volume or just an "in play" filter; (b) if it needs SIP volume, cost the
  real-time plan against the book's plausible P&L (≈ +$700/yr on a 10k book at 3 slots — the plan would eat it; at 50k the
  arithmetic changes); (c) an engine/lab study only after (a)/(b), with the holdout kept for one pre-declared reveal.
- nothing here changes the two held decisions or the paper-lane design.

## addendum (2026-12-06, later) — volume-free "in play" gates (c26, c27) and the venue check (c28); the c25 LOYO question

owner's go relayed; both cells pre-registered (primary threshold 2× the trailing-20 median, neighbour 3×, pool of 42 as the
home instrument, the 9 IEX mega caps as the paired comparison to c25) with expectations written before the run. programme
count after this addendum: **133** (c26 4, c27 4, c28 2).

| cell / instrument | expectation (written first) | mult 2 (primary) | mult 3 | verdict |
|---|---|---|---|---|
| c26 gap-gated ORB, pool of 42, IEX | net +5–10 bps, PF 1.05–1.20 | −0.2 bps, PF 1.00, 2023 −5,645 | +3.4, PF 1.04 | **dead** (control p 0.10) |
| c26 gap-gated, 9 mega caps, IEX | | +6.1, PF 1.09, 2 of 4 years | +5.4, PF 1.07 | dead |
| c27 **range**-gated ORB, pool of 42, IEX (home) | net +8–12 bps, PF 1.10–1.25 | +8.4 bps, PF 1.11, 2023 −1,194 | +10.2, PF 1.11 | home fails PF 1.3 (control p 0.0016: the gate works, the pool dilutes it) |
| c27 range-gated, **9 mega caps, IEX** | | **+35.1 bps, PF 1.47, 402 trades (9.6/mo), 4 of 4 years, from 2023 +3,070, 2× costs +28.1** | +80.8, PF 2.14 on 83 | **pass-pretest** (home fails); LOYO +5,014 with all 4 traded years positive; ex-top-3 +3,930; random control on the 9 names p 0.0002 |
| c28 range-gated, **10 mega caps, SIP** (venue check) | PF within ±0.15 of c27's IEX result | **+39.4 bps, PF 1.50, 316, 4 of 4 years, from 2023 +3,228, 2× +32.4** | +87.8, PF 2.21 on 40 | **pass-pretest**; p_random 0.000; the two venues agree |

the expectations were wrong in the right direction: the first-5-minute range relative to the trailing 20 sessions is a
stronger "in play" filter than relative volume, it needs no volume, and **it works on the IEX bars the live trader actually
receives**. the SIP plan does not need costing.

**why we believe it is not an artefact:** the same names win and lose on both venues (AMD, AMZN, AAPL, NVDA, AVGO, MSFT and
NFLX positive on both; META negative on both; TSLA flat / negative), both sides of the breakout pay (IEX: long +3,862 / 221,
short +1,153 / 181; SIP: long +3,685 / 171, short +740 / 145), every year is positive on both venues including 2025h1, and
the ungated ORB on the same names is +0.7 bps — the gate carries the whole edge (p 0.0002). the pre-registration caveat
stays on the record: the pass is on the paired-comparison instrument, not the home pool; the pool's thin names (IEX minute
coverage 50–75 %) dilute a mega-cap edge to PF 1.11.

**as a book** (IEX, 9 names, 36 % per position as the pretest sizes, first-come): uncapped +5,014 / 402 / PF 1.47 / dd −974;
**3 slots +3,563 / 379 / PF 1.36 / dd −833 / 2025h1 −184**; 2 slots +2,595 / 357 / PF 1.28. second-book gate vs row 25
(programme count 133): own PF from 2023 1.38 ✓, 2× costs 1.27 ✓, 3 of 3 years ✓, 319 trades ✓, **daily corr +0.05 ✓**,
pooled Sharpe 1.34 vs 1.11 ✓, overlap with row 25's entries 2.2 % ✓; **fails** the Šidák-adjusted own-P&L bound (−2,431 at the
0.08 % quantile; the un-adjusted P(≤ 0) is 0.042) and the pooled drawdown (−610 vs −262; it carries three mega-cap positions
at 36 % next to row 25). the dd rule is the one the owner is already deciding on for carried books; here it bites an intraday
book that is simply bigger than row 25 per position — sizing, not edge.

**the relay's c25 question (does the SIP rvol pass survive the missing LOYO year?):** no. leave-one-year-out picks the rvol
threshold on the other three years and that picker chooses rvol ≥ 2 for 2023, 2024 and 2025h1 (it earns more in 2022/2024);
the held-out 2025h1 under that pick is −551 (rvol ≥ 3 would have been +155). so c25's rvol ≥ 3 pass is selection-sensitive —
a fragile pass, as written — while c27/c28's range gate is not (LOYO 4 of 4 on both venues at the pre-registered primary
threshold). c25 is superseded by c27/c28: the range gate is the better "in play" measure and it is feed-agnostic.

**proposed next (owner's and the relay's call; nothing started):**
1. **engine study in the lab**, pre-registered: the rule needs one small indicator (the first-5-minute range relative to the
   trailing-20 median — `session_signals.rs` has `opening_range` with `range_minutes` but no relative-range output) plus an
   entry window using it with the existing `opening_range` breakout score, stop at the range's far side, exit at the close; 9
   names (the four row-25 names + AMD, AVGO, META, NFLX, TSLA; GOOGL if its IEX cache is fetched); lookback 20 sessions, so
   `warmup_days` ≈ 30 (per-book warm-up exists). train window first; **one** pre-declared holdout look, counted. the pretest's
   36 %-per-position sizing becomes the book's declared capital and slots before the lab run, so the drawdown question is
   answered on the book as it would trade.
2. the gate questions the owner already holds (carried-book drawdown rule; two lanes) now also decide this book: at 3 slots it
   fails only the Šidák bound and the pooled-dd rule — the same two checks PEAD fails.
3. c26 (gap) is dead; c25 is superseded; no SIP subscription is needed.

## engine study (`R5_ENGINE_STUDY.md`, 2026-12-06): ORB in play on the nine mega caps, through the real engine

train +2,589 / 413 / PF 1.24 (1.28 from 2023), every year positive; **holdout +914 / 154 / PF 1.28** (one look, as approved),
2025h2 +885, 2026h1 −267, 2026h2 +296; corr with row 25 +0.07, overlap 3 %. gate: fails PF 1.3 by 0.02, the Šidák bound,
and both pooled checks at the pre-registered 36 % × 3-slot size (its daily swings are 2.3× row 25's; at a third of the size it
raises the pooled Sharpe to 1.38). verdict: real, thin, IEX-tradable, uncorrelated — a paper-lane candidate at reduced size,
not a strong strategy by the bar. no tuning after the look.
