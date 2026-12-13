#!/usr/bin/env bash
set -eu
git add -f data/player_tracking DATA_CATALOG.json
git diff --cached --quiet && exit 0
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git commit -m 'Refresh NBA tracking totals [skip ci]'
for delay in 1 5 15 30; do
  git pull --rebase origin main && git push origin HEAD:main && exit 0
  sleep "$delay"
done
exit 1
