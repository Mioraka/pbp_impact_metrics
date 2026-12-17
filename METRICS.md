# NBA metric definitions

Use the stored provider value for an existing metric. For a new calculation
record the formula, numerator, denominator, sample and units. The [provider
mapping](data/metric_definitions.csv) covers base PBPStats fields. Check
[DATA_CATALOG.json](DATA_CATALOG.json) for the grain of each table.

## Aggregation and scoring

All ratios here are fractions unless labeled per 75, per 100 or percentage
points. Format 0.625 as 62.5%. The zones CSV stores FG% on a 0–100 scale.
Return null for missing inputs or zero denominators. Sum valid counts before
division. For incomplete coverage, disclose any restricted sample.

| Metric | Calculation and interpretation |
| --- | --- |
| GP, PPG, per 36 | Distinct game IDs with an appearance. PPG = total PTS / GP. Per 36 = 36 × total / played minutes. Use minutes with the correct player or team scope. |
| FG%, 2P%, 3P%, FT% | FGM/FGA, (FGM−3PM)/(FGA−3PA), 3PM/3PA, FTM/FTA. |
| eFG%, box-score TS% | (FGM + 0.5 × 3PM)/FGA and PTS/[2 × (FGA + 0.44 × FTA)]. The latter estimates trips. PBPStats TsPct uses the provider's definition. |
| Shot share, 3PAr | Zone FGA / all FGA, 3PA / all FGA. Include unclassified attempts in the denominator. |
| FTr | FTA/FGA. Distinguish FTM/FGA if requested. |
| Shooting FT splits | FTA2 = 2 × two-point shooting fouls drawn − two-point and-ones. FTA3 = 3 × three-point shooting fouls drawn − 2 × three-point and-ones. Other FTA = FTA − FTA2 − FTA3. |
| Shot-specific rates | FTA2/2PA and FTA3/3PA. Share from threes = FTA3/(FTA2 + FTA3). Check team-minus-player attempts in ft_league. |
| Play-type PPP and share | Sum play-type points / sum play-type possessions. Share = category possessions / all recorded play-type possessions for the same sample. Avoid averaging PPP or percentiles. |
| Change | Relative change = new / baseline − 1. For percentage-point changes use 100 × (new fraction − old fraction). Avoid relative changes around zero or across a sign change. |

## Team impact

The canonical impact table measures team performance while the player is
on or off court. Each metric/status row repeats stint counts. Select one
row per player, team, season and phase before totaling minutes or volume.
Do not sum game counts across traded stints without checking distinct games.

| Metric | Definition |
| --- | --- |
| ORtg | 100 × team points / team offensive possessions. Label is Pts per 100 Possessions. |
| DRtg | 100 × opponent points / team defensive possessions. Label adds - Defense. Lower is better. |
| Net rating | ORtg − DRtg for the same status. |
| Relative to league or team | PlayerValue − LeagueAverage or TeamAverage in the same season, phase and metric. For defense a negative difference favors the team. For positive defensive advantage explicitly use league − DRtg. |
| On/off swing | Read PlayerValue where Court Status is On-Off. Direction is On minus Off. Provider rounding may differ from subtracting displayed values. No league difference applies to On-Off. |
| Net swing | Offensive swing − defensive swing. Positive means higher net rating with the player on court. |

Prefer the original baseline for each season. For multiple stints weight
offensive rates and their benchmarks by OffPoss_On or OffPoss_Off and
defensive rates by DefPoss_On or DefPoss_Off. Compute each status separately.
A missing benchmark stays null. Team on/off is descriptive and affected by
lineups and opponents.

## Possessions and close games
[Recovery rules](docs/possessions.md) restrict estimated_count to unfiltered volume and team_reconstructed to team context. Player splits accept only original or same_game_lineup rows with valid lineups.

For the reviewed master select counted=true for the denominator. Player
offense requires membership in offense_players, defense in defense_players.
Count each eligible possession once before expanding events. Use the player's
own event totals. Separate unknown lineups, estimated counts and restored
periods. An estimated team possession alone cannot establish player exposure.

| Metric | Definition in the event sample |
| --- | --- |
| PP75, FGA/pos | 75 × player points / eligible offensive possessions, player FGA / eligible offensive possessions. |
| TOV%, STL% per possession | Player turnovers / on-court team offensive possessions, player steals / on-court team defensive possessions. Label these denominators. A box-score turnover estimate instead uses TOV/(FGA + 0.44 × FTA + TOV). |
| AST%, BLK% | Player assists / teammates' made field goals while on court. Two-point block rate = player blocks on two-point attempts / opponent two-point attempts while on court. Requires shot linkage. |
| OREB%, DREB% | Player rebounds of the specified type / available rebounds at that end while on court. Use team OREB + opponent DREB for offense and team DREB + opponent OREB for defense, under the same rebound eligibility rule. |
| Game win rate | Distinct qualifying games won / distinct qualifying games with a known final result. Match the correct team and report any unknown results. |

The close_scoring recipe uses possession start, offense-relative start_margin,
and centiseconds remaining. Negative means trailing. A last-120-second
window includes start_cs from 0 through 12000 in each eligible period.
Period 4 is Q4, 5 and higher are overtime. The recipe credits the full
eligible possession. For event-time queries filter the event clock and
margin explicitly and describe the denominator separately. Compare PP75
against a career baseline with the same season eligibility and phase.

### Pressure exports

The [pressure engine](docs/pressure.md) reports percentages on a 0–100 scale
and FGA per possession as a ratio. Zero denominators yield missing values.
Career change is 100 × (pressure PTS/75 ÷ baseline PTS/75 − 1).
AST% divides assists by teammate field goals made. STL% and TOV% use defensive
and offensive possessions respectively. Rebound rates use observed player
rebound events at the corresponding end. The master lacks event-level shot IDs.
For two-point BLK%, identify blocked twos when the offense has no missed threes
on that possession. If missed twos and missed threes coexist on a possession
with a player block, report ambiguous_blocks and leave that player's band BLK%
undefined. n_blk retains the full count. Rates are calculated before rounding.

### Player shooting free throws

In shooting_fta, gp counts player appearances across stints. shooting_fta = fta2 + fta3
counts awarded shooting attempts including and-ones. other_fta = fta − shooting_fta.
Flag negative residuals as source inconsistencies. ftr2 and ftr3 use the corresponding
recorded attempts. share2 and share3 use shooting_fta. Undefined rates are null.

### Expected shooting free throws (M1.6)

Use the [M1.6 methodology](docs/expected-shooting-fta.md) for regular-season
estimates from 2015–16. The model estimates shooting FTA at observed FGA.
Compare actual to expected using the ratio of sums. Report model, coverage
and any M1.5 fallback. The historical action counts use season starting year
`y`, NBA player `id` and all recorded FGA as `attempts`. The five selected
counts cover only a subset of those attempts.

## Nine-category fantasy rankings

The daily CSV uses current regular-season game logs and combines traded stints
by NBA player ID before calculating per-game rates. The minimum GP is
`ceil(50 × max_team_gp / 82)`, where `max_team_gp` is the largest completed
regular-season team game count in those logs. Every player faces the same
daily cutoff. The CSV includes numeric scores for all players and ranks only
for eligible players. Ties share the same rank.

The scoring model uses the equally weighted mean of 3PM, PTS, REB, AST, STL,
BLK, inverted TOV, volume-adjusted FG% and volume-adjusted FT% z-scores. Each
counting category uses the reference mean and sample standard deviation.
For shooting, the baseline is the reference players' attempt-weighted
percentage using their per-game attempts. The numerator is the player's
per-game makes minus their per-game attempts times that percentage. The
denominator is the sample standard deviation of the same shooting impact
among the reference players. A category with zero or undefined standard
deviation contributes zero.

The daily implementation first scores the qualifying pool against itself,
then uses the 150 highest preliminary scores as the final reference group
(or all qualifiers when fewer than 150 qualify). Player ID breaks ties at
the reference cutoff. The historical workbook stores calculated values.
The 2025–26 sheet reproduces the seven counting-category z-scores from its
150 highest-ranked eligible players using sample standard deviations. The
shooting numerators also match using the sheet's per-game attempts and
reported percentages. The original reference selection procedure and the
two shooting standard deviations could not be recovered from the stored
values. The two-pass rule and shooting denominator above define the daily
implementation.

### Refresh the historical fantasy Google Sheet

The daily job publishes [the CSV](data/fantasy_zscore_current.csv). Updating
**1980 to 2027 Fantasy Basketball Data** in Google Drive is a separate step.
Use **Raw Data** for the regular season. Leave postseason and analysis tabs intact.

1. Check [freshness](data/freshness.json) for game log and fantasy ranking status.
   Inspect the CSV's season, through date, max_team_gp and min_gp. Compare the
   cutoff with the latest completed games and the note on AA1. A skipped run
   can leave an older CSV in place. Never advance the date beyond the input.
   If logs are newer, run
   `python scripts/fantasy_rankings.py --season 2026-27 --out /tmp/ranks.csv`
   with the target season and current data/nba_player_game_logs.parquet.
2. Save a recoverable workbook version. Read A:AO including formulas. Filter
   A by season end year (2027 for 2026-27). Rows are interleaved across years.
   Match one CSV player_id to one row using a verified name crosswalk.
   Normalize accents for lookup only. Keep display names, resolve collisions
   manually and investigate missing players before removing any rows.
3. Update existing rows and insert verified newcomers once. A:C contain end
   year, full season (2026-2027) and player name followed by " - 2027".
   D:G contain name, age, team and GP. H:Y are MIN, FGM, FGA, FG_PCT, FG3M,
   FG3A, FG3_PCT, FTM, FTA, FT_PCT, OREB, DREB, REB, AST, STL, BLK, TOV, PTS.
   Supplement missing columns from matching regular-season logs and player
   metadata through the same cutoff. Combine stints, divide totals by GP and
   compute percentages from total makes and attempts. Use one decimal for
   per-game stats and three for percentages. Preserve verified ages and check
   team changes. Set AN for first-year players using historical appearances
   and the Rookies tab. Stop if required source fields are unavailable.
4. Write Z as 1 or 0 from qualified, AA from average_9_cat_value and AB
   from season_rank. Assign unqualified rows the season qualifier count plus
   one in AB. Map AD:AL to fg3m_z, pts_z, reb_z, ast_z, stl_z, blk_z, tov_z,
   fg_pct_z and ft_pct_z. Keep nine decimal places for scores. AM is the
   mean of AD:AK rounded to six decimals. Use unrounded inputs for calculations.
5. When scores or eligibility change, recompute AC across all years as one
   plus the number of qualified scores strictly higher than each qualified
   score. Unqualified rows share the total qualifier count plus one. Preserve
   prior season values outside AC. Keep entire rows together when sorting by
   AC then descending AA. Preserve formatting and verify AO ranks all players
   within season, including unqualified players. Extend bounded ranges if needed.
   Example for AO2, filled down with relative row references:

   `=IFERROR(RANK.EQ(AA2,FILTER($AA$2:$AA,$A$2:$A=A2)),"")`

6. Read back every target row. Verify unique identities, GP, eligibility,
   nine scores, AA and AB against the CSV within 1e-8 for scores. Check AC,
   AO, old season counts and formulas. Record the source cutoff, player count,
   qualifiers and threshold in a note on AA1. If the snapshot already matches,
   skip rewriting the rows.

December 2026 verification example — the December 13 snapshot contained 495
players, 303 qualifiers, a 16-game minimum and a team maximum of 26 games.
The December 17 refresh skipped rankings after game log collection failed.


## Individual defensive events

In player_league_master.parquet, select one row per Season, SeasonType,
Player_id and Team_id. BLK and DGT are individual counts. BLK/100 and
DGT/100 equal 100 times the corresponding count divided by DefPoss_On.
They repeat across all metrics and court statuses. For traded players sum
counts and possessions before division. Require complete data for every stint.
Null means unavailable, including zero exposure and mismatched game counts.

Use the positive-minute player games underlying career stints. The official
game log supplies BLK, including scoring corrections. The historical DGT
index uses NBA Stats EVENTMSGTYPE 7 and EVENTMSGACTIONTYPE 2 through 2024–25,
then NBA CDN defensive goaltending violations for the 2025–26 regular season.
Each compressed line has a game ID and a list of defender IDs with repetitions.
An empty list means no recorded DGT. Negative team IDs mark unattributed calls
and suppress affected players' DGT. Missing games also suppress DGT.
Run scripts/extract_rim.py with nbastats.parquet and NBA CDN 2025.parquet
in the working directory and move dgt.txt to data/rim/dgt-history.txt to
regenerate. The daily refresh retries missing NBA CDN games and revisits
the three latest games before building the master. See rate_coverage in
data/canonical_master.json for non-null stint counts.

## Committed fouls, violations and block recovery

Use one row per stint as above. Each count also has a /100 column.
PF uses official game-log personal fouls, including offensive fouls.
PF, SHOOT_FOUL, DEF_3SEC and BLK_REC use DefPoss_On. OFF_FOUL and TRAVEL
use OffPoss_On. Counts overlap. A defensive three-second technical is
separate from personal fouls. DEF_3SEC begins in 2001–02.

NBA Stats uses the committing player for foul actions 2/29 (shooting),
4/26 (offensive), 17 (defensive three seconds), and turnover action 4
(travel). NBA CDN uses personId on the corresponding foul or turnover.
Unattributed team violations suppress the affected player's metric.

BLK_REC counts a blocked attempt recovered by any member of the blocker's
team or awarded to it as a team rebound. BLK_REC% is 100 * BLK_REC / blocks with known outcomes
and is null when no outcome is known. NBA Stats uses the next rebound or jump-ball
winner in the same period. If a rebound is logged one action late, its
event number must fall between the block and the intervening play.
NBA CDN matches the blocked shot action number to shotActionNumber on
a unique rebound. Exclude unresolved plays individually. Count known outcomes even when the
official block count differs. BLK_REC and BLK_REC% use the available plays
without a minimum coverage requirement. The preexisting BLK_REC/100 still
requires complete matching because its denominator covers the full stint.

Rebuild data/rim/historical-events.csv with scripts/historic_events.py
using the two local archives described above, DuckDB, PyArrow and pandas.
For the playoff supplement use event_counts.import_cdn on po_2025.parquet
and serialize the returned mapping to data/rim/counts-playoffs.json.
The scheduled refresh adds newly available games to counts-live.json.
Only use complete stints in aggregate rates. Missing events do not imply
zero. Players with no official blocks have zero recoveries.
