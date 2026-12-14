"""Offline pressure scoring. See docs/pressure.md for denominators and coverage."""

import argparse
from pathlib import Path

import duckdb
import pandas as pd

from .portraits import STYLES
from .pressure_cohorts import CHOICES, ROOT, cohort_data

FOLDER = Path("data/hub/possessions")
METRICS = (
    "pp75",
    "pp75_change_pct",
    "ts_pct",
    "team_win_pct",
    "points",
    "possessions",
    "fga_per_possession",
    "tov_pct",
)
PHASES = {
    "rs": ["Regular Season"],
    "po": ["Playoffs"],
    "both": ["Regular Season", "Playoffs"],
}

RECORDED = """
CREATE TEMP TABLE outcomes AS
WITH teams AS (
 SELECT game_id, team_id, min(wl) result
 FROM game_logs GROUP BY game_id, team_id
 HAVING min(wl)=max(wl) AND count(wl)=count(*)
)
SELECT game_id, max(team_id) FILTER (WHERE result='W') winner,
 max(team_id) FILTER (WHERE result='L') loser
FROM teams GROUP BY game_id
HAVING count(*)=2 AND countif(result='W')=1 AND countif(result='L')=1
"""
RESULTS = """
CREATE TEMP TABLE outcomes AS
WITH final AS (
 SELECT * FROM master WHERE period>=4
 QUALIFY period=max(period) OVER (PARTITION BY game_id)
), last_known AS (
 SELECT game_id,offense_team,defense_team,start_margin+
 coalesce(list_sum(list_transform(events,lambda e: if(e.stat='PTS',if(e.team_id=offense_team,e.value,-e.value),0))),0) AS margin
 FROM final WHERE start_margin IS NOT NULL
 QUALIFY row_number() OVER (PARTITION BY game_id ORDER BY possession_number DESC)=1
)
SELECT game_id,CASE WHEN margin>0 THEN offense_team WHEN margin<0 THEN defense_team END AS winner
FROM last_known
"""
BASE = """
WITH exposure AS (
SELECT yr,offense_team,events,unnest(offense_players) AS player_id FROM master WHERE valid
)
SELECT player_id,count(*) baseline_possessions,
 sum(coalesce(list_sum(list_transform(events,lambda e:
 if(e.stat='PTS' AND e.team_id=offense_team AND e.player_id=player_id,e.value,0))),0)) baseline_points
FROM exposure SEMI JOIN retained USING(player_id,yr) GROUP BY player_id
"""


# Expand lineups exactly once per side. Event arrays never multiply exposures.
def query(side, by_season=False):
    attack = side == "offense"
    stats = (
        ["PTS", "FGA", "FGM", "FTA", "AST", "TOV", "OREB", "3PA", "3PM", "FTM"]
        if attack
        else ["STL", "BLK", "DREB"]
    )
    teamstats = ["FGM", "OREB"] if attack else ["FGA", "3PA", "FGM", "3PM", "OREB"]

    def measure(stat, condition, label):
        return f"coalesce(list_sum(list_transform(events, lambda e: if(e.stat='{stat}' AND {condition}, e.value,0))),0) AS {label.lower()}"

    terms = [
        measure(stat, f"e.player_id=player_id AND e.team_id={side}_team", "n_" + stat)
        for stat in stats
    ]
    terms.extend(measure(s, "e.team_id=offense_team", "team_" + s) for s in teamstats)
    terms.append(measure("DREB", "e.team_id=defense_team", "team_dreb"))
    margin = "start_margin" if attack else "-start_margin"
    metrics = (
        ["n_" + s for s in stats] + ["team_" + s for s in teamstats] + ["team_dreb"]
    )
    if attack:
        extra = """, count(distinct game_id) games,count(distinct game_id) filter(where winner is not null) games_with_result,
        count(distinct game_id) filter(where winner=offense_team) team_wins,
        count(*) filter(where recovery_method='same_game_lineup') restored,
        min(yr) first_season,max(yr) last_season"""
    else:
        extra = """,sum(if(team_3pa=team_3pm,n_blk,0)) blocked_twos,
        sum(if(team_3pa>team_3pm and team_fga-team_fgm>team_3pa-team_3pm,n_blk,0)) ambiguous_blocks"""
    return f"""
    WITH exposure AS (
      SELECT yr,band,game_id,offense_team,defense_team,recovery_method,events,
             unnest({side}_players) player_id
      FROM close_rows JOIN bands ON {margin} BETWEEN lo AND hi
    ), measured AS (
      SELECT player_id,band,yr,game_id,offense_team,recovery_method,{",".join(terms)}
      FROM exposure SEMI JOIN retained USING(player_id,yr)
    )
    SELECT player_id,band,{"yr AS season," if by_season else ""}count(*) {side}_possessions,
    {",".join(f"sum({x}) AS {x.lower()}" for x in metrics)}{extra}
    FROM measured LEFT JOIN outcomes USING(game_id) GROUP BY player_id,band{" ,yr" if by_season else ""}
    """


def rate(num, den, scale=100):
    return scale * num / den.where(den > 0)


def pressure_scoring(
    cohort="ever_all_nba_first",
    seasons=(1996, 2026),
    phase="both",
    seconds=24,
    margins=((-3, -1), (0, 0)),
    min_possessions=(15, 10),
    exclude_lowest_ppg=None,
    min_regular_gp=None,
    players=None,
    periods="late",
    folder=FOLDER,
    top=None,
    results="recorded",
    by_season=False,
    min_games=1,
    metric="pp75",
    exclusion_metric="ppg",
):
    years = list(range(seasons[0], seasons[1] + 1))
    if (
        results not in ("recorded", "inferred")
        or min_games < 0
        or metric not in METRICS
        or not years
        or years[0] < 1996
        or (seconds is not None and seconds < 0)
        or (top is not None and top < 1)
    ):
        raise ValueError("Invalid range, clock or top count")
    if isinstance(min_possessions, int):
        min_possessions = [min_possessions] * len(margins)
    if len(margins) != len(min_possessions) or not margins or min(min_possessions) < 0:
        raise ValueError("Specify a nonnegative minimum for each band")
    bands = pd.DataFrame(
        [(i, l, h, n) for i, ((l, h), n) in enumerate(zip(margins, min_possessions))],
        columns=["band", "lo", "hi", "minimum"],
    )
    for i, (l, h) in enumerate(margins):
        if l > h or any(max(l, a) <= min(h, b) for a, b in margins[:i]):
            raise ValueError("Overlapping or reversed bands")
    predicate = {
        "late": "period>=4",
        "q4": "period=4",
        "ot": "period>4",
        "all": "period>=1",
    }[periods]
    if seconds is not None:
        predicate += f" AND start_cs BETWEEN 0 AND {int(seconds * 100)}"
    files = [Path(folder) / f"{y}.parquet" for y in years]
    for f in files:
        if not f.exists():
            raise FileNotFoundError(f"{f} missing. See docs/possessions.md")
    if exclusion_metric not in ("ppg", "pp75"):
        raise ValueError(exclusion_metric)
    rates = None
    prime = (
        cohort in CHOICES[:2] and exclude_lowest_ppg is None and min_regular_gp is None
    )
    if prime and exclusion_metric != "ppg":
        raise ValueError("Set --drop explicitly to use legacy PP75 exclusions")
    if (prime and 2026 in years) or exclusion_metric == "pp75":
        with duckdb.connect(config={"threads": 4}) as source:
            source.from_parquet(
                [str(f) for f in files if not prime or f.stem == "2026"]
            ).create_view("raw")
            rates = source.sql("""
                WITH lineup AS (
                    SELECT left(season,4)::INTEGER AS season, offense_team, events,
                           unnest(offense_players) AS player_id
                    FROM raw WHERE season_type='Regular Season' AND counted
                    AND (recovery_method IS NULL OR recovery_method='same_game_lineup')
                    AND len(offense_players)=5 AND list_unique(offense_players)=5 AND list_min(offense_players)>0
                    AND len(defense_players)=5 AND list_unique(defense_players)=5 AND list_min(defense_players)>0
                )
                SELECT player_id, season, count(*) AS regular_possessions,
                       75.0 * sum(coalesce(list_sum(list_transform(events, lambda e:
                       if(e.stat='PTS' AND e.team_id=offense_team AND e.player_id=player_id,e.value,0))),0))
                       / count(*) AS regular_pp75
                FROM lineup GROUP BY player_id, season
            """).df()
    import json

    for f in files:
        report = f.with_suffix(".coverage.json")
        if report.exists():
            info = json.loads(report.read_text())
            if info["sha256"] != digest(f):
                raise ValueError(f"Stale coverage report for {f}")
            if info["missing"] or info["failed_refresh"]:
                import warnings

                warnings.warn(
                    f"{f}: partial or stale coverage. See {report}", stacklevel=2
                )
    people, audit = cohort_data(
        cohort, years, exclude_lowest_ppg, min_regular_gp, players, rates
    )
    retained = audit.loc[audit.reason == "retained", ["player_id", "season"]].rename(
        columns={"season": "yr"}
    )
    with duckdb.connect(config={"threads": 4, "memory_limit": "3GB"}) as db:
        db.register("bands", bands)
        db.register("retained", retained)
        db.from_parquet([str(f) for f in files]).create_view("raw")
        phases = pd.DataFrame({"season_type": PHASES[phase]})
        db.register("phases", phases)
        db.execute("""CREATE TEMP VIEW master AS SELECT *, left(season,4)::INTEGER yr,
          counted AND (recovery_method IS NULL OR recovery_method='same_game_lineup')
          AND len(offense_players)=5 AND list_unique(offense_players)=5 AND list_min(offense_players)>0
          AND len(defense_players)=5 AND list_unique(defense_players)=5 AND list_min(defense_players)>0 AS valid
          FROM raw SEMI JOIN phases USING(season_type)""")
        coverage = db.sql(
            """SELECT yr,season_type,count(distinct game_id) games,sum(counted) counted,
            count(*) filter(where counted and recovery_method='estimated_count') estimated,
            count(*) filter(where counted and recovery_method='team_reconstructed') team_only,
            count(*) filter(where counted and recovery_method='same_game_lineup') restored
            FROM master GROUP BY ALL ORDER BY 1,2"""
        ).df()
        expected = {(y, s) for y in years for s in PHASES[phase]}
        missing = expected - set(zip(coverage.yr, coverage.season_type))
        if phase == "both":
            missing.discard((2026, "Playoffs"))
        if missing or set(coverage.yr) != set(years):
            raise ValueError("Requested phase unavailable in one or more seasons")
        if results == "recorded":
            db.from_parquet(
                str(ROOT / "data/nba_player_game_logs.parquet")
            ).create_view("game_logs")
            db.execute(RECORDED)
        else:
            db.execute(RESULTS)
        baseline = db.sql(BASE).df()
        db.execute(
            f"""CREATE TEMP TABLE close_rows AS SELECT yr,game_id,start_margin,offense_team,defense_team,
          recovery_method,events,offense_players,defense_players FROM master
          WHERE valid AND {predicate} AND abs(start_margin)<={int(bands[["lo", "hi"]].abs().max().max())}"""
        )
        off = db.sql(query("offense", by_season)).df()
        defense = (
            db.sql(query("defense", by_season))
            .df()
            .rename(
                columns={
                    "team_oreb": "opp_oreb",
                    "team_dreb": "def_dreb",
                    "team_fgm": "opp_fgm",
                }
            )
        )
    keys = ["player_id", "band"]
    if by_season:
        people = people.merge(
            retained.rename(columns={"yr": "season"}), on="player_id", validate="1:m"
        )
        keys.append("season")
    out = people.merge(bands, how="cross").merge(
        baseline, how="left", on="player_id", validate="m:1"
    )
    for part in (off, defense):
        out = out.merge(part, on=keys, how="left", validate="m:1")
    for col in list(baseline) + list(off) + list(defense):
        if col not in ("player_id", "band", "season", "first_season", "last_season"):
            out[col] = out[col].fillna(0).astype("int64")
    out.rename(
        columns={
            "offense_possessions": "possessions",
            "n_pts": "points",
            "n_fga": "fga",
            "n_fta": "fta",
        },
        inplace=True,
    )
    x = out
    x["pp75"] = rate(x.points, x.possessions, 75)
    x["career_pp75"] = rate(x.baseline_points, x.baseline_possessions, 75)
    x["pp75_change_pct"] = rate(x.pp75, x.career_pp75) - 100
    x["ts_pct"] = rate(x.points, 2 * (x.fga + 0.44 * x.fta))
    x["fga_per_possession"] = rate(x.fga, x.possessions, 1)
    x["team_win_pct"] = rate(x.team_wins, x.games_with_result)
    x["tov_pct"] = rate(x.n_tov, x.possessions)
    x["stl_pct"] = rate(x.n_stl, x.defense_possessions)
    x["ast_pct"] = rate(x.n_ast, x.team_fgm - x.n_fgm)
    x["oreb_pct"] = rate(x.n_oreb, x.team_oreb + x.team_dreb)
    x["dreb_pct"] = rate(x.n_dreb, x.opp_oreb + x.def_dreb)
    x["blk_pct"] = rate(x.blocked_twos, x.team_fga - x.team_3pa).mask(
        x.ambiguous_blocks > 0
    )
    x["unknown_results"] = x.games - x.games_with_result
    x["qualified"] = (
        (x.possessions >= x.minimum)
        & (x.possessions > 0)
        & (x.games >= min_games)
        & x[metric].notna()
    )
    x["rank"] = (
        x[metric]
        .where(x.qualified)
        .groupby(x.band)
        .rank(method="min", ascending=metric == "tov_pct")
        .astype("Int64")
    )
    x["coverage"] = "sample"
    x.loc[x.possessions.eq(0), "coverage"] = "no qualifying possessions"
    x.loc[x.baseline_possessions.eq(0), "coverage"] = "no retained exposure"
    x.loc[x.player_id.isna(), "coverage"] = "outside mapped cohort"
    x = x.sort_values(
        ["band", "qualified", "rank", "possessions", "player"],
        ascending=[True, False, True, False, True],
    )
    x["selected"] = x.qualified
    if top:
        x["selected"] &= x.groupby("band").cumcount() < top
    return x, audit, coverage


def digest(path):
    import hashlib

    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inputs(a):
    files = [
        "nba_hub/pressure.py",
        "nba_hub/pressure_cohorts.py",
        "scripts/pressure/first_team.csv",
    ]
    if a.cohort in CHOICES[:2]:
        files.append("scripts/pressure/first_team_seasons.csv")
    elif a.cohort != "all":
        files.append("data/award_history.csv")
    if a.years[1] > 2025 or a.results == "recorded" or a.cohort not in CHOICES[:2]:
        files.append("data/nba_player_game_logs.parquet")
    if a.cohort in CHOICES[:2] and a.drop is None and a.gp is None:
        files.extend(
            [
                "nba_hub/pressure_prime.py",
                "scripts/pressure/prime_inputs.csv",
                "scripts/pressure/prime_awards.csv",
            ]
        )
    checks = {name: digest(ROOT / name) for name in files}
    for year in range(a.years[0], a.years[1] + 1):
        checks[f"possessions/{year}.parquet"] = digest(a.folder / f"{year}.parquet")
    return checks


def main(argv=None):
    import json
    import platform
    import sys

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cohort", choices=CHOICES, default=CHOICES[0])
    p.add_argument("--years", nargs=2, type=int, default=[1996, 2026])
    p.add_argument("--phase", choices=PHASES, default="both")
    p.add_argument("--periods", choices=["late", "q4", "ot", "all"], default="late")
    p.add_argument("--seconds", default="24", help="Remaining seconds or full")
    p.add_argument(
        "--band", type=int, nargs=3, metavar=("LOW", "HIGH", "MIN"), action="append"
    )
    p.add_argument("--exclusion-metric", choices=["ppg", "pp75"], default="ppg")
    p.add_argument(
        "--drop", type=int, help="Use legacy exclusions instead of prime rules"
    )
    p.add_argument("--gp", type=int, help="Override GP minimum for all seasons")
    p.add_argument("--players", type=int, nargs="+")
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--folder", type=Path, default=FOLDER)
    p.add_argument("--out", type=Path, default=Path("data/hub/pressure"))
    p.add_argument(
        "--charts", choices=["none", "board", "distribution", "both"], default="board"
    )
    p.add_argument("--language", choices=["en", "zh"], default="zh")
    p.add_argument("--portrait-style", choices=STYLES, default="real")
    p.add_argument(
        "--portraits", type=Path, help="Override with a flat NBA_ID.png folder"
    )
    p.add_argument("--results", choices=["recorded", "inferred"], default="recorded")
    p.add_argument("--by-season", action="store_true")
    p.add_argument("--min-games", type=int, default=1)
    p.add_argument("--metric", choices=METRICS, default="pp75")
    p.add_argument(
        "--replay", type=Path, help="Replay settings.json with --out NEW_DIRECTORY"
    )
    argv = sys.argv[1:] if argv is None else argv
    a = p.parse_args(argv)
    previous = None
    if a.replay:
        replay = argparse.ArgumentParser(allow_abbrev=False)
        replay.add_argument("--replay", type=Path, required=True)
        replay.add_argument("--out", type=Path, required=True)
        replay.add_argument("--folder", type=Path)
        opts = replay.parse_args(argv)
        if opts.out.exists() and any(opts.out.iterdir()):
            p.error("Replay needs a new or empty output directory")
        previous = json.loads(opts.replay.read_text())
        if previous.get("version") != 1:
            p.error("Expected a version 1 pressure run")
        a = argparse.Namespace(**previous["options"])
        # Version 1 runs predating bundled images only used explicit folders.
        if not hasattr(a, "portrait_style"):
            a.portrait_style = "real" if a.portraits else "none"
        a.out = opts.out
        a.folder = opts.folder or Path(a.folder)
        a.portraits = Path(a.portraits) if a.portraits else None
    vars(a).pop("replay", None)
    if (a.by_season or a.metric != "pp75") and a.charts != "none":
        p.error("Use --charts none for season rows or alternate ranking metrics")
    seconds = None if a.seconds == "full" else int(a.seconds)
    if not a.band:
        minimum = 15 if seconds == 120 else 100
        a.band = (
            [[-3, -1, 15], [0, 0, 10]]
            if seconds == 24
            else [[-5, -1, minimum], [0, 5, minimum]]
        )
    checks = inputs(a)
    if previous and checks != previous["inputs"]:
        changed = [
            k
            for k in checks.keys() | previous["inputs"].keys()
            if checks.get(k) != previous["inputs"].get(k)
        ]
        p.error("Changed data or engine: " + ", ".join(sorted(changed)))
    frame, audit, coverage = pressure_scoring(
        a.cohort,
        a.years,
        a.phase,
        seconds,
        [(l, h) for l, h, n in a.band],
        [n for l, h, n in a.band],
        a.drop,
        a.gp,
        a.players,
        a.periods,
        a.folder,
        a.top,
        results=a.results,
        by_season=a.by_season,
        min_games=a.min_games,
        metric=a.metric,
        exclusion_metric=a.exclusion_metric,
    )
    a.out.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("scores", frame),
        ("leaders", frame[frame.selected]),
        ("eligibility", audit),
        ("coverage", coverage),
    ]:
        data.to_csv(a.out / f"{name}.csv", index=False, encoding="utf-8-sig")
    hashes = {
        name: digest(a.out / (name + ".csv"))
        for name in ("scores", "leaders", "eligibility", "coverage")
    }
    if previous and hashes != previous["tables"]:
        p.error("Replay output differs from the original CSV hashes")
    manifest = {
        "version": 1,
        "options": vars(a),
        "inputs": checks,
        "tables": hashes,
        "runtime": {
            "python": platform.python_version(),
            "duckdb": duckdb.__version__,
            "pandas": pd.__version__,
        },
    }
    (a.out / "settings.json").write_text(json.dumps(manifest, default=str, indent=2))
    if a.charts != "none":
        from .pressure_charts import board, distribution

        zh = a.language == "zh"
        window = {
            "late": "Q4 + OT",
            "q4": "Q4",
            "ot": "OT",
            "all": "全部节次" if zh else "All periods",
        }[a.periods]
        phase = (
            {"rs": "常规赛", "po": "季后赛", "both": "常规赛 + 季后赛"}[a.phase]
            if zh
            else {"rs": "RS", "po": "Playoffs", "both": "RS + Playoffs"}[a.phase]
        )
        cohort_label = (
            {
                "ever_all_nba_first": "生涯最佳一阵",
                "first_season": "当季最佳一阵",
                "ever_all_nba": "生涯最佳阵容",
                "all_nba_season": "当季最佳阵容",
                "all": "全部球员",
            }.get(a.cohort, a.cohort.replace("_", " "))
            if zh
            else a.cohort.replace("_", " ")
        )
        if a.players:
            cohort_label = "指定球员" if zh else "Selected players"
        title = f"{cohort_label}   ·   {a.years[0]}–{a.years[1] + 1}   ·   {phase}   ·   {window}"
        if seconds is not None:
            title += f"   ·   最后 {seconds} 秒" if zh else f"   ·   Last {seconds}s"
        if a.charts in ("board", "both"):
            board(
                frame, a.out / "leaders.png", title, zh, a.portraits, a.portrait_style
            )
        if a.charts in ("distribution", "both"):
            distribution(
                frame,
                a.out / "distribution.png",
                title,
                zh,
                a.portraits,
                a.portrait_style,
            )
    print(f"{len(frame)} rows, {frame.selected.sum()} displayed. Outputs in {a.out}")


if __name__ == "__main__":
    main()
