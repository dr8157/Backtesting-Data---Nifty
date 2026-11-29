#!/usr/bin/env python3
"""
Hedged vs unhedged results for the Bollinger-breakdown candidate (ATM short, trail exit, stop 1.5x alert range).
Hedge: buy the same-side far-OTM option (premium ~Rs20 Sensex / Rs5 Nifty on expiry day; Rs40 / Rs10 on other days) at the
entry minute, sell it when the short is closed.  Costs on the hedge: slippage max(Rs0.5, 5% of price) each way + 5 bps.
Hedge exit price = last traded close at or before the short's exit minute (stale prices are used as is).
Sizing on Rs10L: unhedged 5 lots (~Rs9L margin at Rs1.8L/lot); hedged 9 lots (~Rs9L margin at Rs1.0L/lot, user's broker check for Sensex;
Nifty assumed the same).  A second signal on the same index while a position is open is skipped.
"""
import os, sys
import numpy as np, pandas as pd
LOT = {"NIFTY": 65, "SENSEX": 20}; CAP = 1_000_000
tr = pd.read_csv("data/hedge/trades_atm.csv", parse_dates=["day", "entry_ts", "exit_ts"])
sel = pd.concat([pd.read_csv(f) for f in sorted(__import__("glob").glob("data/hedge/sel_*.csv"))])
sel["entry_ts"] = pd.to_datetime(sel.entry_ts)
tr = tr.merge(sel[["u", "day", "opt", "entry_ts", "strike", "symbol", "hedge_px", "target", "dist"]].assign(day=lambda d: pd.to_datetime(d.day)), on=["u", "day", "opt", "entry_ts"], how="left")
def px_at(sym, day, ts):
    f = f"data/hedge/cache/{sym}_{day:%Y-%m-%d}.csv"
    if not os.path.exists(f): return None
    d = pd.read_csv(f, parse_dates=["ts"]).set_index("ts"); d = d[d.index <= ts]
    return float(d.close.iloc[-1]) if len(d) else None
rows = []
for _, r in tr.iterrows():
    if pd.isna(r.strike): rows.append(dict(**r.to_dict(), hedge_pnl=np.nan)); continue
    b = px_at(r.symbol, r.day, r.entry_ts); s = px_at(r.symbol, r.day, r.exit_ts)
    if b is None or s is None: rows.append(dict(**r.to_dict(), hedge_pnl=np.nan)); continue
    slip_b = max(0.5, 0.05 * b); slip_s = max(0.5, 0.05 * s)
    buy = b + slip_b; sell = max(0.0, s - slip_s); cost = 0.0005 * sell
    rows.append(dict(**r.to_dict(), hedge_buy=buy, hedge_sell=sell, hedge_pnl=sell - buy - cost))
d = pd.DataFrame(rows); d["hedged_pnl"] = d.pnl + d.hedge_pnl
print("trades:", len(d), "| hedge found for:", int(d.hedge_pnl.notna().sum()))
print("unhedged-only fallback used for missing hedges: ", int(d.hedge_pnl.isna().sum()))
d = d[d.hedge_pnl.notna()].copy()
d["rs_u"] = d.pnl * d.u.map(LOT); d["rs_h"] = d.hedged_pnl * d.u.map(LOT); d["rs_hedge"] = d.hedge_pnl * d.u.map(LOT)
d["bucket"] = np.where(d.dte == "0", "expiry day", "other days")
def dd(p): eq = p.cumsum(); return (eq - eq.cummax().clip(lower=0)).min()
def skip(g):
    keep = []
    for (u, day), gg in g.sort_values("entry_ts").groupby(["u", "day"]):
        free = pd.Timestamp.min
        for i, r in gg.iterrows():
            if r.entry_ts >= free: keep.append(i); free = r.exit_ts
    return g.loc[keep]
print("\n=== PER LOT (1 lot per trade), every signal. Hedge P&L is included in 'hedged'")
rows = []
for (u, yr, bk), g in list(d.groupby(["u", "yr", "bucket"])) + list(d.groupby(["u", "yr"]).apply(lambda x: x).groupby(["u", "yr"])):
    pass
def line(g):
    return dict(n=len(g), win_unh=f"{(g.pnl>0).mean()*100:.0f}%", win_hed=f"{(g.hedged_pnl>0).mean()*100:.0f}%", unhedged=round(g.rs_u.sum()), hedge_pnl=round(g.rs_hedge.sum()), hedged=round(g.rs_h.sum()),
                worst_unh=round(g.rs_u.min()), worst_hed=round(g.rs_h.min()), avg_hedge_px=round(g.hedge_buy.mean(), 1))
out = []
for u in ("NIFTY", "SENSEX"):
    for yr in (2025, 2026):
        for bk in ("expiry day", "other days", "all"):
            g = d[(d.u == u) & (d.yr == yr) & ((d.bucket == bk) if bk != "all" else True)]
            if len(g): out.append(dict(index=u, year=yr, days=bk, **line(g)))
pd.set_option("display.width", 220); print(pd.DataFrame(out).to_string(index=False))
print("\n=== Rs10L PLAN: unhedged 5 lots vs hedged 9 lots (same ~Rs9L margin), Nifty+Sensex combined, skip overlapping 2nd signal")
res = []
for lab, lots, col in (("unhedged 5 lots", 5, "rs_u"), ("hedged 9 lots", 9, "rs_h")):
    for yr in (2025, 2026):
        for scope, f in (("all days", lambda x: x), ("expiry day only", lambda x: x[x.bucket == "expiry day"])):
            g = skip(f(d[d.yr == yr]).copy()).sort_values("entry_ts"); p = g[col] * lots
            res.append(dict(plan=lab, year=yr, scope=scope, trades=len(g), win=f"{(p>0).mean()*100:.0f}%", profit=round(p.sum()), ret=f"{p.sum()/CAP*100:+.1f}%", maxdd=f"{round(dd(p)):,} ({dd(p)/CAP*100:.1f}%)", worst=round(p.min())))
print(pd.DataFrame(res).to_string(index=False))
d.to_csv("results/hedge_backtest_trades.csv", index=False)
