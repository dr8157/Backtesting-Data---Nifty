#!/usr/bin/env python3
"""S6 candidate: Sensex 0DTE delta-neutral strangle. Match-once adjustment, premium 47.5, loss cap 10k -> wait 30m -> re-enter cap 5k, skip if first-30-min move > 0.4%.
Sizing / hedging variants and drawdown on a Rs10 lakh account.  Output results/s6_trades_{U}.csv"""
import sys, glob, datetime as dt
import numpy as np, pandas as pd
import os; U = os.environ.get("DN_U", "SENSEX"); sys.path.insert(0, "backtest")
import dn_sensex as dn
TG = float(os.environ.get('DN_TARGET', 47.5)); V = dict(kind="match", trig=1.5, cap=1); CAPS = (10000, 5000, 30)
CFG = {"naked 3 lots": (3, None), "hedged ₹20, 3 lots": (3, 20), "hedged ₹20, 8 lots": (8, 20), "hedged ₹10, 8 lots": (8, 10), "hedged ₹5, 8 lots": (8, 5), "hedged ₹5, 3 lots": (3, 5)} if U == "SENSEX" else {"naked 4 lots": (4, None), "hedged ₹5, 4 lots": (4, 5), "hedged ₹5, 10 lots": (10, 5), "hedged ₹2, 10 lots": (10, 2), "hedged ₹2, 4 lots": (4, 2)}
def run(day, ch, lots, hedge):
    a = dn.sim(day, ch, V, cap_rs=CAPS[0], lots=lots, hedge=hedge, target=TG)
    if a is None: return None
    pnl, c = a[0], a[4]; k = 0
    if c is not None:
        h, m = map(int, c.split(":")); ts = (dt.datetime(2000, 1, 1, h, m) + dt.timedelta(minutes=CAPS[2])).strftime("%H:%M")
        if ts < "14:30":
            r = dn.sim(day, ch, V, t_start=ts, cap_rs=CAPS[1], lots=lots, hedge=hedge, target=TG)
            if r: pnl += r[0]; k = 1
    return pnl, int(c is not None), k
idx = pd.read_csv(f"data/hist/{U}_1m.csv", parse_dates=["ts"]).dropna(subset=["close"]); idx["day"] = idx.ts.dt.normalize(); idx["hm"] = idx.ts.dt.strftime("%H:%M")
move = ((idx[idx.hm == "10:00"].set_index("day").close / idx[idx.hm == "09:15"].set_index("day").open) - 1).abs() * 100
meta = pd.read_csv(f"data/opt/{U}_meta.csv", parse_dates=["day", "expiry"]); meta["dte"] = (meta.expiry - meta.day).dt.days; rows = []
for r in meta[meta.dte == 0].itertuples():
    if not glob.glob(f"data/chain/{U}/{r.day:%Y-%m-%d}_*"): continue
    mv = float(move.get(r.day, np.nan)); ch = dn.load_day(r.day)
    if not ch["CE"] or not ch["PE"]: continue
    for name, (lots, hg) in CFG.items():
        x = run(r.day, ch, lots, hg)
        if x: rows.append((r.day, mv, name, *x))
d = pd.DataFrame(rows, columns=["day", "move30", "cfg", "pnl", "capped", "reent"]); d.to_csv(f"results/s6_trades_{U}.csv", index=False)
CAPITAL = 1_000_000; pd.set_option("display.width", 250)
for name in CFG:
    g = d[(d.cfg == name)].sort_values("day")
    for lab, gg in (("filtered (move<=0.4%)", g[g.move30 <= 0.4]), ("all days", g)):
        out = {}
        for y in (2025, 2026, "both"):
            x = gg if y == "both" else gg[gg.day.dt.year == y]; p = x.pnl.values; eq = np.cumsum(p); dd = (eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min() if len(p) else 0
            w = p[p > 0].sum(); l = -p[p <= 0].sum()
            out[y] = dict(days=len(p), net_k=p.sum() / 1e3, ret_pct=p.sum() / CAPITAL * 100, win=(p > 0).mean() * 100, pf=w / l if l else np.nan, worst_day_k=p.min() / 1e3, maxDD_k=dd / 1e3, maxDD_pct=dd / CAPITAL * 100)
        print(f"\n## {name} | {lab}"); print(pd.DataFrame(out).round(1).to_string())
