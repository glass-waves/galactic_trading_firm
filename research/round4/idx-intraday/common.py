"""shared loader / trade pricing / gate wrapper for the idx-intraday desk (round 4). train window only:
every series is cut at 2025-06-30 on load, nothing after it is ever read into memory."""
import csv, datetime as dt, json, math, sys
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
from pipeline import metrics as pm, gates  # noqa: E402

ET, UTC = ZoneInfo("America/New_York"), dt.timezone.utc
START, END = dt.date(2022, 1, 3), dt.date(2025, 6, 30)
END_TS = int(dt.datetime(2025, 7, 1, 4, 0, tzinfo=UTC).timestamp())   # midnight ET 07-01, nothing later is read
BOOK, POS_FRAC = 10000.0, 0.10
BPS, PER_SH = 3.0, 0.005           # house, per side
LEDGER = ROOT / "research" / "round4" / "ledger.jsonl"
DESK = "idx-intraday"
_cache = {}


def load(sym):
    """{date: dict(o,h,l,c,v arrays of len 390 indexed by minute since 09:30, have=bool mask)}; ffilled close."""
    if sym in _cache:
        return _cache[sym]
    days = {}
    with open(ROOT / "data" / "bars_iex" / f"{sym}.csv") as f:
        r = csv.reader(f); next(r)
        for row in r:
            t = int(row[0])
            if t >= END_TS:
                break
            e = dt.datetime.fromtimestamp(t, ET)
            m = e.hour * 60 + e.minute - 570
            if not 0 <= m < 390:
                continue
            d = e.date()
            if d < START:
                continue
            a = days.get(d)
            if a is None:
                a = days[d] = np.full((5, 390), np.nan)
            a[:, m] = [float(x) for x in row[1:6]]
    out = {}
    for d, a in days.items():
        have = ~np.isnan(a[3])
        if have.sum() < 100:          # broken sessions (XLK/SMH IEX prints only ~50-65 % of minutes)
            continue
        c = a[3].copy()
        idx = np.where(have, np.arange(390), 0); np.maximum.accumulate(idx, out=idx)
        c = c[idx]
        if np.isnan(c[0]):
            c[:np.argmax(have)] = a[0][np.argmax(have)]
        out[d] = {"o": a[0], "h": a[1], "l": a[2], "c": c, "v": np.nan_to_num(a[4]), "have": have, "craw": a[3]}
    _cache[sym] = out
    return out


def fill(day, m):
    """open of the first real bar at minute >= m (no look-ahead), else last close."""
    have = day["have"]
    for k in range(m, 390):
        if have[k]:
            return float(day["o"][k]), k
    return float(day["c"][-1]), 389


def session_open(day):
    k = int(np.argmax(day["have"]))
    return float(day["o"][k])


def utc_iso(d, m):
    e = dt.datetime(d.year, d.month, d.day, 9, 30, tzinfo=ET) + dt.timedelta(minutes=m)
    return e.astimezone(UTC).isoformat()


def trade(d, sym, side, m_in, px_in, px_out, notional=BOOK * POS_FRAC, cost_mult=1.0):
    sh = max(1, int(notional // px_in))
    gross = side * (px_out - px_in) * sh
    cost = cost_mult * (BPS / 1e4 * (px_in + px_out) * sh + 2 * PER_SH * sh)
    return {"date": d.isoformat(), "year": str(d.year), "ticker": sym, "direction": "Long" if side > 0 else "Short",
            "entry_time": utc_iso(d, m_in), "entry_price": px_in, "exit_price": px_out, "size": sh,
            "pnl": gross - cost, "gross": gross}


def spy_sessions():
    return sorted(d.isoformat() for d in load("SPY"))


def base_rows():
    out = []
    with open(ROOT / "research/lab/runs/base__row25.train.trades.csv") as f:
        for r in csv.DictReader(f):
            if r["row_type"] != "trade" or r["date"] > "2025-06-30":
                continue
            r = dict(r); r["pnl"] = float(r["pnl"]); r["year"] = r["date"][:4]
            out.append(r)
    return out


def summary(rows):
    def pf(xs):
        w = sum(x for x in xs if x > 0); l = -sum(x for x in xs if x < 0)
        return round(w / l, 3) if l > 0 else (99.0 if w > 0 else 0.0)
    g = [r for r in rows if r["year"] >= "2023"]
    yrs = {}
    for y in ("2022", "2023", "2024", "2025"):
        ry = [r for r in rows if r["year"] == y]
        yrs[y] = {"n": len(ry), "pnl": round(sum(r["pnl"] for r in ry), 1)}
    p2 = pm.pnl_at_double_costs(g)
    months = len([d for d in spy_sessions() if d >= "2023"]) / 21.0
    bps = [1e4 * r["pnl"] / (r["entry_price"] * r["size"]) for r in g]
    gbps = [1e4 * r["gross"] / (r["entry_price"] * r["size"]) for r in g if "gross" in r]
    return {"n": len(g), "pnl": round(sum(r["pnl"] for r in g), 1), "pf": pf([r["pnl"] for r in g]),
            "pf_2x": pf(p2), "years": yrs, "trades_per_month": round(len(g) / months, 2),
            "net_bps": round(float(np.mean(bps)), 2) if bps else 0.0,
            "gross_bps": round(float(np.mean(gbps)), 2) if gbps else 0.0}


_BASE = None


def corr_row25(rows):
    global _BASE
    if _BASE is None:
        _BASE = base_rows()
    days = [d for d in spy_sessions() if d >= "2023"]
    return pm.pearson_corr(pm.daily_series([r for r in rows if r["year"] >= "2023"], days),
                           pm.daily_series([r for r in _BASE if r["year"] >= "2023"], days))


def ledger(cell, instrument, rows, note):
    s = summary(rows)
    line = {"desk": DESK, "cell": cell, "instrument": instrument, "window": "train 2022-01-03..2025-06-30 (gated 2023→)",
            "n": s["n"], "pnl": s["pnl"], "pf": s["pf"], "pf_2x": s["pf_2x"], "years": s["years"],
            "corr_row25": corr_row25(rows), "trades_per_month": s["trades_per_month"],
            "note": f"net {s['net_bps']:+.1f} / gross {s['gross_bps']:+.1f} bps/trade; " + note}
    with open(LEDGER, "a") as f:
        f.write(json.dumps(line) + "\n")
    return line


def gate(rows, cells_scanned):
    global _BASE
    if _BASE is None:
        _BASE = base_rows()
    sb = pm.second_book_from_rows(rows, _BASE, spy_sessions())
    sb["baseline_tag"] = "row25 train"
    own = pm.stats(rows)
    m = {"pf": own["pf"], "n": own["n"], "years": {y: pm.stats([r for r in rows if r["year"] == y]) for y in ("2022",)},
         "second_book": sb}
    g = gates.second_book(m, baseline={"pf": pm.stats(_BASE)["pf"]}, cells_scanned=cells_scanned)
    lines = [f"second-book gate: {'PASS' if g['pass'] else 'FAIL'} — own {sb['own']['pnl']:+.0f} / {sb['own']['n']} / PF "
             f"{sb['own']['pf']:.2f} · 2x PF {sb['pf_2x_costs']:.2f} · corr {sb['daily_corr']:+.2f} · pooled Sharpe "
             f"{sb['pooled_sharpe']:.2f} vs {sb['live_sharpe']:.2f} · pooled dd {sb['pooled_dd']:+.0f} vs {sb['live_dd']:+.0f}"]
    for c in g["checks"]:
        lines.append(f"  {'ok  ' if c['ok'] else 'FAIL'} {c['name']} = {c['value']} ({c['threshold']})")
    return g, "\n".join(lines)
