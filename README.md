# PBP Impact Stats: player and league advanced metrics

This repository's active workflow builds a player-level on/off table, league-season baselines, and a joined master table for the 89-metric PBPStats contract.

## Inputs and metric scope

- `data/player_list.csv` defines the player-season-team rows. It currently contains 566 rows: 518 historical award-selection rows spanning 2000-01 through 2024-25, plus 48 requested player/team rows for 2025-26 and 2026-27. Award flags are blank on the requested rows because they were added as a player sample rather than as award records. Duplicate player-season-team rows are retained when they represent different award selections; API requests are deduplicated and results are copied back to each source row.
- Each player request uses PBPStats `/get-on-off/nba/team` with `Season`, `SeasonType=Regular Season`, `TeamId`, and `PlayerId`. A response must contain exactly the 89 metric labels in `data/metric_definitions.csv`, each with `On`, `Off`, and `On-Off` values.
- League-season rows use `/get-totals/nba` once per season with `SeasonType=Regular Season`, `StartType=All`, `GroupBy=Season`, and `Type=Team`. The output maps PBPStats totals and documented project formulas to the same 89 metric labels. League defensive series are symmetric with league offensive series, as the API's league totals provide no separate opposing-team population.
- The workflow pulls league averages from 2000-01 through 2026-27, and player rows through 2026-27. The 2026-27 player and league values are a regular-season-to-date snapshot at extraction time.

## Published outputs

| File | Contents |
|---|---|
| `data/player_list.csv` | Source player and award-selection rows |
| `data/metric_definitions.csv` | The 89 required metric names and PBPStats source field/formula IDs |
| `data/player_advanced_metrics.csv` | Long-form player metrics: one row per source row, metric, and court status |
| `data/league_season_averages.csv` | One row per league season and metric |
| `data/player_league_master.csv` | Player metrics joined to the matching league-season average, including the player-minus-league difference |
| `data/run_manifest.json` | Completion state, row counts, season type, and join keys |
| `data/request_log.json` | Request URLs, statuses, retry counts, timings, cache use, and timestamps |

The player output has `566 × 89 × 3 = 151,122` metric-status rows. The league output has `27 × 89 = 2,403` rows. The master preserves the player output grain and adds `LeagueAverage` and `PlayerMinusLeague`.

## Run

The GitHub Actions workflow runs on changes to the pipeline inputs/code and can also be started manually from **Actions → Build player and league 89-metric master → Run workflow**. Push-triggered runs fetch only player rows missing from the published output and missing league seasons. A manual run refreshes 2026-27 player and league values. Each run checks full metric and join coverage, uploads a downloadable workflow artifact, and commits complete CSV outputs to `main`.

To run locally:

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/build_advanced_master.py
```

The API response cache is under `.cache/player-league-incremental/`. Re-running with the same cache resumes successful requests. The active incremental process is `scripts/append_missing_master.py`; use `scripts/build_advanced_master.py` for a deliberate full rebuild. The master is written only after every player metric has a matching league-season value.

## Retired extraction

The prior all-roster extractor (`pull_on_off.py`, `combine_results.py`) and its manual all-history / one-season workflows have been retired from the active Actions workflow. They remain in the repository history for reference. The active workflow uses `scripts/append_missing_master.py` and `.github/workflows/build-player-league-master.yml`; `scripts/build_advanced_master.py` remains the full-rebuild implementation.

## Interpretation and limits

- `On` and `Off` are team-level rates while the listed player is on or off court. They do not represent that player's individual rate.
- `On-Off` is the API's reported difference. It may vary slightly from subtracting rounded displayed values.
- League defensive metrics duplicate the corresponding league offensive metric (`league_symmetry`) because a league aggregate has no distinct opponent sample.
- Team trades remain separate player-team records. Team-relative on/off rates are not combined across stints.
- The current player list is an award-selection list, not a census of every NBA player.
- A failed run is incomplete. Check the failed-run log in the workflow output; incomplete results must not be treated as published coverage.

Data source: [PBPStats API documentation](https://api.pbpstats.com/docs). This repository is an independent extraction project, not an official NBA or PBPStats publication.


## Daily combined refresh

The active workflow runs every morning at 07:00 America/Toronto (DST-aware UTC slots; GitHub may delay scheduled jobs), and on manual dispatch or pipeline changes. It runs `python scripts/refresh_current_season.py`. The season is inferred using an October rollover; `--season 2026-27` allows an explicit override locally. Players must already be listed in `data/player_list.csv`.

The process refreshes current-season 89-metric player data and league baselines, then fetches fresh FGA, FTA, opponent FGA/FTA, possessions and minutes using an isolated cache. It replaces current-season volume rows, retains historical volume, and rejoins 2PA/3PA, free-throw and zone attempt rates into the master. Only successful, validated results are committed together. Failures leave the published CSVs unchanged. Added volume metrics retain blank league baselines. The manifest reports final master counts after the volume join.

The older volume continuation workflow is retained for manual recovery only; its recurring schedule is removed. Both workflows share one concurrency group. A daily refresh requires the existing published base and volume files; missing historical volume coverage stops publication.

## NBA player game logs

Run these commands from the repository root to build
`data/nba_player_game_logs.parquet`:

```bash
python -m pip install pyarrow
python scripts/pull_player_game_logs.py
```

The script downloads NBA Stats player game logs from 1979-80 through the
current season for the regular season and playoffs. It attaches official
game-level team offensive and defensive ratings on `game_id` and `team_id`
from the NBA Stats advanced team game logs, available starting in 1996-97.
Earlier seasons and unmatched team-game records have null ratings.
The output keeps one row per `game_id`, `player_id`, and `team_id`. Some
historical NBA records list the same player on both teams in one game.
Box-score fields missing in the API response remain null.

Completed seasons are cached under `.cache/nba-player-game-logs/`. The
current season is fetched again on each run. Use `--start-year` and
`--end-year` to pull a limited span or `--output` to change the output path.

The daily player game log refresh fetches NBA Stats before handing the
update to GitHub Actions for publication. It backfills dates
after the archive's latest game and re-fetches the previous three Toronto
calendar dates plus the current date for stat corrections. Only the
affected date range is replaced. Run the same refresh manually with
`python scripts/pull_player_game_logs.py --incremental`.

## NBA player play types

`data/nba_player_playtypes.csv.gz` contains the player offense rows published by
NBA Stats Synergy from 2012-13 onward. It is independent of the player list
and the PBPStats on/off tables. Use Python 3.10+ with IANA time zone data.

```bash
python scripts/pull_playtypes.py             # fill history gaps and update this season
python scripts/pull_playtypes.py --verify    # check existing file offline
python scripts/pull_playtypes.py --rebuild   # fetch all seasons again
python -m unittest discover -s tests -p test_playtypes.py
```

The **NBA player play types** GitHub Actions workflow runs at 13:37 UTC
daily and supports manual runs on main. Enable the rebuild input for a
historical correction. A fresh archive requires 22 requests per completed
season. The Toronto season rolls over in October. Normally the job makes
11 requests for the current regular season, adding 11 playoff requests
from April through September. The first run after rollover also fills
any missing historical partitions.

The script calls NBA Stats `synergyplaytypes` with LeagueID=00, PlayerOrTeam=P,
TypeGrouping=offensive and PerMode=Totals. Each request selects a season,
phase and one of the 11 play types. The archive keeps the response fields
in lowercase plus season and season_type. A row is unique on
`season, season_type, player_id, team_id, play_type`. Team stints are separate.
For example, with pandas installed:

```python
import pandas as pd
df = pd.read_csv("data/nba_player_playtypes.csv.gz")
iso = df.query("season == '2026-27' and season_type == 'Regular Season' and play_type == 'Isolation'")
print(iso.nlargest(10, "poss")[["player_name", "team_abbreviation", "poss", "pts", "ppp"]])
```

The derived UTF-8 column `playtype_category` groups the original `play_type`
values below. Refreshes also populate it for older archives. Calculate group
PPP as total pts divided by total poss. Do not sum GP across play types.

| playtype_category | API play_type | Chinese labels |
| --- | --- | --- |
| 单打/背打 | Isolation, Postup | 单打、背打 |
| 持球挡拆 | PRBallHandler | 挡拆持球 |
| 无球投射 | Spotup, Handoff, OffScreen | 定点投篮、手递手、无球掩护 |
| 无球终结 | Cut, PRRollMan | 空切、挡拆接球 |
| 转换进攻 | Transition | 快攻 |
| 补篮及其他 | OffRebound, Misc | 补篮、其他 |

Coverage varies. For example, the initial 2022-23 playoff isolation response
includes one-possession rows, while the 2023-24 minimum was ten. Some
2025-26 playoff rows have zero poss_pct despite positive poss. Missing
rows are unknown. Shares calculated from the downloaded possessions
describe only the reported sample.

A successful refresh replaces entire requested partitions, including rows
that dropped out of the NBA results. An empty new current partition is
allowed in October for regular season and April–May for playoffs. Empty historical or previously populated
partitions, duplicate keys, schema changes and exhausted retries stop
publication. The script checks a temporary compressed file before replacing
the previous archive. If NBA Stats times out on a hosted runner, run the
same command locally from an up-to-date checkout and commit the verified
archive. No NBA credentials are required.
