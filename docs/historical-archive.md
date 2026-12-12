# Historical NBA archive

Use the hub's game logs for box scores, the ShotDetail zone CSV for season
shooting splits and the reviewed possession master for on-court or score-margin
questions. Use this optional reader only when an analysis needs raw source rows.
It assumes you already have a local copy. There is no download, remote scan,
cache fill, scheduled job or fallback to a network provider.

## Source dictionary

The upstream dataset identifier is `cdechoch/nba-data-archive` on Hugging Face.
Paths below are provenance labels. Coverage depends on the local snapshot.
The prior project used 1996-97 through 2024-25 for legacy events. Do not infer
upstream coverage from the longer reconstructed possession master.

| Source path | Grain | Analysis | Fields |
| --- | --- | --- | --- |
| merged/nbastats.parquet | One recorded play-by-play event | Event sequences, score changes, substitutions and possession reconstruction inputs | GAME_ID identifies the game, PERIOD the quarter or overtime, EVENTNUM the event number, EVENTMSGTYPE the event class. PCTIMESTRING and SCORE may be available for timing and score state. |
| merged/shotdetail.parquet | One recorded field goal attempt | Shot charts, distance bands and shot accuracy | PLAYER_ID identifies the shooter, SHOT_DISTANCE is distance in feet, SHOT_MADE_FLAG is 1 for makes and 0 for misses. Inspect for GAME_EVENT_ID, LOC_X, LOC_Y, SHOT_TYPE and SHOT_ZONE_BASIC before spatial analysis. |

The expected snapshot uses _season for the starting year and _season_type
values rg and po for Regular Season and Playoffs. The reader converts these
to season and season_type and renders game_id as ten digits. Field lookup
ignores case. The ShotDetail schema is an expected contract, unverified
against a live archive. Always check the local schema first.

## Read in place

Install requirements-analysis.txt. Examples assume files are already present
outside the repository. The first command reads Parquet metadata only.

```bash
python -m nba_hub.archive ../nbastats.parquet --inspect
python -m nba_hub.archive ../nbastats.parquet --kind nbastats --year 1997 --phase po
python -m nba_hub.archive ../shotdetail.parquet --kind shotdetail --year 1997 --phase rg
```

The CLI prints JSON to stdout. It counts rows and distinct represented games.
For shots it also reports FGA, FGM and FG% as a fraction. These are source
counts without deduplication. Verify game and event keys before combining
snapshots. A missing season raises an error.

For custom analysis, request only the fields needed. This example counts
fourth-quarter event records. It does not count possessions.

```python
import pyarrow.compute as pc
from nba_hub.archive import batches

events = sum(pc.sum(pc.equal(batch.column("PERIOD"), 4)).as_py()
             for batch in batches("../nbastats.parquet", "nbastats", 1997, "po",
                                  columns=["PERIOD"]))
```

PyArrow scans at most 32,768 rows per output batch and applies season and
phase filters. Physical reads depend on row-group statistics. Input rows
retain source order. For reconstruction, carry incomplete games across batch
boundaries and validate event ordering and period scores. For existing
possessions use the [local master import](analysis-hub.md#local-research-imports)
and its counted and recovery_method fields. Raw events alone do not supply
validated possession counts or complete lineups.
