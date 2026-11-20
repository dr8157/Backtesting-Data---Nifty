#!/usr/bin/env bash
# Run on the VPS after run_study.py: pushes ONLY results/results.md (no raw data).
set -euo pipefail
[ -f results/results.md ] || { echo "results/results.md missing - run run_study.py first"; exit 1; }
git add results/results.md
git diff --cached --quiet && { echo "no changes"; exit 0; }
git commit -m "Add 3:00-3:30pm averaging study results"
git push -u origin "$(git branch --show-current)"
