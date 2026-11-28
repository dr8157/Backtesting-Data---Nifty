#!/usr/bin/env python3
"""Analysis tables for the stop-placement study. Run backtest/opening_stops.py first (writes results/_stops.pkl)."""
import numpy as np, pandas as pd
t = pd.read_pickle("results/_stops.pkl"); pd.set_option("display.width", 250); pd.set_option("display.max_rows", 600)
LOT = {"SENSEX": 20, "NIFTY": 65}; rng = np.random.default_rng(7)
def boot(x, n=4000):
    x = np.asarray(x); m = rng.choice(x, (n, len(x))).mean(1) if len(x) >= 3 else np.array([np.nan]); return np.percentile(m, 5), np.percentile(m, 95)
def S(g, u):
    w, l = g.loc[g.pnl > 0, "pnl"].sum(), -g.loc[g.pnl <= 0, "pnl"].sum(); lo, hi = boot(g.pct)
    return dict(n=len(g), win=round((g.pnl > 0).mean() * 100), avg_pct=round(g.pct.mean(), 1), ci90=f"[{lo:+.0f},{hi:+.0f}]", avg_r=round(g.r.mean(), 2),
                pf=round(w / l, 2) if l else np.nan, pts=round(g.pnl.sum()), rs=round(g.pnl.sum() * LOT[u]))
u = t[(t.stop == "alert_high") & (t.exit == "eod")].copy(); u["mae_pct"] = u.mae / u.entry * 100; u["rng_pct"] = u.alert_range / u.entry * 100
print("alert-candle range % of premium (median):", u.groupby(["u", "T"]).rng_pct.median().round(0).to_dict())
rows = []
for s in (10, 15, 20, 25, 30, 40, 50, 60, 100):
    r = {"stop %": s}
    for (k, T), g in u.groupby(["u", "T"]):
        w = g[g.close_below]; r[f"{k[:3]}{T} alive"] = f"{(g.mae_pct < s).mean() * 100:.0f}%"; r[f"{k[:3]}{T} winners kept"] = f"{(w.mae_pct < s).mean() * 100:.0f}%"
    rows.append(r)
print(pd.DataFrame(rows).to_string(index=False))
rows = []
for (uu, T, st, ex), g in t[t.stop.isin(["tc_sofar", "tc_close", "alert_high"])].groupby(["u", "T", "stop", "exit"]): rows.append(dict(u=uu, T=T, stop=st, exit=ex, **S(g, uu)))
pd.DataFrame(rows).to_csv("results/opening_stops_trigger_candle.csv", index=False)
rows = []
for (uu, T, st, ex), g in t[t.dte == "0"].groupby(["u", "T", "stop", "exit"]): rows.append(dict(u=uu, T=T, stop=st, exit=ex, **S(g, uu)))
pd.DataFrame(rows).to_csv("results/opening_stops_expiry_day.csv", index=False)
print("wrote results/opening_stops_trigger_candle.csv and opening_stops_expiry_day.csv")
