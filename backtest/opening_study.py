#!/usr/bin/env python3
"""
Opening-candle study (no P&L / risk-reward yet) on ATM option premium, Nifty and Sensex, CE and PE.

Alert candle = first T-minute candle of the day (T = 5 or 15): open == high AND close < open (red).
Trigger      = the NEXT T-minute candle trades at or below the alert candle's low (entry = alert low, or that minute's
               open if it gaps below). If the next candle never breaks the low the setup expires (no trade).
Outcomes after the trigger minute (all vs the entry price E):
  below_1220   premium at 12:20 (close of the 12:19 candle) is below E             -> "first half"
  below_close  premium at the close (15:29 candle close) is below E               -> "end of day"
  never_above  premium never traded back above E after the trigger minute         -> "below throughout"
  hit_alert_hi premium traded back up to the alert candle high (open=high) after the trigger
Baseline = same trigger logic on ALL days (no open==high / red condition): is the open=high filter adding anything?
Premiums decay with time, so 'ended below' is common anyway; the baseline is what matters.

    python3 backtest/opening_study.py
"""
import glob, json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vwap_ema as ve

ROOT = "data/opt"; UN = ["SENSEX", "NIFTY"]


def load_days(u):
    exp = pd.read_csv(f"{ROOT}/{u}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist()
    out = []
    for f in sorted(glob.glob(f"{ROOT}/{u}_1m/*.csv")):
        day, leg = os.path.basename(f)[:-4].split("_")
        df = pd.read_csv(f)
        if len(df) < 300: continue
        df["ts"] = pd.to_datetime(df["ts"]); df = df.set_index("ts").sort_index()
        out.append((pd.Timestamp(day), leg[:2], df))
    dtes = ve.dte_map(sorted({d for d, _, _ in out}), exp)
    return out, dtes


def study(df, T):
    t0 = df.index[0].normalize() + pd.Timedelta("9h15min")
    a = df[(df.index >= t0) & (df.index < t0 + pd.Timedelta(minutes=T))]
    if len(a) < T: return None
    o, h, l, c = a.open.iloc[0], a.high.max(), a.low.min(), a.close.iloc[-1]
    cond = abs(o - h) < 1e-6 and c < o
    nxt = df[(df.index >= t0 + pd.Timedelta(minutes=T)) & (df.index < t0 + pd.Timedelta(minutes=2 * T))]
    brk = nxt[nxt.low <= l]
    r = dict(cond=cond, alert_red_openhigh=cond, triggered=len(brk) > 0, alert_low=l, alert_high=h, alert_open=o)
    if len(brk):
        ts = brk.index[0]; E = min(l, brk.open.iloc[0]); after = df[df.index > ts]
        pm = df[(df.index >= ts) & (df.index <= t0.normalize() + pd.Timedelta("12h19min"))]
        r.update(entry=E, entry_ts=ts, gap=bool(brk.open.iloc[0] < l),
                 below_1220=bool(df.close[df.index <= t0.normalize() + pd.Timedelta("12h19min")].iloc[-1] < E),
                 below_close=bool(df.close.iloc[-1] < E),
                 never_above=bool(after.high.max() <= E) if len(after) else True,
                 hit_alert_hi=bool(after.high.max() >= h) if len(after) else False,
                 pts_close=E - df.close.iloc[-1], pct_close=(E - df.close.iloc[-1]) / E * 100,
                 mfe_pct=(E - after.low.min()) / E * 100 if len(after) else 0, mae_pct=(after.high.max() - E) / E * 100 if len(after) else 0)
    return r


def main():
    rows = []
    for u in UN:
        days, dtes = load_days(u)
        for d, opt, df in days:
            for T in (5, 15):
                r = study(df, T)
                if r is None: continue
                bk = dtes.get(d); bk = "n/a" if pd.isna(bk) else ("3+" if bk >= 3 else str(int(bk)))
                rows.append(dict(u=u, day=d, yr=d.year, opt=opt, T=T, dte=bk, **r))
    t = pd.DataFrame(rows); t.to_pickle("results/_opening.pkl")
    def agg(g):
        trg = g[g.triggered]
        n_tr = len(trg)
        f = lambda c: round(float(trg[c].mean() * 100), 1) if n_tr else None
        return dict(setups=int(len(g)), triggered=int(n_tr), trig_pct=round(n_tr / len(g) * 100, 1) if len(g) else None,
                    below_1220=f("below_1220"), below_close=f("below_close"), never_above=f("never_above"), hit_alert_hi=f("hit_alert_hi"),
                    med_pct_close=round(float(trg.pct_close.median()), 1) if n_tr else None, avg_pct_close=round(float(trg.pct_close.mean()), 1) if n_tr else None)
    res = []
    for (u, T), g in t.groupby(["u", "T"]):
        for lab, gg in [("ALL", g), ("CE", g[g.opt == "CE"]), ("PE", g[g.opt == "PE"])]:
            n_all = len(gg); c = gg[gg.cond]
            res.append(dict(u=u, T=T, leg=lab, kind="open=high & red (alert)", days=n_all, alert_days=int(len(c)), alert_pct=round(len(c) / n_all * 100, 1), **agg(c)))
            res.append(dict(u=u, T=T, leg=lab, kind="BASELINE every day", days=n_all, alert_days=n_all, alert_pct=100.0, **agg(gg)))
        c = g[g.cond]
        for bk in ["0", "1", "2", "3+"]:
            res.append(dict(u=u, T=T, leg="ALL", kind=f"alert, DTE {bk}", days=int((g.dte == bk).sum()), alert_days=int(len(c[c.dte == bk])), alert_pct=None, **agg(c[c.dte == bk])))
            b = g[g.dte == bk]; res.append(dict(u=u, T=T, leg="ALL", kind=f"BASELINE, DTE {bk}", days=int(len(b)), alert_days=int(len(b)), alert_pct=None, **agg(b)))
        for yr in (2025, 2026):
            res.append(dict(u=u, T=T, leg="ALL", kind=f"alert, {yr}", days=int((g.yr == yr).sum()), alert_days=int(len(c[c.yr == yr])), alert_pct=None, **agg(c[c.yr == yr])))
            b = g[g.yr == yr]; res.append(dict(u=u, T=T, leg="ALL", kind=f"BASELINE, {yr}", days=int(len(b)), alert_days=int(len(b)), alert_pct=None, **agg(b)))
    json.dump(res, open("results/opening_study.json", "w"))
    pd.set_option("display.width", 250); pd.set_option("display.max_rows", 300); pd.set_option("display.max_columns", 30)
    df = pd.DataFrame(res); print(df.drop(columns=["days"]).to_string(index=False))


if __name__ == "__main__":
    main()
