"""Offline scoring splits from reviewed possession partitions."""

import argparse
from pathlib import Path

import duckdb
import pandas as pd

from .possession_store import DEFAULT, SCRIPTS
from .research import PO, RS


def eligibility(seasons, awards, mode, drop, minimum):
    """Rank RS seasons before applying the GP cutoff and selection-year filter."""
    frame = seasons.sort_values(["player_id", "ppg", "year"]).copy()
    if frame.duplicated(["player_id", "year"]).any():
        raise ValueError("Duplicate player season")
    frame["reason"] = "eligible"
    frame.loc[frame.gp < minimum, "reason"] = "games"
    frame.loc[frame.groupby("player_id").cumcount() < drop, "reason"] = "low_ppg"
    if awards is not None:
        keys = ["player_id", "year"] if mode == "season" else ["player_id"]
        frame = frame.merge(
            awards[keys].drop_duplicates().assign(selected=True),
            how="left",
            on=keys,
            validate="many_to_one",
        )
        frame.loc[frame.selected.isna(), "reason"] = "award"
    return frame


def cohort(name):
    if not name:
        return None
    if name == "First Team":
        rows = pd.read_csv(SCRIPTS / "first_team.csv")
        rows["season"] = rows.first_team_seasons_ending_year.str.split()
        rows = rows.explode("season")
    else:
        rows = pd.read_csv("data/award_history.csv").rename(
            columns={"NBA_ID": "player_id_nba", "player_id": "reference"}
        )
        rows = rows.rename(columns={"player_id_nba": "player_id"})
        rows = rows[rows.Award == name].copy()
        if rows.empty:
            raise ValueError(f"Unavailable award: {name}")
    rows["year"] = rows.season.astype(int) - 1
    return rows


def analyze(
    years,
    phase=RS,
    period="late",
    seconds=None,
    low=-3,
    high=-1,
    award=None,
    mode="ever",
    players=(),
    drop=0,
    minimum=0,
    folder=DEFAULT,
    by_season=False,
    logs=Path("data/nba_player_game_logs.parquet"),
):
    years = sorted(set(map(int, years)))
    if (
        not years
        or low > high
        or min(drop, minimum, seconds or 0) < 0
        or phase not in (RS, PO, "both")
        or mode not in ("ever", "season")
    ):
        raise ValueError("Invalid sample")
    periods = {
        "late": "period>=4",
        "q4": "period=4",
        "ot": "period>4",
        "all": "true",
        **{f"q{i}": f"period={i}" for i in range(1, 4)},
    }
    predicate = (
        periods[period] + f" AND start_margin BETWEEN {int(low)} AND {int(high)}"
    )
    if seconds is not None:
        predicate += f" AND start_cs BETWEEN 0 AND {int(seconds) * 100}"
    awards = cohort(award)
    with duckdb.connect(config={"threads": 4}) as db:
        db.from_parquet(str(logs)).create_view("logs")
        db.execute(
            """create temp table appearances as
          select cast(left(season,4) as int) as yr,season_type,game_id,team_id,player_id,player_name,pts,wl
          from logs where cast(left(season,4) as int) in (select unnest(?))""",
            [years],
        )
        seasons = db.sql("""select yr as year,player_id,max(player_name) player,count(distinct game_id) gp,avg(pts) ppg
          from appearances where season_type='Regular Season' group by yr,player_id""").df()
        if players:
            seasons = seasons[seasons.player_id.isin(players)]
        audit = eligibility(seasons, awards, mode, drop, minimum)
        eligible = audit[audit.reason == "eligible"]
        db.register("eligible", eligible)
        db.execute("""create temp table results as select game_id,team_id,
          case when min(wl)=max(wl) then min(wl) end wl from appearances group by all""")
        samples = []
        quality = []
        for year in years:
            path = Path(folder) / f"{year}.parquet"
            if not path.exists():
                raise FileNotFoundError(path)
            db.from_parquet(str(path)).create_view("source")
            if db.sql("select distinct season from source").fetchall() != [
                (f"{year}-{(year + 1) % 100:02}",)
            ]:
                raise ValueError(f"Wrong partition {path}")
            db.execute(
                f"""create or replace temp table base as select *,
              ({predicate}) hit,
              coalesce((recovery_method is null or recovery_method='same_game_lineup')
               and len(offense_players)=5 and list_unique(offense_players)=5,false) valid
              from source where counted and (?='both' or season_type=?)""",
                [phase, phase],
            )
            quality.append(
                db.sql(f"""select {year} as year,season_type,count(*) counted,
               countif(hit) in_window,countif(hit and not valid) excluded_in_window,
               countif(recovery_method='estimated_count') estimated_total,
               countif(hit and valid and recovery_method='same_game_lineup') restored_in_window
               from base group by season_type""").df()
            )
            samples.append(
                db.sql(f"""
              with expanded as (select game_id,offense_team,events,hit,recovery_method,
                unnest(offense_players) as player_id from base where valid),
              stats as (select game_id,offense_team,player_id,hit,recovery_method,
                list_filter(events,lambda e:e.player_id=player_id and e.team_id=offense_team) ev
                from expanded semi join (select player_id from eligible where year={year}) using(player_id)),
              totals as (select * exclude(ev),
                {",".join(f"coalesce(list_sum(list_transform(ev,lambda e:if(e.stat='{s}',e.value,0))),0) as {s}" for s in ("PTS", "FGA", "FTA", "TOV", "AST", "OREB"))}
                from stats)
              select {year} as year,player_id,count(*) career_possessions,sum(pts) career_points,
                countif(hit) possessions,countif(hit and recovery_method='same_game_lineup') restored,
                count(distinct totals.game_id) filter(hit) games,
                count(distinct totals.game_id) filter(hit and wl='W') wins,
                count(distinct totals.game_id) filter(hit and wl in ('W','L')) known_games,
                {",".join(f"sum(if(hit,{s},0)) as {s}" for s in ("pts", "fga", "fta", "tov", "ast", "oreb"))}
              from totals left join results r on r.game_id=totals.game_id and r.team_id=offense_team
              group by player_id
            """).df()
            )
    raw = pd.concat(samples, ignore_index=True)
    career = raw.groupby("player_id")[["career_points", "career_possessions"]].sum()
    keys = ["player_id", "year"] if by_season else ["player_id"]
    table = (
        raw.drop(
            columns=[
                "career_points",
                "career_possessions",
                *([] if by_season else ["year"]),
            ]
        )
        .groupby(keys)
        .sum()
        .reset_index()
    )
    table = table.join(career, on="player_id").join(
        eligible.groupby("player_id").player.last(), on="player_id"
    )
    table = table[table.possessions > 0].copy()
    table["pp75"] = 75 * table.pts / table.possessions
    table["career_pp75"] = 75 * table.career_points / table.career_possessions
    table["change_pct"] = 100 * (
        table.pp75 / table.career_pp75.replace(0, float("nan")) - 1
    )
    table["fga_per_pos"] = table.fga / table.possessions
    table["ts_pct"] = (
        50 * table.pts / (table.fga + 0.44 * table.fta).replace(0, float("nan"))
    )
    table["win_pct"] = 100 * table.wins / table.known_games.replace(0, float("nan"))
    table["unknown_games"] = table.games - table.known_games
    table["tov_pct"] = 100 * table.tov / table.possessions
    return table, audit, pd.concat(quality, ignore_index=True)


def leaderboard(data, metric="pp75", min_pos=1, min_games=1, top=10):
    if min(min_pos, min_games, top) < 1:
        raise ValueError("Use positive thresholds")
    board = data[(data.possessions >= min_pos) & (data.games >= min_games)].dropna(
        subset=[metric]
    )
    board = (
        board.sort_values(
            [metric, "possessions", "player_id"],
            ascending=[metric == "tov_pct", False, True],
        )
        .head(top)
        .copy()
    )
    board.insert(0, "rank", range(1, len(board) + 1))
    return board


def chart(board, metric, title, path):
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(11, 2 + len(board) * 0.58), layout="constrained")
    labels = [
        f"{r.player}  "
        + (f"{r.year}  " if hasattr(r, "year") else "")
        + f"({int(r.possessions)} poss / {r.games} G)"
        for r in board.itertuples()
    ]
    bars = ax.barh(range(len(board)), board[metric], color="#166975", height=0.58)
    ax.set_yticks(range(len(board)), labels)
    ax.invert_yaxis()
    ax.bar_label(bars, fmt="%.1f", padding=5)
    if metric == "pp75" and len(board):
        ax.scatter(
            board.career_pp75,
            range(len(board)),
            color="#ee9833",
            s=48,
            label="Eligible career PP75",
            zorder=3,
        )
        ax.legend(loc="upper left", bbox_to_anchor=(1, 1), frameon=False)
    if board.empty:
        ax.text(0.5, 0.5, "No qualifying players", ha="center")
    ax.set_title(title, loc="left", pad=16)
    ax.set_xlabel(metric)
    ax.spines[:].set_visible(False)
    ax.margins(x=0.18)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main():
    import json

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("years", type=int, nargs="+")
    p.add_argument("--phase", choices=["rs", "po", "both"], default="rs")
    p.add_argument(
        "--period",
        default="late",
        choices=["q1", "q2", "q3", "q4", "ot", "late", "all"],
    )
    p.add_argument("--seconds", type=int)
    p.add_argument("--award")
    p.add_argument("--mode", choices=["ever", "season"], default="ever")
    p.add_argument("--players", type=int, nargs="+", default=[])
    p.add_argument("--by-season", action="store_true")
    p.add_argument("--folder", type=Path, default=DEFAULT)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--metric",
        choices=[
            "pp75",
            "ts_pct",
            "change_pct",
            "win_pct",
            "pts",
            "possessions",
            "fga_per_pos",
            "tov_pct",
        ],
        default="pp75",
    )
    for key, value in {
        "low": -3,
        "high": -1,
        "minimum": 0,
        "drop": 0,
        "min_pos": 1,
        "min_games": 1,
        "top": 10,
    }.items():
        p.add_argument("--" + key.replace("_", "-"), type=int, default=value)
    args = vars(p.parse_args())
    out = args.pop("out")
    args["phase"] = {"rs": RS, "po": PO, "both": "both"}[args["phase"]]
    ranking = {k: args.pop(k) for k in ("min_pos", "min_games", "top", "metric")}
    table, audit, quality = analyze(**args)
    board = leaderboard(table, **ranking)
    out.mkdir(parents=True, exist_ok=True)
    for key, df in {
        "players": table,
        "eligibility": audit,
        "coverage": quality,
        "leaderboard": board,
    }.items():
        df.to_csv(out / (key + ".csv"), index=False, encoding="utf-8-sig")
    if args["award"]:
        awards = cohort(args["award"])
        awards[~awards.player_id.isin(audit.player_id)].to_csv(
            out / "unmatched.csv", index=False
        )
    (out / "query.json").write_text(
        json.dumps({**args, **ranking}, default=str, indent=2)
    )
    years = sorted(set(args["years"]))
    span = (
        f"{years[0]}–{years[-1] + 1}"
        if len(years) == years[-1] - years[0] + 1
        else f"{len(years)} selected seasons"
    )
    clock = "full" if args["seconds"] is None else f"last {args['seconds']}s"
    title = f"{args['award'] or 'Players'}  |  {span}  ·  {args['phase']}  ·  {args['period']} {clock}  ·  margin {args['low']} to {args['high']}"
    chart(board, ranking["metric"], title, out / "leaders.png")
    print(board.to_string(index=False))


if __name__ == "__main__":
    main()
