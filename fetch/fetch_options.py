#!/usr/bin/env python3
"""
Pull 1-minute ATM option candles (nearest weekly expiry, every trading day) from the Groww historical API.

Run on the IP-whitelisted VPS (stdlib only):
    export GROWW_TOKEN='<fresh access token>'
    python3 fetch/fetch_options.py --underlying SENSEX --exchange BSE --smoke
    python3 fetch/fetch_options.py --underlying SENSEX --exchange BSE --from-date 2026-01-01 --to-date 2026-10-31
    python3 fetch/fetch_options.py --underlying NIFTY  --exchange NSE --strike-step 50 ...

Per trading day D:
  expiry = first weekly expiry >= D          (so DTE 0 = expiry day itself)
  ATM    = round(index open at 09:15 / step) * step   (known at 09:15; strategy entries start >= 09:30)
  legs   = CE/PE at ATM + k*step for each --offsets k   (default 0 = ATM only)
Output (resumable):
    data/opt/<U>_expiries.csv
    data/opt/<U>_meta.csv                      day, expiry, spot_open, atm
    data/opt/<U>_1m/<day>_<leg>.csv            leg like CE0, PE0, CE+1, PE-1 ; cols ts,open,high,low,close,volume,oi
"""
import argparse, csv, os, re, sys, datetime as dt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_groww as fg


def day_candles(X, segment, sym, day):
    return fg.api("candles", {"exchange": X, "segment": segment, "groww_symbol": sym,
                              "start_time": f"{day} 09:15:00", "end_time": f"{day} 15:30:00",
                              "candle_interval": "1minute"}).get("candles", [])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--underlying", default="SENSEX")
    ap.add_argument("--exchange", default="BSE")
    ap.add_argument("--strike-step", type=int, default=100, help="Sensex 100, Nifty 50")
    ap.add_argument("--offsets", type=int, nargs="+", default=[0])
    ap.add_argument("--from-date", default="2026-01-01")
    ap.add_argument("--to-date", default="2026-10-31")
    ap.add_argument("--out", default="data/opt")
    ap.add_argument("--otm-only", action="store_true", help="only OTM legs: CE above ATM, PE below ATM")
    ap.add_argument("--smoke", action="store_true", help="print contract naming, fetch 2 days only")
    a = ap.parse_args()
    fg.TOKEN = os.environ.get("GROWW_TOKEN", "")
    if not fg.TOKEN:
        sys.exit("Set GROWW_TOKEN first (export GROWW_TOKEN='...').")
    U, X = a.underlying, a.exchange
    d0, d1 = dt.date.fromisoformat(a.from_date), dt.date.fromisoformat(a.to_date)

    end_ext = d1.replace(day=1) + dt.timedelta(days=40)
    expiries = []
    for y, m in fg.month_iter(d0, end_ext):
        expiries += fg.api("expiries", {"exchange": X, "underlying_symbol": U, "year": y, "month": m}).get("expiries", [])
    expiries = {dt.date.fromisoformat(e) for e in expiries}
    prev = f"{a.out}/{U}_expiries.csv"
    if os.path.exists(prev):  # merge with earlier runs so different date ranges accumulate
        expiries |= {dt.date.fromisoformat(r["expiry"]) for r in csv.DictReader(open(prev))}
    expiries = sorted(expiries)
    os.makedirs(f"{a.out}/{U}_1m", exist_ok=True)
    with open(f"{a.out}/{U}_expiries.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["expiry", "weekday"])
        for e in expiries:
            w.writerow([e.isoformat(), e.strftime("%a")])
    print(f"{len(expiries)} expiries")

    contracts = {}  # expiry -> {(strike, CE/PE): symbol}
    def chain(e):
        if e not in contracts:
            raw = fg.api("contracts", {"exchange": X, "underlying_symbol": U, "expiry_date": e.isoformat()}).get("contracts", [])
            d = {}
            for c in raw:
                m = re.search(r"-(\d+)-(CE|PE)$", c)
                if m:
                    d[(int(m.group(1)), m.group(2))] = c
            contracts[e] = d
            if a.smoke:
                print(e, len(d), "option contracts, sample:", list(d.values())[:2], "| raw sample:", raw[:2])
        return contracts[e]

    meta_path = f"{a.out}/{U}_meta.csv"
    meta = {}
    if os.path.exists(meta_path):
        meta = {r["day"]: r for r in csv.DictReader(open(meta_path))}
    n, day = 0, d0
    while day <= d1:
        ds = day.isoformat()
        if day.weekday() < 5:
            exp = next((e for e in expiries if e >= day), None)
            legs_needed = [(t, k) for t in ("CE", "PE") for k in a.offsets if not (a.otm_only and ((t == "CE" and k < 0) or (t == "PE" and k > 0)))]
            done = ds in meta and all(os.path.exists(f"{a.out}/{U}_1m/{ds}_{(t + format(k, '+d')) if k else t + '0'}.csv") for t, k in legs_needed)
            if exp and not done:
                idx = day_candles(X, "CASH", f"{X}-{U}", ds)
                if idx:  # holidays return nothing
                    spot = idx[0][1]
                    atm = int(round(spot / a.strike_step) * a.strike_step)
                    ch = chain(exp)
                    for t, k in legs_needed:
                        if True:
                            strike = atm + k * a.strike_step
                            # the contracts endpoint omits some listed strikes; the constructed symbol still returns candles
                            sym = ch.get((strike, t)) or f"{X}-{U}-{exp.strftime('%d%b%y')}-{strike}-{t}"
                            leg = f"{t}{k:+d}" if k else f"{t}0"
                            if not sym:
                                print(ds, "missing contract", atm + k * a.strike_step, t); continue
                            rows = day_candles(X, "FNO", sym, ds)
                            if rows:
                                with open(f"{a.out}/{U}_1m/{ds}_{leg}.csv", "w", newline="") as f:
                                    w = csv.writer(f); w.writerow(["ts", "open", "high", "low", "close", "volume", "oi"])
                                    w.writerows(rows)
                    meta[ds] = dict(day=ds, expiry=exp.isoformat(), spot_open=spot, atm=atm)
                    print(ds, "exp", exp, "ATM", atm)
                    n += 1
                    if a.smoke and n >= 2:
                        break
        day += dt.timedelta(days=1)
    with open(meta_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["day", "expiry", "spot_open", "atm"]); w.writeheader()
        w.writerows(meta[k] for k in sorted(meta))
    print("done")


if __name__ == "__main__":
    main()
