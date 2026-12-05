# round 4 — idx-intraday desk: intraday books on index / sector ETFs (train only)

**verdict: nothing to carry forward.** 33 pre-registered cells over four ideas; no cell reaches PF 1.3 from 2023 at house
costs with ≥ 100 trades, none survives 2× costs, and every control behaves like the null. All four ideas are dead on
this instrument class at our cost level; the reasons differ (below).

## method
- python replica (`research/round4/idx-intraday/run.py`, `common.py`), not the engine. 1m RTH IEX bars
  (`data/bars_iex/`), **cut at 2025-06-30 on load**. signal on the close of bar m, entry at the open of the first real bar
  ≥ m+1, exits at the open of the first real bar ≥ the exit minute. 10 % of a 10k book per position, whole shares;
  house costs per side (3 bps + $0.005/sh), 2× re-priced with `metrics.pnl_at_double_costs`. gated record = 2023-01-03 →
  2025-06-30; 2022 in its own column.
- grid frozen in `run.py`'s docstring before any P&L was computed (only the z-scale of idea 1 was inspected).
  "best" = highest PF from 2023 with n ≥ 30; controls are run on that best cell. **cells scanned = 33** (= ledger
  count, the Šidák n). gate: `gate_report.py` → `metrics.second_book_from_rows` vs row 25's train trades +
  `gates.second_book(…, cells_scanned=33)`.
- data caveats: XLK and SMH IEX bars print only ~50–65 % of minutes (fills use the next real bar; "open" = first real
  print), XLK is split-adjusted (2025 split) so its per-share cost is doubled — both bias toward worse fills, but every
  idea is also dead on SPY/QQQ/IWM, which are dense.

## cells (from 2023: n / PF / PF 2× / net bps; full rows in `research/round4/ledger.jsonl`)
| idea | cells | best cell | n | PF | PF 2× | net (gross) bps | 2022 / 23 / 24 / 25h1 | corr r25 |
|---|---|---|---|---|---|---|---|---|
| I1 VWAP fade SPY+QQQ+IWM (k∈{2,3} × hold{60,120} × VPIN-proxy gate) | 8 + 4 | k3 h60 gated | 164 | 0.92 | 0.52 | −0.5 (+5.8) | −36 / −9 / −16 / +14 | +0.01 |
| I2 sector RS vs SPY, XLK XLF XLE SMH QQQ IWM (10:30/11:00 × L/S, long × dispersion gate) | 8 + 2 | 10:30 L/S disp-gated | 592 | 0.98 | 0.81 | +0.3 (+7.7) | −269 / −45 / +34 / −20 | +0.15 |
| I3 sector-ETF gap vs SPY gap (fade/follow × exit 11:00/15:55) | 4 + 2 | fade, exit 11:00 (1.0 % neighbour) | 242 | 1.14 | 0.94 | +4.6 (+12.0) | +62 / +137 / +8 / −31 | −0.01 |
| I4 own: SPY-hedged residual reversal (k∈{1.5,2.5} × 60 min/close) | 4 + 1 | k1.5 to close | 2430 | 0.47 | 0.23 | −7.1 (−0.2) | −1018 / −1270 / −1428 / −355 | −0.13 |

- **I1.** gross edge is +0.3 to +5.8 bps against a ~6–9 bps house round trip (6 bps + $0.01/sh on ~$1k); the imbalance gate helps (+1–3 bps gross in
  every pair) but never enough. reverse-side control −12.2 bps net (gross −5.8): the fade direction is informative, the
  size is sub-cost. IWM subset alone PF 1.30 / 58 trades / PF 2× 0.69 — a subset pick, under the trade floor, dead at 2×.
  agrees with c12/c14 (stock class: sub-cost / fragile).
- **I2.** cross-sectional intraday sector momentum has a sign (reversed −15.0 bps net, random sector −8.8, normal
  +0.3 — monotone), but ~+4–8 bps gross on two legs per day does not pay two round trips. 2022 is the worst year.
- **I3.** not dead before this round for SEC (matrix #16: IDX/MEGA/STOCK dead, SEC plausible) — now measured: fade
  to 11:00 is the only positive corner (0.7 %: PF 1.04; 1.0 %: PF 1.14), follow is −10 to −16 bps; random-day control
  −10.3 bps. PF 1.14 is ex-best-year 0.96 and below 1.0 at 2× costs. the 15:55 exit flips sign by year (2022 +233,
  2024 −183): no stable afternoon component. dead (sub-cost), consistent with #16 elsewhere.
- **I4.** mechanism: Avellaneda & Lee (2010, *Quant. Finance*) residual mean reversion vs sector-ETF factors —
  measured daily on single stocks, never on ETF-vs-SPY intraday. gross ≈ 0 both ways (reverse control also −6.5 net):
  sector-ETF residuals vs SPY are a random walk intraday; two hedged legs make it the most cost-heavy cell. dead.

## second-book gate (Šidák n = 33) on the nearest cells — all FAIL
- **I3 fade 1.0 %, exit 11:00:** own +114 / 242 / PF 1.14 · 2× PF 0.94 · corr −0.01 · pooled Sharpe 1.19 vs 1.11 ·
  pooled dd −249 vs −238. fails own PF, 2× costs, own-P&L bound (−379; P(≤0) 0.26). passes years, floor, corr, Sharpe,
  dd, overlap (0 %).
- **I2 10:30 L/S disp-gated:** own −31 / 592 / PF 0.98 · 2× 0.81 · corr +0.15; fails PF, 2×, years (1/3), bound,
  pooled Sharpe (1.02 < 1.11), pooled dd (−312 < −262).
- **I1 k3 h60 gated:** own −11 / 164 / PF 0.92 · 2× 0.52 · corr +0.01; fails PF, 2×, years, bound, pooled Sharpe.
- **I1 IWM subset:** own +14 / 58 / PF 1.30 · 2× 0.69; fails 2×, trades (58; 2/month → ~2 more years), bound.

## ranked candidates (none passes; ranked by distance to the bar)
| rank | cell | trades/month | evidence | build cost | corr r25 |
|---|---|---|---|---|---|
| 1 | I3 sector gap fade, ≥1.0 % rel gap, 09:31 → 11:00 | 8.2 | practitioner gap-fill folklore (catalog #16, low rigor), measured here on SEC ETFs: sub-cost | small: a daily-gap-vs-SPY indicator + a 09:31–11:00 window on new tickers | −0.01 |
| 2 | I1 VWAP fade, k=3, VPIN-proxy gate, 60 min | 5.5 | #22 folklore + Easley–López de Prado–O'Hara (2012) toxicity gate; never measured on ETFs in print; here sub-cost | medium: z-vs-VWAP indicator with intraday sigma, CLV-imbalance gate, VWAP-cross exit | +0.01 |
| 3 | I2 sector RS 10:30, L/S, dispersion gate | 20 | intraday sector momentum: new (industry momentum is monthly — Moskowitz–Grinblatt 1999); sign real, size sub-cost | medium: cross-ticker ranking at a fixed clock (the engine scores tickers independently) | +0.15 |
| 4 | I4 hedged residual reversal | 39–82 | Avellaneda–Lee (2010), stocks/daily only | high: paired legs | −0.13 |

**overnight / gate changes:** none needed — all four are intraday books; they would fit the existing trader
(flat by 15:55) and the current second-book gate as is. what would have to change for any of these to live is the cost
level, not the rules: every best cell has gross +6 to +12 bps against a 6–9 bps round trip (12–18 bps at 2×).

## what died / do not re-run
VWAP fade on SPY/QQQ/IWM (with or without a VPIN-proxy gate); intraday sector relative strength (momentum or reversal)
at 10:30/11:00; sector-ETF relative-gap fade/follow (SEC column of #16 → dead); SPY-hedged sector-ETF residual
reversal/momentum. suggested matrix edits: #16 SEC → dead, #22 IDX → dead, add "intraday sector RS" (SEC) dead.
no data purchase would rescue these (the failure is cost vs a few bps of gross); a SIP feed for XLK/SMH would only
tighten fills on two of seven ETFs.
