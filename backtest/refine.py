#!/usr/bin/env python3
"""
Refinement study for the option-premium VWAP+EMA SELL strategy, on every underlying that has data.

Discipline against over-fitting: the period is split into TRAIN (before --split, default 2026-07-01) and TEST (after).
A tweak only counts as an improvement if it helps on BOTH underlyings and on BOTH halves.

Reads trades produced by backtest/vwap_ema_options.py (re-run here for each stop multiple), writes
results/refine.json (for the report page) and results/refine.md.

    python3 backtest/refine.py --underlyings SENSEX NIFTY
"""
import argparse, json, os, subprocess, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import vwap_ema as ve

LOTS = {"SENSEX": 20, "NIFTY": 65}   # verify current exchange lot sizes


def run_engine(u, tf, ema, stop_mult, out, extra=()):
    cmd = [sys.executable, "-I", f"{HERE}/vwap_ema_options.py", "--underlying", u, "--tf", str(tf), "--ema", *map(str, ema),
           "--stop-mult", str(stop_mult), "--out", out, *extra]
    subprocess.run(cmd, check=True, capture_output=True)
    t = pd.read_csv(f"{out}/trades/{u}_options_vwap_ema_trades.csv.gz", parse_dates=["entry_ts", "exit_ts", "day"])
    t["u"] = u
    t["opt"] = t.leg.str[:2]
    return t


def summ(g, lot=1):
    if len(g) == 0:
        return dict(n=0, avg_r=None, tot_r=0.0, pts=0.0, pf=None, win=None, mdd_r=0.0)
    w, l = g.loc[g.r > 0, "r"].sum(), -g.loc[g.r <= 0, "r"].sum()
    eq = g.sort_values("entry_ts").r.cumsum()
    return dict(n=int(len(g)), avg_r=round(float(g.r.mean()), 3), tot_r=round(float(g.r.sum()), 1), pts=round(float(g.pnl_pts.sum()), 0),
                pf=round(float(w / l), 2) if l > 0 else None, win=round(float((g.r > 0).mean() * 100), 0),
                mdd_r=round(float((eq - eq.cummax()).min()), 1))


def halves(g, split):
    return {"all": summ(g), "train": summ(g[g.day < split]), "test": summ(g[g.day >= split])}


def daily_cap(t, cap_r):
    """After a day's running R (all legs, chronological) hits -cap_r, skip the rest of that day."""
    keep = []
    for _, g in t.sort_values("entry_ts").groupby("day"):
        run = 0.0
        for idx, r in zip(g.index, g.r):
            if run > -cap_r:
                keep.append(idx)
                run += r
    return t.loc[keep]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--underlyings", nargs="+", default=["SENSEX", "NIFTY"])
    ap.add_argument("--split", default="2026-07-01")
    ap.add_argument("--out", default="results")
    p = ap.parse_args()
    split = pd.Timestamp(p.split)
    res = {"split": p.split, "lots": LOTS, "baseline": [], "stopmult": [], "filters": [], "dte": [], "equity": {}}

    base = {}
    for u in p.underlyings:
        base[u] = {}
        for sm in (0.75, 1.0, 1.5, 2.0):
            t = run_engine(u, 15, (9, 20), sm, f"{p.out}/_tmp_{u}_{sm}")
            base[u][sm] = t[t.side == "short"]

    for u in p.underlyings:
        t1 = base[u][1.0]
        for ema in (9, 20):
            for mode in ("fixed", "trail", "signal"):
                g = t1[(t1.ema == ema) & (t1["mode"] == mode)]
                res["baseline"].append(dict(u=u, ema=ema, mode=mode, **{k: v for k, v in halves(g, split).items()}))
                for bk in ("0", "1", "2", "3+"):
                    gg = g[g.bk == bk]
                    res["dte"].append(dict(u=u, ema=ema, mode=mode, dte=bk, **summ(gg)))
                for sm, tt in base[u].items():
                    gs = tt[(tt.ema == ema) & (tt["mode"] == mode)]
                    res["stopmult"].append(dict(u=u, ema=ema, mode=mode, stop_mult=sm, **halves(gs, split)))

    # filters on the two candidate exits, EMA 9 and 20, stop 1R
    def feat_filters():
        return {
            "none": lambda g: g,
            "entry before 11:30": lambda g: g[g.hhmm < 1130],
            "entry 11:30-13:30": lambda g: g[(g.hhmm >= 1130) & (g.hhmm < 1330)],
            "entry after 13:30": lambda g: g[g.hhmm >= 1330],
            "VWAP falling (slope<0)": lambda g: g[g.vwap_slope < 0],
            "VWAP rising (slope>=0)": lambda g: g[g.vwap_slope >= 0],
            "close <0.5 ATR under VWAP": lambda g: g[g.dist_vwap < 0.5],
            "close 0.5-1.5 ATR under VWAP": lambda g: g[(g.dist_vwap >= 0.5) & (g.dist_vwap < 1.5)],
            "close >1.5 ATR under VWAP": lambda g: g[g.dist_vwap >= 1.5],
            "daily loss cap 2R": lambda g: daily_cap(g, 2.0),
            "skip DTE 1": lambda g: g[g.bk != "1"],
            "only DTE 0/2": lambda g: g[g.bk.isin(["0", "2"])],
            "CE only": lambda g: g[g.opt == "CE"],
            "PE only": lambda g: g[g.opt == "PE"],
        }
    for u in p.underlyings:
        t1 = base[u][1.0]
        for ema in (9, 20):
            for mode in ("trail", "signal"):
                g = t1[(t1.ema == ema) & (t1["mode"] == mode)]
                for name, f in feat_filters().items():
                    res["filters"].append(dict(u=u, ema=ema, mode=mode, filt=name, **halves(f(g), split)))
        for ema, mode in ((9, "signal"), (20, "signal"), (9, "trail"), (20, "trail")):
            g = t1[(t1.ema == ema) & (t1["mode"] == mode)].sort_values("entry_ts")
            d = g.groupby("day").r.sum().cumsum()
            res["equity"][f"{u} EMA{ema} {mode}"] = [[str(k.date()), round(float(v), 2)] for k, v in d.items()]

    json.dump(res, open(f"{p.out}/refine.json", "w"))
    # compact markdown
    L = ["# Refinement study (15-min, SELL option premium)", f"Train < {p.split} <= Test. avgR / n shown.", ""]
    for r in res["filters"]:
        if r["filt"] == "none" or r["mode"] != "signal" or r["ema"] != 9:
            continue
    rows = ["| u | ema | exit | filter | all n | all avgR | train avgR | test avgR | test n |", "|---|---|---|---|---|---|---|---|---|"]
    for r in res["filters"]:
        rows.append(f'| {r["u"]} | {r["ema"]} | {r["mode"]} | {r["filt"]} | {r["all"]["n"]} | {r["all"]["avg_r"]} | {r["train"]["avg_r"]} | {r["test"]["avg_r"]} | {r["test"]["n"]} |')
    open(f"{p.out}/refine.md", "w").write("\n".join(L + rows))
    for u in p.underlyings:
        for sm in (0.75, 1.0, 1.5, 2.0):
            subprocess.run(["rm", "-rf", f"{p.out}/_tmp_{u}_{sm}"])
    print("wrote refine.json / refine.md")


if __name__ == "__main__":
    main()
