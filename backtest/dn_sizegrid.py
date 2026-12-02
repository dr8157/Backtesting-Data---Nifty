import os, sys, glob, datetime as dt
import numpy as np, pandas as pd
U = os.environ["DN_U"]; sys.path.insert(0, "backtest"); import dn_sensex as dn
TG = 47.5; V = dict(kind="match", trig=1.5, cap=1)
def run(day, ch, lots, c1, c2):
    a = dn.sim(day, ch, V, cap_rs=c1, lots=lots, target=TG)
    if a is None: return None
    pnl, c = a[0], a[4]
    if c is not None:
        h, m = map(int, c.split(":")); ts = (dt.datetime(2000, 1, 1, h, m) + dt.timedelta(minutes=30)).strftime("%H:%M")
        if ts < "14:30":
            r = dn.sim(day, ch, V, t_start=ts, cap_rs=c2, lots=lots, target=TG)
            if r: pnl += r[0]
    return pnl, int(c is not None)
meta = pd.read_csv(f"data/opt/{U}_meta.csv", parse_dates=["day", "expiry"]); meta["dte"] = (meta.expiry - meta.day).dt.days; rows = []
f = pd.read_csv(f"results/dn_feat_{U}.csv", parse_dates=["day"]).set_index("day").move30
for r in meta[meta.dte == 0].itertuples():
    if not glob.glob(f"data/chain/{U}/{r.day:%Y-%m-%d}_*"): continue
    ch = dn.load_day(r.day)
    if not ch["CE"] or not ch["PE"]: continue
    for lots in (1, 2, 3, 4, 5):
        for c1, c2 in ((10000, 5000), (15000, 7500), (20000, 10000), (None, None)):
            o = run(r.day, ch, lots, c1, c2) if c1 else (lambda a: None if a is None else (a[0], 0))(dn.sim(r.day, ch, V, lots=lots, target=TG))
            if o: rows.append((r.day, f.get(r.day, np.nan), lots, c1 or 0, c2 or 0, *o))
d = pd.DataFrame(rows, columns=["day", "move30", "lots", "cap1", "cap2", "pnl", "capped"]); d.to_pickle(f"results/_grid_{U}.pkl")
CAP = 1e6; out = []
for (lots, c1, c2), g in d.groupby(["lots", "cap1", "cap2"]):
    for lab, gg in (("all", g), ("move<=0.4", g[g.move30 <= 0.4])):
        for y in (2025, 2026):
            x = gg[gg.day.dt.year == y].sort_values("day"); p = x.pnl.values; eq = np.cumsum(p); dd = (eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min()
            out.append(dict(lots=lots, cap=f"{c1//1000}k/{c2/1000:g}k", filt=lab, yr=y, n=len(p), ret=p.sum() / CAP * 100, dd=dd / CAP * 100, pf=p[p > 0].sum() / max(-p[p <= 0].sum(), 1), worst=p.min() / 1e3, capdays=x.capped.sum()))
o = pd.DataFrame(out); pd.set_option("display.width", 250); pd.set_option("display.max_rows", 500)
w = o.pivot_table(index=["lots", "cap", "filt"], columns="yr", values=["ret", "dd", "pf", "worst", "capdays"]).round(1); w.columns = [f"{a}{b}" for a, b in w.columns]; print(U); print(w.to_string())
