# plan 2026-12-05 — the engine as a web of isolated strategies

owner's brief (2026-12-05): row 25 is at a local optimum (trigger study, frontier, universe, walk-forward, round 2 all put
the extra post-2022 trades at PF 0.4–1.0); stop loosening it. instead: many strategies, each its own book with its own
tickers, windows, warm-up and exits, none able to crowd out or change another's trades; row 25 becomes one of several.
objective: **risk-adjusted profit of the combined books after costs**; trade count only as a statistical floor; a
strategy stands on its own (positive after costs from 2023, survives 2× costs, per-year record, correlation with the
live books, effect on combined daily Sharpe and drawdown); cell counting, Šidák and the holdout unchanged; splitting
positions or re-entering the same move is not volume.

this is a plan, nothing is built. §6 is the shortlist to pick from.

## 1. honest take

**the direction is right, and it is mostly already how the trader works.** a `books` row *is* an isolated strategy:
its own config row, its own ticker set, its own exits, its own `max_concurrent_positions`, its own daily P&L and
`engine_state` rows, its own simulated broker. the lab's two-book cells (round 1: v18 + the afternoon long on separate
10k books, daily corr 0.00, combined PF 1.44 vs 1.25 alone) are exactly this model. so the build is smaller than the
brief's isolation list suggests — and the hard part is not isolation, it is **finding strategies that clear the bar**.

what you may be missing, or what fights it:

1. **one real broker account, positions per symbol.** Alpaca holds one net position per symbol per account and will
   not hold a long and a short in the same name at once; an opposite-side order reduces or reverses. two *live* books
   on the same symbol therefore collide at the broker (and `reconcile_orphans` / `reconcile_live` assume one owner per
   symbol — they run on `books[0]`, the primary, only). the clean rule: **live books never share a symbol**; shadows may
   overlap freely (simulated). a strategy that wants NVDA must either take NVDA away from row 25 or stay a shadow.
2. **warm-up is per symbol, not per book.** `book::warmup_plan` takes the max over the books trading a symbol. row 23's
   30-day QQQ warm-up is honoured live (today's log: QQQ 30, everything else 8), but if a new book asked for NVDA at 22
   days, the primary's NVDA engine would also start with 22 days of 1h history — a small, real leak into row 25's
   day-one indicator state. per-book warm-up (slice the fetched history per book) closes it; it is the one isolation
   item that is genuinely missing.
3. **the daily parity replay ignores warm-up.** `replay_book.sh` replays every book at `--lookback-days 8`. for a
   30-day book the live engine and its "twin" are different objects, so a parity flag on such a book means nothing
   either way (see §3 on qqq-noise-pm-vol). easy fix, must precede any 22-day book trial.
4. **windows inside one config compete; books do not.** in one engine the first `entry_window` that fires on a ticker
   takes the position; the signals-new desk measured a new window pre-empting 35–69 of v18's 97 trades. that is the
   crowding you describe — and it only exists *inside* a config. per-window ticker scope and a window yield/lock-out are
   worth building only if you still want two strategies sharing one engine. under "one strategy = one book" they are not
   needed; I recommend not building them (§2).
5. **capital.** every engine, primary or shadow, sizes against the same 10k today (`min(INITIAL_CAPITAL, equity)`;
   `books.capital` NULL). a second live book needs an explicit capital and a portfolio ceiling, or two live books are
   silently 2× leverage on the account. shadows should keep sizing at the capital they would get live, so their P&L
   stays comparable.
6. **the supply side is thin.** the pretest grid has 19 cells; the catalogued intraday anomalies on these names are
   mostly dead (calendar, gap fade, FOMC) or already inside row 25. two candidates exist (§3), both fragile. new volume
   will have to come from other instruments (QQQ, SPY, IWM, sector ETFs) and other mechanisms (afternoon momentum,
   opening-range on indices, ETF VWAP reversion), each at PF 1.3–1.5 if real, each needing its own warm-up and its
   own holdout discipline. budget for most ideas dying in the lab; the web grows by one book a quarter, not one a week.
7. **correlation is the whole game.** three books of PF 1.4 with daily corr 0.6 (today's row-25 variants) add drawdown,
   not Sharpe. the gate must price correlation and combined drawdown, not just the strategy's own PF (§5).
8. **row 25's own numbers.** live since 11-11: 14 trades, +193, two session-close trades carried it, 5 of 14 winners.
   the web does not fix a thin primary; it dilutes it. fine, as long as nothing is judged on a month.

## 2. isolation work — scope and order

| # | item | why | size | order |
|---|---|---|---|---|
| I1 ✅ 2026-12-05 | **per-book warm-up**: `warmup_plan` fetches max days per symbol as now, but each book's engines are warmed only with the slice their own `session.warmup_days` (default 8) asks for; `warmup_days` moves from "advisory" to the book contract. replay (`--replay-bars`) same rule. | closes the one real leak (§1.2); lets a 22-day book sit next to row 25 without touching it | small: `book.rs` warm-up loop + a test (two books, one symbol, different days → different first-bar indicator state) | 1 |
| I2 ✅ 2026-12-05 | **parity replay honours warm-up**: `replay_book.sh` / `pipeline.replay_trades_for` take `--lookback-days` from the book's blob (`warmup_days` or 8); export writes it to `books.json`. | without it every 22-day book "fails parity" by construction | small: one shell script, one python helper, one query | 1 |
| I3 | **live books (role `live`)**: `books.role` CHECK gains `live`; a live book gets the `AlpacaBroker` (today only `books[0]`), `trades.source='paper'`, its own `reconcile_orphans`/`reconcile_live` scope (its symbols), its own watchdog P&L/late-position lines; **symbol-disjointness across live books enforced at load** (a violating book is not hosted, CRITICAL). the `primary` stays the one follow-promoted book. | makes "live next to row 25" possible | medium: `book.rs` roles/broker construction, `main.rs` reconcile loops (currently `books[0]`), `watchdog.sh` per-book, migration, `load_books` validation, tests with two simulated "live" books on overlapping symbols → refusal | 2 |
| I4 | **capital**: `books.capital` required for live books; portfolio ceiling `MAX_LIVE_CAPITAL` (env) ≥ Σ live capital or the trader refuses to start; shadows default to the capital their blob was gated at. per-book `max_concurrent_positions` stays; no portfolio-level position cap (symbols are disjoint). | no silent leverage; shadow P&L comparable to what it would be live | small | 2 |
| I5 | per-window ticker scope, window yield / lock-out, window-scoped exits | only matter for two strategies in one engine | — | **not now** (window-scoped exits already exist as `exit_overrides`) |

I1+I2 are a day and unblock the two reopened candidates (§3). I3+I4 are a week and are the precondition for any
promotion that *adds* a book (§4). nothing here changes row 25's behaviour; I1 is a no-op for a book at 8 days.

## 3. what this reopens

**afternoon long on the four names** (`long-2026/r3_q1_vpin`, round 1; `r2/books/m5_r3_ls5_dm175`, round 2): the
breakout of a 14-session noise band after a high-vol morning, VPIN floor, long, hold to the close. round 1 at lookback
22: train +1,360 / 159 / PF 1.66, ~3 trades/month, daily corr with v18 0.00, two-book combined PF 1.44 vs 1.25. round 2
re-based it to the trader's 8-day warm-up (a 5-session band): train PF 1.69 but **+757 of +1,071 from 2025-04-09**, and
the holdout lost (−82 / 9 / PF 0.34). verdict: the 8-day version is dead; the 22-day version was never run on the holdout
(round 1 did not nominate it). with I1 in place it earns one pre-declared holdout run at lookback 22. expectation:
roughly 3 trades/month, corr ≈ 0, and a real chance it fails — April 2025 carried the train record.

**the 22-day QQQ noise book** (row 23 lineage, `qqq-noise-pm-vol`): round 1 at lookback 22: train +982 / 229 / PF 1.51
(~6 trades/month); round 2's re-base to 5 sessions fell to PF 1.21 (ex-2022 0.86). the 14-session band is the strategy;
it needs its warm-up. correlation with row 25: lab 0.07; live (39 sessions, 12 trade days) +0.40 — small sample, and
both books trade the same afternoons on stress days. **does shadow:qqq-noise-pm-vol's live trial mean anything?** the
*live* engine is fine: QQQ warms 30 days (row 23's `warmup_days`), so the band is the lab's object, and its 12 trades /
+30 since 10-23 are honest out-of-sample observations. its *parity* check is not: the daily replay runs at 8 days, so
live and replay disagree by construction and a parity flag or pass says nothing. and as always the shadow verdict is
plumbing, not edge: the trial cannot promote it on P&L. so: keep it running (I2 fixes the parity side), and judge the
strategy in the lab on the holdout at lookback 22, which round 1 never did.

both reopened candidates are fragile (one big day; PF 1.5 on a thin band). they are the first two cells of §4's queue,
not a reason to build I3 yet.

**outcome 2026-12-05 (`research/lab/ROUND3.md`):** both failed their pre-declared holdout tests at lookback 22 — the afternoon long −42 / 17 / PF 0.75; the QQQ band +89 / 50 / PF 1.30 but PF 0.97 at 2× costs and two of three half-years negative (corr −0.04, pooled Sharpe 2.05 vs 1.94: the right shape, no edge). both closed; the QQQ shadow keeps running as a forward observation. row 25 re-read on the holdout: +899 / 111 / PF 2.00, unchanged by the position cap.

## 4. finding, tuning, gating, shadowing and going live — as separate books

**idea sources** (what exists): `docs/edge_catalog.md` + the pretest grid (stage 0, 19 cells; the Sunday ideate check-in
adds ≤ 3) → lab desks (round reports name every surviving cell). what to add: a *second-book* desk brief that scores
ideas on three axes before any sweep — mechanism documented, instrument and warm-up it needs, expected correlation with
row 25 (same names, same hours, same sign = low value). candidate pools to mine first: index/ETF afternoon momentum
(QQQ/SPY/IWM), opening-range breakouts on indices with a vol gate, ETF VWAP reversion at low VPIN, the two §3 books.

**tuning without overfitting** (unchanged rules, stated for second books): one pre-registered train window
(2022-01 → 2025-06), the screen window for cheap scans, holdout revealed once per pre-declared list; every cell counts in
`cells_scanned`; a book's parameters are frozen before the reveal; no re-parameterising after a holdout look. new: a
*portfolio* reveal — the pooled daily series (live books + candidate) is judged on the holdout at the same time, once.

**gate** (`second-book` gate, replaces `standalone-strategy`'s trade-count/active-days clauses with the brief's
criteria; all at house costs, 3 bps + $0.005):
1. standalone PF ≥ 1.3 on **2023-01 → end of data** (2022 excluded from the pass/fail, reported);
2. **survives 2× costs**: PF ≥ 1.0 at 6 bps + $0.01;
3. per-year: ≥ 3 of the 4 years 2023–2026 positive, no year below −3 % of the book's capital;
4. floor for power: ≥ 100 trades from 2023 (statistical floor only — a 30-trade/year book that clears everything else
   waits for more data, it is not loosened);
5. **portfolio effect**, paired day-bootstrap, Šidák over `cells_scanned`: combined daily Sharpe (live books + candidate,
   each at its gated capital) not lower than the live books alone, and combined max drawdown not worse than live −
   10 %; daily corr with each live book reported, |corr| > 0.5 fails ("not a new strategy");
6. not a split or a re-entry: ≤ 10 % of its trades overlap in time and sign with a live book's trade on the same symbol.
`backtest` already produces the daily series; `metrics.py` gains a pooled-portfolio summary; `gates.py` the six checks.

**shadow**: unchanged mechanics (≥ 20 sessions & ≥ 15 trades, or 60; parity + fill quality) — with I2 so parity is
real. the trial is plumbing. a 3-trade/month book takes 5 months to reach 15 trades; accept that or set its floor to
sessions only (60) and judge fills on what it has — I favour the latter for low-rate books, documented per candidate.

**going live next to row 25** — what changes where:
- **trader**: I3/I4 above; a `live` book is a shadow with the real broker, `source='paper'`, its own capital and reconcile.
  hot-reload stays primary-only (live books pin their row); a live book's config change is a new book, not a swap.
- **pipeline**: candidate kind `book` (or `standalone` with `--book`): `propose` records the intended capital and the
  live symbols it needs; `create_shadow` as today; `evaluate` as today; `propose_promotion` writes a *book promotion*:
  `UPDATE books SET role='live', capital=X WHERE name=…` plus the symbol-disjointness check against current live books
  (a conflict is a human decision: retire the symbol from the other book or decline). `detect_promotions` watches the
  role flip. a `promoted` book candidate is terminal exactly like a config one.
- **autopromote**: the same guardrails (lineage is trivially current — nothing to re-base), the same veto, the same
  **rate limit shared across config and book promotions**, plus: Σ live capital after the flip ≤ `MAX_LIVE_CAPITAL`.
  rollback for a book = `UPDATE books SET role='shadow'` (the trader hosts it as a shadow from the next start; no blob
  copies). the 10-session watch judges the *portfolio*: combined realised P&L since the flip below −3 % of combined
  capital, or the new book's parity failing, rolls it back.
- **capital and limits**: `INITIAL_CAPITAL` stays row 25's budget; each live book has `books.capital`; `MAX_LIVE_CAPITAL`
  caps the sum (start at 20k of the 100k paper equity, raise by hand); `max_concurrent_positions` per book; symbols
  disjoint so no portfolio position cap is needed; `MAX_BOOKS` 12 / `MAX_SYMBOLS` 25 unchanged.

## 5. how we judge it (the objective, made operational)

- the scoreboard is the **pooled live book**: daily realised P&L of all live books, Sharpe (daily, annualised), max
  drawdown, PF after costs — reported in `status.md` and the EOD memo next to each book's own line.
- a book earns its place by the §4 gate on the lab windows and keeps it by the rollback watch; it is never judged on a
  month of live P&L (the shadow's edge checks stay info-only).
- cell counting, Šidák over `cells_scanned`, the holdout reveal rule and the 180-day cooldown are unchanged; the new
  portfolio reveal is one extra pre-declared look per round, not per cell.
- trade count appears only as the §4.4 floor and the §4.6 overlap rule.

## 6. shortlist — pick what to build first

| option | what | cost | what it buys |
|---|---|---|---|
| A | **I1 + I2** (per-book warm-up, parity replay at the book's lookback), then the two pre-declared holdout runs of §3 at lookback 22 | ~1 day + lab time | tells us within a week whether either existing second-book candidate is real; fixes the qqq trial's parity for free |
| B ✅ 2026-12-05 | **the second-book gate** (`gates.py`, `metrics.py` pooled series, `judge.py` round-3 tests) | ~1 day | makes every later lab round answer the portfolio question directly; needed before any book is promoted |
| C | **I3 + I4** (live books, capital ceiling, pipeline/autopromote book promotion + role-flip rollback) | ~1 week, live path | the ability to go live next to row 25 — worth building only once A or a new idea has something to promote |
| D ✅ 2026-12-05 (`research/round4/REPORT.md`: 96 cells, no pass; PEAD gap>+3 % hold-10 the one real record, forward evidence only) | a **second-book lab round** (index/ETF afternoon momentum, opening-range on indices, ETF VWAP reversion; 3–4 desks, each with its warm-up and a correlation column) | lab compute + agent time | the supply side; without it the web stays at row 25 + two fragile candidates |

recommended order: **A → B → D → C**. A and B are cheap and make the next decisions honest; D is where the edge has to
come from; C is a week of live-path work that only pays once something clears B. if you want C earlier so the trader
is ready, it can run in parallel with D — it does not touch row 25's path.

## facts this plan rests on (checked 2026-12-05)
- `books.role` CHECK (`primary`,`shadow`); unique enabled primary; shadows build `SimulatedBroker` regardless of
  `BROKER_MODE`; only `books[0]` reconciles against Alpaca (`main.rs` 509, 975).
- `warmup_plan`: per symbol, max over books; today QQQ warms 30 days (row 23), all else 8; `replay_book.sh` uses
  `--lookback-days 8` for every book.
- row 23 `noise` indicator: `lookback_sessions 14`, decision every 30 min; the 1h indicators need ≤ 20 hourly bars.
- live daily P&L correlation with the primary, 39 sessions 10-12 → 12-04: lab-tier-x150 +0.59, pdl15 +0.59 (same
  trades), qqq-noise-pm-vol +0.40 (12 trade days), the withdrawn v18 variants −0.08…+0.31, tom-spy one observation.
- trades per 21 sessions: primary 8.3, qqq-noise-pm-vol 6.1, lab-tier-x150 17.3, pdl15 11.8.
- round-1 two-book cell: v18 + r3_q1_vpin on separate 10k books +2,539 / 483 / PF 1.44 vs v18 alone 1.25, daily corr
  0.00 (`research/lab/desks/long-2026.md`); round 2's afternoon long failed the holdout (`REPORT2.md`).
