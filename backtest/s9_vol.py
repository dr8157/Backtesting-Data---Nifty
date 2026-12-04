#!/usr/bin/env python3
"""S9 step 4: does higher volatility / IV make the 15m exhaustion setup work better?  2026 signals (results/s9_signals_2026.csv).
Volatility indicators (all known at the signal candle close):
 vix        India VIX level            vix_pct  VIX percentile vs prior 20 trading days   vix_chg  VIX change vs previous close (already in file)
 iv_atm     implied vol of the ATM option (CE for short signals, PE for long) from its 1-min price, BS, r=6.5%   iv_chg_open  change vs 09:20 IV of same option
 atr_pct    15m ATR as % of price      rng_vs_hist  spot day range so far / average full-day range of prior 10 days"""
import math, os
import numpy as np, pandas as pd
d = pd.read_csv("results/s9_signals_2026.csv", parse_dates=["day", "sig_time"])
spot = {u: pd.read_csv(f"data/hist/{u}_1m.csv", parse_dates=["ts"]).drop_duplicates("ts").set_index("ts") for u in ("NIFTY", "SENSEX")}
meta = {u: pd.read_csv(f"data/opt/{u}_meta.csv", parse_dates=["day", "expiry"]).set_index("day") for u in spot}
vix = pd.read_csv("data/hist/VIX_1m.csv", parse_dates=["ts"]).dropna(subset=["close"]).drop_duplicates("ts").set_index("ts").close
vd = vix.groupby(vix.index.normalize()).last()
dr = {u: (s.high.groupby(s.index.normalize()).max() - s.low.groupby(s.index.normalize()).min()) for u, s in spot.items()}
STEP = {"NIFTY": 50, "SENSEX": 100}; R = 0.065
ncdf = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))
def price(S, K, T, sg, call):
    d1 = (math.log(S / K) + (R + .5 * sg * sg) * T) / (sg * math.sqrt(T)); d2 = d1 - sg * math.sqrt(T)
    return S * ncdf(d1) - K * math.exp(-R * T) * ncdf(d2) if call else K * math.exp(-R * T) * ncdf(-d2) - S * ncdf(-d1)
def iv(p, S, K, T, call):
    lo, hi = .02, 3.
    for _ in range(40):
        m = (lo + hi) / 2
        if price(S, K, T, m, call) > p: hi = m
        else: lo = m
    return (lo + hi) / 2
cache = {}
def opt(u, day, side, off):
    k = (u, day, side, off)
    if k not in cache:
        tag = "0" if off == 0 else f"{off:+d}"; f = f"data/opt/{u}_1m/{day:%Y-%m-%d}_{side}{tag}.csv"
        cache[k] = pd.read_csv(f, parse_dates=["ts"]).drop_duplicates("ts", keep="last").set_index("ts").close if os.path.exists(f) else None
    return cache[k]
def iv_at(u, day, side, off, t, S):
    s = opt(u, day, side, off)
    if s is None or t not in s.index: return np.nan
    K = meta[u].loc[day].atm + off * STEP[u]; T = ((meta[u].loc[day].expiry + pd.Timedelta(hours=15, minutes=30) - t).total_seconds() / 86400 + 1e-4) / 365
    p = s[t]; intr = max(0, (S - K) if side == "CE" else (K - S))
    return iv(p, S, K, T, side == "CE") if p > intr + 0.05 and T > 0 else np.nan
rows = []
for ix, r in d.iterrows():
    u = r.u; t = r.sig_time + pd.Timedelta(minutes=14); sp = spot[u]; S = sp.close.asof(t)
    side = "CE" if r.dir == "short" else "PE"; mt = meta[u].loc[r.day]
    offs = [o for o in (-2, -1, 0, 1, 2) if opt(u, r.day, side, o) is not None]
    out = dict(iv_atm=np.nan, iv_chg_open=np.nan)
    if offs:
        o = min(offs, key=lambda z: abs(mt.atm + z * STEP[u] - S)); a = iv_at(u, r.day, side, o, t, S); b = iv_at(u, r.day, side, o, pd.Timestamp(f"{r.day:%Y-%m-%d} 09:20"), sp.close.asof(pd.Timestamp(f"{r.day:%Y-%m-%d} 09:20")))
        out["iv_atm"] = a * 100 if np.isfinite(a) else np.nan; out["iv_chg_open"] = (a - b) * 100 if np.isfinite(a) and np.isfinite(b) else np.nan
    prior = vd[vd.index < r.day].iloc[-20:]; out["vix_pct"] = (prior < r.vix).mean() * 100 if len(prior) >= 10 else np.nan
    out["atr_pct"] = (r.R / r.R_atr) / r.E * 100
    day_sp = sp[(sp.index >= r.day) & (sp.index <= t)]; hist = dr[u][dr[u].index < r.day].iloc[-10:].mean()
    out["rng_vs_hist"] = (day_sp.high.max() - day_sp.low.min()) / hist
    rows.append(out)
d = pd.concat([d.drop(columns=[c for c in ["iv_atm", "iv_chg_open", "vix_pct", "atr_pct", "rng_vs_hist"] if c in d.columns]), pd.DataFrame(rows, index=d.index)], axis=1)
d.to_csv("results/s9_signals_2026.csv", index=False)
d["win"] = (d.why_R1 == "target").astype(int); rng = np.random.default_rng(3)
def auc(x, y):
    m = x.notna(); x, y = x[m], y[m]; r = x.rank(); n1 = y.sum(); n0 = len(y) - n1; return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)
pd.set_option("display.width", 200)
VOL = ["vix", "vix_pct", "vix_chg", "iv_atm", "iv_chg_open", "atr_pct", "rng_vs_hist"]
print("== volatility indicators vs success (win = hit 1R first), n=%d signals ==" % len(d))
for f in VOL:
    x = d[f]; a = auc(x, d.win); p = np.mean([abs(auc(x.sample(frac=1, random_state=int(s)).reset_index(drop=True), d.win) - .5) >= abs(a - .5) for s in rng.integers(0, 1e9, 400)])
    q = pd.qcut(x.rank(method="first"), 3, labels=["low", "mid", "high"]); t = d.groupby(q, observed=True).agg(n=("win", "size"), win=("win", "mean"), R1=("r_R1", "mean"), opt=("opt_pnl", "mean"))
    print(f"{f:12s} AUC {a:.3f} p {p:.3f} | cuts {x.quantile(1/3):.2f}/{x.quantile(2/3):.2f} | " + " | ".join(f"{k}: n={int(v.n)} win {v.win*100:.0f}% R1 {v.R1:+.2f} opt ₹{v.opt:+.0f}" for k, v in t.iterrows()))
print("\n== high vs low volatility (split at median), by half-year, win% / mean R1 / n ==")
d["half"] = np.where(d.day.dt.month <= 6, "Jan-Jun", "Jul-Oct")
for f in ["vix", "iv_atm", "atr_pct", "rng_vs_hist"]:
    m = d[f].median(); d["hi"] = d[f] >= m; print(f, "median", round(m, 2))
    for k, g in d.groupby(["half", "hi"]): print("   ", k[0], "HIGH" if k[1] else "LOW ", f"n={len(g):3d} win {g.win.mean()*100:3.0f}%  R1 {g.r_R1.mean():+.2f}  opt ₹{g.opt_pnl.mean():+.0f}")
print("\nby index+direction for iv_atm HIGH third:")
hi = d[d.iv_atm >= d.iv_atm.quantile(2 / 3)]; print(hi.groupby(["u", "dir"]).agg(n=("win", "size"), win=("win", "mean"), R1=("r_R1", "mean"), opt=("opt_pnl", "mean")).round(2))
print("corr among vol indicators:"); print(d[VOL].corr(method="spearman").round(2))
