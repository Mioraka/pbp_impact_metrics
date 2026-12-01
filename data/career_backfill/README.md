# NBA awards career backfill

The cohort includes NBA All-Star selections, regular-season MVPs, All-NBA selections
(including the BAA seasons in official NBA history), and All-Defensive selections
through 2025–26. The data includes All-Stars who were selected and subsequently
replaced. It excludes ABA selections.

- `award_selections.csv.gz` contains the selection history with Basketball Reference
  identities. Data through 2024–25 and All-Star selections through 2025–26 come from
  [Basketball Reference datasets](https://github.com/sumitrodatta/bball-reference-datasets/tree/3981e43c07e963db539c527beb8a7b4b99ec8716/Data).
  The project’s official 2025–26 All-NBA and All-Defensive snapshots and the NBA’s
  MVP history supply the remaining 2025–26 records.
- `career_stints.csv.gz` matches the cohort to NBA player game logs using player
  identity and career overlap. Each row represents a player-team-season-season type
  with playing time. The game log snapshot ends November 24, 2026.
- `historical_regular_box_scores.csv.gz` contains available regular-season box-score
  totals before 2000–01. Those seasons fall outside PBPStats’ coverage and have no
  possession-based on/off values in this archive.

The Actions backfill reuses the regular-season master and raw on/off volumes.
It requests missing player metrics and volume fields and retrieves team and league
context. Each season saves validated responses for failed-job reruns and uploads
an artifact with a coverage manifest. The publish job writes the completed
season partitions to `data/award_career_metrics/`.

Player values measure team performance with each player on and off the floor.
Team context uses complete team-season totals, and opponent data supplies
defensive metrics. Shot distribution covers at-rim, short midrange, long midrange,
corner threes, and arc threes. It includes frequency, accuracy, and attempts
per 100 possessions. Attempt rates split two- and three-point attempts with the
on/off three-point attempt share. When the API provides no possessions in a
split, derived rates are null. League averages for minutes are undefined.
