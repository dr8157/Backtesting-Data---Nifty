#!/usr/bin/env python3
"""
For each trading day, find the far-OTM CALL (above ATM) and PUT (below ATM) strikes of the nearest weekly expiry whose premium at 09:20 is about Rs1-3
(binary search outward from ATM over the listed strikes), and save their 1-minute candles for the day under data/far/cache/.
Selection: the first strike whose 09:20 price is <= Rs3 plus up to two strikes further out (prices >= Rs0.5 and traded by 09:30).
Usage: GROWW_TOKEN=... python3 fetch/fetch_far_otm.py --u NIFTY --from 2026-01-01 --to 2026-10-30
"""
import argparse, csv, os, re, sys
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_groww as fg, fetch_options as fo
EX = {"SENSEX": "BSE", "NIFTY": "NSE"}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--u", required=True); ap.add_argument("--from", dest="d0", required=True); ap.add_argument("--to", dest="d1", required=True); ap.add_argument("--shard", type=int, default=0); ap.add_argument("--of", type=int, default=1); a = ap.parse_args()
    fg.TOKEN = os.environ["GROWW_TOKEN"]; U, X = a.u, EX[a.u]; os.makedirs("data/far/cache", exist_ok=True)
    meta = [r for r in csv.DictReader(open(f"data/opt/{U}_meta.csv")) if a.d0 <= r["day"] <= a.d1]; meta = [r for i, r in enumerate(meta) if i % a.of == a.shard]; hint = {}
    chains, out = {}, []
    def chain(exp):
        if exp not in chains:
            d = {}
            for c in fg.api("contracts", {"exchange": X, "underlying_symbol": U, "expiry_date": exp}).get("contracts", []):
                m = re.search(r"-(\d+)-(CE|PE)$", c)
                if m: d[(int(m.group(1)), m.group(2))] = c
            chains[exp] = d
        return chains[exp]
    def candles(sym, ds):
        f = f"data/far/cache/{sym}_{ds}.csv"
        if os.path.exists(f): return pd.read_csv(f, parse_dates=["ts"]).set_index("ts")
        rows = fo.day_candles(X, "FNO", sym, ds)
        df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "oi"]) if rows else pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume", "oi"])
        df.to_csv(f, index=False); df["ts"] = pd.to_datetime(df["ts"]); return df.set_index("ts")
    def px0920(df, ds):
        t = pd.Timestamp(f"{ds} 09:20"); d = df[df.index <= t]
        return float(d.close.iloc[-1]) if len(d) and (t - d.index[-1]) <= pd.Timedelta(minutes=10) else None
    for m in meta:
        ds, exp, atm = m["day"], m["expiry"], int(float(m["atm"])); ch = chain(exp)
        for side in ("CE", "PE"):
            strikes = sorted({k for (k, s) in ch if s == side and ((k > atm) if side == "CE" else (k < atm))}, reverse=(side == "PE"))
            if len(strikes) < 5: continue
            cache = {}
            def f(i):
                if i not in cache: sym = ch[(strikes[i], side)]; cache[i] = (px0920(candles(sym, ds), ds), sym)
                return cache[i]
            def ok(i):                       # price <= Rs3 (or no trade yet) = far enough out
                p = f(i)[0]; return p is None or p <= 3.0
            n = len(strikes); g = min(max(hint.get(side, 20), 0), n - 1)
            if ok(g):                        # gallop inward until a strike that is NOT far enough, then bracket
                hi, step = g, 4
                lo = g
                while lo > 0 and ok(lo): hi = lo; lo = max(0, lo - step); step *= 2
                if ok(lo): hi = lo
                else: pass
                a_, b_ = (0 if ok(lo) else lo), hi
            else:
                lo, step = g, 4
                a_ = g
                while True:
                    nxt = min(n - 1, a_ + step)
                    if ok(nxt): b_ = nxt; break
                    a_ = nxt; step *= 2
                    if a_ >= n - 1: b_ = n - 1; break
            lo_, hi_ = a_, b_
            while lo_ < hi_:
                mid = (lo_ + hi_) // 2
                if ok(mid): hi_ = mid
                else: lo_ = mid + 1
            lo = lo_; hint[side] = lo
            picked = []
            for i in range(lo, min(n, lo + 3)):
                p, sym = f(i)
                if p is not None and 0.5 <= p <= 3.0 and len(picked) < 3: picked.append((i, p, sym))
            for i, p, sym in picked:
                out.append(dict(u=U, day=ds, expiry=exp, side=side, strike=strikes[i], atm=atm, dist=abs(strikes[i] - atm), symbol=sym, p0920=p))
            print(ds, side, "atm", atm, "picked", [(strikes[i], p) for i, p, _ in picked], flush=True)
    pd.DataFrame(out).to_csv(f"data/far/sel_{U}_{a.d0}_{a.d1}.csv", index=False); print("done", len(out))


if __name__ == "__main__":
    main()
