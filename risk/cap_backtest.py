#!/usr/bin/env python3
"""What would the daily / monthly loss caps have done to the strategy history? Trade-level replay (intra-trade path unknown, so a trade that would breach the cap is clipped to the cap).
Books: A = S1-S5 single-slot portfolio (results/portfolio_trades.csv), B = S6 Sensex strangle (results/s6_trades_SENSEX.csv, naked 3 lots, incl. its own 0.4% move filter), A+B added.
Rule = the risk guard: effective day limit = min(daily cap, monthly cap - month loss so far); trip at 100% (clipped there); no more trades that day; month used up -> no more trades that month."""
import numpy as np, pandas as pd
t = pd.read_csv("results/portfolio_trades.csv", parse_dates=["entry_ts", "exit_ts", "day"])[["day", "entry_ts", "exit_ts", "pnl"]].assign(book="A")
s6 = pd.read_csv("results/s6_trades_SENSEX.csv", parse_dates=["day"]); s6 = s6[(s6.cfg == "naked 3 lots") & (s6.move30 <= 0.4)]
b = pd.DataFrame(dict(day=s6.day, entry_ts=s6.day + pd.Timedelta(hours=10), exit_ts=s6.day + pd.Timedelta(hours=15), pnl=s6.pnl, book="B"))
ALL = pd.concat([t, b], ignore_index=True).sort_values(["day", "entry_ts"])


def replay(tr, dcap, mcap):
    out, mloss = [], {}
    for day, g in tr.groupby("day"):
        ym = day.strftime("%Y-%m"); lim = min(dcap, mcap - max(0.0, -mloss.get(ym, 0.0))) if dcap else 1e12
        run, capped, skipped = 0.0, False, 0
        for p in g.pnl:
            if lim <= 0 or run <= -lim: skipped += 1; continue
            if run + p <= -lim: p, capped = -lim - run, True
            run += p
        mloss[ym] = mloss.get(ym, 0.0) + run; out.append((day, run, capped, skipped))
    return pd.DataFrame(out, columns=["day", "pnl", "capped", "skipped"]).set_index("day")


def stats(d):
    eq = d.pnl.cumsum(); dd = (eq - eq.cummax().clip(lower=0)).min() if len(d) else 0
    m = d.pnl.groupby(d.index.strftime("%Y-%m")).sum()
    return dict(days=len(d), net=d.pnl.sum(), worst_day=d.pnl.min(), max_dd=dd, worst_month=m.min(), capped_days=int(d.capped.sum()), trades_blocked=int(d.skipped.sum()))


rows = []
for book, tr in (("A: S1-S5 portfolio", ALL[ALL.book == "A"]), ("B: S6 Sensex strangle", ALL[ALL.book == "B"]), ("A+B together", ALL)):
    for dcap, mcap in ((None, None), (10000, 30000), (7500, 30000), (5000, 30000), (5000, 20000), (3000, 30000)):
        d = replay(tr, dcap, mcap if mcap else 1e12)
        for yr in (2025, 2026):
            x = d[d.index.year == yr]; r = stats(x); rows.append(dict(book=book, daily=dcap or "none", monthly=mcap or "none", year=yr, **{k: round(v) for k, v in r.items()}))
r = pd.DataFrame(rows); pd.set_option("display.width", 220); pd.set_option("display.max_rows", 200); print(r.to_string(index=False)); r.to_csv("results/risk_cap_backtest.csv", index=False)
