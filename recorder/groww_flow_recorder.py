#!/usr/bin/env python3
"""Groww order-flow recorder (read-only).  Logs live QUOTES (order-book depth, total buy/sell quantity, OI, volume, IV) for the Nifty future and
the ATM-region weekly options through the trading day, so the 'selling pressure' question can be tested on real order-book data later.

SAFE BY DESIGN: it only does GET requests; it never places or cancels an order; it never mints or deletes a login token (it re-uses the token the risk guard
saved in its state folder, read-only); and it caps its own request rate at --rate-per-min (default 100/min) so the shared Groww 'Live Data' limit
(10/s, 300/min for Quote+LTP+OHLC together) leaves room for the risk guard.

Output   data/flow/<YYYY-MM-DD>/<symbol>.csv  (one row per snapshot, depth flattened to 5 levels per side), _first_<symbol>.json (first raw reply, to verify
         field names), chain_<underlying>.jsonl (optional option-chain snapshots), data/flow/health.json.  Finished days are gzip-compressed.
Run      python3 -I groww_flow_recorder.py --out /opt/risk-recorder/data/flow          (systemd unit in recorder/groww-flow-recorder.service)
Test     python3 -I groww_flow_recorder.py --selftest
"""
import argparse, csv, datetime as dt, gzip, io, json, os, shutil, sys, time, urllib.error, urllib.parse, urllib.request

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
INSTR_URL = "https://growwapi-assets.groww.in/instruments/instrument.csv"
UND = {"NIFTY": dict(ex="NSE", step=50), "SENSEX": dict(ex="BSE", step=100)}
DEPTH = 5
COLS = ["ts", "sym", "ltp", "vol", "oi", "oi_day_chg", "tot_buy_qty", "tot_sell_qty", "bid", "bid_qty", "ask", "ask_qty", "last_qty", "last_trade_ms", "avg_px", "iv"] + \
       [f"{s}{i}{k}" for s in ("b", "s") for i in range(1, DEPTH + 1) for k in ("p", "q")]
def now(): return dt.datetime.now(IST)
def log(*a): print(now().strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


class Api:
    """GET-only Groww client. Token comes from the risk guard's token file (never minted/deleted here) or GROWW_TOKEN."""
    def __init__(self, base, token_file, rate_per_min):
        self.base, self.token_file, self.gap = base.rstrip("/"), token_file, 60.0 / max(1, rate_per_min)
        self.token, self.token_loaded, self.last = None, 0.0, 0.0
        self.calls = self.errors = self.limited = 0; self.pause_until = 0.0; self.last_ok = 0.0; self.last_err = ""
    def load_token(self, force=False):
        if not force and self.token and time.time() - self.token_loaded < 60: return True
        tok = os.environ.get("GROWW_TOKEN")
        if self.token_file and os.path.exists(self.token_file):
            try:
                d = json.load(open(self.token_file))
                if d.get("day") == now().strftime("%Y-%m-%d") and d.get("token"): tok = d["token"]
                elif not tok: self.last_err = "token file is from an earlier day (the risk guard has not refreshed it yet)"
            except Exception as e: self.last_err = f"token file unreadable: {e}"
        self.token_loaded = time.time()
        if tok and tok != self.token: log("token loaded"); self.token = tok
        return bool(self.token)
    def get(self, path, params):
        """returns payload or None (never raises on expected API trouble)"""
        if time.time() < self.pause_until: time.sleep(min(2, self.pause_until - time.time())); return None
        if not self.load_token(): time.sleep(5); return None
        wait = self.last + self.gap - time.time()
        if wait > 0: time.sleep(wait)
        self.last = time.time(); self.calls += 1
        req = urllib.request.Request(self.base + path + "?" + urllib.parse.urlencode(params), headers={"Authorization": "Bearer " + self.token, "Accept": "application/json", "X-API-VERSION": "1.0"})
        try:
            b = json.loads(urllib.request.urlopen(req, timeout=10).read()); self.last_ok = time.time()
            if b.get("status") != "SUCCESS": raise RuntimeError(str(b)[:150])
            return b.get("payload")
        except urllib.error.HTTPError as e:
            self.errors += 1; msg = e.read().decode()[:150]; self.last_err = f"HTTP {e.code} {path} {msg}"
            if e.code == 401: self.token = None; self.token_loaded = 0; self.load_token(force=True)       # guard may have refreshed the file; we never mint
            elif e.code == 429: self.limited += 1; self.pause_until = time.time() + 20; self.gap = min(self.gap * 1.5, 5.0); log("429 rate limited: pausing 20s, slowing down")
            elif e.code == 403: self.pause_until = time.time() + 30
            return None
        except Exception as e:
            self.errors += 1; self.last_err = f"{path} {e}"; return None


def load_instruments(path, und, today, step):
    """front future + nearest weekly option expiry for one underlying -> (fut_symbol, {(strike,type): symbol}, expiry)"""
    fut, opts = [], {}
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            if r.get("underlying_symbol") != und or r.get("segment") != "FNO" or r.get("exchange") != UND[und]["ex"]: continue
            try: exp = dt.date.fromisoformat(r["expiry_date"])
            except Exception: continue
            if exp < today: continue
            if r["instrument_type"] == "FUT": fut.append((exp, r["trading_symbol"]))
            elif r["instrument_type"] in ("CE", "PE"): opts.setdefault(exp, {})[(int(float(r["strike_price"])), r["instrument_type"])] = r["trading_symbol"]
    if not fut or not opts: raise RuntimeError(f"no instruments found for {und}")
    fut.sort(); oexp = min(opts); return fut[0][1], opts[oexp], oexp


class Out:
    def __init__(self, root): self.root, self.files, self.day = root, {}, None
    def folder(self, day): d = os.path.join(self.root, day); os.makedirs(d, exist_ok=True); return d
    def row(self, day, sym, vals):
        key = (day, sym)
        if key not in self.files:
            p = os.path.join(self.folder(day), sym + ".csv"); new = not os.path.exists(p); fh = open(p, "a", newline=""); w = csv.writer(fh)
            if new: w.writerow(COLS)
            self.files[key] = (fh, w)
        fh, w = self.files[key]; w.writerow(vals); fh.flush()
    def raw(self, day, name, text):
        p = os.path.join(self.folder(day), name)
        if not os.path.exists(p): open(p, "w").write(text)
    def line(self, day, name, text): open(os.path.join(self.folder(day), name), "a").write(text + "\n")
    def close_day(self, day):
        for (d, s), (fh, _) in list(self.files.items()):
            if d == day: fh.close(); del self.files[(d, s)]
        folder = os.path.join(self.root, day)
        for fn in os.listdir(folder) if os.path.isdir(folder) else []:
            if fn.endswith((".csv", ".jsonl")):
                with open(os.path.join(folder, fn), "rb") as a, gzip.open(os.path.join(folder, fn + ".gz"), "wb") as b: shutil.copyfileobj(a, b)
                os.remove(os.path.join(folder, fn))


def flat(sym, p):
    ts = now().isoformat(timespec="milliseconds"); dp = p.get("depth") or {}
    def lv(side):
        out = []; L = dp.get(side) or []
        for i in range(DEPTH): out += [L[i].get("price"), L[i].get("quantity")] if i < len(L) else ["", ""]
        return out
    g = p.get
    return [ts, sym, g("last_price"), g("volume"), g("open_interest"), g("oi_day_change"), g("total_buy_quantity"), g("total_sell_quantity"), g("bid_price"), g("bid_quantity"),
            g("offer_price"), g("offer_quantity"), g("last_trade_quantity"), g("last_trade_time"), g("average_price"), g("implied_volatility")] + lv("buy") + lv("sell")


def run_day(a, api, out, today_s):
    today = now().date(); tasks = {}; metas = {}
    instr = a.instruments_file or os.path.join(a.out, "_instrument.csv")
    if not a.instruments_file and not (os.path.exists(instr) and time.time() - os.path.getmtime(instr) < 20 * 3600):
        log("downloading instrument list"); urllib.request.urlretrieve(INSTR_URL, instr)
    for u in a.underlyings:
        fut, opts, oexp = load_instruments(instr, u, today, UND[u]["step"]); metas[u] = (fut, opts, oexp); log(u, "future", fut, "weekly expiry", oexp, len(opts), "option contracts")
    # holiday check: the future's last trade time must be today
    ex0 = UND[a.underlyings[0]]["ex"]; pl = None
    for _ in range(5):
        pl = api.get("/v1/live-data/quote", dict(exchange=ex0, segment="FNO", trading_symbol=metas[a.underlyings[0]][0]))
        if pl: break
        time.sleep(3)
    if not a.force_day and pl and pl.get("last_trade_time"):
        ltd = dt.datetime.fromtimestamp(float(pl["last_trade_time"]) / 1000, IST).date()
        if ltd < today and now().time() > dt.time(9, 25): log("no trades today (market holiday?): skipping the day"); return
    last_center = {}; due = {}; end = now().replace(hour=15, minute=31, second=0, microsecond=0) if not a.max_seconds else now() + dt.timedelta(seconds=a.max_seconds)
    last_health = 0; last_chain = {}
    def plan():
        for u in a.underlyings:
            fut, opts, oexp = metas[u]; spot = api.get("/v1/live-data/quote", dict(exchange=UND[u]["ex"], segment="CASH", trading_symbol=u)) or {}
            sp = spot.get("last_price")
            if not sp:
                f = api.get("/v1/live-data/quote", dict(exchange=UND[u]["ex"], segment="FNO", trading_symbol=fut)) or {}; sp = f.get("last_price")     # future is a fine centre
            if not sp: continue
            step = UND[u]["step"]; atm = int(round(float(sp) / step) * step)
            if last_center.get(u) == atm and u in due: continue
            last_center[u] = atm; due.setdefault(u, {})
            wanted = {fut: (u, "FUT", UND[u]["ex"], a.fut_every)}
            for k in range(-a.strikes, a.strikes + 1):
                every = a.atm_every if k == 0 else a.near_every if abs(k) == 1 else a.far_every
                for t in ("CE", "PE"):
                    s = opts.get((atm + k * step, t))
                    if s: wanted[s] = (u, t, UND[u]["ex"], every)
            for s, m in wanted.items():
                if s not in tasks: tasks[s] = m; due[u].setdefault(s, time.time())
    plan(); log("tracking", len(tasks), "instruments"); n = 0
    while now() < end:
        t = time.time()
        if t - last_health > 30:
            last_health = t; plan()
            json.dump(dict(time=now().isoformat(timespec="seconds"), day=today_s, calls=api.calls, errors=api.errors, rate_limited=api.limited, last_ok_age_s=round(t - api.last_ok) if api.last_ok else None,
                           last_error=api.last_err, instruments=len(tasks)), open(os.path.join(a.out, "health.json"), "w"))
        # chain snapshot (optional; endpoint path not yet verified against a live account -> disables itself after repeated failures)
        if a.chain and api.calls and not getattr(a, "_chain_dead", False):
            for u in a.underlyings:
                if t - last_chain.get(u, 0) >= a.chain_every:
                    last_chain[u] = t; pl = api.get(f"/v1/option-chain/exchange/{UND[u]['ex']}/underlying/{u}", dict(expiry_date=metas[u][2].isoformat()))
                    if pl: out.line(today_s, f"chain_{u}.jsonl", json.dumps(dict(ts=now().isoformat(timespec="seconds"), payload=pl))); a._chain_ok = True
                    else:
                        a._chain_fail = getattr(a, "_chain_fail", 0) + 1
                        if a._chain_fail >= 4 and not getattr(a, "_chain_ok", False): a._chain_dead = True; log("option-chain snapshots disabled (4 failures; endpoint path may differ): quotes continue")
        # next due instrument
        cand = [(due[u][s], s) for u in due for s in due[u] if s in tasks]
        if not cand: time.sleep(1); continue
        when, s = min(cand)
        if when > t: time.sleep(min(1.0, when - t)); continue
        u, typ, ex, every = tasks[s]; pl = api.get("/v1/live-data/quote", dict(exchange=ex, segment="FNO", trading_symbol=s)); due[u][s] = max(time.time(), when) + every
        if pl:
            out.raw(today_s, f"_first_{s}.json", json.dumps(pl, indent=1)); out.row(today_s, s, flat(s, pl)); n += 1
    log("day finished:", n, "snapshots"); out.close_day(today_s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="data/flow"); ap.add_argument("--base-url", default="https://api.groww.in")
    ap.add_argument("--token-file", default="/opt/risk-guard/state/token.live.json", help="the risk guard's saved token (read-only)")
    ap.add_argument("--underlyings", default="NIFTY"); ap.add_argument("--strikes", type=int, default=3, help="strikes each side of ATM")
    ap.add_argument("--rate-per-min", type=int, default=100, help="hard cap on API calls per minute (Groww allows 300/min for all live-data calls together)")
    ap.add_argument("--fut-every", type=float, default=3); ap.add_argument("--atm-every", type=float, default=6); ap.add_argument("--near-every", type=float, default=10); ap.add_argument("--far-every", type=float, default=30)
    ap.add_argument("--chain", action="store_true", default=True); ap.add_argument("--no-chain", dest="chain", action="store_false"); ap.add_argument("--chain-every", type=float, default=60)
    ap.add_argument("--instruments-file"); ap.add_argument("--max-seconds", type=float, help="test: run one session of this length now, ignoring market hours")
    ap.add_argument("--force-day", action="store_true"); ap.add_argument("--probe", action="store_true", help="2-3 live calls: print the raw quote for the future and the ATM call, to verify field names, then exit"); ap.add_argument("--selftest", action="store_true"); a = ap.parse_args(); a.underlyings = a.underlyings.split(",")
    if a.selftest: return selftest()
    os.makedirs(a.out, exist_ok=True); api = Api(a.base_url, a.token_file, a.rate_per_min); out = Out(a.out)
    if a.probe: return probe(a, api)
    if a.max_seconds: run_day(a, api, out, now().strftime("%Y-%m-%d")); return
    while True:
        t = now(); s = t.strftime("%Y-%m-%d")
        if t.weekday() < 5 and dt.time(8, 50) <= t.time() < dt.time(15, 31) and not os.path.exists(os.path.join(a.out, s, "_done")):
            try: run_day(a, api, out, s)
            except Exception as e: log("day error:", e); time.sleep(30); continue
            os.makedirs(os.path.join(a.out, s), exist_ok=True); open(os.path.join(a.out, s, "_done"), "w").write("ok")
        time.sleep(30)


def probe(a, api):
    u = a.underlyings[0]; instr = a.instruments_file or os.path.join(a.out, "_instrument.csv")
    if not os.path.exists(instr): urllib.request.urlretrieve(INSTR_URL, instr)
    fut, opts, oexp = load_instruments(instr, u, now().date(), UND[u]["step"]); print("future:", fut, "| weekly expiry:", oexp)
    spot = api.get("/v1/live-data/quote", dict(exchange=UND[u]["ex"], segment="CASH", trading_symbol=u)); print("index quote:", json.dumps(spot)[:400] if spot else f"FAILED ({api.last_err})")
    f = api.get("/v1/live-data/quote", dict(exchange=UND[u]["ex"], segment="FNO", trading_symbol=fut)); print("future quote:", json.dumps(f, indent=1)[:1500] if f else f"FAILED ({api.last_err})")
    if f:
        d = f.get("depth") or {}; print("depth levels returned -> buy:", len(d.get("buy") or []), " sell:", len(d.get("sell") or []), "(5 is what the study wants; 1 means only best bid/ask)")
        print("has total buy/sell qty:", f.get("total_buy_quantity") is not None, "| has OI:", f.get("open_interest") is not None)
    sp = (spot or f or {}).get("last_price")
    if sp:
        atm = int(round(float(sp) / UND[u]["step"]) * UND[u]["step"]); s = opts.get((atm, "CE")); o = api.get("/v1/live-data/quote", dict(exchange=UND[u]["ex"], segment="FNO", trading_symbol=s)) if s else None
        print("ATM call", s, "->", json.dumps(o)[:600] if o else f"FAILED ({api.last_err})")
    return 0

def selftest():
    """local mock Groww: instrument list + quote endpoint with depth; runs a 12 s session and checks the files"""
    import tempfile, threading, http.server, random
    tmp = tempfile.mkdtemp(); ic = os.path.join(tmp, "instr.csv"); today = now().date()
    rows = ["exchange,exchange_token,trading_symbol,groww_symbol,name,instrument_type,segment,series,isin,underlying_symbol,underlying_exchange_token,expiry_date,strike_price,lot_size"]
    rows.append(f"NSE,1,NIFTYFUT,x,,FUT,FNO,,,NIFTY,1,{today + dt.timedelta(days=20)},-0.01,65")
    for k in range(-8, 9):
        for t in ("CE", "PE"): rows.append(f"NSE,2,NIFTY{25000 + 50 * k}{t},x,,{t},FNO,,,NIFTY,1,{today + dt.timedelta(days=3)},{25000 + 50 * k},65")
    open(ic, "w").write("\n".join(rows)); hits = {"n": 0, "bad": 0}
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            hits["n"] += 1
            if self.headers.get("Authorization") != "Bearer TESTTOKEN": hits["bad"] += 1; self.send_response(401); self.end_headers(); self.wfile.write(b"{}"); return
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "quote" in self.path:
                px = 25003.3 if q["segment"][0] == "CASH" or "FUT" in q["trading_symbol"][0] else 120.5
                p = dict(last_price=px, volume=1000 + hits["n"], open_interest=5000, oi_day_change=-12, total_buy_quantity=9000, total_sell_quantity=11000, bid_price=px - .05, bid_quantity=650, offer_price=px + .05, offer_quantity=975,
                         last_trade_quantity=65, last_trade_time=int(time.time() * 1000), average_price=px, implied_volatility=0.14, depth={"buy": [{"price": px - .05 * i, "quantity": 100 * i} for i in range(1, 6)], "sell": [{"price": px + .05 * i, "quantity": 90 * i} for i in range(1, 3)]})
            else: self.send_response(404); self.end_headers(); return
            self.send_response(200); self.end_headers(); self.wfile.write(json.dumps({"status": "SUCCESS", "payload": p}).encode())
    srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    tf = os.path.join(tmp, "token.json"); json.dump(dict(day=now().strftime("%Y-%m-%d"), token="TESTTOKEN"), open(tf, "w")); o = os.path.join(tmp, "flow")
    rc = os.system(f"{sys.executable} -I {os.path.abspath(__file__)} --out {o} --base-url http://127.0.0.1:{srv.server_port} --token-file {tf} --instruments-file {ic} --max-seconds 12 --rate-per-min 600 --fut-every 1 --atm-every 1 --near-every 2 --far-every 3 --no-chain --force-day > {tmp}/log.txt 2>&1")
    day = now().strftime("%Y-%m-%d"); d = os.path.join(o, day); files = sorted(os.listdir(d)); ok = True
    def check(c, m):
        nonlocal ok; print(("PASS " if c else "FAIL ") + m); ok &= bool(c)
    check(rc == 0, "recorder ran and exited cleanly"); check(any(f.endswith(".csv.gz") for f in files), f"day files gzip-compressed ({len(files)} files)"); check(hits["bad"] == 0, "every request carried the bearer token")
    gz = [f for f in files if f.startswith("NIFTYFUT") and f.endswith(".gz")]; check(bool(gz), "future file written")
    rows = list(csv.reader(io.TextIOWrapper(gzip.open(os.path.join(d, gz[0]))))); check(rows[0] == COLS and len(rows) > 3, f"{len(rows)-1} future snapshots, header OK")
    r = dict(zip(COLS, rows[1])); check(r["tot_buy_qty"] == "9000" and r["b1p"] and r["b5q"] and r["s3p"] == "", "depth flattened (5 buy levels, 2 sell levels -> blanks)")
    check(len([f for f in files if f.endswith(".csv.gz")]) >= 10, "ATM-region option symbols recorded"); check(os.path.exists(os.path.join(o, "health.json")), "health.json written")
    check(hits["n"] <= 12 * 10 + 40, f"request count sane ({hits['n']})")
    print("ALL PASS" if ok else "SOME FAILED"); print(open(f"{tmp}/log.txt").read()[-600:]); return 0 if ok else 1
if __name__ == "__main__": sys.exit(main())
