"""Accept local finalized NBA CDN games after the frozen 1996–2025 seasons."""

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


def parse(game, build_game):
    gid = game["gameId"]
    if not re.fullmatch(r"00[24][0-9]{7}", gid) or int(gid[3:5]) < 26:
        raise ValueError(f"Expected a post-snapshot NBA game, got {gid}")
    year = 2000 + int(gid[3:5])
    phase = "rg" if gid.startswith("002") else "po"
    actions = sorted(game["actions"], key=lambda a: (a["period"], a["orderNumber"]))
    if not actions or (actions[-1]["actionType"], actions[-1].get("subType")) != (
        "game",
        "end",
    ):
        raise ValueError(f"Unfinished game {gid}")
    last = actions[-1]
    expected = set(range(1, last["period"] + 1))
    if last["period"] < 4 or int(last["scoreHome"]) == int(last["scoreAway"]):
        raise ValueError(f"Invalid result {gid}")
    for marker in ["start", "end"]:
        periods = [
            a["period"]
            for a in actions
            if a["actionType"] == "period" and a.get("subType") == marker
        ]
        if set(periods) != expected or len(periods) != len(expected):
            raise ValueError(f"Incomplete periods {gid}")
    # Live feeds omit personId for period markers and team events.
    # pbpstats uses zero for events without an individual actor.
    actions = [dict(a, personId=a.get("personId") or 0) for a in actions]
    rows, audit = build_game(actions, False, year, phase, gid)
    if {r["period"] for r in audit} != expected or any(
        r["error"] or not r["counted_possessions"] for r in audit
    ):
        raise ValueError(f"Unverified periods {gid}: {audit}")
    if len({(r["period"], r["possession_number"]) for r in rows}) != len(rows):
        raise ValueError(f"Duplicate possessions {gid}")
    return year, gid, rows


def main(folder, paths, failures=None):
    os.environ.update(PBP_INPUT=str(folder), PBP_WORK=str(folder))
    from build import SCHEMA, build_game
    from recovery import parse_reviewed
    # pbpstats 1.3.11 LiveRebound looks up a module exception on the class.
    # Keep unresolved shot links fatal and expose the actual ordering error.
    from pbpstats.resources.enhanced_pbp.rebound import Rebound, EventOrderError
    if not hasattr(Rebound, "EventOrderError"):
        Rebound.EventOrderError = EventOrderError

    schema = pa.schema(
        [f for f in SCHEMA if f.name not in ("season", "phase")]
        + [
            ("recovery_method", pa.string()),
            ("season", pa.string()),
            ("season_type", pa.string()),
        ]
    )
    games = {}
    years = set()
    for path in paths:
        try:
            data = path.read_bytes()
            year, gid, rows = parse_reviewed(json.loads(data)["game"], parse, build_game)
            if failures is not None and path.name != f"playbyplay_{gid}.json":
                raise ValueError(f"Unexpected game {gid}")
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            if failures is None:
                raise
            print(path.name, error, file=sys.stderr)
            failures.append(path.name)
            continue
        if gid in games:
            raise ValueError(f"Repeated game {gid}")
        years.add(year)
        games[gid] = hashlib.sha256(data).hexdigest(), rows
    if not games and failures:
        return
    if len(years) != 1:
        raise ValueError("Update one season at a time")
    target = folder / f"{year}.parquet"
    info = target.with_suffix(".json")
    records = []
    for gid, (source_hash, rows) in games.items():
        for row in rows:
            row["season"] = f"{year}-{(year + 1) % 100:02d}"
            row["season_type"] = (
                "Regular Season" if row.pop("phase") == "rg" else "Playoffs"
            )
            records.append(row)
    new = pa.Table.from_pylist(records, schema=schema)
    if target.exists():
        old = pq.read_table(target)
        keep = pc.invert(pc.is_in(old["game_id"], value_set=pa.array(list(games))))
        new = pa.concat_tables([old.filter(keep).cast(schema), new])
    meta = json.loads(info.read_text()) if info.exists() else {}
    hashes = meta.get("game_sha256", {})
    hashes.update({gid: h for gid, (h, _) in games.items()})
    meta.update(
        rows=len(new),
        games=pc.count_distinct(new["game_id"]).as_py(),
        columns=new.column_names,
        counted=pc.sum(new["counted"]).as_py(),
        game_sha256=hashes,
        source="NBA CDN play-by-play",
    )
    tmp = target.with_suffix(".tmp")
    pq.write_table(new, tmp, compression="zstd")
    tmp.replace(target)
    info.write_text(json.dumps(meta, indent=2) + "\n")
    (folder / "manifest.json").unlink(missing_ok=True)
    print(year, len(games), "games processed", len(new), "season rows")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("games", type=Path, nargs="+")
    parser.add_argument("--failures", type=Path, help="Sync only: report rejected inputs and keep valid games")
    args = parser.parse_args()
    failed = [] if args.failures else None
    main(args.folder, args.games, failed)
    if args.failures:
        args.failures.write_text(json.dumps(failed))

