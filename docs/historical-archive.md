# AI query guide for the historical NBA archive

Start with the [hub tables](data.md). For rates use game logs or the impact
master at the appropriate grain. For possession denominators use the reviewed
[local possession master](analysis-hub.md#local-research-imports), filter counted
and report any estimated periods. For new event questions use the
[JSON catalog](../nba_hub/archive_catalog.json) and the procedure below.
No workflow acquires archive files. Use an existing local copy outside Git.

## Select the source

These season-start bounds describe filenames in the [season directory](https://huggingface.co/datasets/cdechoch/nba-data-archive/tree/main/per_season)
observed 2026-12-12. Some differ from the [dataset card](https://huggingface.co/datasets/cdechoch/nba-data-archive).
Neither a filename nor a nonempty partition guarantees complete games.
Check local coverage for each phase. Field candidates follow the
[upstream dictionary](https://github.com/shufinskiy/nba_data/blob/main/description_fields.md).
Matchup role names are provisional until checked locally.

| Kind | Listed years | One row and typical question | How to match |
| --- | --- | --- | --- |
| nbastats | 1996–2024 | Legacy event. Who entered, scored or fouled? | GAME_ID and EVENTNUM. Interpret PLAYER1_ID through PLAYER3_ID by EVENTMSGTYPE. |
| nbastatsv3 | 1996–2025 | Stats action. What was the score after a shot? | gameId and actionNumber, personId for actor. Check actionId separately. |
| cdnnba | 2020–2025 | CDN action. Who assisted, blocked or stole? | gameId and actionNumber. Audit personId or a specific assist, block or steal role. possession may identify a team. |
| datanba | 2016–2024 | Legacy action. Where did it occur? | GAME_ID and evt. Check pid, tid, oftid, period, cl and coordinate conventions. |
| pbpstats | 2000–2024 | Provider possession. How did it start? | GAMEID and PERIOD plus STARTTIME, ENDTIME and team context. No guaranteed one-to-one link with reconstructed possessions. |
| shotdetail | 1996–2025 | Attempt. How accurate was a player by distance? | GAME_ID and GAME_EVENT_ID, PLAYER_ID for shooter. Validate makes and attempts against logs. |
| matchups | 2017–2025 | Player pairing. Who defended a scorer? | Verify game-level scope, offensive and defensive IDs. Retain both roles and team direction. Check for repeated stints before aggregating. |

## Repeatable extraction

Install requirements-analysis.txt. Set ROOT to a local archive directory.
The CLI prefers per_season/KIND/YEAR.parquet for regular seasons and
per_season/KIND/po_YEAR.parquet for playoffs. It falls back to merged/KIND.parquet
only when the partition is absent. A direct file is also accepted. Never union
the two layouts or sum overlapping play-by-play feeds.

```bash
ROOT=../nba-data-archive
python -m nba_hub.archive --catalog
python -m nba_hub.archive "$ROOT/per_season/shotdetail/po_2024.parquet" --inspect
python -m nba_hub.archive "$ROOT" --kind shotdetail --year 2024 --phase po
python -m nba_hub.archive "$ROOT" --kind shotdetail --year 2024 --phase po --match data/nba_player_game_logs.parquet --role shooter
python -m nba_hub.archive "$ROOT" --kind shotdetail --year 2024 --phase po --columns PLAYER_ID SHOT_DISTANCE SHOT_MADE_FLAG
```

1. Select the season **starting** year and phase rg or po. Use resolve() to
   identify the file and inspect() to read its footer. Check fields and types.
   Local _season and _season_type are required. If a feed lacks game IDs or
   uses a different grain, stop the game join and report the mismatch.
2. Summary returns source rows and represented games. Only ShotDetail adds
   makes, attempts and accuracy as a fraction. Compare distinct game IDs with
   available logs, accounting for games without eligible rows. Check duplicate
   candidate keys across batches before counting. Do not drop duplicates blindly.
3. Run --match for games or choose a role from the catalog. For matchups run
   offense and defense separately. For events inspect the source role, including
   non-player team actions. Matched counts are rows, not unique games. Null,
   nonpositive or ambiguous player IDs stay unresolved. The audit reports up to
   five examples. Review unmatched and conflicting team IDs before filtering.
4. --columns streams JSON Lines. Use Python batches for larger work. Names are
   case and underscore insensitive. Each batch includes season, season_type and
   ten-digit game_id. Physical reads depend on Parquet row-group statistics.
   Rows remain in file order. Carry games across batch boundaries before sorting.
5. Record file, filters, requested columns, row and game counts, unmatched
   counts, duplicates, exclusions and the calculation. Report unsupported
   coverage explicitly. Never infer a missing season is zero.

## Join examples

```python
from nba_hub.archive import resolve, inspect, batches
from nba_hub.archive_match import matched, link

root = "../nba-data-archive"
logs = "data/nba_player_game_logs.parquet"
print(inspect(resolve(root, "cdnnba", 2024, "rg")))
for frame in matched(root, "cdnnba", 2024, "rg", logs, role="assist",
                     columns=["period", "actionNumber"]):
    print(frame.link_status.value_counts())
```

The left join keeps each source row. Player matches use season, phase, game
and role ID. References with multiple team stints in one game are excluded
from automatic player matching. Use explicit team IDs to resolve those cases.
For season-level analysis aggregate first and join on season, season_type,
player_id and team_id when working by stint. Filter the impact master to
one metric and court status before joining. Do not sum repeated log totals.

For a ShotDetail to legacy-event link, project GAME_EVENT_ID and EVENTNUM,
rename both to event_id and normalize types. Use link(shots, events, keys)
with keys season, season_type, game_id and event_id. The reference must have
unique non-null keys. Confirm period, shooter, clock and result before treating
a match as valid. Do not assume IDs are interchangeable across V3, CDN and
legacy feeds. For possessions, compare game-period counts first. Clock ties,
rebounds and substitutions can make boundary events ambiguous.

## Auxiliary shot-chart files

Use nba_hub.shot_shards with a local shot-chart-shards directory. The helpers
follow the v2 format metadata. Inspect the local JSON envelope before use.

- player_index(root) reads players.json for player discovery. Verify the NBA ID.
- shots(root, player_id, year, phase) locates players/*/ID.json and decodes
  game, home, visitor, zone and action codes via format.json. Output includes
  game_id and player_id. Fields p and t are period and seconds remaining,
  x and y use tenths of feet, d uses feet, m indicates a make and 3 a three.
  Compare grouped player-game totals to ShotDetail. There is no stable event
  key in this format. Do not add the two shot sources together.
- aggregates(root) streams aggregates.csv or its gzip alternative, choosing
  one copy. Inspect the header and grouping dimensions before linking.
  Use only shared dimensions and verify uniqueness. Never join summary rows
  directly onto attempts and then sum the repeated totals.

The adapters are tested with synthetic fixtures. No live archive rows are
required for tests. A local schema mismatch needs review before analysis.
