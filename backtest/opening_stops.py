#!/usr/bin/env python3
"""
Where should the stop go?  Opening-candle SELL strategy (alert = first T-min candle open==high & red; trigger = next T-min candle
trades at/below the alert low), ATM option premium, Nifty & Sensex, CE & PE, 2025-01..2026-10.

Stop families (all measured against the SAME entries so they are comparable):
  tc_sofar   : high of the trigger candle up to and including the entry minute (known at entry; no look-ahead)
  tc_close   : wait for the trigger candle to CLOSE below the alert low, sell at that close, stop = trigger candle's full high
  pctNN      : entry x (1 + NN/100), NN = 10..60
  rngK       : entry + K x (alert high - alert low), K = 0.25 .. 1.0
  alert_high : alert candle high (the earlier choice, for reference)
Risk (R) = stop - entry, floored at 2% of entry. Exits: rr1, rr1.5, rr2, rr3, trail (BE after +1R, then 1R behind best low), eod.
1-minute fills, stop-first on ambiguous minutes, 1-pt stop slippage, 10 bps + 1 pt costs.  Flat at 15:15.
Also records MAE/MFE per trade for the 'where does the stop need to be' maths.
"""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import opening_study as os_
from opening_rr import COST_BPS, COST_PTS, SLIP_PTS, EOD, S_

PCTS = list(range(10, 65, 5)); RNGS = [0.25, 0.5, 0.75, 1.0]
EXITS = ["rr1", "rr1.5", "rr2", "rr3", "trail", "eod"]


def run_exit(bars, E, S, ex):
    O, Hh, Ll, C = bars.open.values, bars.high.values, bars.low.values, bars.close.values
    R = S - E; stop, best = S, E; px, why, jx = None, "eod", len(C) - 1
    tgt = E - float(ex[2:]) * R if ex.startswith("rr") else None
    for j in range(len(bars)):
        if Hh[j] >= stop:
            px = (max(stop, O[j]) if j > 0 else stop) + SLIP_PTS; why = "stop"; jx = j; break
        if j > 0 and tgt is not None and Ll[j] <= tgt: px, why, jx = tgt, "target", j; break
        best = min(best, Ll[j])
        if ex == "trail" and E - best >= R: stop = min(stop, best + R)
    if px is None: px = C[-1]
    gross = E - px; cost = E * COST_BPS / 1e4 + COST_PTS
    return dict(R=R, pnl=gross - cost, r=(gross - cost) / R, pct=(gross - cost) / E * 100, why=why, exit_px=px, exit_ts=bars.index[jx])


def day_trades(df, T):
    t0 = df.index[0].normalize() + pd.Timedelta("9h15min")
    a = df[(df.index >= t0) & (df.index < t0 + pd.Timedelta(minutes=T))]
    if len(a) < T: return []
    o, H, L, c = a.open.iloc[0], a.high.max(), a.low.min(), a.close.iloc[-1]
    if not (abs(o - H) < 1e-6 and c < o): return []
    win = df[(df.index >= t0 + pd.Timedelta(minutes=T)) & (df.index < t0 + pd.Timedelta(minutes=2 * T))]
    brk = win[win.low <= L]
    if not len(brk): return []
    day_end = t0.normalize() + pd.Timedelta(EOD); out = []
    # --- intrabar entry at the alert low
    ts = brk.index[0]; E = min(L, brk.open.iloc[0]); bars = df[(df.index >= ts) & (df.index <= day_end)]
    after = bars.iloc[1:]
    mae = (after.high.max() - E) if len(after) else 0.0; mfe = (E - after.low.min()) if len(after) else 0.0
    base = dict(entry_ts=ts, entry=E, alert_range=H - L, mae=mae, mfe=mfe, close_below=bool(df.close.iloc[-1] < E))
    stops = {"alert_high": H, "tc_sofar": win[win.index <= ts].high.max()}
    for p in PCTS: stops[f"pct{p}"] = E * (1 + p / 100)
    for k in RNGS: stops[f"rng{k}"] = E + k * (H - L)
    for name, S in stops.items():
        S = max(S, E * 1.02)
        for ex in EXITS: out.append(dict(stop=name, exit=ex, **base, **run_exit(bars, E, S, ex)))
    # --- wait for the trigger candle to close below the alert low
    lastm = win.index[-1]; Ec = win.close.iloc[-1]
    if Ec < L:
        bars2 = df[(df.index > lastm) & (df.index <= day_end)]
        S = max(win.high.max(), Ec * 1.02)
        if len(bars2):
            for ex in EXITS:
                out.append(dict(stop="tc_close", exit=ex, entry_ts=lastm, entry=Ec, alert_range=H - L, mae=bars2.high.max() - Ec, mfe=Ec - bars2.low.min(),
                                close_below=bool(df.close.iloc[-1] < Ec), **run_exit(bars2.iloc[:], Ec, S, ex)))
    return out


def main():
    LOT = {"SENSEX": 20, "NIFTY": 65}; rows = []
    for u in os_.UN:
        days, dtes = os_.load_days(u)
        for d, opt, df in days:
            bk = dtes.get(d); bk = "n/a" if pd.isna(bk) else ("0" if bk == 0 else "1" if bk == 1 else "2+")
            for T in (5, 15):
                for tr in day_trades(df, T): rows.append(dict(u=u, day=d, yr=d.year, opt=opt, T=T, dte=bk, **tr))
    t = pd.DataFrame(rows); t.to_pickle("results/_stops.pkl"); print("rows", len(t))
    os.makedirs("results", exist_ok=True)


if __name__ == "__main__":
    main()
