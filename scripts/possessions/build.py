import json
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import groupby
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from pbpstats.data_loader.live.possessions.loader import LivePossessionLoader
from pbpstats.data_loader.nba_possession_loader import NbaPossessionLoader
from pbpstats.data_loader.stats_nba.enhanced_pbp.loader import StatsNbaEnhancedPbpLoader
from pbpstats.resources.enhanced_pbp import (
    FieldGoal,
    FreeThrow,
    Rebound,
    StartOfPeriod,
    Turnover,
)
from pbpstats.resources.possessions.possession import Possession

ROOT = Path(os.environ["PBP_WORK"])
HIST = Path(os.environ["PBP_INPUT"]) / "nbastats.parquet"
CDN = Path(os.environ["PBP_INPUT"]) / "cdnnba"
OUT = ROOT / "validated"
OUT.mkdir(parents=True, exist_ok=True)
EVENT = pa.struct(
    [(k, pa.int32()) for k in ["player_id", "team_id", "clock_cs", "margin", "value"]]
    + [("stat", pa.string())]
)
SCHEMA = pa.schema(
    [
        ("season", pa.int16()),
        ("phase", pa.string()),
        ("game_id", pa.string()),
        ("period", pa.int8()),
        ("possession_number", pa.int16()),
        ("offense_team", pa.int32()),
        ("defense_team", pa.int32()),
        ("start_cs", pa.int32()),
        ("end_cs", pa.int32()),
        ("start_margin", pa.int16()),
        ("counted", pa.bool_()),
        ("offense_players", pa.list_(pa.int32())),
        ("defense_players", pa.list_(pa.int32())),
        ("events", pa.list_(EVENT)),
    ]
)
AUDIT = pa.schema(
    [
        ("season", pa.int16()),
        ("phase", pa.string()),
        ("game_id", pa.string()),
        ("period", pa.int8()),
        ("counted_possessions", pa.int16()),
        ("error", pa.string()),
    ]
)


class Source:
    file_directory = None
    shots_source_loader = None

    def __init__(self, payload):
        self.payload = payload
        self.enhanced_pbp_source_loader = self

    def load_data(self, game_id):
        return self.payload


from pbpstats.resources.enhanced_pbp.rebound import EventOrderError
from pbpstats.resources.enhanced_pbp.stats_nba.start_of_period import StatsStartOfPeriod

StatsStartOfPeriod.get_period_starters = (
    StatsStartOfPeriod._get_period_starters_from_period_events
)


class OfflineEnhanced(StatsNbaEnhancedPbpLoader):
    def _add_shot_x_y_coords(self):
        pass

    def _use_data_nba_event_order(self):
        raise EventOrderError("unresolved rebound order")


class LegacyPossessions(NbaPossessionLoader):
    def __init__(self, game_id, source):
        self.events = OfflineEnhanced(game_id, source).items
        self.items = [
            Possession(events) for events in self._split_events_by_possession()
        ]
        self._add_extra_attrs_to_all_possessions()


def event_stats(e, lineup):
    player = getattr(e, "player1_id", 0)
    team = getattr(e, "team_id", 0)
    other_team = next((t for t in lineup if t != team), 0)
    if isinstance(e, FieldGoal):
        yield player, team, "FGA", 1
        if e.shot_value == 3:
            yield player, team, "3PA", 1
        if e.is_made:
            yield player, team, "FGM", 1
            yield player, team, "PTS", e.shot_value
            if e.shot_value == 3:
                yield player, team, "3PM", 1
            if getattr(e, "player2_id", 0):
                yield e.player2_id, team, "AST", 1
        elif getattr(e, "player3_id", 0):
            yield e.player3_id, other_team, "BLK", 1
    elif isinstance(e, FreeThrow):
        yield player, team, "FTA", 1
        if e.is_made:
            yield player, team, "FTM", 1
            yield player, team, "PTS", 1
    elif isinstance(e, Turnover) and not e.is_no_turnover:
        yield player, team, "TOV", 1
        if getattr(e, "player3_id", 0):
            yield e.player3_id, other_team, "STL", 1
    elif isinstance(e, Rebound) and e.is_real_rebound:
        yield player, team, "OREB" if e.oreb else "DREB", 1


def process_period(
    game_id, season, phase, period, raw, expected, baseline_margin, legacy, columns
):
    if legacy:
        loader = LegacyPossessions(
            game_id,
            Source(
                {
                    "resultSets": [
                        {
                            "headers": columns,
                            "rowSet": [[row[k] for k in columns] for row in raw],
                        }
                    ]
                }
            ),
        )
    else:
        actions = []
        for row in raw:
            action = {k: v for k, v in row.items() if v is not None}
            if season >= 2026:
                # CDN period markers can omit actor IDs. Zero denotes no actor.
                action.setdefault("personId", 0)
                action.setdefault("teamId", 0)
            qualifiers = action.get("qualifiers", [])
            action["qualifiers"] = (
                qualifiers.split(", ") if isinstance(qualifiers, str) else qualifiers
            )
            actions.append(action)
        actions.sort(
            key=lambda a: (
                not (a["actionType"] == "period" and a.get("subType") == "start")
            )
        )
        loader = LivePossessionLoader(game_id, Source({"game": {"actions": actions}}))
    starters = next(e for e in loader.events if isinstance(e, StartOfPeriod))
    teams = set(starters.current_players)
    if len(teams) != 2:
        raise ValueError("invalid teams")
    output = []
    points = Counter()
    for possession in loader.items:
        first, last = possession.events[0], possession.events[-1]
        previous = possession.previous_possession
        start = previous.events[-1] if previous else first
        lineup = start.current_players
        offense = possession.offense_team_id
        counted = last.count_as_possession
        facts = []
        for event in possession.events:
            before = event.previous_event.score if event.previous_event else {}
            if not isinstance(event, (FieldGoal, FreeThrow, Turnover, Rebound)):
                continue
            for player, team, stat, value in event_stats(event, lineup):
                if stat == "PTS":
                    points[team] += value
                margin = None
                if team in teams and baseline_margin is not None:
                    opponent = next(iter(teams - {team}))
                    margin = (
                        before.get(team, 0)
                        - before.get(opponent, 0)
                        + baseline_margin.get(team, 0)
                    )
                facts.append(
                    {
                        "player_id": player or 0,
                        "team_id": team or 0,
                        "clock_cs": round(event.seconds_remaining * 100),
                        "margin": margin,
                        "stat": stat,
                        "value": value,
                    }
                )
        if not counted and not facts:
            continue
        if offense not in teams or set(lineup) != teams:
            raise ValueError("invalid possession team")
        defense = next(iter(teams - {offense}))
        if any(len(set(lineup[t])) != 5 or min(lineup[t]) <= 0 for t in teams):
            raise ValueError("invalid lineup")
        margin = (
            start.score.get(offense, 0)
            - start.score.get(defense, 0)
            + baseline_margin[offense]
        )
        output.append(
            {
                "season": season,
                "phase": phase,
                "game_id": game_id,
                "period": period,
                "possession_number": possession.number,
                "offense_team": offense,
                "defense_team": defense,
                "start_cs": round(start.seconds_remaining * 100),
                "end_cs": round(last.seconds_remaining * 100),
                "start_margin": margin,
                "counted": counted,
                "offense_players": lineup[offense],
                "defense_players": lineup[defense],
                "events": facts,
            }
        )
    if any(points[t] != expected[t] for t in teams):
        raise ValueError("period score mismatch")
    return output


def score(row, legacy):
    if legacy:
        return tuple(map(int, row["SCORE"].split(" - "))) if row["SCORE"] else None
    return int(row["scoreAway"]), int(row["scoreHome"])


def identify_teams(rows, legacy):
    known = {}
    last = (0, 0)
    for row in rows:
        current = score(row, legacy)
        if current is None:
            continue
        if (legacy and row["EVENTMSGTYPE"] in (1, 3)) or (
            not legacy and row.get("shotResult") == "Made"
        ):
            team = row.get("PLAYER1_TEAM_ID") if legacy else row.get("teamId")
            if team:
                for side in range(2):
                    if current[side] > last[side]:
                        known[side] = int(team)
        last = current
    return known[0], known[1]


def build_game(rows, legacy, season, phase, game_id, columns=None):
    key = "PERIOD" if legacy else "period"
    if not legacy:
        rows.sort(key=lambda r: (r[key], r["orderNumber"]))
        if season >= 2026:
            # Corrected events can have orderNumber beyond the period end.
            # Stable sorting preserves feed order for ties at the same clock.
            def play_time(event):
                minutes, seconds = event["clock"][2:-1].split("M")
                return event[key], -(60 * int(minutes) + float(seconds))

            rows.sort(key=play_time)
    try:
        away, home = identify_teams(rows, legacy)
    except KeyError:
        away, home = -1, -2
    previous = (0, 0)
    output, audit = [], []
    for period, group in groupby(rows, key=lambda r: r[key]):
        raw = list(group)
        final = next(
            (s for r in reversed(raw) if (s := score(r, legacy)) is not None), previous
        )
        margin = previous[0] - previous[1]
        expected = {away: final[0] - previous[0], home: final[1] - previous[1]}
        error = None
        result = []
        try:
            result = process_period(
                game_id,
                season,
                phase,
                period,
                raw,
                expected,
                {away: margin, home: -margin},
                legacy,
                columns,
            )
        except Exception as exc:  # noqa: BLE001 - audit parser failures per period
            error = f"{type(exc).__name__}: {exc}"[:320]
        output.extend(result)
        audit.append(
            {
                "season": season,
                "phase": phase,
                "game_id": game_id,
                "period": period,
                "counted_possessions": sum(r["counted"] for r in result),
                "error": error,
            }
        )
        previous = final
    return output, audit


def worker(index):
    file = pq.ParquetFile(HIST)
    columns = [c for c in file.schema.names if not c.startswith("_")]

    def stream():
        for batch in file.iter_batches(row_groups=[index], batch_size=4096):
            yield from batch.to_pylist()

    from itertools import chain

    source = stream()
    first = next(source)
    season, phase = first["_season"], first["_season_type"]
    label = f"{season}-{phase}"
    dest = OUT / f"{label}.parquet"

    result, audit = [], []
    count = 0
    with pq.ParquetWriter(dest, SCHEMA, compression="zstd") as writer:
        for game, group in groupby(chain([first], source), key=lambda r: r["GAME_ID"]):
            plays = list(group)
            if any((x["_season"], x["_season_type"]) != (season, phase) for x in plays):
                raise ValueError("mixed archive group")
            r, a = build_game(plays, True, season, phase, f"{game:010d}", columns)
            result.extend(r)
            audit.extend(a)
            if len(result) >= 16000:
                writer.write_table(pa.Table.from_pylist(result, schema=SCHEMA))
                count += len(result)
                result = []
        if result:
            writer.write_table(pa.Table.from_pylist(result, schema=SCHEMA))
            count += len(result)
    pq.write_table(
        pa.Table.from_pylist(audit, schema=AUDIT), OUT / f"audit-{label}.parquet"
    )
    return (
        label,
        count,
        Counter(x["error"].split(":")[0] if x["error"] else "passed" for x in audit),
    )


def write(label, rows, audit, index=None):
    dest = OUT / f"{label}.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), dest, compression="zstd")
    pq.write_table(
        pa.Table.from_pylist(audit, schema=AUDIT), OUT / f"audit-{label}.parquet"
    )
    return (
        label,
        len(rows),
        Counter(x["error"].split(":")[0] if x["error"] else "passed" for x in audit),
    )


def cdn():
    for phase, filename in [("rg", "2025.parquet"), ("po", "po_2025.parquet")]:
        games = {
            game: list(group)
            for game, group in groupby(
                pq.read_table(CDN / filename).to_pylist(), key=lambda r: r["gameId"]
            )
        }
        if phase == "po":
            for path in CDN.glob("playbyplay_*.json"):
                games.setdefault(
                    int(path.stem.split("_")[1]),
                    json.loads(path.read_text())["game"]["actions"],
                )
        if phase == "po":
            expected = set(
                Path(__file__)
                .with_name("expected-playoffs-2025-26.txt")
                .read_text()
                .split()
            )
            if set(map(int, expected)) != set(games):
                raise ValueError("Check 2025 playoff coverage")
        rows, audit = [], []
        for game, actions in games.items():
            r, a = build_game(actions, False, 2025, phase, f"{game:010d}")
            rows.extend(r)
            audit.extend(a)
        print(write(f"2025-{phase}", rows, audit), flush=True)


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        print(worker(int(sys.argv[1])), flush=True)
    else:
        with ProcessPoolExecutor(
            max_workers=int(os.getenv("PBP_WORKERS", "3"))
        ) as pool:
            for summary in pool.map(worker, range(58)):
                print(summary, flush=True)
        cdn()
