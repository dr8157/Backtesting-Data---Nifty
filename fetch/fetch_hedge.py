#!/usr/bin/env python3
"""
For each ATM short trade in data/hedge/trades_atm.csv find the same-side far-OTM option whose premium at the entry minute is closest to
the hedge target and save that strike's 1-minute candles for the day (cached under data/hedge/cache/).
  Sensex: Rs20 on expiry day (DTE 0), Rs40 on other days.   Nifty: Rs5 on expiry day, Rs10 on other days.
  CE hedge = a higher strike CE; PE hedge = a lower strike PE.  Price at entry = last close at or before the entry minute (must be <=5 min old).
Usage: GROWW_TOKEN=... python3 fetch/fetch_hedge.py --u SENSEX --year 2025
"""
import argparse, csv, os, re, sys
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_groww as fg, fetch_options as fo

TARGET = {"SENSEX": {"0": 20, "other": 40}, "NIFTY": {"0": 5, "other": 10}}
EXCH = {"SENSEX": "BSE", "NIFTY": "NSE"}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--u", required=True); ap.add_argument("--year", type=int, required=True); a = ap.parse_args()
    fg.TOKEN = os.environ["GROWW_TOKEN"]; U, X = a.u, EXCH[a.u]
    tr = pd.read_csv("data/hedge/trades_atm.csv", parse_dates=["day", "entry_ts"]); tr = tr[(tr.u == U) & (tr.yr == a.year)]
    meta = {r["day"]: r for r in csv.DictReader(open(f"data/opt/{U}_meta.csv"))}
    os.makedirs("data/hedge/cache", exist_ok=True); chains = {}; out = []
    def chain(exp):
        if exp not in chains:
            raw = fg.api("contracts", {"exchange": X, "underlying_symbol": U, "expiry_date": exp}).get("contracts", [])
            d = {}
            for c in raw:
                m = re.search(r"-(\d+)-(CE|PE)$", c)
                if m: d[(int(m.group(1)), m.group(2))] = c
            chains[exp] = d
        return chains[exp]
    def candles(sym, ds):
        path = f"data/hedge/cache/{sym}_{ds}.csv"
        if os.path.exists(path): return pd.read_csv(path, parse_dates=["ts"]).set_index("ts")
        rows = fo.day_candles(X, "FNO", sym, ds)
        df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "oi"]) if rows else pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume", "oi"])
        df.to_csv(path, index=False); df["ts"] = pd.to_datetime(df["ts"]); return df.set_index("ts")
    def price(df, ts):
        d = df[df.index <= ts]
        if not len(d) or (ts - d.index[-1]) > pd.Timedelta(minutes=5): return None
        return float(d.close.iloc[-1])
    for _, t in tr.iterrows():
        ds = t.day.strftime("%Y-%m-%d"); m = meta[ds]; exp = pd.Timestamp(m["expiry"]); atm = int(float(m["atm"]))
        ch = chain(m["expiry"]); side = t.opt; tgt = TARGET[U]["0" if t.dte == "0" else "other"]
        strikes = sorted({k for (k, s) in ch if s == side and ((k > atm) if side == "CE" else (k < atm))}, reverse=(side == "PE"))
        if not strikes: out.append(dict(u=U, day=ds, opt=side, entry_ts=t.entry_ts, strike=None)); continue
        cache = {}
        def f(i):
            if i not in cache:
                sym = ch[(strikes[i], side)]; cache[i] = (price(candles(sym, ds), t.entry_ts), sym)
            return cache[i]
        lo, hi = 0, len(strikes) - 1
        while lo < hi:                      # first index whose price <= target (unavailable counts as too far)
            mid = (lo + hi) // 2; p = f(mid)[0]
            if p is None or p <= tgt: hi = mid
            else: lo = mid + 1
        cands = [i for i in (lo - 1, lo) if 0 <= i < len(strikes) and f(i)[0] is not None]
        if not cands: out.append(dict(u=U, day=ds, opt=side, entry_ts=t.entry_ts, strike=None)); continue
        best = min(cands, key=lambda i: abs(f(i)[0] - tgt)); p, sym = f(best)
        out.append(dict(u=U, day=ds, opt=side, entry_ts=t.entry_ts, strike=strikes[best], atm=atm, symbol=sym, target=tgt, hedge_px=p, dist=abs(strikes[best] - atm), dte=t.dte))
        print(ds, side, "ATM", atm, "hedge", strikes[best], "px", p, "target", tgt, flush=True)
    pd.DataFrame(out).to_csv(f"data/hedge/sel_{U}_{a.year}.csv", index=False); print("done")


if __name__ == "__main__":
    main()
