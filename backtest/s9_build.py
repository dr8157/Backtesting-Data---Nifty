#!/usr/bin/env python3
"""S9 step 1: build the signal dataset for the 15m VWAP/EMA5 exhaustion setup, 2026 only, FUTURES candles of the front contract
(VWAP / EMA / MACD / RSI computed on that month's contract, so each day uses its own month's futures volume).
Signal = completed red (short) / green (long) 15m candle whose low (high) is beyond BOTH EMA5 and VWAP (loosest filter); entry = next candle breaks the signal candle's low (high).
Features are all known at the signal candle's close and are direction-normalised (positive = more exhausted in the trade direction).
Outcomes (futures, R units after 0.027% cost): R1, R2, VWAP exits; option leg: ATM option sold at entry minute, bought back at the R1 exit (doc cost model + 1pt slip/side).
Output results/s9_signals_2026.csv"""
import glob, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portfolio as pf
LOT = {"NIFTY": 65, "SENSEX": 20}; STEP = {"NIFTY": 50, "SENSEX": 100}; MINP = {"NIFTY": 20, "SENSEX": 40}; COST = 0.00027
D0, D1 = pd.Timestamp("2026-01-02"), pd.Timestamp("2026-10-30")
vix = pd.read_csv("data/hist/VIX_1m.csv", parse_dates=["ts"]).dropna(subset=["close"]).drop_duplicates("ts").set_index("ts").close
vix_day_last = vix.groupby(vix.index.normalize()).last()

def contract_bars(path):
    df = pd.read_csv(path, parse_dates=["ts"]).dropna(subset=["open", "high", "low", "close"]).drop_duplicates("ts").sort_values("ts")
    m = df.ts.dt.hour * 60 + df.ts.dt.minute; df = df[(m >= 555) & (m <= 929)].reset_index(drop=True)
    df["day"] = df.ts.dt.normalize(); df["bin"] = ((df.ts.dt.hour * 60 + df.ts.dt.minute) - 555) // 15
    b = df.groupby(["day", "bin"]).agg(start=("ts", "first"), open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), vol=("volume", "sum")).reset_index()
    tp = (b.high + b.low + b.close) / 3; w = b.vol.where(b.vol > 0, 1.0); g = b.day
    cw = w.groupby(g).cumsum(); b["vwap"] = (tp * w).groupby(g).cumsum() / cw
    b["vsd"] = np.sqrt(((tp ** 2 * w).groupby(g).cumsum() / cw - b.vwap ** 2).clip(lower=0))   # TradingView-style vol-weighted st.dev around VWAP
    c = b.close; b["ema5"] = c.ewm(span=5, adjust=False).mean(); b["ema9"] = c.ewm(span=9, adjust=False).mean(); b["ema21"] = c.ewm(span=21, adjust=False).mean()
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean(); sig = macd.ewm(span=9, adjust=False).mean(); b["macd"] = macd; b["macdh"] = macd - sig
    d = c.diff(); up = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean(); b["rsi"] = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    tr = pd.concat([b.high - b.low, (b.high - b.close.shift()).abs(), (b.low - b.close.shift()).abs()], axis=1).max(axis=1); b["atr"] = tr.rolling(14, min_periods=8).mean()
    b["vr20"] = b.vol / b.vol.shift(1).rolling(20, min_periods=10).mean()
    b["vr_tod"] = b.vol / b.groupby("bin").vol.transform(lambda s: s.shift(1).rolling(10, min_periods=5).mean())
    b["ema5_slope"] = (b.ema5 - b.ema5.shift(3)) / b.atr; b["ema21_slope"] = (b.ema21 - b.ema21.shift(3)) / b.atr
    b["ema5_21"] = (b.ema5 - b.ema21) / b.atr
    b["rsi_prev"] = b.rsi.shift(1); b["macdh_prev"] = b.macdh.shift(1)
    b["dayhi"] = b.groupby("day").high.cummax(); b["daylo"] = b.groupby("day").low.cummin(); b["dayopen"] = b.groupby("day").open.transform("first")
    daily = b.groupby("day").agg(H=("high", "max"), L=("low", "min"), C=("close", "last")).shift(1)   # previous trading day of this contract
    b = b.join(daily, on="day"); b["idx"] = np.arange(len(b))
    return df, b

def sim_out(direction, E, stop, vw, H, L, O, C, je, last):
    R = (stop - E) if direction == "short" else (E - stop)
    sh, sl_, so, sc = H[je:last + 1], L[je:last + 1], O[je:last + 1], C[je:last + 1]
    s_hit = np.where(sh >= stop)[0] if direction == "short" else np.where(sl_ <= stop)[0]; s_hit = int(s_hit[0]) if len(s_hit) else None
    res = {}
    for ex in ("vwap", "R1", "R2"):
        if ex == "vwap":
            if (direction == "short" and vw >= E) or (direction == "long" and vw <= E): res[ex] = None; continue
            tgt = vw
        else: tgt = E - (1 if ex == "R1" else 2) * R if direction == "short" else E + (1 if ex == "R1" else 2) * R
        th = np.where(sl_[1:] <= tgt)[0] if direction == "short" else np.where(sh[1:] >= tgt)[0]; th = int(th[0]) + 1 if len(th) else None
        if s_hit is not None and (th is None or s_hit <= th):
            px = (max(stop, so[s_hit]) if direction == "short" else min(stop, so[s_hit])) if s_hit > 0 else stop; why, jx = "stop", s_hit
        elif th is not None: px, why, jx = tgt, "target", th
        else: px, why, jx = sc[-1], "time", len(sc) - 1
        gross = (E - px) if direction == "short" else (px - E)
        res[ex] = (why, jx, (gross - COST * E) / R)
    return R, res

cache = {}
def opt(u, day, side, off):
    k = (u, day, side, off)
    if k not in cache:
        tag = "0" if off == 0 else f"{off:+d}"; f = f"data/opt/{u}_1m/{day:%Y-%m-%d}_{side}{tag}.csv"
        cache[k] = pd.read_csv(f, parse_dates=["ts"]).drop_duplicates("ts", keep="last").set_index("ts").close if os.path.exists(f) else None
    return cache[k]

def run(U):
    contracts = {}
    for f in sorted(glob.glob(f"data/hist/FUT_{U}_*_1m.csv")):
        e = pd.Timestamp(os.path.basename(f).split("_")[2]); contracts[e] = contract_bars(f)
    exps = sorted(contracts)
    meta = pd.read_csv(f"data/opt/{U}_meta.csv", parse_dates=["day"]).set_index("day")
    wk = pd.read_csv(f"data/opt/{U}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist()
    days = sorted({d for e in exps for d in contracts[e][1].day.unique() if D0 <= d <= D1}); dset = np.array(days, dtype="datetime64[D]"); out = []
    for day in days:
        e = next((x for x in exps if (x - day).days >= 3), None)
        if e is None or day not in meta.index: continue
        mdf, b = contracts[e]; bd = b[b.day == day].reset_index(drop=True); md = mdf[mdf.day == day].reset_index(drop=True)
        if len(bd) < 20 or len(md) < 300: continue
        nx = next((x for x in wk if x >= day), None); dte = int(((dset > np.datetime64(day, "D")) & (dset <= np.datetime64(nx, "D"))).sum()) if nx is not None else -1
        T = md.ts.values; O, H, L, C = md.open.values, md.high.values, md.low.values, md.close.values
        start = np.searchsorted(T, bd.start.values); end = np.append(start[1:], len(T))
        last = np.searchsorted(T, np.datetime64(f"{day:%Y-%m-%d}T15:14:00"), side="right") - 1
        mt = meta.loc[day]; pc = bd.C.iloc[0]; prevH, prevL = bd.H.iloc[0], bd.L.iloc[0]
        P = (prevH + prevL + pc) / 3; piv = np.array([2 * P - prevH, P, 2 * P - prevL, P + (prevH - prevL), P - (prevH - prevL)])  # S1-ish ordering irrelevant: R1,P,S1,R2,S2
        pivots = dict(R1=2 * P - prevL, P=P, S1=2 * P - prevH, R2=P + (prevH - prevL), S2=P - (prevH - prevL))
        for i in range(len(bd) - 1):
            r = bd.iloc[i]
            if not (r.idx >= 30 and r.atr > 0 and np.isfinite(r.rsi) and np.isfinite(r.vr20)): continue
            hm = r.start.hour * 100 + r.start.minute
            if hm > 1430: continue
            for direction in ("short", "long"):
                s = 1 if direction == "short" else -1
                if direction == "short":
                    if not (r.close < r.open and r.low > r.ema5 and r.low > r.vwap): continue
                    ref = r.low
                else:
                    if not (r.close > r.open and r.high < r.ema5 and r.high < r.vwap): continue
                    ref = r.high
                j0, j1 = start[i + 1], end[i + 1]
                hit = np.where(L[j0:j1] <= r.low)[0] if direction == "short" else np.where(H[j0:j1] >= r.high)[0]
                if not len(hit): continue
                je = j0 + int(hit[0]); E = min(r.low, O[je]) if direction == "short" else max(r.high, O[je])
                stop = r.high if direction == "short" else r.low
                R = (stop - E) if direction == "short" else (E - stop)
                if R <= 0 or je >= last: continue
                R, res = sim_out(direction, E, stop, r.vwap, H, L, O, C, je, last)
                a = r.atr; rng = r.high - r.low
                f = dict(u=U, day=day, dir=direction, sig_time=r.start, hm=hm, dte=dte, E=E, R=R, R_atr=R / a,
                    d_ema=s * (ref - r.ema5) / a if direction == "short" else (r.ema5 - ref) / a,
                    d_vwap=(ref - r.vwap) / a if direction == "short" else (r.vwap - ref) / a,
                    gap=s * (r.ema5 - r.vwap) / a, close_vwap=s * (r.close - r.vwap) / a,
                    z_vwap=((ref - r.vwap) / r.vsd if direction == "short" else (r.vwap - ref) / r.vsd) if r.vsd > 0 else np.nan,
                    rsi=r.rsi if direction == "short" else 100 - r.rsi, rsi_prev=r.rsi_prev if direction == "short" else 100 - r.rsi_prev,
                    rsi_chg=s * (r.rsi - r.rsi_prev),
                    ema5_21=s * r.ema5_21, ema5_slope=s * r.ema5_slope, ema21_slope=s * r.ema21_slope,
                    macd=s * r.macd / a, macdh=s * r.macdh / a, macdh_chg=s * (r.macdh - r.macdh_prev) / a,
                    vr20=r.vr20, vr_tod=r.vr_tod,
                    body=abs(r.close - r.open) / rng if rng > 0 else np.nan, range_atr=rng / a,
                    wick_against=((r.high - max(r.open, r.close)) if direction == "short" else (min(r.open, r.close) - r.low)) / rng if rng > 0 else np.nan,
                    wick_with=((min(r.open, r.close) - r.low) if direction == "short" else (r.high - max(r.open, r.close))) / rng if rng > 0 else np.nan,
                    day_move=s * (r.close - r.dayopen) / a, from_dayext=s * ((r.dayhi - r.high) if direction == "short" else (r.low - r.daylo)) / a * -1 if False else (((r.dayhi - r.high) if direction == "short" else (r.low - r.daylo)) / a),
                    gap_open=s * (r.dayopen - pc) / a, from_prevclose=s * (r.close - pc) / a,
                    vix=vix.asof(r.start + pd.Timedelta(minutes=14)), vix_chg=vix.asof(r.start + pd.Timedelta(minutes=14)) - vix_day_last.get(day - pd.Timedelta(days=1), np.nan) if False else np.nan)
                pv_prev = vix_day_last[vix_day_last.index < day]
                f["vix_chg"] = f["vix"] - (pv_prev.iloc[-1] if len(pv_prev) else np.nan)
                lv = {k: v for k, v in pivots.items()}
                if direction == "short":
                    f["above_R1"] = int(ref > lv["R1"]); f["above_P"] = int(ref > lv["P"]); f["near_piv_atr"] = min(abs(ref - v) for v in lv.values()) / a
                else:
                    f["above_R1"] = int(ref < lv["S1"]); f["above_P"] = int(ref < lv["P"]); f["near_piv_atr"] = min(abs(ref - v) for v in lv.values()) / a
                f["piv_up_atr"] = min([(v - ref) for v in lv.values() if v >= ref] or [np.nan]) / a if direction == "short" else min([(ref - v) for v in lv.values() if v <= ref] or [np.nan]) / a
                for ex in ("vwap", "R1", "R2"):
                    q = res[ex]
                    f[f"r_{ex}"] = np.nan if q is None else q[2]; f[f"why_{ex}"] = None if q is None else q[0]
                # option leg (R1 exit)
                f["opt_pnl"] = np.nan
                q = res["R1"]
                if q is not None:
                    side = "CE" if direction == "short" else "PE"; offs = [o for o in (-2, -1, 0, 1, 2) if opt(U, day, side, o) is not None]
                    if offs:
                        o = min(offs, key=lambda z: abs(mt.atm + z * STEP[U] - E)); sr = opt(U, day, side, o)
                        et = pd.Timestamp(T[je]).floor("min"); xt = pd.Timestamp(T[je + q[1]]).floor("min")
                        if et in sr.index and xt in sr.index and xt > et and sr[et] >= MINP[U]: f["opt_pnl"] = pf.short_pnl(sr[et], sr[xt], LOT[U], day, 1.0)
                out.append(f)
    return pd.DataFrame(out)

if __name__ == "__main__":
    d = pd.concat([run("NIFTY"), run("SENSEX")], ignore_index=True)
    d.to_csv("results/s9_signals_2026.csv", index=False)
    print(len(d), d.groupby(["u", "dir"]).size().to_dict(), d.day.nunique(), "days"); print(d.isna().sum()[lambda s: s > 0])
