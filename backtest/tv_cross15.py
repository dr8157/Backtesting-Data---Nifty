#!/usr/bin/env python3
"""
TradingView 'Close Cross Prev 15m Close + SL & Targets' (rrk2006hyd), rebuilt from its published description, run on ATM option premium charts.
Published rule (long only): 1-minute close crosses ABOVE the close of the most recently completed 15-minute candle; valid if the previous 1-minute low < current
close; entries 09:15-15:15; stop = previous 1-minute low; primary target = 2R; square off 15:15-15:30; fills at bar close.
  BUY  = the literal rule on the option's premium (shown for contrast).
  SELL = mirror for option selling: close crosses BELOW the previous completed 15-minute close; valid if the previous 1-minute high > current close;
         sell at the bar close, stop = previous 1-minute high, target = entry - 2R, flat at 15:15.
Option premium series are per day (each day a different contract), so the first signal is possible after the first completed 15-minute candle (09:31).
One position per series at a time.  Costs: doc cost model, slippage SLIP points per side (default 1).  Data: ATM CE/PE (offset 0), nearest weekly expiry, 2025-01..2026-10.
"""
import glob, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portfolio as pf, vwap_ema as ve
LOT = {"NIFTY": 65, "SENSEX": 20}


def series_trades(df, mode, rr=2.0, min_r_pct=0.0):
    o, h, l, c = df.open.values, df.high.values, df.low.values, df.close.values; ts = df.index
    m = (ts.hour * 60 + ts.minute - 555).values; blk = m // 15
    last15 = {}                                   # block -> close of its last minute
    for i in range(len(c)): last15[blk[i]] = c[i]
    P = np.array([last15.get(b - 1, np.nan) if b >= 1 else np.nan for b in blk])
    trades = []; i = 1
    while i < len(c) - 1:
        if m[i] >= 360 or np.isnan(P[i]) or np.isnan(P[i - 1]) or m[i] < 16: i += 1; continue          # entries before 15:15, after the first completed 15m candle
        if mode == "sell": sig = c[i] < P[i] and c[i - 1] >= P[i - 1] and h[i - 1] > c[i]
        else: sig = c[i] > P[i] and c[i - 1] <= P[i - 1] and l[i - 1] < c[i]
        if not sig: i += 1; continue
        entry = c[i]; stop = h[i - 1] if mode == "sell" else l[i - 1]; R = abs(stop - entry)
        if R <= 0 or R < min_r_pct / 100 * entry: i += 1; continue
        tgt = entry - rr * R if mode == "sell" else entry + rr * R
        px, why, j_ex = None, "time", len(c) - 1
        for j in range(i + 1, len(c)):
            if mode == "sell":
                if h[j] >= stop: px, why, j_ex = max(stop, o[j]), "stop", j; break
                if l[j] <= tgt: px, why, j_ex = tgt, "target", j; break
            else:
                if l[j] <= stop: px, why, j_ex = min(stop, o[j]), "stop", j; break
                if h[j] >= tgt: px, why, j_ex = tgt, "target", j; break
            if m[j] >= 360: px, why, j_ex = c[j], "time", j; break
        if px is None: px, j_ex = c[-1], len(c) - 1
        trades.append(dict(entry_ts=ts[i], exit_ts=ts[j_ex], entry=entry, exit=px, R=R, why=why)); i = j_ex + 1
    return trades


def main(slips=(0.0, 1.0), min_r_pct=0.0):
    rows = []
    for u in ("NIFTY", "SENSEX"):
        dtes = None
        for f in sorted(glob.glob(f"data/opt/{u}_1m/*_CE0.csv") + glob.glob(f"data/opt/{u}_1m/*_PE0.csv")):
            day = pd.Timestamp(os.path.basename(f)[:10]); side = os.path.basename(f)[11:13]
            if not (pd.Timestamp("2025-01-01") <= day <= pd.Timestamp("2026-10-30")): continue
            df = pd.read_csv(f, parse_dates=["ts"]);
            if len(df) < 300: continue
            df = df.set_index("ts").sort_index()
            for mode in ("sell", "buy"):
                for t in series_trades(df, mode, min_r_pct=min_r_pct):
                    for slip in slips:
                        q = LOT[u]
                        pnl = pf.short_pnl(t["entry"], t["exit"], q, day, slip) if mode == "sell" else -pf.short_pnl(t["exit"], t["entry"], q, day, -slip) if False else None
                        if mode == "sell": pnl = pf.short_pnl(t["entry"], t["exit"], q, day, slip)
                        else:   # long option: buy at entry (+slip), sell at exit (-slip); same charge model on the sell leg
                            b, s = t["entry"] + slip, t["exit"] - slip; pnl = (s - b) * q - pf.charges(s, b, q, day)
                        rows.append(dict(u=u, day=day, side=side, mode=mode, slip=slip, pnl=pnl, r=pnl / (t["R"] * q), why=t["why"], entry=t["entry"], R=t["R"], hold=(t["exit_ts"] - t["entry_ts"]).total_seconds() / 60))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    mr = float(sys.argv[1]) if len(sys.argv) > 1 else 0.0
    d = main(min_r_pct=mr); d["yr"] = d.day.dt.year; d.to_pickle(f"results/_tv_{mr}.pkl")
    def S(g):
        w, l = g.loc[g.pnl > 0, "pnl"].sum(), -g.loc[g.pnl <= 0, "pnl"].sum()
        return pd.Series(dict(n=len(g), win=round((g.pnl > 0).mean() * 100), avg_rs=round(g.pnl.mean(), 1), total_rs=round(g.pnl.sum()), pf=round(w / l, 2) if l else np.nan, med_R=round(g.R.median(), 2), avg_hold_min=round(g.hold.mean())))
    pd.set_option("display.width", 220); pd.set_option("display.max_rows", 200)
    print(f"min risk filter: {mr}% of premium")
    print(d.groupby(["mode", "slip", "u", "side"]).apply(S).to_string())
