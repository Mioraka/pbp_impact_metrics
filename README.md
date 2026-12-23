# PBP Impact Stats

[Expected shooting free throws (M1.6)](docs/expected-shooting-fta.md) · [Recorded shooting FTA](docs/analysis-hub.md#persistent-shooting-free-throws)

[High Pressure Scoring Analysis — GPT quick start](docs/pressure-start.md) covers historical release access, tracked current-season data, coverage checks and approved fallbacks.

[High-pressure scoring and possession pipeline](docs/possessions.md) ·
[AI instructions](AGENTS.md) · [Full catalog](DATA_CATALOG.json) · [Metrics](METRICS.md) · [Query recipes](QUERY_RECIPES.md)

[Analysis hub build and dataset contracts](docs/analysis-hub.md)
[AI query guide and archive matching](docs/historical-archive.md) · [Offline archive catalog](nba_hub/archive_catalog.json)


Use [player_league_master.parquet](data/player_league_master.parquet) for PBPStats analysis from 2000–01 onward. [Coverage by season](data/canonical_master.json) includes regular season and playoffs. Filter SeasonType before aggregating. The unique key is Season, SeasonType, Player_id, Team_id, metrics and Court Status. Raw On and Off totals, games and awards repeat across metrics and statuses. Select one row per stint before summing counts. Tracked values and counts take precedence for overlaps. Team and league baselines come from the same phase of the career archive. Award flags apply to the season across all teams. Unknown awards are null. Differences from benchmarks are null for On-Off rows. Game logs, ShotDetail and play types remain separate.

Use the **tracked master** for daily regular-season comparisons, the **career archive** for award recipients across seasons and playoffs, and **game logs** for individual box scores. Player on/off metrics describe team performance while the player is on or off the court.

[Data catalog](docs/data.md) · [NBA Stats downloads](docs/nba-stats.md) · [Award cohort](data/career_backfill/README.md) · [ESPN archive](data/espn_play_by_play/README.md) · [GitHub Actions](https://github.com/Mioraka/pbp_impact_metrics/actions)

## Start locally

Run from the repository root with Python 3.12 in a virtual environment.

```bash
python -m pip install -r requirements-analysis.txt
python -m unittest discover -v
python scripts/check_data.py
```

The tests include the legacy collectors. The data check rebuilds the master in a temporary folder, compares the result with the published CSV, validates cached volume responses when available, checks career partition sizes and examines the NBA archives. It reads local files only. A passing check establishes internal consistency. Check dates separately for freshness.

## Workflows

All times are scheduled start times. GitHub may start jobs later. Use **Actions → workflow name → Run workflow** on main for entries marked manual. A path trigger means a matching push to main unless another branch is listed.

| Workflow | Trigger | Result |
| --- | --- | --- |
| [Daily master](.github/workflows/build-player-league-master.yml) | 07:00 Toronto, manual | Run [daily data](scripts/daily_data.py) for logs, [fantasy rankings](METRICS.md#nine-category-fantasy-rankings), ShotDetail, tracked master, league volume and award careers. See [freshness](data/freshness.json) |
| [NBA player tracking](.github/workflows/nba-tracking.yml) | Manual only | Current season only. Automatic refresh and historical retries are disabled |
| [NBA play types](.github/workflows/nba-playtypes.yml) | 13:37 UTC, manual, selected PR checks | Update current player offense and fill missing historical partitions. PRs only validate |
| [ESPN play-by-play](docs/disabled/refresh-espn-pbp.yml.disabled) | Disabled | Archived seasonal files, live supplement, shot zones and manifest to [Releases](https://github.com/Mioraka/pbp_impact_metrics/releases/tag/espn-nba-play-by-play) |
| [NBA game logs](.github/workflows/refresh-player-game-logs.yml) | Daily via master, staged branch as fallback | Validate a prepared update and publish the player-game Parquet |
| [Award careers](.github/workflows/backfill-award-careers.yml) | Manual | Build 27 season partitions, then publish after all jobs succeed |
| [2025–26 selections](.github/workflows/test-nba-awards-2025-26.yml) | Manual, path | Validate and publish 15 All-NBA and 10 All-Defensive selections |
| [Award volume](.github/workflows/award-volume.yml) | Manual or workflow change | Backfill raw team counts for career stints in both phases |
| [Historical checkpoints](state/on_off_volume/README.md) | Manual verification | Check the frozen archive |
| [Repository checks](.github/workflows/check-repository.yml) | PR, manual | Run all unit tests and local snapshot checks with read-only permissions |

Daily and historical award jobs share one concurrency group. The tracked master stays regular-season only. Use award_career_metrics seasonal files for playoffs. Each daily dataset is staged after successful validation. Inspect refresh status and last success in the manifest when a step fails. Run python scripts/audit_playoffs.py for playoff coverage. The season rolls over in October. The master workflow uses two UTC slots and selects one by Toronto daylight saving time.

## Refresh the tracked master

1. Append player-team-season rows to [player_list.csv](data/player_list.csv). Keep existing row positions stable. Each one-based `source_row` links the selection to its historical results.
2. Run the daily master workflow or run `python scripts/refresh_current_season.py` locally. The local command writes the six published files after validation. Use a separate copy of the data directory with `--data-dir` for experiments.
3. Check [run_manifest.json](data/run_manifest.json) for `complete`, `volume_refresh_complete` and `refreshed_season`. Run the offline checks again. The [request log](data/request_log.json) covers the base extraction. Volume has its own join summary.

The incremental step fetches missing player rows and refreshes listed players and the league baseline for the target season. It requires existing player and league tables. A fresh volume pull replaces that season and preserves historical rows. New historical stints also require matching volume coverage before publication. A changed player/team/season identity in cached rows stops the join.

`build_advanced_master.py` and `append_missing_master.py` generate the 89-metric base. Running them directly with default outputs can overwrite the combined master. Use the daily entry point for the full 101 metrics. The root scripts `pull_on_off.py` and `combine_results.py` remain available for older all-roster exports. No current workflow calls them.

Sources include [PBPStats](https://api.pbpstats.com/docs), [NBA Stats](https://www.nba.com/stats) and [SportsDataverse](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nba_pbp). This is an independent project.

## Player tracking

[2026–27 snapshot](data/player_tracking/current_manifest.csv) collected 2026-12-22 from NBA.com totals. Each of the four reports includes 501 players. Use each report’s own GP. The collection date does not imply a common game cutoff.

The [historical manifest](data/player_tracking/historical_manifest.csv) covers NBA.com player tracking totals for 2013–14 through 2025–26. Each CSV was extracted from the rendered Totals report with All rows selected. Player IDs come from player links. Minutes and percentages have display precision. Percentages are stored as fractions. Dashes are missing values, including some three-point counts. GP can vary by report. Metric totals in the manifest are drives, passes made, pull-up FGA and catch-and-shoot FGA respectively. The manual API collector may provide additional columns. Read `data/player_tracking/{Drives,Passing,CatchShoot,PullUpShot}/YYYY-YY_{RS,PO}.csv.gz` with lowercase source fields. Join on season, season_type and player_id. Team metadata does not define a stint. Check tracked GP before comparing with possession totals. Missing rows are unknown. These tables overlap and lack event IDs.

The collector validates historical files, refreshes active phases, and retries failures in three additional rounds. Check pending.json for failed requests, including stale partitions. Actions publishes successful files even on partial failure and retries pending work every four hours. Delete a historical file locally before running to force its replacement.

### Recovery after a failed refresh

- Daily master checks out main even on a retry. Run the full validation suite before publication. Inspect data/freshness.json and the individual dataset dates after recovery. A skipped Toronto time slot does not update data.
- The four expanded 2026–27 tracking headers are recorded in DATA_CATALOG.json under file_columns by basename. Historical and canonical exports use columns. The contract check requires an exact recognized header and all canonical fields.
- Synergy saves validated partitions in data/.cache by archive and Toronto day. Failed keys get a serial retry. Resume on the same runner and day or use --rebuild to ignore checkpoints. A fresh hosted runner starts over. The archive changes only after a successful round trip.
- Shooting FTA limits PBPStats concurrency to two and retries missing team splits after 30 and 90 seconds. Team and league reconciliation remains mandatory.
- Current possession sync retries missing finals. It handles duplicate markers and trailing administrative records and retries affected rebound sequences within the same clock tick using action numbers. Review data/hub/possessions/2026.coverage.json for remaining gaps. Missing period boundaries, ambiguous lineups and unresolved score discrepancies require corrected source data.
