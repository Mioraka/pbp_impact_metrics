# NBA Stats downloads

[Repository guide](../README.md)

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

The game-log workflow runs when a producer pushes
`staged-game-log-refresh.json` to the `game-log-refresh` branch. The daily master independently runs the incremental download at 07:00 Toronto time. Prepare a payload from the current main archive with
`python scripts/pull_player_game_logs.py --stage-refresh staged-game-log-refresh.json`.
The publisher verifies the archive SHA-256 before applying the replacement.
If the archive changes first, regenerate the payload. The incremental download backfills dates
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
in lowercase plus season, season_type and playtype_category. A row is unique on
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

## NBA ShotDetail

The daily workflow retrieves ShotChartDetail in monthly slices for each active season phase represented in the game logs. The loader checks game attempts and duplicate events before replacing the current season. Two-point boundaries are 3, 10 and 16 feet. Three-pointers use the NBA corner classification and group remaining attempts above the break. The previous snapshot remains available if the feed fails validation.

## Retrying current feeds

The daily job caches successful NBA and PBPStats responses by date in GitHub Actions. PBPStats team volume uses one in-flight request with a 75-second timeout. The runner respects Retry-After on rate errors, increases spacing and retries failed steps after 90 and 300 seconds. Rerunning the job on the same day restores its saved responses.

For a regular-season recovery when a hosted runner cannot reach NBA Stats, run `python scripts/prepare_recovery.py` from a checkout of current main with access to NBA Stats. The script compares completed games with the NBA schedule and game attempts with ShotDetail. Publish the generated feed-input directory only on the staged-data-refresh branch based on main, after the day's tracked master has succeeded. Keep the manifest and chunks in one commit. The workflow checks the source archive hash, Toronto date, season, game keys, team ratings, player attempts and makes before publication. Validated same-day PBPStats responses from .cache/daily/YYYY-MM-DD/pbp are included if present. Do not add the recovery directory to main.


### Individual shooting actions

The regular daily and staged recovery paths retain the event rows used to compute zone totals in data/shotdetail/regular_season/YEAR.parquet and data/shotdetail/playoffs/YEAR.parquet, with YEAR the start year. The NBA feed must supply ACTION_TYPE, valid game-event keys and matching attempts. A failed refresh keeps the last published data. Inspect refresh.shotdetail.event_partitions after a successful run. Legacy recovery bundles containing only zones do not refresh the raw partition. Use the dedicated manual recovery workflow to retry NBA shot collection without other feeds.

The separate current-shot-types workflow runs at 12:25 UTC each day and publishes data/shot_types_espn/YEAR.csv.gz. It uses ESPN play classifications from SportsDataverse and completed game summaries. The output is grouped by ESPN athlete ID, competition phase and type_text. Check through and phase_games before joining. These labels and IDs are source specific. Never append them to NBA ShotChartDetail files. The historical ESPN bulk publication remains disabled.
