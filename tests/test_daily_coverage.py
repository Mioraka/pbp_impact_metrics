from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import coverage_refresh as coverage
from refresh_shotdetail import summarize


class CoverageTests(unittest.TestCase):
    def test_shot_boundaries_and_duplicates(self):
        shots = pd.DataFrame([dict(PLAYER_ID=1, PLAYER_NAME='A', GAME_ID='1', GAME_EVENT_ID=i,
                     SHOT_DISTANCE=d, SHOT_MADE_FLAG=i%2, SHOT_TYPE=('2PT' if i<4 else '3PT')+' Field Goal',
                     SHOT_ZONE_BASIC='Left Corner 3' if i==4 else 'Above the Break 3')
                     for i,d in enumerate([2,3,10,16,22,25])])
        row, = summarize(shots,'2026-27','Regular Season')
        self.assertEqual(row['total_fgm'],3)
        self.assertEqual(row['games_with_fga'],1)
        for zone in ['0_3','3_10','10_16','16_to_3p','arc_3','corner_3']:
            self.assertEqual(row[zone+'_fga'],1)
        with self.assertRaises(ValueError):
            list(summarize(pd.concat([shots,shots]),'2026-27','Playoffs'))

    def test_new_team_and_preserved_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)/'stints.csv.gz'
            old = pd.DataFrame([dict(Season=s, SeasonType='Regular Season', Player_id=2,
                Team_id=3, Player='A', NBAName='A', Team='AAA', Awards='MVP', BoxScoreMinutes=31,
                Games=1) for s in ['2025-26','2026-27']])
            old.to_csv(target,index=False)
            logs = pd.DataFrame([dict(season='2026-27', season_type='Regular Season', player_id=2,
                team_id=i, player_name='A', team_abbreviation='AAA', min=30, game_id=i) for i in (3,4)])
            with patch.object(coverage,'STINTS',target), patch.object(pd,'read_parquet',return_value=logs):
                coverage.update_stints('2026-27')
                result = pd.read_csv(target)
                self.assertEqual(result.Team_id.tolist(), [3,3,4])
                self.assertEqual(result.BoxScoreMinutes.tolist(), [31,30,30])
                with patch.object(pd,'read_parquet',return_value=logs.iloc[:1]):
                    with self.assertRaises(ValueError):
                        coverage.update_stints('2026-27')
