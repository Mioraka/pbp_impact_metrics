import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from nba_hub.pressure import analyze, cohort, eligibility, leaderboard


class PressureTests(unittest.TestCase):
    def test_order(self):
        seasons = pd.DataFrame(
            {
                "player_id": [1] * 3,
                "year": [2019, 2020, 2021],
                "gp": [3, 50, 41],
                "ppg": [4, 4, 8],
            }
        )
        awards = pd.DataFrame({"player_id": [1, 1], "year": [2020, 2020]})
        self.assertEqual(
            eligibility(seasons, awards, "ever", 1, 40).reason.tolist(),
            ["low_ppg", "eligible", "eligible"],
        )
        self.assertEqual(
            eligibility(seasons, awards, "season", 1, 40).reason.tolist(),
            ["award", "eligible", "award"],
        )

    def test_first_team(self):
        first = cohort("First Team")
        self.assertEqual(first.player_id.nunique(), 55)
        self.assertIn(1997, first[first.player_id == 893].year.tolist())

    def test_window(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            row = {
                "season": "2023-24",
                "season_type": "Regular Season",
                "game_id": "0022300001",
                "offense_team": 7,
                "offense_players": [1, 2, 3, 4, 5],
                "start_cs": 2400,
                "start_margin": -3,
                "period": 4,
                "counted": True,
                "recovery_method": None,
                "events": [
                    {"player_id": 1, "team_id": 7, "stat": "PTS", "value": 2},
                    {"player_id": 1, "team_id": 7, "stat": "FGA", "value": 1},
                    {"player_id": 2, "team_id": 7, "stat": "PTS", "value": 1},
                ],
            }
            rows = [
                row,
                dict(row, period=5, recovery_method="same_game_lineup"),
                dict(row, start_cs=2401),
                dict(row, counted=False),
                dict(row, offense_players=[1] * 5),
                dict(row, recovery_method="estimated_count"),
            ]
            pq.write_table(pa.Table.from_pylist(rows), folder / "2023.parquet")
            pd.DataFrame(
                [
                    {
                        "season": row["season"],
                        "season_type": row["season_type"],
                        "game_id": row["game_id"],
                        "team_id": 7,
                        "player_id": 1,
                        "player_name": "A",
                        "pts": 6,
                        "wl": "W",
                    }
                ]
            ).to_parquet(folder / "logs.parquet")
            data, _, quality = analyze(
                [2023], seconds=24, folder=folder, logs=folder / "logs.parquet"
            )
            result = data.iloc[0]
            self.assertEqual(
                (
                    result.games,
                    result.wins,
                    result.possessions,
                    result.pts,
                    result.restored,
                ),
                (1, 1, 2, 4, 1),
            )
            self.assertEqual(
                (result.career_possessions, result.pp75, result.ts_pct), (3, 150, 100)
            )
            self.assertEqual(quality.iloc[0].excluded_in_window, 2)
            self.assertTrue(leaderboard(data, min_pos=3).empty)
