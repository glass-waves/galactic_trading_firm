#!/usr/bin/env python3
"""round 4, overnight-events desk: earnings-reaction continuation (PEAD) held 3/5/10 sessions as its own book.
grid pre-registered in GRID.md. train only: every series is truncated at 2025-06-30.
usage: python3 sim.py [--ledger]   (--ledger appends one line per cell to research/round4/ledger.jsonl)
writes results.json next to this file."""
import os, sys, csv, json, math, random, datetime as dt
from collections import defaultdict
from zoneinfo import ZoneInfo
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "pipeline"))
import metrics as pm, gates  # noqa: E402

SWING = os.path.join(ROOT, "research", "swing")
CUT, T0, G0 = "2025-06-30", "2022-01-03", "2023-01-01"
ET = ZoneInfo("America/New_York")
BOOK, NOTIONAL, CAP = 10_000.0, 1_000.0, 10
BPS, PSH = 3e-4, 0.005                       # house, per side
UNIVERSE = ("AAPL MSFT AMZN NVDA GOOGL META TSLA AVGO LLY JPM V MA UNH COST HD PG KO PEP XOM CVX MRK ABBV "
            "ADBE CRM NFLX AMD ORCL QCOM TXN INTC CSCO AMAT MU BAC WFC GS MS CAT DE BA GE HON UNP UPS LOW "
            "NKE SBUX MCD DIS CMCSA T VZ PFE TMO ABT DHR LIN NEE PLD").split()
FOUR = ["AAPL", "AMZN", "MSFT", "NVDA"]

# ---------------- data (truncated) ----------------
def load(sym):
    rows = [r for r in csv.DictReader(open(os.path.join(SWING, "daily", sym + ".csv"))) if r["date"] <= CUT]
    return [r["date"] for r in rows], {k: np.array([float(r[k]) for r in rows]) for k in ("open", "high", "low", "close", "volume")}
DATES, _ = load("SPY")
IDX = {d: i for i, d in enumerate(DATES)}
N = len(DATES)
DATA = {}
for s in UNIVERSE:
    d, a = load(s)
    assert d == DATES, s
    DATA[s] = a

def filings(sym):
    p = os.path.join(SWING, "earnings", sym + ".txt")
    return sorted(x.strip() for x in open(p) if x.strip() and x.strip() <= CUT)

def reaction_sessions(sym):
    """leak-free reaction session per 8-K 2.02 filing: R = f if volume(f) >= 1.8x the 20-session median, else f+1."""
    a = DATA[sym]; v = a["volume"]; out, last_f = [], -99
    for fd in filings(sym):
        f = next((k for k in range(N) if DATES[k] >= fd), None)
        if f is None or f < 21 or f - last_f <= 5: continue
        last_f = f
        R = f if v[f] >= 1.8 * np.median(v[f - 20:f]) else f + 1
        if R < N: out.append(R)
    return out
EVENTS = {s: reaction_sessions(s) for s in UNIVERSE}
EVENTS = {s: e for s, e in EVENTS.items() if e}          # XOM: no 2.02 filings -> dropped
NAMES = sorted(EVENTS)

# ---------------- signals ----------------
def c2c(s, R): c = DATA[s]["close"]; return c[R] / c[R - 1] - 1
def gap(s, R): a = DATA[s]; return a["open"][R] / a["close"][R - 1] - 1

def signals(names, side, trig, hold, sessions=None):
    """(sym, entry_idx, side, hold). sessions: dict sym -> list of trigger sessions (default: reaction sessions)."""
    out = []
    for s in names:
        for R in (sessions or EVENTS)[s]:
            x = R + hold
            if R < 1 or x >= N or DATES[R + 1] < T0: continue
            m = c2c(s, R) if trig == "c2c" else gap(s, R)
            if (side == 1 and m > 0.03) or (side == -1 and m < -0.03):
                out.append((s, R + 1, side, hold))
    return out

def nonearn_sessions(names):
    out = {}
    for s in names:
        ev = np.array(EVENTS[s])
        out[s] = [i for i in range(1, N) if not (np.abs(ev - i) <= 10).any()]
    return out

# ---------------- trade sim ----------------
def entry_time_iso(d):
    t = dt.datetime.combine(dt.date.fromisoformat(d), dt.time(9, 30), ET)
    return t.astimezone(dt.timezone.utc).isoformat()

def simulate(sig, stop=None):
    """one trade: entry at open of e, exit at close of e+hold-1 (session `hold`), optional gap-aware stop.
    returns trade row + its daily mark-to-market (close-to-close) P&L by date."""
    s, e, side, hold = sig; a = DATA[s]; o, h, l, c = a["open"], a["high"], a["low"], a["close"]
    px = o[e]; sh = math.floor(NOTIONAL / px)
    if sh < 1: return None
    x, xp, why = e + hold - 1, c[e + hold - 1], "hold"
    if stop:
        sp = px * (1 - side * stop)
        for k in range(e, e + hold):
            if k > e and (side * (o[k] - sp) <= 0): x, xp, why = k, o[k], "stop_gap"; break
            if (side == 1 and l[k] <= sp) or (side == -1 and h[k] >= sp): x, xp, why = k, sp, "stop"; break
    cost_in, cost_out = BPS * px * sh + PSH * sh, BPS * xp * sh + PSH * sh
    pnl = side * sh * (xp - px) - cost_in - cost_out
    mtm, prev = {}, px
    for k in range(e, x + 1):
        mark = xp if k == x else c[k]
        mtm[DATES[k]] = side * sh * (mark - prev) - (cost_in if k == e else 0) - (cost_out if k == x else 0)
        prev = c[k]
    worst_on = min((side * (o[k] / c[k - 1] - 1) for k in range(e + 1, x + 1)), default=0.0)
    worst_on_usd = min((side * sh * (o[k] - c[k - 1]) for k in range(e + 1, x + 1)), default=0.0)
    return {"date": DATES[x], "year": DATES[e][:4], "entry_date": DATES[e], "ticker": s,
            "direction": "Long" if side == 1 else "Short", "entry_time": entry_time_iso(DATES[e]),
            "entry_price": px, "exit_price": xp, "size": sh, "pnl": round(pnl, 4), "exit": why,
            "ret": pnl / (sh * px), "e": e, "x": x, "worst_on": worst_on, "worst_on_usd": worst_on_usd, "_mtm": mtm}

def book(sigs, cap=CAP, stop=None):
    """first-come portfolio, one position per name, `cap` concurrent slots (None = uncapped).
    a slot is free at the open of e if the holder exited at a close before e."""
    sigs = sorted(sigs, key=lambda t: (t[1], t[0]))
    open_pos, trades, max_conc, conc_days, dropped = [], [], 0, defaultdict(int), 0
    for sg in sigs:
        open_pos = [t for t in open_pos if t["x"] >= sg[1]]
        if any(t["ticker"] == sg[0] for t in open_pos): continue
        if cap is not None and len(open_pos) >= cap: dropped += 1; continue
        t = simulate(sg, stop)
        if t is None: continue
        open_pos.append(t); trades.append(t); max_conc = max(max_conc, len(open_pos))
    for t in trades:
        for k in range(t["e"], t["x"] + 1): conc_days[k] += 1
    occ = sorted(conc_days.values())
    return trades, {"max_concurrent": max(occ) if occ else 0, "p95_concurrent": occ[int(0.95 * (len(occ) - 1))] if occ else 0,
                    "mean_concurrent_when_active": round(float(np.mean(occ)), 2) if occ else 0, "dropped_by_cap": dropped}

# ---------------- reporting ----------------
SESS = sorted({dt.datetime.fromtimestamp(int(r["timestamp"]), ET).date().isoformat()
               for r in csv.DictReader(open(os.path.join(ROOT, "data", "bars_iex", "SPY.csv")))})
SESS = [d for d in SESS if T0 <= d <= CUT]
BASE = []
for r in csv.DictReader(open(os.path.join(ROOT, "research", "lab", "runs", "base__row25.train.trades.csv"))):
    if r["row_type"] != "trade" or r["date"] > CUT: continue
    r = dict(r); r["pnl"] = float(r["pnl"]); r["year"] = r["date"][:4]; BASE.append(r)

def pf(v):
    g, l = sum(x for x in v if x > 0), -sum(x for x in v if x < 0)
    return round(g / l, 3) if l > 0 else (99.99 if g > 0 else 0.0)

def mtm_series(trades, days):
    s = defaultdict(float)
    for t in trades:
        for d, v in t["_mtm"].items(): s[d] += v
    return {d: round(s.get(d, 0.0), 2) for d in days}

def summarize(trades):
    def blk(ts):
        v = [t["pnl"] for t in ts]
        v2 = pm.pnl_at_double_costs(ts)
        return {"n": len(ts), "pnl": round(sum(v), 1), "pf": pf(v), "pf_2x": pf(v2),
                "bps": round(1e4 * float(np.mean([t["ret"] for t in ts])), 1) if ts else 0.0}
    yrs = {"2022": [t for t in trades if t["year"] == "2022"], "2023": [t for t in trades if t["year"] == "2023"],
           "2024": [t for t in trades if t["year"] == "2024"], "2025h1": [t for t in trades if t["year"] == "2025"]}
    g = [t for t in trades if t["year"] >= "2023"]
    gdays = [d for d in SESS if d >= G0]
    out = {"gated": blk(g), "all": blk(trades), "years": {y: blk(v) for y, v in yrs.items()},
           "trades_per_month": round(len(g) / (len(gdays) / 21.0), 2)}
    cand = mtm_series(g, gdays); base = pm.daily_series([r for r in BASE if r["date"] >= G0], gdays)
    out["corr_row25_mtm"] = pm.pearson_corr(cand, base)
    out["corr_row25_realised"] = pm.pearson_corr(pm.daily_series(g, gdays), base)
    out["worst_overnight_pct"] = round(100 * min((t["worst_on"] for t in trades), default=0), 2)
    out["worst_overnight_usd"] = round(min((t["worst_on_usd"] for t in trades), default=0), 1)
    out["worst_day_mtm"] = round(min(mtm_series(trades, SESS).values()), 1)
    out["mtm_dd_gated"] = pm.drawdown_on_series(cand)
    out["exits"] = {k: sum(1 for t in trades if t["exit"] == k) for k in ("hold", "stop", "stop_gap")}
    return out

def gate(trades, cells):
    """gates.second_book on second_book_from_rows, with the daily-series fields (bootstrap, corr, Sharpe, dd)
    replaced by the book's close-to-close mark-to-market series (the pipeline's series is realised-at-exit)."""
    rows = [dict(t) for t in trades]
    sb = pm.second_book_from_rows(rows, BASE, SESS)
    gdays = [d for d in SESS if d >= G0]
    realised = {k: sb[k] for k in ("daily_corr", "live_sharpe", "pooled_sharpe", "live_dd", "pooled_dd")}
    realised["own_lo_note"] = sb["own_bootstrap"].get("p_le_0")
    cand = mtm_series([t for t in trades if t["year"] >= "2023"], gdays)
    base = pm.daily_series([r for r in BASE if r["date"] >= G0], gdays)
    pooled = {d: cand[d] + base[d] for d in gdays}
    sb.update({"own_bootstrap": pm.own_pnl_bootstrap(cand), "daily_corr": pm.pearson_corr(cand, base),
               "pooled_sharpe": pm.annualised_sharpe(pooled), "pooled_dd": pm.drawdown_on_series(pooled),
               "baseline_tag": "row25 train (MTM close-to-close series for the book)"})
    m = {"pf": pm.stats(rows)["pf"], "n": len(rows), "years": {}, "second_book": sb}
    g = gates.second_book(m, baseline={"pf": pm.stats(BASE)["pf"]}, cells_scanned=cells)
    return g, sb, realised

def random_control(real, hold, draws=200, seed=7):
    """per real trade, a random session of the same name in the same year, same hold, no cap; per-trade PF from 2023."""
    rng = random.Random(seed); by = defaultdict(list)
    for i in range(1, N - hold):
        by[DATES[i][:4]].append(i)
    pfs, bps = [], []
    for _ in range(draws):
        ts = []
        for t in real:
            if t["year"] < "2023": continue
            e = rng.choice(by[t["year"]])
            r = simulate((t["ticker"], e, 1 if t["direction"] == "Long" else -1, hold))
            if r: ts.append(r)
        pfs.append(pf([x["pnl"] for x in ts])); bps.append(1e4 * float(np.mean([x["ret"] for x in ts])))
    rp = pf([t["pnl"] for t in real if t["year"] >= "2023"])
    rb = 1e4 * float(np.mean([t["ret"] for t in real if t["year"] >= "2023"]))
    return {"real_pf": rp, "real_bps": round(rb, 1), "rand_pf_median": round(float(np.median(pfs)), 3),
            "rand_pf_p90": round(float(np.percentile(pfs, 90)), 3), "rand_bps_mean": round(float(np.mean(bps)), 1),
            "real_pf_percentile": round(100 * float(np.mean([p < rp for p in pfs])), 1)}

def loyo(trades):
    g = [t for t in trades if t["year"] >= "2023"]
    out = {y: pf([t["pnl"] for t in g if t["year"] != y]) for y in ("2023", "2024", "2025")}
    names = defaultdict(float)
    for t in g: names[t["ticker"]] += t["pnl"]
    top = sorted(names.items(), key=lambda kv: -kv[1])[:3]
    out["top3"] = [(k, round(v, 1)) for k, v in top]
    out["ex_top3_pf"] = pf([t["pnl"] for t in g if t["ticker"] not in dict(top)])
    out["names_positive"] = f"{sum(1 for v in names.values() if v > 0)}/{len(names)}"
    return out

def main():
    cells = {}
    for side, sn in ((1, "L"), (-1, "S")):
        for trig in ("c2c", "gap"):
            for hold in (3, 5, 10):
                cells[f"{sn}-{trig}-h{hold}"] = book(signals(NAMES, side, trig, hold))
    cells["L-c2c-h10-stop5"] = book(signals(NAMES, 1, "c2c", 10), stop=0.05)
    cells["L-gap-h10-stop5"] = book(signals(NAMES, 1, "gap", 10), stop=0.05)
    cells["S-c2c-h10-stop5"] = book(signals(NAMES, -1, "c2c", 10), stop=0.05)
    cells["L-c2c-h10-cap5"] = book(signals(NAMES, 1, "c2c", 10), cap=5)
    cells["L-c2c-h10-uncapped"] = book(signals(NAMES, 1, "c2c", 10), cap=None)
    cells["L-c2c-h10-four"] = book(signals([s for s in FOUR if s in NAMES], 1, "c2c", 10))
    ne = nonearn_sessions(NAMES)
    for hold in (3, 5, 10):
        cells[f"CTL-nonearn-c2c-h{hold}"] = book(signals(NAMES, 1, "c2c", hold, sessions=ne))
    cells["CTL-nonearn-gap-h10"] = book(signals(NAMES, 1, "gap", 10, sessions=ne))
    n_cells = len(cells) + 4                               # + the four random-session controls (GRID.md)
    R = {"cells_scanned": n_cells, "names": len(NAMES), "events": sum(len(v) for v in EVENTS.values()),
         "timing_R_eq_f_share": round(float(np.mean([any(DATES[R] >= f and DATES[R - 1] < f for f in filings(s))
                                                      for s in NAMES for R in EVENTS[s]])), 3),
         "four_timing": {s: [DATES[R] for R in EVENTS[s]][-4:] for s in FOUR}, "cells": {}, "controls": {}}
    for k, (tr, occ) in cells.items():
        R["cells"][k] = {**summarize(tr), "slots": occ}
    for hold in (3, 5, 10):
        R["controls"][f"CTL-rand-h{hold}"] = random_control(cells[f"L-c2c-h{hold}"][0], hold)
    R["controls"]["CTL-rand-gap-h10"] = random_control(cells["L-gap-h10"][0], 10)
    R["loyo"] = {k: loyo(cells[k][0]) for k in ("L-c2c-h10", "L-gap-h10", "L-c2c-h5", "S-c2c-h10")}
    R["gate"] = {}
    for k in ("L-c2c-h10", "L-gap-h10", "L-c2c-h10-stop5", "L-gap-h10-stop5", "L-c2c-h5", "S-c2c-h10", "L-c2c-h10-uncapped"):
        g, sb, realised = gate(cells[k][0], n_cells)
        R["gate"][k] = {"pass": g["pass"], "checks": [(c["name"], c["value"], c["ok"]) for c in g["checks"]],
                        "realised_series_view": realised,
                        "mtm": {x: sb[x] for x in ("daily_corr", "live_sharpe", "pooled_sharpe", "live_dd", "pooled_dd")}}
    json.dump(R, open(os.path.join(HERE, "results.json"), "w"), indent=1, default=str)
    if "--ledger" in sys.argv:
        with open(os.path.join(ROOT, "research", "round4", "ledger.jsonl"), "a") as fh:
            for k, v in R["cells"].items():
                fh.write(json.dumps({"desk": "overnight-events", "cell": k, "instrument": "59-name daily (58 w/ 8-K), 1-10 session hold",
                                     "window": "train; gated 2023-01-01..2025-06-30", "n": v["gated"]["n"], "pnl": v["gated"]["pnl"],
                                     "pf": v["gated"]["pf"], "pf_2x": v["gated"]["pf_2x"],
                                     "years": {y: v["years"][y]["pnl"] for y in v["years"]}, "corr_row25": v["corr_row25_mtm"],
                                     "trades_per_month": v["trades_per_month"],
                                     "note": f"$1k/position, cap {('none' if 'uncapped' in k else 5 if 'cap5' in k else 10)}; corr = MTM close-to-close; max conc {v['slots']['max_concurrent']}"}) + "\n")
            for k, v in R["controls"].items():
                fh.write(json.dumps({"desk": "overnight-events", "cell": k, "instrument": "59-name daily", "window": "train; gated 2023-01-01..2025-06-30",
                                     "n": None, "pnl": None, "pf": v["rand_pf_median"], "pf_2x": None, "years": {}, "corr_row25": None,
                                     "trades_per_month": None, "note": f"random-session control, 200 draws; real PF {v['real_pf']} at pctile {v['real_pf_percentile']}"}) + "\n")
    # console
    print(f"cells {n_cells}, names {len(NAMES)}, events {R['events']}, R=f share {R['timing_R_eq_f_share']}")
    print(f"{'cell':24s} {'n':>4s} {'pnl':>7s} {'pf':>5s} {'pf2x':>5s} {'bps':>6s} | 2022 | 2023 | 2024 | 2025h1 | t/mo corr worstON% slots")
    for k, v in R["cells"].items():
        gg = v["gated"]; y = v["years"]
        print(f"{k:24s} {gg['n']:4d} {gg['pnl']:7.0f} {gg['pf']:5.2f} {gg['pf_2x']:5.2f} {gg['bps']:6.1f} | "
              + " | ".join(f"{y[q]['pnl']:+.0f}/{y[q]['n']}/{y[q]['pf']:.2f}" for q in ("2022", "2023", "2024", "2025h1"))
              + f" | {v['trades_per_month']} {v['corr_row25_mtm']:+.2f} {v['worst_overnight_pct']} {v['slots']['max_concurrent']}/{v['slots']['dropped_by_cap']}")
    for k, v in R["controls"].items(): print(k, v)
    for k, v in R["loyo"].items(): print("loyo", k, v)
    for k, v in R["gate"].items():
        print("GATE", k, "PASS" if v["pass"] else "FAIL", [(c[0], c[1]) for c in v["checks"] if not c[2]], v["mtm"])

if __name__ == "__main__":
    main()
