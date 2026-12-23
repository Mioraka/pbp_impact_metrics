import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import refresh_shotdetail as mod


class ShotEvents(unittest.TestCase):
    def test_recovery_and_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cache = root/'2026-12-12'/'nba'
            cache.mkdir(parents=True)
            game = '0022600001'
            logs = pd.DataFrame([dict(game_id=game, fga=1, season='2026-27',
                                     season_type='Regular Season', game_date='2026-11-01')])
            logs.to_parquet(root/'nba_player_game_logs.parquet')
            shot = dict(GAME_ID=game, GAME_EVENT_ID=10, PLAYER_ID=3, PLAYER_NAME='Test',
                        ACTION_TYPE='Jump Shot', SHOT_TYPE='2PT Field Goal', SHOT_DISTANCE=12,
                        SHOT_MADE_FLAG=1)
            (cache/'shot.json').write_text(json.dumps(dict(resultSets=[
                dict(name='Shot_Chart_Detail', headers=list(shot), rowSet=[list(shot.values())])])))
            df = pd.DataFrame([shot])
            target = root/'zones.csv'
            pd.DataFrame(mod.summarize(df,'2026-27','Regular Season')).to_csv(target,index=False)
            with patch.object(mod,'DATA',root), patch.object(mod,'TARGET',target), patch.object(
                mod,'current_season',return_value='2026-27'), patch.dict(os.environ,SHOT_CACHE_ROOT=temp), patch.object(mod,'fetch') as fetch:
                path, = mod.main()
                fetch.assert_not_called()
                self.assertEqual(pd.read_parquet(path).ACTION_TYPE.tolist(), ['Jump Shot'])
                for invalid in [df.assign(ACTION_TYPE=''),pd.concat([df,df]),df.assign(GAME_ID='other')]:
                    with self.assertRaises(ValueError):
                        mod.validate_events(invalid, logs)

                import staged_feeds as staged
                import prepare_recovery as recovery
                from datetime import datetime
                import hashlib
                log = root/'nba_player_game_logs.parquet'
                logs['player_id'] = 3
                logs['fgm'] = 1
                for wrong in (df.assign(PLAYER_ID=4), df.assign(SHOT_MADE_FLAG=0)):
                    with self.assertRaisesRegex(ValueError, 'player totals'):
                        mod.validate_events(wrong, logs)
                mod.validate_events(df, logs)
                logs.to_parquet(log)
                logs.to_parquet(root/'games.parquet')
                df.to_parquet(root/'shots.parquet')
                recovery.pack(root, root/'bundle', '2026-27', [game], datetime.now(recovery.ZoneInfo('America/Toronto')).date(),
                              hashlib.sha256(log.read_bytes()).hexdigest())
                with patch.object(staged, 'ROOT', root/'unpacked'):
                    staged.unpack(root/'bundle', root/'cache', log)
                    self.assertEqual(staged.zones(log,'2026-27'), [path])
                    df.assign(SHOT_DISTANCE=1).to_parquet(staged.ROOT/'shots.parquet')
                    with self.assertRaises(AssertionError):
                        staged.zones(log,'2026-27')
