"""Independent pre-recovery count benchmark."""

from collections import Counter

from pbpstats.data_loader import StatsNbaEnhancedPbpLoader, StatsNbaPossessionLoader
from pbpstats.resources.enhanced_pbp.rebound import EventOrderError
from pbpstats.resources.enhanced_pbp.stats_nba.start_of_period import StatsStartOfPeriod
from pbpstats.resources.possessions.possession import Possession

PBP_FIELDS = [
    "GAME_ID",
    "EVENTNUM",
    "EVENTMSGTYPE",
    "EVENTMSGACTIONTYPE",
    "PERIOD",
    "PCTIMESTRING",
    "HOMEDESCRIPTION",
    "NEUTRALDESCRIPTION",
    "VISITORDESCRIPTION",
    "SCORE",
    "PLAYER1_ID",
    "PLAYER1_TEAM_ID",
    "PLAYER1_TEAM_ABBREVIATION",
    "PLAYER2_ID",
    "PLAYER2_TEAM_ID",
    "PLAYER3_ID",
    "PLAYER3_TEAM_ID",
]


class Source:
    file_directory = None
    shots_source_loader = None

    def __init__(self, events):
        self.events = events

    def load_data(self, game_id):
        return {
            "resultSets": [
                {"name": "PlayByPlay", "headers": PBP_FIELDS, "rowSet": self.events}
            ]
        }


class OfflineEvents(StatsNbaEnhancedPbpLoader):
    def _use_data_nba_event_order(self):
        raise EventOrderError("Unresolved rebound order in archived play-by-play")

    def _add_shot_x_y_coords(self):
        # Field-goal outcomes are joined and checked separately by event ID.
        pass


class OfflinePossessions(StatsNbaPossessionLoader):
    def __init__(self, game_id, period_rows):
        self.file_directory = None
        self.game_id = game_id
        self.events = OfflineEvents(game_id, Source(period_rows)).items
        self.items = [
            Possession(events) for events in self._split_events_by_possession()
        ]
        self._add_extra_attrs_to_all_possessions()
        self._load_bad_possession_overrides()
        self._check_that_possessions_alternate()


def local_starters(self, file_directory=None):
    return self._get_period_starters_from_period_events(file_directory)


def start_worker():
    # The archived parser does all lineup inference locally. Its live box-score
    # fallback is disabled so missing starters are visible in the coverage audit.
    StatsStartOfPeriod.get_period_starters = local_starters


def parse_score(value):
    away, home = (int(part) for part in value.split("-"))
    return home, away


def teams_from_scoring(events):
    sides = [Counter(), Counter()]
    previous = (0, 0)
    for row in events:
        score = row["SCORE"]
        if score is None:
            continue
        current = parse_score(score)
        team = row["PLAYER1_TEAM_ID"]
        if team is not None and row["EVENTMSGTYPE"] in (1, 3):
            for side in (0, 1):
                if (
                    0 < current[side] - previous[side] <= 3
                    and current[1 - side] == previous[1 - side]
                ):
                    sides[side][team] += 1
        previous = current
    if not all(sides):
        raise ValueError("unknown teams")
    home, away = (side.most_common(1)[0][0] for side in sides)
    if home == away:
        raise ValueError("same team on both sides")
    return home, away
