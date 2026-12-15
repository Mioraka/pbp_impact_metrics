# High-pressure scoring

Start with [the GPT quick start](pressure-start.md) for source selection and access.
Use possessions-v1 for 1996–97 through 2025–26 and the tracked partition for 2026–27.

## Run a new question or replay an existing analysis

From the repository root, after installing the dependencies below, for example:

```sh
python -m nba_hub.possession_store fetch 2023
python -m nba_hub.pressure --years 2023 2023 --phase rs --periods late --seconds 120 --band -3 -1 1 --players 2544 --cohort all --drop 0 --gp 0 --charts none --out /tmp/pressure-a
python -m nba_hub.pressure --replay /tmp/pressure-a/settings.json --out /tmp/pressure-b
```

The example yields 9 games, 16 possessions and 8 points (37.5 PTS/75).
Keep the run directory and repository revision. Replay checks SHA-256 for the
analytical code, source tables and requested partitions before computing, then
compares all four CSV hashes. Use --folder to relocate identical partitions.
Hashes cover the numerical reports. Fonts, portraits and images can differ.
If inputs change, recover the original revision and data for a strict replay
or launch a fresh query with the desired settings and a different output path.
Use --help for supported options. The defaults below describe one historical study.

## Reproduce the First Team leaderboard

From the repository root, use Python 3.12 and GitHub CLI with repository read access.

```sh
python -m pip install -r requirements-possessions.txt
python -m nba_hub.possession_store fetch
python -m nba_hub.pressure
```

Skip fetch if the checked partitions already exist. The default is 1996–97 to
2026–27, regular season plus available playoffs, Q4 and every OT, last 24 seconds of each
period. Trailing 1–3 needs 15 possessions and tied needs 10. The threshold
only affects ranking. For example, Michael Jordan has 11 points on 10 tied
possessions across 9 games, or 82.5 PTS/75. This is a small sample.

The [reproduction workflow](../.github/workflows/pressure.yml) also runs manually
in Actions. It downloads v1, verifies all partitions, compares the default
query against the independent historical result and exports an English example.

## Modify the sample

```sh
# Full closing periods, both phases, default five-point bands, top 20
python -m nba_hub.pressure --seconds full --top 20 --out data/hub/full

# Two minutes, playoff games only, ever All-NBA, without season exclusions
python -m nba_hub.pressure --years 1996 2025 --cohort ever_all_nba --phase po --seconds 120 --drop 0 --gp 0 --out data/hub/post

# Three-player regular-season comparison in Q4 with three-point bins
python -m nba_hub.pressure --cohort all --players 893 2544 977 --phase rs --periods q4 --seconds full --band -6 -4 0 --band -3 -1 0 --band 0 0 0 --band 1 3 0 --band 4 6 0 --charts both --out data/hub/comparison

# One season. Disable career exclusions when the selection is too short.
python -m nba_hub.possession_store fetch 2023
python -m nba_hub.pressure --years 2023 2023 --cohort all --players 2544 --drop 0 --gp 0 --phase rs --seconds 120 --band -3 -1 1 --charts none --out data/hub/sample
```

--years takes inclusive starting years. --phase accepts rs, po or both.
--periods accepts late, q4, ot or all. --seconds accepts full or a nonnegative
integer. Repeat --band LOW HIGH MIN with disjoint inclusive integer ranges.
For 120 seconds default bands are −5…−1 and 0…+5, minimum 15. For other
non-24 windows they use minimum 100. Set minimums explicitly for exploratory work.

The Python entry point `nba_hub.pressure.pressure_scoring` returns scores,
season decisions and phase coverage. ID filters operate inside the chosen cohort.
Use --cohort all for unrestricted NBA IDs.

## Player selection and baselines

| Cohort | Membership and statistics |
|---|---|
| ever_all_nba_first | First Team at least once from 1996–97 through 2025–26 by default. Underlying legacy snapshot of 117 names, 55 mapped IDs, 663 regular-season records in coverage. Keep unmapped names without attributing events. |
| first_season | Same snapshot, only awarded player-seasons within the requested years. |
| ever_all_nba | Any All-NBA selection in data/award_history.csv, matched on NBA_ID. |
| all_nba_season | Only All-NBA award years, mapped from ending year to starting year. |
| all | Players with regular-season game logs in the selected years. |

The [First Team table](../scripts/pressure/first_team.csv) records selection
ending years from the project's historical awards through 2024–25 and Basketball
Reference for 2025–26. NBA IDs include the reviewed overrides for Barkley,
Drexler, Price, Wilkins, Ewing and Jokić. The [season input](../scripts/pressure/first_team_seasons.csv)
preserves the historical query's GP and displayed PPG precision. Refresh both
together and recheck the cohort before extending First Team coverage.
Other cohorts compute GP and unrounded PPG from regular-season game logs.
Unresolved award IDs cannot assign player exposure.

Default First Team reports cover 1996–97 through 2026–27. Use the four
regular-season rules below for pressure totals and career baselines.

1. Require 15 games in completed seasons. Waive this floor for 2026–27.
2. Require at least 20 PPG and a top-two team PPG rank.
3. Trim consecutive early seasons below 80% of the following PPG average
   and late seasons below 85% of the preceding average.
4. Below 65% attendance, require both MPG and PP75 to reach 85% of the
   reference group with higher PP75. Use team games to date this season.

Require at least one All-NBA First Team selection in 1996–97 or later
(ending year ≥ 1997) for default First Team reports. Apply this cutoff once
per player, independent of the query window. Earlier awards alone cannot
establish membership. Explicit legacy GP/drop benchmark runs retain the
original cohort.

Within the eligible First Team cohort, automatically retain any season with
All-NBA First or Second Team, regular-season MVP or Finals MVP. This overrides
all four screens for that season only, including the career baseline. Third
Team alone does not qualify. Apply the override after screening so neighboring
seasons are unchanged. Playoffs inherit the same final season decision.
Leaderboard sample thresholds still apply. No automatic bottom-two cuts
or named exceptions. Report partial coverage. Use eligibility.csv to audit
decisions. For 2026–27 use --years 2026 2026 --phase rs without --drop or --gp.

Use the nearest three completed seasons with 40+ GP in each direction,
requiring at least two on a side. Average season values with equal weights.
Compute references before exclusions. Screen availability first, scan the
remaining seasons inward from both career ends until the first pass or
insufficient reference, then enforce scoring role. A missing directional
baseline alone does not disqualify a player. A missing PP75 rate when an
injury comparison is required is flagged missing_rate. These are proxies
for scoring role and health. They cannot establish a medical diagnosis.

[scripts/pressure/prime_inputs.csv](../scripts/pressure/prime_inputs.csv)
contains the frozen First Team study inputs. GP, MPG, PPG and listed team
come from the historical sheet Raw Data through December 13, 2026. Rank
season PPG within the listed team among 15+ GP players in completed years
and all appearances this season. Ties share rank. Traded players use
season averages assigned to the listed team. Attendance uses team schedule
length, including shortened schedules. PP75 uses valid counted RS possessions
from v1 and the 358-game current snapshot. The latter has nine missing games.
When RS logs extend past December 13, rebuild current eligibility in memory
from logs and the tracked partition, assigning trades to the latest team.
Historical inputs stay frozen. When rolling over, finalize the snapshot and
update CURRENT and the default year range together.

Explicit --drop or --gp selects legacy eligibility. Use --years 1996 2025
--drop 2 --gp 40 --results inferred for the original benchmark. Use --drop 0
--gp 0 for unrestricted selection. Other cohorts retain legacy settings.
Same-season award restrictions follow these exclusions. Career PTS/75 uses
the same retained years and phase, across all periods and margins. A restricted
year range or phase yields a restricted baseline. Players whose careers began
before 1996–97 have partial coverage. Check eligibility.csv and coverage.csv.

## Counting and exports

Clock and margin are measured at possession start from the player's team
perspective. A qualifying possession includes its full event list. Count it once
per eligible lineup member and credit individual statistics only to their
recorded team and ID. Only counted possessions with valid starting lineups
enter player rates. Defensive exposure uses the reversed offensive margin.
See [metrics](../METRICS.md) and [restoration](possessions.md).

Game counts and wins use distinct games with qualifying offensive exposure
within each band. Recorded NBA game logs determine the winner. Games without
two consistent team results (one W and one L) count toward games but are
excluded from win rate and reported in unknown_results. Use --results inferred
only to reproduce the original 234-row benchmark from last-period margins
and possession scoring. A game may contribute to multiple bands.

Use ever_mvp, ever_all_star or ever_all_defensive for career membership,
or mvp_season, all_star_season or all_defensive_season for award years only.
The 1998–99 season has no All-Star selections. Award years use NBA IDs and
season ending year minus one. Eligibility cutoffs apply before award-year filtering.

For example, rank individual MVP seasons by true shooting in the last 120 seconds
of Q4 and overtime when trailing by 1–3. Require at least five games and 15 possessions.

```bash
python -m nba_hub.pressure --cohort mvp_season --phase rs --seconds 120 --band -3 -1 15 --drop 0 --gp 0 --min-games 5 --by-season --metric ts_pct --charts none
```

Season rows compete across years within each band. Career baselines pool
all retained seasons in the query, including the award restriction. Use
ever_mvp for a baseline including non-award years. Alternate metrics and
season rankings export CSV only. TOV% ranks ascending, other metrics descending.

Default output is data/hub/pressure. Use a separate --out per comparison.

- scores.csv includes every player-band pair, underlying counts and coverage.
- leaders.csv takes the top N qualified rows per band by unrounded PTS/75,
  then possessions and player name. Equal rates share a rank.
- eligibility.csv records exclusion reasons by player ID and starting year.
- coverage.csv reports phase totals, restored, estimated and team-only rows.
- settings.json records query options.
- --charts board, distribution, both or none controls PNG export. Chinese is
  the default. Install Noto Sans CJK or use --language en. Both charts accept
  `--portrait-style real` (default), `anime` or `none`. See the [portrait guide](../assets/portraits/README.md)
  for the index, custom directories, and missing-image behavior.
  The distribution plots each player's shares of points and offensive exposure
  across the selected bands before thresholds. More than six players are pooled.
  Summed player exposures count teammates separately.

Run `python -m unittest tests.test_pressure -v`. With all 30 partitions present,
the historical regression compares a SHA-256 over the original 234 sorted
player-band rows, including points, attempts, possessions, games, decisions,
wins and baseline counts. The default engine never silently downloads data.

## Chinese scatter template

With the verified v1 partitions, chart dependencies and Noto Sans CJK installed,
reproduce the 1997–2026 playoff view in an empty folder.

```sh
python -m nba_hub.pressure_scatter --out data/hub/scatter-cn
```

This preset ranks ten First Team alumni by playoff PP75. It combines ties
and deficits of 1–5 at possession start in the final 120 seconds of Q4 and
each OT. It uses the 15-possession minimum, legacy drop 2 and GP 40 rules.
Keep both run directories (po, rs), comparison.csv and scatter.png.

- Use Chinese headings, a white 2340 × 1800 canvas, pale grid and dashed teal
  lines at both axis midpoints. X is individual points per 75 team offensive
  possessions. Y is team win percentage in distinct qualifying games.
- Use anime portraits, pale blue #D7E8F6 background, white inner ring and
  navy #173653 outline. Missing portraits use initials. Override via
  `--portrait-style real` or `--portrait-style none`.
- Put the bold name over a teal label like **48.9分 (+63%)**. Calculate
  100 × (playoff pressure PP75 / regular-season PP75 − 1) before rounding.
  Pool all regular-season points and possessions in retained seasons.
  Use the comparison.csv field vs_rs_pct. Keep one explanatory note and
  the source line. Omit win counts, game counts and extra eligibility notes.
- For other playoff samples run pressure twice with identical eligibility
  and one band, changing only phase and output path. Verify eligibility.csv
  matches. Call `compare(po_leaders, rs_scores)` using pandas frames, then
  `render(data, path, heading=..., subtitle=...)` with updated Chinese captions.
  The renderer scales axes automatically unless limits are supplied. Pass
  offsets as NBA ID to (dx, dy) in points to avoid collisions.

## Current season and eligibility

Use repository partitions first, then existing project sources. Report any
remaining gaps without web research. Only missing chart headshots may be
sourced online. Check YEAR.coverage.json before reporting a complete season.

    python -m nba_hub.pressure --years 2026 2026 --phase rs --drop 0 --gp 0 --charts none

This example bypasses eligibility. Omit --drop 0 --gp 0 for the standard study.

## Award audit

scripts/pressure/prime_awards.csv uses starting years and NBA IDs. The historical
sheet's Historical Season Awards columns ALL_NBA_1, ALL_NBA_2, MVP and FMVP
supply 1996–97 through 2024–25. The 2025–26 entries use the repository's
player_award_selections_2025-26.csv and award_history.csv. Finals MVP for
2025–26 is unverified and left blank. Only Wembanyama from this cohort
appeared in those Finals and he already qualifies by First Team selection.
Append confirmed results at season end, including standalone Finals MVP rows.
Check five selections per team and one winner per MVP award before finalizing.
In eligibility.csv compare screen_reason with reason. qualifying_awards lists
all matched honors and award_override flags newly retained rows. The override
does not change award-specific cohort membership or leaderboard sample sizes.
