#!/usr/bin/env python3
"""Daily loss cap on the Sensex delta-neutral strangle: first session capped at CAP1 (MTM of all legs at minute close, rupees, incl. 1pt/side slippage); after a cap hit wait WAIT minutes,
re-enter a fresh 45-50 strangle (same adjustment rule) with a tighter cap CAP2, cut at 15:00. No second re-entry. LOTS lots (3 ~= Rs10 lakh at ~Rs3L margin per Sensex strangle lot, assumption)."""
import sys, glob, datetime as dt
import numpy as np, pandas as pd
sys.argv = ["x", "SENSEX"]; sys.path.insert(0, "backtest")
import dn_sensex as dn, portfolio as pf
BASES = {"hold (no adjust)": dict(kind="stop", trig=1e9), "exit tested leg at 1.5x": dict(kind="stop", trig=1.5), "match once": dict(kind="match", trig=1.5, cap=1), "match unlimited": dict(kind="match", trig=1.5)}
def addmin(t, m): return (dt.datetime.combine(dt.date(2000, 1, 1), t) + dt.timedelta(minutes=m))
def run(day, ch, v, lots, cap1, cap2, wait, reenter=True):
    a = dn.sim(day, ch, v, cap_rs=cap1, lots=lots)
    if a is None: return None
    pnl, n, nl, g, c = a; second = 0
    if c is not None and reenter and cap2:
        h, m = map(int, c.split(":")); ts = addmin(dt.time(h, m), wait).strftime("%H:%M")
        if ts < "14:30":
            b = dn.sim(day, ch, v, t_start=ts, cap_rs=cap2, lots=lots)
            if b: pnl += b[0]; second = 1
    return pnl, int(c is not None), second
meta = pd.read_csv("data/opt/SENSEX_meta.csv", parse_dates=["day", "expiry"]); meta["dte"] = (meta.expiry - meta.day).dt.days
rows = []
for r in meta[meta.dte.isin([0, 1])].itertuples():
    if not glob.glob(f"data/chain/SENSEX/{r.day:%Y-%m-%d}_*"): continue
    ch = dn.load_day(r.day)
    if not ch["CE"] or not ch["PE"]: continue
    for bn, v in BASES.items():
        for lots in (1, 3):
            for tag, (c1, c2, w, re_) in {"no cap": (None, None, 30, False), "cap10k, stop for day": (10000, 5000, 30, False), "cap10k, wait 30m, re-enter cap5k": (10000, 5000, 30, True)}.items():
                o = run(r.day, ch, v, lots, c1, c2, w, re_)
                if o: rows.append((r.day, r.dte, bn, lots, tag, *o))
d = pd.DataFrame(rows, columns=["day", "dte", "base", "lots", "cfg", "pnl", "capped", "reentered"]); d.to_pickle("results/_dncap.pkl")
def s(g):
    p = g.pnl; w = p[p > 0].sum(); l = -p[p <= 0].sum(); eq = p.cumsum()
    return pd.Series(dict(days=len(g), tot_k=p.sum() / 1e3, avg=p.mean(), win=(p > 0).mean() * 100, pf=w / l if l else np.nan, worst=p.min(), mdd_k=(eq - eq.cummax()).min() / 1e3, cap_days=g.capped.sum(), reent=g.reentered.sum()))
pd.set_option("display.width", 250)
for lots in (3, 1):
    for dte in (0, 1):
        print(f"== lots {lots}  DTE {dte}"); print(d[(d.lots == lots) & (d.dte == dte)].groupby(["base", "cfg"]).apply(s).round(1).to_string())
