#!/usr/bin/env bash
# Run as root on the VPS after market close (cron: 45 15 * * 1-5  /opt/risk-recorder/push_flow.sh). Copies finished (.gz) recorder days into your repo clone and pushes them.
set -euo pipefail
SRC=${SRC:-/opt/risk-recorder/data/flow}; REPO=${REPO:-/root/Backtesting-Data---Nifty}
cd "$REPO"; mkdir -p data/flow
for d in "$SRC"/20*; do [ -e "$d/_done" ] || continue; b=$(basename "$d"); mkdir -p "data/flow/$b"; cp -n "$d"/*.gz "data/flow/$b/" 2>/dev/null || true; done
git add data/flow; git diff --cached --quiet && { echo "nothing new"; exit 0; }
git commit -qm "Add order-flow recorder data"; git push -u origin "$(git branch --show-current)"
