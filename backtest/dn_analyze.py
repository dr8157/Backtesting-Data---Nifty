import sys, numpy as np, pandas as pd
U = sys.argv[1]; trades = sys.argv[2]; cfg = sys.argv[3]
f = pd.read_csv(f"results/dn_feat_{U}.csv", parse_dates=["day"]); t = pd.read_csv(trades, parse_dates=["day"]); t = t[t.cfg == cfg][["day", "pnl", "capped"]]
d = f.merge(t, on="day"); d["year"] = d.day.dt.year; print(U, cfg, "days", len(d), "tot", round(d.pnl.sum()), "avg", round(d.pnl.mean()))
feats = ["vix10", "vix_chg", "vix_rank", "atm_iv", "straddle_pct", "iv_rv", "atm_iv_vs_vix", "rv45", "rv5d", "prev_range", "gap", "move30", "skew", "short_gamma_inr_1pct", "wing_dist_pct", "gex_imb", "gex_total", "pin_share", "wall_dist_pct", "pcr_oi"]
rows = []
for c in feats:
    x = d[[c, "pnl", "year", "capped"]].dropna()
    if len(x) < 30: continue
    rho = x[c].rank().corr(x.pnl.rank()); q = pd.qcut(x[c].rank(method="first"), 3, labels=["low", "mid", "high"])
    g = x.groupby(q, observed=True).pnl.agg(["mean", "count"]); w = x.groupby(q, observed=True).capped.mean()
    r25 = x[x.year == 2025][c].rank().corr(x[x.year == 2025].pnl.rank()); r26 = x[x.year == 2026][c].rank().corr(x[x.year == 2026].pnl.rank())
    rows.append(dict(feat=c, n=len(x), spearman=rho, rho25=r25, rho26=r26, low=g["mean"].iloc[0], mid=g["mean"].iloc[1], high=g["mean"].iloc[2], cap_low=w.iloc[0], cap_high=w.iloc[2]))
pd.set_option("display.width", 220); print(pd.DataFrame(rows).round(2).to_string(index=False))
