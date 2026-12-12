"""Retry periods with misplaced legacy start markers and combine all season shards."""

from collections import Counter
from itertools import groupby

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from build import AUDIT, HIST, OUT, ROOT, SCHEMA, build_game


def retry_legacy(audit):
    recoverable = {
        (x["season"], x["phase"], x["game_id"], x["period"]): x
        for x in audit
        if x["season"] < 2025
        and (x["error"] or "").startswith("AttributeError:")
        and "get_team_starting_with_ball" in x["error"]
    }
    grouped = {(s, p, g) for s, p, g, _ in recoverable}
    if not grouped:
        return []
    db = duckdb.connect()
    db.register(
        "retry_games",
        pa.Table.from_pylist(
            [{"season": s, "phase": p, "game": int(g)} for s, p, g in grouped]
        ),
    )

    raw = db.execute(
        """
        SELECT historical.* FROM read_parquet(?) historical
        SEMI JOIN retry_games r ON _season=r.season AND _season_type=r.phase AND GAME_ID=r.game
        """,
        [str(HIST)],
    ).to_arrow_table()
    columns = [c for c in raw.column_names if not c.startswith("_")]
    games = {}
    for row in raw.to_pylist():
        key = (row["_season"], row["_season_type"], f"{row['GAME_ID']:010d}")
        games.setdefault(key, []).append(row)
    recovered = []
    for (season, phase, game), rows in games.items():
        ordered = []
        for _, group in groupby(rows, key=lambda r: r["PERIOD"]):
            period = list(group)
            period.sort(key=lambda r: r["EVENTMSGTYPE"] != 12)
            ordered.extend(period)
        records, checks = build_game(ordered, True, season, phase, game, columns)
        accepted = set()
        for check in checks:
            key = (season, phase, game, check["period"])
            if key in recoverable and check["error"] is None:
                recoverable[key].update(check)
                accepted.add(check["period"])
        recovered.extend(row for row in records if row["period"] in accepted)
    return recovered


def main():
    labels = [f"{s}-{p}" for s in range(1996, 2026) for p in ("rg", "po")]
    audit = [
        row
        for label in labels
        for row in pq.read_table(OUT / f"audit-{label}.parquet").to_pylist()
    ]
    recovered = retry_legacy(audit)
    recovery = {}
    for row in recovered:
        recovery.setdefault(f"{row['season']}-{row['phase']}", []).append(row)
    with pq.ParquetWriter(
        ROOT / "nba-possession-master.parquet",
        SCHEMA,
        compression="zstd",
        write_page_index=True,
    ) as writer:
        for label in labels:
            path = OUT / f"{label}.parquet"
            for batch in pq.ParquetFile(path).iter_batches(batch_size=65000):
                writer.write_batch(batch)
            if label in recovery:
                writer.write_table(pa.Table.from_pylist(recovery[label], schema=SCHEMA))
    pq.write_table(
        pa.Table.from_pylist(audit, schema=AUDIT),
        ROOT / "nba-possession-period-audit.parquet",
        compression="zstd",
    )
    print("Recovered possessions:", len(recovered))
    print("Games:", len({(x["season"], x["phase"], x["game_id"]) for x in audit}))
    print("Periods:", Counter(x["error"] is None for x in audit))
    print("Counted possessions:", sum(x["counted_possessions"] for x in audit))


if __name__ == "__main__":
    main()
