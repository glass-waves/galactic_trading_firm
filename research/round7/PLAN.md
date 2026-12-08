# round 7 — pre-registration: parameter sweep on the 9-name ORB-in-play book (written 2026-12-07 20:55 PT, before any run)

owner: "I want to know if honest tweaks get it to PF 1.4 or better; if so I'd keep it … PF 1.4 on the train window alone
doesn't count. Research only, nothing live." the book's one holdout look (2025-07 → 2026-10) is spent, so this round uses a
validation set the book has never touched, chosen and committed here before any bar is pulled.

## the book under test
first-N-minute opening range ≥ mult × the trailing-20-session median of the same (relative to the open), break of the range
by a 1-minute close in the entry window, entry at the next bar's open, stop at the far side of the range, flat at the close;
9 IEX mega caps (AAPL AMD AMZN AVGO META MSFT NFLX NVDA TSLA), 3,600 notional a trade (36 % of 10k), house costs
3 bps + $0.005 a side. base cell (N 5, mult 2, entries until 10:35, no buffer, exit close, stop resting at the far side):
pretest c27 **PF 1.47, +35.1 bps, 402 trades, 4/4 years, +5,014** (uncapped); engine (3 slots, close-based stop) PF 1.24 train,
1.28 on the spent holdout. the sweep runs in the pretest harness (`research/pretest/harness.py` execution and cost model),
because 60-odd engine runs would take two days and the harness's stop model is the resting stop the owner asked to include.
harness vs engine: the harness fills a resting stop at the level intrabar (gap-through at the open), the engine exits at the
next open after a close beyond the level (R6-2: ≈ 13 bps a stop); both are swept as stop variants below. the harness has no
position cap (the engine's 3 slots cost ≈ 0.1 PF on this book in R5).

## validation set (never touched by this book or by any cell of the programme)
**the same 9 names, 2019-01-01 → 2021-12-31**, 1-minute bars fetched now from Alpaca into `data/bars_iex_val` (IEX, the
book's venue — primary) and `data/bars_sip_val` (SIP — the venue twin, reported beside it, not a second pick). no cache in
the repo reaches before 2022-01-03 and every cached name has been touched by the c22/c27 pool runs at the base setting, so
earlier years are the only clean set. caveat stated now: 2019 (low vol), 2020 (covid) and 2021 (meme/retail) are a different
regime from 2022–25; that is a feature of the test, not a flaw — a rule that only works in one regime is not one to keep.
trailing-20 history means trading starts ~2019-02-01.

## the grid (every cell counted; programme count 135 before this round)
core grid, all at buffer 0 / exit close / cutoff 10:35 / no floor — **48 cells**:
- opening-range length N ∈ {3, 5, 10, 15} minutes (entries start after the range completes)
- range threshold mult ∈ {1.5, 2, 2.5, 3}
- stop ∈ {far_rest (resting stop at the far side — c27), far_close (exit at the next open after a 1m close beyond the far side
  — the engine), mid_rest (resting stop at the range midpoint)}

one-at-a-time around the base (N 5, mult 2, far_rest) — **9 cells**: entry buffer {10, 25} bps beyond the edge; exit
{target 2R, target 3R, time 120 min} (R = range; target with the stop still resting); entry cutoff {10:05, 11:05} (last
trigger bar); volatility floor on names {trailing-20 median daily range ≥ 1.5 %, ≥ 2.5 %} as of the previous session —
a name-day filter, because a per-name filter fitted on the window would be a look-ahead.

the same 9 one-at-a-time variations around the core grid's best cell if it is not the base — **≤ 9 cells**.
total ≤ 66 cells; Šidák at 135 + (cells actually run).

## reporting (step 3)
the whole grid: trades a month, PF at house costs, PF at 2× costs, years positive of 4, P&L, worst year. plateau test for
the chosen cell: its neighbours at ±1 step in N and mult (same stop) and the other two stops; "plateau" = median neighbour
PF ≥ 1.3 and no neighbour < 1.1, else "lone peak". Šidák view: the one-sided 90 % day-bootstrap lower bound of the cell's
P&L, adjusted for 135 + cells run, and how many cells in the grid clear it.

## the chosen cell (rule fixed now)
among cells with ≥ 6 trades a month on train, ≥ 3 of 4 years positive and PF ≥ 1.0 at 2× costs: the highest PF at house
costs. if none qualifies, the highest-PF cell with ≥ 4 trades a month, flagged. it runs **once** on the validation set (IEX;
the SIP twin reported next to it). keep bar: **PF ≥ 1.4 at house costs on the validation set and ≥ 2 of 3 years positive**;
anything less and the book keeps its "real, thin" label whatever the train grid says.

## expectation (written before the run)
- stop: far_close costs 0.15–0.25 PF against far_rest (R6-2); mid_rest stops more often for less — PF 1.3–1.5, lower P&L.
- mult: PF drifts up with the threshold (2.5–3: PF 1.5–1.7) while trades fall from ~9.5 to 4–5 a month — the raw best cell
  will be a high-threshold, low-count cell. N 3 is noisier (PF ~1.3); N 10/15 trade less and later (PF 1.3–1.5).
- buffer 10 bps neutral, 25 bps hurts; 2R/3R targets cut the right tail (PF 1.2–1.4); time-120 exit PF ~1.2; cutoff 10:05
  fewer trades at similar PF, 11:05 more at lower PF; floor 1.5 % barely binds on mega caps, 2.5 % tilts to TSLA/NVDA days
  (PF 1.5–1.6, fewer trades).
- my call: the chosen cell lands at **PF 1.5–1.7 on train, 6–8 trades a month, on a soft plateau** (neighbours 1.35–1.6),
  with a Šidák lower bound ≤ 0 at ~200 cells. **on 2019–21 it gives PF 1.0–1.3** (2020 helps, 2019 hurts) and does not
  clear 1.4; probability I assign to a validation PF ≥ 1.4: about 20 %. if it does clear, that is the strongest evidence
  this programme has produced and the engine would need the resting stop (`AlpacaBroker` stop orders) before a paper lane.
