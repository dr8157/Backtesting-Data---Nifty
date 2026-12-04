# Groww order-flow recorder

Read-only logger of live quotes (order-book depth, total buy/sell quantity, open interest, volume, implied volatility) for the Nifty future and the
ATM-region weekly options, 09:15-15:30, so we can later test whether selling pressure predicts the exhaustion-candle reversal (needs 4-6 weeks of data).

**Safety**: GET requests only (cannot place or cancel orders), never mints or deletes the Groww login token (it reads the risk guard's saved token file),
and caps itself at 100 calls/min (Groww's Live Data limit is 300/min shared with the risk guard's price reads). If it ever misbehaves: `systemctl stop groww-flow-recorder`
- the risk guard is unaffected.

## Install (VPS, as root, from the repo folder)
```
mkdir -p /opt/risk-recorder/data && cp recorder/groww_flow_recorder.py recorder/push_flow.sh /opt/risk-recorder/
chown -R riskguard /opt/risk-recorder/data
python3 -I /opt/risk-recorder/groww_flow_recorder.py --selftest                      # must end with ALL PASS
runuser -u riskguard -- python3 -I /opt/risk-recorder/groww_flow_recorder.py --out /opt/risk-recorder/data/flow --probe     # 3 live calls, market hours: shows the real field names
cp recorder/groww-flow-recorder.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now groww-flow-recorder
( crontab -l 2>/dev/null; echo '45 15 * * 1-5 /opt/risk-recorder/push_flow.sh >> /opt/risk-recorder/push.log 2>&1' ) | crontab -
```
Check: `cat /opt/risk-recorder/data/flow/health.json` and `journalctl -u groww-flow-recorder -n 20`.

## What gets recorded (per trading day, ~10 MB raw, ~2 MB gzipped)
Nifty current-month future every 3 s; ATM call/put every 6 s; +-1 strike every 10 s; +-2, +-3 strikes every 30 s; option-chain snapshot every 60 s (endpoint
path not verified yet: it switches itself off after 4 failures; quotes are unaffected). Columns: ltp, volume, OI, tot_buy_qty, tot_sell_qty, best bid/ask and quantities,
last trade, avg price, IV and up to 5 depth levels each side. `_first_<symbol>.json` keeps the first raw reply so field names can be checked.
