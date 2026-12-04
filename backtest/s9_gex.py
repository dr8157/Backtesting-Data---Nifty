#!/usr/bin/env python3
"""S9 step 2: gamma-exposure features for signals that fall on EXPIRY days (full strike chain + OI exists only for expiry days).
At the signal candle's last minute: IV per strike from OTM option prices (BS, r=6.5%), gamma, OI. gex_ratio = sum(gamma*(callOI-putOI)) / sum(gamma*(callOI+putOI))  (+1 = all call gamma, dealers pinning/mean-reverting; -1 = put gamma).
call_wall = strike with max call OI at/above spot, put_wall = max put OI at/below spot; distances normalised by ATR, direction-adjusted (short: wall above entry reference, long: wall below)."""
import glob, os, math
import numpy as np, pandas as pd
d = pd.read_csv("results/s9_signals_2026.csv", parse_dates=["day", "sig_time"])
spot = {u: pd.read_csv(f"data/hist/{u}_1m.csv", parse_dates=["ts"]).drop_duplicates("ts").set_index("ts").close for u in ("NIFTY", "SENSEX")}
R = 0.065
def ncdf(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
def bs(S, K, T, sg, call):
    d1 = (math.log(S / K) + (R + 0.5 * sg * sg) * T) / (sg * math.sqrt(T)); d2 = d1 - sg * math.sqrt(T)
    return S * ncdf(d1) - K * math.exp(-R * T) * ncdf(d2) if call else K * math.exp(-R * T) * ncdf(-d2) - S * ncdf(-d1)
def iv(p, S, K, T, call):
    lo, hi = 0.02, 3.0
    if p <= max(0, (S - K) if call else (K - S)) + 1e-6: return np.nan
    for _ in range(40):
        mid = (lo + hi) / 2
        if bs(S, K, T, mid, call) > p: hi = mid
        else: lo = mid
    return (lo + hi) / 2
def gamma(S, K, T, sg): d1 = (math.log(S / K) + (R + 0.5 * sg * sg) * T) / (sg * math.sqrt(T)); return math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi) / (S * sg * math.sqrt(T))
cache = {}
def chain(u, day):
    k = (u, day)
    if k not in cache:
        pref = f"data/chain/{u}/{day:%Y-%m-%d}_"; c = {}
        for f in glob.glob(pref + "*.csv"):
            st, sd = os.path.basename(f)[11:-4].split("_"); df = pd.read_csv(f, parse_dates=["ts"]).drop_duplicates("ts").set_index("ts"); df["oi"] = df.oi.ffill(); c[(int(st), sd)] = df[["close", "oi"]]
        cache[k] = c
    return cache[k]
cols = ["gex_ratio", "call_wall_atr", "put_wall_atr", "wall_ref_atr"]
for c in cols: d[c] = np.nan
for ix, r in d[d.dte == 0].iterrows():
    ch = chain(r.u, r.day)
    if not ch: continue
    t = r.sig_time + pd.Timedelta(minutes=14); S = spot[r.u].asof(t)
    T = ((pd.Timestamp(f"{r.day:%Y-%m-%d} 15:30") - t).total_seconds() / 60 + 1) / (365 * 24 * 60)
    atr = r.R / r.R_atr; strikes = sorted({k for k, _ in ch})
    num = den = 0.0; coi = {}; poi = {}
    for K in strikes:
        ce, pe = ch.get((K, "CE")), ch.get((K, "PE"))
        if ce is None or pe is None or t not in ce.index or t not in pe.index: continue
        call_otm = K >= S; p = ce.close[t] if call_otm else pe.close[t]; sg = iv(p, S, K, T, call_otm)
        if not np.isfinite(sg): continue
        g = gamma(S, K, T, sg); co, po = ce.oi[t], pe.oi[t]
        if not (np.isfinite(co) and np.isfinite(po)): continue
        num += g * (co - po); den += g * (co + po); coi[K] = co; poi[K] = po
    if den <= 0: continue
    d.at[ix, "gex_ratio"] = num / den
    up = {k: v for k, v in coi.items() if k >= S}; dn = {k: v for k, v in poi.items() if k <= S}
    if up and dn:
        cw = max(up, key=up.get); pw = max(dn, key=dn.get)
        d.at[ix, "call_wall_atr"] = (cw - S) / atr; d.at[ix, "put_wall_atr"] = (S - pw) / atr
        d.at[ix, "wall_ref_atr"] = (cw - S) / atr if r.dir == "short" else (S - pw) / atr
d.to_csv("results/s9_signals_2026.csv", index=False)
print(d.gex_ratio.notna().sum(), "signals with GEX of", (d.dte == 0).sum(), "expiry-day signals"); print(d[cols].describe().T[["count", "mean", "min", "max"]])
