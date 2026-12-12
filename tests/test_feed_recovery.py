import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import feed_pacing
import pull_player_game_logs as games


class TestRecovery(unittest.TestCase):
    def test_backoff(self):
        with patch.multiple(feed_pacing,_floor=2.5,_gap=2.5,_next=0), patch('time.monotonic',return_value=100):
            feed_pacing.after(503,{'Retry-After':'45'})
            self.assertGreater(feed_pacing._gap,2.5)
            self.assertEqual(feed_pacing._next,145)

    def test_season_fallback_and_checkpoint(self):
        sample = {'resultSets':[{'name':'LeagueGameLog','headers':['GAME_ID'],'rowSet':[['123']]}]}
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,NBA_CACHE=d), patch.object(
                games,'urlopen',side_effect=TimeoutError),patch.object(games,'sleep'),patch('requests.get') as request:
            request.return_value.json.return_value = sample
            args = dict(Season='2026-27',SeasonType='Regular Season',DateFrom='12/01/2026')
            self.assertEqual(games.request_logs('leaguegamelog',args),sample)
            self.assertEqual(request.call_args.kwargs['params']['DateFrom'],'')
            self.assertEqual(games.request_logs('leaguegamelog',args),sample)
            self.assertEqual(request.call_count,1)
