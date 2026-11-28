#!/usr/bin/env python3
"""Expiry-day-only results for the 15-min alert, close-confirmed trigger-candle-high stop, in rupees on Rs10 lakh.
Needs results/_stops.pkl from backtest/opening_stops.py.  ASSUMPTIONS: lots Nifty 65 / Sensex 20; ~Rs2 lakh margin per lot -> 5 lots on Rs10L;
no compounding; costs 10 bps + 1 pt per round trip (+1 pt stop slippage) already inside the P&L."""
import pandas as pd
LOT = {"NIFTY": 65, "SENSEX": 20}; LOTS = 5; CAP = 1_000_000
t = pd.read_pickle("results/_stops.pkl")
g = t[(t.dte == "0") & (t["T"] == 15) & (t.stop == "tc_close") & (t.exit.isin(["rr2", "eod"]))].copy(); g["rs_lot"] = g.pnl * g.u.map(LOT)
rows = []
for ex in ("rr2", "eod"):
    for u in LOT:
        for yr in (2025, 2026):
            for leg in ("CE", "PE", "CE+PE"):
                x = g[(g.exit == ex) & (g.u == u) & (g.yr == yr)]; x = x if leg == "CE+PE" else x[x.opt == leg]; x = x.sort_values("entry_ts")
                pl = x.rs_lot * LOTS; eq = pl.cumsum()
                rows.append(dict(exit=ex, index=u, year=yr, leg=leg, trades=len(x), wins=int((x.pnl > 0).sum()), rs_per_lot=round(x.rs_lot.sum()),
                                 rs_5_lots=round(pl.sum()), return_pct_on_10L=round(pl.sum() / CAP * 100, 2), worst_trade_rs=round(pl.min()) if len(x) else 0,
                                 max_drawdown_rs=round((eq - eq.cummax().clip(lower=0)).min()) if len(x) else 0))
pd.DataFrame(rows).to_csv("results/expiry_day_final.csv", index=False); print("wrote results/expiry_day_final.csv")
