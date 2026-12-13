# Expected shooting free throws · M1.6

Use this model for NBA regular seasons from 2015–16. It estimates how many
shooting free throws a player would receive at their observed field goal
volume and shot profile. It is a same-season comparison. It cannot identify
officiating bias or forecast future playing time.

For recorded attempts alone, use the [shooting FTA tables](analysis-hub.md#persistent-shooting-free-throws).
For the exact estimator and validation snapshot, see
[the model implementation](https://github.com/Mioraka/NBA_Expected_FT_Model/tree/1d9fd78239c8a71f3e5dfa065309835425cfab9d).

## Inputs in this repository

Join on NBA player ID and season, filter to regular season and combine team
stints before calculating shares. The year in event filenames and the
historical counts is the season's starting year. Use the label 2015-16 for
2015 and season_end_year 2016. Check [refresh dates](../data/freshness.json)
and actual partitions for mismatched cutoffs.

| Input | Calculation |
|---|---|
| [Player shooting FTA](../data/shooting_fta) | Use YYYY-YY_RS.parquet. Response is shooting_fta = fta2 + fta3 including and-ones. Exposure F is fg2a + fg3a. Require positive GP and F. Exclude other free throws. |
| [Shot zones](../data/nba-shotdetail-player-season-shot-zones.csv) | Normalize FGA across 0_3, 3_10, 10_16, 16_to_3p, arc_3 and corner_3 in that order. Use five orthonormal Helmert contrasts. |
| [Offensive playtypes](../data/nba_player_playtypes.csv.gz) | Divide each playtype's attempts by the sum over all 11 offensive playtypes. Keep Cut, Handoff, OffRebound, PRBallHandler, PRRollMan and Postup. |
| [Drives](../data/player_tracking/Drives) | D equals (drives − drive_passes − drive_tov) per tracking game divided by F per shooting-table game. Use D and D squared. |
| [CatchShoot](../data/player_tracking/CatchShoot) | Divide catch_shoot_fga per tracking game by F per shooting-table game. Subtract arc and corner three-point shares. |
| [Passing](../data/player_tracking/Passing) | Seasonal component uses (passes_received − passes_made) per tracking game divided by 50. Pooled component substitutes log((F / GP) / 15). |
| [Historical counts](../data/shotdetail/action_counts_2015_25.csv) | 5,938 regular-season player profiles, 2015–16 through 2025–26. Unique key (y, id). Counts match the model's bundled CSV byte for byte at the cited revision. |
| [Current events](../data/shotdetail/regular_season/2026.parquet) | Group by PLAYER_ID. Verify unique GAME_ID and GAME_EVENT_ID pairs, shot classification and latest GAME_DATE. |

The historical counts come from [the regular-season NBA archive](https://github.com/shufinskiy/nba_data/tree/46488f0f8e1cab58fc1256511ea808166a443a15/datasets).
Rebuild using the model's export_shot_types.read_year and m16.summarize.
The historical CSV contains aggregates. Raw historical events are external.
The runner reads daily events first, then an optional raw shot folder,
then the bundled historical counts. Compare copies before reproducing the run.

## Five action features

Divide each count by all recorded attempts in that player's ShotDetail
snapshot. Include unselected actions in the denominator. Keep full precision.
The PBP exposure may differ from this denominator. Never infer a technique
for a foul without a recorded FGA.

| Column | Exact ACTION_TYPE after trimming and lowercasing |
|---|---|
| turn_hook | turnaround hook shot |
| dunk | cutting dunk shot, running dunk shot, dunk shot |
| layup | layup shot |
| finger | driving finger roll layup shot |
| floater | driving floating jump shot |

For finger and floater separately, regress share on 1, D and D squared by
ordinary least squares within each season on training players only. Use
observed share minus fitted share for each player, including held-out players.
Use the other three shares directly. A valid snapshot with no matching action
gives a zero count. Missing snapshots do not imply zero counts.

## Estimation and interpretation

Each component fits a penalized Poisson model with log(F) as an offset,
an unpenalized intercept per season, 15 core slopes and five action slopes.
For S seasons, add 5S times the sum of squared core slopes plus 1.25S times
the sum of squared action slopes to the negative log likelihood.

The seasonal fit uses the scored season alone. The pooled fit shares slopes
across available years from 2015–16 through the scored season. Combine
predicted counts as 0.75 × seasonal + 0.25 × pooled. With no earlier usable
season, use the seasonal fit alone. M1.5 omits the five action predictors.
M1.4 remains available for reproducing older analyses with its own cohort.

Report actual, expected, actual − expected, GP, season and model. Divide
summed actual by summed expected for a multi-season ratio. A ratio of 1.10
means 10% more shooting attempts than expected. For per-game results divide
each sum by total GP over exactly the same rows.

## Run and recover

Use sibling checkouts of this repository and NBA_Expected_FT_Model with
NumPy, pandas, SciPy and PyArrow. Run from the PBP Impact Stats root.

```bash
cmp data/shotdetail/action_counts_2015_25.csv ../NBA_Expected_FT_Model/data/processed/action_counts_2015_25.csv
python ../NBA_Expected_FT_Model/scripts/tracking_benchmark.py data > m16.csv
python ../NBA_Expected_FT_Model/scripts/tracking_benchmark.py data --validate --as-of 2026-12-13
```

The first Python command scores the eligible members of the nine named
holdouts. The second reproduces validation with the December snapshot.
Use a date matching the snapshot. For current results omit --as-of.
Inspect stderr, model, pool_seasons and seasonal_weight before interpreting output.

- **Stale or missing actions.** The current feed has a seven-calendar-day
  tolerance relative to Toronto's run date. Refresh daily events or supply
  dated 2026.parquet via --shot-folder. If actions remain unavailable,
  use the reported M1.5 estimate for the affected player or season.
- **Historical gaps.** Missing actions exclude those profiles from M1.6
  training. Missing earlier core files skip the affected season with a
  warning. Report the actual history used.
- **Missing core inputs.** Both models need the first six inputs above.
  Ineligible players are omitted. Restore missing tables or final-season
  files from a matching snapshot. Use --end 2025 for completed seasons only.
  Do not fill missing profiles with zero or carry over prior-year values.
- **Duplicate or malformed events.** Restore the validated source before
  rerunning. Do not bypass the event checks.

## Validation reference

[Matched validation results](https://github.com/Mioraka/NBA_Expected_FT_Model/blob/1d9fd78239c8a71f3e5dfa065309835425cfab9d/data/processed/m16_validation.csv)
use five player-ID folds across years, excluding the nine comparison players.
Across 4,655 completed player-seasons M1.6 scored 22.120 MAE against 22.911
for M1.5. Partial 2026–27 scored 9.961 across 335 players. Keep partial and
full-season totals separate. Action labels shifted across eras and model
selection reused these seasons. See [the model notes](https://github.com/Mioraka/NBA_Expected_FT_Model/blob/1d9fd78239c8a71f3e5dfa065309835425cfab9d/README.md)
for window, weight and feature comparisons.
