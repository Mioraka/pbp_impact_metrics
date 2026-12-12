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


def eligible(seasons, drop, minimum):
    if drop < 0 or minimum < 0 or seasons.duplicated(["player_id", "season"]).any():
        raise ValueError("Invalid eligibility cutoffs or duplicate seasons")
    if seasons[["regular_gp", "regular_ppg"]].isna().any().any():
        raise ValueError("Incomplete regular-season statistics")
    data = seasons.sort_values(["player_id", "regular_ppg", "season"]).copy()
    data["reason"] = "retained"
    data.loc[data.regular_gp < minimum, "reason"] = "short"
    data.loc[data.groupby("player_id").cumcount() < drop, "reason"] = "low_ppg"
    return data.sort_values(["player_id", "season"])


def cohort_data(name, years, drop, minimum, players=None):
    if name not in CHOICES:
        raise ValueError(name)
    first = pd.read_csv(REF / "first_team.csv", dtype={"player_id": "Int64"})
    if name in CHOICES[:2]:
        if max(years) > 2025:
            raise ValueError("Update the First Team snapshot beyond 2025–26")
        people = first
        stats = pd.read_csv(REF / "first_team_seasons.csv")
        winners = first.dropna(subset=["player_id"]).copy()
        winners["season"] = winners.first_team_seasons_ending_year.str.split()
        winners = winners.explode("season")
        winners["season"] = winners.season.astype(int) - 1
    else:
        logs = pd.read_parquet(
            ROOT / "data/nba_player_game_logs.parquet",
            columns=["season", "game_id", "player_id", "player_name", "pts"],
            filters=[("season_type", "=", "Regular Season")],
        )
        logs["season"] = logs.season.str[:4].astype(int)
        logs = logs[logs.season.isin(years)]
        if logs.duplicated(["game_id", "player_id"]).any() or logs.pts.isna().any():
            raise ValueError("Duplicate or incomplete game logs")
        stats = logs.groupby(["player_id", "season"], as_index=False).agg(
            regular_gp=("game_id", "nunique"), regular_ppg=("pts", "mean")
        )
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
            if set(years) - set(winners.season) - absent:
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
    audit = eligible(
        stats[stats.season.isin(years) & stats.player_id.isin(people.player_id)],
        drop,
        minimum,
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
