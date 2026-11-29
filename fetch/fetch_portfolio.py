#!/usr/bin/env python3
"""
Data for the combined S1-S5 test (Nifty + Sensex, 2025-01..2026-10).  Output under data/port/.
  --part idx : index daily candles (2024-12..2026-10) + index 1-minute candles on every expiry day
  --part s23 : exact ATM CE/PE 1-min candles for the straddles:  S2 at 15:20 (both indices), S3 at 13:00 (Nifty)
               spot = last index close before the entry minute; strike = spot rounded to 50 (Nifty) / 100 (Sensex)
  --part s1  : Sensex expiry days: the three call strikes K0-200, K0-100, K0 (K0 = open of the 09:30 index candle / 100 rounded)
               for the expiry day and the previous 5 calendar days (indicator warm-up)
Usage: GROWW_TOKEN=... python3 fetch/fetch_portfolio.py --part s1 --year 2025
"""
import argparse, csv, os, re, sys, datetime as dt
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_groww as fg, fetch_options as fo

EX = {"SENSEX": "BSE", "NIFTY": "NSE"}; STEP = {"SENSEX": 100, "NIFTY": 50}
HDR = ["ts", "open", "high", "low", "close", "volume", "oi"]
os.makedirs("data/port/index_1m", exist_ok=True); os.makedirs("data/port/opt", exist_ok=True)


def save(path, rows):
    pd.DataFrame(rows, columns=HDR).to_csv(path, index=False)


def cached(path, fetch):
    if os.path.exists(path):
        return pd.read_csv(path, parse_dates=["ts"]).set_index("ts")
    rows = fetch(); save(path, rows or [])
    d = pd.DataFrame(rows or [], columns=HDR); d["ts"] = pd.to_datetime(d["ts"]); return d.set_index("ts")


def trading_days(u):
    return {r["day"]: r for r in csv.DictReader(open(f"data/opt/{u}_meta.csv"))}


def expiry_days(u, year):
    days = trading_days(u); ex = [r["expiry"] for r in csv.DictReader(open(f"data/opt/{u}_expiries.csv"))]
    return sorted(e for e in ex if e in days and e.startswith(str(year)) and e <= "2026-10-31")


def index_day(u, day):
    return cached(f"data/port/index_1m/{u}_{day}.csv", lambda: fo.day_candles(EX[u], "CASH", f"{EX[u]}-{u}", day))


def option_day(u, expiry, strike, side, day):
    sym = f"{EX[u]}-{u}-{dt.date.fromisoformat(expiry):%d%b%y}-{strike}-{side}"
    return cached(f"data/port/opt/{sym}_{day}.csv", lambda: fo.day_candles(EX[u], "FNO", sym, day))


def spot_before(idx, day, hhmm):
    t = pd.Timestamp(f"{day} {hhmm}")
    d = idx[idx.index < t]
    return float(d.close.iloc[-1]) if len(d) else None


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--part", required=True); ap.add_argument("--year", type=int, default=0); a = ap.parse_args()
    fg.TOKEN = os.environ["GROWW_TOKEN"]
    if a.part == "idx":
        for u in ("NIFTY", "SENSEX"):
            rows = []; d0 = dt.date(2024, 12, 1)
            while d0 <= dt.date(2026, 10, 31):
                d1 = min(d0 + dt.timedelta(days=89), dt.date(2026, 10, 31))
                rows += fg.api("candles", {"exchange": EX[u], "segment": "CASH", "groww_symbol": f"{EX[u]}-{u}", "start_time": f"{d0} 09:15:00",
                                           "end_time": f"{d1} 15:30:00", "candle_interval": "1day"}).get("candles", [])
                d0 = d1 + dt.timedelta(days=1)
            save(f"data/port/index_daily_{u}.csv", rows); print(u, "daily", len(rows))
            for year in (2025, 2026):
                for e in expiry_days(u, year): index_day(u, e); print(u, e, "index 1m", flush=True)
    elif a.part == "s23":
        for u in ("NIFTY", "SENSEX"):
            for e in expiry_days(u, a.year):
                idx = index_day(u, e)
                for hhmm, tag in (("15:20", "S2"), ("13:00", "S3")):
                    if tag == "S3" and u != "NIFTY": continue
                    sp = spot_before(idx, e, hhmm)
                    if sp is None: print(u, e, tag, "no spot"); continue
                    k = int(round(sp / STEP[u]) * STEP[u])
                    for side in ("CE", "PE"): option_day(u, e, k, side, e)
                    print(u, e, tag, "spot", round(sp), "strike", k, flush=True)
    elif a.part == "s1":
        u = "SENSEX"; days = set(trading_days(u))
        for e in expiry_days(u, a.year):
            idx = index_day(u, e); t = pd.Timestamp(f"{e} 09:30")
            d = idx[idx.index >= t]
            if not len(d): continue
            k0 = int(round(float(d.open.iloc[0]) / 100) * 100)
            ed = dt.date.fromisoformat(e); win = [(ed - dt.timedelta(days=n)).isoformat() for n in range(5, -1, -1)]
            for day in win:
                if day not in days: continue
                for k in (k0 - 200, k0 - 100, k0): option_day(u, e, k, "CE", day)
            print(u, e, "K0", k0, flush=True)
    print("done")


if __name__ == "__main__":
    main()
