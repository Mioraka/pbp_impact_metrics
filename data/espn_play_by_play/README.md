# ESPN NBA play-by-play

Download the files from the [ESPN NBA play-by-play release](https://github.com/Mioraka/pbp_impact_metrics/releases/tag/espn-nba-play-by-play).

| Asset | Contents |
|---|---|
| `play_by_play_YYYY.parquet` | One SportsDataverse season ending in YYYY, with one row per play. The first file, 2002, starts in February 2002. Early seasons can have coverage gaps. |
| `live_games_YYYY.json.gz` | ESPN summary plays for final games absent from the current season Parquet since its latest game date, inclusive. This is a gzip-compressed JSON array with one object per game. |
| `espn-nba-player-season-shot-zones.csv` | Attempts, makes, and FG% for six zones by player, season, and phase. Each refresh rebuilds the live season with the Parquet and ESPN supplement. |
| `espn_pbp_manifest.json` | Current season game counts and date coverage for the bulk file and supplement. |

The automatic publisher is disabled. The original script downloads missing historical seasons, refreshes the active season Parquet, and uses ESPN's scoreboard and summary endpoints to fill the gap after the bulk snapshot. Each snapshot rebuilds the supplement using the bulk file's ESPN game IDs, so games that enter the bulk file leave the supplement. The Parquet retains the SportsDataverse schema. The supplemental plays retain ESPN's source JSON fields.

Download locally from the repository root:

```bash
python -m pip install pandas pyarrow
python scripts/sync_espn_pbp.py
```

Sources: [SportsDataverse ESPN NBA play-by-play](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_nba_pbp) and [ESPN NBA game summaries](https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event=401910082).
