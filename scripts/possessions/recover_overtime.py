"""Reconstruct excluded OT periods from existing project events only."""

import json
from collections import Counter, defaultdict

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from build import CDN, HIST, ROOT, SCHEMA, build_game
from pbpstats.resources.enhanced_pbp import Substitution
from pbpstats.resources.enhanced_pbp.live.start_of_period import LiveStartOfPeriod
from pbpstats.resources.enhanced_pbp.stats_nba.start_of_period import StatsStartOfPeriod

context = {}


def starters(event, file_directory=None, **kwargs):
    players, period_map = event._get_players_who_started_period_with_team_map()
    mapping = context["teams"] | period_map
    lineup = defaultdict(set)
    for player in players:
        if player not in mapping or mapping[player] not in context["team_ids"]:
            raise ValueError("unmapped starter")
        lineup[mapping[player]].add(player)
    for team in context["team_ids"]:
        if len(lineup[team]) == 5:
            continue
        prior = context.get("previous", {}).get(team, set())
        if len(lineup[team]) != 4 or not lineup[team] < prior or len(prior) != 5:
            raise ValueError(
                "starter not uniquely inferable from previous closing lineup"
            )
        missing = next(iter(prior - lineup[team]))
        action = event.next_event
        while action:
            if (
                isinstance(action, Substitution)
                and action.incoming_player_id == missing
            ):
                raise ValueError("candidate explicitly entered during overtime")
            action = action.next_event
        lineup[team].add(missing)
        context["inferred_by_period"].setdefault(event.period, set()).add(
            (int(team), int(missing))
        )
    return {k: sorted(v) for k, v in lineup.items()}


def recover():
    audit = pq.read_table(ROOT / "nba-possession-period-audit.parquet").to_pylist()
    targets = defaultdict(set)
    for r in audit:
        if r["error"] and r["period"] > 4:
            targets[(r["season"], r["phase"], r["game_id"])].add(r["period"])
    db = duckdb.connect()
    db.register("ids", pa.table({"id": [int(k[2]) for k in targets if k[0] < 2025]}))
    legacy = db.execute(
        "SELECT h.* FROM read_parquet(?) h SEMI JOIN ids ON GAME_ID=id", [str(HIST)]
    ).to_arrow_table()
    cols = [k for k in legacy.column_names if not k.startswith("_")]
    games = defaultdict(list)
    for r in legacy.to_pylist():
        games[(r["_season"], r["_season_type"], f"{r['GAME_ID']:010d}")].append(r)
    modern_ids = [int(k[2]) for k in targets if k[0] == 2025]
    for phase, filename in [("rg", "2025.parquet"), ("po", "po_2025.parquet")]:
        for r in pq.read_table(
            CDN / filename, filters=[("gameId", "in", modern_ids)]
        ).to_pylist():
            games[2025, phase, f"{r['gameId']:010d}"].append(r)
    for path in CDN.glob("playbyplay_*.json"):
        game = path.stem.split("_")[1]
        if (2025, "po", game) in targets and (2025, "po", game) not in games:
            games[2025, "po", game] = json.loads(path.read_text())["game"]["actions"]
    db.register("game_ids", pa.table({"id": list({k[2] for k in targets})}))
    previous = {}
    query = """SELECT season,phase,game_id,period,offense_team,defense_team,offense_players,defense_players
    FROM read_parquet(?) SEMI JOIN game_ids ON game_id=id WHERE period>=4
    QUALIFY row_number() OVER(PARTITION BY season,phase,game_id,period ORDER BY possession_number DESC)=1"""
    for s, p, g, q, o, d, ol, dl in db.execute(
        query, [str(ROOT / "nba-possession-master.parquet")]
    ).fetchall():
        previous[s, p, g, q] = {o: set(ol), d: set(dl)}
    StatsStartOfPeriod.get_period_starters = starters
    LiveStartOfPeriod.get_period_starters = starters
    recovered = []
    checks = []
    for key, period_ids in targets.items():
        s, p, g = key
        data = games.get(key, [])
        old = s < 2025
        pk = "PERIOD" if old else "period"
        for period in sorted(period_ids):
            # Use the prior closing-possession lineup only as a sensitivity candidate.
            prior = previous.get((*key, period - 1), {})
            mapping = {
                player: team for team, players in prior.items() for player in players
            }
            if old:
                for row in data:
                    for i in range(1, 4):
                        team = row.get(f"PLAYER{i}_TEAM_ID")
                        player = row.get(f"PLAYER{i}_ID")
                        if player and team:
                            mapping[player] = int(team)
            else:
                for row in data:
                    if (
                        row.get("personId")
                        and row.get("teamId")
                        and row.get("actionType") != "jumpball"
                    ):
                        mapping[row["personId"]] = int(row["teamId"])
            team_ids = set(prior) or set(mapping.values())
            context.update(
                teams=mapping, team_ids=team_ids, previous=prior, inferred_by_period={}
            )
            rows, log = build_game(
                [r for r in data if r[pk] <= period], old, s, p, g, cols
            )
            record = next((r for r in log if r["period"] == period), None)
            selected = [r for r in rows if r["period"] == period]
            if not record or record["error"] or not selected:
                checks.append(
                    {
                        "season": s,
                        "phase": p,
                        "game_id": g,
                        "period": period,
                        "error": record["error"]
                        if record
                        else "missing recovered period",
                        "recovery_method": None,
                    }
                )
                continue
            # Context can include earlier periods parsed to preserve the running score.
            # Record confidence from the target's own starter callback only.
            inferred = context.get("inferred_by_period", {}).get(period, set())
            for row in selected:
                row["recovery_method"] = (
                    "prior_lineup" if inferred else "same_game_team_mapping"
                )
            recovered.extend(selected)
            checks.append(
                {
                    "season": s,
                    "phase": p,
                    "game_id": g,
                    "period": period,
                    "error": None,
                    "recovery_method": selected[0]["recovery_method"],
                }
            )
    pq.write_table(
        pa.Table.from_pylist(
            recovered, schema=SCHEMA.append(pa.field("recovery_method", pa.string()))
        ),
        ROOT / "nba-overtime-recovered.parquet",
        compression="zstd",
    )
    pq.write_table(
        pa.Table.from_pylist(checks),
        ROOT / "nba-overtime-recovery-audit.parquet",
        compression="zstd",
    )
    print(Counter(r.get("recovery_method") or r["error"] for r in checks))
    print(Counter(r["recovery_method"] for r in recovered if r["counted"]))


if __name__ == "__main__":
    recover()
