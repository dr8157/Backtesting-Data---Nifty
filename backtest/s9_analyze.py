#!/usr/bin/env python3
"""S9 step 3: winners vs losers on the 2026 signal set, then a deterministic-rule search with out-of-sample checks and a shuffled-label null."""
import numpy as np, pandas as pd
rng = np.random.default_rng(7)
d = pd.read_csv("results/s9_signals_2026.csv", parse_dates=["day", "sig_time"]).sort_values(["day", "sig_time"]).reset_index(drop=True)
d["win"] = (d.why_R1 == "target").astype(int); d["r"] = d.r_R1
FEATS = ["d_ema", "d_vwap", "gap", "close_vwap", "z_vwap", "rsi", "rsi_prev", "rsi_chg", "ema5_21", "ema5_slope", "ema21_slope", "macd", "macdh", "macdh_chg",
         "vr20", "vr_tod", "body", "range_atr", "wick_against", "wick_with", "day_move", "from_dayext", "gap_open", "from_prevclose", "vix", "vix_chg",
         "above_R1", "above_P", "near_piv_atr", "piv_up_atr", "hm", "dte", "R_atr"]
def summ(g):
    return pd.Series(dict(n=len(g), days=g.day.nunique(), win=round(g.win.mean() * 100), R1=round(g.r_R1.mean(), 3), R2=round(g.r_R2.mean(), 3), vwap=round(g.r_vwap.mean(), 3), opt_rs=round(g.opt_pnl.mean())))
pd.set_option("display.width", 220, "display.max_rows", 500)
print("== BASELINE (every signal, 2026, futures candles, own-month VWAP) =="); print(d.groupby(["u", "dir"]).apply(summ)); print(summ(d).to_frame("ALL").T)
def auc(x, y):
    m = x.notna(); x, y = x[m], y[m]; r = x.rank(); n1 = y.sum(); n0 = len(y) - n1
    return np.nan if n1 == 0 or n0 == 0 else (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)
rows = []
for f in FEATS:
    x = d[f]; a = auc(x, d.win); p = np.mean([abs(auc(x.sample(frac=1, random_state=int(s)).reset_index(drop=True), d.win) - .5) >= abs(a - .5) for s in rng.integers(0, 1e9, 400)]) if np.isfinite(a) else np.nan
    q = pd.qcut(x.rank(method="first"), 3, labels=["low", "mid", "high"]) if x.nunique() > 3 else x.astype(str)
    t = d.groupby(q, observed=True).agg(win=("win", "mean"), r=("r_R1", "mean"), n=("win", "size"))
    rows.append(dict(feature=f, AUC=round(a, 3), p_perm=round(p, 3), win_low=round(t.win.iloc[0] * 100), win_mid=round(t.win.iloc[1] * 100) if len(t) > 2 else np.nan, win_high=round(t.win.iloc[-1] * 100),
                     R_low=round(t.r.iloc[0], 2), R_high=round(t.r.iloc[-1], 2), lo_cut=round(x.quantile(1 / 3), 2), hi_cut=round(x.quantile(2 / 3), 2), n=int(x.notna().sum())))
u = pd.DataFrame(rows).sort_values("p_perm"); print("\n== UNIVARIATE: winners (hit 1R) vs losers; AUC>0.5 = higher value more often wins; 33 features tested so expect ~2 at p<0.05 by luck =="); print(u.to_string(index=False))
g = d[d.gex_ratio.notna()]
print("\n== GEX (expiry-day signals only, n=%d) ==" % len(g))
for f in ["gex_ratio", "call_wall_atr", "put_wall_atr", "wall_ref_atr"]:
    x = g[f]; print(f, "AUC", round(auc(x, g.win), 3), "| win by tercile", g.groupby(pd.qcut(x.rank(method="first"), 3, labels=["low", "mid", "high"]), observed=True).win.mean().round(2).to_dict())
print("gex>0 :", summ(g[g.gex_ratio > 0]).to_dict()); print("gex<=0:", summ(g[g.gex_ratio <= 0]).to_dict())

# ---------------- rule search
CAND = [f for f in FEATS if f not in ("dte",)]
def conds(tr):
    out = []
    for f in CAND:
        x = tr[f].dropna()
        for q in (.2, .35, .5, .65, .8) if x.nunique() > 2 else (.5,):
            t = x.quantile(q); out += [(f, ">=", t), (f, "<=", t)]
    return out
def mask(df, c): return (df[c[0]] >= c[2]) if c[1] == ">=" else (df[c[0]] <= c[2])
def score(v):
    n = len(v); return -9 if n < 25 else v.mean() - v.std() / np.sqrt(n)
def search(tr, depth=3):
    rule = []; m = pd.Series(True, index=tr.index); best = score(tr.r.dropna())
    for _ in range(depth):
        cand = None
        for c in conds(tr):
            mm = m & mask(tr, c).fillna(False); s = score(tr.r[mm].dropna())
            if s > best + 1e-9: best, cand = s, c
        if cand is None: break
        rule.append(cand); m &= mask(tr, cand).fillna(False)
    return rule
def apply(df, rule):
    m = pd.Series(True, index=df.index)
    for c in rule: m &= mask(df, c).fillna(False)
    return df[m]
def show(rule): return " AND ".join(f"{f} {o} {t:.3g}" for f, o, t in rule) or "(none)"
d["month"] = d.day.dt.month
print("\n== RULE SEARCH: depth<=3 AND-rules, objective = mean R1 minus 1 standard error, min 25 trades ==")
for name, tr_mask in (("TRAIN Jan-Jun -> TEST Jul-Oct", d.month <= 6), ("TRAIN Jul-Oct -> TEST Jan-Jun", d.month > 6)):
    tr, te = d[tr_mask], d[~tr_mask]; r = search(tr); a, b = apply(tr, r), apply(te, r)
    print(f"\n{name}\n rule: {show(r)}\n train: {summ(a).to_dict()}\n test : {summ(b).to_dict() if len(b) else 'no trades'}\n test baseline (all signals): {summ(te).to_dict()}")
# blocked 5-fold by trading-day order, pooled out-of-sample
days = np.array(sorted(d.day.unique())); folds = np.array_split(days, 5); oos = []; rules = []
for k, fd in enumerate(folds):
    te = d[d.day.isin(fd)]; tr = d[~d.day.isin(fd)]; r = search(tr); rules.append(show(r)); oos.append(apply(te, r))
oos = pd.concat(oos); print("\n== BLOCKED 5-FOLD (rule re-learned without the fold; pooled out-of-sample) =="); [print(" fold", i + 1, rules[i]) for i in range(5)]
print(" OOS rules trades:", summ(oos).to_dict()); print(" all signals     :", summ(d).to_dict())
# null: same search, shuffled R labels, blocked 5-fold
null = []
for p in range(15):
    d2 = d.copy(); idx = rng.permutation(len(d2)); d2["r"] = d2.r.values[idx]; o = []
    for fd in folds:
        te = d2[d2.day.isin(fd)]; tr = d2[~d2.day.isin(fd)]; o.append(apply(te, search(tr)))
    o = pd.concat(o); null.append((len(o), o.r.mean()))
nn = pd.DataFrame(null, columns=["n", "meanR"]); print(" NULL (labels shuffled, 15 reps) OOS mean R: mean %.3f, 95th pct %.3f, max %.3f; avg trades %d" % (nn.meanR.mean(), nn.meanR.quantile(.95), nn.meanR.max(), nn.n.mean()))
# full-sample rule
full = search(d); a = apply(d, full); print("\n== RULE ON ALL 2026 DATA (in-sample, optimistic) ==\n", show(full), "\n", summ(a).to_dict())
print(a.groupby(["u", "dir"]).apply(summ)); print("by month:"); print(a.groupby("month").apply(summ))
d.to_csv("results/s9_signals_2026.csv", index=False)
