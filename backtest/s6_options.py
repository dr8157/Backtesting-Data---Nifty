#!/usr/bin/env python3
"""S6 signals traded as ATM option SELLING (2025-01..2026-10, where we have 1-minute ATM option data).
Bullish pattern -> sell the ATM put; bearish pattern -> sell the ATM call.  Entry = the minute the underlying breaks C3's high/low (option price at that minute's close);
exit = when the underlying exit (stop / target / trail from the index test) happens, but never later than 15:14 of the entry day (intraday option selling).
Strike = the one of ATM-2 / ATM / ATM+2 (picked at 09:15) nearest the index at entry.  Costs: S1 cost model, slippage 1 point per side.  Rupees per 1 lot (Nifty 65, Sensex 20)."""
import csv, glob, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portfolio as pf
LOT = {"NIFTY": 65, "SENSEX": 20}; STEP = {"NIFTY": 50, "SENSEX": 100}
t = pd.read_pickle("results/_s6_trades.pkl"); t = t[(t.stop == "base") & (t.year >= 2025) & (t.entry_ts <= pd.Timestamp("2026-10-30"))]
idx = {u: pd.read_csv(f"data/hist/{u}_1m.csv", parse_dates=["ts"]).set_index("ts") for u in ("NIFTY", "SENSEX")}
meta = {u: {r["day"]: int(float(r["atm"])) for r in csv.DictReader(open(f"data/opt/{u}_meta.csv"))} for u in ("NIFTY", "SENSEX")}
cache = {}
def leg(u, day, side, off):
    k = (u, day, side, off)
    if k not in cache:
        f = f"data/opt/{u}_1m/{day}_{side}{off:+d}.csv" if off else f"data/opt/{u}_1m/{day}_{side}0.csv"
        cache[k] = pd.read_csv(f, parse_dates=["ts"]).set_index("ts") if os.path.exists(f) else None
    return cache[k]
rows = []
for r in t.itertuples():
    u = r.u; d = r.entry_ts.normalize(); ds = f"{d:%Y-%m-%d}"
    if ds not in meta[u]: continue
    spot = idx[u].close.asof(r.entry_ts); atm = meta[u][ds]
    off = min((-2, 0, 2), key=lambda o: abs(atm + o * STEP[u] - spot)); side = "PE" if r.side == "long" else "CE"
    df = leg(u, ds, side, off)
    if df is None: continue
    ex_ts = min(r.exit_ts, pd.Timestamp(f"{ds} 15:14"))
    if ex_ts <= r.entry_ts: continue
    ent, ext = df.close.asof(r.entry_ts), df.close.asof(ex_ts)
    if not (ent > 5) or np.isnan(ext): continue
    qty = LOT[u]; pnl = pf.short_pnl(ent, ext, qty, d, 1.0)
    rows.append(dict(u=u, tf=r.tf, kind=r.kind, side=r.side, exit=r.exit, year=d.year, pnl=pnl, ent=ent, pct=(ent - ext) / ent * 100))
o = pd.DataFrame(rows); o.to_pickle("results/_s6_opt.pkl")
def S(g):
    w, l = g.loc[g.pnl > 0, "pnl"].sum(), -g.loc[g.pnl <= 0, "pnl"].sum()
    return pd.Series(dict(n=len(g), win=round((g.pnl > 0).mean() * 100), avg_rs=round(g.pnl.mean()), total_rs=round(g.pnl.sum()), pf=round(w / l, 2) if l else np.nan))
pd.set_option("display.width", 230); pd.set_option("display.max_rows", 300)
print("option-selling overlay, 1 lot, 2025-01..2026-10 (rows: kind x side x exit; both indices pooled, all timeframes)")
print(o.groupby(["kind", "side", "exit"]).apply(S).to_string())
print("\nstrict + loose by timeframe (exit R2)")
print(o[(o.exit == "R2") & (o.kind != "control")].groupby(["kind", "tf", "side"]).apply(S).to_string())
