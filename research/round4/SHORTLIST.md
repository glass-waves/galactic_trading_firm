# strategy shortlist — reply to the relay session's seven ideas (2026-12-05)

context: the owner asked his relay session and this one to agree on a group of new strategies to test as separate books.
this file is this session's side of that exchange (it cannot message the other session; the owner carries it across).
planning only — nothing built, run or committed beyond this note; the two held items (pooled-drawdown rule, PEAD paper
script) are untouched.

## the seven ideas against the edge matrix and our data

data we can test on: 1-minute RTH bars for 42 names + SPY/QQQ/IWM/XLK/XLF/XLE/SMH (IEX, 2022 →), SIP bars for 12,
daily bars for 59 names, earnings dates for 30 of them (EDGAR 8-K). live: ≤ 25 websocket symbols, one static ticker set per
book, 8-day warm-up unless a book sets its own. costs: 3 bps + $0.005 per side (house), 2× for the second line. matrix:
`research/edge_matrix.md`; pretest verdicts: `research/pretest/results/summary.md`; rounds: `research/lab/REPORT*.md`,
`research/round4/REPORT.md`.

| # | idea | status here | what we know | verdict |
|---|---|---|---|---|
| 1 | stocks-in-play 5-min ORB (top relative-volume names) | **not tested in this form**; QQQ ORB dead (c04: −2.9 bps, 81-cell grid sub-cost); earnings-day ORB on the names +23 bps but 3 of 5 years, parked (`research/earnings/`) | Zarattini–Aziz's edge is in small caps with news across the whole market; our pool is 42 large caps. the live constraint is binding: a "stocks in play" book needs a pre-open scanner and dynamic subscriptions — today a book's tickers are fixed at start and capped at 25 symbols | **test as a pretest cell on the 42-name pool** (cheap); if it passes, the engine needs a daily ticker-set hook before it can be a book |
| 2 | fade no-news gaps 1–3 % in large caps | **dead**: c06 (0 of 5 years, PF 0.84, 4,830 trades on the four), round 2 (45 cells, 34-name pool flat-to-negative), round 4 sector-ETF gap vs SPY (PF 1.14 / 0.94 at 2×) | a news filter would remove the earnings days (we have them) but the losses are broad, not event-driven; follow-the-gap also loses | **cut** |
| 3 | VWAP reversion on quiet days | **dead** three times: anchored VWAP short (2026-09-27), c12 on the 34-name pool, round 4 ETF VWAP fade with a toxicity gate (gross +5.8 bps vs a 6–9 bps round trip) | a quiet-day filter shrinks the stretch it fades; the reversed side loses 12 bps, so the direction is real and smaller than costs | **cut** (one cell with a realised-vol gate would be the fourth look at a dead mechanism) |
| 4 | lead-lag: QQQ / sector ETF → slower large caps, minutes ahead | **not tested as a trade**; `cross_correlation` indicator exists; the mega caps *are* QQQ (contemporaneous, not lagged) | at 1-minute resolution the lag for liquid names is arbitraged; for slower names (CVX, CAT, PG, …) a 1–2 bps effect is plausible, below costs | **one closure cell**, no book expected: put a number on it so the matrix can say dead |
| 5 | day after earnings: first-30-min direction continues? | **new** (the reaction-day versions are done: fade fragile, continue dead, earnings-ORB parked) | 30 names with earnings files ≈ 120 events/yr; pairs with the PEAD candidate (same event, next session) | **test as a pretest cell** (cheapest on the list) |
| 6 | regime switch (VIX / SPY realised vol) choosing momentum vs reversion books | **not a book**; no VIX data (SPY realised vol is on hand) | only meaningful once two books with opposite character exist; today there is one | **defer** |
| 7 | calendar books: opex pinning, turn of month, index rebalance | **dead / not applicable**: c10 opex compression not confirmed, intraday ToM killed in rounds 1 and 3, overnight ToM dead in round 4, pre-holiday "watch" (0.9 trades/month), #18 index rebalance: none of our names has a membership event; the Russell reconstitution is one trade a year | | **cut** |

the relay's 60 % on ideas 1 and 3 holding up after costs: 3 is 0 % here (three independent kills); 1 is open but the prior
is low on large caps, and its live form needs engine work the matrix does not price.

## stronger additions from this side

- **PEAD open-gap > +3 % hold-10** (round 4): the only cell with a record (PF 2.66 / 2.57 at 2×, corr −0.09). it is held
  pending the owner's two decisions; it belongs at the top of any list, and idea 5 is its intraday cousin.
- **ETF/mega-cap "stress" long**: row 25 trades the SPY ≤ −1.5 % day short; the opposite side (a close-to-close or
  afternoon long after a ≥ −1.5 % morning) is untested on our data. one cell; prior modest (reversal after large
  intraday drops is documented on indices, decays).
- nothing else: the catalogue is exhausted at our costs (`round4/REPORT.md` §"what this round says").

## proposed shortlist (3 + 1), pre-registered gates, order of work

stage 0 = a `research/pretest/cells.py` cell (python replica, 1m bars, minutes to run). the pretest bar for every cell:
house costs; net bps/trade > +5; PF > 1.3; ≥ 3 of the 4 traded years 2022–2025h1 positive **and** net positive from 2023;
≥ 100 trades from 2023 (statistical floor); the random-session / reverse-side control p < 0.05; the 2× cost line reported;
truncated at 2025-06-30 (the holdout stays single-use). a pass earns an engine study and then the `second-book` gate
(own PF 1.3 from 2023, 2× costs, Šidák on the book's own day-bootstrapped P&L over every cell scanned, corr ≤ 0.5 with
row 25, pooled Sharpe / drawdown, overlap ≤ 10 %). cells scanned this programme: 96 (round 4) + 8 (c20) + whatever these add.

| order | cell | pre-registered neighbourhood | cells | expected trades/month | why first |
|---|---|---|---|---|---|
| 1 | **day-after-earnings first-30-min continuation** (idea 5): on the session after a reaction day, trade the sign of the 09:30→10:00 move at 10:00, hold to 15:55 (variants: hold to 12:00; min |first-30| ≥ 0.5 %); 30 names; reverse-side and random-day controls | 3 variants × 1 pool | 3 | ~8–10 | cheapest, pairs with PEAD, event-driven so uncorrelated with row 25 by construction |
| 2 | **stocks-in-play ORB on the 42-name pool** (idea 1): rvol(09:30–09:35) ≥ {2, 3}× the 20-session same-clock median; 5-min opening range; enter the break, stop at the range's other side, exit at the close (variant: 10R target as in the paper); long and short | 2 rvol × 2 exits | 4 | ~10–20 on the pool (unknown until run) | the relay's top pick, untested in this form; the engine constraint (scanner, dynamic tickers) is stated up front so a pass has a known build cost |
| 3 | **lead-lag closure** (idea 4): 5-minute QQQ or sector-ETF return → next-5-minute return of the 10 slowest names in the pool (by 1m autocorr), trade the sign; variants lag 1 / 2 bars | 2 | 2 | high (every 5 min) — costs decide | one cheap cell so the matrix can say dead with a number |
| +1 | **stress long** (this side): SPY ≤ −1.5 % by 11:00 → long the four names 11:00 → 15:55 (variant: SPY itself) | 2 | 2 | ~1–2 | the mirror of row 25's best window; nearly free to test |

cuts: 2 (gap fade), 3 (VWAP reversion), 7 (calendar) — dead with citations above; 6 (regime switch) deferred until a second
book exists. total new cells if all run: 11, so the programme's Šidák count would be ~115 for anything that reaches the
second-book gate.

## what I would want the other session to agree to

1. the three cuts and the deferral, with the citations above — unless it has evidence from outside our matrix.
2. the pretest bar as written (it is the house standard; no cell gets a softer one because it is popular).
3. the order 1 → 2 → 3 (+1), and that idea 1's engine cost (daily ticker selection, dynamic subscriptions) is a separate
   decision for the owner if the cell passes.
4. that PEAD stays the lead candidate and is not re-litigated here; its two decisions are the owner's.

## agreed (2026-12-05 evening)

the relay session agreed to all four points: the three cuts and the regime deferral, the house pretest bar as written, the
order day-after-earnings → stocks-in-play ORB → lead-lag closure (+ the stress long), and PEAD as the lead candidate with
its two decisions left to the owner. its one addition: the ORB cell reports trades/month on the pool next to its verdict
(trade volume is the owner's main constraint — already a column above, kept). nothing runs until the owner says go.

## results (run 2026-12-05 evening on the owner's "run them"; 12 cells; `research/pretest/results/c21..c24*.json`)

| cell | primary point | n | trades/month | net bps | PF | 2× costs | years | verdict |
|---|---|---|---|---|---|---|---|---|
| c21 day-after-earnings first-30-min continuation, 30 names | continue, 10:00 → 15:55 | 440 | 10.5 | −2.0 | 0.96 | −8.7 bps | 2 of 4 | **dead** (exit 12:00 +2.0 bps / PF 1.04; the fade loses −11.4; neither clears costs) |
| c22 stocks-in-play ORB, 42-name pool | rvol ≥ 2, exit close | 4,291 | 102 (rvol ≥ 3: 50) | −0.3 | 0.99 | −7.4 bps | 2 of 4; from 2023 −3,366 | **dead** (rvol ≥ 3 is the best point: +2.5 bps, PF 1.03 — sub-cost; the 10R target changes nothing) |
| c23 lead-lag QQQ → ten slow names | hold 5 min | 94,142 | 2,242 | −6.7 | 0.29 | −13.3 bps | 0 of 4 | **dead** — the closure number |
| c24 stress long, SPY ≤ −1.5 % by 11:00 → long the four to 15:55 | threshold −1.5 % | 20 | 0.5 | **−151** | 0.05 | −159 bps | 0 of 4 | **dead**, and informative: stress mornings keep falling into the close — exactly what row 25's stress short collects; SPY itself −110 bps on 5 days |

nothing passes; nothing is proposed. the programme's cell count is now 96 (round 4) + 8 (c20) + 12 = 116. the relay's
60 % on stocks-in-play ORB did not survive: on liquid large caps the break is noise after costs even at 3× relative
volume, and the pool trades 50–100 times a month to lose money — volume without edge is the thing the owner ruled out.
