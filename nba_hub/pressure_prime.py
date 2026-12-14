"""Regular-season eligibility for the First Team pressure study."""

from pathlib import Path
import pandas as pd

SNAPSHOT = Path(__file__).resolve().parents[1] / "scripts/pressure/prime_inputs.csv"
CURRENT = 2026


def current_inputs(log_path, rates):
    logs = pd.read_parquet(
        log_path,
        filters=[("season_type", "=", "Regular Season"), ("season", "=", "2026-27")],
        columns=[
            "game_id",
            "game_date",
            "player_id",
            "team_abbreviation",
            "pts",
            "min",
        ],
    )
    if (
        logs.empty
        or pd.to_datetime(logs.game_date).max().date()
        <= pd.Timestamp("2026-12-13").date()
    ):
        return None
    if (
        logs.duplicated(["game_id", "player_id"]).any()
        or logs[["pts", "min"]].isna().any().any()
    ):
        raise ValueError("Incomplete or duplicate player logs")
    logs = logs.sort_values(["game_date", "game_id"])
    x = logs.groupby("player_id", as_index=False).agg(
        team=("team_abbreviation", "last"),
        regular_gp=("game_id", "size"),
        regular_ppg=("pts", "mean"),
        mpg=("min", "mean"),
    )
    x["team_gp"] = x.team.map(logs.groupby("team_abbreviation").game_id.nunique())
    x["team_rank"] = x.groupby("team").regular_ppg.rank(method="min", ascending=False)
    x["season"] = CURRENT
    return x.merge(rates, on=["player_id", "season"], how="left", validate="1:1")


def select(data):
    if data.duplicated(["player_id", "season"]).any():
        raise ValueError("Duplicate prime inputs")
    result = []
    for _, group in data.groupby("player_id"):
        a = group.sort_values("season").set_index("season").copy()
        refs = a[(a.regular_gp >= 40) & (a.index < CURRENT)]
        a["attendance"] = a.regular_gp / a.team_gp
        a["reason"] = "retained"
        a.loc[(a.index < CURRENT) & (a.regular_gp < 15), "reason"] = "short"
        for y, x in a[a.attendance.lt(0.65) & a.reason.eq("retained")].iterrows():
            sides = [
                z[["regular_pp75", "mpg"]].mean()
                for z in (
                    refs.loc[refs.index < y].tail(3),
                    refs.loc[refs.index > y].head(3),
                )
                if len(z) >= 2
            ]
            if not sides:
                a.loc[y, "injury_reference"] = "insufficient"
                continue
            base = max(sides, key=lambda z: z.regular_pp75)
            if pd.isna(x.regular_pp75) or base.isna().any():
                a.loc[y, "reason"] = "missing_rate"
                continue
            ratios = [x.mpg / base.mpg, x.regular_pp75 / base.regular_pp75]
            a.loc[y, ["mpg_ratio", "pp75_ratio"]] = ratios
            if min(ratios) < 0.85:
                a.loc[y, "reason"] = "low_availability_and_performance"
        for early, threshold in [(True, 0.80), (False, 0.85)]:
            for y in sorted(a.index[a.reason.eq("retained")], reverse=not early):
                z = (
                    refs[refs.index > y].head(3)
                    if early
                    else refs[refs.index < y].tail(3)
                )
                if len(z) < 2:
                    break
                ratio = a.at[y, "regular_ppg"] / z.regular_ppg.mean()
                a.loc[y, "next_ratio" if early else "previous_ratio"] = ratio
                if ratio >= threshold:
                    break
                a.loc[y, "reason"] = "pre_prime" if early else "post_prime"
        a.loc[
            a.reason.eq("retained") & ((a.team_rank > 2) | (a.regular_ppg < 20)),
            "reason",
        ] = "scoring_role"
        result.append(a.reset_index())
    audit = pd.concat(result, ignore_index=True)
    awards = pd.read_csv(SNAPSHOT.with_name("prime_awards.csv"))
    flags = ["first_team", "second_team", "mvp", "finals_mvp"]
    awards["qualifying_awards"] = (
        awards[flags].eq(1).apply(lambda row: "|".join(row.index[row]), axis=1)
    )
    keys = ["player_id", "season"]
    audit = audit.merge(
        awards[keys + ["qualifying_awards"]], on=keys, how="left", validate="1:1"
    )
    audit["qualifying_awards"] = audit.qualifying_awards.fillna("")
    audit["screen_reason"] = audit.reason
    audit["award_override"] = audit.qualifying_awards.ne("") & audit.reason.ne(
        "retained"
    )
    audit.loc[audit.award_override, "reason"] = "retained"
    return audit
