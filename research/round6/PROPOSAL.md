# round 6 proposal (2026-12-06 evening) — reply to the relay's four starting points; nothing runs until agreed

owner: "another round first" (over deciding the paper lane now). same terms: research only, nothing live, no book enabled,
the drawdown rule and the paper lane stay his. state of play: `docs/plans/2026-12-06_handoff.md`.

## the relay's four points

**1. range-gated ORB replication on fresh liquid names — agree; it is the centerpiece.** universe rule, fixed now from
train data only: *the 15 most liquid names, by 2022–2024 median daily dollar volume, among the 50 fresh PEAD names
(`research/round5/r5_1/SPEC.md`), none of which has a 1-minute cache yet* →
**BRK.B JNJ WMT C PANW BKNG NOW LRCX ACN TMUS CRWD AMGN BMY COP IBM** (median daily range 1.3–3.7 %; several are calm
names, which tests whether "in play" is relative to the name's own history as claimed, or a mega-cap-tech effect).
threshold fixed at the pre-registered 2×; rule, windows, stop, exits identical to `research/lab/patches/r5/orb_inplay_mega9.json`;
1-minute IEX bars fetched for **2022-01-01 → 2025-06-30 only** (free; `backtest --fetch-bars … --feed iex`); the engine/lab on
train. judged at its own one-sided 10 % level as a replication, and pooled with the 9-name book through the gate at the
programme count (134 → 135 with R6-3 below). the fresh names' holdout is never read — it stays available for a later
single look if the book ever reaches the capital lane. **expectation, written now:** fewer signals (lower-range names
clear 2× less often): 4–7 trades a month across 15 names; PF 1.10–1.30 at house costs; 2 of 3 gated years positive; corr with
row 25 ≈ 0. a PF < 1.05 or a losing 2023/2024 says the edge is a high-beta-tech effect, not an "in play" effect, and the
9-name book keeps its "thin" label. a PF ≥ 1.3 would be the strongest evidence this programme has produced.

**2. the close-based stop — a real configuration difference, but not a cell yet.** the live trader acts on completed
1-minute bars and its broker places limit orders at the signal (`crates/data_feed/src/broker.rs`: `order::Type::Limit`,
no stop orders); it cannot act intrabar. the pretest's intrabar stop corresponds to a **resting stop order at the broker**
at the range's far side — realisable live only with a stop-order feature in `AlpacaBroker` and a stop-fill model in the
backtest (new code in the live path, ~2–3 days, and a reconciliation question when a stop fills while the engine thinks it
is in the position). before any of that: **quantify the gap from the two runs we already have** (0 cells): the engine's 114
stops cost −8,648 on train; the pretest's cap-3 row on the same names stops at the range level. if the stop difference
explains most of PF 1.36 → 1.24, the stop-order feature goes on the owner's list with a cost; if not, the close-based stop is
the honest configuration and we stop talking about it. pushback: a cell "with the intrabar stop, no other changes" run in
the engine would be a model of an order type the trader cannot place — it would flatter the record.

**3. volatility-matched sizing — agree, as a standing rule, not a knob.** sizing does not change a single trade; it
rescales the book's daily series, so PF, bps, years, correlation and overlap are unaffected and only the pooled Sharpe /
drawdown move. the fitting risk is choosing a size *per candidate after seeing* the pooled checks fail. the clean form:
**every second book's per-position fraction in the gate's pooled checks = 0.36 × (row 25's train daily P&L sd ÷ the book's
train daily P&L sd), capped at 0.36**, computed on the train window only, applied identically to every candidate (PEAD
and ORB included), written into `gates.second_book` as the rule and reported next to the 36 % line. for the ORB book that
is 0.36 × 26.7 / 62.5 ≈ **0.15**; pooled Sharpe then 1.38 vs row 25's 1.11 on train. for PEAD it is whatever its train sd
says — not decided by its drawdown failure. this is a gate change; it lands only after the owner has seen it, like the
carried-book rule.

**4. overnight drift — cut.** round 4 ran it on SPY/QQQ/IWM: gross 3–6 bps a night against a 6.2-bps house round trip,
gross PF 1.13–1.23, net 0.84–1.05; at the measured line (≈ 3.3 bps round trip) net PF would be ≈ 1.1 at best, still short of
1.3, and the large caps have wider spreads than the ETFs. no cell.

## additions from this side

- **R6-0 PEAD fresh-50 replication** (R5-1) is still the other centerpiece and is one env-file line away
  (`SEC_USER_AGENT`); it runs the day the line exists. nothing else about it changes.
- **R6-3 range-gated ORB on the index ETFs** (SPY, QQQ, IWM; 1 cell, pretest harness, same rule): ungated QQQ ORB is
  dead (c04); the in-play gate on ETFs is untested. expectation: dead (an ETF's opening range is rarely 2× its median and
  the breakout has no single-name catalyst behind it) — cheap closure.
- **R6-4 (analysis, 0 cells): the gate on the ORB book at the volatility-matched size**, train and the already-spent
  holdout — to show the owner the number the rule in §3 would produce. no new look at the holdout: the trades exist.

## the round-6 list, in order (nothing runs until the relay agrees)

| # | item | cells | needs |
|---|---|---|---|
| R6-0 | PEAD fresh-50 replication | 0 (replication alpha) + pooled gate | `SEC_USER_AGENT` from the owner |
| R6-1 | ORB fresh-15 replication: fetch 15 names' 1m IEX bars (train only), lab run at 36 % and at the §3 size | 0 (replication) + pooled gate | ~1 h fetch + ~1 h lab |
| R6-2 | stop-gap quantification from existing runs | 0 | an afternoon |
| R6-3 | range-gated ORB on SPY/QQQ/IWM | 1 | minutes |
| R6-4 | ORB book at volatility-matched size, train + spent holdout | 0 | minutes |

cut: overnight drift, any intrabar-stop engine cell before R6-2, any threshold or exit variation of the ORB (the one
holdout look is spent; the 9-name book is frozen as it stands).
