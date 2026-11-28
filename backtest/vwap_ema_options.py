#!/usr/bin/env python3
"""
VWAP + EMA strategy applied directly to the ATM OPTION premium (CE and PE charts), bucketed by DTE.

Same rules/exit modes as backtest/vwap_ema.py, but the chart is the option's own premium:
  side "short" = SELL the option when a premium bar closes below both its VWAP and EMA (premium falling)
  side "long"  = BUY  the option when a premium bar closes above both            (shown for contrast)
VWAP is cumulative from 09:15 on that option; EMA is per-day (each day trades a different contract, so
there is no prior-day history to carry) - hence entries start at --first-entry (default 09:45).
Costs: --cost-bps (of premium, covers STT on the sell side etc.) + --cost-pts (spread/brokerage per round trip),
       --stop-slip-pts extra adverse slippage on stop exits. P&L is in premium points per 1 lot.

Input : data/opt/<U>_1m/<day>_<leg>.csv, data/opt/<U>_meta.csv, data/opt/<U>_expiries.csv  (fetch/fetch_options.py)
Output: results/<U>_options_vwap_ema.md (+ gz trades)

    python3 backtest/vwap_ema_options.py --underlying SENSEX --lot 20
"""
import argparse, glob, itertools, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vwap_ema as ve


def load(U, root, d0, d1):
    frames = []
    for f in sorted(glob.glob(f"{root}/{U}_1m/*.csv")):
        day, leg = os.path.basename(f)[:-4].split("_")
        if not (d0 <= day <= d1):
            continue
        df = pd.read_csv(f)
        if len(df):
            df["ts"] = pd.to_datetime(df["ts"])
            frames.append((day, leg, df.sort_values("ts").set_index("ts")))
    if not frames:
        sys.exit(f"no option data in {root}/{U}_1m for {d0}..{d1}")
    exp = pd.read_csv(f"{root}/{U}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist()
    return frames, exp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--underlying", default="SENSEX")
    ap.add_argument("--root", default="data/opt")
    ap.add_argument("--from-date", default="2026-01-01")
    ap.add_argument("--to-date", default="2026-10-31")
    ap.add_argument("--tf", type=int, nargs="+", default=[5, 15])
    ap.add_argument("--ema", type=int, nargs="+", default=[9, 20])
    ap.add_argument("--rr", type=float, default=1.0)
    ap.add_argument("--cost-bps", type=float, default=10.0)
    ap.add_argument("--cost-pts", type=float, default=1.0)
    ap.add_argument("--stop-slip-bps", type=float, default=0.0)
    ap.add_argument("--stop-slip-pts", type=float, default=1.0)
    ap.add_argument("--stop-mult", type=float, default=1.0)
    ap.add_argument("--entry-rule", default="both", choices=["both", "vwap_cross", "vwap_cross_ema"])
    ap.add_argument("--exit-rule", default="both", choices=["both", "ema"])
    ap.add_argument("--lot", type=int, default=20, help="lot size for Rs P&L (CHECK current)")
    ap.add_argument("--first-entry", type=int, default=945)
    ap.add_argument("--last-entry", type=int, default=1445)
    ap.add_argument("--eod", type=int, default=1515)
    ap.add_argument("--max-trades", type=int, default=2, help="per leg per day")
    ap.add_argument("--out", default="results")
    p = ap.parse_args()

    frames, exp = load(p.underlying, p.root, p.from_date, p.to_date)
    days = sorted({pd.Timestamp(d) for d, _, _ in frames})
    dtes = ve.dte_map(days, exp)
    print(f"{len(days)} trading days, {len(frames)} option series")

    all_tr = []
    for tf, en in itertools.product(p.tf, p.ema):
        parts = []
        for day, leg, df in frames:
            b = ve.make_bars(df, tf, en, "day")
            b["leg"] = leg
            parts.append(b)
        bars = pd.concat(parts)
        for side in ("short", "long"):
            for mode in ("fixed", "trail", "signal"):
                for t in ve.run(bars, side, mode, p.rr, p):
                    t.update(tf=tf, ema=en)
                    all_tr.append(t)
    t = ve.bucket(pd.DataFrame(all_tr), dtes)
    os.makedirs(f"{p.out}/trades", exist_ok=True)
    t.to_csv(f"{p.out}/trades/{p.underlying}_options_vwap_ema_trades.csv.gz", index=False)
    t["opt"] = t["leg"].str[:2]            # CE / PE (strike offset dropped)
    both = t.assign(opt="CE+PE")
    tt = pd.concat([t, both])

    sec = [f"# {p.underlying} ATM options - VWAP & EMA on the option premium, {days[0].date()} to {days[-1].date()}",
           f"{len(days)} trading days. P&L in premium points per lot after costs ({p.cost_bps} bps + {p.cost_pts} pt per "
           f"round trip, +{p.stop_slip_pts} pt on stops); Rs uses lot={p.lot} (verify). 'short' = sell the option. "
           f"Stop-first on ambiguous bars. Max {p.max_trades} trades per leg per day.", ""]
    head = ["opt", "side", "exit", "DTE", "trades", "win", "avg R", "pts", "Rs", "PF", "MDD"]
    for tf in p.tf:
        for en in p.ema:
            sub = tt[(tt.tf == tf) & (tt.ema == en)]
            sec += [f"## {tf}-min, EMA {en}", ve.md(ve.table(sub, p.lot, ["opt", "side", "mode"]), head), ""]
    mid = days[len(days) // 2]
    cols = ["tf", "ema", "opt", "side", "mode"]
    sec += [f"## Stability (all days): first half (< {mid.date()}) vs second half"]
    rows = []
    for key, g in tt.groupby(cols):
        a, b = ve.stats(g[g.day < mid]), ve.stats(g[g.day >= mid])
        rows.append(list(key) + [a["n"], f'{a["avg_r"]:+.2f}', f'{a["pts"]:+,.0f}', b["n"], f'{b["avg_r"]:+.2f}', f'{b["pts"]:+,.0f}'])
    sec += [ve.md(rows, cols + ["n1", "avgR1", "pts1", "n2", "avgR2", "pts2"]), ""]
    open(f"{p.out}/{p.underlying}_options_vwap_ema.md", "w").write("\n".join(sec))
    print(f"wrote {p.out}/{p.underlying}_options_vwap_ema.md ({len(t)} trades)")


if __name__ == "__main__":
    main()
