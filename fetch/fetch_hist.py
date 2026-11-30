#!/usr/bin/env python3
"""Long 1-minute history (30-day windows) for an index/contract from the Groww historical API -> data/hist/<name>_1m.csv (resumable per window).
Usage: GROWW_TOKEN=... python3 fetch/fetch_hist.py --exchange NSE --segment CASH --symbol NSE-NIFTY --name NIFTY --from 2020-01-01 --to 2026-11-28"""
import argparse, os, sys, datetime as dt
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_groww as fg
ap = argparse.ArgumentParser(); ap.add_argument("--exchange"); ap.add_argument("--segment"); ap.add_argument("--symbol"); ap.add_argument("--name")
ap.add_argument("--from", dest="d0"); ap.add_argument("--to", dest="d1"); ap.add_argument("--start-hm", default="09:15:00"); ap.add_argument("--end-hm", default="15:30:00"); a = ap.parse_args()
fg.TOKEN = os.environ["GROWW_TOKEN"]; os.makedirs("data/hist/parts", exist_ok=True)
d, end = dt.date.fromisoformat(a.d0), dt.date.fromisoformat(a.d1); n = 0
while d <= end:
    e = min(d + dt.timedelta(days=29), end); path = f"data/hist/parts/{a.name}_{d}.csv"
    if not os.path.exists(path):
        rows = fg.api("candles", {"exchange": a.exchange, "segment": a.segment, "groww_symbol": a.symbol, "start_time": f"{d} {a.start_hm}",
                                  "end_time": f"{e} {a.end_hm}", "candle_interval": "1minute"}).get("candles", [])
        pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "oi"]).to_csv(path, index=False)
        print(d, e, len(rows), flush=True)
    d = e + dt.timedelta(days=1)
parts = [pd.read_csv(f"data/hist/parts/{a.name}_{x}.csv") for x in sorted({f.split('_')[-1][:-4] for f in os.listdir('data/hist/parts') if f.startswith(a.name + '_')})]
df = pd.concat([p for p in parts if len(p)]).drop_duplicates("ts").sort_values("ts"); df.to_csv(f"data/hist/{a.name}_1m.csv", index=False); print("done", len(df))
