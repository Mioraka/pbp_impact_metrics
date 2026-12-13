"""Durable player shooting FTA, partitioned by starting year and phase."""
import argparse
from pathlib import Path
import time

import pandas as pd

from . import pbp
from .build import BASE, LOGS, ROOT, publish, catalog
from .sources import HASHES

OUT = Path("data/shooting_fta")
KEY = BASE + ["player_id"]
RS, PO = "Regular Season", "Playoffs"
COUNTS = ["gp", *pbp.FIELDS.values()]
LEGACY = ["games_played", "FGA_2P", "FGA_3P", "FTA_Total", "Foul_2P",
          "Foul_3P", "Foul_2P1", "Foul_3P1"]


def destination(year, phase):
    return OUT / f"{pbp.season_name(year)}_{'RS' if phase == RS else 'PO'}.parquet"


def save(df, year, phase, source):
    frame = df[["player_id", *COUNTS]].copy()
    if frame.empty or frame.isna().any().any() or (frame < 0).any().any():
        raise ValueError("Missing or negative player counters")
    if (frame % 1 != 0).any().any() or (frame.gp == 0).any():
        raise ValueError("Invalid volume or games played")
    frame = frame.astype("int64")
    if frame.player_id.duplicated().any() or (frame.player_id <= 0).any():
        raise ValueError("Invalid player ID")
    if not frame.foul2.sum() or not frame.fta.sum():
        raise ValueError("Missing shooting foul fields")
    frame = pbp.splits(frame)
    frame["shooting_fta"] = frame.fta2 + frame.fta3
    frame["season"] = pbp.season_name(year)
    frame["season_type"] = phase
    frame["source"] = source
    path = destination(year, phase)
    if path.exists():
        previous = pd.read_parquet(path)
        if frame.gp.sum() < previous.gp.sum() or len(frame) < len(previous):
            raise ValueError(f"Refusing regressed coverage for {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    frame.sort_values("player_id").to_parquet(tmp, index=False, compression="zstd")
    tmp.replace(path)
    print(f"{path}: {len(frame)} players, {frame.shooting_fta.sum()} shooting FTA, "
          f"{(frame.other_fta < 0).sum()} negative residuals")


def seed(path, before):
    from hashlib import sha256
    if sha256(path.read_bytes()).hexdigest() != HASHES["raw/NBA_FT_Dist_Player.xlsx"]:
        raise ValueError("Unverified historical workbook")
    df = pd.read_excel(path).rename(columns=dict(zip(LEGACY, COUNTS)))
    for end, group in df.groupby("season"):
        year = int(end) - 1
        if year >= before or destination(year, RS).exists():
            continue
        x = pbp.splits(group)
        if not (x.fta2.eq(x.FTA_2P) & x.fta3.eq(x.FTA_3P) & x.other_fta.eq(x.FTA_Other)).all():
            raise ValueError(f"Workbook split mismatch {end}")
        save(group, year, RS, "PBPStats frozen workbook")


def refresh(year, phase):
    start = time.monotonic()
    season = pbp.season_name(year)
    tables = pbp.collect(season, phase, with_gp=True)
    if phase == RS and len(tables["team"]) != (29 if year < 2004 else 30):
        raise ValueError("Incomplete regular-season team coverage")
    if phase == PO and len(tables["team"]) != 16:
        raise ValueError("Expected 16 playoff teams")
    save(tables["player"], year, phase, "PBPStats API")
    for kind, frame in tables.items():
        frame["season"] = season
        frame["season_type"] = phase
        keys = BASE + ([] if kind == "league" else [kind + "_id"])
        publish(frame.drop(columns=["gp"], errors="ignore"),
                f"free_throws/{season}/{phase.replace(' ', '_')}/{kind}", keys, "PBPStats")
    print(f"{season} {phase} validated in {time.monotonic()-start:.2f}s", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("year", type=int)
    parser.add_argument("--phase", choices=[RS, PO], default=RS)
    parser.add_argument("--seed", type=Path, help="Pinned RS workbook, excluding YEAR and later")
    parser.add_argument("--from-year", type=int, help="Only fetch missing partitions through YEAR")
    parser.add_argument("--scheduled", action="store_true")
    args = parser.parse_args()
    if args.seed:
        seed(args.seed, args.year)
        return
    if args.from_year is not None:
        if not 2000 <= args.from_year <= args.year:
            parser.error("Use 2000 <= from-year <= year")
        for year in range(args.year, args.from_year - 1, -1):
            if not destination(year, args.phase).exists():
                refresh(year, args.phase)
    else:
        phase = args.phase
        if args.scheduled:
            games = pd.read_parquet(LOGS, columns=BASE)
            if ((games.season == pbp.season_name(args.year)) & (games.season_type == PO)).any():
                phase = PO
        refresh(args.year, phase)
    if ROOT.exists():
        catalog()


if __name__ == "__main__":
    main()
