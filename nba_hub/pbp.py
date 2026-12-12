"""PBPStats shooting foul splits. Missing sparse counters mean zero."""
import requests
import pandas as pd
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def season_name(year):
    return f"{year}-{(year+1)%100:02d}"


def fetch(season, phase, entity, **filters):
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])))
        response = session.get("https://api.pbpstats.com/get-totals/nba",
                               params=dict(Season=season, SeasonType=phase, Type=entity, **filters),
                               timeout=90)
        response.raise_for_status()
        rows = response.json()["multi_row_table_data"]
    if not rows or any(not r.get("EntityId") or "GamesPlayed" not in r for r in rows):
        raise ValueError("Invalid PBPStats summary")
    if len(rows) >= 500:
        raise OverflowError("Capped PBPStats response")
    return rows


FIELDS = {"FG2A": "fg2a", "FG3A": "fg3a", "FTA": "fta",
          "TwoPtShootingFoulsDrawn": "foul2", "ThreePtShootingFoulsDrawn": "foul3",
          "2pt And 1 Free Throw Trips": "and1_2", "3pt And 1 Free Throw Trips": "and1_3"}


def totals(rows, kind):
    df = pd.DataFrame(rows)
    if not {"FTA", "FG2A", "FG3A"}.issubset(df):
        raise ValueError("Missing volume columns")
    key = kind + "_id"
    df[key] = df.EntityId.astype("int64")
    if "TeamAbbreviation" in df:
        combined = df.TeamAbbreviation.str.fullmatch(r"TOT|[2-9]TM", na=False)
        df = df.loc[combined | ~df[key].isin(df.loc[combined, key])]
    for field in FIELDS:
        if field not in df:
            df[field] = 0
    return df.groupby(key)[list(FIELDS)].sum().rename(columns=FIELDS)


def splits(frame):
    x = frame.copy()
    x["fta2"] = 2*x.foul2 - x.and1_2
    x["fta3"] = 3*x.foul3 - 2*x.and1_3
    x["other_fta"] = x.fta - x.fta2 - x.fta3
    for n in ("2", "3"):
        fga = x["fg"+n+"a"]
        shooting = x.fta2 + x.fta3
        x["ftr"+n] = x["fta"+n] / fga.where(fga > 0)
        x["share"+n] = x["fta"+n] / shooting.where(shooting > 0)
    return x


def collect(season, phase):
    teams = totals(fetch(season, phase, "Team"), "team")
    try:
        rows = fetch(season, phase, "Player")
    except (OverflowError, requests.RequestException):
        rows = []
        for team in teams.index:
            batch = fetch(season, phase, "Player", TeamId=team)
            if (any(str(r.get("TeamId")) != str(team) for r in batch)
                    or len({r["EntityId"] for r in batch}) != len(batch)):
                raise ValueError(f"Invalid team split for {team}")
            rows.extend(batch)
    players = totals(rows, "player")
    difference = teams.sum() - players.sum()
    if difference.drop(["fg2a", "fg3a"]).ne(0).any():
        raise ValueError("Player and team shooting totals disagree")
    league = splits(teams.sum().to_frame().T)
    for col in ["fg2a", "fg3a"]:
        league[col + "_team_minus_player"] = difference[col]
    return {"team": splits(teams).reset_index(), "player": splits(players).reset_index(),
            "league": league}
