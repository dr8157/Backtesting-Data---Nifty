#!/usr/bin/env bash
# Run on the VPS after fetch_groww.py: commits the CSVs under data/ and pushes them.
set -euo pipefail
[ -d data ] || { echo "no data/ folder yet - run fetch_groww.py first"; exit 1; }
git add data/
git diff --cached --quiet && { echo "nothing new to commit"; exit 0; }
git commit -m "Add Nifty expiry-day 1-min data from Groww"
git push -u origin "$(git branch --show-current)"
