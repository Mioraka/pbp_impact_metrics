"""Append recovered Q4 and OT periods and explicitly flagged count estimates."""

import json
from collections import Counter, defaultdict
from itertools import groupby
from statistics import mean

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from build import CDN, HIST, ROOT, SCHEMA, build_game, identify_teams, score
from pbpstats.resources.enhanced_pbp.live.start_of_period import LiveStartOfPeriod
from pbpstats.resources.enhanced_pbp.live.substitution import LiveSubstitution
from pbpstats.resources.enhanced_pbp.stats_nba.start_of_period import StatsStartOfPeriod
from pbpstats.resources.enhanced_pbp.substitution import Substitution

MASTER = ROOT / "nba-possession-master.parquet"
OUT = ROOT / "nba-possession-master-late-periods.parquet"
teams = ()


def placeholders(self, *args, **kwargs):
    return {team: list(range(100 + i * 5, 105 + i * 5)) for i, team in enumerate(teams)}


def carry_lineup(self):
    return self.previous_event.current_players


def key(r):
    return (r["season"], r["phase"], r["game_id"], r["period"])


def main():
    global teams
    audits = pq.read_table(ROOT / "nba-possession-period-audit.parquet").to_pylist()
    targets = {key(r): r for r in audits if r["period"] >= 4 and r["error"]}
    keys = {(s, p, g) for s, p, g, _ in targets}
    db = duckdb.connect()
    db.register("ids", pa.table({"id": [int(g) for s, p, g in keys if s < 2025]}))
    raw = db.sql(
        "SELECT * FROM read_parquet(?) SEMI JOIN ids ON GAME_ID=id", params=[str(HIST)]
    ).to_arrow_table()
    cols = [c for c in raw.column_names if not c.startswith("_")]
    games = defaultdict(list)
    for r in raw.to_pylist():
        games[r["_season"], r["_season_type"], f"{r['GAME_ID']:010d}"].append(r)
    modern = [int(g) for s, p, g in keys if s == 2025]
    for phase, name in [("rg", "2025.parquet"), ("po", "po_2025.parquet")]:
        for r in pq.read_table(
            CDN / name, filters=[("gameId", "in", modern)]
        ).to_pylist():
            games[2025, phase, f"{r['gameId']:010d}"].append(r)
    for path in CDN.glob("playbyplay_*.json"):
        game = path.stem.split("_")[1]
        if (2025, "po", game) in keys and (2025, "po", game) not in games:
            games[2025, "po", game] = json.loads(path.read_text())["game"]["actions"]
    exact = defaultdict(list)
    for r in pq.read_table(ROOT / "nba-overtime-recovered.parquet").to_pylist():
        if r["recovery_method"] == "same_game_team_mapping":
            exact[key(r)].append(r)
    StatsStartOfPeriod.get_period_starters = placeholders
    LiveStartOfPeriod.get_period_starters = placeholders
    Substitution.current_players = property(carry_lineup)
    LiveSubstitution.current_players = property(carry_lineup)
    references = defaultdict(list)
    for r in audits:
        if r["error"] is None and r["period"] >= 4:
            references[r["season"], r["phase"], min(r["period"], 5)].append(
                r["counted_possessions"]
            )
    appended = []
    report = []
    for game, period_set in groupby(sorted(targets), key=lambda k: k[:3]):
        s, p, g = game
        rows = games.get(game, [])
        old = s < 2025
        pk = "PERIOD" if old else "period"
        if not old:
            rows.sort(key=lambda r: (r[pk], r["orderNumber"]))
        try:
            teams = identify_teams(rows, old)
            if len(set(teams)) != 2:
                raise ValueError("ambiguous home/away teams")
            # Make the opening marker explicit in historical feeds that place a jump ball first.
            sorted_rows = []
            for _, group in groupby(rows, key=lambda r: r[pk]):
                period_rows = list(group)
                if old:
                    period_rows.sort(key=lambda r: r["EVENTMSGTYPE"] != 12)
                sorted_rows.extend(period_rows)
            result, checks = build_game(sorted_rows, old, s, p, g, cols)
        except (KeyError, ValueError):
            result, checks = [], []
        by_period = defaultdict(list)
        for r in result:
            by_period[r["period"]].append(r)
        errors = {r["period"]: r["error"] for r in checks}
        period_scores = {}
        prior = (0, 0)
        for period, group in groupby(rows, key=lambda r: r[pk]):
            final = next(
                (v for r in reversed(list(group)) if (v := score(r, old)) is not None),
                None,
            )
            if final:
                period_scores[period] = (final[0] - prior[0], final[1] - prior[1])
                prior = final
        for k in period_set:
            period = k[-1]
            if k in exact:
                method = "same_game_lineup"
                selected = exact[k]
            elif by_period[period] and any(r["counted"] for r in by_period[period]):
                method = "team_reconstructed"
                selected = by_period[period]
                for r in selected:
                    r["offense_players"] = None
                    r["defense_players"] = None
            else:
                method = "estimated_count"
                ref = references[s, p, min(period, 5)]
                if not ref:
                    ref = [
                        value
                        for (year, phase, q), values in references.items()
                        if phase == p and q == min(period, 5)
                        for value in values
                    ]
                selected = [
                    {
                        "season": s,
                        "phase": p,
                        "game_id": g,
                        "period": period,
                        "possession_number": i + 1,
                        "counted": True,
                        "events": [],
                    }
                    for i in range(round(mean(ref)))
                ]
            for r in selected:
                r["recovery_method"] = method
            appended.extend(selected)
            away, home = period_scores.get(period, (None, None))
            report.append(
                {
                    "season": s,
                    "phase": p,
                    "game_id": g,
                    "period": period,
                    "method": method,
                    "counted_possessions": sum(r["counted"] for r in selected),
                    "recorded_away_points": away,
                    "recorded_home_points": home,
                    "original_error": targets[k]["error"],
                    "retry_error": errors.get(period),
                }
            )
    schema = SCHEMA.append(pa.field("recovery_method", pa.string()))
    with pq.ParquetWriter(
        OUT, schema, compression="zstd", write_page_index=True
    ) as writer:
        for batch in pq.ParquetFile(MASTER).iter_batches(
            batch_size=65000, columns=SCHEMA.names
        ):
            table = pa.Table.from_batches([batch]).append_column(
                schema[-1], pa.nulls(batch.num_rows, pa.string())
            )
            writer.write_table(table.cast(schema))
        writer.write_table(pa.Table.from_pylist(appended, schema=schema))
    pq.write_table(
        pa.Table.from_pylist(report),
        ROOT / "nba-late-period-restoration-audit.parquet",
        compression="zstd",
    )
    print(Counter((r["period"] == 4, r["method"]) for r in report))
    for k in sorted({(r["period"] == 4, r["method"]) for r in report}):
        print(
            k,
            sum(
                r["counted_possessions"]
                for r in report
                if (r["period"] == 4, r["method"]) == k
            ),
        )


if __name__ == "__main__":
    main()
