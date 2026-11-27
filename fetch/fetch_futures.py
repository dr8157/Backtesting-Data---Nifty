#!/usr/bin/env python3
"""
Pull 1-minute near-month INDEX FUTURES candles (with volume, needed for VWAP) from the Groww historical API,
plus the weekly expiry calendar (needed for days-to-expiry bucketing).

Run on the IP-whitelisted VPS (stdlib only), same token flow as fetch_groww.py:
    export GROWW_TOKEN='<fresh access token>'
    python3 fetch/fetch_futures.py --underlying SENSEX --exchange BSE --smoke
    python3 fetch/fetch_futures.py --underlying SENSEX --exchange BSE --from-date 2026-01-01 --to-date 2026-10-31
    python3 fetch/fetch_futures.py --underlying NIFTY  --exchange NSE --from-date 2026-01-01 --to-date 2026-10-31

Output (resumable):
    data/fut/<UNDERLYING>_expiries.csv     all expiry dates (weekly + monthly) in range (+ next month)
    data/fut/<UNDERLYING>_1m/<day>.csv     1-min candles of the near-month future for that day

Near-month rule: the monthly expiry (last expiry date of each month) that is >= the trading day.
"""
import argparse, csv, os, re, sys, datetime as dt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_groww as fg


def api(path, params):
    return fg.api(path, params)


def month_iter(d0, d1):
    return fg.month_iter(d0, d1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--underlying", default="SENSEX")
    ap.add_argument("--exchange", default="BSE")
    ap.add_argument("--from-date", default="2026-01-01")
    ap.add_argument("--to-date", default="2026-10-31")
    ap.add_argument("--out", default="data/fut")
    ap.add_argument("--smoke", action="store_true", help="print discovered contract names, fetch 2 days only")
    a = ap.parse_args()
    fg.TOKEN = os.environ.get("GROWW_TOKEN", "")
    if not fg.TOKEN:
        sys.exit("Set GROWW_TOKEN first (export GROWW_TOKEN='...').")
    U, X = a.underlying, a.exchange
    d0, d1 = dt.date.fromisoformat(a.from_date), dt.date.fromisoformat(a.to_date)

    # 1) expiry calendar (extend one month past the end so the last days still find a monthly expiry)
    end_ext = (d1.replace(day=1) + dt.timedelta(days=40))
    expiries = []
    for y, m in month_iter(d0, end_ext):
        expiries += api("expiries", {"exchange": X, "underlying_symbol": U, "year": y, "month": m}).get("expiries", [])
    expiries = sorted(set(expiries))
    os.makedirs(a.out, exist_ok=True)
    with open(f"{a.out}/{U}_expiries.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["expiry", "weekday"])
        for e in expiries:
            w.writerow([e, dt.date.fromisoformat(e).strftime("%a")])
    monthly = {}
    for e in expiries:
        d = dt.date.fromisoformat(e)
        monthly[(d.year, d.month)] = max(monthly.get((d.year, d.month), d), d)
    monthly = sorted(monthly.values())
    print(f"{len(expiries)} expiries, monthly: {[m.isoformat() for m in monthly]}")

    # 2) futures contract symbol for each monthly expiry
    fut_symbol = {}
    for m in monthly:
        contracts = api("contracts", {"exchange": X, "underlying_symbol": U, "expiry_date": m.isoformat()}).get("contracts", [])
        futs = [c for c in contracts if re.search(r"FUT$", c)]
        if a.smoke:
            print(m, "FUT candidates:", futs, "| sample contracts:", contracts[:3])
        if futs:
            fut_symbol[m] = futs[0]
    if not fut_symbol:
        sys.exit("No FUT contracts found via the contracts endpoint - check --smoke output and tell Claude the naming.")

    # 3) day by day (1-min over one day is always inside the API's range limit)
    outdir = f"{a.out}/{U}_1m"
    os.makedirs(outdir, exist_ok=True)
    day, n = d0, 0
    while day <= d1:
        if day.weekday() < 5:
            path = f"{outdir}/{day.isoformat()}.csv"
            nxt = next((m for m in monthly if m >= day), None)
            if nxt and nxt in fut_symbol and not os.path.exists(path):
                sym = fut_symbol[nxt]
                rows = fg.api("candles", {"exchange": X, "segment": "FNO", "groww_symbol": sym,
                                          "start_time": f"{day} 09:15:00", "end_time": f"{day} 15:30:00",
                                          "candle_interval": "1minute"}).get("candles", [])
                if rows:  # holidays return nothing
                    with open(path, "w", newline="") as f:
                        w = csv.writer(f); w.writerow(["ts", "open", "high", "low", "close", "volume", "oi"])
                        w.writerows(rows)
                    print(day, sym, len(rows), "rows")
                    n += 1
                    if a.smoke and n >= 2:
                        break
        day += dt.timedelta(days=1)
    print("done")


if __name__ == "__main__":
    main()
