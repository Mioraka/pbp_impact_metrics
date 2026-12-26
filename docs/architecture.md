# Repository architecture and operating guide

Start with the [workflow inventory](../README.md#workflows) for automation or the
[dataset catalog](../DATA_CATALOG.json) for analysis. Run commands from the
repository root. Check the actual partition and phase before using a snapshot.

## Where a change belongs

| Responsibility | Implementation | Boundary |
| --- | --- | --- |
| Provider requests | `scripts/pull_*.py`, `live_fallback.py`, `feed_pacing.py` | Validate provider keys, responses and checkpoints here. |
| Daily updates and recovery | `scripts/daily_data.py`, `staged_feeds.py`, `refresh_*.py` | Coordinate files, retries and publication. Use a clean disposable checkout because the daily runner stages and restores Git paths. |
| Batch calculations | [scripts/models](../scripts/models) | Accept records or frames. Keep provider calls, filesystem access and publication outside formulas. |
| Tables and audits | `scripts/build_advanced_master.py`, `canonical_master.py`, `check_data.py`, `audit_playoffs.py` | Validate grain, coverage, duplicates and output schemas. |
| Offline research | [nba_hub](../nba_hub) | Use `research.py` for examples, `pressure*.py` for possession scoring and reporting, `archive*.py` for historical inputs and `portraits.py` for artwork. |
| Possession reconstruction | `scripts/possessions/`, `nba_hub/possession_store.py` | Maintain pinned hashes and recovery records separately from the scoring code. Cohort inputs live in `scripts/pressure/`. |
| Storage | `data/`, `state/`, `assets/` | Published tables, checkpoint metadata and portraits respectively. Keep local caches and release downloads out of commits. |

For new modules use lowercase snake_case. Name reusable calculations by domain
and command scripts by verb and dataset, such as `pull_tracking.py` and
`refresh_shotdetail.py`. Keep command paths stable for callers. The root
`pull_on_off.py` and `combine_results.py` support older exports only.

## Model names and calculation ownership

| Name | Definition and execution |
| --- | --- |
| Impact | [contracts.py](../scripts/models/contracts.py) defines season labels, stint keys and six raw volume names. [impact.py](../scripts/models/impact.py) evaluates [base definitions](../data/metric_definitions.csv), computes context, splits attempts and defines career labels. |
| Fantasy | [fantasy.py](../scripts/models/fantasy.py) scores nine categories in two passes. [fantasy_rankings.py](../scripts/fantasy_rankings.py) filters regular-season games and writes the CSV. See [ranking rules](../METRICS.md#nine-category-fantasy-rankings). |
| Pressure | [pressure.py](../nba_hub/pressure.py) owns possession selection and scoring. Cohort eligibility, prime selection and charts have separate modules. Use the [replay protocol](pressure-start.md). |
| Recorded shooting FTA | [pbp.splits](../nba_hub/pbp.py) derives two-point, three-point and residual free throws. [shooting_fta.py](../nba_hub/shooting_fta.py) validates and persists player partitions. |
| Expected shooting FTA (M1.6) | The [model guide](expected-shooting-fta.md) links the separately versioned estimator. This repository supplies observed inputs. |

### Impact calculation sequence

1. Resolve the 89 base labels. Evaluate direct fields or arithmetic over the current totals row. Cache only parsed expressions. League symmetry in tracked totals uses the corresponding league value. Career team context uses opponent totals.
2. Use 3PAr to split FGA into two- and three-point attempts. Scale by 100 over offensive possessions for the team or defensive possessions for opponents. A zero denominator yields a missing rate. Form On minus Off only when both values exist.
3. The tracked CSV has 101 labels. Offensive FTA per 100 already exists in the base. Rebuild minutes, five additional attempt rates and six two-point zone rates. The career archive adds four corner and arc three-point zone rates for 105 labels. Each label has On, Off and On-Off rows.
4. Build the canonical Parquet by season and phase. Prefer tracked values and raw counts on overlapping stints. Require the complete label set and reject conflicting counts. Attach event totals and rates from `rim_rates.py` once per stint. Counts repeat on every metric row. Filter to one row per stint before summing them.

The tracked split uses FGA × (1 − 3PAr). Career collection now uses the same
expression in place of subtracting estimated threes from FGA. The algebra is
equivalent. Recollecting a stint can change its last floating-point digits.
Existing career partitions remain unchanged.

## Daily dependencies and retries

| Step | Requires |
| --- | --- |
| Game logs, tracked master | Independent inputs |
| ShotDetail, fantasy rankings | Game logs |
| League volume | Tracked master |
| Award careers | Game logs and tracked master |
| Rim events | Award careers |
| Canonical master | Rim events and all preceding dependencies on that path |

After any staged inputs are unpacked, game logs, ShotDetail and fantasy rankings
run concurrently with the tracked master and league volume. Each group runs in
order. Git staging and restoration share a lock. Both groups finish before the
award, rim and canonical steps. PBPStats collectors share daily volume and
advanced response caches and run sequentially to respect provider pacing.
A failed step blocks its descendants. Successful siblings can still publish
with the [freshness report](../data/freshness.json). Reuse applies within a
single Actions run attempt. Staged recovery can also use a successful same-day
tracked master. Check `last_success`, the latest status and provisional games
separately. Missing individual CDN events may still yield null rates after a
successful rim step. See [recovery](nba-stats.md#daily-recovery-and-data-quality).

## Historical backfill

The full and volume-only manual actions share the season matrix from
[the archive manifest](../data/award_career_metrics/manifest.json). The daily
career step registers the new season. A historical run processes registered
seasons only. The volume-only path skips base player and context requests.
Both paths require an exact artifact set, verify player coverage and rebuild
the canonical master before committing the archive and derived outputs together.
Editing the volume workflow no longer initiates a historical provider run.

## Verification

Run the [local checks](../README.md#start-locally). Use a disposable checkout
for `python scripts/canonical_master.py`, which replaces its outputs. Compare
both Parquet and JSON to a baseline built with the same dependency versions.
Run `actionlint` after workflow edits. The [pressure workflow](../.github/workflows/pressure.yml)
downloads the pinned release for full replay tests.

The playoff audit reports source differences without imputing attempts. At
revision `32bc6a3`, game logs exceeded zone counts by 50 player-level attempts
and zones exceeded logs by one across eight playoff seasons. The following
counts sum positive and negative player differences separately.

| Season | Missing from zones | Excess in zones |
| --- | ---: | ---: |
| 1996–97 | 1 | 1 |
| 2008–09 | 4 | 0 |
| 2009–10 | 7 | 0 |
| 2012–13 | 3 | 0 |
| 2013–14 | 3 | 0 |
| 2014–15 | 6 | 0 |
| 2015–16 | 10 | 0 |
| 2016–17 | 16 | 0 |
