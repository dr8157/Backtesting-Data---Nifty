#!/usr/bin/env python3
"""
Opening-candle option SELLING strategy with risk/reward, on ATM option premium (Nifty, Sensex; CE and PE legs; 2025-01..2026-10).

Alert  = first T-minute candle (T=5 or 15): open == high AND close < open.
Trigger= the NEXT T-minute candle trades at/below the alert low. SELL at the alert low (or at that minute's open if it gaps below).
Stop   : 'alert_high' (top of the alert candle = its open) | 'half' (midway between alert low and alert high) | 'pct30' (entry x 1.30)
Exit   : 'rr1','rr1.5','rr2','rr3' (fixed target = k x risk) | 'trail' (stop->breakeven after +1R, then trails 1R behind the best low)
         | 'eod' (no target, stop only). All flat at 15:15. One trade per leg per day.
Fills  : evaluated on 1-minute candles; if stop and target are in the same minute the STOP is assumed first; the entry minute
         is checked for the stop but not the target (conservative). Stop exits get gap/slippage (--stop-slip-pts).
Costs  : cost_bps of entry premium + cost_pts per round trip (defaults 10 bps + 1 pt) -- ASSUMPTIONS, see report.
Output : results/opening_rr.json, results/trades/opening_rr_trades.csv.gz
"""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import opening_study as os_

COST_BPS, COST_PTS, SLIP_PTS, EOD = 10.0, 1.0, 1.0, "15h14min"
STOPS = ["alert_high", "half", "pct30"]
EXITS = ["rr1", "rr1.5", "rr2", "rr3", "trail", "eod"]


def simulate(df, T):
    """yield (stop_type, exit_type, trade dict) for the day's alert, or nothing."""
    t0 = df.index[0].normalize() + pd.Timedelta("9h15min")
    a = df[(df.index >= t0) & (df.index < t0 + pd.Timedelta(minutes=T))]
    if len(a) < T: return []
    o, H, L, c = a.open.iloc[0], a.high.max(), a.low.min(), a.close.iloc[-1]
    if not (abs(o - H) < 1e-6 and c < o): return []
    nxt = df[(df.index >= t0 + pd.Timedelta(minutes=T)) & (df.index < t0 + pd.Timedelta(minutes=2 * T))]
    brk = nxt[nxt.low <= L]
    if not len(brk): return []
    ts = brk.index[0]; E = min(L, brk.open.iloc[0])
    day_end = t0.normalize() + pd.Timedelta(EOD)
    bars = df[(df.index >= ts) & (df.index <= day_end)]
    O, Hh, Ll, C = bars.open.values, bars.high.values, bars.low.values, bars.close.values
    out = []
    for st in STOPS:
        S = {"alert_high": H, "half": L + 0.5 * (H - L), "pct30": E * 1.30}[st]
        R = S - E
        if R <= 0: continue
        for ex in EXITS:
            stop, best = S, E; px = None; why = "eod"
            tgt = E - float(ex[2:]) * R if ex.startswith("rr") else None
            for j in range(len(bars)):
                if Hh[j] >= stop:
                    px = max(stop, O[j]) if j > 0 else stop; px += SLIP_PTS; why = "stop"; break
                if j > 0 and tgt is not None and Ll[j] <= tgt:
                    px = tgt; why = "target"; break
                best = min(best, Ll[j])
                if ex == "trail" and E - best >= R: stop = min(stop, best + R)
            if px is None: px = C[-1]
            gross = E - px; cost = E * COST_BPS / 1e4 + COST_PTS
            out.append((st, ex, dict(entry=E, stop_px=S, R=R, gross=gross, pnl=gross - cost, r=(gross - cost) / R, why=why, entry_ts=ts)))
    return out


def S_(g, lot=1):
    if len(g) == 0: return dict(n=0)
    w, l = g.loc[g.pnl > 0, "pnl"].sum(), -g.loc[g.pnl <= 0, "pnl"].sum(); eq = g.sort_values("entry_ts").r.cumsum()
    return dict(n=int(len(g)), win=round(float((g.pnl > 0).mean() * 100), 1), avg_r=round(float(g.r.mean()), 3), tot_r=round(float(g.r.sum()), 1),
                pf=round(float(w / l), 2) if l else None, mdd_r=round(float((eq - eq.cummax()).min()), 1),
                pts=round(float(g.pnl.sum())), rs=round(float(g.pnl.sum() * lot)))


def main():
    LOT = {"SENSEX": 20, "NIFTY": 65}; rows = []
    for u in os_.UN:
        days, dtes = os_.load_days(u)
        for d, opt, df in days:
            bk = dtes.get(d); bk = "n/a" if pd.isna(bk) else ("0" if bk == 0 else "1" if bk == 1 else "2+")
            for T in (5, 15):
                for st, ex, tr in simulate(df, T):
                    rows.append(dict(u=u, day=d, yr=d.year, opt=opt, T=T, dte=bk, stop=st, exit=ex, **tr))
    t = pd.DataFrame(rows); os.makedirs("results/trades", exist_ok=True); t.to_csv("results/trades/opening_rr_trades.csv.gz", index=False)
    res = []
    for (u, T, st, ex), g in t.groupby(["u", "T", "stop", "exit"]):
        base = dict(u=u, T=T, stop=st, exit=ex)
        res.append(dict(**base, cut="all", **S_(g, LOT[u])))
        for k in ("CE", "PE"): res.append(dict(**base, cut=k, **S_(g[g.opt == k], LOT[u])))
        for k in ("0", "1", "2+"): res.append(dict(**base, cut="DTE " + k, **S_(g[g.dte == k], LOT[u])))
        for k in (2025, 2026): res.append(dict(**base, cut=str(k), **S_(g[g.yr == k], LOT[u])))
    json.dump(res, open("results/opening_rr.json", "w")); print("trades", len(t), "rows", len(res))


if __name__ == "__main__":
    main()
