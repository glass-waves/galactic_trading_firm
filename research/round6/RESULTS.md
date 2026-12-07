# round 6 — results, expectations next to actuals (2026-12-06 night; R6-1 pending)

owner: "Run it, sizing rule too" (relayed). research only; nothing live; no book enabled; the carried-book drawdown rule and the
paper lane stay his. programme count after this round's cells: **135** (c29 adds 1; R6-1 is a replication at its own alpha).

## R6-0 — PEAD fresh-50 replication: **skipped**, `SEC_USER_AGENT` is not in the env file (checked 2026-12-06 19:50 PT). the spec,
universe and bars are ready (`research/round5/r5_1/`); it runs the day the line exists.

## standing sizing rule — implemented (gate change, owner-approved)
`metrics.second_book_from_rows` now reports `vol_matched_fraction = 0.36 × (live daily sd ÷ candidate daily sd)`, capped at 0.36,
from the window's own series, and `gates.second_book` runs the pooled Sharpe / drawdown checks on the candidate scaled to that
size (the 36 % line stays in the check text). trades, PF, bps, years, correlation and overlap are untouched by construction (test
`VolMatchedSizing`). 233 pipeline tests green.

## R6-4 — the R5 ORB book re-scored at the matched size (existing runs; no new look)

| window | matched fraction | pooled Sharpe (matched) vs live | pooled dd (matched) vs floor | other fails |
|---|---|---|---|---|
| train | **0.157** (candidate sd 63.3 vs row 25's 27.7) | 1.67 vs 1.68 — **misses by 0.02** (at 36 %: 1.33) | −302 vs −262 — fails (at 36 %: −648) | PF 1.24 < 1.3; Šidák bound |
| holdout (spent) | 0.171 (46.0 vs 21.9) | **1.97 vs 1.94 — passes** (at 36 %: 1.64) | −393 vs −146 — fails (at 36 %: −690) | PF 1.276 < 1.3; Šidák bound |

reading: at the matched size the book is Sharpe-neutral to slightly positive for the portfolio, as the informational
number predicted, and the drawdown rule still bites because row 25's own drawdown is tiny (−133 to −238 on 10k). the
book's status does not change: real, thin, not strong by the bar.

## R6-2 — the close-based stop, quantified from the two existing runs (0 cells)

| | engine (train, 413 trades) | pretest cap-3 (379) |
|---|---|---|
| stopped trades | 114, −8,648 (mean −75.9) | 87, −6,624 (mean −76.1) |
| held to the close | 299, +11,237 | 292, +11,238 approx. (uncapped 315, +11,638) |
| slip past the range level on stopped trades | median **−13.1 bps**, mean −17.3 (105 matched in consistent price units) | 0 by construction (fills at the level) |
| counterfactual: engine stops filled at the level | **+620 on the stopped trades → PF 1.24 → 1.32, +2,589 → +3,209** | — |

so the close-based stop explains **most of the gap** to the pretest's PF 1.36: about three quarters of it is the 13-bps slip
past the level on 105 stops, the rest is the engine's slightly larger trade count. a resting **stop order at the broker**
would recover roughly +600 over 3.5 years on this book (≈ 25 % of its P&L), minus the few bps a real stop fill slips — a
live-path feature (`AlpacaBroker` has no stop orders; limit at the signal only) of 2–3 days plus a stop-fill model in the
backtest and a reconcile case. pushback stands: not a research cell; a cost item that becomes worth paying only if the book
enters the paper lane. the pretest's intrabar fill at the exact level is itself optimistic.

## R6-3 — range-gated ORB on SPY / QQQ / IWM (pretest c29): **dead**, as expected

| instrument | n | trades/mo | net bps | PF | years |
|---|---|---|---|---|---|
| SPY | 41 | 1.0 | −3.4 | 0.89 | 1 of 4 |
| QQQ | 37 | 0.9 | +29.6 | 1.66 | 3 of 4 (ex-top-3 −275) |
| IWM | 42 | 1.0 | +11.2 | 1.24 | 3 of 4 |

an ETF's opening range is rarely twice its own median (one signal a month), and the QQQ number is three trades.

## R6-1 — ORB on 15 fresh liquid names: in flight (bars fetched for 2022-01 → 2025-06-30 only; lab on train). result appended below when done.

## R6-1 — ORB in play on 15 fresh liquid names (lab, train, 2026-12-06 20:05–20:57 PT): **the edge did not replicate**

| | expectation (PROPOSAL, written first) | actual |
|---|---|---|
| trades | 4–7 a month (calm names clear 2× less often) | **977 (23.3 a month)** — far more, not fewer: on thin IEX coverage (BKNG ≈ 50 minutes a session, NOW ≈ 160, BRK.B ≈ 190) the "first five bars" span more clock time and the relative range is noisy, so the gate fires often and the stop sits close |
| P&L / PF | PF 1.10–1.30 | **−1,677 / PF 0.93**, 2× costs 0.83, sign-flip p 0.80, PF ci90 [0.80, 1.08] |
| years | 2 of 3 gated years positive | 2022 −797 · 2023 +180 · 2024 **−1,157** · 2025h1 +96 — a losing 2024 is the pre-registered "not an in-play effect" signal |
| names | — | **CRWD +2,320 (PF 2.41), ACN +737, WMT +355** positive; the other twelve lose, worst BKNG −1,271 (PF 0.33), IBM −956, TMUS −945, BMY −694 |
| sides | — | long +243 / 500 (PF 1.02); short **−1,920 / 477** (0.84) |
| exits | — | 258 stops −15,609; 719 to the close +13,932 — the stop-to-close ratio is 2.3× the mega caps' |
| corr with row 25 / overlap | ≈ 0 | +0.08 / 0 % — uncorrelated, and irrelevant |
| gate (135 cells; matched size 0.150) | expected to fail Šidák + dd | fails everything but trades, correlation and overlap; pooled Sharpe 0.84 vs 1.68 |

**reading, by the pre-registration:** PF < 1.05 and a losing 2024 → the opening-range-in-play edge is a **high-beta tech /
mega-cap effect, not a general "stock in play" effect**, and the 9-name book keeps its "thin" label. the three names that worked
are the three high-volatility ones (CRWD, ACN; WMT is the exception). the mechanism is visible in the exits: on a calm name a
"2× its own median" range is still small in dollars, the stop at the far side is a few basis points away, and 26 % of trades
are stopped at a cost that the winners cannot cover. two caveats, neither of which rescues the cell: (a) IEX minute coverage on
these names is thin enough to distort the first-five-minute range — a SIP-bar version (free historical bars, the c28 pattern) would
separate "data too thin" from "no edge", and is the one follow-up worth pre-registering; (b) an absolute-range floor would be a
new rule, i.e. tuning, and is only noted here for a future pre-registration, not run.

## where round 6 leaves the ORB book
real on the nine mega caps (train 1.24, holdout 1.28, uncorrelated), **not transferable** to fresh liquid names as specified,
Sharpe-neutral to the portfolio at the volatility-matched size (0.157), drawdown rule still failing, and about a quarter of its
P&L recoverable with a broker stop order if it ever enters the paper lane. the programme's candidates are unchanged: PEAD
(waiting on `SEC_USER_AGENT`) and this book — both for the owner's two held decisions, neither "strong" by the bar.
programme cell count **135**.

## R6-5 — pre-registration (2026-12-06, before any SIP bar is fetched): the fresh-15 ORB rerun on SIP historical bars

owner: "separate thin IEX data from no edge." same 15 names (BRK.B JNJ WMT C PANW BKNG NOW LRCX ACN TMUS CRWD AMGN BMY COP IBM),
same rule, threshold 2×, same sizing (36 %, 3 slots), warm-up 32, 1m window 8,200, train window only; consolidated (SIP) 1-minute
bars fetched for 2022-01-01 → 2025-06-30 into `data/bars_sip_r6` (free historical plan; SPY SIP copied for the session list and
the cross index). the pretest equivalent is c28 (SIP twin of c27 on the mega caps), which agreed with IEX there.

**expectation, written now:** SIP removes the coverage artefact, so the signal count should fall from 23 a month toward the
mega caps' 8–10 (the "first five minutes" become five real minutes and the relative range stops being inflated by gaps). if the
IEX result was *data*, PF should rise to 1.10–1.25 with the calm names near flat; if it was *no edge on calm names*, PF stays
≤ 1.05 with IBM / TMUS / BKNG / BMY still losing and CRWD / ACN carrying what profit there is. my call: **PF 1.00–1.15, 8–12 trades
a month, 2 of 4 years positive** — the second case, i.e. the in-play effect is confined to high-beta names. a PF ≥ 1.3 here would
reverse round 6's conclusion and would itself warrant a look for a mistake. judged as before: replication at its own alpha plus the
pooled gate at the programme count (135; this cell is the same hypothesis on the same names with cleaner data, so it does not add
to the count — stated here so it is not argued later).

## R6-5 — result (lab, train, SIP bars, 2026-12-06 21:38–23:19 PT): cleaner data, still no edge on calm names

| | expectation (above) | actual (SIP) | for reference: IEX (R6-1) |
|---|---|---|---|
| trades / month | 8–12 | **15.4** (645 trades) | 23.3 (977) |
| P&L / PF (house) | 1.00–1.15 | **+361 / PF 1.02**, 2× costs 0.92, sign-flip p 0.43, PF ci90 [0.86, 1.24] | −1,677 / 0.93 |
| years | 2 of 4 positive | 2022 +878 (1.23) · 2023 +384 (1.10) · **2024 −609 (0.87)** · 2025h1 −292 (0.91) — 2 of 4; ex-best-year PF 0.95 | 2 of 4 |
| names | CRWD / ACN carry; IBM / TMUS / BKNG / BMY still lose | **CRWD +1,471, PANW +840, COP +504, ACN +303, LRCX +185, BRK.B +151** positive; **IBM −739, TMUS −788, BKNG −351, BMY −343, AMGN −325, C −319** | 3 of 15 positive |
| sides | — | long +574 / 333 (1.08); short −213 / 312 (0.97) | long 1.02, short 0.84 |
| exits | — | 130 stops −9,380; 515 to the close +9,740 (20 % stopped vs 26 % on IEX) | 258 stops |
| gate (135 cells; matched size 0.156) | fail | **FAIL** — PF, 2× costs, years, worst year, Šidák, pooled Sharpe 1.24 vs 1.68, pooled dd; passes trades, corr +0.07, overlap | fail |

**reading, by the pre-registration:** the expectation held (PF 1.02 against the written 1.00–1.15; 2 of 4 years). consolidated
bars removed about a third of the IEX signals and lifted PF from 0.93 to 1.02, so thin data was *part* of the IEX failure — but
even on clean data the rule is break-even on these names after costs and loses from 2024. the names that pay are the
high-volatility ones (CRWD, PANW, COP, LRCX; ACN and BRK.B modestly); the calm large caps (IBM, TMUS, BMY, AMGN, C, JNJ) lose on
both venues. **the opening-range-in-play edge is a high-beta effect, not a general "stock in play" effect.** the 9-name book stays
"real but thin, not transferable". an absolute-range or volatility floor on the universe would be a new rule (tuning after the
fact) and is only noted for a possible future pre-registration; it is not run. round 6 is closed; programme cell count stays
**135** (this cell is the same hypothesis on the same names with cleaner data, as stated in the pre-registration).
