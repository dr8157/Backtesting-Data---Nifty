# Nifty / Sensex intraday backtests

## VWAP + EMA (index futures) - `backtest/vwap_ema.py`
1. On the IP-whitelisted VPS: `export GROWW_TOKEN=...`
   `python3 fetch/fetch_futures.py --underlying SENSEX --exchange BSE --smoke` (prints discovered FUT contract names; check them)
   then without `--smoke` for 2026-01-01..2026-10-31 (add `--underlying NIFTY --exchange NSE` later).
2. `python3 backtest/vwap_ema.py --underlying SENSEX` -> `results/SENSEX_vwap_ema.md` (+ gz trades file).
3. Commit only `results/` (raw data stays out of git unless you decide otherwise).

Engine validated on synthetic zero-edge random walks (no look-ahead; expectancy ~0 for 1:1 fixed exits).
Real-data results have NOT been produced yet - no market data was available to the build environment.
