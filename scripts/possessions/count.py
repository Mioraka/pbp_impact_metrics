import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import groupby
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent

from counting_parser import (
    PBP_FIELDS,
    OfflinePossessions,
    parse_score,
    start_worker,
    teams_from_scoring,
)

SCORE = PBP_FIELDS.index("SCORE")
PERIOD = PBP_FIELDS.index("PERIOD")
MSG = PBP_FIELDS.index("EVENTMSGTYPE")
GAME = PBP_FIELDS.index("GAME_ID")


def game_count(task):
    game, rows = task
    gid = str(game).zfill(10)
    counts = []
    groups = {
        period: list(group)
        for period, group in groupby(rows, key=lambda row: row[PERIOD])
    }
    opening = (0, 0)
    try:
        teams = teams_from_scoring([dict(zip(PBP_FIELDS, row)) for row in rows])
    except (ValueError, TypeError):
        return [(p, None, "team_ids") for p in range(1, max(4, max(groups)) + 1)]
    for period in range(1, max(4, max(groups)) + 1):
        plays = groups.get(period, [])
        score_rows = [parse_score(e[SCORE]) for e in plays if e[SCORE]]
        end = score_rows[-1] if score_rows else opening
        known_opening = period == 1 or (
            period - 1 in groups and any(e[SCORE] for e in groups[period - 1])
        )
        try:
            if not {12, 13}.issubset({e[MSG] for e in plays}) or not known_opening:
                counts.append((period, None, "incomplete"))
                continue
            for row in plays:
                row[GAME] = gid
            parser = OfflinePossessions(gid, plays)
            scored = parser.events[-1].score
            if any(
                scored[team] != after - before
                for team, before, after in zip(teams, opening, end)
            ):
                counts.append((period, None, "score_mismatch"))
                continue
            total = sum(p.events[-1].count_as_possession for p in parser.items)
            if total <= 0:
                counts.append((period, None, "empty"))
            else:
                counts.append((period, total, "validated"))
        except Exception as exc:
            if not isinstance(
                exc,
                (
                    AttributeError,
                    IndexError,
                    KeyError,
                    TypeError,
                    ValueError,
                    UnboundLocalError,
                    RecursionError,
                ),
            ) and not type(exc).__module__.startswith("pbpstats"):
                raise
            counts.append((period, None, type(exc).__name__))
        finally:
            opening = end
    return counts


def main():
    path = Path(sys.argv[1])
    metadata = pq.ParquetFile(path).metadata
    ids = (
        pq.read_table(path, columns=["GAME_ID", "_season_type", "_season"])
        .to_pandas()
        .drop_duplicates()
    )
    print(
        "SOURCE",
        metadata.num_rows,
        ids.GAME_ID.nunique(),
        ids.groupby("_season_type").GAME_ID.nunique().to_dict(),
        flush=True,
    )
    assert len(ids) == ids.GAME_ID.nunique()
    output = []
    with ProcessPoolExecutor(max_workers=8, initializer=start_worker) as pool:
        for season, phase in (
            ids[["_season", "_season_type"]]
            .drop_duplicates()
            .itertuples(index=False, name=None)
        ):
            data = pq.read_table(
                path,
                columns=PBP_FIELDS,
                filters=[("_season", "=", season), ("_season_type", "=", phase)],
            ).to_pandas()
            for field in ("PLAYER1_TEAM_ID", "PLAYER2_TEAM_ID", "PLAYER3_TEAM_ID"):
                data[field] = (
                    data[field].astype(object).where(data[field].notna(), None)
                )
            games = data.groupby("GAME_ID", sort=False)
            run = pool.map(
                game_count, ((i, v.values.tolist()) for i, v in games), chunksize=20
            )
            summary = Counter()
            missing = Counter()
            for game in run:
                for period, count, status in game:
                    kind = min(5, period)
                    summary[kind, status] += 1
                    if count is not None:
                        missing[kind] += count
            output.extend(
                (
                    season,
                    phase,
                    period,
                    status,
                    n,
                    missing[period] if status == "validated" else 0,
                )
                for (period, status), n in summary.items()
            )
            print(season, phase, games.ngroups, sum(missing.values()), flush=True)
    frame = pd.DataFrame(
        output, columns=["season", "phase", "period", "status", "periods", "poss"]
    )
    frame.to_csv("period_counts.csv", index=False)
    keys = ["season", "phase", "period", "status"]
    pd.testing.assert_frame_equal(
        frame.set_index(keys).sort_index(),
        pd.read_csv(ROOT / "reference-period-counts.csv").set_index(keys).sort_index(),
    )
    print(frame.groupby(["phase", "status"])[["periods", "poss"]].sum(), flush=True)
    counts = frame.groupby(["season", "phase", "period"]).agg(
        all_periods=("periods", "sum"), poss=("poss", "sum")
    )
    counts["verified_periods"] = (
        frame[frame.status == "validated"]
        .groupby(["season", "phase", "period"])
        .periods.sum()
    )
    counts["est"] = counts.all_periods * counts.poss / counts.verified_periods
    print(counts.groupby("phase").sum(), flush=True)
    print(counts.sum(), flush=True)


if __name__ == "__main__":
    main()
