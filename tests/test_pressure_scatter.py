from importlib.util import find_spec
from unittest import TestCase, skipUnless


@skipUnless(find_spec("matplotlib"), "requires chart dependencies")
class ScatterTests(TestCase):
    def test_regular_baseline(self):
        import pandas as pd

        from nba_hub.pressure_scatter import compare, value_label

        po = pd.DataFrame(
            {
                "player_id": [893, 2544],
                "pp75": [75 * 30 / 46, 20],
                "team_win_pct": [53.8, 43],
            }
        )
        rs = pd.DataFrame(
            {
                "player_id": [2544, 893],
                "baseline_points": [100, 3003],
                "baseline_possessions": [300, 7500],
                "pp75": [44, 55],
            }
        )
        data = compare(po, rs)
        self.assertEqual(
            [value_label(r.pp75, r.vs_rs_pct) for r in data.itertuples()],
            ["48.9分 (+63%)", "20.0分 (-20%)"],
        )
        with self.assertRaises(ValueError):
            compare(po, rs.iloc[:1])
        with self.assertRaises(ValueError):
            compare(po, rs.assign(baseline_possessions=0))
