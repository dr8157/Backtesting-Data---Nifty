#!/usr/bin/env python3
"""1-minute candles (with volume) of each MONTHLY index-futures contract, one file per contract -> data/hist/FUT_<U>_<expiry>_1m.csv
(same format the 2026 study uses). Each contract is pulled from ~10 calendar days before the previous monthly expiry (indicator warm-up) to its own expiry.
Run where your Groww token works (your VPS), stdlib + pandas:
    read -rsp 'Groww access token: ' GROWW_TOKEN; export GROWW_TOKEN; echo     # hidden prompt; nothing is echoed or stored
    python3 fetch/fetch_fut_contracts.py --underlying NIFTY  --exchange NSE --from-date 2025-01-01 --to-date 2025-12-31 --smoke
    python3 fetch/fetch_fut_contracts.py --underlying NIFTY  --exchange NSE --from-date 2025-01-01 --to-date 2025-12-31
    python3 fetch/fetch_fut_contracts.py --underlying SENSEX --exchange BSE --from-date 2025-01-01 --to-date 2025-12-31
Resumable: existing contract files are skipped."""
import argparse, os, re, sys, datetime as dt
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_groww as fg
ap = argparse.ArgumentParser(); ap.add_argument("--underlying", default="NIFTY"); ap.add_argument("--exchange", default="NSE")
ap.add_argument("--from-date", default="2025-01-01"); ap.add_argument("--to-date", default="2025-12-31"); ap.add_argument("--smoke", action="store_true"); a = ap.parse_args()
fg.TOKEN = os.environ.get("GROWW_TOKEN") or sys.exit("export GROWW_TOKEN first (see docstring)")
U, X = a.underlying, a.exchange; d0, d1 = dt.date.fromisoformat(a.from_date), dt.date.fromisoformat(a.to_date)
exps = []
for y, m in fg.month_iter(d0 - dt.timedelta(days=40), d1 + dt.timedelta(days=40)): exps += fg.api("expiries", {"exchange": X, "underlying_symbol": U, "year": y, "month": m}).get("expiries", [])
by = {}
for e in sorted(set(exps)): d = dt.date.fromisoformat(e); by[(d.year, d.month)] = max(by.get((d.year, d.month), d), d)
monthly = sorted(by.values()); print("monthly expiries:", [m.isoformat() for m in monthly])
os.makedirs("data/hist", exist_ok=True)
for k, m in enumerate(monthly):
    if not (d0 <= m <= d1 + dt.timedelta(days=35)) or k == 0: continue
    path = f"data/hist/FUT_{U}_{m}_1m.csv"
    if os.path.exists(path): print("have", path); continue
    futs = [c for c in fg.api("contracts", {"exchange": X, "underlying_symbol": U, "expiry_date": m.isoformat()}).get("contracts", []) if re.search(r"FUT$", c)]
    if not futs: print("no FUT contract for", m); continue
    sym = futs[0]; start = monthly[k - 1] - dt.timedelta(days=10); rows = []; d = start
    while d <= m:
        e = min(d + dt.timedelta(days=29), m)
        rows += fg.api("candles", {"exchange": X, "segment": "FNO", "groww_symbol": sym, "start_time": f"{d} 09:15:00", "end_time": f"{e} 15:30:00", "candle_interval": "1minute"}).get("candles", [])
        d = e + dt.timedelta(days=1)
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "oi"]).drop_duplicates("ts").sort_values("ts"); df.to_csv(path, index=False); print(sym, len(df), "rows ->", path, flush=True)
    if a.smoke: break
