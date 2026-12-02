#!/usr/bin/env python3
"""
Delta-neutral expiry-day SELL strangle on Sensex (and Nifty later).  At 10:00 sell the CE and the PE whose premium is nearest 45-50, cut everything at 15:00.
Adjustment trigger: a leg's high reaches 1.5x its own sell price (initial legs: 67.5).  Variants of the adjustment (see VARIANTS).
Fills: entries at the minute close + 1pt slippage; trigger buy-backs at the trigger price (or the bar open if it gaps through) + 1pt; final buy-back at the 15:00 close.
Costs: portfolio.charges. Lot Sensex 20.   0DTE and 1DTE reported separately (1DTE = the session before expiry day, still closed at 15:00).
"""
import glob, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portfolio as pf
HS = float(os.environ.get("DN_HEDGE_SLIP", 0.25))  # slippage per side on the cheap far-OTM hedge legs (points)
U = os.environ.get("DN_U") or (sys.argv[1] if len(sys.argv) > 1 else "SENSEX"); LOT = pf.LOT[U]; LO, HI = 45.0, 50.0; T0, T1 = "10:00", "15:00"
IDX = pd.date_range("2000-01-01 09:15", "2000-01-01 15:29", freq="min").time


def load_day(day):
    ch = {"CE": {}, "PE": {}}
    for f in glob.glob(f"data/chain/{U}/{day:%Y-%m-%d}_*_*.csv"):
        k, s = os.path.basename(f)[11:-4].split("_"); df = pd.read_csv(f)
        if len(df) < 30 or df.close.isna().all(): continue
        df["ts"] = pd.to_datetime(df.ts); df = df.drop_duplicates("ts").set_index("ts"); df.index = df.index.time
        ch[s][int(k)] = df.reindex(IDX)
    return ch


def pick(ch, side, t, target):
    """strike whose close at time t is nearest target (needs a real price within the last 3 bars)."""
    best = None
    for k, df in ch[side].items():
        w = df.close.loc[:t].tail(3).dropna()
        if not len(w): continue
        p = w.iloc[-1]; d = abs(p - target)
        if best is None or d < best[0]: best = (d, k, p)
    return None if best is None else (best[1], best[2])


def pick_band(ch, side, t, target=47.5):
    c = []
    for k, df in ch[side].items():
        w = df.close.loc[:t].tail(3).dropna()
        if len(w): c.append((abs(w.iloc[-1] - target), k, w.iloc[-1]))
    c = [x for x in c if 0.74 * target <= x[2] <= 1.26 * target]
    return None if not c else min(c)[1:]


class Leg:
    def __init__(s, side, k, px, t, ref=None): s.side, s.k, s.sell, s.t0, s.ref = side, k, px, t, (px if ref is None else ref)


def sim(day, ch, var, t_start=T0, cap_rs=None, lots=None, target=47.5, adj_until=None, hedge=None):
    lots = (lots or 1) * LOT
    kind, trig, cap = var["kind"], var["trig"], var.get("cap", 99)
    times = [t for t in IDX if t_start <= t.strftime("%H:%M") <= T1]
    if len(times) < 5: return None
    t0 = times[0]; capped = None; legs = {}
    for side in ("CE", "PE"):
        p = pick_band(ch, side, t0, target)
        if p is None: return None
        legs[side] = Leg(side, p[0], p[1], t0, ref=target * 45.0 / 47.5)
    closed = []; nadj = 0; pnl_extra = 0.0   # closed: (sell, buy)
    hedges = []                                # long far-OTM protection: (side, strike, buy_px)
    if hedge:
        for side in ("CE", "PE"):
            ks = legs[side].k; best = None
            for k, df in ch[side].items():
                if (k <= ks) if side == "CE" else (k >= ks): continue
                w = df.close.loc[:t0].tail(3).dropna()
                if len(w) and (best is None or abs(w.iloc[-1] - hedge) < best[0]): best = (abs(w.iloc[-1] - hedge), k, w.iloc[-1])
            if best is None: return None
            hedges.append((side, best[1], best[2]))
    def hval(t):
        m = 0.0
        for sd, k, b in hedges:
            px = ch[sd][k].close.loc[:t].dropna(); m += ((px.iloc[-1] if len(px) else b) - b - 2 * HS) * lots
        return m
    hexit = IDX[0].__class__(15, 0)
    for t in times[1:]:
        tt = t.strftime("%H:%M")
        if tt == T1: break
        if kind == "static": continue
        for side in ("CE", "PE"):
            lg = legs.get(side)
            if lg is None: continue
            row = ch[side][lg.k].loc[t]
            if np.isnan(row.high): continue
            lim = trig * lg.ref
            if row.high < lim: continue
            if adj_until and tt >= adj_until and kind in ("match", "fresh", "pull", "recenter"): continue
            buy = max(lim, row.open) if not np.isnan(row.open) else lim
            if nadj >= cap and kind != "stop": continue
            closed.append((lg.sell, buy)); other = "PE" if side == "CE" else "CE"; nadj += 1
            if kind == "stop": legs[side] = None; continue
            if kind == "exitall":
                ol = legs[other]; ob = ch[other][ol.k].close.loc[:t].dropna().iloc[-1]; closed.append((ol.sell, ob)); legs[side] = legs[other] = None; break
            if kind == "match":                      # tested leg -> strike priced like the other (decayed) leg
                tgt = ch[other][legs[other].k].close.loc[:t].dropna().iloc[-1]; p = pick(ch, side, t, tgt)
            elif kind == "fresh": p = pick_band(ch, side, t, target)
            elif kind == "pull":                     # keep tested leg; roll the cheap leg up to the tested leg's price
                tgt = ch[side][lg.k].close.loc[:t].dropna().iloc[-1]; po = pick(ch, other, t, tgt)
                if po is None: continue
                ol = legs[other]; ob = ch[other][ol.k].close.loc[:t].dropna().iloc[-1]; closed.append((ol.sell, ob))
                legs[other] = Leg(other, po[0], po[1], t); lg.ref = max(lg.ref, tgt); continue
            elif kind == "recenter":                 # close both, sell fresh 45-50 both
                ob = ch[other][legs[other].k].close.loc[:t].dropna().iloc[-1]; closed.append((legs[other].sell, ob))
                pc, pp = pick_band(ch, side, t, target), pick_band(ch, other, t, target)
                if pc is None or pp is None: legs[side] = None; legs[other] = None; break
                legs[side] = Leg(side, pc[0], pc[1], t); legs[other] = Leg(other, pp[0], pp[1], t); continue
            if p is None: legs[side] = None; continue
            legs[side] = Leg(side, p[0], p[1], t)
        if cap_rs is not None:
            m = sum((a - b - 2.0) * lots for a, b in closed) + hval(t)
            for sd, lg in legs.items():
                if lg is not None:
                    px = ch[sd][lg.k].close.loc[:t].dropna()
                    if len(px): m += (lg.sell - px.iloc[-1] - 2.0) * lots
            if m <= -cap_rs:
                for sd, lg in list(legs.items()):
                    if lg is not None:
                        px = ch[sd][lg.k].close.loc[:t].dropna(); closed.append((lg.sell, px.iloc[-1])); legs[sd] = None
                capped = t.strftime("%H:%M"); hexit = t; break
    for side, lg in legs.items():
        if lg is None: continue
        w = ch[side][lg.k].close.loc[:IDX[0].__class__(15, 0)].dropna(); closed.append((lg.sell, w.iloc[-1]))
    pnl = sum(pf.short_pnl(s, b, lots, day, 1.0) for s, b in closed); gross = sum((s - b) * lots for s, b in closed)
    for sd, k, b in hedges:
        px = ch[sd][k].close.loc[:hexit].dropna(); xp = px.iloc[-1] if len(px) else b
        pnl += (xp - HS - (b + HS)) * lots - pf.charges(max(xp - HS, 0.0), b + HS, lots, day); gross += (xp - b) * lots
    return pnl, nadj, len(closed), gross, capped


VARIANTS = {
    "static hold (no adjust)":            dict(kind="static", trig=1.5),
    "exit tested leg at 1.5x, no re-entry": dict(kind="stop", trig=1.5),
    "match: shift tested leg to price of other leg": dict(kind="match", trig=1.5),
    "match, max 3 adjustments":           dict(kind="match", trig=1.5, cap=3),
    "fresh: shift tested leg to a new 45-50": dict(kind="fresh", trig=1.5),
    "pull: roll cheap leg up to tested leg's price": dict(kind="pull", trig=1.5),
    "re-centre both legs to 45-50":       dict(kind="recenter", trig=1.5),
    "exit BOTH legs when one hits 1.5x":  dict(kind="exitall", trig=1.5),
    "exit BOTH legs when one hits 2x":    dict(kind="exitall", trig=2.0),
    "match once only (cap 1)":            dict(kind="match", trig=1.5, cap=1),
    "match, trigger 2x":                  dict(kind="match", trig=2.0),
    "match, trigger 1.3x":                dict(kind="match", trig=1.3),
}

if __name__ == "__main__":
    meta = pd.read_csv(f"data/opt/{U}_meta.csv", parse_dates=["day", "expiry"]); meta["dte"] = (meta.expiry - meta.day).dt.days
    meta = meta[meta.dte.isin([0, 1])]; rows = []
    for r in meta.itertuples():
        if not glob.glob(f"data/chain/{U}/{r.day:%Y-%m-%d}_*"): continue
        ch = load_day(r.day)
        if not ch["CE"] or not ch["PE"]: continue
        for name, v in VARIANTS.items():
            o = sim(r.day, ch, v)
            if o: rows.append((U, r.day, r.dte, name, *o))
    d = pd.DataFrame(rows, columns=["u", "day", "dte", "var", "pnl", "nadj", "nlegs", "gross", "capped"]); d.to_pickle(f"results/_dn_{U}.pkl"); print(len(d))
