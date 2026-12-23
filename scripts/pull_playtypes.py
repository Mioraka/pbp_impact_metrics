"""Download NBA Stats Synergy player offense totals."""
import argparse
import csv
import json
import gzip
import io
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

FIRST_YEAR = 2012
PLAY_CATEGORIES = {
    "Isolation": "单打/背打",
    "Transition": "转换进攻",
    "PRBallHandler": "持球挡拆",
    "PRRollman": "无球终结",
    "Postup": "单打/背打",
    "Spotup": "无球投射",
    "Handoff": "无球投射",
    "Cut": "无球终结",
    "OffScreen": "无球投射",
    "OffRebound": "补篮及其他",
    "Misc": "补篮及其他",
}
PLAYS = list(PLAY_CATEGORIES)
RS, PO = "Regular Season", "Playoffs"
URL = "https://stats.nba.com/stats/synergyplaytypes"
HEADERS = {"Referer": "https://www.nba.com/", "User-Agent": "Mozilla/5.0", "Accept": "application/json"}
FIELDS = """SEASON_ID PLAYER_ID PLAYER_NAME TEAM_ID TEAM_ABBREVIATION TEAM_NAME PLAY_TYPE TYPE_GROUPING
PERCENTILE GP POSS_PCT PPP FG_PCT FT_POSS_PCT TOV_POSS_PCT SF_POSS_PCT PLUSONE_POSS_PCT
SCORE_POSS_PCT EFG_PCT POSS PTS FGM FGA FGMX""".split()


def parameters(key):
    year, phase, play = key
    return dict(LeagueID="00", PerMode="Totals", PlayType=play, PlayerOrTeam="P",
                SeasonType=phase, SeasonYear=f"{year}-{(year+1)%100:02}", TypeGrouping="offensive")


def download(key):
    request = Request(URL + "?" + urlencode(parameters(key)), headers=HEADERS)
    with urlopen(request, timeout=35) as response:
        return json.load(response)


OUTPUT = Path("data/nba_player_playtypes.csv.gz")
SOURCE_COLUMNS = ["season", "season_type"] + [name.lower() for name in FIELDS]
COLUMNS = SOURCE_COLUMNS + ["playtype_category"]


def validate(key, rows):
    year, phase, play = key
    expected_id = ("2" if phase == RS else "4") + str(year)
    seen = set()
    for row in rows:
        identity = (int(row["player_id"]), int(row["team_id"]))
        if (row["season_id"] != expected_id or row["play_type"].lower() != play.lower()
                or row["playtype_category"] != PLAY_CATEGORIES[play]
                or row["type_grouping"].lower() != "offensive"
                or int(row["poss"]) <= 0 or int(row["pts"]) < 0 or identity in seen):
            raise ValueError(f"Invalid or duplicate record for {key} {identity}")
        seen.add(identity)


def parse(key, payload):
    params = parameters(key)
    if payload["parameters"] != params:
        raise ValueError(f"Wrong request echoed for {key}")
    result, = payload["resultSets"]
    if result["name"] != "SynergyPlayType" or sorted(result["headers"]) != sorted(FIELDS):
        raise ValueError(f"Unexpected schema for {key}")
    rows = []
    for values in result["rowSet"]:
        raw = dict(zip(result["headers"], values, strict=True))
        rows.append(dict(season=params["SeasonYear"], season_type=key[1],
                         playtype_category=PLAY_CATEGORIES[key[2]],
                         **{k.lower(): v for k, v in raw.items()}))
    validate(key, rows)
    return rows


def fetch(key):
    for attempt in range(3):
        try:
            time.sleep(0.5)
            rows = parse(key, download(key))
            print(key, len(rows), flush=True)
            return rows
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as error:
            print(f"{key} attempt {attempt+1}/3: {type(error).__name__}: {error}", flush=True)
            if attempt == 2:
                raise RuntimeError(f"Failed to fetch {key}") from error
            time.sleep(3 * (attempt + 1))


def read_archive(path, *, migrate=False):
    groups = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        legacy = migrate and reader.fieldnames == SOURCE_COLUMNS
        if not legacy and reader.fieldnames != COLUMNS:
            raise ValueError("Unexpected archive columns")
        for row in reader:
            phase = row["season_type"]
            play = next((p for p in PLAYS if p.lower() == row["play_type"].lower()), None)
            if play is None:
                raise ValueError(f"Unknown play type: {row['play_type']}")
            if legacy:
                row["playtype_category"] = PLAY_CATEGORIES[play]
            key = int(row["season"][:4]), phase, play
            if phase not in (RS, PO) or row["season"] != parameters(key)["SeasonYear"]:
                raise ValueError(f"Invalid season for {key}")
            groups.setdefault(key, []).append(row)
    for key, rows in groups.items():
        validate(key, rows)
    return groups


def publish(groups, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        with gzip.GzipFile(staged, "wb", mtime=0) as gz, io.TextIOWrapper(
                gz, encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
            writer.writeheader()
            for key in sorted(groups):
                writer.writerows(sorted(groups[key], key=lambda r: (int(r["player_id"]), int(r["team_id"]))))
        if counts(read_archive(staged)) != counts(groups):
            raise ValueError("Archive verification failed")
        staged.replace(path)


def counts(groups):
    return {key: len(rows) for key, rows in groups.items()}


def refresh(path, today, rebuild=False, verify=False):
    current = today.year - (today.month < 10)
    groups = read_archive(path, migrate=not verify) if path.exists() else {}
    required = {(y, phase, play) for y in range(FIRST_YEAR, current)
                for phase in (RS, PO) for play in PLAYS}
    # New play types can take several games to appear in the NBA feed.
    mature = set()
    if today.month != 10:
        mature |= {(current, RS, play) for play in PLAYS}
    if 6 <= today.month <= 9:
        mature |= {(current, PO, play) for play in PLAYS}
    if verify:
        if not groups or (required | mature).difference(groups):
            raise ValueError("Incomplete play type archive")
    else:
        phases = [RS] + ([PO] if 4 <= today.month <= 9 else [])
        active = {(current, phase, play) for phase in phases for play in PLAYS}
        keys = sorted(active | (required if rebuild else required.difference(groups)))
        # Retry only transient transport failures, with no concurrent requests
        # in the recovery pass. Keep publication atomic across all partitions.
        def apply(key, rows):
            if rows:
                groups[key] = rows
            elif key in required or key in mature or key in groups:
                raise ValueError(f"Unexpected empty response for {key}")

        pending = []
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = {key: pool.submit(fetch, key) for key in keys}
            for key, job in jobs.items():
                try:
                    apply(key, job.result())
                except RuntimeError as exc:
                    if not isinstance(exc.__cause__, (OSError, HTTPException)):
                        raise
                    pending.append(key)
        if pending:
            print(f"Retrying {len(pending)} failed partitions serially", flush=True)
            time.sleep(30)
            for key in pending:
                apply(key, fetch(key))
        if not groups:
            raise ValueError("No data returned")
        publish(groups, path)
    print(f"{len(groups)} partitions, {sum(counts(groups).values())} rows")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--rebuild", action="store_true")
    modes.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    refresh(OUTPUT, datetime.now(ZoneInfo("America/Toronto")).date(), args.rebuild, args.verify)
