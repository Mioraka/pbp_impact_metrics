# PBP Impact Stats

[Architecture, model definitions and recovery](docs/architecture.md) · [Workflow inventory](#workflows)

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
python -m pip install -r requirements-analysis.txt -r requirements-possessions.txt
python -m unittest discover -v
python scripts/check_data.py
python scripts/coverage_refresh.py verify
python scripts/audit_playoffs.py
```

Full pressure replay requires the [verified historical release](docs/possessions.md). Without it, release-dependent tests skip. The tests include the legacy collectors. The data check rebuilds the master in a temporary folder, compares the result with the published CSV, validates cached volume responses when available, checks career partition sizes and examines the NBA archives. It reads local files only. A passing check establishes internal consistency. Check dates separately for freshness.

## Workflows

All times are scheduled start times. GitHub may start jobs later. Use **Actions → workflow name → Run workflow** on main for entries marked manual. A path trigger means a matching push to main unless another branch is listed.

| Workflow | Trigger | Result |
| --- | --- | --- |
| [Daily master](.github/workflows/build-player-league-master.yml) | 07:00 Toronto, manual | Run [daily data](scripts/daily_data.py) for logs, [fantasy rankings](METRICS.md#nine-category-fantasy-rankings), ShotDetail, tracked master, league volume, award careers, rim events and canonical master. See [freshness](data/freshness.json) |
| [NBA player tracking](.github/workflows/nba-tracking.yml) | Manual, path/PR checks | Current season only. Scheduled collection is handled by ChatGPT |
| [NBA play types](.github/workflows/nba-playtypes.yml) | Manual, selected PR checks | Manual fallback; scheduled collection is handled by ChatGPT. PRs only validate |
| [ESPN play-by-play](docs/disabled/refresh-espn-pbp.yml.disabled) | Disabled | Archived seasonal files, live supplement, shot zones and manifest to [Releases](https://github.com/Mioraka/pbp_impact_metrics/releases/tag/espn-nba-play-by-play) |
| [NBA game logs](.github/workflows/refresh-player-game-logs.yml) | Daily via master, staged branch as fallback | Validate a prepared update and publish the player-game Parquet |
| [Award careers](.github/workflows/backfill-award-careers.yml) | Manual | Build all registered seasons, verify coverage and publish with the canonical master |
| [2025–26 selections](.github/workflows/test-nba-awards-2025-26.yml) | Manual, path | Validate and publish 15 All-NBA and 10 All-Defensive selections |
| [Award volume](.github/workflows/award-volume.yml) | Manual | Reuse the award workflow in volume-only mode for both phases |
| [Canonical master](.github/workflows/canonical-master.yml) | Manual, path, selected PRs | Rebuild and validate the combined Parquet. PRs only validate |
| [Analysis hub](.github/workflows/nba-hub.yml) | 13:35 UTC, manual, selected PRs | Historical tables, CDN artifacts and persistent shooting FTA partitions |
| [Current possessions](.github/workflows/current-possessions.yml) | 13:35 UTC, manual, selected PRs | Sync current regular-season possessions and verify scoring |
| [Pressure replay](.github/workflows/pressure.yml) | Manual, selected PRs | Verify the historical release and reproduce the scoring example |
| [ESPN shot types](.github/workflows/current-shot-types.yml) | 12:25 UTC, manual, path | Maintain the separate ESPN shot classification |
| [ShotDetail recovery](.github/workflows/shotdetail-events.yml) | Manual | Recover current event partitions |
| [Continue volume](.github/workflows/continue-on-off-volume.yml) | Manual | Resume on/off volume collection |
| [League volume](.github/workflows/fill-league-volume.yml) | Manual | Fill missing league-wide responses |
| [Tracking checks](.github/workflows/tracking-live-check.yml) | Manual, workflow change | Test live report availability |
| [Portrait previews](.github/workflows/anime-previews.yml) | Manual, path | Maintain legacy previews |
| [Portrait snapshot](.github/workflows/anime-snapshot-20261218.yml) | Workflow change | Publish the dated portrait snapshot |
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

See the [current tracking manifest](data/player_tracking/current_manifest.csv) for the latest NBA Stats totals snapshot, source URLs, row counts and checksums. The `data/dot_ingestion_manifest.json` records the collection date for each dataset partition. Use each report’s own GP. A collection date does not imply a common game cutoff.

The [historical manifest](data/player_tracking/historical_manifest.csv) covers NBA.com player tracking totals for 2013–14 through 2025–26. Each CSV was extracted from the rendered Totals report with All rows selected. Player IDs come from player links. Minutes and percentages have display precision. Percentages are stored as fractions. Dashes are missing values, including some three-point counts. GP can vary by report. Metric totals in the manifest are drives, passes made, pull-up FGA and catch-and-shoot FGA respectively. The manual API collector may provide additional columns. Read `data/player_tracking/{Drives,Passing,CatchShoot,PullUpShot}/YYYY-YY_{RS,PO}.csv.gz` with lowercase source fields. Join on season, season_type and player_id. Team metadata does not define a stint. Check tracked GP before comparing with possession totals. Missing rows are unknown. These tables overlap and lack event IDs.

A daily ChatGPT collection is responsible for updating the current-season Synergy play types and all four player tracking reports from NBA Stats and backfilling verified results to this repository. The GitHub Actions collectors remain available for manual recovery only; the daily master does not fetch either feed. A failed collection must preserve the last verified partition and report the gap instead of publishing incomplete replacements. See [NBA Stats downloads](docs/nba-stats.md#nba-player-play-types) for validation and recovery details.

The manual tracking collector validates historical files, refreshes active phases, and retries failures in three additional rounds. Check pending.json for failed requests, including stale partitions. Manual Actions publishes successful files even on partial failure. Automatic historical retries remain disabled. Delete a historical file locally before running to force its replacement.

### ShotDetail reconciliation

Monthly responses can contain extra attempts. Keep games matching game-log attempt counts. With live fallback enabled, retry missing or mismatched partitions using the previous verified archive first and NBA CDN next. Reconcile player makes and attempts by game before publishing. On December 23 the feed contained 169 attempts for 0022600381, including event 792. The previous NBA snapshot and live box both support 168. No event ID exclusion is hardcoded.
