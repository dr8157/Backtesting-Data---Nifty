#!/usr/bin/env python3
"""
Cheap far-OTM options (premium Rs1-3): how often do they spike, and what drives the spike?  PARTIAL study from the strikes we already hold:
OTM call = ATM+2 steps, OTM put = ATM-2 steps (chosen at 09:15), Nifty + Sensex, 2025-01..2026-10, 1-minute data.  Volatility proxy = the ATM straddle
(call+put) premium, because India VIX is not available yet.
Event: any 5-minute mark t (09:30-15:00) where the option traded in that minute and its close is between Rs1 and Rs3.
Spike  : the option's CLOSE (not a one-tick high) reaches >= 1.5x / 2x its price at t within the next W minutes (W = 15, 30, 60); W-minute window must end by 15:29.
Drivers: spot move toward / away from the strike over the window, and the ATM straddle change over the window (the volatility proxy).
"""
import glob, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vwap_ema as ve
STEP = {"NIFTY": 50, "SENSEX": 100}


def rd(u, ds, name):
    f = f"data/opt/{u}_1m/{ds}_{name}.csv"
    if not os.path.exists(f): return None
    d = pd.read_csv(f, parse_dates=["ts"]).drop_duplicates("ts", keep="last").set_index("ts")
    return d if len(d) > 200 else None


def run():
    rows = []
    for u in ("NIFTY", "SENSEX"):
        spot = pd.read_csv(f"data/hist/{u}_1m.csv", parse_dates=["ts"]).set_index("ts").close
        spot = spot[spot.index >= "2025-01-01"]
        days = sorted({os.path.basename(f)[:10] for f in glob.glob(f"data/opt/{u}_1m/*_CE0.csv")})
        ex = pd.read_csv(f"data/opt/{u}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist()
        dte = ve.dte_map([pd.Timestamp(d) for d in days], ex)
        for ds in days:
            d = pd.Timestamp(ds)
            if d > pd.Timestamp("2026-10-30") or pd.isna(dte.get(d)): continue
            sp = spot[spot.index.normalize() == d]
            c0, p0, co, po = rd(u, ds, "CE0"), rd(u, ds, "PE0"), rd(u, ds, "CE+2"), rd(u, ds, "PE-2")
            if len(sp) < 300 or c0 is None or p0 is None: continue
            idx = sp.index; strad = (c0.close.reindex(idx).ffill(limit=5) + p0.close.reindex(idx).ffill(limit=5))
            for side, df in (("call", co), ("put", po)):
                if df is None: continue
                cl = df.close.reindex(idx).ffill(limit=10); vol = df.volume.reindex(idx).fillna(0)
                step = STEP[u]
                for t in range(15, min(345, len(idx) - 2), 5):               # minute offsets from 09:15 -> 09:30 .. 15:00
                    p = cl.iloc[t]
                    if not (1.0 <= p <= 3.0) or vol.iloc[t] <= 0: continue
                    for W in (15, 30, 60):
                        if t + W >= len(idx) - 1: continue
                        fw = cl.iloc[t + 1:t + W + 1]
                        if fw.isna().all(): continue
                        s0, s1 = sp.iloc[t], sp.iloc[t + W]; ds_bps = (s1 / s0 - 1) * 1e4
                        toward = ds_bps if side == "call" else -ds_bps          # + = spot moved TOWARD the strike
                        st0, st1 = strad.iloc[t], strad.iloc[t + W]; sprev = sp.iloc[t - 15]; stprev = strad.iloc[t - 15]; tp = (s0 / sprev - 1) * 1e4
                        rows.append(dict(u=u, day=d, dte=int(dte[d]), side=side, t=t, W=W, p=p, mx=fw.max() / p, ret_end=fw.iloc[-1] / p, toward_bps=toward, toward_prev=(tp if side == 'call' else -tp), strad_prev=((st0 / stprev - 1) * 100 if stprev > 0 else np.nan),
                                         strad_chg=(st1 / st0 - 1) * 100 if st0 > 0 else np.nan, hh=9 + (15 + t) // 60))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    d = run(); d.to_pickle("results/_far_events.pkl"); print("events:", len(d)); print(d.groupby(["dte", "side"]).size().unstack().to_string())
