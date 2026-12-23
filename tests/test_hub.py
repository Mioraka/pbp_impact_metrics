from pathlib import Path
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
        def response(season, phase, kind, **kwargs):
            if kind == "Team":
                return [row]
            if not kwargs:
                raise OverflowError()
            return [dict(row, TeamId=4)]
        fetch.side_effect = response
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
        fetch.side_effect = lambda s, p, kind: [row if kind == "Team" else dict(row, FG3A=3)]
        self.assertEqual(pbp.collect("2025-26","Regular Season")["league"].iloc[0].fg3a_team_minus_player, 1)

    @patch("nba_hub.pbp.time.sleep")
    @patch("nba_hub.pbp.fetch")
    def test_team_gateway_retry(self, fetch, sleep):
        row = dict(EntityId=4, FTA=3, FG2A=0, FG3A=1)
        fetch.side_effect = [pbp.requests.exceptions.RetryError(), [row], [row]]
        pbp.collect("2026-27", "Regular Season")
        self.assertEqual([call.args[2] for call in fetch.call_args_list], ["Team", "Team", "Player"])
        sleep.assert_called_once_with(30)

    def test_seed_and_live_schema(self):
        from nba_hub import shooting_fta as ft
        for year in [2000, 2025, 2026]:
            frame = pd.read_parquet(ft.destination(year, ft.RS))
            self.assertFalse(frame.duplicated(ft.KEY).any())
            self.assertTrue((frame.shooting_fta == 2*frame.foul2 - frame.and1_2
                             + 3*frame.foul3 - 2*frame.and1_3).all())
            self.assertTrue((frame.fta == frame.shooting_fta + frame.other_fta).all())

    def test_merge_stints_with_gp(self):
        row = dict(EntityId=1, GamesPlayed=7, TeamId=2, FTA=5, FG2A=10, FG3A=2)
        with self.assertRaises(ValueError):
            pbp.totals([row, row], "player", True)
        frame = pbp.totals([row, dict(row, TeamId=3)], "player", True)
        self.assertEqual(frame.loc[1, "gp"], 14)

    def test_no_regression(self):
        from tempfile import TemporaryDirectory
        from nba_hub import shooting_fta as ft
        with TemporaryDirectory() as tmp, patch.object(ft, "OUT", Path(tmp)):
            frame = pd.DataFrame([dict.fromkeys(ft.COUNTS + ["player_id"], 2)])
            ft.save(frame, 2024, ft.PO, "test")
            with self.assertRaises(ValueError):
                ft.save(frame.assign(gp=1), 2024, ft.PO, "test")
            self.assertEqual(pd.read_parquet(ft.destination(2024, ft.PO)).gp.iloc[0], 2)
