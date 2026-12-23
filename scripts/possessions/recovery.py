"""Reviewed repairs for exact NBA CDN game revisions. Never estimate possessions."""

import hashlib
import json
from contextlib import contextmanager
from pathlib import Path

REVIEWS = json.loads(Path(__file__).with_name("live_reviews.json").read_text())


def fingerprint(game):
    data = json.dumps(game, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def repair(game, review):
    actions = [dict(row) for row in game["actions"]]
    by_id = {row["actionNumber"]: row for row in actions}
    for number, fields in review.get("edits", {}).items():
        by_id[int(number)].update(fields)
    if "move_before" in review:
        out_id, in_id, shot = review["move_before"]
        order = by_id[shot]["orderNumber"]
        by_id[out_id]["orderNumber"] = order - 2
        by_id[in_id]["orderNumber"] = order - 1
    if review.get("confirm_final"):
        # Only the administrative marker is missing. Preserve the Q4 score and clock.
        last = max(actions, key=lambda r: (r["period"], r["orderNumber"]))
        if (last["actionType"], last["subType"], last["clock"]) != (
            "period", "end", "PT00M00.00S"
        ):
            raise ValueError("Missing final period boundary")
        actions.append(dict(last, actionType="game", description="Game End",
                            actionNumber=max(by_id) + 1, orderNumber=last["orderNumber"] + 1))
    return dict(game, actions=[r for r in actions if r["actionNumber"] not in review.get("drop", [])])


@contextmanager
def starters(review):
    if "starter" not in review:
        yield
        return
    from pbpstats.resources.enhanced_pbp.live.start_of_period import LiveStartOfPeriod

    team, player = review["starter"]
    original = LiveStartOfPeriod.get_period_starters

    def reviewed(event, *args, **kwargs):
        if event.period != review["period"]:
            return original(event, *args, **kwargs)
        ids, mapping = event._get_players_who_started_period_with_team_map()
        lineups = {}
        for pid in ids:
            lineups.setdefault(mapping[pid], []).append(pid)
        if len(lineups.get(team, [])) != 4 or player in ids:
            raise ValueError("Changed overtime lineup")
        lineups[team].append(player)
        if len(lineups) != 2 or any(len(set(v)) != 5 for v in lineups.values()):
            raise ValueError("Incomplete overtime lineup")
        return {t: sorted(v) for t, v in lineups.items()}

    # Each update process parses games serially. Restore before the next game.
    LiveStartOfPeriod.get_period_starters = reviewed
    try:
        yield
    finally:
        LiveStartOfPeriod.get_period_starters = original


def parse_reviewed(game, parse, build_game):
    review = REVIEWS.get(game["gameId"])
    if not review or fingerprint(game) != review["game_sha256"]:
        return parse(game, build_game)
    with starters(review):
        year, gid, rows = parse(repair(game, review), build_game)
    for row in rows:
        if row["period"] == review["period"]:
            row["recovery_method"] = "same_game_lineup"
    return year, gid, rows
