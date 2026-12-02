#!/usr/bin/env python3
"""Execute underlying (futures) EMT signals as option SELLING: short signal -> sell CE, long signal -> sell PE.
Strike = available strike (ATM at open +-offset files) nearest the futures price at entry. Sell at entry-minute close, buy back at exit-minute close (<=15:14), doc cost model, 1pt slippage/side."""
import glob, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portfolio as pf
LOT = {"NIFTY": 65, "SENSEX": 20}; STEP = {"NIFTY": 50, "SENSEX": 100}
d = pd.read_pickle("results/_emtfut.pkl"); d = d[d.day >= "2026-01-02"]
meta = {u: pd.read_csv(f"data/opt/{u}_meta.csv", parse_dates=["day"]).set_index("day") for u in LOT}
cache = {}
def load(u, day, side, off):
    k = (u, day, side, off)
    if k not in cache:
        tag = "0" if off == 0 else f"{off:+d}"; f = f"data/opt/{u}_1m/{day:%Y-%m-%d}_{side}{tag}.csv"
        cache[k] = pd.read_csv(f, parse_dates=["ts"]).drop_duplicates("ts", keep="last").set_index("ts").close if os.path.exists(f) else None
    return cache[k]
out = []
for r in d.itertuples():
    if r.day not in meta[r.u].index: continue
    m = meta[r.u].loc[r.day]; side = "CE" if r.dir == "short" else "PE"
    offs = [o for o in (-2, -1, 0, 1, 2) if load(r.u, r.day, side, o) is not None]
    if not offs: continue
    for mode in ("ATM", "ITM1"):
        # ATM = nearest strike to spot; ITM1 = one strike lower for CE / higher for PE (more delta)
        base = min(offs, key=lambda o: abs(m.atm + o * STEP[r.u] - r.entry))
        o = base if mode == "ATM" else base + (-1 if side == "CE" else 1)
        s = load(r.u, r.day, side, o)
        if s is None: continue
        et = r.entry_ts.floor("min"); xt = min(r.exit_ts.floor("min"), pd.Timestamp(f"{r.day:%Y-%m-%d} 15:14"))
        if et not in s.index or xt not in s.index or xt <= et: continue
        sp, bp = s[et], s[xt]
        if not (sp >= (20 if r.u == "NIFTY" else 40)): continue
        pnl = pf.short_pnl(sp, bp, LOT[r.u], r.day, 1.0)
        out.append((r.u, r.day, r.dte, r.dir, r.typ, r.ref, r.k, r.exit, mode, sp, bp, pnl, r.net_r))
o = pd.DataFrame(out, columns=["u", "day", "dte", "dir", "typ", "ref", "k", "exit", "mode", "sell", "buy", "pnl", "fut_r"]); o.to_pickle("results/_emtfut_opt.pkl")
def s(g):
    w = g.pnl[g.pnl > 0].sum(); l = -g.pnl[g.pnl <= 0].sum()
    return pd.Series(dict(n=len(g), avg_rs=g.pnl.mean(), tot_k=g.pnl.sum() / 1e3, win=(g.pnl > 0).mean() * 100, pf=w / l if l else np.nan))
pd.set_option("display.width", 200); pd.set_option("display.max_rows", 400)
a = o[o["mode"] == "ATM"]
print("ATM by u,dir,typ,exit"); print(a.groupby(["u", "dir", "typ", "exit"]).apply(s).round(2))
print("ATM by dte"); print(a.groupby(["u", "dte"]).apply(s).round(2))
print("ITM1 by u,dir,typ"); print(o[o["mode"] == "ITM1"].groupby(["u", "dir", "typ"]).apply(s).round(2))
print("ATM, stretched (k!=atr0) by u,dir"); print(a[a.k != "atr0"].groupby(["u", "dir", "typ"]).apply(s).round(2))
