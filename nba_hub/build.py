"""Build normalized analysis tables from frozen inputs or PBPStats."""
import argparse
import json
from pathlib import Path

import pandas as pd

from . import pbp, sources

ROOT = Path("data/hub")
BASE = ["season", "season_type"]
LOGS = Path("data/nba_player_game_logs.parquet")


def publish(df, name, keys, source, root=ROOT):
    if df.empty or df[keys].isna().any().any() or df.duplicated(keys).any():
        raise ValueError(f"Invalid or duplicate keys in {name}: {keys}")
    path = root / (name + ".parquet")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.sort_values(keys).to_parquet(tmp, compression="zstd", index=False)
    tmp.replace(path)
    info = dict(rows=len(df), key=keys, source=source, columns=list(df))
    if "season" in df:
        info["coverage"] = df.groupby([k for k in BASE if k in df]).size().rename("rows").reset_index().to_dict("records")
    path.with_suffix(".json").write_text(json.dumps(info, indent=2) + "\n")


def references():
    df = pd.read_parquet(LOGS, columns=BASE + ["player_id", "player_name", "team_id",
                                              "team_name", "team_abbreviation", "game_date"])
    df = df.sort_values("game_date")
    for name, keys, cols in [
        ("players", ["player_id"], ["player_name"]),
        ("player_aliases", ["player_id", "player_name"], []),
        ("teams", ["season", "team_id"], ["team_name", "team_abbreviation"]),
        ("seasons", BASE, []),
    ]:
        publish(df[keys + cols].drop_duplicates(keys, keep="last"),
                "reference/" + name, keys, str(LOGS))


def shooting():
    folder = ROOT / "shooting"
    sources.ensure(folder)
    for kind in ("Player", "League"):
        src = folder / "raw" / f"NBA_FT_Dist_{kind}.xlsx"
        df = pd.read_excel(src).rename(columns={"Season": "season"})
        df["season"] = df.season.map(lambda y: pbp.season_name(int(y)-1))
        df["season_type"] = "Regular Season"
        keys = BASE.copy()
        if kind == "Player":
            df["team_ids"] = df.team_ids.astype(str)
            keys.append("player_id")
        publish(df, "free_throws/legacy_" + kind.lower(), keys, str(src))
    src = folder / "processed/player_shooting_foul_details.parquet"
    df = pd.read_parquet(src).rename(columns={"Season": "season", "Player ID": "player_id",
                                             "Shot_Dist": "distance_band"})
    df["season_type"] = df.pop("Type").map({"RS": "Regular Season", "PO": "Playoffs"})
    publish(df, "shooting/by_distance", BASE + ["player_id", "distance_band"], str(src))


def refresh(year, phase):
    season = pbp.season_name(year)
    for kind, frame in pbp.collect(season, phase).items():
        frame["season"] = season
        frame["season_type"] = phase
        keys = BASE + ([] if kind == "league" else [kind + "_id"])
        publish(frame, f"free_throws/{season}/{phase.replace(' ', '_')}/{kind}", keys, "PBPStats")


def catalog():
    entries = {}
    for path in sorted(Path("data").rglob("*.parquet")):
        meta = path.with_suffix(".json")
        if path.is_relative_to(ROOT) and meta.exists():
            entries[str(path)] = json.loads(meta.read_text())
        else:
            import pyarrow.parquet as pq
            table = pq.ParquetFile(path)
            entries[str(path)] = dict(rows=table.metadata.num_rows, columns=table.schema_arrow.names)
    (ROOT / "catalog.json").write_text(json.dumps(entries, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int)
    parser.add_argument("--phase", choices=["Regular Season", "Playoffs"], default="Regular Season")
    args = parser.parse_args()
    if args.year:
        refresh(args.year, args.phase)
    else:
        references()
        shooting()
    catalog()
