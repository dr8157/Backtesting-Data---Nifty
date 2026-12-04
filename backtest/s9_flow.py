#!/usr/bin/env python3
"""S9 step 6: 'selling pressure' (order-flow proxies) for each 2026 signal, from what the data really has: futures 1-minute candles with volume and OI.
There is NO tick, bid/ask or market-depth history in this dataset, so pressure is inferred per 1-minute bar (a minute that closes down = sell-side minute):
 press_vol   share of the signal candle's volume traded in 'against-the-rally' minutes (short: down minutes; long: up minutes)
 press_pts   same but weighted by points moved (price-only version; works on spot too)
 press_jump  press_vol of the signal candle minus the average of the previous 3 candles   (did pressure INCREASE?)
 press_last5 press_vol of the last 5 minutes of the signal candle
 press_day   volume-weighted pressure since the 09:15 open of the day
 oi_sig / oi_leg   futures OI change (% of OI) during the signal candle / the previous 4 candles
 cover_leg   1 if the 4-candle leg into the signal rose (short) / fell (long) while OI FELL (short-covering / long-liquidation = weak, unsupported move)
 vol_dn_ratio  volume of the signal candle's down-minutes / volume of previous candle (short) ..."""
import glob, os
import numpy as np, pandas as pd
d = pd.read_csv("results/s9_signals_2026.csv", parse_dates=["day", "sig_time"])
cont = {}
for u in ("NIFTY", "SENSEX"):
    for f in sorted(glob.glob(f"data/hist/FUT_{u}_*_1m.csv")):
        e = pd.Timestamp(os.path.basename(f).split("_")[2]); df = pd.read_csv(f, parse_dates=["ts"]).dropna(subset=["open", "high", "low", "close"]).drop_duplicates("ts").sort_values("ts")
        df["oi"] = df.oi.ffill(); df["day"] = df.ts.dt.normalize(); cont[(u, e)] = df.set_index("ts")
def press(q, short):
    if len(q) == 0 or q.volume.sum() <= 0: return np.nan, np.nan
    ag = (q.close < q.open) if short else (q.close > q.open); eq = q.close == q.open
    pv = (q.volume[ag].sum() + 0.5 * q.volume[eq].sum()) / q.volume.sum()
    mv = (q.close - q.open).abs(); pp = mv[ag].sum() / mv.sum() if mv.sum() > 0 else np.nan
    return pv, pp
rows = []
for ix, r in d.iterrows():
    short = r.dir == "short"; exps = sorted(e for (u, e) in cont if u == r.u); e = next(x for x in exps if (x - r.day).days >= 3); df = cont[(r.u, e)]
    t0 = r.sig_time; t1 = t0 + pd.Timedelta(minutes=14); cur = df[t0:t1]
    pv, pp = press(cur, short); prev = [press(df[t0 - pd.Timedelta(minutes=15 * k):t0 - pd.Timedelta(minutes=15 * k) + pd.Timedelta(minutes=14)], short)[0] for k in (1, 2, 3)]
    day = df[(df.day == r.day) & (df.index <= t1)]; pdv, _ = press(day, short)
    l5 = press(cur.iloc[-5:], short)[0]
    oi0 = df.oi.asof(t0 - pd.Timedelta(minutes=1)); oi1 = df.oi.asof(t1); oiL = df.oi.asof(t0 - pd.Timedelta(minutes=61)); px1 = cur.close.iloc[-1]; pxL = df.close.asof(t0 - pd.Timedelta(minutes=61))
    leg_up = (px1 > pxL) if short else (px1 < pxL)
    rows.append(dict(press_vol=pv, press_pts=pp, press_jump=pv - np.nanmean(prev) if np.isfinite(pv) else np.nan, press_last5=l5, press_day=pdv,
                     oi_sig=(oi1 - oi0) / oi0 * 100 if oi0 else np.nan, oi_leg=(oi1 - oiL) / oiL * 100 if oiL else np.nan, cover_leg=int(bool(leg_up) and oi1 < oiL)))
d = pd.concat([d.drop(columns=[c for c in ["press_vol", "press_pts", "press_jump", "press_last5", "press_day", "oi_sig", "oi_leg", "cover_leg"] if c in d.columns]), pd.DataFrame(rows, index=d.index)], axis=1)
d.to_csv("results/s9_signals_2026.csv", index=False)
d["win"] = (d.why_R1 == "target").astype(int); rng = np.random.default_rng(5); pd.set_option("display.width", 200)
def auc(x, y):
    m = x.notna(); x, y = x[m], y[m]; r = x.rank(); n1 = y.sum(); n0 = len(y) - n1; return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)
d["half"] = np.where(d.day.dt.month <= 6, "H1", "H2")
print("n=%d signals; flow features vs 'reversed (hit 1R before stop)'" % len(d))
for f in ["press_vol", "press_pts", "press_jump", "press_last5", "press_day", "oi_sig", "oi_leg", "cover_leg"]:
    x = d[f]; a = auc(x, d.win); p = np.mean([abs(auc(x.sample(frac=1, random_state=int(s)).reset_index(drop=True), d.win) - .5) >= abs(a - .5) for s in rng.integers(0, 1e9, 400)])
    if x.nunique() > 3:
        q = pd.qcut(x.rank(method="first"), 3, labels=["low", "mid", "high"]); t = d.groupby(q, observed=True).agg(n=("win", "size"), win=("win", "mean"), R1=("r_R1", "mean"))
        h = d.groupby(["half", q], observed=True).win.mean().unstack().round(2)
        print(f"{f:12s} AUC {a:.3f} p {p:.3f} cuts {x.quantile(1/3):.2f}/{x.quantile(2/3):.2f} | " + " | ".join(f"{k}: win {v.win*100:.0f}% R1 {v.R1:+.2f}" for k, v in t.iterrows()) + f" | H1 low/high {h.loc['H1','low']}/{h.loc['H1','high']}  H2 {h.loc['H2','low']}/{h.loc['H2','high']}")
    else:
        t = d.groupby(f).agg(n=("win", "size"), win=("win", "mean"), R1=("r_R1", "mean")); print(f"{f:12s} AUC {a:.3f} p {p:.3f} | " + " | ".join(f"{k}: n={int(v.n)} win {v.win*100:.0f}% R1 {v.R1:+.2f}" for k, v in t.iterrows()))
