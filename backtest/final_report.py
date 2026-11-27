#!/usr/bin/env python3
"""Final candidate over 2025-01..2026-10 for both indices -> results/final.json (feeds the report page).
Candidate (chosen because it is positive in all 4 index x year cells, not because it is the best cell):
15-min, EMA 9, SELL ATM option premium, exit when a premium bar closes back above VWAP & EMA, stop 1.5R, all-day entries."""
import subprocess, sys, os, json
import pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); LOT = {"SENSEX": 20, "NIFTY": 65}
out = {"lots": LOT, "cells": [], "equity": {}, "dte": {}, "opt": {}, "hours": {}, "monthly": {}, "summary": {}, "grid": []}
def S(g):
    if len(g) == 0: return dict(n=0)
    w, l = g.loc[g.r > 0, "r"].sum(), -g.loc[g.r <= 0, "r"].sum(); eq = g.sort_values("entry_ts").r.cumsum()
    return dict(n=int(len(g)), avg_r=round(float(g.r.mean()), 3), tot_r=round(float(g.r.sum()), 1), pf=round(float(w / l), 2) if l else None,
                win=int(round((g.r > 0).mean() * 100)), mdd_r=round(float((eq - eq.cummax()).min()), 1))
for u in LOT:
    d = f"results/_f_{u}"
    subprocess.run([sys.executable, "-I", f"{HERE}/vwap_ema_options.py", "--underlying", u, "--tf", "15", "--ema", "9", "20",
                    "--from-date", "2025-01-01", "--to-date", "2026-10-31", "--stop-mult", "1.5", "--out", d], check=True, capture_output=True)
    t = pd.read_csv(f"{d}/trades/{u}_options_vwap_ema_trades.csv.gz", parse_dates=["day", "entry_ts"]); t["opt"] = t.leg.str[:2]
    t = t[t.side == "short"]; t["yr"] = t.day.dt.year
    for ema in (9, 20):
        for mode in ("signal", "trail", "fixed"):
            g = t[(t.ema == ema) & (t["mode"] == mode)]
            for yr in (2025, 2026): out["grid"].append(dict(u=u, ema=ema, mode=mode, yr=yr, **S(g[g.yr == yr])))
    c = t[(t.ema == 9) & (t["mode"] == "signal")].copy()
    for yr in (2025, 2026): out["cells"].append(dict(u=u, yr=yr, **S(c[c.yr == yr])))
    out["summary"][u] = dict(**S(c), pts=round(float(c.pnl_pts.sum())), rs=round(float(c.pnl_pts.sum() * LOT[u])),
        avg_premium=round(float(c.entry.mean())), cost_pts=round(float((c.gross_pts - c.pnl_pts).mean()), 2),
        c2=S(c.assign(r=(c.pnl_pts - (c.gross_pts - c.pnl_pts)) / c.R)),
        top5_share=round(float(c.sort_values("r", ascending=False).r.head(5).sum() / c.r.sum() * 100)), worst_r=round(float(c.r.min()), 2))
    dd = c.sort_values("entry_ts").groupby("day").r.sum().cumsum()
    out["equity"][u] = [[str(k.date()), round(float(v), 2)] for k, v in dd.items()]
    out["dte"][u] = {f"{yr}": {b: S(c[(c.yr == yr) & (c.bk == b)]) for b in ["0", "1", "2", "3+"]} for yr in (2025, 2026)}
    out["opt"][u] = {f"{yr}": {o: S(c[(c.yr == yr) & (c.opt == o)]) for o in ("CE", "PE")} for yr in (2025, 2026)}
    out["hours"][u] = {f"{yr}": {lab: S(c[(c.yr == yr) & (c.hhmm >= lo) & (c.hhmm < hi)]) for lab, lo, hi in
        [("10:30-11:30", 1030, 1130), ("11:30-12:30", 1130, 1230), ("12:30-13:30", 1230, 1330), ("13:30-14:45", 1330, 1445)]} for yr in (2025, 2026)}
    out["monthly"][u] = {str(k): round(float(v), 1) for k, v in c.groupby(c.day.dt.strftime("%Y-%m")).r.sum().items()}
    subprocess.run(["rm", "-rf", d])
json.dump(out, open("results/final.json", "w"))
for u in LOT: print(u, out["summary"][u])
