# NBA research in PBP Impact Stats

## Start here

For research, use the [source map](#choose-the-smallest-sufficient-source) and [validation rules](#access-and-validation). The First Team screens below apply to high-pressure reports. For code changes, follow the affected row and run tests from the repository root.

| Area | Implementation | Focused unittest modules under tests |
| --- | --- | --- |
| Daily refresh and recovery | [Orchestration](scripts/daily_data.py), [staged inputs](scripts/staged_feeds.py) | test_daily_refresh, test_daily_coverage, test_feed_recovery |
| On/off and award careers | [Tracked](scripts/refresh_current_season.py), [career](scripts/coverage_refresh.py), [combined](scripts/canonical_master.py) | test_advanced_master, test_daily_coverage, test_research |
| NBA logs and shots | [Logs](scripts/pull_player_game_logs.py), [CDN](scripts/live_fallback.py), [shots](scripts/refresh_shotdetail.py) | test_live_fallback, test_shot_events, test_rim_rates |
| Play types and tracking | [Synergy](scripts/pull_playtypes.py), [tracking](scripts/pull_tracking.py) | test_playtypes, test_tracking |
| Derived tables and shooting FTA | [Hub](nba_hub/build.py), [splits](nba_hub/pbp.py), [partitions](nba_hub/shooting_fta.py) | test_hub, test_archive |
| Possessions and pressure | [Store](nba_hub/possession_store.py), [current parser](scripts/possessions/update.py), [engine](nba_hub/pressure.py) | test_possessions, test_pressure, test_pressure_scatter |
| Charts and portraits | [Rendering](nba_hub/pressure_scatter.py), [loader](nba_hub/portraits.py) | test_pressure_scatter, test_portraits |

Use [local setup and full checks](README.md#start-locally). For example, run `python -m unittest tests.test_playtypes -v` for the collector alone. Snapshot tests require tracked data. Report missing inputs separately from test failures. The [workflow map](README.md#workflows) identifies scheduled and manual jobs. Check the workflow YAML before changing triggers.

### Diagnose incomplete updates

- Read the failing step and per-dataset status in `data/freshness.json`. A recent check time can accompany stale data. Compare last success with the latest game in each affected partition.
- Game logs feed shots, rim events, fantasy rankings and award careers. The tracked master feeds league volume and award careers. The canonical build needs successful logs, tracked master and award careers. Preserve successful independent outputs.
- For current possessions inspect `data/hub/possessions/YYYY.coverage.json`. Missing finals and failed corrections can overlap. A failed correction can leave an older verified game in place. Verify the Parquet and disclose gaps before reporting rankings.
- Keep experiments in temporary outputs. The daily runner stages files and restores failed paths in its checkout. Use a clean worktree for ingestion.

## Research source priority

Use tracked repository data and verified repository releases first. For gaps,
use existing project files, saved query packages and previously approved
spreadsheets. State the fallback and its coverage. If these sources cannot
answer the requested analysis, report the missing years, fields or games.
Do not search the web, download external archives or launch ad hoc provider
requests to fill research gaps. The sole research exception is a missing
player headshot needed for a particular chart. Check local portraits first
and record the image source. Existing scheduled ingestion is separate from
analysis.

## High-pressure scoring, clutch and late-game player comparisons

Default First Team reports cover 1996–97 through 2026–27. Use the four
regular-season rules below for pressure totals and career baselines.

1. Require 15 games in completed seasons. Waive this floor for 2026–27.
2. Require at least 20 PPG and a top-two team PPG rank.
3. Trim consecutive early seasons below 80% of the following PPG average
   and late seasons below 85% of the preceding average.
4. Below 65% attendance, require both MPG and PP75 to reach 85% of the
   reference group with higher PP75. Use team games to date this season.

Within the career First Team cohort, automatically retain any season with
All-NBA First or Second Team, regular-season MVP or Finals MVP. This overrides
all four screens for that season only, including the career baseline. Third
Team alone does not qualify. Apply the override after screening so neighboring
seasons are unchanged. Playoffs inherit the same final season decision.
Leaderboard sample thresholds still apply. No automatic bottom-two cuts
or named exceptions. Report partial coverage. Use eligibility.csv to audit
decisions. For 2026–27 use --years 2026 2026 --phase rs without --drop or --gp.

Use `python -m nba_hub.pressure` for possession-start analysis. Start with
[the GPT quick start](docs/pressure-start.md). Consult the engine guide only as needed. The First Team leaderboard
is one example. Recompute each new question from the requested inputs.

1. Map the request to explicit season start years, RS/PO, periods, clock,
   player-relative margin bands, player IDs or cohort, GP, excluded seasons,
   minimum possessions/games, metric and career baseline. For an unrestricted
   player use `--cohort all --players ID --drop 0 --gp 0`. Use explicit bands.
   Distinguish ever-selected from award-season membership. Never apply the
   example's exclusions to an unrelated question without disclosing them.
2. For 1996–2025 only, fetch missing years from the pinned possessions-v1 release with
   `python -m nba_hub.possession_store fetch 2023` (replace with needed years).
   Verify existing files with `python -m nba_hub.possession_store verify 2023`.
   Use recorded results. Reserve inferred outcomes for historical replication.
3. Write to a separate --out directory. Inspect eligibility.csv, coverage.csv
   and scores.csv, including unknown_results and restored counts. Report scope,
   exclusions, games, exposures, denominators and partial career coverage.
   Retain settings.json and the exact command with the report.
4. For exact reproduction use --replay with a fresh --out. For changed questions
   start a new run using the saved options as a reference. Never reuse old
   rankings as new results. If event-time scoring or another unsupported
   definition is requested, explain the scope difference before adapting it.

For other research start at the repository root. Read the relevant entry in [DATA_CATALOG.json](DATA_CATALOG.json),
then [METRICS.md](METRICS.md) and the closest example in [QUERY_RECIPES.md](QUERY_RECIPES.md).
Use Python 3.12 with requirements-analysis.txt. No build is required for tracked research tables.

## Choose the smallest sufficient source

| Question | First choice | Checks |
| --- | --- | --- |
| Team impact, on/off, relative ratings | impact | Filter season, phase, metric and status. Keep team stints. Use tracked only for the selected RS sample. |
| Points, shooting, game counts, playoff changes | game_logs | Combine attempts before percentages. Check missing values and distinct games. |
| Season awards | awards | Ending year and NBA_ID. Deduplicate recipients before joining. |
| Shot distribution or play types | zones or playtypes | Separate phases. Weight by attempts or possessions. |
| Shooting fouls | shooting_fta for persisted players, ft_team or ft_league | Compare like sources and coverage. Legacy tables are frozen. |
| Clutch, margins, lineups | possessions | Use the reviewed master. Report counted possessions, games and estimates. |
| Raw events, matchups, coordinates | archive_* | Read docs/historical-archive.md and nba_hub/archive_catalog.json before extraction. |

For reconstruction, hashes and season retrieval, see [the possession pipeline](docs/possessions.md).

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

## Player portraits

For new and revised anime portraits, publish only a 512 × 512 WebP in `assets/portraits/anime/<NBA_ID>.webp`. Preserve all existing PNGs unchanged. Update the index path, SHA-256 and gallery links together. The automated anime_512 previews only reflect legacy PNGs and may show outdated designs.

For anime headshot creation, edits, reviews or player batches, first read the
[anime art direction and GPT workflow](assets/portraits/ANIME.md). In
Antigravity/Gemini sessions, also use the
[anime-portraits skill](.agents/skills/anime-portraits/SKILL.md), which maps
that guide to `generate_image` and bundles a shared preview/publish helper
script. Inspect the actual approved portraits linked there and the current
player asset before generating. Use the
[visual catalogue](assets/portraits/GALLERY.md) to select references. Keep
drafts separate from approved assets. These art instructions do not change
chart defaults.

For player charts, use the offline loader in [nba_hub/portraits.py](nba_hub/portraits.py).
Use real headshots by default, anime only on request, and none for text-only output.
Match by NBA player ID. Read [portrait coverage](assets/portraits/index.csv) and
[usage](assets/portraits/README.md). Keep player names visible when images are
missing. Never drop rows, substitute another style or change scoring for artwork.

## Chinese high-pressure scoring scatter

For PP75 vs team win-rate scatterplots, use [the Chinese template](docs/pressure.md#chinese-scatter-template)
and `nba_hub.pressure_scatter`. Default to anime markers for this template.
Keep the two-line name and score label. Its signed change uses full regular-season
PP75 for matching eligible years. Never use playoff baseline change for this label.
For new scopes recalculate inputs, update the captions, check label overlap and
keep each marker at its actual coordinates.
