# NBA analysis hub

[Historical source dictionary and offline reader](historical-archive.md)

Run from the repository root on Python 3.12. Install requirements-analysis.txt.
Generated Parquet and per-table metadata live under data/hub/ and are ignored by Git.
Each build inventories local Parquet files in data/hub/catalog.json. The existing
[data catalog](data.md) describes other formats. Original archives stay unchanged.

## Build order

1. Run `python -m nba_hub.build` for reference tables and historical free throws.
   It pins three public NBA_Expected_FT_Model inputs by commit and SHA-256.
   The player and league spreadsheets use season ending years. Legacy fields retain
   source spelling and vintage. Current-season rows may be partial. The original
   player season Parquet has an invalid footer and is deliberately excluded.
2. Run `python -m nba_hub.build --year 2025 --phase "Regular Season"` or use
   Playoffs. PBPStats outputs go to free_throws/2025-26/Regular_Season. The
   team split fallback handles capped responses. Team and player FT and foul counts must
   reconcile before publication. FGA discrepancies are retained as league
   columns fg2a_team_minus_player and fg3a_team_minus_player. In the 2025-26
   regular-season check the team source recorded 1,100 additional threes attempted. FTA2 equals twice the shooting fouls less
   and-ones. FTA3 equals three times the fouls less twice the and-ones.
   Shares use shooting FTA as denominator. Undefined rates are null.
3. Run `python -m nba_hub.history` after step 1 for season totals, averages and
   a rebuilt player_season_stats_table. This is a new schema. It joins NBA game
   logs, award labels, legacy FT and distance statistics. Unknown awards remain
   null. Per-game figures use distinct games across team stints. Incomplete
   counting stats stay null. The original enrichment script is retained for
   research with its historical inputs and snapshot-specific checks.
4. Run `python -m nba_hub.cdn 2026` for the regular-season calendar and finalized
   player games. Only 002 games are eligible. Missing Cup assignments may change
   the schedule. A rerun keeps older finals and revisits the latest 30. Remove
   the cached player_games.parquet for a full reread. Use --recent 3 for a
   standalone sample. The CDN never overwrites official historical logs.

## Local research imports
For the independent possession importer, historical rebuild, updates and versioned snapshots, see [the possession pipeline](possessions.md).

Pass optional arguments to nba_hub.history together or separately.

- --regular and --playoffs take exports of Raw Data and Raw Data Post Season
  (first 25 columns, CSV or JSON lines of arrays with header). Keep the exports
  outside the repository. Each sheet retains independent row numbers, ages,
  teams, original rates and comparison deltas. Only unique normalized names
  within season and phase receive NBA IDs. Check unmatched rows and discrepancies
  before using sheet data. The published workflow never reads personal inputs.
- --possessions accepts a folder with nba-possession-master.parquet and
  nba-late-period-restoration-audit.parquet. SHA-256 checks restrict the loader
  to the reviewed pair. It preserves nested events, lineups, recovery_method
  and counted flags. Filter counted=true for possession denominators. Estimated
  and reconstructed rows remain identifiable. The restoration audit is keyed
  by season, season_type, game_id and period. Possession keys add possession_number.
  The import covers 1996-97 through 2025-26. New snapshots need validation
  and updated hashes. This imports the existing master without rerunning reconstruction.

## Table contracts and automation

Season is YYYY-YY, season_type is Regular Season or Playoffs. Keep ten-digit
game_id strings. Use integer player_id and team_id from the NBA. Reference teams
preserve historical labels by season. Legacy team_ids strings are descriptive.
The original shooting/processed snapshot retains its native schema. Use
shooting/by_distance for normalized joins. Never sum season means repeated by band.

[Actions](../.github/workflows/nba-hub.yml) builds three independent 14-day
artifacts daily at 13:35 UTC and on demand. Manual year means season start.
The phase selector applies to PBPStats only. On PRs the history build uses
public snapshots and provider tests use fixtures. Each artifact contains a
catalog for that job. Download artifacts into separate directories or run
the local commands above to generate one catalog. No write token, Yahoo
credentials, spreadsheet identifiers or personal archives are required.

## Persistent shooting free throws

For expected counts and actual-to-expected ratios, use [M1.6](expected-shooting-fta.md).

Read data/shooting_fta/YYYY-YY_RS.parquet and the corresponding _PO.parquet
when available. Keys are season, season_type and NBA player_id. Source labels
distinguish the frozen regular-season workbook from refreshed PBP Stats results.
The frozen snapshot covers 2000–01 through 2025–26. Its partial 2026–27 rows
are excluded from the seed. The regular-season workbook contains no playoffs.
Missing files are unknown coverage. No Google credentials are needed.

From the repository root, use these commands for reproduction and refresh.

    python -m nba_hub.shooting_fta 2026 --seed data/hub/shooting/raw/NBA_FT_Dist_Player.xlsx
    python -m nba_hub.shooting_fta 2026
    python -m nba_hub.shooting_fta 2025 --phase Playoffs --from-year 2000

Run the original reference build first if recreating the pinned seed from scratch.
The last command skips existing playoff seasons and works newest first. Rerun
after a network failure to resume. Manual NBA analysis hub inputs use starting
years and the optional from_year for a missing-only range. Leave from_year blank
to refresh a single year. Daily at 13:35 UTC the hub selects the active starting
year (October rollover) and switches to playoffs once playoff logs exist.
A separate scheduled step attempts missing completed playoff seasons for up to
12 minutes even if the active refresh fails. Validated files survive partial failures
and are skipped next time. Only main runs publish validated files. Raw team and league tables remain artifacts.

Team totals are fetched first. After transport retries are exhausted the
collector waits 30 seconds before a final team request. A capped or failed
player request triggers per-team retrieval with two workers. Team/player FTA,
shooting fouls and and-ones must reconcile. Team-only heaves can affect FGA.
Compare GP and attempts against logs before joining tracking or possessions.
Preserve negative other_fta for audit and flag those rows in analysis.
