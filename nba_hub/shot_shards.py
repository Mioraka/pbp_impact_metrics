"""Local shot-chart v2 helpers. Never combine these shots with ShotDetail rows."""
import csv
import gzip
import json

from .archive import check_path, PHASES


def aggregates(root):
    directory = check_path(root)
    file = directory / "aggregates.csv"
    if not file.is_file():
        file = directory / "aggregates.csv.gz"
    reader = gzip.open if file.suffix == ".gz" else open
    with reader(file, "rt", encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def player_index(root):
    return json.loads((check_path(root) / "players.json").read_text())


def shots(root, player_id, year, phase):
    root = check_path(root)
    player_id = int(player_id)
    spec = json.loads((root / "format.json").read_text())
    if spec["version"] != 2 or phase not in PHASES:
        raise ValueError("Expected shot chart v2 and rg or po")
    paths = list(root.glob(f"players/*/{player_id}.json"))
    if len(paths) != 1:
        raise ValueError("Missing or ambiguous player shard")
    obj = json.loads(paths[0].read_text())
    columns = obj.get("shots", obj.get("data", obj))
    fields = list(spec["fields"])
    if not isinstance(columns, dict) or not set(fields).issubset(columns):
        raise ValueError("Check local shot column layout against format.json")
    lookups = spec["lookup_tables"]
    tables = obj.get("lookup_tables", obj)
    for values in zip(*(columns[f] for f in fields), strict=True):
        row = dict(zip(fields, values))
        if row["s"] != year or row["po"] != int(phase == "po"):
            continue
        for key, table in lookups.items():
            idx = row[key]
            if not isinstance(idx, int) or not 0 <= idx < len(tables[table]):
                raise ValueError(f"Invalid code for {key}")
            row[key] = tables[table][idx]
        game = str(row["g"])
        if not game.isdigit() or len(game) > 10:
            raise ValueError("Invalid shot game ID")
        yield dict(row, season=f"{year}-{(year+1)%100:02d}", season_type=PHASES[phase],
                   game_id=game.zfill(10), player_id=player_id)
