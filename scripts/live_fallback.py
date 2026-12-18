"""Provisional NBA live records. Never infer official advanced ratings."""

import math
import os
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests

HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "max-age=0",
    "Connection": "keep-alive",
    "Host": "cdn.nba.com",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:158.0) Gecko/20100101 Firefox/158.0",
    "Referer": "https://www.nba.com/",
}
ROOT = "https://cdn.nba.com/static/json/"
FIELDS = dict(
    zip(
        "pts ast reb oreb dreb stl blk tov fgm fga fg3m fg3a ftm fta pf plus_minus".split(),
        (
            "points assists reboundsTotal reboundsOffensive reboundsDefensive steals blocks "
            "turnovers fieldGoalsMade fieldGoalsAttempted threePointersMade threePointersAttempted "
            "freeThrowsMade freeThrowsAttempted foulsPersonal plusMinusPoints"
        ).split(),
    )
)


def read(path):
    # Share completed game payloads across processes within a single Actions attempt.
    cache = None
    if (
        path.startswith("liveData/")
        and os.getenv("RUNNER_TEMP")
        and os.getenv("GITHUB_RUN_ID")
    ):
        root = Path(os.environ["RUNNER_TEMP"]) / (
            "nba-"
            + os.environ["GITHUB_RUN_ID"]
            + "-"
            + os.getenv("GITHUB_RUN_ATTEMPT", "1")
        )
        root.mkdir(exist_ok=True)
        cache = root / Path(path).name
        if cache.exists():
            return json.loads(cache.read_bytes())
    for attempt in range(3):
        try:
            response = requests.get(ROOT + path, headers=HEADERS, timeout=25)
            response.raise_for_status()
            payload = response.json()
            if cache:
                data = payload["game"]
                if not path.endswith("_" + data["gameId"] + ".json"):
                    raise ValueError("Unexpected game ID")
                if data.get("gameStatus") == 3 or any(
                    a.get("actionType") == "game" and a.get("subType") == "end"
                    for a in data.get("actions", [])
                ):
                    with NamedTemporaryFile(dir=root, delete=False) as tmp:
                        tmp.write(json.dumps(payload).encode())
                    Path(tmp.name).replace(cache)
            return payload
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def game(kind, gid):
    result = read(f"liveData/{kind}/{kind}_{gid}.json")["game"]
    if result["gameId"] != gid:
        raise ValueError(f"Wrong game for {gid}")
    return result


def box(item):
    gid, day, season = item
    data = game("boxscore", gid)
    if data["gameStatus"] != 3 or data["gameCode"][:8] != day.strftime("%Y%m%d"):
        raise ValueError(f"Unconfirmed game {gid}")
    rows = []
    for home in (True, False):
        team, opp = (
            (data["homeTeam"], data["awayTeam"])
            if home
            else (data["awayTeam"], data["homeTeam"])
        )
        abbr = team["teamTricode"]
        start = len(rows)
        for player in team["players"]:
            if str(player["played"]) != "1":
                continue
            stats = player["statistics"]
            r = {k: stats[v] for k, v in FIELDS.items()}
            minutes, seconds = stats["minutes"][2:-1].split("M")
            for label in ("fg", "fg3", "ft"):
                attempts = r[label + "a"]
                r[label + "_pct"] = (
                    round(r[label + "m"] / attempts, 3) if attempts else None
                )
            rows.append(
                dict(
                    r,
                    game_date=day,
                    game_id=gid,
                    season=season,
                    season_id=gid[2:3] + season[:4],
                    season_type=(
                        "Regular Season" if gid.startswith("002") else "Playoffs"
                    ),
                    player_id=player["personId"],
                    player_name=player["name"],
                    team_id=team["teamId"],
                    team_name=team["teamCity"] + " " + team["teamName"],
                    team_abbreviation=abbr,
                    matchup=abbr + (" vs. " if home else " @ ") + opp["teamTricode"],
                    wl="W" if team["score"] > opp["score"] else "L",
                    min=round(int(minutes) + float(seconds) / 60),
                    fantasy_pts=r["pts"]
                    + 1.2 * r["reb"]
                    + 1.5 * r["ast"]
                    + 3 * (r["stl"] + r["blk"])
                    - r["tov"],
                )
            )
        block = rows[start:]
        if (
            len(set(x["player_id"] for x in block)) != len(block)
            or len(block) < 5
            or sum(x["pts"] for x in block) != team["score"]
            or sum(x["fga"] for x in block) != team["statistics"]["fieldGoalsAttempted"]
        ):
            raise ValueError(f"Incomplete box {gid}")
    return rows


def schedule_for(season, fetch=None):
    fetch = fetch or read
    for suffix in ("_1", ""):
        try:
            schedule = fetch(f"staticData/scheduleLeagueV2{suffix}.json")[
                "leagueSchedule"
            ]
            if schedule["seasonYear"] == season and schedule["gameDates"]:
                return schedule
        except (requests.RequestException, KeyError, ValueError) as exc:
            print("Schedule request failed", suffix, exc)
    else:
        raise ValueError("No current NBA schedule")


def missing(season, start, end, known):
    schedule = schedule_for(season)
    jobs = {}
    for block in schedule["gameDates"]:
        day = datetime.strptime(block["gameDate"].split()[0], "%m/%d/%Y").date()
        if start <= day <= end:
            for entry in block["games"]:
                gid = entry["gameId"]
                if (
                    gid.startswith(("002", "004"))
                    and entry["gameStatus"] == 3
                    and gid not in known
                ):
                    jobs[gid] = (gid, day, season)
    with ThreadPoolExecutor(4) as pool:
        return [row for batch in pool.map(box, jobs.values()) for row in batch]


def events(gid):
    result = []
    for a in game("playbyplay", gid)["actions"]:
        if not a.get("isFieldGoal"):
            continue
        x, y = a.get("xLegacy"), a.get("yLegacy")
        distance = (
            int(math.hypot(x, y) / 10) if None not in (x, y) else int(a["shotDistance"])
        )
        three = a["actionType"] == "3pt"
        if a["actionType"] not in ("2pt", "3pt") or a["shotResult"] not in (
            "Made",
            "Missed",
        ):
            raise ValueError(f"Invalid shot {gid}")
        zone = "Above the Break 3" if three else "Mid-Range"
        if three and y is not None and y <= 140 and x is not None and abs(x) >= 220:
            zone = ("Left" if x < 0 else "Right") + " Corner 3"
        elif not three and x is not None and y is not None:
            if distance < 4:
                zone = "Restricted Area"
            elif abs(x) <= 80 and y <= 137:
                zone = "In The Paint (Non-RA)"
        action = " ".join(filter(None, [a.get("descriptor"), a["subType"]])).title()
        if not action.endswith("Shot"):
            action += " Shot"
        result.append(
            dict(
                GAME_ID=gid,
                GAME_EVENT_ID=a["actionNumber"],
                PLAYER_ID=a["personId"],
                PLAYER_NAME=a.get("playerName"),
                TEAM_ID=a["teamId"],
                PERIOD=a["period"],
                ACTION_TYPE=action,
                SHOT_TYPE=a["actionType"].upper() + " Field Goal",
                SHOT_ZONE_BASIC=zone,
                SHOT_DISTANCE=distance,
                LOC_X=x,
                LOC_Y=y,
                SHOT_MADE_FLAG=int(a["shotResult"] == "Made"),
                SHOT_ATTEMPTED_FLAG=1,
                EVENT_TYPE=a["shotResult"] + " Shot",
                SOURCE="nba_cdn",
            )
        )
    # NBA Stats ShotChartDetail, retrieved 2026-12-18. Live feed omitted this event.
    if gid == "0022600345" and not any(r["GAME_EVENT_ID"] == 702 for r in result):
        result.append(
            dict(
                {
                    "GRID_TYPE": "Shot Chart Detail",
                    "GAME_ID": "0022600345",
                    "GAME_EVENT_ID": 702,
                    "PLAYER_ID": 203507,
                    "PLAYER_NAME": "Giannis Antetokounmpo",
                    "TEAM_ID": 1610612748,
                    "TEAM_NAME": "Miami Heat",
                    "PERIOD": 4,
                    "MINUTES_REMAINING": 5,
                    "SECONDS_REMAINING": 56,
                    "EVENT_TYPE": "Missed Shot",
                    "ACTION_TYPE": "Tip Layup Shot",
                    "SHOT_TYPE": "2PT Field Goal",
                    "SHOT_ZONE_BASIC": "Restricted Area",
                    "SHOT_ZONE_AREA": "Center(C)",
                    "SHOT_ZONE_RANGE": "Less Than 8 ft.",
                    "SHOT_DISTANCE": 0,
                    "LOC_X": -5,
                    "LOC_Y": 0,
                    "SHOT_ATTEMPTED_FLAG": 1,
                    "SHOT_MADE_FLAG": 0,
                    "GAME_DATE": "20261212",
                    "HTM": "MIA",
                    "VTM": "NYK",
                },
                SOURCE="nba_stats",
            )
        )
    return result
