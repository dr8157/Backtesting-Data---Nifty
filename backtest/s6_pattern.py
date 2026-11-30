#!/usr/bin/env python3
"""
S6: 3-candle base + 4th-candle expansion, on 1H / 2H / 4H candles (anchored at the 09:15 open, like a chart), Nifty and Sensex (spot index as the
stand-in for futures; same price path).  Long and short.

Bullish (long) pattern on completed candles C1, C2, C3 (C4 is the trigger candle):
  strict (image + Strat 3-1-2): C1 bullish; C2 bearish, closes below C1's open, and is an outside bar (high >= C1 high and low <= C1 low);
                                C3 bullish and an inside bar (high <= C2 high, low >= C2 low).
  loose                       : C1 bullish; C2 bearish and closes below C1's open; C3 bullish (no inside/outside requirement).
  control (no pattern)        : any three candles - just 'break of the last candle's high' with the stop under the last 3 candles' lows.
Entry : during C4 the price trades above C3's high -> buy there (or at the open if C4 gaps above).  If C4 never breaks it, no trade.
Stop  : base low = lowest low of C1..C3 (alt: C3 low).   Short = exact mirror (C1, C3 bearish; C2 bullish; break below C3's low; stop above the base high).
Exit  : fixed target 1R / 2R / 3R, or 'trail' (after C4 completes the stop follows the previous completed candle's low/high); max holding 24 candles.
Fills : 1-minute path; stop checked before target; gap through the stop fills at the open; entry minute checks the stop only.
Costs : 0.015% of price round trip.  One open trade per series at a time.
"""
import os, sys
import numpy as np, pandas as pd

COST = 0.00015
EXITS = ["R1", "R2", "R3", "trail"]


def bars_from_minutes(df, tf):
    df = df.copy(); df["day"] = df.ts.dt.normalize(); df["m"] = (df.ts.dt.hour * 60 + df.ts.dt.minute) - 555
    df = df[df.m >= 0]; df["bin"] = df.m // tf
    g = df.groupby(["day", "bin"])
    b = g.agg(start=("ts", "first"), end=("ts", "last"), open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), n=("open", "size")).reset_index()
    b = b[b.n >= 0.5 * tf].reset_index(drop=True)        # drop partial bars (e.g. the 15-minute stub after 15:15)
    return b


def patterns(b, kind, side):
    o, h, l, c = b.open.values, b.high.values, b.low.values, b.close.values; n = len(b); out = []
    for i in range(2, n - 1):
        a, m, t = i - 2, i - 1, i
        if kind == "control":
            ok = True
        elif side == "long":
            ok = c[a] > o[a] and c[m] < o[m] and c[m] < o[a] and c[t] > o[t]
            if ok and kind == "strict": ok = h[m] >= h[a] and l[m] <= l[a] and h[t] <= h[m] and l[t] >= l[m]
        else:
            ok = c[a] < o[a] and c[m] > o[m] and c[m] > o[a] and c[t] < o[t]
            if ok and kind == "strict": ok = h[m] >= h[a] and l[m] <= l[a] and h[t] <= h[m] and l[t] >= l[m]
        if ok: out.append(i)
    return out


def run(df, b, tf, kind, side, stop_kind="base", max_bars=24):
    mins = df.reset_index(drop=True); T = mins.ts.values; O, H, L, C = mins.open.values, mins.high.values, mins.low.values, mins.close.values
    idx_of = pd.Series(np.arange(len(mins)), index=mins.ts)
    sg = 1 if side == "long" else -1; trades = []; busy = {ex: -1 for ex in EXITS}
    for i in patterns(b, kind, side):
        t3 = b.iloc[i]; c4 = b.iloc[i + 1]
        lvl = t3.high if side == "long" else t3.low
        j_start, j_end = idx_of.get(c4.start), idx_of.get(c4.end)
        if j_start is None or j_end is None: continue
        seg_h, seg_l, seg_o = H[j_start:j_end + 1], L[j_start:j_end + 1], O[j_start:j_end + 1]
        hit = np.where((seg_h >= lvl) if side == "long" else (seg_l <= lvl))[0]
        if not len(hit): continue
        j0 = j_start + int(hit[0]); op = O[j0]
        entry = max(lvl, op) if side == "long" else min(lvl, op)
        lows3 = b.low.iloc[i - 2:i + 1].values if side == "long" else None; highs3 = b.high.iloc[i - 2:i + 1].values if side == "short" else None
        if side == "long": stop = lows3.min() if stop_kind == "base" else t3.low
        else: stop = highs3.max() if stop_kind == "base" else t3.high
        R = (entry - stop) * sg
        if R <= 0 or R < 0.001 * entry: continue
        res = {}
        # end of the holding window: max_bars candles after C4 (bar index i+1+max_bars)
        last_bar = min(i + 1 + max_bars, len(b) - 1); j_last = idx_of.get(b.iloc[last_bar].end)
        if j_last is None: continue
        seg = slice(j0, j_last + 1)
        sh, sl, so, sc = H[seg], L[seg], O[seg], C[seg]
        # stop path (static for R exits)
        def first_hit(mask):
            w = np.where(mask)[0]; return int(w[0]) if len(w) else None
        for ex in EXITS:
            if ex.startswith("R"):
                k = int(ex[1:]); tgt = entry + sg * k * R
                s_hit = first_hit((sl <= stop) if side == "long" else (sh >= stop))
                t_hit = first_hit((sh[1:] >= tgt) if side == "long" else (sl[1:] <= tgt)); t_hit = None if t_hit is None else t_hit + 1
                if s_hit is not None and (t_hit is None or s_hit <= t_hit):
                    px = min(stop, so[s_hit]) if (side == "long" and s_hit > 0) else (max(stop, so[s_hit]) if (side == "short" and s_hit > 0) else stop); jx = s_hit
                elif t_hit is not None: px, jx = tgt, t_hit
                else: px, jx = sc[-1], len(sc) - 1
            else:   # trail: after each completed candle (from C4 on) the stop follows that candle's low/high
                stp = stop; px, jx = None, None
                comp = b.iloc[i + 1:last_bar + 1]
                ends = {idx_of.get(e): (lo, hi) for e, lo, hi in zip(comp.end, comp.low, comp.high)}
                for q in range(len(sc)):
                    if (side == "long" and sl[q] <= stp) or (side == "short" and sh[q] >= stp):
                        px = min(stp, so[q]) if (side == "long" and q > 0) else (max(stp, so[q]) if (side == "short" and q > 0) else stp); jx = q; break
                    e = ends.get(j0 + q)
                    if e is not None and q > 0: stp = max(stp, e[0]) if side == "long" else min(stp, e[1])
                if px is None: px, jx = sc[-1], len(sc) - 1
            gross = (px - entry) * sg; cost = COST * entry
            res[ex] = dict(r=(gross - cost) / R, pts=gross - cost, jx=j0 + jx, exit_ts=pd.Timestamp(T[j0 + jx]), exit_px=px)
        base = dict(entry_ts=pd.Timestamp(T[j0]), year=pd.Timestamp(T[j0]).year, entry=entry, R=R, R_pct=R / entry * 100, c4_range_x=((c4.high - c4.low) / max(1e-9, np.mean(b.high.iloc[i - 2:i + 1].values - b.low.iloc[i - 2:i + 1].values))))
        for ex, v in res.items():
            if j0 <= busy[ex]: continue                      # one open trade per series (per exit style) at a time
            busy[ex] = v["jx"]; trades.append(dict(exit=ex, **base, **v))
    return pd.DataFrame(trades)


def main():
    out = []
    for U, f in (("NIFTY", "data/hist/NIFTY_1m.csv"), ("SENSEX", "data/hist/SENSEX_1m.csv")):
        if not os.path.exists(f): continue
        df = pd.read_csv(f, parse_dates=["ts"]).sort_values("ts"); df = df[(df.ts.dt.hour * 60 + df.ts.dt.minute >= 555) & (df.ts.dt.hour * 60 + df.ts.dt.minute <= 929)]
        for tf in (60, 120, 240):
            b = bars_from_minutes(df, tf)
            for kind in ("strict", "loose", "control"):
                for side in ("long", "short"):
                    for sk in ("base", "c3"):
                        t = run(df, b, tf, kind, side, sk)
                        if len(t): t["u"], t["tf"], t["kind"], t["side"], t["stop"] = U, tf, kind, side, sk; out.append(t)
            print(U, tf, "done", flush=True)
    r = pd.concat(out); r.to_pickle("results/_s6_trades.pkl"); print("trades", len(r))


if __name__ == "__main__":
    main()
