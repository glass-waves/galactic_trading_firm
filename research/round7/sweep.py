#!/usr/bin/env python3
"""round 7 — ORB-in-play parameter sweep on the 9 IEX mega caps (research/round7/PLAN.md, pre-registered 2026-12-07).

    python3 research/round7/sweep.py grid                      # the 48 core cells + one-at-a-time cells on train -> results/grid.{json,md}
    python3 research/round7/sweep.py validate LABEL [val_iex|val_sip]   # the chosen cell, once, on 2019-2021

execution and cost model are the pretest harness's (research/pretest/harness.py): entry at the next bar's open after the
trigger close, resting stops/targets filled at the level intrabar (gap-through at the open), 3,600 notional, 3 bps + $0.005
a side. the far_close stop is the engine's: exit at the next open after a 1-minute close beyond the level."""
import sys, os, json, math, datetime as dt
from collections import defaultdict
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(f"{HERE}/../..")
sys.path.insert(0, f"{ROOT}/research/pretest")
import harness as H  # noqa: E402

NAMES = "AAPL AMD AMZN AVGO META MSFT NFLX NVDA TSLA".split()
TRAIN = (dt.date(2022, 1, 3), dt.date(2025, 6, 30))
VAL = (dt.date(2019, 1, 1), dt.date(2021, 12, 31))
PROGRAMME_CELLS = 135
HIST = 20
BASE = dict(n=5, mult=2.0, stop="far_rest", buf=0, exit="close", cutoff=65, floor=0.0)
CUTOFF_LABEL = {35: "10:05", 65: "10:35", 95: "11:05"}


def load(sym, src):
    """src 'train' -> the pretest's IEX cache; 'val_iex' / 'val_sip' -> data/bars_{iex,sip}_val (own npz cache)."""
    if src == "train":
        return H.bars(sym)
    path = f"{ROOT}/data/bars_{'iex' if src == 'val_iex' else 'sip'}_val/{sym}.csv"
    cache = f"{HERE}/cache/{sym}_{src}.npz"
    if os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(path):
        z = np.load(cache)
        return H.Bars(sym, [dt.date.fromordinal(int(x)) for x in z["dates"]], z["grid"])
    a = np.loadtxt(path, delimiter=",", skiprows=1)
    ts = a[:, 0].astype(np.int64)
    uday = np.unique(ts // 86400)
    off = {d: int(dt.datetime.fromtimestamp(d * 86400 + 54000, H.ET).utcoffset().total_seconds()) for d in uday}
    local = ts + np.array([off[d] for d in ts // 86400])
    day, minute = local // 86400, (local % 86400) // 60 - 570
    keep = (minute >= 0) & (minute < 390)
    day, minute, a = day[keep], minute[keep], a[keep]
    udays = np.unique(day)
    grid = np.full((len(udays), 390, 5), np.nan)
    grid[np.searchsorted(udays, day), minute] = a[:, 1:6]
    ords = np.array([(dt.date(1970, 1, 1) + dt.timedelta(days=int(d))).toordinal() for d in udays])
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    np.savez(cache, dates=ords, grid=grid)
    return H.Bars(sym, [dt.date.fromordinal(int(x)) for x in ords], grid)


_PRE = {}
def pre(b):
    """per-symbol precomputation: opening-range hi/lo/relative width for each N, session open, daily range."""
    if b.sym in _PRE:
        return _PRE[b.sym]
    opn = np.array([b.session_open(i) for i in range(len(b.dates))])
    out = {"open": opn, "rng": {}}
    for n in (3, 5, 10, 15):
        hi = np.where(b.has[:, :n], b.h[:, :n], -np.inf).max(axis=1)
        lo = np.where(b.has[:, :n], b.l[:, :n], np.inf).min(axis=1)
        rel = (hi - lo) / opn
        rel[~np.isfinite(rel)] = np.nan
        out["rng"][n] = (hi, lo, rel)
    dr = (np.where(b.has, b.h, -np.inf).max(axis=1) - np.where(b.has, b.l, np.inf).min(axis=1)) / opn
    dr[~np.isfinite(dr)] = np.nan
    out["daily_range"] = dr
    _PRE[b.sym] = out
    return out


def trailing_median(series, i):
    hist = series[i - HIST:i]
    hist = hist[~np.isnan(hist)]
    return np.median(hist) if len(hist) >= 15 else np.nan


def signal(b, i, p, window):
    """the trigger for session i under cell p, or None. returns (side, t_in, hi, lo)."""
    n = p["n"]
    if not (window[0] <= b.dates[i] <= window[1]) or i < HIST or not b.full(i) or not b.has[i, :n].all():
        return None
    P = pre(b)
    hi, lo, rel = (x[i] for x in P["rng"][n])
    med = trailing_median(P["rng"][n][2], i)
    if not np.isfinite(med) or med <= 0 or not np.isfinite(rel) or rel < p["mult"] * med:
        return None
    if p["floor"] > 0:
        dmed = trailing_median(P["daily_range"], i)
        if not np.isfinite(dmed) or dmed < p["floor"]:
            return None
    if hi <= lo:
        return None
    up, dn = hi * (1 + p["buf"] / 1e4), lo * (1 - p["buf"] / 1e4)
    for k in range(n, p["cutoff"]):
        if not b.has[i, k]:
            continue
        c = b.c[i, k]
        if c > up or c < dn:
            t_in = k + 1
            if t_in >= 380:
                return None
            return (1 if c > up else -1, t_in, float(hi), float(lo))
    return None


def trade(b, i, p, window):
    s = signal(b, i, p, window)
    if s is None:
        return None
    side, t_in, hi, lo = s
    rng = hi - lo
    far = lo if side > 0 else hi
    level = (hi + lo) / 2 if p["stop"] == "mid_rest" else far
    target = None
    if p["exit"] in ("2R", "3R"):
        r = float(p["exit"][0])
        target = hi + r * rng if side > 0 else lo - r * rng
    t_out = min(390, t_in + 120) if p["exit"] == "t120" else 390
    if p["stop"] != "far_close":
        return H.execute(b, H.Order(i, t_in, side, i, t_out, level, target))
    # engine-style stop: a 1-minute close beyond the far side -> exit at the next bar's open
    e, m0 = b.entry_px(i, t_in)
    if not np.isfinite(e):
        return None
    x = b.exit_px(i, t_out)
    for k in range(m0, t_out):
        if not b.has[i, k]:
            continue
        c = b.c[i, k]
        if (side > 0 and c < level) or (side < 0 and c > level):
            x = b.entry_px(i, k + 1)[0] if k + 1 < t_out else b.exit_px(i, t_out)
            break
        if target is not None and ((side > 0 and b.h[i, k] >= target) or (side < 0 and b.l[i, k] <= target)):
            op = b.o[i, k]
            x = op if (op - target) * side > 0 else target
            break
    if not np.isfinite(x):
        return None
    return H.fill(b.sym, side, b.dates[i], b.dates[i], e, x, "far_close")


def run(p, src, window):
    trades = []
    for s in NAMES:
        b = load(s, src)
        for i in range(len(b.dates)):
            t = trade(b, i, p, window)
            if t:
                trades.append(t)
    return trades


def summ(trades, months, years):
    if not trades:
        return {"n": 0, "pf": 0.0, "pf2x": 0.0, "bps": 0.0, "pnl": 0.0, "years_pos": 0, "per_year": {}, "tpm": 0.0, "worst_year": 0.0}
    pnl = np.array([t["pnl"] for t in trades])
    gross = np.array([t["gross_bps"] / 1e4 * t["entry"] * t["shares"] for t in trades])
    pnl2 = gross - 2 * (gross - pnl)                      # double the cost line
    pf = lambda v: float(v[v > 0].sum() / -v[v < 0].sum()) if (v < 0).any() else 99.0
    per_year = {}
    for y in years:
        v = pnl[[t["year"] == y for t in trades]]
        if len(v):
            per_year[str(y)] = {"n": int(len(v)), "pnl": round(float(v.sum()), 1), "pf": round(pf(v), 2)}
    daily = defaultdict(float)
    for t in trades:
        daily[t["date"]] += t["pnl"]
    return {"n": len(trades), "pf": round(pf(pnl), 3), "pf2x": round(pf(pnl2), 3), "bps": round(float(np.mean([t["bps"] for t in trades])), 1),
            "pnl": round(float(pnl.sum()), 0), "pnl2x": round(float(pnl2.sum()), 0), "years_pos": sum(1 for v in per_year.values() if v["pnl"] > 0),
            "n_years": len(per_year), "per_year": per_year, "tpm": round(len(trades) / months, 1),
            "worst_year": min((v["pnl"] for v in per_year.values()), default=0.0), "daily": dict(daily)}


def sidak_bound(daily, cells, draws=20000, alpha=0.10, seed=7):
    """one-sided (1-alpha) day-bootstrap lower bound of the window P&L, Šidák-adjusted for `cells` looks."""
    v = np.array(list(daily.values()))
    if len(v) < 10:
        return None, None
    rng = np.random.default_rng(seed)
    sums = rng.choice(v, size=(draws, len(v)), replace=True).sum(axis=1)
    a = 1 - (1 - alpha) ** (1 / cells)
    return float(np.quantile(sums, a)), float((sums <= 0).mean())


def label(p):
    parts = [f"N{p['n']}", f"m{p['mult']:g}", p["stop"]]
    if p["buf"]:
        parts.append(f"buf{p['buf']}")
    if p["exit"] != "close":
        parts.append(f"exit:{p['exit']}")
    if p["cutoff"] != 65:
        parts.append(f"cut{CUTOFF_LABEL[p['cutoff']]}")
    if p["floor"]:
        parts.append(f"floor{p['floor'] * 100:g}%")
    return " ".join(parts)


def one_at_a_time(center):
    cells = []
    for k, vals in (("buf", (10, 25)), ("exit", ("2R", "3R", "t120")), ("cutoff", (35, 95)), ("floor", (0.015, 0.025))):
        for v in vals:
            q = dict(center); q[k] = v
            cells.append(q)
    return cells


def neighbours(p, grid_by_label):
    ns, ms = (3, 5, 10, 15), (1.5, 2.0, 2.5, 3.0)
    out = []
    for dn in (-1, 1):
        j = ns.index(p["n"]) + dn
        if 0 <= j < 4:
            q = dict(p); q["n"] = ns[j]; out.append(q)
    for dm in (-1, 1):
        j = ms.index(p["mult"]) + dm
        if 0 <= j < 4:
            q = dict(p); q["mult"] = ms[j]; out.append(q)
    for s in ("far_rest", "far_close", "mid_rest"):
        if s != p["stop"]:
            q = dict(p); q["stop"] = s; out.append(q)
    return [(label(q), grid_by_label[label(q)]) for q in out if label(q) in grid_by_label]


def choose(rows):
    ok = [r for r in rows if r["tpm"] >= 6 and r["years_pos"] >= 3 and r["pf2x"] >= 1.0]
    if ok:
        return max(ok, key=lambda r: r["pf"]), False
    ok = [r for r in rows if r["tpm"] >= 4]
    return max(ok, key=lambda r: r["pf"]), True


def grid_main():
    months, years = 42, range(2022, 2026)
    core = [dict(BASE, n=n, mult=m, stop=s) for n in (3, 5, 10, 15) for m in (1.5, 2.0, 2.5, 3.0) for s in ("far_rest", "far_close", "mid_rest")]
    cells = core + one_at_a_time(BASE)
    rows, by = [], {}
    def do(p):
        r = summ(run(p, "train", TRAIN), months, years); r["label"] = label(p); r["p"] = p
        rows.append(r); by[r["label"]] = r
        print(f"{r['label']:38s} n {r['n']:4d} tpm {r['tpm']:4.1f} PF {r['pf']:.2f} 2x {r['pf2x']:.2f} yrs {r['years_pos']}/{r['n_years']} P&L {r['pnl']:+.0f}", flush=True)
    for p in cells:
        do(p)
    best_core = max((r for r in rows[:len(core)]), key=lambda r: r["pf"])
    if best_core["p"] != BASE:
        for p in one_at_a_time(best_core["p"]):
            if label(p) not in by:
                do(p)
    total_cells = PROGRAMME_CELLS + len(rows)
    for r in rows:
        lb, p0 = sidak_bound(r["daily"], total_cells)
        r["sidak_lb"], r["p_le0"] = (round(lb, 0) if lb is not None else None), (round(p0, 4) if p0 is not None else None)
    chosen, flagged = choose(rows)
    nb = neighbours(chosen["p"], by) if chosen in rows[:len(core)] else neighbours(dict(BASE, **{k: chosen["p"][k] for k in ("n", "mult", "stop")}), by)
    nb_pf = [m["pf"] for _, m in nb]
    plateau = bool(nb_pf) and float(np.median(nb_pf)) >= 1.3 and min(nb_pf) >= 1.1
    out = {"cells_run": len(rows), "programme_cells_after": total_cells, "chosen": chosen["label"], "chosen_flagged": flagged,
           "neighbours": [(l, m["pf"], m["tpm"]) for l, m in nb], "plateau": plateau,
           "cells_clearing_sidak": [r["label"] for r in rows if r["sidak_lb"] is not None and r["sidak_lb"] > 0],
           "rows": [{k: v for k, v in r.items() if k != "daily"} for r in rows]}
    os.makedirs(f"{HERE}/results", exist_ok=True)
    json.dump(out, open(f"{HERE}/results/grid.json", "w"), indent=1, default=str)
    md = ["| cell | trades/mo | PF house | PF 2x | yrs+ | P&L | worst yr | Šidák lb | P(≤0) |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['label']} | {r['tpm']} | {r['pf']:.2f} | {r['pf2x']:.2f} | {r['years_pos']}/{r['n_years']} | {r['pnl']:+.0f} | {r['worst_year']:+.0f} | {r['sidak_lb']:+.0f} | {r['p_le0']:.3f} |")
    open(f"{HERE}/results/grid.md", "w").write("\n".join(md) + "\n")
    print(f"\ncells run {len(rows)} -> programme {total_cells}; chosen {chosen['label']} ({'FLAGGED: no cell met the plateau-eligible rule' if flagged else 'by rule'})")
    print(f"neighbours: {[(l, m['pf']) for l, m in nb]} -> {'plateau' if plateau else 'lone peak'}")
    print(f"cells clearing the Šidák bound: {out['cells_clearing_sidak']}")


def validate_main(lab, src):
    g = json.load(open(f"{HERE}/results/grid.json"))
    row = next(r for r in g["rows"] if r["label"] == lab)
    p = row["p"]; p["mult"] = float(p["mult"]); p["floor"] = float(p["floor"])
    r = summ(run(p, src, VAL), 35, range(2019, 2022))          # ~35 tradable months after the 20-session history
    lb, p0 = sidak_bound(r["daily"], 1)
    r.pop("daily")
    r.update({"label": lab, "src": src, "lb90_single": round(lb, 0) if lb else None, "p_le0": round(p0, 4) if p0 else None})
    json.dump(r, open(f"{HERE}/results/validation_{src}.json", "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in r.items() if k != "per_year"}, default=str))
    print("per year:", r["per_year"])


if __name__ == "__main__":
    if sys.argv[1] == "grid":
        grid_main()
    else:
        validate_main(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "val_iex")
