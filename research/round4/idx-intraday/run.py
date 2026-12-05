"""idx-intraday desk, round 4. PRE-REGISTERED GRID (frozen 2026-12-05 before any P&L was computed; only the
z-scale of idea 1 was looked at: max daily |z| median ~1.9, 90th pct ~3.1 on SPY/QQQ/IWM):

 I1 VWAP fade, book = SPY+QQQ+IWM, entries 10:30-14:00, one per symbol per day, exit at VWAP cross or time stop
    (capped 15:55). z = (close/VWAP - 1) / (std of trailing 60 1m log returns x sqrt 60).
    k in {2, 3} x hold in {60, 120} x imbalance gate in {off, on}  = 8 cells; gate = CLV-weighted |buy-sell| volume
    share over 50 bars <= its trailing 20-session median (VPIN proxy, low toxicity only).
    on the best of the 8 (gated PF from 2023): per-instrument subsets (3) + reverse side (1)  = 4 cells.
 I2 sector RS, universe XLK XLF XLE SMH QQQ IWM ranked on return since the open minus SPY's.
    decision t in {10:30, 11:00} x legs in {long best + short worst, long best only} x dispersion gate in {off, on
    (best-worst spread >= trailing 20-session median)} = 8 cells; hold to 15:55.
    on the best: reversed sides (1) + random sector, same days and sides (1) = 2 cells.
 I3 sector-ETF gap vs SPY's gap, XLK XLF XLE SMH: |rel gap| >= 0.7 %, enter 09:31 open.
    mode in {fade, follow} x exit in {11:00, 15:55} = 4 cells; on the best: threshold 1.0 % (1) + random-day control
    (same count per year, random side, same exit) (1) = 2 cells.
 I4 (own) SPY-hedged residual reversal (Avellaneda-Lee 2010, intraday ETF version): spread = r_i(open->now) -
    beta_i r_SPY(open->now), beta from the trailing 10 sessions' 5-min returns; z = spread / (trailing 20-session std of
    the open->15:55 spread x sqrt(elapsed/385)); first |z| >= k between 10:30 and 14:00 per symbol per day; fade it
    with an ETF leg and an opposite beta-weighted SPY leg (each $1,000 x leg weight), exit hold 60 min or 15:55.
    k in {1.5, 2.5} x exit in {60, close} = 4 cells; on the best: reversed (1) = 1 cell.
 total 33 cells -> Šidák n = 33 for every gate below.
fills: signal on the close of bar m, entry at the open of the first real bar >= m+1; exits at the open of the first
real bar >= exit minute; house costs per side, PF also at 2x. 10 % of a 10k book per position, whole shares."""
import random, sys
import numpy as np
import common as c

N_CELLS = 33
OUT = {}


def vwap_arrays(day):
    h, l, cr, v = (np.nan_to_num(day[k], nan=0.0) for k in ("h", "l", "craw", "v"))
    tp = np.where(day["have"], (h + l + cr) / 3, 0.0)
    cv, vv = np.cumsum(tp * v), np.cumsum(v)
    vw = np.where(vv > 0, cv / np.maximum(vv, 1e-9), day["c"])
    rng = np.where(day["have"] & (h > l), h - l, np.nan)
    clv = np.nan_to_num(((cr - l) - (h - cr)) / rng, nan=0.0)
    sv = np.cumsum(clv * v)
    imb = np.full(390, np.nan)
    for m in range(50, 390):
        tv = vv[m] - vv[m - 50]
        if tv > 0:
            imb[m] = abs(sv[m] - sv[m - 50]) / tv
    return vw, imb


# ---------------------------------------------------------------------------------------------- I1
def i1(syms, k, hold, gated, reverse=False):
    rows = []
    for s in syms:
        D = c.load(s)
        hist = []          # per-day imbalance samples for the trailing median
        for d in sorted(D):
            day = D[d]; cl = day["c"]
            vw, imb = vwap_arrays(day)
            lr = np.diff(np.log(cl), prepend=np.log(cl[0]))
            thr = np.median(np.concatenate(hist[-20:])) if len(hist) >= 20 else None
            for m in range(60, 271):
                sg = lr[m - 59:m + 1].std() * np.sqrt(60)
                if sg <= 0:
                    continue
                dev = cl[m] / vw[m] - 1
                z = dev / sg
                if abs(z) < k:
                    continue
                if gated and (thr is None or np.isnan(imb[m]) or imb[m] > thr):
                    continue
                side = -np.sign(z) * (-1 if reverse else 1)
                px, mi = c.fill(day, m + 1)
                if mi >= 385:
                    break
                ex = min(385, mi + hold)
                for j in range(mi, ex):
                    if np.sign(cl[j] / vw[j] - 1) != np.sign(dev):
                        ex = j + 1; break
                po, _ = c.fill(day, min(ex, 385))
                rows.append(c.trade(d, s, int(side), mi, px, po))
                break
            hist.append(imb[60:271:10][~np.isnan(imb[60:271:10])])
    return rows


# ---------------------------------------------------------------------------------------------- I2
U2 = ["XLK", "XLF", "XLE", "SMH", "QQQ", "IWM"]


def i2(t, legs, gated, mode="normal", seed=7):
    spy = c.load("SPY"); D = {s: c.load(s) for s in U2}
    rnd = random.Random(seed); rows = []; disp_hist = []
    m = t - 570
    for d in sorted(spy):
        if not all(d in D[s] for s in U2):
            continue
        r0 = spy[d]["c"][m - 1] / c.session_open(spy[d]) - 1
        rel = {s: D[s][d]["c"][m - 1] / c.session_open(D[s][d]) - 1 - r0 for s in U2}
        order = sorted(U2, key=lambda s: rel[s])
        disp = rel[order[-1]] - rel[order[0]]
        thr = np.median(disp_hist[-20:]) if len(disp_hist) >= 20 else None
        disp_hist.append(disp)
        if gated and (thr is None or disp < thr):
            continue
        best, worst = order[-1], order[0]
        if mode == "random":
            best, worst = rnd.sample(U2, 2)
        picks = [(best, 1)] + ([(worst, -1)] if legs == "ls" else [])
        if mode == "reverse":
            picks = [(s, -sd) for s, sd in picks]
        for s, sd in picks:
            px, mi = c.fill(D[s][d], m)
            po, _ = c.fill(D[s][d], 385)
            rows.append(c.trade(d, s, sd, mi, px, po))
    return rows


# ---------------------------------------------------------------------------------------------- I3
U3 = ["XLK", "XLF", "XLE", "SMH"]


def i3(mode, exit_m, thr=0.007, control=False, seed=11):
    spy = c.load("SPY"); sdays = sorted(spy); rows = []
    for s in U3:
        D = c.load(s); days = sorted(D)
        for a, b in zip(days, days[1:]):
            if b not in spy or a not in spy:
                continue
            g_i = c.session_open(D[b]) / D[a]["c"][-1] - 1
            g_s = c.session_open(spy[b]) / spy[a]["c"][-1] - 1
            rg = g_i - g_s
            if abs(rg) < thr:
                continue
            side = -np.sign(rg) if mode == "fade" else np.sign(rg)
            px, mi = c.fill(D[b], 1)
            po, _ = c.fill(D[b], exit_m - 570)
            rows.append(c.trade(b, s, int(side), mi, px, po))
    if control:
        rnd = random.Random(seed); out = []
        for r in rows:
            D = c.load(r["ticker"]); ys = [d for d in D if str(d.year) == r["year"]]
            d = rnd.choice(ys); side = rnd.choice([1, -1])
            px, mi = c.fill(D[d], 1); po, _ = c.fill(D[d], exit_m - 570)
            out.append(c.trade(d, r["ticker"], side, mi, px, po))
        rows = out
    return rows


# ---------------------------------------------------------------------------------------------- I4
def i4(k, exit_kind, reverse=False):
    spy = c.load("SPY"); rows = []
    for s in U2:
        D = c.load(s); days = [d for d in sorted(D) if d in spy]
        spreads = []; rets = []
        for d in days:
            di, ds = D[d], spy[d]
            oi, os_ = c.session_open(di), c.session_open(ds)
            ci, cs = di["c"], ds["c"]
            if len(rets) >= 10:
                x = np.concatenate([r[1] for r in rets[-10:]]); y = np.concatenate([r[0] for r in rets[-10:]])
                beta = float(np.dot(x, y) / np.dot(x, x)) if np.dot(x, x) > 0 else 1.0
            else:
                beta = None
            sig = np.std(spreads[-20:]) if len(spreads) >= 20 else None
            if beta is not None and sig and sig > 0:
                for m in range(60, 271):
                    sp = (ci[m] / oi - 1) - beta * (cs[m] / os_ - 1)
                    z = sp / (sig * np.sqrt((m + 1) / 385))
                    if abs(z) < k:
                        continue
                    side = -int(np.sign(z)) * (-1 if reverse else 1)
                    px, mi = c.fill(di, m + 1); pxs, mis = c.fill(ds, m + 1)
                    ex = 385 if exit_kind == "close" else min(385, mi + 60)
                    po, _ = c.fill(di, ex); pos, _ = c.fill(ds, ex)
                    rows.append(c.trade(d, s, side, mi, px, po))
                    hedge = c.trade(d, "SPY", -side, mis, pxs, pos, notional=c.BOOK * c.POS_FRAC * min(2.0, abs(beta)))
                    rows[-1]["pnl"] += hedge["pnl"]; rows[-1]["gross"] += hedge["gross"]
                    # 2x-cost re-pricing in metrics uses entry_price*size: carry the hedge leg in an equivalent size
                    rows[-1]["hedge_notional"] = pxs * hedge["size"]
                    break
            i5 = np.log(ci[4::5]); s5 = np.log(cs[4::5])
            rets.append((np.diff(i5), np.diff(s5)))
            spreads.append((ci[384] / oi - 1) - (beta if beta is not None else 1.0) * (cs[384] / os_ - 1))
    # fold the hedge notional into size so pnl_at_double_costs charges both legs (per-share term approximated)
    for r in rows:
        if "hedge_notional" in r:
            r["size"] = r["size"] + r["hedge_notional"] / r["entry_price"]
    return rows


def run_cell(name, inst, rows, note):
    line = c.ledger(name, inst, rows, note)
    OUT[name] = rows
    s = c.summary(rows)
    print(f"{name:42s} n={s['n']:4d} pnl={s['pnl']:+8.1f} pf={s['pf']:.2f} 2x={s['pf_2x']:.2f} "
          f"net={s['net_bps']:+.1f} gross={s['gross_bps']:+.1f} yrs={ {y: v['pnl'] for y, v in s['years'].items()} } "
          f"corr={line['corr_row25']:+.2f} tpm={s['trades_per_month']}", flush=True)
    return s


def best_of(names):
    return max(names, key=lambda n: (c.summary(OUT[n])["pf"] if c.summary(OUT[n])["n"] >= 30 else 0))


if __name__ == "__main__":
    which = sys.argv[1:] or ["i1", "i2", "i3", "i4"]
    if "i1" in which:
        names = []
        for k in (2, 3):
            for hold in (60, 120):
                for g in (False, True):
                    n = f"i1_vwapfade_k{k}_h{hold}_{'gate' if g else 'nogate'}"
                    run_cell(n, "SPY+QQQ+IWM", i1(["SPY", "QQQ", "IWM"], k, hold, g), "VWAP fade, exit on VWAP cross or time stop")
                    names.append(n)
        b = best_of(names); k, hold, g = int(b.split("_k")[1][0]), int(b.split("_h")[1].split("_")[0]), b.endswith("_gate")
        print("I1 best:", b)
        for s in ("SPY", "QQQ", "IWM"):
            run_cell(f"{b}__{s}", s, [r for r in OUT[b] if r["ticker"] == s], "subset of the best I1 cell")
        run_cell(f"{b}__reverse", "SPY+QQQ+IWM", i1(["SPY", "QQQ", "IWM"], k, hold, g, reverse=True), "control: reverse side")
    if "i2" in which:
        names = []
        for t in (630, 660):
            for legs in ("ls", "long"):
                for g in (False, True):
                    n = f"i2_sectorRS_{t // 60}{t % 60:02d}_{legs}_{'disp' if g else 'nogate'}"
                    run_cell(n, "+".join(U2), i2(t, legs, g), "rank vs SPY since open, hold to 15:55")
                    names.append(n)
        b = best_of(names); print("I2 best:", b)
        t = 630 if "_1030_" in b else 660
        legs = "ls" if "_ls_" in b else "long"; g = b.endswith("_disp")
        run_cell(f"{b}__reverse", "+".join(U2), i2(t, legs, g, mode="reverse"), "control: reversed sides")
        run_cell(f"{b}__random", "+".join(U2), i2(t, legs, g, mode="random"), "control: random sector, same days")
    if "i3" in which:
        names = []
        for mode in ("fade", "follow"):
            for ex in (660, 955):
                n = f"i3_secgap_{mode}_x{ex // 60}{ex % 60:02d}_t0.7"
                run_cell(n, "+".join(U3), i3(mode, ex), "rel gap vs SPY >= 0.7 %, enter 09:31")
                names.append(n)
        b = best_of(names); print("I3 best:", b)
        mode = "fade" if "_fade_" in b else "follow"; ex = 660 if "_x1100_" in b else 955
        run_cell(b.replace("t0.7", "t1.0"), "+".join(U3), i3(mode, ex, thr=0.010), "threshold neighbour")
        run_cell(f"{b}__randomday", "+".join(U3), i3(mode, ex, control=True), "control: random days, random side")
    if "i4" in which:
        names = []
        for k in (1.5, 2.5):
            for ex in ("h60", "close"):
                n = f"i4_resid_rev_k{k}_{ex}"
                run_cell(n, "+".join(U2) + " vs SPY", i4(k, "close" if ex == "close" else "h60"),
                         "SPY-hedged residual fade; pnl = both legs")
                names.append(n)
        b = best_of(names); print("I4 best:", b)
        k = float(b.split("_k")[1].split("_")[0]); ex = "close" if b.endswith("close") else "h60"
        run_cell(f"{b}__reverse", "+".join(U2) + " vs SPY", i4(k, ex, reverse=True), "control: reversed (residual momentum)")
    import pickle
    import os
    pickle.dump(OUT, open(os.environ.get("ROWS_DIR", "/tmp") + "/rows_" + "_".join(which) + ".pkl", "wb"))
