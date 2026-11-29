#!/usr/bin/env python3
"""Trailing-stop comparison for the Bollinger breakdown candidate (5-min, BB(20,1.5), band width>40%, candle>15% of price).
Exits: rr1..rr4 fixed targets, trail (1R behind after +1R), trailH (0.5R behind), ladder (stepped locks), eod (stop only)."""
import sys, os, glob
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bb_study as b, vwap_ema as ve
b.CAND = True; b.STOPS = ["alert_high", "rng1.5"]; b.EXITS = ["rr1", "rr2", "rr3", "rr4", "trail", "trailH", "ladder", "eod"]
t, a = b.main(5, 20, 1.5)
expd = {}
for u in t.u.unique():
    e = pd.read_csv(f"data/opt/{u}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist()
    days = sorted({pd.Timestamp(os.path.basename(x)[:10]) for x in glob.glob(f"data/opt/{u}_1m/*.csv")}); expd[u] = ve.dte_map(days, e)
t["dte"] = [("n/a" if pd.isna(expd[u].get(d)) else ("0" if expd[u][d] == 0 else "1" if expd[u][d] == 1 else "2+")) for u, d in zip(t.u, t.day)]
t["yr"] = t.day.dt.year; t.to_pickle("results/_bb_trail.pkl")
# trade list for the hedge study: ATM only, stop 1.5x alert range, premium floor
FL = {"NIFTY": 20, "SENSEX": 40}
h = t[(t.off == 0) & (t.stop == "rng1.5") & (t.exit == "trail") & (t.entry >= t.u.map(FL))]
os.makedirs("data/hedge", exist_ok=True); h.to_csv("data/hedge/trades_atm.csv", index=False); print("trades", len(t), "unique", len(t[(t.stop == "rng1.5") & (t.exit == "eod")]))
