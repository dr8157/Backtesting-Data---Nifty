"""S7: expiry-day break of the day high / low between 12:00 and 13:00 (spot). What happens next?
usage: python3 backtest/s7_break.py [NIFTY|SENSEX|BANKNIFTY] [year]
Event = first 1-min bar in [12:00, 13:00) whose low is below the lowest low since 09:15 (day-low break) / whose high is above the highest high (day-high break).
Reference price = close of the breaking bar. Outcomes measured to 15:00 and to the close (last bar 15:29)."""
import csv, datetime as dt, math, os, sys, collections
U = (sys.argv[1] if len(sys.argv) > 1 else "NIFTY").upper(); YEAR = int(sys.argv[2]) if len(sys.argv) > 2 else 2026
EXP_DOW = {"NIFTY": 1, "SENSEX": 3}          # 2026 weekly expiry weekday: Tuesday / Thursday (shifted to the previous trading day on holidays)
D = f"data/hist/{U}_1m.csv"


def load():
    days = collections.defaultdict(list)
    for r in csv.DictReader(open(D)):
        t = r["ts"]; d, hm = t[:10], t[11:16]
        if "09:15" <= hm <= "15:29": days[d].append((hm, float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])))
    return {d: b for d, b in days.items() if len(b) > 300}


def expiry_days(days):
    ds = sorted(d for d in days if d.startswith(str(YEAR))); out = []
    if YEAR == 2025 and U in EXP_DOW:                              # 2025 expiry weekday changed mid-year: use the 0DTE days the option-chain download was built from
        return sorted({f.split("_")[0] for f in os.listdir(f"data/chain/{U}") if f.startswith("2025")} & set(ds))
    if U == "BANKNIFTY":                                         # monthly, last Tuesday of the month (previous trading day if holiday)
        by = collections.defaultdict(list)
        for d in ds: by[d[:7]].append(d)
        for m, l in by.items():
            tues = [d for d in l if dt.date.fromisoformat(d).weekday() == 1]
            if tues: out.append(tues[-1])
        return out
    dow = EXP_DOW[U]; wk = collections.defaultdict(list)
    for d in ds: x = dt.date.fromisoformat(d); wk[(x.isocalendar()[0], x.isocalendar()[1])].append(d)
    for k, l in sorted(wk.items()):
        c = [d for d in l if dt.date.fromisoformat(d).weekday() <= dow]
        if c and dt.date.fromisoformat(max(c)).weekday() == dow: out.append(max(c))       # the expiry weekday traded
        elif c: out.append(max(c))                                                        # holiday: previous trading day
    return out


def wilson(k, n, z=1.96):
    if n == 0: return (0, 0)
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); a = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)); return ((c - a) / d, (c + a) / d)


def events(bars):
    """first high-break and first low-break in 12:00-12:59; returns list of dict"""
    out = []; hi = lo = None; got = set()
    for i, (hm, o, h, l, c) in enumerate(bars):
        if i == 0: hi, lo = h, l; continue
        if "12:00" <= hm < "13:00":
            if l < lo and "low" not in got: got.add("low"); out.append(dict(side="low", i=i, hm=hm, level=lo, entry=c))
            if h > hi and "high" not in got: got.add("high"); out.append(dict(side="high", i=i, hm=hm, level=hi, entry=c))
        hi, lo = max(hi, h), min(lo, l)
    return out


def measure(bars, ev):
    i, e, side = ev["i"], ev["entry"], ev["side"]; after = bars[i + 1:]
    if not after: return None
    c15 = next((b[4] for b in after if b[0] >= "15:00"), after[-1][4]); close = after[-1][4]
    p15 = [b for b in after if b[0] <= "15:00"] or after
    up = max(b[2] for b in p15) - e; dn = e - min(b[3] for b in p15)        # excursions to 15:00 (points)
    # first passage +/-0.20%
    tgt = e * 0.002; first = "none"
    for b in after:
        if b[0] > "15:00": break
        u, d = b[2] - e >= tgt, e - b[3] >= tgt
        if u and d: first = "both"; break
        if u: first = "up"; break
        if d: first = "down"; break
    return dict(ev, c15=c15, close=close, mfe_up=up, mfe_dn=dn, first=first, ret15=(c15 / e - 1) * 100, retc=(close / e - 1) * 100)


def main():
    days = load(); exp = expiry_days(days); rows = []
    for d in exp:
        for ev in events(days[d]):
            m = measure(days[d], ev)
            if m: m["day"] = d; rows.append(m)
    print(f"\n=== {U} {YEAR}: {len(exp)} expiry days: {exp[0]} .. {exp[-1]}")
    for side in ("low", "high"):
        R = [r for r in rows if r["side"] == side]; n = len(R); nm = {"low": "DAY-LOW break", "high": "DAY-HIGH break"}[side]
        print(f"\n{nm} between 12:00 and 13:00: {n} of {len(exp)} expiry days ({100 * n / max(1, len(exp)):.0f}%)")
        if not n: continue
        rev = "up" if side == "low" else "down"; cont = "down" if side == "low" else "up"
        sg = 1 if side == "high" else -1                      # return in the direction of the break
        def share(f):
            k = sum(1 for r in R if f(r)); lo_, hi_ = wilson(k, n); return f"{100 * k / n:4.0f}%  ({k}/{n}, 95% range {100 * lo_:.0f}-{100 * hi_:.0f}%)"
        up_c = lambda r: r["close"] > r["entry"]; dn_c = lambda r: r["close"] < r["entry"]
        reversed_c = up_c if side == "low" else dn_c; cont_c = dn_c if side == "low" else up_c
        print(f"  closes (15:29) beyond the break price in the break direction : {share(cont_c)}")
        print(f"  closes (15:29) BACK the other way (reversal)                  : {share(reversed_c)}")
        back = (lambda r: r["close"] > r["level"]) if side == "low" else (lambda r: r["close"] < r["level"])
        print(f"  closes back inside the OLD day {'low' if side == 'low' else 'high'} (false break)            : {share(back)}")
        rev15 = (lambda r: r["c15"] > r["entry"]) if side == "low" else (lambda r: r["c15"] < r["entry"])
        print(f"  at 15:00 reversed vs break price                              : {share(rev15)}")
        print(f"  avg move to 15:00 in break direction: {sg * sum(r['ret15'] for r in R) / n:+.3f}%   to close: {sg * sum(r['retc'] for r in R) / n:+.3f}%   (median to close {sg * sorted(r['retc'] for r in R)[n // 2]:+.3f}%)")
        fr = collections.Counter(r["first"] for r in R)
        print(f"  first +-0.20% move after the break (to 15:00): reversal-way first {fr[rev]}, break-way first {fr[cont]}, both {fr['both']}, neither {fr['none']}")
        for lab, f in (("12:00-12:30", lambda r: r["hm"] < "12:30"), ("12:30-13:00", lambda r: r["hm"] >= "12:30")):
            Rs = [r for r in R if f(r)]; k = sum(1 for r in Rs if (reversed_c(r))) if Rs else 0
            if Rs: print(f"    break in {lab}: n={len(Rs):2d}, closed in reversal direction {100 * k / len(Rs):3.0f}%")
    with open(f"results/s7_events_{U}_{YEAR}.csv", "w") as f:
        w = csv.writer(f); w.writerow(["day", "side", "time", "level", "entry", "c15", "close", "ret15_pct", "retc_pct", "first_020"])
        for r in rows: w.writerow([r["day"], r["side"], r["hm"], r["level"], r["entry"], r["c15"], r["close"], round(r["ret15"], 3), round(r["retc"], 3), r["first"]])


main()
