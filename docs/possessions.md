# High-pressure scoring data pipeline

For Q4, OT, clock, score margin or on-court exposure, start with the reviewed
possession partitions. The season impact master cannot reproduce these boundaries.
Use the [catalog](../DATA_CATALOG.json), [metrics](../METRICS.md) and
[query 6](../QUERY_RECIPES.md). No web search or source discovery is required.

## Published snapshot

[Possessions v1](https://github.com/Mioraka/pbp_impact_metrics/releases/tag/possessions-v1)
contains 30 season files, restoration.parquet and manifest.json. The pinned
manifest SHA-256 is `07ddfe7008e5c667bb26814252183b44a85652c254d7af69bd41f240b3b6d025`.
Use GitHub CLI with read access. The [analysis guide](pressure.md) covers cohorts,
career baselines and charts.

## Fast path for a new session

Use Python 3.12 at the repository root. Install the pinned parser and storage dependencies.
Use starting years for filenames. A request for 2023–24 uses 2023.

```sh
python -m pip install -r requirements-possessions.txt
python -m nba_hub.possession_store fetch 2023
python -m nba_hub.possession_store verify 2023
```

1. Check data/hub/possessions/2023.parquet. For a known release use the fetch
   procedure below. Never infer a published tag from an example.
2. If missing, locate the user's saved files by these exact names. Put both in
   one local directory outside Git. The import checks both hashes before writing.
   Run `python -m nba_hub.possession_store import /path/to/pair`. It does not run
   unrelated reference, spreadsheet, free throw or network jobs.
3. If unavailable, report the missing inputs. Rebuild only on request using the
   local source contract below. Never silently substitute a provider's possession ID.
4. Run the query recipe. For 2023–24 regular season, player 2544, Q4 and OT,
   last 120 seconds down 1–3, the reviewed result is 9 games, 16 possessions,
   8 points and 37.5 PTS/75. Unknown lineups count the whole window.

| Reviewed file | SHA-256 |
|---|---|
| nba-possession-master.parquet | 55f0a7d0a1d6c4271a1b23a8149ddcd3956e42dd476d26a3b2ecafd4dbcc216c |
| nba-late-period-restoration-audit.parquet | 40c2decc094c30005fff3333ecffc09b2251d86765504bd0c834544721a39bf5 |

The [reference counts](../scripts/possessions/reviewed.json) cover 1996–97 through
2025–26. The 35,543 regular-season games and 2,440 playoff games have 7,145,126
rows, including 7,119,226 counted possessions. Among counted possessions, 7,092,036
are original, 394 have restored lineups, 6,844 are team-only and 19,952 are
estimates. The JSON uses all rows for the three recovery categories. The standard
verify command checks keys, lineups, flags and phase totals. Full verification also
reconciles every recovered period to its audit. Coverage equality alone cannot
establish byte identity or validate every non-scoring event.

## Historical source contract

All paths below are relative to an existing input directory. Archive identifier
`cdechoch/nba-data-archive`, revision `aa3de09345c12694e4938a3db05b20347b0246d6`.
[Source dictionary](historical-archive.md) and [field mappings](../nba_hub/archive_catalog.json).
No command here downloads from Hugging Face.

| Local filename | Original path | Selection |
|---|---|---|
| nbastats.parquet | merged/nbastats.parquet | 1996–97 to 2024–25, 58 season-phase groups, 16,699,012 rows |
| cdnnba/2025.parquet | per_season/cdnnba/2025.parquet | 2025–26 regular season |
| cdnnba/po_2025.parquet | per_season/cdnnba/po_2025.parquet | 2025–26 playoffs |
| cdnnba/playbyplay_GAMEID.json | https://cdn.nba.com/static/json/liveData/playbyplay/playbyplay_GAMEID.json | Only [expected playoff games](../scripts/possessions/expected-playoffs-2025-26.txt) missing from that archive |

Legacy SHA-256 is `82f3faa13ba89be5e59dc5fcea73c823bbd2467709a76721f65895864f8d8698`.
Preserve stored event order, integer GAME_ID, _season and _season_type (rg/po).
For CDN use integer gameId in Parquet, ten-digit IDs in filenames, game.actions
in JSON and orderNumber within period. Archived actions take precedence over
supplemental JSON. Do not mix nbastatsv3 with this build. Provider changes can
alter event order and possession boundaries.

```sh
python -m nba_hub.possession_store rebuild /path/to/inputs /path/to/new-run --workers 3
python -m nba_hub.possession_store verify --folder /path/to/new-run/possessions
```

Use a new work directory. Keep inputs.json and intermediate audits for review.
The [runner](../nba_hub/possession_store.py) isolates parser overrides in separate
processes. Rebuilds never replace the trusted import or update its pinned hashes.

1. [Build](../scripts/possessions/build.py) uses pbpstats 1.3.11 per period.
   The ending event determines counted. Preserve stat-bearing uncounted segments.
   Attribute starting lineups and the offense-relative margin at the prior
   boundary. Both clocks are centiseconds remaining. Check the parsed points of
   both teams against the recorded score changes.
2. [Finalize](../scripts/possessions/finalize.py) retries misplaced legacy period
   starts. It writes nba-possession-master.parquet **before restoration** and
   nba-possession-period-audit.parquet. Never pass the extended master into restoration.
3. [OT](../scripts/possessions/recover_overtime.py) builds a same-game player/team
   map. Prior-lineup inferences remain sensitivity candidates only.
4. [Restore](../scripts/possessions/restore_late_periods.py) handles failed Q4 and OT
   periods. It keeps same-game recoveries, retries team boundaries with lineups
   removed and finally estimates counts from rounded valid period means by
   season, phase and Q4/OT group, falling back across years in the same phase
   and group. Failed Q1–Q3 are excluded. The final candidate is
   nba-possession-master-late-periods.parquet plus nba-late-period-restoration-audit.parquet.
5. Partition by season and verify against the reviewed results. Investigate
   drift before promoting a candidate. Keep the previous snapshot for comparison.

The separate original counting experiment runs with
`python scripts/possessions/count.py /path/to/nbastats.parquet` and writes
period_counts.csv in the current directory. It compares against the saved
[period benchmark](../scripts/possessions/reference-period-counts.csv).
Its stricter period checks give 6,728,194 validated possessions in 36,668 games
and an extrapolation of 6,921,475. These precede restoration and the CDN extension.

## New games and corrections

```sh
python -m nba_hub.possession_store update /path/to/playbyplay_0022600001.json
python -m nba_hub.possession_store verify 2026
# Explicit network operation against the NBA CDN
python -m nba_hub.possession_store sync 2026 --recent 3
```

Update accepts local final NBA game feeds from one season starting in 2026
or later (002 regular season, 004 playoffs). A game must have complete period
markers, reconciled scoring and valid possessions in every period. Failed games
are rejected and require review. Successful reruns replace the entire game by ID.
Use a single writer per directory. Sync uses the NBA regular-season calendar,
requests missing finals and revisits the latest N. It caches the JSON locally
and reports failed games. Use update for playoff games and older corrections.
No scheduled sync is enabled. The historical recovery estimator never runs
automatically on current games. Report partial season coverage.

## Storage and explicit GitHub transfer

Generated data stays under ignored data/hub/possessions. Snapshot verifies the
full base, adds any subsequent seasons present and hashes each Parquet asset.
The optional draft command uploads these partitions and the audit to a **draft**
release using an authenticated GitHub CLI. Review redistribution permissions,
coverage and provenance before publishing. Use a unique tag per revision.
Record the released tag and trusted manifest digest in this guide after publication.
The fetch command defaults to v1. Omit years for all historical seasons.

```sh
python -m nba_hub.possession_store snapshot --tag possessions-v2
# Only when release staging is authorized
python -m nba_hub.possession_store draft --tag possessions-v2
# After publication, supply the manifest SHA-256 from a trusted record
python -m nba_hub.possession_store fetch 2023 2024 --tag possessions-v2 --sha256 "$SHA256"
```

Fetch downloads only requested years plus the audit and manifest. It verifies
hashes before installation and rejects conflicting local files. Use --folder
to isolate revisions. A complete historical verification requires all 30 base years.

## Individual possession endings

For an explicit regular-season refresh, sync and verify first. Then run
`python -m nba_hub.individual_possessions data/hub/possessions/2026.parquet data/hub/individual/2026.parquet`.
Join game_id, period and possession_number to the input. Keep the ten-digit game ID.
Count rows with a player_id to measure attributed possessions. A rebound continues
the possession. Use the final offensive FGA or turnover after the last offensive
rebound. For an unresolved ending, take the last offensive free throw shooter
at the end clock once per possession. This fallback can include bonus trips.
Unassigned possessions stay in the output with null player_id. Check missing games
against the schedule before aggregating. Never treat these as a complete season
if a game failed. The M1.6 expected FTA model uses recorded FGA independently.

From 2026–27, the parser handles null actor IDs on period markers and uses
descending time within a period with orderNumber breaking clock ties. This
handles corrected events that were posted after the end marker. Period,
lineup and score validations still apply. The frozen seasons are unchanged.
