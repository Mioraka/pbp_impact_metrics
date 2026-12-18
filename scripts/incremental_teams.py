"""Fingerprints include every teammate so DNPs and corrections invalidate off-court data."""

import hashlib
import json
from pathlib import Path

import pandas as pd


def fingerprints(logs):
    keys = {}
    for (phase, team), block in logs.groupby(["season_type", "team_id"]):
        ordered = block.sort_values(["game_id", "player_id"]).sort_index(axis=1)
        keys[f"{phase}:{team}"] = hashlib.sha256(
            ordered.to_csv(index=False, lineterminator="\n").encode()
        ).hexdigest()
    return keys


def unchanged(path, current):
    if not Path(path).exists():
        return set()
    prior = json.loads(Path(path).read_text()).get("team_fingerprints", {})
    return {key for key, digest in current.items() if prior.get(key) == digest}


def reuse_players(path, stable, previous, metrics, statuses, keys):
    if not stable or not path.exists():
        return 0
    source = pd.read_parquet(path)
    count = 0
    required = {(m, status) for m in metrics for status in statuses}
    for key, frame in source.groupby(keys):
        if key in previous or f"{key[1]}:{key[3]}" not in stable:
            continue
        base = frame[frame.Metric.isin(metrics)]
        values = {
            (m, status): v
            for m, status, v in base[["Metric", "CourtStatus", "Value"]].itertuples(
                index=False, name=None
            )
        }
        if (
            len(base) == len(required)
            and values.keys() == required
            and not base.Value.isna().any()
        ):
            previous[key] = values
            count += 1
    return count
