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

### Pressure report conventions

The pressure module uses counted offensive exposures and full-possession scoring
as above. TS% = 50 × PTS / (FGA + 0.44 × FTA). TOV% is per offensive possession.
AST and OREB are totals. Win% uses distinct game/team results in the tracked
game logs, leaving conflicting or absent results unknown. This can differ from
legacy final-margin reconstruction. Undefined ratios are blank.

Eligibility requires an RS appearance in the tracked logs, even for playoff splits.
Rank full-precision RS PPG within requested years by NBA ID, earlier years first on
ties. Drop the requested lowest seasons before testing minimum GP, then apply
award membership (ending year = start + 1). This avoids merging namesakes such
as Patrick Ewing (121) and the 2010–11 player (201607). First Team comes from
the saved All-NBA First Team close-scoring query, Historical Season Awards through
2025 plus the 2026 Basketball Reference selection. Its 117 recipients include
55 mapped IDs. Missing IDs never join. Other cohorts use award_history.csv.

Career PP75 pools all periods and margins in the same eligible seasons and
phase selection, including for a by-season leaderboard. Change is 100 times
the ratio to that baseline minus 100. Coverage starts in 1996–97, so careers
can be partial. Rank before rounding, lowest first for turnover rate.
