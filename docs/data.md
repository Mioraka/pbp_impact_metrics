# Data catalog
For current table contracts, consult [the full catalog](../DATA_CATALOG.json). The daily CSV and canonical Parquet cover different player samples and phases.

[Repository guide](../README.md) · [NBA download instructions and six-category mapping](nba-stats.md)

Counts below describe the [December 12, 2026 snapshot](https://github.com/Mioraka/pbp_impact_metrics/tree/921564f6765f2656ecf6b7815d2c1e137b8ac546). Paths are relative to `data/`. Run `python scripts/check_data.py` for current local counts. Each pipeline has its own coverage date.

## Daily PBPStats tracked CSV

Regular season only, 2000–01 through 2026–27. The tracked sample contains 168 players. Keep traded stints separate and account for repeated award selections when aggregating.

| File | Rows | Meaning |
| --- | ---: | --- |
| `player_list.csv` | 567 | Source selections, 566 distinct player-team-seasons |
| `metric_definitions.csv` | 89 | Base labels, API field names and formulas |
| `player_advanced_metrics.csv` | 151,389 | Source selection × base metric × court status |
| `league_season_averages.csv` | 2,403 | Season × phase × base metric |
| `player_on_off_volume.csv` | 567 | Counts, minutes and derived rates by selection |
| `player_league_master.csv` | 171,801 | 567 selections × 101 metrics × 3 statuses |
| `run_manifest.json`, `request_log.json` | | Completion, row counts, join summary and base request history |

Use `source_row`, `metrics` and `Court Status` as the tracked CSV key. Use `Season` (2025-26) for league joins and `SEASON` (2025-2026) for the original label. On and Off measure team rates. On-Off is a difference and can vary from subtraction of rounded figures. For an on/off swing use `PlayerValue` on On-Off rows. For performance relative to the league use `PlayerMinusLeague` on On or Off rows.

PBPStats provides team on/off results and league totals. League defensive baselines mirror the corresponding offensive values. The volume join refreshes offensive FTA per 100 and adds minutes, offensive and defensive 2PA and 3PA rates, defensive FTA rate and six shot-zone rates. The 12 added metrics have blank league comparisons.

## Career and award data

[Selection sources, identity matching and formulas](../data/career_backfill/README.md)

| Path | Rows | Coverage |
| --- | ---: | --- |
| `award_candidates_2025-26.csv`, `player_award_selections_2025-26.csv` | 25 each | Candidate input and verified output, 23 players |
| `career_backfill/award_selections.csv.gz` | 3,526 | 557 Basketball Reference IDs, ending years 1947–2026 |
| `career_backfill/career_stints.csv.gz` | 8,099 | 410 NBA IDs, player-team-season-phase records starting in 1979–80 |
| `career_backfill/historical_regular_box_scores.csv.gz` | 4,022 | Pre-2000–01 regular-season box totals |
| `award_career_metrics/*/player_on_off.parquet` | 1,426,635 | 264 players, 4,529 stints × 105 metrics × 3 statuses |
| `award_career_metrics/*/team_metrics.parquet` | 128,310 | Team-season-phase metrics |
| `award_career_metrics/*/league_metrics.parquet` | 5,565 | League-season-phase metrics |

The Parquet archive includes regular season and playoffs from 2000–01 through the current 2026–27 regular-season snapshot. Each partition has a `manifest.json`, also collected at the archive root. Join player names from the stints file on `Season`, `SeasonType`, `Player_id` and `Team_id`. The career selection universe and refresh schedule differ from the daily master.

## NBA and ESPN

| Dataset | Rows | Coverage |
| --- | ---: | --- |
| `nba_player_game_logs.parquet` | 1,165,959 | 56,675 games from 1979–80 through November 24, 2026. Keyed by game, player and team |
| `nba_player_playtypes.csv.gz` | 66,587 | Player offense, 2012–13 through 2026–27. Regular season and playoffs, 11 play types and six categories |
| `nba-shotdetail-player-season-shot-zones.csv` | 20,421 | Player-season-phase shot counts and percentages from 1996–97 through 2025–26. Daily current-season updates via scripts/refresh_shotdetail.py |

The [ESPN release](https://github.com/Mioraka/pbp_impact_metrics/releases/tag/espn-nba-play-by-play) holds 26 season Parquets for ending years 2002–2027, a live JSON supplement, a separate ESPN shot-zone CSV and a coverage manifest. At review the bulk file ended December 10 and the supplement extended coverage through December 11. [ESPN details](../data/espn_play_by_play/README.md). Check source IDs and shot definitions before combining providers.

## League volume and recovery

`league_team_seasons.json` defines 806 regular-season team-seasons from 2000–01 through 2026–27. `league_player_on_off_volume_raw.csv` has 90,646 player-stat rows from 4,836 responses. Raw responses contain player names and response positions. Resolve identities before joining by player. The daily job reuses tracked team responses for current league and award volume. The raw_volume.parquet files under award_career_metrics include both phases for the award cohort. The award_history.csv table preserves all selection records, with blank NBA IDs where no matching career was available.

The [checkpoint guide](../state/on_off_volume/README.md) explains the shared cache, frozen input, recovery seed and progress files. The original tracked sample uses a subset of the league-wide cache.
