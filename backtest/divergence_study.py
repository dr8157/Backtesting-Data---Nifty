#!/usr/bin/env python3
"""
Call/put premium divergence vs spot: what happens next?  Nifty + Sensex, 2025-01..2026-10, 1-minute data -> 5/15/30/60-minute bars (anchored 09:15, within-day only).
Pairs: ATM (CE0 + PE0) and OTM (CE+2 + PE-2: both out of the money).  Premium floors skip untradeably small premiums (Nifty 10, Sensex 20).
For every bar, with a MEANINGFUL spot move (|spot change| >= the median |change| for that index and timeframe):
  up move   confirmed : call up and put down            | 'put not falling' : call up and put flat-or-up   (call-up is required)
  down move confirmed : put up and call down            | 'call not falling': put up and call flat-or-down->not: put up and call flat-or-up
  spot-flat bars (|move| < median) where BOTH premiums rise: 'both up' (an implied-volatility pop).
Outcome = spot return (bps) over the next 1, 2 and 4 bars, signed so + means the prior move CONTINUED; also the share of cases that continued.
"""
import csv, glob, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vwap_ema as ve
FLOOR = {"NIFTY": 10.0, "SENSEX": 20.0}; TICK = 0.049


def load(u):
    spot = pd.read_csv(f"data/hist/{u}_1m.csv", parse_dates=["ts"]).set_index("ts").close
    spot = spot[(spot.index >= "2025-01-01") & (spot.index.hour * 60 + spot.index.minute <= 929)]
    days = sorted({os.path.basename(f)[:10] for f in glob.glob(f"data/opt/{u}_1m/*_CE0.csv")})
    ex = pd.read_csv(f"data/opt/{u}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist()
    dte = ve.dte_map([pd.Timestamp(d) for d in days], ex)
    return spot, days, dte


def leg(u, day, name):
    f = f"data/opt/{u}_1m/{day}_{name}.csv"
    if not os.path.exists(f): return None
    d = pd.read_csv(f, parse_dates=["ts"]);
    d = d.drop_duplicates("ts", keep="last")
    return d.set_index("ts").close if len(d) > 200 else None


def bars(s, tf):
    m = (s.index.hour * 60 + s.index.minute) - 555; g = s.groupby(m // tf)
    return g.last()


def study(lb=1):
    rows = []
    for u in ("NIFTY", "SENSEX"):
        spot, days, dte = load(u)
        for ds in days:
            d = pd.Timestamp(ds)
            if d > pd.Timestamp("2026-10-30") or d < pd.Timestamp("2025-01-01"): continue
            sp = spot[spot.index.normalize() == d]
            if len(sp) < 300: continue
            dd = dte.get(d); bk = "n/a" if pd.isna(dd) else ("0" if dd == 0 else "1" if dd == 1 else "2" if dd == 2 else "3+")
            for pair, (cn, pn) in {"ATM": ("CE0", "PE0"), "OTM": ("CE+2", "PE-2")}.items():
                c, p = leg(u, ds, cn), leg(u, ds, pn)
                if c is None or p is None: continue
                idx = sp.index; c = c.reindex(idx).ffill(limit=5); p = p.reindex(idx).ffill(limit=5)
                for tf in (5, 15, 30, 60):
                    S, C, P = bars(sp, tf), bars(c.dropna(), tf).reindex(bars(sp, tf).index), bars(p.dropna(), tf).reindex(bars(sp, tf).index)
                    df = pd.DataFrame({"S": S, "C": C, "P": P}).dropna()
                    if len(df) < 6: continue
                    ds_ = df.S.diff(lb); dc = df.C.diff(lb); dp = df.P.diff(lb)
                    okp = (np.minimum(df.C, df.C.shift(lb)) >= FLOOR[u]) & (np.minimum(df.P, df.P.shift(lb)) >= FLOOR[u])
                    for n in (1, 2, 4): df[f"f{n}"] = (df.S.shift(-n * lb) / df.S - 1) * 1e4
                    out = pd.DataFrame({"u": u, "day": d, "dte": bk, "pair": pair, "tf": tf, "bar": range(len(df)), "ds_bps": ds_ / df.S.shift(lb) * 1e4, "dc": dc, "dp": dp, "ok": okp,
                                        "f1": df.f1, "f2": df.f2, "f4": df.f4}).iloc[lb:]
                    rows.append(out[out.ok & out.f1.notna()])
    return pd.concat(rows, ignore_index=True)


def classify(t):
    t = t.copy(); thr = t.groupby(["u", "tf"]).ds_bps.transform(lambda x: x.abs().median())
    up, dn, flat = t.ds_bps >= thr, t.ds_bps <= -thr, t.ds_bps.abs() < thr
    cu, cd = t.dc > TICK, t.dc < -TICK; pu, pd_ = t.dp > TICK, t.dp < -TICK; cflat, pflat = ~cu & ~cd, ~pu & ~pd_
    t["cls"] = "other"
    t.loc[up & cu & pd_, "cls"] = "UP confirmed (call up, put down)"
    t.loc[up & cu & ~pd_, "cls"] = "UP diverging (call up, put NOT down)"
    t.loc[dn & pu & cd, "cls"] = "DOWN confirmed (put up, call down)"
    t.loc[dn & pu & ~cd, "cls"] = "DOWN diverging (put up, call NOT down)"
    t.loc[flat & cu & pu, "cls"] = "FLAT, both premiums up"
    t.loc[flat & cd & pd_, "cls"] = "FLAT, both premiums down"
    sg = np.where(up, 1, np.where(dn, -1, 0)); t["dir"] = sg
    for n in (1, 2, 4): t[f"cont{n}"] = t[f"f{n}"] * np.where(sg == 0, 1, sg)       # + = prior move continued
    return t


if __name__ == "__main__":
    lb = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    t = classify(study(lb)); t.to_pickle(f"results/_div_events{'' if lb == 1 else lb}.pkl"); print("events:", len(t)); print(t.cls.value_counts().to_string())
