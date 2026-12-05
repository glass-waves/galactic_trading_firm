#!/usr/bin/env python3
"""round 4 — overnight-calendar desk. runs the 37 cells registered in GRID.md on the train window only.

python3 research/round4/overnight-calendar/run.py            # prints results, writes results.json
python3 research/round4/overnight-calendar/run.py --ledger   # also appends one line per cell to research/round4/ledger.jsonl
"""
import csv, json, math, random, sys, datetime as dt
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
import metrics as pm  # noqa: E402
import gates  # noqa: E402

ET = ZoneInfo("US/Eastern")
START, END = "2022-01-03", "2025-06-30"     # train; nothing after END is read
GATED = "2023"
DESK = "overnight-calendar"
NOTIONAL = 1000.0                            # 10 % of a 10k book
BPS, PERSH = 3.0, 0.005                      # house costs per side
FOMC = set("""2022-01-26 2022-03-16 2022-05-04 2022-06-15 2022-07-27 2022-09-21 2022-11-02 2022-12-14
2023-02-01 2023-03-22 2023-05-03 2023-06-14 2023-07-26 2023-09-20 2023-11-01 2023-12-13
2024-01-31 2024-03-20 2024-05-01 2024-06-12 2024-07-31 2024-09-18 2024-11-07 2024-12-18
2025-01-29 2025-03-19 2025-05-07 2025-06-18""".split())
N_CELLS = 37


# ------------------------------------------------------------------ data (truncated at END)
def daily_from_file(path):
    out = {}
    for r in csv.DictReader(open(path)):
        if r["date"] <= END:
            out[r["date"]] = {"open": float(r["open"]), "close": float(r["close"])}
    return out


def daily_from_1m(path, want_1530=False):
    """RTH open = first bar at/after 09:30 (within 5 min), close = close of the last bar before 16:00."""
    days = {}
    for r in csv.reader(open(path)):
        if r[0] == "timestamp":
            continue
        t = dt.datetime.fromtimestamp(int(r[0]), ET)
        d = t.strftime("%Y-%m-%d")
        if d > END:
            break
        m = t.hour * 60 + t.minute
        if m < 570 or m >= 960:
            continue
        e = days.setdefault(d, {"open": None, "omin": 9999, "close": None, "cmin": -1, "p1530": None})
        if m < e["omin"]:
            e["omin"], e["open"] = m, float(r[1])
        if m > e["cmin"]:
            e["cmin"], e["close"] = m, float(r[4])
        if m == 930:
            e["p1530"] = float(r[1])
    return {d: e for d, e in days.items() if e["omin"] <= 575 and e["close"]}


def load():
    spy = daily_from_file(ROOT / "research/swing/daily/SPY.csv")
    spy1m = daily_from_1m(ROOT / "data/bars/SPY.csv")
    for d, e in spy1m.items():
        if d in spy:
            spy[d]["p1530"] = e["p1530"]
            spy[d]["c1559"] = e["close"]
    data = {"SPY": spy, "QQQ": daily_from_1m(ROOT / "data/bars/QQQ.csv"), "IWM": daily_from_1m(ROOT / "data/bars_iex/IWM.csv")}
    sessions = sorted(spy)  # NYSE sessions = the dates in the SPY daily file
    return data, sessions


# ------------------------------------------------------------------ trades
def cost(px, sh, mult=1.0):
    return mult * (BPS / 1e4 * px * sh + PERSH * sh)


def iso_et(d, hm):
    h, m = hm
    return dt.datetime.combine(dt.date.fromisoformat(d), dt.time(h, m), ET).astimezone(dt.timezone.utc).isoformat()


def make_trade(sym, px, sessions, i_in, in_kind, i_out, out_kind, ticker_sessions):
    """buy at sessions[i_in] {open|close|p1530}, sell at sessions[i_out] {open|close}. returns the trade row with its
    close-to-close mark-to-market path, or None when a needed bar is missing."""
    path = sessions[i_in:i_out + 1]
    if any(d not in px for d in path):
        return None
    e_px = px[path[0]].get(in_kind)
    x_px = px[path[-1]].get(out_kind)
    if not e_px or not x_px:
        return None
    sh = math.floor(NOTIONAL / e_px)
    gross = sh * (x_px - e_px)
    c1 = cost(e_px, sh) + cost(x_px, sh)
    pnl = gross - c1
    # MTM: marks at each session close; an overnight close→open trade books on its exit session
    mtm = defaultdict(float)
    if len(path) == 1:
        mtm[path[0]] += pnl
    elif out_kind == "open" and len(path) == 2:
        mtm[path[1]] += pnl
    else:
        prev = e_px
        mtm[path[0]] -= cost(e_px, sh)
        for d in path[1:-1]:
            mtm[d] += sh * (px[d]["close"] - prev)
            prev = px[d]["close"]
        mtm[path[-1]] += sh * (x_px - prev) - cost(x_px, sh)
    hm = {"open": (9, 30), "close": (15, 59), "p1530": (15, 30)}[in_kind]
    return {"date": path[0], "year": path[0][:4], "ticker": sym, "direction": "Long", "entry_time": iso_et(path[0], hm),
            "entry_price": e_px, "exit_price": x_px, "size": sh, "pnl": round(pnl, 4), "gross": round(gross, 4),
            "ret": x_px / e_px - 1, "exit_date": path[-1], "mtm": dict(mtm), "n_sess": len(path) - 1}


def month_index(sessions):
    """per session: (position in its month from the start 1.., from the end −1..)."""
    by_m = defaultdict(list)
    for i, d in enumerate(sessions):
        by_m[d[:7]].append(i)
    pos = {}
    for m, idx in by_m.items():
        for k, i in enumerate(idx):
            pos[i] = (k + 1, k - len(idx))
    return by_m, pos


def tom_trades(sym, px, sessions, a, b):
    """return-day window [a,b] around each month turn: day −1 = last session of month m, +1 = first of m+1."""
    by_m, _ = month_index(sessions)
    months = sorted(by_m)
    out = []
    for m0, m1 in zip(months, months[1:]):
        last = by_m[m0][-1]
        first = by_m[m1][0]           # = last + 1
        day_idx = lambda k: last + 1 + k if k < 0 else first + k - 1  # noqa: E731
        i_a, i_b = day_idx(a), day_idx(b)
        i_in = i_a - 1
        if i_in < 0 or i_b >= len(sessions):
            continue
        t = make_trade(sym, px, sessions, i_in, "close", i_b, "close", None)
        if t:
            out.append(t)
    return out


def midmonth_trades(sym, px, sessions, s0=10, s1=13):
    by_m, _ = month_index(sessions)
    out = []
    for m, idx in sorted(by_m.items()):
        if len(idx) < s1:
            continue
        i_in, i_out = idx[s0 - 1] - 1, idx[s1 - 1]
        if i_in < 0:
            continue
        t = make_trade(sym, px, sessions, i_in, "close", i_out, "close", None)
        if t:
            out.append(t)
    return out


def overnight_trades(sym, px, sessions, filt=None):
    out = []
    for i in range(len(sessions) - 1):
        d = sessions[i]
        if d not in px or sessions[i + 1] not in px:
            continue
        if filt and not filt(i):
            continue
        t = make_trade(sym, px, sessions, i, "close", i + 1, "open", None)
        if t:
            out.append(t)
    return out


def intraday_trades(sym, px, sessions):
    out = []
    for i, d in enumerate(sessions):
        t = make_trade(sym, px, sessions, i, "open", i, "close", None) if d in px else None
        if t:
            out.append(t)
    return out


def one_session(sym, px, sessions, targets):
    """close of the session before each target → close of the target."""
    out = []
    for i, d in enumerate(sessions):
        if d in targets and i >= 1:
            t = make_trade(sym, px, sessions, i - 1, "close", i, "close", None)
            if t:
                out.append(t)
    return out


# ------------------------------------------------------------------ stats
def pf(vals):
    w = sum(v for v in vals if v > 0)
    l = -sum(v for v in vals if v < 0)
    return round(w / l, 3) if l > 0 else (99.0 if w > 0 else 0.0)


def pnl2x(t):
    return t["pnl"] - cost(t["entry_price"], t["size"]) - cost(t["exit_price"], t["size"])


def yr_key(d):
    y = d[:4]
    return "2025h1" if y == "2025" else y


def summarize(trades, base_series, sessions):
    yrs = {}
    for y in ("2022", "2023", "2024", "2025h1"):
        tt = [t for t in trades if yr_key(t["date"]) == y]
        yrs[y] = {"n": len(tt), "pnl": round(sum(t["pnl"] for t in tt), 1), "pf": pf([t["pnl"] for t in tt]),
                  "pf_2x": pf([pnl2x(t) for t in tt])}
    g = [t for t in trades if t["date"][:4] >= GATED]
    mtm = mtm_series(trades, sessions)
    worst = min(trades, key=lambda t: t["ret"]) if trades else None
    return {
        "n": len(trades), "n_gated": len(g),
        "pnl": round(sum(t["pnl"] for t in trades), 1), "pnl_gated": round(sum(t["pnl"] for t in g), 1),
        "gross_gated": round(sum(t["gross"] for t in g), 1),
        "pf": pf([t["pnl"] for t in g]), "pf_2x": pf([pnl2x(t) for t in g]), "pf_gross": pf([t["gross"] for t in g]),
        "mean_bps_gross": round(1e4 * sum(t["ret"] for t in g) / len(g), 2) if g else None,
        "years": yrs,
        "corr_row25": pm.pearson_corr(mtm, base_series),
        "trades_per_month": round(len(g) / (len([d for d in sessions if d[:4] >= GATED]) / 21.0), 2),
        "worst_trade_ret_pct": round(100 * worst["ret"], 2) if worst else None,
        "worst_trade_date": worst["date"] if worst else None,
    }


def mtm_series(trades, sessions):
    s = {d: 0.0 for d in sessions}
    for t in trades:
        for d, v in t["mtm"].items():
            if d in s:
                s[d] += v
    return {d: round(v, 2) for d, v in s.items()}


def random_control(px, sessions, trades, hold, n_draw=5000, seed=7):
    """random `hold`-session close-to-close holds, same count as `trades`; p = share of draws whose mean net
    return >= the cell's mean net return."""
    rets = []
    days = [i for i in range(1, len(sessions) - hold) if sessions[i - 1] >= START]
    for i in range(1, len(sessions) - hold + 1):
        a, b = sessions[i - 1], sessions[i - 1 + hold]
        if a in px and b in px and a >= START:
            sh = math.floor(NOTIONAL / px[a]["close"])
            rets.append(sh * (px[b]["close"] - px[a]["close"]) - cost(px[a]["close"], sh) - cost(px[b]["close"], sh))
    k = len(trades)
    cell = sum(t["pnl"] for t in trades) / k
    rng = random.Random(seed)
    draws = [sum(rng.choice(rets) for _ in range(k)) / k for _ in range(n_draw)]
    p = sum(1 for v in draws if v >= cell) / n_draw
    draws.sort()
    return {"cell_mean_pnl": round(cell, 3), "random_mean_pnl": round(sum(rets) / len(rets), 3),
            "random_p95": round(draws[int(0.95 * n_draw)], 3), "p_value": round(p, 4), "pool": len(rets), "k": k, "days": len(days)}


def gate(trades, base_rows, base_series_full, sessions_gated):
    rows = [{k: t[k] for k in ("date", "year", "ticker", "direction", "entry_time", "entry_price", "size", "pnl")} for t in trades]
    sb = pm.second_book_from_rows(rows, base_rows, sessions_gated)
    # daily series = close-to-close mark-to-market (not P&L booked on the entry day)
    days = [d for d in sessions_gated if d[:4] >= GATED]
    cand = mtm_series(trades, days)
    base = {d: base_series_full.get(d, 0.0) for d in days}
    pooled = {d: round(cand[d] + base[d], 2) for d in days}
    sb["own_bootstrap"] = pm.own_pnl_bootstrap(cand)
    sb["daily_corr"] = pm.pearson_corr(cand, base)
    sb["pooled_sharpe"] = pm.annualised_sharpe(pooled)
    sb["live_sharpe"] = pm.annualised_sharpe(base)
    sb["pooled_dd"] = pm.drawdown_on_series(pooled)
    sb["live_dd"] = pm.drawdown_on_series(base)
    sb["baseline_tag"] = "row25 (train)"
    m = {"pf": pm.stats(rows)["pf"], "n": len(rows), "years": {}, "second_book": sb}
    g = gates.second_book(m, baseline={"pf": 1.0}, cells_scanned=N_CELLS)
    return g, sb


# ------------------------------------------------------------------ main
def main():
    data, sessions = load()
    sessions_tr = [d for d in sessions if d >= START]
    iex_sessions = [d for d in pm.sessions(ROOT / "data/bars_iex/SPY.csv")]
    iex_sessions = [d.isoformat() for d in iex_sessions if START <= d.isoformat() <= END]
    base_rows = []
    for r in csv.DictReader(open(ROOT / "research/lab/runs/base__row25.train.trades.csv")):
        if r["row_type"] == "trade" and START <= r["date"] <= END:
            r["pnl"] = float(r["pnl"])
            r["year"] = r["date"][:4]
            base_rows.append(r)
    base_series = pm.daily_series(base_rows, sessions_tr)

    # SPY official close vs the 15:59 1m close (the MOC proxy used for QQQ/IWM)
    diffs = [abs(e["close"] / e["c1559"] - 1) * 1e4 for d, e in data["SPY"].items() if e.get("c1559") and d >= START]
    calib = {"spy_official_vs_1559_close_bps_mean": round(sum(diffs) / len(diffs), 2), "p95": round(sorted(diffs)[int(.95 * len(diffs))], 2)}

    cells = []

    def add(cid, sym, trades, note, control=False, extra=None):
        trades = [t for t in trades if t["date"] >= START]
        s = summarize(trades, base_series, sessions_tr)
        c = {"cell": cid, "instrument": sym, "control": control, "note": note, **s}
        if extra:
            c.update(extra)
        if trades and not control:
            g, sb = gate(trades, base_rows, base_series, iex_sessions)
            c["gate_pass"] = g["pass"]
            c["gate_checks"] = [(x["name"], x["value"], x["ok"]) for x in g["checks"]]
            c["gate_corr_mtm"] = sb["daily_corr"]
        cells.append(c)
        return c

    syms = ["SPY", "QQQ", "IWM"]
    tom = {}
    for sym in syms:
        px = data[sym]
        for cid, (a, b) in {"A1_tom_m1_p3": (-1, 3), "A2_tom_m1_p1": (-1, 1), "A3_tom_m1_p2": (-1, 2), "A4_tom_m4_p3": (-4, 3)}.items():
            tr = tom_trades(sym, px, sessions, a, b)
            tom[(cid, sym)] = tr
            add(cid, sym, tr, f"ToM return days [{a},+{b}] close-to-close")
    for sym in syms:
        add("A5_mid_10_13", sym, midmonth_trades(sym, data[sym], sessions), "control: sessions 10..13 of the month", True)
    for sym in syms:
        tr = tom[("A1_tom_m1_p3", sym)]
        tr = [t for t in tr if t["date"] >= START]
        rc = random_control(data[sym], sessions, [t for t in tr if t["date"][:4] >= GATED], 4)
        rc_all = random_control(data[sym], sessions, tr, 4)
        add("A6_random4", sym, [], "control: random 4-session holds vs A1 (5,000 draws)", True, {"random_gated": rc, "random_train": rc_all})
    # A7 month of year
    tr = [t for t in tom[("A1_tom_m1_p3", "SPY")] if t["date"] >= START]
    bym = defaultdict(float)
    for t in tr:
        bym[t["exit_date"][5:7]] += t["pnl"]
    best = max(bym, key=bym.get)
    add("A7_month_of_year", "SPY", [], "control: A1 SPY by month (exit month)", True,
        {"by_month": {k: round(v, 1) for k, v in sorted(bym.items())}, "best_month": best,
         "pf_ex_best_month": pf([t["pnl"] for t in tr if t["exit_date"][5:7] != best]),
         "pnl_ex_best_month": round(sum(t["pnl"] for t in tr if t["exit_date"][5:7] != best), 1)})

    for sym in syms:
        px = data[sym]
        add("B1_overnight_all", sym, overnight_trades(sym, px, sessions_tr), "close→next open, every session")
    for sym in syms:
        px = data[sym]
        # decision on the official close vs the prior official close (MOC decided on the print — ~1 min look-ahead, see report)
        f = lambda i, px=px: i >= 1 and sessions_tr[i - 1] in px and px[sessions_tr[i]]["close"] < px[sessions_tr[i - 1]]["close"]  # noqa: E731
        add("B2_overnight_after_down", sym, overnight_trades(sym, px, sessions_tr, f), "close→open after a down close")
    for sym in syms:
        px = data[sym]
        f = lambda i: dt.date.fromisoformat(sessions_tr[i]).weekday() <= 3  # noqa: E731
        add("B3_overnight_mon_thu", sym, overnight_trades(sym, px, sessions_tr, f), "close→open, Mon–Thu entries")
    add("B4_intraday_leg", "SPY", intraday_trades("SPY", data["SPY"], sessions_tr), "control: open→close every session", True)

    by_m, _ = month_index(sessions)
    month_ends = {sessions[idx[-1]] for m, idx in by_m.items() if idx[-1] + 1 < len(sessions) or sessions[idx[-1]] == END}
    for sym in syms:
        add("C1_month_end_day", sym, one_session(sym, data[sym], sessions, month_ends), "close(d−2)→close(d−1), last session of month")
    q_ends = {d for d in month_ends if d[5:7] in ("03", "06", "09", "12")}
    add("C2_quarter_end_day", "SPY", one_session("SPY", data["SPY"], sessions, q_ends), "quarter-end session only")
    c3 = []
    for i, d in enumerate(sessions):
        if d in month_ends and d >= START and data["SPY"][d].get("p1530"):
            t = make_trade("SPY", data["SPY"], sessions, i, "p1530", i, "close", None)
            if t:
                c3.append(t)
    add("C3_month_end_last30", "SPY", c3, "15:30→close on the month-end session (intraday: outside this desk's scope)")

    # pre-holiday: a weekday that is not a session, between two sessions → the session before it
    sset = set(sessions)
    pre_hol = set()
    for i in range(len(sessions) - 1):
        a, b = dt.date.fromisoformat(sessions[i]), dt.date.fromisoformat(sessions[i + 1])
        d = a + dt.timedelta(days=1)
        while d < b:
            if d.weekday() < 5 and d.isoformat() not in sset:
                pre_hol.add(sessions[i])
            d += dt.timedelta(days=1)
    pre_hol_tr = one_session("SPY", data["SPY"], sessions, pre_hol)
    add("D1_pre_holiday", "SPY", pre_hol_tr, "close before → close of the pre-holiday session", extra={"dates": sorted(t["exit_date"] for t in pre_hol_tr)})
    after_fomc = {sessions[i + 1] for i, d in enumerate(sessions[:-1]) if d in FOMC}
    add("D2_fomc_close_next_close", "SPY", one_session("SPY", data["SPY"], sessions, after_fomc), "FOMC-day close → next close")
    rcs = {}
    for c in cells:
        if c["cell"] in ("C1_month_end_day", "C2_quarter_end_day", "D1_pre_holiday", "D2_fomc_close_next_close") and c["instrument"] == "SPY":
            src = {"C1_month_end_day": one_session("SPY", data["SPY"], sessions, month_ends),
                   "C2_quarter_end_day": one_session("SPY", data["SPY"], sessions, q_ends),
                   "D1_pre_holiday": pre_hol_tr,
                   "D2_fomc_close_next_close": one_session("SPY", data["SPY"], sessions, after_fomc)}[c["cell"]]
            src = [t for t in src if t["date"] >= START]
            rcs[c["cell"]] = {"train": random_control(data["SPY"], sessions, src, 1),
                              "gated": random_control(data["SPY"], sessions, [t for t in src if t["date"][:4] >= GATED], 1)}
    add("D3_random1", "SPY", [], "control: random 1-session close-to-close holds (5,000 draws)", True, {"random": rcs})

    out = {"calibration": calib, "n_cells": len(cells), "cells": cells}
    (Path(__file__).parent / "results.json").write_text(json.dumps(out, indent=1, default=str))
    for c in cells:
        y = " ".join(f"{k}:{v['pnl']:+.0f}/{v['n']}/{v['pf']:.2f}" for k, v in c["years"].items())
        g = "" if "gate_pass" not in c else (" GATE " + ("PASS" if c["gate_pass"] else "fail:" + ",".join(n for n, v, ok in c["gate_checks"] if not ok)))
        print(f"{c['cell']:<28} {c['instrument']:<4} n23+={c['n_gated']:<4} pnl23+={c['pnl_gated']:+8.1f} PF={c['pf']:.2f} 2x={c['pf_2x']:.2f} "
              f"gross={c['pf_gross']:.2f} bps={c['mean_bps_gross']} corr={c['corr_row25']:+.3f} worst={c['worst_trade_ret_pct']} | {y}{g}")
        for k in ("random_gated", "random_train", "by_month", "pf_ex_best_month", "random"):
            if k in c:
                print("    ", k, c[k])
    print(calib)
    if "--ledger" in sys.argv:
        with open(ROOT / "research/round4/ledger.jsonl", "a") as f:
            for c in cells:
                note = c["note"] + (" [control]" if c["control"] else "")
                for k in ("random_gated", "random", "pf_ex_best_month"):
                    if k in c:
                        note += f" {k}={json.dumps(c[k])}"
                f.write(json.dumps({"desk": DESK, "cell": f"{c['cell']}:{c['instrument']}", "instrument": c["instrument"],
                                    "window": f"train {START}..{END}; gated from {GATED}", "n": c["n_gated"], "pnl": c["pnl_gated"],
                                    "pf": c["pf"], "pf_2x": c["pf_2x"], "years": c["years"], "corr_row25": c["corr_row25"],
                                    "trades_per_month": c["trades_per_month"], "note": note}) + "\n")


if __name__ == "__main__":
    main()
