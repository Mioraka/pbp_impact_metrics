"""One row per counted possession. Keep unattributed endings for coverage."""
import argparse
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq


def actor(row):
    last = trip = None
    for event in row["events"]:
        if event["team_id"] != row["offense_team"]:
            continue
        if event["stat"] in ("FGA", "TOV", "OREB"):
            last = event
        if event["stat"] == "FTA" and event["clock_cs"] == row["end_cs"]:
            trip = event
    if not last or last["stat"] == "OREB":
        last = trip
    if not last or not 0 < (last["player_id"] or 0) < 10_000_000:
        return None, "unassigned"
    return last["player_id"], "foul" if last is trip else last["stat"]


def export(source, target):
    keys = ["game_id", "period", "possession_number"]
    records = []
    for batch in pq.ParquetFile(source).iter_batches(2000):
        for row in batch.to_pylist():
            if row["counted"]:
                records.append(tuple(row[k] for k in keys) + (row["offense_team"], *actor(row)))
    df = pd.DataFrame(records, columns=keys + ["offense_team", "player_id", "ending"])
    if df.empty or df.duplicated(keys).any():
        raise ValueError("Empty or duplicate possessions")
    df.player_id = df.player_id.astype("Int64")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(target)
    print(df.game_id.nunique(), "games,", df.player_id.count(), "assigned of", len(df))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    if args.source.resolve() == args.target.resolve():
        parser.error("Output must differ from input")
    export(args.source, args.target)
