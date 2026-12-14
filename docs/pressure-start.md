# High Pressure Scoring Analysis | GPT quick start

Start here in Mioraka/pbp_impact_metrics. Use one repository revision for code,
inputs and settings. Record its SHA. Read [engine details](pressure.md) only
for options beyond this guide or [storage](possessions.md) for recovery.

Default career reports span 1996–97 through 2026–27. Apply the two lowest
PPG exclusions and 40 GP minimum to completed seasons only. Retain 2026–27
provisionally from one logged RS game in both pressure and baseline totals.
Exclude only the 2026–27 rows of LeBron James, Kevin Durant and James Harden
from pressure and career totals, even with --gp 0. Earlier years follow normal rules.
Explicit --gp applies to all seasons. Include available current games alongside
historical RS and playoffs. For historical replication or playoff-only reports
before the current playoffs use --years 1996 2025. Report partial coverage.

## Choose inputs by season start year

- **1996–2025** (1996–97 through 2025–26). Use the possessions-v1 release.
  From a checkout with Python 3.12, install requirements-possessions.txt once.
  With authenticated GitHub CLI run `python -m nba_hub.possession_store fetch 2023`
  for a missing 2023–24 partition. Pass multiple missing years together.
  Omit years only for all 30. Reuse verified files in data/hub/possessions/.
- **2026–27**. Read tracked data/hub/possessions/2026.coverage.json first,
  then 2026.parquet. Check missing games, failed corrections, schedule source
  and data/freshness.json for game-log delays. Never request 2026 from v1.
  Run `python -m nba_hub.possession_store verify 2026`. Use --phase rs until
  playoff coverage exists. Structural verification alone cannot prove completeness.
- **Results and eligibility**. Use data/nba_player_game_logs.parquet for recorded
  outcomes and current GP/PPG. Historical First Team inputs live in
  scripts/pressure/first_team.csv and first_team_seasons.csv. The career cohort
  is frozen through 2025–26. Use data/award_history.csv for other award cohorts.
- Retain all restored Q4 and OT rows. Only counted possessions with valid lineups
  enter player rates. Never assign estimates or team-only rows to players.
  Use possession-start clock and offensive margin. Do not use on/off data here.

## Execute locally

For the default First Team study, verify all 30 years with
`python -m nba_hub.possession_store verify` and run
`python -m nba_hub.pressure --charts none --out /tmp/first-team`.
Defaults cover Q4 and every OT, last 24 seconds, trailing 1–3 (15 possessions)
and tied (10). Historical exclusions remain PPG-based.
PP75 exclusions require an explicit request. Include every baseline season
even if the requested output is a single player.

For a current-season player without historical exclusions, for example

```sh
python -m nba_hub.pressure --years 2026 2026 --phase rs --cohort all --players 201939 --drop 0 --gp 0 --periods late --seconds 120 --band -3 -1 1 --charts none --out /tmp/current-player
```

Use a fresh output directory. Inspect coverage.csv, eligibility.csv and
unknown_results programmatically. Return only requested rows from scores.csv
or leaders.csv plus scope, denominators and gaps. Keep settings.json for replay.
Filter Parquet with DuckDB or Python. Avoid printing binary files, full CSVs,
large logs or whole catalogs into chat.

## If access or coverage fails

Use existing project sources for verified gaps only. Check the saved
nba-possession-master.parquet (integer season, rg/po phase) and
nba-late-period-restoration-audit.parquet. Follow the [partition guide](possessions.md).
The extended master differs from the frozen import. Never concatenate overlapping
games. For the original cohort use all-nba-first-team-close-scoring-query.zip
or the [historical sheet](https://docs.google.com/spreadsheets/d/15mSl1ZeONClYVEtLrAncHW0bB4F28H7S3eFhk9DBjh4/edit).
Report fallback provenance. If still blocked, state the missing inputs or access.
No online research or ad hoc provider calls. Only missing chart headshots may
be sourced online after checking assets/portraits/index.csv.
