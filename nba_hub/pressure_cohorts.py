"""Player and season membership for the pressure pipeline."""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "scripts/pressure"
AWARDS = {
    "all_nba": "All-NBA",
    "mvp": "MVP",
    "all_star": "All-Star",
    "all_defensive": "All-Defensive",
}
CHOICES = [
    "ever_all_nba_first",
    "first_season",
    *[key for slug in AWARDS for key in ("ever_" + slug, slug + "_season")],
    "all",
]


def eligible(seasons, drop, minimum, metric="ppg"):
    default_gp = minimum is None
    if default_gp:
        minimum = 40
    if drop < 0 or minimum < 0 or seasons.duplicated(["player_id", "season"]).any():
        raise ValueError("Invalid eligibility cutoffs or duplicate seasons")
    if metric not in ("ppg", "pp75"):
        raise ValueError(metric)
    field = "regular_" + metric
    if seasons[["regular_gp", field]].isna().any().any():
        raise ValueError("Incomplete regular-season statistics")
    data = seasons.sort_values(["player_id", field, "season"]).copy()
    data["reason"] = "retained"
    data.loc[data.regular_gp < minimum, "reason"] = "short"
    provisional = data.season.eq(2026)
    if default_gp:
        data.loc[provisional & data.regular_gp.ge(1), "reason"] = "retained"
    completed = data.loc[~provisional]
    low = completed.groupby("player_id").cumcount() < drop
    data.loc[completed.index[low], "reason"] = "low_" + metric
    return data.sort_values(["player_id", "season"])


def regular_logs(years):
    logs = pd.read_parquet(
        ROOT / "data/nba_player_game_logs.parquet",
        columns=["season", "game_id", "player_id", "player_name", "pts"],
        filters=[("season_type", "=", "Regular Season")],
    )
    logs = logs.assign(season=logs.season.str[:4].astype(int))
    logs = logs[logs.season.isin(years)]
    if logs.duplicated(["game_id", "player_id"]).any() or logs.pts.isna().any():
        raise ValueError("Duplicate or incomplete game logs")
    stats = logs.groupby(["player_id", "season"], as_index=False).agg(
        regular_gp=("game_id", "nunique"), regular_ppg=("pts", "mean")
    )
    if set(years) - set(stats.season):
        raise ValueError("Missing regular-season logs")
    return logs, stats


def cohort_data(name, years, drop, minimum, players=None, rates=None):
    if name not in CHOICES:
        raise ValueError(name)
    first = pd.read_csv(REF / "first_team.csv", dtype={"player_id": "Int64"})
    prime = name in CHOICES[:2] and drop is None and minimum is None
    if name in CHOICES[:2]:
        if name == "first_season" and max(years) > 2025:
            raise ValueError("Update the First Team snapshot beyond 2025–26")
        # The snapshot stores ending years. Keep legacy benchmark inputs intact.
        if prime:
            first = first[first.first_team_seasons_ending_year.str.split().map(
                lambda years: any(int(end) >= 1997 for end in years)
            )]
        people = first
        stats = pd.read_csv(REF / "first_team_seasons.csv")
        if prime:
            from .pressure_prime import SNAPSHOT, current_inputs, select

            stats = pd.read_csv(SNAPSHOT)
            if 2026 in years:
                live = current_inputs(ROOT / "data/nba_player_game_logs.parquet", rates)
                if live is not None:
                    stats = pd.concat(
                        [
                            stats[stats.season < 2026],
                            live[live.player_id.isin(first.player_id)],
                        ],
                        ignore_index=True,
                    )
            stats = select(stats[stats.season <= max(2025, max(years))])
        elif max(years) > 2025:
            _, extra = regular_logs([y for y in years if y > 2025])
            stats = pd.concat([stats, extra], ignore_index=True)
        winners = first.dropna(subset=["player_id"]).copy()
        winners["season"] = winners.first_team_seasons_ending_year.str.split()
        winners = winners.explode("season")
        winners["season"] = winners.season.astype(int) - 1
    else:
        logs, stats = regular_logs(years)
        people = (
            logs[["player_id", "player_name"]]
            .drop_duplicates("player_id", keep="last")
            .rename(columns={"player_name": "player"})
        )
        if name != "all":
            awards = pd.read_csv(ROOT / "data/award_history.csv")
            winners = (
                awards[
                    awards.Award
                    == AWARDS[name.removeprefix("ever_").removesuffix("_season")]
                ]
                .dropna(subset=["NBA_ID"])
                .copy()
            )
            winners["season"] -= 1
            # The 1998-99 lockout season had no All-Star Game.
            absent = {1998} if "all_star" in name else set()
            if (
                {y for y in years if y <= 2025 or name.endswith("_season")}
                - set(winners.season)
                - absent
            ):
                raise ValueError("Award history missing for requested season")
            winners["player_id"] = winners.NBA_ID.astype(int)
            people = people[people.player_id.isin(winners.player_id)]
        people = people.merge(
            first[["player_id", "zh"]].dropna(),
            on="player_id",
            how="left",
            validate="1:1",
        )
    if players:
        missing = set(players) - set(people.player_id.dropna())
        if missing:
            raise ValueError(f"Players outside cohort: {missing}")
        people = people[people.player_id.isin(players)]
    if prime:
        audit = stats[
            stats.season.isin(years) & stats.player_id.isin(people.player_id)
        ].copy()
    else:
        if drop is None:
            drop = 2
        if rates is not None:
            stats = stats.merge(
                rates, how="left", on=["player_id", "season"], validate="1:1"
            )
        audit = eligible(
            stats[stats.season.isin(years) & stats.player_id.isin(people.player_id)],
            drop,
            minimum,
            "pp75" if rates is not None else "ppg",
        )
    if name.endswith("_season"):
        awards = pd.MultiIndex.from_frame(winners[["player_id", "season"]])
        chosen = pd.MultiIndex.from_frame(audit[["player_id", "season"]]).isin(awards)
        audit.loc[~chosen & audit.reason.eq("retained"), "reason"] = "no_award"
        people = people[
            people.player_id.isin(winners.loc[winners.season.isin(years), "player_id"])
        ]
        audit = audit[audit.player_id.isin(people.player_id)]
    if not audit.reason.eq("retained").any():
        raise ValueError(
            "No eligible player-seasons. Check minimum GP and number of seasons removed."
        )
    return people, audit
