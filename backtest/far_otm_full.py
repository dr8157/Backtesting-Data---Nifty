#!/usr/bin/env python3
"""
Far-OTM (Rs1-3) options: do they spike with India VIX / volatility, or with spot moving toward the strike?  Nifty + Sensex, DTE 0-4.
Series: strikes found by fetch/fetch_far_otm.py (call above / put below ATM, about Rs1-3 at 09:20).  Event = every 5-minute mark (09:30-15:00) where the option
traded in that minute with a close between Rs1 and Rs3.  Spike = its CLOSE reaches >= 1.5x / 2x its price within the next W minutes (W = 15, 30, 60).
Features known at the event time: India VIX level and its change over the previous 5 / 15 minutes, spot move toward the strike and spot activity over the previous 15
minutes, the option's own previous 15-minute change, days to expiry, hour.  Forward (descriptive only): VIX and spot change over the window.
"""
import csv, glob, os, re, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vwap_ema as ve
EX = {"SENSEX": "BSE", "NIFTY": "NSE"}
SP = "/tmp/claude-0/-home-user-Backtesting-Data---Nifty/1b39f6ce-ac96-54a8-b8e9-770c9d95548b/scratchpad"


def selections():
    rows = []
    for f in glob.glob("data/far/sel_*.csv"): rows += pd.read_csv(f).to_dict("records")
    if rows: return pd.DataFrame(rows)
    meta = {u: {r["day"]: r for r in csv.DictReader(open(f"data/opt/{u}_meta.csv"))} for u in EX}      # fall back to the fetch logs while a fetch is still running
    for lf in glob.glob(f"{SP}/far_*.log"):
        u = os.path.basename(lf).split("_")[1]
        for line in open(lf):
            m = re.match(r"(\d{4}-\d{2}-\d{2}) (CE|PE) atm (\d+) picked \[(.*)\]", line)
            if not m: continue
            ds, side, atm, items = m.groups()
            for k, p in re.findall(r"\((\d+), ([\d.]+)\)", items):
                rows.append(dict(u=u, day=ds, expiry=meta[u][ds]["expiry"], side=side, strike=int(k), atm=int(atm), p0920=float(p),
                                 symbol=f"{EX[u]}-{u}-{pd.Timestamp(meta[u][ds]['expiry']):%d%b%y}-{k}-{side}"))
    return pd.DataFrame(rows)


def build(sel, W=(15, 30, 60)):
    vix = pd.read_csv("data/hist/VIX_1m.csv", parse_dates=["ts"]).drop_duplicates("ts").set_index("ts").close
    out = []; spots = {}
    for u in ("NIFTY", "SENSEX"):
        s = pd.read_csv(f"data/hist/{u}_1m.csv", parse_dates=["ts"]).set_index("ts").close; spots[u] = s[s.index >= "2025-01-01"]
    dte = {}
    for u in ("NIFTY", "SENSEX"):
        days = sorted({pd.Timestamp(x) for x in sel[sel.u == u].day})
        ex = pd.read_csv(f"data/opt/{u}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist()
        dte[u] = ve.dte_map(days, ex) if days else {}
    for r in sel.itertuples():
        f = f"data/far/cache/{r.symbol}_{r.day}.csv"
        if not os.path.exists(f): continue
        df = pd.read_csv(f, parse_dates=["ts"]).drop_duplicates("ts", keep="last").set_index("ts")
        d = pd.Timestamp(r.day); sp = spots[r.u][spots[r.u].index.normalize() == d]
        if len(df) < 5 or len(sp) < 300: continue
        idx = sp.index; cl = df.close.reindex(idx).ffill(limit=10); vol = df.volume.reindex(idx).fillna(0)
        vx = vix.reindex(idx).ffill(limit=5); sg = 1 if r.side == "CE" else -1
        for t in range(15, min(345, len(idx) - 2), 5):
            p = cl.iloc[t]
            if not (1.0 <= p <= 3.0) or vol.iloc[t] <= 0: continue
            s0 = sp.iloc[t]; sprev = sp.iloc[t - 15]; tp = sg * (s0 / sprev - 1) * 1e4
            v0, v15, v5 = vx.iloc[t], vx.iloc[t - 15], vx.iloc[t - 5]
            for w in W:
                if t + w >= len(idx) - 1: continue
                fw = cl.iloc[t + 1:t + w + 1]
                if fw.isna().all(): continue
                s1 = sp.iloc[t + w]; vN = vx.iloc[t + w]
                out.append(dict(u=r.u, day=d, side=r.side, dte=int(dte[r.u].get(d, -1)), strike=r.strike, dist=abs(r.strike - r.atm), t=t, W=w, p=p, mx=fw.max() / p, ret_end=fw.iloc[-1] / p,
                                vix=v0, vix_chg15=v0 - v15, vix_chg5=v0 - v5, vix_pct15=(v0 / v15 - 1) * 100 if v15 > 0 else np.nan, opt_prev15=p / cl.iloc[t - 15] - 1 if cl.iloc[t - 15] > 0 else np.nan,
                                toward_prev=tp, absmove_prev=abs((s0 / sprev - 1) * 1e4), toward_fwd=sg * (s1 / s0 - 1) * 1e4, vix_fwd=vN - v0, hh=(15 + t) // 60 + 9))
    return pd.DataFrame(out)


if __name__ == "__main__":
    sel = selections(); print("selected series:", len(sel), sel.groupby("u").size().to_dict())
    d = build(sel); d.to_pickle("results/_far_full.pkl"); print("events:", len(d), "| dte mix:", d.groupby("dte").size().to_dict())
