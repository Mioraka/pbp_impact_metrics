# Offline NBA query recipes

[High-pressure scoring](docs/pressure.md) uses the verified possessions-v1 GitHub Release. For missing seasons, use `python -m nba_hub.possession_store fetch 2023` with the required starting years, or omit years for all 30. Run `python -m nba_hub.pressure` for the First Team leaderboard. No web search is needed.


Run each Python block independently from the repository root with
requirements-analysis.txt installed. The [helpers](nba_hub/research.py)
read existing files only. Replace the illustrative season, IDs and cutoffs.
Review [metric definitions](METRICS.md) before changing denominators.
Inspect the returned data before rounding. The examples use starting years
in season labels and NBA IDs for players.

## 1. Compare scoring and shooting

Resolve names against game logs or the players table first. These IDs
identify LeBron James and Stephen Curry. Missing players raise an error.

```python
from nba_hub.research import rates, RS
x = rates("2023-24", RS)
print(x.loc[[2544, 201939], ["name", "gp", "pts", "ppg", "ts"]])
```

## 2. Rank defensive seasons relative to league

This ranks player-team stints in the impact sample. Negative DRtg differences
are better. A traded player may have several entries. Change the season list
to extend coverage. For a player comparison use the same table and filter
Player_id. On/off and relative values remain separate.

```python
import pandas as pd
from nba_hub.research import impact, RS
years = ["2022-23", "2023-24"]
x = pd.concat({s: impact(s, RS) for s in years}, names=["season"]).reset_index()
qualified = x.loc[x.MinutesOn >= 1500].dropna(subset=["drtg_vs_lg"])
print(qualified.nsmallest(10, "drtg_vs_lg")[["season","PLAYER_NAME","Team",
      "Games","MinutesOn","drtg_vs_lg","drtg_off_vs_lg","drtg_swing","net_swing"]])
```

## 3. Regular season to playoffs

The denominator includes only players with at least 50 regular-season games,
three playoff games and 25 regular-season PPG. Missing TS% comparisons have
a separate denominator. For a career comparison pool points and games across
the same qualifying seasons in each phase before taking the ratio.

```python
from nba_hub.research import playoffs
x = playoffs("2023-24", min_rs=50, min_po=3)
x = x.loc[x.ppg.ge(25) & x.ppg_po.notna()]
print(len(x), x.ppg_po.ge(25).sum(), x.ppg_change.lt(0).sum())
print(x.ts_change_pp.count(), x.ts_change_pp.lt(0).sum())
```

## 4. Shot distribution

Zone attempts per game use all appearances including games without a shot.
The helper reconciles attempts to the player logs. Combine corner and arc
counts before computing overall three-point accuracy.

```python
from nba_hub.research import zones, PO
x = zones(2544, "2023-24", PO)
print(x)
threes = x.loc[["corner_3", "arc_3"], ["fga", "fgm"]].sum()
print(threes.fgm / threes.fga if threes.fga else None)
```

## 5. Play-type efficiency and frequency

Pool team stints for a single player. Use the existing six-category mapping.
For a single play type group by play_type instead. Share refers to the
recorded Synergy sample.

```python
import pandas as pd
from nba_hub.research import TABLES, RS
raw = pd.read_csv(TABLES["playtypes"]["path"])
x = raw.loc[(raw.season == "2023-24") & (raw.season_type == RS) &
            (raw.player_id == 2544) & (raw.type_grouping == "Offensive")]
if x.empty or x[["pts","poss","playtype_category"]].isna().any().any():
    raise ValueError("Missing play-type coverage")
g = x.groupby("playtype_category")[["pts","poss"]].sum()
g["ppp"] = g.pts / g.poss.where(g.poss > 0)
g["share"] = g.poss / g.poss.sum() if g.poss.sum() else None
print(g)
```

## 6. Clutch scoring with a local possession partition
See [possession setup and verification](docs/possessions.md) for the reviewed inputs and a regression example.

Requires data/hub/possessions/2023.parquet from the reviewed local import.
The example selects Q4 and all OTs, the last 120 seconds of each, down
one to three at possession start. Use low=0 and high=0 for tied possessions.
The unknown-lineup count covers the entire window across games. Do not
attribute those possessions to a player. Report small samples prominently.

```python
from nba_hub.research import close_scoring, RS
print(close_scoring(2544, 2023, RS, seconds=120, low=-3, high=-1))
```

## 7. Award cohort and coverage

This selects same-season All-NBA recipients. For ever-selected players,
drop the year filter and deduplicate NBA_ID before selecting game logs.
Keep unresolved names separate from the matched denominator.

```python
import pandas as pd
from nba_hub.research import TABLES, rates
a = pd.read_csv(TABLES["awards"]["path"])
a = a[(a.season == 2024) & (a.Award == "All-NBA")]
ids = a.NBA_ID.dropna().astype("int64").unique()
x = rates("2023-24").reindex(ids)
print(len(a), a.NBA_ID.isna().sum(), x.gp.isna().sum())
print(x[["name","ppg","ts"]])
```

For play-by-play joins, chart shards or matchup roles follow the
[archive extraction and matching recipes](docs/historical-archive.md).

## Player shooting FTA

Read the tracked season file directly, for example
`pd.read_parquet("data/shooting_fta/2026-27_RS.parquet").set_index("player_id")`.
Use shooting_fta / gp for attempts per game. For multiple seasons divide the sum
of shooting_fta by summed gp. Select _PO separately. Do not sum across both
the tracked and generated sources. Check coverage and negative other_fta
before analysis. See [refresh instructions](docs/analysis-hub.md#persistent-shooting-free-throws).

## Expected shooting FTA

Follow the [M1.6 input and scoring guide](docs/expected-shooting-fta.md).
For a player across seasons, sum `shooting_fta` and `expected` separately
over the same rows, then divide those sums. For per-game values divide each
sum by total games. State which seasons used fallback estimates.

## Current nine-category fantasy rankings

Read `data/fantasy_zscore_current.csv` and filter `qualified == True` for
the leaderboard. Inspect `through`, `max_team_gp` and `min_gp` for the
coverage date and eligibility cutoff. The daily master workflow publishes
the CSV after the regular-season game logs refresh successfully. To
recalculate from a local snapshot with a separate output path, run:

```bash
python scripts/fantasy_rankings.py --season 2026-27 --out /tmp/fantasy-rankings.csv
```

## Combine tracking partitions

Select the report in [the catalog](DATA_CATALOG.json). Read each compressed CSV separately and check its header against `columns` (report export) or `api_columns` (API). Select shared fields by name before concatenating, or retain the union and leave unavailable values null. Check uniqueness on season, season_type and player_id. Join reports on those keys and keep separate GP columns.
