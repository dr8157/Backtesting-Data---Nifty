#!/usr/bin/env python3
"""Full 1-min option chain (CE above ATM-600, PE below ATM+600, out to +-2000) for expiry-day (0DTE) and day-before (1DTE) sessions. Cached in data/chain/{U}/.
GROWW_TOKEN=... python3 fetch/fetch_chain.py --u SENSEX --from 2026-01-01 --to 2026-10-30 [--shard i --of n]"""
import argparse, os, sys, csv
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_groww as fg, fetch_options as fo
EX = {"SENSEX": "BSE", "NIFTY": "NSE"}; STEP = {"SENSEX": 100, "NIFTY": 50}
ap = argparse.ArgumentParser(); ap.add_argument("--u", default="SENSEX"); ap.add_argument("--from", dest="d0", required=True); ap.add_argument("--to", dest="d1", required=True)
ap.add_argument("--shard", type=int, default=0); ap.add_argument("--of", type=int, default=1); ap.add_argument("--dte", type=int, nargs="+", default=[0, 1]); ap.add_argument("--span", type=int, default=2000); ap.add_argument("--itm", type=int, default=600); a = ap.parse_args()
fg.TOKEN = os.environ["GROWW_TOKEN"]; U, X, st = a.u, EX[a.u], STEP[a.u]
os.makedirs(f"data/chain/{U}", exist_ok=True)
meta = pd.read_csv(f"data/opt/{U}_meta.csv", parse_dates=["day", "expiry"]); meta["dte"] = (meta.expiry - meta.day).dt.days
meta = meta[(meta.day >= a.d0) & (meta.day <= a.d1) & meta.dte.isin(a.dte)].reset_index(drop=True); meta = meta[meta.index % a.of == a.shard]
for r in meta.itertuples():
    ds, ex, atm = f"{r.day:%Y-%m-%d}", f"{r.expiry:%d%b%y}", int(r.atm); n = 0
    for side in ("CE", "PE"):
        lo, hi = (atm - a.itm, atm + a.span) if side == "CE" else (atm - a.span, atm + a.itm)
        for k in range(lo, hi + 1, st):
            f = f"data/chain/{U}/{ds}_{k}_{side}.csv"
            if os.path.exists(f): continue
            rows = fo.day_candles(X, "FNO", f"{X}-{U}-{ex}-{k}-{side}", ds) or []
            pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "oi"]).to_csv(f, index=False); n += 1
    print(ds, "dte", r.dte, "fetched", n, flush=True)
