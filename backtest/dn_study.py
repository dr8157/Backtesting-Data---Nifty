#!/usr/bin/env python3
"""0DTE Sensex delta-neutral strangle study (3 lots).  Axes: adjustment rule, premium level (10/20/47.5/70/100), adjust-only-before-12:00, loss-cap framework
(none | cap 10k, wait 30m, re-enter cap 5k), first-30-minute move filter (post-hoc on day).  Output results/_dnstudy_{U}.pkl, prints per-year tables."""
import sys, glob, datetime as dt
import numpy as np, pandas as pd
import os; U = os.environ.get("DN_U", "SENSEX"); sys.path.insert(0, "backtest")
import dn_sensex as dn
BASES = {"hold": dict(v=dict(kind="stop", trig=1e9)), "exit tested 1.5x": dict(v=dict(kind="stop", trig=1.5)),
         "match once": dict(v=dict(kind="match", trig=1.5, cap=1)), "match once <12:00": dict(v=dict(kind="match", trig=1.5, cap=1), until="12:00"),
         "match unlimited <12:00": dict(v=dict(kind="match", trig=1.5), until="12:00"), "match unlimited": dict(v=dict(kind="match", trig=1.5))}
TARGETS = [10, 20, 47.5, 70, 100] if U == 'SENSEX' else [8, 12, 16, 25, 47.5]; CAPS = {"nocap": None, "cap10k+wait30+re5k": (10000, 5000, 30)}; LOTS = 3 if U == "SENSEX" else 4
def run(day, ch, b, tg, cap):
    kw = dict(lots=LOTS, target=tg, adj_until=b.get("until"))
    if cap is None:
        a = dn.sim(day, ch, b["v"], **kw); return None if a is None else (a[0], 0, 0)
    a = dn.sim(day, ch, b["v"], cap_rs=cap[0], **kw)
    if a is None: return None
    pnl, c = a[0], a[4]; re_ = 0
    if c is not None:
        h, m = map(int, c.split(":")); ts = (dt.datetime(2000, 1, 1, h, m) + dt.timedelta(minutes=cap[2])).strftime("%H:%M")
        if ts < "14:30":
            r = dn.sim(day, ch, b["v"], t_start=ts, cap_rs=cap[1], **kw)
            if r: pnl += r[0]; re_ = 1
    return pnl, int(c is not None), re_
idx = pd.read_csv(f"data/hist/{U}_1m.csv", parse_dates=["ts"]).dropna(subset=["close"]); idx["day"] = idx.ts.dt.normalize(); idx["hm"] = idx.ts.dt.strftime("%H:%M")
o = idx[idx.hm == "09:15"].set_index("day").open; c10 = idx[idx.hm == "10:00"].set_index("day").close; move = ((c10 / o) - 1).abs() * 100
meta = pd.read_csv(f"data/opt/{U}_meta.csv", parse_dates=["day", "expiry"]); meta["dte"] = (meta.expiry - meta.day).dt.days; rows = []
for r in meta[meta.dte == 0].itertuples():
    if not glob.glob(f"data/chain/{U}/{r.day:%Y-%m-%d}_*"): continue
    ch = dn.load_day(r.day)
    if not ch["CE"] or not ch["PE"]: continue
    for bn, b in BASES.items():
        for tg in TARGETS:
            for cn, cap in CAPS.items():
                x = run(r.day, ch, b, tg, cap)
                if x: rows.append((r.day, r.day.year, float(move.get(r.day, np.nan)), bn, tg, cn, *x))
d = pd.DataFrame(rows, columns=["day", "year", "move30", "base", "target", "cap", "pnl", "capped", "reent"]); d.to_pickle(f"results/_dnstudy_{U}.pkl"); print(len(d), d.groupby("year").day.nunique().to_dict())
