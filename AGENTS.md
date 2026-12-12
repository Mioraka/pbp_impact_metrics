# NBA research in PBP Impact Stats

[High-pressure scoring](docs/pressure.md) uses the verified possessions-v1 GitHub Release. For missing seasons, use `python -m nba_hub.possession_store fetch 2023` with the required starting years, or omit years for all 30. Run `python -m nba_hub.pressure` for the First Team leaderboard. No web search is needed.


Start at the repository root. Read the relevant entry in [DATA_CATALOG.json](DATA_CATALOG.json),
then [METRICS.md](METRICS.md) and the closest example in [QUERY_RECIPES.md](QUERY_RECIPES.md).
Use Python 3.12 with requirements-analysis.txt. No build is required for tracked research tables.

## Choose the smallest sufficient source

| Question | First choice | Checks |
| --- | --- | --- |
| Team impact, on/off, relative ratings | impact | Filter season, phase, metric and status. Keep team stints. Use tracked only for the selected RS sample. |
| Points, shooting, game counts, playoff changes | game_logs | Combine attempts before percentages. Check missing values and distinct games. |
| Season awards | awards | Ending year and NBA_ID. Deduplicate recipients before joining. |
| Shot distribution or play types | zones or playtypes | Separate phases. Weight by attempts or possessions. |
| Shooting fouls | ft_player, ft_team or ft_league | Compare like sources and coverage. Legacy tables are frozen. |
| Clutch, margins, lineups | possessions | Use the reviewed master. Report counted possessions, games and estimates. |
| Raw events, matchups, coordinates | archive_* | Read docs/historical-archive.md and nba_hub/archive_catalog.json before extraction. |

For high-pressure scoring, read [the possession pipeline](docs/possessions.md) first. It gives exact saved filenames, hashes, offline reconstruction and checked season retrieval.

## Access and validation

1. Honor the requested source, phase, cutoffs and method. Otherwise use regular
   season for a single unspecified phase and state it. Show both phases separately
   for postseason comparisons. Never silently impose games or minutes thresholds.
2. Read data/freshness.json and inspect actual relevant partitions and dates.
   The catalog describes a snapshot. Report incomplete current seasons, missing
   games and limits of selected cohorts. Do not label a cohort ranking league-wide.
3. Use existing local files for statistics. Generated tables require a local build
   or an already available artifact. See docs/analysis-hub.md. Check data/hub/catalog.json
   when present. For local or external_local inputs use the supplied location.
   No Hugging Face downloads or remote scans. When input is absent, report its
   path and required season and phase. Never silently substitute a different feed.
   Do not run network refreshes, modify workflows or publish private data for a query.
4. Verify actual schema, ID namespace, units and key uniqueness. Preserve
   ten-digit game IDs. Validate join cardinality, compare row counts, audit
   unmatched IDs and never infer a player from a name shared by multiple people.
   Reconcile counts with a second local source where possible.
5. Return the source, sample, filters, denominator, period of coverage and
   important exclusions. Rank on full precision. Round only the displayed output.

When changing a dataset contract, update the root catalog, metric definitions
and affected recipes. Run python -m unittest discover from the repository root.
