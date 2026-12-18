"""Independent NBA CDN regular-season feed. Keep provisional data separate."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import re

import pandas as pd
from scripts.live_fallback import read as get, schedule_for, FIELDS

from .build import ROOT, BASE, publish, catalog
from .pbp import season_name

STATS = {k: v for k, v in FIELDS.items() if k != "plus_minus"}


def calendar(season):
    feed = schedule_for(season, get)
    rows = []
    for day in feed["gameDates"]:
        for game in day["games"]:
            gid = game["gameId"]
            if not re.fullmatch("002" + season[2:4] + r"\d{5}", gid):
                continue
            rows.append(dict(season=season, season_type="Regular Season", game_id=gid,
                             date=game["gameDateEst"][:10], status=game["gameStatus"],
                             status_text=game["gameStatusText"],
                             home_id=game["homeTeam"]["teamId"], away_id=game["awayTeam"]["teamId"]))
    if rows:
        return pd.DataFrame(rows)
    raise ValueError("No matching schedule")


def box(game):
    raw = get(f"liveData/boxscore/boxscore_{game.game_id}.json")["game"]
    if raw["gameStatus"] != 3 or raw["gameId"] != game.game_id:
        raise ValueError("Unexpected game or status")
    rows = []
    for side, team_id in [("homeTeam", game.home_id), ("awayTeam", game.away_id)]:
        team = raw[side]
        if team["teamId"] != team_id:
            raise ValueError("Team mismatch")
        points = 0
        for player in team["players"]:
            if player["played"] != "1":
                continue
            stats = player["statistics"]
            row = {key: stats[field] for key, field in STATS.items()}
            row.update(season=game.season, season_type=game.season_type, game_id=game.game_id,
                       game_date=game.date, team_id=team_id, player_id=player["personId"],
                       player_name=player["name"], min=pd.Timedelta(stats["minutes"]).total_seconds()/60)
            points += row["pts"]
            rows.append(row)
        if points != team["score"]:
            raise ValueError(f"Score mismatch {game.game_id}")
    return rows


def run(year, recent=None):
    season = season_name(year)
    df = calendar(season)
    prefix = "cdn/" + season + "/"
    publish(df, prefix+"schedule", BASE+["game_id"], "NBA CDN")
    finals = df[df.status.eq(3)].sort_values(["date", "game_id"])
    if finals.empty:
        catalog()
        return
    name = prefix + ("recent" if recent else "player_games")
    path = ROOT / (name+".parquet")
    prior = pd.DataFrame()
    if recent:
        finals = finals.tail(recent)
    elif path.exists():
        prior = pd.read_parquet(path)
        prior = prior[prior.game_id.isin(finals.iloc[:-30].game_id)]
        finals = finals[~finals.game_id.isin(prior.game_id)]
    with ThreadPoolExecutor(4) as pool:
        rows = [r for game in pool.map(box, finals.itertuples()) for r in game]
    games = pd.concat([prior, pd.DataFrame(rows)], ignore_index=True)
    publish(games, name, BASE+["game_id", "team_id", "player_id"], "NBA CDN")
    catalog()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("year", type=int)
    parser.add_argument("--recent", type=int)
    options = parser.parse_args()
    run(options.year, options.recent)

