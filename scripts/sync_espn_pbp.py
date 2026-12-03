"""Mirror season Parquets and collect final games since the latest bulk file."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow.parquet as pq

from espn_shot_mix import SHOT_MIX_FILENAME, summarize_season, write_shot_mix

UPSTREAM = (
    "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_nba_pbp"
)
ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
TAG = "espn-nba-play-by-play"
FIRST_SEASON = 2002


def download(url, destination=None):
    for attempt in range(3):
        try:
            request = Request(url, headers={"User-Agent": "pbp-impact-metrics/1.0"})
            with urlopen(request, timeout=30) as response:
                if destination is None:
                    return json.load(response)
                partial = destination.with_suffix(".partial")
                with partial.open("wb") as stream:
                    shutil.copyfileobj(response, stream)
                partial.replace(destination)
                return None
        except OSError as error:
            if isinstance(error, HTTPError) and error.code == 404:
                raise
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def season_name(year):
    return f"play_by_play_{year}.parquet"


def get_season(output, year, reuse=False):
    path = output / season_name(year)
    if not (reuse and path.exists()):
        download(f"{UPSTREAM}/{path.name}", path)
    table = pq.read_table(path, columns=["game_id", "game_date", "season"])
    if table.num_rows == 0 or set(table["season"].unique().to_pylist()) != {year}:
        raise ValueError(f"Invalid season data in {path}")
    dates = table["game_date"].to_pylist()
    if any(day is None for day in dates):
        raise ValueError(f"Missing game date in {path}")
    games = set(map(int, table["game_id"].unique().to_pylist()))
    print(f"{year - 1}-{str(year)[-2:]}: {len(games)} games, {table.num_rows} plays, through {max(dates)}")
    return path, games, min(dates), max(dates)


def scoreboard(day, year):
    payload = download(f"{ESPN}/scoreboard?dates={day:%Y%m%d}")
    if not isinstance(payload.get("events"), list):
        raise ValueError(f"Invalid ESPN scoreboard for {day}")
    return {
        int(event["id"]): (day, event["season"]["type"])
        for event in payload["events"]
        if event["season"]["year"] == year
        and event["season"]["type"] in {2, 3, 5}
        and event["status"]["type"]["name"] in {"STATUS_FINAL", "STATUS_FINAL_OVERTIME"}
    }


def game_plays(item):
    game, (day, season_type) = item
    summary = download(f"{ESPN}/summary?event={game}")
    plays = summary.get("plays")
    if not plays:
        raise ValueError(f"Completed ESPN game {game} has no plays")
    if int(summary["header"]["id"]) != game:
        raise ValueError(f"ESPN returned the wrong game for {game}")
    return {
        "game_id": game, "game_date": day.isoformat(), "season_type": season_type,
        "plays": plays,
    }


def write_tail(output, today, year, bulk_games, bulk_through):
    start = bulk_through or date(year - 1, 10, 1)
    end = min(today, date(year, 7, 15))
    live_games = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        days = (start + timedelta(days=i) for i in range((end - start).days + 1))
        for games in pool.map(lambda day: scoreboard(day, year), days):
            live_games.update(games)
        pending = sorted((game, details) for game, details in live_games.items() if game not in bulk_games)
        records = list(pool.map(game_plays, pending))
    path = output / f"live_games_{year}.json.gz"
    path.write_bytes(gzip.compress(json.dumps(records, separators=(",", ":")).encode(), mtime=0))
    through = max((day for _, (day, _) in pending), default=bulk_through)
    print(f"ESPN supplement: {len(records)} completed games through {through}")
    return path, len(records), through


def gh(repository, *args, **kwargs):
    return subprocess.run(["gh", *args, "--repo", repository], text=True, check=True, **kwargs)


def release_assets(repository):
    endpoint = f"repos/{repository}/releases/tags/{TAG}"
    result = subprocess.run(["gh", "api", endpoint], capture_output=True, text=True)
    if result.returncode:
        if "HTTP 404" not in result.stderr:
            result.check_returncode()
        return None
    release_id = json.loads(result.stdout)["id"]
    pages = subprocess.run(
        ["gh", "api", f"repos/{repository}/releases/{release_id}/assets?per_page=100",
         "--paginate", "--slurp"], capture_output=True, text=True, check=True,
    )
    return {asset["name"]: asset for page in json.loads(pages.stdout) for asset in page}


def publish(repository, paths, assets):
    if assets is None:
        notes = (
            "ESPN NBA play-by-play mirrored from SportsDataverse. "
            "Each Parquet filename uses the season-ending year. "
            "The current season's gzip JSON contains only completed games absent "
            "from its Parquet. See espn_pbp_manifest.json for coverage."
        )
        gh(repository, "release", "create", TAG, "--target", "main", "--latest=false",
           "--title", "ESPN NBA play-by-play archive", "--notes", notes)
        assets = {}
    for path in paths:
        with path.open("rb") as stream:
            digest = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
        if assets.get(path.name, {}).get("digest") != digest:
            gh(repository, "release", "upload", TAG, str(path), "--clobber")
    uploaded = release_assets(repository)
    for path in paths:
        if uploaded.get(path.name, {}).get("size") != path.stat().st_size:
            raise ValueError(f"Missing or incomplete release asset {path.name}")


def build_shot_mix(output, year, current_path, supplement, assets):
    previous_asset = (assets or {}).get(SHOT_MIX_FILENAME)
    previous = None
    if previous_asset:
        previous_path = output / "previous_shot_mix.csv"
        download(f"{previous_asset['browser_download_url']}?asset={previous_asset['id']}", previous_path)
        previous = pd.read_csv(previous_path, keep_default_na=False, na_values=[""])
        previous = previous[previous.season_end_year < year]

    historical = [previous] if previous is not None and not previous.empty else []
    existing_years = set(previous.season_end_year) if previous is not None else set()
    historical_years = set(range(FIRST_SEASON, year))

    def rebuild(season):
        path = output / season_name(season)
        if not path.exists():
            release_asset = (assets or {}).get(path.name)
            url = release_asset["browser_download_url"] if release_asset else f"{UPSTREAM}/{path.name}"
            download(url, path)
        return summarize_season(season, path)

    with ThreadPoolExecutor(max_workers=6) as pool:
        historical.extend(pool.map(rebuild, sorted(historical_years - existing_years)))
    current = summarize_season(year, current_path, supplement)
    path = output / SHOT_MIX_FILENAME
    write_shot_mix(path, historical, current, historical_years)
    return path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".cache/espn-pbp"))
    parser.add_argument("--repository", help="Publish to this GitHub repository's release")
    parser.add_argument("--as-of", type=date.fromisoformat, help="Toronto date for a local replay")
    parser.add_argument("--reuse", action="store_true", help="Reuse already downloaded Parquets locally")
    args = parser.parse_args()
    if args.repository and (args.as_of or args.reuse):
        parser.error("Publication requires fresh source data")
    today = args.as_of or datetime.now(ZoneInfo("America/Toronto")).date()
    year = today.year + int(today.month >= 10)
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    assets = release_assets(args.repository) if args.repository else None
    archived = [
        season for season in range(FIRST_SEASON, year)
        if season_name(season) not in (assets or {})
    ]
    with ThreadPoolExecutor(max_workers=6) as pool:
        historical_paths = list(pool.map(lambda season: get_season(output, season, args.reuse)[0], archived))
    bulk_games, first_day, last_day = set(), None, None
    current = None
    current_paths = []
    try:
        current, bulk_games, first_day, last_day = get_season(output, year, args.reuse)
        current_paths.append(current)
    except HTTPError as error:
        if error.code != 404 or today.month != 10 or season_name(year) in (assets or {}):
            raise
    live, added, supplemental_through = write_tail(output, today, year, bulk_games, last_day)
    manifest = output / "espn_pbp_manifest.json"
    manifest.write_text(json.dumps({
        "first_historical_season_ending_year": FIRST_SEASON,
        "current_season_ending_year": year,
        "bulk_first_game": str(first_day) if first_day else None,
        "bulk_through": str(last_day) if last_day else None,
        "bulk_games": len(bulk_games),
        "supplemental_games": added,
        "completed_games_in_both_files": len(bulk_games) + added,
        "latest_game": str(supplemental_through) if supplemental_through else None,
    }, indent=2) + "\n")
    shot_mix = build_shot_mix(output, year, current, live, assets)
    if args.repository:
        publish(args.repository, [*historical_paths, *current_paths, live, shot_mix, manifest], assets)


if __name__ == "__main__":
    main()
