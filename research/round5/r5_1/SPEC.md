# R5-1 — PEAD open-gap > +3 % hold-10: fresh-universe replication (spec committed before any bar is pulled, 2026-12-06)

**hypothesis (fixed, from round 4):** long at the next regular open after an earnings reaction session whose open gapped
> +3 % over the prior close; exit at the close of the 10th session after entry; $1k per position on a 10k book, at most 10
open; no adds, no stop. the reaction session is the first regular session after the 8-K item 2.02 acceptance timestamp
(after-close and pre-open filings handled identically) — the same rule is re-applied to the 58-name pool when its
timestamps are fetched, so both universes are judged alike.

**universe rule:** the 50 largest S&P 500 constituents by market capitalisation on 2026-12-05 that are not among the 59
pool names (`research/swing/daily/`). the stack has no market-cap feed, so the ranking is this session's best knowledge on
the spec date; a ranking error is noise with respect to earnings behaviour, which is the only thing that must not have
informed the choice. the list is fixed here and is not edited after the first fetch:

BRK.B WMT JNJ PLTR TMUS PM ACN IBM AMGN ISRG NOW UBER SPGI GEV RTX BLK AXP C BKNG PGR
ETN LMT SCHW ANET GILD ADP BSX PANW SYK KKR TJX COP VRTX MDT ADI CB LRCX KLAC MMC FI
CRWD APH SO DUK BMY MO ICE CME SHW ELV

(COIN is a pool-adjacent name with 1m bars but no earnings file; it is excluded. a name whose daily bars or 8-K filings
cannot be fetched is dropped and named in the results, never replaced.)

**window:** 2022-01-03 → 2025-06-30 for every decision; bars are fetched only through 2025-06-30 so the holdout is never
read; the gated record is 2023-01-01 → 2025-06-30, 2022 reported.

**costs:** house (3 bps + $0.005 per side) is the line that decides; the measured line (1.5 bps + $0.005) is reported.

**tests, written before looking:**
1. replication test at its own one-sided 10 % level: the fresh universe's own daily (close-to-close, mark-to-market) P&L
   from 2023 > 0 at the 10 % lower quantile of the day bootstrap (`cells_scanned = 1` — one pre-specified hypothesis on an
   independent sample), and PF ≥ 1.3 from 2023 at house costs;
2. the pooled record (58 + 50 names) through `gates.second_book` with the programme count (116 + the R5 cells) and the
   carried-book drawdown rule left as it is today (so the pooled-dd check will fail by construction — reported, not decisive;
   the owner's held decision);
3. controls: the same rule on non-earnings days (gap > +3 % without an 8-K), random-date entries with the same hold, LOYO,
   and the record without its top three names.

**expectations (written now):** PF 1.3–1.8 on 90–130 trades from 2023; 2 of the 3 gated years positive; corr with row 25
within ±0.15. PF < 1.2 or a negative 2023 or 2024 downgrades the lead cell to "pool-specific". a PF above 2.2 would be
surprising and would itself be a reason to look for a mistake.
