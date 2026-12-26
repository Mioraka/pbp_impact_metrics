"""Offline examples for QUERY_RECIPES.md. Run from the repository root."""
import json
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

TABLES = json.loads(Path("DATA_CATALOG.json").read_text())["datasets"]
RS, PO = "Regular Season", "Playoffs"


def rates(season, phase=RS, minimum=1):
    """One player-season per phase, including all team stints."""
    logs = pd.read_parquet(TABLES["game_logs"]["path"],
                           filters=[("season", "=", season), ("season_type", "=", phase)],
                           columns=["game_id", "team_id", "player_id", "player_name",
                                    "game_date", "pts", "fga", "fta"])
    if logs.empty or logs.duplicated(["game_id", "player_id", "team_id"]).any():
        raise ValueError("Missing or duplicate game logs")
    grouped = logs.sort_values("game_date").groupby("player_id")
    x = grouped[["pts", "fga", "fta"]].sum(min_count=1)
    x = x.where(grouped[["pts", "fga", "fta"]].count().eq(grouped.size(), axis=0))
    x["name"] = grouped.player_name.last()
    x["gp"] = grouped.game_id.nunique()
    x["ppg"] = x.pts / x.gp
    attempts = 2 * (x.fga + .44 * x.fta)
    x["ts"] = x.pts / attempts.where(attempts > 0)
    return x.loc[x.gp >= minimum]


def playoffs(season, min_rs=50, min_po=3):
    rs = rates(season, RS, min_rs)
    po = rates(season, PO, min_po)
    x = rs.join(po[["gp", "ppg", "ts"]], how="inner", rsuffix="_po", validate="1:1")
    x["ppg_change"] = x.ppg_po / x.ppg.where(x.ppg > 0) - 1
    x["ts_change_pp"] = 100 * (x.ts_po - x.ts)
    return x


def impact(season, phase=RS):
    """League-relative offense, defense and net swings by player-team stint."""
    offense = "Pts per 100 Possessions"
    defense = offense + " - Defense"
    keys = ["Player_id", "Team_id"]
    columns = keys + ["PLAYER_NAME", "Team", "Games", "MinutesOn", "metrics",
                      "Court Status", "PlayerValue", "PlayerMinusLeague"]
    frame = pd.read_parquet(TABLES["impact"]["path"], columns=columns, filters=[
        ("Season", "=", season), ("SeasonType", "=", phase),
        ("metrics", "in", [offense, defense])])
    if frame.empty:
        raise ValueError("No impact coverage")
    result = frame.groupby(keys)[["PLAYER_NAME", "Team", "Games", "MinutesOn"]].first()
    for metric, label in [(offense, "ortg"), (defense, "drtg")]:
        part = frame.loc[frame.metrics == metric]
        values = part.pivot(index=keys, columns="Court Status", values="PlayerValue")
        relative = part.pivot(index=keys, columns="Court Status", values="PlayerMinusLeague")
        result[label] = values["On"]
        result[label + "_vs_lg"] = relative["On"]
        result[label + "_off_vs_lg"] = relative["Off"]
        result[label + "_swing"] = values["On-Off"]
    result["net"] = result.ortg - result.drtg
    result["net_swing"] = result.ortg_swing - result.drtg_swing
    return result


def zones(player_id, season, phase=RS):
    df = pd.read_csv(TABLES["zones"]["path"])
    rows = df[(df.nba_player_id == player_id) & (df.season == season)
              & (df.season_phase == phase.lower().replace(" ", "_"))]
    if len(rows) != 1:
        raise ValueError("Expected exactly one zone row")
    row = rows.iloc[0]
    labels = ["0_3", "3_10", "10_16", "16_to_3p", "corner_3", "arc_3", "unclassified"]
    x = pd.DataFrame({stat: [row[z+"_"+stat] for z in labels] for stat in ("fgm","fga")},
                     index=labels)
    games = rates(season, phase).loc[player_id]
    if x.fga.sum() != row.total_fga or x.fga.sum() != games.fga:
        raise ValueError("Zone or game log attempts disagree")
    x["fga_per_game"] = x.fga / games.gp
    x["fg_pct"] = x.fgm / x.fga.where(x.fga > 0)
    return x


def close_scoring(player_id, year, phase=RS, seconds=120, low=-3, high=-1):
    """Q4 and OT offense. Attribute the full possession using its start state."""
    if low > high or seconds < 0 or phase not in (RS, PO):
        raise ValueError("Invalid window or phase")
    path = Path("data/hub/possessions") / f"{int(year)}.parquet"
    if not path.is_file():
        raise FileNotFoundError(f"Missing local possession partition {path}. See docs/analysis-hub.md")
    table = pq.read_table(path, filters=[("season_type", "=", phase), ("counted", "=", True),
                                         ("period", ">=", 4), ("start_cs", ">=", 0), ("start_cs", "<=", seconds*100),
                                         ("start_margin", ">=", low), ("start_margin", "<=", high)])
    games = set()
    points = poss = restored = unknown = 0
    for row in table.to_pylist():
        lineup = row["offense_players"]
        if not lineup or len(lineup) != 5 or len(set(lineup)) != 5 or None in lineup:
            unknown += 1
            continue
        if player_id not in lineup:
            continue
        poss += 1
        restored += int(row["recovery_method"] is not None)
        games.add(row["game_id"])
        points += sum(e["value"] for e in row["events"]
                      if e["player_id"] == player_id and e["stat"] == "PTS"
                      and e["team_id"] == row["offense_team"])
    return dict(games=len(games), possessions=poss, points=points,
                pp75=75*points/poss if poss else None, restored=restored,
                unknown_lineups_in_window=unknown)
