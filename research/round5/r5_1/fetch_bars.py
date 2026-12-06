#!/usr/bin/env python3
"""R5-1: daily bars (split-adjusted, SIP) for the fresh universe, 2021-06-01 .. 2025-06-30 ONLY — the holdout is never
fetched. writes research/round5/r5_1/daily/<SYM>.csv (date,open,high,low,close,volume,vwap,n), same shape as
research/swing/daily. keys from the env file (scripts/lib/env.sh rule). usage: fetch_bars.py SYM [SYM ...]"""
import csv, datetime as dt, json, os, sys, time, urllib.parse, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
import db  # noqa: E402  (read_env resolves ~/.config/galactic_trading_firm/env)
OUT = Path(__file__).resolve().parent / "daily"; OUT.mkdir(exist_ok=True)
START, END = "2021-06-01", "2025-06-30"
env = {**db.read_env(), **os.environ}
HDR = {"APCA-API-KEY-ID": env["APCA_API_KEY_ID"], "APCA-API-SECRET-KEY": env["APCA_API_SECRET_KEY"], "User-Agent": "gtf-research/1"}
syms = [s for s in sys.argv[1:] if not (OUT / f"{s}.csv").exists()]
for k in range(0, len(syms), 25):
    chunk = syms[k:k + 25]; token = None; rows = {s: [] for s in chunk}
    while True:
        q = {"symbols": ",".join(chunk), "timeframe": "1Day", "start": START + "T00:00:00Z", "end": END + "T23:59:59Z",
             "adjustment": "split", "feed": "sip", "limit": 10000}
        if token: q["page_token"] = token
        req = urllib.request.Request("https://data.alpaca.markets/v2/stocks/bars?" + urllib.parse.urlencode(q), headers=HDR)
        with urllib.request.urlopen(req, timeout=60) as r: j = json.load(r)
        for s, bars in (j.get("bars") or {}).items():
            for b in bars: rows[s].append(b)
        token = j.get("next_page_token")
        if not token: break
        time.sleep(0.3)
    for s, bars in rows.items():
        with open(OUT / f"{s}.csv", "w", newline="") as fh:
            w = csv.writer(fh); w.writerow(["date", "open", "high", "low", "close", "volume", "vwap", "n"])
            for b in sorted(bars, key=lambda b: b["t"]):
                w.writerow([b["t"][:10], b["o"], b["h"], b["l"], b["c"], b["v"], b.get("vw", ""), b.get("n", "")])
        print(f"{s}: {len(bars)} bars" + (" (NONE)" if not bars else f" {bars[0]['t'][:10]}..{bars[-1]['t'][:10]}" if bars else ""))
    time.sleep(0.5)
