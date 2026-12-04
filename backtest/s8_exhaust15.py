#!/usr/bin/env python3
"""S8: user's TradingView exhaustion setup, 15-minute candles, EMA5, session VWAP, option-selling execution.
SHORT signal: completed RED 15m candle whose LOW is >= k*ATR14 above BOTH EMA5 and VWAP, and |VWAP-EMA5| >= g*ATR14 (the VWAP-EMA gap).
  Next 15m candle trading <= that low -> entry (sell CE, ATM). Stop = candle high (spot), target = VWAP / 1R / 2R (spot), flat 15:14.
LONG = mirror (green candle, HIGH below both lines, sell PE).
Underlying: 2026 = monthly futures (true volume VWAP); 2025 = spot with EQUAL-WEIGHT typical-price VWAP (index has no volume) -> 2025 is a proxy.
EMA5 runs continuously across days (as TradingView). Entries 09:30-14:45 candle starts, max 3 per day per config. Option cost: doc model + 1pt slip/side."""
import glob, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portfolio as pf
LOT = {"NIFTY": 65, "SENSEX": 20}; STEP = {"NIFTY": 50, "SENSEX": 100}; MINP = {"NIFTY": 20, "SENSEX": 40}
KS = [0, 0.5, 1.0, 1.5]; GS = [0, 0.5, 1.0]; EXITS = ["vwap", "R1", "R2"]

def minute_data(U):
    sp = pd.read_csv(f"data/hist/{U}_1m.csv", parse_dates=["ts"]).dropna(subset=["open", "high", "low", "close"]).drop_duplicates("ts").sort_values("ts")
    sp = sp[sp.ts >= "2025-01-01"]; sp["vol"] = 0.0; sp["src"] = "spot"
    fs = []
    for f in sorted(glob.glob(f"data/hist/FUT_{U}_*_1m.csv")):
        e = pd.Timestamp(os.path.basename(f).split("_")[2]); df = pd.read_csv(f, parse_dates=["ts"]).dropna(subset=["open", "high", "low", "close"]).drop_duplicates("ts")
        df["exp"] = e; df["day"] = df.ts.dt.normalize(); fs.append(df)
    fut = pd.concat(fs) if fs else pd.DataFrame()
    rows = []
    sp["day"] = sp.ts.dt.normalize()
    fdays = set()
    if len(fut):
        for day, g in fut.groupby("day"):
            cands = sorted(g.exp.unique()); e = next((x for x in cands if (x - day).days >= 3), None)
            if e is None: continue
            gg = g[g.exp == e]
            if len(gg) < 300: continue
            gg = gg.assign(vol=gg.volume.fillna(0), src="fut"); rows.append(gg[["ts", "open", "high", "low", "close", "vol", "src", "day"]]); fdays.add(day)
    spd = sp[~sp.day.isin(fdays)][["ts", "open", "high", "low", "close", "vol", "src", "day"]]
    allm = pd.concat(rows + [spd]).sort_values("ts")
    m = allm.ts.dt.hour * 60 + allm.ts.dt.minute; allm = allm[(m >= 555) & (m <= 929)].reset_index(drop=True)
    return allm

def bars15(mn):
    mn = mn.copy(); mn["bin"] = ((mn.ts.dt.hour * 60 + mn.ts.dt.minute) - 555) // 15
    b = mn.groupby(["day", "bin"]).agg(start=("ts", "first"), open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), vol=("vol", "sum"), src=("src", "first")).reset_index()
    tp = (b.high + b.low + b.close) / 3; w = np.where(b.vol > 0, b.vol, 1.0)
    # volume weights on futures days, equal weight on spot days
    b["w"] = np.where(b.src == "fut", np.where(b.vol > 0, b.vol, 1.0), 1.0)
    b["vwap"] = (tp * b.w).groupby(b.day).cumsum() / b.w.groupby(b.day).cumsum()
    b["ema5"] = b.close.ewm(span=5, adjust=False).mean()
    tr = pd.concat([b.high - b.low, (b.high - b.close.shift()).abs(), (b.low - b.close.shift()).abs()], axis=1).max(axis=1); b["atr"] = tr.rolling(14, min_periods=8).mean()
    return b

cache = {}
def opt(u, day, side, off):
    k = (u, day, side, off)
    if k not in cache:
        tag = "0" if off == 0 else f"{off:+d}"; f = f"data/opt/{u}_1m/{day:%Y-%m-%d}_{side}{tag}.csv"
        cache[k] = pd.read_csv(f, parse_dates=["ts"]).drop_duplicates("ts", keep="last").set_index("ts").close if os.path.exists(f) else None
    return cache[k]

def run(U):
    mn = minute_data(U); b = bars15(mn)
    meta = pd.read_csv(f"data/opt/{U}_meta.csv", parse_dates=["day"]).set_index("day")
    exp = pd.read_csv(f"data/opt/{U}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist()
    days = sorted(b.day.unique()); out = []
    dset = np.array(days, dtype="datetime64[D]")
    for day in days:
        if day not in meta.index: continue
        nxt = next((e for e in exp if e >= day), None)
        dte = int(((dset > np.datetime64(day, "D")) & (dset <= np.datetime64(nxt, "D"))).sum()) if nxt is not None else -1
        bd = b[b.day == day].reset_index(drop=True); md = mn[mn.day == day].reset_index(drop=True)
        if len(bd) < 20 or len(md) < 300: continue
        T = md.ts.values; O, H, L, C = md.open.values, md.high.values, md.low.values, md.close.values
        start = np.searchsorted(T, bd.start.values); end = np.append(start[1:], len(T))
        bo, bh, bl, bc = bd.open.values, bd.high.values, bd.low.values, bd.close.values; vw = bd.vwap.values; em = bd.ema5.values; atr = bd.atr.values
        hh = (bd.start.dt.hour * 100 + bd.start.dt.minute).values; ok_time = (hh >= 915) & (hh <= 1430)  # signal candle start -> entry candle <=14:45
        last = np.searchsorted(T, np.datetime64(f"{day:%Y-%m-%d}T15:14:00"), side="right") - 1
        mt = meta.loc[day]
        for direction in ("short", "long"):
            if direction == "short": tm = bc < bo; dist = np.minimum(bl - em, bl - vw); side_ok = (bl > em) & (bl > vw)
            else: tm = bc > bo; dist = np.minimum(em - bh, vw - bh); side_ok = (bh < em) & (bh < vw)
            gap = np.abs(vw - em)
            da = dist / np.where(atr > 0, atr, np.nan); ga = gap / np.where(atr > 0, atr, np.nan)
            side = "CE" if direction == "short" else "PE"
            for k in KS:
                for g in GS:
                    cond = tm & ok_time & side_ok & (da >= k) & (ga >= g)
                    busy = {x: -1 for x in EXITS}; ntr = {x: 0 for x in EXITS}
                    for i in np.where(cond)[0]:
                        if i + 1 >= len(bd): continue
                        j0, j1 = start[i + 1], end[i + 1]
                        hit = np.where(L[j0:j1] <= bl[i])[0] if direction == "short" else np.where(H[j0:j1] >= bh[i])[0]
                        if not len(hit): continue
                        je = j0 + int(hit[0]); E = min(bl[i], O[je]) if direction == "short" else max(bh[i], O[je])
                        stop = bh[i] if direction == "short" else bl[i]; R = (stop - E) if direction == "short" else (E - stop)
                        if R <= 0 or je >= last: continue
                        sh, sl_, so, sc = H[je:last + 1], L[je:last + 1], O[je:last + 1], C[je:last + 1]
                        s_hit = np.where(sh >= stop)[0] if direction == "short" else np.where(sl_ <= stop)[0]; s_hit = int(s_hit[0]) if len(s_hit) else None
                        for ex in EXITS:
                            if je <= busy[ex] or ntr[ex] >= 3: continue
                            if ex == "vwap":
                                if (direction == "short" and vw[i] >= E) or (direction == "long" and vw[i] <= E): continue
                                tgt = vw[i]
                            else: tgt = E - (1 if ex == "R1" else 2) * R if direction == "short" else E + (1 if ex == "R1" else 2) * R
                            th = np.where(sl_[1:] <= tgt)[0] if direction == "short" else np.where(sh[1:] >= tgt)[0]; th = int(th[0]) + 1 if len(th) else None
                            if s_hit is not None and (th is None or s_hit <= th): jx, why = s_hit, "stop"
                            elif th is not None: jx, why = th, "target"
                            else: jx, why = len(sc) - 1, "time"
                            busy[ex] = je + jx; ntr[ex] += 1
                            # option leg
                            et = pd.Timestamp(T[je]).floor("min"); xt = pd.Timestamp(T[je + jx]).floor("min")
                            offs = [o for o in (-2, -1, 0, 1, 2) if opt(U, day, side, o) is not None]
                            if not offs: continue
                            o = min(offs, key=lambda q: abs(mt.atm + q * STEP[U] - E)); s = opt(U, day, side, o)
                            if et not in s.index or xt not in s.index or xt <= et: continue
                            sp_, bp_ = s[et], s[xt]
                            if sp_ < MINP[U]: continue
                            pnl = pf.short_pnl(sp_, bp_, LOT[U], day, 1.0)
                            out.append((U, day, day.year, dte, direction, k, g, ex, why, bd.src[i], E, R, sp_, bp_, pnl))
    return pd.DataFrame(out, columns=["u", "day", "yr", "dte", "dir", "k", "g", "exit", "why", "src", "E", "R", "sell", "buy", "pnl"])

if __name__ == "__main__":
    d = pd.concat([run("NIFTY"), run("SENSEX")], ignore_index=True); d.to_pickle("results/_s8.pkl"); print(len(d), d.groupby(["u", "yr"]).size().to_dict())
