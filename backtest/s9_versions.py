#!/usr/bin/env python3
"""S9 step 5: three fixed 'volatility-regime' versions of the 15m exhaustion setup (thresholds fixed before testing, rounded; derived by looking at the 2026 data, so treat as in-sample).
 V1 high-vol regime      : ATR14(15m)/price >= 0.25%
 V2 V1 + fade rallies    : V1 and short signals only (the high-vol bucket won 51-58% for shorts vs 30-36% for longs)
 V3 V1 + tight candle    : V1 and signal candle stop distance R <= 0.8 ATR (the 2-way split showed smaller candles beat big ones)
Reported: all signals and first-signal-per-day (one trade per day), futures exits (1R / 2R / VWAP) and option-selling P&L, by half-year and index, with a day-cluster bootstrap CI."""
import numpy as np, pandas as pd
rng = np.random.default_rng(11)
d = pd.read_csv("results/s9_signals_2026.csv", parse_dates=["day", "sig_time"]).sort_values(["day", "sig_time"]).reset_index(drop=True)
d["win"] = (d.why_R1 == "target").astype(int); d["half"] = np.where(d.day.dt.month <= 6, "Jan-Jun", "Jul-Oct")
V = {"BASE all signals": d.index == d.index, "V1 atr%>=0.25": d.atr_pct >= .25, "V2 V1 + shorts only": (d.atr_pct >= .25) & (d.dir == "short"), "V3 V1 + R<=0.8 ATR": (d.atr_pct >= .25) & (d.R_atr <= .8)}
def boot(g, col, n=2000):
    days = g.day.unique(); by = {k: v[col].dropna().values for k, v in g.groupby("day")}
    m = [np.concatenate([by[x] for x in rng.choice(days, len(days))]).mean() for _ in range(n)]; return np.percentile(m, [5, 95])
def row(g):
    o = g.opt_pnl.dropna(); w = o[o > 0].sum(); l = -o[o <= 0].sum()
    lo, hi = boot(g, "r_R1") if len(g) > 5 else (np.nan, np.nan)
    return pd.Series(dict(n=len(g), days=g.day.nunique(), win=round(g.win.mean() * 100), R1=round(g.r_R1.mean(), 2), R1_90ci=f"{lo:+.2f}..{hi:+.2f}", R2=round(g.r_R2.mean(), 2), vwap=round(g.r_vwap.mean(), 2),
                          opt_avg=round(o.mean()), opt_tot_k=round(o.sum() / 1e3, 1), opt_win=round((o > 0).mean() * 100), opt_pf=round(w / l, 2) if l else np.nan))
pd.set_option("display.width", 220, "display.max_columns", 30)
for title, base in (("ALL SIGNALS", d), ("ONE TRADE PER DAY (first signal of the day)", None)):
    print("=====", title, "=====")
    for name, m in V.items():
        g = d[m]; g = g.groupby("day").head(1) if base is None else g
        print(f"\n--- {name} ---"); print(row(g).to_frame().T.to_string(index=False))
        print(pd.concat({"half": g.groupby("half").apply(row), "idx": g.groupby("u").apply(row), "dir": g.groupby("dir").apply(row)}).drop(columns=["R1_90ci", "R2", "vwap"]).to_string())
print("\n===== month-by-month for V2 (all signals): n / win% / mean R1 =====")
g = d[V["V2 V1 + shorts only"]]; print(g.groupby(g.day.dt.month).apply(lambda x: f"{len(x)} / {x.win.mean()*100:.0f}% / {x.r_R1.mean():+.2f}").to_string())
