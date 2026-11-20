#!/usr/bin/env python3
"""
One-shot study: pull Nifty expiry-day data from Groww, test the 3:00-3:30pm averaging idea, write a SHORT results.md.

Run on the IP-whitelisted VPS (stdlib only):
    export GROWW_TOKEN='<fresh access token>'
    python3 fetch/run_study.py --smoke                       # 1 expiry, checks everything end to end
    python3 fetch/run_study.py --from-date 2025-09-01 --to-date 2026-11-19
    ./fetch/push_results.sh                                  # pushes results/results.md only (no raw data)

Raw API responses are cached in cache/ (git-ignored) so reruns are fast and resumable.

What it tests (all on the last 30 minutes, 15:00-15:30, of each expiry day):
  T1  How well the running average / spot predicts the final 30-min average at 15:10/15:15/15:20/15:25.
  T1b The trader's claim: if running avg < strike, how often does that CE really finish worthless?
  T2  Selling-strategy P&L after full costs, under two settlement rules:
        OLD = settle at the 15:29 index close (what really happened historically - tradable P&L)
        NEW = hypothetical settle at the 15:00-15:30 average (rule from 7 Dec 2026 - NOT what these
              options were priced for, so this is an upper bound on the averaging effect)
"""
import argparse, json, math, os, re, statistics as st, sys, datetime as dt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_groww as fg  # reuses api() with retries / 401 / 403 handling

CHECKPOINTS = [10, 15, 20, 25]          # minutes into the 15:00-15:30 window
LOT = 65


# ---------------------------------------------------------------- data
def cached(key, fn):
    path = f"cache/{key}.json"
    if os.path.exists(path):
        return json.load(open(path))
    val = fn()
    os.makedirs("cache", exist_ok=True)
    json.dump(val, open(path, "w"))
    return val


def window_candles(symbol, segment, day):
    def go():
        p = fg.api("candles", {"exchange": "NSE", "segment": segment, "groww_symbol": symbol,
                               "start_time": f"{day} 14:50:00", "end_time": f"{day} 15:30:00",
                               "candle_interval": "1minute"})
        return p.get("candles", [])
    return cached(f"{symbol}_{day}", go)


def closes(rows):
    """{'HH:MM': close}"""
    return {r[0][11:16]: r[4] for r in rows}


def load_day(day, strikes_each_side=6):
    idx = closes(window_candles("NSE-NIFTY", "CASH", day))
    if "14:59" not in idx and "15:00" not in idx:
        return None
    spot0 = idx.get("14:59", idx.get("15:00"))
    atm = int(round(spot0 / 50.0) * 50)
    lo, hi = atm - strikes_each_side * 50, atm + strikes_each_side * 50

    def go():
        return fg.api("contracts", {"exchange": "NSE", "underlying_symbol": "NIFTY",
                                    "expiry_date": day}).get("contracts", [])
    contracts = cached(f"contracts_{day}", go)
    opts = {}
    for c in contracts:
        m = re.match(r"NSE-NIFTY-\d{2}[A-Za-z]{3}\d{2}-(\d+)-(CE|PE)$", c)
        if m and lo <= int(m.group(1)) <= hi:
            opts[(int(m.group(1)), m.group(2))] = closes(window_candles(c, "FNO", day))
    return {"idx": idx, "opts": opts}


# ---------------------------------------------------------------- helpers
def minute(i):  # i-th minute of the window -> 'HH:MM'
    return f"15:{i:02d}"


def filled_index(idx):
    """30 closes for bars 15:00..15:29, forward-filled; None if too many holes."""
    out, last, holes = [], idx.get("14:59"), 0
    for i in range(30):
        v = idx.get(minute(i))
        if v is None:
            holes += 1; v = last
        if v is None:
            return None
        out.append(v); last = v
    return out if holes <= 3 else None


def last_price(series, c):
    """last traded close at or before bar c-1, no older than 2 bars"""
    for back in range(0, 3):
        i = c - 1 - back
        v = series.get(minute(i)) if i >= 0 else None
        if v is not None:
            return v
    return None


def cost_pts(legs):
    """Round-trip-free (hold to expiry) cost in index points per lot. legs = [(side, premium, intrinsic_at_settle)]"""
    rupees = 0.0
    for side, prem, intr in legs:
        brk = 20.0
        if side == "S":
            exch = 0.0003503 * prem * LOT
            stt = 0.0015 * prem * LOT
            rupees += brk + exch + stt + 0.18 * (brk + exch)
        else:  # long wing, bought at open, may be exercised
            exch = 0.0003503 * prem * LOT
            stamp = 0.00003 * prem * LOT
            stt = 0.0015 * intr * LOT          # STT on exercised ITM value
            rupees += brk + exch + stamp + stt + 0.18 * (brk + exch)
    return rupees / LOT


def intrinsic(K, typ, settle):
    return max(settle - K, 0.0) if typ == "CE" else max(K - settle, 0.0)


def build_legs(variant, c, spot, known_avg, opts):
    """returns list of (side, strike, type, price) or None if prices missing"""
    K = int(round(spot / 50.0) * 50)
    ce_side = known_avg < K                       # running avg below strike -> sell the CE, else the PE
    if variant == "V1 naked sell @ATM, side by avg":
        spec = [("S", K, "CE" if ce_side else "PE")]
    elif variant == "V2 same + 100pt long wing":
        spec = [("S", K, "CE" if ce_side else "PE"),
                ("B", K + 100 if ce_side else K - 100, "CE" if ce_side else "PE")]
    elif variant == "V3 naked sell 1 strike OTM":
        spec = [("S", K + 50 if ce_side else K - 50, "CE" if ce_side else "PE")]
    elif variant == "V4 naked short ATM straddle":
        spec = [("S", K, "CE"), ("S", K, "PE")]
    else:
        raise ValueError(variant)
    legs = []
    for side, k, t in spec:
        series = opts.get((k, t))
        p = last_price(series, c) if series else None
        if p is None:
            return None
        legs.append((side, k, t, p))
    return legs


VARIANTS = ["V1 naked sell @ATM, side by avg", "V2 same + 100pt long wing",
            "V3 naked sell 1 strike OTM", "V4 naked short ATM straddle"]


def pnl(legs, settle, slip):
    total, cl = 0.0, []
    for side, k, t, p in legs:
        intr = intrinsic(k, t, settle)
        if side == "S":
            fill = max(p - slip, 0.05)
            total += fill - intr
            cl.append(("S", fill, intr))
        else:
            fill = p + slip
            total += intr - fill
            cl.append(("B", fill, intr))
    return total - cost_pts(cl)


# ---------------------------------------------------------------- stats
def stats(xs):
    n = len(xs)
    if n == 0:
        return None
    m = sum(xs) / n
    sd = st.pstdev(xs) if n > 1 else 0.0
    t = (m / (sd / math.sqrt(n))) if sd > 0 and n > 1 else 0.0
    return n, m, 100.0 * sum(1 for x in xs if x > 0) / n, min(xs), t


def pctl(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else float("nan")


def md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    out += ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]
    return "\n".join(out)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-date", default="2025-09-01")
    ap.add_argument("--to-date", default=(dt.date.today() - dt.timedelta(days=1)).isoformat())
    ap.add_argument("--slip", type=float, default=0.5, help="adverse points per fill, main case")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--out", default="results/results.md")
    a = ap.parse_args()
    if not fg.TOKEN:
        sys.exit("Set GROWW_TOKEN first.")
    d0, d1 = dt.date.fromisoformat(a.from_date), dt.date.fromisoformat(a.to_date)

    expiries = []
    for y, m in fg.month_iter(d0, d1):
        expiries += fg.api("expiries", {"exchange": "NSE", "underlying_symbol": "NIFTY",
                                        "year": y, "month": m}).get("expiries", [])
    expiries = sorted({e for e in expiries if d0 <= dt.date.fromisoformat(e) <= d1})
    if a.smoke:
        expiries = expiries[:1]
    print(f"{len(expiries)} expiries")

    t1 = {c: {"proj": [], "spot": [], "old": [], "hit_avg": [], "hit_old": []} for c in CHECKPOINTS}
    res = {}   # (variant, c, regime, slip) -> [pnl]
    used, skipped = 0, 0
    for n_e, e in enumerate(expiries, 1):
        try:
            d = load_day(e)
        except RuntimeError as err:
            print(e, "failed:", err); skipped += 1; continue
        if not d:
            skipped += 1; print(e, "no data"); continue
        bars = filled_index(d["idx"])
        if not bars:
            skipped += 1; print(e, "index holes"); continue
        used += 1
        avg_final, old_settle = sum(bars) / 30.0, bars[29]
        for c in CHECKPOINTS:
            known = bars[:c]
            spot = known[-1]
            known_avg = sum(known) / c
            proj = (sum(known) + spot * (30 - c)) / 30.0
            t1[c]["proj"].append(abs(avg_final - proj))
            t1[c]["spot"].append(abs(avg_final - spot))
            t1[c]["old"].append(abs(old_settle - spot))
            K = int(round(spot / 50.0) * 50)
            if known_avg < K:                                   # trader's claim: CE should die
                t1[c]["hit_avg"].append(1 if avg_final <= K else 0)
                t1[c]["hit_old"].append(1 if old_settle <= K else 0)
            for v in VARIANTS:
                legs = build_legs(v, c, spot, known_avg, d["opts"])
                if not legs:
                    continue
                for slip in (a.slip, 1.5):
                    res.setdefault((v, c, "OLD", slip), []).append(pnl(legs, old_settle, slip))
                    res.setdefault((v, c, "NEW", slip), []).append(pnl(legs, avg_final, slip))
        if n_e % 10 == 0:
            print(f"  {n_e}/{len(expiries)} done")

    # ---------- report
    L = [f"# Results: 3:00-3:30pm averaging study (Nifty expiry days {a.from_date} to {a.to_date})",
         f"Expiry days used: {used}, skipped (no/partial data): {skipped}. Costs: STT 0.15% on premium sold, brokerage Rs20/order, "
         f"exchange fee, GST, stamp; lot {LOT}; hold to expiry. Main slippage {a.slip} pt per fill, stress 1.5 pt.\n",
         "## T1  Is the final 30-min average predictable? (points)",
         md_table(["minutes elapsed", "days", "mean abs err: final avg vs projected", "p90",
                   "mean abs gap: final avg vs spot", "mean abs gap: old close vs spot"],
                  [[c, len(t1[c]["proj"]), f"{sum(t1[c]['proj'])/max(1,len(t1[c]['proj'])):.1f}",
                    f"{pctl(t1[c]['proj'], .9):.1f}", f"{sum(t1[c]['spot'])/max(1,len(t1[c]['spot'])):.1f}",
                    f"{sum(t1[c]['old'])/max(1,len(t1[c]['old'])):.1f}"] for c in CHECKPOINTS]),
         "\nprojected = (sum of closes so far + spot x remaining minutes)/30.\n",
         "## T1b  Claim check: running avg below the ATM strike -> does that CE finish worthless?",
         md_table(["minutes elapsed", "cases", "CE worthless (avg-settle)", "CE worthless (old close-settle)"],
                  [[c, len(t1[c]['hit_avg']),
                    f"{100*sum(t1[c]['hit_avg'])/max(1,len(t1[c]['hit_avg'])):.0f}%",
                    f"{100*sum(t1[c]['hit_old'])/max(1,len(t1[c]['hit_old'])):.0f}%"] for c in CHECKPOINTS]),
         ""]

    # ---------- verdict (kill rules), shown first
    def verdict(v):
        why, ok = [], True
        for c in (15, 20, 25):
            sx = stats(res.get((v, c, "OLD", a.slip), []))
            if not sx or sx[1] <= 0 or sx[4] < 2:
                ok = False; why.append(f"15:{c:02d} fails mean>0/t>=2")
        sx = stats(res.get((v, 20, "OLD", a.slip), []))
        sy = stats(res.get((v, 20, "NEW", a.slip), []))
        if not ok and sy and sy[1] > 0 and sy[4] >= 2:
            why.append("edge only in hypothetical avg-settle -> market reprices")
        xs = res.get((v, 20, "OLD", a.slip), [])
        wins = [x for x in xs if x > 0]
        if v in (VARIANTS[0], VARIANTS[2], VARIANTS[3]) and wins and xs:
            aw = sum(wins) / len(wins)
            if min(xs) < -20 * aw:
                ok = False; why.append(f"tail fail: worst {min(xs):.0f} pts < -20x avg win {aw:.1f}")
        return ok, "; ".join(why) or "passes all kill rules (still only a proxy)"
    ranked = sorted(VARIANTS, key=lambda v: -(stats(res.get((v, 20, "OLD", a.slip), [])) or (0, -9e9))[1])
    vrows, any_ok = [], False
    for v in ranked:
        ok, why = verdict(v); any_ok |= ok
        sx = stats(res.get((v, 20, "OLD", a.slip), []))
        vrows.append([v, "PASS" if ok else "KILL", f"{sx[1]*LOT:+.0f}" if sx else "n/a", why])
    L[2:2] = ["## VERDICT (real settlement, kill rules from the spec)",
              ("At least one variant survives the kill rules; treat as a hypothesis only."
               if any_ok else "NO EDGE after costs: every variant is killed."),
              md_table(["variant (ranked by avg net Rs/lot @15:20, real settle)", "result", "Rs/lot", "reason"], vrows),
              "Caveat: the averaging rule starts 7 Dec 2026 and has no history. Everything above is a proxy; "
              "the real test is the first expiries after 7 Dec.\n"]

    def table(regime, slip, only=None):
        rows = []
        for v in VARIANTS:
            for c in CHECKPOINTS:
                if only and c not in only:
                    continue
                s = stats(res.get((v, c, regime, slip), []))
                if s:
                    n, m, w, worst, t = s
                    rows.append([v, f"15:{c:02d}", n, f"{m:+.2f}", f"{m*LOT:+.0f}", f"{w:.0f}%", f"{worst:.1f}", f"{t:+.1f}"])
        return md_table(["variant", "entry", "trades", "avg net pts", "avg net Rs/lot", "win%", "worst pts", "t-stat"], rows)

    L += ["## T2a  REAL P&L: settlement at the 15:29 index close (the rule in force until 6 Dec 2026)",
          table("OLD", a.slip), "",
          "## T2b  HYPOTHETICAL: same trades if they had settled on the 15:00-15:30 average",
          "(upper bound: these options were priced for the old rule, so the market will reprice after 7 Dec)",
          table("NEW", a.slip), "",
          f"## T2c  Stress: slippage 1.5 pt per fill, hypothetical average settlement",
          table("NEW", 1.5), "",
          "## How to read",
          "- T2a is the only P&L you could actually have made. Positive and |t|>2 across neighbouring entry times = candidate edge; otherwise no edge.",
          "- T2b minus T2a = how much averaging shrinks payoffs. If the market reprices fully after 7 Dec, T2b edge disappears; "
          "the real test starts with the first post-7-Dec expiries.",
          "- Small n or t < 2 means noise. Worst-day column shows the tail you carry on naked shorts."]
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    open(a.out, "w").write("\n".join(L) + "\n")
    print("\n".join(L))
    print(f"\nwritten {a.out}")


if __name__ == "__main__":
    main()
