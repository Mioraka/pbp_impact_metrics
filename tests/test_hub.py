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
