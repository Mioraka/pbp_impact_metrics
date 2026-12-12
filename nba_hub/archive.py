"""Read local historical Parquet snapshots in batches. No remote filesystem."""
import argparse
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as fs
import pyarrow.parquet as pq

FIELDS = {
    "nbastats": ("PERIOD", "EVENTNUM", "EVENTMSGTYPE"),
    "shotdetail": ("PLAYER_ID", "SHOT_DISTANCE", "SHOT_MADE_FLAG"),
}
PHASES = {"rg": "Regular Season", "po": "Playoffs"}
KEYS = ("season", "season_type", "game_id")


def local(path):
    raw = str(path)
    if "://" in raw or raw.startswith(("//", "\\\\")):
        raise ValueError("Only local Parquet files are supported")
    file = Path(raw).expanduser()
    if not file.is_file() or file.suffix.lower() != ".parquet":
        raise ValueError("Expected an existing local .parquet file")
    return str(file.resolve())


def inspect(path):
    file = pq.ParquetFile(local(path), filesystem=fs.LocalFileSystem())
    return {"rows": file.metadata.num_rows, "row_groups": file.num_row_groups,
            "fields": {f.name: str(f.type) for f in file.schema_arrow}}


def batches(path, kind, year, phase, columns=None):
    """Yield filtered Arrow batches with hub keys plus source fields."""
    data = ds.dataset(local(path), format="parquet", filesystem=fs.LocalFileSystem())
    names = {name.lower(): name for name in data.schema.names}
    if len(names) != len(data.schema.names):
        raise ValueError("Ambiguous field names")
    requested = list(FIELDS[kind] if columns is None else columns)
    if len(set(s.lower() for s in requested)) != len(requested) or any(
            s.lower() in (*KEYS, "_season", "_season_type") for s in requested):
        raise ValueError("Select distinct payload fields only. Hub keys are automatic.")
    fields = ["_season", "_season_type", "GAME_ID", *requested]
    missing = [s for s in fields if s.lower() not in names]
    if missing:
        raise ValueError(f"Missing fields {missing}. Run --inspect to check the schema.")
    season, stage, game, *payload = [names[s.lower()] for s in fields]
    value = year if pa.types.is_integer(data.schema.field(season).type) else str(year)
    where = (ds.field(season) == value) & (ds.field(stage) == phase)
    found = False
    for batch in data.to_batches(columns=[game, *payload], filter=where, batch_size=32768):
        if not batch.num_rows:
            continue
        found = True
        ids = pc.cast(batch.column(0), pa.string())
        if ids.null_count or not pc.all(pc.match_substring_regex(ids, "^[0-9]{1,10}$")).as_py():
            raise ValueError("Invalid game identifier")
        yield pa.record_batch([
            pa.repeat(f"{year}-{(year+1)%100:02d}", batch.num_rows),
            pa.repeat(PHASES[phase], batch.num_rows),
            pc.utf8_lpad(ids, 10, "0"), *batch.columns[1:]
        ], names=[*KEYS, *requested])
    if not found:
        raise ValueError("No matching records. Verify season, phase coding and source coverage.")


def summary(path, kind, year, phase):
    games = set()
    rows = made = 0
    fields = ["SHOT_MADE_FLAG"] if kind == "shotdetail" else ["EVENTMSGTYPE"]
    for batch in batches(path, kind, year, phase, fields):
        games.update(pc.unique(batch.column(2)).to_pylist())
        rows += batch.num_rows
        if kind == "shotdetail":
            flags = batch.column(3)
            if not set(pc.unique(flags).to_pylist()) <= {0, 1}:
                raise ValueError("Invalid shot flag")
            made += pc.sum(flags).as_py()
    result = {"source": kind, "season_start": year, "phase": PHASES[phase],
              "games_represented": len(games), "rows": rows}
    if kind == "shotdetail":
        result.update(fga=rows, fgm=made, fg_pct=made/rows)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--kind", choices=FIELDS)
    parser.add_argument("--year", type=int)
    parser.add_argument("--phase", choices=PHASES)
    args = parser.parse_args()
    if not args.inspect and None in (args.kind, args.year, args.phase):
        parser.error("Supply --kind, --year and --phase or use --inspect")
    print(json.dumps(inspect(args.file) if args.inspect else
                     summary(args.file, args.kind, args.year, args.phase), indent=2))
