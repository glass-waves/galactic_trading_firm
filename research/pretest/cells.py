"""pretest cell registry. a cell = one anomaly x instrument cell of research/edge_matrix.md.

fields: id, anomaly, instruments (home first; "A+B" = pooled into one book), variants
(name, rule, optional grid -- first point = the paper's parameters --, optional flag for a version
the intraday-only engine cannot trade), kill_text (pre-registered, copied from the matrix),
verdict_fn(row) -> (pass, why) per variant x instrument, verdict(result) -> (status, text) for the cell.
statuses: pass-pretest (a tradable version clears the bar on one of the cell's instruments), needs-product
(only an overnight / multi-day version clears it), dead."""
import csv
import datetime as dt
import os
import re
import warnings

import numpy as np

from harness import ET, ROOT, YEARS, Order, bars, execute, kill, run_rule

FOUR = "AAPL+AMZN+MSFT+NVDA"
FOUR_NAMES = set(FOUR.split("+"))
# the ~30 other large caps with 1m bars cached (data/bars_iex/*.csv), for the instrument-neighbourhood
# scan on single-stock cells. excludes the index/sector ETFs also in that directory.
OTHER_CAPS = sorted({"AAPL", "ABBV", "ADBE", "AMAT", "AMD", "AMZN", "AVGO", "CAT", "COIN", "COST", "CRM",
                      "CVX", "GS", "HD", "JPM", "LLY", "MA", "META", "MRK", "MSFT", "MU", "NFLX", "NVDA",
                      "ORCL", "PG", "PLTR", "QCOM", "SHOP", "TSLA", "TXN", "UBER", "UNH", "V", "XOM"} - FOUR_NAMES)
ALL34 = "+".join(sorted(FOUR_NAMES | set(OTHER_CAPS)))
INDEX3 = ["SPY", "QQQ", "IWM"]
warnings.filterwarnings("ignore", "Mean of empty slice")   # half days: no half-hour has all names
FOMC = {dt.date.fromisoformat(d) for d in re.findall(r'"(\d{4}-\d{2}-\d{2})"', open(
    f"{ROOT}/crates/indicators/src/custom/event_calendar.rs").read().split("FOMC_DECISION_DAYS")[1].split("];")[0])}


def standard_verdict(years_pos, pf):
    """the paper's parameters (first grid point) must clear the bar; a different grid point may pass
    instead only if leave-one-year-out selection also clears it (P&L > 0, >= years_pos years)."""
    def f(row):
        ok, why = kill(row["primary"], years_pos, pf)
        lo = row.get("loyo")
        if ok or not lo:
            return ok, why
        tail = f"; LOYO {lo['pnl']:+.0f} ({lo['years_pos']}/5)"
        for lab, m in row["grid"].items():
            if kill(m, years_pos, pf)[0] and lo["pnl"] > 0 and lo["years_pos"] >= years_pos:
                return True, f"grid {lab}: {kill(m, years_pos, pf)[1]}{tail}"
        return False, why + tail
    return f


def cell_verdict(res):
    home = res["variants"][0]["instrument"]
    ok = [v for v in res["variants"] if v["pass"]]
    if any(v["tradable"] for v in ok):     # instruments are the matrix cell's pre-registered set
        v = next(v for v in ok if v["tradable"])
        note = "" if v["instrument"] == home else f" (home {home} fails)"
        return "pass-pretest", f"{v['variant']} on {v['instrument']}: {v['why']}{note} -> engine study worth it"
    if any(not v["tradable"] for v in ok):
        v = next(v for v in ok if not v["tradable"])
        return "needs-product", f"only {v['variant']} ({v['flag']}) on {v['instrument']} clears the bar: {v['why']}"
    best = max((v for v in res["variants"] if v["tradable"] and v["instrument"] == home), key=lambda v: v["primary"]["pnl"])
    extra = f" (other instruments/variants pass: {', '.join(v['variant'] + '@' + v['instrument'] for v in ok)})" if ok else ""
    return "dead", f"best tradable on {home} = {best['variant']}: {best['primary'].get('bps', 0):+.1f} bps/trade, {best['why']}{extra}"

# ------------------------------------------------------------------ 1. pre-FOMC drift (#9)
def nxt(b, i):
    return b.dates[i + 1] if i + 1 < len(b.dates) else None


def fomc_paper(b, i, p):          # Lucca-Moench: 14:00 the day before -> 14:00 (pre-release) on the day
    return [Order(i, 270, 1, i + 1, 270)] if nxt(b, i) in FOMC else []


def fomc_day_am(b, i, p):         # tradable: long 09:30 -> 14:00 on the decision day
    return [Order(i, 0, 1, i, 270)] if b.dates[i] in FOMC else []


def fomc_prior_session(b, i, p):  # tradable: long the full session before the decision day
    return [Order(i, 0, 1, i, 390)] if nxt(b, i) in FOMC else []

# ------------------------------------------------------------------ 2. turn of month (#17)
def tom_day(b, i):
    """-1 = last session of the month, else n = n-th session of the month (calendar-known)."""
    if i + 1 < len(b.dates) and b.dates[i + 1].month != b.dates[i].month:
        return -1
    k = 1
    while i - k >= 0 and b.dates[i - k].month == b.dates[i].month:
        k += 1
    return k                      # the cache starts on 2022-01-03, the first session of a month


def tom_paper(b, i, p):           # McConnell-Xu: close of day -2 -> close of day +3 (4 sessions held)
    return [Order(i, 390, 1, i + 4, 390)] if i + 4 < len(b.dates) and tom_day(b, i + 1) == -1 else []


def tom_intraday(b, i, p):        # long open -> close on day -1 and days +1..+after
    d = tom_day(b, i)
    return [Order(i, 0, 1, i, 390)] if d == -1 or 1 <= d <= p["after"] else []

def calendar_control(spec):
    """is a calendar rule better than the same trade on random sessions? spec rows:
    (label, sym, rule, params, control(b, i) -> Order). p = share of 5000 random draws (same n,
    without replacement, from every session's control trade) whose mean net bps >= the rule's."""
    def f():
        out, rng = {}, np.random.default_rng(0)
        for label, sym, rule, p, ctrl in spec:
            b = bars(sym)
            alls = [execute(b, o) for i in range(len(b.dates)) for o in [ctrl(b, i)] if o]
            allbps = np.array([t["bps"] for t in alls if t])
            obs = np.array([t["bps"] for t in run_rule(rule, [sym], p)[0]])
            sims = np.array([rng.choice(allbps, len(obs), replace=False).mean() for _ in range(5000)])
            out[label] = {"all_sessions_bps": round(float(allbps.mean()), 2), "rule_bps": round(float(obs.mean()), 2),
                          "p_random": round(float((sims >= obs.mean()).mean()), 4)}
        return out
    return f


def oc(t_out, days=0, t_in=0):
    return lambda b, i: Order(i, t_in, 1, i + days, t_out) if i + days < len(b.dates) else None

# ------------------------------------------------------------------ 3. HKS half-hour periodicity (#6)
_HH = {}
def halfhours(b):
    """R[i, h] = return of half-hour h (09:30+30h) traded open->close; NaN if a half has no bars."""
    if b.sym not in _HH:
        R = np.full((len(b.dates), 13), np.nan)
        for i in range(len(b.dates)):
            for h in range(13):
                if b.has[i, 30 * h:30 * h + 30].any():
                    R[i, h] = b.exit_px(i, 30 * h + 30) / b.entry_px(i, 30 * h)[0] - 1
        _HH[b.sym] = R
    return _HH[b.sym]


def hks_signal(R, i, h, look=40):
    past = R[max(0, i - look):i, h]
    past = past[~np.isnan(past)]
    if i < look or len(past) < 30:
        return 0.0, 0.0
    m, sd = past.mean(), past.std(ddof=1)
    return m, (m / (sd / np.sqrt(len(past))) if sd > 0 else 0.0)


def hks_trade(b, i, p):           # trade each half-hour in the sign of its 40-session same-clock mean
    R, out = halfhours(b), []
    for h in p.get("hours", range(13)):
        m, t = hks_signal(R, i, h)
        if m != 0 and abs(t) >= p["t"] and not np.isnan(R[i, h]):
            out.append(Order(i, 30 * h, int(np.sign(m)), i, 30 * h + 30))
    return out


def hks_open_close(b, i, p):
    return hks_trade(b, i, dict(p, hours=(0, 12)))


def hks_extra():
    """predictive statistics: same-clock lag-k correlation (pooled, z-scored per name x half-hour),
    Fama-MacBeth cross-sectional slope over the 4 names, other-clock placebo, the 40-day signal's IC,
    and the filter test on the live v18 book's trades (does agreeing with the HKS sign help?)."""
    Rs = {s: halfhours(bars(s)) for s in FOUR.split("+")}
    n = min(len(R) for R in Rs.values())
    assert all(bars(s).dates[:n] == bars("AAPL").dates[:n] for s in Rs)
    Z = {s: (R[:n] - np.nanmean(R[:n], 0)) / np.nanstd(R[:n], 0) for s, R in Rs.items()}
    out = {"lags": {}}
    for k in range(1, 6):
        x = np.concatenate([Z[s][k:].ravel() for s in Z]); y = np.concatenate([Z[s][:-k].ravel() for s in Z])
        ok = ~np.isnan(x) & ~np.isnan(y)
        c = float(np.corrcoef(x[ok], y[ok])[0, 1])
        xp = np.concatenate([Z[s][k:, 1:].ravel() for s in Z]); yp = np.concatenate([Z[s][:-k, :-1].ravel() for s in Z])
        okp = ~np.isnan(xp) & ~np.isnan(yp)
        A = np.stack([Rs[s][:n] for s in Z])                       # names x days x halves
        cur, lag = A[:, k:] - np.nanmean(A[:, k:], 0), A[:, :-k] - np.nanmean(A[:, :-k], 0)
        num, den = np.nansum(cur * lag, 0), np.nansum(lag * lag, 0)
        g = (num / np.where(den > 0, den, np.nan)).ravel(); g = g[~np.isnan(g)]
        out["lags"][k] = {"corr": round(c, 4), "t": round(c * np.sqrt(ok.sum()), 2), "r2": round(c * c, 6),
                          "placebo_corr": round(float(np.corrcoef(xp[okp], yp[okp])[0, 1]), 4),
                          "fm_gamma": round(float(g.mean()), 4), "fm_t": round(float(g.mean() / g.std() * np.sqrt(len(g))), 2)}
    sig, ret = [], []
    for s, R in Rs.items():
        for i in range(40, len(R)):
            for h in range(13):
                m, _ = hks_signal(R, i, h)
                if m != 0 and not np.isnan(R[i, h]):
                    sig.append(m); ret.append(R[i, h])
    sig, ret = np.array(sig), np.array(ret)
    out["ic40"] = round(float(np.corrcoef(sig, ret)[0, 1]), 4)
    out["gross_bps_signed"] = round(float(np.mean(np.sign(sig) * ret) * 1e4), 3)
    # filter test on the live v18 book (data/iex_v18_<year>_trades.csv, engine replay at 36 % sizing)
    agree, disagree = [], []
    for y in YEARS:
        for r in csv.DictReader(open(f"{ROOT}/data/iex_v18_{y}_trades.csv")):
            if r["row_type"] != "trade" or r["ticker"] not in Rs:
                continue
            t = dt.datetime.fromisoformat(r["entry_time"].replace("Z", "+00:00")).astimezone(ET)
            b = bars(r["ticker"]); i = b.index.get(t.date())
            h = (t.hour * 60 + t.minute - 570) // 30
            if i is None or not 0 <= h < 13:
                continue
            m, _ = hks_signal(Rs[r["ticker"]], i, h)
            side = 1 if r["direction"].lower().startswith("l") else -1
            (agree if m * side > 0 else disagree).append((y, float(r["pnl"])))
    def s(v):
        p = [x for _, x in v]
        return {"n": len(p), "pnl": round(sum(p), 1), "mean": round(float(np.mean(p)) if p else 0, 2),
                "per_year": {y: round(sum(x for yy, x in v if yy == y), 1) for y in YEARS}}
    out["v18_filter"] = {"agree": s(agree), "disagree": s(disagree)}
    return out

# ------------------------------------------------------------------ 4. Zarattini-Aziz ORB (#1)
def orb(b, i, p):
    """first n-minute candle up -> long at the next bar open, stop at its low; down -> short, stop at
    its high; doji -> no trade. target = 10R (paper), else liquidate at the close. one trade/day."""
    n = p["or"]
    if not b.has[i, :n].all():
        return []
    o, c, hi, lo = b.o[i, 0], b.c[i, n - 1], b.h[i, :n].max(), b.l[i, :n].min()
    if c == o:
        return []
    side, stop = (1, lo) if c > o else (-1, hi)
    e = b.entry_px(i, n)[0]
    tgt = e + side * p["R"] * abs(e - stop) if p.get("R") else None
    return [Order(i, n, side, i, 390, stop, tgt)]

# ------------------------------------------------------------------ 5. earnings-day gap reversal (#15)
def reaction_days(sym):
    """8-K item 2.02 filing dates (both repo lists, where they exist -- 4 of the 34-stock scan
    universe have no earnings file, e.g. COIN/PLTR/SHOP/UBER, and are treated as having no
    exclusion, same as the index ETFs). all four home names report after the close, so the
    reaction session is the next session. NVDA 2022-08-08 is a pre-market preannouncement, not the
    scheduled report (that is 2022-08-24) -- dropped."""
    b, out = bars(sym), set()
    files = [f for f in (f"{ROOT}/research/swing/earnings/{sym}.txt", f"{ROOT}/research/entries/data/earnings_{sym}.txt")
             if os.path.exists(f)]
    for d in {dt.date.fromisoformat(x) for f in files for x in open(f).read().split()} - {dt.date(2022, 8, 8)}:
        i = next((k for k, x in enumerate(b.dates) if x > d), None)
        if i is not None and d >= b.dates[0]:
            out.add(b.dates[i])
    return out


_EARN = {}
def earn_gap(b, i, p):
    if b.sym not in _EARN:
        _EARN[b.sym] = reaction_days(b.sym)
    if i < 1 or b.dates[i] not in _EARN[b.sym]:
        return []
    gap = b.session_open(i) / b.session_close(i - 1) - 1
    if gap == 0:
        return []
    return [Order(i, 0, int(np.sign(gap)) * (-1 if p["mode"] == "fade" else 1), i, p["exit"])]

# ------------------------------------------------------------------ 6. size-dependent gap fade/fill (#16)
def gap_fade_fill(b, i, p):
    """|gap| < thresh -> fade (small/no-news gaps mean-revert); |gap| >= thresh -> continue (large,
    news-driven gaps keep going -- the QQQ >2% continuation evidence in the catalog). excludes
    earnings reaction days on the four mega-caps (no earnings calendar for SPY/QQQ, so no exclusion
    needed there)."""
    if i < 1:
        return []
    if b.sym in FOUR_NAMES:
        if b.sym not in _EARN:
            _EARN[b.sym] = reaction_days(b.sym)
        if b.dates[i] in _EARN[b.sym]:
            return []
    gap = b.session_open(i) / b.session_close(i - 1) - 1
    if not np.isfinite(gap) or gap == 0:
        return []
    side = np.sign(gap) if abs(gap) >= p["thresh"] else -np.sign(gap)
    return [Order(i, 0, int(side), i, p["exit"])]

# ------------------------------------------------------------------ 7. overnight-return decile lean (#7)
_ON = {}
def overnight_rets(b):
    """close(i-1) -> open(i), one value per session (NaN for the first session or a missing bar)."""
    if b.sym not in _ON:
        r = np.full(len(b.dates), np.nan)
        for i in range(1, len(b.dates)):
            o, c = b.session_open(i), b.session_close(i - 1)
            if np.isfinite(o) and np.isfinite(c):
                r[i] = o / c - 1
        _ON[b.sym] = r
    return _ON[b.sym]


def overnight_decile_lean(b, i, p):
    """Lou-Polk-Skouras cross-predictability, signal-only: yesterday's overnight return's percentile
    rank in a trailing window sets today's open->close lean. an overnight-winner day (top decile)
    predicts an intraday loser next -> short lean; an overnight-loser day (bottom decile) -> long
    lean. no position is carried overnight -- the signal is read off yesterday's already-closed
    overnight return, today's trade is open->close only."""
    R = overnight_rets(b)
    if i < 2 or np.isnan(R[i - 1]):
        return []
    w = p.get("window", 60)
    hist = R[max(1, i - 1 - w):i - 1]
    hist = hist[~np.isnan(hist)]
    if len(hist) < 20:
        return []
    rank = (hist < R[i - 1]).mean()
    dec = p.get("decile", 0.1)
    if rank >= 1 - dec:
        side = -1
    elif rank <= dec:
        side = 1
    else:
        return []
    return [Order(i, 0, side, i, 390)]

# ------------------------------------------------------------------ 8. hedging-demand last-30-min momentum (#4)
_RR = {}
def session_range_proxy(b, i, t0, t1):
    """realized-range proxy for dealer hedging flow we don't have the OI data for: (high-low)/price
    over [t0, t1) minutes since the open. a bigger realized range stands in for a bigger hedging
    flow that day (Baltussen-Da-Lammers-Martens use order/hedging flow directly; we only have bars)."""
    if not b.has[i, t0:t1].any():
        return np.nan
    h = np.where(b.has[i, t0:t1], b.h[i, t0:t1], -np.inf)
    l = np.where(b.has[i, t0:t1], b.l[i, t0:t1], np.inf)
    p0 = b.entry_px(i, t0)[0]
    return (np.nanmax(h) - np.nanmin(l)) / p0 if np.isfinite(p0) and p0 else np.nan


def range_hist(b, t0, t1):
    key = (b.sym, t0, t1)
    if key not in _RR:
        _RR[key] = np.array([session_range_proxy(b, i, t0, t1) for i in range(len(b.dates))])
    return _RR[key]


def hedging_momentum(b, i, p):
    """last-N-min momentum (Baltussen et al., paper N=30): trade the sign of the 09:30->(390-hold)
    return in the last `hold` minutes, gated on the day's realized range so far being above its
    trailing-window percentile (the hedging-demand proxy). gate=None trades every day -- the
    plain-momentum comparison (anomaly #3, already dead) that isolates what the gate adds."""
    hold = p.get("hold", 30)
    t = 390 - hold
    if not b.full(i) or not b.has[i, :t].any():
        return []
    mom = b.exit_px(i, t) / b.session_open(i) - 1
    if not np.isfinite(mom) or mom == 0:
        return []
    if p.get("gate") is not None:
        RR, w = range_hist(b, 0, t), p.get("window", 60)
        if i < w or np.isnan(RR[i]):
            return []
        hist = RR[max(0, i - w):i]
        hist = hist[~np.isnan(hist)]
        if len(hist) < 20 or RR[i] < np.nanpercentile(hist, p["gate"]):
            return []
    return [Order(i, t, int(np.sign(mom)), i, 390)]

# ------------------------------------------------------------- 9/10. FOMC / monthly-OpEx range compression (#10, #19)
# time-of-day neighbourhood around the task's 10:30-14:00 window: 1h earlier start, 30min later end.
WINDOWS = {"10:30-14:00": (60, 270), "10:00-14:00": (30, 270), "10:30-14:30": (60, 300)}


def third_friday(year, month):
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(4 - d.weekday()) % 7)
    return d + dt.timedelta(days=14)


OPEX_DAYS = {third_friday(y, m) for y in range(2021, 2028) for m in range(1, 13)}


def no_trade(b, i, p):
    return []


def compression_stats(is_event, syms=INDEX3, windows=WINDOWS):
    """Welch-style comparison of the realized-range proxy on event days vs all other full sessions
    (half days excluded from both groups) across every (instrument x time-of-day window) cell."""
    def f():
        out = {}
        for sym in syms:
            b = bars(sym)
            out[sym] = {}
            for wlabel, (t0, t1) in windows.items():
                ev, ot = [], []
                for i in range(len(b.dates)):
                    if not b.full(i):
                        continue
                    rr = session_range_proxy(b, i, t0, t1)
                    if np.isnan(rr):
                        continue
                    (ev if is_event(b.dates[i]) else ot).append(rr)
                ev, ot = np.array(ev), np.array(ot)
                if len(ev) < 5 or len(ot) < 5:
                    out[sym][wlabel] = {"n_event": len(ev), "n_other": len(ot), "z": 0.0, "compression_pct": 0.0}
                    continue
                me, mo = float(ev.mean()), float(ot.mean())
                se = float(np.sqrt(ev.var(ddof=1) / len(ev) + ot.var(ddof=1) / len(ot)))
                out[sym][wlabel] = {"n_event": len(ev), "n_other": len(ot), "event_range_pct": round(me * 100, 3),
                                     "other_range_pct": round(mo * 100, 3), "compression_pct": round((mo - me) / mo * 100, 1),
                                     "z": round((me - mo) / se, 2) if se > 0 else 0.0}
        return out
    return f


def regime_verdict(z_bar, pct_bar, action):
    """pre-registered: a regime 'passes' (worth gating an existing window on) only if some
    (instrument x time-of-day window) cell's realized range is >= pct_bar % tighter than non-event
    sessions at |z| >= z_bar; otherwise it is dead -- discarded as a filter candidate, not a P&L
    verdict. scans every instrument x window cell and reports the number scanned, the best cell,
    and whether any other cell is within half the bar (a 'near miss' worth flagging)."""
    def f(res):
        ex = res["extra"]
        cells = [(s, w, d) for s, ws in ex.items() for w, d in ws.items()]
        n = len(cells)
        hit = [(s, w, d) for s, w, d in cells if d.get("n_event", 0) >= 5 and d["z"] <= -z_bar and d["compression_pct"] >= pct_bar]
        best = max(cells, key=lambda t: abs(t[2].get("z", 0)))
        near = [(s, w, d) for s, w, d in cells if (s, w, d) not in hit and d.get("n_event", 0) >= 5
                and d["z"] <= -z_bar / 2 and d["compression_pct"] >= pct_bar / 2]
        near_txt = f"; near-miss: {near[0][0]} {near[0][1]} z={near[0][2]['z']}, {near[0][2]['compression_pct']}%" if near and not hit else ""
        if hit:
            s, w, d = hit[0]
            return "pass-pretest", (f"{n} cells scanned ({len(ex)} instruments x {len(WINDOWS)} windows); "
                                     f"{s} {w} compressed {d['compression_pct']}% vs non-event sessions "
                                     f"(z={d['z']}, n={d['n_event']}) -> measurable, worth gating {action}")
        s, w, d = best
        return "dead", (f"{n} cells scanned ({len(ex)} instruments x {len(WINDOWS)} windows); "
                         f"no cell clears |z|>={z_bar} and {pct_bar}% compression "
                         f"(best {s} {w}: z={d.get('z')}, {d.get('compression_pct')}%){near_txt} -> discard as a regime gate")
    return f

# ------------------------------------------------------------------ 11. turn-of-month day-of-cycle neighbourhood (#17, ideate 2026-10-13)
def tom_day_k(b, i, p):           # long open -> close on the k-th session of the new month only
    return [Order(i, 0, 1, i, 390)] if tom_day(b, i) == p["k"] else []

# ------------------------------------------------------------------ 12. VWAP intraday mean reversion, STOCK class (#22, ideate 2026-10-13)
_RNG = {}
def trailing_range(b, i, look=20):
    """mean over the prior `look` sessions of (high-low)/open -- a per-name volatility scale known at session i's open."""
    if b.sym not in _RNG:
        r = np.full(len(b.dates), np.nan)
        for k in range(len(b.dates)):
            if b.has[k].any():
                r[k] = (np.nanmax(b.h[k]) - np.nanmin(b.l[k])) / b.session_open(k)
        _RNG[b.sym] = r
    past = _RNG[b.sym][max(0, i - look):i]
    past = past[np.isfinite(past)]
    return past.mean() if len(past) >= look // 2 else np.nan


def vwap_fade(b, i, p):
    """at minute p['t'] fade the stretch from session VWAP (typical-price x volume, bars so far) once it exceeds
    p['z'] x the name's trailing 20-session mean daily range; exit p['hold'] minutes later. no stop, no VWAP target."""
    t = p["t"]
    if i < 20 or not b.full(i):
        return []
    v = np.nan_to_num(b.v[i, :t])
    if v.sum() <= 0:
        return []
    tp = np.nan_to_num((b.h[i, :t] + b.l[i, :t] + b.c[i, :t]) / 3)
    vwap = (tp * v).sum() / v.sum()
    px, rng = b.exit_px(i, t), trailing_range(b, i)
    if not (np.isfinite(px) and np.isfinite(rng) and rng > 0 and vwap > 0):
        return []
    dev = px / vwap - 1
    if abs(dev) < p["z"] * rng:
        return []
    return [Order(i, t, int(-np.sign(dev)), i, t + p["hold"])]

def letf_close_momentum(b, i, p):
    """LETF close-rebalancing proxy (Cheng-Madhavan 2009; Shum-Hejazi-Haryanto-Rodier 2016): leveraged-ETF
    rebalancing demand scales with the square of the day's move, so on large-move days trade the sign of the
    09:30->(390-hold) return in the last `hold` minutes. p['thresh'] = minimum |return so far|."""
    hold = p.get("hold", 30)
    t = 390 - hold
    if not b.full(i) or not b.has[i, :t].any():
        return []
    mom = b.exit_px(i, t) / b.session_open(i) - 1
    if not np.isfinite(mom) or abs(mom) < p["thresh"]:
        return []
    return [Order(i, t, int(np.sign(mom)), i, 390)]

# ------------------------------------------------------------------ registry
K45 = "net positive in >= 4/5 years and PF > 1.3 (3 bps + $0.005/sh per leg, 36 % of $10k)"
CELLS = [
    {"id": "c01_pre_fomc", "anomaly": "#9 pre-FOMC drift (Lucca-Moench 2015)", "instruments": ["SPY", "QQQ"],
     "kill_text": K45 + "; expected ~8 trades/yr",
     "variants": [
         {"name": "paper 14:00(d-1)->14:00(d)", "rule": fomc_paper, "flag": "overnight: needs a new product"},
         {"name": "FOMC day 09:30->14:00", "rule": fomc_day_am},
         {"name": "prior session open->close", "rule": fomc_prior_session}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict,
     "extra": calendar_control([(f"{v} {s}", s, r, {}, c) for s in ("SPY", "QQQ") for v, r, c in (
         ("paper", fomc_paper, oc(270, 1, 270)), ("FOMC day 09:30->14:00", fomc_day_am, oc(270)),
         ("prior session", fomc_prior_session, oc(390)))])},
    {"id": "c02_turn_of_month", "anomaly": "#17 turn-of-month (Ariel 1987; McConnell-Xu 2008)", "instruments": ["SPY", "QQQ"],
     "kill_text": K45 + "; expected ~12 events/yr",
     "variants": [
         {"name": "paper close(d-2)->close(d+3)", "rule": tom_paper, "flag": "multi-day hold: needs a new product"},
         {"name": "intraday open->close d-1,d+1..+N", "rule": tom_intraday, "grid": [{"after": 3}, {"after": 1}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict,
     "extra": calendar_control([(f"{v} {s}", s, r, p, c) for s in ("SPY", "QQQ") for v, r, p, c in (
         ("paper", tom_paper, {}, oc(390, 4, 390)), ("intraday after=3", tom_intraday, {"after": 3}, oc(390)))])},
    {"id": "c03_hks_halfhour", "anomaly": "#6 HKS same-clock half-hour periodicity (Heston-Korajczyk-Sadka 2010)",
     "instruments": [FOUR],
     "kill_text": "trade version net bps/half-hour must clear 3 bps + $0.005/leg: " + K45 +
                  "; as a filter: the agree-subset of the live v18 trades must beat the disagree-subset",
     "variants": [
         {"name": "all 13 half-hours, sign of 40d same-clock mean", "rule": hks_trade, "grid": [{"t": 0}, {"t": 1}, {"t": 2}]},
         {"name": "first+last half-hour only", "rule": hks_open_close, "grid": [{"t": 0}, {"t": 1}, {"t": 2}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict, "extra": hks_extra},
    {"id": "c04_orb5_qqq", "anomaly": "#1 Zarattini-Aziz 5-min opening-range breakout", "instruments": ["QQQ", "SPY"],
     "kill_text": K45 + " (same bar as the index_momentum study)",
     "variants": [{"name": "OR candle direction, stop other side, 10R target or close", "rule": orb,
                   "grid": [{"or": 5, "R": 10}, {"or": 15, "R": 10}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict},
    {"id": "c05_earnings_gap", "anomaly": "#15 earnings-day gap reversal (Ben-Rephael), intraday adaptation",
     "instruments": [FOUR],
     "kill_text": "net positive in >= 3/5 years and PF > 1.3 (thin sample; same bar research/earnings used)",
     "variants": [
         {"name": "fade the gap from the open", "rule": earn_gap, "grid": [{"mode": "fade", "exit": 120}, {"mode": "fade", "exit": 390}]},
         {"name": "continue the gap from the open", "rule": earn_gap, "grid": [{"mode": "cont", "exit": 120}, {"mode": "cont", "exit": 390}]}],
     "verdict_fn": standard_verdict(3, 1.3), "verdict": cell_verdict},
    {"id": "c06_gap_fade_fill", "anomaly": "#16 gap fade/fill, size-dependent (practitioner-tier sourcing)",
     "instruments": [FOUR, "SPY", "QQQ", "IWM", ALL34],
     "kill_text": K45 + " -- low prior given the practitioner-only sourcing, so the bar is strict; "
                  "expected ~30-50 trades/yr/name (any gap >= 1%); earnings reaction days excluded where we have "
                  "an earnings calendar. pre-registered neighbourhood: threshold in {1,1.5,2}%, exit in "
                  "{10:30,11:30,close}, instruments = home (4 names) + SPY/QQQ + IWM + the other ~30 large caps",
     "variants": [
         {"name": "fade/continue, exit 10:30", "rule": gap_fade_fill,
          "grid": [{"thresh": 0.02, "exit": 60}, {"thresh": 0.015, "exit": 60}, {"thresh": 0.01, "exit": 60}]},
         {"name": "fade/continue, exit 11:30", "rule": gap_fade_fill,
          "grid": [{"thresh": 0.02, "exit": 120}, {"thresh": 0.015, "exit": 120}, {"thresh": 0.01, "exit": 120}]},
         {"name": "fade/continue, exit close", "rule": gap_fade_fill,
          "grid": [{"thresh": 0.02, "exit": 390}, {"thresh": 0.015, "exit": 390}, {"thresh": 0.01, "exit": 390}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict},
    {"id": "c07_overnight_decile", "anomaly": "#7 overnight-return decile as an intraday lean (Lou-Polk-Skouras), signal-only",
     "instruments": [FOUR, ALL34],
     "kill_text": "next-session intraday alpha must be net positive in >= 4/5 years and PF > 1.3; discard if not "
                  "cleanly separable from PEAD (#14). expected signal frequency: daily. pre-registered "
                  "neighbourhood: trailing window in {20,60,120} sessions, cut in {5,10,20}% (decile/ventile/quintile), "
                  "instruments = home (4 names) + the other ~30 large caps",
     "variants": [
         {"name": "top/bottom 5% (ventile) lean, trailing window", "rule": overnight_decile_lean,
          "grid": [{"window": 60, "decile": 0.05}, {"window": 20, "decile": 0.05}, {"window": 120, "decile": 0.05}]},
         {"name": "top/bottom decile lean, trailing window", "rule": overnight_decile_lean,
          "grid": [{"window": 60, "decile": 0.1}, {"window": 20, "decile": 0.1}, {"window": 120, "decile": 0.1}]},
         {"name": "top/bottom quintile lean (wider), trailing window", "rule": overnight_decile_lean,
          "grid": [{"window": 60, "decile": 0.2}, {"window": 20, "decile": 0.2}, {"window": 120, "decile": 0.2}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict},
    {"id": "c08_hedging_momentum", "anomaly": "#4 hedging-demand last-30-min momentum (Baltussen-Da-Lammers-Martens), realized-range proxy",
     "instruments": INDEX3,
     "kill_text": K45 + "; discard without an options-data upgrade if the realized-range proxy does not beat "
                  "plain last-N-min momentum (#3, already dead). proxy: (high-low)/open over 09:30->(390-hold). "
                  "pre-registered neighbourhood: gate percentile in {50,60,70}, holding window in {20,30,45} min, "
                  "instruments SPY+QQQ+IWM",
     "variants": [
         {"name": "gated on realized-range proxy (trailing percentile), hold=30 (paper)", "rule": hedging_momentum,
          "grid": [{"gate": 50, "window": 60, "hold": 30}, {"gate": 60, "window": 60, "hold": 30}, {"gate": 70, "window": 60, "hold": 30}]},
         {"name": "ungated (plain momentum, #3 comparison), holding-window neighbourhood", "rule": hedging_momentum,
          "grid": [{"gate": None, "hold": 30}, {"gate": None, "hold": 20}, {"gate": None, "hold": 45}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict},
    {"id": "c09_fomc_compression", "anomaly": "#10 FOMC-day intraday range compression 10:30-14:00 (crude realized-range proxy, regime filter)",
     "instruments": INDEX3,
     "kill_text": "regime-filter candidate, not a standalone trade: realized range 10:30-14:00 ET must be "
                  "measurably tighter on FOMC days than other full sessions (>= 10% compression, Welch z <= -2) "
                  "to be worth gating an existing window on; otherwise discard. 38 FOMC days in-sample. "
                  "pre-registered neighbourhood: time-of-day window in {10:00-14:00, 10:30-14:00, 10:30-14:30}, "
                  "instruments SPY+QQQ+IWM",
     "variants": [{"name": "no-trade regime probe (diagnostics only, see extra)", "rule": no_trade,
                   "flag": "diagnostic only, not a trade"}],
     "verdict_fn": lambda row: (False, "diagnostic only -- see cell verdict / extra"),
     "verdict": regime_verdict(2.0, 10.0, "the FOMC-day windows in c01_pre_fomc"),
     "extra": compression_stats(lambda d: d in FOMC)},
    {"id": "c10_opex_compression", "anomaly": "#19 0DTE/gamma pinning via days-to-monthly-OpEx 10:30-14:00 (crude proxy, no options data, regime filter)",
     "instruments": INDEX3,
     "kill_text": "same regime-filter bar as c09_fomc_compression: realized range 10:30-14:00 ET on the monthly "
                  "OpEx session (3rd Friday) must be measurably tighter than other full sessions (>= 10% "
                  "compression, Welch z <= -2) to be worth building; otherwise discard without options data. "
                  "pre-registered neighbourhood: time-of-day window in {10:00-14:00, 10:30-14:00, 10:30-14:30}, "
                  "instruments SPY+QQQ+IWM",
     "variants": [{"name": "no-trade regime probe (diagnostics only, see extra)", "rule": no_trade,
                   "flag": "diagnostic only, not a trade"}],
     "verdict_fn": lambda row: (False, "diagnostic only -- see cell verdict / extra"),
     "verdict": regime_verdict(2.0, 10.0, "an existing SPY/QQQ window on OpEx day"),
     "extra": compression_stats(lambda d: d in OPEX_DAYS)},
    {"id": "c11_tom_day_of_cycle", "anomaly": "#17 turn-of-month day-of-cycle neighbourhood (round 1b day +2 discovery; Ariel, McConnell-Xu)",
     "instruments": ["QQQ", "SPY", "IWM", "XLK", "SMH"],
     "kill_text": K45 + " on the primary point (day +2 open->close); pre-registered neighbourhood: day-of-month k in {2,1,3}, "
                  "instruments = home QQQ/SPY + IWM + tech sector ETFs XLK/SMH (nearby instruments, not tuned on). "
                  "round 1b found day +2 post hoc, so this cell is its out-of-grid check: pass additionally requires the "
                  "random-session control (extra, 5000 draws) p < 0.05 on the instrument that passes -- read it before "
                  "any engine study. expected ~12 trades/yr/instrument",
     "variants": [{"name": "long open->close on session k of the month", "rule": tom_day_k,
                   "grid": [{"k": 2}, {"k": 1}, {"k": 3}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict,
     "extra": calendar_control([(f"k=2 {s}", s, tom_day_k, {"k": 2}, oc(390)) for s in ("QQQ", "SPY", "IWM", "XLK", "SMH")])},
    {"id": "c12_vwap_reversion_stock", "anomaly": "#22 VWAP intraday mean reversion, STOCK class (folklore, no rigorous source; matrix home never tested pooled)",
     "instruments": [ALL34, FOUR],
     "kill_text": K45 + " -- strict: practitioner-only sourcing and the 2026-09-27 mega-cap VWAP-short retest failed. "
                  "rule: at entry minute t fade the stretch of price from session VWAP when |dev| >= z x trailing 20-session "
                  "mean daily range, time exit after `hold` min. pre-registered neighbourhood: z in {0.75,0.5,1.0}, "
                  "(t,hold) in {(11:00,60),(12:30,60),(11:00,120)}, instruments = 34-name pool + the 4 mega-caps. "
                  "verdict is on the pooled 34-name book; ex-top3 and the year count must show it is not one name or one year",
     "variants": [
         {"name": "fade VWAP stretch, enter 11:00 hold 60", "rule": vwap_fade,
          "grid": [{"t": 90, "hold": 60, "z": 0.75}, {"t": 90, "hold": 60, "z": 0.5}, {"t": 90, "hold": 60, "z": 1.0}]},
         {"name": "fade VWAP stretch, enter 12:30 hold 60", "rule": vwap_fade,
          "grid": [{"t": 180, "hold": 60, "z": 0.75}, {"t": 180, "hold": 60, "z": 0.5}, {"t": 180, "hold": 60, "z": 1.0}]},
         {"name": "fade VWAP stretch, enter 11:00 hold 120", "rule": vwap_fade,
          "grid": [{"t": 90, "hold": 120, "z": 0.75}, {"t": 90, "hold": 120, "z": 0.5}, {"t": 90, "hold": 120, "z": 1.0}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict},
    {"id": "c13_letf_close_momentum", "anomaly": "#12 LETF close-rebalancing flow, large-move-day last-N-min momentum (return-magnitude proxy; dealer-gamma leg excluded, needs options OI)",
     "instruments": ["SPY", "QQQ", "IWM", "XLK"],
     "kill_text": K45 + "; expected ~15-40 trades/yr/instrument at the 1-2 % thresholds. rule: if |09:30->(390-hold) return| >= thresh, "
                  "trade its sign for the last `hold` minutes. pre-registered neighbourhood: thresh in {1.0, 1.5, 2.0} %, "
                  "hold in {30, 15} min, instruments = SPY/QQQ/IWM + XLK (no leveraged-ETF bars in the cache). c08 found "
                  "plain last-30-min momentum has no gross edge, so pass additionally requires the large-move subset to "
                  "beat the c08 ungated rows on the same instrument; otherwise discard (the LETF effect is a magnitude "
                  "effect, so a gross edge appearing only at the larger thresholds is the signature, not a fluke).",
     "variants": [
         {"name": "large-move last-30-min momentum", "rule": letf_close_momentum,
          "grid": [{"thresh": 0.01, "hold": 30}, {"thresh": 0.015, "hold": 30}, {"thresh": 0.02, "hold": 30}]},
         {"name": "large-move last-15-min momentum", "rule": letf_close_momentum,
          "grid": [{"thresh": 0.01, "hold": 15}, {"thresh": 0.015, "hold": 15}, {"thresh": 0.02, "hold": 15}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict},
]

# ------------------------------------------------------------------ 14. VWAP-fade afternoon neighbourhood (#22, RQ-10, 2026-10-23)
# PRE-REGISTRATION (written before the first run): c12's rule unchanged (fade the stretch of price from
# session VWAP when |close/VWAP - 1| >= z x the name's trailing 20-session mean daily range -- c12's
# volatility scale, kept so this is c12's neighbourhood -- exit `hold` minutes later or at the close),
# around c12's only net-positive region (enter 12:30): t in {180, 150, 210} min after 09:30 x hold in
# {60, 45, 90} x z in {0.75, 1.0, 1.25} = 27 points x {4 home names, c12's 34-name pool} = 54 cells.
# Kill: net positive in >= 4/5 years and PF > 1.3. Verdict: README standard (dead / sub-cost / decayed /
# fragile / pass) on the best point. Control: the best point's mean bps vs 5000 random same-size draws
# from the same-clock fade with no stretch condition (z=0) on the same names -- is the stretch informative?
def vwap_fade_to_close(b, i, p):
    return vwap_fade(b, i, dict(p, hold=min(p["hold"], 390 - p["t"])))


def c14_verdict(res):
    from cells_round1b import classify, concentration, pick_best, random_control
    rows = {f"{v['instrument'] if v['instrument'] == FOUR else 'pool34'}:{lab}": v
            for v in res["variants"] for lab in v["grid"]}
    pts = {k: v["grid"][k.split(":", 1)[1]] for k, v in rows.items()}
    key, best, cleared = pick_best(pts)
    inst, lab = key.split(":", 1)
    syms = (FOUR if inst == FOUR else ALL34).split("+")
    p = {k: float(x) if "." in x else int(x) for k, x in (kv.split("=") for kv in lab.split(","))}
    obs, _ = run_rule(vwap_fade_to_close, syms, p)
    pool, _ = run_rule(vwap_fade_to_close, syms, dict(p, z=0.0))
    conc = concentration(obs)
    res["cells_scanned"], res["best_label"], res["best"] = len(pts), key, best
    res["random_session_control"] = random_control([t["bps"] for t in pool], [t["bps"] for t in obs])
    res["concentration"] = conc
    status, why = classify(list(pts.values()), best, cleared, conc=conc)
    # README: a non-primary grid point passes only if LOYO over its variant's grid also clears the bar
    row, lo = rows[key], rows[key].get("loyo") or {}
    n_clear = sum(kill(m, 4, 1.3)[0] for m in pts.values())
    if status == "pass" and lab != next(iter(row["grid"])) and not (lo.get("pnl", 0) > 0 and lo.get("years_pos", 0) >= 4):
        status, why = "fragile", (f"clears in-sample but is a grid pick: LOYO over its variant {lo.get('pnl', 0):+.0f} "
                                  f"({lo.get('years_pos')}/5), {n_clear} of {len(pts)} cells clear the bar")
    ctrl = res["random_session_control"]
    return status, (f"{len(pts)} cells; best {key}: n={best['n']}, net {best.get('bps', 0):+.1f} / gross "
                    f"{best.get('gross_bps', 0):+.1f} bps, PF {best['pf']:.2f}, {best['years_pos']}/5 yrs; {why}; "
                    f"z=0 control p={ctrl.get('p_random')}")


C14_GRID = [{"hold": h, "z": z} for h in (60, 45, 90) for z in (0.75, 1.0, 1.25)]
CELLS.append(
    {"id": "c14_vwap_fade_pm", "anomaly": "#22 VWAP intraday mean reversion, STOCK class: afternoon neighbourhood of c12 (RQ-10)",
     "instruments": [FOUR, ALL34],
     "kill_text": K45 + " -- c12 (dead) had net-positive points at enter 12:30 (pool z=1.0 PF 1.46 3/5; 4 names z=0.75 PF 1.75 3/5). "
                  "pre-registered neighbourhood: t in {12:30, 12:00, 13:00} x hold in {60, 45, 90} min (or to the close) x "
                  "z in {0.75, 1.0, 1.25} x trailing 20-session mean daily range, instruments = 4 home names + c12's 34-name pool "
                  "(54 cells). verdict = README standard on the best point; z=0 same-clock fade is the random-session control",
     "variants": [{"name": f"fade VWAP stretch, enter {9 + (30 + t) // 60}:{(30 + t) % 60:02d}", "rule": vwap_fade_to_close,
                   "grid": [{"t": t, **g} for g in C14_GRID]} for t in (180, 150, 210)],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": c14_verdict})

# ------------------------------------------------------------------ 15. turn-of-month day +2: window and stock-class neighbourhood (#17, ideate 2026-10-25)
# PRE-REGISTRATION (written before the first run): c11's rule (long on the k-th session of the new month) with the
# intraday holding window varied, on c11's passing home names plus the stock class. windows: open->close (c11's),
# open->12:00 (t 0..150), 12:00->close (t 150..390); k in {2, 3, 1}; instruments = QQQ, SPY, the 4 mega-caps pooled,
# c12's 34-name pool. a sub-window carrying the whole effect says the flow is a morning/afternoon event rather than
# a day-level drift; a stock pool that fails while QQQ/SPY pass says the effect is index-product specific.
def tom_day_k_window(b, i, p):
    return [Order(i, p["t_in"], 1, i, p["t_out"])] if tom_day(b, i) == p["k"] else []


CELLS.append(
    {"id": "c15_tom_day2_window", "anomaly": "#17 turn-of-month day +2: holding-window and stock-class neighbourhood of c11 (Ariel, McConnell-Xu)",
     "instruments": ["QQQ", "SPY", FOUR, ALL34],
     "kill_text": K45 + " on the primary point (k=2, open->close, QQQ -- c11's pass re-stated). pre-registered neighbourhood: "
                  "k in {2, 3, 1} x window in {open->close, open->12:00, 12:00->close}, instruments = QQQ/SPY (home, c11 passed) + "
                  "the 4 mega-caps pooled + c12's 34-name pool (nearby, not tuned on). pass on a non-primary window or on a "
                  "stock pool requires LOYO over the variant's grid to clear too (standard_verdict). read the random-session "
                  "control (extra, 5000 draws, QQQ/SPY open->close) before any engine study. expected ~12 trades/yr/instrument "
                  "(~400/yr pooled stocks)",
     "variants": [{"name": f"long {w} on session k of the month", "rule": tom_day_k_window,
                   "grid": [{"k": k, "t_in": a, "t_out": z} for k in (2, 3, 1)]}
                  for w, a, z in (("open->close", 0, 390), ("open->12:00", 0, 150), ("12:00->close", 150, 390))],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict,
     "extra": calendar_control([(f"k=2 {s} open->close", s, tom_day_k_window, {"k": 2, "t_in": 0, "t_out": 390}, oc(390))
                                for s in ("QQQ", "SPY")])})

# ------------------------------------------------------------------ 16. turn-of-month day +2: quarter-turn stratification and mid-month placebo (#17, ideate 2026-11-01)
# PRE-REGISTRATION (written before the first run): c11/c15 found day +2 open->close on QQQ/SPY/pools. two questions the
# earlier cells cannot answer: (a) is it a calendar-flow effect (pension/quarter-turn rebalancing: should be stronger in
# the first month of a quarter, Jan/Apr/Jul/Oct) or a generic drift of the 2022-26 sample? (b) does a placebo session
# deep in the month (k=10..12, no flow story) show the same return? if the placebo matches day +2, the "edge" is sample drift.
def tom_day_k_months(b, i, p):
    """long open->close on session k of the month, restricted to a month set (None = all months)."""
    if tom_day(b, i) != p["k"]:
        return []
    if p["months"] is not None and b.dates[i].month not in p["months"]:
        return []
    return [Order(i, 0, 1, i, 390)]


QTR_START = (1, 4, 7, 10)
OTHER_MONTHS = (2, 3, 5, 6, 8, 9, 11, 12)

CELLS.append(
    {"id": "c16_tom_day2_quarter", "anomaly": "#17 turn-of-month day +2: quarter-turn stratification and mid-month placebo (Ariel; McConnell-Xu; ideate 2026-11-01)",
     "instruments": ["QQQ", "SPY", FOUR, ALL34],
     "kill_text": K45 + " on the primary point (k=2, open->close, new-quarter months only, pooled 34-name book). "
                  "pre-registered neighbourhood: k=2 in {Jan/Apr/Jul/Oct}, k=2 in the other 8 months, k in {10, 11, 12} placebo (all months), "
                  "instruments = QQQ/SPY + the 4 mega-caps pooled + the 34-name pool. a calendar-flow story requires the "
                  "new-quarter stratum >= the other-months stratum AND every placebo k to fail the bar (PF <= 1.3 or < 4/5 yrs) on "
                  "the same instrument; if any placebo k passes, c11/c15 are sample drift -> downgrade. index strata have only "
                  "~20 (new-quarter) / ~38 (other) trades, so a pass on QQQ/SPY alone is fragile by construction; the verdict is "
                  "read on the pools. expected ~4-8 trades/yr/index stratum (~130-270/yr pooled stocks)",
     "variants": [
         {"name": "long open->close, day +2, new-quarter months", "rule": tom_day_k_months,
          "grid": [{"k": 2, "months": QTR_START}]},
         {"name": "long open->close, day +2, other months", "rule": tom_day_k_months,
          "grid": [{"k": 2, "months": OTHER_MONTHS}]},
         {"name": "long open->close, mid-month placebo", "rule": tom_day_k_months,
          "grid": [{"k": 10, "months": None}, {"k": 11, "months": None}, {"k": 12, "months": None}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict})

# ------------------------------------------------------------------ 17. turn-of-month day +2: weekday confound (#17 / #21, ideate 2026-11-01)
# PRE-REGISTRATION (written before the first run): day +2 lands on a different weekday each month. #21 (Monday effect) is
# decayed, but a weekday mix skewed to Tue/Thu in this sample could masquerade as a calendar edge. split c15's open->close
# day +2 trade into Mon/Fri vs Tue/Wed/Thu sessions; a real month-position effect must clear the bar in both strata on
# the pools (strata are too thin on single index ETFs, so those are the cell's controls, not its verdict).
def tom_day_k_dow(b, i, p):
    if tom_day(b, i) != p["k"] or b.dates[i].weekday() not in p["dow"]:
        return []
    return [Order(i, 0, 1, i, 390)]


CELLS.append(
    {"id": "c17_tom_day2_weekday", "anomaly": "#17 turn-of-month day +2 weekday-mix confound (cf. #21 Monday effect; ideate 2026-11-01)",
     "instruments": [FOUR, ALL34, "QQQ"],
     "kill_text": K45 + " on the primary point (k=2, open->close, Tue/Wed/Thu stratum, pooled 34-name book). pre-registered "
                  "neighbourhood: k in {2, 3} x weekday stratum {Mon/Fri, Tue/Wed/Thu}, instruments = 4 mega-caps pooled + "
                  "34-name pool + QQQ (QQQ strata ~20-35 trades: control only). a month-position effect must pass in BOTH "
                  "weekday strata on the 34-name pool (PF > 1.3, >= 4/5 yrs positive each); one stratum carrying all of "
                  "it means a weekday artefact -> downgrade c11/c15. expected ~100-190 trades/yr/stratum pooled stocks",
     "variants": [
         {"name": "long open->close, Mon/Fri sessions", "rule": tom_day_k_dow,
          "grid": [{"k": 2, "dow": (0, 4)}, {"k": 3, "dow": (0, 4)}]},
         {"name": "long open->close, Tue/Wed/Thu sessions", "rule": tom_day_k_dow,
          "grid": [{"k": 2, "dow": (1, 2, 3)}, {"k": 3, "dow": (1, 2, 3)}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict})

# ------------------------------------------------------------------ 18. turn-of-month day +2: prior-session conditioning (#17, ideate 2026-11-15)
# PRE-REGISTRATION (written before the first run): c11/c15 pass day +2 open->close; c16/c17 test calendar and weekday
# confounds. an untested one is a reversal/continuation confound: if day +2 only works after a down day +1 (short-term
# reversal) it is not a turn-of-month flow. split day +2 (and neighbour k=3) by the sign of the prior session's
# open->open return, known at the entry open (open(i)/open(i-1) - 1).
def tom_day_k_prior(b, i, p):
    if tom_day(b, i) != p["k"] or i < 1:
        return []
    p1, p0 = b.entry_px(i, 0)[0], b.entry_px(i - 1, 0)[0]
    if not (np.isfinite(p1) and np.isfinite(p0) and p0):
        return []
    r = p1 / p0 - 1
    if (p["prior"] == "down" and r > 0) or (p["prior"] == "up" and r <= 0):
        return []
    return [Order(i, 0, 1, i, 390)]


CELLS.append(
    {"id": "c18_tom_day2_prior", "anomaly": "#17 turn-of-month day +2 prior-session (reversal) confound (Ariel; McConnell-Xu; ideate 2026-11-15)",
     "instruments": [ALL34, FOUR, "SPY", "QQQ"],
     "kill_text": K45 + " on the primary point (k=2, open->close, prior session down, pooled 34-name book). pre-registered "
                  "neighbourhood: k in {2, 3} x prior-session open->open return {down (<= 0), up (> 0)}, instruments = 34-name pool, "
                  "4 mega-caps pooled, SPY, QQQ. a month-position effect must clear the bar (PF > 1.3, >= 4/5 yrs) in BOTH prior "
                  "strata on the 34-name pool; passing only after a down day = short-term reversal, not a calendar flow -> "
                  "downgrade c11/c15/c16. index strata ~25-35 trades: control only. expected ~100-150 trades/yr/stratum pooled stocks",
     "variants": [
         {"name": "long open->close, day k, prior session down", "rule": tom_day_k_prior,
          "grid": [{"k": 2, "prior": "down"}, {"k": 3, "prior": "down"}]},
         {"name": "long open->close, day k, prior session up", "rule": tom_day_k_prior,
          "grid": [{"k": 2, "prior": "up"}, {"k": 3, "prior": "up"}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict})

# ------------------------------------------------------------------ 19. turn-of-month day +2: sector / size ETF neighbourhood (#17, ideate 2026-11-15)
# PRE-REGISTRATION (written before the first run): c11 passed on SPY/QQQ/XLK, and was strong but short a year on IWM/SMH.
# the other cached sector ETFs (XLF, XLE) are untested. a broad index-flow edge should show on every liquid ETF; a tech-beta
# artefact (2022-26 tech drift) would fail on financials/energy. same trade as c11 (long open->close, session k).
CELLS.append(
    {"id": "c19_tom_day2_sectors", "anomaly": "#17 turn-of-month day +2: sector/size ETF breadth check (Ariel; McConnell-Xu; ideate 2026-11-15)",
     "instruments": ["SPY", "XLF", "XLE", "IWM", "XLK"],
     "kill_text": K45 + " on the primary point (k=2, open->close, SPY). pre-registered neighbourhood: k in {1, 2, 3} x "
                  "SPY/XLF/XLE/IWM/XLK. calendar-flow story requires k=2 to clear the bar on >= 4 of 5 ETFs including both XLF and XLE; "
                  "if XLF and XLE both fail, the SPY/QQQ pass is a tech-drift artefact -> downgrade c11. ~12 trades/yr/ETF so the "
                  "read is breadth across instruments, not any one ETF",
     "variants": [
         {"name": "long open->close on session k of the month", "rule": tom_day_k,
          "grid": [{"k": 2}, {"k": 1}, {"k": 3}]}],
     "verdict_fn": standard_verdict(4, 1.3), "verdict": cell_verdict})

# ------------------------------------------------------------- 20. dealer-gamma gate from the free SqueezeMetrics GEX history
# (#4 hedging-demand momentum / #12 dealer-gamma flows / #19 gamma pinning; round 4 data-feeds desk, 2026-12-05).
# data: research/pretest/data/gex_squeezemetrics.csv = squeezemetrics.com/monitor/static/DIX.csv (date, SPX price, DIX, GEX;
# daily from 2011-05, pulled 2026-12-05). GEX for date d is published at d's close, so a session is gated on the PRIOR
# session's value (known before the open). round-4 guardrail: no session after 2025-06-30 is traded or read.
GEX_FILE = f"{ROOT}/research/pretest/data/gex_squeezemetrics.csv"
GEX_END = dt.date(2025, 6, 30)


def _load_gex():
    rows = sorted((dt.date.fromisoformat(r["date"]), float(r["gex"])) for r in csv.DictReader(open(GEX_FILE)))
    return np.array([d.toordinal() for d, _ in rows]), np.array([g for _, g in rows])


GEX_ORD, GEX_VAL = _load_gex()


def gex_prior(d, window=60):
    """(prior-session GEX, its percentile rank among the `window` sessions before it); nan when unknown."""
    k = int(np.searchsorted(GEX_ORD, d.toordinal())) - 1      # last published value strictly before d
    if k < 0:
        return np.nan, np.nan
    g = GEX_VAL[k]
    hist = GEX_VAL[max(0, k - window):k]
    pct = float((hist < g).mean() * 100) if len(hist) >= 20 else np.nan
    return g, pct


def gex_gated_momentum(b, i, p):
    """c08's last-`hold`-min momentum (trade the sign of the 09:30 -> (390-hold) move into the close), gated on the
    prior session's dealer gamma: regime 'neg' trades only when GEX < 0 (dealers short gamma -> hedging chases the
    move; Baltussen-Da-Lammers-Martens 2021); regime 'high' FADES the move when GEX is in the top `pct` percentile of
    the trailing 60 sessions (long gamma -> hedging leans against the move, pinning); regime 'all' is the ungated
    comparison on the same truncated window (c08 found it dead)."""
    d = b.dates[i]
    if d > GEX_END:
        return []
    g, rank = gex_prior(d)
    if np.isnan(g):
        return []
    regime, hold = p["regime"], p.get("hold", 30)
    t = 390 - hold
    if not b.full(i) or not b.has[i, :t].any():
        return []
    if regime == "neg" and not g < 0:
        return []
    if regime == "high" and (np.isnan(rank) or rank < p.get("pct", 80)):
        return []
    mom = b.exit_px(i, t) / b.session_open(i) - 1
    if not np.isfinite(mom) or mom == 0:
        return []
    side = int(np.sign(mom)) * (-1 if regime == "high" else 1)
    return [Order(i, t, side, i, 390)]


def gex_ungated_order(b, i):
    """control: the same momentum trade on any full session <= GEX_END (the pool random gates are drawn from)."""
    o = gex_gated_momentum(b, i, {"regime": "all", "hold": 30})
    return o[0] if o else None


def gex_verdict(row):
    """pre-registered bar for a GATE (not a book): on the primary point (regime neg, hold 30) net bps > +5, PF > 1.3,
    >= 60 trades on the truncated window, positive in >= 3 of the 4 traded years 2022-2025 AND net positive from 2023
    (2022 holds 104 of the 137 negative-GEX sessions; a 2022-only result is not a gate). the random same-size day
    control (extra, p < 0.05) is enforced by the harness."""
    m = row["primary"]
    fails = []
    if m["n"] < 60:
        fails.append(f"{m['n']} trades (needs >= 60)")
    if m["pf"] <= 1.3:
        fails.append(f"PF {m['pf']:.2f} (needs > 1.3)")
    if m.get("bps", 0) <= 5:
        fails.append(f"{m.get('bps', 0):+.1f} bps/trade (needs > +5)")
    if m["years_pos"] < 3:
        fails.append(f"{m['years_pos']}/4 traded years positive (needs 3)")
    from_2023 = sum(v["pnl"] for y, v in m.get("per_year", {}).items() if int(y) >= 2023)
    if from_2023 <= 0:
        fails.append(f"from 2023 {from_2023:+.0f} (needs > 0)")
    return (not fails), ("; ".join(fails) or f"PF {m['pf']:.2f}, {m.get('bps', 0):+.1f} bps, {m['years_pos']}/4 years, from 2023 {from_2023:+.0f}")


CELLS.append(
    {"id": "c20_gex_gate", "anomaly": "#4/#12 dealer-gamma gate on last-30-min momentum from the free SqueezeMetrics GEX history (round 4 data-feeds desk, 2026-12-05)",
     "instruments": ["SPY", "QQQ"],
     "kill_text": "a GATE on an existing window, never a book (33 negative-GEX sessions from 2023 -> ~1 signal/month): primary point = "
                  "regime neg (prior-session GEX < 0), hold 30, SPY: net bps > +5, PF > 1.3, >= 60 trades, >= 3 of the 4 traded years "
                  "positive AND net positive from 2023; must beat the same trade on random same-size day sets (extra, p < 0.05). "
                  "pre-registered neighbourhood: hold in {30, 45} for neg; regime high (fade, prior GEX >= 80th pct of trailing 60) hold 30; "
                  "regime all = c08's ungated comparison; instruments SPY + QQQ. truncated at 2025-06-30 (round-4 guardrail). "
                  "a pass earns an engine indicator study (stored daily value, nightly pull), not a candidate",
     "variants": [
         {"name": "negative-GEX sessions only: last-N-min momentum", "rule": gex_gated_momentum,
          "grid": [{"regime": "neg", "hold": 30}, {"regime": "neg", "hold": 45}]},
         {"name": "high-GEX sessions (>= 80th pct): fade the day's move in the last 30 min", "rule": gex_gated_momentum,
          "grid": [{"regime": "high", "pct": 80, "hold": 30}]},
         {"name": "ungated comparison (c08), same truncated window", "rule": gex_gated_momentum,
          "grid": [{"regime": "all", "hold": 30}]}],
     "verdict_fn": gex_verdict, "verdict": cell_verdict,
     "extra": calendar_control([(f"neg-GEX gate vs random same-size day sets, {s}", s, gex_gated_momentum, {"regime": "neg", "hold": 30}, gex_ungated_order)
                                for s in ("SPY", "QQQ")])})

# ------------------------------------------------------------- 21-24. agreed shortlist, round 4 (research/round4/SHORTLIST.md, owner's go 2026-12-05)
# every cell below is truncated at R4_END (round-4 guardrail: nothing after the train window is read for a decision)
# and judged by r4_bar(): net bps > +5, PF > 1.3, >= 3 of the 4 traded years 2022-2025h1 positive AND net positive from
# 2023, >= 100 trades from 2023; the 2x-cost line (6 bps + $0.01 per side) is derived from gross vs net and reported.
R4_END = dt.date(2025, 6, 30)
R4_MONTHS = 42.0                         # 2022-01 .. 2025-06


def r4_bar(min_n_2023=100):
    def f(row):
        m = row["primary"]
        py = m.get("per_year", {})
        n23 = sum(v["n"] for y, v in py.items() if int(y) >= 2023)
        pnl23 = sum(v["pnl"] for y, v in py.items() if int(y) >= 2023)
        bps2x = 2 * m.get("bps", 0.0) - m.get("gross_bps", 0.0)       # net at double costs = gross - 2 x (gross - net)
        fails = []
        if m["n"] == 0:
            return False, "no trades"
        if m.get("bps", 0) <= 5:
            fails.append(f"{m.get('bps', 0):+.1f} bps/trade (needs > +5)")
        if m["pf"] <= 1.3:
            fails.append(f"PF {m['pf']:.2f} (needs > 1.3)")
        if m["years_pos"] < 3:
            fails.append(f"{m['years_pos']}/4 traded years positive (needs 3)")
        if pnl23 <= 0:
            fails.append(f"from 2023 {pnl23:+.0f} (needs > 0)")
        if n23 < min_n_2023:
            fails.append(f"{n23} trades from 2023 (needs >= {min_n_2023})")
        tail = f"; 2x costs {bps2x:+.1f} bps; {m['n'] / R4_MONTHS:.1f} trades/month on the window"
        return (not fails), ("; ".join(fails) or f"PF {m['pf']:.2f}, {m.get('bps', 0):+.1f} bps, {m['years_pos']}/4 years, from 2023 {pnl23:+.0f}") + tail
    return f


def pooled_control(spec):
    """calendar_control() across a pooled instrument: spec rows (label, syms, rule, params, ctrl(b, i) -> Order|None).
    p_random = share of 5000 random draws (same n, from every session's control trade across the pool) with mean net
    bps >= the rule's."""
    def f():
        out, rng = {}, np.random.default_rng(0)
        for label, syms, rule, p, ctrl in spec:
            alls = []
            for s in syms:
                b = bars(s)
                alls += [execute(b, o) for i in range(len(b.dates)) if b.dates[i] <= R4_END for o in [ctrl(b, i)] if o]
            allbps = np.array([t["bps"] for t in alls if t])
            obs = np.array([t["bps"] for t in run_rule(rule, syms, p)[0]])
            if len(obs) == 0 or len(allbps) < len(obs):
                out[label] = {"all_sessions_bps": None, "rule_bps": None, "p_random": None, "n": int(len(obs))}
                continue
            sims = np.array([rng.choice(allbps, len(obs), replace=False).mean() for _ in range(5000)])
            out[label] = {"all_sessions_bps": round(float(allbps.mean()), 2), "rule_bps": round(float(obs.mean()), 2),
                          "p_random": round(float((sims >= obs.mean()).mean()), 4), "n": int(len(obs)), "pool_n": int(len(allbps))}
        return out
    return f


# 21. day-after-earnings first-30-minute continuation (SHORTLIST cell 1). the session AFTER the reaction session:
# at 10:00 trade the sign of the 09:30->10:00 move, hold to 15:55 (variants: exit 12:00; min |move| 0.5 %; fade = reverse control).
EARN30 = "+".join(sorted(s for s in ALL34.split("+") if s not in {"COIN", "PLTR", "SHOP", "UBER"}))   # the 30 with earnings files


def day_after_first30(b, i, p):
    if b.dates[i] > R4_END or i < 2 or not b.full(i):
        return []
    if b.sym not in _EARN:
        _EARN[b.sym] = reaction_days(b.sym)
    if b.dates[i - 1] not in _EARN[b.sym]:
        return []
    r = b.exit_px(i, 30) / b.session_open(i) - 1
    if not np.isfinite(r) or abs(r) < p.get("min", 0.0):
        return []
    side = int(np.sign(r)) * (-1 if p.get("mode") == "fade" else 1)
    return [Order(i, 30, side, i, p.get("exit", 385))]


def any_day_first30(b, i):
    """control pool: the same 10:00 trade on any session."""
    if b.dates[i] > R4_END or not b.full(i):
        return None
    r = b.exit_px(i, 30) / b.session_open(i) - 1
    return Order(i, 30, int(np.sign(r)), i, 385) if np.isfinite(r) and r != 0 else None


CELLS.append(
    {"id": "c21_day_after_earnings", "anomaly": "SHORTLIST 1 — day after the earnings reaction: does the first-30-min direction continue? (pairs with PEAD; new)",
     "instruments": [EARN30],
     "kill_text": "r4 bar on the primary point (continue, 10:00 -> 15:55, no min move) over the pooled 30 names with earnings files: "
                  "net bps > +5, PF > 1.3, >= 3/4 traded years positive and positive from 2023, >= 100 trades from 2023; must beat "
                  "the same 10:00 trade on random sessions (extra, p < 0.05). pre-registered neighbourhood: exit {15:55, 12:00}, "
                  "min |first-30| {0, 0.5 %}, fade = reverse-side control. truncated at 2025-06-30",
     "variants": [{"name": "continue the 09:30->10:00 move, next session after the reaction day", "rule": day_after_first30,
                   "grid": [{"mode": "cont", "exit": 385}, {"mode": "cont", "exit": 150}, {"mode": "cont", "exit": 385, "min": 0.005},
                            {"mode": "fade", "exit": 385}]}],
     "verdict_fn": r4_bar(100), "verdict": cell_verdict,
     "extra": pooled_control([(f"day-after-earnings 10:00 continuation vs random sessions, {EARN30}", EARN30.split("+"),
                               day_after_first30, {"mode": "cont", "exit": 385}, any_day_first30)])})


# 22. stocks-in-play opening-range breakout on the 42-name pool (SHORTLIST cell 2; Zarattini-Aziz "stocks in play").
# gate: first-5-min volume >= rvol x the median of the same 5 minutes over the previous 20 sessions. range = first 5 min.
# entry: the open of the bar after the first 1m close beyond the range within the first 60 min; stop = the other side;
# exit = the close, or a 10R target (the paper's). trades/month on the pool is reported next to the verdict.
POOL42 = "+".join(sorted(s for s in (os.path.splitext(f)[0] for f in os.listdir(f"{ROOT}/data/bars_iex") if f.endswith(".csv"))
                         if s not in {"SPY", "QQQ", "IWM", "XLK", "XLF", "XLE", "SMH", "ANT"}))
_RV = {}


def rvol_first5(b, i):
    key = b.sym
    if key not in _RV:
        v = np.where(b.has[:, :5], b.v[:, :5], 0.0).sum(axis=1)
        _RV[key] = v
    v = _RV[key]
    if i < 20:
        return np.nan
    med = np.median(v[i - 20:i])
    return v[i] / med if med > 0 else np.nan


def orb_in_play(b, i, p):
    if b.dates[i] > R4_END or not b.full(i) or not b.has[i, :5].all():
        return []
    if p.get("rvol") is not None:
        rv = rvol_first5(b, i)
        if not np.isfinite(rv) or rv < p["rvol"]:
            return []
    hi, lo = float(np.max(b.h[i, :5])), float(np.min(b.l[i, :5]))
    rng = hi - lo
    if rng <= 0:
        return []
    for k in range(5, 65):
        if not b.has[i, k]:
            continue
        c = b.c[i, k]
        if c > hi or c < lo:
            side = 1 if c > hi else -1
            t_in = k + 1
            if t_in >= 380:
                return []
            stop = lo if side > 0 else hi
            target = (hi + 10 * rng) if (side > 0 and p.get("exit") == "10R") else ((lo - 10 * rng) if (side < 0 and p.get("exit") == "10R") else None)
            return [Order(i, t_in, side, i, 390, stop, target)]
    return []


def orb_any_day(b, i):
    o = orb_in_play(b, i, {"rvol": None, "exit": "close"})
    return o[0] if o else None


CELLS.append(
    {"id": "c22_stocks_in_play_orb", "anomaly": "SHORTLIST 2 — stocks-in-play 5-min ORB on the 42-name pool (Zarattini-Aziz; QQQ ORB c04 and earnings-ORB are dead/parked)",
     "instruments": [POOL42],
     "kill_text": "r4 bar on the primary point (rvol >= 2, exit at the close) over the pooled 42 names: net bps > +5, PF > 1.3, "
                  ">= 3/4 traded years positive and positive from 2023, >= 100 trades from 2023; must beat the ungated ORB on random "
                  "sessions (extra, p < 0.05). pre-registered neighbourhood: rvol {2, 3} x exit {close, 10R target}. a pass earns an "
                  "engine study AND a separate owner decision on the pre-open scanner / daily ticker set the live book would need. "
                  "truncated at 2025-06-30",
     "variants": [{"name": "ORB on high-relative-volume names, stop other side", "rule": orb_in_play,
                   "grid": [{"rvol": 2, "exit": "close"}, {"rvol": 3, "exit": "close"}, {"rvol": 2, "exit": "10R"}, {"rvol": 3, "exit": "10R"}]}],
     "verdict_fn": r4_bar(100), "verdict": cell_verdict,
     "extra": pooled_control([(f"rvol>=2 ORB vs ungated ORB on random sessions, {POOL42}", POOL42.split("+"), orb_in_play,
                               {"rvol": 2, "exit": "close"}, orb_any_day)])})


# 23. lead-lag closure (SHORTLIST cell 3): QQQ's last 5-min return -> the next 5 (or 10) minutes of ten slow non-tech names.
SLOW10 = "ABBV+CAT+COST+CVX+HD+JPM+MRK+PG+UNH+XOM"


def lead_lag(b, i, p):
    if b.dates[i] > R4_END or not b.full(i):
        return []
    q = bars("QQQ")
    j = q.index.get(b.dates[i])
    if j is None:
        return []
    hold, thr = p.get("hold", 5), p.get("thr", 0.0015)
    out = []
    for t in range(35, 385 - hold, 5):
        a, c = q.exit_px(j, t - 5), q.exit_px(j, t)
        if not (np.isfinite(a) and np.isfinite(c)) or a == 0:
            continue
        lead = c / a - 1
        if abs(lead) >= thr:
            out.append(Order(i, t, int(np.sign(lead)), i, t + hold))
    return out


CELLS.append(
    {"id": "c23_lead_lag_closure", "anomaly": "SHORTLIST 3 — lead-lag: QQQ 5-min move -> next 5/10 min of ten slow large caps (closure cell; costs expected to decide)",
     "instruments": [SLOW10],
     "kill_text": "r4 bar on the primary point (|QQQ 5-min move| >= 0.15 %, hold 5 min): net bps > +5, PF > 1.3, >= 3/4 traded years "
                  "positive and positive from 2023, >= 100 trades from 2023. pre-registered neighbourhood: hold {5, 10} min. no "
                  "control needed: a 5-minute hold at house costs has no random-session baseline other than ~-6 bps. truncated at 2025-06-30",
     "variants": [{"name": "trade the slow name in the sign of QQQ's last 5-min move", "rule": lead_lag,
                   "grid": [{"hold": 5}, {"hold": 10}]}],
     "verdict_fn": r4_bar(100), "verdict": cell_verdict})


# 24. stress long (SHORTLIST +1): SPY down >= 1.5 % by 11:00 -> long 11:00 -> 15:55 (the mirror of row 25's stress short window).
def stress_long(b, i, p):
    if b.dates[i] > R4_END or not b.full(i):
        return []
    s = bars("SPY")
    j = s.index.get(b.dates[i])
    if j is None:
        return []
    ret = s.exit_px(j, 90) / s.session_open(j) - 1
    if not np.isfinite(ret) or ret > p.get("thr", -0.015):
        return []
    return [Order(i, 90, 1, i, 385)]


def any_day_11_to_close(b, i):
    return Order(i, 90, 1, i, 385) if (b.dates[i] <= R4_END and b.full(i)) else None


CELLS.append(
    {"id": "c24_stress_long", "anomaly": "SHORTLIST +1 — stress long: SPY <= -1.5 % by 11:00 -> long 11:00 -> 15:55 on the four names (mirror of row 25's stress window) and on SPY",
     "instruments": [FOUR, "SPY"],
     "kill_text": "r4 bar on the primary point (threshold -1.5 %, the four names pooled): net bps > +5, PF > 1.3, >= 3/4 traded years "
                  "positive and positive from 2023, >= 100 trades from 2023 (~1-2 signal days/month: the floor is likely the verdict); "
                  "must beat the same 11:00 -> 15:55 long on random sessions (extra, p < 0.05). pre-registered neighbourhood: "
                  "threshold {-1.5 %, -1.0 %} on the four; -1.5 % on SPY. truncated at 2025-06-30",
     "variants": [{"name": "long 11:00 -> 15:55 after a SPY stress morning", "rule": stress_long,
                   "grid": [{"thr": -0.015}, {"thr": -0.010}]}],
     "verdict_fn": r4_bar(100), "verdict": cell_verdict,
     "extra": pooled_control([(f"stress long vs random-session 11:00 long, {FOUR}", FOUR.split("+"), stress_long, {"thr": -0.015}, any_day_11_to_close),
                              ("stress long vs random-session 11:00 long, SPY", ["SPY"], stress_long, {"thr": -0.015}, any_day_11_to_close)])})


# ------------------------------------------------------------- 25. R5-3: stocks-in-play ORB on SIP bars + SIP relative volume
# (round 5: c22's gate was measured on IEX volume, 1-3 % of the tape, with half the minutes missing on thin names.)
SIP10 = "AAPL@sip+AMD@sip+AMZN@sip+AVGO@sip+GOOGL@sip+META@sip+MSFT@sip+NFLX@sip+NVDA@sip+TSLA@sip"
IEX10 = "AAPL+AMD+AMZN+AVGO+META+MSFT+NFLX+NVDA+TSLA"      # the same names on IEX bars (GOOGL has no IEX cache)

CELLS.append(
    {"id": "c25_orb_in_play_sip", "anomaly": "R5-3 — stocks-in-play 5-min ORB with SIP bars and SIP relative volume (corrected configuration of c22)",
     "instruments": [SIP10, IEX10],
     "kill_text": "r4 bar on the primary point (SIP, rvol >= 2, exit at the close, 10 names): net bps > +5, PF > 1.3, >= 3/4 traded "
                  "years positive and positive from 2023, >= 100 trades from 2023; the IEX run of the same names is the paired "
                  "comparison. pre-registered neighbourhood: rvol {2, 3}; exit close. expectation written before the run: gross "
                  "+8-12 bps, net sub-bar on both cost lines (mega caps are not 'in play' names). truncated at 2025-06-30",
     "variants": [{"name": "ORB, relative volume on the venue's own prints, stop other side, exit close", "rule": orb_in_play,
                   "grid": [{"rvol": 2, "exit": "close"}, {"rvol": 3, "exit": "close"}]}],
     "verdict_fn": r4_bar(100), "verdict": cell_verdict,
     "extra": pooled_control([(f"SIP rvol>=2 ORB vs ungated ORB on random sessions, {SIP10}", SIP10.split("+"), orb_in_play, {"rvol": 2, "exit": "close"}, orb_any_day)])})

# ------------------------------------------------------------- 26-27. round 5: volume-free "in play" gates for the ORB (owner's go via the relay, 2026-12-06)
# c25 showed the SIP-volume gate works and the IEX-volume gate does not; the live feed is IEX. these two cells ask whether an
# "in play" filter that needs no volume at all (overnight gap, first-5-minute range — both relative to the trailing 20 sessions)
# recovers the edge on IEX bars. PRE-REGISTERED before the run: primary threshold 2x the trailing-20 median (mirrors c22/c25's
# primary rvol >= 2), neighbour 3x; exit at the close; stop the other side; pool = the 42 IEX names, with the 9 IEX mega caps
# as the paired comparison to c25. expectations written now: gap-gated net +5..+10 bps, PF 1.05-1.20 (a gap is a weaker
# in-play signal than volume; dead-ish); range-gated +8..+12 bps, PF 1.10-1.25 (the range is partly the breakout itself).
_IP = {}


def inplay_hist(b, kind):
    key = (b.sym, kind)
    if key not in _IP:
        if kind == "gap":
            prev = np.array([b.session_close(i - 1) if i > 0 else np.nan for i in range(len(b.dates))])
            opn = np.array([b.session_open(i) for i in range(len(b.dates))])
            _IP[key] = np.abs(opn / prev - 1)
        else:
            hi = np.where(b.has[:, :5], b.h[:, :5], -np.inf).max(axis=1)
            lo = np.where(b.has[:, :5], b.l[:, :5], np.inf).min(axis=1)
            opn = np.array([b.session_open(i) for i in range(len(b.dates))])
            v = (hi - lo) / opn
            v[~np.isfinite(v)] = np.nan
            _IP[key] = v
    return _IP[key]


def orb_in_play_nofvol(b, i, p):
    """orb_in_play with the relative-volume gate replaced by a volume-free in-play gate: today's |overnight gap| (kind 'gap')
    or first-5-minute range (kind 'range') >= mult x the median of the same over the previous 20 sessions."""
    if b.dates[i] > R4_END or i < 20 or not b.full(i) or not b.has[i, :5].all():
        return []
    h = inplay_hist(b, p["kind"])
    hist = h[i - 20:i]; hist = hist[~np.isnan(hist)]
    if len(hist) < 15 or np.isnan(h[i]):
        return []
    med = np.median(hist)
    if med <= 0 or h[i] < p["mult"] * med:
        return []
    return orb_in_play(b, i, {"rvol": None, "exit": "close"})


for _kind, _id, _what in (("gap", "c26_orb_in_play_gap", "|overnight gap| >= mult x trailing-20 median"),
                          ("range", "c27_orb_in_play_range", "first-5-min range >= mult x trailing-20 median")):
    CELLS.append(
        {"id": _id, "anomaly": f"R5 — stocks-in-play ORB with a volume-free gate on IEX bars: {_what} (c25 showed the SIP-volume gate works; the live feed has no SIP volume)",
         "instruments": [POOL42, IEX10],
         "kill_text": f"r4 bar on the primary point (mult 2, pool of 42, exit close): net bps > +5, PF > 1.3, >= 3/4 traded years positive and "
                      f"positive from 2023, >= 100 trades from 2023; random-session control (extra) p < 0.05. pre-registered neighbourhood: mult {{2, 3}}; "
                      f"the 9 IEX mega caps as the paired comparison to c25. expectation written before the run: "
                      f"{'net +5..+10 bps, PF 1.05-1.20' if _kind == 'gap' else 'net +8..+12 bps, PF 1.10-1.25'}. truncated at 2025-06-30",
         "variants": [{"name": f"ORB gated on {_what}, stop other side, exit close", "rule": orb_in_play_nofvol,
                       "grid": [{"kind": _kind, "mult": 2}, {"kind": _kind, "mult": 3}]}],
         "verdict_fn": r4_bar(100), "verdict": cell_verdict,
         "extra": pooled_control([(f"{_kind}-gated ORB mult 2 vs ungated ORB on random sessions, {POOL42}", POOL42.split("+"), orb_in_play_nofvol,
                                   {"kind": _kind, "mult": 2}, orb_any_day)])})

# c28: the c27 range gate on SIP bars (the artefact check: a volume-free gate should give a similar answer on both venues;
# an IEX >> SIP gap would point at missing-minute artefacts in the IEX first-5-minute range, not at an edge). pre-registered
# 2026-12-06 right after c27's run; expectation: PF within +-0.15 of c27's IEX10 numbers on the same 9 names (+GOOGL on SIP).
CELLS.append(
    {"id": "c28_orb_in_play_range_sip", "anomaly": "R5 — c27's first-5-min-range in-play gate on SIP bars (venue-artefact check for the IEX pass)",
     "instruments": [SIP10],
     "kill_text": "diagnostic twin of c27: same rule, SIP bars, 10 mega caps; r4 bar on mult 2. expectation: PF within +-0.15 of the IEX "
                  "result on the same names; a large gap either way is a data artefact to explain before any engine study. truncated at 2025-06-30",
     "variants": [{"name": "ORB gated on first-5-min range >= mult x trailing-20 median, SIP bars", "rule": orb_in_play_nofvol,
                   "grid": [{"kind": "range", "mult": 2}, {"kind": "range", "mult": 3}]}],
     "verdict_fn": r4_bar(100), "verdict": cell_verdict,
     "extra": pooled_control([(f"SIP range-gated ORB mult 2 vs ungated ORB on random sessions, {SIP10}", SIP10.split("+"), orb_in_play_nofvol, {"kind": "range", "mult": 2}, orb_any_day)])})

# c29 (round 6, R6-3): the c27 range gate on the index ETFs — closure cell. pre-registered 2026-12-06 (research/round6/PROPOSAL.md):
# mult 2 only; expectation: dead (an ETF's opening range is rarely 2x its median and the break has no single-name catalyst).
CELLS.append(
    {"id": "c29_orb_in_play_range_etf", "anomaly": "R6-3 — range-gated ORB (c27 rule) on SPY/QQQ/IWM: closure cell",
     "instruments": INDEX3,
     "kill_text": "r4 bar on mult 2 per instrument; expectation written first: dead. truncated at 2025-06-30",
     "variants": [{"name": "ORB gated on first-5-min range >= 2x trailing-20 median, stop other side, exit close", "rule": orb_in_play_nofvol,
                   "grid": [{"kind": "range", "mult": 2}]}],
     "verdict_fn": r4_bar(100), "verdict": cell_verdict})
