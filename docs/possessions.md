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
The current-possessions workflow runs daily at 13:35 UTC from main.
It uses the existing NBA CDN schedule and play-by-play adapter. Missing finals
are retried daily alongside the latest three games. It commits the verified
season, source hashes and YEAR.coverage.json after a pressure smoke test.
A partial run reports missing game IDs and failed corrections and fails visibly
after preserving validated games. If the schedule or validation fails before
the report is written, no new snapshot is published. Use the existing saved
master for gaps only after validating schema, keys and overlap. Never replace
the pinned historical pair with a later extended master. The historical recovery estimator never runs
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

## Project parity for restored fourth quarters and overtime

The saved project master through 2025–26 contains 791 recovered periods.
The totals below exclude uncounted segments from the final column.

| Period | Recovery | Periods | Rows | Counted |
|---|---|---:|---:|---:|
| Q4 | Team only | 25 | 1,154 | 1,152 |
| Q4 | Estimated | 415 | 19,524 | 19,524 |
| OT | Same-game lineup | 22 | 398 | 394 |
| OT | Team only | 307 | 5,734 | 5,692 |
| OT | Estimated | 22 | 428 | 428 |

Keep all five groups in the possession store. Only counted rows with valid
lineups contribute to player exposure. Team-only rows lack player lineups.
Estimates cannot establish player events, margin or clock.

After fetching v1 run python -m unittest tests.test_pressure.ProjectParity.
The expected SHA-256 values in scripts/possessions/project_hashes.json were
computed independently from the project's extended nba-possession-master.parquet,
restricted to season start years 1996 through 2025. Normalize integer seasons
and rg/po labels as in nba_hub.history.partition and use project_hashes in
tests/test_pressure.py with DuckDB 2.0.1. The test compares every normalized
row, including nested event and lineup order, plus the recovery breakdown.
Never regenerate the expected values from the release under test.

The initial 2026–27 partition uses the extended project master through
December 13, 2026 (358 of 367 games). Its nine missing games are in
2026.coverage.json. If the regular schedule is unavailable, use repository
game logs and known game IDs from the prior snapshot. This fallback cannot
identify finals missing from both sources. Check game-log freshness. Pull
requests exercise the committed snapshot offline. Scheduled and manual
runs attempt the live refresh and surface provider failures.

### December 23, 2026 recovery

The verified regular-season snapshot contains 437 of 437 finals and 86,833 counted possessions. Run the current-season sync again for later finals. The coverage JSON tracks remaining gaps and the Parquet digest.

The updater checks the SHA-256 of the sorted-key JSON action list before applying any game-specific corrections. A revised feed uses the normal parser. The original source file digest remains in the season metadata. These checks apply only to the listed 00226 games.

| Game suffix | Reviewed correction |
|---|---|
| 00102 | Retry reversed shot and rebound order at the same clock. |
| 00111, 00126 | Final boxes confirm four periods at 131–122 and 105–110. Correct the end marker only. |
| 00142 | Sasser exited at 2:02 in Q3. Washington had already exited at 3:44. Substitution timing reconciles to player minutes. |
| 00186, 00193 | The only unallocated 300 seconds belong to players 1641796 and 1631288 respectively. Restore the fifth OT starter. |
| 00218 | Remove the duplicate block and rebound at 0:59.4 in Q3. The final box credits Brunson one block and Drummond four rebounds. |
| 00299 | Put Claxton’s Q4 substitution before his rebound at the same clock. |
| 00346, 00415 | Exclude bench coaches from inferred Q3 lineups while retaining technical fouls. |

The parser still requires all periods, valid five-player lineups, reconciled scores and unique possession numbers. Use the raw NBA box scores and play-by-play to review new exceptions before adding any corrections.
