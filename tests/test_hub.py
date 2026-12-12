from unittest import TestCase
from unittest.mock import patch
import pandas as pd

from nba_hub import build, pbp


class HubTests(TestCase):
    def test_stints_and_rates(self):
        row = dict(EntityId=4, FTA=5, FG2A=4, FG3A=0, TwoPtShootingFoulsDrawn=2,
                   **{"2pt And 1 Free Throw Trips": 1})
        for sample, expected in [([row, row], 6), ([row, dict(row, TeamAbbreviation="TOT")], 3)]:
            x = pbp.splits(pbp.totals(sample, "player")).loc[4]
            self.assertEqual(x.fta2, expected)
            self.assertTrue(pd.isna(x.ftr3))
            self.assertEqual(x.ftr2, .75)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            build.publish(pd.DataFrame({"id":[1,1]}), "invalid", ["id"], "test")

    @patch("nba_hub.pbp.fetch")
    def test_fallback(self, fetch):
        row = dict(EntityId=4, FTA=3, FG2A=0, FG3A=1, ThreePtShootingFoulsDrawn=1)
        fetch.side_effect = [[row], OverflowError(), [dict(row, TeamId=4)]]
        tables = pbp.collect("2024-25", "Playoffs")
        self.assertEqual(tables["league"].iloc[0].fta3, 3)
        self.assertEqual(tables["player"].iloc[0].fta3, 3)

    def test_season(self):
        from nba_hub.history import aggregate, STATS
        row = dict.fromkeys(STATS, 0)
        row.update(player_id=1, player_name="A", season="2025-26", season_type="Playoffs",
                   game_id="1", fgm=1, fga=2, pts=2, stl=None)
        sums, per = aggregate(pd.DataFrame([row,dict(row,game_id="2", fga=3, stl=1)]))
        self.assertEqual(per.fg_pct.iloc[0], .4)
        self.assertTrue(pd.isna(sums.stl.iloc[0]))
        self.assertEqual(per.gp.iloc[0], 2)

    @patch("nba_hub.cdn.get")
    def test_calendar(self, get):
        from nba_hub.cdn import calendar
        game = dict(gameId="0022600001",gameDateEst="2026-11-12",gameStatus=3,
                    gameStatusText="Final",homeTeam={"teamId":1},awayTeam={"teamId":2})
        get.return_value = {"leagueSchedule":dict(seasonYear="2026-27",gameDates=[
            {"games":[game,dict(game,gameId="0062600001")]}])}
        self.assertEqual(len(calendar("2026-27")), 1)

    @patch("nba_hub.pbp.fetch")
    def test_attempt_difference(self, fetch):
        row = dict(EntityId=1, FTA=1, FG2A=2, FG3A=4)
        fetch.side_effect = [[row], [dict(row, FG3A=3)]]
        self.assertEqual(pbp.collect("2025-26","Regular Season")["league"].iloc[0].fg3a_team_minus_player, 1)
