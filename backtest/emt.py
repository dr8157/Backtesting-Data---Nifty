#!/usr/bin/env python3
"""
EMT - exhaustion mean theory (reel), SELL side on the option's own 5-minute premium chart.  Nifty + Sensex, CE and PE, 2026-01..2026-10.
Chart  : 5-minute candles of the option premium; VWAP (cumulative from 09:15) and EMA (5 or 9, reset each day), ATR(14).
Stretch: the exhaustion candle's LOW is at least k x ATR above BOTH the EMA and VWAP  (k = 0 means just above both).
Exhaustion candle (must be COMPLETE): 'red'    = any red candle (close < open);
                                      'hammer' = inverted hammer / shooting star: upper wick >= 60% of the range and body <= 30% of the range (any colour).
Trigger: the NEXT candle trades at/below the exhaustion candle's low -> SELL there (or at the open if it gaps below).
Stop   : just above the exhaustion candle's high (the wick).   Targets: back to VWAP (value at the exhaustion candle), or 1R / 2R.   Flat 15:15.
Entries from 10:00.  Strikes: ATM, OTM1, OTM2 (CE: strike above ATM; PE: strike below ATM).  Premium floor Nifty 20 / Sensex 40.
Costs: doc cost model + 1 point slippage per side.  One trade at a time per series, max 2 per series per exit style.  Rupees per 1 lot (Nifty 65, Sensex 20).
"""
import csv, glob, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portfolio as pf, vwap_ema as ve
LOT = {"NIFTY": 65, "SENSEX": 20}; FLOOR = {"NIFTY": 20.0, "SENSEX": 40.0}
D0, D1 = pd.Timestamp("2026-01-01"), pd.Timestamp("2026-10-30")
TYPES = ["red", "hammer"]; REFS = [5, 9]; SPECS = [("atr", 0.0), ("atr", 1.0), ("atr", 2.0), ("pct", 0.03), ("pct", 0.06), ("pct", 0.10), ("pct", 0.15), ("pct", 0.25)]; EXITS = ["vwap", "R1", "R2"]


def prep(df):
    t0 = df.index[0].normalize() + pd.Timedelta("9h15min")
    b = df.resample("5min", origin=t0).agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(subset=["open"])
    tp = (b.high + b.low + b.close) / 3; v = b.volume.where(b.volume > 0, 0)
    cv = v.cumsum(); b["vwap"] = ((tp * v).cumsum() / cv.replace(0, np.nan)).fillna(tp.expanding().mean())
    b["ema5"] = b.close.ewm(span=5, adjust=False).mean(); b["ema9"] = b.close.ewm(span=9, adjust=False).mean()
    tr = pd.concat([b.high - b.low, (b.high - b.close.shift()).abs(), (b.low - b.close.shift()).abs()], axis=1).max(axis=1); b["atr"] = tr.rolling(14, min_periods=5).mean()
    return b


def series_job(args):
    f, u, side, off, dte = args
    df = pd.read_csv(f, parse_dates=["ts"]).drop_duplicates("ts", keep="last")
    if len(df) < 300: return []
    df = df.set_index("ts").sort_index(); day = pd.Timestamp(os.path.basename(f)[:10]); b = prep(df)
    o, h, l, c = df.open.values, df.high.values, df.low.values, df.close.values; ts = df.index; out = []
    bs = b.index; start_ix = np.searchsorted(ts.values, bs.values); end_ix = np.append(start_ix[1:], len(ts))
    rng = (b.high - b.low).values; body = (b.close - b.open).abs().values; upper = (b.high - np.maximum(b.open, b.close)).values
    red = (b.close < b.open).values; hammer = (rng > 0) & (upper >= 0.6 * rng) & (body <= 0.3 * rng)
    hh = (bs.hour * 100 + bs.minute).values; ok_time = (hh >= 1000) & (hh <= 1455)
    for typ in TYPES:
        tm = red if typ == "red" else hammer
        for ref in REFS:
            ema = b[f"ema{ref}"].values
            d_atr = np.minimum(b.low.values - ema, b.low.values - b.vwap.values) / np.where(b.atr.values > 0, b.atr.values, np.nan)
            d_pct = np.minimum(b.low.values / np.where(ema > 0, ema, np.nan) - 1, b.low.values / np.where(b.vwap.values > 0, b.vwap.values, np.nan) - 1)
            for spec in SPECS:
                kind, k = spec; lab = f"{kind}{k:g}" if kind == "atr" else f"pct{int(round(k * 100))}"
                above = (b.low.values > ema) & (b.low.values > b.vwap.values)
                cond = tm & ok_time & above & ((d_atr >= k) if kind == "atr" else (d_pct >= k))
                busy = {e: -1 for e in EXITS}; ntr = {e: 0 for e in EXITS}
                for i in np.where(cond)[0]:
                    if i + 1 >= len(b): continue
                    j0, j1 = start_ix[i + 1], end_ix[i + 1]
                    hit = np.where(l[j0:j1] <= b.low.values[i])[0]
                    if not len(hit): continue
                    je = j0 + int(hit[0]); E = min(b.low.values[i], o[je])
                    stop = b.high.values[i]; R = stop - E
                    if E < FLOOR[u] or R <= 0: continue
                    vw = b.vwap.values[i]; rr = (E - vw) / R
                    last = np.searchsorted(ts.values, np.datetime64(f"{day:%Y-%m-%d}T15:14:00"), side="right") - 1
                    if je >= last: continue
                    sl = slice(je, last + 1); sh, sl_, so, sc = h[sl], l[sl], o[sl], c[sl]
                    s_hit = np.where(sh >= stop)[0]; s_hit = int(s_hit[0]) if len(s_hit) else None
                    for ex in EXITS:
                        if je <= busy[ex] or ntr[ex] >= 2: continue
                        if ex == "vwap":
                            if vw >= E: continue
                            tgt = vw
                        else: tgt = E - (1 if ex == "R1" else 2) * R
                        t_hit = np.where(sl_[1:] <= tgt)[0]; t_hit = int(t_hit[0]) + 1 if len(t_hit) else None
                        if s_hit is not None and (t_hit is None or s_hit <= t_hit): px, why, jx = (max(stop, so[s_hit]) if s_hit > 0 else stop), "stop", s_hit
                        elif t_hit is not None: px, why, jx = tgt, "target", t_hit
                        else: px, why, jx = sc[-1], "time", len(sc) - 1
                        q = LOT[u]; pnl = pf.short_pnl(E, px, q, day, 1.0)
                        busy[ex] = je + jx; ntr[ex] += 1
                        out.append((u, side, abs(off), dte, typ, ref, lab, ex, day, ts[je], pnl, pnl / (R * q), E, R, rr, why, d_pct[i], d_atr[i]))
    return out


def jobs():
    legs = [("CE", 0), ("CE", 1), ("CE", 2), ("PE", 0), ("PE", -1), ("PE", -2)]; J = []
    for u in ("NIFTY", "SENSEX"):
        days = sorted({os.path.basename(f)[:10] for f in glob.glob(f"data/opt/{u}_1m/*_CE0.csv")})
        ex = pd.read_csv(f"data/opt/{u}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist()
        dm = ve.dte_map([pd.Timestamp(d) for d in days], ex)
        for ds in days:
            d = pd.Timestamp(ds)
            if not (D0 <= d <= D1) or pd.isna(dm.get(d)): continue
            for side, off in legs:
                f = f"data/opt/{u}_1m/{ds}_{side}{off:+d}.csv" if off else f"data/opt/{u}_1m/{ds}_{side}0.csv"
                if os.path.exists(f): J.append((f, u, side, off, int(dm[d])))
    return J


if __name__ == "__main__":
    J = jobs(); print("series:", len(J), pd.Series([j[3] for j in J]).abs().value_counts().to_dict())
    with ProcessPoolExecutor(max_workers=4) as ex: rows = [r for ch in ex.map(series_job, J, chunksize=20) for r in ch]
    cols = ["u", "side", "off", "dte", "typ", "ref", "k", "exit", "day", "entry_ts", "pnl", "r", "entry", "R", "rr", "why", "stretch_pct", "stretch_atr"]
    d = pd.DataFrame(rows, columns=cols); d.to_pickle("results/_emt.pkl"); print("trades:", len(d))
