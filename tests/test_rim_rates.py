import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from rim_rates import KEY, rates, totals


class DefensiveRates(unittest.TestCase):
    def test_coverage(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'rim').mkdir()
            (root/'rim/live-test.json').write_text('{"1":[42,42],"2":[],"3":[-10]}')
            rows = [['2025-26','Playoffs',p,10,g,1,12,2] for p,g in
                    [(42,1),(43,2),(44,3),(45,4)]]
            pd.DataFrame(rows, columns=['season','season_type','player_id',
                'team_id','game_id','blk','min','pf']).to_parquet(root/'nba_player_game_logs.parquet')
            pd.DataFrame(columns=KEY+['GP','official','BLK_REC','OFF_FOUL','SHOOT_FOUL','TRAVEL','DEF_3SEC']).to_csv(root/'rim/historical-events.csv',index=False)
            (root/'rim/counts-live.json').write_text('{"1":{"42":{"blocks":1,"BLK_REC":1,"TRAVEL":1}}}')
            stints = pd.DataFrame([r[:4] for r in rows], columns=KEY)
            stints['Games'] = 1
            frame = totals(stints, root).sort_values('Player_id')
            frame['DefPoss_On'] = [50,50,50,0]
            frame['OffPoss_On'] = 25
            result = rates(frame)
            self.assertEqual(result['BLK_REC%'].iloc[0],100)
            self.assertEqual(result['TRAVEL/100'].iloc[0],4)
            self.assertEqual(result['PF/100'].iloc[0],4)
            self.assertEqual(result['DGT/100'].iloc[:2].tolist(), [4,0])
            self.assertTrue(result['DGT/100'].iloc[2:].isna().all())
            self.assertEqual(result['BLK/100'].iloc[:3].tolist(), [2,2,2])
            self.assertTrue(pd.isna(result['BLK/100'].iloc[3]))
