#!/usr/bin/env python3
"""Reel #2 rule on option premium: 3-min chart, ENTER when a candle closes through VWAP, EXIT when a candle closes through the EMA.
Sell side = premium closes down through VWAP (sell the option); exit when it closes back above the EMA.
Runs a small, pre-declared grid (no tuning on one year): entry rule x exit rule x timeframe x stop width, both indices,
split by year so every variant is judged on 2025 and 2026 separately."""
import itertools, json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = "results/_reel2"
UN = ["SENSEX", "NIFTY"]
GRID = [dict(entry=e, exit=x, tf=tf, sm=sm) for e, x, tf, sm in itertools.product(
    ["vwap_cross", "vwap_cross_ema"], ["ema", "both"], [3, 5, 15], [1.0, 1.5])]
def one(a):
    u, c = a; d = f"{OUT}/{u}_{c['entry']}_{c['exit']}_{c['tf']}_{c['sm']}"
    subprocess.run([sys.executable, "-I", f"{HERE}/vwap_ema_options.py", "--underlying", u, "--tf", str(c["tf"]), "--ema", "9", "20",
                    "--from-date", "2025-01-01", "--to-date", "2026-10-31", "--entry-rule", c["entry"], "--exit-rule", c["exit"],
                    "--stop-mult", str(c["sm"]), "--out", d], check=True, capture_output=True)
    t = pd.read_csv(f"{d}/trades/{u}_options_vwap_ema_trades.csv.gz", parse_dates=["day"]); t = t[t["mode"] == "signal"]
    t["yr"] = t.day.dt.year; t["u"] = u
    for k, v in c.items(): t["c_" + k] = v
    subprocess.run(["rm", "-rf", d]); return t
os.makedirs(OUT, exist_ok=True)
with ThreadPoolExecutor(max_workers=int(os.environ.get("W", "4"))) as ex:
    parts = list(ex.map(one, itertools.product(UN, GRID)))
t = pd.concat(parts); t.to_csv("results/trades/reel2_trades.csv.gz", index=False)
def S(g):
    if len(g) == 0: return dict(n=0)
    w, l = g.loc[g.r > 0, "r"].sum(), -g.loc[g.r <= 0, "r"].sum()
    return dict(n=int(len(g)), avg_r=round(float(g.r.mean()), 3), tot_r=round(float(g.r.sum()), 1), pf=round(float(w / l), 2) if l else None, win=int(round((g.r > 0).mean() * 100)))
rows = []
for (u, e, x, tf, sm, ema, side, yr), g in t.groupby(["u", "c_entry", "c_exit", "c_tf", "c_sm", "ema", "side", "yr"]):
    rows.append(dict(u=u, entry=e, exit=x, tf=tf, stop=sm, ema=ema, side=side, yr=int(yr), **S(g)))
json.dump(rows, open("results/reel2.json", "w"))
print("done", len(rows))
