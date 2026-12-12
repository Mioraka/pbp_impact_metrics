# Offline NBA query recipes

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

## Pressure reports

Install requirements-possessions.txt and [verify the partitions](docs/possessions.md).
Run from the root. Bash expands the year range. Use separate output folders per query.

```sh
python -m nba_hub.pressure {1996..2025} --phase both --award 'First Team' --drop 2 --minimum 40 --seconds 24 --low 0 --high 0 --min-pos 10 --out /tmp/tied
python -m nba_hub.pressure {1996..2025} --phase rs --award All-NBA --mode season --by-season --seconds 120 --low -3 --high -1 --min-pos 15 --top 20 --out /tmp/trailing
python -m nba_hub.pressure 2022 2023 --players 2544 201939 --phase po --period ot --low -5 --high 5 --metric ts_pct --out /tmp/ot
```

Default RS, Q4 plus OT (late), full period, trailing 1–3. Use q1 through q4, ot,
all or late. Clock and margin limits are inclusive. Both pools RS and PO explicitly.
Players are numeric NBA IDs. Award choices are All-NBA, All-Star, All-Defensive,
MVP and First Team. Ever uses all recorded award years. Season restricts exposure
and baseline to selection years. No GP or low-season exclusion by default.
Use --min-games and --min-pos for leaderboard thresholds only.

players.csv holds all positive-exposure rows. leaderboard.csv and leaders.png
show the top qualifying rows. Orange dots mark eligible career PP75.
eligibility.csv covers RS player-seasons, coverage.csv counts whole-window
lineup exclusions and all estimates, unmatched.csv lists award records lacking
a selected RS player ID, and query.json captures filters. Use --help for metrics.
Inspect coverage and sample size before interpreting small differences.
