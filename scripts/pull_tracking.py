"""Refresh NBA player tracking totals, resuming from validated partitions."""
import csv
import subprocess
import sys
from http.client import HTTPException
import gzip
import io
import json
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path("data/player_tracking")
RS, PO = "Regular Season", "Playoffs"
MEASURES = {"Drives": "drives", "Passing": "passes_made",
            "CatchShoot": "catch_shoot_fga", "PullUpShot": "pull_up_fga"}


def targets(today):
    current = today.year - (today.month < 10)
    for year in range(2013, current + 1):
        for phase in (RS, PO):
            if year == current and phase == PO and not 4 <= today.month <= 9:
                continue
            for measure in MEASURES:
                yield (f"{year}-{(year+1)%100:02}", phase, measure), year == current


def params(key):
    season, phase, measure = key
    return dict(LeagueID="00", Season=season, SeasonType=phase, PlayerOrTeam="Player",
                PtMeasureType=measure, PerMode="Totals", LastNGames=0, Month=0,
                OpponentTeamID=0, TeamID=0, DateFrom="", DateTo="", GameScope="",
                Location="", Outcome="", PlayerExperience="", PlayerPosition="",
                SeasonSegment="", StarterBench="", VsConference="", VsDivision="")


def download(key):
    """Use the standard NBA client, with a compact stdlib fallback."""
    try:
        from nba_api.stats.endpoints.leaguedashptstats import LeagueDashPtStats
    except ImportError:
        return compact_request(key)
    try:
        return LeagueDashPtStats(
            season=key[0], season_type_all_star=key[1], pt_measure_type=key[2],
            player_or_team="Player", per_mode_simple="Totals", timeout=20,
        ).nba_response.get_dict()
    except (OSError, ValueError, KeyError, TypeError, HTTPException) as exc:
        print(key, "NBA client failed", repr(exc), flush=True)
        return compact_request(key)


def compact_request(key):
    query = {k: v for k, v in params(key).items() if v != ""}
    url = "https://stats.nba.com/stats/leaguedashptstats?" + urlencode(sorted(query.items()))
    headers = {"Referer": "https://www.nba.com/",
               "User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    with urlopen(Request(url, headers=headers), timeout=20) as response:
        return json.load(response)


def validate(key, rows):
    ids = set()
    total = 0
    for row in rows:
        pid = int(row["player_id"])
        value = float(row[MEASURES[key[2]]])
        if (pid <= 0 or pid in ids or value < 0 or not value.is_integer()
                or (row["season"], row["season_type"]) != key[:2]):
            raise ValueError(f"Invalid row {key} {pid}")
        ids.add(pid)
        total += value
    if total <= 0:
        raise ValueError(f"No activity for {key}")


def parse(key, payload):
    for field, value in params(key).items():
        if field in ("Season", "SeasonType", "PtMeasureType", "PerMode", "PlayerOrTeam"):
            if payload["parameters"][field] != value:
                raise ValueError(f"Unexpected {field}")
    result, = payload["resultSets"]
    names = [name.lower() for name in result["headers"]]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate columns")
    rows = [dict(season=key[0], season_type=key[1], **dict(zip(names, r, strict=True)))
            for r in result["rowSet"]]
    validate(key, rows)
    return sorted(rows, key=lambda r: int(r["player_id"]))


def save(path, rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(buffer.getvalue().encode(), mtime=0))
    tmp.replace(path)


def register(root, catalog):
    source = catalog.read_text(encoding="utf8")
    entries = json.loads(source)["datasets"]
    additions = []
    for measure in MEASURES:
        name = "tracking_" + measure
        paths = sorted((root / measure).glob("*.csv.gz"))
        if not paths or name in entries:
            continue
        with gzip.open(paths[0], "rt", encoding="utf8") as stream:
            columns = next(csv.reader(stream))
        entry = dict(path=f"data/player_tracking/{measure}/*.csv.gz", storage="git",
                     grain="player season and phase totals", key=["season", "season_type", "player_id"],
                     coverage="2013-14 onward, RS and available PO. Check pending.json",
                     refresh="manual", columns=columns)
        additions.append(f'    "{name}": {json.dumps(entry)},')
    if additions:
        token = '    "playtypes":'
        if source.count(token) != 1:
            raise ValueError("Unknown catalog format")
        updated = source.replace(token, chr(10).join(additions + [token]))
        json.loads(updated)
        catalog.write_text(updated, encoding="utf8")


def refresh(today, root=ROOT, fetch=download, sleep=time.sleep, publish=False, current_only=False):
    root.mkdir(parents=True, exist_ok=True)
    contracts = {}
    if root == ROOT:
        contracts = json.loads(Path("DATA_CATALOG.json").read_text(encoding="utf8"))["datasets"]
    pending = {}
    for key, active in targets(today):
        season, phase, measure = key
        path = root / measure / (season + ("_RS.csv.gz" if phase == RS else "_PO.csv.gz"))
        path.parent.mkdir(exist_ok=True)
        if path.exists() and not active:
            try:
                with gzip.open(path, "rt", encoding="utf8") as stream:
                    validate(key, csv.DictReader(stream))
                continue
            except (OSError, EOFError, KeyError, TypeError, ValueError, csv.Error):
                pass
        pending[key] = path
    deferred = {}
    if current_only:
        for key, active in targets(today):
            if not active and key in pending:
                deferred[key] = pending.pop(key)

    def checkpoint():
        if root == ROOT:
            register(root, Path("DATA_CATALOG.json"))
        marker = root / "pending.json"
        outstanding = list(pending) + list(deferred)
        if outstanding:
            marker.write_text(json.dumps(outstanding, indent=2) + "\n")
        else:
            marker.unlink(missing_ok=True)
        if publish:
            subprocess.run(["bash", "scripts/publish_tracking.sh"], check=True)

    # Start with current data even if older partitions need repeated attempts.
    pending = dict(reversed(list(pending.items())))
    attempts = consecutive_errors = 0
    for delay in ((0,) if current_only else (0, 5, 20, 60)):
        if not pending:
            break
        sleep(delay)
        for key, path in list(pending.items()):
            if publish and attempts and attempts % 12 == 0:
                checkpoint()
            attempts += 1
            sleep(1)
            try:
                payload = fetch(key)
                consecutive_errors = 0
                if (active_preseason(key, today) and not path.exists()
                        and payload["resultSets"][0]["rowSet"] == []):
                    del pending[key]
                    continue
                rows = parse(key, payload)
                contract = contracts.get("tracking_" + key[2])
                if contract and list(rows[0]) != contract.get("api_columns", contract["columns"]):
                    raise ValueError(f"Unexpected tracking API schema for {key}")
                save(path, rows)
                del pending[key]
                print(key, len(rows), flush=True)
            except (OSError, HTTPException) as exc:
                consecutive_errors += 1
                print(key, repr(exc), flush=True)
                if consecutive_errors >= 6:
                    checkpoint()
                    raise RuntimeError("Repeated transport failures. Resume on a fresh runner") from exc
            except (KeyError, ValueError, TypeError, IndexError) as exc:
                print(key, repr(exc), flush=True)
    checkpoint()
    if pending:
        raise RuntimeError(f"{len(pending)} outstanding partitions")
    print("Validated", len(list(root.glob("*/*.csv.gz"))), "partitions")


def active_preseason(key, today):
    return ((today.month == 4 and key[1] == PO and int(key[0][:4]) == today.year - 1)
            or (today.month == 10 and key[1] == RS and int(key[0][:4]) == today.year))


if __name__ == "__main__":
    refresh(datetime.now(ZoneInfo("America/Toronto")).date(), publish="--publish" in sys.argv,
            current_only="--current-only" in sys.argv)
