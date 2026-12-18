# NBA Stats downloads

[Repository guide](../README.md)

## NBA player game logs

Run these commands from the repository root to build
`data/nba_player_game_logs.parquet`:

```bash
python -m pip install pyarrow requests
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

## Parallel daily updates

The daily runner starts GameLog and the tracked PBPStats master together. PBPStats traffic keeps its existing rate limits. Separate tracking and Synergy workflows start independently at 13:37 UTC. Pressure possessions and the analysis hub retain their own schedules. A delay or failure in those workflows cannot hold up the daily master.

| Dataset | Required inputs | Publication unit |
| --- | --- | --- |
| GameLog | NBA Stats or CDN | Validated player-game archive |
| Tracked master | PBPStats | Master, source tables and request metadata together |
| Rankings, ShotDetail, rim events | GameLog | Three independent updates. Shot events and zone totals stay together |
| League volume | Tracked master | League rows and status. Wait for GameLog to check changed teams. If it fails, collect all teams |
| Award careers | GameLog and tracked master | Current-season stints, career files and manifests. Reuse league team responses when available, otherwise use the daily cache or fetch missing volume |
| Canonical master | Tracked master, award careers and rim events | Parquet and index together |
| Player tracking | NBA Stats tracking | Each validated current-season measure and the outstanding request list |
| Synergy | NBA Stats play types | One complete archive after validating all requested categories |

The daily publisher serializes Git updates while downloads continue. Each commit includes only that task's paths and data/freshness.json. It builds on the latest main and refuses conflicting changes to the same files. A failed step leaves the previous published dataset intact and records its error. Successful checkpoints survive later failures. Run IDs can differ across datasets. For a consistent combined snapshot, wait for the canonical master and check its inputs. Use the independent workflow logs and tracking pending.json for tracking and play types.

### Incremental refresh and recovery

The first successful refresh records a hash of all current player-game rows per team and phase in the league status and award manifest. A new game or corrected row invalidates that team's stints, including players who sat out. Unchanged teams can reuse league volume and complete award player metrics. Tracked rows take priority. League and team context are recalculated, and the canonical file is rebuilt from validated inputs. Active-season tracking and Synergy totals are cumulative snapshots and must be replaced together within their respective partitions.

Sunday UTC runs bypass previous team hashes to catch upstream corrections invisible in game logs. Select **full** on a manual daily run for the same behavior. This also isolates the day's response cache. Normal retries reuse successful steps from the same run attempt. NBA Stats gets two 15-second attempts per request when CDN fallback is enabled. Strict mode retains the original retry policy.

Use the Actions log to identify the slow dependency. Search for [start], [running] (30-second intervals while waiting), [finish], [published] and [resume]. A successful task records its duration and last success in the report. Pending tasks may still be downloading. The published SHA confirms a completed save. A skipped task lists its failed dependencies. If a conflicting publication is refused, inspect main before starting a new run. Local runs stage data only unless PUBLISH_DAILY is explicitly enabled.

## Daily recovery and data quality

The daily orchestrator enables `NBA_LIVE_FALLBACK=1`. Set it to `0` for a strict NBA Stats run. The standalone incremental command requires explicit opt-in. The normal daily run first attempts NBA Stats. A request outage activates the shared client in [live_fallback.py](../scripts/live_fallback.py). Schema and reconciliation errors still stop the affected publication.

- **Box scores** — The live schedule selects final regular-season and playoff games. Only missing games are appended. Player appearances exclude DNPs. Team points and attempts must balance. Existing official rows stay intact. New CDN rows have null team offensive and defensive ratings. The next official refresh extends back to the earliest unrated game in the active season.
- **Shot events** — Validated cached events and matching prior game blocks take precedence over new live play-by-play. CDN rows use legacy coordinates, derived shot distances, provisional zones and reconstructed action names. These can differ from official classifications. The verified NBA Stats correction for game 0022600345, event 702, applies only when absent. Duplicate events and game-level FGA mismatches block publication. Official monthly retrieval can replace provisional blocks on subsequent runs.
- **Other consumers** — The analysis hub, pressure possession sync and rim supplement use the same CDN request logic. Completed live game responses are reused within a runner attempt. Separate jobs have separate caches. The possession parser treats absent actor IDs as zero for team events and retains period, lineup and scoring validation.

### Verify a refresh

1. In the daily workflow, confirm the data step actually ran. The Toronto clock gate skips the inactive seasonal UTC slot. A green skipped run does not establish freshness.
2. Inspect [freshness.json](../data/freshness.json) for the matching run ID, dataset dates, errors and skipped dependencies. Check `refresh.game_logs.pending_official_ratings` and `refresh.shotdetail.provisional_games` even after success.
3. Check the [possession coverage report](../data/hub/possessions/2026.coverage.json) separately. Compare verified and scheduled finals, inspect missing games and failed refreshes, and confirm the schedule source. Rim logs may list historical gaps even on success.
4. After merging a recovery change, start a fresh daily workflow on main. A rerun of an older revision can use outdated workflow logic. Check publication and downstream rankings, award careers, league volume and the canonical master independently.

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

### Synergy recovery

The CDN lacks Synergy play-type classifications. For an NBA Stats timeout, run `python scripts/pull_playtypes.py` from a checkout on a network with working NBA Stats access, then `python scripts/pull_playtypes.py --verify`. Inspect the diff and category totals before publication. The loader checks echoed parameters, headers, season, grouping and player-team uniqueness. Require all 11 current regular-season categories once mature. Keep regular season and playoffs separate.

A licensed alternative is [Sportradar Synergy Player Play Type Stats](https://developer.sportradar.com/basketball/reference/get_basketball-league-seasons-seasonid-events-reports-playerplaytypestats). Validate player and team IDs, season phases, play-type labels, filters, possession definitions and percentiles against overlapping NBA Stats rows before using it. No automatic vendor substitution is enabled.

## NBA ShotDetail

The daily workflow retrieves ShotChartDetail in monthly slices for each active season phase represented in the game logs. The loader checks game attempts and duplicate events before replacing the current season. Two-point boundaries are 3, 10 and 16 feet. Three-pointers use the NBA corner classification and group remaining attempts above the break. The previous snapshot remains available if the feed fails validation.

## Retrying current feeds

The daily job caches successful NBA and PBPStats responses by date in GitHub Actions. PBPStats team volume uses one in-flight request with a 75-second timeout. The runner respects Retry-After on rate errors, increases spacing and retries failed steps after 90 and 300 seconds. Rerunning the job on the same day restores its saved responses.

For a regular-season recovery when a hosted runner cannot reach NBA Stats, run `python scripts/prepare_recovery.py` from a checkout of current main with access to NBA Stats. The script compares completed games with the NBA schedule and game attempts with ShotDetail. Publish the generated feed-input directory only on the staged-data-refresh branch based on main, after the day's tracked master has succeeded. Keep the manifest and chunks in one commit. The workflow checks the source archive hash, Toronto date, season, game keys, team ratings, player attempts and makes before publication. Validated same-day PBPStats responses from .cache/daily/YYYY-MM-DD/pbp are included if present. Do not add the recovery directory to main.


### Individual shooting actions

The regular daily and staged recovery paths retain the event rows used to compute zone totals in data/shotdetail/regular_season/YEAR.parquet and data/shotdetail/playoffs/YEAR.parquet, with YEAR the start year. The NBA feed must supply ACTION_TYPE, valid game-event keys and matching attempts. A failed refresh keeps the last published data. Inspect refresh.shotdetail.event_partitions after a successful run. Legacy recovery bundles containing only zones do not refresh the raw partition. Use the dedicated manual recovery workflow to retry NBA shot collection without other feeds.

The separate current-shot-types workflow runs at 12:25 UTC each day and publishes data/shot_types_espn/YEAR.csv.gz. It uses ESPN play classifications from SportsDataverse and completed game summaries. The output is grouped by ESPN athlete ID, competition phase and type_text. Check through and phase_games before joining. These labels and IDs are source specific. Never append them to NBA ShotChartDetail files. The historical ESPN bulk publication remains disabled.
