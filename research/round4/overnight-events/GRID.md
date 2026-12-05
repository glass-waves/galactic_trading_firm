# overnight-events — pre-registered grid (written before any number was computed, 2026-12-05)

universe: the 59 names of research/swing (SPY excluded); XOM has no 8-K 2.02 filings -> dropped (the prior
study's largest-gap proxy is look-ahead). data truncated at 2025-06-30. entries 2022-01-03 ->; gated 2023-01-01 ->.

event day (leak-free, replaces the prior study's "filing day or next, whichever gaps more"):
  f = first session >= 8-K item 2.02 filing date (filings within 5 sessions of a kept one are dropped).
  if volume(f) >= 1.8 x median volume of the 20 sessions before f -> reaction session R = f (pre-market report)
  else R = f+1 (after-close report). both branches use only data up to the close of R.
reaction: c2c = close(R)/close(R-1)-1; gap = open(R)/close(R-1)-1.
entry: open of R+1 (session 1). exit: close of session N (= R+N). sizing: floor($1,000 / open) shares,
one position per name, cap 10 concurrent (100 % gross of a 10k book), first-come, ties alphabetical.
costs: house 3 bps notional + $0.005/share per side; 2x = 6 bps + $0.01.

cells (each = one ledger line):
  L-c2c-h{3,5,10}      long,  c2c > +3 %                       (3)
  L-gap-h{3,5,10}      long,  gap > +3 %                       (3)
  S-c2c-h{3,5,10}      short, c2c < -3 %                       (3)
  S-gap-h{3,5,10}      short, gap < -3 %                       (3)
  L-c2c-h10-stop5      long c2c h10 + 5 % gap-aware stop (open beyond stop -> fill at open) (1)
  L-gap-h10-stop5      long gap h10 + stop                     (1)
  S-c2c-h10-stop5      short c2c h10 + stop                    (1)
  L-c2c-h10-cap5       slots: cap 5                            (1)
  L-c2c-h10-uncapped   slots: uncapped (reports slots needed)  (1)
  L-c2c-h10-four       AAPL/AMZN/MSFT/NVDA only                (1)
controls:
  CTL-rand-h{3,5,10}   random-session long entries: per real L-c2c trade, a random session of the same name in
                       the same year, same hold; 200 draws; real cell's percentile reported (3)
  CTL-nonearn-c2c-h{3,5,10}  same c2c > +3 % long rule on non-earnings sessions (>10 sessions from any R) (3)
  CTL-nonearn-gap-h10  same gap > +3 % long rule on non-earnings sessions (1)
total 25 cells. Šidák n = 25 (plus any cell added later, appended here with a reason).

addendum (after the first run, before any further cell): CTL-rand-gap-h10 — the random-session control for the
best cell (L-gap-h10), which the pre-registered controls covered only for the c2c trigger. total 26 cells.
