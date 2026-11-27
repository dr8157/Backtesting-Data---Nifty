#!/usr/bin/env python3
"""Out-of-sample check: run the engine on an unseen period and evaluate the FROZEN rule found on 2026 data
(15m, EMA9, SELL option premium, reel exit, stop 1R, entries 11:30-13:30). No parameters are tuned here."""
import subprocess, sys, os, json
import pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
LOT = {"SENSEX": 20, "NIFTY": 65}
a, b, tag = sys.argv[1], sys.argv[2], sys.argv[3]
out = {}
for u in LOT:
    d = f"results/_oos_{tag}_{u}"
    subprocess.run([sys.executable, "-I", f"{HERE}/vwap_ema_options.py", "--underlying", u, "--tf", "15", "--ema", "9", "20",
                    "--from-date", a, "--to-date", b, "--out", d], check=True, capture_output=True)
    t = pd.read_csv(f"{d}/trades/{u}_options_vwap_ema_trades.csv.gz", parse_dates=["day", "entry_ts"])
    t["opt"] = t.leg.str[:2]
    t = t[(t.side == "short")]
    def S(g):
        if len(g) == 0: return dict(n=0)
        w, l = g.loc[g.r > 0, "r"].sum(), -g.loc[g.r <= 0, "r"].sum(); eq = g.sort_values("entry_ts").r.cumsum()
        return dict(n=len(g), avg_r=round(g.r.mean(), 3), tot_r=round(g.r.sum(), 1), pf=round(w / l, 2) if l else None,
                    win=round((g.r > 0).mean() * 100), mdd_r=round((eq - eq.cummax()).min(), 1), pts=round(g.pnl_pts.sum()), rs=round(g.pnl_pts.sum() * LOT[u]))
    r = {}
    for ema in (9, 20):
        for mode in ("fixed", "trail", "signal"):
            g = t[(t.ema == ema) & (t["mode"] == mode)]
            r[f"EMA{ema} {mode} all-day"] = S(g)
            r[f"EMA{ema} {mode} 11:30-13:30"] = S(g[(g.hhmm >= 1130) & (g.hhmm < 1330)])
    g = t[(t.ema == 9) & (t["mode"] == "signal")]
    r["hours"] = {lab: S(g[(g.hhmm >= lo) & (g.hhmm < hi)]) for lab, lo, hi in
                  [("10:30-11:30", 1030, 1130), ("11:30-12:30", 1130, 1230), ("12:30-13:30", 1230, 1330), ("13:30-14:45", 1330, 1445)]}
    c = g[(g.hhmm >= 1130) & (g.hhmm < 1330)]
    r["dte"] = {d: S(c[c.bk == d]) for d in ["0", "1", "2", "3+"]}
    r["opt"] = {o: S(c[c.opt == o]) for o in ["CE", "PE"]}
    r["month"] = {str(m): S(c[c.day.dt.month == m]) for m in sorted(c.day.dt.month.unique())}
    out[u] = r
    subprocess.run(["rm", "-rf", d])
json.dump(out, open(f"results/oos_{tag}.json", "w"), indent=1)
for u, r in out.items():
    print(f"\n=== {u} {a}..{b}")
    for k, v in r.items():
        if isinstance(v, dict) and "n" in v: print(f"{k:28}", v)
    for k in ("hours", "dte", "opt"):
        for kk, v in r[k].items(): print(f"  {k} {kk:12}", v)
