#!/usr/bin/env python3
"""
Bollinger-band breakout SELLING on option premium (reel: 'candle fully outside the band tends to stay outside').

Chart  : T-minute candles of the option's own premium (default 5), Bollinger(n, k) on closes, per day (each day is a different contract).
Alert  : a RED candle (close < open) whose HIGH is below the LOWER band (fully outside), at/after bar n-1 so the band exists.
         Recorded for every alert: band width % ((U-L)/mid), candle size % of price, candle size relative to the band width.
Trigger: within the next --window candles (default 1) the premium trades at/below the alert candle's LOW -> SELL there
         (or at that minute's open if it gaps below).  1-minute candles decide the exact minute.
Stops  : alert_high | rng0.5 / rng1.5 / rng2.0 (entry + k x alert range) | pct20 / pct30 (entry x 1.2 / 1.3) | mid (the middle band)
Exits  : rr1, rr2, trail (breakeven after +1R then 1R behind best low), eod (stop only), back_inside (a bar closes back above the lower band)
Costs  : 10 bps + 1 pt per round trip, +1 pt stop slippage; stop-first on ambiguous minutes; flat 15:15; max 2 trades per leg per day.
Legs   : ATM, ATM+-2 strikes, CE and PE (whatever files exist in data/opt).
"""
import glob, json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vwap_ema as ve

COST_BPS, COST_PTS, SLIP, EOD = 10.0, 1.0, 1.0, 1514   # last minute stamp hhmm
STOPS = ["alert_high", "rng0.5", "rng1.5", "rng2.0", "pct20", "pct30", "mid"]
EXITS = ["rr1", "rr2", "trail", "eod", "back_inside"]
CAND = False   # when True: only alerts with band width > 40% and candle size > 15% of price (the candidate found earlier)


def bars_and_bands(df, T, n, k):
    t0 = df.index[0].normalize() + pd.Timedelta("9h15min")
    b = df.resample(f"{T}min", origin=t0, offset=None).agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(subset=["open"])
    m = b.close.rolling(n).mean(); s = b.close.rolling(n).std(ddof=0)
    b["mid"], b["up"], b["lo"] = m, m + k * s, m - k * s
    b["bw"] = (b.up - b.lo) / b.mid * 100
    return b


def sim(bars_m, bar_close_ix, lo_band, E, S, ex, entry_j):
    O, Hh, Ll, C = bars_m
    R = S - E; stop, best = S, E; px, why, jx = None, "eod", len(C) - 1
    tgt = E - float(ex[2:]) * R if ex.startswith("rr") else None
    for j in range(entry_j, len(C)):
        if Hh[j] >= stop:
            px = (max(stop, O[j]) if j > entry_j else stop) + SLIP; why, jx = "stop", j; break
        if j > entry_j and tgt is not None and Ll[j] <= tgt: px, why, jx = tgt, "target", j; break
        best = min(best, Ll[j])
        if ex == "trail" and E - best >= R: stop = min(stop, best + R)
        if ex == "trailH" and E - best >= R: stop = min(stop, best + 0.5 * R)          # tighter: 0.5R behind after +1R
        if ex == "ladder" and E - best >= R:                                           # stepped: BE at 1R, +1R locked at 2R, +2R at 3R ...
            m = int((E - best) / R); stop = min(stop, E - (m - 1) * R)
        if ex == "back_inside" and bar_close_ix[j] >= 0 and C[j] >= lo_band[bar_close_ix[j]]: px, why, jx = C[j] + 0.0, "inside", j; break
    if px is None: px = C[-1]
    gross = E - px; cost = E * COST_BPS / 1e4 + COST_PTS
    mfe_r = max(0.0, (E - float(np.min(Ll[entry_j:jx + 1]))) / R)
    return dict(R=R, pnl=gross - cost, r=(gross - cost) / R, pct=(gross - cost) / E * 100, why=why, jx=jx, mfe_r=mfe_r, exit_px=px, exit_frac=px / E)


def day_leg(df, T, n, k, window, max_trades=2):
    b = bars_and_bands(df, T, n, k)
    t0 = df.index[0].normalize() + pd.Timedelta("9h15min")
    mins = df[(df.index >= t0) & (df.index.hour * 100 + df.index.minute <= EOD)]
    if len(mins) < 200: return [], []
    O, Hh, Ll, C = mins.open.values, mins.high.values, mins.low.values, mins.close.values
    mts = mins.index
    bar_of_min = ((mts - t0) / pd.Timedelta(minutes=T)).astype(int)
    last_of_bar = np.r_[bar_of_min[1:] != bar_of_min[:-1], True]
    bar_close_ix = np.where(last_of_bar, bar_of_min, -1)
    bpos = {ts: i for i, ts in enumerate(b.index)}
    lo_band = np.full(int(bar_of_min.max()) + 1, np.nan)
    for ts, i in bpos.items():
        ii = int((ts - t0) / pd.Timedelta(minutes=T))
        if ii < len(lo_band): lo_band[ii] = b.lo.iloc[i]
    out, alerts = [], []; trades = 0; free_from = 0
    for i in range(n - 1, len(b) - 1):
        r = b.iloc[i]
        if not (r.close < r.open and r.high < r.lo): continue
        if CAND and not (r.bw > 40 and (r.high - r.low) / r.close * 100 > 15): continue
        hh = (b.index[i].hour * 100 + b.index[i].minute)
        alerts.append(dict(ts=b.index[i], bw=r.bw, size_pct=(r.high - r.low) / r.close * 100, size_rel=(r.high - r.low) / (r.up - r.lo) if r.up > r.lo else np.nan))
        if trades >= max_trades: continue
        a_end = b.index[i] + pd.Timedelta(minutes=T)
        j0 = mts.searchsorted(a_end)
        if j0 < free_from or j0 >= len(mts): continue
        w_end = a_end + pd.Timedelta(minutes=T * window)
        j1 = mts.searchsorted(w_end)
        hit = np.where(Ll[j0:j1] <= r.low)[0]
        if not len(hit): continue
        ej = j0 + int(hit[0]); E = min(r.low, O[ej])
        base = dict(alert_ts=b.index[i], entry_ts=mts[ej], entry=E, bw=r.bw, size_pct=(r.high - r.low) / r.close * 100,
                    size_rel=(r.high - r.low) / (r.up - r.lo) if r.up > r.lo else np.nan, alert_high=r.high, alert_low=r.low, mid=r.mid, hhmm=int(mts[ej].hour * 100 + mts[ej].minute))
        rng = r.high - r.low; first_exit = ej
        for st in STOPS:
            S = {"alert_high": r.high, "rng0.5": E + 0.5 * rng, "rng1.5": E + 1.5 * rng, "rng2.0": E + 2.0 * rng, "pct20": E * 1.2, "pct30": E * 1.3, "mid": r.mid}[st]
            S = max(S, E * 1.02)
            for ex in EXITS:
                s = sim((O, Hh, Ll, C), bar_close_ix, lo_band, E, S, ex, ej)
                s["exit_ts"] = mts[s["jx"]]
                out.append(dict(stop=st, exit=ex, **base, **s))
        # free the leg after the 'alert_high/eod' style exit for sequencing
        s0 = sim((O, Hh, Ll, C), bar_close_ix, lo_band, E, max(r.high, E * 1.02), "rr2", ej); free_from = s0["jx"] + 1; trades += 1
    return out, alerts


def main(T=5, n=20, k=2.0, window=1):
    rows, alr = [], []
    for f in sorted(glob.glob("data/opt/*_1m/*.csv")):
        u = os.path.basename(os.path.dirname(f))[:-3]; day, leg = os.path.basename(f)[:-4].split("_")
        df = pd.read_csv(f)
        if len(df) < 300: continue
        df["ts"] = pd.to_datetime(df["ts"]); df = df.set_index("ts").sort_index()
        tr, al = day_leg(df, T, n, k, window)
        meta = dict(u=u, day=pd.Timestamp(day), opt=leg[:2], off=int(leg[2:]))
        rows += [dict(**meta, **x) for x in tr]; alr += [dict(**meta, **x) for x in al]
    return pd.DataFrame(rows), pd.DataFrame(alr)


if __name__ == "__main__":
    T = int(sys.argv[1]) if len(sys.argv) > 1 else 5; n = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    K = float(sys.argv[3]) if len(sys.argv) > 3 else 2.0; TAG = sys.argv[4] if len(sys.argv) > 4 else ""
    t, a = main(T, n, K)
    expd = {}
    for u in t.u.unique():
        e = pd.read_csv(f"data/opt/{u}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist()
        days = sorted({pd.Timestamp(os.path.basename(x)[:10]) for x in glob.glob(f"data/opt/{u}_1m/*.csv")})
        expd[u] = ve.dte_map(days, e)
    for df in (t, a):
        df["dte"] = [("n/a" if pd.isna(expd[u].get(d)) else ("0" if expd[u][d] == 0 else "1" if expd[u][d] == 1 else "2+")) for u, d in zip(df.u, df.day)]
        df["yr"] = df.day.dt.year
    t.to_pickle(f"results/_bb_trades{TAG}.pkl"); a.to_pickle(f"results/_bb_alerts{TAG}.pkl"); print("trades", len(t), "alerts", len(a))
