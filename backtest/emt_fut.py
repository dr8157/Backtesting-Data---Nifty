#!/usr/bin/env python3
"""
EMT (exhaustion mean theory) on the UNDERLYING: Nifty and Sensex monthly FUTURES, 5-minute candles, VWAP (daily, from futures volume) and EMA 5 / 9.  2026-01..2026-10.
SHORT setup: the exhaustion candle's LOW is stretched above BOTH the EMA and VWAP; candle must be complete and is red ('red') or an inverted hammer ('hammer':
  upper wick >= 60% of range, body <= 30%).  The NEXT candle breaks its low -> short there.  Stop just above the exhaustion candle's high.  Target back at VWAP.
LONG  setup = the mirror image: HIGH stretched below both lines, green candle or hammer (lower wick >= 60%), next candle breaks its high -> long, stop below its low.
Stretch spec: ATR multiples (0..5, ATR = 14 five-minute bars) or percent of price (0.1 / 0.2 / 0.3%).  Entries 10:00-14:55, flat 15:15.  Front contract until 3 calendar days before expiry.
Futures cost 0.027% of price per round trip.  Results in R and points; rr = (distance to VWAP) / (stop distance).
Output: results/_emtfut.pkl   (the option execution overlay is in emt_fut_options.py)
"""
import csv, glob, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vwap_ema as ve
COST = 0.00027; EXITS = ["vwap", "R1", "R2"]; TYPES = ["red", "hammer"]; REFS = [5, 9]
SPECS = [("atr", 0.0), ("atr", 1.0), ("atr", 2.0), ("atr", 3.0), ("atr", 4.0), ("atr", 5.0), ("pct", 0.001), ("pct", 0.002), ("pct", 0.003)]
D0, D1 = pd.Timestamp("2026-01-02"), pd.Timestamp("2026-10-30")


def load_contract(path):
    df = pd.read_csv(path, parse_dates=["ts"]).dropna(subset=["open", "high", "low", "close"]).drop_duplicates("ts").sort_values("ts")
    m = df.ts.dt.hour * 60 + df.ts.dt.minute; df = df[(m >= 555) & (m <= 929)].reset_index(drop=True)
    df["day"] = df.ts.dt.normalize(); df["m"] = (df.ts.dt.hour * 60 + df.ts.dt.minute) - 555; df["bin"] = df.m // 5
    b = df.groupby(["day", "bin"]).agg(start=("ts", "first"), open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), volume=("volume", "sum")).reset_index()
    tp = (b.high + b.low + b.close) / 3; pv = tp * b.volume; g = b.groupby("day")
    b["vwap"] = (pv.groupby(b.day).cumsum() / b.volume.groupby(b.day).cumsum().replace(0, np.nan)); b["vwap"] = b.vwap.fillna(tp)
    b["ema5"] = b.close.ewm(span=5, adjust=False).mean(); b["ema9"] = b.close.ewm(span=9, adjust=False).mean()
    tr = pd.concat([b.high - b.low, (b.high - b.close.shift()).abs(), (b.low - b.close.shift()).abs()], axis=1).max(axis=1); b["atr"] = tr.rolling(14, min_periods=8).mean()
    return df, b


def run(U):
    contracts = {}
    for f in sorted(glob.glob(f"data/hist/FUT_{U}_*_1m.csv")):
        e = pd.Timestamp(os.path.basename(f).split("_")[2]); contracts[e] = load_contract(f)
    exps = sorted(contracts)
    days = sorted({d for e in exps for d in contracts[e][1].day.unique() if D0 <= d <= D1})
    wk = pd.read_csv(f"data/opt/{U}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist(); dte = ve.dte_map(days, wk); out = []
    for day in days:
        e = next((x for x in exps if (x - day).days >= 3), None)
        if e is None: continue
        mdf, b = contracts[e]; bd = b[b.day == day].reset_index(drop=True); md = mdf[mdf.day == day].reset_index(drop=True)
        if len(bd) < 40 or len(md) < 300: continue
        T = md.ts.values; O, H, L, C = md.open.values, md.high.values, md.low.values, md.close.values
        start = np.searchsorted(T, bd.start.values); end = np.append(start[1:], len(T))
        bo, bh, bl, bc = bd.open.values, bd.high.values, bd.low.values, bd.close.values; vw = bd.vwap.values; atr = bd.atr.values
        rng = bh - bl; body = np.abs(bc - bo); upper = bh - np.maximum(bo, bc); lower = np.minimum(bo, bc) - bl
        hh = (bd.start.dt.hour * 100 + bd.start.dt.minute).values; ok_time = (hh >= 1000) & (hh <= 1455)
        last = np.searchsorted(T, np.datetime64(f"{day:%Y-%m-%d}T15:14:00"), side="right") - 1
        for direction in ("short", "long"):
            for typ in TYPES:
                if direction == "short": tm = (bc < bo) if typ == "red" else ((rng > 0) & (upper >= 0.6 * rng) & (body <= 0.3 * rng))
                else: tm = (bc > bo) if typ == "red" else ((rng > 0) & (lower >= 0.6 * rng) & (body <= 0.3 * rng))
                for ref in REFS:
                    ema = bd[f"ema{ref}"].values
                    if direction == "short": dist = np.minimum(bl - ema, bl - vw); side_ok = (bl > ema) & (bl > vw)
                    else: dist = np.minimum(ema - bh, vw - bh); side_ok = (bh < ema) & (bh < vw)
                    d_atr = dist / np.where(atr > 0, atr, np.nan); d_pct = dist / np.where(bc > 0, bc, np.nan)
                    for kind, k in SPECS:
                        lab = f"atr{k:g}" if kind == "atr" else f"pct{k * 100:g}"
                        cond = tm & ok_time & side_ok & ((d_atr >= k) if kind == "atr" else (d_pct >= k))
                        busy = {x: -1 for x in EXITS}; ntr = {x: 0 for x in EXITS}
                        for i in np.where(cond)[0]:
                            if i + 1 >= len(bd): continue
                            j0, j1 = start[i + 1], end[i + 1]
                            if direction == "short": hit = np.where(L[j0:j1] <= bl[i])[0]
                            else: hit = np.where(H[j0:j1] >= bh[i])[0]
                            if not len(hit): continue
                            je = j0 + int(hit[0]); E = min(bl[i], O[je]) if direction == "short" else max(bh[i], O[je])
                            stop = bh[i] if direction == "short" else bl[i]; R = (stop - E) if direction == "short" else (E - stop)
                            if R <= 0 or je >= last: continue
                            rr = ((E - vw[i]) / R) if direction == "short" else ((vw[i] - E) / R)
                            sl = slice(je, last + 1); sh, sl_, so, sc = H[sl], L[sl], O[sl], C[sl]
                            s_hit = np.where(sh >= stop)[0] if direction == "short" else np.where(sl_ <= stop)[0]; s_hit = int(s_hit[0]) if len(s_hit) else None
                            for ex in EXITS:
                                if je <= busy[ex] or ntr[ex] >= 3: continue
                                if ex == "vwap":
                                    if (direction == "short" and vw[i] >= E) or (direction == "long" and vw[i] <= E): continue
                                    tgt = vw[i]
                                else: tgt = E - (1 if ex == "R1" else 2) * R if direction == "short" else E + (1 if ex == "R1" else 2) * R
                                th = np.where(sl_[1:] <= tgt)[0] if direction == "short" else np.where(sh[1:] >= tgt)[0]; th = int(th[0]) + 1 if len(th) else None
                                if s_hit is not None and (th is None or s_hit <= th):
                                    gap = (max(stop, so[s_hit]) if direction == "short" else min(stop, so[s_hit])) if s_hit > 0 else stop; px, why, jx = gap, "stop", s_hit
                                elif th is not None: px, why, jx = tgt, "target", th
                                else: px, why, jx = sc[-1], "time", len(sc) - 1
                                gross = (E - px) if direction == "short" else (px - E)
                                busy[ex] = je + jx; ntr[ex] += 1
                                out.append((U, day, int(dte.get(day, -1)), direction, typ, ref, lab, ex, pd.Timestamp(T[je]), pd.Timestamp(T[je + jx]), E, stop, R, rr, px, why, gross, (gross - COST * E) / R, d_atr[i], d_pct[i]))
    cols = ["u", "day", "dte", "dir", "typ", "ref", "k", "exit", "entry_ts", "exit_ts", "entry", "stop", "R", "rr", "exit_px", "why", "gross_pts", "net_r", "stretch_atr", "stretch_pct"]
    return pd.DataFrame(out, columns=cols)


if __name__ == "__main__":
    d = pd.concat([run("NIFTY"), run("SENSEX")], ignore_index=True); d.to_pickle("results/_emtfut.pkl"); print("trades:", len(d), d.groupby(["u", "dir"]).size().to_dict())
