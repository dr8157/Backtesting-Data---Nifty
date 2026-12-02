#!/usr/bin/env python3
"""
Pull Nifty expiry-day 1-minute data from the Groww Trade API (historical backtesting endpoints).

MUST be run from the machine whose IP is whitelisted in the Groww API key dashboard (your VPS).
Standard library only - no pip install needed.

Usage (on the VPS):
    export GROWW_TOKEN='<access token from Groww API key dashboard>'   # never commit this
    python3 fetch/fetch_groww.py --from-date 2025-09-01 --to-date 2026-11-19
    python3 fetch/fetch_groww.py --smoke            # 1 expiry only, quick check that auth works

Output (resumable - existing files are skipped):
    data/expiries.csv
    data/index/NIFTY_<expiry>.csv      1-min index candles, full day
    data/options/NIFTY_<expiry>.csv    1-min candles for near-ATM CE/PE of that expiry (symbol column)
"""
import argparse, csv, json, os, re, sys, time, datetime as dt
import urllib.request, urllib.parse, urllib.error

BASE = "https://api.groww.in/v1/historical"
TOKEN = os.environ.get("GROWW_TOKEN", "")
PAUSE = 0.6  # seconds between calls, stay polite on rate limits


def api(path, params, retries=12):
    url = f"{BASE}/{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "Authorization": f"Bearer {TOKEN}",
        "X-API-VERSION": "1.0"})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                body = json.loads(r.read().decode())
            time.sleep(PAUSE)
            if body.get("status") != "SUCCESS":
                raise RuntimeError(f"API failure: {body}")
            return body["payload"]
        except urllib.error.HTTPError as e:
            msg = e.read().decode()[:200]
            if e.code == 401:
                sys.exit("401 Unauthorized: token expired or pasted wrongly. Keys reset daily at 6 AM - "
                         "generate/approve a fresh one in the Groww API key dashboard and re-export GROWW_TOKEN. " + msg)
            if e.code == 403:
                sys.exit("403 Forbidden: this machine's IP is not the whitelisted one (or token expired). " + msg)
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(min(30, 2 ** attempt * 2)); continue
            raise RuntimeError(f"HTTP {e.code} on {path}: {msg}")
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries - 1: raise
            time.sleep(2 ** attempt * 2)


def candles(symbol, segment, day, interval="1minute"):
    p = api("candles", {
        "exchange": "NSE", "segment": segment, "groww_symbol": symbol,
        "start_time": f"{day} 09:15:00", "end_time": f"{day} 15:30:00",
        "candle_interval": interval})
    return p.get("candles", [])


def write_csv(path, rows, header):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)


def month_iter(d0, d1):
    y, m = d0.year, d0.month
    while (y, m) <= (d1.year, d1.month):
        yield y, m
        m += 1
        if m == 13: y, m = y + 1, 1


def atm_from_index(rows):
    """ATM strike from the ~15:00 index close (fall back to last candle)."""
    pick = None
    for r in rows:
        if r[0][11:16] <= "15:00": pick = r
    pick = pick or rows[-1]
    return int(round(pick[4] / 50.0) * 50)


def main():
    global TOKEN
    ap = argparse.ArgumentParser()
    ap.add_argument("--underlying", default="NIFTY")
    ap.add_argument("--from-date", default=(dt.date.today() - dt.timedelta(days=90)).isoformat())
    ap.add_argument("--to-date", default=(dt.date.today() - dt.timedelta(days=1)).isoformat())
    ap.add_argument("--strikes", type=int, default=6, help="strikes each side of ATM (step 50), default +-300 pts")
    ap.add_argument("--out", default="data")
    ap.add_argument("--smoke", action="store_true", help="only the first expiry in range")
    a = ap.parse_args()
    if not TOKEN: sys.exit("Set GROWW_TOKEN first (export GROWW_TOKEN='...').")

    d0, d1 = dt.date.fromisoformat(a.from_date), dt.date.fromisoformat(a.to_date)
    expiries = []
    for y, m in month_iter(d0, d1):
        p = api("expiries", {"exchange": "NSE", "underlying_symbol": a.underlying, "year": y, "month": m})
        expiries += p.get("expiries", [])
    expiries = sorted({e for e in expiries if d0 <= dt.date.fromisoformat(e) <= d1})
    write_csv(f"{a.out}/expiries.csv", [[e, dt.date.fromisoformat(e).strftime("%a")] for e in expiries], ["expiry", "weekday"])
    print(f"{len(expiries)} expiries in range")
    if a.smoke: expiries = expiries[:1]

    hdr = ["ts", "open", "high", "low", "close", "volume", "oi"]
    for e in expiries:
        ipath = f"{a.out}/index/{a.underlying}_{e}.csv"
        opath = f"{a.out}/options/{a.underlying}_{e}.csv"
        if os.path.exists(ipath) and os.path.exists(opath):
            print(e, "already done"); continue
        idx = candles(f"NSE-{a.underlying}", "CASH", e)
        if not idx:
            print(e, "no index data, skipping"); continue
        write_csv(ipath, idx, hdr)
        atm = atm_from_index(idx)
        lo, hi = atm - a.strikes * 50, atm + a.strikes * 50
        contracts = api("contracts", {"exchange": "NSE", "underlying_symbol": a.underlying, "expiry_date": e}).get("contracts", [])
        chosen = []
        for c in contracts:
            m = re.match(rf"NSE-{a.underlying}-\d{{2}}[A-Za-z]{{3}}\d{{2}}-(\d+)-(CE|PE)$", c)
            if m and lo <= int(m.group(1)) <= hi: chosen.append(c)
        rows = []
        for c in sorted(chosen):
            for r in candles(c, "FNO", e):
                rows.append([c] + r)
        write_csv(opath, rows, ["symbol"] + hdr)
        print(f"{e}: index {len(idx)} rows, ATM~{atm}, {len(chosen)} contracts, {len(rows)} option rows")
    print("done")


if __name__ == "__main__":
    main()
