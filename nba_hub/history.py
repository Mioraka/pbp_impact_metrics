"""Derive complete-season summaries and reconcile optional personal archives locally."""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from .build import BASE, ROOT, LOGS, catalog, publish
from .pbp import season_name
from .build_enriched_tables import norm, bare

PLAYER = BASE + ["player_id"]
STATS = "min fgm fga fg3m fg3a ftm fta oreb dreb reb ast stl blk tov pf pts".split()


def aggregate(df):
    groups = df.groupby(PLAYER)
    totals = groups[STATS].sum(min_count=1).where(groups[STATS].count().eq(groups.size(), axis=0))
    totals["gp"] = groups.game_id.nunique()
    totals["player_name"] = groups.player_name.last()
    per = totals.copy()
    per[STATS] = totals[STATS].div(totals.gp, axis=0)
    for stat in ("fg", "fg3", "ft"):
        attempts = totals[stat+"a"]
        per[stat+"_pct"] = totals[stat+"m"] / attempts.where(attempts > 0)
    return totals.reset_index(), per.reset_index()


def sheet(path, phase, per):
    if path.suffix == ".jsonl":
        with path.open(encoding="utf8") as f:
            df = pd.DataFrame([json.loads(line) for line in f if line.strip()][1:],
                              columns=json.loads(path.read_text().splitlines()[0]))
    else:
        df = pd.read_csv(path, usecols=range(25))
    df.columns = df.columns.str.lower()
    df["season"] = df.season_year.map(lambda y: season_name(int(y)-1))
    df["season_type"] = phase
    for col in df.columns.difference(["season", "season_player", "player_name", "team", "season_type"]):
        df[col] = pd.to_numeric(df[col], errors="raise")
    per = per.copy()
    for frame in [df, per]:
        frame["match_name"] = frame.player_name.map(lambda n: bare(norm(n)))
    keys = BASE + ["match_name"]
    unique = per.loc[~per.duplicated(keys, keep=False), keys + ["player_id", "gp", "pts"]]
    out = df.merge(unique, on=keys, how="left", suffixes=("", "_logs"), validate="m:1")
    out.loc[df.duplicated(keys, keep=False).to_numpy(), ["player_id","gp_logs","pts_logs"]] = pd.NA
    out["player_id"] = out.player_id.astype("Int64")
    out["source_row"] = out.index + 2
    out["gp_difference"] = out.gp - out.gp_logs
    out["ppg_difference"] = out.pts - out.pts_logs
    publish(out, "history/sheet_" + phase.split()[0].lower(), ["source_row"],
            "Historical season sheet (local)")


def possessions(folder):
    source = folder / "nba-possession-master.parquet"
    audit = folder / "nba-late-period-restoration-audit.parquet"
    for path, digest in [(source, "55f0a7d0a1d6c4271a1b23a8149ddcd3956e42dd476d26a3b2ecafd4dbcc216c"),
                         (audit, "40c2decc094c30005fff3333ecffc09b2251d86765504bd0c834544721a39bf5")]:
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError(f"Unverified snapshot: {path.name}")
    partition(source, audit, ROOT)


def partition(source, audit, root):
    """Write a reviewed or candidate pair to its own hub directory."""
    keys = BASE + ["game_id", "period"]
    def normalize(df):
        df["season"] = df.season.map(season_name)
        df["season_type"] = df.pop("phase").map({"rg":"Regular Season", "po":"Playoffs"})
        return df
    publish(normalize(pd.read_parquet(audit)), "possessions/restoration", keys, audit.name, root=root)
    master = pq.ParquetFile(source)
    for year in range(1996, 2026):
        table = pq.read_table(source, filters=[("season", "=", year)])
        data = normalize(table.select(["season","phase","game_id","period","possession_number"]).to_pandas())
        pk = keys + ["possession_number"]
        if data.empty or data[pk].isna().any().any() or data.duplicated(pk).any():
            raise ValueError(f"Invalid possession keys in {year}")
        import pyarrow as pa
        table = table.drop(["season","phase"]).append_column("season", pa.array(data.season))
        table = table.append_column("season_type", pa.array(data.season_type))
        path = root / f"possessions/{year}.parquet"
        tmp = path.with_suffix(".tmp")
        pq.write_table(table, tmp, compression="zstd")
        tmp.replace(path)
        meta = dict(rows=len(data), key=pk, source=source.name, columns=table.column_names,
                    counted=int(table["counted"].to_numpy().sum()), games=data.game_id.nunique())
        path.with_suffix(".json").write_text(json.dumps(meta, indent=2))
    if sum(pq.ParquetFile(p).metadata.num_rows for p in (path.parent / f"{y}.parquet" for y in range(1996, 2026))) != master.metadata.num_rows:
        raise ValueError("Possession coverage mismatch")


def enrich(per):
    """Combine season rates and additive foul counts without duplicating distance bands."""
    legacy = pd.read_parquet(ROOT / "free_throws/legacy_player.parquet")
    detail = pd.read_parquet(ROOT / "shooting/by_distance.parquet")
    metrics = [c for c in detail if c.startswith(("FGA ", "FTA ")) or c in ("Shooting Fouls", "FTM Linked")]
    counts = detail.groupby(PLAYER)[metrics].sum(min_count=1).add_prefix("pbp_").reset_index()
    dist = detail[PLAYER + ["AVG_Dist","2P_Dist","Distance_FGA","Distance_2P_FGA"]].drop_duplicates()
    table = per.copy()
    for frame in [legacy[PLAYER + ["FTA_Total","FTA_2P","FTA_3P","FTA_Other","FGA_2P","FGA_3P"]],
                  counts, dist]:
        table = table.merge(frame, on=PLAYER, how="outer", validate="one_to_one")
    awards = pd.read_csv("data/award_history.csv").dropna(subset=["NBA_ID"])
    awards["player_id"] = awards.NBA_ID.astype("int64")
    awards["season"] = awards.season.map(lambda y: season_name(y-1))
    flags = awards.groupby(["season","player_id"]).Award.agg(lambda a: "|".join(sorted(set(a))))
    table = table.join(flags, on=["season","player_id"])
    publish(table, "history/player_season_stats_table", PLAYER, "NBA logs, award history, legacy FT and shooting detail")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for flag in ["regular", "playoffs", "possessions"]:
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args()
    logs = pd.read_parquet(LOGS, columns=PLAYER + ["player_name", "game_id"] + STATS)
    totals, per = aggregate(logs)
    for name, df in [("totals", totals), ("averages", per)]:
        publish(df, "history/player_season_" + name, PLAYER, str(LOGS))
    enrich(per)
    for path, phase in [(args.regular, "Regular Season"), (args.playoffs, "Playoffs")]:
        if path:
            sheet(path, phase, per)
    if args.possessions:
        possessions(args.possessions)
    catalog()
