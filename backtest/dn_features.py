#!/usr/bin/env python3
"""Day-level volatility / gamma features known at 10:00 on expiry day, for Sensex or Nifty (env DN_U).  -> results/dn_feat_{U}.csv
VIX (level, change, 60-day rank), ATM straddle IV and IV of the sold strikes (Black-Scholes, r=6.5%), realized vol, IV/RV, strangle gamma (Rs per 1% move),
OI-weighted gamma imbalance (call-heavy vs put-heavy), pin strength, put/call OI ratio, gap, 30-minute move."""
import os, sys, glob, math
import numpy as np, pandas as pd
U = os.environ.get("DN_U", "SENSEX"); os.environ["DN_U"] = U; sys.path.insert(0, "backtest")
import dn_sensex as dn
R = 0.065; LOT = dn.LOT; T10 = 5.5 / (24 * 365)
N = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))
def bs(S, K, T, sig, cp):
    d1 = (math.log(S / K) + (R + 0.5 * sig * sig) * T) / (sig * math.sqrt(T)); d2 = d1 - sig * math.sqrt(T)
    return S * N(d1) - K * math.exp(-R * T) * N(d2) if cp == "CE" else K * math.exp(-R * T) * N(-d2) - S * N(-d1)
def iv(S, K, T, px, cp):
    intrinsic = max(S - K, 0) if cp == "CE" else max(K - S, 0)
    if px <= intrinsic + 0.05: return np.nan
    lo, hi = 0.01, 3.0
    for _ in range(50):
        mid = (lo + hi) / 2
        if bs(S, K, T, mid, cp) > px: hi = mid
        else: lo = mid
    return (lo + hi) / 2
def gamma(S, K, T, sig):
    d1 = (math.log(S / K) + (R + 0.5 * sig * sig) * T) / (sig * math.sqrt(T)); return math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi) / (S * sig * math.sqrt(T))
idx = pd.read_csv(f"data/hist/{U}_1m.csv", parse_dates=["ts"]).dropna(subset=["close"]); idx["day"] = idx.ts.dt.normalize(); idx["hm"] = idx.ts.dt.strftime("%H:%M")
vix = pd.read_csv("data/hist/VIX_1m.csv", parse_dates=["ts"]).dropna(subset=["close"]); vix["day"] = vix.ts.dt.normalize(); vix["hm"] = vix.ts.dt.strftime("%H:%M")
vd = vix[vix.hm == "10:00"].set_index("day").close; vc = vix.groupby("day").close.last(); days_all = sorted(idx.day.unique())
dclose = idx.groupby("day").close.last(); dhigh = idx.groupby("day").high.max(); dlow = idx.groupby("day").low.min()
meta = pd.read_csv(f"data/opt/{U}_meta.csv", parse_dates=["day", "expiry"]); meta["dte"] = (meta.expiry - meta.day).dt.days; rows = []
for r in meta[meta.dte == 0].itertuples():
    day = r.day
    if not glob.glob(f"data/chain/{U}/{day:%Y-%m-%d}_*"): continue
    ch = dn.load_day(day)
    if not ch["CE"] or not ch["PE"]: continue
    g = idx[idx.day == day]; s10 = g[g.hm == "10:00"]
    if s10.empty: continue
    S = float(s10.close.iloc[0]); o = float(g[g.hm == "09:15"].open.iloc[0]); t10 = dn.IDX[[t.strftime("%H:%M") for t in dn.IDX].index("10:00")]
    prev = [d for d in days_all if d < day]; pc = float(dclose[prev[-1]]) if prev else np.nan
    f = dict(day=day, spot=S, move30=abs(S / o - 1) * 100, gap=(o / pc - 1) * 100)
    first = g[(g.hm >= "09:15") & (g.hm <= "10:00")].close.values; lr = np.diff(np.log(first)); f["rv45"] = float(np.std(lr) * math.sqrt(375 * 252)) if len(lr) > 5 else np.nan
    f["prev_range"] = float((dhigh[prev[-1]] - dlow[prev[-1]]) / pc * 100) if prev else np.nan
    f["rv5d"] = float(np.mean([abs(dclose[prev[-k]] / dclose[prev[-k - 1]] - 1) for k in range(1, 6)]) * 100) if len(prev) > 7 else np.nan
    v = float(vd.get(day, np.nan)); pv = [d for d in vc.index if d < day]; f["vix10"] = v; f["vix_prev"] = float(vc[pv[-1]]) if pv else np.nan
    f["vix_chg"] = (v / f["vix_prev"] - 1) * 100 if pv else np.nan; hist = [float(vd.get(d, np.nan)) for d in pv[-60:]]; hist = [x for x in hist if x == x]
    f["vix_rank"] = float(np.mean([x < v for x in hist])) * 100 if len(hist) > 20 else np.nan
    # chain snapshot at 10:00
    snap = {}
    for sd in ("CE", "PE"):
        for k, df in ch[sd].items():
            w = df.close.loc[:t10].tail(3).dropna()
            if not len(w): continue
            oi = df.oi.loc[:t10].dropna(); snap[(sd, k)] = (float(w.iloc[-1]), float(oi.iloc[-1]) if len(oi) else np.nan)
    ks = sorted({k for (_, k) in snap}); atmk = min(ks, key=lambda k: abs(k - S))
    ce, pe = snap.get(("CE", atmk)), snap.get(("PE", atmk))
    f["atm_strike"] = atmk; f["straddle"] = (ce[0] + pe[0]) if ce and pe else np.nan
    f["atm_iv"] = (iv(S, atmk, T10, ce[0], "CE") + iv(S, atmk, T10, pe[0], "PE")) / 2 * 100 if ce and pe else np.nan
    f["straddle_pct"] = f["straddle"] / S * 100
    f["iv_rv"] = f["atm_iv"] / (f["rv45"] * 100) if f["rv45"] == f["rv45"] and f["rv45"] > 0 else np.nan
    f["atm_iv_vs_vix"] = f["atm_iv"] / v if v == v else np.nan
    pc_, pp_ = dn.pick_band(ch, "CE", t10, 47.5 if U == "SENSEX" else 16), dn.pick_band(ch, "PE", t10, 47.5 if U == "SENSEX" else 16)
    if pc_ and pp_:
        ic, ip = iv(S, pc_[0], T10, pc_[1], "CE"), iv(S, pp_[0], T10, pp_[1], "PE"); f["iv_call"], f["iv_put"] = ic * 100, ip * 100; f["skew"] = ip / ic if ic == ic and ic > 0 else np.nan
        gc, gp = gamma(S, pc_[0], T10, ic), gamma(S, pp_[0], T10, ip) if ip == ip else np.nan
        qty = LOT * 1; f["short_gamma_inr_1pct"] = (gc + gp) * S * S * 0.01 * qty; f["wing_dist_pct"] = (pc_[0] - pp_[0]) / S * 100; f["call_k"], f["put_k"] = pc_[0], pp_[0]
    # OI weighted gamma
    gex_c = gex_p = oic = oip = 0.0; wall = (0, None); near = 0.0; tot = 0.0
    for (sd, k), (px, oi) in snap.items():
        if oi != oi or oi <= 0: continue
        sg = iv(S, k, T10, px, sd)
        if sg != sg: continue
        gg = gamma(S, k, T10, sg) * oi * S * S * 0.01
        if sd == "CE": gex_c += gg; oic += oi
        else: gex_p += gg; oip += oi
        tot += gg; near += gg if abs(k - S) / S <= 0.01 else 0.0
        if gg > wall[0]: wall = (gg, k)
    f["gex_imb"] = (gex_c - gex_p) / (gex_c + gex_p) if gex_c + gex_p > 0 else np.nan; f["gex_total"] = tot; f["pin_share"] = near / tot if tot > 0 else np.nan
    f["wall_dist_pct"] = abs(wall[1] - S) / S * 100 if wall[1] else np.nan; f["pcr_oi"] = oip / oic if oic > 0 else np.nan
    rows.append(f)
d = pd.DataFrame(rows); d.to_csv(f"results/dn_feat_{U}.csv", index=False); print(U, len(d)); print(d.describe().T[["count", "mean", "min", "max"]].round(2).to_string())
