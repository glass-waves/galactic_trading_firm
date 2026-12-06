#!/usr/bin/env python3
"""R5-1: 8-K item 2.02 (results of operations) acceptance timestamps from EDGAR for a list of tickers.

writes research/round5/r5_1/earnings/<SYM>.csv with `accepted_et,filing_date,accession` per filing (2021-06 .. 2025-06-30,
the holdout is never read). the reaction session is the first regular session after `accepted_et`.

the SEC requires a User-Agent that names the requester and a contact address. this script never embeds one: it reads
SEC_USER_AGENT from the environment (the env file, ~/.config/galactic_trading_firm/env) and refuses to run without it.
usage: SEC_USER_AGENT="<name> <contact>" fetch_8k.py SYM [SYM ...]   (or put SEC_USER_AGENT=... in the env file)
rate: <= 8 requests/second per SEC fair-access policy; this script sleeps 0.15 s between calls."""
import csv, datetime as dt, json, os, sys, time, urllib.request, zoneinfo
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
import db  # noqa: E402
OUT = Path(__file__).resolve().parent / "earnings"; OUT.mkdir(exist_ok=True)
ET = zoneinfo.ZoneInfo("America/New_York")
START, END = dt.date(2021, 6, 1), dt.date(2025, 6, 30)
env = {**db.read_env(), **os.environ}
UA = env.get("SEC_USER_AGENT", "").strip()
if not UA or "@" not in UA:
    sys.exit("SEC_USER_AGENT is not set (needs '<name> <contact address>'); add it to the env file — nothing fetched")
HDR = {"User-Agent": UA, "Accept-Encoding": "gzip, deflate", "Host": "data.sec.gov"}


def get(url, host=None):
    h = dict(HDR)
    if host: h["Host"] = host
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            import gzip; raw = gzip.decompress(raw)
        return json.loads(raw)


tickers = {t.upper().replace(".", "-") for t in sys.argv[1:]}
cmap = get("https://www.sec.gov/files/company_tickers.json", host="www.sec.gov")
cik = {v["ticker"].upper(): int(v["cik_str"]) for v in cmap.values()}
time.sleep(0.15)
for t in sorted(tickers):
    c = cik.get(t)
    if c is None:
        print(f"{t}: no CIK in company_tickers.json — dropped"); continue
    sub = get(f"https://data.sec.gov/submissions/CIK{c:010d}.json")
    time.sleep(0.15)
    recent = sub.get("filings", {}).get("recent", {})
    pages = [recent] + [get("https://data.sec.gov/submissions/" + f["name"]) for f in sub.get("filings", {}).get("files", [])]
    rows = []
    for pg in pages:
        for form, items, acc, fdate, accn in zip(pg.get("form", []), pg.get("items", []), pg.get("acceptanceDateTime", []), pg.get("filingDate", []), pg.get("accessionNumber", [])):
            if form not in ("8-K", "8-K/A") or "2.02" not in (items or ""):
                continue
            d = dt.date.fromisoformat(fdate)
            if not (START <= d <= END):
                continue
            acc_et = dt.datetime.fromisoformat(acc.replace("Z", "+00:00")).astimezone(ET).isoformat(timespec="minutes")
            rows.append((acc_et, fdate, accn))
        time.sleep(0.15)
    rows.sort()
    with open(OUT / f"{t.replace('-', '.')}.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["accepted_et", "filing_date", "accession"]); w.writerows(rows)
    print(f"{t}: {len(rows)} earnings 8-Ks")
