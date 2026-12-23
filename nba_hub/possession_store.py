"""Versioned local possession store, snapshot checks and explicit release transfer."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow.parquet as pq

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts/possessions"
REFERENCE = SCRIPTS / "reviewed.json"
DEFAULT = Path("data/hub/possessions")
REPO = "Mioraka/pbp_impact_metrics"
YEARS = range(1996, 2026)
V1 = "possessions-v1"
V1_HASH = "07ddfe7008e5c667bb26814252183b44a85652c254d7af69bd41f240b3b6d025"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def coverage(path):
    with duckdb.connect() as db:
        db.from_parquet(str(path)).create_view("p")
        result = db.sql("""
        SELECT season,season_type,count(*),sum(counted),count(distinct game_id),
          count(distinct (game_id,period,possession_number)),
          count(*) filter(where recovery_method='estimated_count'),
          count(*) filter(where recovery_method='team_reconstructed'),
          count(*) filter(where recovery_method='same_game_lineup'),
          count(*) filter(where game_id is null or not regexp_full_match(game_id,'[0-9]{10}')
            or period is null or possession_number is null or counted is null
            or recovery_method not in ('estimated_count','team_reconstructed','same_game_lineup')
            or (recovery_method='estimated_count' and
                (start_margin is not null or start_cs is not null or offense_team is not null
                or not counted or len(events)>0))
            or (recovery_method in ('estimated_count','team_reconstructed') and
                (offense_players is not null or defense_players is not null))
            or ((recovery_method is null or recovery_method='same_game_lineup') and
                (coalesce(list_unique(offense_players),0)<>5 or len(offense_players)<>5
                or coalesce(list_unique(defense_players),0)<>5 or len(defense_players)<>5
                or list_min(offense_players)<=0 or list_min(defense_players)<=0)))
        FROM p GROUP BY ALL ORDER BY 1,2""").fetchall()
    year = int(path.stem)
    summary = {}
    for (
        season,
        phase,
        n,
        counted,
        games,
        keys,
        estimated,
        team,
        exact,
        invalid,
    ) in result:
        if (
            season != f"{year}-{(year + 1) % 100:02d}"
            or phase not in ("Regular Season", "Playoffs")
            or n != keys
            or invalid
        ):
            raise ValueError(
                f"Invalid season, keys or recovery rules: {path} {phase} {invalid}"
            )
        summary[phase] = {
            "rows": n,
            "counted": counted,
            "games": games,
            "estimated": estimated,
            "team": team,
            "lineup": exact,
        }
    if not summary:
        raise ValueError(f"Empty {path}")
    return summary


def verify(folder, years):
    expected = json.loads(REFERENCE.read_text())
    for year in years:
        actual = coverage(folder / f"{year}.parquet")
        if year in YEARS and actual != expected[str(year)]:
            raise ValueError(f"Coverage drift in {year}: {actual}")
        print(year, actual)
    if set(YEARS).issubset(years):
        with duckdb.connect() as db:
            db.from_parquet([str(folder / f"{y}.parquet") for y in YEARS]).create_view(
                "p"
            )
            db.from_parquet(str(folder / "restoration.parquet")).create_view("audit")
            if db.sql("""WITH recovered AS (
                SELECT season,season_type,game_id,period,recovery_method AS method,
                sum(counted) AS counted_possessions FROM p WHERE recovery_method IS NOT NULL GROUP BY ALL
            ), reported AS (
                SELECT season,season_type,game_id,period,method,counted_possessions FROM audit
            ) (SELECT * FROM reported EXCEPT ALL SELECT * FROM recovered)
              UNION ALL (SELECT * FROM recovered EXCEPT ALL SELECT * FROM reported)""").fetchall():
                raise ValueError("Restoration audit mismatch")


def rebuild(inputs, work, workers):
    if workers < 1:
        raise ValueError("Positive worker count required")
    hist = pq.ParquetFile(inputs / "nbastats.parquet")
    if hist.num_row_groups != 58 or hist.metadata.num_rows != 16699012:
        raise ValueError("Expected pinned merged archive with 58 season-phase groups")
    labels = []
    for i in range(58):
        df = (
            hist.read_row_group(i, columns=["_season", "_season_type"])
            .to_pandas()
            .drop_duplicates()
        )
        if len(df) != 1:
            raise ValueError(f"Mixed row group {i}")
        labels.append(tuple(df.iloc[0]))
    if sorted(labels) != [(y, p) for y in range(1996, 2025) for p in ("po", "rg")]:
        raise ValueError("Missing or repeated season/phase")
    paths = [
        inputs / "nbastats.parquet",
        inputs / "cdnnba/2025.parquet",
        inputs / "cdnnba/po_2025.parquet",
        *sorted((inputs / "cdnnba").glob("playbyplay_*.json")),
    ]
    hashes = {str(p.relative_to(inputs)): digest(p) for p in paths}
    if (
        hashes["nbastats.parquet"]
        != "82f3faa13ba89be5e59dc5fcea73c823bbd2467709a76721f65895864f8d8698"
    ):
        raise ValueError("Unexpected historical PBP revision")
    work.mkdir(parents=True, exist_ok=False)
    (work / "inputs.json").write_text(json.dumps(hashes, indent=2))
    env = dict(
        os.environ,
        PBP_WORK=str(work.resolve()),
        PBP_INPUT=str(inputs.resolve()),
        PBP_WORKERS=str(workers),
    )
    for script in ("build", "finalize", "recover_overtime", "restore_late_periods"):
        subprocess.run([sys.executable, SCRIPTS / f"{script}.py"], env=env, check=True)
    from .history import partition

    partition(
        work / "nba-possession-master-late-periods.parquet",
        work / "nba-late-period-restoration-audit.parquet",
        work,
    )
    verify(work / "possessions", YEARS)


def assets(folder):
    return sorted(
        p
        for p in folder.glob("*.parquet")
        if re.fullmatch(r"([0-9]{4}|restoration)", p.stem)
    )


def manifest(folder, tag):
    paths = assets(folder)
    years = [int(p.stem) for p in paths if p.stem.isdigit()]
    if not set(YEARS).issubset(years):
        raise ValueError("Incomplete base snapshot")
    verify(folder, years)
    return {"version": tag, "files": {p.name: digest(p) for p in paths}}


def fetch(folder, tag, years, sha):
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as temp:
        tmp = Path(temp)

        def get(name):
            subprocess.run(
                [
                    "gh",
                    "release",
                    "download",
                    tag,
                    "--repo",
                    REPO,
                    "--dir",
                    temp,
                    "--pattern",
                    name,
                ],
                check=True,
            )
            return tmp / name

        path = get("manifest.json")
        if digest(path) != sha:
            raise ValueError("Untrusted manifest")
        info = json.loads(path.read_text())
        if info["version"] != tag:
            raise ValueError("Unexpected version")
        names = ["restoration.parquet"] + [f"{y}.parquet" for y in sorted(set(years))]
        for name in names:
            if digest(get(name)) != info["files"][name]:
                raise ValueError(f"Bad checksum {name}")
        verify(tmp, years)
        for name in names:
            if (folder / name).exists() and digest(folder / name) != info["files"][
                name
            ]:
                raise ValueError("Use a fresh cache for different revisions")
        for name in names:
            (tmp / name).replace(folder / name)
        path.replace(folder / path.name)


def sync(folder, year, recent):
    """Explicit regular-season refresh using the NBA schedule and CDN only."""
    from .cdn import calendar, get

    if year < 2026 or recent < 0:
        raise ValueError("Invalid season or lookback")
    import requests

    label = f"{year}-{(year + 1) % 100:02d}"
    schedule_source = "NBA CDN"
    try:
        schedule = calendar(label)
        finals = (
            schedule[schedule.status == 3]
            .sort_values(["date", "game_id"])
            .game_id.tolist()
        )
    except (ValueError, requests.RequestException):
        schedule_source = "repository game logs plus prior verified schedule"
        print("Schedule unavailable, using", schedule_source, file=sys.stderr)
        with duckdb.connect() as db:
            rows = db.execute(
                """
                SELECT game_id FROM 'data/nba_player_game_logs.parquet'
                WHERE season=? AND season_type='Regular Season' AND starts_with(game_id, '002')
                GROUP BY game_id HAVING count(distinct wl)=2 ORDER BY max(game_date),game_id
            """,
                [label],
            ).fetchall()
        finals = [r[0] for r in rows]
    path = folder / f"{year}.parquet"
    def regular_games():
        if not path.exists():
            return set()
        table = pq.read_table(path, columns=["game_id"],
                              filters=[("season_type", "=", "Regular Season")])
        return set(table["game_id"].to_pylist())

    existing = regular_games()
    previous = folder / f"{year}.coverage.json"
    prior = json.loads(previous.read_text()) if previous.exists() else {}
    if schedule_source != "NBA CDN":
        gaps = prior.get("missing", [])
        finals = sorted((existing | set(gaps)) - set(finals)) + finals
    selected = sorted(
        (set(finals) - existing)
        | (set(prior.get("failed_refresh", [])) & set(finals))
        | (set(finals[-recent:]) if recent else set())
    )
    if not finals or existing - set(finals):
        raise ValueError(
            "Empty or incomplete final schedule, preserve prior season file"
        )
    failed = []
    cache = folder / "cdn"
    cache.mkdir(parents=True, exist_ok=True)
    inputs = {}
    for gid in selected:
        try:
            data = get(f"liveData/playbyplay/playbyplay_{gid}.json")
            if data["game"]["gameId"] != gid:
                raise ValueError("Game ID mismatch")
            source = cache / f"playbyplay_{gid}.json"
            source.write_text(json.dumps(data))
            inputs[source] = gid
        except (
            OSError,
            KeyError,
            ValueError,
            requests.RequestException,
            TypeError,
        ) as error:
            print(gid, error, file=sys.stderr)
            failed.append(gid)
    if inputs:
        # Keep memory bounded on a season rebuild. A bad game cannot discard
        # its peers, and a writer failure aborts before a new coverage report.
        paths = list(inputs)
        with TemporaryDirectory() as tmp:
            rejected = Path(tmp) / "rejected.json"
            for start in range(0, len(paths), 32):
                batch = paths[start:start + 32]
                rejected.unlink(missing_ok=True)
                subprocess.run(
                    [sys.executable, SCRIPTS / "update.py", folder, *batch,
                     "--failures", rejected], check=True
                )
                failed.extend(inputs[cache / name] for name in json.loads(rejected.read_text()))
    if not path.exists():
        raise RuntimeError("No verified games")
    verify(folder, [year])
    accepted = regular_games()
    missing = sorted(set(finals) - accepted)
    report = {
        "season": year,
        "scheduled_finals": len(finals),
        "schedule_source": schedule_source,
        "verified": len(accepted),
        "missing": missing,
        "failed_refresh": sorted(failed),
        "sha256": digest(path),
    }
    (folder / f"{year}.coverage.json").write_text(json.dumps(report, indent=2) + "\n")
    if missing or failed:
        raise RuntimeError(f"Unprocessed NBA games: {sorted(set(missing) | set(failed))}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("import").add_argument("inputs", type=Path)
    build = sub.add_parser("rebuild")
    build.add_argument("inputs", type=Path)
    build.add_argument("work", type=Path)
    build.add_argument("--workers", type=int, default=3)
    for action in ("verify", "snapshot", "draft", "fetch", "update", "sync"):
        p = sub.add_parser(action)
        p.add_argument("--folder", type=Path, default=DEFAULT)
        if action in ("fetch", "verify"):
            p.add_argument("years", type=int, nargs="*")
        if action in ("draft", "snapshot"):
            p.add_argument("--tag", required=True)
        if action == "fetch":
            p.add_argument("--tag", default=V1)
            p.add_argument("--sha256")
        if action == "sync":
            p.add_argument("year", type=int)
            p.add_argument("--recent", type=int, default=3)
        if action == "update":
            p.add_argument("games", type=Path, nargs="+")
    a = parser.parse_args()
    if a.command == "import":
        from .history import possessions

        possessions(a.inputs)
        verify(DEFAULT, YEARS)
    elif a.command == "rebuild":
        rebuild(a.inputs, a.work, a.workers)
    elif a.command == "verify":
        verify(a.folder, a.years or YEARS)
    elif a.command == "sync":
        sync(a.folder, a.year, a.recent)
    elif a.command == "update":
        subprocess.run(
            [sys.executable, SCRIPTS / "update.py", a.folder, *a.games], check=True
        )
    else:
        if not re.fullmatch(r"possessions-[a-zA-Z0-9_.-]+", a.tag):
            raise ValueError("Invalid tag")
        if a.command == "fetch":
            if a.tag != V1 and not a.sha256:
                parser.error("Supply a trusted --sha256 for other releases")
            if a.tag == V1 and a.sha256 and a.sha256 != V1_HASH:
                parser.error("Reviewed v1 digest mismatch")
            return fetch(a.folder, a.tag, a.years or YEARS, a.sha256 or V1_HASH)
        target = a.folder / "manifest.json"
        target.write_text(json.dumps(manifest(a.folder, a.tag), indent=2) + "\n")
        print("Manifest SHA-256", digest(target), flush=True)
        if a.command == "draft":
            subprocess.run(
                [
                    "gh",
                    "release",
                    "create",
                    a.tag,
                    "--draft",
                    "--repo",
                    REPO,
                    "--title",
                    a.tag,
                    "--notes",
                    f"Manifest SHA-256 {digest(target)}",
                    target,
                    *assets(a.folder),
                ],
                check=True,
            )


if __name__ == "__main__":
    main()
