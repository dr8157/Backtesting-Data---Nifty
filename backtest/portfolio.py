#!/usr/bin/env python3
"""
Combined S1-S5 algo test on Nifty + Sensex, with ONE money slot: while any strategy has a position open no other strategy may enter.

S1  Sensex expiry-day EMA5/RSI18 call selling (doc section A-H): 3 ITM..ATM call strikes, 5-min option candles, alert = low > EMA5 and RSI18 >= 50,
    sell on the next candle's break of the alert low (abandon if the alert high trades first), stop = alert high, target 2R, 12-candle / 15:10 limit,
    day filter (10-session rise > 1% or gap > 0.6%), hard caps 2.5% daily / 5% monthly (checked at entry; a trade's loss is clipped to the allowance).
S2  Late-expiry straddle: expiry day, sell ATM CE+PE at the 15:20 candle open, buy back at the 15:29 close, hard stop GBP10,000 combined (next minute).
S3  Midday Nifty straddle: Nifty expiry day, sell ATM CE+PE at the 13:00 open, buy back 15:29 close, same hard stop.
S4  Opening-candle expiry-day selling: 15-min alert (open=high, red) on ATM CE/PE, sell when the trigger candle CLOSES below the alert low,
    stop = trigger candle high, hold to 15:15.
S5  Bollinger breakdown (5-min, BB(20,1.5), band width > 40%, candle > 15% of price), ATM CE/PE, stop 1.5x alert range, trail (BE at +1R then 1R behind). No hedge.
Candidates from every strategy are generated independently, then taken in time order; a candidate is skipped if the slot is busy.
Costs (all strategies, from the S1 doc): brokerage 40 per round trip per leg, sell-side STT 0.10% (0.15% from 1 Apr 2026), exchange 0.03503% of turnover,
SEBI 10/crore, stamp 0.003% on buys, GST 18% on fees. Slippage 1 point per side (0.5 per side for the straddles, as in their docs).
Sizing on 10 lakh (ASSUMPTIONS): S1 4 lots, S2 2 lots per index, S3 2 lots, S4 4 lots, S5 4 lots; lots Nifty 65, Sensex 20.
"""
import csv, glob, os, sys, datetime as dt
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import opening_study as os_, opening_stops as ops

LOT = {"NIFTY": 65, "SENSEX": 20}; EX = {"NIFTY": "NSE", "SENSEX": "BSE"}; STEP = {"NIFTY": 50, "SENSEX": 100}
CAP = 1_000_000; D0, D1 = pd.Timestamp("2025-01-01"), pd.Timestamp("2026-10-31")
PRIORITY = {"S1": 0, "S3": 1, "S2": 2, "S4": 3, "S5": 4}


def charges(sell_px, buy_px, qty, day):
    sell_v, buy_v = sell_px * qty, buy_px * qty; stt = (0.0010 if day < pd.Timestamp("2026-04-01") else 0.0015) * sell_v
    exch = 0.0003503 * (sell_v + buy_v); sebi = 1e-6 * (sell_v + buy_v); stamp = 0.00003 * buy_v
    return 40 + stt + exch + sebi + stamp + 0.18 * (40 + exch + sebi)


def short_pnl(sell_px, buy_px, qty, day, slip):
    s, b = sell_px - slip, buy_px + slip
    return (s - b) * qty - charges(s, b, qty, day)


def load_idx(u, day):
    f = f"data/port/index_1m/{u}_{day}.csv"
    return pd.read_csv(f, parse_dates=["ts"]).set_index("ts") if os.path.exists(f) else pd.DataFrame()


def opt_file(u, expiry, strike, side, day):
    f = f"data/port/opt/{EX[u]}-{u}-{pd.Timestamp(expiry):%d%b%y}-{strike}-{side}_{day}.csv"
    if not os.path.exists(f): return pd.DataFrame()
    d = pd.read_csv(f, parse_dates=["ts"]); return d.set_index("ts") if len(d) else pd.DataFrame()


def expiry_days(u):
    days = {r["day"] for r in csv.DictReader(open(f"data/opt/{u}_meta.csv"))}
    return sorted(pd.Timestamp(r["expiry"]) for r in csv.DictReader(open(f"data/opt/{u}_expiries.csv")) if r["expiry"] in days and D0 <= pd.Timestamp(r["expiry"]) <= D1)


# ---------------------------------------------------------------- S2 / S3
def straddles(u, hhmm, tag, lots=2, slip=0.5, stop_rs=10_000):
    out = []; qty = lots * LOT[u]
    for e in expiry_days(u):
        ds = f"{e:%Y-%m-%d}"; idx = load_idx(u, ds)
        if idx.empty: continue
        t0 = pd.Timestamp(f"{ds} {hhmm}"); d = idx[idx.index < t0]
        if not len(d): continue
        k = int(round(float(d.close.iloc[-1]) / STEP[u]) * STEP[u])
        ce, pe = opt_file(u, ds, k, "CE", ds), opt_file(u, ds, k, "PE", ds)
        if ce.empty or pe.empty: continue
        j = ce.join(pe, lsuffix="_c", rsuffix="_p", how="inner"); j = j[(j.index >= t0) & (j.index <= pd.Timestamp(f"{ds} 15:29"))]
        if len(j) < 3 or j.index[0] != t0: continue
        ent_c, ent_p = j.open_c.iloc[0], j.open_p.iloc[0]; entry_sum = ent_c + ent_p
        exit_ts = j.index[-1]; xc, xp = j.close_c.iloc[-1], j.close_p.iloc[-1]; why = "time"
        for i in range(len(j) - 1):
            loss = qty * ((j.close_c.iloc[i] + j.close_p.iloc[i] + 2 * slip) - (entry_sum - 2 * slip))
            if loss >= stop_rs:
                exit_ts = j.index[i + 1]; xc, xp = j.open_c.iloc[i + 1], j.open_p.iloc[i + 1]; why = "stop"; break
        pnl = short_pnl(ent_c, xc, qty, e, slip) + short_pnl(ent_p, xp, qty, e, slip)
        out.append(dict(strategy=tag, index=u, day=e, entry_ts=t0, exit_ts=exit_ts, qty=qty, pnl=pnl, why=why, detail=f"strike {k}"))
    return out


# ---------------------------------------------------------------- S1
def rsi_wilder(c, n=18):
    d = c.diff(); g = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); l = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return (100 - 100 / (1 + g / l.replace(0, np.nan))).fillna(100)


def s1_candidates(lots=4, slip=1.0):
    u = "SENSEX"; out = []; qty = lots * LOT[u]
    daily = pd.read_csv("data/port/index_daily_SENSEX.csv", parse_dates=["ts"]).set_index("ts")
    daily.index = daily.index.normalize()
    for e in expiry_days(u):
        ds = f"{e:%Y-%m-%d}"; idx = load_idx(u, ds)
        if idx.empty or e not in daily.index: continue
        i = daily.index.get_loc(e)
        if i < 11: continue
        r10 = daily.close.iloc[i - 1] / daily.close.iloc[i - 11] - 1; gap = daily.open.iloc[i] / daily.close.iloc[i - 1] - 1
        if r10 > 0.01 or gap > 0.006: continue
        d = idx[idx.index >= pd.Timestamp(f"{ds} 09:30")]
        if not len(d): continue
        k0 = int(round(float(d.open.iloc[0]) / 100) * 100)
        for k in (k0 - 200, k0 - 100, k0):
            frames = []
            for n in range(5, -1, -1):
                day = f"{(e - pd.Timedelta(days=n)):%Y-%m-%d}"; df = opt_file(u, ds, k, "CE", day)
                if len(df): frames.append(df)
            if not frames or frames[-1].index[0].normalize() != e: continue
            bars = []
            for df in frames:
                t0 = df.index[0].normalize() + pd.Timedelta("9h15min")
                b = df.resample("5min", origin=t0).agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna(subset=["open"]); bars.append(b)
            b = pd.concat(bars); b["ema"] = b.close.ewm(span=5, adjust=False).mean(); b["rsi"] = rsi_wilder(b.close, 18)
            m1 = frames[-1]
            for ts, a in b[b.index.normalize() == e].iterrows():
                hh = ts.hour * 100 + ts.minute
                if not (940 <= hh <= 1430) or not (a.low > a.ema and a.rsi >= 50): continue
                AH, AL = a.high, a.low; w = m1[(m1.index >= ts + pd.Timedelta(minutes=5)) & (m1.index < ts + pd.Timedelta(minutes=10))]
                ent = None
                for mt, r in w.iterrows():
                    if r.open <= AL: ent = (mt, r.open); break
                    if r.high >= AH: break
                    if r.low <= AL: ent = (mt, AL); break
                if ent is None: continue
                et, E = ent
                if E < 10 or AH - E <= 0: continue
                R = AH - E; tgt = E - 2 * R; ecs = ts + pd.Timedelta(minutes=5)         # entry candle start
                t_lim = min(ecs + pd.Timedelta(minutes=59), pd.Timestamp(f"{ds} 15:14"))
                path = m1[(m1.index >= et) & (m1.index <= t_lim)]; X, xts, why = None, None, "time"
                for j, (mt, r) in enumerate(path.iterrows()):
                    if r.high >= AH: X, xts, why = (max(AH, r.open) if j > 0 else AH), mt, "stop"; break
                    if j > 0 and r.low <= tgt: X, xts, why = tgt, mt, "target"; break
                if X is None: X, xts = float(path.close.iloc[-1]), path.index[-1]
                out.append(dict(strategy="S1", index=u, day=e, entry_ts=et, exit_ts=xts, qty=qty, pnl=short_pnl(E, X, qty, e, slip), why=why, detail=f"K{k}"))
    return out


# ---------------------------------------------------------------- S4 / S5
def s4_candidates(lots=4, slip=1.0):
    out = []
    for u in ("NIFTY", "SENSEX"):
        _, dtes = os_.load_days(u); qty = lots * LOT[u]
        for f in sorted(glob.glob(f"data/opt/{u}_1m/*_CE0.csv") + glob.glob(f"data/opt/{u}_1m/*_PE0.csv")):   # S4 is ATM only
            d = pd.Timestamp(os.path.basename(f)[:10]); opt = os.path.basename(f)[11:13]
            if dtes.get(d) != 0 or not (D0 <= d <= D1): continue
            df = pd.read_csv(f)
            if len(df) < 300: continue
            df["ts"] = pd.to_datetime(df["ts"]); df = df.set_index("ts").sort_index()
            for tr in ops.day_trades(df, 15):
                if tr["stop"] != "tc_close" or tr["exit"] != "eod": continue
                X = tr["exit_px"] - (ops.SLIP_PTS if tr["why"] == "stop" else 0)
                out.append(dict(strategy="S4", index=u, day=d, entry_ts=tr["entry_ts"] + pd.Timedelta(minutes=1), exit_ts=tr["exit_ts"], qty=qty,
                                pnl=short_pnl(tr["entry"], X, qty, d, slip), why=tr["why"], detail=opt))
    return out


def s5_candidates(lots=4, slip=1.0):
    h = pd.read_csv("data/hedge/trades_atm.csv", parse_dates=["day", "entry_ts", "exit_ts"]); out = []
    for _, r in h.iterrows():
        if not (D0 <= r.day <= D1): continue
        X = r.exit_px - (1.0 if r.why == "stop" else 0.0); qty = lots * LOT[r.u]
        out.append(dict(strategy="S5", index=r.u, day=r.day, entry_ts=r.entry_ts, exit_ts=r.exit_ts, qty=qty, pnl=short_pnl(r.entry, X, qty, r.day, slip), why=r.why, detail=r.opt))
    return out


# ---------------------------------------------------------------- portfolio
def select(cands, caps=True):
    c = sorted(cands, key=lambda x: (x["entry_ts"], PRIORITY[x["strategy"]])); free = pd.Timestamp.min; taken, blocked = [], 0
    s1_day, s1_mon = {}, {}
    for t in c:
        if t["entry_ts"] < free: blocked += 1; continue
        if t["strategy"] == "S1" and caps:
            dk, mk = t["day"], (t["day"].year, t["day"].month)
            allow = min(0.025 * CAP + s1_day.get(dk, 0.0), 0.05 * CAP + s1_mon.get(mk, 0.0))
            if allow <= 0: blocked += 1; continue
            if t["pnl"] < -allow: t = dict(t, pnl=-allow, why="cap")
            s1_day[dk] = s1_day.get(dk, 0.0) + t["pnl"]; s1_mon[mk] = s1_mon.get(mk, 0.0) + t["pnl"]
        taken.append(t); free = t["exit_ts"]
    return pd.DataFrame(taken), blocked


def metrics(tr, label, start, end):
    t = tr[(tr.day >= start) & (tr.day <= end)].copy()
    if t.empty: return dict(period=label, trades=0)
    d = t.groupby("day").pnl.sum(); full = pd.date_range(start, end, freq="B"); eq = d.reindex(full, fill_value=0.0).cumsum()
    dd = (eq - eq.cummax().clip(lower=0)).min(); wins, loss = t.loc[t.pnl > 0, "pnl"], t.loc[t.pnl <= 0, "pnl"]
    daily = d.reindex(full, fill_value=0.0) / CAP
    return dict(period=label, trades=len(t), win=f"{(t.pnl > 0).mean() * 100:.0f}%", profit=round(t.pnl.sum()), ret=f"{t.pnl.sum() / CAP * 100:+.1f}%",
                maxdd=f"{round(dd):,} ({dd / CAP * 100:.1f}%)", pf=round(wins.sum() / -loss.sum(), 2) if loss.sum() < 0 else np.nan,
                avg_win=round(wins.mean()) if len(wins) else 0, avg_loss=round(loss.mean()) if len(loss) else 0, best_day=round(d.max()), worst_day=round(d.min()),
                sharpe=round(daily.mean() / daily.std() * np.sqrt(252), 2) if daily.std() > 0 else np.nan)


if __name__ == "__main__":
    c = {"S1": s1_candidates(), "S2": straddles("NIFTY", "15:20", "S2") + straddles("SENSEX", "15:20", "S2"), "S3": straddles("NIFTY", "13:00", "S3"),
         "S4": s4_candidates(), "S5": s5_candidates()}
    print("candidates:", {k: len(v) for k, v in c.items()})
    allc = [x for v in c.values() for x in v]; port, blocked = select(allc)
    port.to_csv("results/portfolio_trades.csv", index=False); pd.DataFrame(allc).to_csv("results/portfolio_candidates.csv", index=False)
    P = [("2025 Jan-Oct", "2025-01-01", "2025-10-31"), ("2026 Jan-Oct", "2026-01-01", "2026-10-31")]
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30); pd.set_option("display.max_rows", 200)
    rows = []
    for name, tr in {**{k: select(v)[0] for k, v in c.items()}, "PORTFOLIO": port}.items():
        for lab, a, b in P: rows.append(dict(book=name, **metrics(tr, lab, pd.Timestamp(a), pd.Timestamp(b))))
    print("\n=== STANDALONE vs PORTFOLIO (one money slot)"); print(pd.DataFrame(rows).to_string(index=False))
    print("\n=== inside the portfolio: what each strategy actually traded (taken) vs candidates")
    for lab, a, b in P:
        t = port[(port.day >= a) & (port.day <= b)]; cc = pd.DataFrame(allc); cc = cc[(cc.day >= a) & (cc.day <= b)]
        r = []
        for k in ("S1", "S2", "S3", "S4", "S5"):
            x = t[t.strategy == k]; r.append(dict(strategy=k, candidates=int((cc.strategy == k).sum()), taken=len(x), win=f"{(x.pnl>0).mean()*100:.0f}%" if len(x) else "-", profit=round(x.pnl.sum()), share_of_profit=f"{x.pnl.sum()/t.pnl.sum()*100:.0f}%"))
        print(lab); print(pd.DataFrame(r).to_string(index=False))
    print("\n=== leave-one-out: portfolio return without each strategy")
    rows = []
    for k in c:
        tr = select([x for x in allc if x["strategy"] != k])[0]
        for lab, a, b in P: rows.append(dict(without=k, **{kk: v for kk, v in metrics(tr, lab, pd.Timestamp(a), pd.Timestamp(b)).items() if kk in ("period", "trades", "profit", "ret", "maxdd", "pf")}))
    print(pd.DataFrame(rows).to_string(index=False))
    print("\n=== monthly portfolio P&L (Rs) and return")
    m = port.assign(ym=port.day.dt.strftime("%Y-%m")).groupby("ym").pnl.sum(); print(pd.DataFrame({"pnl": m.round(), "ret": (m / CAP * 100).round(2)}).T.to_string())
    print("\n=== S2 in its documented regime only (Aug-Oct 2026) standalone:", {k: v for k, v in metrics(select(c["S2"])[0], "Aug-Oct 2026", pd.Timestamp("2026-08-01"), pd.Timestamp("2026-10-31")).items() if k in ("trades", "win", "profit", "ret", "pf")})
    for lab, a, b in P:
        t = port[(port.day >= a) & (port.day <= b)]; hold = ((t.exit_ts - t.entry_ts).dt.total_seconds() / 60).sum(); days = t.day.nunique()
        print(f"{lab}: trades on {days} distinct days; average holding {hold/len(t):.0f} min; total time in market {hold/60:.0f} h; max trades in one day {t.groupby('day').size().max()}")
    print("blocked by the single money slot:", blocked)
