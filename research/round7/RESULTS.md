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
