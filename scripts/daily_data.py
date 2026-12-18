"""Publish only successful datasets, recording failures in the freshness report."""

import hashlib
import os
import staged_feeds
import json
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path


import pandas as pd

import canonical_master as canonical
import fantasy_rankings
from current_volume import RAW, STATUS, refresh_league
from coverage_refresh import DATA, CAREERS, current
from refresh_current_season import current_season, refresh
from refresh_shotdetail import main as shots

LOG = DATA / "nba_player_game_logs.parquet"
ZONES = DATA / "nba-shotdetail-player-season-shot-zones.csv"
REPORT = DATA / "freshness.json"


def git(*args):
    subprocess.run(["git", *args], check=True)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def daily(cache):
    season = current_season()
    report = json.loads(REPORT.read_text()) if REPORT.exists() else {}
    states = report.setdefault("refresh", {})
    from incremental_teams import fingerprints
    from refresh_tasks import Publisher, execute
    from datetime import timedelta

    publisher = Publisher()
    os.environ.setdefault("NBA_LIVE_FALLBACK", "1")
    full = (
        os.getenv("FULL_PBP_REFRESH") == "1"
        or datetime.now(timezone.utc).weekday() == 6
    )
    attempt = os.getenv("GITHUB_RUN_ID", "") + "-" + os.getenv("GITHUB_RUN_ATTEMPT", "")
    staged = os.getenv("STAGED_INPUT")
    master_paths = [
        DATA / name
        for name in (
            "player_advanced_metrics.csv",
            "league_season_averages.csv",
            "player_on_off_volume.csv",
            "player_league_master.csv",
            "run_manifest.json",
            "request_log.json",
        )
    ]
    if staged:
        info = staged_feeds.unpack(Path(staged), cache, LOG)
        if (
            states.get("master", {}).get("status") != "success"
            or states["master"]["last_success"][:10] != stamp()[:10]
        ):
            raise ValueError("Run the daily tracked master first")

    from functools import lru_cache

    @lru_cache(maxsize=1)
    def team_versions():
        return fingerprints(pd.read_parquet(LOG, filters=[("season", "=", season)]))

    def volume():
        versions = team_versions() if states["game_logs"]["status"] == "success" else {}
        refresh_league(season, cache, versions, force=full)

    def awards():
        current(
            cache,
            team_versions(),
            force=full,
            reuse_league=states["league_volume"]["status"] == "success",
        )

    tasks = {
        "game_logs": (
            set(),
            (
                (lambda: staged_feeds.games(LOG, info))
                if staged
                else lambda: subprocess.run(
                    [
                        sys.executable,
                        "-u",
                        "scripts/pull_player_game_logs.py",
                        "--incremental",
                    ],
                    check=True,
                )
            ),
            [LOG],
        ),
        "master": (set(), lambda: refresh(DATA, season, cache), master_paths),
        "shotdetail": (
            {"game_logs"},
            (lambda: staged_feeds.zones(LOG, season)) if staged else shots,
            [ZONES],
        ),
        "fantasy_rankings": (
            {"game_logs"},
            lambda: fantasy_rankings.refresh(LOG, season, fantasy_rankings.OUTPUT),
            [fantasy_rankings.OUTPUT],
        ),
        "rim_events": (
            {"game_logs"},
            lambda: subprocess.run(
                [sys.executable, "-u", "scripts/refresh_rim.py"], check=True
            ),
            [DATA / "rim/live-cdn.json", DATA / "rim/counts-live.json"],
        ),
        "league_volume": ({"master", "game_logs"}, volume, [RAW, STATUS]),
        "award_careers": (
            {"master", "game_logs", "league_volume"},
            awards,
            [
                CAREERS / season,
                CAREERS / "manifest.json",
                DATA / "career_backfill/career_stints.csv.gz",
            ],
        ),
        "canonical_master": (
            {"master", "award_careers", "rim_events"},
            canonical.build,
            [canonical.OUTPUT, canonical.INDEX],
        ),
    }
    print(
        "[plan]",
        season,
        "full team refresh" if full else "incremental teams",
        flush=True,
    )
    completed = {
        k
        for k in tasks
        if attempt != "-"
        and states.get(k, {}).get("run") == attempt
        and states[k].get("status") == "success"
    }
    if staged:
        completed.add("master")
    for key in tasks.keys() - completed:
        states[key] = dict(
            run=attempt,
            status="pending",
            last_success=states.get(key, {}).get("last_success"),
        )
    datasets = report.setdefault("datasets", {})

    def finished(name, paths, result, error, elapsed):
        state = states[name]
        now = datetime.now(timezone.utc)
        state.update(
            attempted_at=(now - timedelta(seconds=elapsed)).isoformat(),
            duration_seconds=elapsed,
            finished_at=now.isoformat(),
        )
        outputs = []
        if error:
            blocked = error.startswith("blocked by ")
            state.update(status="skipped" if blocked else "failed", error=error[:400])
            if not blocked:
                tracked = subprocess.check_output(
                    ["git", "ls-files", "-z", "--", *paths]
                ).split(b"\0")
                if any(tracked):
                    git(
                        "restore",
                        "--worktree",
                        "--",
                        *[p.decode() for p in tracked if p]
                    )
        else:
            outputs = list(paths)
            state.update(status="success", last_success=stamp())
            if name == "game_logs":
                frame = pd.read_parquet(
                    LOG, columns=["game_id", "game_date", "season", "team_off_rating"]
                )
                state["pending_official_ratings"] = sorted(
                    frame.loc[
                        frame.season.eq(season) & frame.team_off_rating.isna(),
                        "game_id",
                    ].unique()
                )
                datasets[name] = dict(
                    through=str(frame.game_date.max()),
                    games=frame.game_id.nunique(),
                    rows=len(frame),
                    sha256=digest(LOG),
                )
            elif name == "shotdetail":
                extra = result or []
                outputs.extend(extra)
                state["event_partitions"] = [
                    str(path.relative_to(DATA)) for path in extra
                ]
                state["provisional_games"] = []
                for file in extra:
                    frame = pd.read_parquet(file)
                    if "SOURCE" in frame:
                        state["provisional_games"].extend(
                            sorted(
                                frame.loc[
                                    frame.SOURCE.eq("nba_cdn"), "GAME_ID"
                                ].unique()
                            )
                        )
                datasets[name] = dict(
                    season=season, rows=len(pd.read_csv(ZONES)), sha256=digest(ZONES)
                )
            elif name == "master":
                meta = json.loads((DATA / "run_manifest.json").read_text())
                datasets[name] = dict(
                    season=season,
                    rows=meta["master_rows"],
                    published_input_time=meta["finished_at_utc"],
                )
                datasets["tracked_volume"] = meta["volume_join"]
            elif name == "league_volume":
                datasets[name] = json.loads(STATUS.read_text())
            elif name == "canonical_master":
                datasets[name] = json.loads(canonical.INDEX.read_text())
            elif name == "award_careers":
                archive = json.loads((CAREERS / "manifest.json").read_text())
                datasets[name] = dict(
                    seasons=len(archive),
                    season=season,
                    completed_stints=sum(m["completed_stints"] for m in archive),
                    raw_partitions=len(list(CAREERS.glob("*/raw_volume.parquet"))),
                )
        report["checked_at"] = stamp()
        REPORT.write_text(json.dumps(report, indent=2, default=str) + "\n")
        try:
            publisher.save(name, outputs + [REPORT])
        except Exception:
            # Do not skip a validated but unpublished task on the next pass.
            state["status"] = "publication_failed"
            REPORT.write_text(json.dumps(report, indent=2, default=str) + "\n")
            raise

    failures = execute(tasks, finished, completed)
    if failures:
        raise SystemExit("Failed or blocked: " + ", ".join(sorted(failures)))


if __name__ == "__main__":
    root = Path(".cache/daily") / stamp()[:10]
    if (
        os.getenv("FULL_PBP_REFRESH") == "1"
        or datetime.now(timezone.utc).weekday() == 6
    ):
        root = root / ("full-" + os.getenv("GITHUB_RUN_ID", stamp()))
    os.environ["NBA_CACHE"] = str(root / "nba")
    os.environ.setdefault("PBP_INTERVAL", "3")
    daily(root / "pbp")
