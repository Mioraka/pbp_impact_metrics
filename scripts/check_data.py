"""Check the published local snapshots without network calls or tracked writes."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import pyarrow.parquet as pq

from build_advanced_master import build_master, read_metric_definitions
from join_on_off_volume_to_master import run as join_volume
from pull_on_off_volume import STATS, cache_path, validate_payload
from pull_playtypes import read_archive

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_master():
    manifest = load(DATA / "run_manifest.json")
    require(manifest["complete"] and manifest["volume_refresh_complete"], "Incomplete master")
    with TemporaryDirectory() as tmp:
        output = Path(tmp) / "rebuilt.csv"
        build_master(DATA / "player_list.csv", DATA / "player_advanced_metrics.csv",
                     DATA / "league_season_averages.csv", output,
                     read_metric_definitions(DATA / "metric_definitions.csv"))
        summary = join_volume(output, DATA / "player_on_off_volume.csv", output)
        require(summary == manifest["volume_join"], "Volume join differs from manifest")
        master = pd.read_csv(DATA / "player_league_master.csv", low_memory=False)
        pd.testing.assert_frame_equal(master, pd.read_csv(output, low_memory=False),
                                      rtol=1e-10, atol=1e-10)
    require(len(master) == manifest["master_rows"], "Master size differs from manifest")
    print(f"Master matched: {len(master):,} rows, {master.Player_id.nunique()} players, "
          f"{master.metrics.nunique()} metrics, refreshed {manifest['refreshed_season']}")


def check_volume():
    inventory = load(DATA / "league_team_seasons.json")
    status = load(ROOT / "state/league_volume/status.json")
    cache = ROOT / "state/on_off_volume/cache"
    jobs = {(team["Season"], team["Team_id"], stat) for team in inventory for stat in STATS}
    require(len(jobs) == len(inventory) * len(STATS) == status["total_requests"],
            "Duplicate or missing team-season jobs")
    if cache.exists():
        for job in sorted(jobs):
            validate_payload(load(cache_path(cache, *job)))
    raw = pd.read_csv(DATA / "league_player_on_off_volume_raw.csv", dtype={"Team_id": str})
    observed = set(zip(raw.Season, raw.Team_id, raw.Stat))
    require(observed == jobs and len(raw) == status["raw_rows"], "Raw volume coverage mismatch")
    print(f"Raw volume: {len(raw):,} rows, {len(jobs):,} response keys")


def check_careers():
    folder = DATA / "award_career_metrics"
    manifests = load(folder / "manifest.json")
    seasons = {entry["season"] for entry in manifests}
    require(len(seasons) == len(manifests) and seasons == {p.name for p in folder.iterdir() if p.is_dir()},
            "Career archive season mismatch")
    totals = {}
    for entry in manifests:
        path = folder / entry["season"]
        require(load(path / "manifest.json") == entry and not entry["failed_requests"]
                and entry["completed_stints"] == entry["expected_stints"] > 0, f"Incomplete {path}")
        for name in ("player_on_off", "team_metrics", "league_metrics"):
            rows = pq.read_metadata(path / f"{name}.parquet").num_rows
            require(rows > 0 and rows % entry["expected_metrics"] == 0, f"Invalid size: {path}/{name}")
            if name == "player_on_off":
                require(rows == entry["completed_stints"] * entry["expected_metrics"] * 3,
                        f"Unexpected player coverage: {path}")
            totals[name] = totals.get(name, 0) + rows
    print(f"Career archive: {len(seasons)} seasons, {totals}")


def check_nba():
    logs = pd.read_parquet(DATA / "nba_player_game_logs.parquet",
                           columns=["game_date", "game_id", "player_id", "team_id"])
    require(not logs.empty and not logs.duplicated(["game_id", "player_id", "team_id"]).any(),
            "Empty game logs or duplicate player-team-games")
    print(f"Game logs: {len(logs):,} rows, {logs.game_id.nunique():,} games through {logs.game_date.max()}")
    groups = read_archive(DATA / "nba_player_playtypes.csv.gz")
    require(groups, "Empty play types")
    print(f"Play types: {sum(map(len, groups.values())):,} rows in {len(groups)} partitions")
    zones = pd.read_csv(DATA / "nba-shotdetail-player-season-shot-zones.csv")
    for stat in ("fga", "fgm"):
        parts = [col for col in zones if col.endswith("_" + stat)
                 and col not in {"total_" + stat, "games_with_fga"}]
        require(zones[parts].sum(axis=1).eq(zones["total_" + stat]).all(), f"Zone {stat} mismatch")
    print(f"Shot zones: {len(zones):,} rows through {zones.season.max()}")


if __name__ == "__main__":
    check_master()
    check_volume()
    check_careers()
    check_nba()
