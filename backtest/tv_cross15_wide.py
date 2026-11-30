#!/usr/bin/env python3
"""Wider-stop versions of the TradingView '1m close crosses prev 15m close' rule (see tv_cross15.py).  Same entry; only the stop changes.
Stops (SELL mirror on option premium / SHORT on the index; BUY mirror image):
  prev1m  : previous 1-minute high/low (the published stop)       last5m : extreme of the last 5 one-minute candles
  prev15m : the previous COMPLETED 15-minute candle's high/low     pctX   : entry +/- X% (options 10, 20) or X per mille of price (index 1, 2, 3)
Targets: 1R and 2R.  Options: doc cost model + 1pt slippage per side (0 shown for gross).  Index: round-trip cost 0.027% of price."""
import glob, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portfolio as pf
LOT = {"NIFTY": 65, "SENSEX": 20}


def trades(df, mode, stop_kind, rr, pct=None):
    o, h, l, c = df.open.values, df.high.values, df.low.values, df.close.values; ts = df.index
    m = (ts.hour * 60 + ts.minute - 555).values; blk = m // 15
    last15 = {}; bh, bl = {}, {}
    for i in range(len(c)):
        last15[blk[i]] = c[i]; bh[blk[i]] = max(bh.get(blk[i], -1e18), h[i]); bl[blk[i]] = min(bl.get(blk[i], 1e18), l[i])
    P = np.array([last15.get(b - 1, np.nan) if b >= 1 else np.nan for b in blk]); out = []; i = 1
    while i < len(c) - 1:
        if m[i] >= 360 or np.isnan(P[i]) or np.isnan(P[i - 1]) or m[i] < 16: i += 1; continue
        if mode == "sell": sig = c[i] < P[i] and c[i - 1] >= P[i - 1] and h[i - 1] > c[i]
        else: sig = c[i] > P[i] and c[i - 1] <= P[i - 1] and l[i - 1] < c[i]
        if not sig: i += 1; continue
        e = c[i]
        if stop_kind == "prev1m": st = h[i - 1] if mode == "sell" else l[i - 1]
        elif stop_kind == "last5m": st = h[max(0, i - 4):i + 1].max() if mode == "sell" else l[max(0, i - 4):i + 1].min()
        elif stop_kind == "prev15m": st = bh[blk[i] - 1] if mode == "sell" else bl[blk[i] - 1]
        else: st = e * (1 + pct) if mode == "sell" else e * (1 - pct)
        R = (st - e) if mode == "sell" else (e - st)
        if R <= 0: i += 1; continue
        tgt = e - rr * R if mode == "sell" else e + rr * R; px, why, jx = None, "time", len(c) - 1
        for j in range(i + 1, len(c)):
            if mode == "sell":
                if h[j] >= st: px, why, jx = max(st, o[j]), "stop", j; break
                if l[j] <= tgt: px, why, jx = tgt, "target", j; break
            else:
                if l[j] <= st: px, why, jx = min(st, o[j]), "stop", j; break
                if h[j] >= tgt: px, why, jx = tgt, "target", j; break
            if m[j] >= 360: px, why, jx = c[j], "time", j; break
        if px is None: px = c[-1]
        out.append((e, px, R, why, (ts[jx] - ts[i]).total_seconds() / 60)); i = jx + 1
    return out


def opt_file(args):
    f, u, kinds = args; day = pd.Timestamp(os.path.basename(f)[:10])
    if not (pd.Timestamp("2025-01-01") <= day <= pd.Timestamp("2026-10-30")): return []
    df = pd.read_csv(f, parse_dates=["ts"]);
    if len(df) < 300: return []
    df = df.set_index("ts").sort_index(); rows = []
    for (sk, pct) in kinds:
        for rr in (1, 2):
            for mode in ("sell", "buy"):
                for e, x, R, why, hold in trades(df, mode, sk, rr, pct):
                    for slip in (0.0, 1.0):
                        q = LOT[u]
                        if mode == "sell": pnl = pf.short_pnl(e, x, q, day, slip)
                        else: b, s = e + slip, x - slip; pnl = (s - b) * q - pf.charges(s, b, q, day)
                        rows.append((u, f"{sk}{'' if pct is None else int(pct*100)}", rr, mode, slip, day.year, pnl, e, R, why))
    return rows


def idx_day(args):
    u, g, kinds = args; g = g.set_index("ts").sort_index(); rows = []
    for (sk, pct) in kinds:
        for rr in (1, 2, 3):
            for mode in ("sell", "buy"):
                for e, x, R, why, hold in trades(g, mode, sk, rr, pct):
                    gross = (x - e) if mode == "buy" else (e - x); rows.append((u, f"{sk}{'' if pct is None else round(pct*1000)}", rr, mode, g.index[0].year, gross / R, 0.00027 * e / R, why))
    return rows


if __name__ == "__main__":
    kinds_o = [("prev1m", None), ("last5m", None), ("prev15m", None), ("pct", 0.10), ("pct", 0.20)]
    jobs = []
    for u in ("NIFTY", "SENSEX"):
        for f in sorted(glob.glob(f"data/opt/{u}_1m/*_CE0.csv") + glob.glob(f"data/opt/{u}_1m/*_PE0.csv")): jobs.append((f, u, kinds_o))
    with ProcessPoolExecutor(max_workers=4) as ex: res = [r for chunk in ex.map(opt_file, jobs, chunksize=20) for r in chunk]
    o = pd.DataFrame(res, columns=["u", "stop", "rr", "mode", "slip", "yr", "pnl", "entry", "R", "why"]); o.to_pickle("results/_tvw_opt.pkl")
    def S(g):
        w, l = g.loc[g.pnl > 0, "pnl"].sum(), -g.loc[g.pnl <= 0, "pnl"].sum()
        return pd.Series(dict(n=len(g), win=round((g.pnl > 0).mean() * 100), avg_rs=round(g.pnl.mean()), total_rs=round(g.pnl.sum()), pf=round(w / l, 2) if l else np.nan, medR_pct=round((g.R / g.entry).median() * 100, 1)))
    pd.set_option("display.width", 230); pd.set_option("display.max_rows", 300)
    print("OPTIONS, both indices, calls+puts pooled, 1pt slippage (slip=1) | gross-ish (slip=0)")
    for slip in (1.0, 0.0):
        print(f"\n-- slippage {slip}"); print(o[o.slip == slip].groupby(["mode", "stop", "rr"]).apply(S).to_string())
