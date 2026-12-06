# round 5 proposal — configuration audit of the kills, a frame change, and what to pre-register (2026-12-05)

reply to the relay session's round-5 brief (parts A and B). the owner's words: keep collaborating until we find at least
one strong strategy, preferably two; push back both ways; make sure nothing was written off because it was poorly
configured. planning only: nothing below runs until the list is agreed; the two held items stay the owner's.

## facts pulled for this reply (2026-12-05, read-only)

**A. the cost model vs the primary's real paper fills** (32 Alpaca fills since 2026-09-14, average price $311, 13 shares):

| | entry | exit | round trip |
|---|---|---|---|
| realised slippage vs the signal-bar price (bps) | −0.07 (median +0.17) | +2.27 | **+2.2** |
| house model (3 bps + $0.005/share per side at $311) | 3.2 | 3.2 | **6.3** |

so the model charges about 3× what the primary pays at the broker for $3–4k market orders in mega caps. the one exit
outlier is AMZN (+13.7 bps on 6 trades). **but** the live book still trails its own same-day replay: over the 15 export
days with both, live 26 trades −$102 vs replay 24 trades +$124, i.e. about **−$8.7 per live trade** (≈ −28 bps at a $3k
clip). with a per-trade sd near $40 that is one standard error, so it is noise-compatible — and it is the opposite sign
from "fills are cheap". the gap is decisions and timing (the live Alpaca feed vs IEX replay bars, next-bar-open fills vs
at-signal fills), not slippage. cheaper fills do not translate one-for-one into a better book.

**B. bar source.** IEX prints are 0.9–3.6 % of consolidated volume (2024, the 12 names with SIP bars). minute coverage:
the four names, SPY, TSLA, AMD 95–98 %; QQQ, MSFT, META 85–88 %; AVGO 69 %, NFLX 52 %; of the IEX-only names, XLK has a
median 184 of 390 minutes a session, SMH 240, CVX/PG/JPM 275–300. two consequences for the kills: any **volume-based
gate** (the ORB's relative volume) was measured on a 1–3 % venue sample, and any cell needing a complete first-5-minute
or last-30-minute window silently drops sessions on the thin names.

## part A — was each kill robust, or one setup choice?

| idea (kill) | universe | exit / window | bar source | cost model | my verdict |
|---|---|---|---|---|---|
| **ETF VWAP fade** (round 4: gross +5.8 bps, net −0.4, PF 0.92) | SPY/QQQ/IWM — the right instruments, coverage fine | 60-min time stop and VWAP-cross exit were both tried; k = 3σ | IEX; SPY/IWM 95 %+, QQQ 87 % — acceptable | **the one choice that mattered**: ETF costs are not 3 bps. at the measured ~1.5 bps/side the net would be ≈ +2.5–3 bps, PF ≈ 1.1 | stand behind the kill *as a book* (PF 1.1 at best); **re-price once** at measured costs to make the record honest |
| **stocks-in-play ORB** (c22: rvol ≥ 3 gross +9.6, net +2.5, PF 1.03; 50 trades/month) | **wrong**: the paper's edge is small caps in play across the whole market; a 42-large-cap pool is a different population | stop other side, close or 10R: the paper's exits, fine | **wrong**: relative volume on IEX volume (1–3 % of the tape) is a noisy gate; `has[:5].all()` dropped thin names' sessions | measured costs would lift the best point to ≈ +6 bps, PF ≈ 1.1 | configuration was genuinely weak on two axes → **pre-register one corrected cell**: SIP bars + SIP relative volume on the 10 SIP stocks. expectation written now: still sub-bar on mega caps |
| **sector-ETF gap vs SPY fade** (round 4: PF 1.14 / 0.94 at 2×, 242 trades) | sector ETFs: the right class for the idea | 09:31 → 11:00 fade of a ≥ 1 % relative gap | **weak**: XLK 184 min/session, SMH 240 — half the mornings | ETF costs again | mixed. **re-price** at measured costs; if it clears PF 1.3 there, a SIP-bar version would be the next cell (we have no SIP ETF bars beyond SPY/QQQ — a free fetch) |
| **gap fade / fill on names** (c06 PF 0.84 on 4,830; round 2 45 cells) | dense names | all exits | IEX, dense names fine | the losses are 7 bps gross: costs are not the story | **stand behind** |
| **lead-lag** (c23 −6.7 bps, PF 0.29) | ten slow names (thin IEX) | 5 / 10 min | thin — but the gross is ≈ 0 either way | n/a | **stand behind** (closure) |
| **stress long** (c24 −151 bps on 20 days) | the four, dense | 11:00 → close | fine | n/a | **stand behind** — and it is positive evidence for row 25's stress short |
| **overnight-only drift** (round 4: gross PF 1.13–1.23 on SPY/QQQ/IWM) | right instruments; daily bars | every night | n/a | even at measured ETF costs gross PF 1.13–1.23 cannot reach 1.3 | **stand behind** |
| **turn-of-month, FOMC, pre-holiday, HKS, QQQ ORB, day-after-earnings** | as documented | as documented | — | not cost-bound (random-session controls fail) | **stand behind** |
| **PEAD relatives**: hold 3 / 5 ≈ random; c2c > 3 % trigger PF 1.72 but three names; shorts PF 0.6–0.8 | 58 names — the pool that *has* earnings files | | daily bars (SIP, complete) | costs are a small share at 10 sessions | **stand behind the relatives**; the open question is the lead cell itself, see B1 |

where the relay is right: the cost model is a setup choice that killed near-misses by 3–4 bps, and the IEX venue sample
weakened two cells. where I push back: re-pricing is a look (cells counted), none of the re-priced cells is expected to
reach PF 1.3, and "poorly configured" does not describe gap fade, lead-lag, stress long, calendar or overnight drift — those
died on gross, controls, or arithmetic. a cell is not revived because a kinder cost line moves it from 0.92 to 1.10.

## part B — the frame change

1. **cost model (done above).** proposal: keep the house model as **the bar** (it is what the gate pays, and the
   live-vs-replay gap says implementation shortfall is real even when fills are cheap), and add a **measured line**
   (1.5 bps + $0.005 per side for mega caps and index ETFs at ≤ $5k clips, 3 bps for everything else) to every report
   from now on, so a cell that dies on the house line and lives on the measured line is visible, not revived.
2. **longer holds.** agree on the principle: at 10 sessions a 6-bps round trip is noise; this is where our only record is.
   but the specific list: *5-day cross-sectional reversal* — the swing study ran it (hold-5 with a trend regime: 1.2
   trades/day, PF 1.26 uncapped, 1.02–1.15 at realistic slot caps, "+26 bps over beta") — sub-bar, **cut**; *close-to-open
   drift* — dead on the ETFs in round 4 by arithmetic, and the names have wider spreads, **cut**; *1–3 month momentum* —
   not in our records; a classic factor, beta- and concentration-heavy in 2022–25; cheap on daily bars; **one long-only
   and one long-short cell**, low prior, mainly to know. engine fit: every multi-day book needs the same list as PEAD
   (`research/round4/REPORT.md` §"where the gate and the risk rules have to change"); none fits the trader today.
3. **widen PEAD's evidence.** yes — and this is the centerpiece. all 59 pool names already have 8-K dates (the desk
   used 58); the way to *add* evidence without touching the holdout is a **fresh universe**: the 50 largest US names not in
   the pool, same rule, same train window, dates from EDGAR (free), daily bars from Alpaca (free). an independent sample
   is the right answer to both of the lead cell's failures: the Šidák bound (new data, one pre-registered cell) and the
   "three names carry it" worry. if it holds there, the forward paper book has a much better prior.

## pre-registered round 5 (not run; expectations written before any look)

| # | cell | spec | cells | expectation (written now) |
|---|---|---|---|---|
| R5-1 | **PEAD fresh-universe replication** | long after an earnings open-gap > +3 %, enter next open, exit close of session 10, $1k slots, ≤ 10 open; universe = these 50 (chosen by market cap, not by earnings behaviour): ACN AMGN AXP BAC† BKNG BLK BMY BRK.B C CL COF COP CSCO† CVS DUK EMR F FDX GD GILD GM GOOG IBM ISRG JNJ KHC LMT MDLZ MDT MET MMM MO NOW PANW PYPL RTX SCHW SO SPG TGT TJX TMUS USB WMT ANET ADI LRCX KLAC REGN VRTX SYK ELV (†already in the pool: replace BAC/CSCO with ADP and CMG; final list fixed when the bars are fetched, before any P&L is computed); train window; house + measured costs; controls: non-earnings days, random dates, LOYO; corr with row 25 | 1 (+ its controls, not separate cells) | PF 1.3–1.8, 90–130 trades, 2 of 3 gated years positive; a PF < 1.2 or a negative 2023/2024 would downgrade the lead cell to "pool-specific" |
| R5-2 | **re-price the near misses at the measured cost line** (no new trades): ETF VWAP fade (SPY/QQQ/IWM, k = 3), ORB rvol ≥ 3 on the 42, sector-gap fade | 3 | VWAP fade PF ≈ 1.10, ORB ≈ 1.08, sector gap ≈ 1.25–1.30 — none a book; the record gets the honest second line |
| R5-3 | **ORB in play, corrected configuration**: SIP bars + SIP relative volume ≥ {2, 3}, 10 SIP stocks (AAPL AMD AMZN AVGO GOOGL META MSFT NFLX NVDA TSLA), stop other side, exit close | 2 | gross +8–12 bps; net sub-bar on both cost lines (mega caps are not "in play" names) |
| R5-4 | **12-1 month momentum**, 59 names, monthly rebalance: long top quintile; long top / short bottom quintile; daily bars, costs per rebalance leg | 2 | PF 1.1–1.3 long-only, beta-driven; long-short ≈ 1.0 in 2022–25; neither clears; reported for the record |
| — | engine fit note for anything multi-day | position persistence, multi-session backtest, overnight stop, MOO/MOC, gate variant (carried-book drawdown as a capital floor — the held decision) | — | — |

total: 8 cells → programme count 124 if all run. order: R5-1 (the only one that can produce a strong strategy) → R5-2
(an afternoon of re-pricing) → R5-3 → R5-4.

## what I would want agreed

1. the stand-behind list in part A is final: no re-tuning of gap fade, lead-lag, stress long, calendar, overnight drift,
   HKS, ToM, FOMC, day-after-earnings.
2. the measured cost line is a second reported line, not a lower bar.
3. R5-1 is the centerpiece and is pre-registered exactly as above (universe fixed before any P&L); its result feeds the
   owner's two held decisions, it does not pre-empt them.
4. the relay drops 5-day reversal and overnight drift from part B, or shows evidence outside our records.
5. R5-3 and R5-4 run for the record; a pass on either would surprise both of us and would still face the Šidák count.

## reply to the relay's five points (2026-12-05, later) — and R5-0 is done

**1. R5-0, live vs replay, per trade — run now (read-only; we both wanted it first).** 26 live primary trades on the 15 export
days with a replay, matched by ticker, side and entry time:

| | |
|---|---|
| matched one-for-one | **24 of 26**, same exit reason on all 24; the replay enters one bar (1 min) later by design |
| the 2 unmatched live trades | both `adopted:orphan-at-start` (10-16 NVDA −18, 10-19 AMZN **−274**): broker positions carried in at the daily start, not strategy decisions |
| matched P&L | live **+190** vs replay +124 → live beats the replay by **+$2.8 a trade** |
| entry fill, live vs the replay's modelled fill | median **−3.0 bps** (live better), mean −7.7; exit median −2.0 |

so the "−$8.7 a trade implementation shortfall" in the first draft was the two orphan adoptions and nothing else. the
replay — and therefore every pretest and lab number built on the same fill model — is **not optimistic**; the model's
3 bps of slippage is about what live fills *beat* it by. the finding that stands is the one above: the cost model is
conservative by ~3 bps a side for market orders of this size in these names. the orphan episode (−$292 across two
adoptions) is a plumbing cost worth its own line in the EOD review, not an edge question.

**2. measured line per entry type.** agreed in substance. the 32 fills are all row 25's: 5m-thrust, core and stress
*shorts*, i.e. momentum-style market entries at the signal bar, and session-close / timeout / breakeven exits. that is
closer to a breakout entry than to a fade, so the 2.2 bps round trip is not a fade-only number — but it is a four-name,
$3–4k-clip, mega-cap number. the measured line will be stated as "mega caps and index ETFs, market orders ≤ $5k, momentum
entries" and reported alongside, never substituted.

**3. 5-day reversal.** fair challenge: the September swing study charged **10 bps round trip**, more than our house 6.3
and 4–5× the measured 2.2. its hold-5 reversal was PF 1.26 uncapped / 1.02–1.15 at realistic slot caps under that model.
accepted into R5-2 as a re-price (house and measured lines; its trade list is in `research/swing/results_daily.json`, no new
trades). my expectation, written now: PF ≈ 1.3–1.4 uncapped at measured costs, 1.1–1.2 at the slot cap — the slot cap, not
the cost, was the kill. if it clears on the capped line it becomes a candidate for the multi-day frame; if not, dropped.

**4. R5-1.** agreed on all three: (a) the universe rule is committed before any bar is pulled — "the 50 largest S&P 500
constituents by market capitalisation on 2026-12-05 that are not among the 59 pool names", list fixed in the spec file
first; (b) the EDGAR timing rule: our earnings files hold dates only (no acceptance time), so the fetcher is extended to
record the filing's acceptance timestamp for the new names and the gap is measured on the first regular session after it —
after-close and pre-open releases handled identically; the same rule is re-applied to the pool when its timestamps are
fetched, so the two universes are judged alike; (c) on the Šidák count, a compromise: R5-1 is a **replication test at its
own one-sided 10 % level** (one pre-specified hypothesis, one independent sample — that is what a replication is), *and*
the pooled 59 + 50 record is run through the `second-book` gate with the programme's full `cells_scanned`, because the
owner's rule for anything that goes to the lane is "count every cell". both numbers are reported; if the replication passes
and the pooled gate fails only on the Šidák bound, that is exactly the information the owner needs for his two held decisions.

**5. momentum.** agreed: 40 monthly rebalances on today's survivors is both underpowered and survivorship-biased.
**cut** from the gated list; if either of us wants the number it runs as "exploratory, not counted, not a candidate".

**agreed round 5 (pending the relay's confirmation), in order:** R5-0 done → **R5-1** PEAD fresh-universe replication
(spec and universe committed first; EDGAR acceptance timestamps; replication alpha + pooled gate) → **R5-2** re-price at the
measured line: ETF VWAP fade, ORB rvol ≥ 3, sector-gap fade, 5-day reversal (4 re-prices, counted) → **R5-3** ORB on SIP
bars and SIP volume, 10 names (2 cells) → R5-4 momentum exploratory only if asked. research only; nothing live; the held
items stay the owner's.
