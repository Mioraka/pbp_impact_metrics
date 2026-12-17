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
            pd.DataFrame(columns=KEY+['GP','official','resolved','complete','BLK_REC','OFF_FOUL','SHOOT_FOUL','TRAVEL','DEF_3SEC']).to_csv(root/'rim/historical-events.csv',index=False)
            (root/'rim/counts-live.json').write_text('{"1":{"42":{"blocks":1,"BLK_REC":1,"TRAVEL":1}},"2":{"43":{"blocks":3,"unknown":1,"BLK_REC":1}}}')
            stints = pd.DataFrame([r[:4] for r in rows], columns=KEY)
            stints['Games'] = 1
            frame = totals(stints, root).sort_values('Player_id')
            frame['DefPoss_On'] = [50,50,50,0]
            frame['OffPoss_On'] = 25
            result = rates(frame)
            self.assertEqual(result['BLK_REC%'].iloc[0],100)
            self.assertEqual(result['BLK_REC%'].iloc[1],50)
            self.assertEqual(result['BLK_REC'].iloc[1],1)
            self.assertTrue(pd.isna(result['BLK_REC%'].iloc[2]))
            self.assertEqual(result['TRAVEL/100'].iloc[0],4)
            self.assertEqual(result['PF/100'].iloc[0],4)
            self.assertEqual(result['DGT/100'].iloc[:2].tolist(), [4,0])
            self.assertTrue(result['DGT/100'].iloc[2:].isna().all())
            self.assertEqual(result['BLK/100'].iloc[:3].tolist(), [2,2,2])
            self.assertTrue(pd.isna(result['BLK/100'].iloc[3]))

    def test_own_team_includes_team_rebounds(self):
        from event_counts import cdn
        shot = dict(actionType='2pt',actionNumber=8,teamId=20,
                    isFieldGoal=1,blockPersonId=42)
        board = dict(actionType='rebound',personId=0,teamId=10,shotActionNumber=8)
        self.assertEqual(cdn([shot,board])['42']['BLK_REC'],1)
        board['teamId'] = 20
        self.assertNotIn('BLK_REC', cdn([shot,board])['42'])
        self.assertEqual(cdn([shot])['42']['unknown'],1)

    def test_committing_player(self):
        from event_counts import cdn
        actions = [dict(actionType=k,subType=s,descriptor=d,personId=42,
                        foulDrawnPersonId=33) for k,s,d in [
            ('foul','personal','shooting'),('foul','offensive','charge'),
            ('turnover','traveling',None),('foul','technical','defensive-3-second'),
            ('turnover','3-second-violation',None)]]
        self.assertEqual(cdn(actions), {'42':dict(SHOOT_FOUL=1,OFF_FOUL=1,TRAVEL=1,DEF_3SEC=1)})
