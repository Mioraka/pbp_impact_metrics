"""Read local historical Parquet snapshots in batches. No remote filesystem."""
import argparse
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as fs
import pyarrow.parquet as pq

CATALOG = json.loads(Path(__file__).with_name("archive_catalog.json").read_text())
DATASETS = CATALOG["datasets"]
FIELDS = {kind: tuple(spec["fields"]) for kind, spec in DATASETS.items()}
PHASES = CATALOG["phases"]
KEYS = ("season", "season_type", "game_id")


def check_path(path):
    raw = str(path)
    if "://" in raw or raw.startswith(("//", "\\\\")):
        raise ValueError("Only local Parquet files are supported")
    return Path(raw).expanduser()


def local(path):
    file = check_path(path)
    if not file.is_file() or file.suffix.lower() != ".parquet":
        raise ValueError("Expected an existing local .parquet file")
    return str(file.resolve())


def inspect(path):
    file = pq.ParquetFile(local(path), filesystem=fs.LocalFileSystem())
    return {"rows": file.metadata.num_rows, "row_groups": file.num_row_groups,
            "fields": {f.name: str(f.type) for f in file.schema_arrow}}


def resolve(path, kind, year, phase):
    root = check_path(path)
    if kind not in DATASETS or phase not in PHASES or not 1900 <= year <= 2100:
        raise ValueError("Invalid kind, phase or season start year")
    if not root.is_dir():
        return local(root)
    for pattern in CATALOG["layouts"]:
        candidate = root / pattern.format(kind=kind, prefix="po_" if phase == "po" else "", year=year)
        if candidate.is_file():
            return local(candidate)
    raise FileNotFoundError(f"No local {kind} source for {year} {phase}")


def token(name):
    return name.replace("_", "").lower()


def field(names, *aliases):
    options = {token(a) for a in aliases}
    hits = [name for name in names if token(name) in options]
    if len(hits) != 1:
        raise ValueError(f"Missing fields or ambiguous aliases {aliases}: {hits}. Run --inspect.")
    return hits[0]


def batches(path, kind, year, phase, columns=None):
    """Yield filtered Arrow batches with hub keys plus source fields."""
    source = resolve(path, kind, year, phase)
    data = ds.dataset(source, format="parquet", filesystem=fs.LocalFileSystem())
    names = data.schema.names
    requested = list(FIELDS[kind] if columns is None else columns)
    tokens = [token(s) for s in requested]
    if len(set(tokens)) != len(tokens) or set(tokens) & {"season", "seasontype", "gameid", "gid"}:
        raise ValueError("Select distinct payload fields only. Hub keys are automatic.")
    season, stage = (field(names, k) for k in ("_season", "_season_type"))
    game = field(names, "GAME_ID", "gid")
    aliases = {token(a[0]): a for a in DATASETS[kind]["roles"].values()}
    payload = [field(names, *aliases.get(token(col), [col])) for col in requested]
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
    fields = ["SHOT_MADE_FLAG"] if kind == "shotdetail" else []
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
    parser.add_argument("file", nargs="?")
    parser.add_argument("--catalog", action="store_true")
    parser.add_argument("--columns", nargs="+", help="Emit projected rows as JSON Lines")
    parser.add_argument("--match", help="Hub game-log Parquet for a coverage audit")
    parser.add_argument("--role", default="game", help="game or a role in the catalog")
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--kind", choices=FIELDS)
    parser.add_argument("--year", type=int)
    parser.add_argument("--phase", choices=PHASES)
    args = parser.parse_args()
    if args.catalog:
        print(json.dumps(CATALOG, indent=2))
        raise SystemExit
    if not args.file:
        parser.error("Supply a local file or archive directory")
    if not args.inspect and None in (args.kind, args.year, args.phase):
        parser.error("Supply --kind, --year and --phase or use --inspect")
    if args.role != "game" and not args.match:
        parser.error("--role requires --match")
    if args.match and args.columns:
        parser.error("Use --match for an audit or --columns for row output")
    if not args.inspect and args.match:
        from nba_hub.archive_match import audit
        print(json.dumps(audit(args.file, args.kind, args.year, args.phase, args.match, args.role)))
        raise SystemExit
    if not args.inspect and args.columns:
        for batch in batches(args.file, args.kind, args.year, args.phase, args.columns):
            for record in batch.to_pylist():
                print(json.dumps(record, default=str))
        raise SystemExit
    print(json.dumps(inspect(args.file) if args.inspect else
                     summary(args.file, args.kind, args.year, args.phase), indent=2))
