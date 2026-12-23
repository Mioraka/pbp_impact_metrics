"""Accept local finalized NBA CDN games after the frozen 1996–2025 seasons."""

import hashlib
import json
import os
import re
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


# Reviewed NBA CDN snapshots only. Revised feeds use standard parsing.
REVIEWED = {
    "0022600111": "d8074a61328bc0720af772fd62ed7cae4021de45bb695a41d4f98f88475e3d81",
    "0022600126": "94c71aee0bdee1f6edd928b5c8060494cab747fb516f14821226c2d8a7503d86",
    "0022600142": "4076b2256b258e47256d5a517c8d222cedb19c28d0aa6c190cc92d15b732f270",
    "0022600186": "46685d794c81fd4367dc6fbb726ccc73583e633f8cb1d34fa2428525d14abd62",
    "0022600193": "d0d81d5519935369052623bf35e9c1fc25410e875028990daada1af09f4f6efa",
    "0022600218": "501c4d86fc9c14f109c66ed065174f79cd96a1b5b3b1aa5149dcbb5630bb6520",
    "0022600299": "6bfbe6035daa6e4415a97de6a28b0049cbbef56d366df5ecea3ab81793d6be93",
    "0022600346": "f58d9b82f4bc94293a95dc9234eca5625443aac0e790f7701c42414a362507b4",
    "0022600415": "62ef6a4d6c29f71f7c13531ae3c04d0fadc98361442ac8ff7ec0fd6f9a8d0a89"
}


def reviewed_game(game):
    gid = game["gameId"]
    actions = game["actions"]
    digest = hashlib.sha256(json.dumps(actions, sort_keys=True).encode()).hexdigest()
    if REVIEWED.get(gid) != digest:
        return game, None
    actions = [dict(a) for a in actions]
    by_id = {a["actionNumber"]: a for a in actions}
    starter = None
    if gid == "0022600111":
        # The final box has four periods. Only the end marker says five.
        by_id[754]["period"] = 4
    elif gid == "0022600126":
        # Final NBA box confirms Q4 end at 105-110.
        actions.append(dict(actions[-1], actionType="game", subType="end",
                            orderNumber=actions[-1]["orderNumber"] + 1,
                            actionNumber=740, description="Game End"))
    elif gid == "0022600142":
        # Washington already exited at 3:44. Sasser's minutes end at 2:02.
        by_id[519].update(personId=1631204, personIdsFilter=[1631204],
                          description="SUB out: M. Sasser")
    elif gid in ("0022600186", "0022600193"):
        # One player has exactly 300 unallocated box seconds in OT.
        starter = (1610612748, 1641796) if gid.endswith("186") else (1610612753, 1631288)
    elif gid == "0022600218":
        # One miss, one block and one rebound at 0:59.4. Final box
        # credits Brunson one block and Drummond four rebounds.
        actions = [a for a in actions if a["actionNumber"] not in (492, 493)]
    elif gid == "0022600299":
        # Claxton's entry and defensive rebound share the same clock.
        by_id[606]["orderNumber"], by_id[607]["orderNumber"] = (
            by_id[607]["orderNumber"], by_id[606]["orderNumber"])
    elif gid in ("0022600346", "0022600415"):
        # Bench technicals on coaches Mermuys and Finch are team events.
        for n in ((370, 371) if gid.endswith("346") else (423, 424)):
            by_id[n]["personId"] = 0
    return dict(game, actions=actions), starter


def parse(game, build_game):
    game, starter = reviewed_game(game)
    if starter is None:
        return parse_actions(game, build_game)
    from pbpstats.resources.enhanced_pbp.live.start_of_period import LiveStartOfPeriod
    original = LiveStartOfPeriod.get_period_starters

    def with_overtime_player(event, file_directory=None, ignore_missing_starters=False):
        if event.period != 5:
            return original(event, file_directory, ignore_missing_starters)
        teams = original(event, file_directory, True)
        team, player = starter
        if len(teams[team]) == 4 and player not in teams[team]:
            teams[team].append(player)
        if len(teams) != 2 or any(len(set(ids)) != 5 for ids in teams.values()):
            raise ValueError("Unverified overtime starters")
        return teams

    # The update CLI processes games sequentially in an isolated subprocess.
    LiveStartOfPeriod.get_period_starters = with_overtime_player
    try:
        return parse_actions(game, build_game)
    finally:
        LiveStartOfPeriod.get_period_starters = original


def parse_actions(game, build_game):
    gid = game["gameId"]
    if not re.fullmatch(r"00[24][0-9]{7}", gid) or int(gid[3:5]) < 26:
        raise ValueError(f"Expected a post-snapshot NBA game, got {gid}")
    year = 2000 + int(gid[3:5])
    phase = "rg" if gid.startswith("002") else "po"
    actions = sorted(game["actions"], key=lambda a: (a["period"], a["orderNumber"]))
    # Corrections can be appended after the final marker. Only accept
    # non-scoring administrative records with the identical final score.
    while (len(actions) > 1 and actions[-1]["actionType"] in {"replay", "timeout", "substitution"}
           and all(actions[-1].get(k) == actions[-2].get(k)
                   for k in ("period", "scoreHome", "scoreAway"))):
        actions.pop()
    if not actions or (actions[-1]["actionType"], actions[-1].get("subType")) != (
        "game",
        "end",
    ):
        raise ValueError(f"Unfinished game {gid}")
    last = actions[-1]
    expected = set(range(1, last["period"] + 1))
    if last["period"] < 4 or int(last["scoreHome"]) == int(last["scoreAway"]):
        raise ValueError(f"Invalid result {gid}")
    # Collapse exact duplicate period markers only.
    actions = [a for i, a in enumerate(actions)
               if not i or a["actionType"] != "period" or a != actions[i-1]]
    for marker in ["start", "end"]:
        periods = [
            a["period"]
            for a in actions
            if a["actionType"] == "period" and a.get("subType") == marker
        ]
        if set(periods) != expected or len(periods) != len(expected):
            raise ValueError(f"Incomplete periods {gid}")
    # Live feeds omit personId for period markers and team events.
    # pbpstats uses zero for events without an individual actor.
    actions = [dict(a, personId=a.get("personId") or 0) for a in actions]
    rows, audit = build_game(actions, False, year, phase, gid)
    if any("EventOrderError" in str(r["error"]) for r in audit):
        # Try the feed's original sequence within the same clock tick.
        from itertools import groupby
        affected = {r["period"] for r in audit if "EventOrderError" in str(r["error"])}
        alternate = []
        for _, tick in groupby(actions, lambda a: (a["period"], a.get("clock"))):
            batch = list(tick)
            if (batch[0]["period"] in affected and batch[0].get("clock")
                    and any(a["actionType"] == "rebound" for a in batch)
                    and all(isinstance(a.get("actionNumber"), int) for a in batch)
                    and all(a["actionType"] not in {"game", "period"} for a in batch)):
                order = [a["orderNumber"] for a in batch]
                batch = [dict(a, orderNumber=n) for a, n in
                         zip(sorted(batch, key=lambda a: a["actionNumber"]), order)]
            alternate.extend(batch)
        rows, audit = build_game(alternate, False, year, phase, gid)
    if {r["period"] for r in audit} != expected or any(
        r["error"] or not r["counted_possessions"] for r in audit
    ):
        raise ValueError(f"Unverified periods {gid}: {audit}")
    if len({(r["period"], r["possession_number"]) for r in rows}) != len(rows):
        raise ValueError(f"Duplicate possessions {gid}")
    return year, gid, rows


def main(folder, paths):
    os.environ.update(PBP_INPUT=str(folder), PBP_WORK=str(folder))
    from build import SCHEMA, build_game

    schema = pa.schema(
        [f for f in SCHEMA if f.name not in ("season", "phase")]
        + [
            ("recovery_method", pa.string()),
            ("season", pa.string()),
            ("season_type", pa.string()),
        ]
    )
    games = {}
    years = set()
    for path in paths:
        data = path.read_bytes()
        year, gid, rows = parse(json.loads(data)["game"], build_game)
        if gid in games:
            raise ValueError(f"Repeated game {gid}")
        years.add(year)
        games[gid] = hashlib.sha256(data).hexdigest(), rows
    if len(years) != 1:
        raise ValueError("Update one season at a time")
    target = folder / f"{year}.parquet"
    info = target.with_suffix(".json")
    records = []
    for gid, (source_hash, rows) in games.items():
        for row in rows:
            row["season"] = f"{year}-{(year + 1) % 100:02d}"
            row["season_type"] = (
                "Regular Season" if row.pop("phase") == "rg" else "Playoffs"
            )
            records.append(row)
    new = pa.Table.from_pylist(records, schema=schema)
    if target.exists():
        old = pq.read_table(target)
        keep = pc.invert(pc.is_in(old["game_id"], value_set=pa.array(list(games))))
        new = pa.concat_tables([old.filter(keep).cast(schema), new])
    meta = json.loads(info.read_text()) if info.exists() else {}
    hashes = meta.get("game_sha256", {})
    hashes.update({gid: h for gid, (h, _) in games.items()})
    meta.update(
        rows=len(new),
        games=pc.count_distinct(new["game_id"]).as_py(),
        columns=new.column_names,
        counted=pc.sum(new["counted"]).as_py(),
        game_sha256=hashes,
        source="NBA CDN play-by-play",
    )
    tmp = target.with_suffix(".tmp")
    pq.write_table(new, tmp, compression="zstd")
    tmp.replace(target)
    info.write_text(json.dumps(meta, indent=2) + "\n")
    (folder / "manifest.json").unlink(missing_ok=True)
    print(year, len(games), "games processed", len(new), "season rows")


if __name__ == "__main__":
    main(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]])

