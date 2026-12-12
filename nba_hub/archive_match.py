"""Cardinality-safe links from archive records to local hub logs."""
import pandas as pd

from .archive import DATASETS, KEYS, PHASES, batches, local, resolve


def link(left, right, keys):
    """Never silently multiply source rows or match nulls to nulls."""
    if right[keys].isna().any().any() or right.duplicated(keys).any():
        raise ValueError(f"Nonunique or missing reference keys: {keys}")
    return left.merge(right, how="left", on=keys, validate="many_to_one",
                      indicator="link_status", suffixes=("", "_hub"))


def matched(path, kind, year, phase, logs, role="game", columns=()):
    """Yield pandas frames. Select one source role at a time."""
    roles = DATASETS[kind]["roles"]
    keys = list(KEYS)
    payload = list(columns)
    if role != "game":
        if role not in roles:
            raise ValueError(f"Unknown role. Choose game or one of {list(roles)}")
        actor = roles[role][0]
        if actor not in payload:
            payload.append(actor)
        keys.append("hub_player_id")
    season = f"{year}-{(year+1)%100:02d}"
    reference = pd.read_parquet(local(logs), engine="pyarrow",
                                columns=list(KEYS)+["player_id","team_id","player_name"],
                                filters=[("season","=",season),("season_type","=",PHASES[phase])])
    if reference.empty:
        raise ValueError("No game-log coverage for the requested season and phase")
    reference["game_id"] = reference.game_id.astype("string").str.zfill(10)
    if role == "game":
        reference = reference[keys].drop_duplicates()
    else:
        reference = reference.rename(columns={"player_id": "hub_player_id"})
        # A player may appear on both teams. Keep ambiguous records unresolved.
        reference = reference.loc[~reference.duplicated(keys, keep=False)]
    for batch in batches(path, kind, year, phase, payload):
        rows = batch.to_pandas()
        if role != "game":
            ids = pd.to_numeric(rows[actor], errors="coerce")
            rows["hub_player_id"] = ids.where(ids.gt(0) & ids.mod(1).eq(0)).astype("Int64")
        yield link(rows, reference, keys)


def audit(path, kind, year, phase, logs, role):
    counts = {"file": resolve(path, kind, year, phase), "role": role, "rows": 0,
              "matched": 0, "unmatched": 0, "examples": []}
    for frame in matched(path, kind, year, phase, logs, role):
        missing = frame.link_status.eq("left_only")
        counts["rows"] += len(frame)
        counts["unmatched"] += int(missing.sum())
        cols = ["game_id"] + (["hub_player_id"] if role != "game" else [])
        counts["examples"].extend(frame.loc[missing, cols].drop_duplicates()
                                  .head(5-len(counts["examples"])).to_dict("records"))
    counts["matched"] = counts["rows"] - counts["unmatched"]
    return counts
