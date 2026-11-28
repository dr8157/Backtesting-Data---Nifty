#!/usr/bin/env python3
"""Intraday 'clock' effects on ATM option premium (Nifty+Sensex, CE+PE, 2025-01..2026-10), minutes 09:30-15:00.
Does |1-min return| or volume depend on the minute of the hour modulo m?  m = 5/15/30 are real trading clocks (candle boundaries);
m = 7, 11, 13 (primes, not tied to any clock) and 4, 6 are controls. eta^2 = share of variance explained by the minute class;
p from 300 label permutations."""
import glob, os, sys
import numpy as np, pandas as pd
rows = []
for u in ("SENSEX", "NIFTY"):
    for f in sorted(glob.glob(f"data/opt/{u}_1m/*.csv")):
        df = pd.read_csv(f, usecols=["ts", "close", "volume"])
        if len(df) < 300: continue
        df["ts"] = pd.to_datetime(df["ts"]); df = df[(df.close > 1)]
        r = np.abs(np.log(df.close).diff()); v = df.volume.astype(float)
        d = pd.DataFrame(dict(h=df.ts.dt.hour, m=df.ts.dt.minute, r=r, v=v)).dropna()
        d = d[((d.h * 60 + d.m) >= 570) & ((d.h * 60 + d.m) < 900)]
        d = d[(d.r > 0) | (d.v > 0)]
        if len(d) < 200 or r.mean() == 0 or v.mean() == 0: continue
        d["r"] /= d.r.mean(); d["v"] /= d.v.mean(); rows.append(d)
D = pd.concat(rows, ignore_index=True); rng = np.random.default_rng(3)
print("observations:", len(D))
def eta(x, g):
    gm = pd.Series(x).groupby(g).transform("mean").values; return ((gm - x.mean()) ** 2).sum() / ((x - x.mean()) ** 2).sum()
out = []
for name in ("r", "v"):
    x = D[name].values
    for m in (4, 5, 6, 7, 10, 11, 13, 15, 30):
        g = (D.m.values % m)
        e = eta(x, g); null = [eta(x, rng.permutation(g)) for _ in range(100)]
        out.append(dict(measure="|return|" if name == "r" else "volume", modulus=m, kind="prime control" if m in (7, 11, 13) else ("trading clock" if m in (5, 15, 30) else "control"),
                        eta2_pct=round(e * 100, 3), null_p95_pct=round(np.percentile(null, 95) * 100, 3), significant=bool(e > np.percentile(null, 99))))
print(pd.DataFrame(out).to_string(index=False))
print("\nProfile by minute within a 5-minute candle (mean relative to 1.00):")
print(D.groupby(D.m % 5)[["r", "v"]].mean().round(3).T.to_string())
print("\nProfile by minute within a 15-minute candle (|return|):")
print(D.groupby(D.m % 15).r.mean().round(2).to_dict())
