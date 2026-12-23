"""Replay reviewed local NBA feeds against final box scores without writing season data."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from recovery import REVIEWS, fingerprint, parse_reviewed
from update import parse

STATS = {
    "PTS": "points", "FGA": "fieldGoalsAttempted", "FGM": "fieldGoalsMade",
    "FTA": "freeThrowsAttempted", "FTM": "freeThrowsMade",
    "DREB": "reboundsDefensive", "OREB": "reboundsOffensive",
}


def audit(build, game, box):
    gid = game["gameId"]
    review = REVIEWS[gid]
    if (box["gameId"] != gid or box["gameStatus"] != 3 or
            fingerprint(game) != review["game_sha256"] or fingerprint(box) != review["box_sha256"]):
        raise ValueError(f"{gid}: expected the reviewed final feeds")
    teams = [box["awayTeam"], box["homeTeam"]]
    rosters = {t["teamId"]: {p["personId"]: p["statistics"] for p in t["players"]
                             if str(p["played"]) == "1"} for t in teams}
    elapsed = Counter()
    loader = build.LivePossessionLoader

    def inspect(*args):
        result = loader(*args)
        for event in result.events:
            if not event.next_event:
                continue
            seconds = event.seconds_remaining - event.next_event.seconds_remaining
            if not seconds:
                continue
            for team, lineup in event.current_players.items():
                if (len(set(lineup)) != 5 or len(lineup) != 5
                        or not set(lineup).issubset(rosters[team])):
                    raise ValueError(f"{gid}: invalid lineup at {event}")
                for player in lineup:
                    elapsed[player] += seconds
        return result

    with patch.object(build, "LivePossessionLoader", inspect):
        _, _, rows = parse_reviewed(game, parse, build.build_game)
    counts = Counter()
    for row in rows:
        for event in row["events"]:
            counts[event["player_id"], event["stat"]] += event["value"]
    worst = 0
    for team in teams:
        roster = rosters[team["teamId"]]
        if sum(counts[p, "PTS"] for p in roster) != team["score"]:
            raise ValueError(f"{gid}: team score mismatch")
        for pid, stats in roster.items():
            minutes, seconds = stats["minutes"][2:-1].split("M")
            delta = abs(elapsed[pid] - 60 * int(minutes) - float(seconds))
            worst = max(worst, delta)
            if delta > 1.0:
                raise ValueError(f"{gid}: player {pid} time differs by {delta}s")
            for key, field in STATS.items():
                if counts[pid, key] != stats[field]:
                    raise ValueError(f"{gid}: player {pid} {key} mismatch")
    print(f"{gid}: {len(rows)} rows, maximum playing time difference {worst:.1f}s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        os.environ.update(PBP_INPUT=tmp, PBP_WORK=tmp)
        import build

        for game_id in REVIEWS:
            feeds = [json.loads((args.folder / f"{kind}_{game_id}.json").read_bytes())["game"]
                     for kind in ("playbyplay", "boxscore")]
            audit(build, *feeds)
