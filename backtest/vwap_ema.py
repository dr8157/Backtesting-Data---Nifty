#!/usr/bin/env python3
"""
VWAP + EMA intraday strategy on index futures, bucketed by days-to-expiry (DTE).

Rules (from the reel; the reel gives no timeframe/EMA length/stop, those are parameters here):
  SHORT entry : a bar CLOSES below both VWAP and EMA (first bar of that state) -> enter next bar's OPEN.
  LONG  entry : mirror image (the reel only shows the short; tested separately so you can see if it earns its place).
  Risk (R)    : distance from entry to the VWAP/EMA line that invalidates the trade (the higher of the two for a
                short), clipped to [0.5, 2.0] x ATR(14) so a bar that closes right at the line doesn't give a
                near-zero R.
  Exit modes  : fixed  - stop at 1R, target at rr*R (rr=1 -> 1:1)
                trail  - stop at 1R; once a completed bar shows +1R, stop -> breakeven and then trails 1R behind
                         the best bar extreme (never loosens); no fixed target
                signal - stop at 1R, exit when a bar closes back above(below) both VWAP & EMA (reel's exit)
  Always      : flat at --eod (15:15), no new entries after --last-entry, max trades/day.
  Intrabar    : if stop and target are both inside one bar, the STOP is assumed hit first (conservative).
  Costs       : --cost-bps round-trip (bps of entry price: charges + slippage) plus --stop-slip-bps extra adverse
                slippage on stop exits. (Synthetic random-walk tests showed that filling stops exactly at the stop
                price is optimistic by ~the bar-path overshoot; the slippage charge compensates.)

Input : data/fut/<U>_1m/<day>.csv (from fetch/fetch_futures.py) and data/fut/<U>_expiries.csv
Output: results/<U>_vwap_ema.md (+ trades CSV in results/trades/, small)

    python3 backtest/vwap_ema.py --underlying SENSEX --from-date 2026-01-01 --to-date 2026-10-31
"""
import argparse, glob, itertools, os, sys
import numpy as np
import pandas as pd

DTE_BUCKETS = ["all", "0", "1", "2", "3+"]


# ------------------------------------------------------------------ data
def load(underlying, root, d0, d1):
    files = sorted(glob.glob(f"{root}/{underlying}_1m/*.csv"))
    frames = []
    for f in files:
        day = os.path.basename(f)[:-4]
        if not (d0 <= day <= d1):
            continue
        df = pd.read_csv(f)
        if len(df):
            frames.append(df)
    if not frames:
        sys.exit(f"no data in {root}/{underlying}_1m for {d0}..{d1}")
    df = pd.concat(frames)
    df["ts"] = pd.to_datetime(df["ts"])
    df = df.sort_values("ts").set_index("ts")
    exp = pd.read_csv(f"{root}/{underlying}_expiries.csv")["expiry"].map(pd.Timestamp).sort_values().tolist()
    return df, exp


def make_bars(df, tf, ema_n, ema_scope):
    agg = df.resample(f"{tf}min", origin="start_day", offset="9h15min").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(subset=["open"])
    agg["day"] = agg.index.normalize()
    tp = (agg["high"] + agg["low"] + agg["close"]) / 3
    agg["pv"] = tp * agg["volume"]
    g = agg.groupby("day")
    agg["vwap"] = g["pv"].cumsum() / g["volume"].cumsum().replace(0, np.nan)
    agg["vwap"] = agg["vwap"].fillna(tp)  # zero-volume guard
    if ema_scope == "day":
        agg["ema"] = g["close"].transform(lambda s: s.ewm(span=ema_n, adjust=False).mean())
    else:
        agg["ema"] = agg["close"].ewm(span=ema_n, adjust=False).mean()
    tr = pd.concat([agg["high"] - agg["low"],
                    (agg["high"] - agg["close"].shift()).abs(),
                    (agg["low"] - agg["close"].shift()).abs()], axis=1).max(axis=1)
    agg["atr"] = tr.rolling(14, min_periods=5).mean()
    return agg


def dte_map(days, expiries):
    """trading days from `day` to the next weekly expiry (0 on expiry day)."""
    days = sorted(days)
    dayset = np.array(days, dtype="datetime64[D]")
    out = {}
    for d in days:
        nxt = next((e for e in expiries if e >= d), None)
        if nxt is None:
            out[d] = np.nan
            continue
        out[d] = int(((dayset > np.datetime64(d, "D")) & (dayset <= np.datetime64(nxt, "D"))).sum())
        if nxt > days[-1]:  # expiry beyond the data -> approximate with weekdays
            out[d] = int(np.busday_count(d.date(), nxt.date()))
    return out


# ------------------------------------------------------------------ simulation
def hhmm(ts):
    return ts.hour * 100 + ts.minute


def run(bars, side, mode, rr, p):
    """Return list of trade dicts for one side ('short'|'long') and exit mode."""
    sgn = -1 if side == "short" else 1  # price direction that wins
    trades = []
    keys = ["day", "leg"] if "leg" in bars.columns else ["day"]
    for key, d in bars.groupby(keys, sort=True):
        day = key[0] if isinstance(key, tuple) else key
        leg = key[1] if isinstance(key, tuple) and len(key) > 1 else "FUT"
        idx = d.index
        O, H, L, C = d["open"].values, d["high"].values, d["low"].values, d["close"].values
        V, E, A = d["vwap"].values, d["ema"].values, d["atr"].values
        n = len(d)
        i, ntr = 0, 0
        while i < n - 1:
            t = hhmm(idx[i])
            if t < p.first_entry or t > p.last_entry or ntr >= p.max_trades or np.isnan(A[i]):
                i += 1
                continue
            rule = getattr(p, "entry_rule", "both")
            if side == "short":
                state = C[i] < V[i] and C[i] < E[i]
                pstate = i > 0 and C[i - 1] < V[i - 1] and C[i - 1] < E[i - 1]
                line = max(V[i], E[i])
                if rule != "both":  # candle closes THROUGH vwap (from above), optionally also below the EMA
                    state = i > 0 and C[i] < V[i] and C[i - 1] >= V[i - 1] and (rule == "vwap_cross" or C[i] < E[i])
                    pstate = False
            else:
                state = C[i] > V[i] and C[i] > E[i]
                pstate = i > 0 and C[i - 1] > V[i - 1] and C[i - 1] > E[i - 1]
                line = min(V[i], E[i])
                if rule != "both":
                    state = i > 0 and C[i] > V[i] and C[i - 1] <= V[i - 1] and (rule == "vwap_cross" or C[i] > E[i])
                    pstate = False
            if not state or pstate:
                i += 1
                continue
            e = i + 1
            entry = O[e]
            R = float(np.clip(abs(line - entry), 0.5 * A[i], 2.0 * A[i]))
            R *= getattr(p, "stop_mult", 1.0)
            stop = entry - sgn * R
            target = entry + sgn * rr * R if mode == "fixed" else None
            best = entry
            exit_px, exit_i, why = None, None, None
            for j in range(e, n):
                # stop / target inside the bar (stop first)
                if (sgn == -1 and H[j] >= stop) or (sgn == 1 and L[j] <= stop):
                    # a gap through the stop fills at the open, not at the stop
                    exit_px = max(stop, O[j]) if sgn == -1 else min(stop, O[j])
                    slip = p.stop_slip_bps * entry / 1e4 + getattr(p, "stop_slip_pts", 0.0)  # stop-market slippage, against us
                    exit_px += slip * (1 if sgn == -1 else -1)
                    exit_i, why = j, "stop"
                    break
                if target is not None and ((sgn == -1 and L[j] <= target) or (sgn == 1 and H[j] >= target)):
                    exit_px, exit_i, why = target, j, "target"
                    break
                if hhmm(idx[j]) >= p.eod:
                    exit_px, exit_i, why = C[j], j, "eod"
                    break
                # end-of-bar updates (used from next bar -> no lookahead)
                best = min(best, L[j]) if sgn == -1 else max(best, H[j])
                if mode == "trail":
                    mfe = (entry - best) if sgn == -1 else (best - entry)
                    if mfe >= R:
                        new = best + R if sgn == -1 else best - R
                        stop = min(stop, new) if sgn == -1 else max(stop, new)
                if mode == "signal" and j + 1 < n:
                    if getattr(p, "exit_rule", "both") == "ema":  # candle closes through the EMA, against the trade
                        sig = (C[j] > E[j]) if sgn == -1 else (C[j] < E[j])
                    else:
                        sig = (C[j] > V[j] and C[j] > E[j]) if sgn == -1 else (C[j] < V[j] and C[j] < E[j])
                    if sig:
                        exit_px, exit_i, why = O[j + 1], j + 1, "signal"
                        break
            if exit_px is None:
                exit_px, exit_i, why = C[n - 1], n - 1, "eod"
            pnl = (entry - exit_px) if sgn == -1 else (exit_px - entry)
            cost = entry * p.cost_bps / 1e4 + getattr(p, "cost_pts", 0.0)
            trades.append(dict(day=day, leg=leg, side=side, mode=mode, entry_ts=idx[e], exit_ts=idx[exit_i],
                               entry=entry, exit=exit_px, R=R, pnl_pts=pnl - cost, gross_pts=pnl,
                               r=(pnl - cost) / R, why=why,
                               # entry-time features for filter research (all known at the signal bar close)
                               vwap_slope=(V[i] - V[max(i - 2, 0)]) / A[i], dist_vwap=(V[i] - C[i]) * (1 if sgn == -1 else -1) / A[i],
                               dist_ema=(E[i] - C[i]) * (1 if sgn == -1 else -1) / A[i], atr_pct=A[i] / C[i] * 100,
                               hhmm=hhmm(idx[e]), bar_no=i))
            ntr += 1
            i = exit_i  # a new entry needs a fresh state transition after the exit bar
    return trades


# ------------------------------------------------------------------ stats
def stats(t):
    if len(t) == 0:
        return dict(n=0, win=np.nan, avg_r=np.nan, pts=0.0, pf=np.nan, mdd=0.0)
    w, l = t.loc[t.pnl_pts > 0, "pnl_pts"].sum(), -t.loc[t.pnl_pts <= 0, "pnl_pts"].sum()
    eq = t.sort_values("entry_ts")["pnl_pts"].cumsum()
    return dict(n=len(t), win=(t.pnl_pts > 0).mean() * 100, avg_r=t.r.mean(), pts=t.pnl_pts.sum(),
                pf=(w / l if l > 0 else np.inf), mdd=(eq - eq.cummax()).min())


def bucket(t, dtes):
    t = t.copy()
    t["dte"] = t["day"].map(dtes)
    t["bk"] = t["dte"].map(lambda x: "n/a" if pd.isna(x) else ("3+" if x >= 3 else str(int(x))))
    return t


def table(t, lot, label_cols):
    rows = []
    for key, g in t.groupby(label_cols):
        key = key if isinstance(key, tuple) else (key,)
        for bk in DTE_BUCKETS:
            gg = g if bk == "all" else g[g.bk == bk]
            s = stats(gg)
            rows.append(list(key) + [bk, s["n"], f'{s["win"]:.0f}%' if s["n"] else "-", f'{s["avg_r"]:+.2f}' if s["n"] else "-",
                                     f'{s["pts"]:+,.0f}', f'{s["pts"] * lot:+,.0f}', f'{s["pf"]:.2f}' if s["n"] else "-", f'{s["mdd"]:,.0f}'])
    return rows


def md(rows, head):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join(["---"] * len(head)) + "|"]
    out += ["| " + " | ".join(map(str, r)) + " |" for r in rows]
    return "\n".join(out)


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--underlying", default="SENSEX")
    ap.add_argument("--root", default="data/fut")
    ap.add_argument("--from-date", default="2026-01-01")
    ap.add_argument("--to-date", default="2026-10-31")
    ap.add_argument("--tf", type=int, nargs="+", default=[5, 15])
    ap.add_argument("--ema", type=int, nargs="+", default=[9, 20, 50])
    ap.add_argument("--ema-scope", default="cont", choices=["cont", "day"])
    ap.add_argument("--rr", type=float, default=1.0)
    ap.add_argument("--cost-bps", type=float, default=1.0, help="round-trip cost+slippage, bps of price")
    ap.add_argument("--stop-slip-bps", type=float, default=0.5, help="extra adverse slippage on stop exits, bps of price")
    ap.add_argument("--stop-mult", type=float, default=1.0, help="stop = stop_mult x R")
    ap.add_argument("--entry-rule", default="both", choices=["both", "vwap_cross", "vwap_cross_ema"])
    ap.add_argument("--exit-rule", default="both", choices=["both", "ema"])
    ap.add_argument("--lot", type=int, default=20, help="contract multiplier for Rs P&L (CHECK the current lot size)")
    ap.add_argument("--first-entry", type=int, default=930)
    ap.add_argument("--last-entry", type=int, default=1445)
    ap.add_argument("--eod", type=int, default=1515)
    ap.add_argument("--max-trades", type=int, default=3)
    ap.add_argument("--out", default="results")
    p = ap.parse_args()

    df, exp = load(p.underlying, p.root, p.from_date, p.to_date)
    days = sorted(df.index.normalize().unique())
    dtes = dte_map(days, exp)
    print(f"{len(days)} trading days {days[0].date()}..{days[-1].date()}")

    all_tr = []
    for tf, en in itertools.product(p.tf, p.ema):
        bars = make_bars(df, tf, en, p.ema_scope)
        for side in ("short", "long"):
            for mode in ("fixed", "trail", "signal"):
                for t in run(bars, side, mode, p.rr, p):
                    t.update(tf=tf, ema=en)
                    all_tr.append(t)
    t = bucket(pd.DataFrame(all_tr), dtes)
    os.makedirs(f"{p.out}/trades", exist_ok=True)
    t.to_csv(f"{p.out}/trades/{p.underlying}_vwap_ema_trades.csv.gz", index=False)

    cols = ["tf", "ema", "side", "mode"]
    sec = [f"# {p.underlying} - VWAP & EMA futures strategy, {days[0].date()} to {days[-1].date()}",
           f"{len(days)} trading days. P&L in index points per 1 contract after {p.cost_bps} bps round-trip cost; "
           f"Rs column uses lot={p.lot} (verify). Stop-first on ambiguous bars. Win% / avg R / PF are per trade; "
           f"MDD in points.", ""]
    for tf in p.tf:
        for en in p.ema:
            sub = t[(t.tf == tf) & (t.ema == en)]
            sec += [f"## {tf}-min, EMA {en}", md(table(sub, p.lot, ["side", "mode"]),
                    ["side", "exit", "DTE", "trades", "win", "avg R", "pts", "Rs", "PF", "MDD"]), ""]
    # first half vs second half stability for the all-days rows
    mid = days[len(days) // 2]
    sec += [f"## Stability: all days, first half (< {mid.date()}) vs second half", ]
    rows = []
    for key, g in t.groupby(cols):
        a, b = stats(g[g.day < mid]), stats(g[g.day >= mid])
        rows.append(list(key) + [a["n"], f'{a["avg_r"]:+.2f}', f'{a["pts"]:+,.0f}', b["n"], f'{b["avg_r"]:+.2f}', f'{b["pts"]:+,.0f}'])
    sec += [md(rows, cols + ["n1", "avgR1", "pts1", "n2", "avgR2", "pts2"]), ""]
    open(f"{p.out}/{p.underlying}_vwap_ema.md", "w").write("\n".join(sec))
    print(f"wrote {p.out}/{p.underlying}_vwap_ema.md ({len(t)} trades)")


if __name__ == "__main__":
    main()
