# round 7 — results next to the pre-registration (`PLAN.md`, committed 440ba44 before any run)

owner: "I want to know if honest tweaks get it to PF 1.4 or better … PF 1.4 on the train window alone doesn't count."
research only; nothing live. grid run 2026-12-07 17:51 PT in the pretest harness (`sweep.py`, base cell reproduces c27
exactly: 402 / PF 1.474 / +35.1 bps). **66 cells run → programme count 201.** full table: `results/grid.md`.

## the train grid (2022-01 → 2025-06, 9 names, 3,600 a trade, house costs, no position cap)

core grid — PF at house costs (trades a month in brackets); far_rest = resting stop at the far side, far_close = the engine's
close-based stop, mid_rest = resting stop at the range midpoint:

| N \ mult | 1.5 | 2 | 2.5 | 3 |
|---|---|---|---|---|
| **3** | 1.18 / 1.17 / 1.18 (30) | **1.60** / 1.58 / 1.59 (11) | 2.06 / 1.99 / 1.99 (5.2) | 2.15 / 2.12 / 2.19 (2.7) |
| **5** (book) | 1.11 / 1.10 / 1.13 (27) | 1.47 / 1.47 / 1.51 (9.6) | 1.60 / 1.61 / 1.61 (3.9) | 2.14 / 2.09 / 1.96 (2.0) |
| **10** | 1.01 / 1.00 / 1.03 (23) | 1.16 / 1.16 / 1.19 (7.7) | 1.61 / 1.62 / 1.95 (3.0) | 1.81 / 1.85 / 2.43 (1.5) |
| **15** | 1.07 / 1.05 / 1.06 (20) | 1.25 / 1.24 / 1.27 (6.5) | 1.54 / 1.53 / 1.68 (2.5) | 1.14 / 1.13 / 1.22 (1.0) |

one-at-a-time around the base (N5 m2 far_rest, PF 1.47 / 9.6 a month): buffer 10 bps 1.50, 25 bps 1.49; target 2R 1.36,
3R 1.45; time-120 exit 1.20; cutoff 10:05 1.46, 11:05 1.48; vol floor 1.5 % 1.49, 2.5 % 1.56 (4.5 a month).
around the core's best (N10 m3 mid_rest, 1.5 a month): 2.12–2.68 on 55–68 trades — numbers on a handful of trades.

**what the grid says**
- **PF rises monotonically with the threshold** in every row and every stop (1.5× → 3×: 1.1–1.2 → 2.0–2.2) while trades
  fall from ~27 to 2 a month: the high-PF corner is selection of the rarest, widest-range days, exactly as expected. 43 of 66
  cells show PF ≥ 1.4; **only 12 do so with ≥ 6 trades a month**, and all 12 are N3/N5 at mult 2 or the N3 one-at-a-time set.
- **the stop placement is worth nothing in the harness**: far_rest, far_close and mid_rest differ by ≤ 0.04 PF in 44 of 48 cells
  (mid_rest helps only at N10/15 × mult ≥ 2.5, on ≤ 3 trades a month). so the engine's 1.24 vs the pretest's 1.47 on the book
  is not the stop model — it is the engine's extra entries and the 3-slot cap (R5 cap-3 row 1.36), which this harness has no cap
  for. the R6-2 "+620 if filled at the level" was measured on the engine's own stops and overstates what a resting stop buys.
- buffers, targets, time exits and the cutoff are all neutral-to-negative; the 2.5 % vol floor trades up PF for half the count.
- **N3 beats N5 across the board** (a 3-minute range is a tighter, earlier break): mult 2 → 1.60 vs 1.47 on 17 % more trades.

## the chosen cell, by the pre-declared rule (≥ 6 trades/mo, ≥ 3/4 years, PF 2× ≥ 1.0, then highest PF)
**N3 m2 far_rest**: PF 1.60 at house costs, 1.47 at 2× costs, 11.1 trades a month (468), 4 of 4 years positive
(2022 +2,204 / 1.78 · 2023 +1,833 / 1.68 · 2024 +1,395 / 1.38 · 2025h1 +1,507 / 1.60), P&L +6,938.
- **plateau**: neighbours N5 m2 1.47, N3 m1.5 1.18, N3 m2.5 2.06, far_close 1.58, mid_rest 1.59 → median 1.58, min 1.18 ≥ 1.1:
  a plateau by the pre-registered test, with the usual caveat that the mult axis is a monotone selection ramp, not a bump.
- **Šidák view, every cell counted (201)**: the one-sided 90 % day-bootstrap lower bound of its train P&L is **−1,137**
  (P(≤ 0) = 0.0025 unadjusted). **no cell in the grid clears the bound**; the best is N10 m3 mid_rest cut10:05 at −508 on 59
  trades. the whole grid is inside what 201 looks at noise could produce by the programme's own standard.
- against the written expectation (train PF 1.5–1.7, 6–8 a month, soft plateau, Šidák ≤ 0): PF 1.60 ✓, 11 a month (more than
  expected — N3 was not where I expected the gain), plateau ✓, Šidák ≤ 0 ✓.

## validation — data fact learned after the pre-registration, before any validation number was seen
Alpaca's IEX history starts **2020-07-27**: the IEX validation series covers 17 months (2020-07 → 2021-12), the SIP series the
full three years (2019-01 → 2021-12). handling, fixed now: **the keep bar (PF ≥ 1.4, ≥ 2 of 3 years positive) is read on the
SIP series**, the only one that spans three years; the IEX run on its 17-month overlap is the venue check and must not
contradict it. both run once, now.

## validation result — the chosen cell, once, 2019-01 → 2021-12 (`results/validation_val_sip.json`, `validation_val_iex.json`)

| series | n | trades/mo | PF house | PF 2× | net bps | P&L | by year | 90 % lower bound (single look) |
|---|---|---|---|---|---|---|---|---|
| **SIP 2019-01 → 2021-12** (the keep-bar series) | 360 | 10.3 | **0.67** | 0.60 | −34.1 | **−4,376** | 2019 −367 (0.85) · 2020 **−3,036 (0.60)** · 2021 −973 (0.70) — **0 of 3 positive** | −6,902; P(≤ 0) 0.99 |
| IEX 2020-07-27 → 2021-12 (venue check) | 243 | 6.9 | 0.74 | 0.67 | −22.8 | −1,985 | 2020h2 −1,629 (0.49) · 2021 −356 (0.92) — 0 of 2 | −3,725 |

**keep bar (PF ≥ 1.4, ≥ 2 of 3 years): failed, and not narrowly.** the cell that made PF 1.60 on 468 trades over 2022–25
loses 34 bps a trade over 2019–21 at the same trade rate, on both venues, in every year — worst in 2020, the year I expected
an opening-range rule to like. against the written expectation (PF 1.0–1.3, "does not clear 1.4", 20 % chance it does): the
direction was right, the level was not — the rule is not merely weaker out of sample, it is **inverted**.

## reading
1. **the ORB-in-play edge on the 9 mega caps is specific to 2022–25.** a rule that is PF 1.47–1.60 for 3½ years and PF 0.67 for the
   3 years before it, on the same names at the same trade rate, was either fitted to its window (the programme has now looked at
   this rule family ~70 times on that window: c22/c25/c26/c27/c28, R5, R6, this grid — the Šidák bound said as much) or
   describes a regime (post-2022 opening dynamics: later liquidity, 0DTE flows) that the 2019–21 tape did not have. neither
   reading justifies a book. **the 9-name ORB book should be dropped as a candidate** — that is my recommendation; the decision
   is the owner's.
2. "honest tweaks" do not get there: every tweak that raised PF above 1.6 did it by trading less (the threshold ramp), the
   stop placement is worth ≤ 0.04 PF in the harness, and the one tweak that genuinely helped at constant trade count (N3) is
   the cell that just lost 4,376 on the validation set.
3. one diagnostic I did **not** run, because the pre-registration allowed exactly one validation look: the book's own base
   cell (N5 m2) on 2019–21. if the owner wants it, it is a pre-registered one-cell follow-up (expectation now: also ≤ 1.0 —
   the two cells differ by 17 % of their trades). the validation bars stay in `data/bars_{iex,sip}_val` (untracked).
4. this is the first time the programme has had a clean out-of-sample window for an intraday candidate, and the candidate
   failed it outright. that argues for making a pre-2022 validation run a standing step for every future intraday cell that
   passes the train bar, before any engine work — the bars are free and the run takes seconds.

## state after round 7
programme cell count **201**. candidates: **PEAD** (open-gap > +3 % hold-10; replication blocked on `SEC_USER_AGENT`);
the 9-name ORB book — recommended drop (validation PF 0.67). nothing live, nothing enabled.

## decision (owner, 2026-12-07): "Agreed, drop ORB."
the 9-name ORB-in-play book is dropped as a candidate. its artefacts stay for the record (`research/lab/{patches,specs}/r5/orb_inplay_mega9.json`, the r6 fresh-15 pair, pretest cells c25–c29, this round); nothing was ever enabled. the `opening_range_relative` indicator and `opening_range_stop` action stay in the engine (tested, inert without a config that names them). the base cell's 2019–21 follow-up is not run.

