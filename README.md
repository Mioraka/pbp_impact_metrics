# PBP Impact Stats

NBA research tables, ingestion pipelines and offline analysis tools. Start with the question and select the smallest source that covers the requested seasons and phase.

| Task | Start here | Verify |
| --- | --- | --- |
| Find a dataset or plan an analysis | [Agent guide](AGENTS.md) · [Table contracts](DATA_CATALOG.json) · [Query examples](QUERY_RECIPES.md) | [Freshness](data/freshness.json) and dates in the actual partition |
| Compare on/off impact | [Canonical master](data/player_league_master.parquet) · [Metric definitions](METRICS.md) | [Season and phase coverage](data/canonical_master.json) |
| Analyze box scores, shots or play types | [NBA feeds](docs/nba-stats.md) · [Data inventory](docs/data.md) | Distinct games, source and player totals |
| Compare late-game scoring | [Pressure quick start](docs/pressure-start.md) · [Possession pipeline](docs/possessions.md) | Missing games, lineup coverage and possession-start filters |
| Model free throws | [Recorded shooting FTA](docs/analysis-hub.md#persistent-shooting-free-throws) · [Expected FTA M1.6](docs/expected-shooting-fta.md) | Separate observed counts from model estimates |
| Build derived tables or match events | [Analysis hub](docs/analysis-hub.md) · [Historical archive](docs/historical-archive.md) | [Archive catalog](nba_hub/archive_catalog.json) and ID mapping |
| Diagnose a refresh | [Workflow map](#workflows) · [Actions](https://github.com/Mioraka/pbp_impact_metrics/actions) | Check individual job logs and the last successful output |

## Choose an impact table

The canonical Parquet combines tracked and award-career data from 2000–01 onward. Use the tracked CSV for the selected daily regular-season sample and the [career archive](data/career_backfill/README.md) for award recipients across both phases. On/off values describe team performance during the player's minutes on and off the court.

Filter SeasonType before aggregating. The unique key is Season, SeasonType, Player_id, Team_id, metrics and Court Status. Raw On and Off totals, games and awards repeat across metrics and statuses. Select one row per stint before summing counts. Tracked values and counts take precedence for overlaps. Team and league baselines come from the same phase of the career archive. Award flags apply to the season across all teams. Unknown awards are null. Differences from benchmarks are null for On-Off rows. Game logs, ShotDetail and play types remain separate.

## Start locally

Run from the repository root with Python 3.12 in a virtual environment.

```bash
python -m pip install -r requirements-analysis.txt -r requirements-possessions.txt
python -m unittest discover -v
python scripts/check_data.py
python scripts/audit_playoffs.py
```

The tests include the legacy collectors. The data check rebuilds the master in a temporary folder, compares the result with the published CSV, validates cached volume responses when available, checks career partition sizes and examines the NBA archives. It reads local files only. A passing check establishes internal consistency. Check dates separately for freshness.

## Workflows

All times are scheduled start times. GitHub may start jobs later. Use **Actions → workflow name → Run workflow** on main for entries marked manual. A path trigger means a matching push to main unless another branch is listed.

| Workflow | Trigger | Result |
| --- | --- | --- |
| [Daily master](.github/workflows/build-player-league-master.yml) | 07:00 Toronto, manual | Run [daily data](scripts/daily_data.py) for logs, [fantasy rankings](METRICS.md#nine-category-fantasy-rankings), ShotDetail, tracked master, league volume and award careers. See [freshness](data/freshness.json) |
| [Canonical master](.github/workflows/canonical-master.yml) | Selected paths, PR, manual | Rebuild combined Parquet. Daily master also builds it directly |
| [Current ESPN shot types](.github/workflows/current-shot-types.yml) | 12:25 UTC, selected paths, manual | ESPN classifications, separate from NBA ShotDetail |
| [ShotDetail recovery](.github/workflows/shotdetail-events.yml) | Manual | Recover current NBA shot events |
| [Current possessions](.github/workflows/current-possessions.yml) | 13:35 UTC, selected PRs, manual | Verify regular-season finals and publish coverage gaps |
| [Analysis hub](.github/workflows/nba-hub.yml) | 13:35 UTC, selected PRs, manual | Independent history, CDN and PBPStats jobs. Persist validated shooting FTA partitions |
| [NBA player tracking](.github/workflows/nba-tracking.yml) | Manual only | Current season only. Automatic refresh and historical retries are disabled |
| [NBA play types](.github/workflows/nba-playtypes.yml) | 13:37 UTC, manual, selected PR checks | Update current player offense and fill missing historical partitions. PRs only validate |
| [ESPN play-by-play](docs/disabled/refresh-espn-pbp.yml.disabled) | Disabled | Archived seasonal files, live supplement, shot zones and manifest to [Releases](https://github.com/Mioraka/pbp_impact_metrics/releases/tag/espn-nba-play-by-play) |
| [NBA game logs](.github/workflows/refresh-player-game-logs.yml) | Daily via master, staged branch as fallback | Validate a prepared update and publish the player-game Parquet |
| [Award careers](.github/workflows/backfill-award-careers.yml) | Manual | Build 27 season partitions, then publish after all jobs succeed |
| [2025–26 selections](.github/workflows/test-nba-awards-2025-26.yml) | Manual, path | Validate and publish 15 All-NBA and 10 All-Defensive selections |
| [Award volume](.github/workflows/award-volume.yml) | Manual or workflow change | Backfill raw team counts for career stints in both phases |
| [Historical checkpoints](state/on_off_volume/README.md) | Manual verification | Check the frozen archive |
| [Repository checks](.github/workflows/check-repository.yml) | PR, manual | Run all unit tests and local snapshot checks with read-only permissions |

Each daily dataset is staged after successful validation. Inspect refresh status and last success in the manifest when a step fails. Run python scripts/audit_playoffs.py for playoff coverage. The season rolls over in October. The master workflow uses two UTC slots and selects one by Toronto daylight saving time.

## Refresh the tracked master

1. Append player-team-season rows to [player_list.csv](data/player_list.csv). Keep existing row positions stable. Each one-based `source_row` links the selection to its historical results.
2. Run the daily master workflow or run `python scripts/refresh_current_season.py` locally. The local command writes the six published files after validation. Use a separate copy of the data directory with `--data-dir` for experiments.
3. Check [run_manifest.json](data/run_manifest.json) for `complete`, `volume_refresh_complete` and `refreshed_season`. Run the offline checks again. The [request log](data/request_log.json) covers the base extraction. Volume has its own join summary.

The incremental step fetches missing player rows and refreshes listed players and the league baseline for the target season. It requires existing player and league tables. A fresh volume pull replaces that season and preserves historical rows. New historical stints also require matching volume coverage before publication. A changed player/team/season identity in cached rows stops the join.

`build_advanced_master.py` and `append_missing_master.py` generate the 89-metric base. Running them directly with default outputs can overwrite the combined master. Use the daily entry point for the full 101 metrics. The root scripts `pull_on_off.py` and `combine_results.py` remain available for older all-roster exports. No current workflow calls them.

Sources include [PBPStats](https://api.pbpstats.com/docs), [NBA Stats](https://www.nba.com/stats) and [SportsDataverse](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nba_pbp). This is an independent project.

## Player tracking

Check the [current manifest](data/player_tracking/current_manifest.csv) and [historical manifest](data/player_tracking/historical_manifest.csv) for the dates and precision of the published NBA.com Totals extracts. Read each report’s GP separately. Drives, passes made, pull-up attempts and catch-and-shoot attempts overlap and have no event IDs. Percentages are fractions. A dash or absent row means unknown.

Read `data/player_tracking/{Drives,Passing,CatchShoot,PullUpShot}/YYYY-YY_{RS,PO}.csv.gz` with lowercase fields. Join on season, season_type and player_id. Team metadata does not identify a stint. Check GP against other sources before comparing totals.

The manual workflow runs one current-season pass with `--current-only`. Push and PR triggers only test the collector. The default local collector also validates historical files and retries pending requests in three additional rounds. Inspect `pending.json` for unresolved or deferred partitions. There is no scheduled tracking retry.
